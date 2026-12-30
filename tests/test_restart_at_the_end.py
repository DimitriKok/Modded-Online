"""Instant Restart pressed when everybody has just died: before the death screen, and as it comes.

Random rooms (dev131). The press took back the fade to the death screen on that game, and it stood
on a floor of its own with everybody dead. The others' games were through to the death screen, heard
that the run went on with somebody, and left the room.

Run:  python -m pytest tests/test_restart_at_the_end.py -q
"""

from __future__ import annotations

import pytest

from player_rooms import Bench, stands
from test_joins import walks
from test_restart_at_a_door import PRESS

DOWN = 2048  # in the made-up engine: the spelunker dies


def about_to_die(monkeypatch, players=2, wipe=60, server=False, hosted=False):
    """A floor under way. From here on `room.over = True` makes everybody die, and the death screen
    comes `wipe` frames after the last of them."""
    room = Bench(monkeypatch, players=players, server=server, hosted=hosted)
    room.over = False
    room.play = lambda n, g: DOWN if room.over and g["state.screen"] == 12 else stands(n, g)
    room.start()
    room.floor(1)
    for g in room.alive:
        g.rt.execute(f"wipeFrames = {wipe}")
    room.run(4)
    return room


def dead(g):
    return g["state.screen"] == 12 and g["(players[1].health == 0 and players[2].health == 0)"]


def everybody_is_together(room):
    """On the death screen, in the room, and the run is over for all of them."""
    room.until(lambda: all(g["state.screen"] == 14 and g["state.loading"] == 0 for g in room.alive), 10)
    room.run(6)  # (three seconds is how long a game waits for an answer of an older relay)
    assert [g["Network.phase"] for g in room.alive] == ["lobby"] * len(room.alive)
    assert len(room.room.players()) == len(room.alive) and not room.room.started
    assert [g["state.screen"] for g in room.alive] == [14] * len(room.alive)


def and_the_next_run_begins(room, who):
    """From there on any one of them restarts it for all."""
    epoch = room.room.input_epoch
    room.over = False
    room.players[who].rt.execute(PRESS)
    room.until(lambda: room.room.started and room.room.input_epoch != epoch, 10)
    room.floor(1)
    assert [(g["state.world"], g["state.level"]) for g in room.alive] == [(1, 1)] * len(room.alive)
    assert room.same()
    room.check()


@pytest.mark.parametrize("players, who", [(2, 0), (2, 1), (3, 1)])
@pytest.mark.parametrize("fade", [8, 5, 1])
def test_pressed_while_the_death_screen_comes(monkeypatch, players, who, fade):
    room = about_to_die(monkeypatch, players)
    presser = room.players[who]
    room.over = True
    room.until(lambda: presser["state.loading"] == 1 and presser["state.screen_next"] == 14
               and presser["state.fade_timer"] == fade, 10)
    presser.rt.execute(PRESS)
    everybody_is_together(room)
    and_the_next_run_begins(room, who)


@pytest.mark.parametrize("who", [0, 1])
@pytest.mark.parametrize("before", [1, 10, 25, 50])
def test_pressed_just_before_it(monkeypatch, who, before):
    room = about_to_die(monkeypatch)
    presser = room.players[who]
    room.over = True
    room.until(lambda: presser["lying"] == 60 - before, 10)
    presser.rt.execute(PRESS)
    everybody_is_together(room)
    and_the_next_run_begins(room, 1 - who)


@pytest.mark.parametrize("players, server, wipe, at", [
    (2, False, 60, (50, 40)), (2, False, 60, (50, 5)), (2, False, 60, (5, 0)), (2, False, 60, (0, 5)), (2, False, 60, (3, -3)),
    (2, False, 60, (-2, -4)), (1, False, 60, (4,)), (2, False, 0, (-3, 2)), (2, True, 0, (7,)), (2, True, 120, (-8, 20)),
    (3, False, 5, (-14, 9, 13)), (3, False, 30, (1, -13, 10)), (3, True, 5, (0, 11)), (4, False, 5, (-1, -12)), (4, True, 120, (19, -1, 38))])
def test_any_number_of_them_at_any_moment(monkeypatch, players, server, wipe, at):
    """`at`: how many frames before the death screen begins to come each of the first players presses it. Below
    0 it is coming, and below -8 it is there. A vote may pass, or somebody presses it on the death screen: then
    the next run begins for all. Or not, and then they are all in the room. Never is it some of them."""
    room = about_to_die(monkeypatch, players, wipe, server=server)
    epoch = room.room.input_epoch
    room.over = True
    left = dict(zip(room.players, at))

    def frame():
        for g, before in list(left.items()):
            lying, coming = g["lying or 0"], g["state.loading"] == 1 and g["state.screen_next"] == 14
            now = g["state.fade_timer"] - 8 if coming else wipe - lying if lying > 0 else 1000
            if g["state.screen"] == 14 and g["state.loading"] == 0 or g["state.screen"] == 12 and now <= before:
                g.rt.execute(PRESS)
                del left[g]
        return not left and (room.room.input_epoch != epoch or all(g["state.screen"] == 14 for g in room.players))

    room.until(frame, 20)
    room.over = False
    room.run(9)
    assert len(room.room.players()) == players
    if not room.room.started:
        assert [g["state.screen"] for g in room.players] == [14] * players
        and_the_next_run_begins(room, players - 1)
    assert len([c for c in room.room.in_run() if not c.sim]) == players and room.room.input_epoch != epoch
    for g in room.alive:
        if g not in room.players and g["Network.phase"] != "ingame":
            g.dead = True  # a server's game that was still on its way there sits that run out for a floor
    room.floor(1)
    assert room.same()
    room.check()


@pytest.mark.parametrize("players, first, second", [(2, 0, 0), (2, 0, 1), (2, 1, 1), (3, 1, 2)])
def test_pressed_again_as_the_next_run_begins(monkeypatch, players, first, second):
    """Somebody has pressed it on the death screen, and somebody else, or the same player once more, does so as the run is there. That is the run
    they want. Their game asked for another one from there, and stayed on the death screen until that came, some seconds later: the others had to begin
    anew."""
    wrong = []
    for after in range(13):
        room = about_to_die(monkeypatch, players)
        room.over = True
        everybody_is_together(room)
        room.over = False
        epoch, presser = room.room.input_epoch, room.players[second]
        room.players[first].rt.execute(PRESS)
        room.until(lambda: presser["Network.isInRun()"], 10)
        for _ in range(after):
            room.step()
        began = room.room.input_epoch
        presser.rt.execute(PRESS)
        room.run(7)
        if room.room.input_epoch != began or any(g["state.screen"] != 12 for g in room.alive) or not room.same():
            wrong.append((after, room.room.input_epoch - began, [g["state.screen"] for g in room.alive]))
        assert began != epoch
    assert not wrong


@pytest.mark.parametrize("players, who", [(2, 0), (2, 1), (3, 1)])
def test_a_game_crashes_in_the_load_of_the_death_screen(monkeypatch, players, who):
    """That is where most of them do, in a load. The others ask for the next run as soon as they are there, once. Until dev132 the relay waited for that game for
    a minute, and they had to press it again and again: each time their game gave up after ten seconds and said nothing."""
    room = about_to_die(monkeypatch, players)
    game, gone = room.players[who], []

    def rule(way, port, m):
        if way == "up" and port == game.port:
            if gone:
                return []
            if m["t"] == "loading" and m.get("b") == 1 and game["state.screen_next"] == 14:
                gone.append(room.ms)

    room.rules.append(rule)
    room.over = True
    room.until(lambda: bool(gone), 10)
    game.dead = True
    others = [g for g in room.players if g is not game]
    room.until(lambda: all(g["state.screen"] == 14 and g["state.loading"] == 0 for g in others), 10)
    room.over = False
    room.run(1)
    epoch = room.room.input_epoch
    others[0].rt.execute(PRESS)
    room.until(lambda: room.room.input_epoch != epoch, 40)
    assert room.ms - gone[0] < 24_000 and len(room.room.in_run()) == players - 1
    assert "Waiting for the others' games to get here..." in others[0].said and "The server does not answer" not in others[0].said
    room.floor(1)
    assert room.same()


@pytest.mark.parametrize("frm", ["the death screen", "the camp"])
def test_the_servers_game_says_where_it_is_as_they_press_it(monkeypatch, frm):
    """It does so every second. What it says between the start and hearing of it is about where it was before, and the relay took it for the end
    of the new run on that game. Everybody stood at each door for 20 seconds then: nobody heard any more what the run's world host decided there."""
    room = about_to_die(monkeypatch, 2, server=True)
    sim, screen = next(g for g in room.alive if g not in room.players), 14
    room.over = True
    room.until(lambda: not room.room.started and all(g["state.screen"] == 14 and g["state.loading"] == 0 for g in room.alive), 20)
    room.over = False
    if frm == "the camp":
        screen = 11
        for g in room.players:
            g.rt.execute("play_adventure()")
        room.until(lambda: all(g["state.screen"] == 11 and g["state.loading"] == 0 for g in room.alive), 20)
    room.run(2)
    epoch, words = room.room.input_epoch, []
    room.rules.append(lambda way, port, m: words.append((room.ms, m["w"])) if way == "up" and port == sim.port and m["t"] == "at" else None)
    room.until(lambda: 940 < sim["get_ms() - EventSync.serverWhere.sentMs"] < 985, 5)
    assert sim["state.screen"] == screen
    room.players[0].rt.execute(PRESS)
    room.until(lambda: room.room.input_epoch != epoch, 5)
    began = room.ms
    room.play = walks
    room.run(1)
    assert [w for ms, w in words if began - room.LATENCY < ms < began + room.LATENCY and w != "level"], "it did not say so in that moment"
    assert room.room.sim_in_run and room.room.run_host_slot == 5
    room.until(lambda: all(g["state.screen"] == 13 and g["state.loading"] == 1 for g in room.players), 30)
    began = room.ms
    room.floor(3)
    assert room.ms - began < 2000 and room.same()
    room.check()


def test_a_floor_that_they_were_on_their_way_to(monkeypatch):
    """Once the run is over for this game that is no reason any more to do nothing when somebody presses it."""
    room = about_to_die(monkeypatch, 2)
    g = room.players[0]
    g.rt.execute("EventSync.ownWarp = { screen = SCREEN.LEVEL, w = 1, l = 1, t = THEME.DWELLING }")
    assert g["Network.isInRun() and EventSync.onOurWay()"]
    g.rt.execute("Network.phase = Network.PHASE.LOBBY")
    assert not g["EventSync.onOurWay()"]


@pytest.mark.parametrize("who", [0, 1])
def test_pressed_in_the_camp_as_a_run_begins(monkeypatch, who):
    wrong = []
    for after in range(13):
        room = Bench(monkeypatch, server=False)
        room.play = stands
        room.start()
        presser = room.players[who]
        room.until(lambda: presser["Network.isInRun()"], 10)
        for _ in range(after):
            room.step()
        began = room.room.input_epoch
        presser.rt.execute(PRESS)
        room.run(7)
        if room.room.input_epoch != began or [g.at[0] for g in room.alive] != [1, 1] or any(g["state.screen"] != 12 for g in room.alive) \
                or not room.same():
            wrong.append((after, room.room.input_epoch - began, [g.at for g in room.alive]))
    assert not wrong
