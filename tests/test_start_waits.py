"""A run is asked for as soon as everybody has the progress that it is played on (`SaveShare.mayStart`), and again until it is there.

There are three ways to ask: the host's door in a private room, everybody ready in a public one, and a quick restart. What `mayStart` itself waits
for is in tests/test_whose_progress.py.

Run:  python -m pytest tests/test_start_waits.py -q
"""

from __future__ import annotations

import pathlib

import lupa
import pytest

PACK = pathlib.Path(__file__).resolve().parent.parent
EVENT_SYNC = (PACK / "src" / "eventSync.lua").read_text(encoding="utf-8")


def extract(start: str) -> str:
    """One top-level function, verbatim: from its header to the first column-0 `end`."""
    i = EVENT_SYNC.index(start)
    return EVENT_SYNC[i:EVENT_SYNC.index("\nend\n", i) + len("\nend\n")]


ENV = """
module = { screenClass = function() return "death" end }
clock, sent, toasts, asks, faults = 100000, {}, {}, 0, 0
function get_ms() return clock end
function toast(text) toasts[#toasts + 1] = text end
function SafeCall(_, fn, ...)
    local got = table.pack(pcall(fn, ...))
    if got[1] then return table.unpack(got, 2, got.n) end
    faults = faults + 1
end
has = false               -- does everybody have it?
SaveShare = { mayStart = function() asks = asks + 1 return has end }
Network = {
    PHASE = { LOBBY = 1, INGAME = 2 }, phase = 1, lobbyPlayers = { { slot = 1 }, { slot = 2 } },
    isActive = function() return true end, isInRun = function() return false end, isHost = function() return host end,
    isServer = function() return false end, isPublicRoom = function() return public end,
    requestStart = function(dest) sent[#sent + 1] = { at = clock, dest = dest } end,
    requestRestart = function(n, from) sent[#sent + 1] = { at = clock, n = n, from = from } end,
    endAnswer = function() return ended end, roomStarted = false, inputEpoch = 1, -- (the run that we were in last)
}
host, public, ready, same = true, false, true, true
SCREEN = { CAMP = 11, DEATH = 14 }
function get_local_state() return { screen = SCREEN.DEATH } end
startRequested, myReadyDest, lastAutoStartMs = false, nil, -1000
runActive, awaitingRestartUntil, lastResyncMs, restartNonce, restartResendMs = false, 0, 0, nil, 0
function everyoneReady() return ready end
function everyoneSameDest() return same end
function restartRefused() return false end
"""


@pytest.fixture
def rt():
    rt = lupa.LuaRuntime(unpack_returned_tuples=True)
    rt.execute(ENV)
    rt.execute(extract("function module.everybodyHasIt()") + extract("function module.pollStartResend()")
               + extract("function module.runWithoutUs()")
               + extract("local function pollAutoStart()") + extract("local function hostBeginRestart()")
               + extract("local function pollRestartResend()")
               + "polls = { door = module.pollStartResend, public = pollAutoStart, restart = pollRestartResend }"
               + " function restart() hostBeginRestart() end"
               + " function door() startRequested, module.startAsked = true, {} module.pollStartResend() end")
    return rt


def frames(rt, way, count, ms=16):
    rt.eval("function(way, count, ms) for _ = 1, count do clock = clock + ms polls[way]() end end")(way, count, ms)


def begin(rt, way):
    if way == "public":
        rt.execute("public = true; polls.public()")
    else:
        rt.eval(way)()


WAYS = ["door", "public", "restart"]


@pytest.mark.parametrize("way", WAYS)
def test_nothing_is_asked_for_before_everybody_has_it(rt, way):
    begin(rt, way)
    frames(rt, way, 100)
    assert rt.eval("#sent") == 0 and rt.eval("asks") >= 100, "it is looked at in every frame"
    rt.execute("has = true")
    frames(rt, way, 1)
    assert rt.eval("#sent") == 1
    frames(rt, way, 30)
    assert rt.eval("#sent") == 1, "and once is enough for now"


@pytest.mark.parametrize("way", WAYS)
def test_everybody_has_it_already(rt, way):
    rt.execute("has = true")
    begin(rt, way)
    assert rt.eval("#sent") == 1 and rt.eval("sent[1].at") == 100_000


@pytest.mark.parametrize("way, every", [("door", 1000), ("public", 1000), ("restart", 1500)])
def test_a_request_may_be_lost(rt, way, every):
    rt.execute("has = true")
    begin(rt, way)
    frames(rt, way, 40, 100)
    at = [rt.eval("sent[%d].at" % n) for n in range(1, int(rt.eval("#sent")) + 1)]
    assert at == list(range(100_000, 104_001, every))
    rt.execute("has = false")
    frames(rt, way, 20, 100)
    assert rt.eval("#sent") == len(at), "somebody has come since, and does not have it yet"


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("what", ["SaveShare.mayStart = function() error('a fault of ours') end", "SaveShare = nil"])
def test_a_fault_in_there_keeps_nobody_from_playing(rt, way, what):
    rt.execute(what)
    begin(rt, way)
    assert rt.eval("#sent") == 1


# ------------------------------------------------------------------ the host's door


def test_the_time_for_an_answer_begins_with_the_question(rt):
    begin(rt, "door")
    frames(rt, "door", 80, 100)
    rt.execute("has = true")
    frames(rt, "door", 100, 100)
    assert rt.eval("module.startAsked ~= nil and #toasts") == 0
    frames(rt, "door", 2, 100)
    assert rt.eval("module.startAsked") is None and rt.eval("startRequested") is False
    assert rt.eval("toasts[1]") == "The server does not answer"


def test_nor_does_it_run_while_somebody_who_comes_gets_it(rt):
    """The host has asked, and somebody presses JOIN. The relay begins nothing before the host's game has heard of them (`ln`), and what the mods are on
    goes out once more."""
    rt.execute("has = true")
    begin(rt, "door")
    rt.execute("has = false")
    frames(rt, "door", 300, 100)
    assert rt.eval("module.startAsked ~= nil and #toasts") == 0 and rt.eval("#sent") == 1
    rt.execute("has = true")
    frames(rt, "door", 95, 100)
    assert rt.eval("#sent") > 5 and rt.eval("module.startAsked ~= nil and #toasts") == 0
    frames(rt, "door", 10, 100)
    assert rt.eval("module.startAsked") is None and rt.eval("toasts[1]") == "The server does not answer"


def test_an_answer_from_before_it_does_not_count(rt):
    """What the relay has refused last can be from the evening before."""
    rt.execute("Network.lastErrorCode = 'not_all_ready'")
    begin(rt, "door")
    frames(rt, "door", 10)
    rt.execute("has = true")
    frames(rt, "door", 1)
    assert rt.eval("#sent") == 1 and rt.eval("#toasts") == 0
    frames(rt, "door", 1)       # (it is cleared as the request goes, `Network.requestStart`. So this is the answer to that one)
    assert rt.eval("module.startAsked") is None and "pick a character" in rt.eval("toasts[1]")


@pytest.mark.parametrize("what", ["Network.phase = Network.PHASE.INGAME", "startRequested = false", "Network.phase = 0"])
@pytest.mark.parametrize("has", [False, True])
def test_it_is_over(rt, what, has):
    """The run is there, or they have left the camp. Or their line is gone, and the game says hello again."""
    rt.execute("has = %s" % str(has).lower())
    begin(rt, "door")
    before = rt.eval("#sent")
    rt.execute(what)
    rt.execute("has = true")
    frames(rt, "door", 50, 100)
    assert rt.eval("#sent") == before and rt.eval("module.startAsked") is None
    assert rt.eval("startRequested") is False, "the door is there for another press"


def test_the_relay_holds_the_start_for_the_room_s_server(rt):
    """It has it by then. (Protocol: `hold` in the lobby.)"""
    rt.execute("has = true")
    begin(rt, "door")
    rt.execute("Network.simHold = true")
    frames(rt, "door", 50, 100)
    assert rt.eval("#sent") == 1


# ------------------------------------------------------------------ a public room


@pytest.mark.parametrize("not_yet", ["host = false", "ready = false", "same = false", "Network.lobbyPlayers = { { slot = 1 } }",
                                     "Network.isInRun = function() return true end", "Network.phase = 2"])
def test_a_public_room_that_is_not_ready_does_not_even_look(rt, not_yet):
    """The host says all of it anew as soon as somebody looks (`mayStart`)."""
    rt.execute("has = true; " + not_yet)
    begin(rt, "public")
    frames(rt, "public", 50, 100)
    assert rt.eval("#sent") == 0 and rt.eval("asks") == 0


# ------------------------------------------------------------------ a quick restart


def test_a_quick_restart_is_one_however_long_it_waits(rt):
    """The relay knows it by its number."""
    begin(rt, "restart")
    frames(rt, "restart", 200)
    rt.execute("has = true")
    frames(rt, "restart", 300)
    assert rt.eval("#sent") > 2
    assert len({rt.eval("sent[%d].n" % n) for n in range(1, int(rt.eval("#sent")) + 1)}) == 1


def test_and_it_is_not_asked_for_for_ever(rt):
    """The time for an answer begins with the question here too. (How long that can take is `mayStart`'s.)"""
    begin(rt, "restart")
    frames(rt, "restart", 200, 100)
    rt.execute("has = true")
    frames(rt, "restart", 99, 100)
    assert rt.eval("#sent") == 7 and rt.eval("restartNonce") is not None and rt.eval("#toasts") == 0
    frames(rt, "restart", 100, 100)
    assert rt.eval("#sent") == 7 and rt.eval("restartNonce") is None
    assert list(rt.eval("toasts").values()) == ["The server does not answer"], "they stand there, and would wait for it"


def test_somebody_who_comes_meanwhile_gives_it_more_time(rt):
    """It has been asked for, and the request and somebody's JOIN have crossed each other. They get what the mods are on, which takes a while if that is
    much. Until then nobody gives up: the player has pressed it, and would not know that they have to press it again."""
    rt.execute("has = true")
    begin(rt, "restart")
    rt.execute("has = false")
    frames(rt, "restart", 300, 100)
    assert rt.eval("restartNonce") is not None and rt.eval("#sent") == 1
    rt.execute("has = true")
    frames(rt, "restart", 95, 100)
    assert rt.eval("#sent") > 5 and rt.eval("restartNonce") is not None and rt.eval("#toasts") == 0
    frames(rt, "restart", 10, 100)
    assert rt.eval("restartNonce") is None and rt.eval("#toasts") == 1


@pytest.mark.parametrize("room, waits", [("nil", True), ("true", True), ("false", False)])
def test_it_is_pressed_before_the_run_is_over_on_the_others_games(rt, room, waits):
    """The relay cannot begin another one yet. One press is enough all the same. (`ended`: its last answer to how that run went on. It is not asked again
    once the room is a lobby.)"""
    rt.execute("has, ended, Network.roomStarted = true, 'wait', " + room)
    begin(rt, "restart")
    frames(rt, "restart", 400, 100)
    if not waits:
        assert rt.eval("restartNonce") is None
        return
    asked = int(rt.eval("#sent"))
    assert rt.eval("restartNonce") is not None and asked > 20 and rt.eval("#toasts") == 0, "it asks all the time"
    rt.execute("ended = 'over'")
    frames(rt, "restart", 95, 100)
    assert rt.eval("restartNonce") is not None and rt.eval("#sent") > asked
    frames(rt, "restart", 10, 100)
    assert rt.eval("restartNonce") is None and rt.eval("#toasts") == 1


@pytest.mark.parametrize("asked", [False, True])
def test_whoever_leaves_the_room_asks_for_nothing_any_more(rt, asked):
    rt.execute("has = %s" % str(asked).lower())
    begin(rt, "restart")
    before = rt.eval("#sent")
    rt.execute("Network.isActive = function() return false end; has = true")
    frames(rt, "restart", 1)
    assert rt.eval("restartNonce") is None and rt.eval("get_ms() >= awaitingRestartUntil"), "nor does any press wait for that one"
    rt.execute("Network.isActive = function() return true end")     # (another room, a moment later)
    frames(rt, "restart", 200, 100)
    assert rt.eval("#sent") == before and rt.eval("#toasts") == 0
