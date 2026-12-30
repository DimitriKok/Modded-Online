"""The relay in the place of the simulation server's game (dev129, relay 1.0.33): whom it tells
what in a room without that game, and when it opens a door. The rules it goes by are in
tests/test_referee.py and tests/test_referee_orders.py, whole games in tests/test_players_alone.py.

Run:  python -m pytest tests/test_relay_decides.py -q
"""

from __future__ import annotations

import asyncio
import logging

import pytest

import test_referee_relay as log_only
import test_server_return as back
from test_referee import chk, dead, who
from test_referee_relay import moves, ready, view, world
from test_sim_server import addr, client, hello, send_from

srv = back.srv
CAPS = dict(back.CAPS, refv=2)


@pytest.fixture(autouse=True)
def everything_is_logged(caplog):
    caplog.set_level(logging.INFO)


def alone(monkeypatch, players=2, mode="decide", but=None, **caps):
    """A run in progress in a room of players, without a simulation server. `but`: what one of
    them says of itself instead, by name."""
    kept = srv.ModdedOnlineServer.__init__

    def init(self, *a, **k):
        kept(self, *a, **dict(k, referee=mode))
    monkeypatch.setattr(srv.ModdedOnlineServer, "__init__", init)
    server = back.Relay(monkeypatch)
    for n in range(1, players + 1):
        more = {**CAPS, **caps, **(but or {}).get(f"p{n}", {})}
        more = {k: v for k, v in more.items() if v is not None}
        if n == 1:
            server.on_create(hello("create", "p1", 201, **more), addr(201))
            room = next(iter(server.rooms.values()))
        else:
            server.on_join(hello("join", f"p{n}", 200 + n, room=room.code, **more), addr(200 + n))
    back.relay.start(server, room)
    assert room.started and room.sim is None and room.run_host_slot == 1
    server.sent.clear()
    return server, room


def orders(server, room, cid):
    """What the relay itself has told this game about the world."""
    return [m for m in server.to(client(room, cid)) if m["t"] == "world" and m["slot"] == 0]


def checks(server, room, *each, s=1, f=120):
    """Everybody's check of one frame, in the order of the slots."""
    for n, more in enumerate(each, 1):
        moves(server, room, f"p{n}", s, f + 8)
        world(server, room, f"p{n}", chk(s=s, f=f, **more))


def at_a_door(server, room, *cids, s=2):
    for cid in cids:
        moves(server, room, cid, s, 5)


# ------------------------------------------------------------------ who goes along


def flags(server, room, cid="p1"):
    start, = back.Relay.got(server, client(room, cid), "run_start")
    return start


def test_every_game_hears_that_the_relay_decides(monkeypatch):
    server, room = alone(monkeypatch)
    send_from(server, room, "p1", {"t": "restart"})
    for cid in ("p1", "p2"):
        start = flags(server, room, cid)
        assert start["refv"] == 2 and start["host"] == 1
        assert [start[k] for k in ("floorv", "gearv", "supplyv", "healthv", "goldv")] == [1] * 5
        assert "takev" not in start and "worldv" not in start, "those are not for it yet"


@pytest.mark.parametrize("refv, level", [(None, 0), (0, 0), (-3, 0), (True, 0), ("2", 0), (2.0, 0), ([2], 0),
                                         (1, 1), (2, 2), (9, 2)])
def test_as_much_as_the_least_of_them_goes_along_with(monkeypatch, refv, level):
    server, room = alone(monkeypatch, but={"p2": {"refv": refv}})
    assert room.referee_level == level and (room.referee is not None) is (level > 0)
    send_from(server, room, "p1", {"t": "restart"})
    start = flags(server, room)
    assert start.get("refv", 0) == level
    assert ("floorv" in start) is ("supplyv" in start) is ("goldv" in start) is (level == 2)


@pytest.mark.parametrize("given, mode", [([], "repair"), (["--referee", "decide"], "decide"),
                                         (["--referee", "log"], "log"), (["--referee=off"], "off")])
def test_what_the_operator_writes_on_the_command_line(monkeypatch, given, mode):
    class Enough(Exception):
        pass

    def init(self, **k):
        made.update(k)
        raise Enough
    made = {}
    monkeypatch.setattr(srv.ModdedOnlineServer, "__init__", init)
    monkeypatch.setattr(srv.sys, "argv", ["server.py", "--dedicated", "--port", "26999", *given])
    with pytest.raises(Enough):
        asyncio.run(srv.main())
    assert made["referee"] == mode and made["dedicated"] is True


@pytest.mark.parametrize("given", [["--referee", "judge"], ["--referee"], ["--referee", ""]])
def test_and_what_it_does_not_know(monkeypatch, capsys, given):
    monkeypatch.setattr(srv.sys, "argv", ["server.py", *given])
    with pytest.raises(SystemExit) as end:
        asyncio.run(srv.main())
    assert end.value.code == 2 and "--referee" in capsys.readouterr().err


@pytest.mark.parametrize("mode, level", [("off", 0), ("log", 1), ("decide", 2)])
def test_and_as_the_relay_was_told(monkeypatch, mode, level):
    server, room = alone(monkeypatch, mode=mode)
    assert room.referee_level == level
    assert room.server_floors is room.server_supplies is room.server_gold is (level == 2)
    checks(server, room, {}, dict(b={"1": [9, 4, 4]}))
    assert bool(orders(server, room, "p2")) is (level == 2)


def test_a_test_player_is_nobody_to_compare(monkeypatch):
    """It has no game (`noworld`), so nothing of its own to go along with, and no reports."""
    server, room = alone(monkeypatch, players=3, but={"p3": {"refv": None, "noworld": 1}})
    assert room.referee_level == 2 and room.referee.players == [1, 2]
    checks(server, room, {}, dict(b={"1": [9, 4, 4]}))
    assert len(orders(server, room, "p2")) == 1 and not orders(server, room, "p3")


def test_but_it_is_waited_for_at_a_door_and_followed_by_nobody(monkeypatch):
    server, room = alone(monkeypatch, but={"p2": {"refv": None, "noworld": 1}})
    assert room.referee.players == [1]
    at_a_door(server, room, "p1")
    ready(server, room, "p1", v=view())
    assert not server.got(client(room, "p1"), "floor_go")
    ready(server, room, "p2")
    go, = server.got(client(room, "p1"), "floor_go")
    assert (go["w"], go["l"], go["a"], go["b"]) == (1, 2, 11, -22) and "kit" not in go


@pytest.mark.parametrize("value", [None, 0, True, "1", 2])
def test_only_a_test_player_says_that_it_has_none(monkeypatch, value):
    server, room = alone(monkeypatch, but={"p2": {"refv": None, "noworld": value}})
    assert client(room, "p2").no_world is (value is True), value
    if value is not True:
        assert room.referee is None


# ------------------------------------------------------------------ what it tells them


def test_only_the_one_that_is_wrong_is_told(monkeypatch):
    server, room = alone(monkeypatch, players=3)
    checks(server, room, {}, dict(b={"1": [9, 4, 4]}), {})
    order, = orders(server, room, "p2")
    assert order == {"t": "world", "slot": 0, "epoch": room.input_epoch,
                     "d": {"k": "sup", "s": 1, "f": 120, "to": [2], "p": {"1": [4, 4, 0]}}}
    assert not orders(server, room, "p1") and not orders(server, room, "p3")


def test_nobody_is_told_anything_while_all_have_the_same(monkeypatch):
    server, room = alone(monkeypatch, players=4)
    for n in range(1, 9):
        checks(server, room, {}, {}, {}, {}, f=120 * n)
    assert room.referee.total.alike == 8
    assert not any(orders(server, room, f"p{n}") for n in range(1, 5))


def test_health_and_gold_at_the_second_check(monkeypatch):
    server, room = alone(monkeypatch)
    off = dict(b={"1": [4, 4, 3]}, m={"1": 700}, h=8)
    checks(server, room, {}, off)
    assert not orders(server, room, "p2"), "a timer can reach one game a frame later"
    checks(server, room, {}, off, f=240)
    assert [m["d"] for m in orders(server, room, "p2")] == [
        {"k": "sup", "s": 1, "f": 240, "to": [2], "p": {"1": [4, 4, 4]}},
        {"k": "gold", "s": 1, "f": 240, "to": 2, "m": {"1": 0}}]


def test_a_place_at_the_second_check(monkeypatch):
    server, room = alone(monkeypatch)
    off = dict(w={"1": who(15.0)}, h=8)
    for f in (120, 240):
        assert not orders(server, room, "p2")
        checks(server, room, {}, off, f=f)
    assert [m["d"] for m in orders(server, room, "p2")] == [
        {"k": "put", "s": 1, "f": 240, "to": 2, "w": {"1": who(10.0)}}]


@pytest.mark.parametrize("lacks, kinds", [
    ("goldv", ["sup", "put"]), ("supplyv", ["gold", "put"]), ("healthv", ["sup", "gold", "put"]),
])
def test_a_game_that_does_not_know_a_word_is_not_told_it(monkeypatch, lacks, kinds):
    server, room = alone(monkeypatch, but={"p1": {lacks: None}})
    off = dict(b={"1": [6, 4, 3]}, m={"1": 700}, w={"1": who(15.0)}, h=8)
    checks(server, room, {}, off), checks(server, room, {}, off, f=240)
    got = [m["d"] for m in orders(server, room, "p2")]
    assert [d["k"] for d in got] == kinds
    if lacks == "healthv":
        assert got[0]["p"] == {"1": [4, 4]}, "without it a third number is no word they know"


def test_not_where_a_simulation_server_plays(monkeypatch):
    server, room = back.playing(monkeypatch, refv=2)
    assert room.referee_level == 2 and room.run_host_slot == srv.SIM_SLOT
    server.sent.clear()
    checks(server, room, {}, dict(b={"1": [9, 4, 4]}))
    assert not orders(server, room, "p2"), "its game says what is right, and is asked nothing"
    at_a_door(server, room, "p1", "p2")
    ready(server, room, "p1", v=view()), ready(server, room, "p2", v=view())
    assert not server.got(client(room, "p1"), "floor_go")


def test_but_from_the_moment_it_steps_out(monkeypatch):
    server, room = back.playing(monkeypatch, refv=2)
    server.sent.clear()
    checks(server, room, {}, dict(b={"1": [9, 4, 4]}))
    back.out(server, room)
    checks(server, room, {}, dict(b={"1": [9, 4, 4]}), f=240)
    assert [m["d"]["f"] for m in orders(server, room, "p2")] == [240]


def the_servers(monkeypatch, how):
    """A run with the simulation server's game, and how it goes: `how` it is out."""
    server, room = back.playing(monkeypatch, refv=2)
    server.sent.clear()
    return server, room, {"steps out": lambda: back.out(server, room),
                          "leaves": lambda: server.drop_client(room, room.sim, "timed out")}[how]


@pytest.mark.parametrize("how", ["steps out", "leaves"])
def test_and_a_door_it_leaves_behind_opens(monkeypatch, how):
    """Everybody was ready and waited for its word when it went."""
    server, room, goes = the_servers(monkeypatch, how)
    at_a_door(server, room, "p1", "p2")
    ready(server, room, "p1", v=view()), ready(server, room, "p2", v=view(b=5))
    assert not server.got(client(room, "p2"), "floor_go")
    goes()
    for cid in ("p1", "p2"):
        go, = server.got(client(room, cid), "floor_go")
        assert (go["s"], go["b"]) == (2, -22) and "k" not in go


def test_a_check_from_a_run_before_moves_nobody(monkeypatch):
    server, room = alone(monkeypatch)
    old = room.input_epoch
    send_from(server, room, "p1", {"t": "restart"})
    assert room.input_epoch != old
    for cid, d in (("p1", chk()), ("p2", chk(b={"1": [9, 4, 4]}))):
        moves(server, room, cid)
        world(server, room, cid, d, epoch=old)
    assert not orders(server, room, "p2")


@pytest.mark.parametrize("mode", ["off", "log", "decide"])
@pytest.mark.parametrize("d", [
    {"k": "put", "to": 2, "w": {"1": who(50.0)}}, {"k": "sup", "to": [2], "p": {"1": [9, 9, 0]}},
    {"k": "gold", "to": 2, "m": {"1": 9000}},
], ids=lambda d: d["k"])
def test_nobody_else_can_send_its_words(monkeypatch, mode, d):
    """A player's game that sent one would move another's spelunker or empty its pockets."""
    server, room = alone(monkeypatch, mode=mode)
    moves(server, room, "p1"), moves(server, room, "p2")
    for slot in (None, 0):
        world(server, room, "p1", {**d, "s": 1, "f": 120, **({} if slot is None else {"slot": 0})})
    assert not [m for m in server.to(client(room, "p2")) if m["t"] == "world"]


def test_who_has_left_is_told_nothing(monkeypatch):
    server, room = alone(monkeypatch, players=3)
    checks(server, room, {}, {}, f=120)
    p3 = client(room, "p3")
    moves(server, room, "p3", 1, 128)
    server.sent.clear()
    send_from(server, room, "p3", {"t": "leave"})
    assert room.referee.total.checks == 1
    assert not [m for m in server.to(p3) if m["t"] == "world"]


def test_what_waited_for_one_who_leaves_is_told_without_them(monkeypatch):
    server, room = alone(monkeypatch, players=3)
    for cid, more in (("p1", {}), ("p2", dict(b={"1": [9, 4, 4]}))):
        moves(server, room, cid, 1, 128)
        world(server, room, cid, chk(**more))
    assert not orders(server, room, "p2")
    send_from(server, room, "p3", {"t": "leave"})
    assert [m["d"]["p"] for m in orders(server, room, "p2")] == [{"1": [4, 4, 0]}]


# ------------------------------------------------------------------ doors


def test_a_door_opens_once_everybody_is_there(monkeypatch, caplog):
    server, room = alone(monkeypatch, players=3)
    at_a_door(server, room, "p1", "p2", "p3")
    ready(server, room, "p1", v=view()), ready(server, room, "p3", v=view())
    assert not server.got(client(room, "p1"), "floor_go")
    ready(server, room, "p2", v=view())
    for cid in ("p1", "p2", "p3"):
        go, = server.got(client(room, cid), "floor_go")
        assert go == {"e": room.input_epoch, "s": 2, "w": 1, "l": 2, "t": 1, "a": 11, "b": -22}
        order = {m["k"]: m["seq"] for m in server.to(client(room, cid)) if m["t"] == "event"}
        assert order["floor_go"] == order["tready"] + 1, "and after the last of them, for everybody"
    assert "floor_go epoch=%d screen=2 destination=1-2 theme=1 kit=0 gear=0, decided here" % room.input_epoch \
        in caplog.text


def test_a_door_opens_once(monkeypatch):
    server, room = alone(monkeypatch)
    at_a_door(server, room, "p1", "p2")
    for n in range(3):
        ready(server, room, "p1", v=view(b=n)), ready(server, room, "p2", v=view(b=n))
    assert [p["b"] for p in server.got(client(room, "p1"), "floor_go")] == [0]
    assert room.last_floor_screen == 2


def test_what_they_bring_only_where_they_differ(monkeypatch):
    server, room = alone(monkeypatch, players=3)
    at_a_door(server, room, "p1", "p2", "p3")
    ready(server, room, "p1", v=view()), ready(server, room, "p3", v=view())
    ready(server, room, "p2", v=view(kit={"1": [4, 9, 4, 0], "2": [4, 3, 2, 0]}))
    go, = server.got(client(room, "p2"), "floor_go")
    assert go["kit"] == {"1": [4, 4, 4, 0]} and "gear" not in go


def test_a_door_no_game_says_anything_about(monkeypatch):
    """They are let go as they are. Nobody may wait for ever for a word that cannot come."""
    server, room = alone(monkeypatch)
    ready(server, room, "p1"), ready(server, room, "p2")
    go, = server.got(client(room, "p1"), "floor_go")
    assert go == {"e": room.input_epoch, "s": 2, "skip": 1}


@pytest.mark.parametrize("how", ["fails", "failed before"])
def test_a_door_opens_without_the_referee(monkeypatch, caplog, how):
    server, room = alone(monkeypatch)
    at_a_door(server, room, "p1", "p2")
    if how == "failed before":
        monkeypatch.setattr(srv.referees, "judge", lambda *a: 1 / 0)
        for f in (120, 240, 360):
            checks(server, room, {}, {}, f=f)
        assert room.referee is None
    else:
        monkeypatch.setattr(srv.referees, "judge_door", lambda *a: 1 / 0)
    ready(server, room, "p1", v=view()), ready(server, room, "p2", v=view())
    go, = server.got(client(room, "p2"), "floor_go")
    assert go == {"e": room.input_epoch, "s": 2, "skip": 1}
    assert "the referee failed at" in caplog.text


@pytest.mark.parametrize("how", ["leaves", "goes silent"])
def test_who_leaves_at_a_door_keeps_nobody_there(monkeypatch, how):
    server, room = alone(monkeypatch, players=3)
    at_a_door(server, room, "p1", "p2")
    ready(server, room, "p1", v=view()), ready(server, room, "p2", v=view())
    assert not server.got(client(room, "p1"), "floor_go")
    if how == "leaves":
        send_from(server, room, "p3", {"t": "leave"})
    else:
        server.later(room, 12, quiet=("p3",))
    assert room.referee.players == [1, 2]
    go, = server.got(client(room, "p1"), "floor_go")
    assert go["w"] == 1


def test_one_who_ends_their_adventure_does_not_either(monkeypatch):
    server, room = alone(monkeypatch, players=3)
    at_a_door(server, room, "p1", "p2")
    ready(server, room, "p1", v=view()), ready(server, room, "p2", v=view())
    send_from(server, room, "p3", {"t": "endrun"})
    assert len(server.got(client(room, "p1"), "floor_go")) == 1


def test_the_last_one_needs_no_word(monkeypatch):
    """A game alone in its run leaves a transition by itself (module.tbar), as it always has."""
    server, room = alone(monkeypatch)
    send_from(server, room, "p2", {"t": "leave"})
    at_a_door(server, room, "p1")
    ready(server, room, "p1", v=view())
    assert not server.got(client(room, "p1"), "floor_go")


def test_two_who_wait_at_different_doors(monkeypatch):
    server, room = alone(monkeypatch)
    at_a_door(server, room, "p1"), at_a_door(server, room, "p2", s=4)
    ready(server, room, "p1", v=view()), ready(server, room, "p2", s=4, v=view())
    assert not server.got(client(room, "p1"), "floor_go")
    ready(server, room, "p1", s=4, v=view())
    assert [p["s"] for p in server.got(client(room, "p1"), "floor_go")] == [4]


def test_a_new_run_begins_with_its_first_door(monkeypatch):
    server, room = alone(monkeypatch)
    for _ in range(2):
        at_a_door(server, room, "p1", "p2")
        ready(server, room, "p1", v=view()), ready(server, room, "p2", v=view())
        assert len(server.got(client(room, "p1"), "floor_go")) == 1
        server.later(room, 5)
        send_from(server, room, "p1", {"t": "restart"})
        assert room.last_floor_screen == 0
        server.sent.clear()


def test_nobody_else_can_open_one(monkeypatch):
    server, room = alone(monkeypatch)
    for cid in ("p1", "p2"):
        back.event(server, room, cid, "floor_go", {"k": 1, "e": room.input_epoch, "s": 2, "skip": 1})
    assert not server.got(client(room, "p1"), "floor_go") and room.last_floor_screen == 0


def test_a_fault_costs_one_check_and_no_more(monkeypatch, caplog):
    """Whatever it was about is over with that referee. Another one takes its place, who knows
    who is still in the run, and what comes from then on is judged as before."""
    server, room = alone(monkeypatch, players=3)
    send_from(server, room, "p1", {"t": "endrun"})
    first, kept = room.referee, srv.referees.judge
    monkeypatch.setattr(srv.referees, "judge", lambda *a: 1 / 0)
    for cid in ("p2", "p3"):
        moves(server, room, cid, 1, 128), world(server, room, cid, chk(b={"2": [1, 1, 4]} if cid == "p3" else {}))
    monkeypatch.setattr(srv.referees, "judge", kept)
    assert room.referee not in (None, first) and room.referee.players == [2, 3] and room.referee.rules.host == 2
    assert not orders(server, room, "p3")
    for cid in ("p2", "p3"):
        moves(server, room, cid, 1, 248), world(server, room, cid, chk(f=240, b={"2": [1, 1, 4]} if cid == "p3" else {}))
    assert [m["d"]["k"] for m in orders(server, room, "p3")] == ["sup"] and not orders(server, room, "p2")
    at_a_door(server, room, "p2", "p3")
    ready(server, room, "p2", v=view()), ready(server, room, "p3", v=view())
    go, = server.got(client(room, "p2"), "floor_go")
    assert "skip" not in go
    assert "another one takes its place" in caplog.text and "is off for this run" not in caplog.text


def test_a_new_run_has_as_many_tries(monkeypatch, caplog):
    server, room = alone(monkeypatch)
    with monkeypatch.context() as patched:
        patched.setattr(srv.referees, "judge", lambda *a: 1 / 0)
        for f in (120, 240):
            checks(server, room, {}, {}, f=f)
    assert room.referee is not None
    send_from(server, room, "p1", {"t": "restart"})
    monkeypatch.setattr(srv.referees, "judge", lambda *a: 1 / 0)
    for f in (120, 240):
        checks(server, room, {}, {}, f=f)
    assert room.referee is not None
    checks(server, room, {}, {}, f=360)
    assert room.referee is None and caplog.text.count("is off for this run") == 1


# ------------------------------------------------------------------ floors


def floor(server, room, cid, e, s=1, fl=(1, 1, 1)):
    back.event(server, room, cid, "worldchk", {"s": s, "e": e, "sd": 1, "fl": list(fl)})


def test_a_floor_that_came_out_differently_is_asked_for_once(monkeypatch):
    server, room = alone(monkeypatch, players=3)
    floor(server, room, "p1", 9), floor(server, room, "p2", 5), floor(server, room, "p3", 5)
    for cid in ("p1", "p2", "p3"):
        ask, = server.got(client(room, cid), "resync_req")
        assert ask == {"regen": 1, "w": 1, "l": 1, "t": 1, "by": 2}, "of one of the two that have it right"
    assert room.floor_from == 2


def test_who_was_asked_sends_everybody_there_and_nobody_else(monkeypatch):
    """`floor_warp` is the world host's word, and here for once that of the one asked."""
    server, room = alone(monkeypatch, players=3)
    warp = {"w": 1, "l": 1, "t": 1, "q": 9}
    back.event(server, room, "p2", "floor_warp", warp)
    assert not server.got(client(room, "p1"), "floor_warp"), "nobody asked"
    floor(server, room, "p1", 9), floor(server, room, "p2", 5), floor(server, room, "p3", 5)
    back.event(server, room, "p3", "floor_warp", warp)
    assert not server.got(client(room, "p1"), "floor_warp")
    back.event(server, room, "p2", "floor_warp", warp, epoch=room.input_epoch - 1)
    assert not server.got(client(room, "p1"), "floor_warp")
    back.event(server, room, "p2", "floor_warp", warp)
    assert server.got(client(room, "p1"), "floor_warp") == [warp]
    assert room.referee.next_screen == 10 and room.floor_from == 0
    back.event(server, room, "p2", "floor_warp", warp)
    assert len(server.got(client(room, "p1"), "floor_warp")) == 1, "once"


def test_the_world_host_may_as_always(monkeypatch):
    server, room = alone(monkeypatch)
    back.event(server, room, "p1", "floor_warp", {"w": 1, "l": 1, "t": 1, "q": 9})
    assert len(server.got(client(room, "p2"), "floor_warp")) == 1


def asked(server, room, cid):
    return [p["by"] for p in server.got(client(room, cid), "resync_req")]


@pytest.mark.parametrize("prints, gone, then", [
    ((9, 5, 5), "p2", [2, 3]),         # the other one who has the right one
    ((5, 9, 5), "p1", [1, 3]),         # the world host was asked, and somebody else has it, too
    ((5, 6, 7), "p1", [1, 2]),         # all three apart: nobody else has it, so the host's from now on
    ((9, 5, 5), "p1", [2]),            # the odd one goes: nothing new to ask
    ((5, 9, 9, 5), "p4", [1]),         # not the one who was asked
    ((5, 9, 9, 5), "p1", [1, 4]),
])
def test_the_next_one_is_asked_when_the_first_is_gone(monkeypatch, prints, gone, then):
    server, room = alone(monkeypatch, players=len(prints))
    for n, e in enumerate(prints, 1):
        floor(server, room, f"p{n}", e)
    stays = next(f"p{n}" for n in range(1, 5) if f"p{n}" != gone)
    send_from(server, room, gone, {"t": "endrun"})
    assert asked(server, room, stays) == then
    assert room.floor_from == then[-1]


def test_the_last_two_have_the_same_floor_after_all(monkeypatch):
    """The one with the right floor was one of three different ones, and leaves... or it was only
    the host's word that made it the right one: the others have one floor between them."""
    server, room = alone(monkeypatch, players=4)
    for n, e in enumerate((5, 5, 7, 7), 1):
        floor(server, room, f"p{n}", e)
    assert asked(server, room, "p3") == [1]
    send_from(server, room, "p1", {"t": "endrun"})
    assert asked(server, room, "p3") == [1, 2]
    send_from(server, room, "p2", {"t": "endrun"})
    assert asked(server, room, "p3") == [1, 2], "one floor, and nobody has to go anywhere"
    assert room.referee.same_floor(1, 3) and room.referee.same_floor(1, 4)


def test_somebody_else_is_asked_when_it_does_not_come(monkeypatch):
    """Each of them has four seconds, by the frames they play. Then the next, and each once."""
    server, room = alone(monkeypatch, players=3)
    floor(server, room, "p1", 9), floor(server, room, "p2", 5), floor(server, room, "p3", 5)
    seen = []
    for f in range(120, 1200, 120):
        checks(server, room, {}, {}, {}, f=f)
        seen.append(asked(server, room, "p1"))
    assert seen[0] == [2] and seen[1] == [2, 3], seen
    assert [2, 3, 1] in seen and seen[-1] == [2, 3, 1]
    assert seen.index([2, 3, 1]) >= 3, "the second one has its time, too"


def test_a_floor_that_did_come_is_asked_of_nobody_else(monkeypatch):
    server, room = alone(monkeypatch, players=3)
    floor(server, room, "p1", 9), floor(server, room, "p2", 5), floor(server, room, "p3", 5)
    back.event(server, room, "p2", "floor_warp", {"w": 1, "l": 1, "t": 1, "q": 9})
    for f in (120, 240, 360):
        checks(server, room, {}, {}, {}, f=f)
    send_from(server, room, "p2", {"t": "endrun"})
    assert asked(server, room, "p1") == [2]


def test_nor_once_they_are_on_the_next_one(monkeypatch):
    server, room = alone(monkeypatch, players=3)
    floor(server, room, "p1", 9), floor(server, room, "p2", 5), floor(server, room, "p3", 5)
    for cid in ("p1", "p2", "p3"):
        moves(server, room, cid, 3, 5)
    for cid in ("p1", "p2", "p3"):
        floor(server, room, cid, 6, s=3)
    send_from(server, room, "p2", {"t": "endrun"})
    checks(server, room, {}, {}, {}, s=3, f=360)
    assert asked(server, room, "p1") == [2]


def test_nobody_is_sent_to_a_floor_twice(monkeypatch):
    """The first who was asked is slow, and sends it when the second has. One number, one floor."""
    server, room = alone(monkeypatch, players=3)
    warp = {"w": 1, "l": 1, "t": 1, "q": 9}
    back.event(server, room, "p1", "floor_warp", warp)
    back.event(server, room, "p1", "floor_warp", warp)
    assert len(server.got(client(room, "p2"), "floor_warp")) == 1
    back.event(server, room, "p1", "floor_warp", dict(warp, q=8))
    back.event(server, room, "p1", "floor_warp", dict(warp, q=None))
    assert len(server.got(client(room, "p2"), "floor_warp")) == 1
    back.event(server, room, "p1", "floor_warp", dict(warp, q=17))
    assert len(server.got(client(room, "p2"), "floor_warp")) == 2
    send_from(server, room, "p1", {"t": "restart"})
    back.event(server, room, "p1", "floor_warp", warp)
    assert len(server.got(client(room, "p2"), "floor_warp")) == 3, "a run of its own"


def test_where_a_server_plays_its_warps_are_its_own(monkeypatch):
    server, room = alone(monkeypatch, players=2, mode="log")
    warp = {"w": 1, "l": 1, "t": 1, "q": 9}
    back.event(server, room, "p1", "floor_warp", warp)
    back.event(server, room, "p1", "floor_warp", warp)
    assert len(server.got(client(room, "p2"), "floor_warp")) == 2


@pytest.mark.parametrize("how", ["steps out", "leaves"])
def test_a_floor_the_servers_game_leaves_behind_different(monkeypatch, how):
    """It was that game's to put right, and that one is gone before it did."""
    server, room, goes = the_servers(monkeypatch, how)
    floor(server, room, "p1", 9), floor(server, room, "p2", 5)
    assert not asked(server, room, "p1"), "not ours while it plays"
    goes()
    assert room.run_host_slot == 1
    assert asked(server, room, "p1") == asked(server, room, "p2") == [1]
    assert room.referee.total.floors == 1, "it is the same floor, not another one"


@pytest.mark.parametrize("how", ["steps out", "leaves"])
@pytest.mark.parametrize("why", ["alike", "somebody is through its door", "it was sent again", "one is not there yet"])
def test_a_floor_it_leaves_behind_that_nobody_has_to_load_again(monkeypatch, why, how):
    server, room, goes = the_servers(monkeypatch, how)
    floor(server, room, "p1", 9)
    if why != "one is not there yet":
        floor(server, room, "p2", 9 if why == "alike" else 5)
    if why == "somebody is through its door":
        moves(server, room, "p1", 2, 3)  # that one decides where all go next
    if why == "it was sent again":
        back.event(server, room, "sim", "floor_warp", {"w": 1, "l": 1, "t": 1, "q": 9})
    goes()
    assert not asked(server, room, "p1")
    if why == "one is not there yet":
        floor(server, room, "p2", 5)
        assert asked(server, room, "p1") == [1], "as soon as it is known"


@pytest.mark.parametrize("then", ["leaves", "stays in the camp"])
def test_a_floor_it_leaves_behind_is_in_vain_once(monkeypatch, then):
    """It steps out, the floor is loaded again and still differs. Then its player closes it, too:
    that is the same floor, and the next one that differs is loaded again as ever."""
    server, room, goes = the_servers(monkeypatch, "steps out")
    floor(server, room, "p1", 9), floor(server, room, "p2", 5)
    goes()
    back.event(server, room, "p1", "floor_warp", {"w": 1, "l": 1, "t": 1, "q": 9})
    for cid, e in (("p1", 9), ("p2", 5)):
        moves(server, room, cid, 10, 5), floor(server, room, cid, e, s=10)
    if then == "leaves":
        server.drop_client(room, room.sim, "timed out")
    assert asked(server, room, "p1") == [1]
    for cid, e in (("p1", 7), ("p2", 6)):
        moves(server, room, cid, 12, 5), floor(server, room, cid, e, s=12, fl=(1, 2, 1))
    assert asked(server, room, "p1") == [1, 1]


def test_it_steps_out_and_then_leaves(monkeypatch):
    """Whoever was asked when it stepped out is not asked a second time."""
    server, room, goes = the_servers(monkeypatch, "steps out")
    floor(server, room, "p1", 9), floor(server, room, "p2", 5)
    goes()
    server.drop_client(room, room.sim, "left")
    assert asked(server, room, "p1") == [1]


def test_a_floor_is_not_asked_for_in_the_next_run(monkeypatch):
    server, room = alone(monkeypatch)
    floor(server, room, "p1", 9), floor(server, room, "p2", 5)
    assert room.floor_from == 1
    send_from(server, room, "p1", {"t": "restart"})
    assert room.floor_from == 0


@pytest.mark.parametrize("fl", [None, 5, [], [1, 1], [1, "1", 1], [1, 1, 300], [True, 1, 1]])
def test_a_floor_whose_name_nobody_said(monkeypatch, fl):
    server, room = alone(monkeypatch)
    for cid, e in (("p1", 9), ("p2", 5)):
        back.event(server, room, cid, "worldchk", {"s": 1, "e": e, "sd": 1, **({} if fl is None else {"fl": fl})})
    assert not server.got(client(room, "p1"), "resync_req")
    assert room.referee.total.floors == 1 and room.referee.total.floors_alike == 0


@pytest.mark.parametrize("mode", ["log", "off"])
def test_no_floor_is_asked_for_where_it_only_judges_along(monkeypatch, mode):
    server, room = alone(monkeypatch, mode=mode)
    floor(server, room, "p1", 9), floor(server, room, "p2", 5)
    assert not server.got(client(room, "p1"), "resync_req")


def test_a_server_that_waits_in_the_camp_must_know_as_much(monkeypatch):
    """It would come back into a run that goes by the relay while it is away (`refv`)."""
    server, room = back.playing(monkeypatch, refv=2)
    back.out(server, room), back.at(server, room, "camp")
    assert server.sim_may_return(room)
    room.sim.referee_level = 1
    assert not server.sim_may_return(room)


@pytest.mark.parametrize("d", [
    {**chk(), "b": {"1": [300, 4, 4]}}, {**chk(), "b": {"1": [4, 4, -1]}}, {**chk(), "m": {"1": 2**40}},
    {**chk(), "w": {"1": [1e9, 0, 0, 0, 1, 0, 0, 1]}}, {**chk(), "w": {"1": ["1"] * 8}}, {**chk(), "b": {"7": [1, 1, 1]}},
    dict(chk(**dead(1)), c={"1": []}),
])
def test_whatever_a_stranger_sends_nobody_is_told_it(monkeypatch, d):
    """What makes no sense is not compared, let alone handed on as what is right."""
    server, room = alone(monkeypatch, players=3)
    for f in (120, 240):
        for cid in ("p1", "p2", "p3"):
            moves(server, room, cid, 1, f + 8)
        for cid in ("p1", "p2"):
            world(server, room, cid, dict(d, f=f))
        world(server, room, "p3", chk(f=f))
    assert room.referee is not None and room.referee.total.checks == 2
    assert not any(orders(server, room, cid) for cid in ("p1", "p2", "p3"))
