"""dev89, the relay's half: a simulation server starts each run from the players' screen.

Room MQWI (dev88). The party wiped at 2-1; the players Quick-Restarted from their
death screens, while the server, its own party dead too, had already gone from its
death screen to the camp. Same seed, same inputs: 1-1 matched, and 1-2 generated
differently on the server (Spelunky 2.5 decides a floor partly from where the game has
been), so the server stepped out, and the players saw it go. Its extra camp load was
also the "server a second behind" after the restart.

So a run start names the players' screen (`from`: "camp", "death" or "level"), the
server says where its own game is (`at`), and the relay starts the run with the server
only when the two match -- waiting a moment while it is on its way (still finishing the
run that ended, or following the lobby host to the camp), or starting without it when
it cannot get there. And once every player has ended the run, the server gets a moment
to finish it in its own world before it is told the run is over: told at once, it ended
the run short of its own party's death and never reached the death screen.

Run:  python -m pytest tests/test_sim_restart_path.py -q
"""

from __future__ import annotations

import pathlib
import sys

import pytest

SERVER_DIR = pathlib.Path(__file__).resolve().parent.parent / "server"
sys.path.insert(0, str(SERVER_DIR))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import server as srv  # noqa: E402
from test_sim_server import (  # noqa: E402
    Recorder, addr, client, hello, send_from, sim_room,
)


def distinct_events(server, c):
    """The events sent to `c`, each once: unacked events are resent as time passes."""
    seen, out = set(), []
    for m in server.to(c):
        if m.get("t") == "event" and m["seq"] not in seen:
            seen.add(m["seq"])
            out.append(m)
    return out


def run_starts(server, c):
    return [m["p"] for m in distinct_events(server, c) if m["k"] == "run_start"]


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(srv, "now", c)
    return c


def ready_all(server, room):
    for c in room.players():
        send_from(server, room, c.client_id, {"t": "ready", "ready": True})


def at(server, room, where):
    send_from(server, room, "sim", {"t": "at", "w": where})


def door_start(server, room):
    ready_all(server, room)
    send_from(server, room, room.host().client_id, {"t": "start"})


def wipe(server, room):
    """Every player's party died: each ends the run, the room reopens."""
    for c in room.players():
        send_from(server, room, c.client_id, {"t": "endrun"})
    assert not room.started


def quick_restart(server, room, frm="death", nonce="r1"):
    room.last_restart_at = 0.0
    send_from(server, room, room.host().client_id, {"t": "restart", "n": nonce, "from": frm})


def lobby_pushes(server, c):
    return [m for m in server.to(c) if m.get("t") == "lobby"]


def kinds_to(server, c):
    return [m["k"] for m in distinct_events(server, c)]


def running_room(server, players=2):
    """A room whose server is in the camp and hosting a run started from it."""
    room = sim_room(server, players=players)
    at(server, room, "camp")
    door_start(server, room)
    assert room.started and room.sim_in_run
    at(server, room, "level")
    return room


# ------------------------------------------------------------------ `from`


def test_a_door_start_is_from_the_camp(clock):
    server = Recorder()
    room = running_room(server)
    payload = run_starts(server, client(room, "p1"))[-1]
    assert payload["from"] == "camp", "players are only ready in the camp"
    assert payload["host"] == srv.SIM_SLOT
    assert "simout" not in payload


def test_a_restart_names_the_screen_it_was_pressed_on(clock):
    server = Recorder()
    room = running_room(server)
    quick_restart(server, room, frm="level")
    assert run_starts(server, client(room, "p1"))[-1]["from"] == "level"


def test_a_restart_that_does_not_say_carries_no_from(clock):
    """An older client: nothing to compare, so the server takes it as it always did."""
    server = Recorder()
    room = running_room(server)
    room.last_restart_at = 0.0
    send_from(server, room, "p1", {"t": "restart", "n": "r9"})
    payload = run_starts(server, client(room, "p1"))[-1]
    assert "from" not in payload
    assert payload["host"] == srv.SIM_SLOT


@pytest.mark.parametrize("junk", ["menu", "", 7, None, ["death"], "DEATH"])
def test_a_from_that_is_not_a_screen_is_dropped(clock, junk):
    assert srv.parse_start_screen(junk) is None


# ------------------------------------------------------------------ `at`


def test_the_server_says_where_it_is(clock):
    server = Recorder()
    room = sim_room(server, players=1)
    assert client(room, "sim").at is None, "an older server never says"
    at(server, room, "death")
    assert client(room, "sim").at == "death"
    at(server, room, "other")
    assert client(room, "sim").at == "other"
    at(server, room, "nowhere")
    assert client(room, "sim").at == "other", "junk is ignored"


def test_nobody_waits_for_a_server_that_never_says_where_it_is(clock):
    """One from before dev89. Every run begins at once, and with it."""
    server = Recorder()
    room = sim_room(server)
    door_start(server, room)
    for n in range(3):
        assert room.started and room.sim_in_run and room.held_start is None and client(room, "sim").at is None
        assert run_starts(server, client(room, "p1"))[-1]["host"] == srv.SIM_SLOT and len(run_starts(server, client(room, "p1"))) == n + 1
        clock.t += 20
        for c in room.clients.values():
            c.last_seen = clock.t
        wipe(server, room)
        quick_restart(server, room, nonce="r%d" % n)


def test_only_the_server_says_where_it_is(clock):
    server = Recorder()
    room = sim_room(server, players=1)
    send_from(server, room, "p1", {"t": "at", "w": "camp"})
    assert client(room, "p1").at is None


def test_a_server_off_a_floor_has_ended_the_run(clock):
    """Its endrun is a single datagram; `at` is said every second."""
    server = Recorder()
    room = running_room(server)
    wipe(server, room)
    assert room.sim_in_run, "the server's own world has not ended the run yet"
    at(server, room, "death")
    assert not room.sim_in_run


@pytest.mark.parametrize("frm", ["death", "camp"])
def test_where_it_was_as_the_run_began(clock, frm):
    """dev133, a review. It says where it is every second. What it said just before it heard of the run is at the relay just after the start, which
    took that for the end of the run: nothing of what the run's world host said was passed on, and everybody stood at each door for 20 seconds."""
    server = Recorder()
    room = running_room(server) if frm == "death" else sim_room(server, players=2)
    if frm == "death":
        wipe(server, room)
    at(server, room, frm)
    quick_restart(server, room) if frm == "death" else door_start(server, room)
    assert room.started and room.sim_in_run
    for _ in range(2):  # (the start was lost on its way there, and is sent again)
        clock.t += 0.9
        at(server, room, frm)
    clock.t += 0.1
    at(server, room, "level")
    assert room.sim_in_run and client(room, "sim").at == "level"
    clock.t += 60
    at(server, room, frm)
    assert not room.sim_in_run, "that is no word from before any more"


# ------------------------------------------------------------------ the MQWI restart


def test_quick_restart_with_the_server_on_its_death_screen_starts_with_it(clock):
    server = Recorder()
    room = running_room(server)
    wipe(server, room)
    at(server, room, "death")  # its party died with theirs
    before = len(run_starts(server, client(room, "p1")))
    quick_restart(server, room)
    starts = run_starts(server, client(room, "p1"))
    assert len(starts) == before + 1, "no waiting: it is where they are"
    assert starts[-1]["host"] == srv.SIM_SLOT and starts[-1]["from"] == "death"
    assert room.sim_in_run and client(room, "sim").left_run is False


def test_quick_restart_waits_for_a_server_still_finishing_the_run(clock):
    server = Recorder()
    room = running_room(server)
    wipe(server, room)  # the server is a moment behind: still on its floor
    before = len(run_starts(server, client(room, "p1")))
    quick_restart(server, room)
    assert len(run_starts(server, client(room, "p1"))) == before, "held"
    assert room.held_start == {"frm": "death", "until": clock.t + srv.SIM_WAIT_S, "came": 3}, "the server and two players"
    assert lobby_pushes(server, client(room, "p1"))[-1]["hold"] is True, (
        "the players can say why nothing has happened yet"
    )
    assert not server.events(client(room, "sim"), "run_over"), (
        "it is finishing the run in its own world: run_over would cut it short"
    )
    clock.t += 0.6
    send_from(server, room, "sim", {"t": "endrun"})  # its party has died
    at(server, room, "death")
    starts = run_starts(server, client(room, "p1"))
    assert len(starts) == before + 1
    assert starts[-1]["host"] == srv.SIM_SLOT
    assert room.held_start is None
    assert lobby_pushes(server, client(room, "p1"))[-1]["hold"] is False
    assert not server.events(client(room, "sim"), "run_over"), "it ended the run itself"


def test_a_start_that_waited_until_nobody_was_left_to_play_it(clock):
    """Whoever is left came during the last run and has not been through a door yet. A run with nobody in it never ends (dev134)."""
    server = Recorder()
    room = running_room(server)
    room.public = True
    server.on_join(hello("join", "p3", 203, room=room.code), addr(203))
    wipe(server, room)
    quick_restart(server, room)
    for cid in ("p1", "p2"):
        send_from(server, room, cid, {"t": "leave"})
    clock.t += srv.SIM_WAIT_S + 0.1
    server.sim_upkeep(room)
    p3 = client(room, "p3")
    assert not room.started and room.held_start is None and not run_starts(server, p3)
    assert lobby_pushes(server, p3)[-1]["hold"] is False and lobby_pushes(server, p3)[-1]["started"] is False
    # and nothing of it is left: they may ask for one
    at(server, room, "camp")
    send_from(server, room, "p3", {"t": "restart", "n": 1, "from": "camp"})
    assert room.started and p3 in room.in_run() and room.run_host_slot == srv.SIM_SLOT


def test_the_servers_endrun_alone_does_not_release_a_death_restart(clock):
    """It is on its way to the death screen, not on it yet."""
    server = Recorder()
    room = running_room(server)
    wipe(server, room)
    before = len(run_starts(server, client(room, "p1")))
    quick_restart(server, room)
    send_from(server, room, "sim", {"t": "endrun"})
    assert len(run_starts(server, client(room, "p1"))) == before
    assert room.held_start is not None, (
        "still worth waiting for: its own game just ended the run"
    )


def test_a_server_that_never_gets_there_is_left_out(clock):
    server = Recorder()
    room = running_room(server)
    wipe(server, room)
    before = len(run_starts(server, client(room, "p1")))
    quick_restart(server, room)
    clock.t += srv.SIM_WAIT_S + 0.1
    server.sim_upkeep(room)
    starts = run_starts(server, client(room, "p1"))
    assert len(starts) == before + 1
    payload = starts[-1]
    assert payload["host"] == 1, "the room's host runs the world"
    assert payload["simout"] is True and payload["from"] == "death"
    assert client(room, "sim").left_run is True and not room.sim_in_run
    sim_kinds = kinds_to(server, client(room, "sim"))
    assert sim_kinds[-2:] == ["run_over", "run_start"], (
        "still in the run that ended, it is told that is over first, in order"
    )


def test_a_server_in_the_camp_cannot_take_a_death_restart(clock):
    """It went to the camp (it stepped out of the run); the players never did."""
    server = Recorder()
    room = running_room(server)
    send_from(server, room, "sim", {"t": "resign", "why": "x"})
    at(server, room, "camp")
    wipe(server, room)
    before = len(run_starts(server, client(room, "p1")))
    quick_restart(server, room)
    starts = run_starts(server, client(room, "p1"))
    assert len(starts) == before + 1, "nothing to wait for"
    assert starts[-1]["host"] == 1 and starts[-1]["simout"] is True


def test_a_long_finished_server_left_on_a_floor_is_left_out(clock):
    """It ended its run long ago and is still on a floor: not on its way anywhere."""
    server = Recorder()
    room = running_room(server)
    send_from(server, room, "sim", {"t": "endrun"})
    clock.t += srv.SIM_WAIT_S + 1
    wipe(server, room)
    before = len(run_starts(server, client(room, "p1")))
    quick_restart(server, room)
    assert len(run_starts(server, client(room, "p1"))) == before + 1
    assert run_starts(server, client(room, "p1"))[-1]["host"] == 1


# ------------------------------------------------------------------ the camp


def test_a_camp_start_waits_for_the_server_to_follow_the_party_there(clock):
    server = Recorder()
    room = running_room(server)
    wipe(server, room)
    at(server, room, "death")
    before = len(run_starts(server, client(room, "p1")))
    door_start(server, room)
    assert len(run_starts(server, client(room, "p1"))) == before, "held"
    clock.t += 1.5
    at(server, room, "camp")
    payload = run_starts(server, client(room, "p1"))[-1]
    assert len(run_starts(server, client(room, "p1"))) == before + 1
    assert payload["host"] == srv.SIM_SLOT and payload["from"] == "camp"


def test_a_camp_start_goes_without_a_server_that_does_not_arrive(clock):
    server = Recorder()
    room = running_room(server)
    wipe(server, room)
    at(server, room, "death")
    door_start(server, room)
    clock.t += srv.SIM_WAIT_S + 0.1
    server.sim_upkeep(room)
    payload = run_starts(server, client(room, "p1"))[-1]
    assert payload["host"] == 1 and payload["simout"] is True


def test_the_first_run_waits_for_a_server_still_booting(clock):
    server = Recorder()
    room = sim_room(server, players=2)
    at(server, room, "other")  # its main menu
    door_start(server, room)
    assert not room.started
    at(server, room, "camp")
    assert room.started and run_starts(server, client(room, "p1"))[-1]["host"] == srv.SIM_SLOT


def test_an_older_server_that_never_says_where_it_is_hosts_as_before(clock):
    server = Recorder()
    room = sim_room(server, players=2)
    door_start(server, room)
    assert room.started
    assert run_starts(server, client(room, "p1"))[-1]["host"] == srv.SIM_SLOT


# ------------------------------------------------------------------ a restart mid-run


def test_a_mid_run_restart_takes_the_server_in_the_run(clock):
    server = Recorder()
    room = running_room(server)
    before = len(run_starts(server, client(room, "p1")))
    quick_restart(server, room, frm="level")
    starts = run_starts(server, client(room, "p1"))
    assert len(starts) == before + 1
    assert starts[-1]["host"] == srv.SIM_SLOT
    assert "run_over" not in kinds_to(server, client(room, "sim")), (
        "it is IN the run being restarted: nothing to end first"
    )


def test_a_mid_run_restart_leaves_out_a_server_that_stepped_out(clock):
    """Its own floor is not the players' any more, whatever it is on."""
    server = Recorder()
    room = running_room(server)
    send_from(server, room, "sim", {"t": "resign", "why": "x"})
    before = len(run_starts(server, client(room, "p1")))
    quick_restart(server, room, frm="level")
    starts = run_starts(server, client(room, "p1"))
    assert len(starts) == before + 1, "nothing to wait for"
    assert starts[-1]["host"] == 1 and starts[-1]["simout"] is True


def test_a_restart_from_a_death_screen_mid_run_does_not_wait_for_the_server(clock):
    """The lobby host ended their own adventure and restarts from their death screen
    while the others still play: the server is on their floors and will not get there."""
    server = Recorder()
    room = running_room(server)
    before = len(run_starts(server, client(room, "p1")))
    quick_restart(server, room, frm="death")
    starts = run_starts(server, client(room, "p1"))
    assert len(starts) == before + 1 and room.held_start is None
    assert starts[-1]["host"] == 1 and starts[-1]["simout"] is True
    assert "run_over" not in kinds_to(server, client(room, "sim")), (
        "a run in progress is not ended by run_over: the run_start leaves it out itself"
    )


def test_a_restart_from_the_camp_mid_run_does_not_wait_for_the_server_either(clock):
    server = Recorder()
    room = running_room(server)
    quick_restart(server, room, frm="camp")
    assert room.held_start is None
    assert run_starts(server, client(room, "p1"))[-1]["host"] == 1


def test_a_stepped_out_server_on_its_way_to_the_camp_is_waited_for(clock):
    server = Recorder()
    room = running_room(server)
    send_from(server, room, "sim", {"t": "resign", "why": "x"})
    quick_restart(server, room, frm="camp")
    assert room.held_start is not None, "out of the run, it goes to the camp by itself"
    at(server, room, "camp")
    assert run_starts(server, client(room, "p1"))[-1]["host"] == srv.SIM_SLOT


def test_no_run_for_a_game_that_has_not_heard_that_the_server_is_there_again(clock):
    """Its game builds the floors too, and has to have what the mods are on (src/saveShare.lua)."""
    server = Recorder()
    room = sim_room(server)
    at(server, room, "camp")
    ready_all(server, room)
    heard = room.lobby_n
    clock.t += 60
    server.on_create(hello("create", "sim", 200, sim=1, h="another-1"), addr(200))
    at(server, room, "camp")
    assert client(room, "sim").came == 4
    send_from(server, room, "p1", {"t": "start", "ln": heard})
    assert not room.started and lobby_pushes(server, client(room, "p1"))[-1]["n"] == room.lobby_n
    send_from(server, room, "p1", {"t": "start", "ln": room.lobby_n})
    assert room.started and room.run_host_slot == srv.SIM_SLOT


# ------------------------------------------------------------------ while a start is held


def test_a_held_start_takes_no_second_request(clock):
    server = Recorder()
    room = running_room(server)
    wipe(server, room)
    quick_restart(server, room)
    held = dict(room.held_start)
    quick_restart(server, room, nonce="r2")
    send_from(server, room, "p1", {"t": "start"})
    assert room.held_start == held
    at(server, room, "death")
    assert len([p for p in run_starts(server, client(room, "p1")) if p.get("from") == "death"]) == 1


def test_the_server_leaving_while_waited_for_starts_the_run_without_it(clock):
    server = Recorder()
    room = running_room(server)
    wipe(server, room)
    quick_restart(server, room)
    server.drop_client(room, client(room, "sim"), "timed out")
    payload = run_starts(server, client(room, "p1"))[-1]
    assert payload["host"] == 1 and payload["from"] == "death"
    assert room.held_start is None


def test_everyone_leaving_while_it_waits_drops_the_start(clock):
    server = Recorder()
    room = running_room(server)
    wipe(server, room)
    quick_restart(server, room)
    server.drop_client(room, client(room, "p2"), "left")
    server.drop_client(room, client(room, "p1"), "left")
    assert room.held_start is None and not room.started
    clock.t += srv.SIM_WAIT_S + 1
    server.sim_upkeep(room)
    assert not room.started


def comes(server, room, n):
    server.on_join(hello("join", f"p{n}", 200 + n, room=room.code), addr(200 + n))


@pytest.mark.parametrize("who", ["p3", "the first one with another connection"])
def test_somebody_comes_while_a_restart_is_held(clock, who):
    """What the mods are on may still be on its way to them, and they would build another world (src/saveShare.lua). The game that has
    asked for the run asks again until it is there, and by then everybody has it."""
    server = Recorder()
    room = running_room(server)
    clock.t += 60
    wipe(server, room)
    quick_restart(server, room)
    comes(server, room, 3 if who == "p3" else 1)
    before = len(run_starts(server, client(room, "p2")))
    at(server, room, "death")
    assert room.held_start is None and not room.started and len(run_starts(server, client(room, "p2"))) == before
    assert lobby_pushes(server, client(room, "p2"))[-1]["hold"] is False
    clock.t += 1
    send_from(server, room, "p2", {"t": "restart", "n": "r1", "from": "death", "ln": room.lobby_n})
    assert room.started and len(run_starts(server, client(room, "p2"))) == before + 1
    assert run_starts(server, client(room, "p2"))[-1]["host"] == srv.SIM_SLOT and len(room.run_people) == (3 if who == "p3" else 2)


def test_somebody_comes_while_the_start_from_the_camp_is_held(clock):
    """There a run begins when everybody has chosen who they are."""
    server = Recorder()
    room = running_room(server)
    wipe(server, room)
    at(server, room, "death")
    door_start(server, room)
    assert room.held_start is not None
    comes(server, room, 3)
    at(server, room, "camp")
    assert room.held_start is None and not room.started
    send_from(server, room, "p1", {"t": "start"})
    assert not room.started
    door_start(server, room)
    assert room.started and len(room.run_people) == 3


def test_somebody_new_in_the_middle_of_a_run_keeps_nobody_waiting(clock):
    """They are out of that one, and out of the next one until they are ready."""
    server = Recorder()
    room = running_room(server)
    send_from(server, room, "sim", {"t": "resign", "why": "x"})
    quick_restart(server, room, frm="camp")
    assert room.held_start is not None
    comes(server, room, 3)
    before = len(run_starts(server, client(room, "p1")))
    at(server, room, "camp")
    assert len(run_starts(server, client(room, "p1"))) == before + 1 and len(room.run_people) == 2


# ------------------------------------------------------------------ finishing the run


def test_the_server_gets_time_to_finish_the_run(clock):
    server = Recorder()
    room = running_room(server)
    wipe(server, room)
    assert room.sim_finish_until == clock.t + srv.SIM_FINISH_S
    clock.t += srv.SIM_FINISH_S - 0.1
    server.sim_upkeep(room)
    assert "run_over" not in kinds_to(server, client(room, "sim"))
    clock.t += 0.2
    server.sim_upkeep(room)
    assert kinds_to(server, client(room, "sim")).count("run_over") == 1
    assert not room.sim_in_run
    server.sim_upkeep(room)
    assert kinds_to(server, client(room, "sim")).count("run_over") == 1, "said once"


def test_a_server_that_finishes_is_not_told(clock):
    server = Recorder()
    room = running_room(server)
    wipe(server, room)
    send_from(server, room, "sim", {"t": "endrun"})
    clock.t += srv.SIM_FINISH_S + 1
    server.sim_upkeep(room)
    assert "run_over" not in kinds_to(server, client(room, "sim"))


def test_a_server_ahead_of_the_players_ends_first(clock):
    """Its party died a few frames before theirs: nothing to wait for at the reopen."""
    server = Recorder()
    room = running_room(server)
    send_from(server, room, "sim", {"t": "endrun"})
    assert not room.sim_in_run and room.started, "the run is the players' until they end"
    assert client(room, "sim").left_run is False, "and the server is not out of it"
    wipe(server, room)
    assert room.sim_finish_until == 0.0


def test_a_player_reset_gives_the_server_time_too(clock):
    server = Recorder()
    room = running_room(server)
    send_from(server, room, "p1", {"t": "reset"})
    assert not room.started
    assert room.sim_finish_until == clock.t + srv.SIM_FINISH_S


def test_the_server_never_resets_the_room(clock):
    server = Recorder()
    room = running_room(server)
    send_from(server, room, "sim", {"t": "reset"})
    assert room.started, "whether the players' run is over is not its call"


def test_the_last_player_leaving_stops_the_server_at_once(clock):
    server = Recorder()
    room = running_room(server)
    server.drop_client(room, client(room, "p1"), "left")
    server.drop_client(room, client(room, "p2"), "left")
    assert "run_over" in kinds_to(server, client(room, "sim")), (
        "nobody is left to start the next run from where it is"
    )


def test_the_last_player_leaving_while_it_finishes_stops_it_too(clock):
    server = Recorder()
    room = running_room(server)
    wipe(server, room)
    server.drop_client(room, client(room, "p1"), "left")
    server.drop_client(room, client(room, "p2"), "left")
    assert "run_over" in kinds_to(server, client(room, "sim"))
    assert not room.sim_in_run


# ------------------------------------------------------------------ what it says, out of the run


def world_from_sim(server, room, d):
    send_from(server, room, "sim", {"t": "world", "d": d})


def event_from_sim(server, room, cseq, kind):
    send_from(server, room, "sim", {"t": "event", "cseq": cseq, "k": kind, "p": {"n": 3}})


def test_in_the_run_the_server_is_relayed(clock):
    server = Recorder()
    room = running_room(server)
    world_from_sim(server, room, {"k": "seed", "n": 2})
    event_from_sim(server, room, 1, "levelseed")
    assert any(m.get("t") == "world" for m in server.to(client(room, "p1")))
    assert "levelseed" in kinds_to(server, client(room, "p1"))


def test_out_of_the_run_the_server_is_not_relayed(clock):
    """A floor seed from its world, taken for this run's by players who started it."""
    server = Recorder()
    room = running_room(server)
    wipe(server, room)
    quick_restart(server, room)
    clock.t += srv.SIM_WAIT_S + 0.1
    server.sim_upkeep(room)  # started without it, while it was still finishing
    sent = len(server.to(client(room, "p1")))
    world_from_sim(server, room, {"k": "seed", "n": 2})
    event_from_sim(server, room, 1, "levelseed")
    news = server.to(client(room, "p1"))[sent:]
    assert not [m for m in news if m.get("t") == "world"]
    assert "levelseed" not in [m.get("k") for m in news]
    acks = [m for m in server.to(client(room, "sim")) if m.get("t") == "event_ack"]
    assert acks and acks[-1]["cseq"] == 1, "acked, or its channel would stall behind it"


def test_out_of_the_run_its_lobby_messages_still_go_through(clock):
    """Between runs it asks for the room host's save: that is the lobby's business."""
    server = Recorder()
    room = running_room(server)
    wipe(server, room)
    send_from(server, room, "sim", {"t": "endrun"})
    assert not room.sim_in_run
    event_from_sim(server, room, 1, "saveask")
    assert "saveask" in kinds_to(server, client(room, "p1"))


def test_every_world_host_message_of_a_run_is_held_back(clock):
    for kind in ("levelseed", "worldchk", "floor_warp", "tready", "runpart"):
        assert kind in srv.SIM_RUN_EVENTS
    assert {"seed", "sv"} <= srv.SIM_RUN_WORLD
    assert "saveask" not in srv.SIM_RUN_EVENTS and "chat" not in srv.SIM_RUN_EVENTS


def test_after_stepping_out_the_server_is_not_relayed(clock):
    server = Recorder()
    room = running_room(server)
    send_from(server, room, "sim", {"t": "resign", "why": "x"})
    sent = len(server.to(client(room, "p1")))
    world_from_sim(server, room, {"k": "seed", "n": 2})
    assert not [m for m in server.to(client(room, "p1"))[sent:] if m.get("t") == "world"]


# ------------------------------------------------------------------ fills after a player has gone


def test_a_departed_players_frames_can_still_be_filled(clock):
    server = Recorder()
    room = running_room(server)
    send_from(server, room, "p2", {"t": "state", "d": {"s": 4, "f": 100, "i": [1, 2, 3]}})
    server.drop_client(room, client(room, "p2"), "timed out")
    send_from(server, room, "sim", {"t": "fill", "slot": 2, "s": 4, "f": 101})
    fill = [m for m in server.to(client(room, "sim")) if m.get("t") == "fill"][-1]
    assert fill["i"] == [2, 3]


def test_a_new_run_forgets_departed_players_frames(clock):
    server = Recorder()
    room = running_room(server)
    send_from(server, room, "p2", {"t": "state", "d": {"s": 4, "f": 100, "i": [1, 2, 3]}})
    server.drop_client(room, client(room, "p2"), "left")
    quick_restart(server, room, frm="level")
    assert room.departed_inputs == {}
