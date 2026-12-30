"""Which game puts which other one right (server/referee.py, dev130): a spelunker that is dead on
one game only, cursed, holding something else, or where no distance leads to, and monsters, items
and blocks. The referee says who takes from whom and who sees to it, and lets the messages between
the two pass. Here the rules alone, with made-up reports. The relay around them is in
tests/test_relay_repairs.py, whole games in tests/test_players_repair.py.

Run:  python -m pytest tests/test_referee_repairs.py -q
"""

from __future__ import annotations

import pytest

import test_referee as made
from test_referee import chk, dead, elsewhere, told, who

TRIES, TELLS = made.referee.TAKE_TRIES, made.referee.TAKE_TELLS

CURSED = dict(c={"1": [1, 1, -1, 0, 0]})
CURSED2 = dict(c={"2": [1, 1, -1, 0, 0]})
FAR = dict(w={"1": who(15.0)}, h=8)               # a distance is the answer
LAYER = dict(w={"1": who(10.0, layer=1)}, h=8)    # ...and here it is not
BOMBS = dict(b={"1": [9, 4, 4]})
ITEMS = dict(g=[3, 111, 0, 0, 4, 999, 0, 0, 60, 333])
SNAKES = dict(g=[2, 110, 0, 0, 5, 222, 0, 0, 60, 333])


def both(*parts):
    """Several things wrong on one game."""
    out = {}
    for part in parts:
        for key, v in part.items():
            out[key] = {**out[key], **v} if isinstance(v, dict) and key in out else v
    return out


def ref(*slots, host=None, late=()):
    r = made.ref(*slots, host=host)
    r.judging = r.can_take = r.can_mend = True
    r.rules.new = dict.fromkeys(late, 0)
    return r


def judged(r, *each, f=120, s=1):
    """Everybody's check of one frame, in the order of the slots. What each is told, by kind."""
    check = None
    for slot, more in zip(list(r.players), each):
        check = r.report(slot, chk(s=s, f=f, **more)) or check
    assert check is not None, "not judged"
    out = {}
    for slot, d in check.orders:
        assert d["s"] == s and d["k"] not in out.setdefault(slot, {}) or d["k"] == "apart"
        out[slot].setdefault(d["k"], []).append({k: v for k, v in d.items() if k not in ("k", "s", "to")})
        assert d["to"] == (slot if d["k"] in ("gold", "put", "apart") else [slot])
    return {slot: {k: v if k == "apart" else v[0] for k, v in got.items()} for slot, got in out.items()}


def takes(r, *each, f=120, s=1):
    """...who takes from whom, by that: slot -> from, or (from, which spelunkers)."""
    return {slot: got["take"]["from"] if "who" not in got["take"] else (got["take"]["from"], got["take"]["who"])
            for slot, got in judged(r, *each, f=f, s=s).items() if "take" in got}


def want(r, slot, to, n=1, f=130, s=1):
    return r.between(slot, {"k": "want", "s": s, "n": n, "f": f, "to": to})


def have(r, slot, to, n=1, f=130, s=1, p=True, **more):
    d = {"k": "have", "s": s, "n": n, "to": to, **({"f": f} if f else {}), **({"p": {"1": [1, 2]}} if p else {}), **more}
    return r.between(slot, d)


def taken(r, slot, giver, n=1, f=130, s=1):
    """The whole of it, as it goes between the two."""
    assert want(r, slot, giver, n, f, s) and have(r, giver, slot, n, f, s)


# ------------------------------------------------------------------ who takes from whom


@pytest.mark.parametrize("slot", [1, 2])
def test_a_life_at_once_and_alive_beats_dead(slot):
    """Whoever's game it is, the room host's too: the other has that spelunker."""
    r = ref()
    each = [dead(1) if n == slot else {} for n in (1, 2)]
    assert takes(r, *each) == {slot: 3 - slot}
    assert f"told slot {slot} to take slot {3 - slot}'s spelunkers" in told(r)


@pytest.mark.parametrize("what", [CURSED, dict(c={"1": [1, 0, 7, 0, 0]}), dict(c={"1": [1, 0, -1, 420, 0]}),
                                  dict(c={"1": [1, 0, -1, 0, 540]})])
def test_a_condition_at_two_checks_in_a_row(what):
    r = ref()
    assert takes(r, {}, what) == {}
    assert takes(r, {}, what, f=240) == {2: 1}
    r = ref()
    assert takes(r, {}, what) == {} and takes(r, {}, {}, f=240) == {} and takes(r, {}, what, f=360) == {}


def test_of_the_same_spelunker():
    r = ref()
    assert takes(r, {}, CURSED) == {} and takes(r, {}, CURSED2, f=240) == {}
    assert takes(r, {}, CURSED2, f=360) == {2: 1}


def test_a_check_that_is_missing_in_between_is_not_one_at_which_it_was_right():
    r = ref()
    assert takes(r, {}, CURSED) == {}
    r.report(1, chk(f=240))
    assert takes(r, {}, CURSED, f=360) == {2: 1}


@pytest.mark.parametrize("there", [
    LAYER, dict(w={"1": who(10.0, on=890)}, h=8), dict(w={"1": who(15.0, movable=0)}, h=8),
    dict(w={"1": who(15.0, state=9)}, h=8), dict(w={"1": [15.0, 100.0, 0.05, 0, 1, 0, 0, 1]}, h=8)])
def test_a_place_no_distance_leads_to_at_two_in_a_row(there):
    r = ref()
    assert takes(r, {}, there) == {}
    got = judged(r, {}, there, f=240)
    assert got == {2: {"take": {"f": 240, "from": 1}}}, "and is not told a place beside that"


def test_where_a_distance_was_tried_and_did_not_do_at_three():
    r = ref()
    assert judged(r, {}, FAR) == {}
    assert judged(r, {}, FAR, f=240) == {2: {"put": {"f": 240, "w": {"1": who(10.0)}}}}
    assert judged(r, {}, FAR, f=360) == {2: {"take": {"f": 360, "from": 1}}}


def test_what_only_the_hash_has_at_three():
    r = ref()
    assert [takes(r, {}, dict(h=8), f=120 * n) for n in (1, 2, 3)] == [{}, {}, {2: 1}]


def test_all_that_is_wrong_goes_at_once():
    r = ref()
    judged(r, {}, both(CURSED, dict(c={"2": [1, 0, -1, 420, 0]})))
    assert takes(r, {}, both(CURSED, dict(c={"2": [1, 0, -1, 420, 0]})), f=240) == {2: 1}
    want(r, 2, 1, f=250), have(r, 1, 2, f=250)
    assert r.repairs.tries[2] == {"kit": 1}


def test_whoever_has_a_life_wrong_loses_what_else_is_even():
    """Player 2 took the dead one's bag there. That is the same mistake, not another one."""
    r = ref()
    got = judged(r, both(dead(1), dict(b={"2": [8, 8, 4]}, m={"1": -40})), {})
    assert got[1]["take"] == {"f": 120, "from": 2} and got[1]["sup"]["p"] == {"2": [4, 4, 0]} and 2 not in got
    assert "no dropout or repair" in told(r)


@pytest.mark.parametrize("each, order", [
    (({}, {}, dead(1)), {3: 1}), ((dead(1), {}, {}), {1: 2}), (({}, dead(1), dead(1)), {2: 1, 3: 1}),
])
def test_with_three_the_most_are_right(each, order):
    r = ref(1, 2, 3)
    assert takes(r, *each) == (order if order != {2: 1, 3: 1} else {1: 2})


def test_two_at_once_from_the_same_one():
    r = ref(1, 2, 3, 4, host=4)
    assert takes(r, dead(1), {}, {}, dead(2)) == {1: 2, 4: 2}


def test_the_giver_is_one_with_nothing_wrong_then_the_room_hosts():
    r = ref(1, 2, 3, 4)
    judged(r, BOMBS, {}, {}, dead(1))
    assert r.repairs.takes[4].giver == 2, "slot 1 has other bombs than the rest"
    r = ref(1, 2, 3, 4, host=3)
    assert takes(r, {}, {}, {}, dead(1)) == {4: 3}


@pytest.mark.parametrize("late, giver", [((), 1), ((1,), 2), ((1, 2), 4), ((2, 3), 1), ((1, 2, 4), 1)])
def test_and_rather_one_that_was_there_than_one_that_has_just_come_in(late, giver):
    """What is compared is right there, too. What is not may be missing: they have the run from the others."""
    r = ref(1, 2, 3, 4, late=late)
    assert takes(r, {}, {}, dead(1), {}) == {3: giver}


@pytest.mark.parametrize("late", [(2, 3), (1, 3), (1, 2)])
def test_two_who_have_just_come_in_take_nobody_from_the_third(late):
    """Curse, place and life: whatever those two have alike and the one who was there has not."""
    for what, when in ((dead(1), 1), (CURSED, 2), (LAYER, 2), (dict(h=8), 3)):
        r, stays = ref(1, 2, 3, late=late), 6 - sum(late)
        each = [{} if n == stays else what for n in (1, 2, 3)]
        got = {}
        for n in range(when):
            assert not got
            got = takes(r, *each, f=120 + 120 * n)
        assert got[min(late)] == stays and stays not in got


def test_where_the_giver_has_something_wrong_itself_only_that_one_is_taken():
    r = ref(1, 2, 3)
    judged(r, {}, CURSED2, CURSED)
    # slot 2 has the second one cursed, slot 3 the first one, and slot 1 nothing
    assert takes(r, {}, CURSED2, CURSED, f=240) == {2: 1, 3: 1}
    r = ref(1, 2, 3)
    judged(r, {}, CURSED2, CURSED)
    assert takes(r, BOMBS, CURSED2, CURSED, f=240) == {2: (1, [2])}, "...and now other bombs of the first one"


@pytest.mark.parametrize("wrong, giver, later", [
    (CURSED, BOMBS, 240),                                   # of the same spelunker
    (dict(h=8), dict(b={"2": [9, 4, 4]}), 360),             # what only the hash has is taken with all of them
])
@pytest.mark.parametrize("third", [False, True])
def test_nobody_gives_what_it_has_wrong_in_something_else(wrong, giver, later, third):
    """Whoever takes a spelunker takes its bombs and health as well. Game 2 has those wrong, and game 3,
    which has it all right, cannot give at the moment. Game 1 waits: else two had the wrong bombs."""
    r = ref(1, 2, 3)
    for f in range(120, later, 120):
        assert takes(r, wrong, giver, {}, f=f) == {}
    r.absent = set() if third else {3}
    assert takes(r, wrong, giver, {}, f=later) == ({1: 3} if third else {})
    r.absent = set()
    assert third or takes(r, wrong, giver, {}, f=later + 120) == {1: 3}


def test_but_a_life_does_not_wait_for_that():
    r = ref(1, 2, 3, 4)
    r.absent = {3, 4}
    assert takes(r, dead(1), BOMBS, {}, {}) == {1: (2, [1])}


def test_and_of_a_life_and_a_curse_only_the_life():
    """Both are due on game 2. The curse waits: with it the bombs would come along that game 1 has wrong."""
    r = ref(1, 2, 3)
    assert takes(r, {}, CURSED2, {}) == {}
    r.absent = {3}
    assert takes(r, dict(b={"2": [9, 4, 4]}), both(CURSED2, dead(1)), {}, f=240) == {2: (1, [1])}


def test_two_dead_each_on_the_game_where_the_other_lives():
    """Neither has both right. One takes the first from the other, and then it is the other way
    round: two games that took from each other at once would wait for each other."""
    r = ref()
    assert takes(r, dead(1), dead(2)) == {1: (2, [1])}
    taken(r, 1, 2)
    assert takes(r, {}, dead(2), f=240) == {2: 1}


def test_nobody_gives_while_it_takes():
    """Three games, and each has another thing wrong."""
    r = ref(1, 2, 3)
    each = [dict(c={str(n): [1, 1, -1, 0, 0]}) for n in (1, 2)] + [dict(c={"1": [1, 0, -1, 420, 0]})]
    judged(r, *each)
    got = takes(r, *each, f=240)
    givers = {v if isinstance(v, int) else v[0] for v in got.values()}
    assert got and not givers & got.keys()


@pytest.mark.parametrize("x", [1, 2])
def test_a_game_on_which_a_drill_came_back_different_gives_nothing(x):
    r = ref(1, 2, 3)
    each = [dict(x=1) if n == x else {} for n in (1, 2)] + [dead(1)]
    assert takes(r, *each) == {3: 3 - x}


@pytest.mark.parametrize("slot", [1, 2])
def test_nobody_waits_for_one_whose_packets_have_stopped(slot):
    r = ref()
    r.absent = {slot}
    assert takes(r, {}, dead(1)) == {}
    r.absent = set()
    assert takes(r, {}, dead(1), f=240) == {2: 1}


def test_nor_takes_from_another_floor():
    """There is nothing to stand on where the others stand. That floor is loaded again."""
    r = ref()
    r.built(1, {"s": 1, "e": 5, "fl": [1, 1, 1]}), r.built(2, {"s": 1, "e": 6, "fl": [1, 1, 1]})
    assert takes(r, {}, dead(1)) == {}
    r = ref()
    r.built(1, {"s": 1, "e": 5}), r.built(2, {"s": 1, "e": 5})
    assert takes(r, {}, dead(1)) == {2: 1}


@pytest.mark.parametrize("can", ["can_take", "judging"])
def test_none_of_it_where_not_every_game_can(can):
    r = ref()
    setattr(r, can, False)
    assert takes(r, {}, dead(1)) == {} and r.between(2, {"k": "want", "s": 1, "n": 1, "f": 130, "to": 1}) is False


# ------------------------------------------------------------------ until it is there


def test_what_it_reports_of_before_is_not_counted():
    """The check of 240 comes while slot 2 is on its way to frame 250. It still has it wrong
    then, of course, and that is no second mistake."""
    r = ref(1, 2, 3)
    assert takes(r, {}, dead(1), {}) == {2: 1}
    assert want(r, 2, 1, f=250)
    assert judged(r, {}, dead(1), {}, f=240) == {}
    assert r.total.found["life"] == 1 and r.repairs.takes[2].at == 250
    assert have(r, 1, 2, f=250)
    assert judged(r, {}, {}, {}, f=360) == {} and not r.repairs.takes


@pytest.mark.parametrize("what, order", [(BOMBS, "sup"), (dict(m={"1": 5}), "gold"), (dict(b={"1": [4, 4, 9]}), "sup"),
                                         (FAR, "put"), (ITEMS, "apart")])
def test_nor_is_the_rest_an_even_split_without_it(what, order):
    """Game 3 takes player 2 this moment, so it is not heard. The room host's game has something else
    wrong. Until dev130 the right one was told to change: one against one. Now that waits for the next check."""
    r = ref(1, 2, 3)
    assert takes(r, {}, {}, dead(2)) == {3: 1}
    assert want(r, 3, 1, f=245)
    got = judged(r, what, {}, dead(2), f=240)
    assert got == {}, got
    assert "not alike on slot 1+2, and slot 3 is being put right" in told(r)
    for f in (360, 480):
        got = judged(r, what, {}, {}, f=f)
        assert 2 not in got or order == "apart" and got[2]["apart"][0]["of"] == [1], got
    assert order in got[1] if order != "apart" else got[2]["apart"]


def test_but_a_life_is_put_right_at_once_all_the_same():
    r = ref(1, 2, 3)
    assert takes(r, {}, {}, dead(2)) == {3: 1}
    assert want(r, 3, 1, f=245)
    assert takes(r, {}, dead(1), dead(2), f=240) == {2: 1}


def test_most_of_those_that_are_heard_do_not_wait_for_it():
    r = ref(1, 2, 3, 4)
    assert takes(r, {}, {}, {}, dead(2)) == {4: 1}
    assert want(r, 4, 1, f=245)
    assert list(judged(r, BOMBS, {}, {}, dead(2), f=240)) == [1]


def test_nor_does_anybody_for_one_who_has_just_come_in():
    """It would have no say at the next check either."""
    r = ref(1, 2, 3, late=(3,))
    assert takes(r, {}, {}, dead(2)) == {3: 1}
    assert want(r, 3, 1, f=245)
    assert list(judged(r, BOMBS, {}, dead(2), f=240)) == [2]


def test_with_two_players_there_is_nothing_to_compare_then():
    r = ref()
    takes(r, {}, dead(1)), want(r, 2, 1, f=250)
    assert r.report(1, chk(f=240)) is None and r.report(2, chk(f=240, **dead(1))) is None
    assert r.checks[1, 240].done and r.total.lost == 0


def test_an_order_that_never_arrived_is_said_again():
    r = ref()
    assert takes(r, {}, dead(1)) == {2: 1}
    assert takes(r, {}, dead(1), f=240) == {2: 1}
    assert r.repairs.told == {2: 2} and r.repairs.tries[2] == {}, "that was no try"


def test_and_not_for_ever():
    r = ref()
    got = [takes(r, {}, dead(1), f=120 * n) for n in range(1, TELLS + 4)]
    assert got == [{2: 1}] * TELLS + [{}] * 3
    assert told(r).count("do not stay right: left as they are until the next floor") == 1


def test_three_times_for_the_same_reason_until_it_is_right_again():
    r = ref()
    for n in range(1, TRIES + 1):
        assert takes(r, {}, dead(1), f=120 * n) == {2: 1}
        taken(r, 2, 1, n, 120 * n + 10)
    f = 120 * (TRIES + 1)
    assert takes(r, {}, dead(1), f=f) == {}
    # another reason has its own three
    judged(r, {}, both(CURSED, dead(2)), f=f + 120)
    assert takes(r, {}, both(CURSED, dead(2)), f=f + 240) == {2: 1}
    taken(r, 2, 1, 9, f + 250)
    assert takes(r, {}, {}, f=f + 360) == {} and takes(r, {}, dead(1), f=f + 480) == {2: 1}


def test_the_next_floor_starts_over():
    r = ref()
    for n in range(1, TELLS + 2):
        takes(r, {}, dead(1), f=120 * n)
    for slot in (1, 2):
        r.place(slot, 3, 500)
    assert takes(r, {}, dead(1), s=3) == {2: 1}


def test_whoever_takes_loses_the_next_even_split():
    r = ref()
    assert takes(r, dead(1), {}) == {1: 2}
    taken(r, 1, 2)
    assert judged(r, BOMBS, {}, f=240) == {1: {"sup": {"f": 240, "p": {"1": [4, 4, 0]}}}}


@pytest.mark.parametrize("auto, again", [((1, 1), True), ((1, 0), False), ((0, 1), False), ((0, 0), False)])
def test_the_floor_starts_again_where_everybody_wants_that(auto, again):
    """AUTO RESYNC FLOOR in the settings of every player."""
    r = ref()
    for slot in (1, 2):
        r.built(slot, {"s": 1, "e": 5, "fl": [1, 1, 1]})
    for n in range(1, TELLS + 3):
        judged(r, dict(auto=auto[0]), both(dead(1), dict(auto=auto[1])), f=120 * n)
    assert r.take_reload() == ((1, (1, 1, 1)) if again else None)
    assert ("the floor is started again" in told(r)) is again
    judged(r, dict(auto=auto[0]), both(dead(1), dict(auto=auto[1])), f=120 * (TELLS + 3))
    assert r.take_reload() is None, "asked for once"


def test_not_for_somebody_who_has_just_come_in():
    r = ref()
    r.join(2, 1), r.place(2, 1, 100000)
    for slot in (1, 2):
        r.built(slot, {"s": 1, "e": 5, "fl": [1, 1, 1]})
    for n in range(1, TELLS + 3):
        judged(r, dict(auto=1), both(dead(1), dict(auto=1)), f=120 * n)
    assert r.take_reload() is None and "left as they are until the next floor" in told(r)


def test_and_it_is_not_said_where_nobody_can_send_that_floor():
    """The packets of the one who has it right have stopped by then."""
    r = ref()
    for slot in (1, 2):
        r.built(slot, {"s": 1, "e": 5, "fl": [1, 1, 1]})
    for n in range(1, TELLS + 3):
        r.absent = {1} if n > TELLS else set()
        judged(r, dict(auto=1), both(dead(1), dict(auto=1)), f=120 * n)
    said = told(r)
    assert r.take_reload() is None
    assert "left as they are until the next floor" in said and "is started again" not in said


@pytest.mark.parametrize("players, then", [(2, None), (3, (3, (1, 1, 1)))])
def test_somebody_else_who_has_it_right_is_asked_for_that_floor(players, then):
    """The one who was asked for it leaves. All built the same floor, and what is wrong on one of
    them came later: nobody asks that one."""
    slots = range(1, players + 1)
    r = ref(*slots)
    for slot in slots:
        r.built(slot, {"s": 1, "e": 5, "fl": [1, 1, 1]})
    right = [dict(auto=1)] * (players - 2)
    for n in range(1, TELLS + 3):
        judged(r, dict(auto=1), both(dead(1), dict(auto=1)), *right, f=120 * n)
    assert r.take_reload() == (1, (1, 1, 1))
    r.left(1)
    assert r.take_reload() == then
    r.left(2)
    assert r.take_reload() is None and r.asked == (then[0] if then else None)


def test_and_not_the_one_that_came_of_it():
    r = ref()
    r.reloaded.add(1)
    for slot in (1, 2):
        r.built(slot, {"s": 1, "e": 5, "fl": [1, 1, 1]})
    for n in range(1, TELLS + 3):
        judged(r, dict(auto=1), both(dead(1), dict(auto=1)), f=120 * n)
    assert r.take_reload() is None


# ------------------------------------------------------------------ everybody dead on one game


def out(r, slot, f=300, s=1):
    r.out(slot, s, f)


def at(r, slot, f, s=1):
    """This game has got that far. What came of the wait for `out`."""
    r.at.pop(slot, None)
    return [(to, d["k"], d["from"]) for to, d in r.place(slot, s, f)]


def test_the_run_is_about_to_end_there_so_it_does_not_wait_for_a_check():
    r = ref()
    at(r, 1, 315), at(r, 2, 315)
    out(r, 2)
    assert at(r, 1, 320) == [] and at(r, 1, 332) == []
    assert at(r, 1, 333) == [(2, "take", 1)]
    assert "everybody is dead on slot 2 only: told slot 2 to take slot 1's spelunkers" in told(r)
    assert at(r, 1, 340) == [], "once"


def test_the_room_hosts_game_too():
    r = ref()
    at(r, 2, 315)
    out(r, 1)
    assert at(r, 2, 333) == [(1, "take", 2)]


def test_everybody_says_so_then_it_is_a_wipe():
    r = ref(1, 2, 3)
    for slot in (1, 2, 3):
        at(r, slot, 315), out(r, slot, 300 + slot)
    assert [at(r, slot, 400) for slot in (1, 2, 3)] == [[]] * 3


def test_two_of_three_say_so_then_the_third_dies_too():
    r = ref(1, 2, 3)
    for slot in (1, 2, 3):
        at(r, slot, 315)
    out(r, 1), out(r, 3, 302)
    assert at(r, 2, 334) == [] and at(r, 2, 335) == [(2, "take", 1)]


def test_an_even_split_lives():
    r = ref(1, 2, 3, 4)
    for slot in (1, 2, 3, 4):
        at(r, slot, 315)
    out(r, 1), out(r, 2)
    assert at(r, 3, 333) == [] and at(r, 4, 333) == [(1, "take", 3), (2, "take", 3)]


@pytest.mark.parametrize("known, late, giver", [({}, (), 1), ({1: CURSED2}, (), 2), ({1: ITEMS}, (), 1),
                                                 ({}, (1,), 2), ({1: CURSED2, 2: CURSED}, (), 3)])
def test_then_it_takes_from_one_with_nothing_wrong_as_far_as_is_known(known, late, giver):
    """By the last check: rather that than the room host's, and rather one that was there before."""
    r = ref(1, 2, 3, 4, late=late)
    for slot in (1, 2, 3, 4):
        at(r, slot, 126)
    assert not takes(r, *(known.get(slot, {}) for slot in (1, 2, 3, 4)))
    out(r, 4, 130)
    for slot in (1, 2, 3):
        orders = at(r, slot, 170)
    assert orders == [(4, "take", giver)]


@pytest.mark.parametrize("first", ["check", "wipe"])
@pytest.mark.parametrize("giver", [1, 2])
def test_a_death_that_came_along_is_not_said_by_two(first, giver):
    """Game 3 takes all from another game, and one was dead there already, which nobody had seen yet.
    That is one game's word against another's, and the third, on which that one lives, is right."""
    other = 3 - giver
    r = ref(1, 2, 3, host=giver)
    for slot in (1, 2, 3):
        at(r, slot, 126)
    if first == "check":
        assert takes(r, {}, {}, dead(1)) == {3: giver}
    else:
        assert not takes(r, {}, {}, {})
        out(r, 3, 130)
        assert [at(r, slot, 170) for slot in (1, 2)] == [[], [(3, "take", giver)]]
    taken(r, 3, giver, f=200)
    for slot in (1, 2, 3):
        at(r, slot, 486)
    gone = {giver: dead(2), 3: dead(2)}
    assert takes(r, *(gone.get(n, {}) for n in (1, 2, 3)), f=240) == {giver: other, 3: other}
    # that was the one check about it: who is dead on two games later on is dead
    taken(r, giver, other, n=2, f=250), taken(r, 3, other, n=2, f=250)
    assert not takes(r, {}, {}, {}, f=360)
    assert takes(r, *(gone.get(n, {}) for n in (1, 2, 3)), f=480) == {other: giver}


def test_for_anything_else_two_are_two():
    """Had it come up after game 3 took them, the two would not have it alike."""
    r = ref(1, 2, 3)
    for slot in (1, 2, 3):
        at(r, slot, 126)
    assert takes(r, {}, {}, dead(1)) == {3: 1}
    taken(r, 3, 1, f=200)
    for slot in (1, 2, 3):
        at(r, slot, 486)
    assert not takes(r, CURSED2, {}, CURSED2, f=240)
    assert takes(r, CURSED2, {}, CURSED2, f=360) == {2: 1}


def test_nor_at_a_door_before_the_next_check():
    r = ref(1, 2, 3)
    for slot in (1, 2, 3):
        at(r, slot, 126)
    assert takes(r, {}, {}, dead(1)) == {3: 1}
    taken(r, 3, 1, f=200)
    gone = made.view(kit={2: (0, 4, 4, 190)})
    for slot, v in ((1, gone), (2, made.view()), (3, gone)):
        r.place(slot, 2, 5), r.view(slot, 2, v)
    assert r.decide(2)["kit"] == {"2": [4, 4, 4, 0]}


@pytest.mark.parametrize("late, wrong", [((), 1), ((2, 3), 2), ((2,), 2), ((1, 2, 3), 1)])
def test_two_who_have_just_come_in_do_not_end_the_run_of_the_third(late, wrong):
    """...nor one of them: of the two who were there one lives, and that is enough."""
    r = ref(1, 2, 3, late=late)
    for slot in (1, 2, 3):
        at(r, slot, 315)
    out(r, 2), out(r, 3)
    assert at(r, 1, 340)[0][0] == wrong


def test_a_life_there_in_a_check_since_then_takes_it_back():
    r = ref()
    at(r, 1, 110), at(r, 2, 115)
    out(r, 2, 100)
    judged(r, {}, {})
    assert at(r, 1, 400) == []


def test_not_a_second_time_while_it_is_being_put_right():
    r = ref()
    assert takes(r, {}, both(dead(1), dead(2))) == {2: 1}
    at(r, 1, 126), at(r, 2, 126)
    out(r, 2, 100)
    assert at(r, 1, 200) == [], "it was told at the check"
    want(r, 2, 1, f=250)
    at(r, 2, 249), out(r, 2, 100)
    assert at(r, 1, 251) == [], "and has asked"
    # what it took did not help
    have(r, 1, 2, f=250), at(r, 2, 280), out(r, 2, 260)
    assert at(r, 1, 300) == [(2, "take", 1)]


def test_told_at_the_check_and_never_heard_of_it():
    r = ref()
    assert takes(r, {}, both(dead(1), dead(2))) == {2: 1}
    at(r, 1, 165), at(r, 2, 165)
    out(r, 2, 100)
    assert at(r, 1, 166) == [(2, "take", 1)]


@pytest.mark.parametrize("hears, times", [(True, TRIES), (False, TELLS)])
def test_everybody_dead_there_again_and_again(hears, times):
    """Something on that game kills them as soon as they live. The room does not go on with it for ever,
    and nor does it with a game that does nothing about what it is told."""
    r, orders = ref(), []
    for n in range(1, 12):
        f = 200 * n
        at(r, 1, f + 5), at(r, 2, f + 5), out(r, 2, f)
        got = at(r, 1, f + 60)
        orders += got
        if got and hears:
            taken(r, 2, 1, n=n, f=f + 70)
    assert orders == [(2, "take", 1)] * times


@pytest.mark.parametrize("absent, order", [({1}, []), ({2}, [(2, "take", 1)])])
def test_whose_packets_stopped_says_nothing_either_way(absent, order):
    """The dead one's game goes on by itself, so it still hears what it is told."""
    r = ref()
    at(r, 1, 315), at(r, 2, 315)
    out(r, 2)
    r.absent = absent
    assert at(r, 1, 333) == order


@pytest.mark.parametrize("slot, s", [(3, 1), (2, 3), (2, 9)])
def test_not_from_a_stranger_or_about_another_floor(slot, s):
    r = ref()
    r.at[2] = r.at[1] = (1, 400)
    r.out(slot, s, 300)
    assert not r.repairs.outs or r.repairs.s != 1


def test_somebody_who_has_not_sent_anything_yet_harms_nobody():
    r = made.referee.Referee((1, 2), 1)
    r.judging = r.can_take = True
    r.out(2, 1, 5)
    assert r.place(1, 1, 60) == [(2, {"k": "take", "s": 1, "f": 5, "to": [2], "from": 1})]


# ------------------------------------------------------------------ monsters, items, blocks


def test_whose_game_goes_for_the_room_is_told_who_differs():
    r = ref()
    # the third kind is looked at 60 frames after a check
    assert judged(r, {}, ITEMS) == {1: {"apart": [{"f": 60, "g": 3, "of": [2], "as": []}]}}
    assert "told slot 1 to see to the items on slot 2" in told(r)


def test_and_who_does_not():
    r = ref(1, 2, 3, 4)
    assert judged(r, {}, ITEMS, {}, {}) == {1: {"apart": [{"f": 60, "g": 3, "of": [2], "as": [3, 4]}]}}
    r = ref(1, 2, 3, 4)
    assert judged(r, ITEMS, {}, {}, {}) == {2: {"apart": [{"f": 60, "g": 3, "of": [1], "as": [3, 4]}]}}
    r = ref(1, 2, 3, 4, host=3)
    assert judged(r, ITEMS, {}, {}, {})[3]["apart"][0]["as"] == [2, 4]


@pytest.mark.parametrize("late, odd, whose, silent", [
    ((2, 3), [2, 3], 1, [2, 3]), ((1,), [1], 2, [1]), ((3,), [3], 1, [3]), ((1,), [3], 2, [1]), ((1, 2, 3), [3], 1, None)])
def test_who_has_just_come_in_has_no_say_about_things_either(late, odd, whose, silent):
    """...so the one that goes for the room was there before, and puts nothing right on itself because
    those two have it otherwise."""
    r = ref(1, 2, 3, late=late)
    got = judged(r, *(ITEMS if n in odd else {} for n in (1, 2, 3)))
    apart, = got[whose]["apart"]
    assert apart["of"] == odd and apart.get("x") == silent and len(got) == 1


def test_three_that_all_have_something_else():
    """The room host's then. Which single thing two of them have alike comes out in the answers."""
    r = ref(1, 2, 3)
    assert judged(r, {}, ITEMS, dict(g=[3, 111, 0, 0, 7, 5, 0, 0, 60, 333])) == {
        1: {"apart": [{"f": 60, "g": 3, "of": [2, 3], "as": []}]}}


def test_each_kind_for_itself():
    r = ref(1, 2, 3)
    got = judged(r, SNAKES, ITEMS, {})
    assert got == {2: {"apart": [{"f": 20, "g": 1, "of": [1], "as": [3]}]},
                   1: {"apart": [{"f": 60, "g": 3, "of": [2], "as": [3]}]}}


def test_no_order_from_a_game_whose_word_does_not_count():
    r = ref(1, 2, 3)
    got = judged(r, dict(x=1), {}, ITEMS)
    assert got == {2: {"apart": [{"f": 60, "g": 3, "of": [3], "as": [1], "x": [1]}]}}
    r = ref(1, 2, 3)
    got = judged(r, {}, {}, dict(ITEMS, x=1))
    assert got == {1: {"apart": [{"f": 60, "g": 3, "of": [3], "as": [2], "x": [3]}]}}


def test_nor_for_or_from_one_that_is_not_there():
    r = ref(1, 2, 3)
    r.absent = {1}
    assert judged(r, {}, {}, ITEMS) == {2: {"apart": [{"f": 60, "g": 3, "of": [3], "as": []}]}}
    r.absent = {3}
    assert judged(r, {}, {}, ITEMS, f=240) == {}


def test_a_game_that_does_not_look_at_a_kind_says_nothing_about_it():
    r = ref(1, 2, 3)
    blind = dict(g=[3, 111, 0, 0, -1, -1, 0, 0, 60, 333])
    assert judged(r, blind, {}, ITEMS) == {2: {"apart": [{"f": 60, "g": 3, "of": [3], "as": []}]}}


# ------------------------------------------------------------------ what passes between two games


def test_only_who_was_told_to_take_asks_and_only_that_one():
    r = ref(1, 2, 3)
    assert not want(r, 3, 1), "nobody was told anything yet"
    assert takes(r, {}, {}, dead(1)) == {3: 1}
    assert not want(r, 2, 1) and not want(r, 3, 2) and not want(r, 1, 3) and not want(r, 3, 3) and not want(r, 3, 4)
    assert not want(r, 3, 1, s=3), "another floor"
    assert want(r, 3, 1) and want(r, 3, 1), "again, since the answer may be on its way"


def test_only_what_was_asked_for_is_given():
    r = ref(1, 2, 3)
    takes(r, {}, {}, dead(1))
    assert not have(r, 1, 3), "it has not asked"
    want(r, 3, 1, n=4)
    assert not have(r, 2, 3, n=4) and not have(r, 1, 2, n=4) and not have(r, 1, 3, n=3)
    assert have(r, 1, 3, n=4, p=False), "which frame it will be"
    assert not r.repairs.takes[3].given
    assert have(r, 1, 3, n=4) and have(r, 1, 3, n=4), "again, if it asks again"
    assert r.repairs.tries[3] == {"life": 1}, "that is one try"
    assert told(r).count("slot 3 takes the spelunkers of slot 1") == 1


def test_the_frame_may_be_the_givers():
    """It was past the one it was asked for."""
    r = ref()
    takes(r, {}, dead(1)), want(r, 2, 1, f=130)
    assert have(r, 1, 2, f=161, p=False) and r.repairs.takes[2].at == 161
    want(r, 2, 1, f=161)
    assert r.repairs.takes[2].at == 161
    # it was past that one, too, and asks for another
    want(r, 2, 1, n=2, f=140)
    assert r.repairs.takes[2].at == 140 and not have(r, 1, 2, n=1)


def test_a_giver_that_has_left_the_floor_ends_it():
    r = ref()
    takes(r, {}, dead(1)), want(r, 2, 1)
    assert have(r, 1, 2, f=None, p=False, gone=1) and not r.repairs.takes
    assert takes(r, {}, dead(1), f=240) == {2: 1}


def test_not_from_one_that_waits_itself():
    """Both would stand still. It is told that it gets nothing, and goes on."""
    r = ref(1, 2, 3)
    assert takes(r, {}, {}, dead(1)) == {3: 1}
    taken(r, 3, 1)
    assert takes(r, dead(2), {}, {}, f=240) == {1: 2}
    assert not want(r, 3, 1, n=2, f=250), "once more, a while after a life was changed"
    want(r, 1, 2, f=246), have(r, 2, 1, f=246)
    assert want(r, 3, 1, n=2, f=250), "slot 1 has got its own by then"
    assert have(r, 1, 3, n=2, f=250) and r.repairs.tries[3].get("life", 0) == 0


def test_nor_from_one_whose_packets_have_stopped():
    r = ref()
    takes(r, {}, dead(1))
    r.absent = {1}
    assert not want(r, 2, 1)


def ask(r, slot, to, g=3, s=1):
    return r.between(slot, {"k": "ask", "s": s, "f": 60, "g": g, "to": to, "b": [0] * 32})


def answer(r, slot, to, g=3):
    return r.between(slot, {"k": "ans", "s": 1, "f": 60, "g": g, "to": to, "d": 1, "n": 0, "o": 0, "p": []})


def mend(r, slot, to, g=3, n=1, **more):
    return r.between(slot, {"k": "mend", "s": 1, "f": 60, "g": g, "to": to, "n": n, "o": [[2, 420, 0, 0, 0]], **more})


def lend(r, slot, to, g=3, n=1):
    return r.between(slot, {"k": "lend", "s": 1, "f": 60, "g": g, "to": to, "n": n, "o": [[420, 0, 0, 0, 0]]})


def test_only_the_one_that_was_named_asks_and_tells():
    r = ref(1, 2, 3)
    assert not ask(r, 1, 3) and not mend(r, 1, 3)
    judged(r, {}, {}, ITEMS)
    assert ask(r, 1, 3) and answer(r, 3, 1) and mend(r, 1, 3) and lend(r, 1, 3)
    assert not ask(r, 2, 3) and not ask(r, 1, 2) and not ask(r, 1, 3, g=1) and not ask(r, 1, 3, s=3)
    assert not answer(r, 2, 1) and not answer(r, 3, 2) and not answer(r, 3, 1, g=1)
    assert not mend(r, 2, 3) and not mend(r, 3, 1) and not mend(r, 1, 2) and not lend(r, 3, 1)
    assert "slot 1 has 1 of the items put right on slot 3" in told(r)
    assert r.total.ordered["mend"] == 1
    # and no longer once it is alike
    judged(r, {}, {}, {}, f=240)
    assert not ask(r, 1, 3) and not mend(r, 1, 3)


def test_an_answer_to_lend_is_no_order():
    r = ref(1, 2, 3)
    judged(r, {}, {}, ITEMS)
    assert not mend(r, 3, 1, n=5, l=1), "nobody asked it for anything"
    assert lend(r, 1, 3, n=5)
    assert mend(r, 3, 1, n=5, l=1) and not mend(r, 3, 1, n=6, l=1) and not mend(r, 2, 1, n=5, l=1)
    assert not mend(r, 3, 1, n=5, g=1, l=1) and not mend(r, 3, 1, n=5)
    assert r.total.ordered["mend"] == 1, "its own world is put right with it"


def test_whoever_is_told_about_things_loses_the_next_even_split():
    r = ref()
    r.dropout(1, 1, 1, 1)
    judged(r, ITEMS, {})
    assert mend(r, 2, 1)
    r.rules.trouble[1][0] = 99  # (so that it is not the dropout that decides)
    assert judged(r, BOMBS, {}, f=240)[1] == {"sup": {"f": 240, "p": {"1": [4, 4, 0]}}}


# ------------------------------------------------------------------ somebody leaves


def test_whoever_waited_for_the_one_who_left_is_told_anew():
    r = ref(1, 2, 3)
    assert takes(r, {}, {}, dead(1)) == {3: 1}
    want(r, 3, 1)
    r.left(1)
    assert not r.repairs.takes and not have(r, 1, 3)
    # (the first player is out of the run now, and so is that spelunker)
    assert takes(r, {}, dead(2), f=240) == {3: 2}


def test_nor_does_their_game_go_for_the_room_any_more():
    r = ref(1, 2, 3)
    judged(r, {}, {}, ITEMS)
    r.left(1)
    assert not answer(r, 3, 1) and not r.repairs.named
    assert judged(r, {}, ITEMS, f=240) == {2: {"apart": [{"f": 180, "g": 3, "of": [3], "as": []}]}}


def test_a_wipe_that_waited_for_the_one_who_left():
    r = ref(1, 2, 3)
    for slot in (1, 2, 3):
        at(r, slot, 315)
    out(r, 3)
    assert at(r, 2, 340) == []
    r.left(1)
    assert at(r, 2, 341) == [(3, "take", 2)]
