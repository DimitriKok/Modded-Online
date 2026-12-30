"""What the referee (server/referee.py) has the games do where the room goes by it (dev129): what a
game that is wrong is told, what everybody loads at a door, and when a floor is loaded again.
Which game is right is in tests/test_referee.py.

Run:  python -m pytest tests/test_referee_orders.py -q
"""

from __future__ import annotations

import itertools
import random

import pytest

import test_referee as made
from test_referee import chk, dead, elsewhere, told, view, who

RELOADS_IN_VAIN = made.referee.RELOADS_IN_VAIN


def ref(*slots, host=None):
    r = made.ref(*slots, host=host)
    r.judging = True
    return r


def judged(r, *each, f=120, s=1):
    """Everybody's check of one frame. What came of it: whom to tell what, by slot."""
    check = None
    for slot, more in zip(r.players, each):
        check = r.report(slot, chk(s=s, f=f, **more)) or check
    assert check is not None
    out = {}
    for slot, d in check.orders:
        assert (d["s"], d["f"]) == (s, f) and d["to"] == ([slot] if d["k"] == "sup" else slot)
        assert d["k"] not in out.setdefault(slot, {})
        out[slot][d["k"]] = d.get("p") or d.get("m") or d.get("w")
    return out


BOMBS = dict(b={"1": [9, 4, 4]})
HURT = dict(b={"1": [4, 4, 1]}, h=8)
RICH = dict(m={"2": 5000})
FAR = dict(w={"1": who(15.0)}, h=8)


# ------------------------------------------------------------------ checks


def test_bombs_and_ropes_at_once():
    assert judged(ref(), {}, BOMBS) == {2: {"sup": {"1": [4, 4, 0]}}}


@pytest.mark.parametrize("off, order", [
    (HURT, {"sup": {"1": [4, 4, 4]}}), (RICH, {"gold": {"2": 0}}), (FAR, {"put": {"1": who(10.0)}}),
])
def test_the_rest_where_it_was_so_at_the_check_before(off, order):
    r = ref()
    assert judged(r, {}, off) == {}
    assert judged(r, {}, off, f=240) == {2: order}
    assert judged(r, {}, {}, f=360) == {}
    assert judged(r, {}, off, f=480) == {}, "that was another time"


@pytest.mark.parametrize("first, then", [
    (dict(b={"1": [4, 4, 1]}, h=8), dict(b={"1": [4, 4, 9]}, h=8)), (dict(m={"2": 50}), dict(m={"2": -50})),
])
def test_not_where_it_was_off_the_other_way(first, then):
    """A timer that reaches one game just before a check and another just after it."""
    r = ref()
    assert judged(r, {}, first) == {} and judged(r, {}, then, f=240) == {}


def test_a_check_that_is_missing_between_two():
    r = ref()
    assert judged(r, {}, RICH) == {}
    r.report(1, chk(f=240))
    assert judged(r, {}, RICH, f=360) == {2: {"gold": {"2": 0}}}, "the last one that was judged"


def test_nor_of_another_floor():
    r = ref()
    assert judged(r, {}, RICH) == {}
    r.place(1, 3, 300), r.place(2, 3, 300)
    assert judged(r, {}, RICH, s=3) == {}


def test_bombs_wait_where_that_spelunker_stands_somewhere_else():
    """The two may just have been a step apart when one of them threw it."""
    r, both = ref(), dict(FAR, **BOMBS)
    assert judged(r, {}, both) == {}
    assert judged(r, {}, both, f=240) == {2: {"sup": {"1": [4, 4, 0]}, "put": {"1": who(10.0)}}}


def test_health_goes_with_the_counts_and_names_its_own():
    """The games take the three together, each as a difference to what they had. Where only the
    health is wrong, the other two are that game's own, and so move nothing."""
    r = ref()
    judged(r, {}, dict(b={"1": [9, 4, 1]}, h=8))
    assert judged(r, {}, dict(b={"1": [9, 4, 1]}, h=8), f=240) == {2: {"sup": {"1": [4, 4, 4]}}}
    r = ref(1, 2, 3)
    judged(r, dict(b={"1": [7, 7, 4]}), dict(b={"1": [7, 7, 1]}, h=8), dict(b={"1": [7, 7, 4]}))
    assert judged(r, dict(b={"1": [7, 7, 4]}), dict(b={"1": [7, 7, 1]}, h=8), dict(b={"1": [7, 7, 4]}), f=240) == {
        2: {"sup": {"1": [7, 7, 4]}}}


def test_everybody_who_is_wrong_hears_what_is_right():
    r = ref(1, 2, 3, 4)
    got = judged(r, dict(b={"1": [1, 4, 4]}), {}, {}, dict(b={"2": [4, 7, 4]}))
    assert got == {1: {"sup": {"1": [4, 4, 0]}}, 4: {"sup": {"2": [4, 4, 0]}}}


def test_whoever_is_told_loses_the_next_even_split():
    """It was wrong a moment ago, so its game is the one to doubt. The room host's too."""
    r = ref()
    r.players = [1, 2]
    r.rules.host = 2
    assert judged(r, BOMBS, {}) == {1: {"sup": {"1": [4, 4, 0]}}}
    r.rules.host = 1
    assert judged(r, dict(b={"2": [4, 1, 4]}), {}, f=240) == {1: {"sup": {"2": [4, 4, 0]}}}


def test_what_only_later_builds_put_right_is_not_ordered():
    """One dead on one game only, a curse and things: phase 3."""
    r = ref()
    for f in (120, 240, 360):
        assert judged(r, {}, dict(dead(1), g=[2, 1, 0, 0, 5, 222, 0, 0, 60, 333]), f=f) == {}
        assert judged(r, {}, dict(c={"2": [1, 1, -1, 0, 0]}), f=f + 360) == {}
    assert r.total.found["life"] == 3 and r.total.found["kit"] == 3 and not r.total.ordered


def test_the_dead_are_given_nothing():
    r = ref(1, 2, 3)
    judged(r, dead(1), dead(1), BOMBS)
    assert judged(r, dead(1), dead(1), BOMBS, f=240) == {}


def test_nobody_is_told_anything_where_it_only_judges_along():
    r = ref()
    r.judging = False
    for f in (120, 240):
        assert judged(r, {}, dict(BOMBS, **RICH), f=f) == {}
    assert not r.total.ordered and not r.rules.trouble


def test_a_spelunker_is_not_put_where_the_floor_is_another():
    """That place may be inside a wall there. The floor is loaded again anyway."""
    r = ref()
    r.built(1, {"s": 1, "e": 5}), r.built(2, {"s": 1, "e": 6})
    judged(r, {}, dict(FAR, **BOMBS))
    assert judged(r, {}, dict(FAR, **BOMBS), f=240) == {2: {"sup": {"1": [4, 4, 0]}}}


@pytest.mark.parametrize("host_left", [False, True])
def test_a_check_that_waited_for_one_who_left(host_left):
    r = ref(1, 2, 3, host=3 if host_left else 1)
    r.report(1, chk()), r.report(2, chk(**BOMBS))
    check, = r.left(3)
    assert check.orders == [(2, {"k": "sup", "s": 1, "f": 120, "to": [2], "p": {"1": [4, 4, 0]}})]
    assert r.left(3) == [], "once"


def test_the_line_says_whom_it_told():
    r = ref()
    judged(r, {}, dict(BOMBS, **RICH))
    judged(r, {}, dict(BOMBS, **RICH), f=240)
    first, second = r.take_lines()
    assert first.endswith("(even: the room host's); p2 gold 0 on slot 1, 5000 on slot 2: 0 (even: the room host's)"
                          " | told slot 2 the counts")
    assert second.endswith(" | told slot 2 the counts, slot 2 the gold")
    r.end()
    assert "| orders given: 2 for counts, 1 for gold" in told(r)


def test_what_everybody_ends_up_with_is_the_same():
    """Any mix of games and faults: each is told exactly what it does not have, and once they all
    did as told they have the same. A correction can turn an even split round (whoever was put
    right is doubted for a while), so it may take a check more."""
    rng = random.Random(129)
    for _ in range(400):
        slots = sorted(rng.sample((1, 2, 3, 4), rng.randint(2, 4)))
        r = ref(*slots)
        has = {n: {"b": [rng.choice((3, 4)), rng.choice((3, 4)), rng.choice((2, 4))], "m": rng.choice((0, 100))}
               for n in slots}
        for f in range(120, 840, 120):
            got = judged(r, *(dict(b={"1": has[n]["b"]}, m={"1": has[n]["m"]}) for n in slots), f=f)
            for slot, orders in got.items():
                b, right = has[slot]["b"], orders.get("sup", {}).get("1")
                if right is not None:
                    assert right[:2] != b[:2] or right[2] not in (0, b[2]), "it has that already"
                    b[0:2] = right[0:2]
                    b[2] = right[2] or b[2]
                has[slot]["m"] = orders.get("gold", {}).get("1", has[slot]["m"])
        first = has[slots[0]]
        assert not got and all(v == first for v in has.values()), (slots, has, got)


# ------------------------------------------------------------------ doors


def at_a_door(r, *each, s=2):
    for slot in r.players:
        r.place(slot, s, 50)
    for slot, v in zip(r.players, each):
        if v is not None:
            r.view(slot, s, v)
    return r.decide(s)


def test_all_load_the_floor_that_all_would_have():
    assert at_a_door(ref(), view(), view()) == {"w": 1, "l": 2, "t": 1, "a": 5, "b": 6}


KIT = {1: (4, 4, 4, 0), 2: (4, 4, 4, 0)}
GEAR = (0, 0, 0, 0, -1, False, False, 0) + (0,) * 30


@pytest.mark.parametrize("other, more", [
    (dict(to=(2, 1, 5)), {}), (dict(seed=(8, 9)), {}),
    (dict(kit={**KIT, 2: (4, 9, 4, 0)}), {"kit": {"2": [4, 4, 4, 0]}}),
    (dict(gear={1: GEAR, 2: (75,) + GEAR[1:]}), {"gear": {"2": list(GEAR)}}),
])
@pytest.mark.parametrize("host", [1, 2])
def test_where_two_would_not_it_is_the_room_hosts(other, more, host):
    mine, theirs = view(kit=KIT, gear={1: GEAR, 2: GEAR}), view(**{**dict(kit=KIT, gear={1: GEAR, 2: GEAR}), **other})
    views = [mine, theirs] if host == 1 else [theirs, mine]
    r = ref(host=host)
    assert at_a_door(r, *views) == {"w": 1, "l": 2, "t": 1, "a": 5, "b": 6, **more}
    assert r.total.ordered == {"door": 1}
    assert r.rules.troubled(3 - host, r.rules.now()) and not r.rules.troubled(host, r.rules.now())


def test_the_runs_time_comes_along():
    """What hosted mods roll and time goes by it. So it is the same everywhere from here on, also where one game's party was through the last door before the others'. (dev139)"""
    plan = {"w": 1, "l": 2, "t": 1, "a": 5, "b": 6}
    assert at_a_door(ref(), view(time=900), view(time=900)) == {**plan, "tt": 900}
    for times in set(itertools.permutations((880, 900, 900))):
        r = ref(1, 2, 3)
        assert at_a_door(r, *(view(time=t) for t in times)) == {**plan, "tt": 900}
        assert r.total.ordered == {"door": 1} and r.rules.troubled(times.index(880) + 1, r.rules.now())
    for host, right in ((1, 880), (2, 900)):
        assert at_a_door(ref(host=host), view(time=880), view(time=900)) == {**plan, "tt": right}
    for views in ((view(), view(time=900)), (view(time=900), view()), (None, view(time=900))):
        assert at_a_door(ref(), *views) == {**plan, "tt": 900}, "one of them has not said it"
    assert at_a_door(ref(), view(time=0), view(time=0)) == {**plan, "tt": 0}
    assert at_a_door(ref(), view(seed=None, time=900), view(seed=None, time=900)) == {"skip": 1}


def test_most_of_three_whoever_the_host_is():
    odd = view(seed=(8, 9), kit={1: (1, 4, 4, 0)})
    fine = view(kit={1: (4, 4, 4, 0)})
    for views in itertools.permutations((odd, fine, fine)):
        plan = at_a_door(ref(1, 2, 3), *views)
        assert (plan["a"], plan["b"], plan["kit"]) == (5, 6, {"1": [4, 4, 4, 0]})


def test_whoever_is_alive_on_one_of_two_goes_on_alive():
    for views in ((view(kit={1: (0, 0, 0, 9)}), view(kit={1: (3, 2, 1, 0)})),
                  (view(kit={1: (3, 2, 1, 0)}), view(kit={1: (0, 0, 0, 9)}))):
        assert at_a_door(ref(), *views)["kit"] == {"1": [3, 2, 1, 0]}


@pytest.mark.parametrize("views", [
    (None, None), (elsewhere(16), elsewhere(16)), (elsewhere(16), view()), (view(seed=None), view(seed=None)),
])
def test_they_are_let_go_as_they_are(views):
    """No floor to load, or none that anybody has named. The games know the way themselves."""
    r = ref()
    assert at_a_door(r, *views) == {"skip": 1}
    assert at_a_door(r, view(), view(), s=4) == {"w": 1, "l": 2, "t": 1, "a": 5, "b": 6}, "and the next one is one again"


def test_one_that_said_nothing_follows_the_rest():
    assert at_a_door(ref(), None, view(seed=(8, 9)))["a"] == 8
    r = ref(1, 2, 3)
    assert at_a_door(r, view(), None, view(kit={1: (4, 4, 4, 0)})) == {"w": 1, "l": 2, "t": 1, "a": 5, "b": 6}


def test_a_door_is_decided_by_those_who_are_still_there():
    r = ref(1, 2, 3)
    for slot in (1, 2, 3):
        r.place(slot, 2, 50)
    r.view(1, 2, view(seed=(8, 9))), r.view(2, 2, view()), r.view(3, 2, view(seed=(8, 9)))
    r.left(1), r.left(3)
    assert r.decide(2) == {"w": 1, "l": 2, "t": 1, "a": 5, "b": 6}


# ------------------------------------------------------------------ floors


def floors(r, *each, s=1, fl=(1, 1, 1)):
    for slot in r.players:
        r.place(slot, s, 10)
    for slot, e in zip(r.players, each):
        r.built(slot, {"s": s, "e": e, **({} if fl is None else {"fl": list(fl)})})
    return r.take_reload()


def test_a_floor_that_came_out_alike_stays():
    assert floors(ref(), 5, 5) is None


@pytest.mark.parametrize("slots, host, each, whose", [
    ((1, 2), 1, (5, 6), 1), ((1, 2), 2, (5, 6), 2), ((1, 2, 3), 1, (5, 6, 6), 2), ((1, 2, 3), 3, (5, 6, 6), 3),
    ((1, 2, 3, 4), 1, (5, 6, 5, 6), 1), ((2, 4), 2, (5, 6), 2), ((1, 2, 3, 4), 4, (5, 6, 6, 6), 4),
])
def test_one_that_did_not_is_loaded_again_as_a_right_one_has_it(slots, host, each, whose):
    """The room host's, if it is one of them."""
    r = ref(*slots, host=host)
    assert floors(r, *each, fl=(3, 1, 7)) == (whose, (3, 1, 7))
    assert r.take_reload() is None, "said once"
    assert r.asked == whose


def test_the_name_is_that_games_own():
    r = ref()
    r.built(1, {"s": 1, "e": 5, "fl": [1, 1, 1]}), r.built(2, {"s": 1, "e": 6, "fl": [1, 2, 1]})
    assert r.take_reload() == (1, (1, 1, 1))


@pytest.mark.parametrize("fl", [None, (1, 1), (1, 1, 256), (1, 1, 1, 1), (1, "1", 1), (True, 1, 1), (-1, 1, 1)])
def test_a_floor_without_a_name_stays(fl):
    r = ref()
    assert floors(r, 5, 6, fl=fl) is None
    assert "screen 1 came out differently" in told(r)


def again(r, q, *each):
    """Who was asked sends everybody there, and there they are."""
    r.again({"q": q, "w": 1, "l": 1, "t": 1}, r.asked)
    return floors(r, *each, s=q + 1)


def test_after_two_that_were_different_again_there_is_no_more_of_it():
    """Whatever makes them differ does not go along with a floor (a mod keeps something for
    itself). Each time costs everybody a load."""
    assert RELOADS_IN_VAIN == 2
    r = ref()
    assert floors(r, 5, 6) is not None
    assert again(r, 9, 5, 6) is None, "one was loaded again, and that is as good as it gets"
    assert floors(r, 5, 6, s=12) is not None
    assert again(r, 20, 5, 6) is None
    lines = told(r)
    assert "screen 21 was loaded again and still came out differently: no floor is loaded again in this run any more" \
        in lines
    assert floors(r, 5, 6, s=23) is None


def test_one_that_helped_is_not_counted_against_it():
    r = ref()
    s = 1
    for _ in range(5):
        assert floors(r, 5, 6, s=s) is not None
        assert again(r, s + 8, 7, 7) is None
        s += 11
    assert not r.vain and r.total.floors_alike == 5


def test_a_floor_somebody_else_sends_again_is_not_one_of_these():
    """AUTO RESYNC FLOOR, or a stall: if that one is different, it is a floor like any other."""
    r = ref()
    r.again({"q": 9, "w": 1, "l": 1, "t": 1}, 1)
    assert floors(r, 5, 6, s=10) is not None


def test_a_floor_is_not_loaded_again_where_it_only_judges_along():
    r = ref()
    r.judging = False
    assert floors(r, 5, 6) is None and not r.total.ordered


def test_a_floor_that_waited_for_one_who_left():
    r = ref(1, 2, 3)
    assert floors(r, 5, 6) is None
    r.left(3)
    assert r.take_reload() == (1, (1, 1, 1))


def test_whose_floor_was_another_is_in_trouble_for_a_while():
    r = ref(1, 2, 3)
    floors(r, 6, 5, 5)
    assert r.rules.troubled(1, r.rules.time(1, 60)) and not r.rules.troubled(2, r.rules.time(1, 60))
    assert r.total.ordered == {"floor": 1}
