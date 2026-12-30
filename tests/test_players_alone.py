"""A room without the simulation server's game (dev129): the relay says which game is right, and
the others go by it. The shipped Lua of every game, on the real relay.

What one game has wrong is put right there and nowhere else, and what was done since stays. With
three players or more the room then stands exactly where it stands when nothing ever went wrong,
frame by frame: that is what most of these compare with.

Run:  python -m pytest tests/test_players_alone.py -q
"""

from __future__ import annotations

import json
import re

import pytest

import whole_game
from player_rooms import DROPS, OTHER_FLOOR, SPOIL, SPOIL_DOOR, Bench, bend_all, full, kind, rich, stands
from whole_game import walk

COUNTED = ("bombs", "ropes", "health", "gold", "place")


def pace(n, game):
    """Up and down the floor, never to its door, and everybody uses what they have."""
    s, f = game.at
    if game["state.screen"] != 12:
        return 0
    way = 512 if (f // 60 + n) % 2 else 256
    return way | (2 if f % 50 == n else 0) | (4 if f % 70 == n * 3 else 0)


def players_room(monkeypatch, players=2, play=pace, **more):
    rich(monkeypatch)
    room = Bench(monkeypatch, server=False, players=players, **more)
    room.play = play
    room.start()
    room.floor(1)
    return room


def on_frame(room, s, f):
    """Every game's world on this very frame, by slot."""
    seen = {}
    room.until(lambda: [seen.setdefault(g["Network.slot"], full(g)) for g in room.alive if g.at == (s, f)] is not None
               and len(seen) == len(room.alive), 40)
    return seen


def put_right(game):
    """What this game was told to put right, by its own log."""
    return [line for line in game.lines if re.search(r"SUPPLIES from|GOLD from|PLACED by|\] TAKEN|not placed", line)]


CONTROL = {}


def nothing_wrong(monkeypatch, players, s, f):
    """How everybody's world looks on that frame if nothing ever goes wrong."""
    if (players, s, f) not in CONTROL:
        with monkeypatch.context() as patched:
            seen = on_frame(players_room(patched, players), s, f)
        assert len(set(seen.values())) == 1
        CONTROL[players, s, f] = seen[1]
    return CONTROL[players, s, f]


# ------------------------------------------------------------------ during a level


@pytest.mark.parametrize("slot", [1, 2, 3])
@pytest.mark.parametrize("what", COUNTED)
def test_two_against_one(monkeypatch, what, slot):
    """Whoever is alone with it is put right, the room host too. Afterwards every game stands
    where it would have stood anyway, with all that was thrown, spent and picked up meanwhile."""
    want = nothing_wrong(monkeypatch, 3, 1, 700)
    room = players_room(monkeypatch, 3)
    room.until(lambda: room.players[slot - 1].at >= (1, 250), 10)
    room.players[slot - 1].rt.execute(SPOIL[what])
    assert full(room.players[slot - 1]) != full(room.players[slot % 3])
    assert on_frame(room, 1, 700) == {1: want, 2: want, 3: want}
    for g in room.players:
        assert bool(put_right(g)) == (g["Network.slot"] == slot), (g.port, put_right(g))
    room.check()


@pytest.mark.parametrize("slot", [1, 2])
@pytest.mark.parametrize("what", COUNTED)
def test_two_players(monkeypatch, what, slot):
    """An even split goes by the room host's game."""
    want = nothing_wrong(monkeypatch, 2, 1, 700)
    room = players_room(monkeypatch)
    room.until(lambda: room.players[slot - 1].at >= (1, 250), 10)
    room.players[slot - 1].rt.execute(SPOIL[what])
    seen = on_frame(room, 1, 700)
    assert seen[1] == seen[2]
    if slot == 2:
        assert seen[2] == want
    assert not put_right(room.players[0]) and put_right(room.players[1])
    room.check()


def test_a_dropout_loses_an_even_split(monkeypatch):
    """The host's game would win. Its line has just failed for half a second, so it does not."""
    room = players_room(monkeypatch)
    room.until(lambda: room.players[0].at >= (1, 200), 10)
    rules = bend_all(room, [], port=22001)
    room.run(0.6)
    rules()
    room.until(lambda: room.players[0].at >= (1, 370), 10)
    room.players[0].rt.execute(SPOIL["bombs"])
    room.until(lambda: room.same(full), 10)
    assert put_right(room.players[0]) and not put_right(room.players[1])
    assert room.said("no dropout or repair")
    room.check()


def purse(game, i):
    """Everything spelunker i has found so far in this run."""
    return game[f"state.items.player_inventory[{i}].money + state.items.player_inventory[{i}].collected_money_total"]


@pytest.mark.parametrize("slot", [1, 2])
def test_two_agree_about_the_gold_at_a_floors_start(monkeypatch, slot):
    """The world host used to tell everybody what each of them starts a floor with, and they took it.
    Where the relay counts, the two who agree have it right, be it against the world host."""
    room = players_room(monkeypatch, 3, play=walk)
    at_door(room)
    room.players[slot - 1].rt.execute("state.items.player_inventory[2].money = 300")
    room.floor(3)
    room.play = stands
    had = purse(room.players[2], 2)
    room.run(6)
    assert [purse(g, 2) for g in room.players] == [had] * 3
    room.check()


@pytest.mark.parametrize("players, on", [(2, [1]), (2, [2]), (4, [1, 3])])
def test_dead_on_some_games_only(monkeypatch, players, on):
    """The relay sees it by the reports, and nobody brings that one back before the door. Until
    then the games that are right about it are not told anything, the room host's or not, and
    what was found there is still there behind the door. (Every two seconds the living one lost
    the gold they had just found, because the room host's game counted none for them.)"""
    room = players_room(monkeypatch, players)
    room.until(lambda: all(g.at >= (1, 150) for g in room.players), 20)
    for slot in on:
        room.players[slot - 1].rt.execute("players[2].health = 0; diesNow(players[2])")
    before = [purse(g, 2) for g in room.players]
    room.until(lambda: all(g.at >= (1, 1300) for g in room.players), 40)
    right = next(g for g in room.players if g["Network.slot"] not in on)
    found = purse(right, 2)
    assert found > before[0] and all(line for line in room.said("p2 life"))
    assert "alive beats dead" in room.said("p2 life")[0]
    for g in room.players:
        assert g["Network.slot"] in on or not put_right(g)
    room.play = walk
    room.floor(3)
    room.play = stands
    room.run(8)  # (this made-up engine builds a floor from what everyone has found, so not all is alike)
    assert all(g["players[2] ~= nil and players[2].health > 0"] for g in room.players)
    assert {purse(g, 2) for g in room.players} == {purse(right, 2)} and purse(right, 2) >= found
    room.check()


@pytest.mark.parametrize("on", [1, 2])
def test_a_bag_that_lies_on_one_game_only(monkeypatch, on):
    """It belongs to somebody who is dead on that game alone, and the other one takes it there.
    They keep what they had: on the game that is right nobody has dropped anything."""
    room = players_room(monkeypatch, play=stands)
    room.until(lambda: all(g.at >= (1, 130) for g in room.players), 20)
    has = lambda g: [g[f"state.items.player_inventory[1].{what}"] for what in ("bombs", "ropes")]
    had = has(room.players[0])
    room.players[on - 1].rt.execute("players[2].health = 0; diesNow(players[2])")
    room.play = lambda n, g: 512 if n == 1 and g.at[0] == 1 and 200 < g.at[1] < 211 else 0
    room.until(lambda: has(room.players[on - 1]) != had, 10)
    room.run(5)
    assert [has(g) for g in room.players] == [had, had]
    room.check()


@pytest.mark.parametrize("extra", [40, 700])
@pytest.mark.parametrize("what", COUNTED)
def test_an_order_that_comes_twice_counts_once(monkeypatch, what, extra):
    """(the second one within a few frames, or while that check is still a recent one)"""
    want = nothing_wrong(monkeypatch, 3, 1, 700)
    room = players_room(monkeypatch, 3)
    room.bend(["sup", "gold", "put"], [0, extra])
    room.until(lambda: room.players[1].at >= (1, 250), 10)
    room.players[1].rt.execute(SPOIL[what])
    assert on_frame(room, 1, 600) and full(room.players[1]) == full(room.players[0])
    assert on_frame(room, 1, 700) == {1: want, 2: want, 3: want}
    room.check()


@pytest.mark.parametrize("players", [2, 4])
def test_everything_at_once_on_a_bad_line(monkeypatch, players):
    """All that is counted, wrong on the last one's game, while reports and orders are lost,
    doubled and late."""
    room = players_room(monkeypatch, players)
    room.bend(["chk", "sup", "gold", "put"], lambda n: ([], [0, 30], [90], [0], [45, 45])[n % 5])
    room.until(lambda: room.players[-1].at >= (1, 250), 10)
    for what in COUNTED:
        room.players[-1].rt.execute(SPOIL[what])
    room.until(lambda: room.same(full), 40)
    assert not any(put_right(g) for g in room.players[:-1])
    # and once it is right it stays so
    count = len(put_right(room.players[-1]))
    room.run(6)
    assert room.same(full) and len(put_right(room.players[-1])) == count
    room.check()


def test_nobody_is_told_anything_while_all_agree(monkeypatch):
    room = players_room(monkeypatch, play=walk)
    room.floor(7)
    assert not [p for p in room.wire if p.way == "down" and p.msg["t"] == "world" and p.msg["slot"] == 0]
    assert not any(put_right(g) for g in room.players)
    doors = [p.msg["p"] for p in room.wire if p.kind == "floor_go" and p.port == 22001]
    assert len(doors) == 3 and all(door.keys() == {"e", "s", "w", "l", "t", "a", "b", "tt", "house"} for door in doors)
    assert all("changes=0" in line for g in room.players for line in g.lines if "floor_go" in line)
    room.check()


def test_an_order_of_the_run_before_is_not_followed(monkeypatch):
    """The answer to a check of the old run comes after everybody has restarted on the same seed,
    on the same screen and at a frame that has the same number."""
    room = players_room(monkeypatch)
    room.until(lambda: room.players[1].at >= (1, 250), 10)
    room.players[1].rt.execute(SPOIL["bombs"])
    room.bend("sup", [7000])
    room.until(lambda: any(p.kind == "sup" for p in room.wire), 10)
    run = room.restart("same")
    room.until(lambda: all(g["Network.inputEpoch"] == run and g.at >= (1, 480) for g in room.players), 20)
    late, = [p for p in room.wire if p.kind == "sup"]
    assert late.msg["d"]["f"] == 360 and room.ms > late.ms + 7000
    assert not put_right(room.players[1])
    assert room.same(full)
    room.check()


# ------------------------------------------------------------------ at a door


def at_door(room, screen=2):
    """Everybody stands on the transition and has not left it yet."""
    room.until(lambda: all(g["state.screen"] == 13 and g.at[0] == screen for g in room.players), 60)


@pytest.mark.parametrize("players, slot", [(2, 1), (2, 2), (3, 1), (3, 3)])
@pytest.mark.parametrize("what", SPOIL_DOOR)
def test_all_go_through_a_door_alike(monkeypatch, what, players, slot):
    room = players_room(monkeypatch, players, play=walk)
    at_door(room)
    here = {g["Network.slot"]: g for g in room.players}
    here[slot].rt.execute(SPOIL_DOOR[what])
    room.floor(3)
    assert room.same(full)
    room.play = stands
    room.run(4)
    assert room.same(full)
    right = 1 if players == 2 else 2  # two players: the room host's. Three: that of the two
    assert here[right]["state.world"] == (3 if what == "where to" and slot == right else 1)
    for n, g in here.items():
        line, = [line for line in g.lines if "floor_go" in line]
        assert ("changes=0" not in line) == (n != right and (n == slot or right == slot)), line
    assert not any("DESYNC" in line for g in room.players for line in g.lines)
    room.check()


def test_alive_beats_dead_at_a_door(monkeypatch):
    """Dead on the room host's game alone, of two: everybody goes on alive."""
    room = players_room(monkeypatch, play=walk)
    at_door(room)
    room.players[0].rt.execute("local v = state.items.player_inventory[2]; v.health, v.time_of_death = 0, 777")
    room.floor(3)
    assert room.same(full)
    assert all(g["players[2] ~= nil and players[2].health"] == 4 for g in room.players)
    room.check()


def inventory(g, i, what):
    return g[f"state.items.player_inventory[{i}].{what}"]


@pytest.mark.parametrize("alone", [1, 2, 3])
def test_dead_for_most_at_a_door(monkeypatch, alone):
    """Two of three have player 3 dead. So they are on the third game too, and nobody is alive
    with nothing left."""
    room = players_room(monkeypatch, 3, play=walk)
    at_door(room)
    for g in room.players:
        if g["Network.slot"] != alone:
            g.rt.execute("local v = state.items.player_inventory[3]; v.health, v.time_of_death = 0, 777")
    room.floor(3)
    assert room.same(full)
    assert all((inventory(g, 3, "health"), inventory(g, 3, "time_of_death")) == (0, 777) for g in room.players)
    room.check()


def test_a_correction_at_a_door_kills_nobody(monkeypatch):
    """Two of three have player 1 with one health left. The third had four when it said so, and has
    two by the time it hears of it: one is left there as well."""
    room = players_room(monkeypatch, 3, play=walk)
    at_door(room)
    for g in room.players[:2]:
        g.rt.execute("state.items.player_inventory[1].health = 1")
    room.until(lambda: any(p.kind == "tready" and p.port == 22003 for p in room.wire), 10)
    room.players[2].rt.execute("state.items.player_inventory[1].health = 2")
    room.floor(3)
    assert [g["players[1].health"] for g in room.players] == [1, 1, 1]
    assert room.same(full)
    room.check()


def test_another_thing_does_not_keep_what_was_said_of_the_last(monkeypatch):
    """Player 2's game has a rock in player 1's hands, and it takes harm on the way out. The right
    thing comes with what is right about it: nothing."""
    room = players_room(monkeypatch, play=walk)
    at_door(room)
    a, b = room.players
    for g, thing in ((a, "ITEM_POWERUP_COMPASS"), (b, "ITEM_ROCK")):
        g.rt.execute(f"local v = state.items.player_inventory[1]; v.held_item, v.held_item_metadata = ENT_TYPE.{thing}, 0")
    room.until(lambda: any(p.kind == "tready" for p in room.wire), 10)
    b.rt.execute("state.items.player_inventory[1].held_item_metadata = 7")
    room.floor(3)
    has = [g["string.format('%d %d', state.items.player_inventory[1].held_item - ENT_TYPE.ITEM_POWERUP_COMPASS, "
             "state.items.player_inventory[1].held_item_metadata)"] for g in room.players]
    assert has == ["0 0"] * 2
    room.check()


def test_what_the_transition_changes_since_stays(monkeypatch):
    """A count is put right by the difference to what that game had said, so whatever happens to
    it between that and the way out is not lost."""
    room = players_room(monkeypatch, play=walk)
    at_door(room)
    a, b = room.players
    b.rt.execute("state.items.player_inventory[1].bombs = state.items.player_inventory[1].bombs + 5")
    room.until(lambda: any(p.kind == "tready" for p in room.wire), 10)
    before = a["state.items.player_inventory[1].bombs"]
    for g in room.players:  # as a kiss on every game would
        g.rt.execute("state.items.player_inventory[1].bombs = state.items.player_inventory[1].bombs + 1")
    room.floor(3)
    assert [g["state.items.player_inventory[1].bombs"] for g in room.players] == [before + 1] * 2
    room.check()


@pytest.mark.parametrize("cursed", [True, False])
def test_and_of_what_somebody_wears_only_what_is_wrong_is_written(monkeypatch, cursed):
    """A compass too many on one game. The curse is the same on both, and on both it changes on the
    transition after they have said what they have: that is nobody's mistake."""
    room = players_room(monkeypatch, play=walk)
    at_door(room)
    a, b = room.players
    curse = f"state.items.player_inventory[1].cursed = {str(cursed).lower()}"
    for g in room.players:
        g.rt.execute(curse)
    b.rt.execute("""local v = state.items.player_inventory[1]
        v.acquired_powerups[5], v.held_item, v.held_item_metadata = ENT_TYPE.ITEM_POWERUP_COMPASS, ENT_TYPE.ITEM_ROCK, 5""")
    room.until(lambda: any(p.kind == "tready" for p in room.wire), 10)
    for g in room.players:
        g.rt.execute(curse.replace("= ", "= not "))
    room.floor(3)
    has = [g["string.format('%d %d %d %s', state.items.player_inventory[1].acquired_powerups[5], state.items.player_inventory[1].held_item, "
             "state.items.player_inventory[1].held_item_metadata, tostring(state.items.player_inventory[1].cursed))"] for g in room.players]
    assert has == [f"0 0 0 {str(not cursed).lower()}"] * 2
    assert room.same(full)
    assert [line for line in b.lines if "floor_go" in line][-1].endswith("changes=1: p1 3 thing(s) carried or worn")
    room.check()


@pytest.mark.parametrize("players", [2, 4])
def test_a_door_on_a_bad_line(monkeypatch, players):
    room = players_room(monkeypatch, players, play=walk)
    room.bend(["tready", "floor_go", "event_ack", "ack"], lambda n: ([], [0, 40], [120], [0])[n % 4])
    room.play = lambda n, game: walk(n, game) if n < players or room.ms % 3000 < 2500 else 0
    for screen in (2, 4, 6):
        room.players[-1].rt.execute("state.items.player_inventory[1].ropes = 44")
        room.floor(screen + 1, 90)
        assert room.same(full)
    assert not any("gave up" in line for g in room.players for line in g.lines)
    room.check()


@pytest.mark.parametrize("how", ["leave", "endrun", "crash"])
def test_who_leaves_at_a_door_is_not_waited_for(monkeypatch, how):
    """Two are done with the transition, the third stands on it and then is gone."""
    room = players_room(monkeypatch, 3, play=walk)
    room.play = lambda n, game: 0 if n == 3 and game["state.screen"] == 13 else walk(n, game)
    # only the first to press leaves: everybody follows on the same frame. So the third one's
    # word is what does not come
    room.bend("tready", [], way="up", port=22003)
    at_door(room)
    room.until(lambda: room.players[0]["EventSync.transitionHolding()"], 10)
    room.players[1].rt.execute("state.items.player_inventory[1].bombs = 77")
    room.run(1)
    assert all(g.at[0] == 2 for g in room.players)
    room.leaves(room.players[2], how)
    began = room.ms
    room.floor(3)
    assert room.ms - began < (9500 if how == "crash" else 1500)
    assert room.said("decided here")
    room.play = stands
    room.run(5)
    assert room.same(full)
    room.check()


def test_a_machine_that_needs_nine_seconds_for_a_floor_stays_in_the_run(monkeypatch):
    """Its game says so before it loads. Its last input took 60 ms longer than that, and the relay
    took it for back."""
    room = players_room(monkeypatch, 2, play=walk)
    slow = room.players[1]
    slow.rt.execute("loadMs = 9000")
    room.bend("state", [60], way="up", port=slow.port)
    room.floor(3, 60)
    room.run(1)
    assert len(room.room.in_run()) == 2 and not room.said("timed out")
    room.check()


@pytest.mark.parametrize("players", [2, 3])
@pytest.mark.parametrize("seconds", [25, 40])
def test_a_machine_that_needs_even_longer(monkeypatch, seconds, players):
    """dev130 waited for it for up to a minute. As the others had come to wait for 22 seconds only, it was
    out of the run at every door. Its game stood on the floor alone then, when that was the run's first."""
    room = Bench(monkeypatch, server=False, players=players)
    slow = room.players[-1]
    slow.rt.execute(f"loadMs = {seconds * 1000}")
    room.play = walk
    room.start()
    for screen in (1, 3, 5):
        room.floor(screen, 90)
    room.play = stands
    room.run(2)
    assert room.same(full) and len(room.room.in_run()) == players and not room.said("timed out")
    room.check()


@pytest.mark.parametrize("what", ["health = 90", "time_of_death = 777; v.health = 0", "held_item = ENT_TYPE.ITEM_ROCK"])
@pytest.mark.parametrize("how", ["leave", "endrun"])
@pytest.mark.parametrize("wrong", [1, 2])
@pytest.mark.parametrize("early", [False, True], ids=["as it opens", "before"])
def test_what_a_door_says_of_somebody_who_leaves_there(monkeypatch, early, wrong, how, what):
    """Random rooms: the third had more hearts on one of the other two games as they left at that
    door. The relay said which it is and neither did it, because they were gone by then. But the
    next floor is still built with them, came out differently and was loaded again."""
    room = players_room(monkeypatch, 3, play=walk)
    room.bend("tready", [], way="up", port=22003)
    at_door(room)
    room.players[wrong - 1].rt.execute(f"local v = state.items.player_inventory[3]; v.{what}")
    if not early:  # else everybody has heard of it before they want to leave
        room.until(lambda: all(g["EventSync.transitionHolding()"] for g in room.players), 10)
    room.leaves(room.players[2], how)
    room.floor(3)
    room.play = stands
    room.run(5)
    assert room.said("the door to 1-2") and not room.said("came out differently")
    assert room.same(full)
    room.check()


@pytest.mark.parametrize("server", [False, True], ids=["players' room", "with the server's game"])
@pytest.mark.parametrize("frozen", [0, 300, 1000])
def test_one_who_is_late_at_a_door_that_the_other_has_left(monkeypatch, frozen, server):
    """Player 1's game stood still for a moment. On player 2's own game they are three tiles further
    and out of the door, so what they do on this floor nobody says any more. The one who is late
    walks to the exit as well, and no floor has to be loaded for it."""
    rich(monkeypatch)
    room = Bench(monkeypatch, server=server)
    room.play = lambda n, game: walk(n, game) if n == 2 or game["state.screen"] == 13 else 0
    room.start()
    a, b = room.players
    room.until(lambda: a.at[1] >= 470, 60)
    b.rt.execute("players[2].x = players[2].x + 3")
    a.frozen_until = room.ms + frozen
    since = room.ms
    room.floor(3, 20)
    assert room.ms - since < 4500
    assert all(g.at[0] == 3 for g in room.players)
    room.check()


@pytest.mark.parametrize("players", [2, 3])
def test_games_that_part_at_a_door_go_on(monkeypatch, players):
    """Player 1 stands two tiles further on their own game, just before the door, so that only that
    game leaves. The others play what is confirmed and nothing else. Since dev127 that made them look
    like games that are catching up, which nobody may take for stuck, and all stood still for good.
    Relay 1.0.33 says for them what is missing. One before it does not, and is played with here.
    (Nobody picks up gold: a warp out of the level leaves it, and this engine's floors come out of it.)"""
    room = players_room(monkeypatch, players, play=lambda n, game: walk(n, game) & ~2)
    decide = room.relay.decide_input
    is_late = lambda who, seq: seq in who.levels and who.levels[seq].open
    monkeypatch.setattr(room.relay, "decide_input", lambda r, other, needs, seq, t:
                        None if is_late(needs, seq) else decide(r, other, needs, seq, t))
    room.SLOWER = {g.port: 140 for g in room.players[1:]}
    first = room.players[0]
    room.until(lambda: first["players[1].x"] > 19, 20)
    assert all(g["InputSync.cover.careful"] for g in room.players[1:])
    first.rt.execute("players[1].x = players[1].x + 2")
    room.until(lambda: first["state.screen"] == 13, 5)
    room.run(1)
    assert all(g["state.screen"] == 12 for g in room.players[1:]), "they did not part"
    since = room.ms
    room.until(lambda: len({g.at[0] for g in room.players}) == 1 and all(g["state.screen"] == 12 and g.at[1] > 0
                                                                         for g in room.players), 20)
    assert room.ms - since < 7000
    assert room.same()
    room.floor(max(g.at[0] for g in room.players) + 2)
    room.check()


def comes_back(room, who):
    """Player `who`'s game crashed and is started again, and comes in at the next door the others go
    through. (More of that in tests/test_joins.py.)"""
    room.players[who - 1].dead = True
    room.run(4)
    back = room.starts_again(who)
    room.until(lambda: back["Network.isInRun()"], 60)
    room.until(lambda: all(g["state.screen"] == 12 and g["state.loading"] == 0 for g in room.alive), 20)
    return back


@pytest.mark.parametrize("who", [1, 2])
def test_somebody_comes_back_in_mid_run(monkeypatch, who):
    """The one who stayed has everything as it was, whichever slot the other one has, and the other
    one has it like them, without a correction: it comes with the run. (Theirs won with slot 1: the
    gold of the whole run was gone.)"""
    room = players_room(monkeypatch, play=walk)
    room.floor(5)
    back, stays = comes_back(room, who), room.players[2 - who]
    before = {purse(stays, i) for i in (1, 2)}
    assert min(before) > 0
    room.play = stands
    room.run(12)
    assert {purse(stays, i) for i in (1, 2)} == before
    assert [purse(back, i) for i in (1, 2)] == [purse(stays, i) for i in (1, 2)]
    assert not put_right(stays) and not put_right(back)
    room.check()


# what a newcomer has of the run before, if nothing of it came across
NOTHING_FOUND = "for i = 1, 4 do state.items.player_inventory[i].collected_money_total = 0 end; state.money_shop_total = 0"


def index(game):
    """Whose spelunker is this player's? Friends who come in later take the slots that are free."""
    return int(game["(function() for i = 1, 4 do if (Network.coopSlots or {})[i] == Network.slot then return i end end return 0 end)()"])


def friends_come(monkeypatch, there, new, loses=False):
    """So many are in the run on 1-3, and so many come into it there, all at one door. Everybody then
    stands still. Returns the room, those who were there, those who came, and what each had found."""
    rich(monkeypatch)
    room = Bench(monkeypatch, server=False, players=there, seed=2)
    room.play = lambda n, game: walk(index(game) or n, game)
    room.start()
    room.floor(1)
    for g in room.players:  # so far they have found that much, and spent some of it
        g.rt.execute("""for i, p in ipairs(players) do p.inventory.money = p.inventory.money + 1000 * i end
            state.money_shop_total = -700""")
    room.until(lambda: all(g.at[0] == 5 for g in room.players), 80)
    stay = list(room.players)
    for n in range(there + 1, there + new + 1):
        room.add_player(n)
    come = room.players[there:]
    room.until(lambda: all(g["state.screen"] == 11 for g in come), 20)
    room.run(1)
    room.until(lambda: all(g["Network.isInRun()"] for g in come), 80)
    room.until(lambda: all(g["state.screen"] == 12 and g["state.loading"] == 0 for g in room.players), 20)
    room.play = stands
    has = [purse(stay[0], i) for i in range(1, there + 1)] + [stay[0]["state.money_shop_total"]]
    room.run(5)  # (what else this engine builds its floors from did not come: it is loaded again)
    if loses:
        for g in come:
            g.rt.execute(NOTHING_FOUND)
    return room, stay, come, has


def found(game, there):
    return [purse(game, i) for i in range(1, there + 1)] + [game["state.money_shop_total"]]


@pytest.mark.parametrize("there, new", [(1, 1), (1, 2), (2, 2), (1, 3)])
def test_who_comes_in_has_what_everybody_has_found(monkeypatch, there, new):
    """It comes across with the rest of the run, so nobody has to be told."""
    room, stay, come, has = friends_come(monkeypatch, there, new)
    assert min(has[:-1]) >= 1000 and has[-1] == -700
    assert {str(found(g, there)) for g in room.players} == {str(has)}
    room.run(5)
    assert {str(found(g, there)) for g in room.players} == {str(has)}
    assert not room.said("gold") and not any(put_right(g) for g in room.players)
    room.check()


@pytest.mark.parametrize("there, new", [(1, 1), (1, 2), (2, 2), (1, 3)])
def test_friends_who_come_in_take_nothing_from_who_was_there(monkeypatch, there, new):
    """If it does not come across they all lack the same, and are no majority for that. (dev128 and
    before took nothing either: there only the world host's word counted.)"""
    room, stay, come, has = friends_come(monkeypatch, there, new, loses=True)
    assert all(found(g, there) != has for g in come)
    room.run(12)
    assert {str(found(g, there)) for g in room.players} == {str(has)}
    assert not any(put_right(g) for g in stay) and all(put_right(g) for g in come)
    assert "of those who were there before" in room.said("gold")[-1] or there > new
    room.check()


@pytest.mark.parametrize("gap", [100, 200, 800])
@pytest.mark.parametrize("who", [1, 2])
def test_nor_when_the_line_of_who_was_there_fails_for_a_moment(monkeypatch, who, gap):
    """A dropout loses an even split. Not one with somebody who has only just come in, the room's first
    player or not: theirs is the game that knows nothing of the floors before."""
    room = players_room(monkeypatch, play=walk)
    room.floor(5)
    back, stays = comes_back(room, who), room.players[2 - who]
    room.play = stands
    room.run(5)
    before = found(stays, 2)
    back.rt.execute(NOTHING_FOUND)
    room.run(1)
    good = bend_all(room, [], port=stays.port)
    room.run(gap / 1000)
    good()
    room.run(12)
    assert found(stays, 2) == before == found(back, 2) and min(before[:2]) > 0
    assert not put_right(stays) and put_right(back)
    room.check()


@pytest.mark.parametrize("server", [False, True])
def test_who_died_floors_ago_has_no_more_gold_when_somebody_comes_in(monkeypatch, server):
    """Player 2 has found 500 and dies on 1-1. On 1-2 it is in what they had before, and until dev129
    whoever came in after that brought it to them a second time, on every game."""
    rich(monkeypatch)
    room = Bench(monkeypatch, server=server, players=3, seed=2)
    room.play = lambda n, game: walk(index(game) or n, game)
    room.start()
    room.floor(1)
    room.run(1)
    f = max(g.at[1] for g in room.alive) + 20
    for g in room.alive:  # on every game, on the same frame
        g.rt.execute(f"""afterTick = function()
            local s, at = InputSync.position()
            if s == 1 and at >= {f} and not died then
                died = true
                players[2].inventory.money, players[2].health = players[2].inventory.money + 500, 0
                diesNow(players[2])
            end
        end""")
    room.floor(3)
    had = purse(room.players[0], 2)
    assert had >= 500 and room.players[0]["state.items.player_inventory[2].health"] == 0
    comes_back(room, 3)
    room.run(6)
    assert [purse(g, 2) for g in room.alive] == [had] * len(room.alive)
    room.check()


def test_the_last_one_waits_for_nobody(monkeypatch):
    """Alone in the run there is nobody to compare with, and nothing to wait for."""
    room = players_room(monkeypatch, play=walk)
    room.leaves(room.players[1])
    room.play = lambda n, game: walk(n, game) if n == 1 else 0
    room.floor(5)
    assert not room.said("decided here")
    waits = [line for line in room.players[0].lines if "transition hold: released" in line]
    assert not waits, waits
    room.check()


def test_a_door_that_leads_to_no_level(monkeypatch):
    """The end of the game, or a hosted mod's way back to the camp: they go as they are."""
    room = players_room(monkeypatch, play=walk)
    at_door(room)
    for g in room.players:
        g.rt.execute("afterTick = function() if state.screen == 13 and state.screen_next == 12 then state.screen_next = 16 end end")
    room.until(lambda: all(g["state.screen"] == 16 for g in room.players), 20)
    assert [p.msg["p"] for p in room.wire if p.kind == "floor_go" and p.port == 22001] == [
        {"e": room.players[0]["Network.inputEpoch"], "s": 2, "skip": 1, "house": [1, 1, 16]}]


def test_one_whose_door_leads_to_no_level_goes_as_it_is(monkeypatch):
    """On that game alone. What the relay says of the level the others go to is not written into a
    game that is on its way somewhere else."""
    room = players_room(monkeypatch, play=walk)
    at_door(room)
    g = room.players[1]
    g.rt.execute("afterTick = function() if state.screen == 13 and state.screen_next == 12 then state.screen_next = 16 end end;"
                 "state.world_next, state.level_next, state.theme_next = 7, 5, 3; set_adventure_seed(3, 4)")
    room.until(lambda: g["state.screen"] == 16, 20)
    assert (g["state.world_next"], g["state.level_next"], g["state.theme_next"]) == (7, 5, 3)
    assert "changes=0" in [line for line in g.lines if "floor_go" in line][-1]


# ------------------------------------------------------------------ a floor that came out differently


@pytest.mark.parametrize("players, slot", [(2, 1), (2, 2), (3, 1), (3, 2), (4, 1), (4, 4)])
def test_another_floor_is_loaded_again(monkeypatch, players, slot):
    """All of them build it once more, from the seed and the state of a game that has it right,
    be that the world host's or not."""
    room = players_room(monkeypatch, players, play=walk)
    room.players[slot - 1].rt.execute(OTHER_FLOOR)
    room.floor(3)
    # (what is on it is not compared: this made-up engine rolls a floor that was sent otherwise
    # than one that somebody has walked to)
    carried = lambda g: [re.sub(r" time \d+", "", line) for line in full(g).split("\n") if re.match(r"p\d |\d+-\d+ ", line)]
    had = {g["Network.slot"]: carried(g) for g in room.players}
    right = 1 if players == 2 or slot != 1 else 2
    room.play = stands
    room.floor(12, 10)
    assert room.same(full)
    # it is that one's floor by its seed, and nobody lost anything
    assert carried(room.players[0]) == had[right] and len(had[right]) == 2 * players + 1
    assert re.search(r"^1-2 theme 1 count 1 .* seed \d+ \d+$", had[right][-1])
    asked = [p.msg["p"]["by"] for p in room.wire if p.kind == "resync_req" and p.port == 22001]
    assert asked == [right]
    room.run(5)
    assert room.same(full)
    # and on they go
    room.play = walk
    room.floor(14)
    assert room.same(full)
    room.check()


@pytest.mark.parametrize("died", [False, True])
def test_the_gold_of_the_last_floor_counts_once(monkeypatch, died):
    """Somebody found 500 on the first floor, and died there or did not. The second one is loaded
    again. (Of one who was dead by then the 500 went along once more, on every game alike.)"""
    room = players_room(monkeypatch, 3, play=stands)
    room.until(lambda: all(g.at[1] >= 60 for g in room.players), 20)
    for g in room.players:  # on the same frame everywhere
        g.rt.execute(f"""afterTick = function()
            if state.screen ~= SCREEN.LEVEL or state.level ~= 1 then return end
            if state.time_level == 150 then players[2].inventory.money = 500 end
            if state.time_level == 260 and {str(died).lower()} then players[2].health = 0; diesNow(players[2]) end
        end""")
    room.run(6)
    room.players[2].rt.execute(OTHER_FLOOR)
    room.play = walk
    room.floor(3)
    had = [purse(room.players[0], i) for i in (1, 2, 3)]
    assert had[1] == 500 if died else had[1] > 500
    room.play = stands
    room.floor(12, 10)
    room.run(5)
    assert room.same(full)
    assert [purse(room.players[0], i) for i in (1, 2, 3)] == had
    room.check()


@pytest.mark.parametrize("how", ["leave", "crash", "does not send it"])
def test_somebody_else_is_asked_for_the_floor(monkeypatch, how):
    """The world host's floor is the odd one. The first of the two who have it right is asked to
    send it, and is gone, or does not: then the other one is."""
    room = players_room(monkeypatch, 3, play=walk)
    room.players[0].rt.execute(OTHER_FLOOR)
    asked = room.players[1]
    if how == "does not send it":
        asked.rt.execute("EventSync.floorAgain = function(p) EventSync.warpFrom = p.by end")
    room.floor(3)
    room.play = stands
    room.until(lambda: [p for p in room.wire if p.kind == "resync_req"], 10)
    if how != "does not send it":
        room.leaves(asked, how)
    room.floor(12, 10)
    assert room.same(full)
    assert [p.msg["p"]["by"] for p in room.wire if p.kind == "resync_req" and p.port == 22001] == [2, 3]
    warps = [p.msg for p in room.wire if p.kind == "floor_warp" and p.way == "down" and p.port == 22001]
    assert [m["slot"] for m in warps] == [3]
    room.play = walk
    room.floor(14)
    assert room.same(full)
    room.check()


@pytest.mark.parametrize("frames", [0, 3, 6])
def test_somebody_ends_their_adventure_as_the_floor_is_loaded_again(monkeypatch, frames):
    """They come to the camp, and the others to the floor."""
    room = players_room(monkeypatch, 3, play=walk)
    room.players[0].rt.execute(OTHER_FLOOR)
    room.floor(3)
    room.play = stands
    out = room.players[2]
    room.until(lambda: any(p.kind == "floor_warp" for p in room.wire) and out["state.loading"] == 1, 10)
    for _ in range(frames):
        room.step()
    assert out["state.loading == FADE.OUT and state.screen_next == SCREEN.LEVEL"]
    out.rt.execute("play_adventure()")
    room.run(8)
    assert out["state.screen == SCREEN.CAMP"] and not out["Network.isInRun()"]
    others = room.players[:2]
    assert {g.at[0] for g in others} == {12} and room.same(full, others)
    room.check()


@pytest.mark.parametrize("slot", [2, 4])
@pytest.mark.parametrize("how", ["crash", "in its load", "on that floor", "before"])
def test_somebody_leaves_as_the_floor_is_loaded_again(monkeypatch, slot, how):
    """The quick machines have loaded it by then and wait for what that player presses. The slow one hears of it in its load. They
    are gone from the same frame on every game. Until dev133 the slow one had them gone from its first frame on: their things lay
    there earlier, and it counted one player less."""
    room = players_room(monkeypatch, 4, play=walk)
    gone, slow = room.players[slot - 1], room.players[2]
    others = [g for g in room.players if g is not gone]
    quick = [g for g in others if g is not slow]
    seen = room.first_frames(others, 12)
    room.players[3 if slot == 2 else 1].rt.execute(OTHER_FLOOR)  # (so it is the first one who is asked for theirs)
    slow.rt.execute("loadMs = 5000")
    room.until(lambda: gone.at[0] == 3 and gone.at[1] >= 5, 20)
    room.play = stands
    if how in ("crash", "before"):  # (it has said how its floor looks. The slow one has not yet)
        room.leaves(gone, "crash" if how == "crash" else "leave")
    elif how == "in its load":
        gone.rt.execute("loadMs = 4000")
    room.until(lambda: all(g.at[0] == 12 and g.at[1] >= 6 for g in quick), 20)
    if how == "crash":
        room.until(lambda: quick[0][f"InputSync.isGone({slot})"], 10)
    elif how != "before":
        assert gone.at[0] == (11 if how == "in its load" else 12)
        room.leaves(gone)
    assert slow["state.loading"] == 3 and slow.at[0] == 11 and slow["busyMs"] > 200
    room.until(lambda: all(g.at[1] > 30 for g in others), 20)
    assert [f for f in seen if len(set(seen[f].values())) > 1] == [] and min(seen) == 1
    assert len([f for f in seen if len(seen[f]) == 3]) >= 25  # (a game that catches up plays some at once)
    room.play = walk
    room.floor(14)
    assert room.same(full, others)
    room.check()


FALLING = """afterTick = function()
    if state.screen ~= SCREEN.LEVEL or state.loading ~= FADE.NONE then return end
    for i = 1, 4 do
        local p = players[i]
        if p ~= nil and not test_flag(p.flags, ENT_FLAG.NO_GRAVITY) and p.y > 99 then p.y = p.y - 0.1 end
    end
end"""


@pytest.mark.parametrize("slot, late", [(2, [3]), (4, [1, 2])])
def test_they_stand_in_one_place_whoever_hears_it_before_the_floor_is_there(monkeypatch, slot, late):
    """Somebody leaves right after the word to load the floor again. Some games hear that before the floor is built, the others a little later. Where
    their spelunker was hidden as the floor was built it fell no more, and what they had lay in another place then."""
    room = players_room(monkeypatch, 4, play=walk)
    gone = room.players[slot - 1]
    others = [g for g in room.players if g is not gone]
    for g in room.players:
        g.rt.execute(FALLING)
    for g in others:
        g.rt.execute("set_callback(function() heard = InputSync.isGone(%d) end, ON.POST_LEVEL_GENERATION)" % slot)
    seen = room.first_frames(others, 12)
    room.players[3 if slot == 2 else 1].rt.execute(OTHER_FLOOR)
    room.until(lambda: any(p.kind == "floor_warp" and p.way == "down" for p in room.wire), 20)
    room.play = stands
    for n in late:
        room.bend("player_left", [200], "down", 22000 + n)
    room.leaves(gone)
    room.until(lambda: all(g.at[0] == 12 and g.at[1] > 30 for g in others), 20)
    assert {n for n, g in enumerate(room.players, 1) if g is not gone and not g["heard"]} == set(late)
    assert [f for f in seen if len(set(seen[f].values())) > 1] == [] and min(seen) == 1
    room.play = walk
    room.floor(14)
    assert room.same(full, others)
    room.check()


@pytest.mark.parametrize("when, late", [("just before", 1), ("just before", 2), ("just before", 4), ("at the door", 1), ("at the door", 2),
                                        ("at the door", 4), ("taken", 1), ("taken", 2)])
def test_what_they_had_lies_on_the_new_floor_on_every_game_or_on_none(monkeypatch, when, late):
    """Somebody leaves, and then everybody loads that floor again. One game has played on a little without them, another had not got there
    yet. So one had dropped their bag on the old floor already, and dropped none on the new one (until dev133). All go by the game
    whose floor it is, as with all the rest: a bag that lies there lies on the new floor, and if somebody has taken it they have what was in it."""
    room = players_room(monkeypatch, 4, play=walk)
    gone, slow = room.players[2], room.players[late - 1]
    others = [g for g in room.players if g is not gone]
    for g in others:
        g.rt.execute(DROPS)
    room.players[1 if late != 2 else 3].rt.execute(OTHER_FLOOR)
    bombs = """(function()
        local n = 0
        for i = 1, 4 do if players[i] ~= nil and (i ~= 3 or drops == nil) then n = n + players[i].inventory.bombs end end
        for _, uid in ipairs(get_entities_by(ENT_TYPE.ITEM_PICKUP_PLAYERBAG, 0, LAYER.BOTH)) do n = n + get_entity(uid).bombs end
        return n
    end)()"""
    if when == "taken":  # the fourth one stands where the bag will lie
        for g in others:
            g.rt.execute("""afterTick = function()
                if InputSync.position() == 3 and state.time_level < 6 then players[4].x, players[4].y = players[3].x, players[3].y end
            end""")
    if when != "just before":  # (a fast line: the word is there before that machine has played the frame on which they drop it)
        room.LATENCY = 10
        slow.rt.execute("loadMs = 1000")
        room.until(lambda: gone.at[0] == 2, 20)
        had = gone[bombs]
        room.leaves(gone)
        room.until(lambda: any(g.at[0] == 3 for g in others), 20)
        room.play = stands
    else:
        room.until(lambda: gone.at[0] == 3 and gone.at[1] >= 5, 20)
        room.play = stands
        room.bend("floor_warp", [100], "down", 22000 + late)
        had = gone[bombs]
        room.leaves(gone)
    room.until(lambda: all(g.at[0] == 12 and g.at[1] > 40 for g in others), 30)
    said = [p.kind for p in room.wire if p.port == 22001 and p.way == "down" and p.kind in ("player_left", "floor_warp")]
    assert said[0] == "player_left" and "floor_warp" in said
    dropped = [[at for at in g["table.concat(drops, ' ')"].split() if at.startswith("12:")] for g in others]
    # (whose floor it is: the first one's, or the second one's if that is slow. Where the slow one's is taken nobody had dropped anything)
    assert dropped[0] == dropped[1] == dropped[2] and len(dropped[0]) == (when != "taken" or late == 1)
    assert room.same(full, others)
    assert room.players[0][bombs] == had, "nothing is lost, and nothing is there twice"
    room.play = walk
    room.floor(14)
    assert room.same(full, others)
    room.check()


@pytest.mark.parametrize("first", [1, 3])
def test_the_one_who_was_asked_sends_it_late(monkeypatch, first):
    """Two send it in the end, one just before the other: nobody is taken there twice."""
    room = players_room(monkeypatch, 3, play=walk)
    room.players[1].rt.execute(OTHER_FLOOR)  # so it is the world host who is asked, and may always warp
    room.players[0].rt.execute("""order, floorAgain = nil, EventSync.floorAgain
        EventSync.floorAgain = function(p) if order == nil then order = p else EventSync.warpFrom = p.by end end""")
    room.floor(3)
    room.play = stands
    room.until(lambda: len([p for p in room.wire if p.kind == ("resync_req" if first == 1 else "floor_warp")
                            and p.port == (22001 if first == 1 else 22003)]) == (2 if first == 1 else 1), 10)
    room.players[0].rt.execute("floorAgain(order); EventSync.warpFrom = 3")  # both orders, in their order
    room.floor(12, 10)
    room.run(3)
    assert [g.at[0] for g in room.players] == [12] * 3
    warps = [p.msg["slot"] for p in room.wire if p.kind == "floor_warp" and p.way == "down" and p.port == 22001]
    assert warps == [first]
    assert room.said("already: not passed on")
    assert room.same(full)
    room.check()


def test_placed_though_the_world_hosts_floor_is_another(monkeypatch):
    """It would not come out alike. The other two stand on the floor that the room goes by, and
    one of them can be put where the other has it."""
    room = players_room(monkeypatch, 3, play=stands)
    room.play = walk
    room.players[0].rt.execute("""set_callback(function()
        if state.screen == 12 then spawn_entity(ENT_TYPE.ITEM_ROCK, 9, 95, 0) end
    end, ON.POST_LEVEL_GENERATION)""")
    room.floor(3)
    room.play = stands
    room.until(lambda: room.said("still came out differently"), 20)
    screen = room.players[0].at[0]
    room.until(lambda: all(g.at[0] == screen and g.at[1] > 30 for g in room.players), 10)
    room.players[2].rt.execute("players[3].x = players[3].x + 3")
    room.run(6)
    assert [line for line in room.players[2].lines if "PLACED by the relay" in line], room.players[2].lines[-12:]
    assert room.same(games=room.players[1:])
    room.check()


def test_a_floor_that_will_not_come_out_alike(monkeypatch):
    """Whatever makes it differ does not go along. Each such floor is loaded again once, and after
    two of them there is no more of it in this run."""
    room = players_room(monkeypatch, play=walk)
    room.players[1].rt.execute("""set_callback(function()
        if state.screen == 12 then spawn_entity(ENT_TYPE.ITEM_ROCK, 9, 95, 0) end
    end, ON.POST_LEVEL_GENERATION)""")
    room.until(lambda: len(room.said("still came out differently")) == 2, 60)
    room.until(lambda: len(room.said("came out differently: ")) >= 5, 60)
    assert len([p for p in room.wire if p.kind == "floor_warp" and p.way == "down" and p.port == 22001]) == 2
    room.check()


# ------------------------------------------------------------------ with the server's game, and without it again


@pytest.mark.parametrize("how, seconds", [("dies", 8), ("steps out", 3), ("leaves", 3)])
def test_the_servers_game_goes_at_a_door(monkeypatch, how, seconds):
    """Everybody is done with the transition and waits for its word. One of them has something else
    on it, and all go on alike."""
    rich(monkeypatch)
    room = Bench(monkeypatch)
    room.play = walk
    room.start()
    room.floor(1)
    room.bend("floor_go", [], way="up", port=room.sim.port)
    at_door(room)
    room.players[1].rt.execute(SPOIL_DOOR["bombs"])
    room.until(lambda: all(g["EventSync.transitionHolding()"] for g in room.players), 10)
    room.run(0.3)
    assert room.players[0].at[0] == 2
    if how == "dies":
        room.kill_server()
    elif how == "leaves":
        room.leaves(room.sim)
    else:
        room.sim.rt.execute('EventSync.serverStepOut("a test")')
    room.until(lambda: all(g.at[0] == 3 and g.at[1] > 0 for g in room.players), seconds)
    assert room.said("screen=2") and room.said("decided here")
    assert room.same(full, room.players)
    assert inventory(room.players[1], 1, "bombs") < 55
    room.check()


def test_the_relay_takes_over_from_the_servers_game(monkeypatch):
    """While that one is the world host its word counts. It dies as everybody stands at a door,
    and the relay lets them through, alike. Later it is back, and decides again."""
    rich(monkeypatch)
    room = Bench(monkeypatch)
    room.play = walk
    room.start()
    room.floor(1)
    room.players[1].rt.execute(SPOIL["bombs"])
    room.until(lambda: put_right(room.players[1]), 10)
    assert "from the server" in put_right(room.players[1])[0]
    at_door(room)
    room.kill_server()
    room.players[1].rt.execute("state.items.player_inventory[1].ropes = 66")
    room.floor(3, 20)
    assert room.said("screen=2") and room.said("decided here")
    assert room.same(full)
    room.play = pace
    room.players[1].rt.execute(SPOIL["ropes"])
    room.until(lambda: len(put_right(room.players[1])) == 2, 10)
    assert "from the relay" in put_right(room.players[1])[1]
    room.start_server_again()
    room.play = walk
    room.until(lambda: room.said("is back in the run"), 120)
    count, screen = len(room.said("decided here")), room.players[0].at[0]
    room.floor(screen + 2, 60)
    assert len(room.said("decided here")) == count
    assert "from the server" not in " ".join(put_right(room.players[0]))
    room.check()


@pytest.mark.parametrize("ms", [0, 300])
def test_a_floor_that_differs_as_the_servers_game_dies(monkeypatch, ms):
    """A floor is compared once, when it was built. Then that game was still the one to put it
    right, and died before it could."""
    rich(monkeypatch)
    room = Bench(monkeypatch)
    room.play = walk
    room.start()
    room.floor(1)
    at_door(room)
    room.players[1].rt.execute(OTHER_FLOOR)
    room.floor(3)
    room.run(ms / 1000)
    room.kill_server()
    room.play = stands
    room.floor(12, 12)
    assert room.said("loaded again") and room.same(full)
    room.play = walk
    room.floor(14)
    assert room.same(full)
    room.check()


# ------------------------------------------------------------------ how much of it counts


@pytest.mark.parametrize("mode, level", [("off", None), ("log", 1), ("decide", 2)])
def test_the_operator_can_step_back(monkeypatch, mode, level):
    """`--referee log` writes down what it would say, `off` does not look. Either way nobody is
    told anything, and a door is as it was before there was a referee."""
    room = players_room(monkeypatch, play=pace, mode=mode)
    room.players[1].rt.execute(SPOIL["bombs"])
    room.run(6)
    room.play = walk
    room.floor(3)
    room.run(0.2)
    start, = [p.msg["p"] for p in room.wire if p.kind == "run_start" and p.port == 22001]
    assert start.get("refv") == level
    assert bool(start.get("floorv")) == bool(start.get("supplyv")) == bool(start.get("goldv")) == (level == 2)
    ours = [p.kind for p in room.wire if p.way == "down" and p.msg.get("slot") == 0
            and p.kind in ("sup", "gold", "put", "floor_go", "resync_req")]
    assert bool(ours) == (level == 2)
    assert bool(room.said("referee:")) == (level is not None)
    assert not any("transition hold: gave up" in line for g in room.players for line in g.lines)


def test_the_referee_fails_and_the_doors_still_open(monkeypatch):
    """Its own mistake must not hold anybody up."""
    room = players_room(monkeypatch, play=walk)
    monkeypatch.setattr(whole_game.srv.referees.Referee, "report", None)
    room.floor(5)
    assert len(room.said("the referee failed at 'report'", "ERROR")) == 3 and room.room.referee is None
    assert [p.msg["p"].get("skip") for p in room.wire if p.kind == "floor_go" and p.port == 22001] == [1, 1]
    waits = [int(re.search(r"after (\d+) ms", line)[1]) for g in room.players for line in g.lines if "hold: released" in line]
    assert waits and max(waits) < 300


@pytest.mark.parametrize("faults", [1, 3])
def test_gold_after_the_referee_has_failed(monkeypatch, faults):
    """One fault costs what it was at. What differs on the next floor is put right again, by the
    referee that took its place. After three nobody puts anything right, and they play on."""
    room = players_room(monkeypatch, 3, play=walk)
    at_door(room)
    for _ in range(faults):
        judge = room.room.referee
        monkeypatch.setattr(judge, "place", None)
        room.until(lambda: room.room.referee is not judge, 5)
    assert (room.room.referee is None) == (faults == 3)
    room.floor(3)
    room.play = stands
    room.players[1].rt.execute(SPOIL["gold"])
    assert len({purse(g, 1) for g in room.players}) == 2
    room.run(8)
    assert len({purse(g, 1) for g in room.players}) == (2 if faults == 3 else 1)
    room.play = walk
    room.floor(5)
    assert not any(g.errors for g in room.players)
    assert len(room.said("the referee failed at 'place'", "ERROR")) == faults == len(room.said("", "ERROR"))


def test_what_is_sent_stays_small(monkeypatch):
    """One datagram of less than 1,200 bytes each, at its largest: four players, everything other."""
    room = players_room(monkeypatch, 4, play=walk)
    at_door(room)
    for i in range(1, 5):
        room.players[3].rt.execute(f"""local v = state.items.player_inventory[{i}]
            v.bombs, v.ropes, v.health, v.held_item, v.held_item_metadata = 99, 98, 97, 377, -32768
            for n = 1, 30 do v.acquired_powerups[n] = 540 + n % 3 end""")
    room.floor(3)
    for what in COUNTED:
        for i in range(1, 5):
            room.players[3].rt.execute(SPOIL[what].replace("[1]", f"[{i}]"))
    room.run(5)
    assert room.same(full)
    sizes = {}
    for p in room.wire:
        size = len(json.dumps(p.msg, separators=(",", ":")).encode())
        sizes[kind(p.msg)] = max(size, sizes.get(kind(p.msg), 0))
    assert {"floor_go", "tready", "sup", "gold", "put", "chk"} <= sizes.keys()
    assert {k: v for k, v in sizes.items() if v >= 1200} == {}
    room.check()


# ------------------------------------------------------------------ the owner's test of it


def test_the_test_files(monkeypatch):
    """TESTING.md test 5: `mo_count.on`, `mo_nudge.on` and `mo_door.on` on player 2's game. Every
    floor and every door goes wrong there, and is right again."""
    rich(monkeypatch)
    room = Bench(monkeypatch, server=False)
    b = room.players[1]
    for name in ("mo_count.on", "mo_nudge.on", "mo_door.on"):
        b.rt.globals().putFile(name, "")
    room.play = pace
    room.start()
    said = lambda part: [line for line in b.lines if part in line]
    screen = 1
    for floor in range(1, 8):
        room.floor(screen)
        room.play = pace
        if floor == 7:  # the rock on the floor behind the sixth door
            screen += 9
            room.floor(screen, 10)
        room.until(lambda: b.at >= (screen, 900), 30)
        assert len(said("PART (mo_count.on)")) == len(said("NUDGE")) == floor, b.lines[-20:]
        assert room.same(full)
        room.play = walk
        screen += 2
    room.floor(screen)
    whats = [re.search(r"alone: (.*)", line)[1] for line in said("PART (mo_door.on)")]
    assert whats[:6] == ["3 bombs and 2 ropes more", "2 more health", "a compass", "another seed", "the way to 2-3",
                         "a rock on the next floor"]
    assert not put_right(room.players[0])
    room.check()
