"""Whose word a game goes by, and when (dev129): what moves a spelunker, empties a pocket or loads
a floor comes from whoever judges this run at that moment, is about the screen this game is on,
and is for this game. What puts spelunkers and things right between players comes from the one
the relay has named (dev130). Everything else is left lying. Whole games on the real relay
(tests/player_rooms.py), and what they hear is put into their hands here.

Run:  python -m pytest tests/test_whose_word.py -q
"""

from __future__ import annotations

import copy
import json

import pytest

from player_rooms import SPOIL, Bench, full, kind, rich, stands
from test_players_alone import at_door, players_room, put_right
from whole_game import walk

SIM = 5
P2 = 22002


def with_the_server(monkeypatch, play=stands, players=2, **more):
    rich(monkeypatch)
    room = Bench(monkeypatch, players=players, **more)
    room.play = play
    room.start()
    room.floor(1)
    assert {g["Network.runHostSlot"] for g in room.alive} == {SIM}
    return room


def say(room, d, slot=0, port=P2):
    """This game hears that about the world, as the relay hands it on from that slot."""
    text = json.dumps({"t": "world", "slot": slot, "epoch": room.room.input_epoch, "d": d})
    room.games[port].hear(text)


def orders(room, port=P2, f=240):
    """Right words for this game, all of the shape in which it takes them: three bombs, seven gold
    and two tiles more than it had when it said what it has."""
    chk = next(p.msg["d"] for p in room.wire if p.kind == "chk" and p.port == port and p.msg["d"]["f"] == f)
    counts, gold, where = (copy.deepcopy(chk[k]["1"]) for k in "bmw")
    counts[0] += 3
    where[0] += 2
    here = {"s": chk["s"], "f": f}
    return {"sup": {"k": "sup", **here, "to": [port - 22000], "p": {"1": counts}},
            "gold": {"k": "gold", **here, "to": port - 22000, "m": {"1": gold + 7}},
            "put": {"k": "put", **here, "to": port - 22000, "w": {"1": where}}}


def has(game):
    """Player 1 as this game has them: bombs, gold and place."""
    return tuple(game[f"players[1].{what}"] for what in ("inventory.bombs", "inventory.money")) + (
        round(game["players[1].x"], 1),)


CHANGES = {"sup": (3, 0, 0), "gold": (0, 7, 0), "put": (0, 0, 2)}


def follows(room, d, slot, port=P2):
    """Does this game do what it is told?"""
    game = room.games[port]
    before = has(game)
    say(room, d, slot, port)
    room.run(0.1)
    change = tuple(b - a for a, b in zip(before, has(game)))
    assert change in ((0, 0, 0), CHANGES[d["k"]]), change
    room.check()
    return change != (0, 0, 0)


def at_frame(room, f=250):
    room.until(lambda: all(g.at >= (1, f) for g in room.alive), 20)


@pytest.mark.parametrize("what", CHANGES)
@pytest.mark.parametrize("slot", [0, 1, 3, 5])
def test_without_a_servers_game_only_the_relay(monkeypatch, what, slot):
    room = players_room(monkeypatch, play=stands)
    at_frame(room)
    assert follows(room, orders(room)[what], slot) == (slot == 0)


@pytest.mark.parametrize("what", CHANGES)
@pytest.mark.parametrize("slot", [0, 1, 5])
def test_with_one_only_that_one(monkeypatch, what, slot):
    """(where a spelunker stands it says in another word, `fix`)"""
    room = with_the_server(monkeypatch)
    at_frame(room)
    assert follows(room, orders(room)[what], slot) == (slot == 5 and what != "put")


@pytest.mark.parametrize("what", CHANGES)
@pytest.mark.parametrize("wrong", [{"s": 3}, {"s": 2}, {"f": 241}, {"f": 0}, {"f": -120}, {"f": 120.5}, {"to": 1},
                                   {"to": [1]}, {"to": None}], ids=str)
def test_not_about_another_screen_or_another_game(monkeypatch, what, wrong):
    room = players_room(monkeypatch, play=stands)
    at_frame(room)
    assert not follows(room, {**orders(room)[what], **wrong}, 0)
    assert follows(room, orders(room)[what], 0), "and that was all that was wrong with it"


@pytest.mark.parametrize("what", ["sup", "gold"])
def test_not_from_a_servers_game_that_is_out_by_now(monkeypatch, what):
    """Its last word and the word that it is gone, between the same two frames."""
    room = with_the_server(monkeypatch)
    at_frame(room)
    d, before = orders(room)[what], has(room.games[P2])
    room.post(("127.0.0.1", P2), json.dumps({"t": "world", "slot": 5, "epoch": room.room.input_epoch, "d": d}))
    room.relay.sim_leaves_run(room.room, room.room.sim, "a test")
    room.run(0.2)
    assert room.games[P2]["Network.runHostSlot"] == 1
    assert has(room.games[P2]) == before
    assert follows(room, d, 0)


@pytest.mark.parametrize("what", ["sup", "gold"])
def test_a_right_word_that_waits_is_not_replaced(monkeypatch, what):
    """...by one about a later frame from somebody who has no say, between the same two frames."""
    room = players_room(monkeypatch, play=stands)
    at_frame(room, 370)
    right, other = orders(room)[what], orders(room, f=360)[what]
    field = {"sup": "p", "gold": "m"}[what]
    other[field] = {"1": [9, 9, 0] if what == "sup" else 5000}
    before = has(room.games[P2])
    say(room, right), say(room, other, slot=1)
    room.run(0.1)
    assert tuple(b - a for a, b in zip(before, has(room.games[P2]))) == CHANGES[what]
    room.check()


def test_a_wrong_health_on_the_way_to_be_put_right_is_no_alarm(monkeypatch):
    """The relay settles it (at two checks in a row). Until its word is here no popup says that the
    games disagree: nothing is lost yet."""
    room = players_room(monkeypatch, play=stands)
    lost = room.bend("sup", [])
    at_frame(room, 200)
    room.players[1].rt.execute(SPOIL["health"])
    room.run(9)
    assert room.said("health") and not put_right(room.players[1])
    assert not any("DESYNC" in line for g in room.players for line in g.lines)
    room.rules.remove(lost)
    room.until(lambda: room.same(full), 10)
    room.check()


def test_one_that_nobody_settles_is_one(monkeypatch):
    room = players_room(monkeypatch, play=stands, mode="log")
    at_frame(room, 200)
    room.players[1].rt.execute(SPOIL["health"])
    room.run(9)
    assert all(any("DESYNC" in line for line in g.lines) for g in room.players)


# ------------------------------------------------------------------ doors


def waits(room, port=P2):
    """This game is done with the transition, and held there until somebody says where it leads."""
    return room.games[port]["EventSync.transitionHolding()"]


def at_the_way_out(room):
    at_door(room)
    room.until(lambda: any(p.kind == "tready" and p.port == P2 for p in room.wire) and waits(room), 10)


def the_word(room, port=P2, **more):
    """Where the door of screen 2 leads, as the relay would say it now."""
    v = next(p.msg["p"]["v"] for p in room.wire if p.kind == "tready" and p.port == port)
    return {"e": room.room.input_epoch, "s": 2, **{k: v[k] for k in ("w", "l", "t", "a", "b")}, **more}


def go(room, p, slot, port=P2):
    game = room.games[port]
    game["function(p, slot) EventSync.onFloorGo(NetJson.decode(p), slot) end"](json.dumps(p), slot)
    room.run(0.2)


def test_a_door_opens_by_the_relays_word(monkeypatch):
    """...and by nobody else's, for this door, in this run."""
    room = players_room(monkeypatch, play=walk)
    room.bend("floor_go", [])
    at_the_way_out(room)
    right = the_word(room)
    for p, slot in ((right, 1), (right, 2), (right, 5), ({**right, "s": 4}, 0), ({**right, "s": 1}, 0),
                    ({**right, "e": right["e"] - 1}, 0), ({**right, "w": 300}, 0), ({**right, "t": None}, 0)):
        go(room, p, slot)
        assert waits(room), (p, slot)
    go(room, right, 0)
    assert not waits(room)
    room.check()


def test_not_before_this_game_is_done_with_the_transition(monkeypatch):
    """The relay has everybody's word before it says anything. So what comes while this game still
    walks through is not about this door, whatever its number."""
    room = players_room(monkeypatch, play=walk)
    room.bend("floor_go", [])
    room.until(lambda: room.games[P2]["state.screen"] == 13 and room.games[P2].at >= (2, 10), 30)
    assert not waits(room) and not [p for p in room.wire if p.kind == "tready" and p.port == P2]
    go(room, {"e": room.room.input_epoch, "s": 2, "w": 4, "l": 4, "t": 1, "a": 1, "b": 2}, 0)
    room.until(lambda: waits(room), 10)
    room.run(0.5)
    assert waits(room) and room.games[P2].at[0] == 2


@pytest.mark.parametrize("mode", ["log", "decide"])
def test_not_where_the_relay_does_not_decide(monkeypatch, mode):
    """A server's game does, or the relay only writes down."""
    room = with_the_server(monkeypatch, play=walk, mode=mode)
    room.bend("floor_go", [])
    at_the_way_out(room)
    right = the_word(room)
    go(room, right, 0)
    assert waits(room)
    go(room, right, SIM)
    assert not waits(room)


def test_whom_the_menu_says_they_wait_for(monkeypatch):
    """Everybody is done, and the word is on its way. There is no server's game to wait for."""
    room = players_room(monkeypatch, play=walk)
    late = room.bend("floor_go", [500])
    at_door(room)
    room.until(lambda: all(waits(room, g.port) for g in room.players), 10)
    room.run(0.3)
    assert all(waits(room, g.port) and g["EventSync.transitionWaitingOnServer()"] is False for g in room.players)
    room.rules.remove(late)
    room.floor(3)


def test_and_with_one_it_says_so(monkeypatch):
    room = with_the_server(monkeypatch, play=walk)
    room.bend("floor_go", [500])
    at_door(room)
    room.until(lambda: all(waits(room, g.port) for g in room.players), 10)
    room.run(0.3)
    assert all(waits(room, g.port) and g["EventSync.transitionWaitingOnServer()"] is True for g in room.players)


def test_the_seed_that_came_with_the_door_is_not_missed(monkeypatch):
    """The world host's own word about it comes late. It was in the relay's, and the log does not
    say that there is none."""
    room = players_room(monkeypatch, play=walk)
    room.bend("levelseed", [400], way="down")
    room.floor(5)
    assert room.said("decided here") and room.same(full)
    assert not [line for g in room.players for line in g.lines if "no host seed yet" in line]
    room.check()


# ------------------------------------------------------------------ a floor sent again


def sent(room, port):
    return [p for p in room.wire if p.kind == "floor_warp" and p.way == "up" and p.port == port]


def named(room, by, w=1, l=1, at=None):
    """The relay names whose floor the room goes by, and lets that one send it."""
    room.room.floor_from = by
    d = json.dumps({"regen": 1, "w": w, "l": l, "t": 1, "by": by})
    for g in at or room.players:
        g["function(p) EventSync.floorAgain(NetJson.decode(p)) end"](d)


@pytest.mark.parametrize("by", [1, 2])
def test_only_the_one_who_is_named_sends_it(monkeypatch, by):
    room = players_room(monkeypatch, play=stands)
    at_frame(room, 60)
    named(room, by)
    room.until(lambda: all(g.at[0] > 3 and g.at[1] > 30 for g in room.players), 20)
    assert len(sent(room, 22000 + by)) == 1 and not sent(room, 22003 - by)
    assert room.same(full)
    room.check()


@pytest.mark.parametrize("w, l", [(1, 2), (2, 1), (None, None), ("1", 1)])
def test_not_another_floor_than_the_one_it_is_on(monkeypatch, w, l):
    room = players_room(monkeypatch, play=stands)
    at_frame(room, 60)
    named(room, 2, w, l)
    room.run(1)
    assert not sent(room, P2) and all(g.at[0] == 1 for g in room.players)
    assert any("not sent (another floor" in line for line in room.games[P2].lines)


def test_nor_from_a_transition(monkeypatch):
    """It is through the door already. Everybody would be taken back to a floor they have left."""
    room = players_room(monkeypatch, play=walk)
    at_door(room)
    named(room, 2)
    room.floor(3)
    assert not sent(room, P2)
    room.check()


def test_a_floor_from_somebody_nobody_asked(monkeypatch):
    """Only the world host, or whoever the relay has just named, and that one once."""
    room = players_room(monkeypatch, play=stands)
    at_frame(room, 60)
    warp = {"w": 1, "l": 3, "t": 1, "a": 5, "b": 6, "ord": 2, "q": 40}

    def goes(p, slot):
        room.relay.sequence_event(room.room, origin_slot=slot, kind="floor_warp", payload=p)
        room.run(1.5)
        return [g["state.level"] for g in room.players]
    assert goes(warp, 2) == [1, 1]
    named(room, 2)
    room.until(lambda: all(g.at[0] > 3 and g.at[1] > 30 for g in room.players), 20)
    assert goes(warp, 2) == [1, 1], "that was the one"
    assert goes(warp, 1) == [3, 3]
    room.check()


def test_nor_in_the_next_run(monkeypatch):
    """Named, and everybody has restarted before it sent anything."""
    room = players_room(monkeypatch, play=stands)
    at_frame(room, 60)
    named(room, 2, at=[room.players[0]])
    room.restart()
    room.run(0.2)
    room.floor(1)
    room.relay.sequence_event(room.room, origin_slot=2, kind="floor_warp",
                              payload={"w": 1, "l": 3, "t": 1, "a": 5, "b": 6, "ord": 2, "q": 40})
    room.run(1.5)
    assert room.players[0]["state.level"] == 1
    room.check()


def test_who_is_asked_is_told_by_the_same_word_as_everybody(monkeypatch):
    """What the relay sends really has the shape that is put into their hands here."""
    from player_rooms import OTHER_FLOOR
    rich(monkeypatch)
    room = Bench(monkeypatch, server=False, players=2)
    room.play = stands
    room.players[1].rt.execute(OTHER_FLOOR)
    room.start()
    room.until(lambda: any(kind(p.msg) == "resync_req" for p in room.wire), 30)
    d = next(p.msg for p in room.wire if p.kind == "resync_req")
    assert d["slot"] == 0 and d["p"].keys() == {"regen", "w", "l", "t", "by"}


# ------------------------------------------------------------------ between players (dev130)


# What is said, in its order: who hears it, from whom, and what that one does then: what it
# says itself, or what stands in its log.
SPELUNKERS = {"take": (2, 0, "want"), "want": (1, 2, "have"), "have": (2, 1, "] TAKEN")}
THINGS = {"apart": (1, 0, "ask"), "ask": (2, 1, "ans"), "ans": (1, 2, "mend"), "mend": (2, 1, "] MENDED"),
          "lend": (2, 1, "mend")}
STEPS = {**SPELUNKERS, **THINGS}


def up_to(monkeypatch, what, players=3, **more):
    """A room where player 2's game has something wrong, up to the moment at which this word is on
    its way to the one who is to hear it. It never gets there. Returns the room and the word."""
    room = players_room(monkeypatch, players=players, play=stands, **more)
    port, words = 22000 + STEPS[what][0], []

    def the_one():
        """What differs is looked at twice before anything is done about it."""
        return words and (what != "ans" or words[-1]["f"] > words[0]["f"])

    def on_its_way(m):
        if what != "have" or "p" in m["d"]:  # (a frame alone is no answer yet)
            words.append(m["d"])
        return the_one()
    room.bend(what, [], way="down", port=port, when=on_its_way)
    at_frame(room, 130)
    room.players[1].rt.execute(SPOIL["curse" if what in SPELUNKERS else "item too many"])
    if what == "lend":  # each of the three has other things then, and what the others have alike is player 1's to get
        room.players[0].rt.execute(SPOIL["item gone"])
    room.until(the_one, 30)
    return room, words[-1]


def heeds(room, what, d, slot):
    """Does the one who is to hear it do something about it, where it comes from that slot?"""
    to, _, then = STEPS[what]
    port, seen, lines = 22000 + to, len(room.wire), len(room.games[22000 + to].lines)
    say(room, d, slot, port)
    room.run(0.05)
    if then.startswith("]"):  # (`nothing | not: ...` where there was no such thing at that frame)
        return any(then in line and " nothing | " not in line for line in room.games[port].lines[lines:])
    return any(p.kind == then and p.way == "up" and p.port == port for p in room.wire[seen:])


@pytest.mark.parametrize("what, slot", [(what, slot) for what in STEPS for slot in range(6) if slot != STEPS[what][1] and not (
    slot == 3 and what in ("want", "ask", "mend", "lend"))])
def test_only_from_the_one_whose_word_it_is(monkeypatch, what, slot):
    """(who is to begin is known to the relay alone: a game listens to any other player in the run
    there. tests/test_relay_repairs.py has that nobody else gets through)"""
    room, d = up_to(monkeypatch, what)
    assert not heeds(room, what, d, slot)
    assert heeds(room, what, d, STEPS[what][1]), "and that was all that was wrong with it"
    room.check()


@pytest.mark.parametrize("what", STEPS)
@pytest.mark.parametrize("wrong", [{"s": 3}, {"s": None}, {"f": -120}, {"f": "240"}, {"r": "another"}, {"to": 3}, {"to": None}],
                         ids=str)
def test_not_for_another_floor_run_or_game(monkeypatch, what, wrong):
    if what in ("have", "ans") and "to" in wrong:
        return  # an answer, and the relay's to see to: a game knows it by what it has asked
    room, d = up_to(monkeypatch, what)
    if what == "take" and "to" in wrong:
        wrong = {"to": wrong["to"] and [3]}
    assert not heeds(room, what, {**d, **wrong}, STEPS[what][1])
    room.check()


@pytest.mark.parametrize("giver", [0, 2, 4, 5, None, "1"])
def test_told_to_take_from_one_that_is_not_there(monkeypatch, giver):
    room, d = up_to(monkeypatch, "take")
    assert d["from"] in (1, 3)
    assert not heeds(room, "take", {**d, "from": giver}, 0)
    assert heeds(room, "take", d, 0)
    room.check()


def test_a_second_answer_to_the_same_question(monkeypatch):
    """...is one too many: what it says was so on a frame that is over."""
    room, d = up_to(monkeypatch, "have")
    assert "p" in d and heeds(room, "have", d, 1)
    d["p"]["1"][0] = 9
    assert not heeds(room, "have", d, 1)
    room.until(lambda: room.same(full), 10)
    room.check()


@pytest.mark.parametrize("mode", ["decide", "repair"])
@pytest.mark.parametrize("what", ["take", "want", "apart", "ask", "lend"])
def test_nothing_of_it_where_the_relay_only_decides(monkeypatch, what, mode):
    """(those that begin something) The same words, in a room where nothing is wrong."""
    with monkeypatch.context() as patched:
        _, d = up_to(patched, what)
    room = players_room(monkeypatch, players=3, play=stands, mode=mode)
    at_frame(room, d["f"] + (-8 if what == "want" else 8))
    d["r"] = room.players[0]["EventSync.runToken"]
    assert heeds(room, what, d, STEPS[what][1]) == (mode == "repair")
    room.check()


@pytest.mark.parametrize("server", [True, False])
@pytest.mark.parametrize("what", ["take", "apart"])
def test_nor_where_a_servers_game_does_it(monkeypatch, what, server):
    """...the relay says neither, and a game that hears it all the same does nothing."""
    room = with_the_server(monkeypatch) if server else players_room(monkeypatch, play=stands)
    at_frame(room, 270)
    here = {"s": 1, "r": room.games[P2]["EventSync.runToken"]}
    d = ({"k": "take", **here, "f": 240, "to": [2], "from": 1} if what == "take" else
         {"k": "apart", **here, "f": 260, "g": 1, "to": 1, "of": [2], "as": []})
    assert heeds(room, what, d, 0) == (not server)
    room.check()
