"""The relay between two players' games of which one puts the other right (dev130, relay 1.0.34):
in which rooms, what goes to whom, and what goes nowhere. The rules it follows are in
tests/test_referee_repairs.py, whole games in tests/test_players_repair.py.

Run:  python -m pytest tests/test_relay_repairs.py -q
"""

from __future__ import annotations

import inspect
import logging

import pytest

import test_late_inputs as late_inputs
import test_relay_decides as decides
import test_server_return as back
from test_referee import chk, dead
from test_referee_relay import moves, world
from test_relay_decides import checks, orders
from test_sim_server import client, send_from

srv = back.srv
CURSED = dict(c={"1": [1, 1, -1, 0, 0]})
ITEMS = dict(g=[3, 111, 0, 0, 4, 999, 0, 0, 60, 333])
SPELUNKERS = {"1": [1, 4, 4, 4, 0, -1, "0x1.8p+3", "0x1.9p+6"], "2": [0, 0]}


@pytest.fixture(autouse=True)
def everything_is_logged(caplog):
    caplog.set_level(logging.INFO)


def alone(monkeypatch, players=2, mode="repair", **more):
    return decides.alone(monkeypatch, players=players, mode=mode, **dict(dict(refv=3), **more))


def said(server, room, cid, slot=None):
    """What the relay has passed on to this game from other players' (from one of them)."""
    return [m for m in server.to(client(room, cid)) if m["t"] == "world" and m["slot"] > 0
            and m["d"]["k"] != "chk" and slot in (None, m["slot"])]


def nobody_heard(server, room):
    return not any(said(server, room, cid) for cid in room_of(room))


def room_of(room):
    return [c.client_id for c in room.clients.values()]


def want(to=1, n=1, f=130, s=1, **more):
    return {"k": "want", "s": s, "n": n, "f": f, "to": to, "r": "run", **more}


def have(to=2, n=1, f=130, s=1, p=SPELUNKERS, **more):
    d = {"k": "have", "s": s, "n": n, "f": f, "to": to, "p": p, "r": "run", **more}
    return {k: v for k, v in d.items() if v is not None}


def ask(to=2, g=3, s=1, f=60, b=tuple(range(32)), **more):
    return {"k": "ask", "s": s, "f": f, "g": g, "to": to, "b": list(b), "r": "run", **more}


def answer(to=1, g=3, s=1, f=60, p=(372, 1, 0, 5, 5, 0), **more):
    return {"k": "ans", "s": s, "f": f, "g": g, "to": to, "d": 16, "n": 1, "o": 0, "p": list(p), "r": "run", **more}


def mend(to=2, g=3, s=1, f=60, n=1, o=((1, 372, 0, 5, 5),), **more):
    return {"k": "mend", "s": s, "f": f, "g": g, "to": to, "n": n, "o": [list(v) for v in o], "r": "run", **more}


def lend(to=2, **more):
    return dict(mend(to=to, **more), k="lend")


# ------------------------------------------------------------------ in which rooms


def test_every_game_hears_that_they_put_each_other_right(monkeypatch):
    server, room = alone(monkeypatch)
    send_from(server, room, "p1", {"t": "restart"})
    for cid in ("p1", "p2"):
        start = decides.flags(server, room, cid)
        assert start["refv"] == 3 and start["host"] == 1
        assert [start[k] for k in back.FLAGS] == [1] * len(back.FLAGS)


@pytest.mark.parametrize("mode, theirs, level", [
    ("repair", 3, 3), ("repair", 2, 2), ("repair", 1, 1), ("repair", None, 0), ("repair", 9, 3),
    ("decide", 3, 2), ("log", 3, 1), ("off", 3, 0)])
def test_as_much_as_the_relay_was_told_and_the_least_of_them_knows(monkeypatch, mode, theirs, level):
    server, room = alone(monkeypatch, mode=mode, but={"p2": {"refv": theirs}})
    assert room.referee_level == level
    assert room.server_takes is room.server_world is (level == 3)
    checks(server, room, {}, dict(dead(1), **ITEMS))
    assert ([m["d"]["k"] for m in orders(server, room, "p2")] == ["take"]) is (level == 3)
    assert ([m["d"]["k"] for m in orders(server, room, "p1")] == ["apart"]) is (level == 3)
    if level:
        assert (room.referee.can_take, room.referee.can_mend) == (level == 3, level == 3)


def test_it_is_what_a_relay_does_when_nobody_says_otherwise():
    assert srv.ModdedOnlineServer().referee_mode == "repair"
    assert 'choices=REFEREE_MODES, default="repair"' in inspect.getsource(srv.main)


@pytest.mark.parametrize("lacks, kinds", [("takev", {"apart"}), ("worldv", {"take"})])
@pytest.mark.parametrize("who", ["p1", "p2"])
def test_a_game_that_wants_none_of_one_kind(monkeypatch, lacks, kinds, who):
    """A file like mo_notake.on on any one of them: the rest of it goes on."""
    server, room = alone(monkeypatch, but={who: {lacks: None}})
    assert room.referee_level == 3
    checks(server, room, {}, dict(dead(1), **ITEMS))
    assert {m["d"]["k"] for cid in ("p1", "p2") for m in orders(server, room, cid)} == kinds


def test_a_test_player_takes_and_gives_nothing(monkeypatch):
    """server/fake_player.py: it has no game, and says so. The others go on without its word."""
    server, room = alone(monkeypatch, players=3, but={"p3": {"refv": None, "noworld": 1}})
    assert room.referee.players == [1, 2] and room.server_takes and room.server_world
    checks(server, room, {}, dict(dead(1), **ITEMS))
    assert [m["d"]["from"] for m in orders(server, room, "p2")] == [1]
    assert [(m["d"]["of"], m["d"]["as"]) for m in orders(server, room, "p1")] == [([2], [])]
    assert not orders(server, room, "p3")
    world(server, room, "p3", want(to=1)), world(server, room, "p3", have(to=2)), world(server, room, "p3", mend(to=2))
    assert not said(server, room, "p1") and not said(server, room, "p2")


def test_not_while_a_servers_game_plays(monkeypatch):
    """What its game says of the world is the one word then, and players talk to it alone."""
    server, room = back.playing(monkeypatch, refv=3)
    server.sent.clear()
    checks(server, room, {}, dict(dead(1), **ITEMS))
    assert not orders(server, room, "p1") and not orders(server, room, "p2")
    for d in (want(to=1), have(to=1), answer(), mend(to=1), lend(to=1), ask(to=1)):
        world(server, room, "p2", d)
    assert not said(server, room, "p1")


def test_but_from_the_moment_it_steps_out(monkeypatch):
    server, room = back.playing(monkeypatch, refv=3)
    server.sent.clear()
    back.out(server, room)
    checks(server, room, {}, dict(dead(1), **ITEMS))
    assert [m["d"]["k"] for m in orders(server, room, "p2")] == ["take"]
    world(server, room, "p2", want())
    assert [m["d"]["k"] for m in said(server, room, "p1")] == ["want"]
    assert not said(server, room, "sim")


def test_a_server_that_waits_in_the_camp_must_know_as_much(monkeypatch):
    server, room = back.playing(monkeypatch, refv=3)
    back.out(server, room), back.at(server, room, "camp")
    assert server.sim_may_return(room)
    room.sim.referee_level = 2
    assert not server.sim_may_return(room)


# ------------------------------------------------------------------ spelunkers, from one to the other


def test_the_whole_of_it(monkeypatch, caplog):
    server, room = alone(monkeypatch, players=3)
    checks(server, room, {}, {}, dead(2))
    order, = orders(server, room, "p3")
    assert order == {"t": "world", "slot": 0, "epoch": room.input_epoch,
                     "d": {"k": "take", "s": 1, "f": 120, "to": [3], "from": 1}}
    world(server, room, "p3", want())
    assert said(server, room, "p1") == [{"t": "world", "slot": 3, "epoch": room.input_epoch, "d": want()}]
    world(server, room, "p1", have(to=3))
    assert said(server, room, "p3") == [{"t": "world", "slot": 1, "epoch": room.input_epoch, "d": have(to=3)}]
    assert not said(server, room, "p2") and not orders(server, room, "p1") + orders(server, room, "p2")
    assert "told slot 3 to take slot 1's spelunkers" in caplog.text
    assert "slot 3 takes the spelunkers of slot 1" in caplog.text


def test_who_asks_and_may_not_hears_so_at_once(monkeypatch):
    """It stands still until it hears something: here from the one it asked, by the relay's hand."""
    server, room = alone(monkeypatch)
    world(server, room, "p2", want(n=4))
    assert not said(server, room, "p1"), "nobody told it to"
    no, = said(server, room, "p2")
    assert no == {"t": "world", "slot": 1, "epoch": room.input_epoch,
                  "d": {"k": "have", "s": 1, "n": 4, "to": 2, "gone": 1, "r": "run"}}


@pytest.mark.parametrize("to", [3, 4])
def test_so_does_who_asks_one_that_is_not_there(monkeypatch, to):
    server, room = alone(monkeypatch, players=3)
    checks(server, room, {}, dead(1), {})
    send_from(server, room, "p3", {"t": "endrun"})
    world(server, room, "p2", want(to=to))
    assert [m["d"].get("gone") for m in said(server, room, "p2", slot=to)] == [1]
    assert not said(server, room, "p3") and not said(server, room, "p1")


def test_nobody_gives_what_nobody_asked_for(monkeypatch):
    server, room = alone(monkeypatch)
    world(server, room, "p1", have())
    checks(server, room, {}, dead(1))
    world(server, room, "p1", have())
    assert nobody_heard(server, room)
    world(server, room, "p2", want())
    world(server, room, "p1", have(n=2)), world(server, room, "p1", have(s=3))
    assert not said(server, room, "p2")
    world(server, room, "p1", have())
    assert len(said(server, room, "p2")) == 1


def test_everybody_dead_on_one_game_is_for_the_relay_alone(monkeypatch, caplog):
    server, room = alone(monkeypatch, players=3)
    for f in range(300, 360, 6):
        for cid in ("p1", "p2", "p3"):
            send_from(server, room, cid, {"t": "state", "d": {"s": 1, "f": f + 9, "i": [0], "epoch": room.input_epoch}})
        if f >= 318:
            world(server, room, "p2", {"k": "out", "s": 1, "f": 300, "r": "run"})
    assert nobody_heard(server, room)
    assert [m["d"] for m in orders(server, room, "p2")] == [{"k": "take", "s": 1, "f": 300, "to": [2], "from": 1}]
    assert "everybody is dead on slot 2 only: told slot 2 to take slot 1's spelunkers" in caplog.text


def test_the_frame_a_game_is_on_is_the_newest_it_sent_less_the_delay(monkeypatch):
    """An input goes out some frames before it is played, and several in one packet."""
    server, room = alone(monkeypatch)
    delay = room.input_delay
    send_from(server, room, "p1", {"t": "state", "d": {"s": 1, "f": 100, "i": [0, 0, 0], "epoch": room.input_epoch}})
    assert room.referee.at[1] == (1, 102 - delay)
    send_from(server, room, "p2", {"t": "state", "d": {"s": 1, "f": 1, "i": [0], "epoch": room.input_epoch}})
    assert room.referee.at[2] == (1, 0)


# ------------------------------------------------------------------ things, from one to the other


def test_things_the_whole_of_it(monkeypatch, caplog):
    server, room = alone(monkeypatch, players=3)
    checks(server, room, {}, {}, ITEMS)
    order, = orders(server, room, "p1")
    assert order["d"] == {"k": "apart", "s": 1, "f": 60, "g": 3, "to": 1, "of": [3], "as": [2]}
    assert not orders(server, room, "p2") and not orders(server, room, "p3")
    for cid, d, to in (("p1", ask(to=3), "p3"), ("p3", answer(), "p1"), ("p1", mend(to=3), "p3"),
                       ("p1", lend(to=3), "p3"), ("p3", mend(to=1, l=1), "p1")):
        server.sent.clear()
        world(server, room, cid, d)
        assert [m["d"] for m in said(server, room, to)] == [d], d["k"]
        assert sum(len(said(server, room, other)) for other in room_of(room)) == 1, "and nobody else"
    assert "slot 1 has 1 of the items put right on slot 3" in caplog.text


@pytest.mark.parametrize("cid, d", [
    ("p2", ask(to=3)), ("p2", mend(to=3)), ("p2", mend(to=1)), ("p3", mend(to=1)), ("p3", mend(to=1, l=1)),
    ("p3", lend(to=1)), ("p3", ask(to=1)), ("p1", ask(to=2)), ("p1", mend(to=2)), ("p1", ask(to=3, g=1)),
    ("p1", ask(to=3, s=3)), ("p1", ask(to=1)), ("p1", ask(to=4)), ("p2", answer(to=1)), ("p3", answer(to=2)),
], ids=lambda v: v if isinstance(v, str) else v["k"])
def test_things_from_nobody_who_was_not_named(monkeypatch, cid, d):
    server, room = alone(monkeypatch, players=3)
    checks(server, room, {}, {}, ITEMS)
    world(server, room, cid, d)
    assert nobody_heard(server, room)


# ------------------------------------------------------------------ what goes nowhere


@pytest.mark.parametrize("mode", list(srv.REFEREE_MODES))
@pytest.mark.parametrize("d", [
    {"k": "apart", "s": 1, "f": 60, "g": 3, "to": 2, "of": [1], "as": []},
    {"k": "take", "s": 1, "f": 120, "to": [2], "from": 1}, {"k": "take", "s": 1, "f": 120, "to": [2]},
    {"k": "put", "s": 1, "f": 120, "to": 2, "w": {}}, {"k": "sup", "s": 1, "f": 120, "to": [2], "p": {"1": [1, 1, 1]}},
    {"k": "gold", "s": 1, "f": 120, "to": 2, "m": {"1": 1}}], ids=lambda d: d["k"])
def test_the_relays_own_words_come_from_nobody_else(monkeypatch, mode, d):
    server, room = alone(monkeypatch, mode=mode)
    moves(server, room, "p1"), moves(server, room, "p2")
    for more in ({}, {"slot": 0}, {"r": "run"}):
        world(server, room, "p1", dict(d, **more))
    assert not [m for m in server.to(client(room, "p2")) if m["t"] == "world"]


def ready_for(server, room, d):
    """Everything has been said that this one follows from."""
    checks(server, room, {}, dict(dead(1), **ITEMS))
    if d["k"] == "have":
        world(server, room, "p2", want())
    if d.get("l"):
        world(server, room, "p1", lend())
    server.sent.clear()


GOOD = {
    "want": ("p2", want()), "have": ("p1", have()), "which frame": ("p1", have(p=None)),
    "gone": ("p1", have(p=None, f=None, gone=1)), "with a bag": ("p1", have(b=[[1, "0x1p+0", "0x1p+0", "0", "0", 4, 4]])),
    "ask": ("p1", ask()), "ans": ("p2", answer()), "has none": ("p2", answer(p=(), n=0)),
    "mend": ("p1", mend()), "lend": ("p1", lend()), "lent": ("p2", mend(to=1, l=1)),
}


@pytest.mark.parametrize("name", GOOD)
def test_what_the_games_write_goes_through(monkeypatch, name):
    cid, d = GOOD[name]
    server, room = alone(monkeypatch)
    ready_for(server, room, d)
    world(server, room, cid, d)
    assert [m["d"] for m in said(server, room, "p1" if cid == "p2" else "p2")] == [d]


def wrong(name):
    """The same message in shapes that no game writes."""
    d = GOOD[name][1]
    yield "a field more", dict(d, z=1)
    yield "another slot", dict(d, slot=0)
    for key in d.keys() - {"k", "r", "l", "gone"}:
        if not (name == "have" and key in ("p", "b") or name == "with a bag" and key == "b"):
            yield f"no {key}", {k: v for k, v in d.items() if k != key}
    for key in sorted(d.keys() & {"s", "f", "g", "n", "to", "d", "o", "gone", "l"}):
        for v in (-1, 1.0, "1", True, None, [1], {}, 2**40, 0) if not isinstance(d[key], list) else (1, "1", {}, None):
            if not (v == 0 and v is not True and type(v) is int and key in ("n", "o", "d") and d["k"] == "ans"):
                yield f"{key} = {v!r}", {**d, key: v}
    yield "r is a table", dict(d, r={"a": 1})
    yield "to nobody", dict(d, to=5)
    if d["k"] == "have":
        for p in ([], 1, {"5": [1, 2]}, {"1": []}, {"1": [1]}, {"1": [1] * 49}, {"1": [1, 1.5]}, {"1": [1, None]},
                  {"1": [1, [1]]}, {"1": [1, "x" * 33]}, {"1": [1, 2**33]}, {"1": {"1": 1}}):
            yield f"p = {str(p)[:30]}", dict(d, p=p)
        for b in ({}, [], [[1] * 6], [[1] * 8], [[1] * 7] * 9, [["1"] + [1] * 6], [[1] * 6 + [-1]], [[1] * 6 + [256]], 1):
            yield f"b = {str(b)[:30]}", dict(d, b=b, p=SPELUNKERS)
        yield "bags alone", {k: v for k, v in dict(d, b=[[1] * 7]).items() if k != "p"}
    if d["k"] == "ask":
        for b in ([1] * 31, [1] * 33, [], [1] * 31 + ["1"], [1.0] * 32, [2**33] * 32, {"1": 1}):
            yield f"b = {str(b)[:30]}", dict(d, b=b)
    if d["k"] == "ans":
        for p in ([1] * 5, [1] * 174, [1] * 5 + [None], [1] * 5 + [1.5], [[1] * 6], {"1": 1}, "111111"):
            yield f"p = {str(p)[:30]}", dict(d, p=p)
    if d["k"] in ("mend", "lend"):
        for o in ([], [[1] * 4], [[1] * 17], [[1] * 5] * 13, [[1] * 4 + ["1"]], [[1] * 4 + [1.5]], [1], [{}],
                  [[1] * 4 + [2**33]]):
            yield f"o = {str(o)[:30]}", dict(d, o=o)


@pytest.mark.parametrize("name", GOOD)
def test_and_nothing_else_does(monkeypatch, name):
    cid, good = GOOD[name]
    server, room = alone(monkeypatch)
    ready_for(server, room, good)
    tried = 0
    for what, d in wrong(name):
        world(server, room, cid, d)
        heard = [m for m in said(server, room, "p1") + said(server, room, "p2") if m["d"].get("gone") != 1 or name == "gone"]
        assert not heard, what
        tried += 1
    assert tried > 25 and room.referee is not None
    world(server, room, cid, good)
    assert [m["d"] for m in said(server, room, "p1" if cid == "p2" else "p2")] == [good], "and the next one is fine"


def test_a_shape_nobody_writes_is_not_answered_either(monkeypatch):
    server, room = alone(monkeypatch)
    for d in (want(to=9), want(n="1"), want(z=1), want(f=0)):
        world(server, room, "p2", d)
    assert nobody_heard(server, room)


@pytest.mark.parametrize("name", GOOD)
def test_nor_from_another_run_or_one_who_is_not_in_it(monkeypatch, name):
    cid, d = GOOD[name]
    server, room = alone(monkeypatch, players=3)
    checks(server, room, {}, dict(dead(1), **ITEMS), {})
    if d["k"] == "have":
        world(server, room, "p2", want())
    server.sent.clear()
    for epoch in (room.input_epoch - 1, None, "1"):
        send_from(server, room, cid, {"t": "world", "d": d, "epoch": epoch})
    send_from(server, room, cid, {"t": "world", "d": d})
    assert nobody_heard(server, room)
    send_from(server, room, cid, {"t": "endrun"})
    server.sent.clear()
    world(server, room, cid, d)
    assert nobody_heard(server, room)


# ------------------------------------------------------------------ whose packets have stopped


class Play(late_inputs.Play):
    """Three players, and each one's packets are the test's to send."""

    def __init__(self, monkeypatch, players=3, delay=4):
        self.server, self.room = alone(monkeypatch, players=players)
        self.room.input_delay = delay
        self.D, self.n, self.s = delay, {}, 1
        for c in self.room.players():
            c.ping_ms = 40
        self.wait(1000)

    def absent(self):
        return self.server.absent(self.room)


def test_who_is_not_there(monkeypatch):
    p = Play(monkeypatch)
    p.both(60, who=("p1", "p2", "p3"))
    assert p.absent() == set()
    p.both(6, 60, who=("p2", "p3"))
    assert p.absent() == set(), "a tenth of a second is nothing"
    p.both(60, 66, who=("p2", "p3"))
    assert p.absent() == {1}
    p.say("p1", 70)
    assert p.absent() == {1}, "back, and still far behind"
    for f in range(71, 126):
        p.say("p1", f)
    assert p.absent() == set()


def test_one_that_is_a_little_late_all_the_time_is_there(monkeypatch):
    p = Play(monkeypatch)
    p.both(60, who=("p1", "p2", "p3"))
    p.both(20, 60, who=("p2", "p3"))
    for f in range(80, 400):
        for cid in ("p2", "p3"):
            p.say(cid, f)
        p.say("p1", f - 12)
        p.wait(17)
    assert p.absent() == set()


@pytest.mark.parametrize("gone, giver", [(None, 1), ("p1", 2)])
def test_nobody_is_sent_to_one_that_is_not_there(monkeypatch, gone, giver):
    """The report of the one whose line went came before that."""
    p = Play(monkeypatch)
    p.both(121, who=("p1", "p2", "p3"))
    for cid in ("p1", "p2"):
        world(p.server, p.room, cid, chk())
    p.both(60, 121, who=[cid for cid in ("p1", "p2", "p3") if cid != gone])
    world(p.server, p.room, "p3", chk(**dead(1)))
    assert [m["d"]["from"] for m in orders(p.server, p.room, "p3")] == [giver]


def test_nor_is_who_asks_one_that_has_gone_since(monkeypatch):
    p = Play(monkeypatch)
    p.both(121, who=("p1", "p2", "p3"))
    for cid, more in (("p1", {}), ("p2", {}), ("p3", dead(1))):
        world(p.server, p.room, cid, chk(**more))
    assert orders(p.server, p.room, "p3")[0]["d"]["from"] == 1
    p.both(60, 121, who=("p2", "p3"))
    world(p.server, p.room, "p3", want(f=190))
    assert not said(p.server, p.room, "p1")
    assert [(m["slot"], m["d"]["gone"]) for m in said(p.server, p.room, "p3")] == [(1, 1)]


# ------------------------------------------------------------------ when it does not help


@pytest.mark.parametrize("auto", [1, None])
def test_after_three_in_vain_the_floor_starts_again_where_all_want_that(monkeypatch, auto):
    server, room = alone(monkeypatch)
    for cid in ("p1", "p2"):
        decides.floor(server, room, cid, 5)
    more = {} if auto is None else dict(auto=auto)
    for n in range(1, 5):
        assert not server.got(client(room, "p1"), "resync_req")
        checks(server, room, more, dict(dead(1), **more), f=120 * n)
        if n < 4:
            world(server, room, "p2", want(n=n, f=120 * n + 10))
            world(server, room, "p1", have(n=n, f=120 * n + 10))
    assert len(orders(server, room, "p2")) == 3, "and is not told a fourth time"
    asked = server.got(client(room, "p1"), "resync_req")
    assert asked == ([] if auto is None else [{"regen": 1, "w": 1, "l": 1, "t": 1, "by": 1}])
    assert room.floor_from == (0 if auto is None else 1)


def test_a_referee_that_fails_stops_no_run(monkeypatch, caplog):
    """Whoever waits for spelunkers hears that there are none, and everybody plays on."""
    server, room = alone(monkeypatch)
    monkeypatch.setattr(srv.referees.Referee, "between", lambda *a: 1 / 0)
    for n in (1, 2, 3):
        server.sent.clear()
        checks(server, room, {}, dead(1), f=120 * n)
        assert len([d for d in orders(server, room, "p2") if d["d"]["k"] == "take"]) == 1, "by a new one"
        world(server, room, "p2", want(n=n, f=120 * n + 10))
        assert [m["d"]["gone"] for m in said(server, room, "p2")] == [1]
    assert caplog.text.count("the referee failed at") == 3 and room.referee is None
    server.sent.clear()
    checks(server, room, {}, dead(1), f=480)
    assert len([m for m in server.to(client(room, "p2")) if m["t"] == "world" and m["d"]["k"] == "chk"]) == 1
    assert not orders(server, room, "p2")
    world(server, room, "p1", have())
    assert not said(server, room, "p2")
