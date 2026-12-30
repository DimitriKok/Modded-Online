"""dev89, the game's half: a simulation server comes into a run the way the players do.

Room MQWI (dev88): the party wiped at 2-1 and Quick-Restarted from the death screen.
The server's party died with theirs, on the same frame -- and its game then went on
from its death screen to the camp (pollPlayFlow sent a server between runs to the camp
from anywhere), so it entered the next run from the camp while the players entered it
from the death screen. 1-1 matched; 1-2 was built differently on the server from the
same seed and inputs (Spelunky 2.5 decides a floor partly from where the game has
been), the server stepped out, and the players saw it leave. Its extra camp load was
also why it ran a second behind after the restart.

The relay's half (who waits for whom) is in test_sim_restart_path.py. Here:

  * the screen a machine is on, in a run start's terms (screenClass);
  * a server stays on the death screen its party's wipe left it on, until the lobby
    host goes to the camp (serverStaysOnDeath, pollPlayFlow);
  * it says where it is (pollServerWhere), and a restart says where it was pressed
    (hostBeginRestart);
  * a run start that leaves it out, or that it cannot start from where it is, is not
    taken (serverSitsOut);
  * it waits for the relay's run_over rather than ending a run the moment the room
    reopens (pollRunOver);
  * a floor seed from another run is never taken for this one's (sameRun);
  * a server screens behind a departed player keeps their spelunker playing the
    screens they played (pastCutoff).

Run:  python -m pytest tests/test_server_restart_path.py -q
"""

from __future__ import annotations

import pathlib

import lupa
import pytest

PACK = pathlib.Path(__file__).resolve().parent.parent
EVENT_SYNC = (PACK / "src" / "eventSync.lua").read_text(encoding="utf-8").replace("\r\n", "\n")
INPUT_SYNC = (PACK / "src" / "inputSync.lua").read_text(encoding="utf-8").replace("\r\n", "\n")
NET_CORE = (PACK / "src" / "netCore.lua").read_text(encoding="utf-8").replace("\r\n", "\n")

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


WAY_IN = between(EVENT_SYNC, "-- ------------------------------------------------ the server's way into a run (dev89)",
                 "--- Simulation server only: every player has gone or ended their adventure")

ENV = """
SCREEN = { MENU = 4, CAMP = 11, LEVEL = 12, TRANSITION = 13, DEATH = 14 }
FADE = { NONE = 0, OUT = 1, LOAD = 2, IN = 3 }
THEME = { DWELLING = 1, BASE_CAMP = 17 }
st = { screen = SCREEN.DEATH, screen_next = SCREEN.DEATH, loading = FADE.NONE }
function get_local_state() return st end
clock = 1000
function get_ms() return clock end
runActive = false
inRun = false
server = true
active = true
module = { simRun = { out = false } }
toasts, early, events, cleared, ended, reported, steppedOut = {}, {}, {}, 0, 0, {}, {}
function toast(t) toasts[#toasts + 1] = t end
function clearRunState() cleared = cleared + 1; runActive = false; inRun = false end
DesyncLog = {
    event = function(fmt, ...) events[#events + 1] = string.format(fmt, ...) end,
    earlyEvent = function(fmt, ...) early[#early + 1] = string.format(fmt, ...) end,
}
Network = {
    slot = 5, phase = "lobby", PHASE = { LOBBY = "lobby", INGAME = "ingame" },
    lobbyPlayers = { { slot = 1, ready = false }, { slot = 2, ready = false } },
    roomStarted = false, runHostSlot = 5, playerNames = {},
    isServer = function() return server end,
    isInRun = function() return inRun end,
    isActive = function() return active end,
    reportWhere = function(w) reported[#reported + 1] = w end,
}
InputSync = { endSession = function() ended = ended + 1 end }
function module.serverStepOut(why) steppedOut[#steppedOut + 1] = why end
"""


def runtime():
    rt = lua()
    rt.execute(ENV)
    rt.execute(extract(EVENT_SYNC, "function module.screenClass(ahead)"))
    rt.execute(WAY_IN)
    return rt


def screen(rt, name, nxt=None, loading="FADE.NONE"):
    rt.execute(f"st.screen = SCREEN.{name}; st.screen_next = SCREEN.{nxt or name}; st.loading = {loading}")


# ------------------------------------------------------------------ the screen a run starts from


@pytest.mark.parametrize("name, cls", [("CAMP", "camp"), ("DEATH", "death"), ("LEVEL", "level"),
                                       ("TRANSITION", "level"), ("MENU", "other")])
def test_the_screen_a_machine_is_on(name, cls):
    rt = runtime()
    screen(rt, name)
    assert rt.eval("module.screenClass(true)") == cls
    assert rt.eval("module.screenClass(false)") == cls


def test_in_a_run_it_is_always_a_floor():
    """Its own death screen is not where a run starts from until the run has ended."""
    rt = runtime()
    screen(rt, "LEVEL", "DEATH", "FADE.OUT")
    rt.execute("runActive = true")
    assert rt.eval("module.screenClass(true)") == "level"
    rt.execute("runActive = false; inRun = true")
    assert rt.eval("module.screenClass(true)") == "level"


def test_ahead_a_load_counts_as_where_it_goes():
    """A warp booked now (run_start's) waits the load out: it runs from the camp."""
    rt = runtime()
    screen(rt, "DEATH", "CAMP", "FADE.LOAD")
    assert rt.eval("module.screenClass(true)") == "camp"
    assert rt.eval("module.screenClass(false)") == "death", (
        "a player's Quick Restart starts a load to a floor, which is cancelled"
    )


# ------------------------------------------------------------------ between runs


def test_the_server_stays_on_its_death_screen_while_the_party_is_on_theirs():
    rt = runtime()
    assert rt.eval("module.serverStaysOnDeath()") is True


def test_it_stays_until_the_room_has_reopened():
    """The lobby list still says ready from before the run until the room reopens."""
    rt = runtime()
    rt.execute("Network.roomStarted = true; Network.lobbyPlayers[1].ready = true")
    assert rt.eval("module.serverStaysOnDeath()") is True


def test_it_follows_the_lobby_host_to_the_camp():
    rt = runtime()
    rt.execute("Network.lobbyPlayers[1].ready = true")
    assert rt.eval("module.serverStaysOnDeath()") is False


def test_only_the_lobby_host_counts():
    """Another player in the camp does not move it: the host restarts or starts the run."""
    rt = runtime()
    rt.execute("Network.lobbyPlayers[2].ready = true")
    assert rt.eval("module.serverStaysOnDeath()") is True


def test_with_nobody_left_it_goes_to_the_camp():
    rt = runtime()
    rt.execute("Network.lobbyPlayers = {}")
    assert rt.eval("module.serverStaysOnDeath()") is False


def test_out_of_the_run_that_ended_it_goes_to_the_camp():
    """It stepped out or sat out: its game is not where the players' is."""
    rt = runtime()
    rt.execute("module.simRun = { out = true }")
    assert rt.eval("module.serverStaysOnDeath()") is False


PLAY_FLOW_ENV = """
launchedPlayFlow = false
playFlowReadyMs = nil
decideLeaveAtMs = nil
warps = {}
function moWarp(w, l, t) warps[#warps + 1] = { w, l, t } end
function play_adventure() error("a server has nobody to pick a character") end
function JournalUI() return nil end
"""


def play_flow(rt):
    rt.execute(PLAY_FLOW_ENV)
    rt.execute(extract(EVENT_SYNC, "local function pollPlayFlow()") + "pollPlayFlowG = pollPlayFlow")
    rt.execute("pollPlayFlowG(); clock = clock + 1500; pollPlayFlowG()")


def test_the_death_screen_holds_the_server_while_the_party_may_restart():
    rt = runtime()
    play_flow(rt)
    assert rt.eval("#warps") == 0


def test_the_server_goes_to_the_camp_once_the_host_has():
    rt = runtime()
    rt.execute("Network.lobbyPlayers[1].ready = true")
    play_flow(rt)
    assert rt.eval("#warps") == 1 and list(rt.eval("warps[1]").values()) == [1, 1, 17]


def test_from_anywhere_else_it_still_goes_to_the_camp():
    rt = runtime()
    screen(rt, "MENU")
    play_flow(rt)
    assert rt.eval("#warps") == 1


# ------------------------------------------------------------------ saying where it is


def test_the_server_says_where_it_is_when_that_changes_and_every_second():
    rt = runtime()
    rt.execute("module.pollServerWhere()")
    assert list(rt.eval("reported").values()) == ["death"]
    rt.execute("clock = clock + 100; module.pollServerWhere()")
    assert rt.eval("#reported") == 1, "nothing new, and not a second yet"
    screen(rt, "DEATH", "CAMP", "FADE.OUT")
    rt.execute("clock = clock + 100; module.pollServerWhere()")
    assert list(rt.eval("reported").values()) == ["death", "camp"], "on its way there"
    rt.execute("clock = clock + 1000; module.pollServerWhere()")
    assert list(rt.eval("reported").values()) == ["death", "camp", "camp"], (
        "said again: one datagram can be lost, and a run start may wait on it"
    )


def test_a_player_never_says():
    rt = runtime()
    rt.execute("server = false; module.pollServerWhere()")
    assert rt.eval("#reported") == 0


def test_out_of_a_room_it_says_nothing_and_says_it_again_once_back():
    rt = runtime()
    rt.execute("active = false; module.pollServerWhere()")
    assert rt.eval("#reported") == 0
    rt.execute("active = true; module.pollServerWhere()")
    assert rt.eval("#reported") == 1


# ------------------------------------------------------------------ a run start


def sits_out(rt, payload):
    return rt.eval("module.serverSitsOut")(rt.eval(payload))


def test_a_run_hosted_by_a_player_is_not_ours():
    rt = runtime()
    assert sits_out(rt, '{ host = 1, from = "death" }') is True
    assert rt.eval("module.simRun.out") is True
    assert rt.eval("Network.runHostSlot") == 1
    assert rt.eval("cleared") == 0, "between runs there is nothing to end"
    assert rt.eval("#toasts") == 1


def test_a_run_left_without_us_while_we_finish_the_last_one_ends_that_one():
    rt = runtime()
    rt.execute("runActive = true; inRun = true; Network.phase = 'ingame'")
    assert sits_out(rt, '{ host = 1, from = "death" }') is True
    assert rt.eval("cleared") == 1 and rt.eval("ended") == 1
    assert rt.eval("Network.phase") == "lobby"


def test_a_run_from_our_own_screen_is_ours():
    rt = runtime()
    assert sits_out(rt, '{ host = 5, from = "death" }') is False
    assert rt.eval("#steppedOut") == 0


def test_an_older_relay_says_nothing_to_compare():
    rt = runtime()
    screen(rt, "CAMP")
    assert sits_out(rt, '{ host = 5 }') is False


def test_a_run_from_another_screen_is_stepped_out_of_before_it_begins():
    """The relay went by what we last told it; taking it anyway was room MQWI."""
    rt = runtime()
    screen(rt, "CAMP")
    assert sits_out(rt, '{ host = 5, from = "death" }') is True
    why = rt.eval("steppedOut[1]")
    assert "death" in why and "camp" in why
    assert rt.eval("Network.roomStarted") is True, "serverStepOut only acts in a started room"


def test_on_its_way_to_the_camp_it_is_in_the_camp():
    rt = runtime()
    screen(rt, "DEATH", "CAMP", "FADE.LOAD")
    assert sits_out(rt, '{ host = 5, from = "camp" }') is False


def test_on_run_start_a_left_out_server_goes_no_further():
    head = extract(EVENT_SYNC, "local function onRunStart(payload)")
    guard = head.index("module.serverSitsOut(payload)")
    assert guard < head.index("Network.phase = Network.PHASE.INGAME"), (
        "nothing of the run may be taken before the check"
    )
    assert guard < head.index("InputSync.beginSession")
    assert guard < head.index("moWarp(")
    assert 'back == nil and module.serverSitsOut(payload)' in head, "coming back has its own rule (dev125)"


# ------------------------------------------------------------------ a restart says where


RESTART_ENV = """
sent = {}
Network.isServer = function() return false end
Network.requestRestart = function(n, from) sent[#sent + 1] = { n = n, from = from } end
module.everybodyHasIt = function() return true end -- (tests/test_start_waits.py has that)
awaitingRestartUntil, lastResyncMs, restartNonce, restartResendMs = 0, 0, nil, 0
"""


def restart_rt():
    rt = runtime()
    rt.execute(RESTART_ENV)
    rt.execute(extract(EVENT_SYNC, "function module.runWithoutUs()")
               + extract(EVENT_SYNC, "local function hostBeginRestart()")
               + extract(EVENT_SYNC, "local function restartRefused()")
               + extract(EVENT_SYNC, "local function pollRestartResend()")
               + "hostBeginRestartG = hostBeginRestart; pollRestartResendG = pollRestartResend")
    return rt


def test_a_quick_restart_says_it_was_pressed_on_the_death_screen():
    rt = restart_rt()
    screen(rt, "DEATH", "LEVEL", "FADE.OUT")  # the load it starts is being cancelled
    rt.execute("hostBeginRestartG()")
    assert rt.eval("sent[1].from") == "death"


def test_a_vote_restart_says_a_floor():
    rt = restart_rt()
    rt.execute("runActive = true; hostBeginRestartG()")
    assert rt.eval("sent[1].from") == "level"


def test_every_resend_says_the_same():
    rt = restart_rt()
    rt.execute("hostBeginRestartG()")
    screen(rt, "CAMP")
    rt.execute("clock = clock + 1600; pollRestartResendG()")
    assert rt.eval("#sent") == 2
    assert rt.eval("sent[2].from") == "death" and rt.eval("sent[2].n") == rt.eval("sent[1].n")


def test_but_for_a_vote_that_passed_as_the_death_screen_came():
    """The floor it was on is over by then. Only the room's host may start a run from there without
    being in one, and the lowest slot, who asks after a vote, need not be that (dev131)."""
    rt = restart_rt()
    rt.execute("runActive = true; hostBeginRestartG()")
    rt.execute("clock = clock + 1600; pollRestartResendG(); runActive = false")
    rt.execute("clock = clock + 1600; pollRestartResendG()")
    screen(rt, "CAMP")
    rt.execute("clock = clock + 1600; pollRestartResendG()")
    assert [rt.eval(f"sent[{n}].from") for n in range(1, 5)] == ["level", "level", "death", "death"]


def test_the_wire_carries_it():
    body = extract(NET_CORE, "function module.requestRestart(nonce, from)")
    assert 'sendToServer({ t = "restart", n = nonce, from = from, e = module.otherRun or module.inputEpoch, ln = module.lobbyN or 0 })' in body
    where = extract(NET_CORE, "function module.reportWhere(where, try, ok, why)")
    assert 'sendToServer({ t = "at", w = where, b = try, ok = ok, why = why })' in where


def test_the_lobby_says_when_a_start_waits_for_the_server():
    assert "module.simHold = msg.hold == true" in NET_CORE


def test_a_player_hears_once_that_the_run_waits_for_the_server():
    rt = runtime()
    rt.execute("server = false; Network.simHold = true")
    rt.execute("module.pollSimHold(); module.pollSimHold()")
    assert rt.eval("#toasts") == 1
    rt.execute("Network.simHold = false; module.pollSimHold(); Network.simHold = true; module.pollSimHold()")
    assert rt.eval("#toasts") == 2, "a new wait is said again"


def test_the_server_itself_is_not_told():
    rt = runtime()
    rt.execute("Network.simHold = true; module.pollSimHold()")
    assert rt.eval("#toasts") == 0


def test_the_polls_are_wired_in():
    assert 'SafeCall("eventSync:pollServerWhere", module.pollServerWhere)' in EVENT_SYNC
    assert 'SafeCall("eventSync:pollSimHold", module.pollSimHold)' in EVENT_SYNC


# ------------------------------------------------------------------ the end of a run


RUN_OVER_ENV = """
runEndedNoticeMs = nil
over, warps = 0, {}
function onRunOver() over = over + 1 end
function moWarp(w, l, t) warps[#warps + 1] = { w, l, t } end
Network.phase = "ingame"
Network.backToLobby = function() end
"""


def run_over_rt(is_server):
    rt = runtime()
    rt.execute(RUN_OVER_ENV)
    rt.execute(f"server = {'true' if is_server else 'false'}; runActive = true")
    rt.execute(extract(EVENT_SYNC, "local function pollRunOver()") + "pollRunOverG = pollRunOver")
    return rt


def test_a_server_waits_for_the_relay_to_end_its_run():
    """It may still be finishing the run: its party's death is a few frames away."""
    rt = run_over_rt(True)
    for _ in range(9):
        rt.execute("pollRunOverG(); clock = clock + 1000")
    assert rt.eval("over") == 0 and rt.eval("#warps") == 0
    rt.execute("clock = clock + 1000; pollRunOverG()")
    assert rt.eval("over") == 1, "a relay that never says: it ends it itself, late"
    assert rt.eval("#warps") == 0, "not to the camp: pollPlayFlow decides where it goes"


def test_a_player_still_follows_the_room_after_three_seconds():
    rt = run_over_rt(False)
    rt.execute("pollRunOverG(); clock = clock + 3100; pollRunOverG()")
    assert rt.eval("#warps") == 1


# ------------------------------------------------------------------ the run's floor seeds


SEED_ENV = """
hostSeeds = {}
Network.hostSlot = function() return 5 end
Network.isWorldHost = function() return false end
"""


def seed_rt():
    rt = runtime()
    rt.execute(SEED_ENV)
    rt.execute(between(EVENT_SYNC, "local function onLevelSeed(payload, originSlot)",
                       "-- The per-floor levelseed rides the reliable ordered event channel")
               + "onLevelSeedG = onLevelSeed")
    return rt


def test_a_run_token_is_the_same_everywhere_and_differs_between_runs():
    rt = seed_rt()
    a = rt.eval("module.runTokenOf({ 4170369814, 841245276 })")
    assert a == rt.eval("module.runTokenOf({ 4170369814, 841245276 })")
    assert a != rt.eval("module.runTokenOf({ 4170369814, 841245277 })")
    assert 0 <= a < 2 ** 31
    assert rt.eval("module.runTokenOf(nil)") is None
    assert rt.eval("module.runTokenOf({ 'x', 1 })") is None


def test_a_seed_from_another_run_is_not_taken():
    rt = seed_rt()
    rt.execute("module.runToken = module.runTokenOf({ 1, 2 })")
    rt.execute("onLevelSeedG({ n = 3, a = 7, b = 9, r = module.runTokenOf({ 5, 6 }) }, 5)")
    assert rt.eval("hostSeeds[3]") is None, "the last run's 1-4 is not this run's"
    rt.execute("onLevelSeedG({ n = 3, a = 7, b = 9, r = module.runToken }, 5)")
    assert list(rt.eval("hostSeeds[3]").values()) == [7, 9]


def test_an_unmarked_seed_is_taken_as_before():
    rt = seed_rt()
    rt.execute("module.runToken = 77; onLevelSeedG({ n = 1, a = 3, b = 4 }, 5)")
    assert list(rt.eval("hostSeeds[1]").values()) == [3, 4]


def test_both_channels_carry_the_token_and_run_start_sets_it():
    assert 'Network.sendEvent("levelseed", { n = ord, a = seed[1], b = seed[2], r = module.runToken })' in EVENT_SYNC
    rebroadcast = extract(EVENT_SYNC, "local function pollRebroadcastSeed()")
    assert "r = module.runToken," in rebroadcast
    head = extract(EVENT_SYNC, "local function onRunStart(payload)")
    assert "module.runToken = module.runTokenOf(payload.seed)" in head
    assert head.index("module.runToken = ") < head.index("set_adventure_seed(")


# ------------------------------------------------------------------ a player who left


CUTOFF_ENV = """
observer, INPUT_DELAY = false, 8
seq, offset = 0, 0
module, Network = {}, { inputEpoch = 3 }
"""


def cutoff_rt():
    rt = lua()
    rt.execute(CUTOFF_ENV + extract(INPUT_SYNC, "local function pastCutoff(gone)") + "pastCutoffG = pastCutoff")
    return rt


@pytest.mark.parametrize("observer, s, f, past", [
    (False, 8, 50, False),  # a player who is not there yet: so did they for them (dev125)
    (True, 8, 50, False),   # the server a screen behind: they still played that screen
    (True, 9, 100, False),  # up to the cutoff: their real inputs
    (True, 9, 101, True),   # past it: stood still
    (True, 10, 0, True),    # a later screen: stood still
    (False, 9, 101, True),
    (False, 10, 0, True),
])
def test_a_departed_player_is_stood_still_only_past_their_cutoff(observer, s, f, past):
    rt = cutoff_rt()
    rt.execute(f"observer = {'true' if observer else 'false'}; seq, offset = {s}, {f}")
    assert rt.eval("pastCutoffG({ seq = 9, upto = 100 })") is past


def test_a_relay_without_fills_leaves_nobody_waiting_for_a_frame_no_one_sends():
    rt = cutoff_rt()
    rt.execute("Network.inputEpoch = nil; seq, offset = 8, 50")
    assert rt.eval("pastCutoffG({ seq = 9, upto = 100 })") is True
    rt.execute("observer = true")
    assert rt.eval("pastCutoffG({ seq = 9, upto = 100 })") is False


@pytest.mark.parametrize("frames, f, past", [
    (500, 0, True),    # the level went on past their last input: everyone waited there, and heard
    (102, 0, True),
    (101, 0, False),   # it ended with it: some walked on without having heard
    (101, 7, False),
    (90, 7, False),
    (90, 8, True),     # the first frame that needs their input: here everyone has
    (0, 7, False),     # a transition: its frames say nothing
    (0, 8, True),
])
def test_on_the_next_screen_they_are_gone_from_where_everyone_must_know(frames, f, past):
    rt = cutoff_rt()
    rt.execute(f"module.lastScreen = {{ seq = 9, n = {frames} }}; seq, offset = 10, {f}")
    for observer in ("false", "true"):
        rt.execute(f"observer = {observer}")
        assert rt.eval("pastCutoffG({ seq = 9, upto = 100 })") is past
    rt.execute("module.lastScreen = { seq = 10, n = 0 }; seq, offset = 11, 0")
    assert rt.eval("pastCutoffG({ seq = 9, upto = 100 })") is True, "a screen later at once"


@pytest.mark.parametrize("again, f, past", [
    (10, 7, False),  # they left after everybody was told to load it: some have it by then, and have not heard
    (10, 8, True),
    (-1, 0, True),   # before that: everybody knew it
    (4, 0, True),    # (it was another floor that was loaded again then)
])
def test_on_a_floor_that_is_loaded_again(again, f, past):
    """Its number comes after one that nobody was at (dev134)."""
    rt = cutoff_rt()
    rt.execute(f"module.lastScreen = {{ seq = 10, n = 0 }}; seq, offset = 11, {f}")
    gone = f"{{ seq = 3, upto = 100, again = {again} }}"
    assert rt.eval(f"pastCutoffG({gone})") is past
    rt.execute("module.lastScreen = { seq = 11, n = 0 }; seq, offset = 12, 0")
    assert rt.eval(f"pastCutoffG({gone})") is True, "and on the screen after it at once"


def test_nobody_gone_is_nobody_stood_still():
    assert cutoff_rt().eval("pastCutoffG(nil)") is False


def test_every_cutoff_decision_asks_the_same_question():
    """The gate's neutral input, the hide/kill/kit pass, and the checksum."""
    assert INPUT_SYNC.count("pastCutoff(gone)") == 4  # the definition and three uses
    assert INPUT_SYNC.count("offset > gone.upto") == 1
