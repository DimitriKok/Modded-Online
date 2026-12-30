"""A few random evenings (tests/evenings.py): people who do whatever a player can do, at any moment, and then want to play together."""

from __future__ import annotations

import pytest

import evenings


@pytest.mark.parametrize("number", [*range(1, 13), 52200])
def test_in_the_end_they_play_together(number):
    """(52200 found a run that nobody was in: whoever asked for it had not been through a door of that public room's camp. Until dev133.)"""
    why, one = evenings.play(number)
    assert why is None, "\n".join([why, *(one.notes if one is not None else [])])
    assert one.longest[0] < 60_000, "nobody in the run played a frame for %.0f s from %.0f s on" % (one.longest[0] / 1000, one.longest[1] / 1000)


@pytest.mark.parametrize("number", range(1, 9))
def test_slow_machines_and_long_dropouts(number):
    """Machines that do not get to 60 frames a second, or play two at once, and lines that are gone for up to three quarters of a minute."""
    why, one = evenings.play(number, slow=True)
    assert why is None, "\n".join([why, *(one.notes if one is not None else [])])
    assert one.longest[0] < 60_000, "nobody in the run played a frame for %.0f s from %.0f s on" % (one.longest[0] / 1000, one.longest[1] / 1000)


@pytest.mark.parametrize("more_of, number, slow", [
    ("comings", 1, False), ("restarts", 1, False), ("server", 1, False), ("server", 2, True),
    ("troubles", 910107, True),  # (their floors differed for good: somebody left as the floor was loaded again. Until dev133.)
])
def test_more_of_one_kind_of_thing(more_of, number, slow):
    why, one = evenings.play(number, slow=slow, more_of=more_of)
    assert why is None, "\n".join([why, *(one.notes if one is not None else [])])
    assert one.longest[0] < 60_000, "nobody in the run played a frame for %.0f s from %.0f s on" % (one.longest[0] / 1000, one.longest[1] / 1000)


def test_the_kinds_have_only_what_there_is():
    """A misspelled one would do nothing, and that evening would be a quieter one than it says."""
    for kind, acts in evenings.MORE_OF.items():
        assert set(acts) <= set(evenings.ACTS), kind
