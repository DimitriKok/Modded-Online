--- Modded Online — what a player has reached in the hosted mods, and whose of it counts in a room.
---
--- A mod keeps its progress in two files. `save.dat` is a text of its own, which Playlunky reads for it (ON.LOAD) and writes for
--- it (ON.SAVE). And a few mods bring a `savegame.sav`, the game's own save: Playlunky takes the one in a mod's folder in place of
--- the player's, and the mod reads its unlocks out of the engine.
---
--- A hosted mod runs in OUR script, and for the engine there is only our folder then. Until dev132 all of them had the same two
--- files there. A change of the ticks deleted both, and so did every start of the game for a mod without files of its own. In
--- somebody's room the host's were written over them, and put back later. Now:
---
---  * EVERY MOD HAS A TEXT OF ITS OWN HERE, `save.dat.<mod>.mo_kept`. It loads and saves through `module.context`, not through
---    the engine (src/modHost.lua), so no mod ever gets another one's.
---  * THE `savegame.sav` HAS ONE PLACE, because the engine looks for it under that name only. It changes hands with the ticks
---    ("the place", below).
---  * NO PROGRESS OF A ROOM'S HOST IS EVER WRITTEN TO A FILE. Two players never have the same progress, and a mod that goes by its
---    own builds another world from the same seed. So while you are in a room everybody plays on the host's. But they have it in
---    memory only. The player's own files stay as they are, so there is nothing to put back, however the game ends.
---  * NOTHING IS WRITTEN OVER THAT IS NOT KEPT SOMEWHERE ELSE (`aside`).
---
--- Whose progress that is, who says it and when somebody takes it: see "in a room", below. It takes effect at once, in two parts.
--- The mods' texts: a hosted mod's loader is an ordinary function in our Lua state, so it can be called again with another text
--- (ModHost.reloadSaveData). And the values of `savegame` that a mod goes by (SAVEGAME_FIELDS), which it reads out of the
--- engine's memory. The journal does not come along. It is only shown, and no floor is built from it.
---
--- The mod's own folder is never written except by `module.syncToMod`. That is the SYNC SAVE DATA button, and AUTOMATICALLY SYNC
--- DATA for whoever has switched it on. (If the game ended in the middle of it, the next start finishes that.) A loader that quietly
--- edits other packs is what once stopped those packs from booting on their own.

local module = {}

--- Into the log, also before a run has opened one: most of this happens in the menu (DesyncLog.earlyEvent holds it).
--- @param fmt string
local function logEvent(fmt, ...)
    if DesyncLog == nil then
        return
    end
    local sink = DesyncLog.earlyEvent or DesyncLog.event
    if sink ~= nil then
        sink(fmt, ...)
    end
end

--- What a mod keeps its progress in (tools/spike2.py reads this line).
local FILES = { "save.dat", "savegame.sav" }
local DAT, SAV = FILES[1], FILES[2]

-- ------------------------------------------------------------------ files

local NOT_THERE = 2 -- errno, as io.open says it

--- A file that something else has open is not one that is not there. Taken for that, a mod would begin anew, and
--- write its beginning over ten hours.
--- @param path string
--- @param mode string? # "r": as Playlunky gives a mod its text. On Windows the end of a line is two characters in the file
--- @return string?, boolean # nil: there is none; nil, true: there is one, and it cannot be read now
local function read(path, mode)
    local f, _, code = io.open(path, mode or "rb")
    if f == nil then
        return nil, code ~= nil and code ~= NOT_THERE
    end
    local data = f:read("*a")
    f:close()
    return data, data == nil
end

--- @param path string
--- @return boolean
local function exists(path)
    local f, _, code = io.open(path, "rb")
    if f ~= nil then
        f:close()
        return true
    end
    return code ~= nil and code ~= NOT_THERE
end

--- @param path string
--- @return boolean # it is gone
local function drop(path)
    pcall(os.remove, path)
    return not exists(path)
end

--- Windows renames to no name that is taken.
--- @param from string
--- @param to string
--- @return boolean
local function move(from, to)
    local ok, moved = pcall(os.rename, from, to)
    return ok and moved == true
end

--- @param path string
--- @param data string
--- @param mode string # "w": as Playlunky writes a mod's text (see `read`)
--- @return boolean # all of it is there. On a full disk nothing else says that it is not
local function write(path, data, mode)
    local f = io.open(path, mode)
    if f == nil then
        return false
    end
    f:write(data)
    f:close()
    local has = read(path)
    return has == data or mode == "w" and has == data:gsub("\n", "\r\n")
end

--- The game may have ended in the middle of `put`. If the old file had been moved away, the new one was complete. And so it was if it was
--- being written over the old one, in its place (`mo_all`).
--- @param path string
local function recover(path)
    local old, all = path .. ".mo_old", path .. ".mo_all"
    if exists(all) then
        local data = read(all)
        if data ~= nil and (read(path) == data or write(path, data, "wb")) then
            drop(all)
        end
    elseif not exists(old) then
        return
    elseif exists(path) or move(path .. ".mo_new", path) then
        drop(old)
    else
        move(old, path)
    end
end

--- A whole file or none. What was there goes only once the new one is complete, so neither a full disk nor the end of the
--- game in the middle of it can cost it.
--- @param path string
--- @param data string
--- @param mode string?
--- @return boolean
local function put(path, data, mode)
    recover(path)
    if mode == nil and read(path) == data then
        return true
    end
    mode = mode or "wb"
    local new, old = path .. ".mo_new", path .. ".mo_old"
    if not write(new, data, mode) then
        drop(new)
        return false
    end
    if not exists(path) then
        local done = move(new, path) or write(path, data, mode)
        if not done then
            drop(path)
        end
        drop(new)
        return done
    elseif move(path, old) then
        if move(new, path) then
            drop(old)
            return true
        end
        drop(new)
        move(old, path) -- (`recover` does it later, should that fail)
        return false
    end
    -- something has it open and lets nobody rename it. Writing into it may be allowed
    local had, all = read(path), path .. ".mo_all"
    local done = had ~= nil and drop(all) and move(new, all) and write(path, data, mode)
    if not done and had ~= nil then
        write(path, had, "wb")
    end
    drop(all)
    drop(new)
    return done
end

--- `read` for what `put` has written.
--- @param path string
--- @param mode string?
--- @return string?, boolean
local function get(path, mode)
    recover(path)
    local all = path .. ".mo_all"
    return read(exists(all) and all or path, mode)
end

--- `drop` for it.
--- @param path string
--- @return boolean # it is gone
local function forget(path)
    return drop(path .. ".mo_all") and drop(path .. ".mo_old") and drop(path)
end

--- What we have of a mod, by what it is: "kept", "synced", "played", "first", "older" (all explained below).
--- @param name string # one of FILES
--- @param mod string
--- @param what string
--- @return string
local function at(name, mod, what)
    return PackPath(name .. "." .. mod .. ".mo_" .. what)
end

--- The mod's own file, which it has when it runs without us.
--- @param name string
--- @param mod string
--- @return string
local function ownPath(name, mod)
    return "Mods/Packs/" .. mod .. "/" .. name
end

--- @param name string
--- @param mod string
--- @return string?, boolean # an empty file is none
local function readOwn(name, mod)
    local data, shut = get(ownPath(name, mod))
    return data ~= "" and data or nil, shut
end

--- What the player should not lose before something is written over it: the last five of each.
--- @param data string?
--- @return boolean # it is safe
local function aside(name, mod, data)
    local function nth(n)
        return at(name, mod, n == 1 and "older" or "older" .. n)
    end
    if data == nil or data == "" then
        return true
    end
    for n = 1, 5 do
        if get(nth(n)) == data then
            return true
        end
    end
    -- (only up to the first number that is free. If one of them is in use this is tried again and again, and it must not cost the oldest
    -- each time)
    local free = 1
    while free < 5 and exists(nth(free)) do
        free = free + 1
    end
    forget(nth(free))
    for n = free - 1, 1, -1 do
        move(nth(n), nth(n + 1))
    end
    return not exists(nth(1)) and put(nth(1), data)
end

-- ------------------------------------------------------------ whose is newer: ours or the mod's own
--
-- What Modded Online has of a mod goes on. The mod's own is taken where we have nothing yet. After that the two are the same, and
-- `mo_synced` says what they were, then and whenever SYNC SAVE DATA makes them the same again. If the mod's own is another one
-- later, the player has played it without us. That time counts, unless something was played here as well.
--
-- The two files of a mod belong together. So it goes on from here or from its own, and never from one of each.
--
-- An evening as somebody's guest is not "played here". Nothing of it is the player's own, but the game counts it in the `savegame.sav`:
-- their deaths, and what they have seen. `mo_guest` says that this file has changed in no other way since the two were the same.

local unread = false -- one of the files that decide it cannot be read just now. Then nobody knows yet

--- @param data string?
--- @param shut boolean?
--- @return string?
local function see(data, shut)
    unread = unread or shut == true
    return data
end

local running = nil -- whose save the game has in its memory. nil: the player's own
local content = nil -- ...and what its file has
local placed = nil  -- whose the place in our folder is for just now ("the place", below). false: something could not be moved yet

-- Whose a `savegame.sav` can be besides a mod's. A room host's was left by a version before dev133: nobody wants it, but the
-- game that has read it writes into it.
local HOSTS, UNKNOWN = "a room host", "unknown"

--- ...and one that the game has read before a newer one of the same mod came here. It is kept under this name.
--- @param mod string
--- @return string
local function older(mod)
    return mod .. " (older)"
end

--- Whose is the one in our folder? If there is none, whose was the last.
--- @return string?, boolean # nil: nobody wrote it down; nil, true: it cannot be read now
local function whose()
    local text, shut = get(PackPath(SAV .. ".mo_of"))
    local mod = (text or ""):match("^%s*(.-)%s*$")
    return mod ~= "" and mod or nil, shut
end

--- Where our newest of a mod is.
--- @param name string
--- @param mod string
--- @return string
local function ours(name, mod)
    if name == SAV and exists(PackPath(SAV)) and see(whose()) == mod then
        return PackPath(SAV)
    end
    return at(name, mod, "kept")
end

--- Which version of a mod is in its folder. Enough to see that another one has been put there.
--- @param mod string
--- @return string, boolean # true: it cannot be read now, so it is not known
local function versionOf(mod)
    local code, shut = read("Mods/Packs/" .. mod .. "/main.lua")
    code = see(code, shut) or ""
    return string.format("%s, %d", code:match("version%s*=%s*[\"']([^\"'\r\n]*)") or "?", #code), shut
end

--- What the two were when they were last the same.
--- @param name string
--- @param mod string
--- @return string?, string? # and with which version of the mod
local function common(name, mod)
    local version, data = (see(get(at(name, mod, "synced"))) or ""):match("^([^\n]*)\n(.*)$")
    return data, version
end

--- @param name string
--- @param mod string
--- @param data string
--- @return boolean
local function writeCommon(name, mod, data)
    local version, shut = versionOf(mod)
    return not shut and put(at(name, mod, "synced"), version .. "\n" .. data)
end

--- They are the same now.
--- @param name string
--- @param mod string
--- @param data string
--- @return boolean
local function noteCommon(name, mod, data)
    return writeCommon(name, mod, data) and forget(at(name, mod, name == DAT and "played" or "guest"))
end

--- Has something been played here since? A mod can write its text anew without that: with every start the order in it is
--- another. So `mo_played` says it, written with the first change that comes from a screen where one plays. The game writes its
--- own save only after such a one. (If nobody has written down what the two were, ours is from a version before dev133. That had it from the
--- mod's own folder as well.)
--- @param mod string
--- @return boolean
local function playedHere(mod)
    if exists(at(DAT, mod, "played")) then
        return true
    elseif exists(at(SAV, mod, "guest")) then
        return false
    end
    local before, now = common(SAV, mod) or see(readOwn(SAV, mod)), see(get(ours(SAV, mod)))
    return now ~= nil and now ~= before
end

--- Has the player played the mod without us since, and not here? A file that came with the mod is nobody's progress. That is
--- the one that was there first (`mo_first`, and in the mod's folder what versions before dev133 kept), or any that
--- has come with another version.
--- @param mod string
--- @return boolean
local function playedAlone(mod)
    if playedHere(mod) then
        return false
    end
    local alone = false
    for _, name in ipairs(FILES) do
        local own = see(readOwn(name, mod))
        local before, version = common(name, mod)
        if own == nil and before ~= nil then
            return false -- (it was the same as ours, and is gone: the mod has been installed anew)
        elseif own ~= nil and own ~= before then
            local new = name == DAT -- the mod had no text yet when it came here. So what we have is only what it begins with
            if before ~= nil then
                new = version == (versionOf(mod)) and own ~= see(get(at(name, mod, "first")))
                    and own ~= see(read(ownPath(name, mod) .. ".before_mo"))
            end
            alone = alone or new
        end
    end
    return alone
end

-- ---------------------------------------------------------------- the mods' texts

local mods = {}     -- the hosted mods of this session, in their order
local saving = {}   -- mod -> true: it has asked to be called for saving or loading, so it keeps a text
--- What each mod has: { text, disk = what its file has, late = it is still to be written, played, blind = its file cannot be read }
local texts = {}
local lent = nil    -- the room host's texts by mod, while we play on them
--- The screen on which an evening as somebody's guest has ended, as long as nothing else has begun. If the line was lost in the middle of a
--- floor, the player stands in the camp by themselves until they are back in the room (EventSync). That is nothing played here yet.
local ended = nil
local pending = nil -- the ticks, while something of an older version cannot be moved yet (`takeOver`)

--- A mod whose loader only adds to what it has is still on the host's when the player has left. mod -> { was = what it said then, now = what
--- it has said last }. That is nobody's progress, so it does not get into the player's file as long as the mod says nothing else.
local mixed = {}
local probing = nil -- { mod, text }: a mod is asked what it would save (`wouldSave`)
local loaded = {}   -- mod -> true: a loader of it has run

--- What screen is this, if one plays on it? The menus come first in the engine's numbers, and the camp after them.
--- @return integer? # nil: a menu
local function atPlay()
    local screen = nil
    pcall(function() screen = get_local_state().screen end)
    return screen ~= nil and screen >= SCREEN.CAMP and screen or nil
end

--- The first time in a session, from the disk.
--- @param mod string
local function load(mod)
    local text, disk, shut = nil, nil, pending ~= nil
    if not shut then
        text, shut = get(at(DAT, mod, "kept"), "r")
        disk = text
        if text == nil and not shut then
            text, shut = read(ownPath(DAT, mod), "r") -- (the mod's own is still to come here: the disk may be full)
        end
    end
    if shut and texts[mod] == nil then
        logEvent("save share: the progress of %s cannot be read now, so nothing is written over it", mod)
    end
    texts[mod] = { text = text or "", disk = disk, blind = shut or nil }
end

--- @param mod string
--- @return boolean # it is on the disk
local function store(mod)
    local has = texts[mod]
    if has.blind then
        return false
    elseif has.disk == has.text then
        has.late = nil
        return true
    end
    has.late = true
    -- the mark first. Without it a newer one of the mod's own would count, and not this
    local mark = at(DAT, mod, "played")
    if has.played and not exists(mark) and not put(mark, "") or not put(at(DAT, mod, "kept"), has.text, "w") then
        return false
    end
    has.disk, has.late = has.text, nil
    return true
end

--- The player's own, also while they are on somebody else's.
--- @param mod string
--- @return string
local function ownText(mod)
    if texts[mod] == nil then
        load(mod)
    end
    return texts[mod].text
end

--- What a mod has now, whoever's that is.
--- @param mod string
--- @return string
local function textOf(mod)
    return lent == nil and ownText(mod) or lent ~= nil and lent[mod] or ""
end

--- @param one any
--- @param other any
--- @param loosely boolean? # see `saysTheSame`
--- @return boolean
local function equal(one, other, loosely)
    if type(one) ~= "table" or type(other) ~= "table" then
        return one == other or loosely == true and type(one) == "number" and type(other) == "number"
    end
    for k, v in pairs(one) do
        if not equal(v, other[k], loosely) then
            return false
        end
    end
    for k in pairs(other) do
        if one[k] == nil then
            return false
        end
    end
    return true
end

--- Do two texts of a mod say the same? Most mods write JSON, and a Lua table has another order in it each time.
--- @param one string
--- @param other string
--- @param loosely boolean? # one number is as good as another
--- @return boolean
local function saysTheSame(one, other, loosely)
    if one == other or loosely and one:gsub("%d+", "0") == other:gsub("%d+", "0") then
        return true
    elseif NetJson == nil or #one ~= #other and not loosely or not one:find("^%s*[%[{]") then
        return false
    end
    local ok, same = pcall(function()
        return equal(NetJson.decode(one), NetJson.decode(other), loosely)
    end)
    return ok and same
end

--- @param mod string
--- @return string? # nil: it is not one that keeps a text here
function module.textOf(mod)
    return saving[mod] and textOf(mod) or nil
end

--- A mod has said this, and nobody else's progress is played on.
--- @param mod string
--- @param text string
--- @return boolean
local function keep(mod, text)
    local clean, mix = ownText(mod), mixed[mod] -- (a mod may save before it has loaded)
    if mix ~= nil then
        mix.now = text
        if atPlay() == nil or ended ~= nil or saysTheSame(text, mix.was) or not aside(DAT, mod, clean) then
            return true
        end
        mixed[mod] = nil -- something new is reached with it, and that counts
    end
    local has = texts[mod]
    has.played = has.played or has.disk ~= text and atPlay() ~= nil and ended == nil or nil
    has.text = text
    return store(mod)
end

--- From here on something is played again. If that is on the player's own progress, it counts what a mod has said since the evening. (One that
--- says only what is new does not say it again.)
local function playsAgain()
    ended = nil
    for mod, mix in pairs(lent == nil and mixed or {}) do
        keep(mod, mix.now)
    end
end

--- What a hosted mod gets at ON.LOAD and ON.SAVE in place of the engine's context (src/modHost.lua).
--- @param mod string
--- @param event any
--- @return table?
function module.context(mod, event)
    if mod == nil or event ~= ON.LOAD and event ~= ON.SAVE then
        return nil
    end
    saving[mod] = true -- (one that asks for it later than at its start)
    if event == ON.LOAD then
        loaded[mod] = true
        return { load = function() return textOf(mod) end }
    end
    return {
        save = function(_, text)
            if type(text) == "number" then
                text = tostring(text) -- (as the engine takes it)
            elseif type(text) ~= "string" then
                error("save: a string is expected, not a " .. type(text), 2)
            end
            if probing ~= nil and probing.mod == mod then
                probing.text = text
                return true
            elseif lent ~= nil then
                lent[mod] = text
                return true
            end
            return keep(mod, text)
        end,
    }
end

--- A mod may ask to be called for that later than at its start.
local function noteLate()
    for _, list in ipairs({ ModHost ~= nil and ModHost.loadHandlers or {}, ModHost ~= nil and ModHost.saveHandlers or {} }) do
        for _, handler in ipairs(list) do
            saving[handler.mod] = true
        end
    end
end

--- Has a mod still to be given what it has? One that asks for it later than at its start gets it with the next frame of the engine. Until then
--- it has only what it begins with, and to have it save that would be the end of what the player has reached.
--- @param mod string
--- @return boolean
local function hasToLoad(mod)
    for _, handler in ipairs(not loaded[mod] and ModHost ~= nil and ModHost.loadHandlers or {}) do
        if handler.mod == mod then
            return true
        end
    end
    return false
end

--- A hosted mod has just run. Does it keep a text?
--- @param mod string
--- @param report table? # modHost's. nil: it did not run
function module.noteHosted(mod, report)
    if report == nil then
        return
    end
    mods[#mods + 1] = mod
    for _, made in ipairs(report.callbacks or {}) do
        if made.api == "set_callback" and made.event ~= nil and (made.event == ON.SAVE or made.event == ON.LOAD) then
            saving[mod] = true
        end
    end
end

-- --------------------------------------------------------- the values of `savegame`
--
-- A mod reads them out of the engine's memory, so that is where the room host's go. But that memory is what the game writes
-- into its file. It does so as the death screen begins. Until dev132 the host's stood in it until the player left, and one death in
-- somebody's room put the host's unlocks into the player's own save. So the host's are in force only where something is
-- played, from the camp to a transition, and the player's own everywhere else. What changes meanwhile stays with
-- whose they are. But nothing is unlocked everywhere else. If something is all the same, a mod has done it, which has the host's text.

--- Values only. The journal (`places`, `people`, `items`, `bestiary`) changes nothing that is built.
local SAVEGAME_FIELDS = {
    "shortcuts", "characters", "players", "tutorial_state", "deepest_area",
    "seeded_unlocked", "wins_normal", "wins_hard", "wins_special",
    "completed_normal", "completed_ironman", "completed_hard",
}

--- Those by which something is unlocked. The others only count what was done.
local UNLOCKS = { "shortcuts", "characters", "tutorial_state", "seeded_unlocked" }

local hostFields = nil  -- the room host's, while we play on them
local ownFields = nil   -- our own, while we do that: as they were when they were in force last
local inForce = false   -- are the host's?

--- When else the game writes its file is not known, so it may have the host's after all. `mo_fields` beside that file says what the
--- player's own were at the last load, what the game had counted by then, and what else has been in there. The next start
--- looks at it (`takeBack`).
local theirs = nil      -- field -> list of values that are not the player's
local parked = nil      -- what `mo_fields` has

--- How many runs, deaths, points and how much time the game has counted for the player. Nobody else's are ever put there. The
--- runs alone would not do: if the game was closed in the middle of one, its file is behind, and one more run brings it to
--- the same number.
--- @return string?
local function counts()
    local out = {}
    local ok = pcall(function()
        for i, name in ipairs({ "plays", "deaths", "score_total", "time_total" }) do
            out[i] = string.format("%d", savegame[name])
        end
    end)
    return ok and table.concat(out, ",") or nil
end

local began = counts()  -- when the game had read its save

--- Can one save have come from there to here? If it has counted less, the player has deleted theirs and begun anew.
--- @param from string # as `counts` says it
--- @param to string
--- @return boolean
local function sameSave(from, to)
    local later = to:gmatch("[^,]+")
    for n in from:gmatch("[^,]+") do
        if (tonumber(n) or 0) > (tonumber((later())) or 0) then
            return false
        end
    end
    return true
end

--- @param there boolean? # as it is in there just now. Across a load that can be the run's (src/house.lua)
--- @return table # field -> number (booleans as 0/1)
local function readFields(there)
    local out = {}
    for _, name in ipairs(SAVEGAME_FIELDS) do
        local v = nil
        pcall(function() v = savegame[name] end)
        v = not there and House ~= nil and House.parked(name) or v
        if type(v) == "number" then
            out[name] = math.floor(v)
        elseif type(v) == "boolean" then
            out[name] = v and 1 or 0
        end
    end
    return out
end

--- @param values table
local function writeFields(values)
    for _, name in ipairs(SAVEGAME_FIELDS) do
        local v = values[name]
        if v ~= nil then
            pcall(function()
                -- (a number where the engine has a boolean is an error)
                if type(savegame[name]) == "boolean" then
                    savegame[name] = v ~= 0
                else
                    savegame[name] = v
                end
            end)
        end
    end
end

local guest = false -- there is a `mo_guest` for the save that the game has

--- What the game writes from now on is an evening as a guest.
local function noteGuest()
    if running == nil then
        return
    end
    unread = false
    local note = at(SAV, running, "guest")
    guest = exists(note) or common(SAV, running) ~= nil and not playedHere(running) and not unread and put(note, "")
end

--- The player plays by themselves again, and that counts.
local function noteOwn()
    if guest and running ~= nil then
        guest = not forget(at(SAV, running, "guest"))
    end
end

--- The host's in force, or ours. Every frame as well: what a mod has unlocked in ours meanwhile goes again. (It may do so with every new screen.)
--- @param yes boolean
local function lend(yes)
    if hostFields == nil then
        return
    elseif not inForce then
        local now, back = readFields(), {}
        for _, name in ipairs(UNLOCKS) do
            back[name] = now[name] ~= ownFields[name] and ownFields[name] or nil
        end
        writeFields(back)
    end
    if yes == inForce then
        return
    end
    if yes then
        noteGuest()
    end
    if House ~= nil then
        House.release() -- what it puts back later would be the other one's
    end
    local now = readFields()
    if yes then
        ownFields = now
    else
        hostFields = now
    end
    writeFields(yes and hostFields or ownFields)
    inForce = yes
end

--- @return string
local function fieldsPath()
    return running ~= nil and at(SAV, running, "fields") or PackPath(SAV .. ".mo_fields")
end

--- @param list integer[]
--- @param v integer?
--- @return boolean
local function has(list, v)
    for _, one in ipairs(list) do
        if one == v then
            return true
        end
    end
    return false
end

--- @param lists table # field -> list. Each value is in it once
--- @param values table
local function add(lists, values)
    for name, v in pairs(values) do
        lists[name] = lists[name] or {}
        if not has(lists[name], v) then
            table.insert(lists[name], v)
        end
    end
end

--- What somebody has who has both.
--- @param name string
--- @return integer
local function both(name, one, other)
    return name == "characters" and one | other or math.max(one, other) -- (a bit for each character)
end

--- Can one of these have become `now`? What somebody has only ever grows.
--- @param list integer[]
--- @return boolean
local function grown(name, list, now)
    for _, one in ipairs(list) do
        if both(name, one, now) == now then
            return true
        end
    end
    return false
end

local shutNote = false  -- `mo_fields` could not be read as the game started. It is looked at again, and not written over

--- Called as a load begins, after what a run is built from has been put in there, and when the host's come or go.
function module.park()
    if shutNote then
        return
    end
    local now, built, lines = readFields(), {}, {}
    for name, v in pairs(readFields(true)) do
        built[name] = v ~= now[name] and v or nil
    end
    if theirs == nil and not inForce and next(built) == nil then
        return
    end
    theirs = theirs or {}
    add(theirs, inForce and now or hostFields or {})
    add(theirs, built)
    for name, own in pairs(inForce and ownFields or now) do
        lines[#lines + 1] = string.format("%s=%d %s", name, own, table.concat(theirs[name] or {}, " "))
    end
    lines[#lines + 1] = "counts=" .. (counts() or "?")
    lines[#lines + 1] = "from=" .. (began or "?")
    table.sort(lines)
    local text = table.concat(lines, "\n")
    if text ~= parked and put(fieldsPath(), text) then
        parked = text
    end
end

--- What the player's should be, if the save that the game has read has somebody else's.
---
--- In one save nothing ever gets less. So if something is, the file has the others'. (But whoever has deleted theirs has begun anew, and it
--- stays that way.)
---
--- If the game has counted nothing since, nothing but the end of that level has been played, and the player gets back exactly what they
--- had. (Its file may have counted less than the note. Then it is the older one: the game was closed in the middle of a run.) That goes
--- for a file in which nothing is less as well, if one of the values is exactly the others'. Unless another one says that the file is the
--- player's: because it is as it was, or because nobody else's can have become it.
---
--- Else they may have played without us, and we have not seen what. Whoever does that for weeks gets to where the host is: all
--- characters, all shortcuts. So what is more than they had may be what they have reached. It stays, because having too much is
--- better than losing that. Only what is less comes back.
---
--- One of them says nothing by being less: how far the prologue is. A run ends it (`prologueEnds`), and the game may be closed before it
--- writes that. Then the file is the player's, and only that is to be put right in it.
--- @param text string
--- @return table?, table, table? # nil: nothing has to be changed. The others' values. And the prologue, if the file is behind in that
local function rightOnes(text)
    local own, lists, foreign, yours, less, late = {}, {}, false, false, false, nil
    for name, mine, list in text:gmatch("([%a_]+)=(-?%d+)([-%d ]*)") do
        own[name], lists[name] = math.tointeger(tonumber(mine)), {}
        for v in list:gmatch("-?%d+") do
            lists[name][#lists[name] + 1] = math.tointeger(tonumber(v))
        end
    end
    -- (the file of a room's host, which a version before dev133 left here, is nobody's progress in any case)
    local counted, from, count = text:match("counts=([-%d,]+)"), text:match("from=([-%d,]+)"), counts()
    if from ~= nil and count ~= nil and not sameSave(from, count) then
        return nil, lists
    end
    local since = running ~= HOSTS and (counted == nil or count == nil or not sameSave(count, counted))
    for name, now in pairs(readFields()) do
        local mine, others = own[name], lists[name] or {}
        if mine ~= nil then
            local behind = name == "tutorial_state" and now < mine
            late = behind and { [name] = mine } or late
            foreign = foreign or now ~= mine and not behind and has(others, now)
            yours = yours or #others > 0 and (now == mine and not has(others, mine) or not grown(name, others, now))
            less = less or not behind and both(name, mine, now) ~= now
            own[name] = since and both(name, mine, now) or mine
        end
    end
    return (less or not since and foreign and not yours) and own or nil, lists, late
end

--- What the file of the save that the game has read has, if there are somebody else's values in it: until the game writes the next time.
local spoiled = nil

--- The start of the game after a session in somebody's room. `mo_fields` stays until a start finds the player's own values.
local function takeBack()
    local before = PackPath("mo_own_fields.txt") -- (from before dev133, when the host's stood there until the player left)
    local old = read(before)
    if old ~= nil then
        local live = readFields()
        old = old:gsub("([%a_]+)=(-?%d+)", function(name, v) return name .. "=" .. v .. " " .. (live[name] or v) end)
        if running == HOSTS or put(fieldsPath(), old) then
            drop(before)
        end
    end
    local text, shut = old, false
    if text == nil then
        text, shut = get(fieldsPath())
    end
    shutNote = shut
    if text == nil then
        return
    end
    local own, lists, late = rightOnes(text)
    if own == nil and late == nil then
        forget(fieldsPath())
        return
    end
    if own == nil then
        -- (the file is the player's own. The note stays until a start finds that the game has written this as well, but this is all that it
        -- says from here on. With that evening's host in it, whoever reaches by themselves just what that one had would lose it)
        writeFields(late)
        logEvent("save share: the game had not written yet that its prologue is at %d", late.tutorial_state)
        local short = string.format("counts=%s\nfrom=%s\ntutorial_state=%d", text:match("counts=([-%d,]+)") or "?",
            text:match("from=([-%d,]+)") or "?", late.tutorial_state)
        if running ~= HOSTS then
            put(fieldsPath(), short)
        end
        return
    end
    writeFields(own)
    logEvent("save share: the save has the unlocks of somebody in a room. Yours are back")
    if running ~= HOSTS then
        -- (it stays the others' until the game writes it, and it may be closed before it does. So its file may have counted no more than
        -- it had then, whatever the game has counted since: we may have been ticked after a run)
        theirs, began = lists, text:match("from=([-%d,]+)")
        spoiled = running ~= nil and get(ours(SAV, running)) or content -- (whose it is may not be known yet)
        module.park()
    end
end

--- What a floor is built from while we are on somebody's save, where our own is in force just now (src/house.lua).
--- @param name string
--- @return integer?
function module.inPlay(name)
    return not inForce and hostFields ~= nil and hostFields[name] or nil
end

-- ------------------------------------------------------------------- the place
--
-- The engine reads `savegame.sav` once, as the game starts and before any script. If one is in our folder it takes that,
-- else the player's own. It writes the same way, all that it has in its memory: over the one in our folder, or, if there is none
-- at that moment, over the player's own. So there has to be one here exactly as long as the game goes by a mod's.
--
-- The ticks change while the game runs, and the next start needs another one here. A game that is closed can do nothing more,
-- so it has to be there before. In the main menu nothing writes, and from there a game is closed: there the place is for the next
-- start (`coming`). As soon as the player goes on, it is for the game that runs (`running`), as it was. `mo_of` says whose file is in
-- the place. What a mod without the place has here waits as `savegame.sav.<mod>.mo_kept`.
--
-- If a mod was played without us, its own files come here at the start. But the game has read the older `savegame.sav` by then, so
-- it needs one more start. Till then it has the place under another name (`older`), and what the game still writes into
-- it does not count. The mod's text does.

local SETTLE_MS = 1500 -- the game may still be writing as the main menu comes up
local RETRY_MS = 250

local coming = nil      -- whose the game should have at the next start
local tryAt = 0
local menuSinceMs = nil -- when this visit to the main menu began; nil elsewhere

--- Now it is known whose save the game has read.
--- @param mod string
--- @param keep boolean? # `mo_fields` stays for the one that it was till now as well
local function runs(mod, keep)
    local fields = fieldsPath()
    running, placed, parked = mod, mod, nil
    module.park()
    if fields ~= fieldsPath() then
        if parked == nil then
            forget(fieldsPath()) -- (of another file, which had this name before)
        end
        if not keep then
            forget(fields)
        end
    end
    guest = exists(at(SAV, running, "guest"))
end

--- The mod's own comes here.
--- @param name string
--- @param mod string
--- @param had string? # what we have
--- @return boolean # false: it cannot be read or written just now
local function import(name, mod, had)
    local own, shut = readOwn(name, mod)
    if own == nil or own == had then
        return not shut
    end
    local kept, first = at(name, mod, "kept"), at(name, mod, "first")
    if not aside(name, mod, (get(kept))) or not exists(first) and not put(first, own) or not put(kept, own) then
        return false
    end
    if ours(name, mod) == PackPath(SAV) then
        -- what we had is in the place, and stays there for the game that has read it
        if not put(PackPath(SAV .. ".mo_of"), older(mod)) then
            return false
        end
        placed = false
        if running == mod then
            runs(older(mod), true) -- (its own may have been a copy of what we had, from SYNC SAVE DATA)
        end
    end
    if name == SAV and placed == mod then
        placed = false -- (the place was empty till now)
    end
    if name == SAV and had == nil then
        forget(at(SAV, mod, "fields")) -- (the player has deleted the one that it is about, to begin anew)
    end
    noteCommon(name, mod, own) -- (if that fails, `look` sees it the next time)
    logEvent("save share: %s goes on from its own %s", mod, name)
    return true
end

local told = {} -- mod and name -> true: that a file does not count is in the log

--- The game may have ended in the middle of `import` or `sync`. Then the two are the same, and nothing says so. And a new
--- version of the mod may have come into the folder that left the old one's file where it was.
--- @param name string
--- @param mod string
--- @param have string? # what we have
local function look(name, mod, have)
    local own = readOwn(name, mod)
    local before, version = common(name, mod)
    if own == nil then
        return
    elseif own == have then
        noteCommon(name, mod, own)
    elseif own == before then
        writeCommon(name, mod, own)
    elseif before ~= nil and version ~= (versionOf(mod)) and not unread and not told[mod .. name] then
        told[mod .. name] = true
        logEvent("save share: %s is another version now, and has another %s in its folder. That may have come with it, so it does not count",
            mod, name)
    end
end

--- What a mod has by itself comes here if we have nothing yet, or if it was played without us since. Not while it runs.
--- @param mod string
--- @return boolean # false: something cannot be read or written just now
local function take(mod)
    local have, _, hidden = {}, whose()
    unread = false
    for _, name in ipairs(FILES) do
        local data, shut = get(ours(name, mod))
        if shut or hidden then
            return false
        end
        have[name] = data
        look(name, mod, data)
    end
    local alone, done = playedAlone(mod), true
    if unread then
        return false
    end
    for _, name in ipairs({ SAV, DAT }) do
        local had = have[name]
        -- (an empty text: the mod has thrown away what it had, or there never was anything)
        if alone or had == nil or had == "" and (name == SAV or common(name, mod) == nil) then
            done = import(name, mod, had) and done
        end
    end
    return done and not unread
end

--- Whoever has the place gets their file back.
--- @return boolean # the place is empty
local function clearPlace()
    local place = PackPath(SAV)
    local data, shut = read(place)
    if data == nil then
        return not shut
    end
    local mod, hidden = whose()
    if hidden then
        return false
    end
    mod = mod or UNKNOWN
    if mod == running then
        content = data
    end
    if mod == HOSTS or data == "" then
        return drop(place)
    end
    local kept = at(SAV, mod, "kept") -- (one that is there already is of before)
    local had, closed = get(kept)
    return not closed and (had == data or aside(SAV, mod, had)) and forget(kept) and move(place, kept)
end

--- @param mod string
--- @return boolean
local function fillPlace(mod)
    local place, kept = PackPath(SAV), at(SAV, mod, "kept")
    local have, shut = get(kept)
    if have ~= nil and have ~= "" then
        return move(kept, place) or put(place, have)
    elseif mod == running then
        return content ~= nil and put(place, content) -- else the game would write it over the player's own
    end
    return not shut
end

--- The place is for `mod` from now on. It can be called again, and goes on where it was stopped.
--- @param mod string? # nil: for nobody, so the game has the player's own save
--- @return boolean
local function placeFor(mod)
    local place, mark = PackPath(SAV), PackPath(SAV .. ".mo_of")
    if mod == nil then
        return clearPlace() -- (its name stays there. If the game goes on, a rename is enough, also on a full disk)
    elseif whose() ~= mod and not (clearPlace() and put(mark, mod)) then
        return false
    end
    return exists(place) or fillPlace(mod)
end

--- @param want string?
--- @return boolean
local function change(want)
    placed = false
    -- (one that is ticked just now does not run yet, so this is where it comes here)
    if want ~= nil and want ~= running and texts[want] == nil and not take(want) or not placeFor(want) then
        return false
    end
    placed = want
    return true
end

--- If the game should write as it is closed after all, it writes over what the next start goes by. Nobody knows of a case, but
--- nobody can say that there is none either. So that one is kept beside it, for the player to put back.
local function keepBefore()
    local files = { [SAV] = PackPath(SAV .. ".mo_before"), [SAV .. ".pl"] = PackPath(SAV .. ".pl.mo_before") }
    if coming ~= nil then
        files = { [PackPath(SAV)] = at(SAV, coming, "before") }
    end
    for from, to in pairs(files) do -- (the player's are in the game's folder. `.pl` is Playlunky's `use_playlunky_save`)
        local data = read(from)
        if data ~= nil and data ~= "" then
            put(to, data)
        end
    end
end

--- Whose the place has to be now. Nothing to do in nearly every frame.
--- @param now integer
--- @param loads boolean? # there may be no other frame before the game writes
local function tendPlace(now, loads)
    local rest = menuSinceMs ~= nil and now - menuSinceMs >= SETTLE_MS
    local want = running
    if rest then
        want = coming
    end
    if pending ~= nil or want == placed or now < tryAt and not loads then
        return -- (`pending`: it is as it was, for the game that runs)
    end
    tryAt = now + RETRY_MS
    if not change(want) then
        return
    end
    if rest then
        keepBefore()
    end
    logEvent("save share: savegame.sav is %s for %s", want ~= nil and "that of " .. want or "the player's own",
        rest and "the next start" or "the game that runs")
end

-- ---------------------------------------------------------- the ticks

--- Which of the ticked mods a file is for: one that has something for it, of those the one with files of its own (there is
--- never more than one, see packSetup's `plan`), and else the one that has the place already.
--- @param name string
--- @param ticked table # { mods = the ticked mods, first = the one with files of its own }
--- @param guess boolean? # there is a file, and nobody wrote down whose it is. It is for one of them in any case
--- @return string?
local function ownerOf(name, ticked, guess)
    local owner, most = nil, guess and -1 or 3
    for _, mod in ipairs(ticked.mods) do
        local own, shut = readOwn(name, mod)
        local keeps = own ~= nil or shut or exists(ours(name, mod)) or name == DAT and saving[mod] == true
        local has = running == mod or running == older(mod)
        local points = (keeps and 4 or 0) + (mod == ticked.first and 2 or 0) + (has and 1 or 0)
        if points > most then
            owner, most = mod, points
        end
    end
    return owner
end

--- An older version had one text for all, and had one mod after the other write it. So it is the last one's. (As a rule. If the numbers of
--- their callbacks happen to share a bucket, the engine calls the later one first: "the order hosted callbacks run in", src/determinism.lua.)
---
--- One that was ticked then and does not run any more may have written it after that one, and nobody can ask it if it keeps a text. All of
--- them were given it at each start. So each of those gets it once more, and goes its own way from there.
--- @param ticked table # the ticks that it was left with, in the order in which they ran
--- @return string[], boolean # whose it can be, and whether that is a guess
local function lastToSave(ticked)
    local last, several, known, out = nil, false, {}, {}
    for _, handler in ipairs(ModHost ~= nil and ModHost.saveHandlers or {}) do
        for _, mod in ipairs(ticked.mods) do
            if handler.mod == mod and mod ~= last then
                last, several = mod, last ~= nil
            end
        end
    end
    for _, mod in ipairs(mods) do
        known[mod] = true
    end
    local behind = last == nil
    for _, mod in ipairs(ticked.mods) do
        behind = behind or mod == last
        several = several or not known[mod] and #ticked.mods > 1
        if mod == last or behind and not known[mod] then
            out[#out + 1] = mod
        end
    end
    return out, several
end

--- An older version's file gets the name of the mod whose it is.
--- @param name string
--- @param from string # where it is
--- @param ticked table
--- @return boolean # it is there, or there was nothing
local function give(name, from, ticked)
    local data, shut = read(from)
    if data == nil or data == "" then
        return not shut and drop(from)
    end
    local whom, several = { ownerOf(name, ticked, true) or UNKNOWN }, false
    if name == DAT then
        local last, guess = lastToSave(ticked)
        whom, several = last[1] ~= nil and last or whom, guess
    end
    if several and not aside(name, UNKNOWN, data) then
        return false -- (for the player to put it where it belongs)
    end
    for n, mod in ipairs(whom) do
        local kept = at(name, mod, "kept")
        local had, closed = get(kept)
        if closed or had ~= data and not aside(name, mod, had) or name == DAT and not put(at(DAT, mod, "played"), "") then
            return false -- (`mo_played`: it was played, or there would be none)
        end
        -- (moved in the end: on a full disk there is no room for another one)
        if n < #whom and not put(kept, data) or n == #whom and not (forget(kept) and move(from, kept)) then
            return false
        end
        logEvent("save share: %s of an older version is that of %s", name, mod)
    end
    return true
end

local settled = false -- the mods of this session run

--- What versions before dev133 left: one `save.dat` for all mods, and a `savegame.sav` with nobody's name to it. If the game was
--- closed in somebody's room, both are the host's, and the player's own are beside them as `mo_mine`. `mo_absent` says that
--- there was none (`mo_mine` is a former host's then). The host's goes first. After an end in the middle it would be taken for the
--- player's.
--- @param ticked table
--- @return boolean # nothing is left
local function takeOver(ticked)
    local all = true
    for _, name in ipairs(FILES) do
        local place, mine, absent = PackPath(name), PackPath(name .. ".mo_mine"), PackPath(name .. ".mo_absent")
        local none = exists(absent)
        local hosts, done = none or exists(mine), true
        if name == DAT and not settled and (hosts or exists(place)) then
            done, hosts = false, false -- (which of them keep a text shows when they run)
        elseif name == DAT then
            done = hosts and drop(place) or not hosts and give(DAT, place, ticked)
        elseif exists(place) then
            local mod, shut = whose()
            if hosts then
                mod, shut = HOSTS, false -- (it stays while this game runs, which has read it)
            end
            mod = mod or not shut and ownerOf(SAV, ticked, true) or UNKNOWN
            done = not shut and put(PackPath(SAV .. ".mo_of"), mod)
            if done and running == UNKNOWN and mod ~= UNKNOWN then
                runs(mod)
            end
        end
        if done and hosts then
            done = (none and drop(mine) or not none and give(name, mine, ticked)) and drop(absent)
        end
        all = all and done
    end
    return all
end

local ticks = nil     -- the ticks as they are now, as `ownerOf` wants them
local owed = {}       -- mod -> when it is tried again: something of it could not be read or written at the start (`tryAgain`)
local OWED_MS = 1000  -- (all of its files are read for that)

--- What cannot be moved now is tried again later (`tryAgain`). Till then the place stays as it is, and the mods' texts are not
--- touched: what is left over may be the progress that a mod should have.
--- @param ticked table # the ticks that it was left with
--- @return boolean # nothing is left
local function adopt(ticked)
    pending = pending or ticked
    if takeOver(pending) then
        pending = nil
    end
    return pending == nil
end

--- The next start gets the `savegame.sav` that it needs. If this one should have had it already, the player is asked for one more.
local function lookAhead()
    coming = ownerOf(SAV, ticks)
    if coming == running then
        return
    end
    -- the ticks changed, and then the game was not closed from the main menu, or the mod was played without us
    logEvent("save share: the game has read the savegame.sav of %s. It should have that of %s, and needs one more start",
        running or "the player", coming or "the player")
    if NetMenuUI ~= nil and NetMenuUI.showRestartNotice ~= nil then
        pcall(NetMenuUI.showRestartNotice)
    end
end

--- The mods that run get what they should have here.
local function comeHere()
    for _, mod in ipairs(ticks.mods) do
        owed[mod] = not take(mod) and get_ms() or nil
    end
    lookAhead()
end

--- The ticks have changed (packSetup). The game goes on until it is closed, with the mods that it has.
--- @param before table # what was ticked, as `ownerOf` wants it
--- @param after table # what is now
--- @return string[] # what will be
function module.handOver(before, after)
    if not settled then
        adopt(before) -- (a change from the last session, made at this start)
    end
    local was = coming
    ticks = after
    coming = ownerOf(SAV, ticks)
    if coming == was then
        return {}
    end
    local step = "savegame.sav: the next start has " .. (coming ~= nil and "that of " .. coming or "your own")
    logEvent("save share: %s", step)
    return { step }
end

--- At the start of the game: whose save it has read, and whose it should have. After hosting, because only a mod that has run has
--- said whether it keeps anything, and before the first update, in which they load it.
function module.settle()
    if ModHost == nil or ModHost.requestedPacks == nil then
        return
    end
    ticks = {
        mods = ModHost.requestedPacks() or {},
        first = PackSetup ~= nil and PackSetup.assetHolder ~= nil and PackSetup.assetHolder() or nil,
    }
    settled = true
    -- (a sync may have been cut off in the middle, and that mod's tick is gone since. Nobody else looks there then, but it may be started by itself)
    for _, mod in ipairs(SetupUI ~= nil and SetupUI.installed ~= nil and SetupUI.installed() or {}) do
        for _, name in ipairs(FILES) do
            recover(ownPath(name, mod))
            drop(ownPath(name, mod) .. ".mo_new")
        end
    end
    if adopt(ticks) then
        comeHere()
    else
        logEvent("save share: what an older version of Modded Online left cannot be moved now. It is tried again")
    end
end

-- --------------------------------------------------------- a change of screen

--- Every GUI frame, and as a load begins and its floor is about to be built (EventSync), because not every load has frames before it.
--- @param loads boolean?
--- @param to integer? # where that load goes, if it is not on its way yet
function module.tend(loads, to)
    local screen, loading = nil, nil
    pcall(function()
        local st = get_local_state()
        screen, loading = st.screen, st.loading
        to = to or loading ~= FADE.NONE and st.screen_next or screen
    end)
    if to == nil then
        return
    end
    local before, plays = inForce, to >= SCREEN.CAMP and to <= SCREEN.TRANSITION
    lend(plays)
    if ended ~= nil and (screen < SCREEN.CAMP or screen ~= ended and to == SCREEN.LEVEL) then
        playsAgain()
    end
    if plays and not inForce and ended == nil then
        noteOwn()
    end
    if loads or inForce ~= before then
        module.park()
    end
    local now = get_ms()
    -- (whoever goes on from there goes to a screen behind it. The main menu may also fade out because the game is being closed)
    if screen ~= SCREEN.MENU or to > SCREEN.MENU then
        menuSinceMs = nil
    elseif menuSinceMs == nil and loading == FADE.NONE then
        menuSinceMs = now
    end
    tendPlace(now, loads)
end

-- Our own tick in Playlunky's panel can be taken away while the game runs. We are told so once, and then the game goes on without us.
-- So everything has to be the player's own by then, and the place for the game that runs.
--
-- But whenever the game is closed its scripts end with the same word. Then the place has to stay as it is, for the next start. A tick
-- is taken away with a click into the game's window, and nobody closes the game with one. So the mouse tells the two apart.

local CLICK_MS = 500
local clickedMs = nil -- when its button was down in the main menu

local function lookAtTheMouse()
    if menuSinceMs ~= nil and placed ~= running then
        pcall(function() clickedMs = get_io().mousedown[1] and get_ms() or clickedMs end)
    end
end

function module.off()
    if House ~= nil then
        House.release()
    end
    lend(false)
    module.park()
    if placed ~= running and (menuSinceMs == nil or clickedMs ~= nil and get_ms() - clickedMs < CLICK_MS) and change(running) then
        logEvent("save share: our own tick is gone. savegame.sav is that of %s for the game that runs", running or "the player")
    end
end

if ON.SCRIPT_DISABLE ~= nil then
    set_callback(function()
        SafeCall("saveShare:off", module.off)
    end, ON.SCRIPT_DISABLE)
end

-- These two write the game's save at once, wherever a mod calls them.
for _, name in ipairs({ "save_progress", "load_death_screen" }) do
    local real = _G[name]
    if type(real) == "function" then
        _G[name] = function(...)
            lend(false)
            if placed ~= running then
                change(running)
            end
            local out = table.pack(real(...))
            module.tend()
            return table.unpack(out, 1, out.n)
        end
    end
end

-- ------------------------------------------------------------------ in a room
--
-- Everybody plays on one player's progress, that of the room's host. It goes out whole: every mod's text and the values of `savegame`
-- in one. All that is said in a room comes to every game in the same order, the start of a run among it, and what somebody says comes
-- back to them as well. So whoever takes it where it stands in that order is on the same as everybody else. It is said as one of two things:
--
--  * "room": WHAT THE NEXT RUN IS PLAYED ON. The room's host says theirs right before every run. Whichever game is about to ask the relay for
--    one asks the host first, and waits until all of it is through (`mayStart`). So whatever has made two games differ ends with the next
--    run: something bought in the camp, something reached on one game alone, a message that was lost. It is taken as that run begins,
--    which may be an instant restart, without the camp (`beforeRun`). While no run is on it is said to whoever is new and when it has
--    changed as well, and taken at once.
--    Until the start is there everybody plays on, and what the host reaches by then the others do not have. Then that run begins once
--    more, with it (`onceMore`). And a screen that is loading as the start is heard comes to its end first. That can be a door, on some of the
--    games. So each looks at itself again right before its own warp into the run (`atOurWarp`).
--    What has come through whole last is what counts. The relay sees to it that this is the same for every game: it passes on nothing from
--    somebody who does not have the room at that moment, nor what a run has overtaken. And it says with the start whether everybody in it
--    has it (`word`). If somebody has not, it counts for nobody. That is for a fault only: if whoever has the room is not heard, the start
--    waits until they are, or until they are out of the room and the next one has it.
--  * "run": WHAT THE RUN THAT IS ON IS PLAYED ON. Its world host says what the mods have come to by now, to who is out of that run.
--    When somebody is new, when it has changed, and right before the run itself goes to who comes in at a door (`beforeJoin`).
--
-- Nobody who is in a run takes anything. The mod of everybody else would be further on than that. And if no mod here keeps anything,
-- nobody says anything. Everybody plays on their own, and what they unlock in the game is theirs. So it is as well if the host has more
-- than can be shared (`saveown`).
--
-- The host is who has been in the room the longest, and has it again when they are back after a crash. The next one has their progress
-- already. If the one before may be back in a moment, the room stays on it so long. Else, from the next run on, the progress of the one who
-- has the room now counts, because nothing that is reached on somebody else's is ever written down (`saysOwn`).
--
-- A host who comes back into a run that is on comes with their own. What the others have reached since is no part of it, and what they
-- reach from there on counts for them. If that does not work out, they take what the others are on for that run (`ownFirst`). The next
-- one is on theirs either way.

--- Bytes per event. The wire is UDP through the relay, so a part and its envelope have to fit into one datagram. (By three, so that
--- each part can be written as base64 by itself.)
local PART = 600

--- Parts per frame. HDmod's text is some 40 of them. All in one frame would be sent again all in one frame.
local PER_FRAME = 4

--- Who plays has their input on the same line, and the relay passes on only so much of one player (server/intake.py). So in a run there are so
--- many ms between two parts, unless somebody comes in at this door.
local RUN_GAP_MS = 35

--- Parts that a save may have, on both sides: 1.2 MB, many times what one has.
local MOST_PARTS = 2000

--- One of more bytes does not go out once more right before a run is handed over: the run would have to wait for it.
local LARGE = 60000

local AGAIN_MS = 3000       -- it goes out anew so long after the last time at the earliest. Later if it is large
local LOOK_MS = 500         -- how often it is looked if something has changed. Less often if it is large
local ASK_MS, ASK_TIMES = 4000, 5
local START_MS = 35000      -- for so long a start waits without anything coming. Whoever is not heard is out of the room after 15 s, after 30 if they
                            -- were loading something, and whoever hears nothing themselves after 15 (server.py). Then the next one has it
local TELL_MS = 1500        -- ...and after so long the player reads why
local REPEAT_MS = 1000      -- it asks once more after so long at the earliest, if the answer is from before the last one came into the room
local STILL_MS = 1500       -- a start that waits looks every frame. If it has not looked for so long, the next one is another start
local KEPT_MS = 120000      -- the relay's PLACE_KEPT_S
local ROLES = { "run", "room" }

--- While we are in a room. nil: we are in none.
---   says          by role, if it is ours to say: { who = the slots that could do with it as of the last frame, sent = what we have
---                 said last (`say`), asked = somebody has asked for it }
---   starts        somebody is about to ask for a run, and whoever has the room has not said all of theirs for it yet. It is the number of the
---                 run that they are in, or 0. Our own mods save for that, so we do not do it in a run that they are not in: it goes on
---   start         ...and it is this game that asks: { who, sinceMs, atMs, askedMs, awaits, movedMs, said, told }, see `mayStart`. `said`: who has
---                 said theirs for a start since, and up to whom that goes: the how manieth in the room the last one was whom they knew of as it
---                 began. `awaits`: no answer to our last question yet
---   hostSinceMs   since when the room is ours
---   partMs        when the last part went out
---   incoming      what has come and is not whole yet, our own as well
---   began         the number of the run that has begun last since we are in the room. It goes along with all that we say, for the relay
---   forNext       what has come whole last for the next run since then. `taken`: we are on it already. `n`: the how manieth in the room whoever has
---                 said it was, because somebody else can be in that slot by now
---   forThis       what has come whole for the run that is on and is not taken yet
---   taken         what we have taken last for that. `played`: we have been in that run with it, and are further on by now
---   goes          we are on our way into the run that has begun: { set = what everybody is on in it, has = what the mods had as we heard of it,
---                 alone, twice = we had asked for it to begin once more }, see `atOurWarp`
---   behind        the run that has begun has to begin once more (`onceMore`). `again`: we have asked for that
---   first         we come into a run at a door, and our own prologue is over once we are really in it (`areIn`). None of the four outlives the run
---   heard, heardMs, asks   one has come whole; when the last part came; how often we have asked
local room = nil
local generation = 0        -- counts what we have sent, so that no part of an older one can be mixed in
local lastResult = nil      -- what the SYNC SAVE DATA button did last

local B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
local B64DEC = {}
for i = 1, 64 do
    B64DEC[B64:sub(i, i)] = i - 1
end

--- @param data string
--- @return string
local function b64encode(data)
    local out, i, n = {}, 1, #data
    while i <= n do
        local a = data:byte(i)
        local b = data:byte(i + 1)
        local c = data:byte(i + 2)
        local v = a << 16 | (b or 0) << 8 | (c or 0)
        out[#out + 1] = B64:sub((v >> 18 & 63) + 1, (v >> 18 & 63) + 1)
            .. B64:sub((v >> 12 & 63) + 1, (v >> 12 & 63) + 1)
            .. (b ~= nil and B64:sub((v >> 6 & 63) + 1, (v >> 6 & 63) + 1) or "=")
            .. (c ~= nil and B64:sub((v & 63) + 1, (v & 63) + 1) or "=")
        i = i + 3
    end
    return table.concat(out)
end

--- @param text string
--- @return string
local function b64decode(text)
    local out, acc, bits = {}, 0, 0
    for ch in text:gmatch("[^=%s]") do
        local v = B64DEC[ch]
        if v ~= nil then
            acc = (acc << 6 | v) & 0xFFFFFF
            bits = bits + 6
            if bits >= 8 then
                bits = bits - 8
                out[#out + 1] = string.char(acc >> bits & 255)
            end
        end
    end
    return table.concat(out)
end

--- @return table? # `room`, from the first moment on: what comes with the relay's answer to our JOIN can be all that a run needs
local function here()
    if room == nil and Network.isActive() then
        room = { says = {}, incoming = {}, asks = 0, heardMs = get_ms() }
    end
    return room
end

--- @return boolean # are we playing on somebody else's progress?
function module.borrowing()
    return lent ~= nil or hostFields ~= nil
end

--- What the SYNC SAVE DATA button did last, for its label.
--- @return string?
function module.lastResult()
    return lastResult
end

-- ................................................................ what a mod is on

--- Every mod says what it has just now, before somebody's texts go to the mods here, or ours to theirs. One that has never saved has no
--- text yet, and a loader may take an empty one for no news (the example in Overlunky's source does). Then it would stay on what it
--- has in its memory: on the host's when the player has left, and write that down as theirs. And others save only now and
--- then. Not in a run: a mod that does something else as it saves would do it on this game alone.
local function everyModSaves()
    noteLate()
    for _, mod in ipairs(mods) do
        if saving[mod] and not hasToLoad(mod) then
            ModHost.saveNow(mod)
        end
    end
end

--- What a mod would save now. It goes nowhere.
--- @param mod string
--- @return string? # nil: nothing. One that saves only what is new has said all already (`everyModSaves`)
local function wouldSave(mod)
    if hasToLoad(mod) then
        return nil
    end
    probing = { mod = mod }
    ModHost.saveNow(mod)
    local text = probing.text
    probing = nil
    return text
end

--- Does a mod still have something of the host's that the player does not have? A loader that only adds to what is there keeps it.
--- @param now string # what it has
--- @param own string # what it was given
--- @param host string
--- @return boolean
local function hasTheirs(now, own, host)
    local known, others = {}, {}
    for word in own:gmatch("[^,;{}%[%]%c]+") do
        known[word] = true
    end
    for word in host:gmatch("[^,;{}%[%]%c]+") do
        others[word] = true
    end
    for word in now:gmatch("[^,;{}%[%]%c]+") do
        if others[word] and not known[word] then
            return true
        end
    end
    return false
end

--- A mod gets the text that it should have now. One that puts its unlocks into `savegame` as it loads would put the host's into the player's
--- own, where these are in force just now. And the host's come along as the host has them.
--- @param mod string
--- @return boolean # it has one that loads, and that did not fail
local function giveText(mod)
    local before = lent ~= nil and readFields() or nil
    local ran = ModHost.reloadSaveData(mod) > 0
    for name, v in pairs(before ~= nil and readFields() or {}) do
        if before[name] ~= v then
            writeFields({ [name] = before[name] })
        end
    end
    return ran
end

local odd = {} -- mod -> true: it is in the log that it does not go by what it is given

--- One mod goes by somebody's text, here in the memory only.
--- @param mod string
--- @param text string
--- @return integer, integer # 1: it has loaded it. 1: it had it already
local function takes(mod, text)
    lent[mod] = text
    local now = wouldSave(mod)
    if now ~= nil and saysTheSame(now, text) then
        return 0, 1
    end
    local ran = giveText(mod) and 1 or 0
    now = wouldSave(mod)
    local own, stays = ownText(mod), nil
    if text ~= "" then
        stays = now ~= nil and not saysTheSame(now, text) and "says something else than the text that it was given. (Does it add that"
            .. " to what it had, or load only once?)"
    else
        stays = own ~= "" and (now == nil or saysTheSame(now, own)) and "got no text, because the host's has never saved, and may"
            .. " have stayed on yours."
    end
    if stays and not odd[mod] then
        odd[mod] = true
        logEvent("save share: %s %s It may build something else here than for the others", mod, stays)
    end
    lent[mod] = now or text -- (as if it had saved: one that adds still has what it was on before)
    return ran, 0
end

--- From here on what somebody else has counts, here in the memory only.
--- @param set { texts: table<string, string>, values: table<string, integer>, from: integer }
local function goBy(set)
    everyModSaves()
    lend(false) -- (those of the one before)
    if hostFields == nil then
        ownFields = readFields()
    end
    hostFields, lent = set.values, {}
    module.tend() -- the values first, so that a mod that is given its text finds them
    local ran, had = 0, 0
    for _, mod in ipairs(mods) do
        if saving[mod] then
            local loads, has = takes(mod, set.texts[mod] or "")
            ran, had = ran + loads, had + has
        end
    end
    logEvent("save share: now on the progress that %s said (%d mod(s) loaded it, %d had it; yours is as it was when you leave)",
        set.from == Network.slot and "we have" or "slot " .. set.from .. " has", ran, had)
end

--- Our own counts again.
--- @return integer # how many mods have loaded it
local function goHome()
    local host, ran = lent, 0
    lend(false)
    module.park()
    lent, hostFields, ownFields = nil, nil, nil
    ended = atPlay()
    for _, mod in ipairs(host ~= nil and mods or {}) do
        if saving[mod] then
            local values = readFields()
            ran = ran + (giveText(mod) and 1 or 0)
            local own, now = textOf(mod), wouldSave(mod)
            if now == nil and own == "" then
                now = host[mod] -- (nobody can say if it has begun anew)
            end
            local before = mixed[mod] ~= nil and mixed[mod].now or "" -- (what it still has of an earlier host's)
            local theirs = now ~= nil and hasTheirs(now, own, (host[mod] or "") .. "\n" .. before)
            mixed[mod] = theirs and { was = now, now = now } or nil
            if theirs then
                -- it stays out of the file until something new is reached with it (`context`)
                writeFields(values)
                logEvent("save share: %s has kept something of the host's. It has to be started again to be on yours alone", mod)
                pcall(toast, string.format("%s still has something of the room's. Restart the game before you play alone", mod))
            end
        end
    end
    return ran
end

-- ................................................................ who says it

--- @return boolean
local function keepsAny()
    noteLate()
    return #mods > 0 and (running ~= nil or next(saving) ~= nil)
end

--- The room is ours. May somebody be back in a moment who had it before? (A relay before 1.0.37 does not say it. Then we count by ourselves,
--- if what we are on is somebody else's.)
--- @return boolean
local function theyMayBeBack()
    local awaits = Network.awaitsHost
    if awaits == nil then
        awaits = lent ~= nil
    end
    return awaits and get_ms() - (room.hostSinceMs or get_ms()) < KEPT_MS
end

--- ...and do we say our own, or still theirs?
--- @return boolean
local function saysOwn()
    return lent == nil or not theyMayBeBack()
end

--- Is the room ours? With another connection the list of who is there is from before, until the first one of this connection has come.
--- @return boolean
local function hasRoom()
    return Network.lobbyN ~= nil and Network.isHost()
end

--- Is it ours to say?
--- @param role string
--- @return boolean?
local function isOurs(role)
    if not keepsAny() then
        return false
    elseif role == "run" then
        return Network.isWorldHost()
    elseif Network.isInRun() then
        return hasRoom() and room.starts ~= nil and room.starts == Network.inputEpoch
    end
    return hasRoom() and (room.starts ~= nil or Network.roomStarted == false)
end

--- @param role string
--- @return table? # what we have said as that. nil: it is not ours to say
local function saysAs(role)
    room.says[role] = isOurs(role) and (room.says[role] or { who = {} }) or nil
    return room.says[role]
end

--- Who could do with it? In a run those who are out of it.
--- @param role string
--- @return table<integer, any>, boolean # by slot: the how manieth in the room that was, and is there anybody
local function listeners(role)
    local out = {}
    local function look(who)
        local slot = type(who) == "table" and math.tointeger(tonumber(who.slot)) or nil
        if slot ~= nil and slot ~= Network.slot
            and (role == "room" or not InputSync.inRoster(slot) or InputSync.isGone(slot)) then
            out[slot] = who.n or true
        end
    end
    for _, player in ipairs(Network.lobbyPlayers or {}) do
        look(player)
    end
    look(Network.lobbySim)
    return out, next(out) ~= nil
end

--- @return integer # the how manieth in the room whoever has come last was, as far as we have heard. 0: a relay before 1.0.37 does not say it
local function lastOne()
    local last = 0
    local function look(who)
        last = math.max(last, type(who) == "table" and math.tointeger(tonumber(who.n)) or 0)
    end
    for _, player in ipairs(Network.lobbyPlayers or {}) do
        look(player)
    end
    look(Network.lobbySim)
    return last
end

--- Is there somebody among them who was not there in the last frame? It can be another one with the same slot, or the same one with another
--- connection, who is on their own again.
--- @param says table
--- @param who table<integer, any>
--- @return boolean
local function anyNew(says, who)
    local before = says.who
    says.who = who
    for slot, n in pairs(who) do
        if before[slot] ~= n then
            return true
        end
    end
    return false
end

--- All of it as one text: the values, and behind them every mod's. One that has nothing yet goes along with nothing, because the others'
--- mods have to begin anew as well then.
--- @param own boolean # the player's own, also while they are on somebody else's
--- @return string
local function everything(own)
    local values, words = nil, {}
    if own then
        values = inForce and ownFields or readFields()
    else
        values = not inForce and hostFields or readFields()
    end
    for _, name in ipairs(SAVEGAME_FIELDS) do
        if values[name] ~= nil then
            words[#words + 1] = string.format("%s=%d", name, values[name])
        end
    end
    local parts = { string.pack("<s4s4", "", table.concat(words, " ")) }
    for _, mod in ipairs(mods) do
        if saving[mod] then
            local text = nil
            if own or lent == nil then
                text = mixed[mod] ~= nil and mixed[mod].now or ownText(mod)
            end
            parts[#parts + 1] = string.pack("<s4s4", mod, text or textOf(mod))
        end
    end
    return table.concat(parts)
end

--- @param blob string
--- @return table<string, string>?, table<string, integer> # mod -> text, and the values. nil: that is none
local function takeApart(blob)
    local out, values, from = {}, {}, 1
    local ok = pcall(function()
        while from <= #blob do
            local mod, text
            mod, text, from = string.unpack("<s4s4", blob, from)
            out[mod] = text
        end
    end)
    if not ok or out[""] == nil then
        return nil, values
    end
    for _, name in ipairs(SAVEGAME_FIELDS) do
        local v = math.tointeger(tonumber((" " .. out[""] .. " "):match(" " .. name .. "=(%d+) ")))
        if v ~= nil and v < 2 ^ 32 then -- (`characters` has a bit for each, up to the highest)
            values[name] = v
        end
    end
    out[""] = nil
    return out, values
end

--- @return integer? # the how manieth in the room whoever has it is. nil: a relay before 1.0.37 does not say it
local function firstOne()
    local first = Network.lobbyPlayers[1]
    return first ~= nil and math.tointeger(tonumber(first.n)) or nil
end

--- All of it goes out, some parts with every frame. A new one takes the place of what was still under way.
--- @param role string
local function say(role)
    if role == "room" then
        everyModSaves() -- (if we are in a run, all who are in it have voted for another one. So whatever a mod does as it saves does no harm)
    end
    local own = role == "room" and saysOwn()
    local blob, now = everything(own), get_ms()
    local sent = { role = role, own = own, blob = blob, n = math.max(1, math.ceil(#blob / PART)), next = 1, atMs = now, lookedMs = now,
        starts = room.starts, upTo = lastOne(), began = room.began }
    if sent.n > MOST_PARTS then
        if room.large == nil then
            logEvent("save share: the mods' save data has %d bytes, too large to share. Everybody plays on their own", #blob)
            pcall(toast, "Your mods' save data is too large to share, so everybody plays on their own")
        end
        room.large, sent.next = true, sent.n + 1
        if role == "room" then
            Network.sendEvent("saveown", { w = firstOne(), e = room.began, s = room.starts and 1 or nil })
        end
    else
        generation = generation + 1
        sent.g = generation
        logEvent("save share: %s goes out %s, number %d in %d part(s)", (own or lent == nil) and "our progress" or "the progress that we are on",
            role == "run" and "to who is out of the run" or room.starts and "to the room, for the next run" or "to the room", generation, sent.n)
    end
    room.says[role].sent, room.says[role].asked = sent, nil
end

--- @param sent table
--- @param most integer
local function sendParts(sent, most)
    for i = sent.next, math.min(sent.n, sent.next + most - 1) do
        Network.sendEvent("savedata", { g = sent.g, f = DAT, c = 1, i = i, n = sent.n, r = sent.role == "run" and 1 or nil,
            w = firstOne(), e = sent.began, u = sent.upTo, s = sent.starts and 1 or nil, o = sent.own and 1 or nil,
            d = b64encode(sent.blob:sub((i - 1) * PART + 1, i * PART)) })
        sent.next, room.partMs = i + 1, get_ms()
    end
end

--- Has something changed since we have said it?
--- @param sent table
--- @return boolean
local function isNews(sent)
    return sent.own ~= (sent.role == "room" and saysOwn()) or sent.blob ~= everything(sent.own)
end

--- Does somebody come in at the next door of this run?
--- @return boolean
local function somebodyComes()
    return Joins ~= nil and next(Joins.doors) ~= nil or ServerReturn ~= nil and ServerReturn.ask ~= nil
end

--- How many parts go out in this frame. While somebody plays only a few do, unless something waits for them.
--- @param role string
--- @return integer
local function pace(role)
    if role == "room" or somebodyComes() then
        return PER_FRAME
    end
    return get_ms() - (room.partMs or 0) >= RUN_GAP_MS and 1 or 0
end

--- Every frame.
local function speak()
    if room.starts and hasRoom() and not keepsAny() then
        room.starts = nil
        Network.sendEvent("saveown", { w = firstOne(), e = room.began, s = 1 }) -- (their game has asked, so it has something that ours does not have)
    end
    for _, role in ipairs(ROLES) do
        local says = saysAs(role)
        local who, anybody = listeners(role)
        local new, sent, now = says ~= nil and anyNew(says, who), says ~= nil and says.sent or nil, get_ms()
        if says == nil then
            sent = nil -- (it is somebody else's to say)
        elseif not anybody then
            if role == "room" and lent ~= nil and not Network.isInRun() then
                logEvent("save share: nobody else is in the room, so our own progress counts (%d mod(s) loaded it)", goHome())
            end
        elseif sent == nil or new or role == "room" and room.starts and not sent.starts then
            say(role)
        elseif sent.next <= sent.n then
            sendParts(sent, pace(role))
        elseif now - sent.lookedMs >= math.max(LOOK_MS, #sent.blob // 100) then
            sent.lookedMs = now
            if now - sent.atMs >= math.max(AGAIN_MS, #sent.blob // 20) and (says.asked or isNews(sent)) then
                say(role)
            end
        end
    end
end

--- Somebody asks for it. They are about to ask for a run (`s`), and whoever has the room says theirs for that. Or they have just come, and what
--- was on its way by then did not reach them whole. (Our own question comes back to us as well.)
--- @param payload table
function module.onSaveAsk(payload)
    if here() == nil then
        return
    elseif type(payload) == "table" and payload.s == 1 then
        if not Network.isInRun() or room.starts ~= Network.inputEpoch then -- (else somebody in the run waits for it, and that goes first)
            room.starts = math.tointeger(tonumber(payload.e)) or 0
        end
        return
    end
    for _, says in pairs(room.says) do
        says.asked = true
    end
end

--- @param start table
local function askFor(start)
    start.askedMs, start.awaits = get_ms(), true
    Network.sendEvent("saveask", { s = 1, e = Network.isInRun() and Network.inputEpoch or nil })
end

--- This game is about to ask for a run, and asks here every frame until it may. Whoever has the room says all of theirs once more, and the run
--- begins when that is through, because then it is ahead of the start for everybody. (Whoever has it already notices nothing.)
---
--- Somebody has come meanwhile, and whoever has the room may not have heard that yet as they answered: what says who is there can be lost. For
--- them that was the whole answer. So they are asked again, or this start stood until its time was over (dev133). Once for each answer: a question
--- that comes to them as one of them is just through makes them say all of it another time.
--- @return boolean
function module.mayStart()
    if here() == nil or not keepsAny() then
        return true
    end
    local who, anybody = listeners("room")
    local now, start = get_ms(), room.start
    if not anybody then
        return true
    elseif start == nil or now - start.atMs > STILL_MS or anyNew(start, who) then
        start = { who = who, sinceMs = now, movedMs = now, said = {} }
        room.start = start
        askFor(start)
    end
    start.atMs = now
    local first, late = Network.lobbyPlayers[1], now - start.movedMs > START_MS
    local upTo = first ~= nil and start.said[first.slot] or nil
    if first ~= nil and (upTo or -1) < lastOne() and not late then
        -- (nil: they have the room only now. They have heard the question, too, and say theirs by themselves.)
        if upTo ~= nil and not start.awaits and now - start.askedMs >= REPEAT_MS and now - start.sinceMs < START_MS then
            askFor(start)
        end
        if not start.told and now - start.sinceMs >= TELL_MS then
            start.told = true
            pcall(toast, "The run starts as soon as everybody has the host's progress in the mods")
        end
        return false
    elseif late then
        logEvent("save share: what the room's host has does not come. The run starts without it")
    end
    room.start = nil -- (if the run does not come, the next time is another start)
    return true
end

--- The run's world host is about to send the run to somebody who comes in at this door (src/serverReturn.lua). What the mods have
--- goes ahead of it, all at once: no Lua runs until the floor is built. (Of a large one they have what has come by then.)
function module.beforeJoin()
    local says = here() ~= nil and saysAs("run") or nil
    if says == nil then
        return
    elseif says.sent == nil or says.asked or isNews(says.sent) then
        say("run")
    end
    if #says.sent.blob <= LARGE then
        sendParts(says.sent, MOST_PARTS)
    end
end

-- ................................................................ who hears it

--- The room's host is back and comes into a run with their own, see above. The last try is with what the others are on.
--- @return boolean
local function ownFirst()
    return hasRoom() and lent == nil and not theyMayBeBack() and not (Joins ~= nil and Joins.left == 0)
end

--- The room is ours, and everybody else in it has what is our own.
local function ownCounts()
    if lent ~= nil then
        logEvent("save share: we have the room now, and from here on our own progress counts (%d mod(s) loaded it)", goHome())
        pcall(toast, "The room is yours now: from here on everybody plays on your progress")
    end
end

--- @param set table # what has come whole, from slot `from`. `none`: they have nothing that they could share. If it is ours, `own`: is it our own?
--- @param together boolean? # a run begins with it, and we are not alone in it
local function goAlong(set, together)
    if set.from == Network.slot then
        if set.own or set.none then
            ownCounts()
        elseif together then
            goBy(set) -- (we may be on something else by now: something bought since, or what we have heard of the run before)
        end
    elseif not set.none then
        goBy(set)
    elseif module.borrowing() then
        logEvent("save share: slot %d has nothing for the others, so everybody plays on their own (%d mod(s) loaded it)", set.from, goHome())
    end
end

--- What has come whole is taken as soon as this is the time for it.
local function takeUp()
    if Network.isInRun() then
        return
    end
    local this, first = room.forThis, Network.lobbyPlayers[1]
    if this ~= nil and not ownFirst() then
        room.forThis, room.taken = nil, this
        goAlong(this)
    end
    if Network.roomStarted ~= false then
        return
    end
    room.forThis = nil
    -- (That they have the room now we may hear after their word. And if they are somebody else by now, or there again, theirs comes in a moment.)
    local set = room.forNext
    if set ~= nil and not set.taken and first ~= nil and first.slot == set.from and (firstOne() or 0) <= (set.n or math.huge) then
        set.taken = true
        goAlong(set)
    end
end

--- Who is in the run that begins? The start itself says it. What says who is in the room can have been lost.
--- @param slots any # by slot, as a text
--- @return boolean, boolean # are we, and is somebody else
local function whoIsIn(slots)
    local we, others = false, false
    for slot in pairs(type(slots) == "table" and slots or {}) do
        local ours = tonumber(slot) == Network.slot
        we, others = we or ours, others or not ours
    end
    return we, others
end

--- What have we reached since we have said what this run is played on? A door of the run before it can have been passed since, or something bought
--- in the camp. The others have begun without that. What a mod has saved by itself counts whatever it is. If it has something else only when it is asked, and
--- nothing but numbers, that may be how long it has been played, which is another one each time.
--- @param set table # what we have said, see `goAlong`
--- @return string[] # the mods, and SAV for the values of `savegame`
local function reachedSince(set)
    local saved = takeApart(everything(true)) or {}
    everyModSaves() -- (one run is over, and in the other nobody has done anything yet)
    local texts, values = takeApart(everything(true))
    local out = {}
    for mod, text in pairs(texts or {}) do
        local said = set.texts[mod] or ""
        if not saysTheSame(saved[mod] or "", said) or not saysTheSame(text, said, true) then
            out[#out + 1] = mod
        end
    end
    for name, v in pairs(values) do
        if v ~= set.values[name] then
            out[#out + 1] = SAV
            break
        end
    end
    return out
end

--- `savegame.tutorial_state`: 0 nothing, 1 the journal is taken, 2 the key is there, 3 the main exit is unlocked, 4 somebody has gone through it.
local PROLOGUE_OVER = 4

--- @param values table? # as `readFields` has them
--- @return integer? # how far it was in there, if it was not over
local function endPrologue(values)
    local was = values ~= nil and values.tutorial_state or PROLOGUE_OVER
    if was >= PROLOGUE_OVER then
        return nil
    end
    values.tutorial_state = PROLOGUE_OVER
    return was
end

--- A run begins through the camp's main exit. For the game that is the end of the first time in the camp, with the journal on the ground and that door
--- locked. It counts so far by itself, the last two as somebody unlocks the door and goes through it. In a room nobody does (`hookMainDoor` in
--- src/eventSync.lua), so until dev136 it never came to an end there. A mod that has a prologue of its own by that number began it again with every
--- visit to the camp, whatever had been reached by then.
---
--- It is over in what the run is played on, on every game that hears of it. And in the save of everybody who is in that run, though else nothing that is
--- reached on somebody else's progress is theirs. This is about what they have seen themselves. The game notes that for each of them in
--- their own journal as well, and one with entries in it beside a first time in the camp is what was reported. For whoever comes in at a later door that
--- may not work out, so theirs waits until they are in it (`areIn`).
---
--- No other door of the camp ends it. It does not in the game either, and nobody can say what a mod has behind a door of its own. From a tutorial, for
--- one, the way leads back to the camp and that locked door.
--- @param set table? # what the run is played on, see `goAlong`
--- @param we boolean # are we in it?
local function prologueEnds(set, we)
    local ours, theirs = we and endPrologue(ownFields) or nil, endPrologue(hostFields)
    theirs = set ~= nil and endPrologue(set.values) or theirs
    local live = readFields()
    local was = (we or inForce) and endPrologue(live) or nil
    if was ~= nil then
        writeFields({ tutorial_state = live.tutorial_state })
        ours, theirs = not inForce and was or ours, inForce and was or theirs
    end
    local where = {}
    if theirs ~= nil then
        where[1] = string.format("at %d of %d in what the run is played on", theirs, PROLOGUE_OVER)
    end
    if ours ~= nil then
        where[#where + 1] = string.format("at %d%s in our own save", ours, theirs == nil and " of " .. PROLOGUE_OVER or "")
    end
    if #where > 0 then
        logEvent("save share: the run began through the camp's main exit, so the game's prologue is over (it was %s)", table.concat(where, ", and "))
    end
end

local THERE_FRAMES = 1200 -- the relay's JOIN_STAYS_S

--- We have come into a run at a door. Are we really in it? Its floor may still come out different here, or our machine may be too slow, and then we
--- have been in none. We are once we have gone through another door, or have been on that floor for as long as the relay takes for being there.
--- @return boolean
local function areIn()
    local at = Joins ~= nil and Joins.arriveAt or nil
    local screen, frame = InputSync.position()
    return at ~= nil and (screen > at or screen == at and frame >= THERE_FRAMES)
end

local restless = {} -- as `reachedSince` says it -> true: it was something else again when a run had begun once more. So it is each time

--- Everybody is on what has been said last for this run. If that was taken in the camp already, something may have been bought there since on one
--- game. And whoever has said it may be gone since. Without it the others go on with what the last run was played on, and whoever was out of it
--- goes back to that.
--- @param word any # 1: everybody has it. nil: the relay does not say that (before 1.0.37)
--- @param slots any # who is in it
--- @param main boolean # through the camp's main exit?
local function begins(word, slots, main)
    local set = (word == nil or word == 1) and room.forNext or room.forThis
    if set == nil and room.taken ~= nil and not room.taken.played then
        set = room.taken
    end
    local we, others = whoIsIn(slots)
    we = we or Network.isServer() -- (the simulation server's game is in no roster)
    if main then
        prologueEnds(set, we)
    end
    local alone, twice = not others and not select(2, listeners("room")), room.again
    room.goes, room.behind, room.again, room.first = nil, nil, nil, nil
    if alone and hasRoom() and saysOwn() then
        ownCounts()
    elseif set ~= nil then
        goAlong(set, not alone)
    end
    room.says = {}
    room.starts, room.start, room.forNext, room.forThis, room.taken = nil, nil, nil, nil, nil
    if set ~= nil and not set.none and we then
        room.goes = { set = set, has = {}, alone = not others and Network.lobbySim == nil, twice = twice }
        for mod, text in pairs(lent or {}) do
            room.goes.has[mod] = text
        end
    end
end

--- What has the others' progress here is on what has been said for the run that begins, whatever it has come to since we have heard of it.
--- @param goes table # `room.goes`
local function backTo(goes)
    everyModSaves()
    local ran, now = 0, inForce and readFields() or hostFields or {}
    for name, v in pairs(goes.set.values) do
        if now[name] ~= v then
            lend(false)
            hostFields = goes.set.values
            module.tend() -- (the values first, as in `goBy`)
            break
        end
    end
    for _, mod in ipairs(mods) do
        if saving[mod] and not saysTheSame(lent[mod] or "", goes.has[mod] or "") then
            ran = ran + takes(mod, goes.set.texts[mod] or "")
        end
    end
    if ran > 0 then
        logEvent("save share: a screen has come to its end since we have heard of the run. %d mod(s) are back on what has been said for it", ran)
    end
end

--- Our own warp into the run that has begun is made now. If a screen was still loading as we heard of it, that has come to its end since, and for the mods it was
--- one like any other: after a door they have come to something on this game, and not on one that heard of the run a moment before that door, or after it. So
--- everybody goes back to what has been said for the run. And whoever has said it looks if they have come to more than that.
function module.atOurWarp()
    local goes = room ~= nil and Network.isInRun() and room.goes or nil
    if goes == nil then
        return
    end
    room.goes = nil
    if lent ~= nil then
        backTo(goes)
    elseif goes.set.own and goes.set.from == Network.slot and not goes.alone then
        for _, what in ipairs(reachedSince(goes.set)) do
            if goes.twice then
                restless[what] = true
                logEvent("save share: %s says something else each time. No run begins once more for that", what)
            elseif not restless[what] then
                room.behind = true
                logEvent("save share: %s has come to something since we have said it for this run. So the run begins once more", what)
            end
        end
    end
end

--- Is that still to come? The first floor of this run is no news for anybody then: it differs because of that, and is gone in a moment.
--- @return boolean
function module.beginsAgain()
    return room ~= nil and room.behind == true
end

--- Is this run to begin once more, because the others are not on all that we have (`atOurWarp`)? Asked as soon as everybody is on its first floor. Whoever
--- asks then asks the relay for another run, as after a vote.
--- @return boolean # true once
function module.onceMore()
    if room == nil or not room.behind then
        return false
    end
    room.behind, room.again = nil, true
    return true
end

--- A run begins in this room, with us in it or not. Or we come into one that is on (`atDoor`).
--- @param atDoor boolean?
--- @param number integer? # of that run
--- @param word any # see `begins`
--- @param slots any # likewise
--- @param start any # { world, level, theme }: where the door of the camp leads by which that run has begun. nil: it was the main exit
function module.beforeRun(atDoor, number, word, slots, start)
    if here() == nil then
        return
    end
    room.began = number or room.began
    local main = type(start) ~= "table" or start[1] == nil
    if atDoor then
        room.goes, room.behind, room.again = nil, nil, nil
        room.forThis = room.forThis or room.taken -- (what has been changed in the camp since then is not what the others are on)
        if main then
            prologueEnds(room.forThis, false)
        end
        takeUp()
        room.first = main and hostFields ~= nil and not Network.isServer() or nil
        if main and not room.first then
            prologueEnds(nil, true) -- (it is what we play on there. Or this is the simulation server's game, where nobody has one)
        end
    else
        begins(word, slots, main)
    end
    if lent == nil then
        playsAgain()
    end
    if not module.borrowing() and not hasRoom() and keepsAny() then
        logEvent("save share: a run begins, and we are on our own progress")
    end
end

--- All of what somebody has said for the next run is through.
--- @param set table # see `goAlong`
local function isThrough(set)
    room.forNext, room.heard = set, true
    local start = room.start
    if start ~= nil and (set.starts or start.said[set.from] ~= nil) then
        -- (What they had said before that may be older than what they are on. And whoever has come since then has only the end of it. If they
        -- have nothing, it is the same for everybody.)
        start.said[set.from], start.awaits = set.none and math.huge or set.upTo or 0, nil
    end
    if set.starts and set.from == Network.slot then
        room.starts = nil
        if room.says.room ~= nil and room.says.room.sent ~= nil then
            room.says.room.sent.starts = nil -- (the next start gets another one)
        end
    end
    takeUp()
end

--- Whoever has the room has nothing that they could share, so everybody plays on their own.
--- @param payload table
--- @param originSlot integer
function module.onSaveOwn(payload, originSlot)
    local from = math.tointeger(tonumber(originSlot))
    if here() ~= nil and from ~= nil then
        payload = type(payload) == "table" and payload or {}
        isThrough({ from = from, none = true, n = math.tointeger(tonumber(payload.w)), starts = payload.s == 1 })
    end
end

--- A part of what everybody is to go by. Whatever it says, it goes to the mods that run here, and to no file. What we say ourselves comes back to
--- us like that. Then all the others have it, and we go by it as they do. (We may be saying another one already.)
--- @param payload table
--- @param originSlot integer
function module.onSaveData(payload, originSlot)
    local from = math.tointeger(tonumber(originSlot))
    local gen = math.tointeger(tonumber(payload.g)) or 0
    local index = math.tointeger(tonumber(payload.i)) or 0
    local total = math.tointeger(tonumber(payload.n)) or 0
    local text = payload.d
    if here() == nil or from == nil or payload.f ~= DAT or type(text) ~= "string" or #text > PART // 3 * 4
        or total < 1 or total > MOST_PARTS then
        return
    end
    local ours, run = from == Network.slot, payload.r == 1
    if run and (ours or Network.isInRun()) then
        return -- (we are in it ourselves)
    end
    room.heardMs = get_ms()
    if room.start ~= nil and not run then
        room.start.movedMs = room.heardMs
    end
    local key = from .. (run and " run" or " room")
    if index == 1 then
        room.incoming[key] = { g = gen, n = total }
    end
    local has = room.incoming[key]
    if has == nil or has.g ~= gen or has.n ~= total or index ~= #has + 1 then
        -- They come in their order. So the beginning of it was before we were there. Or it is ours, and the relay has not taken all of it. Then
        -- nobody has it, and it goes out once more.
        if ours and index == total and room.says.room ~= nil then
            room.says.room.sent = nil
        end
        return
    end
    has[index] = b64decode(text)
    if index < total then
        return
    end
    room.incoming[key] = nil
    local theirTexts, values = takeApart(table.concat(has))
    if theirTexts == nil then
        logEvent("save share: what slot %d has sent is not whole. We stay on what we have", from)
        return
    end
    local set = { texts = theirTexts, values = values, from = from, own = payload.o == 1 }
    if run then
        room.forThis, room.heard = set, true
        takeUp()
    else
        set.n, set.starts, set.upTo = math.tointeger(tonumber(payload.w)), payload.s == 1, math.tointeger(tonumber(payload.u))
        isThrough(set)
    end
end

--- Our own again: we have left, or the room is gone.
function module.restoreOwn()
    room = nil
    if module.borrowing() then
        logEvent("save share: your own progress again (%d mod(s) loaded it)", goHome())
    end
end

--- Every frame. Whoever has nothing after a while asks for it.
local function inTheRoom()
    if not Network.isActive() then
        if room ~= nil or module.borrowing() then
            module.restoreOwn()
        end
        return
    end
    here()
    room.hostSinceMs = Network.isHost() and (room.hostSinceMs or get_ms()) or nil
    if not Network.isInRun() then
        room.goes, room.behind, room.again, room.first = nil, nil, nil, nil -- (the others may go on in that run without us)
    elseif room.taken ~= nil then
        room.taken.played = true
    end
    if room.first and areIn() then
        room.first = nil
        prologueEnds(nil, true)
        module.park()
    end
    takeUp()
    speak()
    if room.heard or next(room.says) ~= nil or Network.isInRun() or Network.lobbyPlayers[1] == nil then
        room.heardMs = get_ms()
    elseif room.asks < ASK_TIMES and get_ms() - room.heardMs >= ASK_MS and keepsAny() then
        room.asks, room.heardMs = room.asks + 1, get_ms()
        Network.sendEvent("saveask", {})
    end
end

-- ---------------------------------------------------------------- per frame

--- A mod gets what could not come here at the start.
--- @param mod string
local function comeLate(mod)
    local was, ran, had = coming, running, texts[mod] ~= nil and texts[mod].text or nil
    owed[mod] = not take(mod) and get_ms() + OWED_MS or nil
    if had ~= nil then
        load(mod)
        if not texts[mod].blind and texts[mod].text ~= had then
            ModHost.reloadSaveData(mod)
        end
    end
    if running ~= ran or ownerOf(SAV, ticks) ~= was then
        lookAhead()
    end
end

--- What could not be moved, read or written before. A mod whose text could not be read has begun anew, and one whose own could not be
--- read goes on with an older one. It gets the right one as soon as that is possible, but not while it is played with, and not in a
--- room, where everybody has begun with what we had.
local function tryAgain()
    if pending ~= nil and not atPlay() and adopt(pending) then
        comeHere()
    end
    local free = pending == nil and not atPlay() and not Network.isActive()
    if shutNote and free then
        takeBack()
    end
    for _, mod in ipairs(mods) do
        local has = texts[mod]
        if has ~= nil and has.late then
            store(mod)
        elseif free and (owed[mod] ~= nil or has ~= nil and has.blind) and get_ms() >= (owed[mod] or 0) then
            comeLate(mod)
        end
    end
end

local againAt = 0

--- Every frame.
function module.poll()
    module.tend()
    lookAtTheMouse()
    if get_ms() >= againAt then
        againAt = get_ms() + RETRY_MS
        tryAgain()
    end
    inTheRoom()
end

-- ----------------------------------------------------------------- the button

--- One file of one mod into that mod's folder. What is there and does not come from here is kept: the first time the file as the mod
--- came with it, or as it was before us (`mo_first`), and later what was reached without us (`mo_older`).
--- @param name string
--- @param mod string
--- @return boolean? # nil: there is nothing to do
local function sync(name, mod)
    if name == DAT and not saving[mod] then
        return nil -- (whatever it does with a file of that name, it does it by itself)
    end
    local data, shut = get(ours(name, mod))
    local own, closed = readOwn(name, mod)
    if shut or closed then
        return false
    elseif data == nil or data == "" then
        return nil
    elseif name == SAV and data == spoiled then
        logEvent("save share: the savegame.sav of %s has the unlocks of somebody in a room until the game writes it again. It is not synced before that",
            mod)
        return false
    end
    local to, first = ownPath(name, mod), at(name, mod, "first")
    if own ~= nil and own ~= data and (not exists(first) and not put(first, read(to .. ".before_mo") or own)
        or own ~= common(name, mod) and not aside(name, mod, own)) then
        return false
    end
    if not (put(to, data) and noteCommon(name, mod, data)) then
        return false
    end
    if name == DAT and texts[mod] ~= nil then
        texts[mod].played = nil
    end
    return true
end

--- Both of a mod, or none: `mo_played` stays till the second one is done. If something was played here, and only one has got
--- into the mod, the other one of the mod's own is not newer than ours.
--- @param mod string
--- @return integer? # how many. nil: it did not work
local function syncBoth(mod)
    if texts[mod] ~= nil and not store(mod) then
        return nil
    end
    unread = false
    local alone, here = playedAlone(mod), playedHere(mod)
    if unread then
        return nil
    elseif alone then
        return 0 -- its own is newer, and could not come here at the start
    end
    local mark, copies = at(DAT, mod, "played"), 0
    if here and not put(mark, "") then
        return nil
    end
    for _, name in ipairs({ SAV, DAT }) do
        local done = sync(name, mod)
        if done == false or unread then
            return nil
        end
        copies = copies + (done and 1 or 0)
    end
    if here then
        forget(mark) -- (a mod without a text)
    end
    return copies
end

--- Copy what was reached here into the mods, so that they have it without us as well. This is the ONE place that writes another
--- pack's folder, and it only runs when a player presses the button or has switched on AUTOMATICALLY SYNC DATA.
--- @param trigger string? # what ran it, for the log: the button unless told otherwise
--- @return string # what happened, for the menu label and the log
function module.syncToMod(trigger)
    if module.borrowing() then
        -- what the player sees now is the host's, and that is not theirs to keep
        lastResult = "not while borrowing the host's save"
        return lastResult
    elseif #mods == 0 then
        lastResult = "no mod is enabled"
        return lastResult
    end
    local copies, failed = 0, 0
    for _, mod in ipairs(mods) do
        local done = syncBoth(mod)
        copies = copies + (done or 0)
        failed = failed + (done == nil and 1 or 0)
    end
    lastResult = failed > 0 and (failed .. " mod(s) could not be synced")
        or copies > 0 and (copies .. " file(s) synced") or "nothing to sync"
    logEvent("save share: %s -> %s", trigger or "SYNC SAVE DATA", lastResult)
    return lastResult
end

-- ----------------------------------------------------- AUTOMATICALLY SYNC DATA

local autoSynced = false  -- this visit's automatic sync has run

--- AUTOMATICALLY SYNC DATA: the SYNC SAVE DATA button, pressed for the player each
--- time the game's main menu comes up. Once per visit, so sitting on the menu does
--- not rewrite the mod's files every frame. It is the same call as the button, so
--- every refusal the button has (borrowing, no mod enabled) holds here too.
function module.pollAutoSync()
    if menuSinceMs == nil then
        autoSynced = false
        return
    end
    if autoSynced or Network.config == nil or Network.config.autoSyncSave ~= true
        or get_ms() - menuSinceMs < SETTLE_MS then
        return
    end
    autoSynced = true
    module.syncToMod("AUTOMATICALLY SYNC DATA")
end

-- ----------------------------------------------------------------------

--- One line for the desync log's header: whose progress this game is on. What the mods have is in `packsave=`.
--- @return string
function module.status()
    return string.format("on %s progress | savegame.sav: that of %s", module.borrowing() and "the room host's" or "your own",
        running or "the player")
end

-- What the game has read, before this session changes anything
if exists(PackPath(SAV)) then
    local left = exists(PackPath(SAV .. ".mo_mine")) or exists(PackPath(SAV .. ".mo_absent"))
    running, content = left and HOSTS or whose() or UNKNOWN, read(PackPath(SAV))
end
placed, coming = running, running
guest = running ~= nil and exists(at(SAV, running, "guest"))
takeBack()

Network.onEvent("savedata", module.onSaveData)
Network.onEvent("saveask", module.onSaveAsk)
Network.onEvent("saveown", module.onSaveOwn)

set_callback(function()
    SafeCall("saveShare:poll", module.poll)
    SafeCall("saveShare:autoSync", module.pollAutoSync)
end, ON.GUIFRAME)

SaveShare = module
