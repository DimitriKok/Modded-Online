"""The relay's half of a room that carries on whoever drops out (dev131, relay 1.0.35).

A private room closed with its host, so one crash ended the run for all. A player whose game was
started again was a stranger to the relay. Whoever came into a lobby after a run got that run's
start handed to them. One lost datagram at the end of a run tore a party apart.

Run:  python -m pytest tests/test_room_carries_on.py -q
"""

from __future__ import annotations

import pytest

import test_server_return as back
from test_sim_server import addr, client, hello, send_from

srv = back.srv
CAPS = back.CAPS


def joins(server, room, cid, port, h=None, **more):
    server.on_join(hello("join", cid, port, room=room.code, h=h or cid + "a-1", **dict(CAPS, **more)), addr(port))


def lobby_of(monkeypatch, players=2, public=False):
    server = back.Relay(monkeypatch)
    first = hello("matchmake" if public else "create", "p1", 201, h="p1a-1", **CAPS)
    (server.on_matchmake if public else server.on_create)(first, addr(201))
    room = next(iter(server.rooms.values()))
    for n in range(2, players + 1):
        joins(server, room, f"p{n}", 200 + n)
    for c in room.players():
        send_from(server, room, c.client_id, {"t": "ping"})  # every game says something as soon as it has our answer
    return server, room


def run_of(monkeypatch, players=2, public=False):
    server, room = lobby_of(monkeypatch, players, public)
    back.relay.start(server, room)
    assert room.started and room.run_host_slot == 1
    for c in room.players():
        send_from(server, room, c.client_id, {"t": "ack", "seq": room.event_seq})
    server.sent.clear()
    return server, room


def plays(server, room, cid, s, f):
    """This player's own game has played frame `f` of screen `s`: it sends input for later ones."""
    send_from(server, room, cid, {"t": "state", "d": {"s": s, "f": f + room.input_delay - 7, "i": [0] * 8,
                                                      "epoch": room.input_epoch}})


def told(server, port, kind):
    return [m for a, m in server.sent if a == addr(port) and m["t"] == kind]


# ------------------------------------------------------------------- somebody comes in


def test_who_comes_into_the_lobby_hears_nothing_of_the_run_before(monkeypatch):
    server, room = run_of(monkeypatch)
    for cid in ("p1", "p2"):
        send_from(server, room, cid, {"t": "endrun"})
    assert not room.started
    joins(server, room, "p3", 203)
    server.later(room, 1.0)
    assert told(server, 203, "joined")[-1]["base"] == room.event_seq
    assert server.got(client(room, "p3"), "run_start") == [], "it would start that old run, alone"
    back.relay.start(server, room)
    assert len(server.got(client(room, "p3"), "run_start")) == 1


def test_a_hello_that_comes_twice_leaves_the_channels_as_they_are(monkeypatch):
    server, room = run_of(monkeypatch)
    p2 = client(room, "p2")
    p2.next_client_seq = 5
    joins(server, room, "p2", 202)
    assert client(room, "p2") is p2 and p2.next_client_seq == 5, "their next events would be lost"
    assert p2 in room.in_run() and p2.slot == 2


def test_a_room_that_is_full_says_so_to_a_game_without_a_port(monkeypatch):
    server, room = lobby_of(monkeypatch, players=4)
    server.on_join(hello("join", "p5", 0, room=room.code, h="p5a-1", **CAPS), addr(299))
    assert [m["err"] for m in told(server, 299, "error")] == ["room_full"]


@pytest.mark.parametrize("public", (False, True))
def test_who_readies_up_after_the_run_is_in_the_next_one(monkeypatch, public):
    """They came in while the others played, and got to the camp when that run was over."""
    server, room = run_of(monkeypatch, public=public)
    joins(server, room, "p3", 203)
    for cid in ("p1", "p2"):
        send_from(server, room, cid, {"t": "endrun"})
    back.relay.start(server, room)
    assert room.started and client(room, "p3") in room.in_run()
    assert sorted(server.got(client(room, "p1"), "run_start")[-1]["slots"]) == ["1", "2", "3"]


@pytest.mark.parametrize("gone", ("leave", "endrun"))
def test_whoever_asks_for_a_run_is_in_it(monkeypatch, gone):
    """They came into a public room while the others played, and have not been through a door there. The others are gone, and Quick Restart works anywhere
    in the camp. That run began without them, and if nobody else was there without anybody. It never ended then, and whoever came later waited
    for its next door too (dev134, one of 1,700 random evenings)."""
    server, room = run_of(monkeypatch, public=True)
    joins(server, room, "p3", 203)
    for cid in ("p1", "p2"):
        send_from(server, room, cid, {"t": gone})
    p3 = client(room, "p3")
    assert not room.started and not p3.ready
    send_from(server, room, "p3", {"t": "restart", "n": 1, "from": "camp"})
    assert room.started and p3 in room.in_run() and "3" in server.got(p3, "run_start")[-1]["slots"]
    assert len(room.in_run()) == len(room.players())
    for c in list(room.in_run()):
        send_from(server, room, c.client_id, {"t": "endrun"})
    assert not room.started


# --------------------------------------------------------------------- somebody leaves


def test_a_private_room_stays_when_its_host_leaves(monkeypatch):
    server, room = run_of(monkeypatch, players=3)
    plays(server, room, "p1", 1, 50)
    send_from(server, room, "p1", {"t": "leave", "h": "p1a-1"})
    assert room.code in server.rooms and room.started
    assert room.run_host_slot == 2 and room.host() is client(room, "p2")
    for cid in ("p2", "p3"):
        (gone,) = server.got(client(room, cid), "player_left")
        assert gone["slot"] == 1 and gone["last"]["s"] == 1
        assert not told(server, client(room, cid).listen_port, "error")


def test_a_run_that_nobody_is_left_in_is_over(monkeypatch):
    """The other one waits in the camp: there was no way out of a run without players."""
    server, room = run_of(monkeypatch)
    send_from(server, room, "p1", {"t": "endrun"})
    send_from(server, room, "p1", {"t": "ready", "ready": True})
    assert room.started
    send_from(server, room, "p2", {"t": "leave"})
    assert not room.started and client(room, "p1").ready
    assert told(server, 201, "lobby")[-1]["started"] is False


def test_nobody_in_the_run_hears_of_one_who_only_waited(monkeypatch):
    """Player 3 left the run on 1-1. Who came in later has got the same place, and goes again: a
    second word about the slot, without any input, would move the frame that player 3 is gone from."""
    server, room = run_of(monkeypatch, players=3)
    plays(server, room, "p3", 1, 50)
    send_from(server, room, "p3", {"t": "leave"})
    joins(server, room, "p4", 204)
    assert client(room, "p4").slot == 3
    send_from(server, room, "p4", {"t": "leave"})
    assert len(server.got(client(room, "p1"), "player_left")) == 1
    assert [p["slot"] for p in told(server, 201, "lobby")[-1]["players"]] == [1, 2]


def test_a_leave_of_the_connection_before_is_none(monkeypatch):
    server, room = run_of(monkeypatch)
    send_from(server, room, "p2", {"t": "leave", "h": "p2a-1"})
    joins(server, room, "p2", 202, h="p2a-2")
    send_from(server, room, "p2", {"t": "leave", "h": "p2a-1"})  # they say it three times
    assert "p2" in room.clients


# -------------------------------------------------------------------- and comes back


def test_a_game_that_crashed_gets_its_place_back(monkeypatch):
    server, room = run_of(monkeypatch)
    server.later(room, srv.RUN_TIMEOUT_S + 1, quiet=("p1",))
    assert "p1" not in room.clients and room.started and room.run_host_slot == 2
    joins(server, room, "p3", 203)
    assert client(room, "p3").slot == 3, "that place belongs to somebody who may come back"
    joins(server, room, "p1", 301, h="p1b-1")
    p1 = client(room, "p1")
    assert p1.slot == 1 and p1.left_run and p1.late_pending, "in the camp for now"
    assert room.run_host_slot == 2, "the run is not theirs to host"


def test_a_place_is_kept_for_two_minutes_and_given_away_when_the_room_is_full(monkeypatch):
    server, room = run_of(monkeypatch)
    server.later(room, srv.RUN_TIMEOUT_S + 1, quiet=("p1",))
    for n in (3, 4, 5):
        joins(server, room, f"p{n}", 200 + n)
    assert [client(room, f"p{n}").slot for n in (3, 4, 5)] == [3, 4, 1]
    send_from(server, room, "p5", {"t": "leave"})
    server.later(room, srv.PLACE_KEPT_S)
    send_from(server, room, "p4", {"t": "leave"})
    joins(server, room, "p6", 206)
    assert client(room, "p6").slot == 1


def test_a_stranger_from_the_matchmaking_does_not_get_a_kept_place(monkeypatch):
    server, room = run_of(monkeypatch, players=4, public=True)
    server.later(room, srv.RUN_TIMEOUT_S + 1, quiet=("p3",))
    ask = dict(CAPS, started=1)
    server.on_matchmake(hello("matchmake", "p9", 209, h="p9a-1", **ask), addr(209))
    assert [m["err"] for m in told(server, 209, "error")] == ["no_started_game"]
    server.on_matchmake(hello("matchmake", "p3", 303, h="p3b-1", **ask), addr(303))
    assert client(room, "p3").slot == 3


@pytest.mark.parametrize("silence", [4, srv.RUN_TIMEOUT_S + 1, 40])
@pytest.mark.parametrize("players", [1, 3])
def test_back_into_a_public_game_without_its_code(monkeypatch, silence, players):
    """MATCHMAKING finds no lobby, and they choose a game in progress. If their game was started
    again before this relay had missed it, they had lost their place, and the last one of a room
    the room."""
    server, room = run_of(monkeypatch, players=players, public=True)
    other = server.rooms["AAAA"] = srv.Room("AAAA", room.mod_name, room.mod_version)
    other.public = other.started = True  # (nobody has reported a ping: the first by name is the best)
    server.later(room, silence, quiet=("p1",))
    for n, how in enumerate(("find", "started"), 1):
        server.on_matchmake(hello("matchmake", "p1", 301, h=f"p1b-{n}", **{how: 1}, **CAPS), addr(301))
    assert [m["err"] for m in told(server, 301, "error")] == ["no_unstarted_game"]
    p1 = client(room, "p1")
    assert p1.slot == 1 and room.host() is p1 and p1.push_addr == addr(301)
    assert room.started is (players > 1) and p1.left_run is (players > 1)
    assert not other.clients


@pytest.mark.parametrize("silence", [4, srv.CLIENT_TIMEOUT_S + 1])
@pytest.mark.parametrize("players", [1, 4])
def test_back_into_the_public_lobby_they_were_in(monkeypatch, silence, players):
    """It is full only as long as the one who asks is still counted."""
    server, room = lobby_of(monkeypatch, players=players, public=True)
    server.later(room, silence, quiet=("p1",))
    server.on_matchmake(hello("matchmake", "p1", 301, h="p1b-1", find=1, **CAPS), addr(301))
    assert list(server.rooms) == [room.code] and client(room, "p1").push_addr == addr(301)
    assert client(room, "p1").slot == 1 and room.host() is client(room, "p1")


def test_a_search_that_finds_nothing_moves_nobody(monkeypatch):
    server, room = run_of(monkeypatch, players=2)
    server.later(room, 4, quiet=("p1",))
    was = client(room, "p1")
    for n, how in enumerate(("find", "started"), 1):
        server.on_matchmake(hello("matchmake", "p1", 301, h=f"p1b-{n}", **{how: 1}, **CAPS), addr(301))
    assert [m["err"] for m in told(server, 301, "error")] == ["no_unstarted_game", "no_started_game"]
    assert client(room, "p1") is was, "the room is a friend's, and its code may be the next thing they type"
    server.on_matchmake(hello("matchmake", "p1", 301, h="p1b-3", **CAPS), addr(301))
    assert "p1" not in room.clients and "p1" not in room.places and len(server.rooms) == 2


def test_a_game_that_was_started_again_before_it_was_missed(monkeypatch):
    """It was loading: a minute of grace. The run goes on without it, for the others at once."""
    server, room = run_of(monkeypatch)
    send_from(server, room, "p1", {"t": "loading"})
    server.later(room, 5, quiet=("p1",))
    joins(server, room, "p1", 301, h="p1b-1")
    (gone,) = server.got(client(room, "p2"), "player_left")
    p1 = client(room, "p1")
    assert gone["slot"] == 1 and p1.slot == 1 and p1.push_addr == addr(301)
    assert p1 not in room.in_run() and room.run_host_slot == 2 and room.started and room.host() is p1
    assert p1.next_client_seq == 1 and told(server, 301, "joined")[-1]["base"] == room.event_seq


@pytest.mark.parametrize("players", [2, 4])
def test_its_heartbeat_is_there_before_its_hello(monkeypatch, players):
    """...because that one was lost or overtaken. It says no `h`, since that game is in no room yet, and it was taken for a word from the one that had
    crashed. So the id was in use, by the same player's own game, and in a full room there was no place until the crashed one had timed out (dev133)."""
    server, room = run_of(monkeypatch, players)
    server.later(room, 5, quiet=("p2",))
    heard = client(room, "p2").last_seen
    for n in range(3):
        server.on_ping({"t": "ping", "room": room.code, "cid": "p2", "at": n, "port": 0, "ln": 0}, addr(302))
    assert client(room, "p2").last_seen == heard and client(room, "p2").source_addr == addr(202)
    # It gets its answer, by which that game knows how good its line is
    assert [m for a, m in server.sent if a == addr(302)] == [{"t": "pong", "at": n} for n in range(3)] and not told(server, 202, "pong")
    joins(server, room, "p2", 302, h="p2b-1")
    assert not told(server, 302, "error") and len(told(server, 302, "joined")) == 1
    assert client(room, "p2").slot == 2 and client(room, "p2").push_addr == addr(302) and len(room.players()) == players


def test_a_heartbeat_of_somebody_nobody_knows(monkeypatch):
    server, room = run_of(monkeypatch)
    for word in ({"room": room.code, "cid": "p9"}, {"room": "QQQQ", "cid": "p1"}, {"room": "", "cid": "p1"}):
        server.on_ping({"t": "ping", "at": 1, "port": 0, "ln": 0, **word}, addr(302))
    assert not [m for a, m in server.sent if a == addr(302)]


def test_a_heartbeat_of_a_game_from_before_dev131(monkeypatch):
    """It never says which connection it is from, in no word."""
    server = back.Relay(monkeypatch)
    server.on_create(hello("create", "p1", 201), addr(201))
    room, = server.rooms.values()
    server.clock += 5
    send_from(server, room, "p1", {"t": "ping", "at": 1})
    assert client(room, "p1").last_seen == server.clock and told(server, 201, "pong")


def test_the_same_game_may_leave_and_come_back_at_once(monkeypatch):
    """The three datagrams of its leave were all lost."""
    server, room = run_of(monkeypatch)
    joins(server, room, "p2", 202, h="p2a-2")
    assert len(server.got(client(room, "p1"), "player_left")) == 1
    assert client(room, "p2").slot == 2 and client(room, "p2").left_run


def test_the_only_player_of_a_room_may_come_back_to_it(monkeypatch):
    server, room = run_of(monkeypatch, players=1)
    server.later(room, 4, quiet=("p1",))
    joins(server, room, "p1", 301, h="p1b-1")
    assert room.code in server.rooms and not room.started, "a run without players is over"
    assert client(room, "p1").slot == 1 and not client(room, "p1").late_pending


def test_two_games_with_one_id_do_not_take_each_others_place(monkeypatch):
    """A copied pack folder. The second one takes another id for this launch (Network.onIdInUse)."""
    server, room = run_of(monkeypatch)
    joins(server, room, "p2", 302, h="other-1")
    assert [m["err"] for m in told(server, 302, "error")] == ["id_in_use"]
    assert client(room, "p2").hello == "p2a-1" and client(room, "p2") in room.in_run()
    server.on_create(hello("create", "p2", 302, h="other-1", **CAPS), addr(302))
    server.on_matchmake(hello("matchmake", "p2", 302, h="other-1", **CAPS), addr(302))
    assert [m["err"] for m in told(server, 302, "error")] == ["id_in_use"] * 3
    assert list(server.rooms) == [room.code]


def test_who_hosts_a_new_room_is_out_of_the_one_before(monkeypatch):
    server, room = run_of(monkeypatch)
    server.on_create(hello("create", "p2", 202, h="p2a-2", **CAPS), addr(202))
    assert len(server.rooms) == 2 and "p2" not in room.clients
    assert len(server.got(client(room, "p1"), "player_left")) == 1
    joined = told(server, 202, "joined")[-1]
    assert joined["room"] != room.code and joined["slot"] == 1


def test_a_game_the_relay_does_not_know_any_more_hears_it(monkeypatch):
    server, room = run_of(monkeypatch)
    server.later(room, srv.RUN_TIMEOUT_S + 1, quiet=("p2",))
    server.on_ping({"t": "ping", "room": room.code, "cid": "p2", "at": 1, "port": 0, "h": "p2a-1"}, addr(202))
    assert told(server, 202, "gone") == [{"t": "gone", "room": room.code, "h": "p2a-1"}]
    assert "p2" not in room.clients, "a heartbeat is not a hello"


def test_a_connection_that_is_over_hears_it_and_moves_nothing(monkeypatch):
    """Two games with one id, one of which has taken the other's place while that was loading."""
    server, room = run_of(monkeypatch)
    server.later(room, 4, quiet=("p2",))
    joins(server, room, "p2", 302, h="other-1")
    server.sent.clear()
    server.on_ping({"t": "ping", "room": room.code, "cid": "p2", "at": 1, "port": 202, "h": "p2a-1"}, addr(202))
    assert [m["h"] for m in told(server, 202, "gone")] == ["p2a-1"]
    assert client(room, "p2").push_addr == addr(302) and not told(server, 302, "pong")


# --------------------------------------------------------------- one who takes for ever


def loads(server, room, cid, seconds, s=1):
    """This player's machine needs so long for the floor behind screen `s`."""
    plays(server, room, cid, s, 300)
    send_from(server, room, cid, {"t": "loading", "b": 1})
    server.later(room, seconds, quiet=(cid,))
    plays(server, room, cid, s + 1, 10)


def test_nobody_waits_a_minute_for_a_game_that_died_in_a_load(monkeypatch):
    server, room = run_of(monkeypatch)
    loads(server, room, "p1", 4)
    for cid in ("p1", "p2"):
        send_from(server, room, cid, {"t": "loading", "b": 1})
    server.later(room, 30, quiet=("p1", "p2"))
    assert len(room.in_run()) == 2, "everybody is loading: that may take its time"
    server.later(room, srv.LOADING_ALONE_S - 1, quiet=("p1",))
    assert client(room, "p1") in room.in_run()
    server.later(room, 1.5, quiet=("p1",))
    assert "p1" not in room.clients
    assert [e["slot"] for e in server.got(client(room, "p2"), "player_left")] == [1]


@pytest.mark.parametrize("load, waits", [(None, 60), (3, 22), (10, 32), (15, 47), (25, 60), (40, 60)])
def test_a_machine_that_needs_long_for_a_floor_is_not_taken_for_a_dead_one(monkeypatch, caplog, load, waits):
    """One that needed 25 seconds for every floor was put out of the run at every door. Nobody can know what
    a machine needs until it has loaded something. From then on three times that is long enough."""
    caplog.set_level("INFO")
    server, room = run_of(monkeypatch)
    if load is not None:
        loads(server, room, "p1", load)
        assert client(room, "p1") in room.in_run()
        loads(server, room, "p1", 2, s=2)  # the transition is quick everywhere
    send_from(server, room, "p1", {"t": "loading", "b": 1})
    server.later(room, waits - 0.5, quiet=("p1",))
    assert client(room, "p1") in room.in_run()
    server.later(room, 1.5, quiet=("p1",))
    assert "p1" not in room.clients
    line, = [r.getMessage() for r in caplog.records if "timed out" in r.getMessage()]
    assert line.endswith("in a load. The longest before took it %s s" % load if load is not None else
                         "in the first load that this relay saw of that machine"), line


def test_a_simulation_server_is_nobody_who_waits(monkeypatch):
    """The only player's machine needs its time, and nobody stands still for it."""
    server, room = back.playing(monkeypatch, players=1)
    loads(server, room, "p1", 3)
    loads(server, room, "p1", 50, s=2)
    assert client(room, "p1") in room.in_run() and client(room, "p1").place[0] == 3


def test_somebody_who_loads_slowly_is_not_dropped_for_it(monkeypatch):
    server, room = run_of(monkeypatch)
    for floor in range(3):
        for cid in ("p1", "p2"):
            send_from(server, room, cid, {"t": "loading"})
        server.later(room, 4, quiet=("p1", "p2"))
        server.later(room, srv.LOADING_ALONE_S - 2, quiet=("p1",))
        server.later(room, 1)
    assert client(room, "p1") in room.in_run()


@pytest.mark.parametrize("behind", [1, 3, 12])
def test_an_input_that_comes_after_the_notice_does_not_take_it_back(monkeypatch, behind):
    """Random rooms: a machine that took nine seconds for a floor was out of the run after eight. It had
    said that it loads, and the last input it had sent before came after that."""
    server, room = run_of(monkeypatch)
    loads(server, room, "p1", 4)
    for cid in ("p1", "p2"):
        plays(server, room, cid, 2, 300 - behind)
    send_from(server, room, "p1", {"t": "loading", "b": 1})
    send_from(server, room, "p1", {"t": "loading"})  # (sent before it, too)
    for f in range(301 - behind, 301):
        plays(server, room, "p1", 2, f)
    server.later(room, srv.PLAYER_QUIET_S + srv.LOADING_ALONE_S - 1, quiet=("p1",))
    assert client(room, "p1") in room.in_run()
    server.later(room, 2, quiet=("p1",))
    assert "p1" not in room.clients, "but not for ever"


@pytest.mark.parametrize("s, f", [(1, 340), (2, 10)], ids=["it plays on", "on the next screen"])
def test_a_game_that_is_back_from_loading_has_no_more_time_than_others(monkeypatch, s, f):
    server, room = run_of(monkeypatch)
    for cid in ("p1", "p2"):
        plays(server, room, cid, 1, 300)
    send_from(server, room, "p1", {"t": "loading", "b": 1})
    server.later(room, 3, quiet=("p1",))
    plays(server, room, "p1", s, f)
    server.later(room, srv.RUN_TIMEOUT_S + 0.5, quiet=("p1",))
    assert "p1" not in room.clients


def test_nor_one_that_stands_at_a_door(monkeypatch):
    """A game that is held there says all the time that it is about to load, and sends its last inputs
    again. If it closes there, the others waited 22 seconds for it."""
    server, room = run_of(monkeypatch)
    for _ in range(20):
        for cid in ("p1", "p2"):
            send_from(server, room, cid, {"t": "loading"})
            plays(server, room, cid, 2, 90)
        server.later(room, 0.5)
    server.later(room, srv.RUN_TIMEOUT_S + 0.5, quiet=("p1",))
    assert "p1" not in room.clients


def test_nor_one_that_is_back_from_loading_the_next_run(monkeypatch):
    """Its screens are counted from one again."""
    server, room = run_of(monkeypatch)
    for cid in ("p1", "p2"):
        plays(server, room, cid, 9, 700)
        send_from(server, room, cid, {"t": "loading", "b": 1})
    send_from(server, room, "p1", {"t": "restart"})
    for cid in ("p1", "p2"):
        plays(server, room, cid, 1, 10)
    server.later(room, srv.RUN_TIMEOUT_S + 0.5, quiet=("p1",))
    assert "p1" not in room.clients


def has_died(server, room, cid, s, f):
    """Everybody is dead on this player's game, and it has loaded the death screen."""
    send_from(server, room, cid, {"t": "loading", "b": 1})
    send_from(server, room, cid, {"t": "endrun", "e": room.input_epoch, "s": s, "f": f})
    send_from(server, room, cid, {"t": "ping"})


def after_the_wipe(monkeypatch, players=2):
    server, room = run_of(monkeypatch, players)
    for c in room.players():
        plays(server, room, c.client_id, 1, 300)
        has_died(server, room, c.client_id, 1, 300)
    assert not room.started
    return server, room


@pytest.mark.parametrize("players", [2, 3])
def test_a_game_that_died_as_the_death_screen_came(monkeypatch, players):
    """Nobody plays in that run any more. The others have said how it ended for them, and wait to hear whether it is over: for a minute, until
    dev132, and as long nobody could begin the next one."""
    server, room = run_of(monkeypatch, players)
    others = [c.client_id for c in room.players()][1:]
    loads(server, room, "p1", 4)
    for c in room.players():
        plays(server, room, c.client_id, 2, 300)
    send_from(server, room, "p1", {"t": "loading", "b": 1})
    for cid in others:
        has_died(server, room, cid, 2, 300)
    assert room.started and [m["st"] for m in told(server, 202, "ended")] == ["wait"]
    server.later(room, srv.PLAYER_QUIET_S + srv.LOADING_ALONE_S - 0.5, quiet=("p1",))
    assert room.started and client(room, "p1") in room.in_run()
    server.later(room, 1, quiet=("p1",))
    assert not room.started and "p1" not in room.clients


@pytest.mark.parametrize("died", [{}, {"s": 1, "f": 300}])
def test_somebody_who_has_left_the_run_does_not_wait_for_who_is_in_it(monkeypatch, died):
    """They are in the camp, and the one who plays loads a floor. `died`: they had died on their own game alone, and the other one plays on."""
    server, room = run_of(monkeypatch)
    loads(server, room, "p1", 4)
    send_from(server, room, "p2", {"t": "endrun", "e": room.input_epoch, **died})
    assert room.started and not died or told(server, 202, "ended")[-1]["st"] == "on"
    send_from(server, room, "p1", {"t": "loading", "b": 1})
    server.later(room, srv.LOADING_GRACE_S - 1, quiet=("p1",))
    assert client(room, "p1") in room.in_run()


def test_a_ping_that_was_overtaken_by_the_notice_of_a_load(monkeypatch):
    """It was sent before the engine stopped running any Lua, and says nothing about the load."""
    server, room = run_of(monkeypatch)
    plays(server, room, "p1", 1, 300)
    send_from(server, room, "p1", {"t": "loading", "b": 1})
    send_from(server, room, "p1", {"t": "ping"})
    server.later(room, 30, quiet=("p1",))
    assert client(room, "p1") in room.in_run()


def test_the_servers_game_still_plays_the_run_that_is_over_for_the_players(monkeypatch):
    """It is behind them, and loads its next floor. Nobody waits for it, and it has its time."""
    server, room = back.playing(monkeypatch, players=1)
    send_from(server, room, "sim", {"t": "loading", "b": 1})
    has_died(server, room, "p1", 1, 300)
    assert not room.started and room.sim_in_run
    send_from(server, room, "sim", {"t": "ping"})
    server.later(room, 30, quiet=("sim",))
    assert "sim" in room.clients


def test_a_run_that_begins_gives_a_silent_servers_game_no_more_time(monkeypatch):
    """It may be closed. Nobody waits for it, but as long as it is in the room it could be taken for one that comes back."""
    server, room = back.playing(monkeypatch, players=1)
    has_died(server, room, "p1", 1, 300)
    server.later(room, 10, quiet=("sim",))
    send_from(server, room, "p1", {"t": "restart", "n": "r1", "from": "death"})
    assert room.started and "sim" in room.clients
    server.later(room, srv.CLIENT_TIMEOUT_S - 9, quiet=("sim",))
    assert "sim" not in room.clients


# --------------------------------------------------------- nobody at all is heard


def test_a_room_nobody_is_heard_in_stays_with_its_run(monkeypatch):
    """The relay's own line was gone for nine seconds, or one that they all share. Every room was closed,
    and there was nothing to come back to."""
    server, room = run_of(monkeypatch, players=3)
    server.later(room, 14, quiet=("p1", "p2", "p3"))
    assert room.code in server.rooms and room.started and len(room.in_run()) == 3
    # one is heard first. The others have as long from there on as anybody has
    server.later(room, srv.RUN_TIMEOUT_S - 0.5, quiet=("p2", "p3"))
    server.later(room, 1, quiet=("p3",))
    assert [c.client_id for c in room.in_run()] == ["p1", "p2"]


def test_but_not_for_ever(monkeypatch):
    """Their games look for it for a minute after they have given up on it themselves, at 30 seconds."""
    server, room = run_of(monkeypatch)
    server.later(room, 91, quiet=("p1", "p2"))
    assert room.code in server.rooms
    server.later(room, 5, quiet=("p1", "p2"))
    assert room.code not in server.rooms


def test_they_all_come_back_with_new_connections(monkeypatch):
    server, room = run_of(monkeypatch)
    server.later(room, 20, quiet=("p1", "p2"))
    for n in (1, 2):
        joins(server, room, f"p{n}", 200 + n, h=f"p{n}a-2")
    assert room.code in server.rooms and len(room.clients) == 2 and [client(room, f"p{n}").slot for n in (1, 2)] == [1, 2]
    assert not room.started, "nobody is left in that run"
    assert room.host() is client(room, "p1")


def test_a_stranger_does_not_wait_for_somebody_who_is_gone(monkeypatch):
    """Somebody opened a room and their game closed. A friend has the code."""
    server, room = lobby_of(monkeypatch, players=1)
    server.later(room, srv.CLIENT_TIMEOUT_S + 5, quiet=("p1",))
    assert room.code in server.rooms
    joins(server, room, "p2", 202)
    server.later(room, srv.CLIENT_TIMEOUT_S + 1, quiet=("p1",))
    assert list(room.clients) == ["p2"]


def test_a_room_whose_host_never_answered_is_not_kept(monkeypatch):
    """A hello from an address that is not theirs, or a game that closed right after it."""
    server = back.Relay(monkeypatch)
    server.on_create(hello("create", "p1", 201, h="p1a-1", **CAPS), addr(201))
    (room,) = server.rooms.values()
    server.later(room, srv.CLIENT_TIMEOUT_S - 1, quiet=("p1",))
    assert server.rooms
    server.later(room, 2, quiet=("p1",))
    assert not server.rooms


def test_nobody_is_sent_into_a_room_where_nobody_is_heard(monkeypatch):
    server, room = lobby_of(monkeypatch, players=1, public=True)
    open_rooms = lambda: server.matchmake_candidates(room.mod_name, room.mod_version, started=False)
    assert open_rooms() == [room]
    server.later(room, srv.PLAYER_QUIET_S + 1, quiet=("p1",))
    assert open_rooms() == []
    server.on_matchmake(hello("matchmake", "p2", 202, h="p2a-1", **CAPS), addr(202))
    assert "p2" not in room.clients and len(server.rooms) == 2
    server.later(room, 0.5)
    assert room in open_rooms()


# ------------------------------------------------- the connection before this one


def test_a_hello_from_before_comes_late(monkeypatch):
    """They have left that room and are in another. The old hello threw them out there."""
    server, room = run_of(monkeypatch)
    late = hello("join", "p2", 202, room=room.code, h="p2a-1", **CAPS)
    send_from(server, room, "p2", {"t": "leave", "h": "p2a-1"})
    server.on_create(hello("create", "p2", 202, h="p2a-2", **CAPS), addr(202))
    other = next(r for r in server.rooms.values() if r is not room)
    server.on_join(late, addr(202))
    assert "p2" in other.clients and "p2" not in room.clients
    server.on_join(hello("join", "p2", 202, room=room.code, h="p2a-10", **CAPS), addr(202))
    assert "p2" in room.clients and other.code not in server.rooms, "(ten comes after two)"


def test_a_room_opened_as_the_one_before_closes(monkeypatch):
    """A relay that a game started for itself ends with its last room. Not with the next one in it."""
    server = back.Relay(monkeypatch)
    server.dedicated = False
    for n, kind in enumerate(("create", "create", "matchmake"), 1):
        getattr(server, "on_" + kind)(hello(kind, "p1", 201, h=f"p1a-{n}", **CAPS), addr(201))
        assert len(server.rooms) == 1 and not server.shutdown
    send_from(server, next(iter(server.rooms.values())), "p1", {"t": "leave"})
    assert server.shutdown and not server.rooms


# ------------------------------------------------------------------- what may be lost


def test_a_lobby_message_that_was_lost_comes_again_with_the_next_heartbeat(monkeypatch):
    server, room = lobby_of(monkeypatch)
    n = told(server, 201, "lobby")[-1]["n"]
    send_from(server, room, "p2", {"t": "ready", "ready": True})
    latest = told(server, 201, "lobby")[-1]
    assert latest["n"] != n
    server.sent.clear()
    send_from(server, room, "p1", {"t": "ping", "at": 1, "ln": n})
    assert told(server, 201, "lobby") == [latest] and not told(server, 202, "lobby")
    server.sent.clear()
    send_from(server, room, "p1", {"t": "ping", "at": 2, "ln": latest["n"]})
    send_from(server, room, "p1", {"t": "ping", "at": 3})
    assert told(server, 201, "lobby") == []


def test_what_everybody_has_heard_is_let_go_of(monkeypatch):
    server, room = run_of(monkeypatch)
    for n in range(50):
        send_from(server, room, "p1", {"t": "event", "k": "chat", "p": {}, "cseq": n + 1,
                                       "epoch": room.input_epoch})
    assert len(room.event_log) >= 50
    server.later(room, 1, quiet=("p2",))
    assert len(room.event_log) == 50, "player 2 has not acknowledged them"
    server.later(room, 1)
    assert room.event_log == []
    send_from(server, room, "p1", {"t": "event", "k": "chat", "p": {}, "cseq": 51, "epoch": room.input_epoch})
    assert len(server.got(client(room, "p2"), "chat")) == 51


# ------------------------------------------------------------- the end of a run, and again


def ends(server, room, cid, s=None, f=None, e=None):
    server.sent.clear()
    send_from(server, room, cid, {"t": "endrun", "e": e or room.input_epoch, "s": s, "f": f})
    return [m["st"] for m in told(server, client(room, cid).listen_port, "ended")]


def test_a_party_that_dies_together_stays_together(monkeypatch):
    """Player 2's game is a second and a half behind. Player 1's asked once, saw a run that went
    on, and left the room three seconds later."""
    server, room = run_of(monkeypatch)
    plays(server, room, "p1", 3, 700)
    plays(server, room, "p2", 3, 610)
    assert ends(server, room, "p1", 3, 700) == ["wait"]
    server.later(room, 5)
    assert ends(server, room, "p1", 3, 700) == ["wait"]
    plays(server, room, "p2", 3, 700)
    assert ends(server, room, "p1", 3, 700) == ["wait"]
    e = room.input_epoch
    assert ends(server, room, "p2", 3, 700) == ["over"]
    assert not room.started
    assert ends(server, room, "p1", 3, 700, e=e) == ["over"], "its own question may be asked again"


def test_somebody_who_gave_up_hears_that_the_others_play_on(monkeypatch):
    server, room = run_of(monkeypatch, players=3)
    for cid in ("p1", "p2"):
        plays(server, room, cid, 3, 700)
    plays(server, room, "p3", 3, 500)
    assert ends(server, room, "p3", 3, 500) == ["on"]
    assert room.started and client(room, "p3") not in room.in_run()
    # who is a screen on has somebody alive as well
    plays(server, room, "p1", 5, 3)
    assert ends(server, room, "p2", 3, 990) == ["on"]


@pytest.mark.parametrize("ahead, known", [(srv.ENDED_FRAMES - 5, "wait"), (srv.ENDED_FRAMES + 5, "on")])
def test_a_game_that_is_a_moment_ahead_may_still_end(monkeypatch, ahead, known):
    """Everybody dies at the same frame, and what a game says about it is on its way for a while."""
    server, room = run_of(monkeypatch)
    plays(server, room, "p1", 3, 700)
    plays(server, room, "p2", 3, 700 + ahead + 1)  # (the relay counts what it has been told of)
    assert ends(server, room, "p1", 3, 700) == [known]


def test_who_leaves_a_run_without_dying_is_told_that_it_goes_on(monkeypatch):
    server, room = run_of(monkeypatch)
    assert ends(server, room, "p1") == ["on"]
    assert ends(server, room, "p2") == ["over"]


def test_a_late_word_about_the_run_before_does_not_end_this_one(monkeypatch):
    server, room = run_of(monkeypatch)
    old = room.input_epoch
    server.later(room, 5)
    send_from(server, room, "p2", {"t": "restart", "n": "again", "e": old})
    assert room.input_epoch != old
    assert ends(server, room, "p1", 3, 700, e=old) == ["over"]
    send_from(server, room, "p1", {"t": "reset", "e": old})
    assert room.started and len(room.in_run()) == 2
    # and a restart that was asked for in it is served already
    epoch = room.input_epoch
    server.later(room, 5)
    send_from(server, room, "p1", {"t": "restart", "n": "mine", "e": old})
    assert room.input_epoch == epoch


@pytest.mark.parametrize("goes_on", [False, True])
def test_a_restart_waits_until_it_is_known_whether_the_run_is_over(monkeypatch, goes_on):
    """Everybody is dead on player 1's game, player 2's is some seconds behind, and player 1 presses
    Quick Restart on the death screen. Their game asks again every 1.5 seconds. Until the end is known
    there is no answer; then there is a new run, or it is not theirs to ask for."""
    server, room = run_of(monkeypatch)
    server.later(room, 5)
    plays(server, room, "p1", 3, 700)
    plays(server, room, "p2", 3, 610)
    assert ends(server, room, "p1", 3, 700) == ["wait"]
    epoch = room.input_epoch
    ask = {"t": "restart", "n": "r1", "from": "death", "e": epoch}
    send_from(server, room, "p1", ask)
    assert room.input_epoch == epoch and not told(server, 201, "error")
    plays(server, room, "p2", 3, 800 if goes_on else 700)
    if not goes_on:
        assert ends(server, room, "p2", 3, 700) == ["over"]
    send_from(server, room, "p1", ask)
    assert (room.input_epoch != epoch) is not goes_on and room.started
    assert [m["err"] for m in told(server, 201, "error")] == ["not_host"] * goes_on


def test_a_restart_from_a_death_screen_the_relay_has_not_heard_of(monkeypatch):
    """Everybody died, on one game. It says so and asks for the next run. The first of the two was
    lost, and everybody's run began again."""
    server, room = run_of(monkeypatch)
    began = room.input_epoch
    ask = {"t": "restart", "n": "r7", "from": "death", "e": began}
    send_from(server, room, "p2", ask)
    assert room.input_epoch == began
    for cid in ("p1", "p2"):
        send_from(server, room, cid, {"t": "endrun", "e": began, "s": 1, "f": 100})
    send_from(server, room, "p2", ask)
    assert room.input_epoch != began and room.started


def test_who_waits_in_the_camp_does_not_end_the_run(monkeypatch):
    server, room = run_of(monkeypatch)
    joins(server, room, "p3", 203)
    send_from(server, room, "p3", {"t": "reset", "e": room.input_epoch})
    assert room.started
    send_from(server, room, "p2", {"t": "reset", "e": room.input_epoch})
    assert not room.started


def test_an_older_game_ends_its_run_as_ever(monkeypatch):
    server, room = run_of(monkeypatch)
    for cid in ("p1", "p2"):
        send_from(server, room, cid, {"t": "endrun"})
    assert not room.started and not told(server, 201, "ended")


def test_a_run_that_has_just_begun_can_begin_once_more(monkeypatch):
    """If a game says that it means this one, it has heard of it. (What the room's host has reached meanwhile: src/saveShare.lua.) Of an older game nobody knows
    that, and if two press at the same moment it is one run."""
    server, room = run_of(monkeypatch)
    epoch = room.input_epoch
    send_from(server, room, "p1", {"t": "restart", "n": "a", "e": epoch})
    began = room.input_epoch
    assert began != epoch
    send_from(server, room, "p2", {"t": "restart", "n": "b"})
    send_from(server, room, "p2", {"t": "restart", "n": "c", "e": epoch})
    send_from(server, room, "p1", {"t": "restart", "n": "a", "e": began})
    assert room.input_epoch == began
    send_from(server, room, "p1", {"t": "restart", "n": "d", "e": began})
    assert room.input_epoch not in (epoch, began) and room.started


def test_two_players_who_give_their_requests_the_same_name(monkeypatch):
    """Each game counts its own requests. The second player's first one was taken for a resend."""
    server, room = run_of(monkeypatch)
    for n, cid in enumerate(("p1", "p2")):
        server.later(room, 5)
        epoch = room.input_epoch
        send_from(server, room, cid, {"t": "restart", "n": "1", "e": epoch})
        assert room.input_epoch != epoch, cid
        served = room.input_epoch
        server.later(room, 5)
        send_from(server, room, cid, {"t": "restart", "n": "1", "e": epoch})
        assert room.input_epoch == served


def test_after_a_wipe_anybody_may_start_again_from_the_death_screen(monkeypatch):
    server, room = run_of(monkeypatch)
    for cid in ("p1", "p2"):
        send_from(server, room, cid, {"t": "endrun"})
    server.later(room, 5)
    send_from(server, room, "p2", {"t": "restart", "n": "a", "from": "camp"})
    assert not room.started, "the camp's start is the host's"
    assert told(server, 202, "error")[-1]["err"] == "not_host"
    send_from(server, room, "p2", {"t": "restart", "n": "b", "from": "death"})
    assert room.started
