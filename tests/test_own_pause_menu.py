"""One player has the pause menu open, or has left the game's window, and the others play on (dev139).

The game stands by a flag of its own then (`state.pause & 1`). In a run of a room our gate takes that down as each update begins, so the world goes on there as well. But the menu raises it by
itself, and nobody knows whether it does so before an update or in the middle of one, nor whether only as it opens or for as long as it is open. If it is up at the end of an update, the
game had none of ON.GAMEFRAME there: neither for a hosted mod, whose count of frames stood still, nor for what we do in every frame ourselves (a layer door's trip is one of those things). A mod
that asks `state.pause == 0` in ON.POST_UPDATE, as Spelunky 2.5's wheel does, did not do anything there at all. All of that on one player's game only. A mod's timers of a level have their
turn behind all callbacks.

So nothing at the end of such an update finds that flag now. It is up again before the picture, because the game may draw the menu by it.

Run:  python -m pytest tests/test_own_pause_menu.py -q
"""

from __future__ import annotations

import pathlib
import random

import pytest

import test_catch_up as replays
import test_rollback_timers as timers
import whole_game
from player_rooms import Bench, stands, the_timers
from test_catch_up import game as a_game_with_replays # (a fixture)
from test_joins import walks
from whole_game import FRAME

#: `menuOpen`: the player has it open. `raises`: when the game raises the flag for it. `once`: only as it opens. For each picture `pictured` has whether the flag had been raised in the update before, and
#: whether it was up as the game drew it, and `drawnOver` has the same as the scripts then drew over that. What the mod hears in the frames of a run, its timers among it, is in `heard`: the event, whether the
#: world goes on as far as it can tell, its count of frames and a roll of its dice.
MENU = the_timers() + r"""
menuOpen, once, raises, pictured, drawnOver, heard, raisedNow, raisedLast = false, false, "in the update", {}, {}, {}, 0, 0
local function raise()
    if menuOpen then
        state.pause, raisedNow, menuOpen = state.pause | 1, 1, not once
    end
end
afterTick = function()
    if scene ~= nil and state.screen == SCREEN.LEVEL and state.loading == FADE.NONE then -- (a scene of the game, which every game has)
        state.pause = state.time_level > 100 and state.time_level <= 200 and state.pause | 4 or state.pause & ~4
    end
    if raises == "in the update" then raise() end
end
local aFrame = frame
frame = function(ms)
    if raises == "in the update" then pictured[#pictured + 1] = raisedNow .. (state.pause & 1) end
    raisedLast, raisedNow = raisedNow, 0
    if raises == "before it" then raise() end
    aFrame(ms)
end
alsoHas = function(set_callback, env)
    set_callback(function() if raises == "in the update" then drawnOver[#drawnOver + 1] = raisedLast .. (state.pause & 1) end end, ON.GUIFRAME)
    local function hears(event)
        return function()
            if Network.isInRun() and EventSync.hasGotThere() and state.loading == FADE.NONE and (state.screen == SCREEN.LEVEL or state.screen == SCREEN.TRANSITION) then
                local s, f = InputSync.position()
                heard[#heard + 1] = string.format("run %d, screen %d, frame %d (floor %d at %d): %s, %s, %d, %d", Network.inputEpoch, s, f, state.level_count, state.time_level, event,
                    state.pause == 0 and "goes on" or "stands", env.get_frame(), env.math.random(1000))
            elseif state.loading == FADE.NONE and event == "GAMEFRAME" then
                ofItsOwn = (ofItsOwn or 0) + 1
            end
        end
    end
    for _, event in ipairs({ "PRE_UPDATE", "POST_UPDATE", "FRAME", "GAMEFRAME" }) do set_callback(hears(event), ON[event]) end
    local host, inARoom = timerHost(), function() return true end
    set_callback(function()
        for _, one in ipairs({ { "set_interval", 1 }, { "set_interval", 7 }, { "set_timeout", 30 }, { "set_global_interval", 3 }, { "set_global_timeout", 40 } }) do
            host.setsTimer(one[1], hears(one[1] .. " " .. one[2]), one[2], inARoom)
        end
    end, ON.LEVEL)
end
"""


@pytest.fixture(autouse=True)
def with_a_pause_menu(monkeypatch):
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE + MENU)


def heard(game):
    return [str(line) for line in game.rt.globals().heard.values()]


def opens(game, how="in the update", once=False):
    game.rt.execute(f'menuOpen, once, raises = true, {"true" if once else "false"}, "{how}"')


def closes(game):
    game.rt.execute("menuOpen, raisedNow = false, 0; state.pause = state.pause & ~1")


def all_hear_the_same(room, least=1000):
    room.check()
    first, *others = [heard(g) for g in room.alive]
    for other in others:
        both = min(len(first), len(other))
        assert both > least
        apart = next((i for i in range(both) if first[i] != other[i]), None)
        assert apart is None, (apart, "of", both, first[apart - 1:apart + 3], other[apart - 1:apart + 3])


def is_drawn(game, doors=0, least=3):
    """The flag is up at each picture after an update that raised it, and at no other. (`doors`: in the update in which a screen has faded in there is no ON.GAMEFRAME on any game. So it is up again
    a moment later there: for what the scripts draw, and not for what the game has drawn itself. Unless the mod has a timer of that level, whose turn it is up behind.)"""
    of_the_game, of_scripts = [[str(one) for one in game.rt.globals()[name].values()] for name in ("pictured", "drawnOver")]
    assert of_the_game.count("10") == doors and "01" not in of_the_game and of_the_game.count("11") > least, {one: of_the_game.count(one) for one in set(of_the_game)}
    assert not of_scripts or set(of_scripts) <= {"00", "11"} and of_scripts.count("11") > least, {one: of_scripts.count(one) for one in set(of_scripts)}


HOW = [("in the update", False), ("in the update", True), ("before it", False)]


@pytest.mark.parametrize("server", [False, True])
@pytest.mark.parametrize("how, once", HOW)
@pytest.mark.parametrize("who", [0, 1])
def test_the_mods_of_every_game_hear_the_same(monkeypatch, who, how, once, server):
    room = Bench(monkeypatch, server=server, hosted=True)
    room.start()
    room.run(1)
    game = room.players[who]
    for _ in range(5):
        opens(game, how, once)
        room.run(0.7)
        closes(game)
        room.run(0.3)
    all_hear_the_same(room)
    if how == "in the update":
        is_drawn(game)
    # (once for a floor, and only where it was so: whoever reads such a log knows how the real menu does it)
    assert [len([line for line in g.lines if "the pause menu here" in line]) for g in room.alive] == [int(g is game and how == "in the update") for g in room.alive]
    assert all({line.split(", ")[3] for line in heard(g)} == {"goes on"} for g in room.alive)


@pytest.mark.parametrize("how, once", HOW)
def test_open_all_the_way_through_a_door(monkeypatch, how, once):
    """From before the exit, on the transition, and until the next floor is played. What a mod sees first of a floor is the end of the update in which that one has faded in."""
    room = Bench(monkeypatch, server=False, hosted=True)
    room.play = walks
    room.start()
    room.run(2)
    opens(room.players[1], how, once)
    room.until(lambda: all(g.at[0] == 3 and g.at[1] > 90 for g in room.players), 40)
    all_hear_the_same(room)
    if how == "in the update":
        is_drawn(room.players[1], doors=0 if once else 1, least=0 if once else 3) # (that of the transition)
    assert room.players[0]["state.level_count"] == 1
    closes(room.players[1])
    room.floor(4)
    all_hear_the_same(room)


@pytest.mark.parametrize("hosted", [False, True])
@pytest.mark.parametrize("server", [False, True])
def test_what_we_do_in_every_frame_ourselves(monkeypatch, server, hosted):
    """The layer doors' trips, the lights, the money. Without a hosted mod as well."""
    room = Bench(monkeypatch, server=server, hosted=hosted)
    for game in room.alive:
        game.rt.execute("""for _, what in ipairs({ EventSync, InputSync }) do
                local was = what.gameframeTick
                what.gameframeTick = function()
                    local s, f = InputSync.position()
                    if state.screen == SCREEN.LEVEL and state.loading == FADE.NONE and f > 0 then ours = ours or {}; ours[f] = (ours[f] or 0) + 1 end
                    was()
                end
            end""")
    room.start()
    room.run(1)
    opens(room.players[1])
    room.run(2)
    is_drawn(room.players[1])
    room.check()
    for game in room.alive:
        ours = dict(game.rt.globals().ours.items())
        assert sorted(ours) == list(range(1, max(ours) + 1)) and max(ours) > 150
        # (once for each of the two, and again in an update that our gate holds)
        assert min(ours.values()) == 2


@pytest.mark.parametrize("server", [False, True])
@pytest.mark.parametrize("hosted", [False, True])
def test_a_late_player_who_has_it_open_catches_up(monkeypatch, hosted, server):
    """It is as many frames behind as after such a gap without it."""
    room = Bench(monkeypatch, server=server, hosted=hosted)
    room.start()
    room.run(2)
    one, late = room.players
    opens(late)
    room.run(0.5)
    late.frozen_until = room.ms + 1500
    room.run(1.4)
    assert one.at[1] - late.at[1] > 50, (one.at, late.at)
    room.run(1.6)
    assert one.at[0] == late.at[0] == 1 and one.at[1] - late.at[1] < 8, (one.at, late.at)
    is_drawn(late)
    if hosted:
        all_hear_the_same(room)
    room.check()
    assert room.same()


def it_stands(game, run):
    """...from the very moment on in which the menu opens."""
    run(1)
    opens(game)
    run(2)
    before = game["state.time_level"], game["ofItsOwn"]
    run(60)
    assert (game["state.time_level"], game["ofItsOwn"], game["state.pause"]) == (*before, 1)
    is_drawn(game)
    closes(game)
    run(60)
    assert game["state.time_level"] > before[0] + 50 and game["ofItsOwn"] > before[1] + 50


def test_in_the_camp_it_stands_as_ever(monkeypatch):
    """There each game is for itself, and nobody else needs that one to go on."""
    room = Bench(monkeypatch, server=False, hosted=True)
    room.run(1)
    it_stands(room.players[0], lambda frames: room.run(frames / 60))


def test_alone_it_stands_as_ever():
    class Nobody: # (what a game needs of a room)
        ms = 0.0

        def post(self, *_, **__):
            pass
    room = Nobody()
    game = whole_game.Game(room, 22001, hosted=True)

    def run(frames):
        for _ in range(frames):
            room.ms += FRAME
            game.frame()
    run(5)
    game.rt.execute("warp(1, 1, THEME.BASE_CAMP)")
    run(60)
    game.rt.execute("warp(1, 1, THEME.DWELLING)")
    run(60)
    assert game["state.screen"] == 12 and not game["Network.isInRun()"] and game["state.time_level"] > 20
    it_stands(game, run)
    assert not [line for line in game.lines if "the pause menu here" in line]


def test_in_a_scene_of_the_game(monkeypatch):
    """That one is another pause, and every game has it. So nobody hears of a frame there, and the menu's stays as it is."""
    room = Bench(monkeypatch, server=False, hosted=True)
    for game in room.players:
        game.rt.execute("scene = true")
    room.play = stands
    room.start()
    room.run(1)
    opens(room.players[1])
    room.run(4)
    all_hear_the_same(room, 800)
    is_drawn(room.players[1])
    for game in room.players:
        there = [line for line in heard(game) if 105 < int(line.split(" at ")[1].split(")")[0]) < 195]
        assert len(there) > 200 and {line.split(", ")[3] for line in there} == {"stands"} and not any("GAMEFRAME" in line for line in there)


def test_it_is_closed_again_in_an_update_that_nobody_plays(monkeypatch):
    """The game stands and waits for the other player. What was up as the last update ended has to be gone as soon as the menu is."""
    room = Bench(monkeypatch, server=False, hosted=True)
    room.start()
    room.run(1)
    one, other = room.players
    opens(one)
    room.run(0.5)
    other.frozen_until = room.ms + 400
    room.run(0.2)
    closes(one)
    room.run(0.1)
    assert one["state.pause"] == 0
    room.run(2)
    assert one["state.pause"] == 0
    all_hear_the_same(room, 700)


# ------------------------------------------------------------------------------------ frames that are played again, or several at once


#: What src/inputSync.lua does about it, on the engine of tests/test_catch_up.py. There the real one is not loaded. `menuAt`: the frames in which the player has the menu open.
MENU_THERE = """
menuAt, raised = {{}}, 0
do
    local module = {{ ordered = function(event, name, fn, tail) (tail and Determinism.tail or Determinism.head)(event, name, fn) end }}
    local active, Network, get_local_state = true, {{ isInRun = function() return true end }}, function() return state end
    {}
    {}
    InputSync.ownMenu = module.ownMenu
end
"""
RAISES_THERE = """
local innerStep, hears = step, env.hears
step = function() innerStep(); if menuAt[off] then state.pause, raised = state.pause | 1, raised + 1 end end
env.hears = function(line) hears(line .. (state.pause == 1 and " (it stands)" or "")) end -- (one that a mod has made itself is the same on every game)
"""


def the_menus_part():
    source = (pathlib.Path(__file__).resolve().parent.parent / "src" / "inputSync.lua").read_text(encoding="utf-8")

    def cut(first, last):
        begin = source.index(first)
        return source[begin:source.index(last, begin)]
    return MENU_THERE.format(cut("module.ownMenu = { hidden = false }\n", "--- Runs before every simulation tick."),
                             cut('if ON.POST_UPDATE ~= nil then\n    module.ordered(ON.PRE_UPDATE, "inputSync:ownMenu"', "\nend\n") + "\nend\n")


@pytest.mark.parametrize("first", range(0, 40, 10))
def test_in_a_correction_a_wrong_guess_a_drill_and_as_a_game_catches_up(a_game_with_replays, monkeypatch, first):
    """The player opens it at any moment. The mods are made up by dice, and each hears just what it hears in a game without a menu to which none of that happens."""
    gate = replays.GATE.replace("    Rollback.preUpdate()\n", "    Rollback.preUpdate()\n    state.pause = state.pause & ~1\n")
    assert gate != replays.GATE
    monkeypatch.setattr(timers, "GATE", the_menus_part() + gate)
    for seed in range(first, first + 10):
        dice = random.Random(seed)
        how = dice.choice(["correct=1", "drill=2", "several at once", "nothing"])
        mod, fades = replays.any_mod(dice, last=420, leaves=False), replays.FADES % (1, dice.randint(1, 4))
        menu, asks = "", []
        for _ in range(dice.randint(2, 4)):
            at = dice.randint(1, 390)
            menu += f"for n = {at}, {at + dice.choice([1, 5, 40, 150])} do menuAt[n] = true end; "
        if how == "several at once":
            menu += "".join(f"plan[{n}] = {dice.randint(0, 7)}; " for n in range(1, 420))
        elif how == "correct=1":
            for _ in range(dice.randint(1, 5)):
                when = dice.randint(125, 400)
                kept = dice.choice([n for n in (120, 240, 360) if n < when])
                asks.append((when, *dice.choice([("correct", kept), ("predict", dice.randint(max(kept, when - 60), when))])))
        ways = []
        for with_it in (True, False):
            rt = a_game_with_replays(f"{seed} {with_it}", flag=how if with_it and "=" in how else None)
            rt.execute(replays.HEARS + replays.ASKS + fades + RAISES_THERE + (menu if with_it else ""))
            replays.load(rt, mod)
            for one in asks if with_it else ():
                replays.ask(rt, *one)
            rt.execute("go(420)")
            assert list(rt.globals().failures.values()) == [] and (rt.eval("raised") > 0) == with_it, (seed, how)
            told = [str(line) for line in rt.globals().told.values()]
            assert ("LOAD " in " ".join(told)) == (with_it and "=" in how), (seed, how)
            ways.append([line for line in replays.counts(told) if int(line.split("off=")[1].split()[0]) < 415])
        assert ways[0] == ways[1], (seed, how, asks, menu, fades, mod)
