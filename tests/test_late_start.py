"""What a hosted mod has missed of the game's start (dev137, src/modHost.lua "the start of the game that a hosted mod has missed").

A script that Playlunky runs by itself is there from the start, and hears every screen: the logo, the intro, the prologue, the title, the menu. Ours is an unsafe
one, which is off until the player ticks it in the main menu. Until dev136 nothing that a mod does at the first of them, the logo, was ever done under Modded
Online. HDmod tells the game there that Olmec stays in his first phase. By itself the game has him go into the second one below a height of 100 (Overlunky,
src/game_api/game_patches.cpp), and HDmod's level has him at 99.5: "olmec in hdmod spawned in the second phase, we could also see 2 of them glitched out"
(28 December 2026).

Real are src/callbacks.lua, src/determinism.lua, src/modHost.lua and the end of main.lua. The engine is Overlunky's LuaBackend::update
(src/game_api/script/lua_backend.cpp), as far as it goes about this.

Run:  python -m pytest tests/test_late_start.py -q
"""

from __future__ import annotations

import textwrap

import lupa
import pytest

from save_pc import TAIL, source

ENGINE = r"""
ON = { LOGO = 0, INTRO = 1, PROLOGUE = 2, TITLE = 3, MENU = 4, OPTIONS = 5, CAMP = 11, LEVEL = 12, TRANSITION = 13, DEATH = 14,
    GUIFRAME = 100, FRAME = 101, SCREEN = 102, START = 103, LOADING = 104, RESET = 105, SAVE = 106, LOAD = 107, GAMEFRAME = 108,
    PRE_LEVEL_GENERATION = 110, POST_LEVEL_GENERATION = 112, PRE_LOAD_SCREEN = 134, PRE_UPDATE = 145, POST_UPDATE = 146 }
SCREEN = { LOGO = 0, INTRO = 1, PROLOGUE = 2, TITLE = 3, MENU = 4, OPTIONS = 5, CAMP = 11, LEVEL = 12, TRANSITION = 13, DEATH = 14 }
THEME, FADE = { DWELLING = 1, BASE_CAMP = 17 }, { NONE = 0, OUT = 1, LOAD = 2, IN = 3 }
options = {}
state = { screen = SCREEN.MENU, screen_last = SCREEN.TITLE, screen_next = SCREEN.MENU, loading = 0, pause = 0, quest_flags = 0, win_state = 0,
    world = 0, level = 0, theme = 0, world_next = 0, level_next = 0, theme_next = 0, world_start = 0, level_start = 0, theme_start = 0,
    fade_timer = 0, fade_length = 0, fade_delay = 0, time_level = 0, time_total = 0, items = { player_count = 0 } }
function get_local_state() return state end
function get_ms() return 0 end
function get_frame() return 0 end
function get_adventure_seed() return 1, 2 end
function seed_prng() end
prng = { get_pair = function(_, c) return c, c end, set_pair = function() end }
function warp(w, l, t)      -- StateMemory::warp
    state.world_next, state.level_next, state.theme_next = w, l, t
    if state.world_start < 1 then
        state.world_start, state.level_start, state.theme_start, state.quest_flags = w, l, t, 1
    end
    state.screen_next = t ~= THEME.BASE_CAMP and SCREEN.LEVEL or SCREEN.CAMP
    state.win_state, state.loading = 0, 1
end

-- the callbacks of our script, by the numbers that they were given. They have no order that anybody could count on: `backwards` is another one
callbacks, loadCallbacks, nextId, cleared, current, backwards = {}, {}, 0, {}, nil, false
function set_callback(fn, event)
    assert(event ~= nil, "an event that this engine does not have")
    nextId = nextId + 1
    if event == ON.LOAD then
        loadCallbacks[nextId] = { fn = fn }
    else
        callbacks[nextId] = { fn = fn, event = event }
    end
    return nextId
end
function clear_callback(id)
    id = id or current
    if id ~= nil then cleared[id] = true end
end
console = {}                -- what Playlunky shows of a script's errors
function call(id, fn, ...)
    local outer = current
    current = id
    local ok, r = pcall(fn, ...)
    current = outer
    if not ok then console[#console + 1] = tostring(r) end
    return r
end
local function inOrder(list)
    local ids = {}
    for id in pairs(list) do ids[#ids + 1] = id end
    table.sort(ids, function(a, b) if backwards then a, b = b, a end return a < b end)
    return ids
end
--- What the engine calls from inside another callback, as a hook for spawns. It comes from C.
function insideIt(fn)
    local outer = current
    current = 9999
    ("x"):gsub(".", function() fn() end)
    current = outer
end

known = { screen = SCREEN.LOGO, loading = 0 } -- what the script knew as it was made, which is long before its first update
function update()
    for id in pairs(cleared) do callbacks[id], loadCallbacks[id] = nil, nil end
    cleared = {}
    for _, id in ipairs(inOrder(loadCallbacks)) do
        local one = loadCallbacks[id]
        if one ~= nil and not one.ran then
            one.ran = true
            call(id, one.fn, { load = function() return "what was reached" end })
        end
    end
    for _, id in ipairs(inOrder(callbacks)) do
        local one = callbacks[id]
        if one ~= nil and not cleared[id] then
            if one.event == state.screen and state.screen ~= known.screen or one.event == ON.SCREEN and state.screen ~= known.screen
                or one.event == ON.LOADING and state.loading > 0 and state.loading ~= known.loading then
                call(id, one.fn)
            end
        end
    end
    known.screen, known.loading = state.screen, state.loading
end
function draw()
    for _, id in ipairs(inOrder(callbacks)) do
        local one = callbacks[id]
        if one ~= nil and not cleared[id] and one.event == ON.GUIFRAME then call(id, one.fn, {}) end
    end
end
function frames(n) for _ = 1, n or 5 do update() draw() end end
--- The game goes on to another screen.
function go(to)
    state.screen_last, state.screen, state.screen_next = state.screen, to, to
    frames(3)
end

heard, said, faults = {}, {}, {}
function print() end
function dbg() end
function errorf(fmt, ...) said[#said + 1] = "ERROR " .. string.format(fmt, ...) end
function SafeCall(name, fn, ...)
    local got = table.pack(xpcall(fn, debug.traceback, ...))
    if got[1] then return table.unpack(got, 2, got.n) end
    faults[#faults + 1] = name .. ": " .. tostring(got[2])
end
function bootStep() end
function PackPath(name) return "./" .. name end
function PackDir() return "ours" end
DesyncLog = { earlyEvent = function(fmt, ...) said[#said + 1] = string.format(fmt, ...) end }
Network = { isInRun = function() return false end, isServer = function() return isServer == true end }
"""

#: Says each of them as it hears it.
MOD = """
local function hears(what) return function() heard[#heard + 1] = what end end
set_callback(hears("the menu"), ON.MENU)
set_callback(hears("the logo"), ON.LOGO)
set_callback(function(context) heard[#heard + 1] = "its save: " .. context:load() end, ON.LOAD)
"""


class Game:
    """`mods`: name -> its script. `on_screen`: where the game is as the player ticks us. `knows`: the screen that the engine took for the last one."""

    def __init__(self, folder, mods, on_screen="MENU", knows="LOGO", backwards=False, before="", flags=()):
        for name, text in mods.items():
            (folder / "Mods" / "Packs" / name).mkdir(parents=True)
            (folder / "Mods" / "Packs" / name / "main.lua").write_text(textwrap.dedent(text), encoding="utf-8")
        (folder / "mo_host.on").write_text("\n".join(mods) + "\n", encoding="utf-8")
        for name in flags:
            (folder / name).write_text("", encoding="utf-8")
        self.rt = lupa.LuaRuntime(unpack_returned_tuples=True)
        self.rt.execute(ENGINE)
        self.rt.eval("function(at, knows, b) state.screen, state.screen_next, known.screen, backwards = SCREEN[at], SCREEN[at], SCREEN[knows], b end")(
            on_screen, knows, backwards)
        self.rt.execute(before)
        for module in ("callbacks", "determinism", "modHost"):
            self.rt.execute(source("src/%s.lua" % module))
        self.rt.execute(TAIL)               # in the first update after the tick...
        self.rt.execute("frames(10)")       # ...the rest of which comes right after it
        self.fine()

    def fine(self):
        assert not list(self.rt.eval("faults").values()), self.rt.eval("faults[1]")

    def go(self, *screens):
        for screen in screens:
            self.rt.eval("function(name) go(SCREEN[name]) end")(screen)
        self.fine()

    def list(self, name):
        return [str(v) for v in self.rt.eval(name).values()]

    @property
    def heard(self):
        return self.list("heard")

    def said(self, part):
        return [line for line in self.list("said") if part in line]


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path


ways = pytest.mark.parametrize("flags", [(), ("mo_nowrap.on",), ("mo_nodeterminism.on",), ("mo_nowrap.on", "mo_nodeterminism.on")])


@ways
@pytest.mark.parametrize("backwards", [False, True])
def test_a_mod_hears_of_the_logo_between_its_save_and_the_menu(folder, flags, backwards):
    """That is where it hears of it by itself. Then never again, wherever the game goes."""
    game = Game(folder, {"a mod": MOD}, flags=flags, backwards=backwards)
    assert game.heard == ["its save: what was reached", "the logo", "the menu"]
    game.go("CAMP", "LEVEL", "TRANSITION", "LEVEL", "DEATH", "CAMP")
    assert game.heard[2:] == ["the menu"]
    game.go("MENU")
    assert game.heard[2:] == ["the menu"] * 2
    assert not game.list("console")


#: As HDmod has them: lib/entities/olmec.lua, lib/camp.lua and lib/unlocks.lua.
HDMOD = """
local unlocked = false
set_callback(function(context) save = context:load() end, ON.LOAD)
set_callback(function()
    force_olmec_phase_0(true)
end, ON.LOGO)
set_callback(function()
    set_camp_camera_bounds_enabled(false)
end, ON.LOGO)
local function unlocks_load() heard[#heard + 1] = "characters " .. savegame.characters .. " with " .. save end
set_callback(function()
    unlocks_load()
end, ON.LOGO)
"""
PATCHES = """
stomps, bounds, savegame = false, true, { characters = 5 }
function force_olmec_phase_0(on) stomps = on end
function set_camp_camera_bounds_enabled(on) bounds = on end
"""


@ways
@pytest.mark.parametrize("server", [False, True])
def test_olmec_stays_in_his_first_phase(folder, flags, server):
    """On the server's game as well: it plays the same level."""
    game = Game(folder, {"HDmod": HDMOD}, before=PATCHES + "isServer = %s" % str(server).lower(), flags=flags)
    assert game.rt.eval("stomps") is True, "he goes into his second phase"
    assert game.rt.eval("bounds") is False
    assert game.heard == ["characters 5 with what was reached"]
    line, = game.said("ON.LOGO")
    assert "HDmod: 3" in line


ONLY_LOGO = """
set_callback(function() heard[#heard + 1] = "the logo, for %s" end, ON.LOGO)
"""
LOADS = """
set_callback(function() heard[#heard + 1] = "the save of %s" end, ON.LOAD)
"""


@pytest.mark.parametrize("backwards", [False, True])
def test_with_several_mods_each_hears_of_it_when_all_have_loaded(folder, backwards):
    """In the order in which they have asked for it, whatever order the engine loads them in."""
    game = Game(folder, {"one": ONLY_LOGO % "one" + LOADS % "one", "two": LOADS % "two", "three": ONLY_LOGO % "three", "four": LOADS % "four"},
                backwards=backwards)
    loads = ["the save of one", "the save of two", "the save of four"]
    assert game.heard == (loads[::-1] if backwards else loads) + ["the logo, for one", "the logo, for three"]


def test_a_mod_that_loads_nothing_hears_of_it_before_the_menu(folder):
    game = Game(folder, {"a mod": MOD.replace("ON.LOAD", "ON.SAVE")})
    assert game.heard == ["the logo", "the menu"]


@ways
@pytest.mark.parametrize("how", ["as it starts", "in its callback for the save"])
def test_who_has_cleared_it_does_not_hear_of_it(folder, flags, how):
    clears = {"as it starts": "clear_callback(id)", "in its callback for the save": "set_callback(function() clear_callback(id) end, ON.LOAD)"}[how]
    game = Game(folder, {"a mod": ONLY_LOGO % "nobody" + "id = " + (ONLY_LOGO % "whoever has cleared it").strip() + "\n" + clears}, flags=flags)
    assert game.heard == ["the logo, for nobody"]


def test_a_save_that_is_not_loaded_after_all_does_not_keep_it_from_them(folder):
    """The mod has cleared its callback for that before it ran, so the engine never calls it."""
    game = Game(folder, {"a mod": "local id = " + (LOADS % "nobody").strip() + "\n" + ONLY_LOGO % "one" + "clear_callback(id)"})
    assert game.heard == ["the logo, for one"]


@ways
def test_an_error_in_one_does_not_keep_it_from_the_others(folder, flags):
    broken = "set_callback(function() error('no such save') end, ON.LOAD)\nset_callback(function() error('no such logo') end, ON.LOGO)\n"
    menu = "set_callback(function() heard[#heard + 1] = 'the menu' end, ON.MENU)\n"
    game = Game(folder, {"broken": broken, "one": menu + LOADS % "one" + ONLY_LOGO % "one"}, flags=flags)
    assert game.heard == ["the save of one", "the logo, for one", "the menu"]
    assert any("no such save" in line for line in game.list("console")), "Playlunky shows it, as before"
    line, = [line for line in game.said("no such logo") if "ON.LOGO" in line]
    assert "broken" in line


def test_a_mod_that_has_stopped_with_an_error_hears_of_nothing(folder):
    game = Game(folder, {"broken": ONLY_LOGO % "broken" + "error('no')", "one": ONLY_LOGO % "one"})
    assert game.heard == ["the logo, for one"]


@ways
@pytest.mark.parametrize("with_save", [False, True])
def test_a_bare_clear_in_it_means_that_one(folder, flags, with_save):
    """`clear_callback()` clears the one that is running. The engine runs another one just then, and that has to stay."""
    mod = """
        set_callback(function() heard[#heard + 1] = "the menu" clear_callback() end, ON.MENU)
        mine = set_callback(function() heard[#heard + 1] = "the logo" clear_callback() end, ON.LOGO)
    """
    if with_save:
        mod += "saves = set_callback(function() end, ON.LOAD)"
    game = Game(folder, {"a mod": mod}, flags=flags, before="""
        lost = {}
        local clear = clear_callback
        function clear_callback(id)
            local which = id or current
            if callbacks[which] == nil or callbacks[which].event ~= ON.LOGO and callbacks[which].event ~= ON.MENU then lost[#lost + 1] = which end
            clear(id)
        end
    """)
    env = game.rt.eval("ModHost.envs['a mod']")
    assert game.heard == ["the logo", "the menu"]
    assert game.rt.eval("callbacks")[env["mine"]] is None, "it is still there"
    if with_save:
        assert game.rt.eval("loadCallbacks")[env["saves"]] is not None
    game.go("CAMP", "MENU")
    assert game.heard == ["the logo", "the menu"]
    # ...and nothing of ours is gone either
    assert game.list("lost") == []


@ways
def test_but_not_one_from_inside_another_callback(folder, flags):
    """Something that the logo's callback sets off, as a spawn would, clears itself. That is that one's own business."""
    mod = """
        mine = set_callback(function() heard[#heard + 1] = "the logo" insideIt(function() clear_callback() end) end, ON.LOGO)
    """
    game = Game(folder, {"a mod": mod}, flags=flags, before="""
        local clear = clear_callback
        function clear_callback(id) meant = (meant or "") .. " " .. tostring(id or current) clear(id) end
    """)
    assert game.heard == ["the logo"]
    assert game.rt.eval("meant") == " 9999"
    assert game.rt.eval("callbacks")[game.rt.eval("ModHost.envs['a mod']")["mine"]] is not None


SKIPS = {
    "a warp": "warp(1, 1, THEME.DWELLING)",
    "a screen": "state.screen_next = SCREEN.CAMP state.loading = FADE.OUT state.fade_timer = 5",
    "all of it": """state.screen_next = SCREEN.LEVEL state.world_start = 1 state.level_start = 1 state.theme_start = THEME.DWELLING
        state.world_next = 1 state.level_next = 1 state.theme_next = THEME.DWELLING state.quest_flags = 1 state.loading = 1""",
}


@ways
@pytest.mark.parametrize("how", sorted(SKIPS))
def test_whoever_skips_the_intro_does_not_throw_the_player_out_of_the_menu(folder, flags, how):
    """By itself such a mod does that while the logo is there. The player is in the main menu, and wants to stay there."""
    game = Game(folder, {"skips": LOADS % "it" + "set_callback(function() %s end, ON.LOGO)" % SKIPS[how]}, flags=flags)
    assert game.rt.eval("state.loading") == 0 and game.rt.eval("state.screen_next") == 4
    for name in ("world_start", "level_start", "theme_start", "world_next", "level_next", "theme_next", "quest_flags", "fade_timer"):
        assert game.rt.eval("state." + name) == 0, name
    assert len(game.said("stays where it is")) == 1


@ways
@pytest.mark.parametrize("engine_tells", [True, False])
def test_as_long_as_the_logo_is_on_the_screen_it_is_the_engines_to_tell_them(folder, flags, engine_tells):
    """If we were there that early: nobody hears of it twice, and whoever the engine has not told does with the next screen."""
    game = Game(folder, {"a mod": ONLY_LOGO % "it" + LOADS % "it"}, on_screen="LOGO", knows="TITLE" if engine_tells else "LOGO", flags=flags)
    assert game.heard == ["the save of it"] + ["the logo, for it"] * engine_tells
    game.go("INTRO", "TITLE", "MENU")
    assert game.heard == ["the save of it", "the logo, for it"]


def test_the_other_screens_before_the_menu_are_over_and_the_log_says_so(folder):
    """What a mod does there it does to what is on that screen."""
    game = Game(folder, {"a mod": """
        for _, name in ipairs({ "INTRO", "PROLOGUE", "TITLE", "INTRO" }) do
            set_callback(function() heard[#heard + 1] = name end, ON[name])
        end
    """, "another": "", "a third": "set_callback(function() end, ON.TITLE)"})
    assert game.heard == []
    line, = game.said("ON.INTRO")
    assert "a mod: 2 for ON.INTRO, 1 for ON.PROLOGUE, 1 for ON.TITLE" in line and "a third: 1 for ON.TITLE" in line and "another" not in line


@pytest.mark.parametrize("on, over, hears", [
    ("INTRO", None, ["INTRO", "PROLOGUE", "TITLE", "MENU"]),
    ("PROLOGUE", "1 for ON.INTRO", ["PROLOGUE", "TITLE", "MENU"]),
    ("TITLE", "1 for ON.INTRO, 1 for ON.PROLOGUE", ["TITLE", "MENU"]),
    ("MENU", "1 for ON.INTRO, 1 for ON.PROLOGUE, 1 for ON.TITLE", ["MENU"]),
])
def test_a_screen_that_is_still_to_come_is_not_over(folder, on, over, hears):
    """Nor is the one that the game is on: it is the engine's to tell them of it, and it does."""
    screens = ["INTRO", "PROLOGUE", "TITLE", "MENU"]
    game = Game(folder, {"a mod": "".join('set_callback(function() heard[#heard + 1] = "%s" end, ON.%s)\n' % (name, name) for name in screens)
                         + ONLY_LOGO % "it"}, on_screen=on)
    game.go(*screens[screens.index(on) + 1:])
    assert game.heard == ["the logo, for it"] + hears
    lines = game.said("That is not done")
    assert len(lines) == (over is not None), lines
    assert over is None or lines[0].endswith("a mod: " + over), lines


def test_with_no_mod_for_it_nothing_is_said_or_done(folder):
    game = Game(folder, {"a mod": "set_callback(function() heard[#heard + 1] = 'the menu' end, ON.MENU)"})
    assert game.heard == ["the menu"]
    assert not game.said("ON.LOGO") and not game.said("ON.INTRO")


def test_an_engine_without_that_event(folder):
    """Overlunky has always had it. But nothing of ours may stop at such a thing."""
    game = Game(folder, {"a mod": "set_callback(function() heard[#heard + 1] = 'the menu' end, ON.MENU)"}, before="ON.LOGO, SCREEN.LOGO = nil, nil")
    assert game.heard == ["the menu"]


@ways
def test_what_is_registered_in_it_is_there(folder, flags):
    """A mod may set the rest of itself up there."""
    game = Game(folder, {"a mod": """
        set_callback(function()
            set_callback(function() heard[#heard + 1] = "the camp" end, ON.CAMP)
            set_callback(function() heard[#heard + 1] = "the logo once more" end, ON.LOGO)
        end, ON.LOGO)
    """}, flags=flags)
    game.go("CAMP")
    assert game.heard == ["the camp"]
