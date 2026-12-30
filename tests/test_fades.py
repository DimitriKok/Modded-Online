"""What a player presses while the screen fades (dev136). A load that is not to happen is called off by us: a lone Instant Restart, or the options in the middle of a run. What
was going on before that has to go on.

The game holds the world by a pause from the start of a load on. It takes that down itself, and only when the fade after the load is over. Until dev135 whoever had pressed Instant
Restart had every fade cut off for half a second, that of a floor which had just been loaded too. The pause was never taken down then: their game stood there for good, and the
others waited for it.

Run:  python -m pytest tests/test_fades.py -q
"""

from __future__ import annotations

import pytest

from player_rooms import OTHER_FLOOR, Bench, stands
from test_restart_and_mods import HOW, a_new_run, comes_back, everybody_presses, fades_out, in_the_fade, is_put_out, orders, rooms
from test_restart_at_a_door import PRESS, to_the_door
from whole_game import Game, walk

IN_AN_UPDATE = "afterTick = function() afterTick = nil; %s end"
OPTIONS = IN_AN_UPDATE % "state.screen_next, state.loading, state.fade_timer = SCREEN.%s, FADE.OUT, 8"
LEVEL, TRANSITION, CAMP = 12, 13, 11
# (out of a run only the game's own flag says that it is a restart, so there it is up both times)
OUT_OF_A_RUN = {**HOW, "twice": f"local first; first = function() afterTick = function() afterTick = nil; {PRESS} end; {PRESS} end; afterTick = first"}


def plays_to(room, screen):
    """They get there, and stand on it."""
    room.play = lambda n, g: walk(n, g) & ~2 if g.at[0] < screen else 0


def on_the_way_in(monkeypatch, server, screen, who, left):
    """That screen has been loaded, and fades in for so many frames more on one game."""
    room = Bench(monkeypatch, server=server)
    plays_to(room, screen)
    room.start()
    one = room.players[who]
    # (the gate counts a screen from its first frame on)
    room.until(lambda: one["loads"] == screen + 1 and one["state.loading"] == 3 and one["state.fade_timer"] == left, 60)
    return room, one


def nobody_stands(room, screen):
    """Everybody plays on that screen, in the same world."""
    kind = TRANSITION if screen % 2 == 0 else LEVEL
    assert [(g.at[0], g["state.screen"], g["state.loading"], g["state.pause"]) for g in room.alive] == [(screen, kind, 0, 0)] * len(room.alive)
    assert min(g.at[1] for g in room.alive) > 100
    assert room.same()


def the_run_goes_on(room, screen, floors=2):
    room.play = walk
    for n in range(1, floors + 1):
        room.floor(screen + n)
        assert room.same()
    room.check()


@rooms
@pytest.mark.parametrize("who", [0, 1])
@pytest.mark.parametrize("how", HOW)
@pytest.mark.parametrize("screen", [1, 2, 3], ids=["the first floor", "a transition", "the second floor"])
@pytest.mark.parametrize("left", [8, 3, 1])
def test_a_lone_restart_as_the_screen_fades_in(monkeypatch, server, who, how, screen, left):
    room, one = on_the_way_in(monkeypatch, server, screen, who, left)
    epoch = room.room.input_epoch
    one.rt.execute(HOW[how])
    room.run(3)
    nobody_stands(room, screen)
    assert room.room.input_epoch == epoch
    if screen == 1:
        if (how, left) == ("between two", 8):  # (in the very picture in which that floor has come: it was for the run that is just beginning)
            one.rt.execute(PRESS)
            room.run(0.5)
        room.players[1 - who].rt.execute(PRESS)  # the first one has counted as a vote, and with this one it is two
        a_new_run(room, epoch)
        screen = 1
    the_run_goes_on(room, screen)


@pytest.mark.parametrize("who", [0, 1])
@pytest.mark.parametrize("what", ["a lone restart", "the options"])
@pytest.mark.parametrize("held", ["at once", "from the next update on"])
@pytest.mark.parametrize("stands", [False, True], ids=["which is a frame of the world", "which is none"])
def test_in_the_very_update_that_ends_the_fade(monkeypatch, who, what, held, stands):
    """That fade is over then. Put back it would end once more, and with a frame more than the others have had this game would be ahead of them for the whole floor (dev136 and dev137).
    Nobody has seen yet whether that update moves the world in the real game, nor when the game begins to hold it for the new load, so here is each."""
    monkeypatch.setattr(Game, "FADE_STANDS", stands)
    room, one = on_the_way_in(monkeypatch, False, 3, who, 1)
    press = PRESS if what == "a lone restart" else "state.screen_next, state.loading, state.fade_timer = SCREEN.OPTIONS, FADE.OUT, 8"
    one.rt.execute(IN_AN_UPDATE % (press + ("; state.pause = state.pause | 2" if held == "at once" else "")))
    room.run(3)
    nobody_stands(room, 3)
    assert len({g["state.time_level"] - g.at[1] for g in room.alive}) == 1
    the_run_goes_on(room, 3)


def test_the_fade_goes_on_where_it_was(monkeypatch):
    room, one = on_the_way_in(monkeypatch, False, 3, 1, 6)
    one.rt.execute("state.fade_length = 8")
    one.rt.execute(IN_AN_UPDATE % ("state.fade_length = 20; " + PRESS.replace("FADE.OUT, 8", "FADE.OUT, 20")))
    room.step()
    assert (one["state.loading"], one["state.fade_length"]) == (3, 8) and 5 <= one["state.fade_timer"] <= 6
    room.until(lambda: one["state.loading"] == 0, 0.12)
    assert one["state.pause"] == 0


@pytest.mark.parametrize("read", ["nil", "real[k]"], ids=["not there", "not to be written"])
def test_an_overlunky_that_names_the_fade_otherwise(monkeypatch, read):
    """The names of these two fields are from the end of 2023. Without them it is a fade of another length, and no more."""
    room = Bench(monkeypatch, server=False)
    room.play = stands
    room.start()
    room.run(1)
    one = room.players[1]
    one.rt.execute("""
        local real, new = state, { fade_timer = true, fade_length = true }  -- (the made-up engine goes on with the real one)
        local proxy = setmetatable({}, { __index = function(_, k) if new[k] then return %s end return real[k] end, __newindex = function(_, k, v)
            if new[k] then error("sol: cannot set (new_index) into this object") end
            real[k] = v
        end })
        function get_local_state() return proxy end
        real.loading, real.pause, real.fade_timer = FADE.IN, 2, 6""" % read)
    room.step()
    one.rt.execute(HOW["in an update"])
    room.step()
    assert (one["state.loading"], one["state.quest_flags & 1"], one["state.pause"]) == (3, 0, 2)
    room.until(lambda: one["state.loading"] == 0, 0.2)
    room.run(1)
    assert one["state.pause"] == 0 and room.same()


@rooms
@pytest.mark.parametrize("who", [0, 1])
@pytest.mark.parametrize("screen", ["LEVEL", "TRANSITION"])
@pytest.mark.parametrize("left", [7, 4, 1])
def test_a_lone_restart_right_before_the_next_screen(monkeypatch, server, who, screen, left):
    """The load is so quick that the next screen fades in within half a second from the press."""
    if screen == "LEVEL":
        room = Bench(monkeypatch, server=server)
        plays_to(room, 2)
        room.start()
        there = 2
    else:
        room = to_the_door(monkeypatch, server)
        plays_to(room, 3)
        there = 3
    one = room.players[who]
    room.until(lambda: one.at[0] == there - 1 and one["state.loading"] == 1 and one["state.fade_timer"] == left, 40)
    one.rt.execute(HOW["in an update"])
    room.run(3)
    nobody_stands(room, there)
    the_run_goes_on(room, there)


@rooms
@pytest.mark.parametrize("menu", ["OPTIONS", "PLAYER_PROFILE", "LEADERBOARD"])
@pytest.mark.parametrize("when", ["they play", "the way out", "the way in"])
@pytest.mark.parametrize("left", [6, 1])
def test_the_options_in_a_run(monkeypatch, server, menu, when, left):
    """The pause menu does not stop the world in a run. So somebody can have it open as all go through the door, and choose the options right then. They stayed behind."""
    screen = 2 if when == "the way out" else 3
    if when == "the way in":
        room, one = on_the_way_in(monkeypatch, server, screen, 1, left)
    else:
        room = Bench(monkeypatch, server=server)
        plays_to(room, screen)
        room.start()
        one = room.players[1]
        if when == "they play":
            room.floor(screen)
            room.run(left / 60)
        else:
            room.until(lambda: one.at[0] == 1 and one["state.loading"] == 1 and one["state.fade_timer"] == left, 40)
    one.rt.execute(OPTIONS % menu)
    room.run(3)
    nobody_stands(room, screen)
    assert one.said.count("Settings are locked during an online run") == 1
    the_run_goes_on(room, screen)


@orders
@pytest.mark.parametrize("since", ["a floor", "the death screen", "a floor loaded again"])
@pytest.mark.parametrize("left", [8, 4, 1])
def test_the_options_as_our_own_warp_begins(monkeypatch, order, since, left):
    """They go along all the same."""
    room, one = in_the_fade(monkeypatch, order, None, since, left)
    one.rt.execute(OPTIONS % "OPTIONS")
    room.run(3)
    assert {(g["state.screen"], g["state.loading"], g["state.pause"], g["Network.isInRun()"]) for g in room.alive} == {(LEVEL, 0, 0, True)}
    assert len({g.at[0] for g in room.alive}) == 1 and room.same()
    the_run_goes_on(room, room.alive[0].at[0])


@orders
@pytest.mark.parametrize("since", ["a floor", "the death screen"])
@pytest.mark.parametrize("left", [6, 3, 1])
@pytest.mark.parametrize("first", ["the relay", "the player"])
def test_the_run_is_over_for_somebody_who_goes_to_the_camp_in_the_fade(monkeypatch, order, since, left, first):
    """A run begins again. One ends their adventure as it does, and is out of it by then. They were led onto its first floor, in no run, and stayed there."""
    room, one = in_the_fade(monkeypatch, order, None, since, left)
    asked = len(room.wire)
    if first == "the relay":
        is_put_out(monkeypatch, room, one)
    one.rt.execute(IN_AN_UPDATE % "play_adventure()")
    if first == "the player":
        is_put_out(monkeypatch, room, one)
    room.until(lambda: one["state.screen"] == CAMP and one["state.loading"] == 0, 3)
    assert one["state.pause"] == 0 and one["state.theme"] == 17
    comes_back(room, one, asked)


@orders
@pytest.mark.parametrize("fade", [3, 1], ids=["fades in", "fades out"])
@pytest.mark.parametrize("left", [7, 4, 1])
@pytest.mark.parametrize("how", OUT_OF_A_RUN)
def test_a_restart_on_the_way_back_to_the_camp(monkeypatch, order, fade, left, how):
    """The run is over for one of three, and they press it in the fade of our warp there. They get there, and into the run at the next door."""
    fades_out(monkeypatch, 8)
    room = Bench(monkeypatch, players=3, server=False, hosted=True)
    room.play = stands
    room.start()
    room.run(2)
    one = room.players[2]
    one.rt.execute(order + "; Network.endMyRun(); InputSync.endSession()")
    room.until(lambda: one["state.loading"] == fade and one["state.fade_timer"] == left, 5)
    epoch = room.room.input_epoch
    one.rt.execute(OUT_OF_A_RUN[how])
    room.until(lambda: one["state.screen"] == CAMP and one["state.loading"] == 0, 3)
    room.run(1)
    assert (one["state.screen"], one["state.loading"], one["state.pause"]) == (CAMP, 0, 0)
    room.play = walk
    room.until(lambda: one["Network.isInRun()"] and one["state.screen"] == LEVEL and one["state.loading"] == 0 and room.same(), 60)
    assert room.room.input_epoch == epoch
    room.check()


@pytest.mark.parametrize("left", [8, 4, 1])
def test_a_floor_that_is_loaded_again_fades_in(monkeypatch, left):
    """Its load is a warp of our own. That a press comes in the fade after it makes no difference."""
    room = Bench(monkeypatch, server=False)
    room.play = lambda n, g: walk(n, g) if g.at[0] < 12 else 0
    room.start()
    room.floor(1)
    room.players[1].rt.execute(OTHER_FLOOR)
    one = room.players[0]
    room.until(lambda: one["#warps"] == 3 and one["state.loading"] == 3 and one["state.fade_timer"] == left, 40)
    one.rt.execute(HOW["in an update"])
    room.run(4)
    assert {(g.at[0], g["state.screen"], g["state.loading"], g["state.pause"]) for g in room.alive} == {(12, LEVEL, 0, 0)}
    assert room.same()
    the_run_goes_on(room, 12)


@rooms
@pytest.mark.parametrize("left", [8, 1])
def test_everybody_restarts_as_the_screen_fades_in(monkeypatch, server, left):
    room, _ = on_the_way_in(monkeypatch, server, 3, 0, left)
    epoch = room.room.input_epoch
    everybody_presses(room)
    a_new_run(room, epoch)
    room.run(2)
    nobody_stands(room, 1)
    the_run_goes_on(room, 1)
