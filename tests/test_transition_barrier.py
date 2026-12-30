"""Tests the transition exit barrier -- nobody leaves a transition alone.

Two machines enter a transition on the same frame and leave it on different ones.
From the two-machine capture: both logged the transition at seq:offset 7:873, then
the peer left at 8:259 while the host was still standing there, stalling at 8:265 on
inputs that were never coming. Entering is lockstepped; LEAVING was not, because
each machine walks out when its own player finishes with Mama Tunnel.

The cost was not the gap itself. The peer generated 2-1 alone, the stall detector
resync-warped the party to 2-1, and the peer generated 2-1 A SECOND TIME -- and the
HD mod builds levels in Lua and advances its own state doing it, so the peer's
second 2-1 was a different world (FLOOR DESYNC seq=17: seed matching, entities not).

Run:  python -m pytest tests/test_transition_barrier.py -q
"""

from __future__ import annotations

import pathlib

import lupa

PACK = pathlib.Path(__file__).resolve().parent.parent
EVENT_SYNC = (PACK / "src" / "eventSync.lua").read_text(encoding="utf-8")
NL = chr(10)


def _part(start, last):
    """From `start` to the end of the function `last`."""
    end = EVENT_SYNC.index(NL + "end" + NL, EVENT_SYNC.index(last)) + len(NL + "end" + NL)
    return EVENT_SYNC[EVENT_SYNC.index(start):end]


def _block():
    return (_part("function module.warpIsUnderWay()", "function module.warpIsUnderWay()")
            + _part("local MENU_SCREENS = {}", "function module.noteGoing(state)")
            + _part("local tbar = {", "function module.holdTransitionExit()"))


ENV = """
runActive = true
SCREEN = {TRANSITION = 13, LEVEL = 12, OPTIONS = 5, PLAYER_PROFILE = 6, LEADERBOARD = 7}
FADE = {NONE = 0}
nowValue = 0
suppressWarpUntil = 0 -- an upvalue of the whole file: when our own warp is in flight
sent = {}
logLines = {}
stateTable = {screen = 13, screen_next = 12, level_count = 4, loading = 2, pause = 0}
function get_ms() return nowValue end
function get_local_state() return stateTable end
module = {}
DesyncLog = {event = function(fmt) logLines[#logLines + 1] = fmt end}
InputSync = {wiped = function() return false end} -- whoever stands on a transition is alive
Network = {
    isInRun = function() return true end,
    slot = 1,
    coopSlots = {1, 2},
    sendEvent = function(k, p) sent[#sent + 1] = {k = k, p = p} end,
}
"""


def runtime():
    rt = lupa.LuaRuntime(unpack_returned_tuples=True)
    rt.execute(ENV)
    rt.execute(_block())
    return rt


def frame(rt):
    """One more engine frame, changing nothing else.

    The tests that shipped dev48 called `leaving()` repeatedly, which re-set
    screen_next to LEVEL every time -- and that is precisely what hid the deadlock,
    because it papered over the barrier's own early return. Real frames do not do
    that, so these do not either.
    """
    rt.execute("module.holdTransitionExit()")


def leaving(rt):
    """The engine commits to leaving the transition."""
    rt.execute("stateTable.screen = SCREEN.TRANSITION")
    rt.execute("stateTable.screen_next = SCREEN.LEVEL")
    rt.execute("stateTable.loading = 2")
    frame(rt)


def held(rt):
    return int(rt.eval("stateTable.screen_next")) == int(rt.eval("SCREEN.TRANSITION"))


def test_a_machine_that_finishes_first_is_held():
    rt = runtime()
    leaving(rt)
    assert held(rt), (
        "the peer walked out of the transition alone -- it will generate the next "
        "floor by itself and then a second time when the resync warp lands")
    assert int(rt.eval("stateTable.loading")) == 0, "the fade was left running"
    assert rt.eval("module.transitionHolding()") is True


def test_the_barrier_keeps_evaluating_while_it_holds():
    """dev48's deadlock, pinned.

    The hold sets screen_next back to TRANSITION, and the early return at the top
    then matched on the very next frame -- so the barrier ran ONCE. Readiness was
    never re-checked, the resend never fired, the give-up timer never ran, and two
    machines held each other forever. Both logs showed the pair announcing the hold
    on the identical frame and neither ever releasing.
    """
    rt = runtime()
    leaving(rt)
    frame(rt)
    frame(rt)
    assert held(rt), "released with nobody else ready"
    rt.execute("module.onTransitionReady({k = 4}, 2)")
    frame(rt)
    assert not held(rt), (
        "the barrier evaluated once and deadlocked: readiness arrived and the hold "
        "was never reconsidered")


def test_releasing_puts_back_the_screen_change_it_paused():
    """Dropping the override is not enough. We overwrote the engine's screen_next
    and loading, so without restoring them the transition it had already committed
    to never happens and the player must walk into the door a second time."""
    rt = runtime()
    leaving(rt)
    rt.execute("module.onTransitionReady({k = 4}, 2)")
    frame(rt)
    assert int(rt.eval("stateTable.screen_next")) == int(rt.eval("SCREEN.LEVEL")), (
        "the engine's destination was not restored")
    assert int(rt.eval("stateTable.loading")) == 2, "the load fade was not restored"


def test_it_is_released_once_the_other_player_is_ready_too():
    rt = runtime()
    leaving(rt)
    rt.execute("module.onTransitionReady({k = 4}, 2)")
    frame(rt)
    assert not held(rt), "everyone was ready and the machine was still held"
    assert rt.eval("module.transitionHolding()") is False


def test_a_machine_not_trying_to_leave_is_never_touched():
    rt = runtime()
    rt.execute("stateTable.screen = SCREEN.TRANSITION")
    rt.execute("stateTable.screen_next = SCREEN.TRANSITION")
    rt.execute("stateTable.loading = 2")
    frame(rt)
    assert int(rt.eval("stateTable.loading")) == 2, "a settling transition was disturbed"
    assert int(rt.eval("#sent")) == 0, "announced readiness before being ready"


def test_readiness_for_a_different_transition_does_not_release_this_one():
    """Otherwise the NEXT transition is released by the previous one's signal, and
    the barrier silently stops existing after the first floor."""
    rt = runtime()
    rt.execute("module.onTransitionReady({k = 3}, 2)")  # the previous transition
    leaving(rt)
    assert held(rt)


def test_the_hold_gives_up_rather_than_freezing_the_party_forever():
    """A player who crashed or alt-F4'd will never signal. Driven by plain frames,
    because that is what the real thing gets."""
    rt = runtime()
    leaving(rt)
    assert held(rt)
    rt.execute("nowValue = 19000")
    frame(rt)
    assert held(rt), "gave up too early"
    rt.execute("nowValue = 21000")
    frame(rt)
    assert not held(rt), "the party is frozen on the transition with no way out"
    lines = list(rt.eval("logLines").values())
    assert any("gave up" in l for l in lines), (
        "gave up without saying so in the log: %r" % lines)
    assert rt.eval("module.transitionHolding()") is False
    assert int(rt.eval("stateTable.screen_next")) == int(rt.eval("SCREEN.LEVEL")), (
        "gave up without putting the engine's screen change back")


def test_giving_up_does_not_immediately_re_hold():
    rt = runtime()
    leaving(rt)
    rt.execute("nowValue = 21000")
    frame(rt)
    assert not held(rt)
    rt.execute("nowValue = 22000")
    frame(rt)
    frame(rt)
    assert not held(rt), "re-held the transition it had already given up on"


def test_a_player_who_left_the_run_is_not_waited_for():
    rt = runtime()
    rt.execute("Network.coopSlots = {1}")
    leaving(rt)
    assert not held(rt), "held for a slot that is no longer in the run"


def test_readiness_is_re_announced_while_waiting():
    """Once, then on a slow cadence -- for a peer that joined the roster late. The
    dev48 capture showed `next cseq out 3` for a whole session, i.e. it never
    re-announced at all."""
    rt = runtime()
    leaving(rt)
    frame(rt)
    frame(rt)
    assert int(rt.eval("#sent")) == 1, "spammed the event channel"
    assert rt.eval("sent[1].k") == "tready"
    assert int(rt.eval("sent[1].p.k")) == 4
    rt.execute("nowValue = 2000")
    frame(rt)
    assert int(rt.eval("#sent")) == 2, "never re-announced while holding"


def test_it_runs_from_pre_update_the_only_callback_that_fires_during_a_fade():
    input_sync = (PACK / "src" / "inputSync.lua").read_text(encoding="utf-8")
    assert 'SafeCall("inputSync:holdTransitionExit", EventSync.holdTransitionExit)' in input_sync


def test_the_player_is_told_they_are_waiting():
    menu = (PACK / "src" / "menuUI.lua").read_text(encoding="utf-8")
    assert "EventSync.transitionHolding()" in menu
    assert "InputSync.isStalled() or holding" in menu


# ------------------------------------------------------- our own warp (dev78)
#
# Room VOYY: the stall detector resync-warped the party from 4-2 while the host
# stood on the transition after it and the peer was still on the level. The barrier
# took the warp's screen change for the host walking out, and held it -- for a
# "ready" from a peer that never reached the transition. Twenty seconds, while the
# peer sat on the warped 4-3 waiting for the host's inputs; they left the run.

def our_warp(rt, at_ms=0):
    """pollMoWarp: suppressWarpUntil = get_ms() + 3000, then warp() sets its own
    screen change."""
    rt.execute(f"nowValue = {at_ms}; suppressWarpUntil = {at_ms} + 3000")
    rt.execute("stateTable.screen = SCREEN.TRANSITION")
    rt.execute("stateTable.screen_next = SCREEN.LEVEL")
    rt.execute("stateTable.loading = 1")


def test_our_own_warp_off_a_transition_is_not_held():
    rt = runtime()
    our_warp(rt)
    frame(rt)
    assert not held(rt), "our own resync warp was held, waiting for a ready that cannot come"
    assert int(rt.eval("stateTable.loading")) == 1, "the warp's load was cancelled"
    assert rt.eval("module.transitionHolding()") is False
    assert int(rt.eval("#sent")) == 0, (
        "announced ready: a machine still holding would leave through its door ahead "
        "of its own warp, and build the floor twice")


def test_a_hold_already_in_place_lets_our_warp_through_and_keeps_its_screen_change():
    """Holding for the door, then the resync lands: release, and do NOT put the
    door's screen change back -- that would cancel the warp."""
    rt = runtime()
    leaving(rt)
    assert held(rt)
    our_warp(rt, at_ms=500)
    rt.execute("stateTable.screen_next = 7")  # whatever the warp asked for
    frame(rt)
    assert int(rt.eval("stateTable.screen_next")) == 7, "the door's screen change overwrote the warp's"
    assert int(rt.eval("stateTable.loading")) == 1
    assert rt.eval("module.transitionHolding()") is False
    lines = [str(l) for l in rt.eval("logLines").values()]
    assert any("our own warp" in l for l in lines), lines


def test_after_our_warp_this_transition_is_never_held_again():
    rt = runtime()
    our_warp(rt)
    frame(rt)
    rt.execute("nowValue = 5000")  # the warp window is over, still the same transition
    leaving(rt)
    assert not held(rt)


def test_the_next_transition_is_held_as_usual():
    rt = runtime()
    our_warp(rt)
    frame(rt)
    rt.execute("nowValue = 60000; stateTable.level_count = 5")
    leaving(rt)
    assert held(rt), "the barrier stopped working after one warp"


def test_the_warp_window_is_the_one_our_warps_open():
    event_sync = (PACK / "src" / "eventSync.lua").read_text(encoding="utf-8")
    at = event_sync.index("local function pollMoWarp()")
    body = event_sync[at:event_sync.index("\nend\n", at)]
    assert "suppressWarpUntil = get_ms() + 3000" in body
    assert body.index("suppressWarpUntil = get_ms() + 3000") < body.index("warp(dest.w, dest.l, dest.t)")


def test_a_player_who_has_left_is_not_waited_for():
    """Room XYSS (dev94): player 2's game closed as they went through the exit of 1-1.
    The relay dropped them (player_left: marked gone, still in the run's roster), and
    player 1 and the server reached the transition and stood there, "waiting for the
    other players before leaving", for a ready that could never come -- until the
    20 s give-up, a frozen screen with no way out for the one player still playing."""
    rt = runtime()
    rt.execute("InputSync.isGone = function(netSlot) return netSlot == 2 end")
    leaving(rt)
    assert not held(rt), "held on the transition for a player who has left the run"
    assert rt.eval("module.transitionHolding()") is False


def test_everyone_still_in_the_run_is_waited_for():
    rt = runtime()
    rt.execute("InputSync.isGone = function(netSlot) return false end")
    leaving(rt)
    assert held(rt), "a player who is still playing was not waited for"
    rt.execute("module.onTransitionReady({k = 4}, 2)")
    frame(rt)
    assert not held(rt)
