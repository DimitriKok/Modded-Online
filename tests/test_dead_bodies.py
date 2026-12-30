"""A dead spelunker's body does not decide who is out of step (dev116).

Room FVSF, 1-1: player 1 had died on all three games. From 1:1560 the body lay a tile
or so away on the simulation server, in and out of a pool of water, and the living
player's record was the same on every game. Three checks later the server left the run
over the body alone, and with it went the only game that could have settled what parted
the two players a few hundred frames on.

Three games run the shipped gate, checksum and judge through the real Python relay (see
tests/test_server_supplies.py).

Run:  python -m pytest tests/test_dead_bodies.py -q
"""
import pytest

import test_server_supplies as three

DIE = "w[1].health = 0; w[1].x, w[1].y = 35.2, 118.05"
AWAY = "w[1].x, w[1].y = 38.06, 116.05"


def room_with_a_body(at=50):
    room = three.Room()
    room.act((1, 2, 5), at, DIE)
    return room


def drift(room, slots, frames=range(130, 1300, 40), code="w[1].x = w[1].x + 0.4"):
    for at in frames:
        room.act(slots, at, code)


def settled(room):
    for slot, rt in room.games.items():
        assert rt.eval("steppedOut") is None, f"slot {slot}: {rt.eval('steppedOut')}"
        assert rt.eval("desyncReported") is False, slot
        assert rt.eval("#errors") == 0, slot
        for word in ("CHECKSUM", "CORRECTION", "SUPPLIES"):
            assert room.lines(slot, word) == [], (slot, word)


def test_the_server_stays_when_only_a_body_lies_elsewhere():
    room = room_with_a_body()
    drift(room, (5,))
    room.play(1250)
    settled(room)
    assert room.games[5].eval("serverLink.chkStreak") == 0


def test_a_body_only_one_player_has_elsewhere_is_no_correction_and_no_floor_restart():
    room = room_with_a_body()
    for rt in room.games.values():
        rt.execute("Network.config.autoFloorResync = true")
    drift(room, (2,))
    room.play(1250)
    settled(room)
    assert room.games[5].eval("module.canRecover(2, 3, 1200)") is False


@pytest.mark.parametrize("change", ["w[1] = nil", "w[1].layer = 1",
                                    "w[1].overlay = { type = { id = 15 } }"])
@pytest.mark.parametrize("slots", [(5,), (2,)])
def test_a_body_that_is_gone_or_carried_on_one_game_only_counts_no_more(change, slots):
    room = room_with_a_body()
    room.act(slots, 130, change)
    room.play(850)
    settled(room)


@pytest.mark.parametrize("change", ["w[2].x = 40.5", "w[2].health = 1", "w[2].layer = 1",
                                    "w[2].health = 0", "w[2] = nil",
                                    "w[2].overlay = { type = { id = 15 } }"])
def test_a_living_spelunker_that_differs_still_moves_the_server_out(change):
    room = room_with_a_body()
    drift(room, (5,))
    room.act((5,), 130, change)
    room.play(470)
    assert room.games[5].eval("steppedOut") is None, "two checks are not three"
    room.play(490)
    assert "moved differently" in room.games[5].eval("steppedOut")


@pytest.mark.parametrize("slots", [(5,), (1, 2)])
def test_dead_on_one_side_only_is_a_real_difference(slots):
    room = three.Room()
    room.act(slots, 50, "w[1].health = 0")
    room.play(370)
    assert "moved differently" in room.games[5].eval("steppedOut")


def test_players_who_disagree_about_the_living_are_still_told():
    room = room_with_a_body()
    drift(room, (2,))
    room.act((2,), 130, "w[2].x = 40.5")
    room.play(490)
    assert room.lines(5, "CORRECTION sent for 3:240 to slot(s) 2")
    for slot in (1, 2):
        assert room.games[slot].eval("desyncReported") is True


def test_a_spelunker_who_comes_back_to_life_counts_again():
    room = room_with_a_body()
    room.act((5,), 130, AWAY)
    room.act((1, 2, 5), 370, "w[1].health = 4")
    room.play(610)
    assert room.games[5].eval("steppedOut") is None
    room.play(730)
    assert "moved differently" in room.games[5].eval("steppedOut")


def test_the_living_players_supplies_are_still_settled_beside_a_body_that_differs():
    room = room_with_a_body()
    drift(room, (2,))
    room.act((1, 5), 130, "w[2].inventory.bombs = 3")
    room.play(260)
    assert room.bombs(2) == (3, 3, 3)


def test_the_log_says_once_a_floor_that_a_body_lies_elsewhere():
    room = room_with_a_body()
    drift(room, (5,), frames=(130,), code=AWAY)
    room.play(850)
    note, = room.lines(5, "BODY")
    assert "p1" in note and "3:240" in note
    assert "38.06,116.05" in note and "35.20,118.05" in note and "slot 1" in note
    for slot in (1, 2):
        assert room.lines(slot, "BODY") == [], "the players' games agree with each other"
    room = room_with_a_body()
    room.act((2,), 130, "w[1] = nil")
    room.play(850)
    for slot in (1, 2, 5):
        note, = room.lines(slot, "BODY")
        assert "gone" in note


def test_nothing_is_said_of_a_body_every_game_has_in_one_place():
    room = room_with_a_body()
    drift(room, (1, 2, 5))
    room.play(850)
    assert all(room.lines(slot, "BODY") == [] for slot in (1, 2, 5))
