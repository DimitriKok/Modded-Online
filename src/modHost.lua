--- Modded Online — content-mod host.
---
--- Runs another pack's Lua inside OUR Lua state, against an environment we build,
--- instead of prepending a determinism payload into that pack's `main.lua` on disk.
--- See LOADER.md for why; the short version is that Playlunky gives every pack its
--- own state with no channel between them, so patching a mod's environment from
--- outside is impossible and injection was the only way in. Owning the state
--- removes the need for either.
---
--- Nothing here runs on its own. `module.host()` is called deliberately, and in the
--- default (inert) mode every registration API is a recorder, so a hosted mod
--- cannot reach the engine at all. That is what makes Spike 1 safe to run in a live
--- game: it answers "does the module graph load, and what does it ask for" without
--- installing anything.
---
--- @class ModHostReport
--- @field ok boolean               # did the mod's main chunk run to completion
--- @field err string?              # first error, with the mod's own file and line
--- @field modules string[]         # module paths, in the order they were imported
--- @field callbacks table[]        # { api, event } for every registration attempted while it was loaded
--- @field loaded boolean           # its main chunk is through: what it registers from now on is only counted
--- @field missing string[]         # globals read that neither we nor the engine had
--- @field files integer            # chunks compiled
--- @field refused integer          # teardown calls for callbacks the mod did not own

local module = {}

--- ON.LOAD's and ON.SAVE's ids, for spotting the hosted mod's callbacks for its save
--- data as they register. Read once through a pcall: `ON` is the engine's, and a build
--- without it must not take the boot down here.
local ON_LOAD, ON_SAVE = nil, nil
pcall(function() ON_LOAD, ON_SAVE = ON.LOAD, ON.SAVE end)
--- ...and ON.USER_DATA's: a hosted callback for it does not run for a load putting an
--- entity's user_data back (notForARestoredUserData).
local ON_USER_DATA = nil
pcall(function() ON_USER_DATA = ON.USER_DATA end)
--- ...and those of the screens before the main menu, which are over as we start (see "the start of the game that a hosted mod
--- has missed"). The number of an event is that of its screen.
local ON_LOGO, EARLY = nil, {}
pcall(function()
    ON_LOGO = rawget(ON, "LOGO")
    for _, name in ipairs({ "INTRO", "PROLOGUE", "TITLE" }) do
        EARLY[#EARLY + 1] = { name = "ON." .. name, event = rawget(ON, name) }
    end
end)

--- Every ON.LOAD handler a hosted mod registered, in registration order.
--- @type table[] # { mod = the pack, fn = the handler }
module.loadHandlers = {}

--- ...and every ON.SAVE handler (see saveNow).
--- @type table[]
module.saveHandlers = {}

--- The sandbox each hosted pack is running in, by pack folder name.
---
--- A mod's globals live here, not in `_G` -- `worldlib = require("lib.worldstate")`
--- in hdmod's main.lua is a WRITE, so it lands in the sandbox. Nothing outside could
--- read them, which is the gap LOADER.md flags for the 2.5 adapter ("the mod's world
--- counter is a value in its own module table, in our state, readable directly") and
--- which nothing actually provided.
--- @type table<string, table>
module.envs = {}

--- The determinism control for each hosted pack, which is what knows the adapters
--- that pack matched.
--- @type table<string, table>
module.controls = {}

--- The journal chapter and page a hosted mod is opening RIGHT NOW, or nil.
---
--- Set by the sandbox's `show_journal` wrapper for the duration of the real call.
--- Overlunky's `show_journal` loads the chapter SYNCHRONOUSLY -- it calls
--- `on_open_journal_chapter`, which fires ON.POST_LOAD_JOURNAL_CHAPTER, and only
--- AFTER that returns does it write `current_page = page` -- so this is readable from
--- inside the chapter callback, which is the one moment the page list is decided and
--- the one moment nothing else can tell which page is about to be shown.
--- @type { chapter: integer, page: integer }?
module.pendingJournalOpen = nil

--- The window onto a mod's own list of journal pages that is in force, or nil (see "a mod's own pages in the journal").
---
--- `list` is the mod's, `last` how many pages it has and `offset` how many of them come before the window, both even. The game has
--- got `size` pages: its page is the mod's less `offset`. `maker` is the callback that the list is from. `moves`: these are pages that
--- can get other numbers. `page` is the mod's page that is to be shown as soon as the journal stands still, `entry`
--- what the journal's popup said before we changed it (`told`). `seen`: it has been open. `failed`: a fault of ours, said once.
--- @type { chapter: integer, list: number[], last: integer, offset: integer, size: integer, maker: function, moves: boolean, page: integer?, entry: integer?, told: integer?, seen: boolean?, failed: boolean? }?
module.journalWindow = nil

--- @param packDir string
--- @return table? # the sandbox, or nil if that pack is not hosted
function module.envFor(packDir)
    return module.envs[packDir]
end

--- The adapters that recognised the door this run began at: { env, adapter, packDir }.
--- Rebuilt by every runStartedFromDoor, which is once per run start.
--- @type table[]
module.startDoorHits = {}

--- Say, in one line, what happened the last time a run start was dispatched.
--- Read by the desync log; kept as a plain string so nothing has to be recomputed.
--- @type string?
module.startDoorNote = nil

--- A start destination as one readable token for the log: "1-1(theme 1)", or
--- "none (the main exit)". `nil` and `{1,1,1}` are DIFFERENT things here and the log has to
--- show which one arrived -- confusing the two is the bug this whole path exists for.
--- @param dest table?
--- @return string
local function describeDest(dest)
    if type(dest) ~= "table" or dest[1] == nil then
        return "none (the main exit)"
    end
    return string.format("%s-%s(theme %s)", tostring(dest[1]), tostring(dest[2]),
        tostring(dest[3]))
end

--- Tell every hosted mod which camp door the run was started from.
---
--- Online a camp door is inert: Modded Online detects the press and starts the run
--- for the whole party rather than letting one player walk through, because one
--- player walking through would start a solo run. A mod that keys behaviour off a
--- player physically ENTERING a particular door therefore never sees it happen --
--- hdmod's tutorial is exactly that, and walking into its door online produced an
--- ordinary 1-1 instead of the tutorial.
---
--- Called on EVERY machine, so each one sets the mod's state for itself and the
--- world still generates identically everywhere.
---
--- EVERY outcome is logged, not just a hit. This ran silent for a whole debugging
--- session: the door was being dispatched correctly and the destination never
--- arrived (the server discarded a 1-1 door as "the main exit"), and from the
--- outside that is indistinguishable from a dispatch that never happened or an
--- adapter that never matched. A miss now says which of those it was.
--- @param dest table? # { world, level, theme } of the door, or nil for the main exit
--- @return integer # how many adapters recognised it
function module.runStartedFromDoor(dest)
    local applied = 0
    local hits = {}
    local notes = {}
    for packDir, control in pairs(module.controls) do
        local env = module.envs[packDir]
        if env == nil or control == nil or control.matched == nil then
            notes[#notes + 1] = string.format("%s: not hosted", tostring(packDir))
        else
            local ok, matched = pcall(control.matched)
            if not ok or type(matched) ~= "table" then
                notes[#notes + 1] = string.format("%s: no adapters matched this mod",
                    tostring(packDir))
            else
                local asked = 0
                for _, adapter in ipairs(matched) do
                    if adapter.startDoor ~= nil then
                        asked = asked + 1
                        local fired, hit, why = pcall(adapter.startDoor, env, dest)
                        if fired and hit then
                            applied = applied + 1
                            hits[#hits + 1] =
                                { env = env, adapter = adapter, packDir = packDir }
                            notes[#notes + 1] = string.format("%s/%s: RECOGNISED",
                                tostring(packDir), tostring(adapter.name))
                            dbg(string.format(
                                "mod host: %s recognised the start door (%s)",
                                packDir, tostring(adapter.name)))
                        else
                            notes[#notes + 1] = string.format("%s/%s: no (%s)",
                                tostring(packDir), tostring(adapter.name),
                                fired and tostring(why or "did not match")
                                    or "ERROR: " .. tostring(hit))
                        end
                    end
                end
                if asked == 0 then
                    notes[#notes + 1] = string.format(
                        "%s: none of this mod's adapters cares about start doors",
                        tostring(packDir))
                end
            end
        end
    end
    module.startDoorHits = hits
    module.startDoorNote = string.format("start door %s -> %d recognised | %s",
        describeDest(dest), applied,
        #notes > 0 and table.concat(notes, "; ") or "no mods are hosted")
    if DesyncLog ~= nil then
        pcall(DesyncLog.earlyEvent, "mod host: %s", module.startDoorNote)
        pcall(DesyncLog.traceNote, "mod host: %s", module.startDoorNote)
    end
    return applied
end

--- Re-apply what the recognised adapters did, at the last moment before the world
--- is built.
---
--- `runStartedFromDoor` has to run at run_start: it matches on the camp door, which
--- only exists until the warp. But the mod's own load and reset callbacks run
--- between that and generation, and hdmod's camp setup sets HD_WORLDSTATE_STATE
--- back to NORMAL -- so recognising the door was never enough on its own to
--- guarantee the state was still set when generation read it. Splitting it in two
--- means the recognition happens where the evidence is and the consequence happens
--- where it counts.
---
--- Identical on every machine (the hit list was built from the same ordered
--- run_start event everywhere), so it cannot desync generation.
--- @return integer # how many adapters re-applied
function module.reassertStartDoor()
    local applied = 0
    local notes = {}
    for _, hit in ipairs(module.startDoorHits) do
        if hit.adapter.reassert ~= nil then
            local ok, note = pcall(hit.adapter.reassert, hit.env)
            if ok then
                applied = applied + 1
                notes[#notes + 1] = string.format("%s/%s: %s", tostring(hit.packDir),
                    tostring(hit.adapter.name), tostring(note or "re-applied"))
            else
                notes[#notes + 1] = string.format("%s/%s: ERROR %s",
                    tostring(hit.packDir), tostring(hit.adapter.name), tostring(note))
            end
        end
    end
    if #notes > 0 and DesyncLog ~= nil then
        pcall(DesyncLog.earlyEvent, "mod host: start door re-asserted | %s",
            table.concat(notes, "; "))
        pcall(DesyncLog.traceNote, "mod host: start door re-asserted | %s",
            table.concat(notes, "; "))
    end
    return applied
end

--- Drop the recognised adapters. The run is over, so nothing may re-apply into the
--- next one -- a tutorial that leaked into the following run would be this bug
--- again with the sign flipped.
function module.forgetStartDoor()
    module.startDoorHits = {}
    module.startDoorNote = nil
end

--- Record the engine state a hosted mod's journal-chapter decision reads.
---
--- DIAGNOSTIC ONLY, and only while `mo_trace.on` is armed. It changes nothing and
--- returns nothing, so it cannot alter what the engine does with the chapter.
---
--- The crash this exists for: hdmod returns a 20-entry page list from
--- ON.POST_LOAD_JOURNAL_CHAPTER and the engine dies consuming it. Its own code
--- clamps that list to the pages revealed so far, but only when all four of
--- `chapter == STORY`, `is_prologue_active()`, `state.screen == SCREEN.LEVEL` and
--- `HD_WORLDSTATE_STATE == TUTORIAL` hold. Hosted, the clamp is skipped. Three of
--- those four are the mod's own state, which is why `module.envs` had to exist
--- before this could be asked at all.
---
--- Naming a specific mod's globals in the host is exactly what the adapter system in
--- determinism.lua is for, and this deliberately is NOT that: it is a probe with a
--- flag on it, reading values and writing a log line. Every read is pcall'd, because
--- a diagnostic that breaks the thing it is diagnosing is worse than none.
--- Write one line where a NATIVE CRASH OUTSIDE A RUN cannot take it with us.
---
--- The desync log is opened by `DesyncLog.init`, which runs from
--- `InputSync.beginSession` -- i.e. only when a networked RUN starts. This crash
--- happens in the lobby camp, before any run: `DesyncLog.line` drops everything
--- while `logPath` is nil, and `earlyEvent` buffers for "the next run's header"
--- that never comes. So the one sink the measurement needs is the one sink it
--- did not have.
---
--- Opened and CLOSED per line, so it is flushed to disk before the process dies --
--- an unflushed buffer is exactly how the last capture came back empty. Journal
--- CHAPTER loads are rare, so a file handle per line costs nothing.
---
--- Also `print`ed, which Playlunky captures into spelunky.log: two independent
--- sinks, because the whole point is surviving a process that is about to die.
--- One JournalUI field, or the reason it could not be read.
---
--- Every read here is pcall'd because a diagnostic that breaks the thing it is
--- diagnosing is worse than none -- but swallowing the error and printing "?" left
--- the first real capture saying two fields were unreadable and nothing about why.
--- The message distinguishes "no such field on this build" from "journal_ui is nil
--- at this point in the load", which are different findings.
--- @param field string
--- @return string
local function journalField(field)
    -- rawget, not a bare call: src.util defines JournalUI and this module must not
    -- assume it is loaded. A missing helper is a "cannot read", not an error --
    -- diagnosing the journal must never be the thing that breaks the boot.
    local resolve = rawget(_G, "JournalUI")
    local ui = type(resolve) == "function" and resolve() or nil
    if ui == nil then
        -- Not an error worth three identical copies per line: the capture that found
        -- this printed the same "attempt to call a nil value (global
        -- 'get_game_manager')" for every field, twice a line. Say it once, and say
        -- which accessor was tried.
        local via = rawget(_G, "GameManagerVia")
        return "n/a(GameManager via "
            .. (type(via) == "function" and tostring(via()) or "no helper") .. ")"
    end
    local ok, v = pcall(function()
        return tostring(ui[field])
    end)
    if ok then
        return v
    end
    -- The first capture of this printed "ERR(Mods/Packs/Modded Online DEV/src/
    -- modHost.lua:245: attempt to" -- sixty characters of which fifty-two were the
    -- path to this very file. Strip Lua's "file:line: " prefix and keep the part
    -- that says what actually went wrong.
    local msg = tostring(v):gsub("%s+", " ")
    msg = msg:match("^.-%.lua:%d+:%s*(.+)$") or msg
    return "ERR(" .. msg:sub(1, 90) .. ")"
end

--- @type integer
local journalNotesWritten = 0
local JOURNAL_NOTES_MAX = 400

--- @param fmt string
local function journalNote(fmt, ...)
    if journalNotesWritten >= JOURNAL_NOTES_MAX then
        return -- bounded like traceNote's own cap: a long session must not fill a disk
    end
    journalNotesWritten = journalNotesWritten + 1
    local ok, line = pcall(string.format, fmt, ...)
    line = ok and line or tostring(fmt)
    pcall(function()
        local h = io.open(PackPath("mo_journal.txt"), "a")
        if h ~= nil then
            h:write(os.date("[%H:%M:%S] ") .. line .. "\n")
            h:close()
        end
    end)
    pcall(print, "[ModdedOnline] " .. line)
end

--- @param name string # a flag file in the pack folder
--- @return boolean
local function flagPresent(name)
    local there = false
    pcall(function()
        -- PackPath(), not one of the *_FLAG locals: several of them are declared
        -- BELOW this point, so the name would resolve to a nil global and
        -- io.open(nil) would fail inside this very pcall -- a check that silently
        -- always says no.
        local h = io.open(PackPath(name), "r")
        if h ~= nil then
            h:close()
            there = true
        end
    end)
    return there
end

-- ----------------------------------------------------------- a mod's own pages in the journal
--
-- A mod can put pages of its own into a chapter of the journal: what its callback of ON.POST_LOAD_JOURNAL_CHAPTER returns
-- takes the place of the numbers of the pages that the game has built. In the real game every list of a hosted mod that was
-- longer than the game's own closed it at once, and none that was not (HANDOFF.md, section 2). Why is not proven. (Overlunky puts
-- the pages into a list of the game's. When that is full it has to move, and Overlunky frees its old place in the heap of the level's
-- state. The game may have it in another one.) So the game never gets more pages than it has built, whatever a mod returns.
--
-- It gets a WINDOW onto the mod's list instead: as many pages as it had, with those among them that are being opened. The
-- mod goes on counting in its own numbers, because its `show_journal` and its `game_manager` take off and add what comes
-- before the window. That is always an even number of pages, or left ones would be drawn on the right.
--
-- When the reader comes to an end of the window and there is more of the list, the window goes there: the pages that the
-- game has get other numbers, and none is added. Only those that Overlunky has made for the mod can have another number. A
-- list with some of the game's own pages in it keeps the window that it was opened with.
--
-- That the game takes another number for the page right after `show_journal` has been seen. That it does while the journal stands
-- still, and takes other numbers on its pages then, nobody has seen yet. So a window begins where it need not move: a mod that opens
-- its pages in turn, and holds the reader within them, never gets that far.
local journal = {
    CLOSED = 0, OPENING = 1, STILL = 2, LEAVING = 5, -- JOURNALUI_STATE
    LINES_MAX = 40,
    lines = 0,
    built = 0, -- how many pages the game built for the chapter that it has loaded last
    theirs = nil, -- if a hosted mod has opened the journal that is open: its state when somebody last looked
}

--- @return any # the game's own, not a mod's view of it
function journal.manager()
    local gm = rawget(_G, "game_manager")
    if gm == nil then
        gm = _G["game_manager"] -- (Playlunky can have it behind an __index)
    end
    return gm
end

--- What the test switch says, in small letters, or nil if it is not there. `restore` gives the game its own pages back, to
--- compare with. Whatever else is in it changes nothing.
--- @return string?
function journal.switch()
    local word = nil
    pcall(function()
        local h = io.open(PackPath("mo_nojournalpages.on"), "r")
        if h ~= nil then
            word = (h:read("*a") or ""):gsub("%s+", ""):lower()
            h:close()
        end
    end)
    return word
end

--- Into the log. A build for testing writes it into mo_journal.txt too, at once: what the log keeps until a run begins is
--- gone if the game closes now.
--- @param fmt string
function journal.say(fmt, ...)
    local line = string.format(fmt, ...)
    pcall(function() -- (what is only said must never take the pages away)
        if journal.lines < journal.LINES_MAX then
            journal.lines = journal.lines + 1
            DesyncLog.earlyEvent("%s", line)
        end
    end)
    pcall(function()
        if not IsRelease() or journal.switch() ~= nil then
            journalNote("%s", line)
        end
    end)
end

--- @param v any
--- @return integer?
function journal.whole(v)
    local n = tonumber(v)
    return n ~= nil and math.tointeger(math.floor(n)) or nil
end

--- The numbers in a table as Overlunky reads what a mod returns: nothing but those, in the order of `next`.
--- @param list table
--- @return number[]
function journal.numbers(list)
    local out = {}
    for _, v in next, list do
        if type(v) == "number" then
            out[#out + 1] = v
        end
    end
    return out
end

--- Has Overlunky made every page of this list, and can each have any other number of it? The pages with the game's own
--- numbers are the game's, with their texts and pictures on them.
--- @param list number[]
--- @param own number[]
--- @return boolean
function journal.allMade(list, own)
    local theirs = {}
    for _, number in ipairs(own) do
        theirs[number] = true
    end
    for _, number in ipairs(list) do
        local whole = math.tointeger(number)
        if whole == nil or whole < 0 or whole > 0xFFFFFFFF or theirs[number] then
            return false
        end
    end
    return true
end

--- The number of an empty page. The game draws nothing on one of its story pages above 9, and mods are told to take numbers
--- above 99 for theirs.
--- @param list number[]
--- @param own number[]
--- @return integer
function journal.blank(list, own)
    local taken = {}
    for _, numbers in ipairs({ list, own }) do
        for _, number in ipairs(numbers) do
            taken[number] = true
        end
    end
    local blank = 99
    while taken[blank] and blank > 10 do
        blank = blank - 1
    end
    return blank
end

--- The window is over.
function journal.over()
    local w = module.journalWindow
    module.journalWindow = nil
    if w ~= nil then
        journal.popupAsBefore(w)
    end
end

--- The page of the mod's list that is being opened with this chapter, if anybody has said one.
--- @param chapter integer
--- @param size integer # how many pages the game is going to have
--- @return integer? page
--- @return boolean byButton # the journal button opens it, on the page that its popup says (force_journal)
function journal.opening(chapter, size)
    local opening = module.pendingJournalOpen
    if opening ~= nil then
        -- show_journal writes the page down for these chapters only. The others open at their beginning
        local said = journal.whole(opening.chapter) == chapter and chapter > 2 and chapter < 10 and journal.whole(opening.page) or 0
        return said > 0 and said or nil, false
    end
    local page = nil
    pcall(function()
        local gm = journal.manager()
        local popup = gm.save_related.journal_popup_ui
        if gm.journal_ui.state == journal.OPENING and popup.chapter_to_show == chapter
            and popup.entry_to_show > size then
            page = popup.entry_to_show
        end
    end)
    return page, page ~= nil
end

--- The journal button opens the page that the popup says. By the look of its code the game reads that after the chapter has
--- loaded, so the popup says the game's number until then. If the game has written it down already, it is put right at once.
--- @param w table
--- @param page integer # of the mod's list
function journal.popupToGame(w, page)
    pcall(function()
        local gm = journal.manager()
        local popup, ui = gm.save_related.journal_popup_ui, gm.journal_ui
        local entry = popup.entry_to_show
        w.entry, w.told = entry, page - w.offset
        popup.entry_to_show = w.told
        if ui.current_page == entry then
            ui.current_page, ui.flipping_to_page = w.told, w.told
        end
    end)
end

--- What the popup said before is there again, for the next time that the button is pressed.
--- @param w table
function journal.popupAsBefore(w)
    local entry = w.entry
    if entry == nil then
        return
    end
    w.entry = nil
    pcall(function()
        local popup = journal.manager().save_related.journal_popup_ui
        if popup.entry_to_show == w.told then
            popup.entry_to_show = entry
        end
    end)
end

--- "Use even page numbers only", says Overlunky of show_journal. The game goes on by two from wherever it is, so from an odd page it would
--- come to one that is not there, behind the last pair. An odd page counts as the next one, unless the window moves and has
--- room for a pair on each side of it.
--- @param w table
--- @param page integer
--- @return integer
function journal.even(w, page)
    if page % 2 == 1 and (not w.moves or w.size < 8) then
        return page + 1
    end
    return page
end

--- Where the window begins for somebody who goes on from this page: as near to the end of the list as can be, with one pair
--- of pages before it if there is room for three. So it need not move again soon, or not at all.
--- @param page integer
--- @param last integer # how many pages the list has
--- @param room integer # and how many the game
--- @return integer # even, as those two are
function journal.offsetFor(page, last, room)
    local at = page % 2 == 1 and 5 or room >= 6 and 4 or 2
    return math.max(math.min(last - room, page - at), 0)
end

--- The number that a page of the mod's list has in the game. If the window has not got that page, it is gone to as soon as
--- the journal stands still (`w.page`), and until then it is the nearest one that is there. Never one that the game has not
--- got: it looks that up without asking, and closes.
--- @param w table
--- @param page integer
--- @return integer
function journal.toGame(w, page)
    w.page = nil
    page = journal.even(w, page)
    if page < 2 then
        return page -- the journal's own first pair
    end
    page = math.min(page, w.last)
    local at, room = page - w.offset, w.size + w.size % 2
    if at < 2 or at > room then
        w.page = w.moves and page or nil
        at = math.max(2, math.min(at, room))
    end
    return at
end

--- And the other way round, for what the mod reads.
--- @param w table
--- @param at integer
--- @return integer
function journal.toMod(w, at)
    return w.page or (at < 2 and at or at + w.offset)
end

--- The window that the journal shows now, if it does.
--- @param ui any
--- @return table?
function journal.shown(ui)
    local w = module.journalWindow
    if w ~= nil and ui.state ~= journal.CLOSED and ui.chapter_shown == w.chapter then
        return w
    end
    return nil
end

--- The window to another place in the list, with this page shown. Nothing is written unless all is as we have left it.
--- @param w table
--- @param ui any
--- @param offset integer
--- @param page integer
function journal.move(w, ui, offset, page)
    w.page = nil
    local pages = ui.pages
    local before = #pages - w.size -- the journal's own first pair may be in there as well
    local same = before == 0 or before == 2
    for i = 1, w.size do
        same = same and pages[before + i].page_number == w.list[w.offset + i]
    end
    if not same then
        w.moves = false
        journal.say("journal chapter %d: the %d pages in the journal are not the %d that it got. They stay as they are",
            w.chapter, #pages, w.size)
        return
    end
    for i = 1, w.size do
        pages[before + i].page_number = w.list[offset + i]
    end
    w.offset = offset
    ui.current_page = page - offset
    ui.flipping_to_page = page - offset
    journal.say("journal chapter %d: it has %d to %d of the mod's pages now, at page %d, which is %d for the game (%d pages in its list)",
        w.chapter, offset + 1, offset + w.size, page, page - offset, #pages)
end

--- While the journal stands still: to the page that was asked for if the window has not got it, and on with the window if
--- the reader has come to one of its ends.
--- @param ui any
function journal.follow(ui)
    local w = journal.shown(ui)
    if w == nil then
        return
    end
    local at, to, room = ui.current_page, ui.flipping_to_page, w.size + w.size % 2
    if at > room or to > room then
        -- a page of the mod's list, from somebody who knows nothing of the window
        at = journal.toGame(w, math.max(at, to))
        to = at
        ui.current_page, ui.flipping_to_page = at, at
    end
    if ui.state ~= journal.STILL then
        return
    end
    if not w.seen then
        w.seen = true -- (a game that closes over a list of pages does so before this)
        journal.say("journal chapter %d: it is open, at page %d of the mod's (%d and %d for the game)", w.chapter,
            journal.toMod(w, at), at, to)
    end
    if w.page == nil and (at ~= to or at < 2) then
        return
    end
    local page = journal.even(w, w.page or at + w.offset)
    if w.page == nil and page ~= at + w.offset then -- an odd one that the game had from somebody else
        at = page - w.offset
        ui.current_page, ui.flipping_to_page = at, at
    end
    if not w.moves then
        return
    end
    local offset = w.offset
    if w.page ~= nil or at + at % 2 + 2 > room then
        offset = journal.offsetFor(page, w.last, room)
    elseif at < 4 and room >= 6 then -- (back is to `at - 2`, and the journal's own first pair is below 2)
        offset = math.max(page + page % 2 - room + 2, 0) -- a pair behind this one, and room to go back
    end
    if offset ~= w.offset or w.page ~= nil then
        journal.move(w, ui, offset, page)
    end
end

--- Once in every picture while there is a window.
--- @param w table
function journal.tick(w)
    local ui = JournalUI()
    journal.popupAsBefore(w)
    if ui.state == journal.CLOSED then
        journal.over()
    else
        journal.follow(ui)
    end
end

--- What the game gets for the list that a mod has returned for a chapter, and the window that goes with it.
--- @param who string # the mod, for the log
--- @param chapter integer
--- @param own number[] # the numbers of the pages that the game has built
--- @param list table # what the mod has returned
--- @param maker function # the callback that has
--- @return table
function journal.fit(who, chapter, own, list, maker)
    journal.over() -- the list that is returned last stands, an empty one as well
    local all = journal.numbers(list)
    local many, have = #all, math.min(#own, journal.built)
    local fits, restore = many <= have, many > 0 and journal.switch() == "restore"
    local last, size, moves = many, many, false
    if many == 0 or restore and fits then
        last, size = have, have -- the game's own pages
    elseif not fits then
        size = (restore or have < 2) and have or have - have % 2 -- the game draws two at a time
        moves = not restore and journal.allMade(all, own)
        if many % 2 == 1 then
            all[many + 1] = journal.blank(all, own)
        end
    end
    local w = { chapter = chapter, maker = maker, list = all, last = last + last % 2, offset = 0, size = size, moves = moves }
    local page, byButton = journal.opening(chapter, size)
    if not fits or page ~= nil and page > w.last then
        if page ~= nil then
            local room = size + size % 2
            page = math.min(journal.even(w, page), w.last)
            w.offset = restore and page <= room and 0 or journal.offsetFor(page, w.last, room)
        end
        module.journalWindow = size > 0 and w or nil
        journal.say("journal chapter %d: %s has %d pages for it, and the game has built %d. It gets %s of them%s%s", chapter, who, many, have,
            size > 0 and string.format("%d to %d", w.offset + 1, w.offset + size) or "none",
            size > 0 and page ~= nil and string.format(", opened at page %d, which is %d for the game", page, page - w.offset) or "",
            restore and " (with its own numbers: restore)" or "")
        if size > 0 and byButton then
            journal.popupToGame(w, page)
        end
    end
    if restore then
        return table.move(own, 1, size, 1, {})
    elseif fits then
        return list
    end
    return table.move(all, w.offset + 1, w.offset + size, 1, {})
end

--- A mod's callback for the pages of a chapter, as the engine gets it.
--- @param fn any # called with the chapter and the numbers of the game's own pages
--- @param who string
--- @return function
function journal.fitted(fn, who)
    return function(chapter, pages, ...)
        local own = type(pages) == "table" and table.move(pages, 1, #pages, 1, {}) or {} -- before the mod can change it
        journal.built = #own
        local w = module.journalWindow
        if w ~= nil and w.maker == fn and w.chapter == chapter then
            journal.over() -- from the last time that this chapter was opened
        end
        local list = fn(chapter, pages, ...)
        if type(list) ~= "table" then
            return nil
        end
        local ok, out = pcall(journal.fit, who, chapter, own, list, fn)
        if ok then
            return out
        end
        -- a fault of ours: the game keeps its own pages, and no page is opened that it has not got
        journal.over()
        module.journalWindow = { chapter = chapter, maker = fn, offset = 0, moves = false, list = own, size = #own, last = #own + #own % 2 }
        pcall(journal.say, "journal chapter %s: the game keeps its own pages, because of %s", tostring(chapter), tostring(out))
        return {}
    end
end

--- Is this the event of a chapter's pages?
--- @param event any
--- @return boolean
function journal.isPages(event)
    local on = rawget(_G, "ON")
    return event ~= nil and on ~= nil and event == on.POST_LOAD_JOURNAL_CHAPTER
end

--- The real show_journal is through. It has written the page down as the mod said it, without looking how many there are, and
--- the game reads it in the next picture.
--- @param chapter any
--- @param page any
function journal.opened(chapter, page)
    local ok, err = pcall(function()
        local ui = module.journalWindow ~= nil and JournalUI() or nil
        local w = ui ~= nil and journal.shown(ui) or nil
        page = journal.whole(page)
        if w ~= nil and page ~= nil and page > 0 and journal.whole(chapter) == w.chapter and ui.current_page == page then
            local at = journal.toGame(w, page)
            ui.current_page, ui.flipping_to_page = at, at
            journal.follow(ui)
        end
    end)
    if not ok then
        pcall(journal.say, "journal chapter %s: page %s could not be opened, because of %s", tostring(chapter), tostring(page), tostring(err))
    end
end

--- A hosted mod's `game_manager`: the game's own in everything but the two page numbers of a journal that shows a window.
--- @return table
function journal.managerForMod()
    local PAGE_FIELDS = { current_page = true, flipping_to_page = true }
    local view = setmetatable({}, {
        __index = function(_, key)
            local ui = journal.manager().journal_ui
            local value = ui[key]
            if PAGE_FIELDS[key] and module.journalWindow ~= nil then
                local w = journal.shown(ui)
                if w ~= nil then
                    return journal.toMod(w, value)
                end
            end
            return value
        end,
        __newindex = function(_, key, value)
            local ui = journal.manager().journal_ui
            if PAGE_FIELDS[key] and module.journalWindow ~= nil then
                local w, page = journal.shown(ui), journal.whole(value)
                if w ~= nil and page ~= nil then
                    ui[key] = journal.toGame(w, page)
                    if w.page ~= nil then
                        pcall(journal.follow, ui)
                    end
                    return
                end
            end
            ui[key] = value
        end,
    })
    return setmetatable({}, {
        __index = function(_, key)
            local value = journal.manager()[key]
            if key == "journal_ui" and value ~= nil then
                return view
            end
            return value
        end,
        __newindex = function(_, key, value)
            journal.manager()[key] = value
        end,
    })
end

--- @return integer? # nil where nobody can read it
function journal.state()
    local ok, state = pcall(function() return JournalUI().state end)
    return ok and state or nil
end

--- A hosted mod's show_journal or toggle_journal is through. The journal is that mod's if it was closed before, and if the mod has
--- shown a chapter in it: in the game of another player it was closed.
--- @param before integer? # its state before the call
--- @param chapter any # nil for toggle_journal
function journal.openedByMod(before, chapter)
    local now = journal.state()
    if now ~= nil and now ~= journal.CLOSED and now ~= journal.LEAVING
        and (before == journal.CLOSED or before == journal.LEAVING or journal.whole(chapter) == JournalUI().chapter_shown) then
        journal.theirs = now
    else
        module.modsJournal() -- (it may have closed the journal)
    end
end

--- Is the journal open, and has a hosted mod opened it, with its show_journal or its toggle_journal? One that the player has opened with
--- the button is none of a mod's. (For inputSync: a mod that holds the game with a book of its own open holds it for this reader alone.)
--- @return boolean
function module.modsJournal()
    local before = journal.theirs
    if before == nil then
        return false
    end
    local now = journal.state()
    if now == nil or now == journal.CLOSED or before == journal.LEAVING and now ~= journal.LEAVING then
        journal.theirs = nil -- it was closed. Whoever has opened it again is no mod
        return false
    end
    journal.theirs = now
    return true
end

pcall(function()
    if ON ~= nil and ON.GUIFRAME ~= nil then
        set_callback(function()
            if journal.theirs ~= nil then
                module.modsJournal() -- nobody else may be looking as it is closed
            end
            local w = module.journalWindow
            if w == nil then
                return
            end
            local ok, err = pcall(journal.tick, w)
            if not ok and not w.failed then
                w.failed, w.moves, w.page = true, false, nil
                pcall(journal.say, "journal chapter %d: the pages stay as they are, because of %s", w.chapter, tostring(err))
            end
        end, ON.GUIFRAME)
    end
end)

function module.installJournalProbe()
    -- ARMED BY ANY OF THREE, not by the tracer alone: that one writes a file every frame, and what is measured here is
    -- wanted without it.
    --
    -- It says what the engine offered for a chapter and what is drawn after that, and it changes nothing. This callback
    -- runs when a journal CHAPTER loads -- not per frame -- so it costs nothing to leave armed.
    local tracing, override, probe = false, false, false
    pcall(function()
        tracing = DesyncLog ~= nil and DesyncLog.tracing ~= nil and DesyncLog.tracing()
    end)
    override = flagPresent("mo_nojournalpages.on")
    probe = flagPresent("mo_journalprobe.on")
    if not (tracing or override or probe)
        or rawget(_G, "ON") == nil or ON.POST_LOAD_JOURNAL_CHAPTER == nil then
        return false
    end
    -- First line in the file, so "the probe never armed" and "the probe armed and
    -- the journal was never opened" are distinguishable. Without it an empty
    -- mo_journal.txt means both.
    journalNote("journal probe armed: trace=%s override=%s probe=%s",
        tostring(tracing), tostring(override), tostring(probe))
    set_callback(function(chapter, pages)
        -- `pages` is what the ENGINE had before the mod replaced it. Never looked at
        -- until now, and it is the one input to this whole sequence that comes from
        -- the engine rather than the mod -- so if hosting changes anything the
        -- engine knows about this journal, it shows up here.
        local incoming = "nil"
        pcall(function()
            if pages ~= nil then
                local n = #pages
                local head = {}
                for i = 1, (n < 8 and n or 8) do
                    head[#head + 1] = tostring(pages[i])
                end
                incoming = string.format("#%d { %s%s }", n,
                    table.concat(head, ", "), n > 8 and ", ..." or "")
            end
        end)
        pcall(function()
            local st = get_local_state()
            local bits = {}
            for _, packDir in ipairs(module.requestedPacks()) do
                local env = module.envs[packDir]
                if env ~= nil then
                    local prologue, worldState, tutorial = "?", "?", "?"
                    pcall(function()
                        prologue = tostring(env.camplib.is_prologue_active())
                    end)
                    pcall(function()
                        worldState = tostring(env.worldlib.HD_WORLDSTATE_STATE)
                        tutorial = tostring(env.worldlib.HD_WORLDSTATE_STATUS.TUTORIAL)
                    end)
                    bits[#bits + 1] = string.format(
                        "%s: prologue=%s worldstate=%s tutorial=%s",
                        packDir, prologue, worldState, tutorial)
                end
            end
            -- Built once and sent to BOTH sinks. traceNote only writes while the
            -- per-frame tracer is armed, so the one measurement this probe exists to
            -- take was only obtainable at the cost of a file write every frame --
            -- which is why it has never been taken. earlyEvent puts it in the desync
            -- log, where it survives the lobby and costs nothing.
            local line = string.format(
                "journal chapter %s | engine pages in: %s | screen=%s (LEVEL=%s"
                .. " CAMP=%s) level=%s theme=%s loading=%s | journal_ui state=%s"
                .. " page_shown=%s max_page_count=%s | %s",
                tostring(chapter), incoming, tostring(st.screen),
                tostring(SCREEN.LEVEL), tostring(SCREEN.CAMP), tostring(st.level),
                tostring(st.theme), tostring(st.loading),
                -- These came back "?" in the first real capture, which says the read
                -- FAILED and not what it failed on -- a diagnostic that cannot be
                -- debugged. Report the error instead of hiding it.
                journalField("state"), journalField("page_shown"),
                journalField("max_page_count"),
                #bits > 0 and table.concat(bits, " ; ") or "no hosted env")
            pcall(DesyncLog.traceNote, "%s", line)
            pcall(DesyncLog.earlyEvent, "%s", line)
            journalNote("%s", line)
        end)
        -- Returns NOTHING: a probe must not become a second opinion on the page list. Which of several callbacks the engine asks
        -- last is not fixed either, so what a mod returns is cut where the mod registers (journal.fitted).
    end, ON.POST_LOAD_JOURNAL_CHAPTER)

    -- Collapse state for the page-render probe below: one line per DISTINCT shape,
    -- with a count for the repeats. Declared here so both branches close over them.
    local lastRenderShape, renderRepeats = nil, 0

    -- ...and bracket the window the process actually dies in.
    --
    -- The chapter callback returns, and the engine is dead before the hosted mod's
    -- own RENDER_POST_JOURNAL_PAGE hook runs -- which is wrapped and marked, so the
    -- trace would name it otherwise. That leaves the engine's own page setup and its
    -- first page render, and nothing currently says which.
    --
    -- Marked as well as noted: if the process dies INSIDE a page render,
    -- crash_frame.txt says `IN journalPageProbe` instead of blaming the chapter
    -- callback that finished several steps earlier. Bounded by traceNote's own cap.
    if ON.RENDER_PRE_JOURNAL_PAGE ~= nil then
        set_callback(function(...)
            DesyncLog.frameMark("journalPageProbe")
            -- Built HERE, in the vararg function itself: `...` cannot be used inside
            -- a nested closure, and a pcall body is one.
            local bits = {}
            for i = 1, select("#", ...) do
                local v = select(i, ...)
                bits[#bits + 1] = type(v) == "userdata" and "<userdata>" or tostring(v)
            end
            pcall(DesyncLog.traceNote, "journal page render (%s)",
                table.concat(bits, ", "))
            -- The crash kills the process before hdmod's own RENDER_POST hook ever
            -- runs, so whether ANY page render was attempted is a fact the capture
            -- has to carry out of a dying process -- not one the desync log can hold.
            --
            -- COLLAPSED, because this fires every frame the journal is open. The
            -- first capture of a non-crashing journal spent all 400 lines on the
            -- identical line repeated -- roughly a second of rendering -- which is
            -- both useless and actively harmful: a crash after that point would have
            -- had nowhere left to write. What matters is THAT a render happened and
            -- with what arguments, not that it happened six hundred times.
            local shape = table.concat(bits, ", ")
            if shape ~= lastRenderShape then
                if renderRepeats > 0 then
                    journalNote("  ... and %d more identical page renders",
                        renderRepeats)
                end
                lastRenderShape = shape
                renderRepeats = 0
                journalNote("journal page render (%s)", shape)
                -- (at POST_LOAD_JOURNAL_CHAPTER some builds could not read these)
                journalNote("  journal_ui at render: state=%s page_shown=%s"
                    .. " max_page_count=%s", journalField("state"),
                    journalField("page_shown"), journalField("max_page_count"))
            else
                renderRepeats = renderRepeats + 1
            end
            DesyncLog.frameDone("journalPageProbe")
            -- NOTHING returned: an explicit nil is what Playlunky rejects as
            -- "Unexpected return type from function", and `true` would skip the draw
        end, ON.RENDER_PRE_JOURNAL_PAGE)
    end
    return true
end

--- What a hosted mod loads from and saves to in place of the engine's context, which
--- would be OUR pack's `save.dat` for every hosted mod alike (src/saveShare.lua).
--- @param mod string?
--- @param event any # ON.LOAD or ON.SAVE
--- @return table?
local function saveContext(mod, event)
    local share = rawget(_G, "SaveShare")
    if mod == nil or type(share) ~= "table" or type(share.context) ~= "function" then
        return nil
    end
    return share.context(mod, event)
end

--- A hosted mod's callback for one of the two, with that context.
--- @param fn function
--- @param event any
--- @param mod string?
--- @return function
local function withOwnSave(fn, event, mod)
    return function(context, ...)
        return fn(saveContext(mod, event) or context, ...)
    end
end

--- Hand the hosted mods their save data again, WITHOUT restarting the game.
---
--- Playlunky passes a script its save data once, at the start. That is why a save
--- arriving mid-session used to need a restart to mean anything -- and a restart is
--- not a thing you can ask of somebody who just matchmade into a lobby.
---
--- Hosting removes the problem. The mod's ON.LOAD handler is an ordinary Lua
--- function in OUR state, so it can simply be called again. The context it
--- receives only has to answer `:load()`; the HD mod's handler (lib/save.lua)
--- calls exactly that, decodes the JSON, and re-runs its own migration, load and
--- post-load callbacks -- which is a full reload of its save state in place.
--- @param only string? # this mod alone
--- @return integer # how many handlers ran
function module.reloadSaveData(only)
    local ran = 0
    for _, handler in ipairs(module.loadHandlers) do
        local context = (only == nil or only == handler.mod) and saveContext(handler.mod, ON_LOAD) or nil
        -- pcall each: one mod's loader throwing must not strand the rest, and
        -- this runs on a peer that has just joined somebody else's room.
        if context ~= nil and pcall(handler.fn, context) then
            ran = ran + 1
        end
    end
    return ran
end

--- Have a hosted mod save now, as the engine does with every change of the screen.
--- @param mod string
function module.saveNow(mod)
    for _, handler in ipairs(module.saveHandlers) do
        local context = handler.mod == mod and saveContext(mod, ON_SAVE) or nil
        if context ~= nil then
            pcall(handler.fn, context)
        end
    end
end

--- Registration APIs a Playlunky script can call. In inert mode each is replaced
--- with a recorder; in live mode they pass through to the engine. Recording rather
--- than erroring matters: a mod that fails to register keeps running, so one report
--- lists everything it wanted rather than stopping at the first call.
local REGISTRATION_APIS = {
    "set_callback",
    "set_pre_tile_code_callback",
    "set_post_tile_code_callback",
    "set_pre_entity_spawn",
    "set_post_entity_spawn",
    "set_vanilla_sound_callback",
    "set_global_interval",
    "set_interval",
    "set_timeout",
    -- Missing until dev77, so its ids were never the mod's: a mod clearing its own
    -- global timeout was refused as though it had reached for one of ours, and the
    -- timeout fired anyway. Unhosted, Playlunky lets a script clear its own.
    "set_global_timeout",
    "register_option_bool",
    "register_option_int",
    "register_option_float",
    "register_option_string",
    "register_option_combo",
    "register_option_button",
    "register_console_command",
    -- dev79: the remaining global APIs that store a callback for the engine to call
    -- later. Until now they went straight to the engine, unnamed and unchecked: a
    -- value that cannot be called reaches Playlunky as `attempt to call a number
    -- value` with an empty stack, and none of our log says which. Room UVLQ's host
    -- saw one a couple of floors before its crash, and our log has nothing of it.
    "set_pre_render_screen",
    "set_post_render_screen",
    "set_on_player_instagib",
}

--- The registration APIs whose FIRST argument is the callback the engine will call.
--- (set_vanilla_sound_callback takes its callback third; the option APIs take none.)
local CALLBACK_FIRST = {
    set_callback = true,
    set_pre_tile_code_callback = true,
    set_post_tile_code_callback = true,
    set_pre_entity_spawn = true,
    set_post_entity_spawn = true,
    set_global_interval = true,
    set_interval = true,
    set_timeout = true,
    set_global_timeout = true,
}

--- ...and the ones whose callback comes later, by its position.
local CALLBACK_AT = {
    set_vanilla_sound_callback = 3,
    register_console_command = 2,
    set_pre_render_screen = 2,
    set_post_render_screen = 2,
    set_on_player_instagib = 2,
}

--- Which argument of `name` is the callback, if any.
--- @param name string
--- @return integer?
local function callbackIndex(name)
    if CALLBACK_FIRST[name] then
        return 1
    end
    return CALLBACK_AT[name]
end

--- APIs whose callback the engine calls from ANOTHER thread. Overlunky runs a vanilla
--- sound callback on FMOD's ("Callbacks are executed on another thread, so avoid
--- touching any global state, only the local Lua state is protected"), whenever the
--- sound plays -- between our frames, with the main thread anywhere at all. Hosted, it
--- is still named and its errors still logged; it just leaves the crash trace alone
--- (see Callbacks.hosted).
local OFF_THREAD = {
    set_vanilla_sound_callback = true,
}

--- APIs whose id is NOT a callback id of the script's: a screen keeps its own count,
--- cleared through clear_screen_callback(screen, id). Taking one for the mod's in the
--- clear_callback guard could hand the mod one of OUR callback ids that happens to
--- carry the same number.
local NOT_A_CALLBACK_ID = {
    set_pre_render_screen = true,
    set_post_render_screen = true,
}

--- The hosted sound callbacks a simulation server keeps from the engine (dev117).
---
--- Overlunky copies a sound callback, and with it a reference into the Lua state, on
--- the audio thread before it takes the Lua lock, and drops the copy after letting go
--- of it (sound_manager.cpp, EventInstanceCallback). The main thread may be running Lua
--- meanwhile, or, in a level's teardown, dropping the references of the entities it
--- destroys, which takes no lock either. A program with that locking and nothing else
--- aborts or corrupts its heap within seconds. Room FVSF's server game ended in an
--- abort (0xc0000409, 7) in the teardown of 1-3.
---
--- Nothing here can lock it. A server's game has nobody to hear it, so there the mod's
--- sound callbacks stop at us: registered, counted and cleared with the ids the engine
--- would have given, which are the players', and never called. A player's game is as it
--- was. `mo_soundhooks.on` in the server's pack folder hands them to the engine again.
module.keptSounds = { flag = PackPath("mo_soundhooks.on"), lastId = 0, held = {} }

--- @return boolean
function module.keepsSounds()
    local net = rawget(_G, "Network")
    if net == nil or type(net.isServer) ~= "function" or net.isServer() ~= true then
        return false
    end
    local handle = io.open(module.keptSounds.flag, "r")
    if handle ~= nil then
        handle:close()
        return false
    end
    return true
end

--- @param cb any # held, as the engine holds it
--- @return integer # the engine counts them from 1, whatever the script's other ids
function module.keepSound(cb)
    local kept = module.keptSounds
    kept.lastId = kept.lastId + 1
    kept.held[kept.lastId] = cb
    return kept.lastId
end

--- ON's names by value, for the label on a hosted callback (see Callbacks.hosted).
local onNames = nil

--- `tostring`, protected: a table's __tostring is the mod's code, and naming what the
--- mod passed must never be what raises.
--- @param v any
--- @return string
local function textOf(v)
    local ok, text = pcall(tostring, v)
    return ok and type(text) == "string" and text or "?"
end

--- Where a function of the mod's is defined, as `file.lua:line`.
--- @param fn any
--- @return string
local function definedAt(fn)
    local dbg = rawget(_G, "debug")
    if type(fn) == "function" and type(dbg) == "table" and type(dbg.getinfo) == "function" then
        local ok, info = pcall(dbg.getinfo, fn, "S")
        if ok and type(info) == "table" then
            local src = tostring(info.short_src or info.source or "?")
            return (src:match("([^/\\]+)$") or src) .. ":" .. tostring(info.linedefined or "?")
        end
    end
    return textOf(fn)
end

--- What a registration was FOR: the event for set_callback, else the API.
--- @param name string
--- @param event any
--- @return string
local function registrationLabel(name, event)
    if name ~= "set_callback" then
        return name
    end
    if onNames == nil then
        onNames = {}
        local on = rawget(_G, "ON")
        if type(on) == "table" then
            for key, value in pairs(on) do
                -- the first name alphabetically, should two share a value
                if type(key) == "string" and type(value) == "number"
                    and (onNames[value] == nil or key < onNames[value]) then
                    onNames[value] = key
                end
            end
        end
    end
    return onNames[event] or ("ON " .. tostring(event))
end

--- Every live registration every hosted mod has made, by API, since boot -- and
--- where the count stood at the last floor. Timers counted in engine frames
--- (set_global_timeout, set_global_interval) fire at a different simulated moment on
--- each machine, so the floor block says which kinds a mod is creating as it plays.
local tally = {}
local tallyAtLastFloor = {}

--- What the hosted mods registered since the last call, by API, nonzero only:
--- "set_callback +48, set_timeout +2". nil when nothing was.
--- @return string?
function module.registrationsSinceLastFloor()
    local parts = {}
    for _, name in ipairs(REGISTRATION_APIS) do
        local now = tally[name] or 0
        local delta = now - (tallyAtLastFloor[name] or 0)
        if delta > 0 then
            parts[#parts + 1] = string.format("%s +%d%s", name, delta,
                name == "set_vanilla_sound_callback" and module.keptSounds.lastId > 0
                    and " (kept from the engine)" or "")
        end
        tallyAtLastFloor[name] = now
    end
    if #parts == 0 then
        return nil
    end
    return table.concat(parts, ", ")
end

--- Can the engine call this? A function, or a table or userdata with __call.
--- @param v any
--- @return boolean
local function callableValue(v)
    local t = type(v)
    if t == "function" then
        return true
    end
    if t ~= "table" and t ~= "userdata" then
        return false
    end
    local ok, mt = pcall(getmetatable, v)
    return ok and type(mt) == "table" and rawget(mt, "__call") ~= nil
end

--- Called with (moduleName, path) as each hosted module is about to run.
---
--- main.lua points this at the boot trace while hosting, so a mod that crashes the
--- process natively still leaves the name of the file that did it.
--- @type fun(key: string, path: string)?
module.onProgress = nil

--- The last line the previous boot managed to write, set by main.lua.
--- @type string?
module.lastFatalStep = nil

--- Stub every hosted texture definition, for a machine that crashes on one.
--- Set from a Playlunky checkbox, or by the flag file below.
--- @type boolean
module.skipTextures = false

--- The same thing as a FILE, which is the only form that helps here.
---
--- A checkbox has to be reached, ticked and SAVED through Playlunky's options
--- panel -- on a machine that crashes during boot, before the panel exists. Two
--- escape hatches were shipped that both needed the player to survive a boot
--- first, and neither engaged: the logs show no "previous boot stopped after"
--- line and no "option is on" line. Creating an empty file needs no game at all.
---
--- The same reasoning as `mo_host.on` itself, and for the same reason.
local NO_TEXTURES_FLAG = PackPath("mo_notextures.on")

--- Run a hosted mod against the RAW primitives: real `pairs`, real `math.random`,
--- the engine's own `get_frame`/`get_ms`, and its callbacks when the engine has them.
---
--- This is a bisection tool, not a mode anyone should play in -- a networked run
--- with it on desyncs exactly as it did before any of this existed. It is here
--- because the sandbox rewrites four primitives under every hosted mod, and when
--- one of them breaks a mod there is otherwise no way to tell that apart from the
--- host plumbing (callback ownership, the import path, the teardown guards) without
--- editing source and relaunching four times.
---
--- A FILE, for the same reason `mo_host.on` is one: a mod that takes the game down
--- has to be recoverable without the game starting.
local NO_DETERMINISM_FLAG = PackPath("mo_nodeterminism.on")

--- Register a hosted mod's callbacks RAW, with no wrapper of ours around them.
---
--- Normally every hosted callback goes to the engine as `Callbacks.hosted(fn)` --
--- an extra Lua frame, a `pcall`, depth bookkeeping, profiling, and (while tracing)
--- a frame mark. That wrapper is the single largest thing hosting does that
--- Playlunky does not, and hdmod's journal story sequence is a nested storm of
--- callbacks registering and clearing each other from inside one another.
---
--- Dropping it is safe to TEST with: `depth` is only raised inside our OWN
--- callbacks, so when the engine dispatches a mod callback directly we are not
--- inside one and a bare `clear_callback()` still passes the guard in the teardown
--- wrapper below. What is lost is the crash trace naming the mod's callbacks, the
--- per-mod profile lines, and the re-raise of a Lua error as our own -- all
--- diagnostics, none of them behaviour the mod can see.
local NO_WRAP_FLAG = PackPath("mo_nowrap.on")

--- Calls known to kill this machine, remembered ACROSS boots.
---
--- The boot trace is truncated every launch, so reading the previous run's last
--- line only works if that run was the crash. One successful boot in between --
--- or moving the file somewhere to send it -- and the record is gone, which is
--- exactly what happened: a dev22 log with no "previous boot stopped after" line
--- and the same crash. A list that only grows does not have that problem.
local FATAL_CALLS_PATH = PackPath("mo_fatal_calls.txt")
local fatalCalls = nil

--- @return table<string, boolean>
local function knownFatalCalls()
    if fatalCalls ~= nil then
        return fatalCalls
    end
    fatalCalls = {}
    pcall(function()
        local handle = io.open(FATAL_CALLS_PATH, "r")
        if handle == nil then
            return
        end
        for line in handle:lines() do
            local trimmed = line:gsub("^%s+", ""):gsub("%s+$", "")
            if trimmed ~= "" then
                fatalCalls[trimmed] = true
            end
        end
        handle:close()
    end)
    -- fold in whatever the last boot died on, and keep it for good this time
    if type(module.lastFatalStep) == "string" then
        local texture = module.lastFatalStep:match("define_texture%s+(%S+)")
        if texture ~= nil and not fatalCalls[texture] then
            fatalCalls[texture] = true
            pcall(function()
                local handle = io.open(FATAL_CALLS_PATH, "a")
                if handle == nil then
                    return
                end
                handle:write(texture .. "\n")
                handle:close()
            end)
        end
    end
    return fatalCalls
end

--- Are hosted texture definitions switched off, by any route?
---
--- Once ANY `define_texture` has been seen to kill this machine, none are attempted
--- again. Skipping only the exact call that died converges one launch at a time, and
--- hdmod defines around twenty cameo textures the same way -- a boot each. The first
--- crash is enough evidence: this engine build does not survive the call, and a mod
--- with vanilla sprites beats twenty more launches.
--- @return boolean
function module.texturesDisabled()
    if module.skipTextures then
        return true
    end
    if next(knownFatalCalls()) ~= nil then
        return true
    end
    local handle = io.open(NO_TEXTURES_FLAG, "r")
    if handle == nil then
        return false
    end
    handle:close()
    return true
end


--- Is the determinism layer switched off for hosted mods?
---
--- Reported in the desync-log header (`determinism=`) so a capture can never be read
--- as though the guarantees were in force when they were not.
--- @return boolean
function module.determinismDisabled()
    local handle = io.open(NO_DETERMINISM_FLAG, "r")
    if handle == nil then
        return false
    end
    handle:close()
    return true
end

--- Are hosted callbacks going to the engine unwrapped? See NO_WRAP_FLAG.
--- @return boolean
function module.wrapDisabled()
    local handle = io.open(NO_WRAP_FLAG, "r")
    if handle == nil then
        return false
    end
    handle:close()
    return true
end

--- Bare `clear_callback()` calls refused across every sandbox, for the revival log.
---
--- If callbacks of ours keep dying while this stays at zero, the bare form is NOT how
--- they are being reached and the guard below is guarding the wrong door.
local refusedBare = 0

--- @return integer
function module.refusedBareCount()
    return refusedBare
end

--- An option registration with no nils where a string belongs.
---
--- Only the two description slots are touched. The value that follows them may
--- legitimately be false, nil or a function depending on which option API this is,
--- and is passed through untouched.
--- @param id any
--- @param label any
--- @param longDesc any
--- @return any, any, any, ...
local function withOptionStrings(id, label, longDesc, ...)
    return id, label or "", longDesc or "", ...
end
--- Teardown APIs. A hosted mod shares OUR script, so these need mediating exactly
--- like registration does — see the note on `clear_callback` below.
local TEARDOWN_APIS = {
    "clear_callback",
    "clear_vanilla_sound_callback",
}

-- ---------------------------------------------------------------- module paths

--- Resolve a module path the way a Playlunky pack expects: dots are directories,
--- relative to the pack root. 2.5 imports `"src.game"` and also root-level modules
--- like `"sp25debug1"`, so both shapes have to work.
--- @param packDir string # pack folder name, e.g. "fyi.spelunky-25-2"
--- @param modulePath string
--- @return string
function module.resolve(packDir, modulePath)
    local rel = tostring(modulePath):gsub("%.", "/")
    return "Mods/Packs/" .. packDir .. "/" .. rel .. ".lua"
end

--- @param path string
--- @return string? source, string? err
local function readFile(path)
    local f, openErr = io.open(path, "r")
    if f == nil then
        return nil, tostring(openErr or ("cannot open " .. path))
    end
    local src = f:read("*a")
    f:close()
    if src == nil then
        return nil, "empty read: " .. path
    end
    return src, nil
end

-- ------------------------------------------------- what the lockstep needs here

--- Is this a frame the lockstep gate held? Asked when a hosted callback runs, not
--- captured: InputSync is a module of its own, and the tests host without it.
--- @return boolean
local function gateHeld()
    local sync = rawget(_G, "InputSync")
    return sync ~= nil and sync.heldFrame ~= nil and sync.heldFrame() == true
end

--- A hosted PRE_UPDATE callback reaches the gate's decision for this update before
--- the mod's code runs (see "one decision per update" in inputSync.lua). Any other
--- callback is handed back as it is.
--- @param fn function
--- @param event any
--- @return function
local function gateFirstFor(fn, event)
    local on = rawget(_G, "ON")
    local sync = rawget(_G, "InputSync")
    if on == nil or on.PRE_UPDATE == nil or event ~= on.PRE_UPDATE
        or sync == nil or type(sync.gateFirst) ~= "function" then
        return fn
    end
    return sync.gateFirst(fn)
end

-- ----------------------------------------------------------------- what spawns are watched
--
-- What the hosted mods' post-spawn callbacks watch (dev101): callback id -> { mask,
-- types } (types nil: whatever the mask lets through), from registration to clear.
-- Such a callback is where a mod puts its own hooks on the entity that has just
-- spawned, and Overlunky keeps those hooks by the entity's address, out of the saved
-- game: a load that goes back over the spawn leaves them (the replay's spawn adds a
-- second set) and one that goes back over a death finds them gone. A drill's report
-- marks the entities of these types that came or went in the stretch it played again
-- (rollback.lua, "the stretch's entities"). A callback cleared by a bare
-- clear_callback() inside itself stays listed: it errs toward marking.
module.spawnWatch = {}

--- @param id integer
--- @param mask any
--- @param ... any # the types, as the engine takes them: one table, or each one
local function watchSpawns(id, mask, ...)
    local types = nil
    local first = ...
    if type(first) == "table" then
        types = {}
        for _, ty in ipairs(first) do
            if type(ty) == "number" then
                types[ty] = true
            end
        end
    elseif first ~= nil then
        types = {}
        for i = 1, select("#", ...) do
            local ty = (select(i, ...))
            if type(ty) == "number" then
                types[ty] = true
            end
        end
    end
    if types ~= nil and next(types) == nil then
        types = nil -- an empty list: every type, as the engine reads it
    end
    module.spawnWatch[id] = { mask = tonumber(mask) or 0, types = types }
end

local searchFlags = {} -- type -> its MASK bits (get_type), read once

--- Would a post-spawn callback of a hosted mod see an entity of this type spawn?
--- (The spawn flags aside: they say how it came, not what it is.)
--- @param ty integer
--- @return boolean
function module.spawnWatched(ty)
    for id, w in pairs(module.spawnWatch) do
        if (w.types == nil or w.types[ty]) and not module.regShut(id) then
            if w.mask == 0 then
                return true
            end
            local flags = searchFlags[ty]
            if flags == nil then
                flags = 0
                pcall(function()
                    flags = math.floor(get_type(ty).search_flags)
                end)
                searchFlags[ty] = flags
            end
            if flags & math.floor(w.mask) ~= 0 then
                return true
            end
        end
    end
    return false
end

-- ----------------------------------------------------------------- hosted timers
--
-- A hosted mod's timers are kept here, in Lua, and not by the engine (dev99).
--
-- Overlunky keeps a script's timers in maps of its own, outside the game's heap: the
-- level timers (set_timeout, set_interval) count state.time_level, the global ones
-- (set_global_interval, set_global_timeout) the engine's frame counter. A rollback
-- (rollback.lua) loads a save of the heap and plays its frames again, and neither map
-- goes back with it:
--   * a timeout that fired after the checkpoint is gone, so the frames played again
--     never see it fire; one set after it is still waiting when the replay sets it
--     again, and fires twice;
--   * the engine fires level timers from inside update_state(), before the replayed
--     frame's POST_UPDATE and GAMEFRAME passes, which the replay runs after it: they
--     read a clock and a random stream the first play did not hand them;
--   * the frame counter is in the heap, so a load takes it back by the stretch
--     replayed, and an engine interval waits until the counter is past where it last
--     ran: the global timers stood still through the replay, and as long again after.
-- 2.5 sets from 5 to 409 timeouts a floor, and one global interval (room OAJZ's floor
-- blocks).
--
-- So each one is ours: an id of our own, its due frame or its count kept here, and
-- run in the order the mod set them by a dispatcher of each kind which IS an engine
-- timer, so they run exactly where the engine runs timers. A rollback keeps and puts
-- back all of it (timersCapture), runs a replayed frame's timers at that frame's turn
-- (replayGlobalTimers, replayLevelTimers), and sets the dispatchers again after a load
-- (endReplayTimers). Global timers count the frames the world moved, as they have
-- since dev78 (stepGlobal), solo too. Level timers are ours only in a room -- where
-- Determinism is in force and a rollback can happen: alone the engine keeps them.

--- Ours count from here: the engine hands out one id per registration, from 0.
local TIMER_ID_BASE = 0x40000000

local hostedTimers = {
    nextId = TIMER_ID_BASE,
    level = {},       -- id -> { id, fn, frames, interval, due | lastRan, cleared }
    global = {},      -- id -> { id, fn, frames, once, seen, counted, due, fresh, cleared }
    running = nil,    -- the timer whose callback is running now
    levelId = nil,    -- the engine's id of the level-timer dispatcher, while it is set
    globalId = nil,   -- ...and of the global-timer dispatcher
    levelRanAt = nil, -- the engine frame each last ran on (the watchdog's)
    globalRanAt = nil,
    levelSkip = nil,  -- an engine frame whose timers a replay ran already (endReplayTimers)
    globalSkip = nil,
    virtual = nil,    -- in a replay: the engine frame the first play was on (beginReplayTimers)
    ofFloor = nil,    -- the first id that can have been set since this floor was about to be built (timersGoBy)
}

--- Which APIs set a timer, and of which kind.
local HOSTED_TIMER_APIS = {
    set_timeout = "level",
    set_interval = "level",
    set_global_timeout = "global",
    set_global_interval = "global",
}

--- The engine's frame counter (the real get_frame: a hosted mod's is our clock).
--- @return integer?
local function engineFrame()
    local getFrame = rawget(_G, "get_frame")
    if type(getFrame) ~= "function" then
        return nil
    end
    local ok, f = pcall(getFrame)
    if ok and type(f) == "number" then
        return math.floor(f)
    end
    return nil
end

--- Is a rollback replay running?
--- @return boolean
local function timersReplaying()
    local rb = rawget(_G, "Rollback")
    return type(rb) == "table" and rb.resimulating == true
end

--- What a global timer counts by: the engine's frame -- or in a replay, the one the
--- first play was on for the frame being played again, the counter standing still.
--- @return integer?
local function timerFrame()
    if hostedTimers.virtual ~= nil and timersReplaying() then
        return hostedTimers.virtual
    end
    return engineFrame()
end

--- What a level timer counts by.
--- @return integer
local function timeLevel()
    local ok, t = pcall(function()
        return tonumber(get_local_state().time_level)
    end)
    if ok and t ~= nil then
        return math.floor(t)
    end
    return 0
end

--- A frame count the engine would take as one (it converts to an int), or nil: then
--- the call goes to the engine as it is, and does whatever it does there.
--- @param frames any
--- @return integer?
local function timerFrames(frames)
    if type(frames) ~= "number" or frames ~= frames or math.abs(frames) >= 2147483647 then
        return nil
    end
    if frames >= 0 then
        return math.floor(frames)
    end
    return math.ceil(frames)
end

--- @param list table
--- @return integer[] # its ids, in the order they were set
local function timerOrder(list)
    local ids = {}
    for id in pairs(list) do
        ids[#ids + 1] = id
    end
    table.sort(ids)
    return ids
end

--- The bottom of a hosted timer's run, as a frame of its own: what a bare
--- clear_callback() looks for on the stack (timersOwnClear). Never a tail call.
--- @param t table
--- @return any
local function timerBoundary(t)
    local r = t.fn()
    return r
end

--- Run one timer's callback (the mod's, through Callbacks.hosted). A bare
--- clear_callback() made by it clears it.
--- @param t table
--- @return boolean ok, any result
local function runHostedTimer(t)
    local outer = hostedTimers.running
    hostedTimers.running = t
    local ok, r = pcall(timerBoundary, t)
    hostedTimers.running = outer
    return ok, r
end

--- @param t table
local function forgetTimer(t)
    t.cleared = true
    -- only this one: a rollback's restore may have put another under its id
    if hostedTimers.level[t.id] == t then
        hostedTimers.level[t.id] = nil
    end
    if hostedTimers.global[t.id] == t then
        hostedTimers.global[t.id] = nil
    end
end

--- Every level timer that is due, in the order the mod set them, as the engine runs
--- its own: after every script callback of the update. `fromEngine` false: the frame
--- is one a replay plays again (rollback.lua), at that frame's turn.
--- @param fromEngine boolean
local function dispatchLevelTimers(fromEngine)
    if fromEngine then
        if timersReplaying() then
            return -- the replay runs it, at the replayed frame's turn
        end
        local frame = engineFrame()
        hostedTimers.levelRanAt = frame
        local skip = hostedTimers.levelSkip
        hostedTimers.levelSkip = nil
        if skip ~= nil and skip == frame then
            return -- run already, by the replay that ended in this frame
        end
    end
    if next(hostedTimers.level) == nil then
        return
    end
    local now = timeLevel()
    local raised = nil
    -- Nobody here finds the world stopped by this one player's pause menu (InputSync.ownMenu), whose flag is up again by
    -- now: their turn is behind all callbacks.
    local menu = rawget(_G, "InputSync") ~= nil and InputSync.ownMenu or nil
    if menu ~= nil then
        menu.hide()
    end
    for _, id in ipairs(timerOrder(hostedTimers.level)) do
        local t = hostedTimers.level[id]
        if t ~= nil and not t.cleared then
            if t.interval then
                if now >= t.lastRan + t.frames then
                    local ok, keep = runHostedTimer(t)
                    t.lastRan = now
                    if not ok then
                        raised = raised or keep
                    elseif keep == false then
                        forgetTimer(t)
                    end
                end
            elseif now >= t.due then
                forgetTimer(t) -- gone after one try, as the engine's is
                local ok, err = runHostedTimer(t)
                if not ok then
                    raised = raised or err
                end
            end
        end
    end
    if menu ~= nil then
        menu.show()
    end
    if raised ~= nil and fromEngine then
        error(raised, 0) -- for the engine to report, as it reported the mod's own timer's
    end
end

--- One step of a global timer: the frames the world moved since its last step are
--- counted -- one the gate held is not -- and when they reach `frames` its callback
--- runs. What a hosted global timer has done since dev78, with its state kept here,
--- where a rollback can keep it too.
---
--- The engine's own counts its frame counter, which moves on a frame the lockstep gate
--- holds: room VOYY's profile counted ~40 more GAMEFRAMEs than POST_UPDATEs per ten
--- seconds of 4-2 on the machine that stalled, so a mod's global timer came due
--- earlier, in simulated time, on the machine that stalled more. With nothing held --
--- every frame in solo -- this fires where the engine's would: an interval at once and
--- then every `frames`, a timeout once after `frames`.
--- @param t table
--- @return boolean? ok, any err # nil: its callback did not run
local function stepGlobal(t)
    local now = timerFrame()
    -- one of `frames` > 0 the engine called once a frame its counter moved, and one of
    -- none at all on every update; a new one at the first chance either way
    if t.frames > 0 and not t.fresh and now ~= nil and now == t.seen then
        return nil
    end
    t.fresh = false
    local moved = 1
    if now ~= nil and t.seen ~= nil then
        moved = now - t.seen
    end
    if now ~= nil then
        t.seen = now
    end
    if gateHeld() then
        return nil -- a frame the world did not move: not counted, and still running
    end
    if moved > 0 then
        t.counted = t.counted + moved
    end
    if not t.due and t.counted < t.frames then
        return nil
    end
    t.due = false
    t.counted = 0
    if t.once then
        forgetTimer(t) -- gone after one try, as the engine's is
        return runHostedTimer(t)
    end
    local ok, keep = runHostedTimer(t)
    if ok and keep == false then
        forgetTimer(t) -- an interval that returns false ends, as it would unhosted
    end
    return ok, keep
end

--- Every global timer, a step each, in the order the mod set them, as the engine runs
--- its own: before the script callbacks of the update. `fromEngine` false: a replayed
--- frame's (rollback.lua).
--- @param fromEngine boolean
local function dispatchGlobalTimers(fromEngine)
    if fromEngine then
        if timersReplaying() then
            return -- the replay runs it, at the replayed frame's turn
        end
        local frame = engineFrame()
        hostedTimers.globalRanAt = frame
        local skip = hostedTimers.globalSkip
        hostedTimers.globalSkip = nil
        if skip ~= nil and skip == frame then
            return -- run already, by the replay that ended in this frame
        end
    end
    if next(hostedTimers.global) == nil then
        return
    end
    local raised = nil
    for _, id in ipairs(timerOrder(hostedTimers.global)) do
        local t = hostedTimers.global[id]
        if t ~= nil and not t.cleared then
            local ok, err = stepGlobal(t)
            if ok == false then
                raised = raised or err
            end
        end
    end
    if raised ~= nil and fromEngine then
        error(raised, 0)
    end
end

--- The engine's own clear_callback, for our dispatchers.
--- @param id integer?
local function clearDispatcher(id)
    local clear = rawget(_G, "clear_callback")
    if id ~= nil and type(clear) == "function" then
        pcall(clear, id)
    end
end

--- Each dispatcher is an engine timer, set when the first timer of its kind is: at
--- an interval of 0 frames, which the engine runs on every update -- for as long as
--- its counter is not behind where it last ran, which after a load it is (see
--- module.rearmTimers).
local function armLevelDispatcher()
    if hostedTimers.levelId ~= nil then
        return
    end
    local real = rawget(_G, "set_interval")
    if type(real) ~= "function" then
        return
    end
    local ok, id = pcall(real, function()
        dispatchLevelTimers(true)
    end, 0)
    if ok and type(id) == "number" then
        hostedTimers.levelId = id
        hostedTimers.levelRanAt = engineFrame()
    end
end

local function armGlobalDispatcher()
    if hostedTimers.globalId ~= nil then
        return
    end
    local real = rawget(_G, "set_global_interval")
    if type(real) ~= "function" then
        return
    end
    local ok, id = pcall(real, function()
        dispatchGlobalTimers(true)
    end, 0)
    if ok and type(id) == "number" then
        hostedTimers.globalId = id
        hostedTimers.globalRanAt = engineFrame()
    end
end

--- A timer the mod sets: ours, and its id, or nil for the engine to keep instead -- a
--- frame count the engine would not take as one, a level timer outside a room, or no
--- engine timer to run ours from.
--- @param name string    # the API the mod called
--- @param fn function    # its callback, through Callbacks.hosted
--- @param frames any
--- @param inRoom function
--- @return integer?
local function hostTimer(name, fn, frames, inRoom)
    local kind = HOSTED_TIMER_APIS[name]
    local n = timerFrames(frames)
    if kind == nil or n == nil then
        return nil
    end
    if kind == "level" then
        if not inRoom() then
            return nil
        end
        armLevelDispatcher()
        if hostedTimers.levelId == nil then
            return nil
        end
    else
        armGlobalDispatcher()
        if hostedTimers.globalId == nil then
            return nil
        end
    end
    local id = hostedTimers.nextId
    hostedTimers.nextId = id + 1
    if kind == "level" then
        local now = timeLevel()
        local t = { id = id, fn = fn, frames = n, interval = name == "set_interval" }
        if t.interval then
            t.lastRan = now
        else
            t.due = now + n
        end
        hostedTimers.level[id] = t
    else
        local once = name == "set_global_timeout"
        hostedTimers.global[id] = {
            id = id, fn = fn, frames = n, once = once, seen = timerFrame(), counted = 0,
            -- an interval runs on its first frame, as the engine's does
            due = not once, fresh = true,
        }
    end
    return id
end

--- Clear one of ours, by the id the mod was given. False: not one of ours.
--- @param id any
--- @return boolean
local function forgetHostedTimer(id)
    local t = hostedTimers.level[id] or hostedTimers.global[id]
    if t == nil then
        -- one that has fired, been cleared, or was set in frames a rollback took back:
        -- still ours, and the engine never had it
        return type(id) == "number" and id >= TIMER_ID_BASE
    end
    forgetTimer(t)
    return true
end

--- Was this bare clear_callback() made by the running timer itself, rather than by an
--- engine callback nested inside it (a spawn hook it set off)? Up from the caller, as
--- determinism.lua's clearIsEntrysOwn looks for its own boundary.
--- @return boolean
local function timersOwnClear()
    local dbg = rawget(_G, "debug")
    if type(dbg) ~= "table" or type(dbg.getinfo) ~= "function" then
        return true -- cannot look; the engine's "current callback" would be our dispatcher
    end
    local co = rawget(_G, "coroutine")
    if type(co) == "table" and type(co.running) == "function" then
        local _, isMain = co.running()
        if isMain == false then
            return true -- the engine calls back on the main thread only
        end
    end
    local getinfo = dbg.getinfo
    for depth = 2, 200 do
        local info = getinfo(depth, "fS")
        if type(info) ~= "table" then
            return false
        end
        if info.func == timerBoundary then
            return true
        end
        if info.what == "C" and info.func ~= pcall and info.func ~= xpcall then
            return false
        end
    end
    return false
end

--- A bare clear_callback() from inside one of the mod's timers clears that timer: the
--- engine is running our dispatcher, which is what its "current callback" would be.
--- @return boolean # it was one of ours, and it is cleared
function module.clearRunningTimer()
    local t = hostedTimers.running
    if t == nil or not timersOwnClear() then
        return false
    end
    forgetTimer(t)
    return true
end

--- A screen load (a tail of PRE_LOAD_SCREEN, after every callback of it): the engine
--- drops a script's level timers there, and ours go with them -- unless a callback
--- refused the load, or it is a load to or from the options, which the engine leaves
--- them through. The dispatcher goes too, and is set again by the next one the mod sets.
local function levelTimersEndWithScreen()
    if next(hostedTimers.level) == nil and hostedTimers.levelId == nil then
        return
    end
    local det = rawget(_G, "Determinism")
    if det ~= nil and type(det.passStopped) == "function" and det.passStopped(ON.PRE_LOAD_SCREEN) then
        return -- refused: the engine keeps them
    end
    local options = nil
    pcall(function()
        options = SCREEN.OPTIONS
    end)
    if options == nil then
        pcall(function()
            options = ON.OPTIONS
        end)
    end
    local okS, st = pcall(get_local_state)
    if options ~= nil and okS and st ~= nil then
        local okN, through = pcall(function()
            return st.screen_next == options or st.screen == options
        end)
        if okN and through then
            return
        end
    end
    for _, t in pairs(hostedTimers.level) do
        t.cleared = true
    end
    hostedTimers.level = {}
    clearDispatcher(hostedTimers.levelId)
    hostedTimers.levelId = nil
end

--- A floor of a run begins, at the same moment on every game (EventSync.onGateEngaged). A global
--- interval counts from where the mod has set it: as it was loaded, in the camp, some floors ago. That
--- is another number of frames on each game by now, and between two floors each counts on for as long as
--- it is there. So what a mod does every 35 frames came at other frames on each (dev139). From here on it
--- comes whenever `get_frame()` is a multiple of its frames, also on the game of who has just come in.
---   One that was set since this floor was about to be built counts from there, as it would by itself. Nearly
--- always every game has set it at the same moment then. (One that only some of them set there comes at the
--- others' moments from the next floor on.) And a global timeout is left alone: it comes once, and nobody can say
--- where the others' is.
--- @param count integer # what `get_frame()` says to the mods, or any other number that every game of the run has now
function module.timersGoBy(count)
    local ofFloor = hostedTimers.ofFloor or hostedTimers.nextId
    hostedTimers.ofFloor = nil
    for id, t in pairs(hostedTimers.global) do
        if id < ofFloor and not t.once and t.frames > 1 then
            t.counted = count % t.frames
        end
    end
end

--- Set both dispatchers again: an engine timer waits until its counter is back where
--- it last ran, and a load takes the counters back (rollback.lua, after every replay).
function module.rearmTimers()
    clearDispatcher(hostedTimers.levelId)
    clearDispatcher(hostedTimers.globalId)
    hostedTimers.levelId, hostedTimers.globalId = nil, nil
    if next(hostedTimers.level) ~= nil then
        armLevelDispatcher()
    end
    if next(hostedTimers.global) ~= nil then
        armGlobalDispatcher()
    end
end

--- Every frame the world moves: a dispatcher that has not run for frames on end has
--- been dropped, or waits for a counter a load took back. Set it again.
local function timersWatchdog()
    if timersReplaying() then
        return
    end
    local now = engineFrame()
    if now == nil then
        return
    end
    local function stale(ranAt)
        return ranAt == nil or math.abs(now - ranAt) > 2
    end
    if hostedTimers.levelId ~= nil and next(hostedTimers.level) ~= nil and stale(hostedTimers.levelRanAt) then
        clearDispatcher(hostedTimers.levelId)
        hostedTimers.levelId = nil
        armLevelDispatcher()
    end
    if hostedTimers.globalId ~= nil and next(hostedTimers.global) ~= nil and stale(hostedTimers.globalRanAt) then
        clearDispatcher(hostedTimers.globalId)
        hostedTimers.globalId = nil
        armGlobalDispatcher()
    end
end

--- A rollback replay begins (rollback.lua), on the world just loaded: the global
--- timers count its frames from the engine frame that world was kept on.
function module.beginReplayTimers()
    hostedTimers.virtual = engineFrame()
    hostedTimers.levelSkip, hostedTimers.globalSkip = nil, nil
end

--- The replay is about to simulate its next frame: one engine frame on, as it was the
--- first time through. The engine counts none while a screen fades, nor in the ankh's scene.
function module.replayFrameTimers()
    if hostedTimers.virtual ~= nil and (tonumber(get_local_state().pause) or 0) & 0x22 == 0 then
        hostedTimers.virtual = hostedTimers.virtual + 1
    end
end

--- A replayed frame's global timers, after its POST_UPDATE, where the engine runs them.
function module.replayGlobalTimers()
    dispatchGlobalTimers(false)
end

--- ...and its level timers, after its GAMEFRAME.
function module.replayLevelTimers()
    dispatchLevelTimers(false)
end

--- The replay is over. `rebase`: the world is the replayed one, on the engine frame the
--- load put back, and the global timers count on from that. `ranLast`: the replay ran
--- the timers of the frame the game is on itself, so the engine's update now does not.
--- @param rebase boolean
--- @param ranLast boolean
function module.endReplayTimers(rebase, ranLast)
    local now = engineFrame()
    if rebase then
        for _, t in pairs(hostedTimers.global) do
            t.seen = now
        end
    end
    hostedTimers.virtual = nil
    module.rearmTimers()
    if ranLast then
        hostedTimers.levelSkip, hostedTimers.globalSkip = now, now
    else
        hostedTimers.levelSkip, hostedTimers.globalSkip = nil, nil
    end
end

--- What a rollback keeps of the hosted timers: every one, as plain data (its callback by
--- reference), and the next id, so a timer the replayed frames set gets back the id it
--- had the first time through. When a global one last counted is kept as how many frames ago
--- that was: a save can be made in a replay too, where they go by a count of their own and the
--- engine's, which is in the save, stands still (dev138: they came a frame late after a load of
--- such a one).
--- @return table
function module.timersCapture()
    local level, global = {}, {}
    local now = timerFrame()
    for id, t in pairs(hostedTimers.level) do
        level[id] = { fn = t.fn, frames = t.frames, interval = t.interval, due = t.due,
            lastRan = t.lastRan }
    end
    for id, t in pairs(hostedTimers.global) do
        global[id] = { fn = t.fn, frames = t.frames, once = t.once,
            ago = now ~= nil and t.seen ~= nil and now - t.seen or nil,
            counted = t.counted, due = t.due, fresh = t.fresh }
    end
    return { level = level, global = global, nextId = hostedTimers.nextId }
end

--- @param s table?
function module.timersRestore(s)
    if type(s) ~= "table" then
        return
    end
    local level, global = {}, {}
    local now = engineFrame() -- (as the load has put it back)
    for id, c in pairs(s.level or {}) do
        level[id] = { id = id, fn = c.fn, frames = c.frames, interval = c.interval, due = c.due,
            lastRan = c.lastRan }
    end
    for id, c in pairs(s.global or {}) do
        global[id] = { id = id, fn = c.fn, frames = c.frames, once = c.once,
            seen = now ~= nil and c.ago ~= nil and now - c.ago or nil,
            counted = c.counted, due = c.due, fresh = c.fresh }
    end
    for _, t in pairs(hostedTimers.level) do
        t.cleared = true
    end
    for _, t in pairs(hostedTimers.global) do
        t.cleared = true
    end
    hostedTimers.level, hostedTimers.global = level, global
    hostedTimers.nextId = math.tointeger(s.nextId) or hostedTimers.nextId
    if next(level) ~= nil then
        armLevelDispatcher()
    end
    if next(global) ~= nil then
        armGlobalDispatcher()
    end
end

--- How many hosted timers are waiting, by kind (the tests', and the floor block's).
--- @return integer level, integer global
function module.hostedTimerCount()
    local nl, ng = 0, 0
    for _ in pairs(hostedTimers.level) do
        nl = nl + 1
    end
    for _ in pairs(hostedTimers.global) do
        ng = ng + 1
    end
    return nl, ng
end

-- Ours, after every hosted callback of the screen load (determinism.lua's ordered
-- pass); before every one of a floor that is about to be built; and the watchdog, on every
-- frame the world moves.
pcall(function()
    local det = rawget(_G, "Determinism")
    if ON ~= nil and ON.PRE_LOAD_SCREEN ~= nil then
        if det ~= nil and type(det.tail) == "function" then
            det.tail(ON.PRE_LOAD_SCREEN, "modHost:levelTimers", levelTimersEndWithScreen)
        else
            set_callback(levelTimersEndWithScreen, ON.PRE_LOAD_SCREEN)
        end
    end
    if ON ~= nil and ON.PRE_LEVEL_GENERATION ~= nil and det ~= nil and type(det.head) == "function" then
        det.head(ON.PRE_LEVEL_GENERATION, "modHost:globalTimers", function()
            hostedTimers.ofFloor = hostedTimers.nextId
        end)
    end
    if ON ~= nil and ON.POST_UPDATE ~= nil then
        set_callback(timersWatchdog, ON.POST_UPDATE)
    end
end)

-- ----------------------------------------------------------- hosted registrations across a load
--
-- What a hosted mod registers with the engine, and its own Lua state, are put back by
-- every load as they were at its save (dev103; its Lua state in hostedState.lua).
--
-- Overlunky keeps a script's callbacks -- set_callback, the spawn and tile-code
-- callbacks -- in maps outside the game's heap, like its timers (dev99) and its entity
-- hooks (dev102). After a load back over a stretch:
--   * one the mod registered in the stretch is still there when the replay registers
--     it again: it runs from the frame the replay starts on, and twice from where the
--     first play registered it -- and after a drill has gone home, on that machine,
--     for good;
--   * one the mod cleared in the stretch is gone for the frames of the replay before
--     the one that cleared it.
-- So each one goes to the engine through a gate of ours, and while a load may still go
-- back to a save, a clear only shuts the gate: the engine keeps the registration, and
-- calls it, and it does nothing. At every save the ones open go with it; at every load
-- the ones that save had open are opened again, and every other shut. One shut and in
-- no save a load can still go back to is cleared with the engine for good (sweep).
-- Nothing of any mod is named here. Timers are ours already (hosted timers, above),
-- entity hooks are entityHooks.lua's; a sound callback (another thread), a console
-- command, a screen's render callback and the instagib hook are left as they were.

--- The registration APIs a load puts back as they were.
local LEDGER_APIS = {
    set_callback = true,
    set_pre_tile_code_callback = true,
    set_post_tile_code_callback = true,
    set_pre_entity_spawn = true,
    set_post_entity_spawn = true,
}

local hostedRegs = {}  -- engine id -> { id, api, on, owned }: every one the engine has
local regsOff = 0      -- how many of them are shut
local regsVersion = 0  -- moves on whenever one opens, shuts, comes or goes
local regsOnSet, regsOnAt = nil, -1 -- the open ones' ids as of regsVersion
-- the registration whose callback the engine is running now; false: a hosted
-- callback not in the ledger
local runningReg = nil
-- every capture a load may still go back to (a checkpoint's, a drill's home)
local regCaptures = setmetatable({}, { __mode = "k" })
-- the mod's own functions behind every registration of ours: where its Lua state is
-- reached from (stateRoots)
local hostedFns = setmetatable({}, { __mode = "k" })
-- each live sandbox (not the inert spike's): its pack
local liveEnvs = setmetatable({}, { __mode = "k" })
local realClear = nil  -- the engine's clear_callback, for a sweep

-- shut: by the mod's own clears; loadShut, loadOpened: by loads; swept: cleared for good
module.regStats = { shut = 0, loadShut = 0, loadOpened = 0, swept = 0 }

--- Are the hosted mods' registrations and Lua state kept across loads? Not with the
--- wrapper off (mo_nowrap), which the gate goes in with, nor with `luastate=0`.
--- @return boolean
local function stateKept()
    local hs = rawget(_G, "HostedState")
    if type(hs) ~= "table" or not hs.enabled then
        return false
    end
    return not module.wrapDisabled()
end
module.stateKept = stateKept

--- The mod's own function, past the wrappers it came through (determinism's).
--- @param fn any
--- @return any
local function ownFunction(fn)
    local det = rawget(_G, "Determinism")
    if det ~= nil and type(det.innerOf) == "table" then
        return det.innerOf[fn] or fn
    end
    return fn
end

--- @param fn any
local function noteHostedFn(fn)
    local own = ownFunction(fn)
    if type(own) == "function" then
        hostedFns[own] = true
    end
end

--- The bottom of a gated callback's run, a frame of its own (never a tail call): what
--- a bare clear_callback() looks for on the stack (regOwnClear).
local function regBoundary(fn, ...)
    local value = fn(...)
    return value
end

--- @return any
local function leaveReg(outer, ok, value)
    runningReg = outer
    if not ok then
        error(value, 0)
    end
    return value
end

--- What the engine is handed for a hosted callback: `fn` while `reg` is open, nothing
--- once it is shut. `reg` false: not in the ledger, only known to be running.
--- @param reg table|false
--- @param fn function
--- @return function
local function gated(reg, fn)
    return function(...)
        if reg and not reg.on then
            return nil
        end
        local outer = runningReg
        runningReg = reg
        return leaveReg(outer, pcall(regBoundary, fn, ...))
    end
end

--- A hosted ON.USER_DATA callback: the engine runs it on every change to an entity's
--- user_data, and a load putting one back as its save had it (entityHooks.lua,
--- "user_data across a load") is no change of the mod's making. It does not run for
--- that.
--- @param fn function
--- @return function
local function notForARestoredUserData(fn)
    return function(...)
        local eh = rawget(_G, "EntityHooks")
        if type(eh) == "table" and eh.dataRestoring == true then
            return nil
        end
        return fn(...)
    end
end

--- Was this bare clear_callback() made by the running gated callback itself, rather
--- than by an engine callback nested inside it? Up from the caller to its boundary,
--- as timersOwnClear and determinism.lua's clearIsEntrysOwn look.
--- @return boolean
local function regOwnClear()
    local dbg = rawget(_G, "debug")
    if type(dbg) ~= "table" or type(dbg.getinfo) ~= "function" then
        return false
    end
    local getinfo = dbg.getinfo
    for depth = 2, 400 do
        local info = getinfo(depth, "fS")
        if type(info) ~= "table" then
            return false
        end
        if info.func == regBoundary then
            return true
        end
        if info.what == "C" and info.func ~= pcall and info.func ~= xpcall then
            return false
        end
    end
    return false
end

--- A registration the engine has handed the mod an id for.
--- @param reg table
--- @param id integer
local function ledgerAdd(reg, id)
    reg.id = id
    hostedRegs[id] = reg
    regsVersion = regsVersion + 1
end

--- An ordered entry of the mod's whose registration the engine is clearing for good:
--- no load lists it again (determinism.lua).
--- @param id any
local function dropOrderedId(id)
    local det = rawget(_G, "Determinism")
    if det ~= nil and type(det.dropOrdered) == "function" then
        pcall(det.dropOrdered, id)
    end
end

--- Gone for good: cleared with the engine (or about to be).
--- @param reg table
local function ledgerDrop(reg)
    if hostedRegs[reg.id] ~= reg then
        return
    end
    hostedRegs[reg.id] = nil
    if not reg.on then
        regsOff = regsOff - 1
    end
    regsVersion = regsVersion + 1
    if reg.owned ~= nil then
        reg.owned[reg.id] = false
    end
    module.spawnWatch[reg.id] = nil
    dropOrderedId(reg.id)
end

--- @param reg table
--- @param on boolean
local function setReg(reg, on)
    if reg.on == on then
        return
    end
    reg.on = on
    regsOff = regsOff + (on and -1 or 1)
    regsVersion = regsVersion + 1
end

--- May a load still go back to a moment this registration was open in? Only then is
--- a clear a shut gate rather than the engine's.
--- @return boolean
local function regsRestorable()
    return next(regCaptures) ~= nil
end

--- Clear with the engine, for good, every shut registration no save a load can still
--- go back to has open. In id order, so it is the same on every machine that shut
--- the same ones.
local function sweepRegs()
    if regsOff <= 0 then
        return
    end
    local needed, sets = {}, {}
    for cap in next, regCaptures do
        local on = cap.on
        if type(on) == "table" and not sets[on] then
            sets[on] = true
            for id in next, on do
                needed[id] = true
            end
        end
    end
    local gone = {}
    for id, reg in next, hostedRegs do
        if not reg.on and not needed[id] then
            gone[#gone + 1] = reg
        end
    end
    table.sort(gone, function(a, b) return a.id < b.id end)
    for _, reg in ipairs(gone) do
        ledgerDrop(reg)
        if realClear ~= nil then
            pcall(realClear, reg.id)
        end
        module.regStats.swept = module.regStats.swept + 1
    end
end

--- A clear the mod asked for, of a registration in the ledger: the gate shut while a
--- load may still want it open, else gone. True: dealt with here, the engine keeps it.
--- @param reg table
--- @return boolean
local function shutReg(reg)
    if not stateKept() or not regsRestorable() then
        ledgerDrop(reg)
        return false
    end
    if reg.on then
        setReg(reg, false)
        module.regStats.shut = module.regStats.shut + 1
    end
    return true
end

--- A bare clear_callback() inside a gated callback of the mod's, made by it: that
--- registration's, handled as one by its id. nil: not one of these.
--- @return boolean?
local function shutRunningReg()
    local reg = runningReg
    if type(reg) ~= "table" or hostedRegs[reg.id] ~= reg or not regOwnClear() then
        return nil
    end
    if shutReg(reg) then
        return true
    end
    return false
end

--- What a rollback keeps of the hosted registrations: the open ones, and which of the
--- mod's callbacks the ordered passes have listed (determinism.lua). nil when they are
--- not kept.
--- @return table?
function module.callbacksCapture()
    if not stateKept() then
        return nil
    end
    if regsOnAt ~= regsVersion then
        local on = {}
        for id, reg in next, hostedRegs do
            if reg.on then
                on[id] = true
            end
        end
        regsOnSet, regsOnAt = on, regsVersion
    end
    local det = rawget(_G, "Determinism")
    local listed = nil
    if det ~= nil and type(det.orderedCapture) == "function" then
        local ok, l = pcall(det.orderedCapture)
        listed = ok and l or nil
    end
    local cap = { on = regsOnSet, listed = listed }
    regCaptures[cap] = true
    sweepRegs()
    return cap
end

--- A save no load will go back to now (rollback.lua, releaseAll): what it had open no
--- longer keeps a shut registration from being cleared for good. (Without this, the
--- garbage collector lets it go in its own time: the set is weak.)
--- @param cap table?
function module.callbacksRelease(cap)
    if type(cap) == "table" and regCaptures[cap] then
        regCaptures[cap] = nil
        sweepRegs()
    end
end

--- After a load: every registration the save had open, open; every other shut.
--- @param cap table?
function module.callbacksRestore(cap)
    if type(cap) ~= "table" or type(cap.on) ~= "table" then
        return
    end
    local on = cap.on
    for id, reg in next, hostedRegs do
        local should = on[id] == true
        if reg.on ~= should then
            setReg(reg, should)
            if should then
                module.regStats.loadOpened = module.regStats.loadOpened + 1
            else
                module.regStats.loadShut = module.regStats.loadShut + 1
            end
        end
    end
    local det = rawget(_G, "Determinism")
    if cap.listed ~= nil and det ~= nil and type(det.orderedRestore) == "function" then
        det.orderedRestore(cap.listed)
    end
    sweepRegs()
end

--- Is this registration of the mod's shut (cleared, while a load may want it back)?
--- @param id any
--- @return boolean
function module.regShut(id)
    local reg = hostedRegs[id]
    return reg ~= nil and not reg.on
end

--- How many registrations the ledger has, and how many are shut (the tests', the report's).
--- @return integer all, integer shut
function module.regCounts()
    local n = 0
    for _ in next, hostedRegs do
        n = n + 1
    end
    return n, regsOff
end

--- Where a hosted mod's Lua state is reached from (hostedState.lua): each live
--- sandbox's pack, the sandbox and the modules it required, and the mod's own
--- function behind every registration of ours.
--- @return table # { packs = string[], values = any[] }
function module.stateRoots()
    local packs, values = {}, {}
    for env, packDir in next, liveEnvs do
        packs[#packs + 1] = packDir
        values[#values + 1] = env
        local loaded = module.importedBy ~= nil and module.importedBy[env] or nil
        if type(loaded) == "table" then
            for _, slot in next, loaded do
                local v = type(slot) == "table" and rawget(slot, "value") or nil
                if type(v) == "table" or type(v) == "function" then
                    values[#values + 1] = v
                end
            end
        end
    end
    for fn in next, hostedFns do
        values[#values + 1] = fn
    end
    return { packs = packs, values = values }
end

-- ------------------------------------------------- the start of the game that a hosted mod has missed
--
-- A mod that Playlunky runs by itself is there from the start and hears of every screen: the logo, the intro, the prologue, the
-- title, the menu. We are what Playlunky calls an unsafe mod, which is off at every start of the game until the player ticks it, in
-- the main menu. So a hosted mod's callback for ON.LOGO never ran, whether there was a room or not.
--
-- The logo is the first screen of all, and there is nothing on it but the picture. So all that a mod can do there is to set itself
-- up. HDmod says there that Olmec stays in his first phase (`force_olmec_phase_0`), once for as long as the game runs. By itself the
-- game has him go into the second one below a height of 100, and HDmod's level has him at 99.5. So he was in it from the first moment
-- on (28 December 2026). The same went for the camera in its camp, and for the characters that are known to be unlocked.
--
-- So each of them hears of the logo as it comes in: once, and where it would have been, which is after the callbacks for ON.LOAD and
-- before those for the menu. The engine runs both in the update in which we start, one right after the other.
--
-- * Whatever is said there about where the game goes next does not count. A mod that skips the intro would take the player out of
--   the main menu.
-- * The other three screens are scenes. What a mod does there it does to what is on the screen, and that is gone. The log says who
--   has something for them.
-- * If the logo is still on the screen, it is the engine's to tell them.

local logo = {
    list = {},    -- the hosted mods' callbacks for it, in the order in which they were registered
    loads = 0,    -- how many of theirs for ON.LOAD have not run yet
    over = false, -- it has been told
    now = nil,    -- the one that is being told
    missed = {},  -- { mod, name of the event, how many, event }: what they have for the other three
}

-- Where the game goes next, as the engine's own `warp` and the scripts that skip the intro say it.
local GOING = { "screen_next", "world_next", "level_next", "theme_next", "world_start", "level_start", "theme_start", "quest_flags",
    "win_state", "loading", "pause", "fade_timer", "fade_length", "fade_delay" }

--- A hosted mod's callback for the logo is about to be registered.
--- @param mod string
--- @param fn function # what the engine is to get
--- @return function # ...and does get: if it runs that itself, nobody has to tell them
--- @return table entry # its `id`, `owned` and `reg` come later
function logo.note(mod, fn)
    local entry = { mod = mod, run = fn }
    if logo.over then
        return fn, entry
    end
    logo.list[#logo.list + 1] = entry
    return function(...)
        entry.heard = true
        return fn(...)
    end, entry
end

--- One for another screen that is over.
--- @param mod string
--- @param event any
function logo.noteEarly(mod, event)
    for _, early in ipairs(EARLY) do
        if event ~= nil and event == early.event then
            for _, one in ipairs(logo.missed) do
                if one.mod == mod and one.name == early.name then
                    one.count = one.count + 1
                    return
                end
            end
            logo.missed[#logo.missed + 1] = { mod = mod, name = early.name, count = 1, event = event }
        end
    end
end

--- A hosted mod's callback for ON.LOAD. The engine runs each of them once. The last of them is followed by the logo.
--- @param fn function
--- @return function
function logo.after(fn)
    if logo.over then
        return fn
    end
    logo.loads = logo.loads + 1
    local first = true
    return function(...)
        if not first then
            return fn(...)
        end
        first = false
        local got = table.pack(pcall(fn, ...))
        logo.loads = logo.loads - 1
        if logo.loads <= 0 then
            module.hearTheLogo()
        end
        if not got[1] then
            error(got[2], 0)
        end
        return table.unpack(got, 2, got.n)
    end
end

--- Is this bare clear_callback() made by the one that is being told? For the engine another callback is running.
--- @return integer? id
function logo.clearsItself()
    local one = logo.now
    if one ~= nil and one.reg == runningReg and regOwnClear() then
        return one.id
    end
    return nil
end

--- What it says in the log, one part for each mod.
--- @param list table[] # { mod, count, name }
--- @return string
local function perMod(list)
    local mods, order = {}, {}
    for _, one in ipairs(list) do
        if mods[one.mod] == nil then
            mods[one.mod] = {}
            order[#order + 1] = one.mod
        end
        table.insert(mods[one.mod], one.name ~= nil and one.count .. " for " .. one.name or tostring(one.count))
    end
    for i, mod in ipairs(order) do
        order[i] = mod .. ": " .. table.concat(mods[mod], ", ")
    end
    return table.concat(order, " | ")
end

--- Tell the hosted mods of the logo, those that have not heard of it. Once.
function module.hearTheLogo()
    local got, game = pcall(get_local_state)
    if logo.over or got and game ~= nil and game.screen == ON_LOGO then
        return
    end
    local list, told, going = logo.list, {}, {}
    logo.over, logo.list = true, {}
    for _, name in ipairs(GOING) do
        pcall(function() going[name] = game[name] end)
    end
    for _, one in ipairs(list) do
        -- (not one that has been cleared since, nor one of a mod that has stopped with an error)
        local there = one.id == nil or one.owned == nil or one.owned[one.id] == true
        if there and not one.heard and module.faults[one.mod] == nil then
            one.heard, logo.now = true, one
            local ok, err = pcall(regBoundary, one.run)
            logo.now = nil
            if not ok then
                errorf("mod host: %s raised an error in its callback for ON.LOGO: %s", one.mod, tostring(err))
            end
            if told[#told] ~= nil and told[#told].mod == one.mod then
                told[#told].count = told[#told].count + 1
            else
                told[#told + 1] = { mod = one.mod, count = 1 }
            end
        end
    end
    local back = {}
    for _, name in ipairs(GOING) do
        pcall(function()
            if going[name] ~= nil and game[name] ~= going[name] then
                game[name] = going[name]
                back[#back + 1] = name
            end
        end)
    end
    -- (the one that is there now, and those to come, are the engine's to tell them)
    local past, screen = {}, got and game ~= nil and tonumber(game.screen) or math.huge
    for _, one in ipairs(logo.missed) do
        past[#past + 1] = one.event < screen and one or nil
    end
    if DesyncLog ~= nil and DesyncLog.earlyEvent ~= nil then
        if #told > 0 then
            DesyncLog.earlyEvent("mod host: we start when the game's first screen is over. What the mods do there (ON.LOGO) is done now: %s", perMod(told))
        end
        if #back > 0 then
            DesyncLog.earlyEvent("mod host: ...and the game stays where it is, though one of them has said otherwise (%s)", table.concat(back, ", "))
        end
        if #past > 0 then
            DesyncLog.earlyEvent("mod host: these have something for screens that are over as well. That is not done: %s", perMod(past))
        end
    end
end

--- Every ticked mod is in (main.lua), and this is still the update in which we start.
function module.missedStart()
    if logo.loads <= 0 then
        module.hearTheLogo()
    end
    -- One that waits for its save hears of it right after that. This is for whoever has cleared that callback before it ran, and for a
    -- start that is so early that the logo is still there.
    local frames = 0
    if not logo.over and ON ~= nil and ON.GUIFRAME ~= nil then
        set_callback(function()
            frames = frames + 1
            if not logo.over and frames > 2 then
                module.hearTheLogo()
            end
        end, ON.GUIFRAME)
    end
end

-- ------------------------------------------------------------------ the sandbox

--- Build the environment a hosted mod runs in.
---
--- Writes land in the sandbox table, so the mod's globals (Sp25GameClass,
--- SP25_OPTIONS, CustomEntities, ...) never touch ours. Reads fall through to the
--- real `_G`, which is where the engine API lives. A read that finds nothing is
--- recorded rather than treated as an error, because mods legitimately probe for
--- optional globals — `POSTTILE_STARTBOOL ~= nil` is exactly that shape.
---
--- @param report ModHostReport
--- @param opts table? # { inert = boolean, overrides = table }
--- @return table
function module.newSandbox(report, opts)
    opts = opts or {}
    local inert = opts.inert ~= false -- inert unless explicitly told otherwise
    local env = {}

    -- Deliberately NOT a copy of _G. The mod gets its own table and reads what it
    -- does not define from the engine, so nothing it assigns can shadow ours.
    --
    -- rawget first, then an ordinary read. Until Playlunky's update of November 2026
    -- everything the engine gives a script was a field of the script's environment,
    -- and rawget found it. Since then `state` and `prng` are no fields: the
    -- environment has a metatable whose __index answers those two names, with the
    -- current heap's, afresh on every read (Overlunky's populate_lua_env: "make global
    -- state and prng always use local versions of the data"). rawget asks no
    -- metatable, so every hosted mod read nil for both, and 2.5 stopped at its first
    -- `state.` on every machine. The second read is what a script not hosted here
    -- does, and nothing of it is kept: the engine is asked again on every read, which
    -- is the point of its change. On an older Playlunky it finds what rawget found.
    local seen = {}
    setmetatable(env, {
        __index = function(_, key)
            local v = rawget(_G, key)
            if v == nil then
                v = _G[key]
            end
            if v == nil and not seen[key] then
                seen[key] = true
                report.missing[#report.missing + 1] = tostring(key)
            end
            return v
        end,
    })

    env._G = env -- a mod that reaches for _G should get its own, not ours

    -- `meta` has to be the mod's OWN table, and this is the one global where the
    -- sandbox's read-through leaks.
    --
    -- Both Playlunky idioms look the same from here and are not. `meta = { ... }`
    -- is a write, so it lands in the sandbox and never reaches us. `meta.name =
    -- "HDMod"` is a READ of `meta` -- which __index answers with the real _G.meta
    -- -- followed by a field write on that table, which mutates OURS in place.
    -- hdmod (main.lua:67-70) and crossoverlunky (main.lua:1-4) both use the second
    -- form, and the proof is in the log header: a session hosting crossoverlunky
    -- opens `=== Modded Online 1.0 ===`, which is crossoverlunky's version written
    -- over ours.
    --
    -- It is not cosmetic. netCore builds the lobby compatibility handshake out of
    -- these two fields (`helloMsg.mod = meta.name`, `helloMsg.modv = meta.version
    -- .. " + " .. loadOrderSignature()`), so a hosted mod rewriting them disables
    -- the check that stops two DIFFERENT Modded Online builds sharing a room --
    -- every build reports the hosted mod's version instead of its own. And the
    -- desync-log header, which is how every save and desync fix in this build has
    -- been verified, then names the wrong version.
    --
    -- Seeded with the pack name so a mod that reads `meta.name` before setting it
    -- gets something true rather than "Modded Online (loader build)".
    env.meta = { name = tostring(opts.packDir or "hosted mod") }

    -- Which callback ids this mod registered. Under Playlunky a script can only
    -- ever clear its own callbacks, because a script IS the unit of ownership.
    -- Hosting breaks that: the mod's callbacks and ours now live in one script, and
    -- `Hooks.unhookAll()` runs on every floor.
    --
    -- That is not hypothetical. It cost a two-machine run: our
    -- ON.POST_LEVEL_GENERATION handler stopped firing after the first floor (4 of 14
    -- brackets in the log, against 18 of 18 under the old injected payload), which
    -- is where the per-floor seed is captured. The seed was never published, the
    -- reliable event stream head-of-line stalled behind it, and both machines
    -- eventually froze on 1-4 waiting for inputs that were never going to arrive.
    --
    -- So the sandbox tracks what the mod owns and refuses the rest. A bare
    -- `clear_callback()` with no id is passed straight through: it means "clear the
    -- callback currently running", and the only callbacks running the mod's code are
    -- the mod's own.
    local owned = {} -- id -> true: the mod's; false: it was, and is cleared
    if not inert then
        -- a live sandbox: its mod's Lua state is kept across loads (stateRoots)
        liveEnvs[env] = tostring(opts.packDir or "?")
        if realClear == nil then
            realClear = rawget(_G, "clear_callback")
        end
    end

    -- A callback the engine cannot call is accepted at registration and fails every
    -- time it fires, as `attempt to call a number value` with an empty stack -- the
    -- engine called it, not Lua -- which is exactly what room FVJF's peer saw on 4-1,
    -- with nothing to say which registration it was. Named here, once per API.
    local nonCallableSaid = {}
    -- ...and one registered for an event that does not exist, which arrives as nil: an
    -- ON name the engine does not define. 2.5's Helpers2.gameFrame registers for
    -- `ON.GAME_FRAME`, where the engine's is ON.GAMEFRAME. Named once, with where.
    local noEventSaid = false

    -- What the lockstep needs of a hosted callback on its way to the engine (the
    -- gate's decision first, timers counted in frames the world moved): only where
    -- the determinism layer is in force, so mo_nodeterminism.on still runs the mod
    -- on the raw engine.
    local lockstepAware = opts.determinism ~= false and not module.determinismDisabled()
    -- ...and whether a level timer the mod sets now is ours: in a room, where a
    -- rollback can happen (see "hosted timers"). Asked when it is set; `active` is
    -- installed below, before the mod's code runs.
    local function timersInRoom()
        local active = opts.active
        if type(active) ~= "function" then
            return false
        end
        local ok, inRoom = pcall(active)
        return ok and inRoom == true
    end

    for _, name in ipairs(REGISTRATION_APIS) do
        if inert then
            env[name] = function(...)
                report.callbacks[#report.callbacks + 1] = {
                    api = name,
                    event = select(2, ...),
                }
                return #report.callbacks -- callbacks return an id; hand back a plausible one
            end
        else
            -- Live: forward to the engine, but keep the tally. Registration happens
            -- per floor as well as at load (2.5 tears down and reinstalls its hooks
            -- in newLevelHooks), so this count is how you tell a mod that registered
            -- once at boot from one that is actually running.
            local real = rawget(_G, name)
            -- `set_callback` is the one global we have replaced: Callbacks records
            -- every registration WE make so a cleared one can be revived. The mod's
            -- registrations must NOT go in that book -- reviving the mod's callbacks
            -- behind its back would undo its own teardown -- and they must run with
            -- our callback depth zeroed, so that a bare `clear_callback()` inside one
            -- still reaches the engine and still clears the mod's own.
            local hostedWrap = nil
            if name == "set_callback" and Callbacks ~= nil then
                real = Callbacks.rawSetCallback
                if not module.wrapDisabled() then
                    hostedWrap = Callbacks.hosted
                end
            elseif callbackIndex(name) ~= nil and Callbacks ~= nil and not module.wrapDisabled() then
                -- The timers and the spawn and tile-code hooks go through the same
                -- wrapper since dev77, for the same two reasons: the crash trace and
                -- the profile can name them (the FVJF crash trace could see only the
                -- mod's set_callback callbacks), and our depth is zero inside them --
                -- a spawn hook set off by a spawn of OURS used to run at our depth,
                -- where the mod's own bare clear_callback() in it was refused. The
                -- sound, console, screen and instagib callbacks since dev79.
                hostedWrap = Callbacks.hosted
            end
            -- Playlunky's option APIs take (id, label, long_desc, value). hdmod
            -- passes `nil` for long_desc, and a nil arriving where the binding
            -- wants a string is a native crash on some builds -- no Lua error, no
            -- log, nothing a pcall of ours can see. It costs nothing to hand over
            -- an empty string instead, and the option reads identically.
            local isOption = name:sub(1, 16) == "register_option_"
            local keepSounds = name == "set_vanilla_sound_callback" and module.keepsSounds()
            if type(real) == "function" then
                env[name] = function(...)
                    local event = select(2, ...)
                    if not report.loaded then -- (for `summarize`. A mod may set a timer in every frame of a level: dev135)
                        report.callbacks[#report.callbacks + 1] = {
                            api = name,
                            -- not the callback itself, where that is what comes second (a
                            -- console command, a render-screen or instagib hook): this list
                            -- must not keep every one of them alive
                            event = type(event) ~= "function" and event or nil,
                        }
                    end
                    tally[name] = (tally[name] or 0) + 1
                    -- named before the call, not after: if this is what kills the
                    -- process, the trace has to already say so
                    if module.onProgress ~= nil then
                        pcall(module.onProgress, name,
                            name .. " " .. textOf((select(1, ...))))
                    end
                    local first = ...
                    local cbAt = callbackIndex(name)
                    local cb = nil
                    if cbAt ~= nil then
                        cb = (select(cbAt, ...))
                    end
                    if cbAt ~= nil and not nonCallableSaid[name] and not callableValue(cb) then
                        nonCallableSaid[name] = true
                        local shown = {}
                        for i = 1, math.min(select("#", ...), 4) do
                            shown[i] = textOf((select(i, ...)))
                        end
                        errorf("mod host: %s passed a %s, not a function, as the callback"
                            .. " to %s(%s) -- the engine will raise \"attempt to call a"
                            .. " %s value\" each time it fires. Named once.",
                            tostring(opts.packDir or "the hosted mod"), type(cb), name,
                            table.concat(shown, ", "), type(cb))
                    end
                    if name == "set_callback" and event == nil and not noEventSaid then
                        noEventSaid = true
                        errorf("mod host: %s registered a callback (%s) for an event that"
                            .. " does not exist (nil) -- an ON name the engine does not"
                            .. " define, such as ON.GAME_FRAME for ON.GAMEFRAME. It will"
                            .. " not run when the mod means it to. Named once.",
                            tostring(opts.packDir or "the hosted mod"), definedAt(first))
                    end
                    -- Keep the mod's ON.LOAD handler. Because the mod runs in
                    -- OUR state, this is an ordinary Lua function we hold a
                    -- reference to -- which is what makes reloading its save
                    -- data mid-session possible at all (see reloadSaveData).
                    local saves = name == "set_callback" and type(first) == "function"
                        and event ~= nil and (event == ON_LOAD or event == ON_SAVE)
                    if saves then
                        local handlers = event == ON_LOAD and module.loadHandlers or module.saveHandlers
                        handlers[#handlers + 1] = { mod = opts.packDir, fn = first }
                    end
                    -- the pages that a mod gives the journal are fitted into what the game has built (see "a mod's own pages in the
                    -- journal"), with or without the wrapper
                    local givesPages = name == "set_callback" and journal.isPages(event) and callableValue(first)
                    -- (dev137) ...and what a mod does as the game starts is done although we come later
                    local forLogo = name == "set_callback" and ON_LOGO ~= nil and event == ON_LOGO and callableValue(first)
                    local missed = nil
                    if name == "set_callback" and not report.loaded then
                        logo.noteEarly(tostring(opts.packDir or "the hosted mod"), event)
                    end
                    local id
                    if keepSounds and callableValue(cb) then
                        noteHostedFn(cb)
                        id = module.keepSound(cb)
                    elseif hostedWrap ~= nil and cbAt ~= nil and cbAt > 1 and type(cb) == "function" then
                        -- the callback is not the first argument: put the wrapped one
                        -- back where it came from, everything else untouched. Labelled
                        -- with what comes first -- the sound, the command, the screen,
                        -- the player -- which is what tells two of them apart.
                        noteHostedFn(cb)
                        local args = table.pack(...)
                        local wrapped = hostedWrap(cb, name .. " " .. textOf(first),
                            OFF_THREAD[name] == true)
                        if OFF_THREAD[name] ~= true then
                            -- not in the ledger, but known to be running (shutRunningReg)
                            wrapped = gated(false, wrapped)
                        end
                        args[cbAt] = wrapped
                        id = real(table.unpack(args, 1, args.n))
                    elseif hostedWrap ~= nil and type(first) == "function" then
                        noteHostedFn(first)
                        local fn = hostedWrap(first, registrationLabel(name, event))
                        if lockstepAware and HOSTED_TIMER_APIS[name] ~= nil then
                            -- ours, not the engine's (see "hosted timers"); nil when
                            -- it is the engine's to keep after all
                            id = hostTimer(name, fn, event, timersInRoom)
                        end
                        if id == nil then
                            if lockstepAware and name == "set_callback" then
                                fn = gateFirstFor(fn, event)
                            end
                            if name == "set_callback" and event ~= nil
                                and event == ON_USER_DATA then
                                fn = notForARestoredUserData(fn)
                            elseif saves then
                                fn = withOwnSave(fn, event, opts.packDir)
                                if event == ON_LOAD then
                                    fn = logo.after(fn)
                                end
                            elseif givesPages then
                                fn = journal.fitted(fn, tostring(opts.packDir or "the hosted mod"))
                            end
                            -- through a gate of ours, which a load opens and shuts (see
                            -- "hosted registrations across a load")
                            local reg = LEDGER_APIS[name] and { on = true, api = name, owned = owned }
                                or false
                            fn = gated(reg, fn)
                            if forLogo then
                                fn, missed = logo.note(tostring(opts.packDir or "the hosted mod"), fn)
                                missed.reg = reg
                            end
                            -- every argument after the callback, as before: the spawn
                            -- hooks take a mask and any number of entity types
                            id = real(fn, select(2, ...))
                            if reg and type(id) == "number" then
                                ledgerAdd(reg, id)
                            end
                            if name == "set_post_entity_spawn" and type(id) == "number" then
                                pcall(watchSpawns, id, select(3, ...))
                            end
                        end
                    elseif isOption then
                        id = real(withOptionStrings(...))
                    elseif saves then -- (the wrapper is off)
                        local fn = withOwnSave(first, event, opts.packDir)
                        id = real(event == ON_LOAD and logo.after(fn) or fn, select(2, ...))
                    elseif forLogo then -- (likewise)
                        local fn = nil
                        fn, missed = logo.note(tostring(opts.packDir or "the hosted mod"), first)
                        id = real(fn, select(2, ...))
                    elseif givesPages then -- (the wrapper is off, or it is a table that can be called)
                        id = real(journal.fitted(first, tostring(opts.packDir or "the hosted mod")), select(2, ...))
                    else
                        id = real(...)
                    end
                    if type(id) == "number" and not NOT_A_CALLBACK_ID[name] then
                        owned[id] = true
                    end
                    if missed ~= nil then
                        missed.id, missed.owned = id, owned
                    end
                    return id
                end
            end
        end
    end

    for _, name in ipairs(TEARDOWN_APIS) do
        local real = rawget(_G, name)
        if type(real) == "function" then
            env[name] = function(id, ...)
                -- An id that cannot exist is a no-op, not a refusal. hdmod clears
                -- `-1`, its stand-in for "no callback", and the engine ignores it.
                -- Refusing it changes nothing but did put an alarming ERROR line in
                -- the log at the exact moment of an unrelated crash.
                if type(id) == "number" and id <= 0 then
                    return nil
                end
                if id == nil and name == "clear_callback" then
                    id = logo.clearsItself() -- (or nil, as before)
                end
                if id == nil then
                    -- "clear whichever callback is running right now". The comment
                    -- that used to sit here said "which is the mod's". That was true
                    -- under the shim, where the mod was a separate script with a
                    -- separate id space. Hosted, it shares ours, and if one of OUR
                    -- callbacks is on the stack this call destroys it: that is how a
                    -- single floor transition took out the network tick, the lockstep
                    -- gate and the floor digest at once and left the two machines on
                    -- different floors. 2.5 makes 38 of these calls.
                    --
                    -- Inside the mod's own callbacks our depth is zero (see
                    -- Callbacks.hosted), so the mod's own bare clears are unaffected.
                    -- ...inside one of the entity hooks we watch (entityHooks.lua): the
                    -- engine's current callback is that hook whatever is on our stack --
                    -- in a replay every hook runs inside our tail, where the depth check
                    -- below refused what the first play let through (dev102)
                    local eh = rawget(_G, "EntityHooks")
                    if name == "clear_callback" and eh ~= nil and eh.installed
                        and type(eh.clearRunning) == "function" and eh.clearRunning() then
                        return real()
                    end
                    -- ...inside one of the mod's timers, which the engine does not
                    -- run: our dispatcher is its "current callback" (see "hosted
                    -- timers"), and the timer is what the mod means
                    if name == "clear_callback" and module.clearRunningTimer() then
                        return nil
                    end
                    if Callbacks ~= nil and Callbacks.depth() > 0 then
                        refusedBare = refusedBare + 1
                        report.refusedBare = (report.refusedBare or 0) + 1
                        if report.refusedBare == 1 then
                            errorf("mod host: refused a bare %s() raised while one of"
                                .. " Modded Online's own callbacks was running -- it"
                                .. " would have cleared ours, not the mod's", name)
                        end
                        return nil
                    end
                    -- ...inside one of its gated callbacks, by that callback: shut while
                    -- a load may still want it (see "hosted registrations across a load"),
                    -- else out of the ledger and the engine's to clear, as always
                    if name == "clear_callback" and shutRunningReg() == true then
                        return nil
                    end
                    return real()
                end
                if owned[id] and name == "clear_callback" and forgetHostedTimer(id) then
                    return nil -- one of its timers, which the engine never had. It stays the mod's: a load can bring it back
                end
                if owned[id] then
                    local reg = hostedRegs[id]
                    if reg ~= nil then
                        if name == "clear_callback" and shutReg(reg) then
                            return nil -- shut, and the engine keeps it while a load may want it
                        end
                        ledgerDrop(reg)
                    else
                        dropOrderedId(id) -- not in the ledger (the wrapper off): gone all the same
                    end
                    owned[id] = false
                    module.spawnWatch[id] = nil
                    if name == "clear_vanilla_sound_callback" and module.keptSounds.held[id] ~= nil then
                        module.keptSounds.held[id] = nil
                        return nil -- kept from the engine
                    end
                    return real(id, ...)
                end
                if owned[id] == false then
                    return nil -- cleared already: the engine does nothing for that either
                end
                report.refused = (report.refused or 0) + 1
                if report.refused == 1 and DesyncLog ~= nil and DesyncLog.earlyEvent ~= nil then
                    -- once: a mod that tears down on every floor would say this
                    -- hundreds of times, and the first one is the informative one. In the
                    -- log alone: nothing of the mod's or of ours is lost by it, and room
                    -- SDKY's players had it on their screens as an error (dev121)
                    local dbg = rawget(_G, "debug")
                    local info = type(dbg) == "table" and type(dbg.getinfo) == "function"
                        and dbg.getinfo(2, "Sl") or {}
                    DesyncLog.earlyEvent("mod host: left callback %s alone, which the hosted mod asked to"
                        .. " clear and did not register through us (%s:%s)", tostring(id),
                        tostring(info.short_src or "?"), tostring(info.currentline or "?"))
                end
                return nil
            end
        end
    end

    -- `define_texture` is the one engine call known to take the process down.
    --
    -- Overlunky resolves a relative `texture_path` against the pack root of the
    -- script that asks -- and hosted, that is OURS, not the mod's. If the file is
    -- not there the call dies in native code: no Lua error, no log line, nothing a
    -- pcall can catch. A boot trace ending inside `feats.lua`, whose only load-time
    -- act is `define_texture("res/locked_feat.png")`, is what led here.
    --
    -- So: check first, and refuse rather than crash. -1 is the value hdmod itself
    -- initialises its texture handles to, so a mod that reads one back gets
    -- something it already understands as "none".
    local realDefineTexture = rawget(_G, "define_texture")
    if not inert and type(realDefineTexture) == "function" then
        env.define_texture = function(tdef, ...)
            local texturePath = nil
            pcall(function()
                texturePath = tdef.texture_path
            end)
            if module.onProgress ~= nil then
                pcall(module.onProgress, "define_texture",
                    "define_texture " .. tostring(texturePath))
            end
            -- If the last boot died on THIS call, do not make it again.
            --
            -- A native crash cannot be caught, only avoided. The boot trace records
            -- each call before it is made, so the previous run's last line names
            -- the one that did not return -- and a mod missing one texture is a
            -- great deal better than a game that will not start.
            if module.texturesDisabled() then
                -- SKIPPED on purpose, which is not the same as missing. Filing these
                -- as "not found -- assets not linked in" sent the last diagnosis
                -- chasing an asset problem that did not exist: every one of them was
                -- present, hard-linked, and reported absent by this line.
                report.skippedTextures[#report.skippedTextures + 1] =
                    tostring(texturePath)
                if #report.missingTextures == 1 then
                    errorf("mod host: not defining %s's textures. A define_texture call"
                        .. " has crashed this machine before, so none are attempted --"
                        .. " the mod runs with vanilla sprites and everything else"
                        .. " intact. Delete mo_fatal_calls.txt in this pack to try"
                        .. " again.", tostring(opts.packDir or "the hosted mod"))
                end
                return -1
            end

            -- absolute paths are the engine's business, not ours
            if type(texturePath) == "string" and texturePath ~= ""
                and texturePath:match("^%a:") == nil then
                local probe = io.open(PackPath(texturePath), "rb")
                if probe == nil then
                    -- (dev135) One that the mod keeps anywhere else: packSetup.lua, "pictures from anywhere". Only the game is
                    -- told where it is. The mod's definition stays as the mod has written it.
                    local place, why = nil, nil
                    if PackSetup ~= nil and PackSetup.picture ~= nil then
                        place, why = PackSetup.picture(opts.packDir, texturePath)
                    end
                    if place ~= nil then
                        tdef.texture_path = place
                        local ok, texture = pcall(realDefineTexture, tdef, ...)
                        tdef.texture_path = texturePath
                        if not ok then
                            error(texture, 0)
                        end
                        return texture
                    elseif why ~= nil then
                        report.unusableTextures[#report.unusableTextures + 1] = texturePath .. " (" .. why .. ")"
                        return -1
                    end
                    report.missingTextures[#report.missingTextures + 1] = texturePath
                    if #report.missingTextures == 1 then
                        errorf("mod host: %s asked for the texture %s, which is not"
                            .. " at %s. Its assets are not linked into this pack, or"
                            .. " are linked to a different mod. Skipping it --"
                            .. " letting the call through crashes the game.",
                            tostring(opts.packDir or "the hosted mod"),
                            texturePath, PackPath(texturePath))
                    end
                    return -1
                end
                probe:close()
            end
            return realDefineTexture(tdef, ...)
        end
    end

    -- `show_journal`, so that it is known which page is being opened when a mod's pages are fitted into the game's list, and
    -- the game gets its own number for it.
    --
    -- Overlunky's show_journal (src/game_api/screen.cpp) ends with
    --     journal_ui->current_page = page; journal_ui->flipping_to_page = page;
    -- and NO check against how many pages the chapter actually has: one that is not there closes the game. That is AFTER the
    -- chapter has loaded, so its callback cannot read the page from the journal. Restored rather than cleared, so a
    -- show_journal from inside another one's callback does not erase the outer call's page.
    local realShowJournal = rawget(_G, "show_journal")
    if not inert and type(realShowJournal) == "function" then
        env.show_journal = function(chapter, page, ...)
            local outer, before = module.pendingJournalOpen, journal.state()
            module.pendingJournalOpen = { chapter = chapter, page = page }
            local ok, err = pcall(realShowJournal, chapter, page, ...)
            module.pendingJournalOpen = outer
            if not ok then
                error(err, 0)
            end
            journal.opened(chapter, page)
            journal.openedByMod(before, chapter)
        end
    end
    local realToggleJournal = rawget(_G, "toggle_journal")
    if not inert and type(realToggleJournal) == "function" then
        env.toggle_journal = function(...)
            local before = journal.state()
            realToggleJournal(...)
            journal.openedByMod(before)
        end
    end

    -- ...and the mod's view of the journal, so that it reads and writes the page numbers of its own list. Everything else in it is the
    -- game's own. What hosted mods do with `game_manager` is to read and write its fields: it has no functions, and none takes it.
    if not inert and journal.manager() ~= nil then
        env.game_manager = journal.managerForMod()
    end

    -- Determinism goes on LAST of the built-ins, so it chains the host's own
    -- set_callback wrapper rather than being replaced by it. Explicit overrides
    -- still win, because a test that wants a stub generator has to be able to say so.
    if module.wrapDisabled() then
        -- Say it, for the same reason the determinism flag says it: a bisection
        -- switch left on silently is one that explains the next mystery wrongly.
        errorf("mod host: mo_nowrap.on is present -- %s's callbacks go to the engine"
            .. " RAW. The crash trace can no longer name them and the profile loses"
            .. " its `mod` lines. Delete the file when you are done.",
            tostring(opts.packDir or "the hosted mod"))
    end
    if module.determinismDisabled() then
        -- Say it out loud. A silent bisection switch is a switch that gets left on
        -- and then explains a desync nobody can account for.
        errorf("mod host: mo_nodeterminism.on is present -- %s runs on the RAW"
            .. " primitives (real pairs, real math.random, engine get_frame). This"
            .. " is for isolating a crash; a networked run WILL desync. Delete the"
            .. " file when you are done.", tostring(opts.packDir or "the hosted mod"))
    elseif opts.determinism ~= false and Determinism ~= nil then
        -- only while a room is actually running: see the note in determinism.lua.
        -- Forcing it in single-player gave every 1-1 the same level feeling.
        if opts.active == nil then
            opts.active = function()
                local net = rawget(_G, "Network")
                if net ~= nil and net.isInRun ~= nil and net.isInRun() == true then
                    return true
                end
                -- ...and through a rollback self-test trip, so that alone the mod runs
                -- as it would in a room, which is what the test is about (rollback.lua)
                local rb = rawget(_G, "Rollback")
                return rb ~= nil and rb.roomLike == true
            end
        end
        report.determinism = Determinism.install(env, opts)
    end

    for key, value in pairs(opts.overrides or {}) do
        env[key] = value
    end
    return env
end

--- Does this source still carry a Modded Online block?
---
--- The shipping build used to prepend a determinism payload into other packs'
--- `main.lua`, and this used to hold a verbatim copy of all 27 versions so an
--- old block could be matched and removed by exact text. That is gone: hosting
--- replaced injection, nothing writes those blocks any more, and a mod still
--- carrying one is refused with an explanation rather than quietly repaired.
---
--- Exact-text matching had barely worked in any case -- only nine of the
--- twenty-seven versions were reachable, so a v21 block sailed through and ran
--- our own determinism a second time inside ours, which is a game that will not
--- boot. Detecting the marker needs none of that.
--- @param source string
--- @return string? marker
function module.ourBlockIn(source)
    return source:match("(%[ModdedOnline%-[^%]]+%])")
end

-- -------------------------------------------------------------- the import path

--- What `require` hands out by its name instead of looking for a file, as the engine's does.
local LIBRARIES = { io = true, os = true, math = true, string = true, table = true, coroutine = true, package = true }

--- Each sandbox's module cache (installImports), for module.loadedModuleValue.
module.importedBy = setmetatable({}, { __mode = "k" })

--- What one of a hosted mod's files returned when `require` loaded it, by the end of
--- its path ("/src/items/rayGun.lua"), or nil. An adapter reads a file's own locals
--- through it (determinism.lua, "Spelunky 2.5's run state"); nothing is run.
--- @param env table
--- @param suffix string
--- @return any
function module.loadedModuleValue(env, suffix)
    local loaded = module.importedBy[env]
    if loaded == nil or type(suffix) ~= "string" then
        return nil
    end
    for path, entry in pairs(loaded) do
        if type(path) == "string" and path:gsub("\\", "/"):sub(-#suffix) == suffix then
            return entry.value
        end
    end
    return nil
end

--- Give the sandbox the import functions a pack expects, sharing one module cache
--- so a module imported twice executes once — the same contract `require` has, and
--- what 2.5's SafeImport relies on.
---
--- @param env table
--- @param packDir string
--- @param report ModHostReport
--- @param sources table<string, string>? # module path -> source, tried before disk
local function installImports(env, packDir, report, sources)
    local loaded = {}   -- resolved FILE PATH -> { value }, not module name
    module.importedBy[env] = loaded
    local dirStack = {} -- directories of the modules currently being loaded
    local found = {}    -- the folder that asks, then the module's name -> its file. false: none, so the disk is scanned once
    local root = "Mods/Packs/" .. packDir
    sources = sources or {}

    --- The folder of the file that asks: that of the first function up the stack which is the mod's own. The engine
    --- looks in the same way, so a `require` in a callback long after the start finds what is next to it too (dev135).
    --- @return string
    local function askingDir()
        local dbg = rawget(_G, "debug")
        if type(dbg) == "table" and type(dbg.getinfo) == "function" then
            local from = "@" .. root .. "/"
            for level = 3, 60 do
                local info = dbg.getinfo(level, "S")
                if info == nil then
                    break
                end
                if info.source:sub(1, #from) == from then
                    return info.source:match("^@(.*)/[^/]*$")
                end
            end
        end
        return dirStack[#dirStack] or root
    end

    --- Where a module name might live, in the engine's order (Overlunky's lua_require.cpp).
    ---
    --- A pack-root path is the documented shape and covers almost everything. But a
    --- module may also name a sibling: hdmod's `lib/journal/hdmod_journal.lua` does
    --- `require("journal_data")` for `lib/journal/journal_data.lua`, and elsewhere
    --- the SAME file is required as `lib.journal.journal_data`. Resolving only from
    --- the pack root failed the first spelling, which took the whole host down after
    --- six modules -- and hdmod's options never registered, so its own options GUI
    --- then indexed a nil and threw every frame.
    ---
    --- A folder stands for the `init.lua` in it, a `.lua` at the end of the name is left out, and a colon is a dot in a
    --- folder's name (dev135). An unsafe script finds what is in the game's folder as well.
    --- @param key string
    --- @param dir string
    --- @return string[]
    local function candidatePaths(key, dir)
        local rel, list = key, {}
        if rel:sub(-4) == ".lua" or rel:sub(-4) == ".dll" then
            rel = rel:sub(1, -5)
        end
        rel = rel:gsub("%.", "/"):gsub(":", ".")
        local function add(base)
            list[#list + 1] = base .. rel .. ".lua"
            list[#list + 1] = base .. rel .. "/init.lua"
        end
        if dir ~= root then
            add(dir .. "/")
        end
        add(root .. "/")
        local meta = rawget(env, "meta")
        if type(meta) == "table" and meta.unsafe == true then
            add("")
        end
        return list
    end

    --- @param modulePath string
    --- @return any
    local function importModule(modulePath)
        local key = tostring(modulePath)
        -- An in-memory source wins over the file. The caller uses this to host a
        -- pack's own code when the file on disk carries something else as well --
        -- a Modded Online shim block, for instance, which would otherwise be
        -- measured as though it were part of the mod.
        local src, path = sources[key], nil
        if src ~= nil then
            path = module.resolve(packDir, key)
        elseif LIBRARIES[key] then
            return env[key]
        else
            local dir = askingDir()
            local known = found[dir]
            if known == nil then
                known = {}
                found[dir] = known
            end
            if known[key] == false then
                return nil
            end
            if known[key] ~= nil and loaded[known[key]] ~= nil then
                return loaded[known[key]].value
            end
            for _, candidate in ipairs(candidatePaths(key, dir)) do
                local body = readFile(candidate)
                if body ~= nil then
                    src, path = body, candidate
                    known[key] = candidate
                    break
                end
            end
            if src == nil then
                -- A module with no file is nil, NOT an error.
                --
                -- Both mods hosted so far ship a `require` for a file they do not
                -- include: 2.5 asks for `src.texture` and hdmod for
                -- `lib.entities.hdtype`, and neither file exists anywhere. Both run
                -- fine under Playlunky, and hdmod's is a bare `require` on line 42
                -- of its main.lua with nothing to catch a throw -- so Playlunky
                -- must hand back nil rather than raising. Raising instead took the
                -- host down seven modules in, before hdmod had registered its
                -- options, and its own options GUI then indexed a nil every frame.
                --
                -- A module that EXISTS and then fails to compile or throws is still
                -- an error. Only "there is no such file" is tolerated.
                known[key] = false
                local named = false
                for _, name in ipairs(report.missingModules) do
                    named = named or name == key
                end
                if not named then
                    report.missingModules[#report.missingModules + 1] = key
                end
                return nil
            end
        end
        -- Keyed on the resolved PATH, so the two spellings of one file share an
        -- instance. Keyed on the name they would not: hdmod would build its journal
        -- data twice and the second copy would be the one its GUI closed over.
        if loaded[path] ~= nil then
            return loaded[path].value
        end
        -- "@path" so a traceback names the MOD's file and line, not a chunk index
        local chunk, compileErr = load(src, "@" .. path, "t", env)
        if chunk == nil then
            error(string.format("compile '%s': %s", key, tostring(compileErr)), 0)
        end
        report.files = report.files + 1
        report.modules[#report.modules + 1] = key
        -- Say which file is about to run. A mod's code can take the game down in
        -- native code, where no pcall of ours will ever see it -- and then the only
        -- record of where it happened is whatever was written before the process
        -- died. Set by main.lua to the boot trace.
        if module.onProgress ~= nil then
            pcall(module.onProgress, key, path)
        end
        loaded[path] = { value = true } -- cached BEFORE running, so a cycle terminates
        dirStack[#dirStack + 1] = path:match("^(.*)/[^/]+$") or ""
        local ok, value = pcall(chunk)
        dirStack[#dirStack] = nil
        if module.onProgress ~= nil then
            -- so a trace ending on a module tells us whether it died INSIDE that
            -- file or in whatever ran next in the file that required it
            pcall(module.onProgress, key, path .. " [done]")
        end
        if not ok then
            loaded[path] = nil -- a module that threw is not a loaded module
            error(value, 0)
        end
        if value == nil then
            -- A file that returns nothing gives `true`, by Lua's own rule. Until dev134 it was nil here, and that is what a file
            -- that is not there gives. A mod that looks took each of its own files for missing and stopped at the first one.
            value = true
        end
        loaded[path] = { value = value }
        return value
    end

    env.import = importModule
    env.require = importModule

    --- 2.5's own wrapper: `SafeImport({ path = "src.game", debugLocation = ... })`.
    --- It swallows failures and records the module as skipped, so a hosted mod
    --- behaves the way it does under Playlunky rather than dying on the first gap.
    --- @param arg table|string
    env.SafeImport = function(arg)
        local path = type(arg) == "table" and arg.path or arg
        local ok, result = pcall(importModule, path)
        if ok then
            return result
        end
        report.skipped = report.skipped or {}
        report.skipped[#report.skipped + 1] = { path = tostring(path), err = tostring(result) }
        return nil
    end
end

-- ------------------------------------------------------------- the mod's own files
--
-- The engine looks for a script's files in the pack of the script that asks, and for everything that is hosted here that is ours.
-- So `io.open_mod("main.lua")` found our main.lua, and a sound that is not in one of the folders which packSetup.lua brings here was
-- not found at all. Since dev135 a mod finds its own files, wherever it keeps them.
--
-- Only `define_texture` cannot be helped like that: the game gets what Playlunky has made of a picture for OUR pack. See
-- packSetup.lua, "pictures from anywhere".

--- What opens a file by its path...
local OPENS = { "create_sound", "load_bank", "create_fmod_guid_map", "create_image", "create_image_crop", "get_image_size" }
--- ...and what asks for one that was opened before, by the same path.
local FINDS = { "get_sound", "get_bank" }

--- @param env table
--- @param packDir string
local function installFiles(env, packDir)
    local root, data = "Mods/Packs/" .. packDir .. "/", "Mods/Data/" .. packDir .. "/"
    local beside = "../" .. packDir .. "/" -- the same from our own folder, for what only the engine can do
    local engine = { io = rawget(_G, "io"), os = rawget(_G, "os") }

    local function isThere(path)
        local file = io.open(path, "rb")
        if file == nil then
            return false
        end
        file:close()
        return true
    end

    --- @param name string
    --- @param make fun(real: function): function
    local function wrap(name, make)
        local real = rawget(_G, name)
        if type(real) == "function" and rawget(env, name) == nil then
            env[name] = make(real)
        end
    end

    -- What is in our folder is taken from there, as before: what packSetup.lua has brought.
    local opened = {} -- the path a mod has said -> the one it was found by
    for _, name in ipairs(OPENS) do
        wrap(name, function(real)
            return function(path, ...)
                if type(path) == "string" and not isThere(PackPath(path)) and isThere(root .. path) then
                    opened[path] = beside .. path
                    path = opened[path]
                end
                return real(path, ...)
            end
        end)
    end
    for _, name in ipairs(FINDS) do
        wrap(name, function(real)
            return function(path, ...)
                return real(path ~= nil and opened[path] or path, ...)
            end
        end)
    end

    -- What asks for a picture that is defined already names it like `define_texture` does, by a definition or by its path only.
    for _, name in ipairs({ "get_texture", "reload_texture" }) do
        wrap(name, function(real)
            return function(what, ...)
                local isPath = type(what) == "string"
                local path, place = isPath and what or what ~= nil and what.texture_path or nil, nil
                if type(path) == "string" and PackSetup ~= nil and PackSetup.picture ~= nil and not isThere(PackPath(path)) then
                    place = PackSetup.picture(packDir, path)
                end
                if place == nil or isPath then
                    return real(place or what, ...)
                end
                what.texture_path = place
                local out = table.pack(pcall(real, what, ...))
                what.texture_path = path
                if not out[1] then
                    error(out[2], 0)
                end
                return table.unpack(out, 2, out.n)
            end
        end)
    end

    --- What is in one of the mod's folders, by the names that it has there.
    for _, name in ipairs({ "list_dir", "list_data_dir" }) do
        wrap(name, function(real)
            return function(dir)
                local list = real(beside .. tostring(dir or "."))
                if type(list) ~= "table" then
                    return list
                end
                local out = {}
                for i, path in ipairs(list) do
                    out[i] = path:sub(1, #beside) == beside and path:sub(#beside + 1) or path
                end
                return out
            end
        end)
    end

    --- @param lib string # io | os
    --- @param functions table<string, fun(real: function): function>
    local function library(lib, functions)
        local real = engine[lib]
        if type(real) ~= "table" or rawget(env, lib) ~= nil then
            return
        end
        local own = {}
        for name, make in pairs(functions) do
            if type(real[name]) == "function" then
                own[name] = make(real[name])
            end
        end
        if next(own) ~= nil then
            env[lib] = setmetatable(own, { __index = real })
        end
    end

    local function reads(mode)
        return mode == nil or tostring(mode):sub(1, 1) == "r"
    end

    --- The folder that something new is written into may not be there yet, and only the engine can make one.
    local function openIn(folder, name, mode, real)
        local file, why, code = io.open(folder .. tostring(name), mode or "r")
        if file == nil and not reads(mode) then
            return real(beside .. tostring(name), mode)
        end
        return file, why, code
    end

    library("io", {
        open_mod = function(real)
            return function(name, mode)
                return openIn(root, name, mode, real)
            end
        end,
        open_data = function(real)
            return function(name, mode)
                local file, why, code = openIn(data, name, mode, real)
                if file == nil and reads(mode) then
                    file = real(name, mode) -- (what it has written here until dev134 is in our own folder)
                end
                return file, why, code
            end
        end,
    })
    library("os", {
        remove_mod = function()
            return function(name)
                return os.remove(root .. tostring(name))
            end
        end,
        remove_data = function(real)
            return function(name)
                local done, why, code = os.remove(data .. tostring(name))
                return real(name) or done, why, code
            end
        end,
    })

    -- Text that a mod turns into a function runs among the mod's own globals and not among ours.
    wrap("load", function(real)
        return function(chunk, name, _, globals)
            return real(chunk, name, "t", globals == nil and env or globals)
        end
    end)
    wrap("loadfile", function()
        return function(path, _, globals)
            path = tostring(path)
            -- (an unsafe script says it from the game's folder, any other one from its own)
            if env.meta.unsafe ~= true and path:match("^%a:") == nil then
                path = root .. path
            end
            local source, why = readFile(path)
            if source == nil then
                return nil, why
            end
            return load(source, "@" .. path, "t", globals == nil and env or globals)
        end
    end)
    wrap("dofile", function()
        return function(path)
            local chunk, why = env.loadfile(path)
            if chunk == nil then
                error(why, 0)
            end
            return chunk()
        end
    end)
end

-- ------------------------------------------------------------------- the report

--- Load a content mod's Lua into a sandbox and report what happened.
---
--- @param packDir string # pack folder name, e.g. "fyi.spelunky-25-2"
--- @param opts table? # { inert, entry, overrides, sources = {[path] = source} }
--- @return ModHostReport
function module.host(packDir, opts)
    opts = opts or {}
    --- @type ModHostReport
    local report = {
        ok = false, err = nil, modules = {}, callbacks = {}, missing = {}, files = 0,
        refused = 0, missingModules = {}, missingTextures = {},
        skippedTextures = {}, unusableTextures = {},
    }
    opts.packDir = packDir -- so the sandbox can name the mod in its own messages
    local env = module.newSandbox(report, opts)
    -- Kept so anything outside can read the mod's own globals: they are writes, so
    -- they land HERE and not in _G. See module.envs.
    module.envs[packDir] = env
    report.env = env
    installFiles(env, packDir)
    installImports(env, packDir, report, opts.sources)

    local entry = opts.entry or "main"
    local ok, err = pcall(function()
        return env.require(entry)
    end)
    report.loaded = true
    -- Adapters match on globals the mod defines, so they can only be looked for once
    -- its chunk has run.
    if report.determinism ~= nil then
        pcall(report.determinism.detectAdapters)
        -- kept so the adapters this mod matched can be reached later, from the run
        -- lifecycle rather than from generation -- see module.runStartedFromDoor
        module.controls[packDir] = report.determinism
    end
    report.ok = ok
    if not ok then
        report.err = tostring(err)
    end
    return report
end

--- One-line-per-fact summary for the console. Spike 1 is read, not asserted, so the
--- output has to be legible on its own.
--- @param report ModHostReport
--- @return string[]
function module.summarize(report)
    local out = {}
    out[#out + 1] = string.format(
        "mod host: %s | %d modules, %d chunks, %d registrations, %d unknown globals%s",
        report.ok and "LOADED" or "FAILED",
        #report.modules, report.files, #report.callbacks, #report.missing,
        (report.refused or 0) > 0
            and string.format(", %d foreign teardowns refused", report.refused) or "")
    if report.err ~= nil then
        out[#out + 1] = "  first error: " .. report.err
    end
    -- Modules the mod asked for that it does not ship. Not errors -- Playlunky
    -- hands back nil for these too -- but worth naming, because a mod quietly
    -- running without one of its own libraries is worth knowing about.
    if #(report.missingTextures or {}) > 0 then
        out[#out + 1] = "  TEXTURES NOT FOUND under this pack -- its assets are not"
            .. " linked in, or are linked to another mod: "
            .. table.concat(report.missingTextures, ", ")
    end
    if #(report.unusableTextures or {}) > 0 then
        out[#out + 1] = "  TEXTURES THAT ARE HERE AND CANNOT BE USED: " .. table.concat(report.unusableTextures, ", ")
    end
    if #(report.skippedTextures or {}) > 0 then
        out[#out + 1] = string.format(
            "  %d texture definitions skipped on purpose (see the line above); the"
            .. " files themselves are present", #report.skippedTextures)
    end
    if #(report.missingModules or {}) > 0 then
        out[#out + 1] = "  modules the mod asks for but does not ship: "
            .. table.concat(report.missingModules, ", ")
    end
    for _, entry in ipairs(report.skipped or {}) do
        out[#out + 1] = string.format("  skipped %s: %s", entry.path, entry.err)
    end
    if #report.missing > 0 then
        -- these are the Playlunky per-pack APIs we have not emulated, which is the
        -- entire point of the spike
        local shown = {}
        for i = 1, math.min(#report.missing, 24) do
            shown[i] = report.missing[i]
        end
        out[#out + 1] = "  globals not found: " .. table.concat(shown, ", ")
            .. (#report.missing > 24 and (" (+" .. (#report.missing - 24) .. " more)") or "")
    end
    return out
end

--- Run the spike and print it. Deliberately not called from anywhere: this is a
--- development entry point, invoked by hand.
--- @param packDir string?
function module.spike(packDir)
    local report = module.host(packDir or "fyi.spelunky-25-2", { inert = true })
    for _, line in ipairs(module.summarize(report)) do
        print("[ModdedOnline] " .. line)
    end
    return report
end

-- ------------------------------------------------------------------ Spike 3

local HOST_FLAG_PATH = PackPath("mo_host.on")
local DEFAULT_PACK = "fyi.spelunky-25-2"

--- Packs this session actually loaded and is running. Read by netCore: a hosted mod
--- is DISABLED in load_order.txt, so every check that walks that file for "the
--- content mods in play" would otherwise miss it entirely — including the
--- compatibility signature, whose whole job is proving both machines run the same
--- mods. Two players on different builds of a hosted mod would have matched.
---
--- Only packs that loaded are listed. If hosting failed here and succeeded there,
--- the signatures SHOULD differ: one machine is running that mod and the other is not.
local hosted = {}

--- @return string[]
function module.hostedPacks()
    local out = {}
    for i = 1, #hosted do
        out[i] = hosted[i]
    end
    return out
end

--- Which pack to host this session, or nil for none.
---
--- A flag FILE rather than a setting, and deliberately so: if hosting a mod takes
--- the game down before a menu can be drawn, deleting a file is the only recovery
--- that does not need the game to start. Its contents name the pack; an empty file
--- means the default.
--- @return string?
function module.requestedPack()
    local names = module.requestedPacks()
    return names[1]
end

--- Every pack to host this session, one per line in the flag file.
---
--- It held a single name until the options panel arrived, and the old reader stripped
--- ALL whitespace -- which would have welded two lines into one nonexistent pack name
--- rather than failing visibly. Splitting is the whole difference.
---
--- Several mods can be hosted together as long as at most one of them ships assets;
--- PackSetup.plan is what enforces that, because the asset folders are junctioned
--- into our pack under their own names and two mods cannot both own "Data".
---
--- A line is a name, a comma in it included (dev133). Until then a folder like "Skies, seas and more" was two mods
--- that are not there: nothing was hosted, and each start asked for the next one.
--- @return string[]
function module.requestedPacks()
    local names = {}
    pcall(function()
        local f = io.open(HOST_FLAG_PATH, "r")
        if f == nil then
            return
        end
        local body = f:read("*a") or ""
        f:close()
        for raw in body:gmatch("[^\r\n]+") do
            local name = raw:gsub("^%s+", ""):gsub("%s+$", "")
            if name ~= "" then
                names[#names + 1] = name
            end
        end
        if #names == 0 then
            names[1] = DEFAULT_PACK -- an empty file means "the usual one"
        end
    end)
    return names
end

--- Host the requested pack for real: registrations reach the engine.
---
--- Called once from main.lua. Wrapped so that a mod which fails to load takes
--- itself down and not Modded Online's networking with it -- the whole point of
--- hosting is that we are in a position to contain the failure, which is more than
--- the injected payload could ever do.
--- @return ModHostReport? # the LAST pack's report, or nil if nothing was hosted
function module.autoHost()
    local reports = nil
    for _, packDir in ipairs(module.requestedPacks()) do
        reports = module.hostOne(packDir) or reports
    end
    return reports
end

--- Which ticked mod has stopped with an error as it was loaded, and with which: pack -> what it said. The menu tells the player
--- (setupUI.lua, `note`). Until dev134 it said to restart the game, which changes nothing about an error.
--- @type table<string, string>
module.faults = {}

--- @param packDir string
--- @return ModHostReport?
function module.hostOne(packDir)
    if packDir == nil then
        return nil -- no flag file; this build behaves exactly like the shipping one
    end
    module.faults[packDir] = nil
    local mainSrc = nil
    pcall(function()
        local f = io.open("Mods/Packs/" .. packDir .. "/main.lua", "r")
        if f == nil then
            return
        end
        mainSrc = f:read("*a")
        f:close()
    end)
    if mainSrc == nil then
        errorf("mod host: %s has no readable main.lua", packDir)
        return nil
    end
    -- Never host a pack Playlunky is ALSO running.
    --
    -- Hosting requires the mod disabled in load_order.txt. If that edit did not
    -- take -- the file was read-only, the name did not match, the player re-enabled
    -- it in Modlunky afterwards -- the mod runs twice: once as its own script and
    -- once inside ours. Every callback fires twice and every texture is defined
    -- twice, and the second `define_texture` of the same texture is not something
    -- the engine survives.
    if Network ~= nil and Network.enabledScriptPacks ~= nil then
        for _, enabled in ipairs(Network.enabledScriptPacks()) do
            if enabled == packDir then
                errorf("mod host: NOT hosting %s -- it is still ENABLED in"
                    .. " load_order.txt, so Playlunky is running it too. Running it"
                    .. " twice defines every texture twice and crashes the game."
                    .. " Disable %s in Modlunky, leaving Modded Online enabled.",
                    packDir, packDir)
                return nil
            end
        end
    end

    if PackSetup ~= nil and PackSetup.setupProblems ~= nil then
        local problems = PackSetup.setupProblems(packDir)
        if #problems > 0 then
            errorf("mod host: NOT hosting %s -- its setup is incomplete: %s."
                .. " Untick it under Modded Online, restart, tick it again and"
                .. " restart once more. Hosting it in this state crashes the game"
                .. " with nothing in any log.", packDir, table.concat(problems, "; "))
            return nil
        end
    end

    -- Its pictures have come into our folder in this start, or some of its files have changed (dev135). Playlunky only
    -- looks at what is there as the game starts, and the game would close at the first picture that it has not converted.
    if PackSetup ~= nil and PackSetup.isFresh ~= nil and PackSetup.isFresh(packDir) then
        errorf("mod host: NOT hosting %s in this start -- files of it have just come into this pack, and Playlunky"
            .. " takes them in as the game starts. Restart the game once more.", packDir)
        return nil
    end

    local residual = module.ourBlockIn(mainSrc)
    if residual ~= nil then
        errorf("mod host: NOT hosting %s -- its main.lua still contains a Modded"
            .. " Online block, %s. Running it would load that block's determinism"
            .. " logic a second time, inside ours, and the game will not boot."
            .. " Reinstall %s to get a clean main.lua.", packDir, residual, packDir)
        return nil
    end

    local report = SafeCall("modHost:autoHost", module.host, packDir, {
        inert = false,
        sources = { main = mainSrc },
    })
    if report == nil then
        errorf("mod host: %s did not load -- see the traceback above", packDir)
        module.faults[packDir] = "an error in Modded Online"
        return nil
    end
    if report.ok then
        hosted[#hosted + 1] = packDir
    else
        module.faults[packDir] = tostring(report.err)
    end
    -- Printed, and held for the first run's log: this runs at boot, before any log
    -- is open, so the plain `line` this used to be went nowhere. The summary is the
    -- only place every texture the mod asked for and did not get is named -- room
    -- FVJF's peer had 2.5 complaining `Unknown texture definition key: swamp-king` on
    -- every swamp floor, and no log of ours could say whether we had refused it.
    for _, line in ipairs(module.summarize(report)) do
        print("[ModdedOnline] " .. line)
        if DesyncLog ~= nil and DesyncLog.earlyEvent ~= nil then
            pcall(DesyncLog.earlyEvent, "%s (%s)", line, packDir)
        end
    end
    return report
end

-- ---------------------------------------------------- the hosted mods' run state
--
-- What a game that comes into a run under way needs of each hosted mod's memory, a player's (src/joins.lua) or the
-- simulation server's (src/serverReturn.lua), handed over by the adapters that know where a mod keeps its run (see "a
-- hosted mod's run state" in determinism.lua). The world host takes it from its own load of the floor, and the game
-- that comes in puts it in.

--- Every hosted mod's run state: pack -> its state. nil and why not when any hosted
--- mod cannot hand its run over.
---
--- `partly` (dev126): the floor of whoever comes in is compared with the others' before it
--- counts for anything, so they take what there is. What is not handed over is listed.
--- @param partly boolean?
--- @return table<string, string>? states
--- @return string? why
--- @return string[]? lacking # with `partly`
function module.captureRunState(partly)
    local packs = module.hostedPacks()
    if #packs == 0 then
        return nil, "no mod is hosted"
    end
    partly = partly == true
    local out, total, lacking = {}, 0, {}
    for _, packDir in ipairs(packs) do
        local control = module.controls[packDir]
        if control == nil or type(control.captureRun) ~= "function" then
            if not partly then
                return nil, tostring(packDir) .. " is not set up for it"
            end
            lacking[#lacking + 1] = tostring(packDir) .. ": not set up for it"
        else
            local ok, blob, why, without = pcall(control.captureRun, partly)
            if ok and type(blob) == "string" then
                out[packDir] = blob
                total = total + #blob
                for _, what in ipairs(partly and without or {}) do
                    lacking[#lacking + 1] = tostring(packDir) .. ": " .. tostring(what)
                end
            else
                local text = tostring(packDir) .. ": " .. tostring(ok and why or blob)
                if not partly then
                    return nil, text
                end
                lacking[#lacking + 1] = text
            end
        end
    end
    if next(out) == nil then
        return nil, table.concat(lacking, ", ")
    end
    -- they ride one datagram together, which the client reads 32 KB of at most
    local limit = Determinism ~= nil and Determinism.runStateMax or 16000
    if total > limit then
        return nil, string.format("the hosted mods' run is too big to send (%d characters)", total)
    end
    if partly then
        return out, nil, lacking
    end
    return out
end

--- Put the run states the world host captured into this machine's hosted mods.
--- @param states table<string, string>?
--- @return string[] lines # one per mod, for the log
--- @return boolean allApplied
function module.applyRunState(states)
    if type(states) ~= "table" then
        return { "no run state came along" }, false
    end
    local lines, all = {}, true
    local hostedHere = {}
    for _, packDir in ipairs(module.hostedPacks()) do
        hostedHere[packDir] = true
        local blob = states[packDir]
        local control = module.controls[packDir]
        if type(blob) ~= "string" then
            lines[#lines + 1] = tostring(packDir) .. ": none came along"
            all = false
        elseif control == nil or type(control.applyRun) ~= "function" then
            lines[#lines + 1] = tostring(packDir) .. ": not set up for it"
            all = false
        else
            local ok, applied, what = pcall(control.applyRun, blob)
            if ok and applied == true then
                lines[#lines + 1] = tostring(packDir) .. ": " .. tostring(what)
            else
                lines[#lines + 1] = tostring(packDir) .. ": NOT applied, "
                    .. tostring(ok and what or applied)
                all = false
            end
        end
    end
    local extra = {}
    for packDir in pairs(states) do
        if not hostedHere[packDir] then
            extra[#extra + 1] = tostring(packDir)
        end
    end
    table.sort(extra)
    for _, packDir in ipairs(extra) do
        lines[#lines + 1] = packDir .. ": the host runs it, this machine does not"
        all = false
    end
    return lines, all
end

--- One fingerprint of every hosted mod's run state, for a floor report: the same on
--- two machines whose mods are in the same run. nil when no hosted mod gives one.
--- @return integer?
function module.runStateDigest()
    local h, any = 0, false
    for _, packDir in ipairs(module.hostedPacks()) do
        local control = module.controls[packDir]
        if control ~= nil and type(control.runDigest) == "function" then
            local ok, d = pcall(control.runDigest)
            if ok and math.type(d) == "integer" then
                h = (h * 1000003 + d) % 2147483647
                any = true
            end
        end
    end
    return any and h or nil
end

--- What a rollback keeps of every hosted mod, and puts back at a load
--- (src/rollback.lua): its determinism clock. The engine's save state restores the
--- engine; the clock is ours, and a load putting time_total back must not read as a
--- restart to it. Each pack's own run state is not taken here: whether a mod's state
--- survives a load is what the rollback self-test measures (its run digest).
--- @return table
function module.rollbackCapture()
    local out = {}
    for _, packDir in ipairs(module.hostedPacks()) do
        local control = module.controls[packDir]
        if control ~= nil and type(control.clockState) == "function" then
            local ok, s = pcall(control.clockState)
            if ok and type(s) == "table" then
                out[packDir] = { clock = s }
            end
        end
    end
    return out
end

--- @param data table
function module.rollbackRestore(data)
    if type(data) ~= "table" then
        return
    end
    for packDir, saved in pairs(data) do
        local control = module.controls[packDir]
        if control ~= nil and type(control.setClockState) == "function" and type(saved) == "table" then
            pcall(control.setClockState, saved.clock)
        end
    end
end

ModHost = module
return module
