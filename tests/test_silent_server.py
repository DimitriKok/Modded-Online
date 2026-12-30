"""The simulation server's game dies, and the players are not left at the door (dev116).

Room FVSF, run 2: all three games reached the exit of 1-3 on the same frame. The
simulation server's game closed inside that load. It had just said it was loading, which
buys any game 60 s of silence, so the relay went on naming it the world host. Both
players stood on the transition waiting for its decision (`floor_go`), would have for
twenty seconds, and quit after ten.

A server that says nothing while every player's game is running and heard from is now
put out of the run by the relay, as if it had stepped out itself: a player becomes world
host and the door opens. A game that is only slow stays in the room and is told.

Run:  python -m pytest tests/test_silent_server.py -q
"""
import pytest

import test_server_floors as floors
import test_server_pacing as pacing
import test_sim_restart_path as path
import test_transition_barrier as door
from test_sim_restart_path import clock  # noqa: F401  (a fixture)
from test_sim_server import Recorder, addr, client, hello, send_from, start

srv = path.srv
STEP = 0.1


def heard(server, room, clock, seconds, quiet=(), each=None):
    """`seconds` pass. Every client not in `quiet` is heard from and takes what it is told, and the relay ticks."""
    for _ in range(round(seconds / STEP)):
        clock.t += STEP
        for cid in list(room.clients):
            if cid not in quiet:
                send_from(server, room, cid, {"t": "ping", "at": 0, "ping": 20})
                send_from(server, room, cid, {"t": "ack", "seq": room.event_seq})
        server.tick_room(room)
        if each is not None:
            each()


def outs(server, room, cid="p1"):
    return [m["p"] for m in path.distinct_events(server, client(room, cid)) if m["k"] == "sim_out"]


def test_the_door_opens_when_the_servers_game_died_in_the_load(clock):
    server, room = floors.room_with_door(gear=1)
    players = {"p1": floors.machine(1), "p2": floors.machine(2)}
    for cid in ("sim", "p1", "p2"):
        send_from(server, room, cid, {"t": "loading"})
    clock.t += 0.3  # the players' own loads; the server's never ends
    for slot, (cid, rt) in enumerate(players.items(), 1):
        rt.execute(floors.seeds.extract("function module.onSimOut(payload)") + f"""
            function toast() end
            Network.runHostSlot = 5
            Network.hostSlot = function() return Network.runHostSlot end
            Network.isWorldHost = function() return Network.runHostSlot == {slot} end
            InputSync.lowestActiveSlot = function() return 1 end
            nowValue = 1000
        """)
        door.leaving(rt)
        send_from(server, room, cid, dict(floors.outgoing(rt), t="event", cseq=1,
                                          epoch=room.input_epoch))
    seen = {cid: 0 for cid in players}
    opened = {}

    def frame():
        for cid, rt in players.items():
            events = path.distinct_events(server, client(room, cid))
            for m in events[seen[cid]:]:
                if m["k"] == "sim_out":
                    rt.eval("module.onSimOut")(rt.table_from(m["p"]))
                elif m["k"] == "tready" and m["slot"] != rt.eval("Network.slot"):
                    floors.deliver(rt, "tready", m["p"], m["slot"])
            seen[cid] = len(events)
            rt.execute("nowValue = nowValue + 100")
            door.frame(rt)
            if cid not in opened and not door.held(rt):
                opened[cid] = clock.t

    began = clock.t
    heard(server, room, clock, 12, quiet=("sim",), each=frame)
    assert set(opened) == {"p1", "p2"}, "the party is still standing on the transition"
    assert all(3 < at - began < 6 for at in opened.values()), opened
    assert [rt.eval("Network.runHostSlot") for rt in players.values()] == [1, 1]
    for rt in players.values():
        assert rt.eval("st.world_next, st.level_next, st.loading") == (1, 2, 2), "its own way out"


def test_it_is_said_once_and_the_run_goes_on(clock):
    server, room = floors.room_with_door()
    send_from(server, room, "sim", {"t": "loading"})
    heard(server, room, clock, 30, quiet=("sim",))
    out, = outs(server, room)
    assert out["slot"] == srv.SIM_SLOT and out["host"] == 1 and "stopped answering" in out["why"]
    assert room.started and room.run_host_slot == 1 and not room.sim_in_run
    assert room.sim is not None, "a game that said it is loading may still come back to the room"
    heard(server, room, clock, 40, quiet=("sim",))
    assert room.sim is None and room.started and room.run_host_slot == 1
    assert room.code in server.rooms


def test_a_server_that_dies_mid_floor_is_replaced_too(clock):
    server, room = floors.room_with_door()
    heard(server, room, clock, 20)
    assert not outs(server, room)
    heard(server, room, clock, 6, quiet=("sim",))
    assert len(outs(server, room)) == 1


@pytest.mark.parametrize("quiet", [("sim",), ("sim", "p2")])
def test_a_load_as_long_for_the_players_is_not_held_against_it(clock, quiet):
    """A heavy floor blocks every game. The server has its time from when the last
    player is back, not from when it began to load."""
    server, room = floors.room_with_door()
    for cid in ("sim", "p1", "p2"):
        send_from(server, room, cid, {"t": "loading"})
    heard(server, room, clock, 25, quiet=("sim", "p1", "p2"))
    if len(quiet) == 2:
        heard(server, room, clock, 10, quiet=quiet)  # player 1 is back first
    assert not outs(server, room), "nobody was waiting for it"
    heard(server, room, clock, 3.5, quiet=("sim",))
    assert not outs(server, room), "3.5 s behind the players is a slow machine"
    heard(server, room, clock, 10)
    assert not outs(server, room) and room.run_host_slot == srv.SIM_SLOT


def test_short_silences_do_not_add_up(clock):
    server, room = floors.room_with_door()
    for _ in range(10):
        heard(server, room, clock, 3, quiet=("sim",))
        heard(server, room, clock, 0.2)
    assert not outs(server, room)


def test_a_player_who_has_ended_the_run_or_waits_to_join_does_not_matter(clock):
    server, room = floors.room_with_door()
    server.on_join(hello("join", "late", 209, room=room.code), addr(209))
    send_from(server, room, "p2", {"t": "endrun"})
    heard(server, room, clock, 6, quiet=("sim", "p2", "late"))
    assert len(outs(server, room)) == 1


def test_only_a_server_in_a_run_can_be_put_out_of_it(clock):
    server = Recorder()
    room = path.sim_room(server)
    heard(server, room, clock, 8, quiet=("sim",))
    assert not outs(server, room), "the lobby has no run to be put out of"
    start(server, room)
    send_from(server, room, "sim", {"t": "resign", "why": "x"})
    heard(server, room, clock, 8, quiet=("sim",))
    assert [o["why"] for o in outs(server, room)] == ["x"]
    server = Recorder()
    server.on_create(hello("create", "p1", 201), addr(201))
    room = next(iter(server.rooms.values()))
    server.on_join(hello("join", "p2", 202, room=room.code), addr(202))
    start(server, room)
    heard(server, room, clock, 30)
    assert room.started and not outs(server, room), "an ordinary room has none"


def test_a_run_start_gives_it_the_whole_time(clock):
    server = Recorder()
    room = path.sim_room(server)
    heard(server, room, clock, 7, quiet=("sim",))  # blocked on the camp
    start(server, room)
    heard(server, room, clock, 3, quiet=("sim",))
    assert not outs(server, room)
    heard(server, room, clock, 3, quiet=("sim",))
    assert len(outs(server, room)) == 1


def test_a_server_that_was_only_slow_is_told_and_hosts_the_next_run(clock):
    server, room = floors.room_with_door()
    for cid in ("p1", "p2"):
        floors.ready(server, room, cid)
    send_from(server, room, "sim", {"t": "loading"})
    heard(server, room, clock, 9, quiet=("sim",))
    # back, and it still thinks it is the world host
    floors.send(server, room, "sim", "floor_go", floors.decision())
    floors.send(server, room, "sim", "levelseed", {"a": 1})
    send_from(server, room, "sim", {"t": "world", "epoch": room.input_epoch,
                                    "d": {"k": "sup", "s": 2, "f": 120, "to": [1], "p": {"1": [9, 9]}}})
    kinds = path.kinds_to(server, client(room, "p1"))
    assert "floor_go" not in kinds and "levelseed" not in kinds
    assert not [m for m in server.to(client(room, "p1")) if m["t"] == "world"]
    assert len(outs(server, room, "sim")) == 1, "it is told"
    heard(server, room, clock, 5)
    room.last_restart_at = 0.0
    send_from(server, room, "p1", {"t": "restart", "n": "again"})
    assert path.run_starts(server, client(room, "p1"))[-1]["host"] == srv.SIM_SLOT
    heard(server, room, clock, 10)
    assert len(outs(server, room)) == 1


# ------------------------------------------------------------------ a run whose host is no longer in it


def ends(server, room, how):
    """The server's game says that it is in no run, in one of its two ways."""
    send_from(server, room, "sim", {"t": "at", "w": how} if how != "endrun" else {"t": "endrun", "e": room.input_epoch})


@pytest.mark.parametrize("how", ["death", "camp", "endrun"])
def test_a_player_takes_over_if_its_game_has_ended_the_run_alone(clock, how):
    """What it says is not passed on from there on, but everybody went on asking it at each door. As a rule its game steps out by itself."""
    server, room = floors.room_with_door()
    heard(server, room, clock, 10)
    ends(server, room, how)
    heard(server, room, clock, 4)
    assert not outs(server, room), "the players' party may be about to die, too"
    heard(server, room, clock, 2)
    out, = outs(server, room)
    assert out["slot"] == srv.SIM_SLOT and out["host"] == 1 == room.run_host_slot and "ended" in out["why"]
    heard(server, room, clock, 30)
    assert len(outs(server, room)) == 1 and room.started


def test_unless_the_players_have_ended_it_as_well(clock):
    server, room = floors.room_with_door()
    heard(server, room, clock, 10)
    ends(server, room, "death")
    heard(server, room, clock, 3)
    for cid in ("p1", "p2"):
        send_from(server, room, cid, {"t": "endrun", "e": room.input_epoch})
    assert not room.started
    heard(server, room, clock, 20)
    room.last_restart_at = 0.0
    send_from(server, room, "p1", {"t": "restart", "n": "again", "from": "death"})
    heard(server, room, clock, 1, each=lambda: ends(server, room, "level"))
    assert not outs(server, room) and room.run_host_slot == srv.SIM_SLOT and room.sim_in_run


@pytest.mark.parametrize("says", [[], ["death"], ["camp"], ["death", "level"]])
def test_a_run_begins_right_after_another_one_and_it_has_not_said_yet_that_it_is_in_that(clock, says):
    """The host's game can have a run begin once more a moment later (src/saveShare.lua). Until then such a run went on without the server's game."""
    server, room = floors.room_with_door()
    heard(server, room, clock, 10, each=lambda: ends(server, room, "level"))
    for cid in ("p1", "p2"):
        send_from(server, room, cid, {"t": "endrun", "e": room.input_epoch})
    ends(server, room, "death")
    send_from(server, room, "p1", {"t": "restart", "n": "a", "from": "death"})
    first = room.input_epoch
    for where in says:      # (from before it has heard of the run, or after)
        ends(server, room, where)
    clock.t += 0.5
    send_from(server, room, "p1", {"t": "restart", "n": "b", "from": "level", "e": first})
    start = path.run_starts(server, client(room, "p1"))[-1]
    assert room.input_epoch != first and start["host"] == srv.SIM_SLOT and "simout" not in start and room.sim_in_run
    ends(server, room, "death")
    assert room.sim_in_run
    clock.t += srv.SIM_HEARS_S
    ends(server, room, "death")
    assert not room.sim_in_run, "it is really there"


def test_while_a_player_is_loading_it_has_time(clock):
    """That one may be behind, and everybody dies there in a moment."""
    server, room = floors.room_with_door()
    heard(server, room, clock, 10)
    ends(server, room, "death")
    heard(server, room, clock, 7, quiet=("p2",))
    assert not outs(server, room)
    heard(server, room, clock, 4)
    assert not outs(server, room)
    heard(server, room, clock, 2)
    assert len(outs(server, room)) == 1


def test_the_end_of_an_earlier_run_is_not_that_of_this_one(clock):
    server, room = floors.room_with_door()
    first = room.input_epoch
    heard(server, room, clock, 10)
    send_from(server, room, "p1", {"t": "restart", "n": "again", "from": "level"})
    assert room.input_epoch != first and room.sim_in_run
    send_from(server, room, "sim", {"t": "endrun", "e": first})
    assert room.sim_in_run
    ends(server, room, "endrun")
    assert not room.sim_in_run


# ------------------------------------------------------------------ the server's own game


def test_a_server_put_out_by_the_relay_ends_its_run_here():
    rt = pacing.step_out_rt()
    rt.execute("module.onSimOut({ slot = 5, why = 'its game stopped answering', host = 1 })")
    assert rt.eval("module.simRun.out") is True
    assert rt.eval("Network.runHostSlot") == 0, "nothing more goes out as the run's reference"
    assert rt.eval("cleared") == 0, "not from inside the event"
    rt.execute("module.pollServerStepOut()")
    assert rt.eval("cleared") == 1 and rt.eval("ended") == 1
    assert rt.eval("Network.phase") == "lobby"
    rt.execute("for t = 2000, 30000, 1000 do clock = t; module.pollServerStepOut() end")
    assert rt.eval("cleared") == 1 and rt.eval("#resigned") == 0, "the relay knows already"


def test_the_answer_to_its_own_resign_changes_nothing_more():
    rt = pacing.step_out_rt()
    rt.execute("""
        module.serverStepOut("its floor differs")
        module.pollServerStepOut()
        module.onSimOut({ slot = 5, why = 'its floor differs', host = 1 })
        module.pollServerStepOut()
    """)
    assert rt.eval("cleared") == 1 and rt.eval("#toasts") == 1 and rt.eval("#errors") == 1


def test_a_server_whose_run_is_already_over_ends_nothing():
    rt = pacing.step_out_rt()
    rt.execute("""
        Network.phase, runActive = "lobby", false
        module.onSimOut({ slot = 5, why = 'its game stopped answering', host = 1 })
        module.pollServerStepOut()
    """)
    assert rt.eval("cleared") == 0


# ------------------------------------------------------------ it waits for what never comes
#
# Random rooms (dev131): one player and the server's game. The player's packets stopped for forty
# seconds, and nobody else was heard either, so the relay kept them. Their game waits for no other
# player's and played on, two floors further. What they had pressed meanwhile was lost. The server's
# game asked for it again and again for the rest of the run, and the player stood at every door for
# twenty seconds, because it was still the world host.


def one_player():
    server, room = floors.room_with_door()
    send_from(server, room, "p2", {"t": "leave"})
    assert room.started and [c.client_id for c in room.players()] == ["p1"]
    return server, room


def plays(server, room, cid, s, first, last):
    """They press nothing on that screen, from this frame to that."""
    send_from(server, room, cid, {"t": "state", "d": {"s": s, "f": first, "i": [0] * (last - first + 1),
                                                      "epoch": room.input_epoch}})


def asks(server, room, clock, seconds, *lacks):
    """The server's game stands still there: it asks for the first frame it lacks of each of them."""
    def ask():
        if round(clock.t * 10) % 3 == 0:
            for slot, s, f in lacks:
                send_from(server, room, "sim", {"t": "fill", "slot": slot, "s": s, "f": f, "epoch": room.input_epoch})
    heard(server, room, clock, seconds, each=ask)


@pytest.mark.parametrize("on", [(4, 0, 40), (3, 200, 240)], ids=["two screens on", "on that screen"])
def test_an_input_that_never_comes_puts_the_servers_game_out(clock, on):
    server, room = one_player()
    plays(server, room, "p1", 3, 0, 60)
    plays(server, room, "p1", *on)
    asks(server, room, clock, 2.5, (1, 3, 61))
    assert not outs(server, room), "it may only be late"
    asks(server, room, clock, 1.5, (1, 3, 61))
    out, = outs(server, room)
    assert out["slot"] == srv.SIM_SLOT and out["host"] == 1 and "3:61" in out["why"] and "slot 1" in out["why"]
    assert room.started and room.sim is not None and not room.sim_in_run


def test_one_that_is_lacking_from_two_of_them(clock):
    """It asks for both in turn."""
    server, room = floors.room_with_door()
    for cid in ("p1", "p2"):
        plays(server, room, cid, 3, 0, 60)
        plays(server, room, cid, 5, 0, 40)
    asks(server, room, clock, 4, (1, 3, 61), (2, 3, 61))
    assert len(outs(server, room)) == 1


def test_an_input_that_comes_late_is_waited_for(clock):
    server, room = one_player()
    plays(server, room, "p1", 3, 0, 60)
    plays(server, room, "p1", 4, 0, 40)
    asks(server, room, clock, 2, (1, 3, 61))
    plays(server, room, "p1", 3, 61, 80)
    asks(server, room, clock, 2, (1, 3, 61))
    asks(server, room, clock, 2, (1, 3, 81))
    assert not outs(server, room)


def test_a_player_who_has_not_got_there_is_waited_for(clock):
    """A load of half a minute: nothing is lost, they have pressed nothing yet."""
    server, room = one_player()
    plays(server, room, "p1", 3, 0, 60)
    asks(server, room, clock, 10, (1, 3, 61))
    asks(server, room, clock, 30, (1, 4, 0))
    assert not outs(server, room) and room.run_host_slot == srv.SIM_SLOT


def test_a_player_may_lack_one_for_ever(clock):
    """A player's game asks the same way, and nothing is done about that here."""
    server, room = floors.room_with_door()
    plays(server, room, "p1", 3, 0, 60)
    plays(server, room, "p1", 4, 0, 40)
    for _ in range(20):
        send_from(server, room, "p2", {"t": "fill", "slot": 1, "s": 3, "f": 61, "epoch": room.input_epoch})
        heard(server, room, clock, 0.3)
    assert not outs(server, room) and client(room, "p2") in room.in_run()
