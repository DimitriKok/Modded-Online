"""The game's half of a SIMULATION SERVER: server mode (`mo_server.on`).

A simulation server is this game run unattended, with no player of its own, as the
run host of a room it created (the server's half is in test_sim_server.py). On the
game's side that means:

  * the flag is read once, at load, and may carry a room code to ask for;
  * run_start names the run host (`host`), since the server has no slot in the
    roster to derive it from;
  * the lockstep gate runs as an OBSERVER: it records and sends no input, so nobody
    waits on it, and it applies everyone else's;
  * between runs it goes straight to the camp, with no character select to press
    through -- except from the death screen its party's wipe left it on, while the
    players may Quick-Restart from theirs (dev89, test_server_restart_path.py); and
    `run_over` ends a run it cannot otherwise see end.

Run:  python -m pytest tests/test_server_mode.py -q
"""

from __future__ import annotations

import pathlib

import lupa
import pytest

PACK = pathlib.Path(__file__).resolve().parent.parent
NET_CORE = (PACK / "src" / "netCore.lua").read_text(encoding="utf-8").replace("\r\n", "\n")
INPUT_SYNC = (PACK / "src" / "inputSync.lua").read_text(encoding="utf-8").replace("\r\n", "\n")
EVENT_SYNC = (PACK / "src" / "eventSync.lua").read_text(encoding="utf-8").replace("\r\n", "\n")
CAMP_PUPPETS = (PACK / "src" / "campPuppets.lua").read_text(encoding="utf-8").replace("\r\n", "\n")

NL = chr(10)


def extract(text: str, start: str) -> str:
    """A top-level function, from its first line to its closing `end`."""
    assert start in text, f"{start!r} not found"
    i = text.index(start)
    return text[i:text.index(NL + "end" + NL, i) + len(NL + "end" + NL)]


def lua():
    return lupa.LuaRuntime(unpack_returned_tuples=True)


# ------------------------------------------------------------------ the flag


@pytest.fixture
def flag_reader(tmp_path):
    def read(content):
        path = tmp_path / "mo_server.on"
        if content is not None:
            path.write_text(content, encoding="utf-8")
        rt = lua()
        rt.globals().FLAG = str(path)
        rt.execute("SERVER_FLAG = FLAG" + NL
                   + extract(NET_CORE, "local function readServerFlag()")
                   + "result = readServerFlag()")
        return rt.eval("result")
    return read


def test_no_flag_is_no_server_mode(flag_reader):
    assert flag_reader(None) is None


def test_an_empty_flag_is_server_mode_with_any_code(flag_reader):
    mode = flag_reader("")
    assert mode is not None
    assert mode["code"] is None


def test_the_flag_may_ask_for_a_code(flag_reader):
    assert flag_reader(" spel \n")["code"] == "SPEL"


@pytest.mark.parametrize("junk", ["SPELUNK", "AB1D", "ab"])
def test_a_code_that_is_not_four_letters_is_no_code(flag_reader, junk):
    mode = flag_reader(junk)
    assert mode is not None, "a bad code still means server mode"
    assert mode["code"] is None


def test_server_mode_creates_its_own_room_as_a_simulation_server():
    serve = extract(NET_CORE, "function module.serveRoom()")
    assert 'module.connect({ t = "create", sim = 1, code = code })' in serve
    assert "launchLocalServer" not in serve and "launchBridge" not in serve, (
        "an unattended machine runs its own server; nothing is launched for it"
    )


def test_an_idle_server_keeps_trying_to_open_its_room():
    tick = extract(NET_CORE, "local function tick()")
    idle = tick[:tick.index("    -- swap the queue first")]
    assert "module.isServer()" in idle and "module.serveRoom" in idle, (
        "after the room is lost (or before the server is up) it must come back by itself"
    )


# ------------------------------------------------------------------ run_start


def run_host_from(payload_lua: str, slot: int = 1) -> int:
    rt = lua()
    head = extract(EVENT_SYNC, "local function onRunStart(payload)")
    head = head[:head.index("    Network.phase = Network.PHASE.INGAME")] + "end" + NL
    rt.execute(f"Network = {{ slot = {slot}, isServer = function() return false end }}" + NL
               + "module = {}" + NL + extract(EVENT_SYNC, "function module.runTokenOf(seed)")
               + head + "onRunStartG = onRunStart")
    rt.execute("onRunStartG(" + payload_lua + ")")
    return int(rt.eval("Network.runHostSlot"))


def test_run_start_names_the_simulation_server_as_run_host():
    assert run_host_from('{ slots = { ["1"] = "A", ["2"] = "B" }, host = 5 }') == 5


def test_without_a_host_the_lowest_slot_is_still_run_host():
    """An older server sends no `host`: nothing changes."""
    assert run_host_from('{ slots = { ["2"] = "A", ["3"] = "B" } }', slot=3) == 2


# ------------------------------------------------------------------ the gate

SESSION_ENV = """
active = false
observer = false
myCoopIndex = 1
DesyncLog = nil
function dbgf() end
function set_camera_layer_control_enabled() end
module = { menuAhead = {} }
Network = { slot = 1, isServer = function() return serverMode end }
serverMode = false
serverLink = {}
"""


def session(my_slot: int, server: bool):
    rt = lua()
    rt.execute(SESSION_ENV)
    constants = INPUT_SYNC[INPUT_SYNC.index("local DEFAULT_INPUT_DELAY ="):
                           INPUT_SYNC.index("local INPUT_DELAY =")]
    rt.execute(constants + extract(INPUT_SYNC, "function module.beginSession(slots, delay, order)"))
    rt.execute(extract(INPUT_SYNC, "function module.isObserver()"))
    rt.execute(f"Network.slot = {my_slot}; serverMode = {'true' if server else 'false'}")
    rt.execute('module.beginSession({ ["1"] = "A", ["2"] = "B" }, 6)')
    return rt


def test_a_simulation_server_watches():
    rt = session(5, server=True)
    assert rt.eval("module.isObserver()") is True
    assert rt.eval("Network.myCoopIndex") is None, "it has no spelunker to act for"
    assert rt.eval("inputBuf[5]") is None, "it records no input"
    assert sorted(rt.eval("coopSlots").values()) == [1, 2]


def test_a_player_never_watches():
    rt = session(2, server=False)
    assert rt.eval("module.isObserver()") is False
    assert int(rt.eval("Network.myCoopIndex")) == 2


def test_a_player_left_out_of_the_roster_is_not_made_a_watcher():
    """A botched join must still hold the gate, as it always did."""
    rt = session(3, server=False)
    assert rt.eval("module.isObserver()") is False


def test_a_server_in_the_roster_would_still_play():
    rt = session(2, server=True)
    assert rt.eval("module.isObserver()") is False


def test_the_gate_records_nothing_for_a_watcher():
    """...nor during a rollback's replay (dev90): those frames were recorded and sent. Nor
    while a game catches up (dev127): nobody pressed anything between those frames."""
    pre = extract(INPUT_SYNC, "local function preUpdate()")
    guard = pre.index("    if not observer and not replaying and not forwarding then")
    wait = pre.index("    -- everyone's input for THIS frame must be present")
    record = pre.index("myBuf[seq][target] = packRecord(raw, menuField)")
    send = pre.index("sendRecentInputs()")
    assert guard < record < wait and guard < send < wait, (
        "recording and sending this machine's input must be skipped for a watcher, "
        "and waiting on everyone else's must not"
    )


def test_ending_the_session_clears_the_watcher():
    end = extract(INPUT_SYNC, "function module.endSession()")
    assert "observer = false" in end


def test_a_mods_write_is_never_taken_as_the_watchers_input():
    guard = extract(INPUT_SYNC, "local function lateInputGuard()")
    assert "coopIndex == myCoopIndex and not observer" in guard


# ------------------------------------------------------------------ between runs

PLAY_FLOW_ENV = """
SCREEN = { MENU = 4, CAMP = 11, LEVEL = 12, DEATH = 14 }
FADE = { NONE = 0 }
THEME = { DWELLING = 1, BASE_CAMP = 17 }
launchedPlayFlow = false
playFlowReadyMs = nil
decideLeaveAtMs = nil
now = 0
function get_ms() return now end
screen = 4
loading = 0
function get_local_state() return { screen = screen, loading = loading, items = { player_select = {} } } end
warps = {}
function moWarp(w, l, t) warps[#warps + 1] = { w, l, t } end
played = 0
function play_adventure() played = played + 1 end
function toast() end
function JournalUI() return nil end
server = true
Network = { phase = "lobby", PHASE = { LOBBY = "lobby" }, isServer = function() return server end }
"""


def play_flow(server: bool):
    rt = lua()
    rt.execute(PLAY_FLOW_ENV)
    rt.execute(extract(EVENT_SYNC, "local function pollPlayFlow()") + "pollPlayFlowG = pollPlayFlow")
    rt.execute(f"server = {'true' if server else 'false'}")
    return rt


def settle(rt):
    rt.execute("pollPlayFlowG()")
    rt.execute("now = now + 1500")
    rt.execute("pollPlayFlowG()")


@pytest.mark.parametrize("where", ["SCREEN.MENU", "SCREEN.LEVEL"])
def test_a_simulation_server_goes_straight_to_the_camp(where):
    rt = play_flow(server=True)
    rt.execute(f"screen = {where}")
    settle(rt)
    assert int(rt.eval("played")) == 0, "nobody is there to pick a character"
    assert rt.eval("#warps") == 1
    assert list(rt.eval("warps[1]").values()) == [1, 1, 17]


def test_a_simulation_server_on_its_death_screen_asks_whether_to_stay():
    """The party may Quick-Restart from theirs: see test_server_restart_path.py."""
    body = extract(EVENT_SYNC, "local function pollPlayFlow()")
    assert "state.screen == SCREEN.DEATH and module.serverStaysOnDeath()" in body


def test_a_simulation_server_already_in_the_camp_stays_put():
    rt = play_flow(server=True)
    rt.execute("screen = SCREEN.CAMP")
    settle(rt)
    assert rt.eval("#warps") == 0


def test_a_simulation_server_never_warps_mid_fade():
    rt = play_flow(server=True)
    rt.execute("loading = 1")
    settle(rt)
    assert rt.eval("#warps") == 0


def test_a_player_still_gets_character_select():
    rt = play_flow(server=False)
    settle(rt)
    assert int(rt.eval("played")) == 1
    assert rt.eval("#warps") == 0


RUN_OVER_ENV = """
Network = { PHASE = { LOBBY = "lobby" }, phase = "ingame", playerNames = { ["1"] = "A" } }
server = true
inRun = true
function Network.isServer() return server end
function Network.isInRun() return inRun end
cleared, ended = 0, 0
function clearRunState() cleared = cleared + 1 end
InputSync = { endSession = function() ended = ended + 1 end }
function toast() end
"""


def run_over(server: bool, in_run: bool = True):
    rt = lua()
    rt.execute(RUN_OVER_ENV)
    rt.execute(extract(EVENT_SYNC, "local function onRunOver()") + "onRunOverG = onRunOver")
    rt.execute(f"server = {'true' if server else 'false'}; inRun = {'true' if in_run else 'false'}")
    rt.execute("onRunOverG({})")
    return rt


def test_run_over_ends_the_simulation_servers_run():
    rt = run_over(server=True)
    assert int(rt.eval("cleared")) == 1 and int(rt.eval("ended")) == 1
    assert rt.eval("Network.phase") == "lobby"


def test_run_over_never_touches_a_players_run():
    rt = run_over(server=False)
    assert int(rt.eval("cleared")) == 0 and int(rt.eval("ended")) == 0
    assert rt.eval("Network.phase") == "ingame"


def test_run_over_is_registered():
    assert 'Network.onEvent("run_over", onRunOver)' in EVENT_SYNC


def test_a_simulation_server_shows_no_camp_puppet():
    send = extract(CAMP_PUPPETS, "local function sendTick()")
    assert send.index("Network.isServer()") < send.index("Network.sendWorld"), (
        "its camp spelunker is nobody's and must not walk about in the players' camps"
    )


def test_a_first_floor_size_difference_can_be_reported_again_after_restart():
    rt = session(1, False)
    rt.execute('module.modSizeMismatchSeq = 1; module.beginSession({ ["1"] = "A", ["2"] = "B" }, 6)')
    assert rt.eval("module.modSizeMismatchSeq") is None


def test_three_frame_delay_is_adopted_by_players_and_observer():
    for slot in (1, 2, 5):
        rt = session(slot, slot == 5)
        rt.execute('module.beginSession({ ["1"] = "A", ["2"] = "B" }, 3)')
        assert rt.eval("INPUT_DELAY") == 3
        assert rt.eval("REDUNDANCY") >= 12
