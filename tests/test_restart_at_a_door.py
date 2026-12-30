"""Instant Restart pressed on the way from one floor to the next."""

from __future__ import annotations

import pytest

from player_rooms import OTHER_FLOOR, Bench, stands
from whole_game import walk

# Overlunky's and the game's own: the flag, and 1-1 as the place to go
PRESS = """state.quest_flags = state.quest_flags | 1
    state.world_next, state.level_next, state.theme_next = 1, 1, 1
    state.screen_next, state.loading, state.fade_timer = SCREEN.LEVEL, FADE.OUT, 8"""


def to_the_door(monkeypatch, server=False, players=2, hosted=False):
    """Everybody on the transition behind 1-1, with nobody about to leave it."""
    room = Bench(monkeypatch, players=players, server=server, hosted=hosted)
    room.play = lambda n, g: 0 if g["state.screen"] == 13 else walk(n, g)
    room.start()
    room.until(lambda: all(g["state.screen"] == 13 and g["state.loading"] == 0 and g.at[1] > 20
                           for g in room.alive), 60)
    room.play = stands
    return room


@pytest.mark.parametrize("server", [False, True], ids=["players' room", "with the server's game"])
@pytest.mark.parametrize("who", [0, 1])
def test_the_door_still_leads_where_it_did(monkeypatch, server, who):
    """One presses it, the others do not go along with it: that game had the floor it came from
    as its destination from then on, and built 1-1 while the others built 1-2."""
    room = to_the_door(monkeypatch, server)
    room.players[who].rt.execute(PRESS)
    room.run(1.5)
    assert room.players[who]["state.screen"] == 13
    assert [(g["state.world_next"], g["state.level_next"], g["state.theme_next"]) for g in room.alive] \
        == [(1, 2, 1)] * len(room.alive)
    room.play = walk
    room.floor(3)
    assert [(g["state.world"], g["state.level"]) for g in room.alive] == [(1, 2)] * len(room.alive)
    assert room.same()
    room.check()


def test_it_restarts_once_both_have_pressed_it(monkeypatch):
    room = to_the_door(monkeypatch)
    epoch = room.room.input_epoch
    for p in room.players:
        p.rt.execute(PRESS)
        room.run(0.4)
    room.until(lambda: room.room.input_epoch != epoch, 10)
    room.floor(1)
    assert [(g["state.world"], g["state.level"]) for g in room.alive] == [(1, 1)] * 2
    assert room.same()
    room.check()


def test_pressed_on_a_floor_it_changes_nothing(monkeypatch):
    """There the place to go is no matter: the engine sets it when somebody takes the door."""
    room = Bench(monkeypatch, server=False)
    room.play = stands
    room.start()
    room.floor(1)
    room.run(4)  # (for three seconds after a start the pack takes the flag for its own warp's)
    room.players[1].rt.execute(PRESS)
    room.run(1)
    room.play = walk
    room.floor(3)
    assert [(g["state.world"], g["state.level"]) for g in room.alive] == [(1, 2)] * 2
    assert room.same()
    room.check()


@pytest.mark.parametrize("floor", ["first", "again"])
@pytest.mark.parametrize("who", [0, 1])
@pytest.mark.parametrize("frame", [1, 12])
def test_pressed_right_after_the_pack_loaded_a_floor(monkeypatch, floor, who, frame):
    """On a run's first floor, or one that was loaded again: for three seconds the press was taken
    for the pack's own warp, and that game went to 1-1 alone. The others had to follow."""
    room = Bench(monkeypatch, server=False)
    screen = {"first": 1, "again": 12}[floor]
    room.play = lambda n, g: stands(n, g) if g.at[0] == screen else walk(n, g)
    room.start()
    if floor == "again":
        room.floor(1)
        room.players[1].rt.execute(OTHER_FLOOR)
    room.until(lambda: all(g.at[0] == screen and g.at[1] >= frame and g["state.screen"] == 12
                           for g in room.alive), 60)
    epoch, world = room.room.input_epoch, room.players[0]["state.level"]
    room.players[who].rt.execute(PRESS)
    room.run(6)
    assert [g.at[0] for g in room.alive] == [screen] * 2
    assert [(g["state.screen"], g["state.level"]) for g in room.alive] == [(12, world)] * 2
    assert room.room.input_epoch == epoch
    assert room.same()
    # it counts as a vote, and the other's makes it two
    room.players[1 - who].rt.execute(PRESS)
    room.until(lambda: room.room.input_epoch != epoch, 10)
    room.floor(1)
    assert room.same()
    room.check()


@pytest.mark.parametrize("who", [0, 1])
def test_pressed_while_a_floor_is_about_to_be_loaded_again(monkeypatch, who):
    """The pack's warp goes where it was to go, on the game of the one who pressed it too."""
    room = Bench(monkeypatch, server=False)
    room.play = walk
    room.start()
    room.floor(1)
    room.players[1].rt.execute(OTHER_FLOOR)
    presser = room.players[who]
    room.until(lambda: presser["#warps"] == 3 and presser["state.loading"] == 1, 30)
    presser.rt.execute(PRESS)
    room.floor(12, 20)
    assert [(g["state.world"], g["state.level"]) for g in room.alive] == [(1, 2)] * 2
    assert room.same()
    room.run(5)
    assert room.same()
    room.check()


@pytest.mark.parametrize("server", [False, True], ids=["players' room", "with the server's game"])
@pytest.mark.parametrize("who", [0, 1])
@pytest.mark.parametrize("what", ["a press", "a second update"])
@pytest.mark.parametrize("fade", [4, 1])
def test_the_new_run_is_heard_of_as_the_next_floor_comes_in(monkeypatch, server, who, what, fade):
    """Our warp into it waits until that floor has faded in. Whoever presses once more takes that fade away, and a machine that draws
    slower than it plays has two updates in a row: the gate took the floor for the new run's first one then, and played a frame on it. That
    game was a screen ahead of the others from then on, and everybody stood (dev133)."""
    room = to_the_door(monkeypatch, server)
    epoch, presser = room.room.input_epoch, room.players[who]
    room.play = walk
    room.until(lambda: presser["state.loading"] == 1 and presser["state.fade_timer"] <= 2, 10)
    room.play = stands
    room.players[0].rt.execute("Network.requestRestart('again', 'level')")
    room.until(lambda: presser["state.loading"] == 3 and presser["state.fade_timer"] == fade, 5)
    assert presser["Network.inputEpoch"] != epoch and presser["state.level"] == 2
    if what == "a press":
        presser.rt.execute(PRESS)
    else:
        for _ in range(fade + 1):  # (until the fade is over and one more)
            presser.rt.execute("update_state()")
    room.run(4)
    assert [(g.at[0], g["state.screen"], g["state.level"]) for g in room.alive] == [(1, 12, 1)] * len(room.alive)
    assert min(g.at[1] for g in room.alive) > 100 and {g["Network.inputEpoch"] for g in room.alive} == {room.room.input_epoch}
    assert room.same()
    room.check()


@pytest.mark.parametrize("players, who", [(2, 0), (2, 1), (3, 2)])
@pytest.mark.parametrize("screen, fade", [(1, 7), (1, 2), (2, 7), (2, 2)])
def test_pressed_while_the_party_is_leaving(monkeypatch, players, who, screen, fade):
    """The way through the door goes on: the engine does not begin it a second time. That game
    used to stay behind, where the others were no more, and went on with another floor."""
    room = Bench(monkeypatch, players=players, server=False)
    left = []

    def play(n, g):  # (no gold: here, what lies in one's pocket makes a floor)
        if g.at[0] == screen and g["state.loading"] == 1:
            left.append(g)
        return 0 if left and g.at[0] == screen else walk(n, g) & ~2

    room.play = play
    room.start()
    room.floor(1)
    presser = room.players[who]
    room.until(lambda: presser.at[0] == screen and presser["state.loading"] == 1
               and presser["state.fade_timer"] == fade, 40)
    presser.rt.execute(PRESS)
    room.floor(3, 10)
    assert room.same()
    room.floor(5)
    assert room.same()
    assert not room.said("came out differently")
    room.check()


# a mod's own way from 1-1 to 1-3, on the same frame of every game
A_MODS_WAY = """set_callback(function()
    if state.screen == SCREEN.LEVEL and state.level == 1 and state.loading == FADE.NONE and state.time_level == 300 then
        state.world_next, state.level_next, state.theme_next = 1, 3, 1
        state.screen_next, state.loading, state.fade_timer = SCREEN.LEVEL, FADE.OUT, 8
    end
end, ON.POST_UPDATE)"""


@pytest.mark.parametrize("server", [False, True], ids=["players' room", "with the server's game"])
@pytest.mark.parametrize("who", [0, 1])
@pytest.mark.parametrize("fade", [7, 2])
def test_pressed_while_a_mod_takes_them_elsewhere(monkeypatch, server, who, fade):
    """Somebody has the pause menu open while a mod takes the party to another floor. Until dev133 that fade was cancelled on their game. It stayed where it
    was and counted a screen more. A floor was loaded again for everybody then, or with the server's game in the room that player was alone from there on."""
    room = Bench(monkeypatch, server=server)
    room.play = stands
    for g in room.alive:
        g.rt.execute(A_MODS_WAY)
    room.start()
    presser = room.players[who]
    room.until(lambda: presser["state.loading"] == 1 and presser["state.fade_timer"] == fade and presser.at[0] == 1, 30)
    presser.rt.execute(PRESS)
    room.floor(2, 10)
    assert [(g["state.world"], g["state.level"]) for g in room.alive] == [(1, 3)] * len(room.alive)
    assert room.same()
    room.run(4)
    assert min(g.at[1] for g in room.alive) > 200 and len({g.at[0] for g in room.alive}) == 1
    assert room.same()
    room.check()


@pytest.mark.parametrize("server", [False, True], ids=["players' room", "with the server's game"])
@pytest.mark.parametrize("who", [0, 1])
@pytest.mark.parametrize("before", [1, 3, 20, 33])
def test_pressed_right_before_a_mod_takes_them_elsewhere(monkeypatch, server, who, before):
    """...and up to half a second before that way begins. Until dev135 every fade that began in that time was taken for the restart's own, on that game
    alone. The others stood for four seconds, and then the floor was loaded again for everybody, twice. (33 frames before it, it never was.)"""
    room = Bench(monkeypatch, server=server)
    room.play = stands
    for g in room.alive:
        g.rt.execute(A_MODS_WAY)
    room.start()
    presser = room.players[who]
    room.until(lambda: presser["state.screen"] == 12 and presser["state.time_level"] == 300 - before and presser.at[0] == 1, 30)
    presser.rt.execute(PRESS)
    room.floor(2, 10)
    assert [(g["state.world"], g["state.level"]) for g in room.alive] == [(1, 3)] * len(room.alive)
    assert room.same()
    room.run(4)
    assert min(g.at[1] for g in room.alive) > 200 and len({g.at[0] for g in room.alive}) == 1
    assert room.same()
    assert not room.said("loaded again")
    room.check()


@pytest.mark.parametrize("screen, to, own", [
    (12, (12, 1, 1, 1), False), (12, (12, 1, 1, 6), False),  # (a mod can have another theme there)
    (12, (12, 3, 1, 3), False),  # where this run began, by a shortcut
    (12, (12, 1, 3, 1), True), (12, (12, 5, 1, 1), True), (12, (13, 1, 2, 1), True), (12, (16, 1, 2, 1), True), (12, (11, 1, 1, 17), True),
    (12, (14, 1, 1, 1), False),  # (whether that is the party's end is asked for elsewhere)
    (13, (12, 1, 2, 1), True), (13, (12, 1, 1, 1), False), (13, (12, 3, 1, 3), False), (13, (12, 2, 2, 2), True)])
def test_which_way_is_no_restart_s(monkeypatch, screen, to, own):
    """A restart leads to 1-1 or to where this run began, and nowhere else. A win, a mod's way, or somebody who ends their adventure is no restart."""
    room = Bench(monkeypatch, server=False)
    game = room.players[0]
    game.rt.execute("state.world_start, state.level_start, state.theme_start = 3, 1, 3")
    game.rt.execute("EventSync.goes = { w = 1, l = 2, t = 1 }")  # the door of the transition leads there
    game.rt.execute("function goesTo(screen, to, w, l, t) return EventSync.isThePartysWay({ screen = screen, screen_next = to, world_next = w, level_next = l, "
                    "theme_next = t, world_start = 3, level_start = 1, theme_start = 3 }) end")
    assert game.rt.globals().goesTo(screen, *to) is own


@pytest.mark.parametrize("who", [0, 1])
@pytest.mark.parametrize("before", [3, 20])
def test_pressed_right_before_the_party_wins(monkeypatch, who, before):
    """The same with the way to the end of the game: that player stayed behind on a floor that nobody was on any more."""
    room = Bench(monkeypatch, server=False)
    room.play = stands
    for g in room.alive:
        g.rt.execute(A_MODS_WAY.replace("SCREEN.LEVEL, FADE.OUT", "SCREEN.WIN, FADE.OUT"))
    room.start()
    presser = room.players[who]
    room.until(lambda: presser["state.screen"] == 12 and presser["state.time_level"] == 300 - before and presser.at[0] == 1, 30)
    presser.rt.execute(PRESS)
    room.until(lambda: all(g["state.screen"] == 16 for g in room.alive), 3)
    room.check()


@pytest.mark.parametrize("server", [False, True], ids=["players' room", "with the server's game"])
@pytest.mark.parametrize("who", [0, 1])
@pytest.mark.parametrize("screen", [2, 3], ids=["transition", "floor"])
def test_pressed_as_the_next_screen_is_there(monkeypatch, server, who, screen):
    """...on its first frame. The way that this game was on until then is behind it: that is no reason to let the press's own fade go on, which
    would load this screen once more for them alone."""
    room = Bench(monkeypatch, server=server)
    room.play = lambda n, g: walk(n, g) if g.at[0] < screen else 0
    room.start()
    room.floor(1)
    presser, kind = room.players[who], 13 if screen == 2 else 12
    room.until(lambda: presser["state.screen"] == kind and (screen == 2 or presser["state.level"] == 2), 60)
    assert presser["EventSync.goes.on"] != kind and presser["EventSync.goes.loading"] != 0, "its first frame is still to come"
    loads = presser["loads"]
    presser.rt.execute(PRESS)
    room.run(3)
    assert presser["loads"] == loads and [g.at[0] for g in room.alive] == [screen] * len(room.alive)
    assert [(g["state.screen"], g["state.loading"]) for g in room.alive] == [(kind, 0)] * len(room.alive)
    room.play = walk
    room.floor(5, 60)
    assert [(g["state.world"], g["state.level"]) for g in room.alive] == [(1, 3)] * len(room.alive)
    assert room.same()
    room.check()


@pytest.mark.parametrize("players, who", [(2, 0), (2, 1), (3, 2)])
@pytest.mark.parametrize("where", ["CAMP", "MENU"])
@pytest.mark.parametrize("fade", [7, 2])
def test_pressed_on_the_way_out_of_the_run(monkeypatch, players, who, where, fade):
    """Who ends their adventure and restarts before that screen is there is out all the same, and the others play on. (Who quits to the menu has left
    the room as that fade begins. What they press then is their own.)"""
    room = Bench(monkeypatch, players=players, server=False)
    room.play = stands
    room.start()
    room.floor(1)
    room.run(4)
    presser = room.players[who]
    others = [g for g in room.players if g is not presser]
    presser.rt.execute("play_adventure(); state.screen_next = SCREEN.%s" % where)
    room.until(lambda: presser["state.fade_timer"] == fade, 2)
    presser.rt.execute(PRESS)
    since = others[0].at[1]
    room.run(4)
    assert not presser["Network.isInRun()"] and (presser["state.screen"] == 11 if where == "CAMP" else presser["Network.phase"] == "idle")
    assert all(g["Network.isInRun()"] and g.at[0] == 1 and g.at[1] > since + 200 for g in others)
    assert room.same(games=others)
    room.check()


@pytest.mark.parametrize("who", [0, 1])
@pytest.mark.parametrize("screen, to", [(1, (1, 2, 1)), (2, (1, 2, 1)), (2, (1, 1, 1))], ids=["floor", "transition", "transition back to 1-1"])
def test_pressed_just_before_the_party_leaves(monkeypatch, who, screen, to):
    """For half a second after a press nothing leads anywhere, but for the way through the door: whoever opens it does so once. With a mod that goes
    round in circles that one leads to where a run begins, as a restart does."""
    room = Bench(monkeypatch, server=False)
    for g in room.alive:
        g.rt.execute("set_callback(function() state.world_next, state.level_next, state.theme_next = %d, %d, %d end, ON.TRANSITION)" % to)
    room.play = lambda n, g: walk(n, g) & ~2 if g.at[0] < screen else 0
    room.start()
    room.until(lambda: all(g.at[0] == screen and g.at[1] > 90 and g["state.loading"] == 0 for g in room.alive), 60)
    if screen == 1:
        for g in room.alive:
            g.rt.execute("for i = 1, 4 do if players[i] then players[i].x = EXIT + 1 end end")
        room.run(0.5)
    room.players[who].rt.execute(PRESS)
    began = room.players[0].at[1]
    room.play = lambda n, g: walk(n, g) & ~2 if g.at[0] > screen else 33 if g.at[1] in range(began + 6, began + 9) else 0
    room.floor(3, 10)
    assert {(g["state.world"], g["state.level"]) for g in room.alive} == {to[:2]}
    assert room.same()
    room.check()


@pytest.mark.parametrize("server", [False, True], ids=["players' room", "with the server's game"])
@pytest.mark.parametrize("who", [0, 1])
@pytest.mark.parametrize("frames", [0, 5])
def test_pressed_while_the_others_are_waited_for(monkeypatch, frames, who, server):
    """That game holds the door until everybody is done with the transition, on a line that takes
    its time. It goes with them as soon as it opens."""
    room = Bench(monkeypatch, players=2, server=server)
    room.play = walk
    room.rules.append(lambda w, way, m: [150])
    room.start()
    g = room.players[who]
    room.until(lambda: g["EventSync.transitionHolding()"], 90)
    for _ in range(frames):
        room.step()
    g.rt.execute(PRESS)
    since = room.ms
    room.floor(3, 30)
    assert room.ms - since < 2500
    assert {(p["state.world"], p["state.level"]) for p in room.alive} == {(1, 2)} and room.same()
    room.check()
