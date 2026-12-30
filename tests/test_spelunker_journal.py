"""What happened to each spelunker, on the frame it happened (dev105).

Room ZMAQ (dev104, 2-3): at 15:1800 the simulation server had spelunker 1 dead and both
players had it alive with one health, riding something. The check at 15:1680 had agreed.
None of the three logs had a line about what happened to that spelunker in between, or
on which frame. Every machine now says, on the frame it happens, when a spelunker's
health, layer, mount or held thing changes, and when it appears or is gone; lined up by
seq:offset, two logs show the first frame they part. Measurement only.

Run:  python -m pytest tests/test_spelunker_journal.py -q
"""

from __future__ import annotations

import pathlib

import lupa

PACK = pathlib.Path(__file__).resolve().parent.parent
INPUT_SYNC = (PACK / "src" / "inputSync.lua").read_text(encoding="utf-8").replace("\r\n", "\n")
NL = "\n"


def extract(text: str, start: str) -> str:
    assert start in text, f"{start!r} not found"
    i = text.index(start)
    return text[i:text.index(NL + "end" + NL, i) + len(NL + "end" + NL)]


ENV = """
module = {}
MASK = { FLOOR = 256, ACTIVEFLOOR = 128, MOUNT = 2 }
coopSlots = { 1, 2 }
goneSlots = {}
observer, seq, offset = false, 15, 1700
lines = {}
DesyncLog = {
    event = function(fmt, ...) lines[#lines + 1] = string.format(fmt, ...) end,
    entName = function(id) return ({ [4] = "FLOOR_GENERIC", [900] = "MOUNT_TURKEY", [410] = "ITEM_ROCK" })[id] or ("ID_" .. id) end,
}
Rollback = { resimulating = false }
local function spelunker(x, y, hp)
    return { x = x, y = y, health = hp, layer = 0, overlay = nil, holding_uid = -1,
        get_absolute_position = function(self) return { x = self.absx or self.x, y = self.absy or self.y } end }
end
players = { spelunker(12.0, 94.0, 1), spelunker(17.0, 94.05, 1) }
entities = { [55] = { type = { id = 410 } } }
function get_player(i) return players[i] end
function get_entity(uid) return entities[uid] end
function frame(n) for _ = 1, n or 1 do module.spelunkerJournal(); offset = offset + 1 end end
"""


def rt():
    r = lupa.LuaRuntime(unpack_returned_tuples=True)
    r.execute(ENV + extract(INPUT_SYNC, "local function pastCutoff(gone)")
              + "local journal = { seq = nil, last = {}, lines = 0 }\nmodule.JOURNAL_LINES = 120\n"
              + "local JOURNAL_NOT_RIDDEN = MASK.FLOOR | MASK.ACTIVEFLOOR\n"
              + extract(INPUT_SYNC, "local function journalType(id)")
              + extract(INPUT_SYNC, "function module.spelunkerJournal()"))
    return r


def said(r):
    return [str(v) for v in r.eval("lines").values()]


def test_nothing_is_said_while_nothing_changes():
    r = rt()
    r.execute("frame(50)")
    assert said(r) == [], "the first sight of a spelunker on a floor is remembered, not said"


def test_a_death_is_said_on_its_frame_with_where():
    r = rt()
    r.execute("frame(23); players[1].health = 0; players[1].x = 8.96; players[1].y = 92.49; frame(5)")
    assert said(r) == ["SPELUNKER p1 at 15:1723: health 1 -> 0 | at 8.96,92.49"]


def test_a_mount_and_a_held_thing_are_named():
    r = rt()
    r.execute("""
        frame(3)
        players[1].overlay = { type = { id = 900, search_flags = MASK.MOUNT } }
        players[1].absx = 12.22; players[1].absy = 94.35
        frame(1)
        players[2].holding_uid = 55
        frame(1)
        players[1].overlay = nil
        frame(1)
    """)
    assert said(r) == [
        "SPELUNKER p1 at 15:1703: riding nothing -> MOUNT_TURKEY | at 12.22,94.35",
        "SPELUNKER p2 at 15:1704: holding nothing -> ITEM_ROCK | at 17.00,94.05",
        "SPELUNKER p1 at 15:1705: riding MOUNT_TURKEY -> nothing | at 12.00,94.00",
    ]


def test_a_ledge_a_vine_or_a_ladder_is_not_ridden():
    """Room XPUI's server: 150 of its 171 lines were `riding nothing -> FLOOR_GENERIC`
    and the like, and a floor says only so many."""
    r = rt()
    r.execute("""
        frame(3)
        players[1].overlay = { type = { id = 4, search_flags = MASK.FLOOR } }
        players[1].absx = 12.22; players[1].absy = 94.35
        frame(2)
        players[1].health = 0       -- ...and where it is while it hangs there is where it is
        frame(1)
        players[1].overlay = { type = { id = 20, search_flags = MASK.ACTIVEFLOOR } }
        frame(1)
        players[1].overlay = nil
        frame(1)
    """)
    assert said(r) == ["SPELUNKER p1 at 15:1705: health 1 -> 0 | at 12.22,94.35"]


def test_a_layer_change_and_several_things_on_one_frame_are_one_line():
    r = rt()
    r.execute("frame(2); players[2].layer = 1; players[2].health = 3; frame(1)")
    assert said(r) == ["SPELUNKER p2 at 15:1702: health 1 -> 3, layer 0 -> 1 | at 17.00,94.05"]


def test_a_spelunker_gone_and_back_is_said():
    r = rt()
    r.execute("frame(2); kept = players[1]; players[1] = nil; frame(2); players[1] = kept; frame(1)")
    assert said(r) == [
        "SPELUNKER p1 at 15:1702: gone (no entity) | at 12.00,94.00",
        "SPELUNKER p1 at 15:1704: here again | at 12.00,94.00",
    ]


def test_a_replay_says_nothing_and_what_follows_is_against_the_frame_before_it():
    """A rollback plays frames again that were said the first time."""
    r = rt()
    r.execute("""
        frame(2)
        Rollback.resimulating = true
        players[1].health = 0; frame(3); players[1].health = 1
        Rollback.resimulating = false
        frame(2)
    """)
    assert said(r) == []


def test_a_new_floor_starts_over():
    r = rt()
    r.execute("frame(2); seq = 17; offset = 0; players[1].health = 4; frame(3)")
    assert said(r) == [], "another floor's health is not a change on this one"


def test_a_departed_player_past_the_cutoff_is_not_watched():
    r = rt()
    r.execute("frame(2); goneSlots[2] = { seq = 15, upto = 1701 }; players[2].health = 0; frame(3)")
    assert said(r) == []


def test_a_floor_says_no_more_than_its_share():
    r = rt()
    r.execute("module.JOURNAL_LINES = 3; frame(1); for i = 1, 10 do players[1].health = 10 + i; frame(1) end")
    lines = said(r)
    assert len(lines) == 3 and lines[-1].endswith("(the last said on this floor)")


def test_the_gate_keeps_it_every_simulated_frame():
    gate = extract(INPUT_SYNC, "local function preUpdate()")
    assert 'SafeCall("inputSync:spelunkerJournal", module.spelunkerJournal)' in gate
    assert gate.index("module.spelunkerJournal") < gate.index("module.sendChecksum()"), \
        "said before the frame's position check is taken"


def test_disappearance_arms_a_trace_once_even_past_the_log_limit():
    r = rt()
    r.execute("""
        marks = {}
        DesyncLog.traceDisappearance = function(i, s, f)
            marks[#marks+1] = string.format("%d %d:%d", i, s, f)
        end
        module.JOURNAL_LINES = 0
        players[1].health = 0; frame(2)
        players[1] = nil; frame(5)
        seq = 17; frame(2)
    """)
    assert list(r.eval("marks").values()) == ["1 15:1702"]


def test_a_restart_on_the_same_floor_does_not_invent_a_disappearance():
    r = rt()
    r.execute("""
        frame(3)
        coopSlots = { 1, 2 }; offset = 0
        players[1] = nil; frame(2)
    """)
    assert said(r) == []
