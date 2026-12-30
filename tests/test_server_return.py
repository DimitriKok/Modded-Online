"""The simulation server comes back into a run it is out of (dev125): the relay's half.

Until dev125 a server that stepped out, or whose game died, was out until the next run
from the camp. A game started again even found its room taken and opened another one.

  * It keeps an id, so the relay gives a game started again its room back.
  * In the camp, out of a run, it is brought in at a later floor: the world host, a player,
    is asked for the run (`sim_ask`) and sends it from its next load (`simrun`), for the
    server alone.
  * Until its floor has come out right it is nobody's reference. Then `sim_in` makes it the
    world host again, and if not, the players never hear of it.

Run:  python -m pytest tests/test_server_return.py -q
"""

from __future__ import annotations

import pytest

import test_sim_server as relay
from test_sim_server import addr, client, hello, send_from

srv = relay.srv
CAPS = dict(inputv=1, floorv=1, gearv=1, supplyv=1, healthv=1, goldv=1, takev=2, worldv=2, dicev=1, backv=1,
            coverv=1)
FLAGS = ("floorv", "gearv", "supplyv", "healthv", "goldv", "dicev", "takev", "worldv", "coverv")


class Relay(relay.Recorder):
    """The real relay on a clock of the test's own. Every game acknowledges what it gets."""

    def __init__(self, monkeypatch):
        super().__init__()
        self.clock = 1000.0
        monkeypatch.setattr(srv, "now", lambda: self.clock)

    def later(self, room, seconds, quiet=()):
        """Time goes by in small steps, with everyone but `quiet` heard from."""
        end = self.clock + seconds
        while self.clock < end:
            self.clock += 0.25
            for cid, c in list(room.clients.items()):
                if cid not in quiet:
                    send_from(self, room, cid, {"t": "ack", "seq": room.event_seq})
            self.tick_room(room)

    def got(self, c, kind):
        """Each event of a kind once, however often it was sent again."""
        seen = {m["seq"]: m for m in self.to(c) if m.get("t") == "event" and m.get("k") == kind}
        return [seen[n]["p"] for n in sorted(seen)]


def event(server, room, cid, kind, payload=None, epoch=None):
    c = client(room, cid)
    send_from(server, room, cid, {"t": "event", "k": kind, "p": payload or {}, "cseq": c.next_client_seq,
                                  "epoch": room.input_epoch if epoch is None else epoch})


def at(server, room, where, **more):
    send_from(server, room, "sim", dict({"t": "at", "w": where}, **more))


def playing(monkeypatch, players=2, code=None, **caps):
    """A run in progress from the camp, the server hosting it."""
    server = Relay(monkeypatch)
    more = dict(CAPS, **caps)
    first = dict(more, sim=1, h="one")
    if code:
        first["code"] = code
    server.on_create(hello("create", "sim", 200, **first), addr(200))
    room = next(iter(server.rooms.values()))
    for n in range(1, players + 1):
        server.on_join(hello("join", f"p{n}", 200 + n, room=room.code, h=f"p{n}", **more), addr(200 + n))
    at(server, room, "camp")
    relay.start(server, room)
    at(server, room, "level")
    assert room.sim_in_run
    return server, room


def out(server, room):
    send_from(server, room, "sim", {"t": "resign", "why": "a test"})
    assert not room.sim_in_run and room.run_host_slot == 1


def wiped(server, room):
    """Everybody died, on every player's game, and one of them presses Quick Restart there."""
    for c in [c for c in room.in_run() if not c.sim]:
        send_from(server, room, c.client_id, {"t": "endrun", "e": room.input_epoch, "s": 1, "f": 100})
    send_from(server, room, "p1", {"t": "restart", "n": "r1", "from": "death"})


def the_run(room, **more):
    return dict(dict(n=room.back["n"], s=4, ord=1, w=1, l=2, t=1, a=11, b=-22,
                     st={"m": [1, 2]}, gen={"m": [3]}, mod={"some.mod": "return 1"}, dk=[]), **more)


def trying(server, room):
    """Out, in the camp, and the run has come."""
    out(server, room)
    at(server, room, "camp")
    server.later(room, 0.25)
    event(server, room, "p1", "simrun", the_run(room))
    assert room.back is not None and room.back["seen"] is not None
    return room.back["n"]


# --------------------------------------------------------- its room, after a restart


def start_again(server, port=300, h="two", **more):
    caps = dict(CAPS, sim=1, h=h)
    caps.update(more)
    server.on_create(hello("create", "sim", port, **caps), addr(port))


def joined(server, port):
    return [m for a, m in server.sent if a == addr(port) and m.get("t") == "joined"]


def test_a_server_game_started_again_gets_its_room_back(monkeypatch):
    server, room = playing(monkeypatch)
    # its game died; the players play on, and after a while the relay forgets it
    server.later(room, 20, quiet=("sim",))
    assert room.sim is None and room.run_host_slot == 1
    start_again(server)
    assert list(server.rooms) == [room.code], "a second room for the same server"
    sim = room.sim
    assert sim is not None and sim.slot == srv.SIM_SLOT
    reply = joined(server, 300)[-1]
    assert reply["room"] == room.code and reply["slot"] == srv.SIM_SLOT
    assert reply["base"] == room.event_seq > 0, "it must not wait for events from before its time"
    assert room.started and not room.sim_in_run and sim.left_run and not sim.late_pending
    assert room.run_host_slot == 1, "it is nobody's reference yet"


def test_started_again_before_the_relay_has_missed_it(monkeypatch):
    server, room = playing(monkeypatch)
    send_from(server, room, "sim", {"t": "loading"})  # a minute of grace
    server.later(room, 4, quiet=("sim",))
    assert room.sim_in_run
    start_again(server)
    assert room.sim.hello == "two" and not room.sim_in_run and room.run_host_slot == 1
    assert [e["host"] for e in server.got(client(room, "p2"), "sim_out")] == [1]
    assert joined(server, 300)[-1]["base"] == room.event_seq


def test_its_reliable_channel_starts_afresh_both_ways(monkeypatch):
    server, room = playing(monkeypatch)
    for _ in range(3):
        event(server, room, "sim", "saveask")
    server.later(room, 20, quiet=("sim",))
    start_again(server)
    before = room.event_seq
    send_from(server, room, "sim", {"t": "event", "k": "saveask", "p": {}, "cseq": 1, "epoch": None})
    assert room.event_seq == before + 1
    base = joined(server, 300)[-1]["base"]
    seqs = [m["seq"] for a, m in server.sent if a == addr(300) and m.get("t") == "event"]
    assert seqs and min(seqs) == base + 1, "the first one it hears is the one after its baseline"


def test_the_same_hello_twice_changes_nothing(monkeypatch):
    server, room = playing(monkeypatch)
    server.later(room, 20, quiet=("sim",))
    start_again(server)
    base = joined(server, 300)[-1]["base"]
    event(server, room, "p1", "petstyle", {"p": 1})
    event(server, room, "sim", "saveask")
    sim, acked, expects = room.sim, room.sim.acked_up_to, room.sim.next_client_seq
    start_again(server)  # its first answer was lost, or the datagram came twice
    assert room.sim is sim and joined(server, 300)[-1]["base"] == base
    assert (sim.acked_up_to, sim.next_client_seq) == (acked, expects)


def test_the_first_hello_of_a_room_may_come_twice(monkeypatch):
    server = Relay(monkeypatch)
    for _ in range(2):
        start_again(server, port=200, h="one")
    assert len(server.rooms) == 1 and [m["base"] for m in joined(server, 200)] == [0, 0]


def test_a_fixed_code_is_its_own_again(monkeypatch):
    server, room = playing(monkeypatch, code="SPEL")
    server.later(room, 20, quiet=("sim",))
    start_again(server, code="SPEL")
    assert joined(server, 300)[-1]["room"] == "SPEL" and list(server.rooms) == ["SPEL"]
    # anybody else's is still taken
    server.on_create(hello("create", "other", 400, **dict(CAPS, sim=1, h="x", code="SPEL")), addr(400))
    assert [m["err"] for a, m in server.sent if a == addr(400) and m["t"] == "error"] == ["code_taken"]


def test_two_games_with_one_id_do_not_take_the_room_from_each_other(monkeypatch):
    server, room = playing(monkeypatch)
    server.later(room, 1)
    start_again(server)  # a copied folder: the first one is still there
    assert room.sim.hello == "one" and room.sim_in_run
    assert [m["err"] for a, m in server.sent if a == addr(300)] == ["sim_in_use"]


def test_back_with_other_mods_it_is_not_that_rooms_server(monkeypatch):
    server, room = playing(monkeypatch)
    server.later(room, 20, quiet=("sim",))
    start_again(server, modv="another build")
    assert room.sim is None and len(server.rooms) == 2
    assert joined(server, 300)[-1]["room"] != room.code


def test_in_the_lobby_it_hosts_the_next_run_as_if_nothing_had_been(monkeypatch):
    server, room = playing(monkeypatch)
    for cid in ("p1", "p2"):
        send_from(server, room, cid, {"t": "endrun"})
    server.later(room, 20, quiet=("sim",))
    assert not room.started and room.sim is None
    start_again(server)
    at(server, room, "camp")
    relay.start(server, room)
    assert room.sim_in_run and room.run_host_slot == srv.SIM_SLOT
    assert server.got(room.sim, "run_start")[-1]["host"] == srv.SIM_SLOT
    assert not server.got(client(room, "p1"), "sim_ask")


def test_a_game_from_before_is_treated_as_ever(monkeypatch):
    server = Relay(monkeypatch)
    server.on_create(hello("create", "sim", 200, sim=1), addr(200))
    room = next(iter(server.rooms.values()))
    server.on_join(hello("join", "p1", 201, room=room.code), addr(201))
    server.later(room, 20, quiet=("sim",))
    server.on_create(hello("create", "sim", 300, sim=1), addr(300))
    assert len(server.rooms) == 2


# -------------------------------------------------------------- asking for the run


def test_a_server_in_the_camp_asks_for_the_run_once(monkeypatch):
    server, room = playing(monkeypatch)
    out(server, room)
    server.later(room, 2)
    assert not server.got(client(room, "p1"), "sim_ask"), "it is not in the camp yet"
    at(server, room, "camp")
    server.later(room, 5)
    for cid in ("p1", "p2"):
        assert server.got(client(room, cid), "sim_ask") == [{"n": 1, "slot": srv.SIM_SLOT}]


def test_so_does_one_whose_game_was_started_again(monkeypatch):
    server, room = playing(monkeypatch)
    server.later(room, 20, quiet=("sim",))
    start_again(server)
    at(server, room, "other")  # the main menu
    server.later(room, 3)
    assert not server.got(client(room, "p1"), "sim_ask")
    at(server, room, "camp")
    server.later(room, 1)
    assert len(server.got(client(room, "p1"), "sim_ask")) == 1


def test_and_one_that_sat_the_start_out(monkeypatch):
    server, room = playing(monkeypatch)
    out(server, room)
    at(server, room, "camp")
    server.clock += 10
    wiped(server, room)
    start = server.got(client(room, "p1"), "run_start")[-1]
    assert start["host"] == 1 and start["simout"] is True and start["simback"] is True
    server.later(room, 1)
    assert server.got(client(room, "p1"), "sim_ask")[-1]["n"] == room.back["n"]


@pytest.mark.parametrize("who", ["sim", "p2"])
def test_nobody_is_asked_unless_everyone_can(monkeypatch, who):
    server = Relay(monkeypatch)
    caps = {cid: dict(CAPS, h=cid, **({"backv": 0} if cid == who else {})) for cid in ("sim", "p1", "p2")}
    server.on_create(hello("create", "sim", 200, sim=1, **caps["sim"]), addr(200))
    room = next(iter(server.rooms.values()))
    for n in (1, 2):
        server.on_join(hello("join", f"p{n}", 200 + n, room=room.code, **caps[f"p{n}"]), addr(200 + n))
    at(server, room, "camp")
    relay.start(server, room)
    at(server, room, "level")
    out(server, room)
    at(server, room, "camp")
    server.later(room, 3)
    assert not server.got(client(room, "p1"), "sim_ask")
    server.clock += 10
    wiped(server, room)
    start = server.got(client(room, "p1"), "run_start")[-1]
    assert not any(flag in start for flag in FLAGS if flag not in ("dicev", "coverv")) and "simback" not in start


@pytest.mark.parametrize("gone", ["stepped out", "died"])
def test_what_the_server_decides_is_settled_for_the_whole_run(monkeypatch, gone):
    """A run it does not host from the start is ready for it all the same. Two games that took
    it up on different frames would each wait at a door for what the other never sends."""
    server, room = playing(monkeypatch)
    hosted = server.got(client(room, "p1"), "run_start")[-1]
    assert all(hosted.get(flag) == 1 for flag in FLAGS)
    if gone == "died":
        server.later(room, 20, quiet=("sim",))
    else:
        out(server, room)
        at(server, room, "camp")
    server.clock += 10
    wiped(server, room)
    start = server.got(client(room, "p1"), "run_start")[-1]
    assert start["host"] == 1 and all(start.get(flag) == 1 for flag in FLAGS), start


def test_a_room_that_never_had_a_server_is_as_it_was(monkeypatch):
    server = Relay(monkeypatch)
    server.on_create(hello("create", "p1", 201, h="p1", **CAPS), addr(201))
    room = next(iter(server.rooms.values()))
    server.on_join(hello("join", "p2", 202, room=room.code, h="p2", **CAPS), addr(202))
    relay.start(server, room)
    start = server.got(client(room, "p1"), "run_start")[-1]
    assert not any(flag in start for flag in FLAGS if flag not in ("dicev", "coverv"))
    assert start["dicev"] == start["coverv"] == 1
    assert "simback" not in start
    server.later(room, 3)
    assert not server.got(client(room, "p1"), "sim_ask")


@pytest.mark.parametrize("lacks", ["floorv", "supplyv", "goldv", "takev", "worldv", "dicev", "gearv", "healthv",
                                   "coverv"])
def test_a_server_less_able_than_the_run_needs_stays_out(monkeypatch, lacks):
    server, room = playing(monkeypatch)
    server.later(room, 20, quiet=("sim",))
    start_again(server, **{lacks: 0})
    at(server, room, "camp")
    server.later(room, 3)
    assert not server.got(client(room, "p1"), "sim_ask")


# ---------------------------------------------------------------- the run comes across


def test_the_run_goes_to_the_server_alone_with_what_the_relay_knows(monkeypatch):
    server, room = playing(monkeypatch, players=3)
    p3 = client(room, "p3")
    send_from(server, room, "p3", {"t": "state", "d": {"s": 2, "f": 10, "i": [1, 2, 3], "epoch": room.input_epoch}})
    send_from(server, room, "p3", {"t": "endrun"})
    n = trying(server, room)
    got = server.got(client(room, "sim"), "simrun")
    assert len(got) == 1
    start = server.got(client(room, "p1"), "run_start")[-1]
    run = got[0]["run"]
    assert run["epoch"] == room.input_epoch == start["epoch"] and run["host"] == 1
    assert all(run[k] == start[k] for k in ("seed", "slots", "chars", "delay", *FLAGS))
    assert [(e["slot"], e["last"]["f"]) for e in got[0]["left"]] == [(p3.slot, 10)]
    assert {k: got[0][k] for k in ("s", "ord", "w", "l", "t", "a", "b", "st", "gen", "mod", "dk")} == {
        k: v for k, v in the_run(room).items() if k != "n"}
    # the others: that there was such an event, so that nobody's channel has a gap
    for cid in ("p1", "p2"):
        assert server.got(client(room, cid), "simrun") == [{}]
    assert room.back["n"] == n and room.run_host_slot == 1 and not room.sim_in_run


def test_only_the_world_host_and_only_when_asked(monkeypatch):
    server, room = playing(monkeypatch)
    out(server, room)
    event(server, room, "p1", "simrun", dict(the_run_of(1)))
    assert not server.got(client(room, "sim"), "simrun"), "nobody asked"
    at(server, room, "camp")
    server.later(room, 0.25)
    n = room.back["n"]
    event(server, room, "p2", "simrun", the_run_of(n))
    event(server, room, "p1", "simrun", the_run_of(n), epoch=room.input_epoch - 1)
    event(server, room, "p1", "simrun", the_run_of(n + 1))
    assert not server.got(client(room, "sim"), "simrun")
    event(server, room, "p1", "simrun", the_run_of(n))
    event(server, room, "p1", "simrun", the_run_of(n, s=9))
    assert [p["s"] for p in server.got(client(room, "sim"), "simrun")] == [4], "once"


def the_run_of(n, **more):
    return dict(dict(n=n, s=4, ord=1, w=1, l=2, t=1, a=11, b=-22, st={}, gen={}), **more)


@pytest.mark.parametrize("bad", [dict(s=0), dict(s=1.5), dict(ord=0), dict(w=0), dict(t=-1), dict(a=2**63), dict(b="1"),
                                 dict(st=[]), dict(gen=None), dict(mod=[1]), dict(dk=["1"]), dict(dk=3), dict(more=1),
                                 dict(st={"x": "y" * 30_000})])
def test_what_no_game_writes_is_not_passed_on(monkeypatch, bad):
    server, room = playing(monkeypatch)
    out(server, room)
    at(server, room, "camp")
    server.later(room, 0.25)
    event(server, room, "p1", "simrun", the_run(room, **bad))
    assert not server.got(client(room, "sim"), "simrun") and room.back["seen"] is None
    event(server, room, "p1", "simrun", the_run(room))
    assert len(server.got(client(room, "sim"), "simrun")) == 1, "the next floor's is taken"


def test_a_server_that_has_left_the_camp_meanwhile_is_not_sent_it(monkeypatch):
    server, room = playing(monkeypatch)
    out(server, room)
    at(server, room, "camp")
    server.later(room, 0.25)
    at(server, room, "other")
    event(server, room, "p1", "simrun", the_run(room))
    assert not server.got(client(room, "sim"), "simrun")
    at(server, room, "camp")
    event(server, room, "p1", "simrun", the_run(room))
    assert len(server.got(client(room, "sim"), "simrun")) == 1


# ------------------------------------------------------------- nobody's reference, yet


def test_while_it_tries_nothing_it_says_reaches_a_player(monkeypatch):
    server, room = playing(monkeypatch)
    trying(server, room)
    at(server, room, "level", b=room.back["n"])
    mark = len(server.sent)
    for kind in ("levelseed", "worldchk", "money", "floor_warp", "resync_req", "tready", "floor_go", "modstate"):
        event(server, room, "sim", kind, {"s": 4})
    for kind in ("sv", "chk", "fix", "sup", "ask", "take", "mend", "gold", "seed"):
        send_from(server, room, "sim", {"t": "world", "epoch": room.input_epoch, "d": {"k": kind, "s": 4, "f": 6}})
    reached = [m for a, m in server.sent[mark:] if a != addr(200)]
    assert not reached, reached


def test_it_gets_the_players_inputs_checks_and_history(monkeypatch):
    server, room = playing(monkeypatch)
    trying(server, room)
    sim = client(room, "sim")
    for f in range(0, 9, 3):
        send_from(server, room, "p1", {"t": "state", "d": {"s": 4, "f": f, "i": [1, 2, 3], "epoch": room.input_epoch}})
    send_from(server, room, "p2", {"t": "world", "epoch": room.input_epoch, "d": {"k": "chk", "s": 4, "f": 120, "h": 5}})
    send_from(server, room, "sim", {"t": "fill", "slot": 1, "s": 4, "f": 0, "epoch": room.input_epoch})
    assert [m["d"]["f"] for m in server.to(sim) if m["t"] == "state"] == [0, 3, 6]
    assert [m["d"]["h"] for m in server.to(sim) if m["t"] == "world"] == [5]
    assert [m["i"] for m in server.to(sim) if m["t"] == "fill"] == [[1, 2, 3] * 3]


def test_proven_it_is_the_world_host_again(monkeypatch):
    server, room = playing(monkeypatch)
    n = trying(server, room)
    at(server, room, "level", b=n)
    server.later(room, 6)
    assert not room.sim_in_run
    at(server, room, "level", b=n, ok=1)
    assert room.sim_in_run and room.run_host_slot == srv.SIM_SLOT and room.back is None
    at(server, room, "level", b=n, ok=1)  # said again until it hears
    for cid in ("sim", "p1", "p2"):
        assert server.got(client(room, cid), "sim_in") == [
            {"slot": srv.SIM_SLOT, "name": "sim", "n": n, "host": srv.SIM_SLOT}]
    # ...with everything that goes with it
    event(server, room, "p1", "levelseed", {"n": 2})
    event(server, room, "sim", "levelseed", {"n": 3})
    assert [p["n"] for p in server.got(client(room, "p2"), "levelseed")] == [3]
    for cid in ("p1", "p2"):
        event(server, room, cid, "tready", {"s": 4, "e": room.input_epoch, "k": 1})
    event(server, room, "sim", "floor_go", {"s": 4, "e": room.input_epoch, "k": 1, "skip": 1})
    assert len(server.got(client(room, "p1"), "floor_go")) == 1
    # silent now, it is put out like any world host
    server.later(room, 6, quiet=("sim",))
    assert not room.sim_in_run and room.run_host_slot == 1


def test_a_late_word_about_another_attempt_is_not_this_one(monkeypatch):
    server, room = playing(monkeypatch)
    n = trying(server, room)
    at(server, room, "level", b=n - 1, ok=1)
    at(server, room, "level", ok=1)
    at(server, room, "camp", b=n, ok=1)
    assert not room.sim_in_run
    at(server, room, "camp", b=n - 1, ok=0)
    assert room.back is not None and room.back["n"] == n


def test_asked_for_only_is_no_attempt_to_pass(monkeypatch):
    server, room = playing(monkeypatch)
    out(server, room)
    at(server, room, "camp")
    server.later(room, 0.25)
    at(server, room, "level", b=room.back["n"], ok=1)
    assert not room.sim_in_run


# ------------------------------------------------------------------- when it fails


def fail(server, room):
    n = room.back["n"]
    at(server, room, "level", b=n)
    at(server, room, "camp", b=n, ok=0, why="its floor came out different")
    server.later(room, 1)


def test_three_failures_and_it_waits_for_the_next_run(monkeypatch):
    server, room = playing(monkeypatch)
    trying(server, room)
    for left in (2, 1):
        fail(server, room)
        assert room.returns_left == left and room.back["seen"] is None
        assert len(server.got(client(room, "p1"), "sim_ask")) == 4 - left, "it is asked for again"
        event(server, room, "p1", "simrun", the_run(room))
    fail(server, room)
    server.later(room, 10)
    assert room.back is None and len(server.got(client(room, "p1"), "sim_ask")) == 3
    assert len(server.got(client(room, "p1"), "sim_out")) == 1, "the players hear nothing of it"
    server.clock += 10
    wiped(server, room)
    server.later(room, 1)
    assert len(server.got(client(room, "p1"), "sim_ask")) == 4, "a new run, new attempts"


def test_out_again_at_once_counts_as_a_failure(monkeypatch):
    server, room = playing(monkeypatch)
    for _ in range(3):
        n = trying(server, room)
        at(server, room, "level", b=n, ok=1)
        server.later(room, 5)
    out(server, room)
    at(server, room, "camp")
    server.later(room, 5)
    assert room.back is None and len(server.got(client(room, "p1"), "sim_ask")) == 3


def test_out_again_much_later_does_not(monkeypatch):
    server, room = playing(monkeypatch)
    for _ in range(5):
        n = trying(server, room)
        at(server, room, "level", b=n, ok=1)
        server.later(room, 70)
    assert room.sim_in_run and room.returns_left == srv.SIM_RETURNS


def test_one_that_says_nothing_about_it_is_not_trying(monkeypatch):
    server, room = playing(monkeypatch)
    trying(server, room)
    server.later(room, 30)
    assert room.returns_left == 2


def test_a_long_load_is_not_silence(monkeypatch):
    server, room = playing(monkeypatch)
    n = trying(server, room)
    send_from(server, room, "sim", {"t": "loading"})
    server.later(room, 30, quiet=("sim",))
    assert room.back is not None and room.back["n"] == n and room.returns_left == 3


@pytest.mark.parametrize("how", ["a restart", "the run ending", "its game dying", "everyone leaving"])
def test_whatever_ends_the_run_ends_the_attempt(monkeypatch, how):
    server, room = playing(monkeypatch)
    n = trying(server, room)
    at(server, room, "level", b=n)
    server.clock += 10
    if how == "a restart":
        send_from(server, room, "p1", {"t": "restart", "n": "r1", "from": "level"})
        assert room.run_host_slot == 1, "it was not in the run they restart from"
    elif how == "the run ending":
        send_from(server, room, "p1", {"t": "reset"})
        assert server.got(client(room, "sim"), "run_over")
    elif how == "its game dying":
        server.later(room, 20, quiet=("sim",))
        assert room.sim is None
    else:
        for cid in ("p1", "p2"):
            send_from(server, room, cid, {"t": "leave"})
        assert server.got(client(room, "sim"), "run_over")
    assert room.back is None
    if room.sim is not None:
        at(server, room, "level", b=n, ok=1)
        assert not room.sim_in_run, "that attempt was another run's"


def test_the_host_leaving_after_it_was_asked_leaves_it_to_the_next(monkeypatch):
    server, room = playing(monkeypatch)
    out(server, room)
    at(server, room, "camp")
    server.later(room, 0.25)
    n = room.back["n"]
    send_from(server, room, "p1", {"t": "endrun"})
    assert room.run_host_slot == 2
    event(server, room, "p1", "simrun", the_run_of(n))
    assert not server.got(client(room, "sim"), "simrun")
    event(server, room, "p2", "simrun", the_run_of(n))
    got = server.got(client(room, "sim"), "simrun")
    assert [p["run"]["host"] for p in got] == [2] and [e["slot"] for e in got[0]["left"]] == [1]


def test_a_lost_run_is_sent_again_and_nobody_waits_for_it(monkeypatch):
    server, room = playing(monkeypatch)
    out(server, room)
    at(server, room, "camp")
    server.later(room, 0.25)
    mark = len(server.sent)
    event(server, room, "p1", "simrun", the_run(room))
    server.later(room, 1, quiet=("sim",))
    whole = [m for a, m in server.sent[mark:] if m.get("k") == "simrun" and m["p"]]
    assert len(whole) >= 3 and len({m["seq"] for m in whole}) == 1
    assert client(room, "p1").acked_up_to == room.event_seq
