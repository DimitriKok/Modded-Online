"""Tests that the server knows who is DRIVING the run, not just who holds slot 1.

Whose word counts as the world host's (where a floor leads, whose run somebody gets who comes in at
a door) was once answered with `room.host()`. Those are not the same thing:

  1. player 1's game crashes; player 2 (slot 2) carries the run on
  2. player 1 comes back and `free_slot()` hands them slot 1 again
  3. `room.host()` is therefore player 1, who is still WAITING to come into the run
  4. what player 2 says, who really is driving it, is dropped, silently

Who is out of the run must never count as its host, whatever they are to the room. The room tracks
`run_host_slot` explicitly and promotes it on departure, mirroring the client's
`Network.runHostSlot`. Who comes in later does not take it over either: tests/test_relay_joins.py.

Run:  python -m pytest tests/test_run_host_tracking.py -q
"""

from __future__ import annotations

import pathlib
import sys

SERVER_DIR = pathlib.Path(__file__).resolve().parent.parent / "server"
sys.path.insert(0, str(SERVER_DIR))

import server as srv  # noqa: E402


def make_room(*slots, late=(), left=()):
    room = srv.Room("TEST", "m", "v")
    for slot in slots:
        c = srv.Client(("127.0.0.1", 100 + slot), 100 + slot, f"p{slot}", f"cid{slot}")
        c.slot = c.nth = slot
        c.late_pending = slot in late
        c.left_run = slot in left
        room.clients[c.client_id] = c
    return room


def client_at(room, slot):
    return next(c for c in room.clients.values() if c.slot == slot)


def test_in_run_excludes_a_late_joiner():
    room = make_room(1, 2, late=(1,))
    assert [c.slot for c in room.in_run()] == [2]


def test_promote_picks_the_lowest_slot_actually_playing():
    room = make_room(2, 3)
    assert room.promote_run_host() == 2


def test_promote_ignores_a_late_joiner_holding_the_lowest_slot():
    """The whole bug: the returning player has slot 1 again before they are in the run."""
    room = make_room(1, 2, late=(1,))
    assert room.promote_run_host() == 2, (
        "a player waiting in the camp was treated as the one driving the run"
    )


def test_promote_is_zero_when_nobody_is_playing():
    room = make_room(1, late=(1,))
    assert room.promote_run_host() == 0


def test_the_reported_sequence_end_to_end():
    """host's game crashes -> peer drives -> host returns to slot 1, and is the room's host again."""
    room = make_room(1, 2)
    room.run_host_slot = 1                      # as start_run would set it

    # player 1 leaves: the room drops them and promotes
    departing = client_at(room, 1)
    room.clients.pop(departing.client_id)
    assert departing.slot == room.run_host_slot  # this is what triggers promotion
    assert room.promote_run_host() == 2

    # player 1 comes back, gets slot 1 again, and waits in the camp
    assert room.free_slot() == 1
    back = srv.Client(("127.0.0.1", 111), 111, "p1", "cid1b")
    back.slot, back.nth = room.free_slot(), departing.nth
    back.late_pending = True
    room.clients[back.client_id] = back

    assert room.host() is back, "sanity: the room's host really is the rejoiner"
    assert room.run_host_slot == 2, (
        "the rejoiner became the run host again, so what the peer says about the run "
        "would be dropped"
    )


def test_a_non_host_leaving_does_not_move_the_run_host():
    """The case that already worked must keep working."""
    room = make_room(1, 2)
    room.run_host_slot = 1
    leaving = client_at(room, 2)
    room.clients.pop(leaving.client_id)
    assert leaving.slot != room.run_host_slot   # so no promotion happens
    assert room.run_host_slot == 1


def test_in_run_excludes_someone_who_ended_their_adventure():
    """Leaving the RUN does not leave the ROOM — that is why the header still
    counted them, and why the run host was never handed on."""
    room = make_room(1, 2, left=(1,))
    assert [c.slot for c in room.in_run()] == [2]


def test_ending_your_adventure_hands_the_run_host_on():
    """The path a player actually takes when they "leave the game".

    drop_client never runs here (they stay in room.clients), so a promotion that
    only lived there could not help — which is why the previous fix did nothing
    for this repro.
    """
    room = make_room(1, 2)
    room.run_host_slot = 1
    client_at(room, 1).left_run = True           # what on_endrun sets
    assert room.promote_run_host() == 2, (
        "the room still named a run host that had stopped playing, so nobody's word "
        "counted for the run"
    )
