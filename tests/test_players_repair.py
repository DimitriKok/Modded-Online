"""Players' games put each other right (dev130), in a room without the simulation server's game: one
takes the spelunkers of another, and monsters, items and blocks are made the same everywhere. The
relay says whose game is right. The shipped Lua of every game, on the real relay.

Where the room goes by the games that never had the fault, it then stands exactly where it stands
if nothing ever goes wrong. Two players go by the room host's game (but a life beats a death): if
that is the one, the room stands where it stands when both of them have the fault.

Run:  python -m pytest tests/test_players_repair.py -q
"""

from __future__ import annotations

import json
import random
import re

import pytest

from player_rooms import SPOIL, Bench, apart, bend_all, full, kind, rich
from test_players_alone import on_frame, pace, players_room

COUNTED = ("bombs", "ropes", "health", "gold", "place")  # test_players_alone.py has those
FAULTS = [what for what in SPOIL if what not in COUNTED]
BETWEEN = ("chk", "take", "want", "have", "out", "apart", "ask", "ans", "mend", "lend", "sup", "gold", "put")
AT, RIGHT_BY = 250, 1000
DEAD = [f"players[{i}].health = 0; diesNow(players[{i}])" for i in range(5)]


def on_every(room, slots, lua, f=AT, s=1):
    """This happens on that very frame on the games of these players."""
    todo = {n: room.players[n - 1] for n in slots}

    def done():
        for n in [n for n, g in todo.items() if g.at >= (s, f)]:
            assert todo[n].at == (s, f)
            todo.pop(n).rt.execute(lua)
        return not todo
    room.until(done, 40)


def written(game):
    """What was made otherwise on this game than it had it, by its own log."""
    return [line for line in game.lines if re.search(
        r"\] TAKEN|\] MENDED|SUPPLIES from|GOLD from|PLACED by|TAKE:|not placed", line)]


def took(game):
    return [line for line in game.lines if "] TAKEN" in line]


def told(room, *kinds):
    """(to whom, message) of what the relay itself has said about the world."""
    return [(p.port - 22000, p.msg["d"]) for p in room.wire if p.way == "down" and p.msg["t"] == "world"
            and p.msg["slot"] == 0 and p.kind in (kinds or ("take", "apart"))]


CONTROL = {}


def otherwise(monkeypatch, players, what=None, f=RIGHT_BY):
    """How everybody's world looks on that frame where nothing went wrong, or the same on every game."""
    if (players, what, f) not in CONTROL:
        with monkeypatch.context() as patched:
            room = players_room(patched, players)
            if what is not None:
                on_every(room, range(1, players + 1), SPOIL[what])
            seen = on_frame(room, 1, f)
        assert len(set(seen.values())) == 1, apart(seen)
        CONTROL[players, what, f] = seen[1]
    return CONTROL[players, what, f]


# ------------------------------------------------------------------ one thing wrong on one game


CASES = [(2, slot, what) for slot in (1, 2) for what in FAULTS]
CASES += [(3, 1 if n % 2 else 3, what) for n, what in enumerate(FAULTS)]
CASES += [(4, slot, what) for slot, what in ((1, "dead"), (4, "held"), (2, "monster gone"), (3, "block too many"))]


@pytest.mark.parametrize("players, slot, what", CASES)
def test_one_thing_wrong_on_one_game(monkeypatch, players, slot, what):
    hosts = players == 2 and slot == 1 and what != "dead"  # the room host's game has it: so it is
    want = otherwise(monkeypatch, players, what if hosts else None)
    room = players_room(monkeypatch, players)
    on_every(room, [slot], SPOIL[what])
    seen = on_frame(room, 1, RIGHT_BY)
    assert seen == dict.fromkeys(range(1, players + 1), want), (apart(seen), [g.lines[-8:] for g in room.players])
    wrong = 2 if hosts else slot
    for g in room.players:
        assert bool(written(g)) == (g["Network.slot"] == wrong), written(g)
        assert not any("DESYNC" in line for line in g.lines)
    room.check()


@pytest.mark.parametrize("new, too", [(None, False), (4, False), (2, False), (4, True)])
def test_who_has_just_come_in_does_not_take_away_the_others_say(monkeypatch, new, too):
    """The room host's game has an item too many, and game 3 has one somewhere else, so of the items
    no two have the same but the other two. Nobody but the host's has the one too many. That is taken
    away there, and does not go to everybody else, with somebody new in the room (Rules.there) as
    well as without. It takes two who have a say for it. `too`: the new one has it as well, and that is
    no second word."""
    want = otherwise(monkeypatch, 4)
    room = players_room(monkeypatch, 4)
    rules = room.room.referee.rules
    if new:
        rules.new[new] = rules.now()
    on_every(room, [1, 4] if too else [1], SPOIL["item too many"]), on_every(room, [3], SPOIL["item elsewhere"])
    seen = on_frame(room, 1, RIGHT_BY)
    assert seen == dict.fromkeys((1, 2, 3, 4), want), apart(seen)
    assert not written(room.players[1]) and bool(written(room.players[3])) == too
    assert all(d.get("x", [new]) == [new] for _, d in told(room, "apart"))
    room.check()


@pytest.mark.parametrize("wrong, slow", [(1, 1), (1, 2), (1, 3), (2, 1), (3, 1)])
@pytest.mark.parametrize("what", ["item too many", "block gone", "monster dead"])
def test_a_game_that_looks_every_fourth_time_only(monkeypatch, what, wrong, slow):
    """On one game a look at that kind takes long, so it looks every fourth time only (WORLD_SLOW_MS).
    At the checks between, the relay had the other two alone, took them for an even split, and gave the
    fault of the one with the lower slot to both of those that had it right."""
    want = otherwise(monkeypatch, 3, f=2000)
    room = players_room(monkeypatch, 3)
    room.players[slow - 1].rt.execute("InputSync.WORLD_SLOW_MS = -1")
    on_every(room, [wrong], SPOIL[what], f=490)
    seen = on_frame(room, 1, 2000)
    assert seen == dict.fromkeys((1, 2, 3), want), apart(seen)
    assert [n for n, g in enumerate(room.players, 1) if written(g)] == [wrong]
    room.check()


@pytest.mark.parametrize("lost, by", [(0, 1110), (1, 1590), (2, 1590)])
def test_one_look_of_it_that_is_lost_costs_one_look(monkeypatch, lost, by):
    """It takes the same difference at two looks. Two that are 16 seconds apart, with a lost one between
    them, did not count as such, so that on a bad line it took minutes."""
    room = players_room(monkeypatch, 3)
    room.players[2].rt.execute("InputSync.WORLD_SLOW_MS = -1")
    room.bend("chk", lambda n: [] if n == lost else [0], way="up", port=22003,
              when=lambda m: "g" in m["d"] and m["d"]["f"] > 490)
    on_every(room, [1], SPOIL["item too many"], f=490)
    room.until(lambda: written(room.players[0]), 40)
    assert room.players[0].at[1] <= by
    room.check()


@pytest.mark.parametrize("players, slow", [(2, (1,)), (2, (2,)), (3, (1, 2)), (3, (3,)), (2, ())])
@pytest.mark.parametrize("wrong", ["server", 1])
def test_nor_does_the_servers_game_decide_before_they_have_looked(monkeypatch, wrong, players, slow):
    """All players have it otherwise than the server's game: that is outvoted. With one of them slow it had
    heard the other alone at the checks between, was right against that one, and its fault went to all."""
    rich(monkeypatch)
    room = Bench(monkeypatch, players=players)
    room.play = pace
    room.start()
    for n in slow:
        room.players[n - 1].rt.execute("InputSync.WORLD_SLOW_MS = -1")
    if wrong == 1:
        on_every(room, [1], SPOIL["item too many"], f=490)
    else:
        room.until(lambda: room.sim.at >= (1, 490), 40)
        room.sim.rt.execute(SPOIL["item too many"])
    room.until(lambda: all(g.at >= (1, 2000) for g in room.games.values()), 60)
    assert room.same(full)
    assert [n for n, g in enumerate([room.sim, *room.players]) if written(g)] == [0 if wrong == "server" else 1]
    room.check()


@pytest.mark.parametrize("what", ["curse", "item too many"])
def test_the_one_whose_line_failed_goes_by_the_other(monkeypatch, what):
    """Two players, and the room host's game is the one with the fault. It just had a dropout."""
    want = otherwise(monkeypatch, 2, f=1200)
    room = players_room(monkeypatch)
    room.until(lambda: room.players[0].at >= (1, 200), 10)
    back = bend_all(room, [], port=22001)
    room.run(0.6)
    back()
    room.until(lambda: room.players[0].at >= (1, 370), 10)
    room.players[0].rt.execute(SPOIL[what])
    seen = on_frame(room, 1, 1200)
    assert seen[1] == seen[2]
    assert written(room.players[0]) and not written(room.players[1])
    assert room.said("no dropout or repair")
    # (the players themselves stand elsewhere: what the relay pressed for player 1 meanwhile)
    things = lambda look: [line for line in look.split("\n") if not re.match(r"p\d|1-1 ", line)]
    assert things(seen[1]) == things(want)
    room.check()


# ------------------------------------------------------------------ much at once


@pytest.mark.parametrize("players, slot", [(2, 1), (2, 2), (4, 4)])
def test_everything_at_once_on_a_bad_line(monkeypatch, players, slot):
    """Of what they say to each other and to the relay a tenth is lost, and much is doubled or late."""
    room = players_room(monkeypatch, players)
    chance = random.Random(7)
    room.bend(BETWEEN, lambda n: chance.choices(([], [0, 30], [90], [0], [45, 45]), (1, 2, 2, 3, 2))[0])
    room.until(lambda: room.players[slot - 1].at >= (1, AT), 10)
    for what in SPOIL:
        if what not in ("dead", "layer"):
            room.players[slot - 1].rt.execute(SPOIL[what])
    room.players[slot - 1].rt.execute(DEAD[2])
    room.until(lambda: room.same(full), 60)
    assert not any("DESYNC" in line for g in room.players for line in g.lines)
    room.run(4)
    assert room.same(full)
    # and once it is right it stays so
    count = [len(written(g)) for g in room.players]
    room.run(6)
    assert room.same(full) and [len(written(g)) for g in room.players] == count
    room.check()


def test_one_dead_here_and_another_there(monkeypatch):
    """Each has a spelunker that the other needs: one after the other, and both live."""
    room = players_room(monkeypatch)
    on_every(room, [1], DEAD[1]), on_every(room, [2], DEAD[2])
    seen = on_frame(room, 1, 1200)
    assert seen[1] == seen[2] and "dead since" not in seen[1]
    assert all(took(g) for g in room.players)
    room.check()


def test_nobody_waits_for_long_nor_twice(monkeypatch):
    """The one that takes stands still until it has them. Everybody else plays on meanwhile, for
    as long as an input lasts."""
    room = players_room(monkeypatch, 3)
    on_every(room, [3], DEAD[1])
    room.until(lambda: took(room.players[2]), 10)
    waits = [int(re.search(r"held (\d+) ms", line)[1]) for line in took(room.players[2])]
    assert waits and max(waits) < 250, waits
    room.run(5)
    assert len(told(room, "take")) == 1 and room.same(full)


def only_some(monkeypatch):
    """Player 1 has to die on game 1, as on the two others, neither of which has everything right: on
    game 2 player 3 is dead by mistake and left a bag, and on game 3 player 2 is cursed. So game 1 takes
    player 1 from game 2, and nothing else of it."""
    room = players_room(monkeypatch, 3)
    on_every(room, [2], DEAD[1] + "; " + DEAD[3])
    on_every(room, [3], DEAD[1] + "; players[2].cursed = true")
    room.until(lambda: took(room.players[0]), 10)
    order = told(room, "take")[0][1]
    assert (order["to"], order["from"], order["who"]) == ([1], 2, [1])
    return room, room.players[0]


def test_whose_bag_it_is_when_only_some_are_taken(monkeypatch):
    """The one of player 1 is made by their death here. That of player 3 has no business here."""
    room, a = only_some(monkeypatch)
    assert not any("is here too" in line for line in took(a)), took(a)
    room.run(1.2)
    assert not any("is here too" in line for line in took(a)), took(a)


def test_what_comes_later_of_it_is_about_those_as_well(monkeypatch):
    """A little later it asks once more what the dead one left. Player 3 is still dead over there."""
    room, a = only_some(monkeypatch)
    room.run(1)
    wants = [p.msg["d"]["n"] for p in room.wire if p.kind == "want" and p.port == 22001]
    assert len(set(wants)) == 2 and len(told(room, "take")) == 1, wants
    room.until(lambda: room.same(full), 20)
    assert not any("p3" in line for line in took(a)), took(a)
    room.check()


# ------------------------------------------------------------------ everybody dead on one game


def wiped(monkeypatch, players, slots):
    room = players_room(monkeypatch, players)
    for g in room.players:
        g.rt.execute("wipeFrames = 180")  # the real engine takes about three seconds, too
    on_every(room, slots, "; ".join(DEAD[1:players + 1]))
    return room


@pytest.mark.parametrize("players, slot", [(2, 1), (2, 2), (3, 2)])
def test_everybody_dead_on_one_game_alone(monkeypatch, players, slot):
    """The next check would come too late: that game says so itself, and is right again before
    its engine ends the run."""
    want = otherwise(monkeypatch, players)
    room = wiped(monkeypatch, players, [slot])
    assert on_frame(room, 1, RIGHT_BY) == dict.fromkeys(range(1, players + 1), want)
    assert [to for to, d in told(room, "take")] == [slot]
    room.check()


def test_it_says_so_more_than_once(monkeypatch):
    """What it said first is lost, and the run there is over in three seconds."""
    want = otherwise(monkeypatch, 2)
    room = wiped(monkeypatch, 2, [2])
    room.bend("out", lambda n: [] if n <= 3 else [0])
    assert on_frame(room, 1, RIGHT_BY) == dict.fromkeys((1, 2), want)
    assert sum(p.kind == "out" and p.way == "up" for p in room.wire) > 3
    room.check()


def test_the_one_it_then_takes_from_has_somebody_dead_too(monkeypatch):
    """Player 2 is dead on the room host's game alone, a moment before everybody is on game 3 alone.
    Two games out of three have that one dead then, and one of the two only because it took the
    spelunkers of the other: the right game must not lose player 2 for it."""
    room = players_room(monkeypatch, 3)
    for g in room.players:
        g.rt.execute("wipeFrames = 180")
    on_every(room, [1], DEAD[2])
    on_every(room, [3], "; ".join(DEAD[1:4]), f=AT + 2)
    seen = on_frame(room, 1, RIGHT_BY)
    assert seen[1] == seen[2] == seen[3] and "dead since" not in seen[1], apart(seen)
    assert not took(room.players[1]) and all("p2 brought back" in took(room.players[n])[-1] for n in (0, 2))
    room.check()


def test_everybody_dead_on_every_game_is_the_end_of_the_run(monkeypatch):
    room = wiped(monkeypatch, 2, [1, 2])
    room.until(lambda: all(g["state.screen"] != 12 for g in room.players), 10)
    assert not told(room) and not any(written(g) for g in room.players)
    room.check()


# ------------------------------------------------------------------ in the middle of it


def test_the_line_of_the_one_that_gives_fails(monkeypatch):
    """Whoever waits for their spelunkers does not wait for that line: a late player holds nobody
    up (dev127). It is told once more when they are back."""
    room = players_room(monkeypatch)
    on_every(room, [2], DEAD[1])
    room.until(lambda: told(room, "take"), 10)
    back = bend_all(room, [], port=22001)
    stood, longest, a, b = 0, 0, *room.players
    for _ in range(90):
        before = b.at
        room.step()
        stood = stood + 1 if b.at == before else 0
        longest = max(longest, stood)
    back()
    assert longest <= 20, longest
    room.until(lambda: took(b), 20)
    room.run(6)  # what gold one of them missed while dead follows after two checks
    assert room.same(full) and not written(a)
    room.check()


def test_nor_where_the_relay_cannot_say_so(monkeypatch):
    """The relay answers for one it does not hear (`gone`). If that is lost as well, the game that asks
    notices by itself that nothing comes from there."""
    room = players_room(monkeypatch)
    a, b = room.players
    room.bend(["have", "want"], [], way="down")
    on_every(room, [2], DEAD[1])
    room.until(lambda: any(p.kind == "want" for p in room.wire), 10)
    back = bend_all(room, [], port=22001)
    stood, longest = 0, 0
    for _ in range(200):
        before = b.at
        room.step()
        stood = stood + 1 if b.at == before else 0
        longest = max(longest, stood)
    assert longest <= 20, longest
    assert any("nothing is heard of them" in line for line in b.lines), [x for x in b.lines if "TAKE" in x]
    back()


@pytest.mark.parametrize("cut", [300, 450, 700])
def test_the_question_comes_when_they_are_past_that_frame(monkeypatch, cut):
    """The packets of the game that asks have stopped, so the relay decided its input and the other
    played on, past the frame that was asked for. It gives them as of a frame of its own then, and
    says at once which one that is. Else each of the two would stand still for the other."""
    room = players_room(monkeypatch)
    a, b = room.players
    on_every(room, [2], DEAD[1])
    room.until(lambda: any(p.kind == "want" and p.way == "up" for p in room.wire), 20)
    room.mail.clear()  # that one never arrives, and nothing else for a while
    back = bend_all(room, [], port=22002)
    room.run(cut / 1000)
    back()
    stood, longest, end = dict.fromkeys((a, b), 0), 0, room.ms + 6000
    while room.ms < end:
        before = a.at, b.at
        room.step()
        for g, was in zip((a, b), before):
            stood[g] = stood[g] + 1 if g.at == was else 0
            longest = max(longest, stood[g])
    assert room.same(full) and took(b) and not written(a)
    assert longest <= 7, "a tenth of a second or so"
    assert len(told(room, "take")) == 1, "the first order was enough"
    asked = next(p.msg["d"]["f"] for p in room.wire if p.kind == "want")
    first = next(p.msg["d"] for p in room.wire if p.kind == "have")
    assert first["f"] > asked and "p" not in first
    room.check()


@pytest.mark.parametrize("how", ["endrun", "crash"])
def test_the_one_that_gives_leaves(monkeypatch, how):
    """Player 1's game is wrong and takes from player 2's, who leaves. Then from player 3's."""
    room = players_room(monkeypatch, 3)
    room.bend("have", [])  # it never gets there
    on_every(room, [1], DEAD[3])
    room.until(lambda: told(room, "take"), 10)
    assert told(room, "take")[0][1]["from"] == 2
    room.leaves(room.players[1], how)
    room.rules.clear()
    room.until(lambda: took(room.players[0]), 30)
    assert told(room, "take")[-1][1]["from"] == 3
    room.run(6)
    _, looks = room.one_frame(lambda g: "\n".join(x for x in full(g).split("\n") if not x.startswith("p2")))
    assert len(set(looks.values())) == 1, apart(looks)  # (what is left of player 2 depends on when they went)
    room.check()


def test_a_restart_on_the_same_seed_in_the_middle(monkeypatch):
    """What was on its way belongs to the run before."""
    room = players_room(monkeypatch)
    room.bend(["take", "want", "have", "apart", "ask", "ans", "mend"], [2500])
    on_every(room, [2], DEAD[1] + "; " + SPOIL["item too many"])
    room.until(lambda: any(p.kind == "want" for p in room.wire), 20)
    run = room.restart("same")
    room.until(lambda: all(g["Network.inputEpoch"] == run and g.at >= (1, 30) for g in room.players), 20)
    count = [len(written(g)) for g in room.players]
    room.until(lambda: all(g.at >= (1, 600) for g in room.players), 20)
    assert [len(written(g)) for g in room.players] == count and room.same(full)
    room.check()


def test_a_door_in_the_middle(monkeypatch):
    """Everybody walks out while one waits for spelunkers: the door has its own way to make them alike."""
    room = players_room(monkeypatch)
    room.bend("have", [])
    on_every(room, [2], SPOIL["curse"])
    room.until(lambda: told(room, "take"), 20)
    room.play = lambda n, game: 0 if game["state.screen"] != 12 else 512 | 32
    if not room.players[0]["state.screen"] == 13:
        room.until(lambda: all(g["state.screen"] == 13 for g in room.players), 60)
    room.play = lambda n, game: 1 if game["state.screen"] == 13 else 0
    room.floor(3, 60)
    assert room.same(full)
    room.check()


def test_what_does_not_stay_right_is_left_alone(monkeypatch):
    """Something on that game keeps doing it. Three times it is put right, and then no more on
    this floor. Nobody stands still for it for ever."""
    room = players_room(monkeypatch)
    room.players[1].rt.execute(
        "afterTick = function() if state.screen == 12 and players[1] ~= nil then players[1].cursed = true end end")
    room.until(lambda: room.players[1].at >= (1, 1500), 60)
    assert len(told(room, "take")) == 3
    assert len(room.said("the spelunkers on slot 2 do not stay right: left as they are until the next floor")) == 1
    room.check()


def test_or_the_floor_starts_again_where_everybody_wants_that(monkeypatch):
    """AUTO RESYNC FLOOR on every game. Once: it may be the same after that."""
    room = players_room(monkeypatch)
    for g in room.players:
        g.rt.execute("Network.config.autoFloorResync = true")
    room.players[1].rt.execute(
        "afterTick = function() if state.screen == 12 and players[1] ~= nil then players[1].cursed = true end end")
    room.floor(10)
    room.until(lambda: all(g.at >= (10, 1500) for g in room.players), 60)
    assert len([p for p in room.wire if p.kind == "floor_warp" and p.way == "down" and p.port == 22001]) == 1
    assert [len([1 for _, d in told(room, "take") if d["s"] == s]) for s in (1, 10)] == [3, 3]
    room.check()


# ------------------------------------------------------------------ with the server's game, and without it again


def test_the_relay_takes_over_in_the_middle(monkeypatch):
    """The game that asked the server's stands still until that is known to be gone, at most two and
    a half seconds. Then another player's has what it needs."""
    rich(monkeypatch)
    room = Bench(monkeypatch)
    room.play = pace
    room.start()
    room.floor(1)
    on_every(room, [2], DEAD[1] + "; " + SPOIL["monster too many"])
    room.until(lambda: any(p.kind == "want" and p.way == "up" for p in room.wire), 10)
    room.kill_server()
    room.until(lambda: took(room.players[1]), 30)
    assert told(room, "take")[0][1]["from"] == 1
    room.run(5)
    assert room.same(full) and not written(room.players[0])
    assert any("MENDED" in line and "as slot 1 has them" in line for line in room.players[1].lines)
    room.check()


# ------------------------------------------------------------------ who wants none of it


@pytest.mark.parametrize("name, slot, left, right", [
    ("mo_notake.on", 1, "curse", "item too many"), ("mo_noworld.on", 2, "item too many", "curse")])
def test_a_file_on_one_game_turns_one_kind_off(monkeypatch, name, slot, left, right):
    rich(monkeypatch)
    room = Bench(monkeypatch, server=False, player_files={slot: {name: ""}})
    room.play = pace
    room.start()
    room.floor(1)
    on_every(room, [2], SPOIL[left] + "; " + SPOIL[right] + "; " + SPOIL["bombs"])
    odd = apart(on_frame(room, 1, RIGHT_BY))
    assert len(odd[2]) == 1 and ("cursed true" in odd[2][0]) == (left == "curse"), odd
    log = "\n".join(written(room.players[1]))
    assert ("] TAKEN" in log) == (right == "curse") and ("] MENDED" in log) == (left == "curse") and "SUPPLIES" in log
    room.check()


@pytest.mark.parametrize("mode", ["decide", "log", "off"])
def test_the_operator_can_step_back(monkeypatch, mode):
    room = players_room(monkeypatch, mode=mode)
    on_every(room, [2], SPOIL["curse"] + "; " + SPOIL["item too many"] + "; " + SPOIL["place"])
    room.until(lambda: room.players[0].at >= (1, RIGHT_BY), 40)
    assert not told(room)
    between = {p.kind for p in room.wire} & {"want", "have", "out", "ask", "ans", "mend", "lend"}
    assert not between, "and no game asks another anything by itself"
    assert bool(written(room.players[1])) == (mode == "decide")
    assert bool(room.said("differ")) == (mode != "off")
    room.check()


# ------------------------------------------------------------------ how large, and the owner's test


def test_the_same_word_twice_is_one_question(monkeypatch):
    """A doubled packet of the relay, a moment later: no second look at the world."""
    room = players_room(monkeypatch)
    room.bend("apart", [0, 250])
    on_every(room, [2], SPOIL["item too many"])
    room.until(lambda: room.same(full), 20)
    asked = [(p.msg["d"]["f"], p.msg["d"]["g"], p.msg["d"]["to"]) for p in room.wire if p.kind == "ask" and p.way == "up"]
    assert asked and len(asked) == len(set(asked)), asked


def test_what_was_right_in_between_is_said_again(monkeypatch):
    """The log names a kind of thing when it begins to differ, each time."""
    room = players_room(monkeypatch)
    for f in (AT, 900):
        on_every(room, [2], SPOIL["item too many"], f=f)
        room.until(lambda: room.same(full), 10)
    said = [line for line in room.players[0].lines if "WORLD at" in line and "items" in line]
    assert len(said) == 2, said


def test_what_is_sent_stays_small(monkeypatch):
    """One datagram of less than 1,200 bytes each, at its largest: four players with all there is,
    and as many things wrong as are put right at once."""
    rich(monkeypatch)
    room = Bench(monkeypatch, server=False, players=4)
    for g in room.players:  # the real engine has 17 of them
        g.rt.execute('for id = 561, 574 do ENT_TYPE["ITEM_POWERUP_" .. id] = id end')
    room.play = pace
    room.start()
    room.floor(1)
    lua = "".join(f"for id = 561, 574 do players[{i}].powers[id] = true end; players[{i}].cursed = true; "
                  f"players[{i}].x = players[{i}].x + 0.123456789; players[{i}].poison_tick_timer = 1799; " for i in range(1, 5))
    lua += "for n = 1, 40 do spawn_entity(ENT_TYPE.ITEM_ROCK, 5.123456 + n / 7, 95.654321, 0) end; " + DEAD[2]
    on_every(room, [1, 2, 3], lua)
    room.until(lambda: took(room.players[3]) and room.same(full), 60)
    sizes = {}
    for p in room.wire:
        size = len(json.dumps(p.msg, separators=(",", ":")).encode())
        sizes[kind(p.msg)] = max(size, sizes.get(kind(p.msg), 0))
    assert {"take", "want", "have", "apart", "ask", "ans", "mend"} <= sizes.keys()
    assert {k: v for k, v in sizes.items() if v >= 1200} == {}
    assert sizes["have"] > 500 and sizes["mend"] > 400, sizes
    room.check()


def test_the_test_files(monkeypatch):
    """TESTING.md test 5: `mo_part.on` and `mo_world.on` on player 2's game."""
    rich(monkeypatch)
    room = Bench(monkeypatch, server=False)
    a, b = room.players
    for name in ("mo_part.on", "mo_world.on"):
        b.rt.globals().putFile(name, "")
    room.play = pace
    room.start()
    said = lambda part: [line for line in b.lines if part in line]
    room.floor(1)
    for f in range(600, 3601, 600):
        room.until(lambda: b.at >= (1, f + 590), 30)
        assert room.same(full), (f, b.lines[-20:])
        assert len(said("PART (mo_world.on)")) == f // 600
    assert len(said("PART (mo_part.on)")) == 1 and len(said("] TAKEN")) >= 1
    assert len(said("] MENDED")) >= 5 and "nothing near" not in "".join(said("PART"))
    assert not written(a)
    room.check()
