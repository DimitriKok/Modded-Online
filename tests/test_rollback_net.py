"""Phases 2 and 3 in the lockstep code (dev90): corrections from the simulation server,
and playing on with a guess at a peer's input. The rollback engine itself is in
test_rollback.py.

Phase 2 -- the server judges every player's position checksum against its own world
at the same frame (judgeServerPositions). A player who differs, unless the server is
the odd one out, is told exactly what its spelunkers were there (`fix`); the player
takes it through rollback (back to its checkpoint of that frame, the server's values
in, forward again), or resyncs the floor when it cannot be put right in place.

Phase 3 -- a player missing a peer's input plays on with a guess (their last input)
for up to `predict` frames; when the real input comes and differs, it goes back to
before the wrong guess and plays forward with it. Checksums of a guessed world wait
until every guess before them is confirmed. The end-to-end test at the bottom runs
the real gate and the real rollback on a fake engine, with a peer whose inputs arrive
late and change often, and checks the world comes out the same as plain lockstep's.

Run:  python -m pytest tests/test_rollback_net.py -q
"""

from __future__ import annotations

import pathlib
import re
import sys

import lupa
import pytest

PACK = pathlib.Path(__file__).resolve().parent.parent
INPUT_SYNC = (PACK / "src" / "inputSync.lua").read_text(encoding="utf-8").replace("\r\n", "\n")
EVENT_SYNC = (PACK / "src" / "eventSync.lua").read_text(encoding="utf-8").replace("\r\n", "\n")
NET_CORE = (PACK / "src" / "netCore.lua").read_text(encoding="utf-8").replace("\r\n", "\n")
DETERMINISM = (PACK / "src" / "determinism.lua").read_text(encoding="utf-8").replace("\r\n", "\n")
MOD_HOST = (PACK / "src" / "modHost.lua").read_text(encoding="utf-8").replace("\r\n", "\n")
ROLLBACK = (PACK / "src" / "rollback.lua").read_text(encoding="utf-8")
REVISION = int(re.search(r"^module\.REVISION = (\d+)$", ROLLBACK, re.M).group(1))

sys.path.insert(0, str(PACK / "tests"))
import test_transition_menu_sync as gate  # noqa: E402

NL = "\n"


def extract(text: str, start: str) -> str:
    assert start in text, f"{start!r} not found"
    i = text.index(start)
    return text[i:text.index(NL + "end" + NL, i) + len(NL + "end" + NL)]


def between(text: str, start: str, stop: str) -> str:
    assert start in text and stop in text, (start, stop)
    i = text.index(start)
    return text[i:text.index(stop, i)]


# whose word a game goes by, and which other games it gives to and takes from
JUDGE = "".join(extract(INPUT_SYNC, start) for start in (
    "local function serverSlot()", "function module.judgeSlot()", "function module.judgeName(slot)",
    "function module.refereed()", "function module.mate(slot)"))


def lua():
    return lupa.LuaRuntime(unpack_returned_tuples=True)


# ------------------------------------------------------------------ the record


PLAYERS_ENV = """
module = {}
coopSlots = { 1, 2 }
goneSlots = {}
observer, seq, offset = false, 3, 240
players = {
    { x = 12.3456789012345, y = 105.000000001, velocityx = 0.0625, velocityy = -0.1,
      health = 3, layer = 0, state = 1, move_state = 2, overlay = nil, holding_uid = -1,
      inventory = { bombs = 4, ropes = 2 } },
    { x = 20.5, y = 99.25, velocityx = 0.0, velocityy = 0.0, health = 4, layer = 1,
      state = 0, move_state = 0, overlay = { type = { id = 900 } }, holding_uid = 55,
      inventory = { bombs = 0, ropes = 1 } },
}
entities = { [55] = { type = { id = 410 } } }
function get_player(i) return players[i] end
function get_entity(uid) return entities[uid] end
"""


def record_rt():
    rt = lua()
    rt.execute(PLAYERS_ENV + extract(INPUT_SYNC, "local function pastCutoff(gone)")
               + extract(INPUT_SYNC, "local function exact(n)")
               + extract(INPUT_SYNC, "local function coreRecord()")
               + between(INPUT_SYNC, "local CORE_SETTABLE", "-- ------------------------------------------------- phase 3")
               + "coreRecordG = coreRecord")
    return rt


def test_the_record_is_exact():
    rt = record_rt()
    rt.execute("rec = coreRecordG()")
    assert rt.eval("rec['1'].x") == "%.17g" % 12.3456789012345
    assert rt.eval("tonumber(rec['1'].x) == players[1].x"), "a float survives the wire exactly"
    assert rt.eval("tonumber(rec['1'].y) == players[1].y")
    assert rt.eval("rec['1'].hp") == 3 and rt.eval("rec['1'].b") == 4
    assert rt.eval("rec['2'].ov") == 900 and rt.eval("rec['2'].ho") == 410
    assert rt.eval("rec['1'].n") == 1 and rt.eval("rec['2'].l") == 1


def test_a_missing_or_departed_spelunker():
    rt = record_rt()
    rt.execute("players[2] = nil; rec = coreRecordG()")
    assert rt.eval("rec['2'].none") == 1
    rt.execute("goneSlots[2] = { seq = 1, upto = 0 }; rec = coreRecordG()")
    assert rt.eval("rec['2']") is None, "past their cutoff: not a spelunker of the run"


def test_what_differs_and_whether_it_can_be_put_right():
    rt = record_rt()
    rt.execute("""
        mine = coreRecordG()
        theirs = coreRecordG()
        theirs['1'].x = '12.5'
        theirs['1'].hp = 2
        lines, structural = module.describeCore(mine, theirs)
    """)
    lines = list(rt.eval("lines").values())
    assert any("p1 x" in l and "12.5 on the server" in l for l in lines)
    assert any("p1 hp: 3 here, 2 on the server" in l for l in lines)
    assert rt.eval("structural") is None, "position and health are put right in place"
    rt.execute("theirs['2'].l = 0; lines, structural = module.describeCore(mine, theirs)")
    assert "p2 l differs" in rt.eval("structural")
    rt.execute("lines, structural = module.describeCore(nil, theirs)")
    assert "not in our record" in rt.eval("structural")


@pytest.mark.parametrize("body", ["l = 0", "none = 1", "ov = 15", "ho = 7"])
def test_a_body_that_differs_restarts_no_floor(body):
    """dev116: the living are put right in place whatever became of a body."""
    rt = record_rt()
    rt.execute(f"""
        players[2].health = 0
        mine, theirs = coreRecordG(), coreRecordG()
        theirs['1'].x = '12.5'
        theirs['2'].{body}
        lines, structural = module.describeCore(mine, theirs)
    """)
    assert rt.eval("structural") is None
    assert any(l.startswith("p2 ") for l in rt.eval("lines").values()), "it is still said"
    rt.execute("theirs['2'].hp = 1; lines, structural = module.describeCore(mine, theirs)")
    if body != "none = 1":
        assert "p2" in rt.eval("structural"), "dead here and alive there is no body on both sides"


def test_the_servers_values_are_put_in():
    rt = record_rt()
    rt.execute("""
        moved = {}
        players[1].set_position = function(self, x, y) moved[#moved + 1] = { x, y }; self.x, self.y = x, y end
        theirs = coreRecordG()
        theirs['1'].x, theirs['1'].y = '30.25', '101.5'
        theirs['1'].vx, theirs['1'].hp, theirs['1'].st, theirs['1'].b = '-0.5', 1, 7, 9
        module.applyCore(theirs)
    """)
    assert rt.eval("players[1].x") == 30.25 and rt.eval("players[1].y") == 101.5
    assert rt.eval("#moved") == 1, "set_position: a teleport, not a slide"
    assert rt.eval("players[1].velocityx") == -0.5
    assert rt.eval("players[1].health") == 1 and rt.eval("players[1].state") == 7
    assert rt.eval("players[1].inventory.bombs") == 9


# ------------------------------------------------------------------ the server sends corrections


MAJORITY = between(INPUT_SYNC, "-- ------------------------------------------------- the server against the players",
                   "-- -------------------------------------------------------------- world check")

FIX_ENV = """
module = {}
coopSlots = { 1, 2 }
goneSlots = {}
serverLink = { chk = {}, chkStreak = 0, MINORITY_STREAK = 3, digests = {}, modDiffers = {} }
out, fixes = {}, {}
EventSync = { runToken = 77, serverStepOut = function(why) out[#out + 1] = why end }
function SafeCall(_, fn, ...) return fn(...) end
DesyncLog = { event = function() end }
host = true
Network = { isWorldHost = function() return host end,
    sendWorld = function(m) if m.k == "fix" then fixes[#fixes + 1] = m end end }
"""


def fix_rt():
    rt = lua()
    rt.execute(FIX_ENV + "local module = module\n" + MAJORITY + """
function sample(s, f, a, b, mine)
    local at = serverChkAt(s, f)
    at.core = { ['1'] = { x = '1' }, ['2'] = { x = '2' } }
    if a ~= nil then at[1] = a end
    if b ~= nil then at[2] = b end
    at.mine = mine
    judgeServerPositions(s, f)
end
serverChkAtG = serverChkAt
judgeServerPositionsG = judgeServerPositions
""")
    return rt


def test_a_player_who_differs_from_the_others_and_the_server_is_corrected():
    rt = fix_rt()
    rt.execute("sample(3, 120, 111, 222, 111)")
    assert rt.eval("#fixes") == 1
    fix = rt.eval("fixes[1]")
    assert list(fix.to.values()) == [2] and (fix.s, fix.f, fix.r) == (3, 120, 77)
    assert fix.p["2"].x == "2", "the server's record, exactly"
    assert rt.eval("#out") == 0, "and the server does not step out"


def test_one_player_against_the_server_is_corrected_too():
    """The server is the reference; with one player there is no majority to ask."""
    rt = fix_rt()
    rt.execute("coopSlots = { 1 }; sample(3, 120, 333, nil, 111)")
    assert list(rt.eval("fixes[1].to").values()) == [1]


def test_players_all_differing_are_all_corrected():
    rt = fix_rt()
    rt.execute("coopSlots = { 1, 2, 3 }; serverChkAtG(3, 120)[3] = 9; sample(3, 120, 7, 8, 111)")
    assert list(rt.eval("fixes[1].to").values()) == [1, 2, 3]


def test_when_the_server_is_the_odd_one_out_nobody_is_corrected():
    rt = fix_rt()
    for k in (1, 2, 3):
        rt.execute(f"sample(3, {120 * k}, 111, 111, 222)")
    assert rt.eval("#fixes") == 0, "every player agrees: it is the server that is wrong"
    assert rt.eval("#out") == 1, "it steps out, as before"


def test_agreement_corrects_nobody():
    rt = fix_rt()
    rt.execute("sample(3, 120, 5, 5, 5)")
    assert rt.eval("#fixes") == 0


def test_a_departed_player_is_never_corrected():
    rt = fix_rt()
    rt.execute("coopSlots = { 1, 2, 3 }; goneSlots[3] = {}; serverChkAtG(3, 120)[3] = 1; sample(3, 120, 5, 6, 5)")
    assert list(rt.eval("fixes[1].to").values()) == [2]


def test_a_server_that_is_not_the_world_host_sends_none():
    rt = fix_rt()
    rt.execute("host = false; sample(3, 120, 111, 222, 111)")
    assert rt.eval("#fixes") == 0


def test_the_server_keeps_its_record_with_its_checksum():
    send = extract(INPUT_SYNC, "function module.sendChecksum()")
    observer = send[send.index("    if observer then"):send.index("        judgeServerPositions(seq, offset)")]
    assert "at.core = coreRecord()" in observer


# A floor a drill came back different on (dev104). Room JOSE, 2-4: both players' drill 14
# came back different alike; 480 frames later both disagreed with the server three checks
# in a row, and the server stepped out of the run in favour of the two worlds the drill
# had touched.


def suspect(rt, s, f, *slots):
    rt.execute(f"local at = serverChkAtG({s}, {f}); at.sus = at.sus or {{}}")
    for slot in slots:
        rt.execute(f"serverChkAtG({s}, {f}).sus[{slot}] = true")


def test_players_a_drill_came_back_different_on_do_not_outvote_the_server():
    rt = fix_rt()
    for k in (1, 2, 3, 4):
        suspect(rt, 3, 120 * k, 1, 2)
        rt.execute(f"sample(3, {120 * k}, 111, 111, 222)")
    assert rt.eval("#out") == 0, "the server stepped out in favour of worlds a drill touched"
    assert rt.eval("serverLink.chkStreak") == 0
    assert rt.eval("#fixes") == 4
    assert sorted(rt.eval("fixes[1].to").values()) == [1, 2], "both are told"


def test_one_of_two_is_enough_to_hold():
    rt = fix_rt()
    for k in (1, 2, 3):
        suspect(rt, 3, 120 * k, 2)
        rt.execute(f"sample(3, {120 * k}, 111, 111, 222)")
    assert rt.eval("#out") == 0 and rt.eval("#fixes") == 3


def test_two_untouched_players_still_outvote_the_server():
    rt = fix_rt()
    rt.execute("coopSlots = { 1, 2, 3 }")
    for k in (1, 2, 3):
        suspect(rt, 3, 120 * k, 3)
        rt.execute(f"serverChkAtG(3, {120 * k})[3] = 111; sample(3, {120 * k}, 111, 111, 222)")
    assert rt.eval("#out") == 1 and rt.eval("#fixes") == 0


def test_the_server_says_why_it_holds():
    rt = fix_rt()
    rt.execute("logged = {}; DesyncLog = { event = function(fmt, ...) logged[#logged + 1] = string.format(fmt, ...) end }")
    suspect(rt, 3, 120, 1, 2)
    rt.execute("sample(3, 120, 111, 111, 222)")
    lines = list(rt.eval("logged").values())
    assert any("but 2 of them had a drill come back different on this floor: the server holds" in l
               for l in lines), lines


def side_code() -> str:
    return (extract(INPUT_SYNC, "local function prngFold()") + extract(INPUT_SYNC, "local function checkDetail(players)")
        + extract(INPUT_SYNC, "local function detailText(d)")
            + extract(INPUT_SYNC, "function module.streamsText(mine, theirs)")
            + extract(INPUT_SYNC, "function module.describeServerSide(s, f, at)"))


def test_the_server_says_what_differed():
    """JOSE's step-out left three hashes and nothing else to go on."""
    rt = fix_rt()
    rt.execute("prng = nil; function get_local_state() return { time_level = 1200 } end")
    rt.execute(side_code())
    rt.execute("logged = {}; DesyncLog = { event = function(fmt, ...) logged[#logged + 1] = string.format(fmt, ...) end }")
    rt.execute("""
        local at = serverChkAtG(3, 120)
        at.mineDetail = { t = 1200, p = { { 1, 1000, 9600, 4, 0, 0 }, { 2, 2000, 9650, 4, 0, 0 } }, r = {} }
        at.detail = { [1] = { t = 1200, p = { { 1, 1000, 9600, 4, 0, 0 }, { 2, 2000, 9660, 4, 0, 0 } }, r = {} } }
        at.sus = { [1] = true, [2] = true }
        sample(3, 120, 111, 111, 222)
    """)
    lines = list(rt.eval("logged").values())
    side = [l for l in lines if "the server t=1200" in l]
    assert side, lines
    assert "p2 20.00,96.50" in side[0] and "slot 1 t=1200" in side[0] and "p2 20.00,96.60" in side[0]
    assert "a drill came back different on this floor at slot(s): 1,2" in side[0]


def test_the_server_keeps_its_readable_record_and_each_players():
    send = extract(INPUT_SYNC, "function module.sendChecksum()")
    observer = send[send.index("    if observer then"):send.index("        judgeServerPositions(seq, offset)")]
    assert "at.mineDetail = checkDetail(players)" in observer
    on = extract(INPUT_SYNC, "local function onChecksum(payload, originSlot)")
    assert "at.sus[originSlot] = payload.x == 1" in on
    assert "at.detail[originSlot] = { t = payload.t, p = payload.p, r = payload.r }" in on


def test_a_players_checksum_says_a_drill_came_back_different_here():
    report = extract(INPUT_SYNC, "function module.reportChecksum(s, f, hash, detail)")
    rt = lua()
    rt.execute("""
        module = {}; checksums = {}; sent = {}
        Network = { sendWorld = function(m) sent[#sent + 1] = m end }
        sus = false
        Rollback = { suspect = function() return sus end }
    """ + report)
    rt.execute("module.reportChecksum(3, 120, 5, { t = 1, p = {}, r = {} })")
    assert rt.eval("sent[1].x") is None
    rt.execute("sus = true; module.reportChecksum(3, 240, 5, { t = 1, p = {}, r = {} })")
    assert rt.eval("sent[2].x") == 1


# ------------------------------------------------------------------ a player takes them


ON_FIX_ENV = """
module = {}
active, observer, seq, offset = true, false, 3, 260
serverLink = { fixSeen = {}, fixes = 0 }
myCore = {}
coopSlots = { 1, 2 }
goneSlots = {}
Network = { slot = 2, hostSlot = function() return 5 end }
function inRoster(s) return s == 1 or s == 2 end
logged = {}
DesyncLog = { event = function(fmt, ...) logged[#logged + 1] = string.format(fmt, ...) end }
function SafeCall(_, fn, ...) return fn(...) end
regens = 0
EventSync = { runToken = 77, requestFloorRegen = function() regens = regens + 1 end,
    sameRun = function(r) return r == nil or r == 77 end }
enabled = true
requests = {}
Rollback = {
    correctionEnabled = function() return enabled, enabled and "ok" or "the self-test has not been run" end,
    request = function(r) requests[#requests + 1] = r end,
}
function get_player(i) return players[i] end
players = { { x = 1.0, y = 2.0, velocityx = 0, velocityy = 0, health = 4, inventory = { bombs = 1, ropes = 1 } } }
"""


def on_fix_rt():
    rt = lua()
    rt.execute(ON_FIX_ENV + JUDGE
               + between(INPUT_SYNC, "local CORE_SETTABLE", "-- ------------------------------------------------- phase 3")
               + extract(INPUT_SYNC, "function module.onFix(d, originSlot)")
               + "module.MAX_FIXES = 3\n")
    rt.execute("""
        myCore[240] = { ['2'] = { n = 2, x = '1.0', y = '2.0', vx = 0, vy = 0, hp = 4, l = 0, st = 0, ms = 0, ov = 0, ho = 0, b = 1, r = 1 } }
        function theirs(changes)
            local p = { ['2'] = { n = 2, x = '1.0', y = '2.0', vx = 0, vy = 0, hp = 4, l = 0, st = 0, ms = 0, ov = 0, ho = 0, b = 1, r = 1 } }
            for k, v in pairs(changes or {}) do p['2'][k] = v end
            return p
        end
        function fixMsg(f, changes, to, r) return { k = 'fix', s = 3, f = f, to = to or { 2 }, p = theirs(changes), r = r or 77 } end
    """)
    return rt


def test_a_correction_is_taken_through_rollback():
    rt = on_fix_rt()
    rt.execute("module.onFix(fixMsg(240, { x = '1.5' }), 5)")
    assert rt.eval("#requests") == 1
    req = rt.eval("requests[1]")
    assert (req.kind, req.fixAt, req.seq) == ("correct", 240, 3)
    assert any("CORRECTION from the server for 3:240" in l and "p2 x" in l
               for l in rt.eval("logged").values())


def test_a_correction_from_anyone_but_the_server_is_ignored():
    rt = on_fix_rt()
    rt.execute("module.onFix(fixMsg(240, { x = '1.5' }), 1)")
    assert rt.eval("#requests") == 0


def test_a_correction_for_someone_else_another_screen_or_another_run_is_ignored():
    rt = on_fix_rt()
    rt.execute("module.onFix(fixMsg(240, { x = '1.5' }, { 1 }), 5)")
    rt.execute("local m = fixMsg(240, { x = '1.5' }); m.s = 2; module.onFix(m, 5)")
    rt.execute("module.onFix(fixMsg(240, { x = '1.5' }, nil, 99), 5)")
    assert rt.eval("#requests") == 0


def test_one_correction_per_judged_frame():
    rt = on_fix_rt()
    rt.execute("module.onFix(fixMsg(240, { x = '1.5' }), 5); module.onFix(fixMsg(240, { x = '1.5' }), 5)")
    assert rt.eval("#requests") == 1


def test_without_rollback_a_correction_is_only_said():
    rt = on_fix_rt()
    rt.execute("enabled = false; module.onFix(fixMsg(240, { x = '1.5' }), 5)")
    assert rt.eval("#requests") == 0 and rt.eval("regens") == 0
    assert any("not taken: the self-test has not been run" in l for l in rt.eval("logged").values())


def test_on_a_floor_a_drill_came_back_different_on_a_correction_resyncs_it():
    rt = on_fix_rt()
    rt.execute("""
        enabled = false; sus = true; cleared = 0
        Rollback.suspect = function() return sus end
        Rollback.clearSuspect = function() cleared = cleared + 1; sus = false end
        module.onFix(fixMsg(240, { y = '2.1' }), 5)
    """)
    assert rt.eval("regens") == 1 and rt.eval("#requests") == 0 and rt.eval("cleared") == 1
    lines = list(rt.eval("logged").values())
    assert any("CORRECTION from the server for 3:240" in l for l in lines), "what differed is still said"
    assert any("resyncing the floor from the server's" in l for l in lines), lines
    rt.execute("myCore[360] = myCore[240]; module.onFix(fixMsg(360, { y = '2.1' }), 5)")
    assert rt.eval("regens") == 1, "once: the floor is the room's again"


def test_what_cannot_be_put_right_in_place_resyncs_the_floor():
    rt = on_fix_rt()
    rt.execute("module.onFix(fixMsg(240, { l = 1 }), 5)")
    assert rt.eval("#requests") == 0 and rt.eval("regens") == 1


def test_a_floor_that_keeps_needing_corrections_is_resynced():
    rt = on_fix_rt()
    for f in (240, 360, 480, 600):
        rt.execute(f"myCore[{f}] = myCore[240]; module.onFix(fixMsg({f}, {{ x = '1.5' }}), 5)")
    assert rt.eval("#requests") == 3 and rt.eval("regens") == 1


def test_a_spelunker_gone_once_corrected_resyncs_the_floor():
    """Room MHFA: the second correction on 2-2 put spelunker 1 where it stood on the
    server, and on this machine it was gone ten frames later."""
    rt = on_fix_rt()
    rt.execute("players[2] = players[1]")  # coop 2 is this machine's, and there
    rt.execute("module.onFix(fixMsg(240, { y = '7.0' }), 5); requests[1].after(true)")
    assert rt.eval("regens") == 0, "a correction that held resynced the floor"
    rt.execute("myCore[360] = myCore[240]; module.onFix(fixMsg(360, { y = '7.0' }), 5)")
    rt.execute("players[2] = nil; requests[2].after(true)")
    assert rt.eval("regens") == 1
    assert any("spelunker 2, which the server has, is gone from this world once corrected" in l
               for l in rt.eval("logged").values())


def test_a_body_gone_once_corrected_is_no_reason_to():
    rt = on_fix_rt()
    rt.execute("""
        players[2] = nil
        local m = fixMsg(240, { y = '7.0' })
        m.p['2'].hp, myCore[240]['2'].hp = 0, 0
        module.onFix(m, 5)
        requests[1].after(true)
    """)
    assert rt.eval("regens") == 0


def test_one_the_server_does_not_have_either_is_no_reason_to():
    rt = on_fix_rt()
    rt.execute("""
        local m = fixMsg(240, { y = '7.0' })
        m.p['2'] = { n = 2, none = 1 }
        myCore[240]['2'].hp = 3
        module.onFix(m, 5)
    """)
    # structural (there here, not on the server): resynced by the older rule, once
    assert rt.eval("regens") == 1 and rt.eval("#requests") == 0


def test_a_replay_that_failed_is_left_to_the_failure():
    rt = on_fix_rt()
    rt.execute("module.onFix(fixMsg(240, { y = '7.0' }), 5); requests[1].after(false)")
    assert rt.eval("regens") == 0


def test_a_correction_that_cannot_be_made_resyncs_the_floor():
    rt = on_fix_rt()
    rt.execute("module.onFix(fixMsg(240, { x = '1.5' }), 5); requests[1].failed('no checkpoint')")
    assert rt.eval("regens") == 1


def test_the_fix_puts_the_servers_values_in():
    rt = on_fix_rt()
    rt.execute("""
        function module.applyCore(p) applied = p end
        module.onFix(fixMsg(240, { x = '1.5' }), 5)
        requests[1].fix()
    """)
    assert rt.eval("applied['2'].x") == "1.5"


def test_the_world_channel_hands_fix_to_it():
    dispatch = extract(INPUT_SYNC, "local function onWorldMsg(slot, data)")
    assert 'elseif data.k == "fix" then' in dispatch and "module.onFix" in dispatch


# ------------------------------------------------------------------ phase 3: guessing


GUESS_ENV = """
module = {}
SCREEN = { LEVEL = 12, TRANSITION = 13 }
observer, seq, offset = false, 3, 50
engagedScreen = SCREEN.LEVEL
menuSyncOn, modUiPauseWas = false, false
coopSlots = { 1, 2 }
goneSlots = {}
serverLink = { guessBlocked = false }
inputBuf = { [1] = { [3] = {} }, [2] = { [3] = {} } }
predictBuf, deferredChecks = {}, {}
remoteLastSeq, remoteLastRxMs, remoteHeldMs = {}, {}, {}
module.rxCount = 0
function get_ms() return 0 end
Network = { slot = 1 }
frames, goBack = 4, true
requests = {}
Rollback = {
    predictionFrames = function() return frames end,
    canGoBackTo = function() return goBack end,
    request = function(r) requests[#requests + 1] = r end,
}
regens = 0
EventSync = { requestFloorRegen = function() regens = regens + 1 end }
function SafeCall(_, fn, ...) return fn(...) end
errors = {}
function errorf(fmt, ...) errors[#errors + 1] = string.format(fmt, ...) end
"""


def guess_rt():
    rt = lua()
    rt.execute(GUESS_ENV
               + extract(INPUT_SYNC, "local function lastKnownInput(netSlot, at)")
               + extract(INPUT_SYNC, "local function firstGuess(netSlot)")
               + extract(INPUT_SYNC, "local function anyGuessBefore(at)")
               + extract(INPUT_SYNC, "function module.firstGuessedFrame()")
               + extract(INPUT_SYNC, "local function canGuess(netSlot)")
               + extract(INPUT_SYNC, "local function guessInput(netSlot)")
               + extract(INPUT_SYNC, "local function inputAt(netSlot)")
               + extract(INPUT_SYNC, "function module.guessing()")
               + extract(INPUT_SYNC, "function module.stopGuessing()")
               + extract(INPUT_SYNC, "function module.forgetGuessesFrom(from)")
               + extract(INPUT_SYNC, "function module.guessWasWrong(at)")
               + extract(INPUT_SYNC, "function module.acceptInputs(netSlot, s, base, frames)")
               + extract(INPUT_SYNC, "local function onRemoteInputs(netSlot, data)")
               + """
canGuessG, guessInputG, inputAtG, anyGuessBeforeG = canGuess, guessInput, inputAt, anyGuessBefore
onRemoteInputsG = onRemoteInputs
""")
    return rt


def test_a_missing_input_is_guessed_as_the_last_one_they_sent():
    rt = guess_rt()
    rt.execute("inputBuf[2][3][47] = 9; inputBuf[2][3][48] = 5")
    assert rt.eval("canGuessG(2)") is True
    rt.execute("guessInputG(2)")
    assert rt.eval("predictBuf[2][50]") == 5
    assert rt.eval("inputAtG(2)") == 5
    assert rt.eval("module.guessing()") is True
    assert rt.eval("module.firstGuessedFrame()") == 50


def test_never_our_own_input_never_for_the_server():
    rt = guess_rt()
    assert rt.eval("canGuessG(1)") is False
    rt.execute("observer = true")
    assert rt.eval("canGuessG(2)") is False


@pytest.mark.parametrize("setup", [
    "frames = 0",
    "engagedScreen = SCREEN.TRANSITION",
    "menuSyncOn = true",
    "modUiPauseWas = true",
    "goneSlots[2] = { seq = 3, upto = 60 }",
    "goBack = false",
    "serverLink.guessBlocked = true",
    "Rollback = nil",
])
def test_when_not_to_guess(setup):
    rt = guess_rt()
    rt.execute(setup)
    assert rt.eval("canGuessG(2)") is False


def test_no_further_ahead_than_prediction_allows():
    rt = guess_rt()
    for f in range(50, 54):
        rt.execute(f"offset = {f}")
        assert rt.eval("canGuessG(2)") is True
        rt.execute("guessInputG(2)")
    rt.execute("offset = 54")
    assert rt.eval("canGuessG(2)") is False, "four frames on a guess is as far as predict=4 goes"


def test_a_right_guess_is_confirmed_quietly():
    rt = guess_rt()
    rt.execute("inputBuf[2][3][49] = 1; guessInputG(2)")
    rt.execute("onRemoteInputsG(2, { s = 3, f = 49, i = { 1, 1 } })")
    assert rt.eval("predictBuf[2][50]") is None
    assert rt.eval("#requests") == 0


def test_a_wrong_guess_asks_to_go_back_to_its_frame():
    rt = guess_rt()
    rt.execute("inputBuf[2][3][49] = 1")
    for f in (50, 51, 52):
        rt.execute(f"offset = {f}; guessInputG(2)")
    rt.execute("onRemoteInputsG(2, { s = 3, f = 50, i = { 1, 4, 4 } })")
    assert rt.eval("#requests") == 1
    req = rt.eval("requests[1]")
    assert (req.kind, req.at, req.seq) == ("predict", 51, 3), "the first wrong one"
    assert rt.eval("next(predictBuf[2])") is None, "all three confirmed"
    assert rt.eval("inputBuf[2][3][51]") == 4


def test_another_screens_input_is_no_answer_to_a_guess():
    rt = guess_rt()
    rt.execute("guessInputG(2); onRemoteInputsG(2, { s = 2, f = 50, i = { 7 } })")
    assert rt.eval("predictBuf[2][50]") is not None and rt.eval("#requests") == 0


def test_a_wrong_guess_that_cannot_be_undone_resyncs_and_stops_guessing():
    rt = guess_rt()
    rt.execute("guessInputG(2); onRemoteInputsG(2, { s = 3, f = 50, i = { 7 } }); requests[1].failed('no checkpoint')")
    assert rt.eval("regens") == 1 and rt.eval("serverLink.guessBlocked") is True


def test_going_back_forgets_the_guesses_after_it():
    rt = guess_rt()
    for f in (50, 51, 52):
        rt.execute(f"offset = {f}; guessInputG(2)")
    rt.execute("deferredChecks['3:52'] = { s = 3, f = 52 }; deferredChecks['3:50'] = { s = 3, f = 50 }")
    rt.execute("module.forgetGuessesFrom(51)")
    assert rt.eval("predictBuf[2][50]") is not None and rt.eval("predictBuf[2][51]") is None
    assert rt.eval("deferredChecks['3:52']") is None and rt.eval("deferredChecks['3:50']") is not None


# ------------------------------------------------------------------ checksums wait for the guesses


def chk_rt():
    import test_checksum_detail as chk
    rt = chk.runtime()
    rt.execute("Rollback = nil")
    return rt, chk


def test_a_checksum_taken_on_a_guess_waits():
    rt, chk = chk_rt()
    rt.execute("predictBuf[2] = { [2700] = 1 }")
    rt.eval("module.sendChecksum")()
    assert rt.eval("#wire") == 0, "a guessed world is not one to show anybody"
    assert rt.eval("deferredChecks['23:2760'] ~= nil")
    rt.execute("predictBuf[2] = {}; module.flushDeferredChecks()")
    assert rt.eval("#wire") == 1 and rt.eval("wire[1].f") == 2760
    assert rt.eval("next(deferredChecks)") is None


def test_a_checksum_of_a_replay_waits_too():
    rt, _ = chk_rt()
    rt.execute("Rollback = { resimulating = true }")
    rt.eval("module.sendChecksum")()
    assert rt.eval("#wire") == 0
    rt.execute("Rollback.resimulating = false; module.flushDeferredChecks()")
    assert rt.eval("#wire") == 1


def test_one_from_another_screen_is_dropped():
    rt, _ = chk_rt()
    rt.execute("deferredChecks['2:120'] = { s = 2, f = 120, hash = 1, detail = {} }; module.flushDeferredChecks()")
    assert rt.eval("#wire") == 0 and rt.eval("next(deferredChecks)") is None


def test_the_gate_hands_the_held_ones_on():
    pre = extract(INPUT_SYNC, "local function preUpdate()")
    assert "module.flushDeferredChecks" in pre and "if not replaying and next(deferredChecks) ~= nil then" in pre


# ------------------------------------------------------------------ what each module keeps


STATE_ENV = """
module = {}
SCREEN = { LEVEL = 12, TRANSITION = 13 }
active, engaged, engagedScreen = true, true, SCREEN.LEVEL
menuSyncOn, modUiPauseWas, awaitLoadBoundary = false, false, false
seq, offset = 3, 77
droppedKit, hiddenSlots = { [2] = true }, { [2] = true }
"""


def state_rt():
    rt = lua()
    rt.execute(STATE_ENV + extract(INPUT_SYNC, "function module.rollbackState()")
               + extract(INPUT_SYNC, "function module.setRollbackState(st)")
               + extract(INPUT_SYNC, "function module.rollbackVeto()"))
    return rt


def test_the_gate_keeps_its_frame_and_what_it_did_to_departed_spelunkers():
    rt = state_rt()
    rt.execute("s = module.rollbackState(); offset = 99; droppedKit = {}; hiddenSlots = {}; heldNow = true")
    rt.execute("module.setRollbackState(s)")
    assert rt.eval("offset") == 77
    assert rt.eval("droppedKit[2]") is True and rt.eval("hiddenSlots[2]") is True
    assert rt.eval("heldNow") is False, "no save is made of a frame that is held, but a correction can come in one (dev138)"
    rt.execute("s.seq = 2; offset = 5; module.setRollbackState(s)")
    assert rt.eval("offset") == 5, "never another screen's"


@pytest.mark.parametrize("setup, why", [
    ("engaged = false", "not engaged"),
    ("engagedScreen = SCREEN.TRANSITION", "not on a level"),
    ("menuSyncOn = true", "menu"),
    ("awaitLoadBoundary = true", "warp"),
])
def test_the_gate_says_when_a_frame_cannot_be_kept(setup, why):
    rt = state_rt()
    assert rt.eval("module.rollbackVeto()") is None
    rt.execute(setup)
    assert why in rt.eval("module.rollbackVeto()")


def test_event_sync_keeps_the_layer_doors_state():
    rt = lua()
    rt.execute("""
        module = {}
        doorHeldLast = { [1] = true }
        pendingLayerTravel = { [301] = { at = 900, drop = false } }
        layerCooldown = { [301] = 930 }
    """ + extract(EVENT_SYNC, "function module.rollbackState()")
        + extract(EVENT_SYNC, "function module.setRollbackState(s)")
        + extract(EVENT_SYNC, "function module.rollbackVeto()"))
    assert "layer travel" in rt.eval("module.rollbackVeto()")
    rt.execute("s = module.rollbackState(); pendingLayerTravel[301].at = 1; doorHeldLast = {}; layerCooldown = {}")
    assert rt.eval("s.pending[301].at") == 900, "a copy, not the live table"
    rt.execute("module.setRollbackState(s)")
    assert rt.eval("pendingLayerTravel[301].at") == 900 and rt.eval("doorHeldLast[1]") is True
    assert rt.eval("layerCooldown[301]") == 930
    rt.execute("pendingLayerTravel = {}")
    assert rt.eval("module.rollbackVeto()") is None


def test_a_hosted_mods_clock_goes_back_with_the_load():
    rt = lua()
    rt.execute("module = {}\n" + extract(DETERMINISM, "function module.newClock()") + """
        t = 100
        function get_local_state() return { time_total = t } end
        c = module.newClock()
        before = c.frame()
        kept = c.state()
        t = 160; c.sample(); mid = c.frame()
        t = 100   -- a load puts time_total back
        c.setState(kept)
        c.sample(); after = c.frame()
    """)
    assert rt.eval("mid") == rt.eval("before") + 60
    assert rt.eval("after") == rt.eval("before"), (
        "without its state the clock takes the load for a restart and jumps forward"
    )


def test_mod_host_keeps_every_hosted_mods_clock():
    rt = lua()
    rt.execute("""
        module = { controls = {} }
        function module.hostedPacks() return { "a", "b" } end
        clocks = { a = 1, b = 2 }
        for _, p in ipairs({ "a", "b" }) do
            module.controls[p] = { clockState = function() return { base = clocks[p] } end,
                setClockState = function(s) clocks[p] = s.base end }
        end
    """ + between(MOD_HOST, "function module.rollbackCapture()", "ModHost = module"))
    rt.execute("kept = module.rollbackCapture(); clocks.a, clocks.b = 9, 9; module.rollbackRestore(kept)")
    assert rt.eval("clocks.a") == 1 and rt.eval("clocks.b") == 2


def test_nothing_is_sent_from_inside_a_replay():
    rt = lua()
    rt.execute("module = {}\nsent = 0\nfunction sendToServer() sent = sent + 1 end\n"
               "function module.isActive() return true end\npendingOut, nextCseq = {}, 1\n"
               + between(NET_CORE, "local function replaying()", "--- @param data table")
               if "--- @param data table" in NET_CORE[NET_CORE.index("local function replaying()"):] else "")
    body = NET_CORE[NET_CORE.index("local function replaying()"):]
    for fn in ("function module.sendWorld(data)", "function module.sendEvent(kind, payload)",
               "function module.sendState(data)"):
        assert "or replaying() then" in extract(body, fn), fn


# ------------------------------------------------------------------ end to end


E2E_ENGINE = r"""
ON = { PRE_UPDATE = 1, POST_UPDATE = 2, GAMEFRAME = 3, BLOCKED_UPDATE = 4 }
cbs = { {}, {}, {}, {} }
function set_callback(fn, ev) table.insert(cbs[ev], fn) return #cbs[ev] end
function PackPath(rest) return DIR .. "/" .. rest end
clock = 0
function get_ms() return clock end
st.screen, st.screen_next, engagedScreen = SCREEN.LEVEL, SCREEN.LEVEL, SCREEN.LEVEL
st.time_level, st.time_total = 0, 0
world = { { x = 0.0, vx = 0.0 }, { x = 5.0, vx = 0.0 } }
function step()
    for i = 1, 2 do
        local input = slots[i].buttons_gameplay & 0x7FFF
        local e = world[i]
        if input & 1 ~= 0 then e.vx = e.vx + 0.125 end
        if input & 2 ~= 0 then e.vx = e.vx - 0.125 end
        e.vx = e.vx * 0.75
        e.x = e.x + e.vx + (world[3 - i].x - e.x) * 0.01   -- they pull on each other
    end
    st.time_level = st.time_level + 1
    st.time_total = st.time_total + 1
end
local function copy(v)
    if type(v) ~= "table" then return v end
    local out = {}
    for k, x in pairs(v) do out[k] = copy(x) end
    return out
end
local function snap() return { world = copy(world), tl = st.time_level, tt = st.time_total } end
local function put(s) world = copy(s.world); st.time_level, st.time_total = s.tl, s.tt end
saveSlots = {}
function save_state(i) saveSlots[i] = snap() end
function load_state(i) put(saveSlots[i]) end
SaveState = { new = function()
    local h = { data = snap() }
    function h:save() h.data = snap() end
    function h:load() put(h.data) end
    return h
end }
heldNow = false
devicePad = function(target) return 0 end
function update()
    -- the device, then the gate: our own input for `offset + INPUT_DELAY` is read here
    slots[1].buttons_gameplay = devicePad(offset + INPUT_DELAY)
    local held = preUpdateG() == true
    heldNow = held
    if held then
        for _, fn in ipairs(cbs[ON.BLOCKED_UPDATE]) do fn() end
        return
    end
    step()
    for _, fn in ipairs(cbs[ON.GAMEFRAME]) do fn() end
    for _, fn in ipairs(cbs[ON.POST_UPDATE]) do fn() end
end
update_state = update
Network.isInRun = function() return true end
Network.isServer = function() return false end
Network.isActive = function() return true end
Network.modSignature = function() return "m" end
Network.slot = 1
EventSync = { runToken = 77, requestFloorRegen = function() regens = (regens or 0) + 1 end }
module.hasStarted = function() return true end
module.position = function() return seq, offset end
module.heldFrame = function() return heldNow end
module.CHECK_EVERY = 120
remoteLastSeq, remoteLastRxMs, remoteHeldMs = {}, {}, {}
module.rxCount = 0
function DesyncLog_event() end
"""


def e2e(tmp_path, predict: int, flag: str | None = None):
    """One machine (slot 1): the real gate, with what phase 3 adds to it, in one chunk so
    its helpers are the locals the gate really closes over; a fake engine; and, with
    prediction on (or another `flag` for mo_rollback.on), the real rollback."""
    if predict > 0 and flag is None:
        flag = f"predict={predict}\nevery=1\ncorrect=0"
    if flag is not None:
        (tmp_path / "mo_rollback.on").write_text(flag, encoding="utf-8")
        (tmp_path / "mo_rollback_verdict.txt").write_text(
            f"PASS\nmods=m\nrollback={REVISION}\nversion=2.0.0-test\n", encoding="utf-8")
    rt = lupa.LuaRuntime(unpack_returned_tuples=True)
    rt.globals().DIR = str(tmp_path)
    rt.execute(gate.ENV % {"hold": gate.HOLD, "delay": gate.INPUT_DELAY, "seq": gate.SEQ, "slot": 1})
    rt.execute("hiddenSlots, remoteLastSeq, remoteLastRxMs, remoteHeldMs = {}, {}, {}, {}")
    rt.execute(gate.CHUNK
               + extract(INPUT_SYNC, "function module.predictionNeeded()")
               + extract(INPUT_SYNC, "function module.acceptInputs(netSlot, s, base, frames)")
               + extract(INPUT_SYNC, "local function onRemoteInputs(netSlot, data)")
               + extract(INPUT_SYNC, "function module.rollbackState()")
               + extract(INPUT_SYNC, "function module.setRollbackState(st)")
               + extract(INPUT_SYNC, "function module.rollbackVeto()")
               + extract(INPUT_SYNC, "function module.firstGuessedFrame()")
               + extract(INPUT_SYNC, "function module.guessing()")
               + extract(INPUT_SYNC, "function module.stopGuessing()")
               + extract(INPUT_SYNC, "function module.forgetGuessesFrom(from)")
               + extract(INPUT_SYNC, "function module.guessWasWrong(at)")
               + "onRemoteInputsG = onRemoteInputs\n")
    rt.execute(E2E_ENGINE)
    rt.execute("InputSync = module")
    if flag is not None:
        rt.execute('meta = { version = "2.0.0-test" }')
        rt.execute(ROLLBACK)
    return rt


FIRST = 8  # frames 0..INPUT_DELAY-1 are neutral for everyone (the gate's pre-fill)


def peer(f: int) -> int:
    """Their input: it changes often, so a guess that repeats the last one is often wrong."""
    if f < FIRST:
        return 0
    return 1 if f % 11 < 4 else (2 if f % 11 < 7 else (3 if f % 13 == 0 else 0))


def mine(f: int) -> int:
    return 2 if f % 17 < 5 else (1 if f % 17 < 9 else 0)


def lag(render: int) -> int:
    """How far behind their input is: in turns, 11 frames (4 past the 7-frame input
    delay, so frames are played on a guess -- prediction allows 4) and 2."""
    return 11 if (render // 25) % 2 == 0 else 2


def drive(rt, renders: int, delayed: bool):
    rt.globals().pad = mine
    rt.execute("devicePad = function(target) return pad(target) end")
    delay = int(rt.eval("INPUT_DELAY"))
    sent = 0
    for render in range(renders):
        rt.execute("update()")
        # their input for frames up to what they have recorded by now, reaching us late
        horizon = render + delay - (lag(render) if delayed else -1)
        while sent <= horizon:
            rt.eval("onRemoteInputsG")(2, rt.eval(f"{{ s = {gate.SEQ}, f = {sent}, i = {{ {peer(sent)} }} }}"))
            sent += 1


def world(rt):
    return [(rt.eval(f"world[{i}].x"), rt.eval(f"world[{i}].vx")) for i in (1, 2)]


def run_to(rt, target: int, renders: int = 5000):
    """Play on, every input already here, until the gate is at `target`."""
    delay = int(rt.eval("INPUT_DELAY"))
    for f in range(target + delay + 2):
        rt.eval("onRemoteInputsG")(2, rt.eval(f"{{ s = {gate.SEQ}, f = {f}, i = {{ {peer(f)} }} }}"))
    for _ in range(renders):
        if int(rt.eval("offset")) >= target:
            break
        rt.execute("update()")
    return int(rt.eval("offset"))


def test_prediction_reaches_the_world_lockstep_does(tmp_path):
    guessing = e2e(tmp_path / "a" if (tmp_path / "a").mkdir() is None else tmp_path, predict=4)
    drive(guessing, 300, delayed=True)
    replays = int(guessing.eval("Rollback.stats.replays"))
    assert replays > 0, "the peer's input changed under the guesses: some were wrong"
    reached = run_to(guessing, int(guessing.eval("offset")) + 1)
    lockstep = e2e(tmp_path / "b" if (tmp_path / "b").mkdir() is None else tmp_path, predict=0)
    drive(lockstep, 300, delayed=False)
    assert run_to(lockstep, reached) == reached
    assert world(guessing) == world(lockstep), "a guess, wrong or right, must come out as lockstep"
    assert guessing.eval("Rollback.stats.failed") == 0
    assert guessing.eval("regens") is None


def test_prediction_plays_on_where_lockstep_waits(tmp_path):
    guessing = e2e(tmp_path / "a" if (tmp_path / "a").mkdir() is None else tmp_path, predict=4)
    stalled = e2e(tmp_path / "b" if (tmp_path / "b").mkdir() is None else tmp_path, predict=0)
    drive(guessing, 200, delayed=True)
    drive(stalled, 200, delayed=True)
    assert int(guessing.eval("offset")) > int(stalled.eval("offset")), (
        "the guesses filled the frames lockstep spent waiting"
    )


def test_a_frame_held_back_is_not_guessed(tmp_path):
    # The gate guessed a missing input before it knew the frame would go ahead. Held
    # back after that (here: the simulation server far behind), the frame kept a guess
    # it was never played on, and the real input, when it came, read as a wrong guess:
    # a replay for nothing, or a floor resync for nothing if the replay was refused.
    rt = e2e(tmp_path, predict=4)
    for f in range(29):  # the peer's inputs up to 28, and not 29
        rt.eval("onRemoteInputsG")(2, rt.eval(f"{{ s = {gate.SEQ}, f = {f}, i = {{ {peer(f)} }} }}"))
    for _ in range(200):
        if int(rt.eval("offset")) >= 29:
            break
        rt.execute("update()")
    assert int(rt.eval("offset")) == 29
    assert rt.eval("inputBuf[2][%d][29] == nil" % gate.SEQ), "their input for 29 is not here"
    rt.execute("module.serverLag = function() return 200 end")  # past LAG_HOLD: hold
    for _ in range(5):
        rt.execute("update()")
    assert int(rt.eval("offset")) == 29, "the server's lag holds the frame"
    assert rt.eval("predictBuf[2] == nil or predictBuf[2][29] == nil"), "no guess for a frame held"
    assert peer(28) != 1
    rt.eval("onRemoteInputsG")(2, rt.eval(f"{{ s = {gate.SEQ}, f = 29, i = {{ 1 }} }}"))
    assert rt.eval("Rollback.pendingCount()") == 0, "an input for a frame not yet played is no wrong guess"
    rt.execute("module.serverLag = function() return nil end; update()")
    assert int(rt.eval("offset")) == 30
    assert rt.eval("Rollback.stats.replays") == 0 and rt.eval("regens") is None



def test_a_drill_in_a_room_comes_out_where_lockstep_is(tmp_path):
    """drill=1: every second, back to the latest checkpoint and forward again, through the
    real gate, which a load puts back to that frame. It has to come out on the world and
    the frame plain lockstep is on."""
    drilled = e2e(tmp_path / "a" if (tmp_path / "a").mkdir() is None else tmp_path, predict=0,
                  flag="drill=1\ncorrect=1")
    plain = e2e(tmp_path / "b" if (tmp_path / "b").mkdir() is None else tmp_path, predict=0)
    for rt in (drilled, plain):
        assert run_to(rt, 500) == 500
    assert int(drilled.eval("Rollback.stats.replays")) >= 2
    assert drilled.eval("Rollback.stats.failed") == 0
    assert world(drilled) == world(plain), "a rollback that should change nothing changed nothing"
    assert drilled.eval("regens") is None


def test_no_position_correction_into_a_different_floor():
    # BSKU's first two corrections were just coordinates on the wrong map.
    # Replay the same situation with a current PASS.
    rt = on_fix_rt()
    rt.execute("""
        seq = 1; floorMismatchSeq = 1
        local fix = fixMsg(240, { x = '10.646', y = '118.05' })
        fix.s = 1
        module.onFix(fix, 5)
        module.onFix(fix, 5)
    """)
    assert rt.eval("#requests") == 0 and rt.eval("regens") == 1
    assert any("generated differently" in line for line in rt.eval("logged").values())
    rt.execute("seq = 3; myCore[360] = myCore[240]; module.onFix(fixMsg(360, { x = '1.5' }), 5)")
    assert rt.eval("#requests") == 1, "a different floor's mismatch blocked this correction"


def test_no_regen_from_a_floor_mismatch_with_rollback_off():
    rt = on_fix_rt()
    rt.execute("enabled = false; floorMismatchSeq = seq; module.onFix(fixMsg(240, { x = '1.5' }), 5)")
    assert rt.eval("#requests") == rt.eval("regens") == 0


# SWTL: ordinary play must work even after rollback rejects a replay. Exercise
# the wire, not just the comparison on the server. The relay forwards chk/fix.
def recovery_server():
    rt = fix_rt()
    rt.execute(extract(INPUT_SYNC, "local function onChecksum(payload, originSlot)") + """
        serverChkAt, judgeServerPositions = serverChkAtG, judgeServerPositionsG
        observer, Network.slot, module.CHECK_EVERY = true, 5, 120
        function inRoster(slot) return coopSlots[slot] ~= nil end
        function EventSync.sameRun(r) return r == nil or r == 77 end
        function receive(f, slot, hash, opt, token, suspect)
            onChecksum({s=3, f=f, h=hash, auto=opt, rt=token, x=suspect}, slot)
        end
        function check(f, opt, token, h, suspect)
            receive(f, 1, 11, 1, 77, suspect)
            receive(f, 2, h or 12, opt, token)
            sample(3, f, nil, nil, 11)
        end
    """)
    return rt


def test_recovery_requires_three_consecutive_confirmed_outliers():
    rt = recovery_server()
    rt.execute("for f=120,360,120 do check(f,1,77) end")
    assert rt.eval("#fixes") == 3
    assert rt.eval("fixes[1].auto == nil and fixes[2].auto == nil")
    assert rt.eval("fixes[3].auto") == 1
    assert list(rt.eval("fixes[3].to").values()) == [2]


def test_server_waits_for_every_player_even_after_the_first_two_disagree():
    rt = recovery_server()
    rt.execute("""
        coopSlots[3] = 3
        for f=120,360,120 do
            check(f,1,77)
            assert(#fixes == f//120 - 1, 'judged while slot 3 was missing')
            receive(f,3,11,1,77)
        end
    """)
    assert rt.eval("fixes[3].auto") == 1


def test_no_recovery_with_a_gap_an_opt_out_or_uncertain_reference():
    for middle in ("", "check(240,0,77)", "check(240,1,76)", "check(240,1,nil)",
                   "check(240,1,77,11)", "check(240,1,77,12,1)",
                   "receive(240,1,10,1,77); receive(240,2,12,1,77); sample(3,240,nil,nil,11)"):
        rt = recovery_server()
        rt.execute("check(120,1,77); " + middle + "; check(360,1,77)")
        assert rt.eval("fixes[#fixes].auto") is None, middle


def test_stale_checksum_cannot_win_the_race_with_the_current_run():
    rt = recovery_server()
    rt.execute("receive(120,2,11,1,76); receive(120,1,11,1,77); sample(3,120,nil,nil,11)")
    assert rt.eval("serverChkAtG(3,120).done") is None
    rt.execute("receive(120,2,12,1,77)")
    assert rt.eval("#fixes") == 1


def test_opt_in_is_sent_only_on_eligible_frames():
    rt = lua()
    rt.execute("""
        module = { rollbackVeto=function() return veto end }
        Network = {config={}, sendWorld=function(m) msg=m end}
        EventSync = {runToken=77}
        checksums={}
    """ + extract(INPUT_SYNC, "function module.reportChecksum(s, f, hash, detail)"))
    for on, veto, expected in [('nil', 'nil', None), ('true', "'warp'", None), ('true', 'nil', 1)]:
        rt.execute(f"Network.config.autoFloorResync={on}; veto={veto}; module.reportChecksum(3,120,11,{{}})")
        assert rt.eval("msg.rt") == 77
        assert rt.eval("msg.auto") == expected


RECOVERY_PLAYER = """
    enabled = false
    Network.config = {autoFloorResync=true}
    module.rollbackVeto = function() return veto end
    module.CHECK_EVERY = 120
    function autoFix(f)
        local msg = fixMsg(f,{x='2.5'})
        msg.auto = 1
        module.onFix(msg,5)
    end
"""


def test_normal_play_recovery_works_without_rollback_once_per_floor():
    rt = on_fix_rt()
    rt.execute(RECOVERY_PLAYER + """
        Rollback=nil
        autoFix(240)
        myCore[360] = myCore[240]; offset = 365; autoFix(360)
    """)
    assert rt.eval("regens") == 1
    assert rt.eval("#requests") == 0


def test_recovery_does_not_displace_rollback_or_act_on_stale_frames():
    for change in ("enabled=true", "Network.config.autoFloorResync=false", "veto='warp'",
                   "myCore={}", "offset=800", "offset=200", "EventSync.runToken=nil"):
        rt = on_fix_rt()
        rt.execute(RECOVERY_PLAYER + change + "; autoFix(240)")
        assert rt.eval("regens") == 0, change
        assert rt.eval("#requests") == int(change == "enabled=true")


def test_only_the_outlier_can_accept_the_current_offer_once_on_this_floor():
    rt = recovery_server()
    rt.execute("""
        seq,offset = 3,365
        module.rollbackVeto = function() return nil end
        for f=120,360,120 do check(f,1,77) end
        InputSync = module
        module = EventSync
        module.simRun = {}
        runActive, awaitingRestartUntil, lastResyncMs = true, 0, 0
        Network.isInRun = function() return true end
        Network.isServer = function() return true end
        clock = 12000
        function get_ms() return clock end
        SCREEN, FADE = { LEVEL = 12 }, { NONE = 0 }
        function get_local_state() return {screen=12,loading=0} end
        currentFloor, currentFloorSeed, currentFloorOrd = {w=1,l=2,t=1}, {10,20}, 1
        warps = 0
        function broadcastFloorWarp() warps=warps+1; return true end
    """ + extract(EVENT_SYNC, "local function onResyncReq(") + """
        function accept(who,s,f)
            clock = clock+10000
            onResyncReq({regen=1,w=1,l=2,t=1,r=77,auto=s,frame=f},who)
        end
        accept(1,3,360)
        accept(2,2,360)
        accept(2,3,240)
        stale = warps
        accept(2,3,360)
        accepted = warps
        accept(2,3,360)
    """)
    assert rt.eval("stale") == 0
    assert rt.eval("accepted") == rt.eval("warps") == 1


def test_normal_recovery_request_carries_the_checked_frame_to_the_host():
    rt = on_fix_rt()
    rt.execute(RECOVERY_PLAYER + """
        InputSync = module
        InputSync.hasStarted = function() return true end
        function get_ms() return 10000 end
        Network.isInRun = function() return true end
        Network.isWorldHost = function() return false end
        Network.sendEvent = function(k,p) sent=k; payload=p end
        runActive, awaitingRestartUntil, lastResyncMs = true, 0, 0
        digestResyncStreak, digestResyncTimes = 0, {}
        MAX_DIGEST_RESYNCS, DIGEST_GIVEUP_COUNT = 2, 3
        currentFloor = {w=1,l=2,t=1}
        local module = EventSync
    """ + extract(EVENT_SYNC, "function module.requestFloorRegen(") + """
        autoFix(240)
    """)
    assert rt.eval("sent") == "resync_req"
    assert rt.eval("payload.auto == 3 and payload.frame == 240 and payload.r == 77")


def test_fill_settles_guesses_without_reporting_peer_progress():
    rt = guess_rt()
    rt.execute(extract(INPUT_SYNC, "local function onFill(msg)") + """
        Network.inputEpoch = 41
        guessInputG(2)
        onRemoteInputsG(2, {epoch=40, s=3, f=50, i={8}})
        onFill({slot=2, epoch=40, s=3, f=50, i={8}})
        assert(inputBuf[2][3][50] == nil and #requests == 0)
        onFill({slot=2, epoch=41, s=3, f=50, i={1}})
        assert(inputBuf[2][3][50] == 1 and remoteLastSeq[2] == nil)
        assert(#requests == 1 and requests[1].at == 50 and not module.guessing())
        onRemoteInputsG(2, {epoch=41, s=3, f=50, i={7}})
        assert(inputBuf[2][3][50] == 1 and #requests == 1)
    """)


def test_a_departure_replays_guesses_even_when_the_last_buttons_were_neutral():
    rt = guess_rt()
    rt.execute(extract(INPUT_SYNC, "function module.markGone(netSlot, lastInput, again)") + """
        guessInputG(2)
        offset = 51
        guessInputG(2)
        module.markGone(2, { s=3, f=50, i={0} })
        assert(not module.guessing())
        assert(#requests == 1 and requests[1].at == 51)
    """)


def test_players_can_recover_a_stalled_input_from_the_relay(tmp_path):
    rt = e2e(tmp_path, predict=0)
    rt.execute("""
        Network.inputEpoch = 1
        serverLink.fillAskedMs = {}
        serverLink.FILL_AFTER_MS, serverLink.FILL_RETRY_MS = 200, 300
        asked = {}
        Network.requestFill = function(slot,s,f) asked[#asked+1] = {slot,s,f} end
        for i=1,10 do update() end
        assert(offset == INPUT_DELAY and #asked == 0)
        clock = 225
        update()
        update()
        assert(#asked == 1 and asked[1][1] == 2 and asked[1][3] == offset)
    """)


DEMAND = "predict=4\ncorrect=0\ntest=0"


def test_no_prediction_saves_until_a_gap_then_one_per_burst(tmp_path):
    rt = e2e(tmp_path, 4, DEMAND)
    rt.execute("""
        for i=0,300 do inputBuf[2][seq][i] = 0 end
        for i=1,300 do update() end
        assert(Rollback.stats.saves == 0)
        for i=1,12 do update() end
        assert(offset == 305 and Rollback.stats.saves == 1)
        assert(Rollback.predictionFrames() == 4)
        onRemoteInputsG(2, {s=seq,f=301,i={1,1,1,1,1,1}})
        update()
        assert(Rollback.stats.replays == 1 and not module.guessing())
        assert(Rollback.stats.saves == 1)
    """)


def test_a_slow_prediction_capture_is_abandoned_and_released(tmp_path):
    rt = e2e(tmp_path, 4, DEMAND)
    rt.execute("""
        captured, released = 0, 0
        Rollback.participate("slow", {
            capture = function() captured = captured+1; clock = clock+140; return {} end,
            release = function() released = released+1 end
        })
        for i=1,30 do update() end
        assert(captured == 1 and released == 1)
        assert(Rollback.stats.saves == 0 and offset == INPUT_DELAY)
        assert(not module.guessing() and Rollback.predictionFrames() == 0)
    """)


def test_prediction_on_demand_matches_lockstep_after_loss(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    rt = e2e(tmp_path / "a", 4, DEMAND)
    plain = e2e(tmp_path / "b", 0)
    drive(rt, 300, delayed=True)
    drive(plain, 300, delayed=True)
    assert rt.eval("offset") > plain.eval("offset")
    end = run_to(rt, rt.eval("offset") + 1)
    assert run_to(plain, end) == end
    assert world(rt) == world(plain)
    assert rt.eval("Rollback.stats.replays") > 0
    assert rt.eval("Rollback.stats.saves") < 75
    assert rt.eval("regens") is None


def test_a_gap_cannot_be_carried_forever_by_later_confirmed_frames(tmp_path):
    rt = e2e(tmp_path, 4, DEMAND)
    rt.execute("""
        for i=8,60 do inputBuf[2][seq][i] = 0 end
        for i=1,40 do update() end
        assert(module.firstGuessedFrame() == 7 and offset == 11)
        onRemoteInputsG(2, {s=seq,f=7,i={1}})
        update()
        assert(not module.guessing() and Rollback.stats.replays == 1)
        assert(regens == nil)
    """)


def test_prediction_alone_never_turns_on_regular_correction_saves(tmp_path):
    rt = e2e(tmp_path, 4, "predict=4")
    rt.execute("""
        for f=0,300 do inputBuf[2][seq][f] = 0 end
        for i=1,290 do update() end
        assert(Rollback.stats.saves == 0)
    """)


def test_slow_replay_estimate_waits_instead_of_guessing(tmp_path):
    rt = e2e(tmp_path, 4, DEMAND)
    rt.execute("""
        Rollback.stats.frames, Rollback.stats.replayMs = 10, 150
        for i=1,15 do update() end
        assert(offset == INPUT_DELAY and not module.guessing())
        assert(Rollback.stats.saves == 0)
    """)


def test_slow_live_replay_finishes_then_blocks_further_predictions(tmp_path):
    rt = e2e(tmp_path, 4, DEMAND)
    rt.execute("""
        for i=1,10 do update() end
        local tick = update_state
        update_state = function() clock = clock + 10; tick() end
        onRemoteInputsG(2, {s=seq, f=7, i={1,1,1,1,1,1}})
        for i=1,12 do update() end
        assert(Rollback.stats.replays == 1 and regens == nil)
        assert(offset == 13 and not module.guessing())
        assert(Rollback.predictionFrames() == 0)
    """)


def test_a_pending_replay_holds_the_checksum_until_the_frame_is_replayed():
    rt = guess_rt()
    rt.execute("""
        guessInputG(2)
        onRemoteInputsG(2, {s=seq,f=50,i={2}})
        Rollback.pendingCount = function() return #requests end
        assert(anyGuessBeforeG(51))
        requests = {}
        assert(not anyGuessBeforeG(51))
    """)


def test_timing_sample_distinguishes_a_wait_from_prediction(tmp_path):
    rt = e2e(tmp_path, 0)
    rt.execute("""
        for _=1,9 do update() end
        clock = 42
        for f=7,125 do inputBuf[2][seq][f] = 0 end
        DesyncLog = {
            event = function(fmt, ...) timing = string.format(fmt, ...) end,
            frameMark = function() end, frameDone = function() end
        }
        for _=1,113 do update() end
        assert(timing:find("delay=7 waits=1 wait_ms=42 guessed=0"))
    """)
