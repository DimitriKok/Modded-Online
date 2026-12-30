"""Whom do the others wait for, and how long (dev133, relay 1.0.37)?

Until dev132 a game said that it loads a floor of the run it is in, and nothing of any other screen. So a machine that needs long
for the camp was put out of the room, or out of a run that had begun meanwhile. And a game that was closed on the death screen, or as it
came in at a door, was in the next run, and everybody stood at the start of that one until its time was over. Now every load is said, with
the clock of that game. What is from later by that clock is from after the load.

First the relay alone, then whole rooms (tests/whole_game.py).

Run:  python -m pytest tests/test_who_is_waited_for.py -q
"""

from __future__ import annotations

import pytest

import test_room_carries_on as rooms
import test_server_return as back
import test_whose_progress as progress
from player_rooms import Bench, bend_all, stands
from test_joins import walks
from test_restart_at_a_door import PRESS
from test_restart_at_the_end import DOWN
from test_room_carries_on import client, joins, plays, run_of, send_from, srv, told
from test_whose_progress import after_a_wipe, bench, newcomer, one_more_game

DEATH, CAMP, LEVEL = 14, 11, 12


def says(server, room, cid, kind, clock=None, **more):
    """One of the games of dev133 says something that has its own clock in it."""
    send_from(server, room, cid, {"t": kind, "at": round(1000 * (server.clock if clock is None else clock)), **more})


@pytest.fixture(autouse=True)
def every_line(caplog):
    caplog.set_level("INFO", logger="modded-online")


@pytest.fixture
def run(monkeypatch):
    """A run of so many players, whose games say of every screen that they load it."""
    def begins(players=2, **caps):
        monkeypatch.setitem(rooms.CAPS, "loadv", 1)
        for what, can in caps.items():
            monkeypatch.setitem(rooms.CAPS, what, can)
        server, room = run_of(monkeypatch, players)
        for c in room.players():
            plays(server, room, c.client_id, 1, 300)
        return server, room
    return begins


def dies(server, room, cid, s=1, f=300, load=0.5):
    """Everybody is dead on this player's game, and it loads the death screen."""
    says(server, room, cid, "loading", b=1)
    server.clock += load
    says(server, room, cid, "endrun", e=room.input_epoch, s=s, f=f)
    says(server, room, cid, "ping", clock=server.clock + 0.2)


def wiped(server, room):
    for c in room.players():
        dies(server, room, c.client_id)
    assert not room.started


def restarts(server, room, cid="p1", frm="death"):
    before = room.input_epoch
    send_from(server, room, cid, {"t": "restart", "n": f"r{server.clock}", "from": frm})
    return room.input_epoch != before


def loads(server, room, cid, screen, seconds=0.0, back=True):
    """`cid`'s engine blocks for so long. (The notice goes out twice, because nobody says that it has come.)"""
    for _ in range(2):
        says(server, room, cid, "loading", b=1, **({"o": screen} if screen is not None else {}))
    server.later(room, seconds, quiet=(cid,))
    if back and cid in room.clients:
        says(server, room, cid, "ping")


# ------------------------------------------------------------------- somebody loads the camp


@pytest.mark.parametrize("who", ["p1", "p2"])
@pytest.mark.parametrize("seconds", [9, 16, srv.LOADING_OUTSIDE_S - 1])
def test_a_slow_machine_loads_the_camp(run, seconds, who):
    """Nobody asks for anything meanwhile. After 15 seconds it was out of the room, and joined again."""
    server, room = run()
    wiped(server, room)
    loads(server, room, who, CAMP, seconds)
    assert who in room.clients
    c = client(room, who)
    assert c.loading_since is None and c.loading_until == 0, "it is back"
    assert seconds - 0.5 <= c.longest_camp <= seconds + 0.5 and c.longest_load is None


@pytest.mark.parametrize("seconds", [9, 16, srv.LOADING_OUTSIDE_S - 3])
def test_a_run_begins_as_a_slow_machine_loads_the_camp(run, seconds):
    """That one was in it, and out again after 8 seconds."""
    server, room = run()
    wiped(server, room)
    loads(server, room, "p2", CAMP, 1, back=False)
    assert restarts(server, room) and client(room, "p2") in room.in_run()
    server.later(room, seconds - 1, quiet=("p2",))
    assert client(room, "p2") in room.in_run()
    says(server, room, "p2", "ping")
    # ...and then the first floor. That is a load in the run, of which nothing is known yet
    loads(server, room, "p2", None, 0, back=False)
    plays(server, room, "p1", 1, 60)
    server.later(room, srv.LOADING_GRACE_S - 1, quiet=("p2",))
    assert client(room, "p2") in room.in_run()
    plays(server, room, "p2", 1, 60)
    c = client(room, "p2")
    assert seconds - 0.5 <= c.longest_camp <= seconds + 0.5 and c.longest_load >= srv.LOADING_GRACE_S - 2


@pytest.mark.parametrize("begun", [False, True], ids=["nobody plays", "a run has begun"])
@pytest.mark.parametrize("known, waits", [(None, srv.LOADING_OUTSIDE_S), (2, srv.LOADING_ALONE_S), (12, 3 * 12)])
def test_a_game_that_dies_as_it_loads_the_camp(run, caplog, known, waits, begun):
    """Whoever begins a run waits for the word of whoever has the room, and whoever is in it waits for all who are: not for ever."""
    server, room = run()
    wiped(server, room)
    if known is not None:
        loads(server, room, "p2", CAMP, known)
        server.later(room, 5)
    loads(server, room, "p2", CAMP, 0, back=False)
    server.later(room, 1, quiet=("p2",))
    if begun:
        assert restarts(server, room)
        plays(server, room, "p1", 1, 60)
    server.later(room, waits - 1.5, quiet=("p2",))
    assert "p2" in room.clients
    server.later(room, 1.5, quiet=("p2",))
    assert "p2" not in room.clients
    line, = [r.getMessage() for r in caplog.records if "timed out" in r.getMessage()]
    assert line.endswith(f"in a load of the camp. The longest before took it {known} s" if known is not None else
                         "in the first load of the camp that this relay saw of that machine"), line


@pytest.mark.parametrize("closed", [False, True])
def test_the_word_that_they_have_left_the_run_is_lost(run, closed):
    """They have ended their adventure and are on their way to the camp. That is said again when they are there, or never if the game closes."""
    server, room = run()
    loads(server, room, "p2", None, 12, back=False)
    plays(server, room, "p2", 2, 60)
    loads(server, room, "p2", CAMP, 0, back=False)
    c = client(room, "p2")
    assert c in room.in_run() and c.longest_load > 11
    if not closed:
        server.later(room, 5, quiet=("p2",))
        says(server, room, "p2", "ping")
        assert c.loading_until == 0 and c.longest_load < 13 and c.longest_camp == pytest.approx(5, abs=0.6)
        return
    server.later(room, srv.LOADING_OUTSIDE_S - 1, quiet=("p2",))
    assert "p2" in room.clients
    server.later(room, 1.5, quiet=("p2",))
    assert "p2" not in room.clients


def test_the_time_for_the_camp_says_nothing_about_a_floor(run):
    """And the other way round: with some mods one takes many times as long as the other."""
    server, room = run()
    wiped(server, room)
    loads(server, room, "p2", CAMP, 1)
    c = client(room, "p2")
    assert c.longest_camp is not None and c.longest_load is None
    assert restarts(server, room)
    loads(server, room, "p2", None, 0, back=False)
    assert server.patience(room, c) == srv.LOADING_GRACE_S
    server.later(room, 3, quiet=("p2",))
    plays(server, room, "p2", 1, 60)
    camp = c.longest_camp
    assert 2.5 <= c.longest_load <= 3.5
    loads(server, room, "p2", None, 0, back=False)
    assert server.patience(room, c) == srv.LOADING_ALONE_S and c.longest_camp == camp


@pytest.mark.parametrize("screen", [DEATH, 4, 8])
def test_nor_does_any_other_screen_say_something_about_the_camp(run, screen):
    server, room = run()
    wiped(server, room)
    loads(server, room, "p2", screen, 1)
    c = client(room, "p2")
    assert c.longest_camp is None and c.longest_load is None
    loads(server, room, "p2", CAMP, 0, back=False)
    assert server.patience(room, c) == srv.LOADING_OUTSIDE_S


def test_packets_that_change_places_on_the_way(run):
    server, room = run()
    wiped(server, room)
    server.later(room, 5)
    c, clock = client(room, "p2"), server.clock
    says(server, room, "p2", "loading", b=1, o=CAMP)
    says(server, room, "p2", "ping", clock=clock - 0.4)       # sent before it
    says(server, room, "p2", "endrun", clock=clock - 5, e=room.input_epoch, s=1, f=300)     # said again, with the clock of then
    assert c.loading_until > server.clock and c.loading_since is not None
    server.clock += 0.3
    says(server, room, "p2", "ping")                          # a quick machine: it is back already
    assert c.loading_until == 0
    says(server, room, "p2", "loading", clock=clock, b=1, o=CAMP)     # the second of the two
    server.clock += 0.5
    says(server, room, "p2", "ping")
    assert c.loading_until == 0 and c.longest_camp < 1


def test_the_first_floor_right_after_the_camp(run):
    """Between the two nothing has come through: the notice of the second one says that the first one is done."""
    server, room = run()
    wiped(server, room)
    loads(server, room, "p2", CAMP, 1, back=False)
    assert restarts(server, room)
    server.later(room, 3, quiet=("p2",))
    loads(server, room, "p2", None, 2, back=False)
    plays(server, room, "p2", 1, 60)
    c = client(room, "p2")
    assert 3.5 <= c.longest_camp <= 4.5 and 1.5 <= c.longest_load <= 2.5


def test_a_run_begins_as_somebody_loads_a_floor_of_the_one_before(run):
    """Everybody has voted for a restart, and one machine is still on its way to the next floor. What says that it is back is no input:
    that is of the run before. What it takes there is as long as for any floor."""
    server, room = run()
    loads(server, room, "p2", None, 1, back=False)
    assert restarts(server, room, frm="level")
    c = client(room, "p2")
    server.later(room, 6, quiet=("p2",))
    assert c in room.in_run() and server.outside(room, c)
    says(server, room, "p2", "ping")
    assert c.loading_until == 0 and not server.outside(room, c) and c.longest_camp is None
    server.later(room, srv.RUN_TIMEOUT_S + 0.5, quiet=("p2",))
    assert "p2" not in room.clients, "it has nothing to load any more"


def test_a_heartbeat_in_a_run_does_not_say_that_a_floor_is_there(run):
    """Its input does. (Between the notices that go out as long as a screen change is pending there are heartbeats, and the floor may
    yet have to be built.)"""
    server, room = run()
    c = client(room, "p2")
    loads(server, room, "p2", None, 1)
    assert c.loading_since is not None and c.loading_until > server.clock


# --------------------------------------------------------- somebody is gone as a run begins


@pytest.mark.parametrize("stays", [0, 3, 40])
@pytest.mark.parametrize("pinged", [True, False])
def test_a_game_that_is_closed_on_the_death_screen(run, stays, pinged):
    """It had said that it loads, and that was that screen. For the rest of a minute it stayed in the room, and so in the next run.
    `pinged`: if not, it was closed right after it had said how the run ended for it."""
    server, room = run()
    dies(server, room, "p2")
    says(server, room, "p1", "loading", b=1)
    server.clock += 0.5
    says(server, room, "p1", "endrun", e=room.input_epoch, s=1, f=300)
    assert not room.started
    if pinged:
        server.later(room, stays)
        says(server, room, "p1", "ping")
    server.later(room, srv.CLIENT_TIMEOUT_S - 0.5, quiet=("p1",))
    assert room.host() is client(room, "p1")
    server.later(room, 1, quiet=("p1",))
    assert "p1" not in room.clients and room.host() is client(room, "p2")


@pytest.mark.parametrize("silent", [1, 5, 7.5])
def test_a_run_begins_with_whoever_may_only_have_a_bad_line(run, silent):
    server, room = run()
    wiped(server, room)
    server.later(room, silent, quiet=("p2",))
    assert restarts(server, room) and client(room, "p2") in room.in_run()
    server.later(room, srv.RUN_TIMEOUT_S - silent - 0.5, quiet=("p2",))
    assert client(room, "p2") in room.in_run()
    server.later(room, 1, quiet=("p2",))
    assert "p2" not in room.clients, "it has said nothing of a load"


@pytest.mark.parametrize("players", [2, 3])
@pytest.mark.parametrize("silent", [srv.RUN_TIMEOUT_S + 0.5, 14])
def test_and_without_who_is_gone(run, caplog, silent, players):
    """As long as it takes to be put out of a run. Then nobody stands at its start for them, and they come in at a door if they are back."""
    server, room = run(players, joinv=1, refv=3)
    wiped(server, room)
    for c in room.players():
        send_from(server, room, c.client_id, {"t": "ready", "ready": True})
    server.later(room, silent, quiet=("p1",))
    assert restarts(server, room, "p2")
    gone = client(room, "p1")
    assert gone not in room.in_run() and gone.left_run and not gone.ready and gone.died is None
    assert sorted(server.got(client(room, "p2"), "run_start")[-1]["slots"]) == [str(n) for n in range(2, players + 1)]
    assert room.run_host_slot == 2 and room.order == list(range(2, players + 1)) and set(room.run_people) == set(room.order)
    assert any("p1 (slot 1)" in r.getMessage() and "the run begins without them" in r.getMessage() for r in caplog.records)
    server.later(room, 0.75, quiet=("p1",))
    says(server, room, "p1", "ping")                                     # their line is there again
    send_from(server, room, "p1", {"t": "ready", "ready": True})         # (their game sees in the lobby that they are not)
    assert gone in server.waiting(room) and room.host() is gone


def test_nobody_is_left_out_if_nobody_is_heard(run):
    """A start that waited for the room's server: then the line that is gone is the relay's own."""
    server, room = run()
    wiped(server, room)
    server.later(room, 14, quiet=("p1", "p2"))
    server.start_run(room, frm="death")
    assert len(room.in_run()) == 2


@pytest.mark.parametrize("players", [2, 3])
@pytest.mark.parametrize("silent", [srv.RUN_TIMEOUT_S + 1, 14])
@pytest.mark.parametrize("first", ["the restart itself", "a heartbeat"])
def test_nor_as_this_relays_own_line_is_back(run, first, silent, players):
    """One of them is the first who gets through. Nothing has come from the others for as long, and it does a moment later."""
    server, room = run(players)
    wiped(server, room)
    everybody = tuple(room.clients)
    server.later(room, silent, quiet=everybody)
    if first == "a heartbeat":
        says(server, room, "p1", "ping")
        server.tick_room(room)
        server.clock += 0.2
    assert restarts(server, room, "p1")
    assert len(room.in_run()) == players


def test_but_who_is_not_back_with_the_others_is_gone_then(run):
    server, room = run(3)
    wiped(server, room)
    server.later(room, 12, quiet=("p1", "p2", "p3"))
    server.later(room, srv.RUN_TIMEOUT_S - 1, quiet=("p3",))
    assert set(room.clients) == {"p1", "p2", "p3"}
    server.later(room, 1.5, quiet=("p3",))
    assert restarts(server, room, "p2")
    assert {c.client_id for c in room.in_run()} == {"p1", "p2"}


@pytest.mark.parametrize("camp", [0, 1.5, 2.5, 4, 6])
def test_and_who_is_gone_has_no_more_time_because_the_other_one_loads_something(run, camp):
    """Two in a room, and one of them has closed the game. Nothing comes from the other's either while it loads the camp. That was taken for this
    relay's own line, and they stood at the start of the next run for up to eight seconds, for somebody who had been gone for longer than that."""
    server, room = run(2)
    wiped(server, room)
    server.later(room, 9.5 - camp, quiet=("p2",))
    for _ in range(2):
        says(server, room, "p1", "loading", b=1, o=CAMP)
    server.later(room, camp, quiet=("p1", "p2"))
    says(server, room, "p1", "ping")
    server.later(room, 0.5, quiet=("p2",))
    assert set(room.clients) == {"p1", "p2"}
    assert restarts(server, room, "p1", frm="camp")
    assert [c.client_id for c in room.in_run()] == ["p1"]


def test_nor_because_this_relays_line_was_gone_twice(run):
    """What counts is for how long nothing has come from them while others were heard."""
    server, room = run(3)
    wiped(server, room)
    everybody = ("p1", "p2", "p3")
    server.later(room, 5, quiet=everybody)
    server.later(room, 2, quiet=("p3",))
    server.later(room, 5, quiet=everybody)
    server.later(room, 0.5, quiet=("p3",))
    assert restarts(server, room, "p2") and len(room.in_run()) == 3, "two and a half seconds may be a bad line"
    wiped(server, room)


@pytest.mark.parametrize("known", [None, 3])
@pytest.mark.parametrize("theirs", [False, True], ids=["a friend's room", "their room"])
def test_a_game_that_closes_as_it_comes_in_at_a_door(run, known, theirs):
    """The relay took it out of the run by itself, and it stayed in the room as one that loads: in the next run everybody stood at the start for up
    to a minute, and whoever had opened the room was waited for as long before one could begin. That one is out sooner. Anybody else is not: a
    machine that needs 45 s for a floor was, and each new connection had its tries anew, with everybody at a door for 5 s."""
    server, room = run(3, joinv=1, refv=3)
    joins(server, room, "p4", 204)
    send_from(server, room, "p4", {"t": "ready", "ready": True})
    new = client(room, "p4")
    new.longest_load = known
    if theirs:
        new.nth = 0  # (they had opened it, and were back after a crash)
    server.let_in(room, 2)
    says(server, room, "p4", "loading", b=1)
    server.later(room, 12, quiet=("p4",))
    server.turn_away(room, new, "their game was not there in time")
    assert "p4" in room.clients and room.started, "a slow machine is still in the room"
    for cid in ("p1", "p2", "p3"):
        dies(server, room, cid)
    assert not room.started and restarts(server, room)
    assert new not in room.in_run()
    waits = srv.LOADING_GRACE_S if not theirs else srv.LOADING_OUTSIDE_S if known is None else srv.LOADING_ALONE_S
    server.later(room, waits - 12 - 2.5, quiet=("p4",))
    assert "p4" in room.clients
    server.later(room, 2.5, quiet=("p4",))
    assert "p4" not in room.clients


def test_who_is_back_after_that_is_waited_for_as_anybody_else(run):
    """What they load then is the camp, and not that floor any more."""
    server, room = run(2, joinv=1, refv=3)
    joins(server, room, "p3", 203)
    send_from(server, room, "p3", {"t": "ready", "ready": True})
    new = client(room, "p3")
    server.let_in(room, 2)
    says(server, room, "p3", "loading", b=1)
    server.later(room, 12, quiet=("p3",))
    server.turn_away(room, new, "their game was not there in time")
    server.later(room, 20, quiet=("p3",))
    says(server, room, "p3", "ping")
    loads(server, room, "p3", CAMP, srv.LOADING_OUTSIDE_S - 1, back=False)
    assert "p3" in room.clients
    server.later(room, 1.5, quiet=("p3",))
    assert "p3" not in room.clients


def test_a_slow_machine_that_did_not_come_in_at_a_door_is_in_the_next_run(run):
    server, room = run(2, joinv=1, refv=3)
    joins(server, room, "p3", 203)
    send_from(server, room, "p3", {"t": "ready", "ready": True})
    new = client(room, "p3")
    server.let_in(room, 2)
    says(server, room, "p3", "loading", b=1)
    server.later(room, 12, quiet=("p3",))
    server.turn_away(room, new, "their game was not there in time")
    server.later(room, 8, quiet=("p3",))
    says(server, room, "p3", "ping")                    # the floor is there, too late
    assert new.loading_until == 0 and new.last_seen > new.turned_away and new.longest_camp is None
    loads(server, room, "p3", CAMP, 10, back=False)     # that is where it goes
    for cid in ("p1", "p2"):
        dies(server, room, cid)
    assert restarts(server, room) and new in room.in_run()


# ------------------------------------------------- games from before dev133 say it in a run only


def older(monkeypatch, players=2):
    return rooms.after_the_wipe(monkeypatch, players)


@pytest.mark.parametrize("stays", [0, 20])
def test_an_older_game_that_is_closed_on_the_death_screen(monkeypatch, stays):
    """It may be loading the camp and says nothing of that. So it has the rest of its minute, as until 1.0.36."""
    server, room = older(monkeypatch)
    server.later(room, stays)
    server.later(room, srv.LOADING_GRACE_S - stays - 1, quiet=("p2",))
    assert "p2" in room.clients
    server.later(room, srv.CLIENT_TIMEOUT_S, quiet=("p2",))
    assert "p2" not in room.clients


def test_an_older_game_is_not_left_out(monkeypatch):
    """...but for one that has not come in at a door just before."""
    server, room = older(monkeypatch, 3)
    server.later(room, 14, quiet=("p2", "p3"))
    client(room, "p3").turned_away = server.clock
    assert restarts(server, room)
    assert [c.client_id for c in room.in_run()] == ["p1", "p2"]


def test_the_time_an_older_game_was_on_the_death_screen_is_no_load(monkeypatch):
    """Three times the longest one is waited for if that game closes in one."""
    server, room = older(monkeypatch)
    server.later(room, 40)
    assert restarts(server, room)
    rooms.loads(server, room, "p2", 3, s=0)
    assert 3 <= client(room, "p2").longest_load < 4


@pytest.mark.parametrize("silent", [1, 6, 12])
def test_an_older_game_that_was_silent_as_the_run_began(monkeypatch, silent):
    """After its minute it has as long as anybody in a run, but from its start on."""
    server, room = older(monkeypatch)
    server.later(room, srv.LOADING_GRACE_S + 1)
    server.later(room, silent, quiet=("p2",))
    assert restarts(server, room) and client(room, "p2") in room.in_run()
    server.later(room, srv.RUN_TIMEOUT_S - 0.5, quiet=("p2",))
    assert client(room, "p2") in room.in_run()
    server.later(room, 1, quiet=("p2",))
    assert "p2" not in room.clients


def test_the_servers_game_has_its_time_as_before(monkeypatch):
    """It says so in a run only, and nobody waits for it."""
    monkeypatch.setitem(back.CAPS, "loadv", 1)
    server, room = back.playing(monkeypatch, players=1)
    says(server, room, "sim", "loading", b=1)
    dies(server, room, "p1")
    assert not room.started and room.sim_in_run
    says(server, room, "sim", "ping", clock=server.clock + 1)
    server.later(room, 30, quiet=("sim",))
    assert "sim" in room.clients


# ------------------------------------------------------------ somebody is heard, and hears nothing


def goes_by(server, room, seconds, deaf=(), quiet=()):
    """Every game says that it is there, and all but the deaf ones have what was said."""
    end = server.clock + seconds
    while server.clock < end:
        server.clock += 0.25
        for cid in list(room.clients):
            if cid not in quiet:
                says(server, room, cid, "ping")
                if cid not in deaf:
                    send_from(server, room, cid, {"t": "ack", "seq": room.event_seq})
        server.tick_room(room)


@pytest.mark.parametrize("players", [2, 3])
def test_a_line_that_is_open_one_way_only(run, caplog, players):
    """The others waited for the word of whoever has the room, who had not heard that there was a question: until that game gave up on this relay by
    itself, more than half a minute later. Nor did anybody in a run hear what they had to."""
    server, room = run(players)
    wiped(server, room)
    goes_by(server, room, 1)
    goes_by(server, room, 40, deaf=("p1",))
    assert "p1" in room.clients, "there was nothing to hear"
    server.sequence_event(room, origin_slot=2, kind="x", payload={})
    goes_by(server, room, srv.CLIENT_TIMEOUT_S - 0.5, deaf=("p1",))
    assert "p1" in room.clients
    goes_by(server, room, 1, deaf=("p1",))
    assert "p1" not in room.clients and len(room.clients) == players - 1
    assert "p1" in room.kept_places(), "they come back"
    assert any("(slot 1) is heard and hears nothing" in r.getMessage() for r in caplog.records)
    # its next heartbeat has an answer of its own: that game joins again
    server.sent.clear()
    server.on_ping({"t": "ping", "room": room.code, "cid": "p1", "h": "p1a-1", "port": 201}, rooms.addr(201))
    assert told(server, 201, "gone")


def test_if_nobody_hears_anything_it_is_the_relays_line(run):
    server, room = run(3)
    server.sequence_event(room, origin_slot=2, kind="x", payload={})
    goes_by(server, room, 5, deaf=("p1", "p2"))
    server.sequence_event(room, origin_slot=2, kind="x", payload={})
    goes_by(server, room, 40, deaf=("p1", "p2", "p3"))
    assert len(room.clients) == 3


@pytest.mark.parametrize("seconds", [srv.CLIENT_TIMEOUT_S + 1, 28])
def test_and_whoever_hears_something_again_first_is_only_the_first(run, seconds):
    server, room = run(3)
    server.sequence_event(room, origin_slot=2, kind="x", payload={})
    goes_by(server, room, seconds, deaf=("p1", "p2", "p3"))
    for cid in ("p1", "p2", "p3"):
        send_from(server, room, cid, {"t": "ack", "seq": room.event_seq})
        server.clock += 0.3
        for one in room.players():
            one.last_seen = server.clock
        server.tick_room(room)
    assert len(room.clients) == 3


def test_while_the_others_are_told_something_all_the_time(run):
    """They have it a moment later each time, and that is nothing to begin with again."""
    server, room = run(3)
    for _ in range(int(srv.CLIENT_TIMEOUT_S) + 2):
        server.sequence_event(room, origin_slot=2, kind="x", payload={})
        server.tick_room(room)
        goes_by(server, room, 1, deaf=("p1",))
    assert set(room.clients) == {"p2", "p3"}


def test_and_whoever_does_not_is_out_then(run):
    server, room = run(3)
    server.sequence_event(room, origin_slot=2, kind="x", payload={})
    goes_by(server, room, srv.CLIENT_TIMEOUT_S + 1, deaf=("p1", "p2", "p3"))
    goes_by(server, room, 3, deaf=("p1",))
    assert set(room.clients) == {"p2", "p3"}


@pytest.mark.parametrize("dead", [False, True], ids=["in the run", "on the death screen"])
def test_an_older_game_that_hears_nothing_has_its_time_as_before(monkeypatch, dead):
    """It gives up on us after half a minute, and goes on if it hears something again until then. The public version would not come back."""
    server, room = older(monkeypatch)
    if not dead:
        assert restarts(server, room)
        for c in room.players():
            plays(server, room, c.client_id, 1, 60)
    server.sequence_event(room, origin_slot=2, kind="x", payload={})
    goes_by(server, room, 40, deaf=("p1",))
    assert set(room.clients) == {"p1", "p2"}


def test_the_only_other_one_falls_silent_meanwhile(run):
    """A game that says nothing has not heard anything either, as far as anybody can tell."""
    server, room = run()
    wiped(server, room)
    server.sequence_event(room, origin_slot=2, kind="x", payload={})
    goes_by(server, room, srv.CLIENT_TIMEOUT_S - 4, deaf=("p1",))
    goes_by(server, room, 12, deaf=("p1",), quiet=("p2",))
    assert set(room.clients) == {"p1", "p2"}
    goes_by(server, room, 1, deaf=("p1",))
    assert set(room.clients) == {"p2"}


@pytest.mark.parametrize("others", ["there are none", "they are silent"])
def test_if_nobody_waits_for_them_they_stay(run, others):
    server, room = run()
    if others == "there are none":
        server.drop_client(room, client(room, "p2"), "left")
    server.sequence_event(room, origin_slot=1, kind="x", payload={})
    goes_by(server, room, srv.LOADING_GRACE_S / 2, deaf=("p1",), quiet=("p2",) if others == "they are silent" else ())
    assert "p1" in room.clients


def test_a_slow_line_is_not_deaf(run):
    """It takes what it is told, one at a time."""
    server, room = run()
    for _ in range(100):
        server.sequence_event(room, origin_slot=2, kind="x", payload={})
    for k in range(20):
        goes_by(server, room, 3, deaf=("p1",))
        send_from(server, room, "p1", {"t": "ack", "seq": k + 1})
    assert "p1" in room.clients


def test_nor_is_a_game_that_loads(run):
    server, room = run()
    loads(server, room, "p1", None, 0, back=False)
    server.sequence_event(room, origin_slot=2, kind="x", payload={})
    goes_by(server, room, 18, quiet=("p1",))
    goes_by(server, room, srv.CLIENT_TIMEOUT_S - 1, deaf=("p1",))
    assert "p1" in room.clients


def test_nor_is_the_servers_game_put_out_for_it(monkeypatch):
    """Nobody waits for that one here (sim_silence and SIM_LACKS_S are its rules)."""
    server, room = back.playing(monkeypatch)
    server.sequence_event(room, origin_slot=2, kind="x", payload={})
    goes_by(server, room, 30, deaf=("sim",))
    assert "sim" in room.clients


# ================================================================ whole rooms: every game with all of its Lua, and the real relay


def in_the_run(room, games=None, frames=60):
    """Do they all play in it?"""
    return all(g["Network.isInRun()"] and g["state.screen"] == LEVEL and g.at[1] > frames for g in games or room.alive)


def presses(room, *who, within):
    """These players press restart. How long until the next run has begun?"""
    epoch, pressed = room.room.input_epoch, room.ms
    for g in who:
        g.rt.execute(PRESS)
    room.until(lambda: room.room.input_epoch != epoch, within)
    return (room.ms - pressed) / 1000


def ready_in_the_camp(room):
    for g in room.players:
        if g["state.screen"] != CAMP:
            g.rt.execute("warp(1, 1, THEME.BASE_CAMP)")
    room.until(lambda: all(g["state.screen"] == CAMP and g["state.loading"] == 0 for g in room.players), 20)
    room.run(2)
    for g in room.players:
        g.rt.execute("Network.setReady(true, 194)")
    room.run(0.5)


def through_the_door(room, host, seconds):
    """The host walks to the camp's door and presses the button for it, and time goes by."""
    host.rt.execute("atTheDoor()")
    end = room.ms + 200
    room.play = lambda n, g: 32 if g is host and room.ms < end else 0
    room.run(seconds)


# --------------------------------------------------------------------------- a line that was gone


@pytest.mark.parametrize("first", [True, False], ids=["the first run", "after a run"])
@pytest.mark.parametrize("before, gone", [(0, 0), (0, 4), (0, 12), (0, 20), (0, 40), (10, 17), (14, 20)])
def test_the_camps_door_after_the_line_was_gone(monkeypatch, before, gone, first):
    """The host has walked through it, and nothing was heard of them for `gone` seconds, `before` of them already then. When they were back in the
    room the door did nothing any more: their game took the run for asked for, until they left the camp."""
    room = bench(monkeypatch, 2, builds=True) if first else after_a_wipe(monkeypatch, 2)
    host = room.players[0]
    ready_in_the_camp(room)
    epoch = room.room.input_epoch
    line = bend_all(room, [], host.port)
    room.run(before)
    through_the_door(room, host, max(gone - before, 0.1))
    line()
    room.run(12)
    if room.room.input_epoch == epoch:
        assert host["Network.isHost()"] and host["Network.phase"] == "lobby"
        host.rt.execute("Network.setReady(true, 194)")
        room.run(1)
        through_the_door(room, host, 4)
    assert room.room.input_epoch != epoch
    room.until(lambda: in_the_run(room), 30)
    room.check()


@pytest.mark.parametrize("public", [False, True], ids=["a private room", "a public one"])
def test_the_door_of_a_camp_that_was_there_before_the_line_was(monkeypatch, public):
    """Nothing was heard for so long that their game joined the room once more. Meanwhile Quick Restart had begun a run of their own, which they
    ended. Nobody made the door of that camp the room's then: it led into a run of their own again, and the others waited."""
    room = Bench(monkeypatch, players=2, server=False)
    room.room.public = public
    room.relay.push_lobby(room.room)
    room.run(1)
    for g in room.players:
        g.rt.execute("warp(1, 1, THEME.BASE_CAMP); state.quest_flags = 0")  # (nobody has pressed anything)
    room.run(3)
    host, friend = room.players
    assert [g["state.screen"] for g in room.players] == [CAMP, CAMP] and not any(g["Network.isInRun()"] for g in room.players)
    host.rt.execute("atTheDoor()")
    room.run(1)
    epoch, line = room.room.input_epoch, bend_all(room, [], host.port)
    room.until(lambda: host["Network.phase"] == "connecting", 40)
    host.rt.execute(PRESS)
    room.until(lambda: host["state.screen"] == LEVEL and host["state.loading"] == 0, 10)
    host.rt.execute("play_adventure()")
    room.until(lambda: host["state.screen"] == CAMP and host["state.loading"] == 0, 10)
    assert host["Network.phase"] == "connecting"
    line()
    room.until(lambda: host["Network.phase"] == "lobby", 20)
    room.run(2)
    assert room.room.input_epoch == epoch and [c.ready for c in room.room.players()] == [not public] * 2
    for g in room.players if public else [host]:
        through_the_door(room, g, 1)
    room.until(lambda: room.room.input_epoch != epoch, 5)
    room.until(lambda: in_the_run(room), 30)
    room.check()


@pytest.mark.parametrize("who", [0, 1])
@pytest.mark.parametrize("gone", [4, 12, 17, 20, 40])
def test_quick_restart_after_the_line_was_gone(monkeypatch, gone, who):
    """They had pressed it on the death screen. For ten seconds after that no press counted, although nobody had heard of the first one."""
    room = after_a_wipe(monkeypatch, 2)
    one, epoch = room.players[who], room.room.input_epoch
    room.run(2)
    line = bend_all(room, [], one.port)
    one.rt.execute(PRESS)
    room.run(gone)
    line()
    room.run(3)
    pressed = 0
    while room.room.input_epoch == epoch and pressed < 3:
        one.rt.execute(PRESS)
        room.run(1)
        pressed += 1
    assert room.room.input_epoch != epoch and pressed <= 2
    room.until(lambda: in_the_run(room), 30)
    room.check()


# ------------------------------------------------------------------------- a machine that is slow


@pytest.mark.parametrize("players, who", [(2, 0), (2, 1), (3, 1)])
@pytest.mark.parametrize("camp", [10_000, 18_000])
def test_somebody_restarts_as_a_slow_machine_goes_to_the_camp(monkeypatch, camp, players, who):
    """Nothing is wrong anywhere. Its last load of the camp was quick, and this one takes so many ms."""
    room = after_a_wipe(monkeypatch, players)
    slow, other = room.players[who], room.players[1 - who]
    slow.rt.execute("campMs = %d; warp(1, 1, THEME.BASE_CAMP)" % camp)
    room.run(1)
    waits = presses(room, other, within=40)
    assert waits < 2 if who else camp / 1000 - 2 < waits < camp / 1000 + 2, "only for the word of whoever has the room"
    room.until(lambda: in_the_run(room), 40)
    assert not progress.told(room, "timed out")
    room.check()


@pytest.mark.parametrize("asks", [False, True])
def test_a_machine_that_needs_25_seconds_for_the_camp_each_time(monkeypatch, asks):
    """After the first time the relay knows that. Then it is three times as long."""
    room = bench(monkeypatch, 1, builds=True)
    host, slow = room.players[0], one_more_game(room, 2)
    slow.rt.execute("campMs = 25000")
    progress.joins(room, slow)
    room.until(lambda: slow["Network.phase"] == "lobby", 5)
    slow.rt.execute("warp(1, 1, THEME.BASE_CAMP)")
    room.run(27)
    assert slow["state.screen"] == CAMP and slow["state.loading"] == 0
    assert 24 < next(c for c in room.room.players() if c.slot == 2).longest_camp < 26
    ready_in_the_camp(room)
    through_the_door(room, host, 3)
    room.floor(1)
    for g in room.players:
        g.rt.execute("wipeFrames = 60")
    room.play = lambda n, g: DOWN if g["state.screen"] == LEVEL else 0
    room.until(lambda: all(g["state.screen"] == DEATH and g["state.loading"] == 0 for g in room.players), 40)
    room.play = lambda n, g: 0
    slow.rt.execute("campMs = 34000; warp(1, 1, THEME.BASE_CAMP)")
    room.run(1)
    if asks:
        assert presses(room, host, within=5) < 2
        room.until(lambda: in_the_run(room), 60)
    else:
        room.run(36)
    assert not progress.told(room, "timed out")
    room.check()


# ------------------------------------------------------------------------- a game that is closed


def closes_in_the_load(monkeypatch, host):
    """Somebody comes in at the door after the first floor, and their game closes in that load. `host`: it is whoever opened the room, and it is the
    second time for them. Returns (room, the others) when the relay has given up on it."""
    room = bench(monkeypatch, 3 if host else 2, builds=True)
    room.start()
    room.floor(1)
    room.play = stands
    if host:
        room.players[0].dead = True
        room.run(12)
        new = room.starts_again(1)
    else:
        new = newcomer(room, 3, builds=True)
    room.run(4)
    room.play = walks
    new.rt.execute("loadMs = 3000")
    others = [g for g in room.players if g is not new]
    room.until(lambda: new["Network.isInRun()"] and new["state.loading"] != 0, 60)
    room.run(1)
    new.dead = True
    room.until(lambda: progress.told(room, "could not come in"), 70)
    room.until(lambda: in_the_run(room, others, 30), 40)
    return room, others


def die(room, others):
    for g in others:
        g.rt.execute("wipeFrames = 60")
    room.play = lambda n, g: DOWN if g["state.screen"] == LEVEL else 0
    room.until(lambda: all(g["state.screen"] == DEATH and g["state.loading"] == 0 for g in others), 40)
    room.play = lambda n, g: 0
    room.run(2)


@pytest.mark.parametrize("vote", [False, True], ids=["they died", "a vote"])
@pytest.mark.parametrize("host", [False, True])
def test_a_game_that_closed_as_it_came_in(monkeypatch, host, vote):
    """The next run began with it, and the others stood at its start for up to 41 seconds. If it was that of whoever had opened the room,
    they waited for its word before that: 35 seconds."""
    room, others = closes_in_the_load(monkeypatch, host)
    if vote:
        room.play = stands
        room.run(4)
    else:
        die(room, others)
    pressed = room.ms
    presses(room, *(others if vote else others[-1:]), within=30)
    assert sorted(room.room.run_people) == sorted(g["Network.slot"] for g in others)
    room.until(lambda: all(g.at[0] == 1 for g in others) and in_the_run(room, others, 30), 30)
    assert room.ms - pressed < (20_000 if host else 6_000)
    room.check()


def test_and_a_friend_who_joins_then_is_on_the_same_progress(monkeypatch):
    """They pressed JOIN while the others waited for the word of whoever had opened the room. That start ran out of time, and the run
    began with two progresses in it."""
    room, others = closes_in_the_load(monkeypatch, True)
    die(room, others)
    friend = progress.presses_join(room, 5)
    room.run(1.5)
    presses(room, others[-1], within=30)
    playing = [*others, friend]
    room.until(lambda: in_the_run(room, playing), 40)
    assert len({g["reached"] for g in playing}) == 1 and room.room.run_payload["word"] == 1
    room.check()


# --------------------------------------------------------- one message is lost, or all of them one way


def loses_the_lobby(room, to, people):
    """What says that so many are in the room now does not get to that game, once."""
    lost = []

    def rule(way, port, m):
        if way == "down" and port == to.port and m["t"] == "lobby" and len(m["players"]) == people and not lost:
            lost.append(room.ms)
            return []
    room.rules.append(rule)
    return lost


@pytest.mark.parametrize("frames", [2, 8, 14])
def test_somebody_joins_as_the_others_vote(monkeypatch, frames):
    """Whoever has the room is in the camp, and has not heard of them as they answer. They were not asked again: 35 seconds."""
    room = bench(monkeypatch, 3, builds=True)
    room.start()
    room.floor(1)
    room.play = stands
    room.run(3)
    host, second, third = room.players
    host.rt.execute("Network.endMyRun(); InputSync.endSession(); warp(1, 1, THEME.BASE_CAMP)")
    room.run(6)
    assert host["state.screen"] == CAMP and host["Network.isHost()"] and not host["Network.isInRun()"]
    friend = one_more_game(room, 4)
    room.run(1)
    lost = loses_the_lobby(room, host, 4)
    epoch, pressed = room.room.input_epoch, room.ms
    for g in (second, third):
        g.rt.execute(PRESS)
    for _ in range(frames):
        room.step()
    progress.joins(room, friend)
    room.until(lambda: room.room.input_epoch != epoch, 30)
    assert lost and room.ms - pressed < 5000 and room.room.run_payload["word"] == 1
    room.check()


@pytest.mark.parametrize("size, frames", [(0, 2), (0, 10), (100_000, 2), (100_000, 10), (100_000, 24)])
def test_and_whoever_has_the_room_is_in_the_run_too(monkeypatch, size, frames):
    """It is somebody else's game that asks, the one with the lowest slot."""
    room = bench(monkeypatch, 2, builds=True)
    room.leaves(room.players.pop(0))
    room.run(1)
    host, first = room.players[0], newcomer(room, 3, builds=True)
    room.run(2)
    assert host["Network.isHost()"] and [host["Network.slot"], first["Network.slot"]] == [2, 1]
    room.start()
    room.floor(1)
    room.play = stands
    room.run(4)
    if size:
        host.rt.execute("reached = reached .. string.rep('x', %d); ModHost.saveNow()" % size)
        first.rt.execute("reached = reached .. string.rep('x', %d)" % size)
        room.run(3)
    third = one_more_game(room, 4)
    room.run(1)
    lost = loses_the_lobby(room, host, 3)
    epoch, pressed = room.room.input_epoch, room.ms
    for g in (host, first):
        g.rt.execute(PRESS)
    for _ in range(frames):
        room.step()
    progress.joins(room, third)
    room.until(lambda: room.room.input_epoch != epoch, 30)
    assert lost and room.ms - pressed < 5000
    room.check()


@pytest.mark.parametrize("seconds", [10, 25, 60])
def test_whoever_has_the_room_hears_nothing(monkeypatch, seconds):
    """The relay hears them, so they were there, and the others waited for them until their game gave up: 39 to 63 seconds."""
    room = after_a_wipe(monkeypatch, 3)
    host, asks, third = room.players
    room.run(2)
    end = room.ms + 1000 * seconds
    room.rules.append(lambda way, who, m: [] if who == host.port and way == "down" and room.ms < end else None)
    room.run(2)
    assert presses(room, asks, within=25) < 20
    room.until(lambda: in_the_run(room, [asks, third]), 20)
    room.until(lambda: room.ms > end, 120)
    room.until(lambda: host["Network.phase"] != "error" and host["Network.isActive()"], 40)
    assert host["Network.isHost()"], "the room is theirs again"
    room.check()


# --------------------------------------------------------------------------- the others have begun without them


KEEPS = pytest.mark.parametrize("keeps", [False, True], ids=["no mod keeps anything", "with shared progress"])
NEXT_DOOR = "A run is on. You come in at its next door"


def after_a_run(monkeypatch, players, keeps):
    """Everybody looks at the death screen."""
    if keeps:
        return after_a_wipe(monkeypatch, players)
    room = Bench(monkeypatch, players=players, server=False)
    room.play = walks
    room.start()
    room.floor(1)
    die(room, room.players)
    return room


def begins_without(room, out, gone=9):
    """The line of that game is gone for so long, and as it is somebody else restarts. Then it is back."""
    others = [g for g in room.players if g is not out]
    line = bend_all(room, [], out.port)
    room.run(gone)
    presses(room, others[-1], within=20)
    line()
    room.play = stands
    assert out["Network.slot"] not in room.room.run_people, "the run has begun with them"
    return others


def comes_in(room, out):
    """At the next door, with nobody doing anything for it."""
    assert not out["Network.isInRun()"]
    room.play = walks
    room.until(lambda: in_the_run(room, room.players, 30), 60)
    room.check()


@pytest.mark.parametrize("camp", [1500, 2500])
@pytest.mark.parametrize("players", [2, 3])
def test_a_game_was_closed_and_all_the_others_load_the_camp(monkeypatch, players, camp):
    """Nobody is heard for a moment then. They stood on the first floor of the next run for seven seconds after that, for somebody who had been gone for longer
    than it takes."""
    room = after_a_run(monkeypatch, players, False)
    here, gone = room.players[:-1], room.players[-1]
    gone.dead = True
    room.run(8)
    for g in here:
        g.rt.execute("campMs = %d; play_adventure()" % camp)
    room.until(lambda: all(g["state.screen"] == CAMP and g["state.loading"] == 0 for g in here), 20)
    room.run(1)
    pressed = room.ms
    presses(room, here[0], within=5)
    room.until(lambda: in_the_run(room, here, 30), 40)
    assert room.ms - pressed < 2000
    room.check()


@KEEPS
@pytest.mark.parametrize("gone", [9, 13])
def test_somebody_in_the_camp_is_left_out(monkeypatch, gone, keeps):
    """Everybody was ready, and the host walks through the door. The relay takes them for not ready then, and their game was not told so: they stood in
    the camp for the whole of that run."""
    room = bench(monkeypatch, 3, builds=True) if keeps else Bench(monkeypatch, players=3, server=False)
    ready_in_the_camp(room)
    host, _, out = room.players
    epoch, line = room.room.input_epoch, bend_all(room, [], out.port)
    room.run(gone - 0.5)
    through_the_door(room, host, 0.5)
    room.until(lambda: room.room.input_epoch != epoch, 6)
    line()
    room.play = stands
    room.run(4)
    assert out.said.count(NEXT_DOOR) == 1 and out["state.screen"] == CAMP
    comes_in(room, out)


@pytest.mark.parametrize("lost", [False, True], ids=["heard", "lost"])
@pytest.mark.parametrize("presses_at", [None, 0.2, 0.5])
def test_somebody_who_has_been_through_the_door_of_a_public_room_is_left_out(monkeypatch, presses_at, lost):
    """They need not go through it once more, and nobody tells them to: that would take it back. Nor if they press Quick Restart at once, or if the
    first word that they are ready again does not come through."""
    room = Bench(monkeypatch, players=3, server=False)
    room.room.public = True
    room.relay.push_lobby(room.room)
    room.run(1)
    for g in room.players:
        g.rt.execute("warp(1, 1, THEME.BASE_CAMP)")
    room.run(3)
    one, two, out = room.players
    assert not any(c.ready for c in room.room.players())
    through_the_door(room, out, 0.5)
    through_the_door(room, one, 0.5)
    epoch, line = room.room.input_epoch, bend_all(room, [], out.port)
    room.run(9)
    assert room.room.input_epoch == epoch
    through_the_door(room, two, 0.5)
    room.until(lambda: room.room.input_epoch != epoch, 6)
    assert sorted(room.room.run_people) == [1, 2]
    line()
    room.play = stands
    words = [1 if lost else 0]
    room.bend("ready", [], way="up", port=out.port, when=lambda m: words.append(1) or len(words) - 1 <= words[0])
    room.until(lambda: out["EventSync.runWithoutUs()"], 5)
    if presses_at is not None:
        room.run(presses_at)
        out.rt.execute(PRESS)
    room.run(5)
    assert [s for s in out.said if "run is on" in s] == [NEXT_DOOR]
    comes_in(room, out)


@KEEPS
@pytest.mark.parametrize("who", [0, 2])
@pytest.mark.parametrize("public", [False, True], ids=["a private room", "a public one"])
def test_somebody_on_the_death_screen_is_left_out(monkeypatch, who, public, keeps):
    """They looked at it for as long as that run took, and nobody said a word."""
    room = after_a_run(monkeypatch, 3, keeps)
    room.room.public = public
    room.relay.push_lobby(room.room)
    room.run(1)
    out = room.players[who]
    gone = 18 if keeps and who == 0 else 9  # (the word of whoever has the room is waited for until they are out of it)
    begins_without(room, out, gone)
    room.run(6)
    assert out.said.count(NEXT_DOOR) == 1 and out["state.screen"] == CAMP and out["Network.isActive()"]
    assert out["Network.slot"] in [c.slot for c in room.relay.waiting(room.room)], "ready, without a door"
    comes_in(room, out)


@KEEPS
@pytest.mark.parametrize("before", [False, True], ids=["after it", "before it"])
@pytest.mark.parametrize("public", [False, True], ids=["a private room", "a public one"])
def test_and_they_press_quick_restart(monkeypatch, keeps, before, public):
    """...as the first thing that they do when their line is back, or while it was gone. The host's game was asked for what the mods are on, in the
    middle of the run, for 35 seconds. Then: the server does not answer. And in a public room they had to go through the camp's door first, which
    nobody else on the death screen has to."""
    room = after_a_run(monkeypatch, 3, keeps)
    room.room.public = public
    room.relay.push_lobby(room.room)
    out = room.players[2]
    line = bend_all(room, [], out.port)
    if before:
        room.run(3)
        out.rt.execute(PRESS)
        room.run(6)
    else:
        room.run(9)
    presses(room, room.players[1], within=20)
    line()
    room.play = stands
    room.run(0.7)
    n = len(out.said)
    if not before:
        out.rt.execute(PRESS)
    room.run(12)
    assert [s for s in out.said[n:] if "run is on" in s] == [NEXT_DOOR] and out["state.screen"] == CAMP
    assert not [s for s in out.said[n:] if "does not answer" in s or "as soon as everybody has" in s]
    comes_in(room, out)


@KEEPS
@pytest.mark.parametrize("who", [0, 2])
def test_and_that_run_is_over_before_they_come_in(monkeypatch, who, keeps):
    """They were out of every run after it as well: what they asked for was from the run before, for the relay. In the camp the third press began a run
    of that game's own."""
    room = after_a_run(monkeypatch, 3, keeps)
    room.run(1)
    out = room.players[who]
    others = begins_without(room, out, 18 if keeps and who == 0 else 9)
    room.until(lambda: in_the_run(room, others), 30)
    room.run(3)
    die(room, others)
    assert not room.room.started and out["state.screen"] == CAMP
    epoch, n = room.room.input_epoch, len(out.said)
    out.rt.execute(PRESS)
    room.run(6)
    if who == 0:
        assert room.room.input_epoch != epoch and len(room.room.in_run()) == 3
    else:
        assert room.room.input_epoch == epoch and out.said[n:] == ["Only the host can start the run!"]
        presses(room, others[-1], within=20)
    room.until(lambda: in_the_run(room), 30)
    room.check()


def test_and_after_that_they_restart_like_anybody_else(monkeypatch):
    """What they ask for is for the run that they were in last, and no longer for the one that had begun without them."""
    room = after_a_run(monkeypatch, 3, False)
    out = room.players[1]
    begins_without(room, out)
    room.run(4)
    comes_in(room, out)
    for _ in range(2):
        die(room, room.players)
        assert presses(room, out, within=5) < 2
        room.play = stands
        room.until(lambda: in_the_run(room), 30)
    room.check()


def test_the_next_run_begins_as_they_go_to_the_camp(monkeypatch):
    """In a public room it takes a door to be ready, but for the run that they had missed. That one is over, and so it is with this."""
    room = after_a_run(monkeypatch, 3, False)
    room.room.public = True
    room.relay.push_lobby(room.room)
    room.run(1)
    out = room.players[2]
    begins_without(room, out)
    room.until(lambda: out["Network.backFromRun"], 10)
    room.relay.start_run(room.room, frm="death")
    room.until(lambda: in_the_run(room), 30)
    for g in room.players:
        g.rt.execute("play_adventure()")  # (in the pause menu they end it)
    room.run(4)
    assert {g["state.screen"] for g in room.players} == {CAMP} and not any(c.ready for c in room.room.players())
    room.check()


def test_they_have_lost_the_connection_there_and_are_back(monkeypatch):
    """The relay has put them out by then. Back in the room, they are on the death screen still, and the others play."""
    room = after_a_run(monkeypatch, 3, False)
    out = room.players[1]
    begins_without(room, out, 17)
    assert out["state.screen"] == DEATH and out["Network.slot"] not in [c.slot for c in room.room.players()]
    room.run(12)
    assert out.said.count(NEXT_DOOR) == 1 and out["state.screen"] == CAMP
    comes_in(room, out)


def test_the_run_before_is_not_over_on_their_game(monkeypatch):
    """The others have voted for a restart, and it is there in the very moment in which this one has been silent for too long."""
    room = Bench(monkeypatch, players=3, server=False)
    room.start()
    room.play = stands
    room.run(4)
    out = room.players[2]
    line, r = bend_all(room, [], out.port), room.room
    room.until(lambda: srv.now() - next(c for c in r.players() if c.slot == 3).last_seen > srv.RUN_TIMEOUT_S - 0.03, 10)
    room.ms += 60
    room.relay.start_run(r, frm="level")
    assert sorted(r.run_people) == [1, 2] and len(r.players()) == 3
    line()
    room.run(8)
    assert not out["Network.isInRun()"] and out["state.screen"] == CAMP and out.said.count(NEXT_DOOR) == 1
    comes_in(room, out)


@pytest.mark.parametrize("public", [False, True], ids=["a private room", "a public one"])
def test_somebody_new_is_told_once(monkeypatch, public):
    """They have come while the others play."""
    room = Bench(monkeypatch, players=2, server=False)
    room.start()
    room.room.public = public
    room.play = stands
    room.run(2)
    friend = room.newcomer()
    room.run(8)
    said = "A run is on. Enter a door to come into it" if public else NEXT_DOOR
    assert friend["state.screen"] == CAMP and friend.said.count(said) == 1 and not friend["Network.isInRun()"]
    if public:
        through_the_door(room, friend, 1)
    comes_in(room, friend)


@pytest.mark.parametrize("public", [False, True], ids=["a private room", "a public one"])
def test_whoever_goes_through_the_camps_door_at_once_reads_it_there(monkeypatch, public):
    """...and not once more two seconds later."""
    room = Bench(monkeypatch, players=2, server=False)
    room.start()
    room.room.public = public
    room.play = stands
    room.run(2)
    friend = room.newcomer()
    room.until(lambda: friend["Network.roomStarted"] and friend["state.screen"] == CAMP and friend["state.loading"] == 0, 5)
    through_the_door(room, friend, 0.5)
    room.run(6)
    assert [s for s in friend.said if "run is on" in s or "next door" in s] == ["Ready! You come in at the run's next door" if public else NEXT_DOOR]
    comes_in(room, friend)


@pytest.mark.parametrize("new", [True, False], ids=["somebody new", "they had ended it"])
@pytest.mark.parametrize("public", [False, True], ids=["a private room", "a public one"])
def test_quick_restart_in_the_camp_loads_nothing(monkeypatch, public, new):
    """They read that a run is on, and stay where they are. The camp was loaded once more for it, and a slow machine was not at the next door then."""
    room = Bench(monkeypatch, players=3 - new, server=False)
    room.start()
    room.room.public = public
    room.relay.push_lobby(room.room)
    room.play = stands
    room.run(2)
    if new:
        friend = room.newcomer()
    else:
        friend = room.players[2]
        friend.rt.execute("play_adventure()")
    room.run(5)
    assert friend["state.screen"] == CAMP and friend["state.loading"] == 0 and not friend["Network.isInRun()"]
    if public:
        through_the_door(room, friend, 1)
        room.play = stands
    n, before = len(friend.said), (friend["loads"], friend["#warps"])
    friend.rt.execute(PRESS)
    room.run(4)
    assert (friend["loads"], friend["#warps"]) == before and friend["state.screen"] == CAMP and friend["state.loading"] == 0
    assert friend.said[n:] == [NEXT_DOOR]
    comes_in(room, friend)


def friend_at_a_door(monkeypatch, joins_at):
    """Two play. Somebody joins at that moment, and the run takes three seconds to them. When were they in the camp, when was the door, and what have they read since?"""
    room = Bench(monkeypatch, players=2, server=False)
    room.start()
    room.play = walks
    room.until(lambda: room.ms >= joins_at, 60)
    friend = room.newcomer()
    room.bend("runpart", [3000], way="down", port=friend.port)
    came = room.ms
    room.until(lambda: "Coming into the run..." in friend.said, 60)
    door = room.ms
    comes_in(room, friend)
    return came, door, friend.said[friend.said.index("Coming into the run..."):]


def test_somebody_on_their_way_into_the_run_is_not_told_that_it_is_on(monkeypatch):
    """They had come into the camp less than two seconds before the others went through a door. They read that they come in, and then that they are in the next one."""
    came, door, _ = friend_at_a_door(monkeypatch, 7000)
    first = 7000 + (door - came) - 1500
    came, door, said = friend_at_a_door(monkeypatch, first)
    assert door - came < 2000, "they were told before that"
    assert not [s for s in said if "run is on" in s], said


def test_nor_once_more_if_that_did_not_work_out(monkeypatch):
    """They had read it. Then they went to the main menu just as they were let in, and they read that they come in at the next door instead."""
    room = Bench(monkeypatch, players=2, server=False)
    room.start()
    room.play = stands
    room.run(2)
    friend = room.newcomer()
    room.run(5)
    assert [s for s in friend.said if "run is on" in s] == [NEXT_DOOR]
    room.play = walks
    room.until(lambda: "Coming into the run..." in friend.said, 60)
    friend.rt.execute("state.screen_next = SCREEN.MENU; state.loading, state.fade_timer = FADE.OUT, 8")
    room.until(lambda: room.said("could not come in: their game was not in the camp any more"), 10)
    room.play = stands
    room.until(lambda: friend["state.screen"] == CAMP and friend["state.loading"] == 0, 20)
    room.run(5)
    assert [s for s in friend.said if "run is on" in s] == [NEXT_DOOR] and any("Trying again at the next door" in s for s in friend.said)
    comes_in(room, friend)


@pytest.mark.parametrize("how", ["before the run was sent to them", "in the room still", "they join it again"])
def test_the_run_that_they_were_on_their_way_into_is_over(monkeypatch, how):
    """Their line went as they were let in, and the others have begun another run without them. They are told that one is on, as anybody else is."""
    room = Bench(monkeypatch, players=2, server=False)
    room.start()
    room.play = walks
    room.run(2)
    friend, others, r = room.newcomer(), room.players[:2], room.room
    room.until(lambda: "Coming into the run..." in friend.said, 60)
    line, epoch = bend_all(room, [], friend.port), r.input_epoch
    room.play = stands
    if how == "they join it again":
        for g in others:
            g.rt.execute("play_adventure()")
        room.run(20)
        presses(room, others[0], within=5)
    elif how == "before the run was sent to them":
        with monkeypatch.context() as patch:
            patch.setattr(room.relay, "gone_quiet", lambda room: [c for c in room.players() if c.slot == 3])
            room.relay.start_run(r, frm="level")
    else:
        # (a vote passes in the very moment in which nothing has come from them for too long)
        room.until(lambda: srv.now() - next(c for c in r.players() if c.slot == 3).last_seen > srv.RUN_TIMEOUT_S - 0.03, 10)
        room.ms += 60
        room.relay.start_run(r, frm="level")
    assert r.input_epoch != epoch and sorted(r.run_people) == [1, 2] and len(r.players()) == (2 if how == "they join it again" else 3)
    assert friend["Joins.epoch"] == epoch
    n = len(friend.said)
    line()
    room.run(12)
    assert [s for s in friend.said[n:] if "run is on" in s] == [NEXT_DOOR] and friend["Joins.epoch"] is None
    comes_in(room, friend)


@pytest.mark.parametrize("how", ["the relay has put them out", "they leave it"])
@pytest.mark.parametrize("left", [6, 2])
@pytest.mark.parametrize("who, server", [(0, False), (1, False), (1, True)])
def test_the_run_is_over_for_them_as_it_fades_out_of_the_camp(monkeypatch, who, server, left, how):
    """Every warp that is made in the camp puts up the flag of Instant Restart, ours too, and one to the camp as well. Until dev135 it was taken for a
    press as soon as they were in no run: they asked for one, read twice that they are in the next one, and did not get to the camp."""
    room = Bench(monkeypatch, players=3, server=server)
    room.run(1)
    host, g = room.players[0], room.players[who]
    for p in room.players:
        p.rt.execute("Network.setReady(true, 194)")
    room.run(0.2)
    host.rt.execute("atTheDoor()")
    room.play = lambda n, game: 32 if game is host else 0
    room.until(lambda: g["state.screen"] == CAMP and g["state.loading"] == 1 and g["state.fade_timer"] <= left and g["EventSync.ownWarp"] is not None, 30)
    room.play = stands
    n, epoch, asked = len(g.said), room.room.input_epoch, len(room.wire)
    if how == "the relay has put them out":
        room.relay.drop_client(room.room, next(c for c in room.room.players() if c.slot == g["Network.slot"]), "a test")
    else:
        g.rt.execute("Network.endMyRun(); InputSync.endSession()")
    room.run(8)
    assert not [s for s in g.said[n:] if "in the next one" in s], g.said[n:]
    assert not [p for p in room.wire[asked:] if p.way == "up" and p.port == g.port and p.kind in ("start", "restart", "event:restart")]
    assert g["state.screen"] == CAMP and g["Network.phase"] == "lobby" and not g["Network.isInRun()"]
    comes_in(room, g)
    assert room.room.input_epoch == epoch
    room.check()


@pytest.mark.parametrize("server", [False, True])
@pytest.mark.parametrize("others", ["play on", "are in the camp"])
@pytest.mark.parametrize("left", [7, 1])
def test_a_press_on_the_way_to_the_camp_while_the_line_is_gone(monkeypatch, left, others, server):
    """Nothing was heard for so long that their game takes them to the camp, and in that fade they press Instant Restart. They get to the camp. (Until dev135
    to a floor of their own, and the room had them in the lobby.) The press is over with that: once the line is back, no run begins by itself."""
    room = Bench(monkeypatch, players=2, server=server)
    room.start()
    room.run(3)
    one, friend = room.players
    line = bend_all(room, [], one.port)
    room.until(lambda: one["state.screen"] == LEVEL and one["state.screen_next"] == CAMP and one["state.loading"] == 1 and one["state.fade_timer"] <= left, 60)
    assert one["Network.phase"] == "connecting" and one["EventSync.ownWarp.t == THEME.BASE_CAMP"]
    one.rt.execute(PRESS)
    if others == "are in the camp":
        friend.rt.execute("play_adventure()")
    room.until(lambda: one["state.screen"] == CAMP and one["state.loading"] == 0, 3)
    assert one["state.quest_flags & 1"] == 0
    room.run(2)
    epoch = room.room.input_epoch
    line()
    room.until(lambda: one["Network.phase"] == "lobby", 30)
    room.run(6)
    assert room.room.input_epoch == epoch
    if others == "are in the camp":
        assert [g["state.screen"] for g in room.players] == [CAMP, CAMP] and not any(g["Network.isInRun()"] for g in room.players)
        through_the_door(room, room.players[room.room.host().slot - 1], 1)
        room.until(lambda: in_the_run(room, room.players), 30)
    else:
        comes_in(room, one)
        assert room.room.input_epoch == epoch
    room.check()


@pytest.mark.parametrize("goes_on", [False, True], ids=["they stay there", "they go on to the camp"])
def test_somebody_who_is_out_of_the_run_presses_quick_restart_on_the_death_screen(monkeypatch, goes_on):
    """Their game does not know whether that run is over for everybody. The relay does, and starts nothing. They read why, and come in at the next door.
    If they are on their way to the camp by then, their game goes there once."""
    room = Bench(monkeypatch, players=3, server=False)
    room.start()
    room.play = stands
    room.run(3)
    out, epoch = room.players[2], room.room.input_epoch
    out.rt.execute("Network.endMyRun(); InputSync.endSession(); play_adventure(); state.screen_next = SCREEN.DEATH")
    room.run(3)
    assert out["state.screen"] == DEATH and not out["Network.isInRun()"] and not out["EventSync.runWithoutUs()"]
    assert not [s for s in out.said if "run is on" in s], "they know that"
    loads = out["loads"]
    out.rt.execute(PRESS)
    if goes_on:
        room.step()
        out.rt.execute("play_adventure()")
    room.run(4)
    assert out["loads"] == loads + 1
    assert out["state.screen"] == CAMP and [s for s in out.said if "run is on" in s] == [NEXT_DOOR]
    comes_in(room, out)
    assert room.room.input_epoch == epoch


@pytest.mark.parametrize("who", [0, 2])
def test_somebody_who_has_ended_their_adventure_presses_it_in_the_camp(monkeypatch, who):
    """They read that a run is on, and the host's game is not asked what the mods are on for that: it is in the middle of the run."""
    room = after_a_run(monkeypatch, 3, True)
    presses(room, room.players[0], within=20)
    room.play = stands
    room.until(lambda: in_the_run(room), 30)
    out = room.players[who]
    out.rt.execute("play_adventure()")
    room.run(4)
    assert out["state.screen"] == CAMP and not out["Network.isInRun()"] and not out["EventSync.runWithoutUs()"]
    epoch, n = room.room.input_epoch, len(room.wire)
    out.rt.execute(PRESS)
    room.run(4)
    assert [s for s in out.said if "run is on" in s] == [NEXT_DOOR]
    assert not [p for p in room.wire[n:] if p.kind in ("saveask", "restart")]
    comes_in(room, out)
    assert room.room.input_epoch == epoch


def test_nobody_in_the_run_before_is_told_that(monkeypatch):
    """Nor is anybody who has left the run that is on: they know that."""
    room = after_a_run(monkeypatch, 3, False)
    room.run(4)
    presses(room, room.players[1], within=5)
    room.play = stands
    room.until(lambda: in_the_run(room), 30)
    left = room.players[2]
    left.rt.execute("Network.endMyRun(); InputSync.endSession(); warp(1, 1, THEME.BASE_CAMP)")
    room.run(8)
    assert left["state.screen"] == CAMP and not left["Network.isInRun()"]
    assert not [s for g in room.players for s in g.said if "A run is on" in s]
    room.check()


def test_the_servers_game_stays_on_the_death_screen(monkeypatch):
    """Its line was gone as the next run began, and it is back in the room. The run after that one begins on the death screen, and with it."""
    room = Bench(monkeypatch, players=2, server=True)
    room.play = walks
    room.start()
    room.floor(1)
    die(room, room.alive)
    sim, line = room.sim, bend_all(room, [], room.sim.port)
    room.run(40)
    presses(room, room.players[0], within=20)
    room.play = stands
    room.run(2)
    line()
    room.run(8)
    assert sim["EventSync.runWithoutUs()"] and sim["state.screen"] == DEATH and [c.slot for c in room.room.in_run()] == [1, 2]
    die(room, room.players)
    presses(room, room.players[0], within=20)
    room.play = stands
    room.until(lambda: in_the_run(room, [*room.players, sim]), 30)
    assert not [s for s in sim.said if "run is on" in s]
    room.check()


@pytest.mark.parametrize("late", [40, 400, 2500])
def test_what_says_who_is_in_the_room_is_overtaken_by_the_start(monkeypatch, late):
    """It said that no run was on. Three seconds later that game was out of the one that had begun, and the others' was over with it."""
    room = Bench(monkeypatch, players=3, server=False)
    ready_in_the_camp(room)
    host, _, out = room.players
    room.bend("lobby", [late], way="down", port=out.port, when=lambda m: not m["started"])
    host.rt.execute("Network.setReady(true, 195)")
    room.run(0.05)
    epoch = room.room.input_epoch
    room.relay.start_run(room.room, frm="camp")
    room.run(9)
    assert room.room.started and room.room.input_epoch != epoch and in_the_run(room), [g.said for g in room.players]
    room.check()


@pytest.mark.parametrize("frames", [1, 5, 9, 12, 16])
def test_they_go_on_to_the_camp_as_the_run_begins(monkeypatch, frames):
    """A machine that takes 25 s for the camp each time. Their game had the start in the fade, was in the run by then, and said nothing of the camp:
    it was put out of the room 22 s later. Pressed a moment after the start it was in the camp and in the run, and the others waited for good."""
    room = bench(monkeypatch, 1, builds=True)
    slow = one_more_game(room, 2)
    slow.rt.execute("campMs = 25000; loadMs = 1000")
    progress.joins(room, slow)
    room.until(lambda: slow["Network.phase"] == "lobby", 5)
    slow.rt.execute("warp(1, 1, THEME.BASE_CAMP)")
    room.run(28)
    ready_in_the_camp(room)
    through_the_door(room, room.players[0], 3)
    room.play = walks
    room.floor(1)
    die(room, room.players)
    presses(room, room.players[0], within=5)
    for _ in range(max(0, frames - 9)):  # (the start takes 20 ms to them: so many frames before it is there, or after, they press)
        room.step()
    slow.rt.execute("warp(1, 1, THEME.BASE_CAMP)")
    room.play = stands
    room.until(lambda: in_the_run(room, frames=30), 60)
    assert not progress.told(room, "timed out")
    room.check()


@pytest.mark.parametrize("frames", [0, 4, 7])
@pytest.mark.parametrize("who", [0, 1])
@pytest.mark.parametrize("players", [2, 3])
def test_they_end_their_adventure_before_the_first_frame_of_the_run(monkeypatch, players, who, frames):
    """Its first floor is there and fades in. They stood in the camp then, and in the run, and the others waited for them for good."""
    room = after_a_wipe(monkeypatch, players)
    out = room.players[who]
    others = [g for g in room.players if g is not out]
    presses(room, room.players[1], within=5)
    room.until(lambda: out["Network.isInRun() and state.screen == SCREEN.LEVEL and state.loading == FADE.IN"], 8)
    for _ in range(frames):
        room.step()
    assert out["state.loading == FADE.IN"] and not out["InputSync.hasStarted()"]
    out.rt.execute("warp(1, 1, THEME.BASE_CAMP)")
    room.play = stands
    room.until(lambda: in_the_run(room, others), 10)
    assert not out["Network.isInRun()"] and out["state.screen"] == CAMP and [c.slot for c in room.room.in_run()] == [int(g["Network.slot"]) for g in others]
    room.play = walks
    room.until(lambda: in_the_run(room), 60)
    assert room.same() and out.at[0] >= 2, "they are in it again from a door on"
    room.check()


@pytest.mark.parametrize("how", ["crash", "leave"])
@pytest.mark.parametrize("server", [False, True], ids=["players' room", "with the server's game"])
@pytest.mark.parametrize("who, players, after", [(1, 2, 0.2), (0, 3, 0.6), (2, 3, 2.0)])
def test_who_was_on_a_screen_of_their_own_goes(monkeypatch, server, who, players, after, how):
    """One game took the door alone, for whatever reason, and before the floor is loaded again for everybody its player has had enough. What they
    pressed on the floor that the others are on nobody ever says, and the others stood on it for good, in every build (dev133)."""
    room = bench(monkeypatch, players, builds=True, server=server)
    room.play = stands
    room.start()
    room.floor(1)
    room.run(2)
    out = room.players[who]
    others = [g for g in room.alive if g is not out]
    out.rt.execute("state.screen_next, state.loading, state.fade_timer = SCREEN.TRANSITION, FADE.OUT, 8")
    room.until(lambda: out.at[0] == 2, 5)
    room.run(after)
    assert {g.at[0] for g in others} == {1}
    room.leaves(out, how)
    room.run(12)
    was = [g.at for g in others]
    room.run(2)
    assert all(g.at[0] == 1 and g.at[1] - f > 100 for g, (_, f) in zip(others, was)), (was, [g.at for g in others])
    assert room.same(games=others)
    room.play = walks
    room.floor(3)
    assert room.same(games=others)
    room.check()


@pytest.mark.parametrize("players, server", [(3, False), (4, False), (2, True)])
def test_whoever_is_left_there_alone_plays_on_as_quickly_as_ever(monkeypatch, players, server):
    """...for as long as that floor lasts. What the relay makes up for three who are gone is 180 frames in a second, and it came out of the same allowance as the 60 of whoever
    is left: after a minute they played at half the speed. And the server's game asked for each piece only after it had stood for a while, and they were held for it."""
    room = Bench(monkeypatch, players=players, server=server, recording=False)
    room.play = stands
    room.start()
    room.floor(1)
    stays, *outs = room.players
    for out in outs:
        out.rt.execute("state.screen_next, state.loading, state.fade_timer = SCREEN.TRANSITION, FADE.OUT, 8")
    room.until(lambda: all(out.at[0] == 2 for out in outs), 5)
    for out in outs:
        room.leaves(out)
    room.run(130)
    was = stays.at
    room.run(10)
    assert was[0] == stays.at[0] == 1 and stays.at[1] - was[1] > 10 * 57, (was, stays.at)
    assert not server or room.room.sim_in_run
    room.check()


@pytest.mark.parametrize("frames", [0, 3, 5])
def test_they_leave_for_the_main_menu_as_the_run_begins(monkeypatch, frames):
    """In the pause menu of the camp, while the screen is fading out for the run. They are out of it, as at any other time, and the others play."""
    room = Bench(monkeypatch, players=3, server=False)
    ready_in_the_camp(room)
    out, others = room.players[2], room.players[:2]
    through_the_door(room, others[0], 0.1)
    room.until(lambda: out["state.loading == FADE.OUT and state.screen_next == SCREEN.LEVEL"], 8)
    for _ in range(frames):
        room.step()
    assert out["state.loading == FADE.OUT and state.screen == SCREEN.CAMP"]
    out.rt.execute("play_adventure(); state.screen_next = SCREEN.MENU")
    room.play = stands
    room.run(6)
    assert not out["Network.isInRun()"] and out["state.screen"] == CAMP
    assert in_the_run(room, others) and [c.slot for c in room.room.in_run()] == [1, 2]
    room.check()


@pytest.mark.parametrize("version, camp", [("1.0.37", 11), ("1.0.36", None)])
def test_what_a_game_says_as_it_loads_something_in_a_run(monkeypatch, version, camp):
    room = Bench(monkeypatch, players=2, server=False)
    room.start()
    game = room.players[0]
    game.rt.execute("Network.serverVersion = '%s'" % version)
    for screen, says_it in ((CAMP, camp), (LEVEL, None), (DEATH, None)):
        n = len(room.wire)
        game.rt.execute("state.screen_next = %d; Network.sendLoadingNotice(); Network.sendLoadingNotice(true)" % screen)
        said = [(p.msg.get("b"), p.msg.get("o")) for p in room.wire[n:] if p.kind == "loading" and p.port == game.port]
        assert said == [(None, None), (1, says_it), (1, says_it)]
