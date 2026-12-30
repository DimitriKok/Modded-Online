"""What the relay does with its referee (dev128): who can say what it needs, what of that goes on
to other games (nothing), and that no fault of it or in what a stranger sends disturbs a run.

Run:  python -m pytest tests/test_referee_relay.py -q
"""

from __future__ import annotations

import logging
import pathlib
import subprocess
import sys

import pytest

import test_server_return as back
from test_referee import chk, dead
from test_sim_server import client, send_from

srv = back.srv
PACK = back.relay.srv.__file__


def playing(monkeypatch, players=2, mode="log", **caps):
    monkeypatch.setattr(back.Relay, "referee_mode", mode, raising=False)
    kept = srv.ModdedOnlineServer.__init__

    def init(self, *a, **k):
        kept(self, *a, **dict(k, referee=mode))
    monkeypatch.setattr(srv.ModdedOnlineServer, "__init__", init)
    server, room = back.playing(monkeypatch, players=players, **dict({"refv": 1}, **caps))
    server.sent.clear()
    return server, room


def everybody(room):
    return [c for c in room.clients.values()]


def world(server, room, cid, d, epoch=None):
    send_from(server, room, cid, {"t": "world", "d": d, "epoch": room.input_epoch if epoch is None else epoch})


def moves(server, room, cid, s=1, f=9000):
    """An input for a frame: that is how the relay knows where a game is."""
    send_from(server, room, cid, {"t": "state", "d": {"s": s, "f": f, "i": [0], "epoch": room.input_epoch}})


def view(**more):
    v = {"w": 1, "l": 2, "t": 1, "a": 11, "b": -22, "o": [1, 1, 1],
         "kit": {"1": [4, 4, 4, 0], "2": [4, 3, 2, 0]},
         "gear": {str(i): [0, 0, 0, 0, -1, False, False, 0] + [0] * 30 for i in (1, 2)}}
    v.update(more)
    return {k: x for k, x in v.items() if x is not None}


def ready(server, room, cid, s=2, v=None, **more):
    p = {"k": 1, "e": room.input_epoch, "s": s, **more}
    if v is not None:
        p["v"] = v
    back.event(server, room, cid, "tready", p)


def go(server, room, s=2, **more):
    back.event(server, room, "sim", "floor_go", {"k": 1, "e": room.input_epoch, "s": s,
                                                 **{k: x for k, x in view().items() if k != "o"}, **more})


def troubled(room, slot, s, f):
    rules = room.referee.rules
    return rules.troubled(slot, rules.time(s, f))


def said(caplog):
    return [r.getMessage() for r in caplog.records if " referee: " in r.getMessage()]


@pytest.fixture(autouse=True)
def everything_is_logged(caplog):
    caplog.set_level(logging.INFO)


# ------------------------------------------------------------------ who can


def test_a_run_has_one_where_every_game_can_say_what_it_needs(monkeypatch):
    server, room = back.playing(monkeypatch, refv=1)
    assert room.referee is not None and room.referee.players == [1, 2]
    for cid in ("p1", "p2", "sim"):
        start, = server.got(client(room, cid), "run_start")
        assert start["refv"] == 1


@pytest.mark.parametrize("who", ["p2", "sim"])
def test_not_with_one_that_does_not_know_of_it(monkeypatch, who):
    kept = back.hello
    monkeypatch.setattr(back, "hello", lambda t, cid, port, **k: kept(
        t, cid, port, **{**k, **({"refv": 0} if cid == who else {})}))
    server, room = back.playing(monkeypatch, refv=1)
    assert room.referee is None
    start, = server.got(client(room, "p1"), "run_start")
    assert "refv" not in start


def test_a_room_without_a_server_has_one_as_well(monkeypatch):
    server = back.Relay(monkeypatch)
    server.on_create(back.hello("create", "p1", 201, inputv=1, refv=1), back.addr(201))
    room = next(iter(server.rooms.values()))
    server.on_join(back.hello("join", "p2", 202, room=room.code, inputv=1, refv=1), back.addr(202))
    back.relay.start(server, room)
    assert room.referee is not None and room.referee.rules.host == 1


def test_switched_off_there_is_none(monkeypatch):
    server, room = playing(monkeypatch, mode="off")
    assert room.referee is None
    world(server, room, "p1", chk()), world(server, room, "p2", chk())
    assert len([m for m in server.to(client(room, "p2")) if m["t"] == "world"]) == 1


def test_each_run_has_its_own(monkeypatch, caplog):
    server, room = playing(monkeypatch)
    first = room.referee
    moves(server, room, "p1"), moves(server, room, "p2")
    world(server, room, "p1", chk()), world(server, room, "p2", chk())
    send_from(server, room, "p1", {"t": "restart"})
    assert room.referee is not first and room.referee is not None
    assert "the whole run: 1 of 1 checks alike" in said(caplog)[-1]
    assert room.referee.total.checks == 0


def test_a_check_of_the_run_before_is_not_this_ones(monkeypatch):
    server, room = playing(monkeypatch)
    epoch = room.input_epoch
    send_from(server, room, "p1", {"t": "restart"})
    world(server, room, "p1", chk(), epoch=epoch), world(server, room, "p2", chk(), epoch=epoch)
    assert not room.referee.checks


# ------------------------------------------------------------------ checks


def test_checks_are_judged_and_go_on_to_the_others_as_before(monkeypatch, caplog):
    server, room = playing(monkeypatch)
    moves(server, room, "p1"), moves(server, room, "p2")
    server.sent.clear()
    mine = chk(m={"1": 500})
    world(server, room, "p1", mine), world(server, room, "p2", chk())
    for cid, other, slot in (("p1", chk(), 2), ("p2", mine, 1)):
        got = [m for m in server.to(client(room, cid)) if m["t"] == "world"]
        assert got == [{"t": "world", "slot": slot, "d": other, "epoch": room.input_epoch}]
    assert len([m for m in server.to(room.sim) if m["t"] == "world"]) == 2
    line, = said(caplog)
    assert line == (f"room {room.code} referee: at 1:120 the games differ: p1 gold 500 on slot 1, 0 on slot 2: 500"
                    " (even: the room host's)")


def test_the_servers_own_check_goes_to_nobody(monkeypatch, caplog):
    server, room = playing(monkeypatch)
    moves(server, room, "p1"), moves(server, room, "p2")
    server.sent.clear()
    world(server, room, "sim", chk())
    assert not [m for _, m in server.sent if m["t"] == "world"]
    world(server, room, "p1", chk()), world(server, room, "p2", chk())
    assert (room.referee.total.server, room.referee.total.server_alike) == (1, 1)


def test_nor_does_that_of_one_that_is_out(monkeypatch):
    server, room = playing(monkeypatch)
    back.out(server, room)
    server.sent.clear()
    world(server, room, "sim", chk())
    assert not [m for _, m in server.sent if m["t"] == "world"] and not room.referee.checks


@pytest.mark.parametrize("mode", ["log", "off"])
def test_what_the_servers_game_says_goes_out_as_before(monkeypatch, mode):
    server, room = playing(monkeypatch, mode=mode)
    sup = {"k": "sup", "s": 1, "f": 120, "to": [2], "p": {"1": [1, 2, 0]}, "r": 7}
    world(server, room, "sim", sup)
    for cid in ("p1", "p2"):
        assert [m["d"] for m in server.to(client(room, cid)) if m["t"] == "world"] == [sup]
    if mode == "log":
        assert room.referee.total.told == {"sup": 1}
        assert not troubled(room, 2, 1, 240), "it says what it would say without that game"


# ------------------------------------------------------------------ doors


def test_a_view_is_for_the_relay_alone(monkeypatch, caplog):
    server, room = playing(monkeypatch)
    moves(server, room, "p1", 2, 5), moves(server, room, "p2", 2, 5)
    server.sent.clear()
    ready(server, room, "p1", v=view()), ready(server, room, "p2", v=view(b=5))
    for c in everybody(room):
        for p in server.got(c, "tready"):
            assert set(p) == {"k", "e", "s"}
    assert len(server.got(room.sim, "tready")) == 2
    go(server, room)
    assert "v" not in str(server.got(client(room, "p1"), "floor_go")[0].keys())
    line, = said(caplog)
    assert "the door to 1-2 (screen 2): seed b:ffffffffffffffea on slot 1, b:5 on slot 2:" in line
    assert room.referee.total.server_doors_alike == 1


@pytest.mark.parametrize("bad", [
    5, "x", [], {}, view(w=0), view(w=256), view(l="2"), view(a=2**63), view(a=1.5), view(t=None), view(kit=5),
    view(kit={"9": [1, 1, 1, 1]}), view(kit={"1": [1, 1, 1]}), view(kit={"1": [True, 1, 1, 1]}), view(gear=5),
    view(gear={"1": [0] * 38}), view(gear={"3": [0, 0, 0, 0, -1, False, False, 0] + [0] * 30}), view(more=1),
    view(kit=[]), None, view(tt=-1), view(tt="9"), view(tt=2**32), view(tt=True), view(tt=1.5), view(tt=[9]),
])
def test_a_view_that_makes_no_sense_costs_nobody_the_door(monkeypatch, bad):
    server, room = playing(monkeypatch)
    moves(server, room, "p1", 2, 5), moves(server, room, "p2", 2, 5)
    ready(server, room, "p1", v=bad), ready(server, room, "p2", v=view())
    assert 1 not in room.referee.views.get(2, {}) and 2 in room.referee.views[2]
    go(server, room)
    assert len(server.got(client(room, "p2"), "floor_go")) == 1


@pytest.mark.parametrize("servers, alike", [(900, 1), (880, 0)])
def test_the_servers_word_about_the_runs_time_is_compared(monkeypatch, caplog, servers, alike):
    server, room = playing(monkeypatch)
    moves(server, room, "p1", 2, 5), moves(server, room, "p2", 2, 5)
    ready(server, room, "p1", v=view(tt=900)), ready(server, room, "p2", v=view(tt=900))
    go(server, room, tt=servers)
    assert room.referee.total.server_doors_alike == alike
    assert ("decided otherwise on the run's time" in " ".join(said(caplog))) == (not alike)


@pytest.mark.parametrize("time", [0, 565, 2**32 - 1])
def test_the_runs_time_in_a_view(monkeypatch, time):
    """...is heard, and stays with the relay like the rest of it. The server's game says it in its word, and that goes to everybody."""
    server, room = playing(monkeypatch)
    moves(server, room, "p1", 2, 5), moves(server, room, "p2", 2, 5)
    server.sent.clear()
    ready(server, room, "p1", v=view(tt=time)), ready(server, room, "p2", v=view())
    assert [room.referee.views[2][slot].time for slot in (1, 2)] == [time, None]
    assert not [p for c in everybody(room) for p in server.got(c, "tready") if "tt" in str(p)]
    go(server, room, tt=time)
    for cid in ("p1", "p2"):
        assert [p["tt"] for p in server.got(client(room, cid), "floor_go")] == [time]


def test_a_view_of_somewhere_else(monkeypatch, caplog):
    """The end of the game, or the camp: `n` is the screen, and there is nothing more to say."""
    server, room = playing(monkeypatch)
    moves(server, room, "p1", 2, 5), moves(server, room, "p2", 2, 5)
    for bad in ({"n": 256}, {"n": "16"}, {"n": True}, {"n": 16, "w": 1}, {"n": 16, "kit": {}}):
        ready(server, room, "p1", v=bad)
    assert not room.referee.views
    for cid in ("p1", "p2"):
        ready(server, room, cid, v={"n": 16, "o": [7, 4, 11]})
    back.event(server, room, "sim", "floor_go", {"k": 1, "e": room.input_epoch, "s": 2, "skip": 1})
    total = room.referee.total
    assert (total.doors, total.doors_alike, total.server_doors, total.server_doors_alike) == (1, 1, 1, 1)
    assert not said(caplog)


def test_a_skip_where_the_players_leave_for_a_level(monkeypatch, caplog):
    server, room = playing(monkeypatch)
    moves(server, room, "p1", 2, 5), moves(server, room, "p2", 2, 5)
    ready(server, room, "p1", v=view()), ready(server, room, "p2", v=view())
    back.event(server, room, "sim", "floor_go", {"k": 1, "e": room.input_epoch, "s": 2, "skip": 1})
    assert "the server's game decided otherwise on the destination" in said(caplog)[0]


def test_nor_does_a_view_of_the_run_before_go_to_anybody(monkeypatch):
    """A tready that was lost comes again when the next run has begun, one without the server's
    game at the doors. Such a run hands any tready on as it is."""
    server, room = playing(monkeypatch, backv=0)
    epoch = room.input_epoch
    back.out(server, room)
    back.at(server, room, "other")
    server.later(room, 4)
    send_from(server, room, "p1", {"t": "restart", "n": "x", "from": "level"})
    assert not room.server_floors and room.input_epoch != epoch
    server.sent.clear()
    back.event(server, room, "p2", "tready", {"k": 1, "e": epoch, "s": 2, "v": view()}, epoch=epoch)
    got, = server.got(client(room, "p1"), "tready")
    assert got == {"k": 1, "e": epoch, "s": 2}


def test_an_unknown_key_is_still_refused(monkeypatch):
    server, room = playing(monkeypatch)
    ready(server, room, "p1", v=view(), z=1)
    assert client(room, "p1").ready_screen == 0


def test_a_view_without_o(monkeypatch):
    server, room = playing(monkeypatch)
    moves(server, room, "p1", 2, 5)
    for n, o in enumerate((None, 5, [1], [1, 2, 3, 4], [1, 2, "x"], [1, 2, 300], [1, 2, True])):
        ready(server, room, "p1", v=view(o=o))
        assert room.referee.views[2].pop(1).origin is None, (n, o)


def test_a_repeated_word_is_one(monkeypatch):
    server, room = playing(monkeypatch)
    moves(server, room, "p1", 2, 5), moves(server, room, "p2", 2, 5)
    for n in range(3):
        ready(server, room, "p1", v=view(b=n))
    ready(server, room, "p2", v=view(b=0))
    go(server, room)
    assert room.referee.total.doors_alike == 1


# ------------------------------------------------------------------ floors, dropouts, departures


def test_floors(monkeypatch, caplog):
    server, room = playing(monkeypatch)
    for cid, e in (("p1", 5), ("sim", 5), ("p2", 6)):
        back.event(server, room, cid, "worldchk", {"s": 1, "e": e, "sd": 1})
    assert "screen 1 came out differently: floor 5 on slot 1, 6 on slot 2: 5" in said(caplog)[0]
    for c in everybody(room):
        assert len(server.got(c, "worldchk")) == 3, "and everybody is sent them as before"


def test_a_floor_of_the_run_before(monkeypatch):
    server, room = playing(monkeypatch)
    back.event(server, room, "p1", "worldchk", {"s": 1, "e": 5}, epoch=0)
    assert not room.referee.floors


def test_a_floor_sent_again(monkeypatch):
    """The world host's `floor_warp` says which number that floor gets, nine further on."""
    server, room = playing(monkeypatch)
    moves(server, room, "p1", 3, 50), moves(server, room, "p2", 3, 50)
    back.event(server, room, "p1", "floor_warp", {"w": 1, "l": 2, "t": 1, "q": 11})
    back.event(server, room, "p1", "worldchk", {"s": 12, "e": 5})
    assert not room.referee.floors, "only the world host's word counts"
    back.event(server, room, "sim", "floor_warp", {"w": 1, "l": 2, "t": 1, "q": 11})
    back.event(server, room, "p1", "worldchk", {"s": 12, "e": 5})
    back.event(server, room, "p2", "worldchk", {"s": 12, "e": 5})
    assert (room.referee.total.floors_alike, room.referee.total.again) == (1, 1)


def test_who_leaves_is_waited_for_no_longer(monkeypatch):
    server, room = playing(monkeypatch, players=3)
    for cid in ("p1", "p2", "p3"):
        moves(server, room, cid)
    world(server, room, "p1", chk()), world(server, room, "p2", chk())
    assert room.referee.total.checks == 0
    send_from(server, room, "p3", {"t": "leave"})
    assert room.referee.players == [1, 2] and room.referee.total.checks == 1


def test_a_late_player_counts_as_one_with_a_dropout(monkeypatch):
    """The relay decides the frames of one whose packets stopped (tests/test_late_inputs.py)."""
    from test_late_inputs import Play
    p = Play(monkeypatch, refv=1)
    p.both(60)
    p.alone("p1", 40, 60)
    assert p.decided()
    assert troubled(p.room, 2, 1, 120) and not troubled(p.room, 1, 1, 120)
    assert p.room.referee.total.dropouts == 1
    for f in range(100, 220):
        p.both(1, f, known=f + p.D + 5)  # heard again, and it has every answer
    assert not p.late().open and p.room.referee.total.dropouts == 1
    p.alone("p1", 40, 220)
    assert p.room.referee.total.dropouts == 2, "another one on the same floor"


def test_who_has_left_the_floor_has_not_dropped_out(monkeypatch):
    """The relay fills in what somebody still there lacks of their last frames (test_late_inputs.py).
    That happens on a perfect line as well."""
    from test_late_inputs import Play
    p = Play(monkeypatch, refv=1)
    p.both(60)
    p.say("p2", 3, s=2)
    p.alone("p1", 10, 60)
    assert p.decided(), "it did fill in"
    assert p.room.referee.total.dropouts == 0 and not p.room.referee.rules.trouble


def test_the_end_of_a_run_is_summed_up_once(monkeypatch, caplog):
    server, room = playing(monkeypatch)
    moves(server, room, "p1"), moves(server, room, "p2")
    world(server, room, "p1", chk()), world(server, room, "p2", chk())
    for cid in ("p1", "p2"):
        send_from(server, room, cid, {"t": "endrun"})
    server.later(room, 1)
    assert room.referee is None
    assert len([line for line in said(caplog) if "the whole run" in line]) == 1


@pytest.mark.parametrize("public", [False, True])
@pytest.mark.parametrize("first", ["p1", "p2"])
def test_and_when_everybody_leaves_by_the_menu(monkeypatch, caplog, first, public):
    """Without a server's game in it the room is gone at once with its host or its last player."""
    server = back.Relay(monkeypatch)
    server.on_create(back.hello("create", "p1", 201, inputv=1, refv=1), back.addr(201))
    room = next(iter(server.rooms.values()))
    server.on_join(back.hello("join", "p2", 202, room=room.code, inputv=1, refv=1), back.addr(202))
    room.public = public
    back.relay.start(server, room)
    moves(server, room, "p1"), moves(server, room, "p2")
    world(server, room, "p1", chk()), world(server, room, "p2", chk())
    for cid in (first, "p2" if first == "p1" else "p1"):
        if cid in room.clients:
            send_from(server, room, cid, {"t": "leave"})
    assert room.code not in server.rooms
    assert len([line for line in said(caplog) if "the whole run: 1 of 1 checks alike" in line]) == 1


# ------------------------------------------------------------------ nothing of it can hurt a run


def test_a_fault_in_it_switches_it_off_and_nothing_else(monkeypatch, caplog):
    server, room = playing(monkeypatch)
    moves(server, room, "p1"), moves(server, room, "p2")
    monkeypatch.setattr(srv.referees, "judge", lambda *a: 1 / 0)
    server.sent.clear()
    for f in (120, 240, 360):
        moves(server, room, "p1", 1, f + 8), moves(server, room, "p2", 1, f + 8)
        assert room.referee is not None
        world(server, room, "p1", chk(f=f)), world(server, room, "p2", chk(f=f))
    assert room.referee is None, "it had three tries"
    assert any("the referee failed at 'report'" in r.getMessage() for r in caplog.records)
    assert len([m for m in server.to(client(room, "p1")) if m["t"] == "world"]) == 3
    world(server, room, "p1", chk(f=480))
    ready(server, room, "p1", v=view()), ready(server, room, "p2")
    go(server, room)
    assert all("v" not in p for p in server.got(room.sim, "tready"))
    assert server.got(client(room, "p1"), "floor_go")


@pytest.mark.parametrize("d", [
    {}, {"k": "chk"}, {"k": "chk", "s": 1}, {"k": "chk", "s": [], "f": {}, "h": None}, {"k": ["chk"]},
    {**chk(), "b": 5, "m": 5, "w": 5, "c": 5, "g": 5}, {**chk(), "w": {"1": [None] * 8}},
    {**chk(), "s": 10**400}, {**chk(), "f": -(10**400)}, dict(chk(**dead(1)), c={"1": []}),
])
def test_whatever_a_stranger_sends(monkeypatch, d):
    server, room = playing(monkeypatch)
    moves(server, room, "p1"), moves(server, room, "p2")
    world(server, room, "p1", d), world(server, room, "p2", chk())
    assert room.referee is not None, "it did not fail"


def test_without_the_file_the_relay_runs_and_says_so(tmp_path):
    """Somebody did not copy referee.py to the other machine."""
    for name in ("server.py", "intake.py"):
        (tmp_path / name).write_text((pathlib.Path(PACK).parent / name).read_text(encoding="utf-8"), encoding="utf-8")
    out = subprocess.run([sys.executable, "-c", "import server as s; r = s.ModdedOnlineServer();"
                          "print(s.referees is None, r.referee_mode)"], cwd=tmp_path, capture_output=True, text=True,
                         timeout=60)
    assert out.stdout.split() == ["True", "off"], out.stderr
