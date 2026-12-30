"""Keeping a simulation server in step with its players, and out of the way when it is
not (dev88).

Room EVVR, the first three-machine test (two players and a simulation server, 2.5
hosted), found four things:

  1. The server's game ran at 55-58 fps against the players' 60, so it fell further
     behind on every floor. Nothing waits on it, and the transition barrier waited
     only for the players.
  2. Once the players were two screens ahead, their packets deleted the server's
     input history for the screen it was still simulating (`perSlot[theirSeq - 2] =
     nil`), and it stalled for good on 1-3 -- "theirs for this seq: 0 frames" --
     while staying the run's world host, so nothing checked the players' floors from
     1-4 to 3-4.
  3. In the next run its hosted 2.5 held 32 level hooks against 48 on both players'
     games (left from the floors it never played), its world went its own way at 1-2,
     and as the world host it told the players THEIR floor was wrong.
  4. Its party then died in its own world, and it left its own room
     (pollGiveUpLeave, written for a player who gave up).

So: no pruning under it; it asks the relay for frames it lost; it says where it is,
and the players wait for it at the door and when it is far behind; and it steps out of
a run (keeping its room) when every player agrees and it does not, when its party
dies alone, or when it is stuck. The relay's half is in test_sim_server.py.

Run:  python -m pytest tests/test_server_pacing.py -q
"""

from __future__ import annotations

import pathlib
import sys

import lupa
import pytest

PACK = pathlib.Path(__file__).resolve().parent.parent
INPUT_SYNC = (PACK / "src" / "inputSync.lua").read_text(encoding="utf-8").replace("\r\n", "\n")
EVENT_SYNC = (PACK / "src" / "eventSync.lua").read_text(encoding="utf-8").replace("\r\n", "\n")
NET_CORE = (PACK / "src" / "netCore.lua").read_text(encoding="utf-8").replace("\r\n", "\n")
MENU_UI = (PACK / "src" / "menuUI.lua").read_text(encoding="utf-8").replace("\r\n", "\n")

sys.path.insert(0, str(PACK / "tests"))
import test_transition_barrier as barrier  # noqa: E402
import test_transition_menu_sync as gate  # noqa: E402

NL = "\n"


def extract(text: str, start: str) -> str:
    """A top-level function, from its first line to its closing `end`."""
    assert start in text, f"{start!r} not found"
    i = text.index(start)
    return text[i:text.index(NL + "end" + NL, i) + len(NL + "end" + NL)]


def between(text: str, start: str, stop: str) -> str:
    assert start in text and stop in text, (start, stop)
    i = text.index(start)
    return text[i:text.index(stop, i)]


def lua():
    return lupa.LuaRuntime(unpack_returned_tuples=True)


# ------------------------------------------------------------------ 1. no pruning under it

REMOTE_ENV = """
Network = {}
module = { rxCount = 0 }
inputBuf = { [1] = { [5] = { [3709] = 3, [3710] = 4 } } }
remoteLastSeq, remoteLastRxMs, remoteHeldMs = {}, {}, {}
function get_ms() return 0 end
"""


def test_a_packet_from_two_screens_ahead_leaves_the_screen_we_are_on():
    """Room EVVR's stall, exactly: the server on seq 5, the players' first seq-7 packet."""
    rt = lua()
    rt.execute(REMOTE_ENV + extract(INPUT_SYNC, "function module.acceptInputs(netSlot, s, base, frames)")
               + extract(INPUT_SYNC, "local function onRemoteInputs(netSlot, data)")
               + "onRemoteInputsG = onRemoteInputs")
    rt.execute("onRemoteInputsG(1, { s = 7, f = 0, i = { 1, 2, 3 } })")
    assert rt.eval("inputBuf[1][5][3710]") == 4, (
        "the inputs of the screen this machine is still simulating were deleted by a "
        "packet from two screens further on"
    )
    assert [rt.eval(f"inputBuf[1][7][{f}]") for f in range(3)] == [1, 2, 3]
    assert rt.eval("remoteLastSeq[1]") == 7


def test_screens_behind_us_are_pruned_when_we_engage_a_new_one():
    engage = extract(INPUT_SYNC, "local function engage()")
    assert "if s < seq - 1 then" in engage and "perSlot[s] = nil" in engage
    assert "perSlot[theirSeq - 2] = nil" not in extract(INPUT_SYNC, "local function onRemoteInputs(netSlot, data)")


# ------------------------------------------------------------------ 2. asking the relay

FILL_ENV = """
module, predictBuf = {}, {}
inputBuf = { [2] = { [5] = { [10] = 7 } } }
remoteLastSeq = {}
filled = {}
DesyncLog = { event = function(fmt, ...) filled[#filled + 1] = string.format(fmt, ...) end }
clock = 0
function get_ms() return clock end
seq, offset = 5, 3710
stallStartMs = nil
goneSlots = {}
asked = {}
Network = { requestFill = function(slot, s, f) asked[#asked + 1] = { slot, s, f } end }
serverLink = { fillAskedMs = {}, FILL_AFTER_MS = 200, FILL_RETRY_MS = 300 }
"""


def fill_rt():
    rt = lua()
    rt.execute(FILL_ENV + extract(INPUT_SYNC, "function module.acceptInputs(netSlot, s, base, frames)")
               + extract(INPUT_SYNC, "local function onFill(msg)")
               + extract(INPUT_SYNC, "local function requestFill(netSlot)")
               + "onFillG = onFill; requestFillG = requestFill")
    return rt


def test_a_fill_puts_in_only_what_we_do_not_have():
    rt = fill_rt()
    rt.execute("onFillG({ slot = 2, s = 5, f = 9, i = { 1, 2, 3 } })")
    assert [rt.eval(f"inputBuf[2][5][{f}]") for f in (9, 10, 11)] == [1, 7, 3], (
        "a recorded frame's input never changes: a fill must not overwrite one"
    )
    assert rt.eval("remoteLastSeq[2]") is None, (
        "a fill is old frames, not news of where that player is: stallDesyncRole reads this"
    )
    assert "2 frame(s) of slot 2" in rt.eval("filled[1]")


def test_a_fill_for_a_slot_we_do_not_know_is_ignored():
    rt = fill_rt()
    rt.execute("onFillG({ slot = 4, s = 5, f = 0, i = { 1 } })")
    assert rt.eval("inputBuf[4]") is None


def test_the_server_asks_after_a_short_stall_and_not_every_frame():
    rt = fill_rt()
    rt.execute("stallStartMs = 0; clock = 100; requestFillG(2)")
    assert rt.eval("#asked") == 0, "a frame a moment late is normal: not yet"
    rt.execute("clock = 250; requestFillG(2)")
    assert rt.eval("#asked") == 1
    assert list(rt.eval("asked[1]").values()) == [2, 5, 3710]
    rt.execute("clock = 400; requestFillG(2)")
    assert rt.eval("#asked") == 1, "asked again too soon"
    rt.execute("clock = 560; requestFillG(2)")
    assert rt.eval("#asked") == 2


def test_what_somebody_who_is_gone_has_not_said_is_asked_for_at_once():
    """Nobody else than the relay can say it, so there is nothing to wait for."""
    rt = fill_rt()
    rt.execute("goneSlots[2] = { seq = 6, upto = 20 }; stallStartMs = 100; clock = 100; requestFillG(2)")
    assert rt.eval("#asked") == 1
    rt.execute("clock = 200; requestFillG(2)")
    assert rt.eval("#asked") == 1, "the answer is on its way"
    rt.execute("clock = 400; requestFillG(2)")
    assert rt.eval("#asked") == 2


# ------------------------------------------------------------------ 3. where the server is

BEACON_ENV = """
active, observer = true, false
coopSlots = { 1, 2 }
seq, offset = 5, 1000
host = 5
sent = {}
Network = { hostSlot = function() return host end, sendWorld = function(m) sent[#sent + 1] = m end }
clock = 10000
function get_ms() return clock end
module = {}
serverLink = { server = {}, beaconMs = 0, FRESH_MS = 1500, MOVING_MS = 2500 }
"""


def beacon_rt():
    rt = lua()
    rt.execute(BEACON_ENV
               + extract(INPUT_SYNC, "local function inRoster(netSlot)")
               + extract(INPUT_SYNC, "local function serverSlot()")
               + extract(INPUT_SYNC, "function module.serverWaitable(freshMs, movingMs)")
               + extract(INPUT_SYNC, "function module.serverLag()")
               + extract(INPUT_SYNC, "function module.isWaitingForServer()")
               + extract(INPUT_SYNC, "local function sendServerBeacon()")
               + extract(INPUT_SYNC, "local function onServerBeacon(slot, d)")
               + "beaconG = onServerBeacon; sendBeaconG = sendServerBeacon")
    return rt


def test_the_server_says_where_it_is():
    rt = beacon_rt()
    rt.execute("observer = true; seq, offset = 5, 3600; sendBeaconG()")
    assert rt.eval("sent[1].k") == "sv"
    assert (rt.eval("sent[1].s"), rt.eval("sent[1].f")) == (5, 3600)


def test_a_player_reads_the_lag_from_the_beacon():
    rt = beacon_rt()
    rt.execute("beaconG(5, { s = 5, f = 820 })")
    assert rt.eval("module.serverLag()") == 180


def test_only_the_server_s_beacon_counts():
    rt = beacon_rt()
    rt.execute("beaconG(2, { s = 5, f = 0 })")
    assert rt.eval("module.serverLag()") is None, "a player's packet is not the server's"


def test_a_room_whose_world_host_is_a_player_has_nothing_to_wait_for():
    rt = beacon_rt()
    rt.execute("host = 1; beaconG(1, { s = 5, f = 0 })")
    assert rt.eval("module.serverLag()") is None


def test_on_another_screen_the_door_decides_not_the_lag():
    rt = beacon_rt()
    rt.execute("beaconG(5, { s = 4, f = 3000 })")
    assert rt.eval("module.serverLag()") is None


def test_a_silent_server_is_not_waited_for():
    rt = beacon_rt()
    rt.execute("beaconG(5, { s = 5, f = 500 }); clock = clock + 1600")
    assert rt.eval("module.serverWaitable()") is False
    assert rt.eval("module.serverLag()") is None


def test_a_server_that_stopped_moving_is_not_waited_for():
    """Stuck: still beaconing, never advancing. Waiting on it would freeze the run."""
    rt = beacon_rt()
    rt.execute("beaconG(5, { s = 5, f = 500 })")
    for _ in range(6):
        rt.execute("clock = clock + 500; beaconG(5, { s = 5, f = 500 })")
    assert rt.eval("module.serverWaitable()") is False, "3 s without moving"
    rt.execute("clock = clock + 100; beaconG(5, { s = 5, f = 506 })")
    assert rt.eval("module.serverWaitable()") is True


def test_the_server_never_waits_for_itself():
    rt = beacon_rt()
    rt.execute("observer = true; beaconG(5, { s = 5, f = 0 })")
    assert rt.eval("module.serverLag()") is None


# ------------------------------------------------------------------ 4. the players hold for it

def player(lag):
    """The shipped preUpdate on a player, all inputs present, with the server `lag`
    frames behind."""
    rt = gate.machine(1)
    rt.execute("clock = 0; get_ms = function() return clock end")
    rt.execute("logged = {}; DesyncLog = { event = function(fmt, ...) logged[#logged + 1] ="
               " string.format(fmt, ...) end }")
    set_lag(rt, lag)
    return rt


def set_lag(rt, lag):
    rt.execute(f"module.serverLag = function() return {'nil' if lag is None else lag} end")


def step(rt):
    return rt.eval("preUpdateG()") is True


def test_a_player_holds_when_the_server_is_far_behind():
    rt = player(200)
    assert step(rt), "the server was 200 frames behind and the party played on"
    assert rt.eval("offset") == 0, "a held frame must not advance the world"
    assert "holding for the simulation server" in rt.eval("logged[1]")


def test_a_player_plays_on_while_the_server_is_close():
    rt = player(170)
    assert not step(rt)
    assert rt.eval("offset") == 1


def test_once_holding_it_waits_until_the_server_is_well_back_in_step():
    rt = player(200)
    assert step(rt)
    set_lag(rt, 160)
    assert step(rt), "released the moment the server crossed back over the threshold"
    set_lag(rt, 150)
    assert not step(rt)
    assert "caught up" in rt.eval("logged[#logged]")


def test_a_player_never_holds_one_screen_too_long_for_the_server():
    rt = player(400)
    assert step(rt)
    rt.execute("clock = 8001")
    assert not step(rt), "a server that cannot keep up must not freeze the run"
    assert "stopped holding" in rt.eval("logged[#logged]")
    rt.execute("clock = 9000")
    assert not step(rt), "and not again on the same screen"


def test_no_server_no_hold():
    rt = player(None)
    assert not step(rt)


def test_the_server_itself_never_holds_for_a_server():
    rt = player(999)
    rt.execute("observer = true")
    assert not step(rt)


# ------------------------------------------------------------------ 5. the door waits for it

def door(waitable=True, host=5):
    rt = barrier.runtime()
    rt.execute(f"waitable = {'true' if waitable else 'false'}; hostAt = {host}")
    rt.execute("Network.hostSlot = function() return hostAt end")
    rt.execute("InputSync.inRoster = function(s) return s == 1 or s == 2 end;"
               " InputSync.serverWaitable = function() return waitable end")
    return rt


def test_the_door_waits_for_the_server():
    rt = door()
    barrier.leaving(rt)
    rt.execute("module.onTransitionReady({ k = 4 }, 2)")
    barrier.frame(rt)
    assert barrier.held(rt), "every player was done and the party left the server behind"
    assert rt.eval("module.transitionWaitingOnServer()") is True
    rt.execute("module.onTransitionReady({ k = 4 }, 5)")
    barrier.frame(rt)
    assert not barrier.held(rt)


def test_the_door_does_not_wait_for_a_server_that_is_not_moving():
    rt = door(waitable=False)
    barrier.leaving(rt)
    rt.execute("module.onTransitionReady({ k = 4 }, 2)")
    barrier.frame(rt)
    assert not barrier.held(rt)


def test_with_a_player_world_host_the_door_is_as_it_was():
    rt = door(host=1)
    barrier.leaving(rt)
    rt.execute("module.onTransitionReady({ k = 4 }, 2)")
    barrier.frame(rt)
    assert not barrier.held(rt)


def test_waiting_on_players_is_not_waiting_on_the_server():
    rt = door()
    barrier.leaving(rt)
    assert barrier.held(rt)
    assert rt.eval("module.transitionWaitingOnServer()") is False, "player 2 is not done yet"


# ------------------------------------------------------------------ 6. the odd one out

MAJORITY = between(INPUT_SYNC, "-- ------------------------------------------------- the server against the players",
                   "-- -------------------------------------------------------------- world check")

MAJORITY_ENV = """
module = {}
coopSlots = { 1, 2 }
goneSlots = {}
serverLink = { chk = {}, chkStreak = 0, MINORITY_STREAK = 3, digests = {}, modDiffers = {} }
-- phase 2 (dev90): the corrections judging sends to players who differ
fixes = {}
Network = { isWorldHost = function() return true end,
    sendWorld = function(m) if m.k == "fix" then fixes[#fixes + 1] = m end end }
out = {}
EventSync = { serverStepOut = function(why) out[#out + 1] = why end }
function SafeCall(_, fn, ...) return fn(...) end
logged = {}
DesyncLog = { event = function(fmt, ...) logged[#logged + 1] = string.format(fmt, ...) end }
"""


def majority_rt():
    rt = lua()
    rt.execute(MAJORITY_ENV + MAJORITY + """
function sample(s, f, a, b, mine)
    local at = serverChkAt(s, f)
    if a ~= nil then at[1] = a end
    if b ~= nil then at[2] = b end
    at.mine = mine
    judgeServerPositions(s, f)
end
function report(s, f, key, value)
    serverChkAt(s, f)[key] = value
    judgeServerPositions(s, f)
end
floorMinorityG = floorMinority
""")
    return rt


def test_the_server_steps_out_when_every_player_agrees_and_it_does_not():
    rt = majority_rt()
    for k in (1, 2):
        rt.execute(f"sample(3, {120 * k}, 111, 111, 222)")
        assert rt.eval("#out") == 0, "one sample is not a streak"
    rt.execute("sample(3, 360, 111, 111, 222)")
    assert rt.eval("#out") == 1
    assert "moved differently from every player's" in rt.eval("out[1]")


def test_players_who_disagree_do_not_move_the_server():
    rt = majority_rt()
    for k in (1, 2, 3, 4):
        rt.execute(f"sample(3, {120 * k}, 111, 333, 222)")
    assert rt.eval("#out") == 0, "a desync between the players is theirs to sort out"


def test_an_agreement_resets_the_streak():
    rt = majority_rt()
    rt.execute("sample(3, 120, 1, 1, 2); sample(3, 240, 1, 1, 2); sample(3, 360, 5, 5, 5)")
    rt.execute("sample(3, 480, 1, 1, 2); sample(3, 600, 1, 1, 2)")
    assert rt.eval("#out") == 0


def test_one_player_against_the_server_is_no_majority():
    rt = majority_rt()
    rt.execute("coopSlots = { 1 }")
    for k in (1, 2, 3, 4):
        rt.execute(f"sample(3, {120 * k}, 111, nil, 222)")
    assert rt.eval("#out") == 0


def test_a_departed_player_is_not_waited_for_or_counted():
    rt = majority_rt()
    rt.execute("coopSlots = { 1, 2, 3 }; goneSlots[3] = {}")
    for k in (1, 2, 3):
        rt.execute(f"sample(3, {120 * k}, 111, 111, 222)")
    assert rt.eval("#out") == 1


def test_it_is_judged_whichever_arrives_last():
    rt = majority_rt()
    rt.execute("report(3, 120, 'mine', 9)")
    rt.execute("report(3, 120, 1, 4)")
    assert rt.eval("serverLink.chkStreak") == 0, "not everyone yet"
    rt.execute("report(3, 120, 2, 4)")
    assert rt.eval("serverLink.chkStreak") == 1


def test_a_floor_every_player_agrees_on_and_the_server_does_not():
    rt = majority_rt()
    rt.execute("serverLink.digests[3] = { [1] = 88387777, [2] = 88387777 }")
    assert rt.eval("floorMinorityG(3, 1400593540)") is True, "room EVVR's seq 3"
    assert rt.eval("floorMinorityG(3, 88387777)") is False
    rt.execute("serverLink.digests[4] = { [1] = 1 }")
    assert rt.eval("floorMinorityG(4, 2)") is False, "player 2 has not reported"
    rt.execute("serverLink.digests[5] = { [1] = 1, [2] = 3 }")
    assert rt.eval("floorMinorityG(5, 2)") is False, "the players disagree"


def test_the_server_does_not_publish_a_floor_it_is_alone_on():
    digest = extract(INPUT_SYNC, "function module.sendWorldDigest()")
    guard = digest.index("local minority = observer and floorMinority(seq, entHash)")
    send = digest.index('Network.sendEvent("worldchk"')
    assert guard < send and "if not minority and not (ServerReturn" in digest[guard:send + 40], (
        "the players would be told their floor is wrong"
    )
    assert "stepOut(" in digest[send:]


WORLD_CHK_ENV = MAJORITY_ENV + """
observer = true
Network = { slot = 5, hostSlot = function() return 5 end }
function inRoster(s) return s == 1 or s == 2 end
myFloorDigest = { seq = 3, ent = 1400593540 }
hostFloorDigests = {}
module = { checkFloorDigest = function() end, checkWaterProbe = function() end }
"""


def test_a_players_floor_reported_after_ours_still_counts():
    rt = lua()
    rt.execute(WORLD_CHK_ENV + MAJORITY
               + extract(INPUT_SYNC, "local function onWorldChk(payload, originSlot)")
               + "onWorldChkG = onWorldChk")
    rt.execute("onWorldChkG({ s = 3, e = 88387777 }, 1)")
    assert rt.eval("#out") == 0
    rt.execute("onWorldChkG({ s = 3, e = 88387777 }, 2)")
    assert rt.eval("#out") == 1
    assert "generated differently from every player's" in rt.eval("out[1]")


MOD_STATE_ENV = MAJORITY_ENV + """
observer = true
Network = { slot = 5, isInRun = function() return true end, isWorldHost = function() return true end }
function inRoster(s) return s == 1 or s == 2 end
module = { warnModState = function() end }
"""


def mod_state_rt():
    rt = lua()
    rt.execute(MOD_STATE_ENV + MAJORITY
               + extract(INPUT_SYNC, "local function onModState(payload, originSlot)")
               + "onModStateG = onModState")
    return rt


def test_every_player_finding_the_server_s_mods_different_steps_it_out():
    """Room EVVR's second run: 48 hooks on both players, 32 on the server."""
    rt = mod_state_rt()
    rt.execute("onModStateG({ s = 1, m = 48, h = 32 }, 2)")
    assert rt.eval("#out") == 0, "one player is not every player"
    rt.execute("onModStateG({ s = 1, m = 48, h = 32 }, 1)")
    assert rt.eval("#out") == 1
    assert "restart every game" in rt.eval("out[1]")


def test_players_whose_mods_differ_from_each_other_do_not():
    rt = mod_state_rt()
    rt.execute("onModStateG({ s = 1, m = 48, h = 32 }, 2); onModStateG({ s = 1, m = 40, h = 32 }, 1)")
    assert rt.eval("#out") == 0


CHECKSUM_ENV = """
observer = false
function inRoster(s) return s == 1 or s == 2 end
Network = { slot = 1 }
checksums = {}
compared = 0
function compareChecksums() compared = compared + 1 end
serverLink = { chk = {} }
function serverChkAt(s, f)
    serverLink.chk[s] = serverLink.chk[s] or {}
    serverLink.chk[s][f] = serverLink.chk[s][f] or {}
    return serverLink.chk[s][f]
end
judged = 0
function judgeServerPositions() judged = judged + 1 end
"""


def checksum_rt():
    rt = lua()
    rt.execute(CHECKSUM_ENV + extract(INPUT_SYNC, "local function onChecksum(payload, originSlot)")
               + "onChecksumG = onChecksum")
    return rt


def test_a_player_does_not_judge_the_server_s_positions():
    rt = checksum_rt()
    rt.execute("onChecksumG({ s = 3, f = 120, h = 1 }, 5)")
    assert rt.eval("next(checksums)") is None and rt.eval("compared") == 0
    rt.execute("checksums['3:120'] = { mine = 1 }; onChecksumG({ s = 3, f = 120, h = 1 }, 2)")
    assert rt.eval("compared") == 1, "players still compare among themselves"


def test_the_server_keeps_every_player_s_checksum():
    rt = checksum_rt()
    rt.execute("observer = true; onChecksumG({ s = 3, f = 120, h = 7 }, 2)")
    assert rt.eval("serverLink.chk[3][120][2]") == 7
    assert rt.eval("judged") == 1 and rt.eval("compared") == 0


# ------------------------------------------------------------------ 7. stepping out

STEP_OUT = between(EVENT_SYNC, "-- -------------------------------------------------- the server stepping out",
                   "--- Simulation server only: every player has gone or ended their adventure")

STEP_OUT_ENV = """
module = {}
runActive = true
server = true
clock = 1000
function get_ms() return clock end
resigned, toasts, errors, cleared, ended = {}, {}, {}, 0, 0
function errorf(fmt, ...) errors[#errors + 1] = string.format(fmt, ...) end
function toast(t) toasts[#toasts + 1] = t end
function clearRunState() cleared = cleared + 1; runActive = false end
logged = {}
DesyncLog = { event = function(fmt, ...) logged[#logged + 1] = string.format(fmt, ...) end }
Network = {
    slot = 5, phase = "ingame", PHASE = { LOBBY = "lobby" }, roomStarted = true,
    runHostSlot = 5, playerNames = { ["1"] = "A", ["2"] = "B" },
    isServer = function() return server end,
    isInRun = function() return Network.phase == "ingame" end,
    resign = function(why) resigned[#resigned + 1] = why end,
}
InputSync = {
    endSession = function() ended = ended + 1 end,
    inRoster = function(s) return s == 1 or s == 2 end,
    lowestActiveSlot = function() return 1 end,
}
"""


def step_out_rt(is_server=True):
    rt = lua()
    rt.execute(STEP_OUT_ENV + STEP_OUT)
    rt.execute(f"server = {'true' if is_server else 'false'}")
    return rt


def test_stepping_out_resigns_and_ends_the_run_here():
    rt = step_out_rt()
    rt.execute('module.serverStepOut("its world went its own way")')
    assert rt.eval("resigned[1]") == "its world went its own way"
    assert rt.eval("module.simRun.out") is True
    assert rt.eval("Network.runHostSlot") == 0, "nothing more is published as the reference"
    assert rt.eval("cleared") == 0, (
        "the session was torn down inside the call -- which can be inside the lockstep "
        "gate's own update"
    )
    rt.execute("module.pollServerStepOut()")
    assert rt.eval("cleared") == 1 and rt.eval("ended") == 1
    assert rt.eval("Network.phase") == "lobby", "back to the camp to wait for the next run"
    rt.execute("module.pollServerStepOut()")
    assert rt.eval("cleared") == 1, "once"


def test_stepping_out_happens_once_a_run():
    rt = step_out_rt()
    rt.execute('module.serverStepOut("a"); module.serverStepOut("b")')
    assert rt.eval("#resigned") == 1


def test_a_run_that_is_over_is_not_stepped_out_of():
    rt = step_out_rt()
    rt.execute("Network.roomStarted = false; module.serverStepOut('x')")
    assert rt.eval("#resigned") == 0


def test_a_player_never_steps_out():
    rt = step_out_rt(is_server=False)
    rt.execute("module.serverStepOut('x')")
    assert rt.eval("#resigned") == 0 and rt.eval("cleared") == 0


def test_the_resign_is_said_again_until_the_relay_answers():
    rt = step_out_rt()
    rt.execute("module.serverStepOut('x')")
    rt.execute("clock = 1500; module.pollServerStepOut()")
    assert rt.eval("#resigned") == 1
    rt.execute("clock = 2100; module.pollServerStepOut()")
    assert rt.eval("#resigned") == 2
    rt.execute("module.onSimOut({ slot = 5, why = 'x', host = 1 })")
    rt.execute("clock = 4000; module.pollServerStepOut()")
    assert rt.eval("#resigned") == 2, "answered: stop"


def test_an_unanswered_resign_is_not_said_forever():
    rt = step_out_rt()
    rt.execute("module.serverStepOut('x')")
    rt.execute("for t = 2000, 30000, 1000 do clock = t; module.pollServerStepOut() end")
    assert rt.eval("#resigned") <= 16


def test_a_player_hands_the_world_host_to_the_player_the_relay_named():
    rt = step_out_rt(is_server=False)
    rt.execute("Network.slot = 1")
    rt.execute("module.onSimOut({ slot = 5, why = 'x', host = 2 })")
    assert rt.eval("Network.runHostSlot") == 2
    assert "playing on without it" in rt.eval("toasts[1]")


def test_the_relay_may_name_somebody_this_game_has_not_let_in_yet():
    """They come into the run at the door it stands at (dev131). Without a name it is the lowest player."""
    rt = step_out_rt(is_server=False)
    rt.execute("Joins = { lowest = function(slot) return slot end }; Network.slot = 1")
    rt.execute("module.onSimOut({ slot = 5, why = 'x', host = 4 })")
    assert rt.eval("Network.runHostSlot") == 4
    rt.execute("Network.runHostSlot = 5; module.onSimOut({ slot = 5, why = 'x' })")
    assert rt.eval("Network.runHostSlot") == 1


def run_start_rt(simrun_out):
    rt = lua()
    head = extract(EVENT_SYNC, "local function onRunStart(payload)")
    head = head[:head.index("    Network.phase = Network.PHASE.INGAME")] + "end" + NL
    rt.execute("module = { simRun = { out = %s } }" % ("true" if simrun_out else "false"))
    rt.execute("Network = { slot = 5, isServer = function() return true end,"
               " isInRun = function() return false end }")
    rt.execute("DesyncLog = { event = function() end, earlyEvent = function() end }")
    # what a fresh run_start asks of a server first (dev89, see test_server_restart_path.py)
    rt.execute(extract(EVENT_SYNC, "function module.screenClass(ahead)")
               + extract(EVENT_SYNC, "function module.serverSitsOut(payload)")
               + extract(EVENT_SYNC, "function module.runTokenOf(seed)"))
    rt.execute(head + "onRunStartG = onRunStart")
    return rt


def test_a_fresh_run_brings_the_server_back():
    rt = run_start_rt(True)
    rt.execute('onRunStartG({ slots = { ["1"] = "A" }, host = 5 })')
    assert rt.eval("module.simRun.out") is False
    assert rt.eval("Network.runHostSlot") == 5


def test_a_server_whose_party_died_alone_steps_out_instead_of_leaving():
    body = extract(EVENT_SYNC, "local function pollGiveUpLeave()")
    server = body.index("if Network.isServer() then")
    leave = body.index("        leaveRun()")
    assert server < leave and "module.serverStepOut(" in body[server:leave], (
        "room EVVR's server left its own room when its party died in its own world"
    )


def test_the_server_never_asks_for_a_restart():
    rt = lua()
    rt.execute("""
requested = 0
Network = { isServer = function() return true end, requestRestart = function() requested = requested + 1 end }
DesyncLog = { event = function() end }
function get_ms() return 0 end
""" + extract(EVENT_SYNC, "local function hostBeginRestart()") + "hostBeginRestart()")
    assert rt.eval("requested") == 0


def test_the_server_leaving_reads_as_the_server_leaving():
    body = extract(EVENT_SYNC, "local function onPlayerLeft(payload)")
    assert "The server left" in body and "InputSync.inRoster(slot)" in body


# ------------------------------------------------------------------ 8. not from the title screen

@pytest.mark.parametrize("screen,ready", [(0, False), (3, False), (4, True), (11, True), (12, True)])
def test_the_server_connects_only_past_the_title_screen(screen, ready):
    rt = lua()
    rt.execute(f"SCREEN = {{ MENU = 4 }}; module = {{}}; function get_local_state() return {{ screen = {screen} }} end")
    rt.execute(extract(NET_CORE, "function module.serverScreenReady()"))
    assert rt.eval("module.serverScreenReady()") is ready


def test_the_idle_tick_waits_for_that():
    tick = extract(NET_CORE, "local function tick()")
    assert "module.serverScreenReady()" in tick[:tick.index("    -- swap the queue first")]


# ------------------------------------------------------------------ 9. the players are told

def test_the_waiting_panel_names_the_server():
    assert "WAITING FOR THE SERVER" in MENU_UI
    assert "drawWaitingPanel(ctx, forServer)" in MENU_UI
    assert "isWaitingForServer" in MENU_UI and "transitionWaitingOnServer" in MENU_UI
