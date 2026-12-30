"""The relay lets somebody into a run at a door (dev131, relay 1.0.35): whom, what everybody hears of
it, whose run they get, and when they are out of it again. Whole games are in tests/test_joins.py.

Run:  python -m pytest tests/test_relay_joins.py -q
"""

from __future__ import annotations

import base64
import json
import logging

import pytest

import test_relay_decides as decides
import test_room_carries_on as carries_on
import test_server_return as back
from test_referee import chk, who
from test_referee_relay import moves, ready, view, world
from test_relay_decides import at_a_door, checks, floor, orders
from test_sim_server import addr, client, send_from

srv = back.srv
JOINS = dict(joinv=1)


@pytest.fixture(autouse=True)
def everything_is_logged(caplog):
    caplog.set_level(logging.INFO)


def run_of(monkeypatch, players=2, **more):
    more = {**JOINS, **more}
    server, room = decides.alone(monkeypatch, players=players, **more)
    assert room.joins is (more["joinv"] == 1)
    for n in range(1, players + 1):
        moves(server, room, f"p{n}", 1, 60)
    server.sent.clear()
    return server, room


def newcomer(server, room, n=3, is_ready=True, **more):
    """Somebody comes into the room while the run is on, and is ready in the camp."""
    cid = f"p{n}"
    carries_on.joins(server, room, cid, 200 + n, **{**decides.CAPS, **JOINS, **more})
    if is_ready:
        send_from(server, room, cid, {"t": "ready", "ready": True, "char": 200 + n})
    return cid


def leaves_a_floor(server, room, *cids, s=2, **more):
    """These go through the transition behind it, and the relay opens the door."""
    at_a_door(server, room, *cids, s=s)
    for cid in cids:
        ready(server, room, cid, s=s, v=view(**more))


def coming(server, room, cid):
    return server.got(client(room, cid), "coming")


def the_run(s=3, **more):
    return dict(dict(s=s, ord=2, w=1, l=2, t=1, a=11, b=-22, st={"m": [1, 2]}, gen={"m": [3]}, dk=[]), **more)


def sends_the_run(server, room, cid, run=None, size=1000, skip=()):
    data = base64.b64encode(json.dumps(the_run() if run is None else run).encode()).decode()
    parts = [data[i:i + size] for i in range(0, len(data), size)]
    for i, d in enumerate(parts, 1):
        if i not in skip:
            back.event(server, room, cid, "runpart", {"s": (run or the_run())["s"], "i": i, "n": len(parts), "d": d})


def got_the_run(server, room, cid):
    """...whole, as their game puts it together, or None."""
    parts = [p for p in server.got(client(room, cid), "runpart") if p]
    if not parts:
        return None
    assert [p["i"] for p in parts] == list(range(1, parts[0]["n"] + 1))
    return json.loads(base64.b64decode("".join(p["d"] for p in parts)))


def let_in(monkeypatch, players=2, **more):
    """A run of so many, and one more who has just been let in."""
    server, room = run_of(monkeypatch, players, **more)
    new = newcomer(server, room, players + 1)
    server.sent.clear()
    leaves_a_floor(server, room, *(f"p{n}" for n in range(1, players + 1)))
    assert client(room, new) in room.in_run()
    return server, room, new


# ------------------------------------------------------------------ who comes in


def test_everybody_hears_who_comes_before_where_the_door_leads(monkeypatch):
    server, room = run_of(monkeypatch)
    new = newcomer(server, room)
    assert client(room, new) not in room.in_run()
    leaves_a_floor(server, room, "p1", "p2")
    for cid in ("p1", "p2", new):
        said, = coming(server, room, cid)
        assert said == {"e": room.input_epoch, "s": 2, "o": [1, 2, 3], "j": {"3": ["p3", 203, 1, 0]}}
        kinds = [m["k"] for m in server.to(client(room, cid)) if m["t"] == "event" and m["k"] in ("coming", "floor_go")]
        assert kinds == ["coming", "floor_go"]
    assert client(room, new) in room.in_run() and room.referee.players == [1, 2, 3]
    assert set(room.run_payload["slots"]) == {"1", "2", "3"} and room.run_payload["chars"]["3"] == 203


def test_a_test_player_in_the_run_is_in_nobodys_way(monkeypatch):
    """server/fake_player.py has no game (`noworld`). It cannot come in at a door itself."""
    server, room = run_of(monkeypatch, players=3, but={"p3": {"refv": None, "joinv": None, "noworld": 1}})
    new = newcomer(server, room, 4)
    leaves_a_floor(server, room, "p1", "p2", "p3")
    assert client(room, new) in room.in_run() and room.referee.players == [1, 2, 4]
    send_from(server, room, "p3", {"t": "endrun"})
    send_from(server, room, "p3", {"t": "ready", "ready": True})
    assert not server.waiting(room)


@pytest.mark.parametrize("why", ["not ready", "ready no more", "another pack", "no longer there"])
def test_who_does_not(monkeypatch, why):
    server, room = run_of(monkeypatch)
    new = newcomer(server, room, is_ready=why != "not ready", **(dict(coverv=0) if why == "another pack" else {}))
    if why == "ready no more":
        send_from(server, room, new, {"t": "ready", "ready": False, "char": 203})
    if why == "no longer there":
        send_from(server, room, new, {"t": "leave"})
    leaves_a_floor(server, room, "p1", "p2")
    assert room.last_floor_screen == 2 and room.referee.players == [1, 2]
    assert coming(server, room, "p1") == []


def test_nobody_where_one_game_cannot(monkeypatch):
    """`mo_nojoin.on` in one pack folder, or an older pack."""
    server, room = run_of(monkeypatch, joinv=None)
    newcomer(server, room)
    leaves_a_floor(server, room, "p1", "p2")
    assert coming(server, room, "p1") == [] and room.last_floor_screen == 2
    assert "joinv" not in room.run_payload


def test_who_left_the_run_and_is_ready_again_has_their_old_number(monkeypatch):
    server, room = run_of(monkeypatch, 3)
    send_from(server, room, "p1", {"t": "endrun", "e": room.input_epoch})
    send_from(server, room, "p1", {"t": "ready", "ready": True, "char": 201})
    leaves_a_floor(server, room, "p2", "p3")
    said, = coming(server, room, "p2")
    assert said["o"] == [1, 2, 3] and list(said["j"]) == ["1"]
    assert room.run_host_slot == 2, "who hosts the world has not changed with it"
    assert [left["slot"] for left in room.run_left] == []


def test_in_the_slot_of_one_who_left(monkeypatch):
    server, room = run_of(monkeypatch, 3)
    send_from(server, room, "p1", {"t": "leave"})
    server.later(room, 1)
    new = newcomer(server, room, 7)
    assert client(room, new).slot == 1
    leaves_a_floor(server, room, "p2", "p3")
    said, = coming(server, room, "p2")
    assert said["o"] == [1, 2, 3] and said["j"]["1"][0] == "p7"
    assert room.run_payload["slots"]["1"] == "p7"


@pytest.mark.parametrize("slot, others, host", [(1, (2, 3), 2), (3, (1, 2), 1)])
def test_who_comes_in_does_not_take_the_run_over(monkeypatch, slot, others, host):
    """The room's first player had it, left, and has the lowest slot again. It stays with who had it since."""
    server, room = run_of(monkeypatch, players=3)
    send_from(server, room, f"p{slot}", {"t": "endrun"})
    assert room.run_host_slot == host
    send_from(server, room, f"p{slot}", {"t": "ready", "ready": True})
    leaves_a_floor(server, room, *(f"p{n}" for n in others))
    assert client(room, f"p{slot}") in room.in_run()
    assert room.run_host_slot == host
    sends_the_run(server, room, f"p{slot}")
    assert got_the_run(server, room, f"p{slot}") is None, "whoever comes in has none of it to give"
    sends_the_run(server, room, f"p{host}")
    assert got_the_run(server, room, f"p{slot}")["run"]["host"] == host


def test_a_servers_game_that_stepped_out_stays_out(monkeypatch):
    """Somebody comes in, and the server's game does not come with them: it has nothing of the run."""
    server, room = back.playing(monkeypatch, players=2, **{**decides.CAPS, **JOINS, "backv": 0})
    send_from(server, room, "sim", {"t": "resign", "why": "x"})
    assert room.run_host_slot == 1 and server.relay_judges(room)
    for n in (1, 2):
        moves(server, room, f"p{n}", 1, 60)
    newcomer(server, room)
    leaves_a_floor(server, room, "p1", "p2")
    sends_the_run(server, room, "p1")
    assert got_the_run(server, room, "p3")["run"]["host"] == 1
    assert client(room, "sim").left_run and not room.sim_in_run


def test_two_at_once_are_in_the_order_of_their_slots(monkeypatch):
    server, room = run_of(monkeypatch)
    newcomer(server, room, 3), newcomer(server, room, 4)
    leaves_a_floor(server, room, "p1", "p2")
    said, = coming(server, room, "p1")
    assert said["o"] == [1, 2, 3, 4] and set(said["j"]) == {"3", "4"}


def test_the_lobby_says_who_waits(monkeypatch):
    server, room = run_of(monkeypatch)
    newcomer(server, room)
    last = [m for m in server.to(client(room, "p1")) if m["t"] == "lobby"][-1]
    assert last["joins"] == [3]
    leaves_a_floor(server, room, "p1", "p2")
    last = [m for m in server.to(client(room, "p1")) if m["t"] == "lobby"][-1]
    assert last["joins"] == []


# ------------------------------------------------------------------ the run


def test_they_get_the_run_and_nobody_else(monkeypatch):
    server, room, new = let_in(monkeypatch)
    sends_the_run(server, room, "p1", size=40)
    run = got_the_run(server, room, new)
    assert {k: run[k] for k in the_run()} == the_run()
    assert run["run"]["host"] == 1 and set(run["run"]["slots"]) == {"1", "2", "3"} and run["left"] == []
    assert run["run"]["epoch"] == room.input_epoch
    assert [p for cid in ("p1", "p2") for p in server.got(client(room, cid), "runpart") if p] == []


def test_two_get_the_same(monkeypatch):
    server, room = run_of(monkeypatch)
    newcomer(server, room, 3), newcomer(server, room, 4)
    leaves_a_floor(server, room, "p1", "p2")
    sends_the_run(server, room, "p1", size=40)
    assert got_the_run(server, room, "p3") == got_the_run(server, room, "p4") is not None


def test_a_run_that_is_big_comes_in_packets_of_a_size(monkeypatch):
    server, room, new = let_in(monkeypatch)
    sends_the_run(server, room, "p1", the_run(mod={"some.mod": "x" * 20_000}))
    assert len(got_the_run(server, room, new)["mod"]["some.mod"]) == 20_000
    assert max(len(json.dumps(m)) for m in server.to(client(room, new))) < 1200


@pytest.mark.parametrize("bad", [
    dict(run={"s": 3}), dict(run=the_run(w=0)), dict(run=the_run(st=5)), dict(run=dict(the_run(), more=1)), dict(cid="p2"),
    dict(run=the_run(s=5)), dict(skip=(2,)), dict(cid="p3"),
], ids=["nothing in it", "no world", "no state", "something else", "another player's", "another screen's", "a part is missing",
        "their own"])
def test_what_is_no_run_goes_nowhere(monkeypatch, bad):
    server, room, new = let_in(monkeypatch)
    sends_the_run(server, room, bad.pop("cid", "p1"), size=40, **bad)
    assert got_the_run(server, room, new) is None
    sends_the_run(server, room, "p1", size=50)
    assert got_the_run(server, room, new) is not None, "and the right one still does"


def test_the_runs_of_two_games_are_not_put_together(monkeypatch):
    server, room, new = let_in(monkeypatch)
    sends_the_run(server, room, "p1", size=100, skip=(2,))
    send_from(server, room, "p1", {"t": "leave"})
    assert room.run_host_slot == 2
    sends_the_run(server, room, "p2", size=100, skip=(1,))
    assert got_the_run(server, room, new) is None


@pytest.mark.parametrize("p", [
    None, 5, [], {}, {"s": 3, "i": 1, "n": 1}, {"s": 3, "i": 0, "n": 1, "d": "e30="}, {"s": 3, "i": 2, "n": 1, "d": "e30="},
    {"s": 3, "i": 1, "n": 10**9, "d": "e30="}, {"s": 3, "i": 1, "n": 1, "d": "e30=" * 1000}, {"s": 3, "i": 1, "n": 1, "d": "%%%"},
    {"s": 3, "i": 1, "n": 1, "d": 5}, {"s": "3", "i": 1, "n": 1, "d": "e30="}, {"s": 3, "i": 1, "n": 1, "d": "////"},
])
def test_what_is_no_part_of_one(monkeypatch, caplog, p):
    server, room, new = let_in(monkeypatch)
    back.event(server, room, "p1", "runpart", p)
    assert got_the_run(server, room, new) is None
    assert not [r for r in caplog.records if r.levelname == "ERROR"]
    sends_the_run(server, room, "p1")
    assert got_the_run(server, room, new) is not None


def test_nobody_is_sent_a_run_that_nobody_waits_for(monkeypatch):
    server, room = run_of(monkeypatch)
    newcomer(server, room)
    sends_the_run(server, room, "p1")
    assert room.run_parts is None and got_the_run(server, room, "p3") is None


# ------------------------------------------------------------------ until they are there


def inputs(server, room, cid, slot):
    """What this game has been told of that player's input, frame by frame, by screen."""
    seen = {}
    for m in server.to(client(room, cid)):
        if m["t"] == "state" and m["slot"] == slot:
            for i, v in enumerate(m["d"]["i"]):
                seen.setdefault(m["d"]["s"], {})[m["d"]["f"] + i] = v
    return seen


def plays_on(server, room, seconds, *cids, s=3, start=0, quiet=()):
    """These games play that long on this screen. From those of `quiet` nothing comes at all."""
    f = start
    for _ in range(int(seconds * 60) // 15):
        f += 15
        for cid in cids:
            moves(server, room, cid, s, f)
        server.later(room, 0.25, quiet=quiet)
    return f


def test_their_input_is_decided_until_they_are_there(monkeypatch):
    server, room, new = let_in(monkeypatch)
    f = plays_on(server, room, 3, "p1", "p2")
    there = inputs(server, room, "p1", 3)[3]
    assert set(range(room.input_delay, f - 30)) <= set(there), "they would stand still for it"
    assert set(there.values()) == {0}
    moves(server, room, new, 3, 90)
    assert client(room, new).joining is None and client(room, new) in room.in_run()


def test_two_games_are_never_told_different_things_about_it(monkeypatch):
    server, room, new = let_in(monkeypatch)
    plays_on(server, room, 2, "p1", "p2")
    moves(server, room, new, 3, 60)
    plays_on(server, room, 1, "p1", "p2", start=120)
    a, b = (inputs(server, room, cid, 3)[3] for cid in ("p1", "p2"))
    assert {f: a[f] for f in a.keys() & b.keys()} == {f: b[f] for f in a.keys() & b.keys()} and len(a.keys() & b.keys()) > 100


def out_again(server, room, new, why):
    c = client(room, new)
    assert c not in room.in_run() and c.left_run and c.joining is None
    for cid in ("p1", new):
        left = server.got(client(room, cid), "player_left")[-1]
        assert left["slot"] == c.slot and left["why"] == why
    return left["more"]


@pytest.mark.parametrize("sent, seconds, why", [
    (False, 11, "the run did not come"), (True, 51, "their game was not there in time")])
def test_it_takes_too_long(monkeypatch, sent, seconds, why):
    server, room, new = let_in(monkeypatch)
    if sent:
        sends_the_run(server, room, "p1")
    f = plays_on(server, room, seconds - 2, "p1", "p2")
    assert client(room, new).joining is not None, "not yet"
    plays_on(server, room, 2, "p1", "p2", start=f)
    assert out_again(server, room, new, why) is True
    assert room.referee.players == [1, 2]


@pytest.mark.parametrize("load", [15, 25, 45])
def test_a_slow_machine_on_its_way_in(monkeypatch, load):
    """Nobody stands still for it, so it has its time. What the others report is judged without it for so
    long: what is wrong on one of them does not have to wait for somebody's hard disk."""
    server, room, new = let_in(monkeypatch)
    client(room, new).longest_load = 3.0  # that other floor was quick
    sends_the_run(server, room, "p1")
    send_from(server, room, new, {"t": "loading", "b": 1})
    f = plays_on(server, room, load - 5, "p1", "p2", quiet=(new,))
    server.sent.clear()
    f += 120 - f % 120
    checks(server, room, {}, {"b": {"1": [7, 4, 4]}}, s=3, f=f)
    assert [(m["d"]["k"], m["d"]["to"]) for m in orders(server, room, "p2")] == [("sup", [2])]
    f = plays_on(server, room, 5, "p1", "p2", start=f, quiet=(new,))
    assert client(room, new).joining is not None
    moves(server, room, new, 3, 30)
    plays_on(server, room, 5, "p1", "p2", new, start=f)
    assert client(room, new) in room.in_run() and server.got(client(room, "p1"), "player_left") == []


def test_not_when_they_are_there(monkeypatch):
    server, room, new = let_in(monkeypatch)
    sends_the_run(server, room, "p1")
    plays_on(server, room, 5, "p1", "p2")
    moves(server, room, new, 3, 280)
    plays_on(server, room, 25, "p1", "p2", new, start=300)
    assert client(room, new) in room.in_run() and server.got(client(room, "p1"), "player_left") == []


@pytest.mark.parametrize("load", [0.5, 3, 20])
def test_whoever_crashes_as_soon_as_they_are_there_is_not_waited_for_any_longer(monkeypatch, load):
    """Random rooms: that floor was the first load the relay saw of their machine. It took the load for
    unfinished until half a second of play had come, and the others stood at the next door for a minute."""
    server, room, new = let_in(monkeypatch)
    sends_the_run(server, room, "p1")
    f = plays_on(server, room, 0.5, "p1", "p2")
    send_from(server, room, new, {"t": "loading", "b": 1})
    f = plays_on(server, room, load, "p1", "p2", start=f, quiet=(new,))
    send_from(server, room, new, {"t": "state", "d": {"s": 3, "f": 0, "i": [0] * 11, "h": 1, "l": [1, 0, 9, 1, 0, 0, 0],
                                                      "epoch": room.input_epoch}})
    assert client(room, new).joining is None
    f = plays_on(server, room, srv.RUN_TIMEOUT_S - 1, "p1", "p2", start=f, quiet=(new,))
    assert new in room.clients
    plays_on(server, room, 1.5, "p1", "p2", start=f, quiet=(new,))
    assert new not in room.clients and [e["slot"] for e in server.got(client(room, "p1"), "player_left")] == [3]


def test_the_others_wait_for_them_at_the_next_door_for_five_seconds(monkeypatch):
    """They are through that floor already, and it could take twenty."""
    server, room, new = let_in(monkeypatch)
    sends_the_run(server, room, "p1")
    plays_on(server, room, 2, "p1", "p2")
    leaves_a_floor(server, room, "p1", "p2", s=4)
    assert room.last_floor_screen == 2
    server.later(room, 4)
    assert room.last_floor_screen == 2 and client(room, new).joining is not None
    server.later(room, 2)
    # out at that one, and in at the same door again: they are ready as soon as their game says so
    assert out_again(server, room, new, "their game was not there in time") is True
    assert room.last_floor_screen == 4


def test_the_one_whose_run_it_was_to_be_leaves(monkeypatch):
    server, room = run_of(monkeypatch, 3)
    new = newcomer(server, room, 4)
    leaves_a_floor(server, room, "p1", "p2", "p3")
    send_from(server, room, "p1", {"t": "leave"})
    server.later(room, 0.5)
    c = client(room, new)
    assert c.left_run and server.got(c, "player_left")[-1]["why"] == "the player whose run it was to be is gone"
    assert c.join_tries == 0, "that was no fault of theirs"


def test_but_not_if_they_have_it(monkeypatch):
    server, room = run_of(monkeypatch, 3)
    new = newcomer(server, room, 4)
    leaves_a_floor(server, room, "p1", "p2", "p3")
    sends_the_run(server, room, "p1")
    send_from(server, room, "p1", {"t": "leave"})
    server.later(room, 0.5)
    assert client(room, new).joining is not None


def test_they_leave_on_the_way(monkeypatch):
    server, room, new = let_in(monkeypatch)
    port = client(room, new).push_addr
    send_from(server, room, new, {"t": "leave"})
    left = server.got(client(room, "p1"), "player_left")[-1]
    assert left["slot"] == 3 and "why" not in left
    assert room.referee.players == [1, 2] and new not in room.clients and port
    plays_on(server, room, 1, "p1", "p2")
    leaves_a_floor(server, room, "p1", "p2", s=4)
    assert room.last_floor_screen == 4


# ------------------------------------------------------------------ once more, or not


def is_ready_again(server, room, cid):
    send_from(server, room, cid, {"t": "ready", "ready": True, "char": 203})


def test_twice_and_then_not_in_this_run(monkeypatch):
    server, room, new = let_in(monkeypatch)
    for s, more in ((4, True), (6, False)):
        server.later(room, 11)
        assert out_again(server, room, new, "the run did not come") is more
        assert coming(server, room, "p1")[-1]["j"]["3"][2] == int(more)
        is_ready_again(server, room, new)
        leaves_a_floor(server, room, "p1", "p2", s=s)
        assert (client(room, new) in room.in_run()) is more
    leaves_a_floor(server, room, "p1", "p2", s=8)
    assert len(coming(server, room, "p1")) == 2 and room.last_floor_screen == 8
    server.later(room, 5)
    send_from(server, room, "p1", {"t": "restart"})
    assert client(room, new) in room.in_run() and client(room, new).join_tries == 0


@pytest.mark.parametrize("when", ["on a later floor", "after a while on the same one", "as soon as they are there"])
@pytest.mark.parametrize("dead", [False, True], ids=["End Adventure", "everybody is dead on that game"])
def test_whoever_was_in_the_run_can_come_in_again(monkeypatch, when, dead):
    """A try is what goes wrong. Until 1.0.37 every coming was one: whoever had died and pressed End Adventure came in at the next door twice, and after that they had to wait for the next run, and the
    others could go on for an hour (dev134, a random story). If everybody is dead on that game alone as soon as it is there, then something has gone wrong."""
    server, room, new = let_in(monkeypatch)
    c, s, stayed = client(room, new), 3, not dead or when != "as soon as they are there"
    for n in range(5 if stayed else 2):
        assert c in room.in_run() and coming(server, room, "p1")[-1]["j"]["3"][2] == (1 if stayed else 1 - n), n
        for cid in ("p1", "p2", new):
            moves(server, room, cid, s, 30), floor(server, room, cid, 7, s=s)
        assert c.joining is None
        if when == "after a while on the same one":
            plays_on(server, room, 21, "p1", "p2", new, s=s, start=30)
        elif when == "on a later floor":
            s += 2
            leaves_a_floor(server, room, "p1", "p2", new, s=s - 1)
            for cid in ("p1", "p2", new):
                moves(server, room, cid, s, 30)
        send_from(server, room, new, {"t": "endrun", "e": room.input_epoch, **({"s": s, "f": 30} if dead else {})})
        assert c.left_run and "why" not in server.got(client(room, "p1"), "player_left")[-1]
        is_ready_again(server, room, new)
        s += 2
        leaves_a_floor(server, room, "p1", "p2", s=s - 1)
    for more in (True, False) if stayed else ():  # (what goes wrong is still one)
        server.later(room, 11)
        assert out_again(server, room, new, "the run did not come") is more
        is_ready_again(server, room, new)
        s += 2
        leaves_a_floor(server, room, "p1", "p2", s=s - 1)
    assert c not in room.in_run()


@pytest.mark.parametrize("why, words", [
    ("mod", "a mod's run was not the others'"), ("floor", "their floor came out different"),
    ("camp", "their game was not in the camp any more"), ("run", "the run that came was not whole"),
    ("behind", "their game did not catch up with the others")])
def test_their_own_game_says_why(monkeypatch, caplog, why, words):
    server, room, new = let_in(monkeypatch)
    send_from(server, room, new, {"t": "endrun", "e": room.input_epoch, "why": why})
    assert out_again(server, room, new, words) is True
    assert f"slot 3 could not come in: {words}" in caplog.text


@pytest.mark.parametrize("why", ["Visit my website", "", 5, None, ["mod"], {"mod": 1}, "Mod"])
def test_nobody_writes_on_the_others_screens_with_it(monkeypatch, caplog, why):
    server, room, new = let_in(monkeypatch)
    send_from(server, room, new, {"t": "endrun", "e": room.input_epoch, "why": why})
    left = server.got(client(room, "p1"), "player_left")[-1]
    assert left["slot"] == 3 and "why" not in left and client(room, new).left_run
    assert "Visit" not in caplog.text and not [r for r in caplog.records if r.levelname == "ERROR"]


def test_a_player_of_the_run_who_says_so_leaves_like_anybody(monkeypatch):
    server, room = run_of(monkeypatch, 3)
    send_from(server, room, "p2", {"t": "endrun", "e": room.input_epoch, "why": "mod"})
    left = server.got(client(room, "p1"), "player_left")[-1]
    assert left["slot"] == 2 and "why" not in left


# ------------------------------------------------------------------ their floor


def test_with_another_floor_they_are_out_and_nobody_loads(monkeypatch):
    server, room, new = let_in(monkeypatch)
    for cid, e in (("p1", 5), ("p2", 5), (new, 9)):
        moves(server, room, cid, 3, 5), floor(server, room, cid, e, s=3)
    assert out_again(server, room, new, "their floor came out differently") is True
    assert not server.got(client(room, "p1"), "resync_req")


def test_two_with_another_floor_come_in_again(monkeypatch):
    """They are taken out together, once each, and at the next door nobody remembers it."""
    server, room = run_of(monkeypatch)
    newcomer(server, room, 3), newcomer(server, room, 4)
    leaves_a_floor(server, room, "p1", "p2")
    for cid, e in (("p1", 5), ("p2", 5), ("p3", 9), ("p4", 8)):
        moves(server, room, cid, 3, 5), floor(server, room, cid, e, s=3)
    assert [c.slot for c in room.in_run()] == [1, 2]
    is_ready_again(server, room, "p3"), is_ready_again(server, room, "p4")
    leaves_a_floor(server, room, "p1", "p2", s=4)
    assert [c.slot for c in room.in_run()] == [1, 2, 3, 4]
    for cid in ("p1", "p2", "p3", "p4"):
        moves(server, room, cid, 5, 5), floor(server, room, cid, 7, s=5)
    assert [c.slot for c in room.in_run()] == [1, 2, 3, 4]
    assert len(server.got(client(room, "p1"), "player_left")) == 2


@pytest.mark.parametrize("there", [False, True], ids=["on their way", "there"])
@pytest.mark.parametrize("who_goes", ["a player of the run", "another one with another floor"])
def test_what_they_built_at_the_last_try_is_nothing_against_them(monkeypatch, who_goes, there):
    """Somebody else goes out of the run, and the floors that are kept are looked at once more. That put
    them out for the floor of their first try, on which they are no more: for good, since it was
    the last of their tries."""
    server, room, new = let_in(monkeypatch, 3)
    for cid, e in (("p1", 5), ("p2", 5), ("p3", 5), (new, 9)):
        moves(server, room, cid, 3, 5), floor(server, room, cid, e, s=3)
    assert out_again(server, room, new, "their floor came out differently") is True
    if who_goes != "a player of the run":
        send_from(server, room, "p3", {"t": "endrun", "e": room.input_epoch, "why": "over"})
        is_ready_again(server, room, "p3")
    is_ready_again(server, room, new)
    left = [c for c in ("p1", "p2", "p3") if client(room, c) in room.in_run()]
    leaves_a_floor(server, room, *left, s=4)
    assert [c.slot for c in room.in_run()] == [1, 2, 3, 4]
    for cid in ("p1", "p2") + (new,) * there:
        moves(server, room, cid, 5, 5), floor(server, room, cid, 7, s=5)
    if who_goes == "a player of the run":
        send_from(server, room, "p3", {"t": "endrun", "e": room.input_epoch, "why": "over"})
    else:
        moves(server, room, "p3", 5, 5), floor(server, room, "p3", 8, s=5)
    assert [c.slot for c in room.in_run()] == [1, 2, 4]
    if not there:
        moves(server, room, new, 5, 5), floor(server, room, new, 7, s=5)
    assert [c.slot for c in room.in_run()] == [1, 2, 4] and not client(room, new).left_run


def test_a_floor_is_loaded_again_while_they_are_on_the_way(monkeypatch):
    """They have the run from before it. Out, through no fault of theirs, so it costs them no try."""
    server, room, new = let_in(monkeypatch)
    for cid, e in (("p1", 5), ("p2", 9)):
        moves(server, room, cid, 3, 5), floor(server, room, cid, e, s=3)
    assert server.got(client(room, "p1"), "resync_req")
    back.event(server, room, "p1", "floor_warp", {"w": 1, "l": 2, "t": 1, "q": 11})
    assert out_again(server, room, new, "everybody loads this floor again") is True
    assert client(room, new).join_tries == 0


def test_what_is_wrong_on_their_game_is_put_right_there(monkeypatch):
    """...and by nobody else, be they the majority."""
    server, room = run_of(monkeypatch)
    newcomer(server, room, 3), newcomer(server, room, 4)
    leaves_a_floor(server, room, "p1", "p2")
    for cid in ("p1", "p2", "p3", "p4"):
        moves(server, room, cid, 3, 5), floor(server, room, cid, 7, s=3)
    four = {"w": {str(n): who(10.0 + n) for n in (1, 2, 3, 4)}, "b": {str(n): [4, 4, 4] for n in (1, 2, 3, 4)},
            "m": {str(n): 0 for n in (1, 2, 3, 4, 5)}, "c": {str(n): [1, 0, -1, 0, 0] for n in (1, 2, 3, 4)}}
    mine = dict(four, b={**four["b"], "1": [9, 4, 4]})
    checks(server, room, four, four, mine, mine, s=3)
    assert not orders(server, room, "p1") and not orders(server, room, "p2")
    for cid in ("p3", "p4"):
        order, = orders(server, room, cid)
        assert (order["d"]["k"], order["d"]["p"]) == ("sup", {"1": [4, 4, 0]})


# ------------------------------------------------------------------ after a fault in the referee


def test_who_has_just_come_in_is_still_new_to_the_next_referee(monkeypatch):
    server, room, new = let_in(monkeypatch)
    monkeypatch.setattr(srv.referees, "judge", lambda *a: 1 / 0)
    for cid in ("p1", "p2", new):
        moves(server, room, cid, 3, 128)
    old = room.referee
    for cid in ("p1", "p2", new):
        world(server, room, cid, chk(s=3))
    assert room.referee is not old and room.referee.is_new(3, 3) and not room.referee.is_new(1, 3)
    assert room.referee.rules.there([1, 2, 3], room.referee.rules.time(3, 240)) == [1, 2]
