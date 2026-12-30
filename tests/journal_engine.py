"""The game's journal with Overlunky around it, made up as far as the sources and our own measurements say it.

From Overlunky 96bbc2a5, the version in Playlunky 0.19.1 (render_api.cpp, screen.cpp, lua_backend.cpp):

- `show_journal` opens the journal's own first pair (chapter 2) and then the chapter, and writes the page into `current_page`
  and `flipping_to_page` after that, without looking how many there are.
- `on_open_journal_chapter` has the game build its pages into `pages_tmp`. Every callback of ON.POST_LOAD_JOURNAL_CHAPTER gets their
  numbers, as a table of its own, in an order that nobody can count on. The last table that is returned stands. An empty one
  takes back the one before it. Only the numbers in it are read, in the order of `next`.
- Then `pages_tmp` is emptied and filled again. A number that the game has built is that very page, any other one becomes a new page.
  Those that are left over are deleted.
- `pages` is what is drawn. It gets the new pages only later.

Measured in the real game: a list that gets longer than what the game had built closes it at once (HANDOFF.md, section 2).
`endless` is the game as it would be without that, for comparing.

What nobody has measured is an option here, and the tests go through both ways: whether `pages` has the journal's own first pair in
front (`menu_first`), how many frames things take, when the journal button writes the page of a popup (`popup_first`), whether a
button counts while a page still turns (`eager`), whether the journal is still in its chapter on its first pair (`keeps_chapter`), and
whether the button opens it again while it still fades out (`reopens`).
"""

from __future__ import annotations

import os
import pathlib

import lupa

JOURNAL_ENGINE = r"""
over = nil                      -- why the game has closed. No pcall takes that back
wrong = {}                      -- what would not close it, and is not right either
local function close(why)
    over = over or why
    error("the game has closed: " .. why, 0)
end

ON = { GUIFRAME = 100, FRAME = 101, LEVEL = 12, GAMEFRAME = 108, LOAD = 107, SAVE = 106, USER_DATA = 90, PRE_LEVEL_GENERATION = 110,
    POST_LEVEL_GENERATION = 112, PRE_LOAD_LEVEL_FILES = 109, LOADING = 104, RENDER_PRE_JOURNAL_PAGE = 125, RENDER_POST_JOURNAL_PAGE = 126,
    PRE_LOAD_JOURNAL_CHAPTER = 138, POST_LOAD_JOURNAL_CHAPTER = 139, PRE_LOAD_SCREEN = 131, PRE_UPDATE = 142, POST_UPDATE = 143 }
MASK = { PLAYER = 1, MOUNT = 2, MONSTER = 4, ITEM = 8, FLOOR = 256, ACTIVEFLOOR = 128 }
ENT_TYPE = {}
SCREEN = { CAMP = 11, LEVEL = 12 }
JOURNALUI_STATE = { INVISIBLE = 0, FADING_IN = 1, STABLE = 2, FLIPPING_LEFT = 3, FLIPPING_RIGHT = 4, FADING_OUT = 5 }
JOURNALUI_PAGE_SHOWN = { PLAYER_PROFILE = 1, JOURNAL = 2, PLACES = 3, PEOPLE = 4, BESTIARY = 5, ITEMS = 6, TRAPS = 7, STORY = 8, FEATS = 9,
    RECAP = 10, DEATH = 11 }
JOURNAL_PAGE_TYPE = { STORY = 12 }
MENU_INPUT = { NONE = 0, SELECT = 1, BACK = 2, JOURNAL = 16, LEFT = 32, RIGHT = 64 }
state = { screen = 11, screen_next = 11, loading = 0, pause = 0, world = 1, level = 1, theme = 17, time_level = 0, time_total = 0, quest_flags = 0 }
function get_local_state() return state end
frameNo, clock = 0, 0
function get_frame() return frameNo end
function get_ms() return clock end
function get_adventure_seed() return 0x5EEDF00D, 0xD125E0C4 end
function seed_prng() end
prng = { get_pair = function(_, c) return c, c end, set_pair = function() end }
printed = {}
function print(s) printed[#printed + 1] = tostring(s) end
function toast(s) printed[#printed + 1] = tostring(s) end

-- ------------------------------------------------------------------ a script's callbacks

callbacks, nextId, cleared, errors, ran = {}, 0, {}, {}, 0
local running = nil
function set_callback(fn, event)
    if type(fn) ~= "function" and not (type(fn) == "table" and getmetatable(fn).__call) then error("no function", 2) end
    nextId = nextId + 1
    callbacks[nextId] = { fn = fn, event = event }
    return nextId
end
function clear_callback(id) cleared[id or running or 0] = true end
local function inHashOrder(event)
    local ids = {}
    for id, cb in pairs(callbacks) do
        if cb.event == event and not cleared[id] then ids[#ids + 1] = id end
    end
    table.sort(ids, function(a, b)
        a, b = (a * 2654435761 ~ salt * 2246822519) % 1000003, (b * 2654435761 ~ salt * 2246822519) % 1000003
        return a < b
    end)
    return ids
end
local function run(id, ...)
    if cleared[id] then return nil end
    local outer = running
    running, ran = id, ran + 1
    local ok, value = pcall(callbacks[id].fn, ...)
    running = outer
    if over ~= nil then error("the game has closed: " .. over, 0) end
    if not ok then errors[#errors + 1] = tostring(value) return nil end
    return value
end
function fire(event, ...)
    local stop = false
    for _, id in ipairs(inHashOrder(event)) do
        if run(id, ...) == true then stop = true end
    end
    return stop
end

-- ------------------------------------------------------------------ what scripts see of it

--- A usertype: its fields and no others, `numbers` of them as the C++ type takes them.
local function usertype(name, real, fields)
    return setmetatable({}, {
        __index = function(_, key)
            if real.freed then close("a page was looked at that is gone") end
            local kind = fields[key]
            if kind == nil then return nil end
            if type(kind) == "function" then return kind() end
            return real[key]
        end,
        __newindex = function(_, key, value)
            local kind = fields[key]
            if kind == nil or type(kind) == "function" then error("sol: cannot write " .. name .. "." .. tostring(key), 2) end
            if kind == "any" then real[key] = value return end
            local whole = math.tointeger(value)
            if type(value) ~= "number" or whole == nil then error("sol: " .. name .. "." .. key .. " is a whole number", 2) end
            if real.written ~= nil then real.written(key, whole) end
            real[key] = whole & 0xFFFFFFFF
        end,
        __name = name,
    })
end

renumbered = 0
local pageOf = setmetatable({}, { __mode = "k" })
local function newPage(number, right, built)
    local page = { page_number = number, right = right, built = built, number = number }
    page.written = function(_, to)
        if page.freed then close("a page was written to that is gone") end
        if built then wrong[#wrong + 1] = "page " .. number .. " of the game's own was renumbered to " .. to end
        renumbered = renumbered + 1
    end
    page.seen = usertype("JournalPage", page, {
        page_number = "uint32", background = function() return { x = page.right and -0.225 or 0.225 } end,
        is_right_side_page = function() return function() return page.right end end,
        get_type = function() return function() return built or JOURNAL_PAGE_TYPE.STORY end end,
    })
    pageOf[page.seen] = page
    return page
end
local function free(page)
    if page.freed then close("a page was freed twice") end
    page.freed = true
end

--- How many pages the game builds for a chapter, and the first of them. Only the story's are measured: 8, from 2.
built = { [1] = 1, [2] = 2, [3] = 16, [4] = 38, [5] = 78, [6] = 54, [7] = 28, [8] = 8, [9] = 4, [10] = 2, [11] = 2 }
local ui = { state = 0, chapter_shown = 2, current_page = 0, flipping_to_page = 0, max_page_count = 0, fade_timer = 0, page_timer = 0,
    pages = {}, tmp = {}, capacity = 0, due = nil }
local ownPair = { newPage(0, false, 2), newPage(1, true, 2) }
looks = 0                       -- how often anybody has looked at the journal
local texture = { arrow_left = { x = 0, y = 0 }, arrow_right = { x = 0, y = 0 }, entire_book = { x = 0, y = 0 }, book_background = { x = 0, y = 0 } }
journal = usertype("JournalUI", ui, {
    state = "uint32", chapter_shown = "uint8", current_page = "uint32", flipping_to_page = "uint32", max_page_count = "int32",
    fade_timer = "uint8", page_timer = "uint32", opacity = function() return ui.state == 0 and 0 or 1 end,
    arrow_left = function() return texture.arrow_left end, arrow_right = function() return texture.arrow_right end,
    entire_book = function() return texture.entire_book end, book_background = function() return texture.book_background end,
    pages = function()
        return setmetatable({}, {
            __len = function() return #ui.pages end,
            __index = function(_, i) return ui.pages[i] and ui.pages[i].seen end,
            __newindex = function() error("sol: read only", 2) end,
        })
    end,
})
local popup = { chapter_to_show = 0, entry_to_show = 0, timer = 0, slide_position = 0, forced = false }
local props = { input_menu = 0, input = 0, game_has_focus = true }
game_manager = usertype("GameManager", {}, {
    journal_ui = function() looks = looks + 1 return journal end,
    game_props = function() return props end,
    pause_ui = function() return { visibility = 0 } end,
    save_related = function()
        return { journal_popup_ui = usertype("JournalPopupUI", popup, { chapter_to_show = "int32", entry_to_show = "int32", timer = "uint32",
            slide_position = "any" }) }
    end,
})

-- ------------------------------------------------------------------ the game's own part

local function push(page)
    if #ui.tmp >= ui.capacity then
        if not endless then close(string.format("one page more than the %d that the game had room for", ui.capacity)) end
        ui.capacity = ui.capacity + 1
    end
    ui.tmp[#ui.tmp + 1] = page
end

whose = nil                     -- who has opened the journal, or shown a page in it: "script" or "player"
local by = "player"
local function build(chapter)
    if ui.state == 0 or ui.state == 5 or by == "script" then whose = by end
    for _, page in ipairs(ui.tmp) do free(page) end
    ui.tmp = {}
    ui.capacity = built[chapter] + spare
    if chapter ~= 2 then
        for i = 1, built[chapter] do ui.tmp[i] = newPage(i + 1, i % 2 == 0, chapter) end
    end
    ui.max_page_count = built[chapter] + 2
    ui.due = transfer
    local first = chapter == 2 and 0 or 2
    if ui.state == 0 or ui.state == 1 or ui.state == 5 then
        ui.state, ui.fade_timer = 1, fade
        if not keepPage then ui.current_page = first end
    else
        ui.state, ui.page_timer = 4, flip
    end
    ui.chapter_shown = chapter
    if not keepPage then ui.flipping_to_page = first end
end

local function find(copy, number)
    for _, c in ipairs(copy) do
        if c.page.page_number == number then
            if c.used then return nil end
            c.used = true
            return c.page
        end
    end
    return nil
end

--- static_cast<uint32_t> of a number, as it comes out on a PC.
local function cast(v)
    return (math.tointeger(v >= 0 and math.floor(v) or math.ceil(v)) or 0) & 0xFFFFFFFF
end

given = {}                      -- every list that a script has handed over: { chapter, had, got, numbers }
local function openChapter(chapter, preLoaded)
    if not preLoaded then
        for _, id in ipairs(inHashOrder(ON.PRE_LOAD_JOURNAL_CHAPTER)) do
            if run(id, chapter) == true then return end
        end
    end
    build(chapter)
    local had, new = {}, {}
    for i, page in ipairs(ui.tmp) do had[i] = page.page_number end
    for _, id in ipairs(inHashOrder(ON.POST_LOAD_JOURNAL_CHAPTER)) do
        local list = run(id, chapter, { table.unpack(had) })
        if type(list) == "userdata" then close("a userdata was read as a table") end
        if type(list) == "table" then
            new = {}
            for _, v in next, list do
                if type(v) == "number" then new[#new + 1] = cast(v) end
            end
        end
    end
    if #new == 0 then return end
    given[#given + 1] = { chapter = chapter, had = #had, got = #new, numbers = new }
    local copy = {}
    for i, page in ipairs(ui.tmp) do copy[i] = { page = page } end
    ui.tmp, ui.max_page_count = {}, 0x7FFFFFFF
    for i, number in ipairs(new) do push(find(copy, number) or newPage(number, i % 2 == 0, nil)) end
    for _, c in ipairs(copy) do
        if not c.used then free(c.page) end
    end
end

--- What a script does with the journal, and not the player.
local function script(what)
    return function(...)
        local outer = by
        by = "script"
        local ok, err = pcall(what, ...)
        by = outer
        if not ok then error(err, 0) end
    end
end

show_journal = script(function(chapter, page)
    chapter, page = math.tointeger(chapter), math.tointeger(page)
    if chapter == nil or page == nil then error("sol: show_journal wants two whole numbers", 2) end
    if chapter > 2 and chapter < 10 and ui.state == 0 then
        openChapter(2)
        if ui.state == 1 and ui.chapter_shown == 2 then openChapter(chapter) end
    else
        openChapter(chapter)
    end
    if chapter > 2 and chapter < 10 and ui.chapter_shown == chapter and page > 0 then
        ui.current_page, ui.flipping_to_page = page, page
        whose = "script"
    end
end)

function force_journal(chapter, entry)
    popup.forced = chapter > 2
    if popup.forced then popup.chapter_to_show, popup.entry_to_show = chapter, entry end
end

local function toggle()
    if ui.state ~= 0 and not (reopens and ui.state == 5) then
        ui.state, ui.fade_timer = 5, fade
    elseif popup.forced then
        if popup_first then
            ui.current_page, ui.flipping_to_page = popup.entry_to_show, popup.entry_to_show
            keepPage = true
            openChapter(popup.chapter_to_show)
            keepPage = false
        else
            openChapter(popup.chapter_to_show)
            ui.current_page, ui.flipping_to_page = popup.entry_to_show, popup.entry_to_show
        end
    else
        openChapter(2)
    end
end
toggle_journal = script(toggle)

--- The player picks a chapter in the journal's own first pair.
function pick(chapter)
    if ui.state ~= 2 or ui.chapter_shown ~= 2 then error("there is no menu to pick from") end
    for _, id in ipairs(inHashOrder(ON.PRE_LOAD_JOURNAL_CHAPTER)) do
        if run(id, chapter) == true then return end
    end
    openChapter(chapter, true)
end

--- `pages` gets the new ones so many pictures later (`transfer`). Below 0: in time for the one that comes now.
local function newOnesCome()
    if ui.due == nil then return end
    ui.due = ui.due - 1
    if ui.due >= 0 then return end
    for _, page in ipairs(ui.pages) do
        if page.built ~= 2 then free(page) end
    end
    ui.pages, ui.due = menu_first and { ownPair[1], ownPair[2] } or {}, nil
    for _, page in ipairs(ui.tmp) do ui.pages[#ui.pages + 1] = page end
    ui.tmp, ui.capacity = {}, 0
end

local function journalUpdate(press)
    newOnesCome()
    local pages = #ui.pages + (menu_first and 0 or 2)
    if press & MENU_INPUT.JOURNAL ~= 0 then
        toggle()
    elseif ui.state == 1 then
        ui.fade_timer = ui.fade_timer - 1
        if ui.fade_timer <= 0 and ui.due == nil then ui.state = 2 end
    elseif ui.state == 5 then
        ui.fade_timer = ui.fade_timer - 1
        if ui.fade_timer <= 0 then ui.state = 0 end
    elseif ui.state == 3 or ui.state == 4 then
        ui.page_timer = ui.page_timer - 1
        if eager and ui.due == nil and ui.chapter_shown ~= 2 then
            local on = ui.flipping_to_page
            if press & MENU_INPUT.RIGHT ~= 0 and on + 2 < pages and on + 2 < ui.max_page_count then
                ui.state, ui.page_timer, ui.current_page, ui.flipping_to_page = 4, flip, on, on + 2
            elseif press & MENU_INPUT.LEFT ~= 0 and on >= 2 then
                ui.state, ui.page_timer, ui.current_page, ui.flipping_to_page = 3, flip, on, on - 2
            end
        end
        if ui.page_timer <= 0 and ui.due == nil then
            ui.state, ui.current_page = 2, ui.flipping_to_page
            if ui.current_page < 2 and not keeps_chapter then ui.chapter_shown = 2 end
        end
    elseif ui.state == 2 then
        if press & MENU_INPUT.BACK ~= 0 then
            ui.state, ui.fade_timer = 5, fade
        elseif press & MENU_INPUT.RIGHT ~= 0 and ui.chapter_shown ~= 2 and ui.current_page + 2 < pages
            and ui.current_page + 2 < ui.max_page_count then
            ui.state, ui.page_timer, ui.flipping_to_page = 4, flip, ui.current_page + 2
        elseif press & MENU_INPUT.LEFT ~= 0 and ui.current_page >= 2 then
            ui.state, ui.page_timer, ui.flipping_to_page = 3, flip, ui.current_page - 2
        end
    end
end

shown = {}                      -- the pages in the last picture
local function draw()
    shown = {}
    if ui.due ~= nil and ui.due < 0 then newOnesCome() end
    if ui.state == 0 or ui.due ~= nil then return end
    local pairsDrawn = { ui.current_page }
    if ui.flipping_to_page ~= ui.current_page then pairsDrawn[2] = ui.flipping_to_page end
    for _, first in ipairs(pairsDrawn) do
        for at = first, first + 1 do
            local page
            if at < 2 then page = ownPair[at + 1] else page = ui.pages[at + (menu_first and 1 or -1)] end
            if page == nil then close(string.format("page %d of %d was read", at, #ui.pages)) end
            if page.freed then close("a page was drawn that is gone") end
            if not page.built and page.right ~= (at % 2 == 1) then wrong[#wrong + 1] = "page " .. page.page_number .. " is on the wrong side" end
            shown[#shown + 1] = page.built and "game " .. page.number or tostring(page.page_number)
            if not fire(ON.RENDER_PRE_JOURNAL_PAGE, {}, page.built or JOURNAL_PAGE_TYPE.STORY, page.seen) then
                fire(ON.RENDER_POST_JOURNAL_PAGE, {}, page.built or JOURNAL_PAGE_TYPE.STORY, page.seen)
            end
        end
    end
end

--- One picture: the update, the journal (which reads the player's buttons after it), the drawing, and what scripts draw.
function frame(press)
    if over ~= nil then error("the game has closed: " .. over, 0) end
    frameNo, clock = frameNo + 1, clock + 16
    props.input_menu = press or 0
    if not fire(ON.PRE_UPDATE) then
        if ui.state == 0 then state.time_level = state.time_level + 1 end
        fire(ON.POST_UPDATE)
    end
    -- (that one goes by the time of a floor, and there are callbacks for it on floors only)
    if state.screen == SCREEN.LEVEL and state.time_level ~= timeWas then fire(ON.FRAME) end
    timeWas = state.time_level
    if ui.state == 0 then fire(ON.GAMEFRAME) end
    journalUpdate(props.input_menu)
    draw()
    fire(ON.GUIFRAME, {})
end

--- What the game itself has in its two fields, without anybody looking.
function real() return ui.state, ui.current_page, ui.flipping_to_page, #ui.pages end
"""


ROOT = pathlib.Path(__file__).resolve().parent.parent
OURS = "Modded Online"
MODULES = ("util", "callbacks", "determinism", "desyncLog", "modHost")   # in the order of main.lua
LEFT, RIGHT, BACK, BUTTON = 32, 64, 2, 16

# At the end of every mod here: what a test has it do, it does in a callback of its own, as a mod does everything.
ASKS = """
set_callback(function()
    if asked ~= nil then
        local what = asked
        asked = nil
        what()
    end
end, ON.%s)
"""


class Game:
    """One game with some mods in it. Real are the parts of this pack that a hosted mod runs in, and its files.

    `mods` is the text of each one's main.lua by the name of its folder. `hosted=False` runs them as Playlunky does, with
    nothing of ours near them. `first` is Lua that runs before anything of ours."""

    def __init__(self, folder, mods, hosted=True, files=None, version="2.0.0-dev1", in_run=False, asks="POST_UPDATE", endless=False,
                 salt=0, spare=0, transfer=1, fade=4, flip=3, menu_first=True, popup_first=False, eager=False, keeps_chapter=False,
                 reopens=False, first=""):
        self.folder = pathlib.Path(folder) / "Mods" / "Packs" / OURS
        (self.folder / "src").mkdir(parents=True, exist_ok=True)
        (self.folder / "src" / "modHost.lua").write_text("", encoding="utf-8")     # by which util.lua knows our folder
        for name, text in (files or {}).items():
            (self.folder / name).write_text(text, encoding="utf-8")
        os.chdir(folder)
        self.rt = rt = lupa.LuaRuntime(unpack_returned_tuples=True)
        self.do, self.ask = rt.execute, rt.eval
        g = rt.globals()
        g.endless, g.salt, g.spare, g.transfer, g.fade, g.flip = endless, salt, spare, transfer, fade, flip
        g.menu_first, g.popup_first, g.eager, g.keeps_chapter, g.reopens = menu_first, popup_first, eager, keeps_chapter, reopens
        g.meta = rt.table_from({"name": OURS, "version": version})
        rt.execute(JOURNAL_ENGINE)
        rt.execute("function note(...) notes[#notes + 1] = table.concat({ ... }, ' ') end notes, said = {}, {}")
        rt.execute(first)
        load = rt.eval("function(text, name, env) assert(load(text, name, 't', env))() return env end")
        self.envs = {}
        if hosted:
            for name in MODULES:
                load((ROOT / "src" / (name + ".lua")).read_text(encoding="utf-8"), f"@Mods/Packs/{OURS}/src/{name}.lua", rt.globals())
            rt.execute("Network = { isInRun = function() return %s end }" % str(in_run).lower())
            rt.execute("""local real = DesyncLog.earlyEvent
                DesyncLog.earlyEvent = function(fmt, ...) said[#said + 1] = string.format(fmt, ...) return real(fmt, ...) end""")
        for name, text in mods.items():
            text += ASKS % asks
            if hosted:
                pack = self.folder.parent / name
                pack.mkdir(exist_ok=True)
                (pack / "main.lua").write_text(text, encoding="utf-8")
                report = rt.eval("ModHost.host")(name, rt.table_from({"inert": False}))
                assert report["ok"], report["err"]
                self.envs[name] = rt.eval("ModHost.envFor")(name)
            else:
                self.envs[name] = load(text, f"@Mods/Packs/{name}/main.lua", rt.eval("setmetatable({}, { __index = _G })"))
        if hosted:
            rt.execute("ModHost.installJournalProbe()")

    # ---- what a player does

    def frame(self, buttons=0):
        """One picture. Raises when the game has closed."""
        self.ask("frame")(buttons)
        return self.shown

    def stand(self, buttons=0):
        """Presses the buttons for one picture and goes on until the journal stands still or is closed. What is drawn then."""
        self.frame(buttons)
        for _ in range(200):
            if self.real[0] in (0, 2):
                return self.frame()
            self.frame()
        raise AssertionError("the journal never stands still: %s" % (self.real,))

    def from_menu(self, chapter):
        """Opens the journal with its button and picks the chapter there."""
        self.stand(BUTTON)
        self.ask("pick")(chapter)
        return self.stand()

    # ---- what a mod does

    def later(self, mod, code):
        """The mod does this in the next picture."""
        self.ask("function(env, code) env.asked = assert(load(code, '=asked', 't', env)) end")(self.envs[mod], code)

    def of(self, mod, value):
        """What the mod sees there at this moment."""
        return self.ask("function(env, code) return assert(load('return ' .. code, '=of', 't', env))() end")(self.envs[mod], value)

    # ---- what there is to see

    @property
    def shown(self):
        return [str(v) for v in self.ask("shown").values()]

    @property
    def real(self):
        """(state, current_page, flipping_to_page, how many pages) as the game itself has them."""
        return tuple(int(v) for v in self.ask("real()"))

    @property
    def lists(self):
        """Every list that a script has handed to the game: (chapter, how many the game had, how many it got, their numbers)."""
        return [(int(g["chapter"]), int(g["had"]), int(g["got"]), [int(v) for v in g["numbers"].values()])
                for g in self.ask("given").values()]

    @property
    def notes(self):
        return [str(v) for v in self.ask("notes").values()]

    @property
    def said(self):
        return [str(v) for v in self.ask("said").values()]

    def check(self):
        """What has to be so whatever happens."""
        assert self.ask("over") is None, self.ask("over")
        assert not list(self.ask("wrong").values()), list(self.ask("wrong").values())
        assert not list(self.ask("errors").values()), list(self.ask("errors").values())[:3]
        for chapter, had, got, _ in self.lists:
            assert got <= had, "chapter %d: %d pages for %d" % (chapter, got, had)
