"""The relay's half of the frame count that all hosted mods of a run have in common (dev139, relay 1.0.40): `clk`.

Each game says with its heartbeat how far its own count is. Every game of the room goes to one number as a run begins, and as everybody loads a floor again. The relay says which: a little more
than the highest that any of them has by now, so that nobody's goes back. At a door it says one only if somebody comes in whose own is higher than those of the run, or may be by then. Whole games are in
tests/test_mod_clock.py.

Run:  python -m pytest tests/test_relay_clock.py -q
"""

from __future__ import annotations

import json
import logging

import pytest

import test_relay_joins as joins
import test_server_return as back
from test_relay_decides import alone
from test_sim_server import addr, client, hello, send_from

srv = back.srv
SECOND = 60  # of them


@pytest.fixture(autouse=True)
def everything_is_logged(caplog):
    caplog.set_level(logging.INFO)


def says(server, room, cid, clock, **more):
    send_from(server, room, cid, {"t": "ping", "at": 1, "clk": clock, **more})


def restart(server, room, cid="p1"):
    """A new run. Returns what each game in the room hears of its number."""
    server.sent.clear()
    server.clock += srv.RESTART_DEDUP_S + 1
    send_from(server, room, cid, {"t": "restart"})
    named = [back.Relay.got(server, c, "run_start")[-1].get("clk") for c in room.clients.values()]
    assert len(set(named)) == 1
    return named[0]


def test_a_run_begins_a_little_further_than_the_highest_of_them(monkeypatch):
    server, room = alone(monkeypatch, players=3)
    says(server, room, "p1", 79)
    says(server, room, "p2", 4401)
    says(server, room, "p3", 0)
    named = restart(server, room)
    waited = (srv.RESTART_DEDUP_S + 1) * SECOND
    assert named == 4401 + waited + srv.CLOCK_AHEAD
    assert type(named) is int and SECOND < srv.CLOCK_AHEAD < 30 * SECOND


@pytest.mark.parametrize("quiet", [0, 0.4, 7.5])
def test_whose_count_goes_on_while_nothing_is_heard_of_it(monkeypatch, quiet):
    """A game says it every half a second, and none while it loads."""
    server, room = alone(monkeypatch)
    says(server, room, "p1", 1000)
    server.clock += quiet
    says(server, room, "p2", 1000)
    expected = 1000 + (quiet + srv.RESTART_DEDUP_S + 1) * SECOND + srv.CLOCK_AHEAD
    assert abs(restart(server, room) - expected) <= 1


def test_it_is_known_from_the_first_word_on(monkeypatch):
    server = back.Relay(monkeypatch)
    server.on_create(hello("create", "p1", 201, **joins.decides.CAPS), addr(201))
    room = next(iter(server.rooms.values()))
    server.on_join(hello("join", "p2", 202, room=room.code, clk=70_000, **joins.decides.CAPS), addr(202))
    back.relay.start(server, room)
    named = back.Relay.got(server, client(room, "p1"), "run_start")[-1]["clk"]
    assert named == 70_000 + srv.CLOCK_AHEAD


def test_whoever_had_the_highest_leaves(monkeypatch):
    """The others have gone to that number, and the relay has not heard that of them yet."""
    server, room = alone(monkeypatch, players=3)
    says(server, room, "p1", 10)
    says(server, room, "p3", 90_000)
    first = restart(server, room)
    assert first > 90_000
    send_from(server, room, "p3", {"t": "leave"})
    assert restart(server, room) > first


def test_somebody_in_the_camp_counts_as_well(monkeypatch):
    """They are in the next run, or come into this one."""
    server, room = joins.run_of(monkeypatch)
    joins.newcomer(server, room, clk=123_456)
    says(server, room, "p1", 50)
    warp(server, room)
    again = server.got(client(room, "p1"), "floor_warp")[-1]["clk"]
    assert again > 123_456
    assert restart(server, room) > again


def test_the_servers_game_counts_as_well(monkeypatch):
    server, room = back.playing(monkeypatch)
    says(server, room, "sim", 60_000)
    says(server, room, "p1", 50)
    assert restart(server, room) > 60_000


def test_games_that_say_nothing_of_it_hear_nothing_of_it(monkeypatch):
    """Those before dev139, and those without a hosted mod."""
    server, room = joins.run_of(monkeypatch)
    assert restart(server, room) is None
    joins.newcomer(server, room)
    joins.moves(server, room, "p1", 1, 60)
    joins.moves(server, room, "p2", 1, 60)
    joins.leaves_a_floor(server, room, "p1", "p2")
    assert "clk" not in joins.coming(server, room, "p1")[-1]
    warp(server, room)
    assert "clk" not in server.got(client(room, "p2"), "floor_warp")[-1]


# ------------------------------------------------------------------------------ a floor that is loaded again


def warp(server, room, cid="p1", **more):
    back.event(server, room, cid, "floor_warp", dict(dict(w=1, l=2, t=1, a=11, b=-22, ord=2, q=11, st={}, dk=[]), **more))


@pytest.mark.parametrize("theirs", [None, 5, 1 << 40, "7", {"a": 1}])
def test_a_floor_that_everybody_loads_again(monkeypatch, theirs):
    """It is the relay's word and not that of whoever's floor it is."""
    server, room = alone(monkeypatch, players=3)
    for n, clock in ((1, 700), (2, 712), (3, 705)):
        says(server, room, f"p{n}", clock)
    warp(server, room, **({} if theirs is None else {"clk": theirs}))
    said = [server.got(client(room, f"p{n}"), "floor_warp")[-1] for n in (1, 2, 3)]
    assert {p["clk"] for p in said} == {712 + srv.CLOCK_AHEAD}
    assert said[0]["st"] == {} and said[0]["q"] == 11, "the rest is as it was"


def test_nobody_has_one_and_somebody_says_one_all_the_same(monkeypatch):
    server, room = alone(monkeypatch)
    warp(server, room, clk=5)
    assert "clk" not in server.got(client(room, "p2"), "floor_warp")[-1]


# ------------------------------------------------------------------------------ at a door


def at_the_door(monkeypatch, runs, comes):
    server, room = joins.run_of(monkeypatch)
    for cid in ("p1", "p2"):
        says(server, room, cid, runs)
    joins.newcomer(server, room, **({} if comes is None else {"clk": comes}))
    server.sent.clear()
    joins.leaves_a_floor(server, room, "p1", "p2")
    said = [joins.coming(server, room, cid)[-1] for cid in ("p1", "p2", "p3")]
    assert said[0] == said[1] == said[2]
    return server, room, said[0].get("clk")


@pytest.mark.parametrize("comes", [None, 0, 40_000, 90_000])
def test_somebody_comes_in_whose_count_is_behind(monkeypatch, comes):
    """Theirs goes to where that of the run is, and nobody else notices anything."""
    assert at_the_door(monkeypatch, 100_000, comes)[2] is None


@pytest.mark.parametrize("comes", [99_900, 100_000, 500_000])
def test_somebody_comes_in_whose_count_is_ahead(monkeypatch, comes):
    """...or may be by the time that they are there."""
    server, room, named = at_the_door(monkeypatch, 100_000, comes)
    assert named >= max(comes, 100_000) + srv.CLOCK_AHEAD
    assert restart(server, room) > named


def test_what_a_run_says_to_whoever_comes_in_has_no_old_number(monkeypatch):
    """Theirs is that of the world host's game as it loads that floor (`st`), and not what the run began with."""
    server, room = joins.run_of(monkeypatch)
    says(server, room, "p1", 100)
    named = restart(server, room)
    assert named is not None and "clk" not in room.run_payload
    for cid in ("p1", "p2"):
        joins.moves(server, room, cid, 1, 60)
    joins.newcomer(server, room)
    joins.leaves_a_floor(server, room, "p1", "p2")
    joins.sends_the_run(server, room, "p1", joins.the_run(st={"clk": 4711}))
    run = joins.got_the_run(server, room, "p3")
    assert run["st"]["clk"] == 4711 and "clk" not in run["run"]


# ------------------------------------------------------------------------------ what comes from outside


SAYS_IT = {"ping": {"t": "ping", "room": "ROOM", "cid": "p1", "at": 1, "ping": 20},
           **{kind: {**hello(kind, "p1", 201, room="ROOM", mod="m", modv="v"), "t": kind} for kind in ("create", "join", "matchmake")}}


@pytest.mark.parametrize("kind", SAYS_IT)
@pytest.mark.parametrize("said", [-1, 1.5, "12", True, 1 << 31, [3]])
def test_a_word_with_something_else_in_it_is_refused(said, kind):
    kept, why = srv.intake.read(json.dumps({**SAYS_IT[kind], "clk": said}).encode())
    assert kept is None and "clk" in why


@pytest.mark.parametrize("kind", SAYS_IT)
@pytest.mark.parametrize("said", [0, 1, (1 << 31) - 1])
def test_and_one_with_a_number_is_not(said, kind):
    kept, why = srv.intake.read(json.dumps({**SAYS_IT[kind], "clk": said}).encode())
    assert kept is not None and kept["clk"] == said, why


def test_nobody_can_send_it_beyond_what_a_game_can_count(monkeypatch):
    """A mod may write it where the engine has 32 bits."""
    server, room = alone(monkeypatch)
    says(server, room, "p2", (1 << 31) - 1)
    for _ in range(3):
        assert 0 < restart(server, room) <= 1 << 30
