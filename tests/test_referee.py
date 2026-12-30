"""The referee (server/referee.py): which game is right where the games of a room differ, worked
out from what they report. Here the rules alone, with made-up reports. What the relay does with
them is in tests/test_referee_relay.py, and whole games in tests/test_referee_rooms.py.

Run:  python -m pytest tests/test_referee.py -q
"""

from __future__ import annotations

import itertools
import json
import pathlib
import random
import sys

import pytest

PACK = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PACK / "server"))
import referee  # noqa: E402
from referee import Check, Referee, Report, Rules, View, judge  # noqa: E402

SIM = 5


def who(x=10.0, y=100.0, state=1, on=0, layer=0, movable=1):
    """One spelunker's place, as `w` has it."""
    return [x, y, 0, 0, state, on, layer, movable]


def chk(s=1, f=120, h=7, b=None, m=None, w=None, c=None, g=None, **more):
    """A game's check of two spelunkers who live, unless told otherwise."""
    living = {"1": [4, 4, 4], "2": [4, 4, 4]}
    out = {"k": "chk", "s": s, "f": f, "h": h, "rt": 77, "p": [],
           "b": {**living, **(b or {})}, "m": {"1": 0, "2": 0, "3": 0, "4": 0, "5": 0, **(m or {})},
           "w": {"1": who(10.0), "2": who(12.0), **(w or {})},
           "c": {"1": [1, 0, -1, 0, 0], "2": [1, 0, -1, 0, 0], **(c or {})},
           "g": g or [3, 111, 0, 0, 5, 222, 0, 0, 60, 333], **more}
    for part in ("b", "w"):  # None: not there, as for a dead one
        out[part] = {k: v for k, v in out[part].items() if v is not None}
    return json.loads(json.dumps(out))  # as it comes off the wire


def dead(i):
    """What a check looks like on the game on which spelunker i is dead."""
    return dict(b={str(i): None}, w={str(i): None}, c={str(i): [0]}, h=9)


def ref(*slots, host=None):
    r = Referee(slots or (1, 2), host or min(slots or (1, 2)))
    for slot in r.players:
        r.place(slot, 1, 100000)
    return r


def joined(slots, late, host=None, s=1):
    """A run into which those of `late` come on screen `s`. The others were there from its start."""
    there = [slot for slot in slots if slot not in late]
    r = Referee(there, host or min(there))
    for slot in late:
        r.join(slot, s)
    return r


def one(check, kind, key=None):
    """The one finding of this kind."""
    found = [x for x in check.findings if x.kind == kind and key in (None, x.key)]
    assert len(found) == 1, [referee.describe(x) for x in check.findings]
    return found[0]


def told(r):
    return "\n".join(r.take_lines())


# ------------------------------------------------------------------ who has a say


def test_games_that_say_the_same_are_left_alone():
    r = ref()
    assert r.report(1, chk()) is None, "not everybody's in yet"
    check = r.report(2, chk())
    assert check.done and check.alike and not check.findings
    assert (r.total.checks, r.total.alike) == (1, 1)
    assert told(r) == "", "nothing to say about it"


@pytest.mark.parametrize("kind, mine, right, other", [
    ("supplies", dict(b={"1": [3, 4, 4]}), (3, 4), (4, 4)),
    ("health", dict(b={"1": [4, 4, 2]}, h=8), 2, 4),
    ("gold", dict(m={"1": 500}), 500, 0),
    ("kit", dict(c={"1": [1, 1, -1, 0, 0]}), (1, 1, -1, 0, 0), (1, 0, -1, 0, 0)),
    ("world", dict(g=[2, 111, 0, 0, 5, 222, 0, 0, 60, 333]), (2, 111), (3, 111)),
    ("place", dict(w={"1": who(11.0)}, h=8), tuple(who(11.0)), tuple(who(10.0))),
])
def test_two_games_that_differ_the_room_hosts_is_right(kind, mine, right, other):
    for host, value, wrong in ((1, right, [2]), (2, other, [1])):
        r = Referee((1, 2), host)
        r.report(1, chk(**mine))
        check = r.report(2, chk())
        finding = one(check, kind)
        assert (finding.right, finding.wrong, finding.how) == (value, wrong, "host")
        assert finding.even
        assert len(check.findings) == 1
        assert r.total.found[kind] == 1 and r.total.even == 1 and r.total.alike == 0


@pytest.mark.parametrize("kind, odd", [
    ("supplies", dict(b={"1": [3, 4, 4]})), ("health", dict(b={"1": [4, 4, 2]}, h=8)), ("gold", dict(m={"5": -500})),
    ("kit", dict(c={"1": [1, 1, -1, 0, 0]})), ("world", dict(g=[2, 111, 0, 0, 5, 222, 0, 0, 60, 333])),
    ("place", dict(w={"1": who(11.0)}, h=8)), ("life", dead(1)),
])
@pytest.mark.parametrize("slot", [1, 2, 3])
def test_with_three_the_most_are_right_whoever_the_host_is(kind, odd, slot):
    r = ref(1, 2, 3, host=slot)
    for n in (1, 2, 3):
        check = r.report(n, chk(**(odd if n == slot else {})))
    finding = one(check, kind)
    assert (finding.wrong, finding.how) == ([slot], "most")
    assert not finding.even


def test_with_four_two_against_two_is_even():
    r = ref(1, 2, 3, 4)
    for n in (1, 2, 3, 4):
        check = r.report(n, chk(m={"1": 500 if n in (2, 3) else 0}))
    finding = one(check, "gold", 1)
    assert (finding.right, finding.wrong, finding.how) == (0, [2, 3], "host")


def test_with_four_the_largest_group_is_right_where_there_are_three():
    r = ref(1, 2, 3, 4)
    for n, gold in ((1, 7), (2, 500), (3, 500), (4, 9)):
        check = r.report(n, chk(m={"1": gold}))
    finding = one(check, "gold", 1)
    assert (finding.right, finding.wrong, finding.how) == (500, [1, 4], "most")


def test_all_four_say_something_else():
    r = ref(1, 2, 3, 4, host=3)
    for n in (1, 2, 3, 4):
        check = r.report(n, chk(m={"1": n}))
    finding = one(check, "gold", 1)
    assert (finding.right, finding.wrong, finding.how) == (3, [1, 2, 4], "host")


# A game that takes long to look at a kind of thing looks at it every fourth time only
# (inputSync.lua, WORLD_SLOW_MS). -1: not this time.
FEW, MANY = (4, 55), (5, 66)


def items(n):
    return [3, 111, 0, 0, *(n or (-1, 0)), 0, 0, 60, 333]


def looks(r, f, has, slow=()):
    """Everybody's check of that frame. `slow`: who looks at items at 120, 600, 1080, ... only."""
    for n in r.players:
        check = r.report(n, chk(f=f, g=items(has[n] if n not in slow or f % 480 == 120 else None)))
    return check


@pytest.mark.parametrize("trouble", [None, 2])
@pytest.mark.parametrize("slow", [1, 2, 3])
def test_two_are_no_even_split_while_the_third_has_not_looked(slow, trouble):
    """1 has an item too many. 2 and 3 have it right: most of the games, whoever of them is slow."""
    r = judging((1, 2, 3))
    r.can_take = r.can_mend = True
    if trouble:
        r.dropout(trouble, 1, 500, 520)
    for f in range(120, 1200, 120):
        assert looks(r, f, {1: FEW, 2: FEW, 3: FEW}, (slow,)).alike
    for f in (1200, 1320, 1440):
        check = looks(r, f, {1: MANY, 2: FEW, 3: FEW}, (slow,))
        if slow == 1:
            assert check.alike, "the two that have looked have the same"
        else:
            assert not check.findings and not check.orders and not check.alike
            assert f"items not alike on slot 1+{5 - slow}, and slot {slow} has not looked at them" in told(r)
    finding = one(looks(r, 1560, {1: MANY, 2: FEW, 3: FEW}, (slow,)), "world", 3)
    assert (finding.right, finding.wrong, finding.how) == (FEW, [1], "most")


def test_most_of_those_that_looked_do_not_wait():
    r = ref(1, 2, 3, 4)
    looks(r, 120, dict.fromkeys((1, 2, 3, 4), FEW), (4,))
    finding = one(looks(r, 240, {1: MANY, 2: FEW, 3: FEW, 4: FEW}, (4,)), "world", 3)
    assert (finding.right, finding.wrong, finding.how) == (FEW, [1], "most")


@pytest.mark.parametrize("lost", [False, True])
def test_nor_does_anybody_wait_for_one_that_looks_no_more(lost):
    """It took too long there, and that game has stopped looking on this floor. A report that is lost
    is no such thing."""
    r = ref(1, 2, 3)
    looks(r, 120, dict.fromkeys((1, 2, 3), FEW))
    if lost:
        looks(r, 600, dict.fromkeys((1, 2, 3), FEW), (3,))
    else:
        assert not r.report(1, chk(f=600)) and not r.report(2, chk(f=600)), "3's is lost"
    how = []
    for f in range(720, 2040, 120):
        check = looks(r, f, {1: MANY, 2: FEW, 3: None})
        how.append((f, one(check, "world", 3).how if check.findings else None))
    first = 1560 if lost else 1080
    assert how == [(f, "host" if f >= first else None) for f in range(720, 2040, 120)]


def test_one_that_has_never_looked_there_is_not_waited_for():
    r = ref(1, 2, 3)
    looks(r, 120, dict.fromkeys((1, 2, 3), FEW))
    for n in (1, 2, 3):
        r.place(n, 3, 5000)
    for n in (1, 2, 3):
        check = r.report(n, chk(s=3, g=items({1: MANY, 2: FEW, 3: None}[n])))
    assert one(check, "world", 3).how == "host", "that was another floor"


def test_nor_one_that_has_no_say():
    r = ref(1, 2, 3)
    looks(r, 120, dict.fromkeys((1, 2, 3), FEW), (3,))
    r.rules.new[3] = r.rules.time(1, 100)
    assert one(looks(r, 240, {1: MANY, 2: FEW, 3: FEW}, (3,)), "world", 3).how == "host"


# ------------------------------------------------------------------ dropouts and repairs


def test_a_game_that_just_had_a_dropout_loses():
    r = ref()
    r.dropout(1, 1, 200, 260)
    r.report(1, chk(f=360, m={"1": 500}))
    finding = one(r.report(2, chk(f=360)), "gold", 1)
    assert (finding.right, finding.wrong, finding.how) == (0, [1], "trouble")


@pytest.mark.parametrize("frame, how", [
    (120, "host"), (240, "trouble"), (1440, "trouble"), (1560, "host"),
])
def test_for_twenty_seconds_after_it(frame, how):
    r = ref()
    r.dropout(1, 1, 200, 260)
    r.report(1, chk(f=frame, m={"1": 500}))
    finding = one(r.report(2, chk(f=frame)), "gold", 1)
    assert finding.how == how
    assert finding.right == (0 if how == "trouble" else 500)


def through(length, *frames):
    """Two games through a level of so many frames, the host's with a dropout in it, and through
    so many frames of each screen after that."""
    r = Referee((1, 2), 1)
    r.place(1, 1, 150), r.place(2, 1, 150)
    r.dropout(1, 1, 200, 260)
    for s, f in enumerate((length, *frames), 1):
        for frame in (5, f):
            r.place(1, s, frame), r.place(2, s, frame)
    return r


@pytest.mark.parametrize("length, how", [(300, "trouble"), (1040, "trouble"), (1041, "host"), (9000, "host")])
def test_and_on_the_next_floor_as_well_if_it_is_that_soon(length, how):
    """Twenty seconds are twenty seconds, however many screens lie in between."""
    r = through(length, 60, 500)
    r.report(1, chk(s=3, f=360, m={"1": 500}))
    assert one(r.report(2, chk(s=3, f=360)), "gold", 1).how == how


@pytest.mark.parametrize("length, how", [(300, "trouble"), (1400, "trouble"), (1401, "host"), (9000, "host")])
def test_and_at_the_door(length, how):
    r = through(length, 60)
    r.view(1, 2, view(seed=(1, 1))), r.view(2, 2, view(seed=(2, 2)))
    finding, = r.door(2)
    assert (finding.how, finding.right) == (how, (2, 2) if how == "trouble" else (1, 1))


@pytest.mark.parametrize("started", [False, True])
@pytest.mark.parametrize("length, how", [(300, "trouble"), (1400, "trouble"), (1401, "host"), (9000, "host")])
def test_and_for_the_floor_behind_it(length, how, started):
    """Its fingerprint can come before anything else of that floor."""
    r = through(length, 60, *([5] if started else []))
    r.built(1, {"s": 3, "e": 1})
    finding = r.built(2, {"s": 3, "e": 2})
    assert (finding.how, finding.right) == (how, 2 if how == "trouble" else 1)


def test_a_dropout_later_on_says_nothing_about_a_frame_before_it():
    r = ref()
    r.report(1, chk(f=120, m={"1": 500}))
    r.dropout(1, 1, 200, 260)
    assert one(r.report(2, chk(f=120)), "gold", 1).how == "host"


def test_how_long_ago_a_screen_was_is_not_known_for_ever():
    """A run can have hundreds. What nobody will ask about any more is not kept."""
    r = Referee((1, 2), 1)
    for s in range(1, 200):
        r.place(1, s, 500)
    assert len(r.rules.began) < 20
    assert [r.rules.time(s, 7) for s in (1, 150)] == [-1, -1]
    assert r.rules.time(190, 7) == 189 * 500 + 7
    r.dropout(1, 3, 10, 60)  # a word that comes far too late
    r.report(1, chk(s=199, f=600, m={"1": 5}))
    assert one(r.report(2, chk(s=199, f=600)), "gold", 1).how == "host"


def test_both_had_one_then_it_is_the_hosts_again():
    r = ref()
    r.dropout(1, 1, 200, 260)
    r.dropout(2, 1, 210, 230)
    r.report(1, chk(f=360, m={"1": 500}))
    finding = one(r.report(2, chk(f=360)), "gold", 1)
    assert (finding.right, finding.how) == (500, "host")


def test_whoever_came_in_later_loses_for_a_while():
    """They have the run from somebody else's game, and it may not say everything. Slot 1 is free when
    player 1 has gone, so a newcomer may well have the first one. Who breaks an even split is
    still who did it before."""
    r = joined((1, 2), (1,))
    for slot in (1, 2):
        r.place(slot, 1, 100000)
    r.report(1, chk())
    finding = one(r.report(2, chk(m={"2": 74})), "gold", 2)
    assert (finding.right, finding.wrong, finding.how) == (74, [1], "there")
    r.report(1, chk(f=1320))
    finding = one(r.report(2, chk(f=1320, m={"2": 74})), "gold", 2)
    assert (finding.how, finding.wrong) == ("host", [1])


@pytest.mark.parametrize("gap", [False, True])
@pytest.mark.parametrize("slots, late", [((1, 2), (1,)), ((1, 2, 3), (1, 2)), ((1, 2, 3), (2, 3)),
                                         ((1, 2, 3, 4), (1, 2, 4)), ((1, 2, 3, 4), (3, 4))])
@pytest.mark.parametrize("kind, key, mine", [
    ("supplies", 1, dict(b={"1": [3, 4, 4]})), ("health", 1, dict(b={"1": [4, 4, 2]}, h=8)), ("gold", 1, dict(m={"1": 500})),
    ("gold", 5, dict(m={"5": -500})), ("kit", 1, dict(c={"1": [1, 1, -1, 0, 0]})),
    ("world", 1, dict(g=[2, 111, 0, 0, 5, 222, 0, 0, 60, 333])), ("place", 1, dict(w={"1": who(11.0)}, h=8)),
])
def test_who_has_just_come_in_has_no_say_beside_who_was_there(kind, key, mine, slots, late, gap):
    """What did not come across with the run they all lack alike. So two of them are no majority
    against the one who was there, and a gap in that one's packets does not turn it round either."""
    r = joined(slots, late)
    for slot in slots:
        r.place(slot, 1, 100000)
    stays = [slot for slot in slots if slot not in late]
    if gap:
        for slot in stays:
            r.dropout(slot, 1, 60, 100)
    for slot in slots:
        check = r.report(slot, chk(**(mine if slot in stays else {})))
    finding = one(check, kind, key)
    assert (finding.wrong, finding.how) == (list(late), "there"), referee.describe(finding)
    assert not finding.even and r.total.even == 0
    assert "of those who were there before" in told(r)


def test_but_most_of_all_the_games_are_that():
    """...and those who were there and do not agree among themselves are judged like anybody."""
    r = joined((1, 2, 3), (3,))
    for slot in (1, 2, 3):
        r.place(slot, 1, 100000)
    for slot in (1, 2, 3):
        check = r.report(slot, chk(m={"1": 500 if slot == 3 else 0, "2": 70 if slot == 2 else 0}))
    assert [(x.key, x.wrong, x.how) for x in check.findings] == [(1, [3], "most"), (2, [2], "host")]


@pytest.mark.parametrize("there, new, lives, how", [
    ("+", "--", True, "there"),   # two who have just come in take nobody's life
    ("+", "-", True, "alive"),
    ("-", "+", True, "alive"),    # alive beats dead, whoever says so
    ("-", "++", True, "most"),
    ("--", "+", False, "most"),
    ("--", "++", True, "alive"),
    ("++", "--", True, "alive"),
])
@pytest.mark.parametrize("first", ["there", "new"])
def test_and_takes_no_life(there, new, lives, how, first):
    says = there + new if first == "there" else new + there
    slots = list(range(1, len(says) + 1))
    late = slots[len(there):] if first == "there" else slots[:len(new)]
    r = joined(slots, late)
    for slot in slots:
        r.place(slot, 1, 100000)
    for slot, word in zip(slots, says):
        check = r.report(slot, chk(**({} if word == "+" else dead(1))))
    finding = one(check, "life", 1)
    assert (finding.right, finding.how) == (int(lives), how)
    assert finding.wrong == [slot for slot, word in zip(slots, says) if (word == "+") != lives]


def test_nor_at_a_door():
    """Two come in at the last floor, and all go on within twenty seconds."""
    r = joined((1, 2, 3), (1, 2))
    kit = lambda *v: view(kit={1: v, 2: (4, 4, 4, 0)})
    for slot in (1, 2, 3):
        r.place(slot, 2, 5)
    r.view(1, 2, kit(0, 0, 0, 77)), r.view(2, 2, kit(0, 0, 0, 77)), r.view(3, 2, kit(3, 1, 2, 0))
    finding, = r.door(2)
    assert (finding.right, finding.wrong, finding.how) == ((3, 1, 2, 0), [1, 2], "there")


def test_a_dropout_does_not_break_a_majority():
    r = ref(1, 2, 3)
    r.dropout(1, 1, 200, 260), r.dropout(2, 1, 200, 260)
    for n in (1, 2, 3):
        check = r.report(n, chk(f=360, m={"1": 500 if n == 3 else 0}))
    finding = one(check, "gold", 1)
    assert (finding.right, finding.wrong, finding.how) == (0, [3], "most")


def test_two_against_two_the_side_with_fewer_dropouts():
    r = ref(1, 2, 3, 4)
    r.dropout(1, 1, 200, 260)
    for n in (1, 2, 3, 4):
        check = r.report(n, chk(f=360, m={"1": 500 if n in (1, 2) else 0}))
    finding = one(check, "gold", 1)
    assert (finding.right, finding.wrong, finding.how) == (0, [1, 2], "trouble")


@pytest.mark.parametrize("kind", ["sup", "gold", "take", "mend", "fix"])
def test_what_the_servers_game_puts_right_is_counted_and_no_more(kind):
    """These lines are to show what the relay would say by itself. If a correction by the server's
    game counted as a repair, an even split would go that game's way for 20 seconds after each."""
    r = ref()
    r.heard(kind)
    r.report(1, chk(f=360, m={"1": 500}))
    assert one(r.report(2, chk(f=360)), "gold", 1).how == "host"
    assert r.total.told == {kind: 1}


# ------------------------------------------------------------------ life


def test_alive_beats_dead_even_against_the_host():
    r = ref()
    r.report(1, chk(**dead(2)))
    check = r.report(2, chk())
    finding = one(check, "life", 2)
    assert (finding.right, finding.wrong, finding.how) == (1, [1], "alive")
    assert finding.even
    # what a dead one no longer has is not another difference
    assert {x.kind for x in check.findings} == {"life"}


def test_alive_beats_dead_even_with_a_dropout():
    r = ref()
    r.dropout(2, 1, 1, 100)
    r.report(1, chk(**dead(2)))
    assert one(r.report(2, chk()), "life", 2).right == 1


def test_most_say_dead():
    r = ref(1, 2, 3)
    r.report(1, chk(**dead(1))), r.report(2, chk(**dead(1)))
    check = r.report(3, chk())
    finding = one(check, "life", 1)
    assert (finding.right, finding.wrong, finding.how) == (0, [3], "most")
    assert {x.kind for x in check.findings} == {"life"}, "nothing about what a dead one has"


def test_the_living_agree_about_one_who_is_dead_elsewhere():
    """2 against 1 alive, and the two that have it alive do not have it alike: both things
    are said, and only about the games on which it lives."""
    r = ref(1, 2, 3)
    r.report(1, chk(m={"1": 5})), r.report(2, chk(b={"1": [9, 4, 4]}, m={"1": 5}))
    check = r.report(3, chk(m={"1": 5}, **dead(1)))
    assert one(check, "life", 1).wrong == [3]
    supplies = one(check, "supplies", 1)
    assert set(supplies.values) == {1, 2} and supplies.right == (4, 4)


@pytest.mark.parametrize("slots, on", [((1, 2), [1]), ((1, 2), [2]), ((1, 2, 3), [1]), ((1, 2, 3, 4), [1, 3])])
def test_a_game_that_has_somebody_dead_who_lives_does_not_count_their_gold(slots, on):
    """What lies there nobody has picked up on that game. Its number is no opinion, be it the
    room host's. (The living one lost what they had just found, every two seconds.)"""
    r = ref(*slots)
    for slot in slots:
        check = r.report(slot, chk(m={"2": 10}, **dead(2)) if slot in on else chk(m={"2": 20}))
    assert one(check, "life", 2).wrong == on
    assert {x.kind for x in check.findings} == {"life"}


def test_nor_one_that_has_somebody_alive_who_is_dead():
    r = ref(1, 2, 3, 4)
    for slot, m in ((1, 20), (2, 10), (3, 10)):
        r.report(slot, chk(m={"2": m}, **(dead(2) if slot > 1 else {})))
    check = r.report(4, chk(m={"2": 15}, **dead(2)))
    assert one(check, "life", 2).wrong == [1]
    gold = one(check, "gold", 2)
    assert (gold.right, gold.wrong, set(gold.values)) == (10, [4], {2, 3, 4})


def test_a_game_that_is_wrong_about_a_life_loses_what_else_is_even():
    """At this very check, and for a while. The bag of the dead one lies on that game alone, and
    somebody has taken it there."""
    r = ref()
    r.report(1, chk(b={"1": [9, 9, 4], "2": None}, w={"2": None}, c={"2": [0]}, h=9))
    bombs = one(r.report(2, chk()), "supplies", 1)
    assert (bombs.right, bombs.wrong, bombs.how) == ((4, 4), [1], "trouble")
    r.report(1, chk(f=240, m={"5": -500}))
    assert one(r.report(2, chk(f=240)), "gold", 5).how == "trouble"


def test_one_that_is_right_about_it_is_not_in_trouble():
    r = ref()
    r.report(1, chk())
    r.report(2, chk(m={"1": 7}, **dead(2)))
    r.report(1, chk(f=240)), r.report(2, chk(f=240, m={"1": 7}))
    assert r.rules.trouble.keys() == {2}


def test_dead_everywhere_is_alike():
    r = ref()
    r.report(1, chk(**dead(1)))
    assert r.report(2, chk(**dead(1))).alike


# ------------------------------------------------------------------ places


def test_a_place_is_the_same_within_the_tenth_that_the_games_compare():
    r = ref()
    r.report(1, chk(w={"1": who(10.01)}))
    assert r.report(2, chk(w={"1": who(10.09)})).alike, "the hash was the same: it is the games' own measure"


@pytest.mark.parametrize("there, same", [
    (who(10.05), True), (who(10.1), False), (who(9.99), False), (who(10.0, 100.2), False),
    (who(10.0, layer=1), False), (who(10.0, on=1234), False), (who(10.0, state=9), True),
    (who(10.0 - 5e-8), True),
])
def test_where_the_hashes_differ_the_places_are_cut_the_same_way(there, same):
    r = ref()
    r.report(1, chk(h=7))
    check = r.report(2, chk(h=8, w={"1": there}))
    assert [x.kind for x in check.findings] == ([] if same else ["place"])
    assert not check.alike, "the hash says that something is not alike"


def test_which_spelunker_a_game_has_elsewhere():
    r = ref()
    r.report(1, chk())
    check = r.report(2, chk(h=8, w={"2": who(20.0)}))
    assert check.apart == {2: {2}}
    assert one(check, "place").key == 2


def test_hashes_that_differ_with_nothing_to_show_for_it():
    r = ref()
    r.report(1, chk())
    check = r.report(2, chk(h=8))
    assert not check.findings and not check.alike
    assert "all that is compared one by one is alike: 7 on slot 1, 8 on slot 2" in told(r)


def test_hashes_that_differ_where_the_games_say_no_more_than_that():
    """Without a server's game in the run they send no places and no conditions. One who is dead
    on one of them alone then shows in the hash and nowhere else, and the line must not say that
    everything else was compared."""
    r = ref()
    for slot, d in ((1, chk()), (2, chk(**dead(1)))):
        r.report(slot, {k: v for k, v in d.items() if k not in ("w", "c", "g")})
    assert told(r) == ("at 1:120 the hashes of the places differ: 7 on slot 1, 9 on slot 2. Who is alive and where"
                       " is not in these reports")


# ------------------------------------------------------------------ witnesses


def test_a_game_a_drill_came_back_different_on_has_no_say():
    r = ref(1, 2, 3)
    r.report(1, chk(m={"1": 500}, x=1)), r.report(2, chk(m={"1": 500}, x=1))
    finding = one(r.report(3, chk()), "gold", 1)
    assert (finding.right, finding.wrong) == (0, [1, 2])


def test_unless_there_is_no_other():
    r = ref()
    r.report(1, chk(m={"1": 500}, x=1))
    finding = one(r.report(2, chk(x=1)), "gold", 1)
    assert (finding.right, finding.wrong, finding.how) == (500, [2], "host")


def test_nor_about_who_is_alive():
    r = ref(1, 2, 3)
    r.report(1, chk(x=1, **dead(1))), r.report(2, chk(x=1, **dead(1)))
    finding = one(r.report(3, chk()), "life", 1)
    assert (finding.right, finding.wrong) == (1, [1, 2])


# ------------------------------------------------------------------ what comes when


def test_in_any_order_it_is_the_same_verdict():
    games = {1: chk(m={"1": 1}), 2: chk(m={"1": 2}), 3: chk(m={"1": 2}), 4: chk(m={"1": 9})}
    seen = set()
    for order in itertools.permutations(games):
        r = ref(1, 2, 3, 4)
        for slot in order:
            check = r.report(slot, games[slot])
        finding = one(check, "gold", 1)
        seen.add((finding.right, tuple(finding.wrong), finding.how))
    assert seen == {(2, (1, 4), "most")}


def test_a_frame_is_judged_once():
    r = ref()
    r.report(1, chk())
    assert r.report(2, chk()) is not None
    for slot in (1, 2, 2, 1):
        assert r.report(slot, chk(m={"1": 500})) is None
    assert r.total.checks == 1 and r.total.alike == 1


def test_a_doubled_report_is_not_two_players():
    r = ref()
    assert r.report(1, chk()) is None
    assert r.report(1, chk(m={"1": 500})) is None
    assert r.report(2, chk()).alike, "the first word counts"


def test_frames_out_of_order_and_a_lost_report():
    r = ref()
    for f in (240, 120, 480, 360):
        r.report(1, chk(f=f))
    for f in (480, 120, 360):  # 240 got lost
        assert r.report(2, chk(f=f)).f == f
    assert r.total.checks == 3
    for f in range(600, 600 + 120 * 9, 120):
        r.report(1, chk(f=f)), r.report(2, chk(f=f))
    assert r.total.lost == 1
    assert r.report(2, chk(f=240)) is None and (1, 240) not in r.checks, "too late now"
    assert r.total.lost == 1 and r.total.checks == 12


def test_little_is_kept():
    r = ref()
    for s in range(1, 60):
        r.place(1, s, 100000), r.place(2, s, 100000)
        for f in range(120, 120 * 40, 120):
            r.report(1, chk(s=s, f=f))
        r.built(1, {"s": s, "e": 5})
        r.view(1, s, view())
    assert len(r.checks) <= 2 * referee.KEPT_CHECKS + 1
    assert len(r.floors) <= 3 and len(r.views) <= 3
    assert len(r.lines) < 200


def test_what_is_no_check_is_left_out():
    r = ref()
    good = chk()
    for bad in ({}, {"k": "chk"}, dict(good, s=0), dict(good, s="1"), dict(good, s=1.0), dict(good, f=121),
                dict(good, f=0), dict(good, f=-120), dict(good, f=None), dict(good, h=-1), dict(good, h=True),
                dict(good, h=2**40), dict(good, h="7"), dict(good, s=10**30), dict(good, f=120 * 10**30)):
        assert r.report(1, bad) is None
    assert not r.checks
    r.report(1, good)
    assert r.report(2, chk()).alike


def test_a_part_that_makes_no_sense_is_not_compared():
    """Whatever a stranger writes there: the rest of the report still counts, and what is
    missing is no difference."""
    junk = [None, 5, "x", [], {}, {"1": None}, {"1": "x"}, {"1": []}, {"1": [1]}, {"9": [1, 2, 3]}, {"1": {"a": 1}},
            {"1": [1, 2, 3, 4, 5, 6, 7, 8, 9]}, {"1": [True, False, True]}, {"1": [1e308, 1, 1, 1, 1, 1, 1, 1]},
            {"1": [-1, -1, -1]}, {"1": [[]] * 8}, [1] * 9, ["a"] * 10, [2**70] * 10, {"1": 10**30}, {"5": 1.5}]
    for part in "bmwcg":
        for v in junk:
            r = ref()
            r.report(1, chk())
            check = r.report(2, dict(chk(), **{part: v}))
            assert check is not None and check.done, (part, v)
            assert not check.findings, (part, v, [referee.describe(x) for x in check.findings])


def test_nor_what_is_not_a_number():
    r = ref()
    r.report(1, chk())
    d = chk(h=8)
    d["w"]["1"][0] = float("nan")
    d["w"]["2"][1] = float("inf")
    assert not r.report(2, d).findings


def test_a_game_that_is_not_there_yet_cannot_say_anything_about_it():
    r = Referee((1, 2), 1)
    r.place(1, 3, 500), r.place(2, 3, 500)
    for s, f, ok in ((3, 120, True), (4, 120, True), (5, 120, False), (2, 120, True), (1, 120, True), (900, 120, False),
                     (3, 600, True), (3, 720, False)):
        assert r.near(1, s, f) is ok, (s, f)
    assert r.report(1, chk(s=900)) is None and not r.checks


def test_a_floor_sent_again_has_a_number_nine_further_on():
    """Its fingerprint is sent once and can be here before the first input of that screen."""
    r = Referee((1, 2), 1)
    for slot in (1, 2):
        r.place(slot, 3, 400), r.built(slot, {"s": 3, "e": 5})
    r.built(1, {"s": 12, "e": 5})
    assert set(r.floors) == {3}, "from nowhere"
    r.again({"w": 1, "l": 2, "t": 1, "q": 11})
    r.built(1, {"s": 12, "e": 5})
    r.place(1, 12, 3)
    r.built(2, {"s": 12, "e": 6})
    assert r.total.floors == 2 and r.total.again == 1
    assert told(r).split("\n") == ["screen 3: 0 of 0 checks alike | 1 of 1 floors alike | 1 floor was sent again",
                                   "screen 12 came out differently: floor 5 on slot 1, 6 on slot 2: 5 (even: the room "
                                   "host's)"]
    r.place(2, 12, 3)
    r.report(1, chk(s=12)), r.report(2, chk(s=12))
    r.end_floor()
    assert told(r).startswith("1-2: 1 of 1 checks alike"), "and it is the same floor, by name"


def test_a_floor_sent_again_in_words():
    r = ref()
    for slot in (1, 2):
        r.built(slot, {"s": 1, "e": 5})
    r.again({"w": 1, "l": 1, "q": 9})
    for bad in ({}, {"q": "9"}, {"q": 0}, {"q": 2**40}, 5, None, {"q": 30, "w": "x", "l": []}):
        r.again(bad)
    r.end()
    assert "2 floors were sent again" in told(r)


def test_strangers_have_no_say():
    r = ref(1, 3)
    assert r.report(2, chk()) is None and r.report(4, chk()) is None
    r.report(1, chk())
    assert r.report(3, chk()).alike


# ------------------------------------------------------------------ who leaves


def test_what_waits_for_one_who_leaves_is_judged_without_them():
    r = ref(1, 2, 3)
    for f in (120, 240):
        r.report(1, chk(f=f)), r.report(2, chk(f=f, m={"1": 5} if f == 240 else {}))
    checks = r.left(3)
    assert [c.f for c in checks] == [120, 240]
    assert checks[0].alike and one(checks[1], "gold", 1).wrong == [2]


def test_what_the_one_who_left_had_said_is_not_counted():
    r = ref(1, 2, 3)
    r.report(3, chk(m={"1": 5})), r.report(1, chk(m={"1": 5}))
    assert r.left(3) == []
    finding = one(r.report(2, chk()), "gold", 1)
    assert set(finding.values) == {1, 2} and finding.how == "host"


def test_the_host_leaves_and_the_next_one_is_it():
    r = ref(1, 2, 3)
    r.left(1)
    r.report(2, chk(m={"1": 5}))
    assert one(r.report(3, chk()), "gold", 1).right == 5


def test_one_alone_is_not_judged():
    r = ref()
    r.report(1, chk())
    assert r.left(2) == []
    assert r.report(1, chk(f=240)) is None
    assert r.left(2) == [], "twice"
    assert r.left(1) == [] and r.players == []
    r.end()
    assert r.total.checks == 0


# ------------------------------------------------------------------ the simulation server's game


@pytest.mark.parametrize("late", [False, True])
def test_a_server_that_has_what_the_players_have(late):
    r = ref()
    if not late:
        r.report(SIM, chk())
    r.report(1, chk()), r.report(2, chk())
    if late:
        r.report(SIM, chk())
    assert (r.total.server, r.total.server_alike) == (1, 1)
    assert (r.total.same, r.total.other) == (0, 0)


@pytest.mark.parametrize("kind, mine", [
    ("supplies", dict(b={"1": [3, 4, 4]})), ("health", dict(b={"1": [4, 4, 2]}, h=8)), ("gold", dict(m={"1": 500})),
    ("kit", dict(c={"1": [1, 1, -1, 0, 0]})), ("world", dict(g=[2, 111, 0, 0, 5, 222, 0, 0, 60, 333])),
    ("place", dict(w={"1": who(11.0)}, h=8)), ("life", dead(1)),
])
@pytest.mark.parametrize("with_host", [True, False])
def test_is_it_on_the_side_the_referee_takes(kind, mine, with_host):
    r = ref()
    r.report(1, chk(**mine)), r.report(2, chk())
    r.report(SIM, chk(**(mine if with_host else {})))
    # for the life of a spelunker the living side is right, which is slot 2's
    as_referee = with_host if kind != "life" else not with_host
    assert (r.total.same, r.total.other) == ((1, 0) if as_referee else (0, 1))
    assert (r.total.even_same, r.total.even_other) == (r.total.same, r.total.other)
    assert r.total.server == 1 and r.total.server_alike == 0
    assert ("as the referee" if as_referee else "otherwise") in told(r)


def test_a_server_that_is_alone_with_what_it_has():
    r = ref()
    r.report(1, chk()), r.report(2, chk()), r.report(SIM, chk(m={"1": 9}, g=[4, 5, 0, 0, 5, 222, 0, 0, 60, 333]))
    assert (r.total.server, r.total.server_alike) == (1, 0)
    assert "the server's has other gold, other monsters" in told(r)


def test_its_word_is_never_a_vote():
    r = ref()
    r.report(SIM, chk()), r.report(1, chk(m={"1": 500}))
    finding = one(r.report(2, chk()), "gold", 1)
    assert finding.right == 500 and SIM not in finding.values
    r = ref()
    r.report(SIM, chk()), r.report(1, chk())
    assert r.total.checks == 0, "nor does it stand in for a player"


# ------------------------------------------------------------------ doors


def view(to=(1, 2, 1), origin=(1, 1, 1), seed=(5, 6), kit=None, gear=None, time=None):
    return View(to, origin, seed, {1: (4, 4, 4, 0), 2: (4, 4, 4, 0), **(kit or {})},
                {1: (0,) * 38, 2: (0,) * 38, **(gear or {})}, time)


def test_a_door_everybody_sees_alike():
    r = ref()
    r.view(1, 1, view()), r.view(2, 1, view())
    assert r.door(1, view()) == []
    assert (r.total.doors, r.total.doors_alike, r.total.server_doors, r.total.server_doors_alike) == (1, 1, 1, 1)
    assert told(r) == ""


@pytest.mark.parametrize("kind, there, mine", [
    ("to", dict(to=(2, 1, 2)), (1, 2, 1)), ("seed", dict(seed=(5, 7)), (5, 6)),
    ("kit", dict(kit={1: (4, 9, 4, 0)}), (4, 4, 4, 0)), ("gear", dict(gear={1: (7,) + (0,) * 37}), (0,) * 38),
])
def test_what_two_doors_can_differ_in(kind, there, mine):
    r = ref()
    r.view(1, 1, view()), r.view(2, 1, view(**there))
    findings = r.door(1, view())
    assert [(x.kind, x.right, x.wrong, x.how) for x in findings] == [(kind, mine, [2], "host")]
    assert r.total.server_doors_alike == 1
    r.view(1, 1, view()), r.view(2, 1, view(**there))
    r.door(1, view(**there))
    assert "decided otherwise on" in told(r)


def test_the_runs_time_at_a_door():
    """Slot 2's party was through the last door 20 frames before the others. (dev139)"""
    r = ref()
    r.view(1, 1, view(time=900)), r.view(2, 1, view(time=880))
    assert [(x.kind, x.key, x.right, x.wrong, x.how) for x in r.door(1, view(time=900))] == [("time", 0, 900, [2], "host")]
    assert "run's time 900 on slot 1, 880 on slot 2: 900" in told(r) and r.total.server_doors_alike == 1
    r = ref()
    r.view(1, 1, view(time=900)), r.view(2, 1, view(time=900))
    assert r.door(1, view(time=880)) == [] and r.total.server_doors_alike == 0
    assert "decided otherwise on the run's time" in told(r)


@pytest.mark.parametrize("mine, theirs, servers", [(None, 900, 900), (900, None, 900), (900, 900, None), (None, None, 900)])
def test_a_game_that_does_not_say_the_runs_time_has_no_opinion_of_it(mine, theirs, servers):
    """A pack before dev139."""
    r = ref()
    r.view(1, 1, view(time=mine)), r.view(2, 1, view(time=theirs))
    assert r.door(1, view(time=servers)) == [] and told(r) == ""
    assert (r.total.doors_alike, r.total.server_doors_alike) == (1, 1)


def test_a_restart_pressed_at_the_door_is_no_opinion_about_where_it_leads():
    """Instant Restart on a transition leaves that game with the floor it came from as its
    destination, even where it is the host's."""
    r = ref()
    r.view(1, 1, view(to=(1, 1, 1))), r.view(2, 1, view())
    finding, = r.door(1)
    assert (finding.kind, finding.right, finding.wrong) == ("to", (1, 2, 1), [1])


def test_unless_everybody_goes_back_there():
    r = ref()
    r.view(1, 1, view(to=(1, 1, 1))), r.view(2, 1, view(to=(1, 1, 1)))
    assert r.door(1) == []


@pytest.mark.parametrize("host", [1, 2])
def test_who_is_alive_goes_on_alive(host):
    r = ref(host=host)
    alive, gone = (3, 2, 1, 0), (0, 0, 0, 900)
    r.view(1, 1, view(kit={2: gone})), r.view(2, 1, view(kit={2: alive}, gear={2: (7,) + (0,) * 37}))
    findings = {x.kind: x for x in r.door(1)}
    assert (findings["kit"].right, findings["kit"].wrong, findings["kit"].how) == (alive, [1], "alive")
    assert findings["gear"].right == (7,) + (0,) * 37, "and with what it had where it lived"


def test_most_say_dead_at_the_door():
    r = ref(1, 2, 3)
    gone = (0, 0, 0, 900)
    r.view(1, 1, view(kit={2: gone})), r.view(2, 1, view()), r.view(3, 1, view(kit={2: gone}))
    finding = next(x for x in r.door(1) if x.kind == "kit")
    assert (finding.right, finding.wrong, finding.how) == (gone, [2], "most")


def test_a_door_without_a_view_from_somebody():
    r = ref()
    assert r.door(1, view()) == [] and r.total.doors == 0
    r.view(1, 1, view())
    assert r.door(1, view(to=(1, 3, 1))) == []
    assert r.total.doors == 1 and "the server's game decided otherwise on the destination" in told(r)


def test_a_door_about_which_one_says_nothing_is_not_alike():
    r = ref(1, 2, 3)
    r.view(1, 1, view()), r.view(3, 1, view())
    assert r.door(1, view()) == []
    assert (r.total.doors, r.total.doors_alike, r.total.server_doors_alike) == (1, 0, 1)
    assert told(r) == "the door to 1-2 (screen 1): slot 2 did not say what it would load"


def elsewhere(n):
    """What a game says that does not leave for a level: the end of the game, or the camp."""
    return View((n,), (7, 4, 11), None, {}, {})


def test_a_door_to_the_end_of_the_game():
    r = ref()
    r.view(1, 1, elsewhere(16)), r.view(2, 1, elsewhere(16))
    assert r.door(1, elsewhere(0)) == [], "the server's game only says that it is no level"
    assert (r.total.doors_alike, r.total.server_doors_alike) == (1, 1) and told(r) == ""


@pytest.mark.parametrize("said, like", [(None, None), (view(), True), (elsewhere(0), False)])
def test_one_leaves_for_a_level_and_the_other_does_not(said, like):
    r = ref()
    r.view(1, 1, view()), r.view(2, 1, elsewhere(16))
    finding, = r.door(1, said)
    assert (finding.kind, finding.right, finding.wrong) == ("to", (1, 2, 1), [2])
    lines = told(r)
    assert "the door to 1-2 (screen 1): destination 1-2 theme 1 on slot 1, screen 16 on slot 2: 1-2 theme 1" in lines
    assert ("the server's game decided otherwise on the destination" in lines) is (like is False)
    assert r.total.server_doors_alike == bool(like)


def test_whoever_left_has_no_view():
    r = ref(1, 2, 3)
    for n in (1, 2, 3):
        r.view(n, 1, view(seed=(n, n)))
    r.left(1)
    finding, = r.door(1)
    assert set(finding.values) == {2, 3} and finding.right == (2, 2)


def test_the_first_view_counts():
    r = ref()
    r.view(1, 1, view()), r.view(1, 1, view(seed=(9, 9))), r.view(2, 1, view())
    assert r.door(1) == []


# ------------------------------------------------------------------ floors


def test_floors_that_came_out_alike():
    r = ref()
    assert r.built(1, {"s": 1, "e": 55}) is None
    assert r.built(2, {"s": 1, "e": 55}) is None
    assert (r.total.floors, r.total.floors_alike) == (1, 1)


@pytest.mark.parametrize("n, values, right, wrong, how", [
    (2, {1: 5, 2: 6}, 5, [2], "host"), (3, {1: 5, 2: 6, 3: 6}, 6, [1], "most"),
    (4, {1: 5, 2: 6, 3: 6, 4: 5}, 5, [2, 3], "host"),
])
def test_floors_that_did_not(n, values, right, wrong, how):
    r = ref(*range(1, n + 1))
    for slot, e in values.items():
        finding = r.built(slot, {"s": 1, "e": e})
    assert (finding.right, finding.wrong, finding.how) == (right, wrong, how)
    assert "screen 1 came out differently" in told(r)


@pytest.mark.parametrize("late", [False, True])
@pytest.mark.parametrize("e, alike", [(55, 1), (56, 0)])
def test_the_servers_floor(late, e, alike):
    r = ref()
    if not late:
        r.built(SIM, {"s": 1, "e": e})
    r.built(1, {"s": 1, "e": 55}), r.built(2, {"s": 1, "e": 55})
    if late:
        r.built(SIM, {"s": 1, "e": e})
        r.built(SIM, {"s": 1, "e": e})
    assert (r.total.server_floors, r.total.server_floors_alike) == (1, alike)
    assert r.total.floors == 1
    assert ("on the server's game" in told(r)) is not bool(alike)


@pytest.mark.parametrize("late", [False, True])
@pytest.mark.parametrize("e, alike", [(6, 1), (5, 0)])
def test_the_servers_floor_is_compared_with_the_right_one(late, e, alike):
    """Slot 1 is the one that built another floor."""
    r = ref(1, 2, 3)
    if not late:
        r.built(SIM, {"s": 1, "e": e})
    r.built(1, {"s": 1, "e": 5}), r.built(2, {"s": 1, "e": 6}), r.built(3, {"s": 1, "e": 6})
    if late:
        r.built(SIM, {"s": 1, "e": e})
    assert (r.total.server_floors, r.total.server_floors_alike) == (1, alike)


def test_a_floor_that_waits_for_one_who_leaves_is_not_forgotten():
    r = ref(1, 2, 3)
    r.built(1, {"s": 1, "e": 5}), r.built(2, {"s": 1, "e": 6})
    r.left(3)
    assert r.total.floors == 1 and "came out differently" in told(r)


def judging(slots, late=(), s=1):
    r = joined(slots, late, s=s)
    r.judging = True
    return r


def builds(r, s, prints):
    for slot, e in prints.items():
        r.place(slot, s, 5)
        r.built(slot, {"s": s, "e": e, "fl": [1, 1, 1]})


@pytest.mark.parametrize("late, prints", [((1, 2), {1: 9, 2: 9, 3: 5}), ((1, 2), {1: 9, 2: 8, 3: 5}),
                                          ((2, 3, 4), {1: 5, 2: 9, 3: 9, 4: 9}), ((2, 3), {1: 5, 2: 5, 3: 9}),
                                          ((3,), {1: 5, 2: 5, 3: 9})])
@pytest.mark.parametrize("first", ["there", "new"])
def test_nobody_loads_a_floor_again_for_those_who_have_just_come_in(late, prints, first):
    """What a mod keeps of the run did not come with them. They are out of it again, once each."""
    r = judging(tuple(prints), late, s=3)
    order = sorted(prints, key=lambda n: (n in late) == (first == "there"))
    for slot in order:
        builds(r, 3, {slot: prints[slot]})
    assert r.floors[3]["right"] == 5 and r.take_reload() is None
    out = r.take_out()
    assert sorted(out) == [n for n in late if prints[n] != 5] and r.take_out() == []
    assert "who has just come in: 9, and 5 for the others" in told(r)
    for slot in out:
        r.left(slot)
    r.newest_floor()
    assert r.take_reload() is None and r.take_out() == []


@pytest.mark.parametrize("s, out", [(3, True), (4, True), (5, True), (6, False), (7, False)])
def test_they_are_new_on_the_floor_they_came_in_on_and_on_the_next(s, out):
    r = judging((1, 2), (2,), s=3)
    for slot in (1, 2):
        r.place(slot, s, 5)
    builds(r, s, {1: 5, 2: 9})
    assert (r.take_out() == [2]) is out
    assert (r.take_reload() == (1, (1, 1, 1))) is not out


def test_nobody_waits_for_their_floor():
    """Those who were there differ among themselves, and somebody is still on their way in."""
    r = judging((1, 2, 3), (3,), s=3)
    builds(r, 3, {1: 5, 2: 9})
    assert r.take_reload() == (1, (1, 1, 1)) and r.total.floors == 1


@pytest.mark.parametrize("there", [(1, 2), (1, 2, 4)])
def test_nobody_waits_for_the_report_of_somebody_on_their_way_in(there):
    """That can take a minute. As long as it does those who were there are judged without them, and each frame
    once. From when they are there it is as with everybody."""
    r = joined((*there, 3), (3,), s=3)
    r.coming = {3}
    for slot in (*there, 3):
        r.place(slot, 3, 100000)
    odd = chk(s=3, b={"1": [9, 4, 4]})
    assert r.report(1, chk(s=3)) is None
    assert all(r.report(n, chk(s=3)) is None for n in there[2:])
    check = r.report(2, odd)
    assert one(check, "supplies", 1).wrong == [2]
    assert r.report(3, odd) is None, "their word on that frame comes too late"
    r.coming = set()
    assert all(r.report(n, chk(s=3, f=240)) is None for n in there)
    assert r.report(3, chk(s=3, f=240)).alike


def test_two_of_whom_one_is_still_on_their_way_in():
    """There is nothing to compare until they are there."""
    r = joined((1, 2), (2,), s=3)
    r.coming = {2}
    r.place(1, 3, 100000), r.place(2, 3, 100000)
    assert r.report(1, chk(s=3)) is None
    assert r.report(2, chk(s=3)).alike


def test_whoever_took_long_to_come_in_has_no_say_for_as_long_after_it():
    """Two who came in late have the world from one and the same game, and what did not come across they lack
    alike. It was twenty seconds from the door: a machine that needs thirty had a full say at once."""
    r = joined((1, 2, 3), (2, 3), s=3)
    r.coming = {2, 3}
    for slot in (1, 2, 3):
        r.place(slot, 3, 100000)
    for f in range(120, 2401, 120):
        r.report(1, chk(s=3, f=f))
    r.coming = set()
    odd = {"g": [3, 111, 0, 0, 5, 999, 0, 0, 60, 333]}
    r.report(1, chk(s=3, f=2520)), r.report(2, chk(s=3, f=2520, **odd))
    assert one(r.report(3, chk(s=3, f=2520, **odd)), "world", 3).wrong == [2, 3]


def test_the_one_with_another_floor_leaves_and_comes_in_again():
    r = judging((1, 2), (2,), s=3)
    builds(r, 3, {1: 5, 2: 9})
    assert r.take_out() == [2]
    r.left(2)
    assert not r.is_new(2, 3) and r.players == [1]
    r.join(2, 5)
    builds(r, 5, {1: 5, 2: 5})
    assert r.take_out() == [] and r.players == [1, 2] and r.roster == [1, 2]


@pytest.mark.parametrize("server, out", [(9, []), (5, [2])])
def test_with_the_servers_game_it_is_that_ones_floor(server, out):
    """...for a newcomer as for anybody. Until its print is there nothing is known."""
    r = joined((1, 2), (2,), s=3)
    builds(r, 3, {1: 5, 2: 9})
    assert r.take_out() == []
    r.built(SIM, {"s": 3, "e": server})
    assert r.take_out() == out


def test_the_servers_game_goes_before_it_has_said_its_floor():
    r = joined((1, 2), (2,), s=3)
    builds(r, 3, {1: 5, 2: 9})
    assert r.take_out() == []
    r.judging = True
    r.newest_floor()
    assert r.take_out() == [2] and r.take_reload() is None


def test_a_floor_loaded_again_that_only_they_have_otherwise():
    """Everybody has loaded it from the same. So it is in what a mod keeps, and they are out."""
    r = judging((1, 2, 3), (3,), s=3)
    builds(r, 3, {1: 5, 2: 9, 3: 5})
    assert r.take_reload()[0] == 1
    r.again({"q": 11, "w": 1, "l": 1}, 1)
    builds(r, 12, {1: 5, 2: 5, 3: 7})
    assert r.take_out() == [3] and not r.vain
    r.left(3)
    builds(r, 14, {1: 5, 2: 5})
    assert r.take_reload() is None


def test_a_floor_loaded_again_that_those_who_were_there_have_otherwise():
    r = judging((1, 2, 3), (3,), s=3)
    builds(r, 3, {1: 5, 2: 9, 3: 5})
    assert r.take_reload()[0] == 1
    r.again({"q": 11, "w": 1, "l": 1}, 1)
    builds(r, 12, {1: 5, 2: 9, 3: 5})
    assert r.take_out() == [] and r.vain == {12}


def test_a_floor_in_vain_is_one_however_often_it_is_looked_at():
    r = judging((1, 2))
    builds(r, 1, {1: 9, 2: 5})
    assert r.take_reload()[0] == 1
    r.again({"q": 9, "w": 1, "l": 1}, 1)
    builds(r, 10, {1: 9, 2: 5})
    r.newest_floor(), r.newest_floor()
    assert told(r).count("still came out differently") == 1
    builds(r, 12, {1: 7, 2: 6})
    assert r.take_reload()[0] == 1, "that one was the first in vain, and two are allowed"
    r.again({"q": 20, "w": 1, "l": 2}, 1)
    builds(r, 21, {1: 7, 2: 6})
    assert "no floor is loaded again in this run any more" in told(r)
    builds(r, 23, {1: 7, 2: 6})
    assert r.take_reload() is None


def test_a_floor_that_is_asked_for_is_not_asked_for_again():
    """The simulation server's game steps out, and then its player closes it."""
    r = judging((1, 2))
    builds(r, 1, {1: 9, 2: 5})
    assert r.take_reload()[0] == 1
    r.newest_floor()
    assert r.take_reload() is None and r.total.ordered["floor"] == 1


@pytest.mark.parametrize("n", [3, 4])
def test_the_newest_floor_waits_for_everybodys(n):
    r = Referee(tuple(range(1, n + 1)), 1)
    prints = {slot: 9 if slot == 1 else 5 for slot in range(1, n + 1)}
    builds(r, 1, {slot: e for slot, e in prints.items() if slot < n})
    r.judging = True
    r.newest_floor()
    assert r.take_reload() is None, "whose is the odd one is not known yet"
    builds(r, 1, {n: prints[n]})
    assert r.take_reload()[0] == 2


def test_a_floor_that_nobody_sends_stays_what_most_of_them_have():
    """Each was asked for theirs in the end, the odd one last. None of it came."""
    r = judging((1, 2, 3))
    builds(r, 1, {1: 5, 2: 5, 3: 9})
    asked = [r.take_reload()[0]]
    for f in range(120, 1600, 120):
        for slot in (1, 2, 3):
            r.place(slot, 1, f + 5), r.report(slot, chk(f=f))
        order = r.take_reload()
        asked += [order[0]] if order else []
    assert asked == [1, 2, 3]
    assert r.same_floor(1, 1) and r.same_floor(1, 2) and not r.same_floor(1, 3)


def test_what_is_no_fingerprint():
    r = ref()
    for bad in ({}, {"s": 1}, {"e": 1}, {"s": 0, "e": 1}, {"s": 1, "e": -1}, {"s": 1, "e": "5"}, {"s": 1, "e": 2**60},
                {"s": 1.0, "e": 1}, {"s": True, "e": 1}, {"s": 700, "e": 1}):
        assert r.built(1, bad) is None
    assert not r.floors


# ------------------------------------------------------------------ in words


def play(r, floors):
    """Two games through so many floors, everything alike."""
    for n in range(floors):
        s = 1 + 2 * n
        for slot in r.players:
            r.place(slot, s, 100000), r.built(slot, {"s": s, "e": 5})
        for f in (120, 240):
            for slot in r.players:
                r.report(slot, chk(s=s, f=f))
        for slot in r.players:
            r.place(slot, s + 1, 100000)
            r.view(slot, s + 1, view(to=(1, n + 2, 1), origin=(1, n + 1, 1)))
        r.door(s + 1)


def test_every_floor_is_summed_up_once_it_is_over():
    r = ref()
    play(r, 3)
    lines = r.take_lines()
    assert lines == [f"1-{n}: 2 of 2 checks alike | 1 of 1 floors alike | 1 of 1 doors alike" for n in (1, 2)]
    r.end()
    assert r.take_lines() == ["1-3: 2 of 2 checks alike | 1 of 1 floors alike | 1 of 1 doors alike",
                              "the whole run: 6 of 6 checks alike | 3 of 3 floors alike | 3 of 3 doors alike"]
    r.end()
    assert r.take_lines() == [], "said once"


def test_by_the_name_that_a_door_has_given_it():
    """...or whoever sends everybody there again. The first floor has it from the door behind it, and
    where nobody says anything it is the number of the screen."""
    r = ref()
    play(r, 1)
    r.again({"q": 9, "w": 3, "l": 2}, 1)
    for s, e in ((10, 7), (12, 8)):
        for slot in (1, 2):
            r.place(slot, s, 60), r.built(slot, {"s": s, "e": e})
    r.end()
    assert [line.split(":")[0] for line in r.take_lines()] == ["1-1", "3-2", "screen 12", "the whole run"]


def test_a_report_lost_at_the_end_of_a_floor_belongs_to_that_floor():
    r = ref()
    for s in (1, 3):
        for f in range(120, 1921, 120):
            for slot in (1, 2):
                r.place(slot, s, f), r.built(slot, {"s": s, "e": 5})
                if (s, f, slot) != (1, 1800, 2):
                    r.report(slot, chk(s=s, f=f))
        r.place(1, s + 1, 60), r.place(2, s + 1, 60)
    r.end()
    first, second, run = r.take_lines()
    assert first == "screen 1: 15 of 15 checks alike | 1 not judged, a report was missing | 1 of 1 floors alike"
    assert second == "screen 3: 16 of 16 checks alike | 1 of 1 floors alike"
    assert "31 of 31 checks alike | 1 not judged" in run


def test_and_one_still_to_come_when_the_run_ends():
    r = ref()
    r.report(1, chk())
    r.end()
    assert r.take_lines() == [f"{what}: 0 of 0 checks alike | 1 not judged, a report was missing"
                              for what in ("screen 1", "the whole run")]


def test_a_report_of_the_servers_game_about_a_floor_that_was_summed_up():
    """It may be behind. What it says then changes nothing."""
    r = ref()
    r.built(1, {"s": 1, "e": 5}), r.built(2, {"s": 1, "e": 5})
    r.report(1, chk()), r.report(2, chk()), r.report(1, chk(f=240))
    r.place(1, 2, 60), r.place(1, 3, 60), r.place(2, 3, 60)
    r.report(SIM, chk(f=240)), r.report(SIM, chk(f=360))
    assert (r.total.checks, r.total.lost, r.total.server) == (1, 1, 0)
    r.end()
    assert told(r).splitlines()[-1] == ("the whole run: 1 of 1 checks alike | 1 not judged, a report was missing"
                                        " | 1 of 1 floors alike")


def test_a_run_in_which_nothing_happened_says_nothing():
    r = ref()
    r.place(1, 1, 5)
    r.end()
    assert r.take_lines() == []


def test_so_many_lines_and_no_more():
    r = ref()
    for f in range(120, 120 * 61, 120):
        r.report(1, chk(f=f, m={"1": f})), r.report(2, chk(f=f))
    lines = r.take_lines()
    assert len(lines) == Referee.LINES + 1 == 41 and "only counted" in lines[-1]
    assert r.total.found["gold"] == 60


def test_the_summary_says_it_all():
    r = ref()
    r.heard("sup"), r.heard("take")
    r.dropout(1, 1, 5, 9), r.dropout(1, 1, 10, 12, new=False), r.dropout(1, 1, 45, 49), r.dropout(2, 1, 5, 9)
    for f, mine in ((120, {}), (240, dict(m={"1": 5})), (360, dict(m={"1": 5}, b={"1": [1, 1, 4]}))):
        for slot in (1, 2, SIM):
            r.report(slot, chk(f=f, **(mine if slot == 1 else {})))
    r.report(1, chk(f=480))
    r.built(1, {"s": 1, "e": 5}), r.built(2, {"s": 1, "e": 5}), r.built(SIM, {"s": 1, "e": 5})
    r.place(1, 2, 5), r.place(2, 2, 5)
    r.view(1, 2, view()), r.view(2, 2, view()), r.door(2, view())
    r.end_floor()
    line = r.take_lines()[-1]
    assert line == ("1-1: 1 of 3 checks alike | differed: 1 bombs/ropes, 2 gold (3 even splits)"
                    " | 1 not judged, a report was missing | 1 of 1 floors alike"
                    " | 1 of 1 doors alike | 3 times somebody's packets stopped | the server's game had 1 of 3 checks,"
                    " 1 of 1 floors, 1 of 1 doors like the players, and where they differed it was on the referee's"
                    " side 0 of 3 times (even splits: 0 of 3). It sent 1 sup, 1 take")


def test_every_kind_can_be_put_into_words():
    r = ref()
    r.report(1, chk())
    check = r.report(2, chk(h=8, b={"1": [1, 1, 1]}, m={"1": 5, "5": -3}, c={"1": [1, 1, 5, 377, 99]},
                            w={"1": who(20.5, 99.0, on=4, layer=1)}, g=[1, 2, 3, 4, 5, 6, 7, 8, 9, 10]))
    text = "; ".join(map(referee.describe, check.findings))
    assert "p1 bombs/ropes 4/4 on slot 1, 1/1 on slot 2: 4/4 (even: the room host's)" in text
    assert "p1 condition cursed 0 poison -1 holds 0 power-ups 0 on slot 1" in text
    assert "p1 place 10.000,100.000 L0 on slot 1, 20.500,99.000 L1 on 4 on slot 2" in text
    assert "shops 0 on slot 1, -3 on slot 2" in text and "blocks 60 (0000014d) on slot 1" in text
    assert "p1 health 4 on slot 1, 1 on slot 2" in text
    r.view(1, 1, view()), r.view(2, 1, view(to=(2, 1, 3), seed=(-1, 2**62), kit={1: (0, 1, 2, 3)},
                                            gear={1: (5, 0, 6) + (0,) * 35}))
    text = "; ".join(map(referee.describe, r.door(1)))
    assert "p1 gear holds 0 rides 0 poison 0 on slot 1, holds 5 rides 6 poison 0 on slot 2" in text
    assert "destination 1-2 theme 1 on slot 1, 2-1 theme 3 on slot 2" in text
    assert "seed 5:6 on slot 1, ffffffffffffffff:4000000000000000 on slot 2" in text


GEAR = (0, 0, 0, 0, -1, False, False, 0) + (0,) * 30


@pytest.mark.parametrize("n, value, says", [
    (0, 5, "holds 5"), (1, 3, "holds 0 (3)"), (2, 6, "rides 6"), (3, 2, "rides 0 (2)"), (4, 300, "poison 300"),
    (5, True, "cursed"), (6, True, "elixir"), (7, 12, "blood 12"), (8, 531, "power-ups 531"), (37, 540, "power-ups 540"),
])
def test_whatever_two_have_otherwise_can_be_read(n, value, says):
    """A line that says the same about both games is of no use to anybody."""
    other = GEAR[:n] + (value,) + GEAR[n + 1:]
    r = ref()
    r.view(1, 1, view(gear={1: GEAR})), r.view(2, 1, view(gear={1: other}))
    text = referee.describe(*r.door(1))
    assert text.startswith("p1 gear holds 0 rides 0 on slot 1, ") and says in text.split(" on slot 1, ")[1]


def test_two_places_a_hair_apart_can_be_told_apart():
    r = ref()
    r.report(1, chk(w={"1": who(12.299)})), r.report(2, chk(h=8, w={"1": who(12.301)}))
    assert "p1 place 12.299,100.000 L0 on slot 1, 12.301,100.000 L0 on slot 2" in told(r)


# ------------------------------------------------------------------ against another reading


def test_with_many_random_rooms_a_plain_count_says_the_same():
    """Each question by itself, against the rule as it was agreed: the most, else no dropout,
    else the host's."""
    rng = random.Random(5)
    for _ in range(3000):
        n = rng.randint(2, 4)
        slots = sorted(rng.sample((1, 2, 3, 4), n))
        host = rng.choice(slots)
        r = Referee(slots, host)
        for slot in slots:
            r.place(slot, 1, 5000)
        late = {slot for slot in slots if rng.random() < 0.3}
        for slot in late:
            r.dropout(slot, 1, 10, 50)
        gold = {slot: rng.choice((0, 0, 5, 9)) for slot in slots}
        for slot in rng.sample(slots, n):
            check = r.report(slot, chk(m={"1": gold[slot]}))
        groups = {v: [slot for slot in slots if gold[slot] == v] for v in set(gold.values())}
        most = max(map(len, groups.values()))
        best = {v: g for v, g in groups.items() if len(g) == most}
        if len(best) > 1:
            calm = {v: len(set(g) - late) for v, g in best.items()}
            best = {v: g for v, g in best.items() if calm[v] == max(calm.values())}
        if len(best) > 1:
            best = {v: g for v, g in best.items() if host in g} or {min(best, key=lambda v: min(best[v])): None}
        value, = best
        if len(groups) == 1:
            assert check.alike
        else:
            finding = one(check, "gold", 1)
            assert finding.right == value
            assert finding.wrong == [slot for slot in slots if gold[slot] != value]


def test_the_rules_do_not_depend_on_the_order_of_the_games():
    rules = Rules(2)
    rules.note_trouble(3, 1, 100)
    for groups in ([[1, 3], [2, 4]], [[2, 4], [1, 3]]):
        assert rules.choose(groups, 200) == ([2, 4], "trouble")
    for groups in ([[1, 4], [2, 5]], [[2, 5], [1, 4]]):
        assert rules.choose(groups, 200) == ([2, 5], "host")
    for groups in ([[4], [1], [3]], [[1], [3], [4]]):
        assert rules.choose(groups, 200) == ([1], "host"), "a host that is in neither: the lowest"


def test_a_check_by_hand():
    check = Check(1, 120)
    check.reports = {1: Report.read(chk()), 2: Report.read(chk())}
    assert judge(check, [1, 2], Rules(1)) == [] and check.alike
