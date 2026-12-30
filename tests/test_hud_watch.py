"""Is the health, bombs and ropes display on the screen? (dev126, measurement only)

In room FTXT two players had none for a whole floor, and three logs did not say why. The log
now names what the game does about it: one line on a floor, and one for a change that stays.

Run:  python -m pytest tests/test_hud_watch.py -q
"""

from __future__ import annotations

import pathlib

import lupa
import pytest

SRC = (pathlib.Path(__file__).resolve().parents[1] / "src" / "hudWatch.lua").read_text(encoding="utf-8")

ENGINE = """
ON = { RENDER_PRE_HUD = 117, RENDER_POST_HUD = 118, GUIFRAME = 100 }
SCREEN = { LEVEL = 12, TRANSITION = 13 }
hooks, said, errors, looks = {}, {}, {}, 0
function set_callback(fn, on) hooks[on] = fn end
function SafeCall(name, fn, ...) local ok, e = pcall(fn, ...) if not ok then errors[#errors + 1] = e end end
state = { screen = 12, pause = 0, loading = 0, level_flags = 0 }
function get_local_state() return state end
Network = { inputEpoch = 1, inRun = true, isInRun = function() return Network.inRun end }
InputSync = { s = 1, f = 0, level = true, position = function() return InputSync.s, InputSync.f end,
    onLevel = function() return InputSync.level end }
DesyncLog = { event = function(...) said[#said + 1] = string.format(...) end }
players = { { health = 4 }, { health = 4 } }
function get_player(i) return players[i] end
-- nobody writes to what the game draws
local function readOnly(t)
    return setmetatable({}, { __index = t, __newindex = function() error("written to", 2) end })
end
rows, more = {}, {}
for i = 1, 4 do rows[i] = { enabled = true, health = 4 } more[i] = { opacity = 0.5 } end
hud = { y = 0.96, opacity = 1.0 }
function get_hud()
    looks = looks + 1
    local a, b = {}, {}
    for i = 1, 4 do a[i], b[i] = readOnly(rows[i]), readOnly(more[i]) end
    return readOnly({ inventory = a, players = b })
end
draws, stopped = true, false
function run(seconds)
    for _ = 1, seconds * 60 do
        InputSync.f = InputSync.f + 1
        if draws then
            hooks[ON.RENDER_PRE_HUD]({}, readOnly(hud))
            if not stopped then hooks[ON.RENDER_POST_HUD]({}, readOnly(hud)) end
        end
        hooks[ON.GUIFRAME]({})
    end
    assert(errors[1] == nil, errors[1])
end
"""


@pytest.fixture
def rt():
    rt = lupa.LuaRuntime(unpack_returned_tuples=True)
    rt.execute(ENGINE)
    rt.execute(SRC)
    return rt


def said(rt):
    return list(rt.globals().said.values())


def test_a_floor_has_one_line_and_nothing_is_written(rt):
    rt.execute("run(60)")
    assert said(rt) == ["HUD at 1:120: drawn, height 1.0, row 1 on, row 2 on"]
    assert rt.eval("looks") == 120, "twice a second"
    rt.execute("InputSync.s, InputSync.f = 3, 0 run(60)")
    assert said(rt)[1:] == ["HUD at 3:120: drawn, height 1.0, row 1 on, row 2 on"]


@pytest.mark.parametrize("change, now", [
    ("draws = false", "NOT drawn by the game, row 1 on, row 2 on"),
    ("draws = false state.level_flags = 1 << 20",
     "NOT drawn by the game, hidden as in a transition, row 1 on, row 2 on"),
    ("state.level_flags = 1 << 21", "drawn, hidden as in the camp, height 1.0, row 1 on, row 2 on"),
    ("stopped = true", "NOT drawn: a mod stops the game from it, height 1.0, row 1 on, row 2 on"),
    ("hud.y = 1.4", "drawn, height 1.4, row 1 on, row 2 on"),
    ("hud.opacity = 0", "drawn, height 1.0, faded out, row 1 on, row 2 on"),
    ("rows[2].enabled = false", "drawn, height 1.0, row 1 on, row 2 OFF"),
    ("rows[1].health = 0", "drawn, height 1.0, row 1 on EMPTY, row 2 on"),
    ("more[1].opacity = 0", "drawn, height 1.0, row 1 on faded out, row 2 on"),
    ("players[2] = nil", "drawn, height 1.0, row 1 on"),
])
def test_what_is_wrong_with_it_is_said_once_and_when_it_is_over(rt, change, now):
    rt.execute("run(10) %s run(20)" % change)
    assert said(rt)[1:] == ["HUD at 1:720: " + now]
    rt.execute("""draws, stopped, state.level_flags, hud.y, hud.opacity = true, false, 0, 0.96, 1
        rows[1].health, rows[2].enabled, more[1].opacity, players[2] = 4, true, 0.5, { health = 4 } run(20)""")
    assert said(rt)[2:] == ["HUD at 1:1920: drawn, height 1.0, row 1 on, row 2 on"]


def test_what_passes_is_not_worth_a_line(rt):
    """It slides in, a hit lights it up, the dead have no health."""
    rt.execute("""run(10) hud.y = 1.3 run(1) hud.y = 0.96 run(5) hud.opacity = 0.7 more[1].opacity = 0.9 run(10)
        rows[2].health, players[2].health = 0, 0 run(10)""")
    assert len(said(rt)) == 1


def test_a_flicker_does_not_fill_the_log(rt):
    rt.execute("for _ = 1, 30 do draws = not draws run(4) end")
    assert len(said(rt)) == 6
    rt.execute("InputSync.s = 3 draws = true run(5)")
    assert len(said(rt)) == 7, "the next floor has its own"


@pytest.mark.parametrize("away", ["Network.inRun = false", "InputSync.level = false", "state.screen = 13",
                                  "state.pause = 1", "state.loading = 2"])
def test_only_on_a_floor_of_a_run_that_is_being_played(rt, away):
    rt.execute(away + " draws = false run(20)")
    assert said(rt) == [] and rt.eval("looks") == 0


def test_the_same_floor_of_another_run_has_its_own_line(rt):
    rt.execute("run(5) Network.inputEpoch = 2 run(5)")
    assert len(said(rt)) == 2


def test_a_build_without_the_hud_hooks_is_left_alone():
    rt = lupa.LuaRuntime(unpack_returned_tuples=True)
    rt.execute(ENGINE)
    rt.execute("ON.RENDER_PRE_HUD = nil")
    rt.execute(SRC)
    assert rt.eval("next(hooks)") is None
