"""The server's half of a SIMULATION SERVER: a headless game that runs a room's world.

A simulation server is a copy of the game with no player of its own (the client's
server mode, `mo_server.on`). It creates a room, and from then on:

  * it holds SIM_SLOT, outside the four player slots, so it never takes a place;
  * it is not a player: not in the lobby list, the ready check, the run roster or
    the room's player count, and host() (who starts the run) is one of the PLAYERS;
  * it is the run host of every run, named in run_start's `host`, and keeps that
    role whoever else leaves;
  * when the last player leaves, the room stays open and the server is told its
    run is over (`run_over`);
  * when IT leaves, the room carries on as an ordinary private room, in plain
    lockstep, with the run host promoted to the lowest player.

Run:  python -m pytest tests/test_sim_server.py -q
"""

from __future__ import annotations

import pathlib
import sys

SERVER_DIR = pathlib.Path(__file__).resolve().parent.parent / "server"
sys.path.insert(0, str(SERVER_DIR))

import server as srv  # noqa: E402


class Recorder(srv.ModdedOnlineServer):
    """The real server with its socket replaced by a list."""

    def __init__(self):
        super().__init__(dedicated=True)
        self.sent: list[tuple[tuple, dict]] = []

    def send(self, addr, msg):
        self.sent.append((addr, msg))

    def to(self, client):
        return [m for a, m in self.sent if a == client.push_addr]

    def events(self, client, kind):
        return [m["p"] for m in self.to(client) if m.get("t") == "event" and m.get("k") == kind]


def hello(t, cid, port, **extra):
    msg = {"t": t, "cid": cid, "name": cid, "port": port, "mod": "m", "modv": "v"}
    msg.update(extra)
    return msg


def addr(port):
    return ("127.0.0.1", port)


def sim_room(server, players=2, code=None):
    """A room created by a simulation server, joined by `players` players."""
    extra = {"sim": 1}
    if code is not None:
        extra["code"] = code
    server.on_create(hello("create", "sim", 200, **extra), addr(200))
    room = next(iter(server.rooms.values()))
    for n in range(1, players + 1):
        server.on_join(hello("join", f"p{n}", 200 + n, room=room.code), addr(200 + n))
    return room


def client(room, cid):
    return room.clients[cid]


def send_from(server, room, cid, msg):
    c = room.clients[cid]
    msg = dict(msg, room=room.code, cid=cid)
    if msg["t"] == "ping" and c.hello:
        msg.setdefault("h", c.hello)  # as a game does as soon as it is in the room
    getattr(server, "on_" + msg["t"])(msg, addr(c.listen_port))


def start(server, room):
    for c in room.players():
        send_from(server, room, c.client_id, {"t": "ready", "ready": True})
    send_from(server, room, room.host().client_id, {"t": "start"})


def run_starts(server, c):
    return server.events(c, "run_start")


# ------------------------------------------------------------------ the room


def test_the_server_holds_the_slot_outside_the_players():
    server = Recorder()
    room = sim_room(server, players=2)
    assert client(room, "sim").sim is True
    assert client(room, "sim").slot == srv.SIM_SLOT
    assert [client(room, f"p{n}").slot for n in (1, 2)] == [1, 2], (
        "the first player must still get slot 1"
    )


def test_a_full_room_is_four_players_not_four_clients():
    server = Recorder()
    room = sim_room(server, players=4)
    assert len(room.players()) == 4
    assert len(room.clients) == 5
    server.on_join(hello("join", "p5", 299, room=room.code), addr(299))
    errors = [m for a, m in server.sent if a == addr(299)]
    assert errors and errors[-1]["err"] == "room_full"


def test_the_lobby_lists_players_only_and_names_the_server_apart():
    server = Recorder()
    room = sim_room(server, players=2)
    lobby = [m for _, m in server.sent if m.get("t") == "lobby"][-1]
    assert [p["slot"] for p in lobby["players"]] == [1, 2], (
        "every client reads the lobby list as who must be ready and who is host"
    )
    assert lobby["sim"] == {"slot": srv.SIM_SLOT, "name": "sim", "n": 1}, "(`n`: with each connection a new number)"


def test_an_ordinary_room_says_it_has_no_server():
    server = Recorder()
    server.on_create(hello("create", "p1", 201), addr(201))
    lobby = [m for _, m in server.sent if m.get("t") == "lobby"][-1]
    assert lobby["sim"] is None


def test_the_host_is_the_player_who_came_first():
    server = Recorder()
    room = sim_room(server, players=2)
    assert room.host() is client(room, "p1")


def test_a_server_may_ask_for_a_fixed_code():
    server = Recorder()
    room = sim_room(server, players=0, code="spel")
    assert room.code == "SPEL"


def test_a_fixed_code_already_in_use_is_refused():
    server = Recorder()
    sim_room(server, players=0, code="SPEL")
    server.on_create(hello("create", "sim2", 250, sim=1, code="SPEL"), addr(250))
    assert [m for a, m in server.sent if a == addr(250)][-1]["err"] == "code_taken"
    assert len(server.rooms) == 1


def test_a_player_cannot_ask_for_a_code():
    server = Recorder()
    server.on_create(hello("create", "p1", 201, code="SPEL"), addr(201))
    assert "SPEL" not in server.rooms


def test_a_server_cannot_join_someone_elses_room():
    """It would be a member that never sends an input: every machine would wait on it."""
    server = Recorder()
    server.on_create(hello("create", "p1", 201), addr(201))
    room = next(iter(server.rooms.values()))
    server.on_join(hello("join", "sim", 200, room=room.code, sim=1), addr(200))
    assert "sim" not in room.clients
    assert [m for a, m in server.sent if a == addr(200)][-1]["err"] == "sim_needs_own_room"


def test_a_server_cannot_matchmake():
    server = Recorder()
    server.on_matchmake(hello("matchmake", "sim", 200, sim=1), addr(200))
    assert not server.rooms
    assert [m for a, m in server.sent if a == addr(200)][-1]["err"] == "sim_needs_own_room"


# ------------------------------------------------------------------ a run


def test_the_server_is_never_waited_on_to_ready_up():
    server = Recorder()
    room = sim_room(server, players=2)
    start(server, room)
    assert room.started, "the run must start with every PLAYER ready"


def test_the_servers_own_ready_is_ignored():
    server = Recorder()
    room = sim_room(server, players=1)
    send_from(server, room, "sim", {"t": "ready", "ready": True})
    assert client(room, "sim").ready is False


def test_run_start_names_the_server_as_host_and_leaves_it_out_of_the_roster():
    server = Recorder()
    room = sim_room(server, players=2)
    start(server, room)
    payload = run_starts(server, client(room, "sim"))[-1]
    assert sorted(payload["slots"]) == ["1", "2"], "the server has no spelunker"
    assert str(srv.SIM_SLOT) not in payload["chars"]
    assert payload["host"] == srv.SIM_SLOT
    assert room.run_host_slot == srv.SIM_SLOT
    assert run_starts(server, client(room, "p1"))[-1] == payload, "every machine gets one run_start"


def test_an_ordinary_run_start_names_its_host_too():
    server = Recorder()
    server.on_create(hello("create", "p1", 201), addr(201))
    room = next(iter(server.rooms.values()))
    server.on_join(hello("join", "p2", 202, room=room.code), addr(202))
    start(server, room)
    assert run_starts(server, client(room, "p1"))[-1]["host"] == 1


def test_only_players_start_the_run():
    server = Recorder()
    room = sim_room(server, players=2)
    for c in room.players():
        send_from(server, room, c.client_id, {"t": "ready", "ready": True})
    send_from(server, room, "sim", {"t": "start"})
    assert not room.started
    assert server.to(client(room, "sim"))[-1]["err"] == "not_host"


def test_the_server_keeps_the_run_host_when_a_player_leaves():
    server = Recorder()
    room = sim_room(server, players=2)
    start(server, room)
    server.drop_client(room, client(room, "p1"), "left")
    assert room.run_host_slot == srv.SIM_SLOT
    assert room.promote_run_host() == srv.SIM_SLOT


def test_the_server_keeps_the_run_host_when_a_player_ends_their_adventure():
    server = Recorder()
    room = sim_room(server, players=2)
    start(server, room)
    send_from(server, room, "p1", {"t": "endrun"})
    assert room.run_host_slot == srv.SIM_SLOT


def test_the_player_host_leaving_does_not_close_the_servers_room():
    server = Recorder()
    room = sim_room(server, players=2)
    server.drop_client(room, client(room, "p1"), "left")
    assert room.code in server.rooms
    assert room.host() is client(room, "p2")
    assert not [m for _, m in server.sent if m.get("err") == "host_left"]


def test_the_lobby_host_may_restart_a_run_the_server_drives():
    server = Recorder()
    room = sim_room(server, players=2)
    start(server, room)
    before = len(run_starts(server, client(room, "p1")))
    room.last_restart_at = 0.0
    send_from(server, room, "p1", {"t": "restart", "n": "r1"})
    assert len(run_starts(server, client(room, "p1"))) == before + 1


def test_the_server_may_restart_its_own_run():
    server = Recorder()
    room = sim_room(server, players=2)
    start(server, room)
    before = len(run_starts(server, client(room, "p1")))
    room.last_restart_at = 0.0
    send_from(server, room, "sim", {"t": "restart", "n": "r1"})
    assert len(run_starts(server, client(room, "p1"))) == before + 1


def test_any_player_in_the_run_may_ask_for_it():
    """Their games have counted the votes, and the lowest of them asks. That was the lobby host's
    game alone until relay 1.0.35, so nobody could restart while the host waited in the camp."""
    server = Recorder()
    room = sim_room(server, players=2)
    start(server, room)
    before = len(run_starts(server, client(room, "p1")))
    room.last_restart_at = 0.0
    send_from(server, room, "p2", {"t": "restart", "n": "r1"})
    assert len(run_starts(server, client(room, "p1"))) == before + 1


def test_but_nobody_who_is_out_of_it():
    server = Recorder()
    room = sim_room(server, players=2)
    start(server, room)
    room.last_restart_at = 0.0
    send_from(server, room, "p1", {"t": "endrun"})
    send_from(server, room, "p1", {"t": "restart", "n": "r1"})
    assert server.to(client(room, "p1"))[-1]["err"] == "not_host"


# ------------------------------------------------------------------ the end of a run


def test_everyone_ending_their_adventure_reopens_the_lobby_and_stops_the_server():
    """The server gets SIM_FINISH_S to finish the run in its own world first (dev89,
    see test_sim_restart_path.py); then it is told the run is over."""
    server = Recorder()
    room = sim_room(server, players=2)
    start(server, room)
    send_from(server, room, "p1", {"t": "endrun"})
    assert room.started, "one player ending is not the end of the run"
    assert not server.events(client(room, "sim"), "run_over")
    send_from(server, room, "p2", {"t": "endrun"})
    assert not room.started, "the server never ends its adventure; the players did"
    room.sim_finish_until = srv.now() - 0.01  # its time to finish is up
    server.sim_upkeep(room)
    assert server.events(client(room, "sim"), "run_over")


def test_the_servers_own_endrun_is_ignored():
    """Its game sends one when its party dies: no adventure of its own ends."""
    server = Recorder()
    room = sim_room(server, players=2)
    start(server, room)
    send_from(server, room, "sim", {"t": "endrun"})
    assert client(room, "sim").left_run is False
    assert room.run_host_slot == srv.SIM_SLOT
    assert not server.events(client(room, "p1"), "player_left"), (
        "a player_left naming the run host makes every client promote a player"
    )


def test_the_last_player_leaving_keeps_the_room_and_stops_the_run():
    server = Recorder()
    room = sim_room(server, players=2)
    start(server, room)
    server.drop_client(room, client(room, "p1"), "left")
    server.drop_client(room, client(room, "p2"), "timed out")
    assert room.code in server.rooms, "an always-on server's room outlives its players"
    assert not room.started
    assert server.events(client(room, "sim"), "run_over")


def test_the_last_player_leaving_a_lobby_sends_no_run_over():
    server = Recorder()
    room = sim_room(server, players=1)
    server.drop_client(room, client(room, "p1"), "left")
    assert room.code in server.rooms
    assert not server.events(client(room, "sim"), "run_over")


def test_ordinary_rooms_never_get_run_over():
    server = Recorder()
    server.on_create(hello("create", "p1", 201), addr(201))
    room = next(iter(server.rooms.values()))
    server.on_join(hello("join", "p2", 202, room=room.code), addr(202))
    start(server, room)
    send_from(server, room, "p1", {"t": "endrun"})
    send_from(server, room, "p2", {"t": "endrun"})
    assert not [m for _, m in server.sent if m.get("k") == "run_over"]


def test_the_server_leaving_falls_back_to_plain_lockstep():
    """The players' games simulate the whole world anyway: the run goes on without it."""
    server = Recorder()
    room = sim_room(server, players=2)
    start(server, room)
    server.drop_client(room, client(room, "sim"), "timed out")
    assert room.code in server.rooms
    assert room.sim is None
    assert room.started, "the run goes on"
    assert room.run_host_slot == 1, "the run host falls to the lowest player"
    left = server.events(client(room, "p1"), "player_left")
    assert left and left[-1]["slot"] == srv.SIM_SLOT, (
        "every client must hear the world host went, to promote its own runHostSlot"
    )
    assert not [m for _, m in server.sent if m.get("err") == "host_left"]


def test_after_the_server_has_gone_the_room_is_still_nobody_elses():
    """Since dev125 the server's game can come back into it. Until then the lowest player
    leaving took the others along, out of a run that went on without the server."""
    server = Recorder()
    room = sim_room(server, players=2)
    server.drop_client(room, client(room, "sim"), "left")
    server.drop_client(room, client(room, "p1"), "left")
    assert room.code in server.rooms and set(room.clients) == {"p2"}
    assert not [m for m in server.to(client(room, "p2")) if m.get("err") == "host_left"]
    server.drop_client(room, client(room, "p2"), "left")
    assert room.code not in server.rooms, "with nobody in it, it goes"


def test_the_server_alone_leaving_closes_the_room():
    server = Recorder()
    room = sim_room(server, players=0)
    server.drop_client(room, client(room, "sim"), "left")
    assert room.code not in server.rooms


# ------------------------------------------------------------------ dev88: fill and resign
#
# Room EVVR: nobody waits on a simulation server, so a frame it never got is one no
# player will send again (their packets carry only their last few frames). The relay
# keeps every input it relays and hands a stalled server what it is missing. And a
# server that can no longer be the run's reference steps out of the run -- keeping its
# room -- instead of holding the world host's role (or leaving its own room, as EVVR's
# did when its party died in a world that was no longer the players').


def relay_state(server, room, cid, s, f, frames):
    send_from(server, room, cid, {"t": "state", "d": {"s": s, "f": f, "i": frames}})


def fills_to(server, c):
    return [m for m in server.to(c) if m.get("t") == "fill"]


def test_the_relay_keeps_the_inputs_it_relays():
    server = Recorder()
    room = sim_room(server, players=2)
    start(server, room)
    relay_state(server, room, "p1", 5, 3700, [1, 2, 3])
    relay_state(server, room, "p1", 5, 3701, [9, 9, 4])
    assert dict(client(room, "p1").inputs[5]) == {3700: 1, 3701: 2, 3702: 3, 3703: 4}, (
        "record-once, as the game records: a resend never changes a frame"
    )


def test_the_relay_keeps_only_the_latest_screens():
    server = Recorder()
    room = sim_room(server, players=1)
    start(server, room)
    for s in range(1, srv.INPUT_HISTORY_SEQS + 4):
        relay_state(server, room, "p1", s, 0, [s])
    assert sorted(client(room, "p1").inputs) == list(range(4, srv.INPUT_HISTORY_SEQS + 4))


def test_a_new_run_forgets_the_last_run_s_inputs():
    """Sequence numbers start again with every run: old frames would answer wrongly."""
    server = Recorder()
    room = sim_room(server, players=1)
    start(server, room)
    relay_state(server, room, "p1", 1, 0, [5, 5, 5])
    room.last_restart_at = 0.0
    send_from(server, room, "p1", {"t": "restart", "n": "r1"})
    assert client(room, "p1").inputs == {}


def test_a_stalled_server_gets_the_frames_it_lost():
    server = Recorder()
    room = sim_room(server, players=2)
    start(server, room)
    relay_state(server, room, "p1", 5, 3700, list(range(20)))
    send_from(server, room, "sim", {"t": "fill", "slot": 1, "s": 5, "f": 3710})
    fill = fills_to(server, client(room, "sim"))[-1]
    assert (fill["slot"], fill["s"], fill["f"]) == (1, 5, 3710)
    assert fill["i"] == list(range(10, 20)), "from the frame asked for, as far as it runs"


def test_a_fill_stops_at_a_gap_and_at_its_cap():
    server = Recorder()
    room = sim_room(server, players=1)
    start(server, room)
    relay_state(server, room, "p1", 2, 0, [7] * (srv.FILL_MAX_FRAMES + 50))
    relay_state(server, room, "p1", 3, 0, [1, 1])
    relay_state(server, room, "p1", 3, 5, [2, 2])
    send_from(server, room, "sim", {"t": "fill", "slot": 1, "s": 2, "f": 0})
    send_from(server, room, "sim", {"t": "fill", "slot": 1, "s": 3, "f": 0})
    big, gapped = fills_to(server, client(room, "sim"))[-2:]
    assert len(big["i"]) == srv.FILL_MAX_FRAMES
    assert gapped["i"] == [1, 1], "a frame it never relayed is not made up"


def test_nothing_to_fill_is_no_answer():
    server = Recorder()
    room = sim_room(server, players=1)
    start(server, room)
    send_from(server, room, "sim", {"t": "fill", "slot": 1, "s": 9, "f": 0})
    send_from(server, room, "sim", {"t": "fill", "slot": 3, "s": 1, "f": 0})
    send_from(server, room, "sim", {"t": "fill", "slot": "x"})
    assert fills_to(server, client(room, "sim")) == []


def test_the_server_steps_out_and_a_player_takes_the_world_host():
    server = Recorder()
    room = sim_room(server, players=2)
    start(server, room)
    send_from(server, room, "sim", {"t": "resign", "why": "its floor differs"})
    assert client(room, "sim").left_run is True
    assert room.run_host_slot == 1
    out = server.events(client(room, "p2"), "sim_out")
    assert out and out[-1] == {"slot": srv.SIM_SLOT, "name": "sim", "why": "its floor differs",
                               "host": 1}
    assert room.code in server.rooms and room.started, "the room and the run both go on"


def test_a_resend_of_the_resign_is_answered_once():
    server = Recorder()
    room = sim_room(server, players=2)
    start(server, room)
    for _ in range(3):
        send_from(server, room, "sim", {"t": "resign", "why": "x"})
    assert len(server.events(client(room, "p1"), "sim_out")) == 1


def test_only_the_server_may_step_out_and_only_of_a_run():
    server = Recorder()
    room = sim_room(server, players=2)
    send_from(server, room, "sim", {"t": "resign"})
    assert not server.events(client(room, "p1"), "sim_out"), "no run to step out of"
    start(server, room)
    send_from(server, room, "p1", {"t": "resign"})
    assert room.run_host_slot == srv.SIM_SLOT
    assert not server.events(client(room, "p1"), "sim_out")


def test_a_stepped_out_server_is_not_promoted_back():
    server = Recorder()
    room = sim_room(server, players=2)
    start(server, room)
    send_from(server, room, "sim", {"t": "resign"})
    server.drop_client(room, client(room, "p1"), "left")
    assert room.run_host_slot == 2, "the run host passed to the player still playing"


def test_a_fresh_run_brings_the_server_back_as_host():
    server = Recorder()
    room = sim_room(server, players=2)
    start(server, room)
    send_from(server, room, "sim", {"t": "resign"})
    room.last_restart_at = 0.0
    send_from(server, room, "p1", {"t": "restart", "n": "r2"})
    payload = run_starts(server, client(room, "p1"))[-1]
    assert payload["host"] == srv.SIM_SLOT
    assert client(room, "sim").left_run is False


def test_the_lobby_host_may_restart_after_the_server_stepped_out():
    server = Recorder()
    room = sim_room(server, players=2)
    start(server, room)
    send_from(server, room, "sim", {"t": "resign"})
    before = len(run_starts(server, client(room, "p1")))
    room.last_restart_at = 0.0
    send_from(server, room, "p1", {"t": "restart", "n": "r3"})
    assert len(run_starts(server, client(room, "p1"))) == before + 1


def test_broadcast_fill_and_departure_use_one_input_history():
    server = Recorder()
    room = sim_room(server)
    start(server, room)
    relay_state(server, room, "p1", 5, 3700, [1, 2, 3])
    relay_state(server, room, "p1", 5, 3701, [9, 9, 4])
    for cid in ("p2", "sim"):
        packet = [m["d"] for m in server.to(client(room, cid)) if m["t"] == "state"][-1]
        assert packet["i"] == [2, 3, 4]
    # UDP reordered a previous resend. It cannot move the departure cutoff back.
    relay_state(server, room, "p1", 5, 3700, [1, 2, 3])
    send_from(server, room, "p1", {"t": "leave", "ho": 1})
    tail = server.events(client(room, "p2"), "player_left")[-1]["last"]
    assert tail == {"s": 5, "f": 3701, "i": [2, 3, 4]}
    send_from(server, room, "p2", {"t": "fill", "slot": 1, "s": 5, "f": 3700})
    assert fills_to(server, client(room, "p2"))[-1]["i"] == [1, 2, 3, 4]


def modern_room(server):
    server.on_create(hello("create", "sim", 200, sim=1, inputv=1), addr(200))
    room = next(iter(server.rooms.values()))
    for n in (1, 2):
        server.on_join(hello("join", f"p{n}", 200 + n, room=room.code, inputv=1), addr(200 + n))
    return room


def test_delayed_input_and_fill_cannot_cross_a_restart():
    server = Recorder()
    room = modern_room(server)
    start(server, room)
    a, b = room.players()
    old = run_starts(server, a)[-1]["epoch"]
    d = {"epoch": old, "s": 1, "f": 5, "i": [42]}
    send_from(server, room, "p1", {"t": "state", "d": d})
    assert a.last_input == d
    server.start_run(room)
    epoch = run_starts(server, b)[-1]["epoch"]
    assert epoch != old and a.last_input is None
    server.sent.clear()
    for packet in (d, {"s": 1, "f": 5, "i": [9]}, dict(d, epoch=epoch, i=[True])):
        send_from(server, room, "p1", {"t": "state", "d": packet})
    send_from(server, room, "sim", {"t": "state", "d": dict(d, epoch=epoch)})
    assert not server.sent and not a.inputs
    send_from(server, room, "p1", {"t": "state", "d": dict(d, epoch=epoch, i=[7])})
    query = {"t": "fill", "slot": 1, "s": 1, "f": 5}
    send_from(server, room, "p2", dict(query, epoch=old))
    assert not fills_to(server, b)
    send_from(server, room, "p2", dict(query, epoch=epoch))
    assert fills_to(server, b)[-1] == dict(query, epoch=epoch, i=[7])


def sample(server, room, cid, n, ping):
    send_from(server, room, cid, {"t": "ping", "ping": ping, "sample": n * 500, "at": (n+1)*500})


def test_delay_uses_only_active_players_and_fresh_stable_samples(monkeypatch):
    server = Recorder()
    room = modern_room(server)
    clock = [srv.now()]
    monkeypatch.setattr(srv, "now", lambda: clock[0])
    client(room, "sim").ping_ms = 600
    server.on_join(hello("join", "late", 207, room=room.code, inputv=1), addr(207))
    client(room, "late").late_pending = True
    client(room, "late").ping_ms = 900
    for n in (1, 1, 1, 2):
        sample(server, room, "p1", n, 49)
        sample(server, room, "p2", n, 50)
        clock[0] += 0.5
    assert server.negotiate_input_delay(room) == 6  # duplicate pongs don't qualify
    sample(server, room, "p1", 3, 49)
    sample(server, room, "p2", 3, 50)
    server.start_run(room)
    for cid in ("sim", "p1", "p2"):
        assert run_starts(server, client(room, cid))[-1]["delay"] == 4
    clock[0] += 4
    assert server.negotiate_input_delay(room) == 6


def test_stable_lan_can_go_to_three_frames_but_jitter_keeps_the_margin():
    server = Recorder()
    room = modern_room(server)
    for n in (1, 2, 3):
        for cid in ("p1", "p2"):
            sample(server, room, cid, n, 12)
    assert server.negotiate_input_delay(room) == 3
    sample(server, room, "p1", 4, 105)
    assert server.negotiate_input_delay(room) == 7
    sample(server, room, "p1", 5, 12)
    assert server.negotiate_input_delay(room) >= 4


def test_stale_resends_from_a_player_who_left_cannot_extend_the_tail():
    server = Recorder()
    room = sim_room(server)
    start(server, room)
    relay_state(server, room, "p2", 1, 8, [1])
    send_from(server, room, "p2", {"t": "endrun"})
    server.sent.clear()
    relay_state(server, room, "p2", 1, 9, [2])
    assert not server.sent
    assert dict(client(room, "p2").inputs[1]) == {8: 1}


def test_only_the_current_world_host_can_change_the_floor_and_reliable_traffic_continues():
    server = Recorder()
    room = modern_room(server)
    start(server, room)
    a, b = room.players()
    epoch = run_starts(server, a)[-1]["epoch"]
    server.sent.clear()

    def event(cid, n, kind, stamp=epoch):
        send_from(server, room, cid, {"t": "event", "cseq": n, "k": kind,
                                      "p": {"n": n}, "epoch": stamp})

    event("p1", 1, "floor_warp")
    event("p1", 2, "run_start")
    event("p1", 3, "chat")
    event("sim", 1, "floor_warp", epoch - 1)
    event("sim", 2, "levelseed")
    assert [m["cseq"] for m in server.to(a) if m["t"] == "event_ack"] == [1, 2, 3]
    assert [m["k"] for m in server.to(b) if m["t"] == "event"] == ["chat", "levelseed"]
    send_from(server, room, "sim", {"t": "resign"})
    event("p1", 4, "floor_warp")
    assert server.events(b, "floor_warp") == [{"n": 4}]


def test_only_an_active_simulation_server_can_send_corrections_and_beacons():
    server = Recorder()
    room = modern_room(server)
    start(server, room)
    epoch = run_starts(server, room.sim)[-1]["epoch"]
    server.sent.clear()
    for cid, stamp in (("p1", epoch), ("sim", epoch - 1), ("sim", epoch)):
        for k in ("sv", "fix", "seed"):
            send_from(server, room, cid, {"t": "world", "d": {"k": k}, "epoch": stamp})
    send_from(server, room, "p1", {"t": "world", "d": {"k": "chk"}, "epoch": epoch})
    worlds = [m for m in server.to(client(room, "p2")) if m["t"] == "world"]
    assert [(m["slot"], m["d"]["k"], m["epoch"]) for m in worlds] == [
        (5, "sv", epoch), (5, "fix", epoch), (5, "seed", epoch), (1, "chk", epoch)]


def test_a_server_still_finishing_the_last_run_gets_the_new_start_epoch():
    server = Recorder()
    room = modern_room(server)
    start(server, room)
    room.started = False
    assert room.sim_in_run
    server.start_run(room)
    events = [m for m in server.to(room.sim) if m["t"] == "event"]
    assert events[-2]["k"] == "run_over"
    assert events[-1]["p"]["epoch"] == events[-1]["seq"]
