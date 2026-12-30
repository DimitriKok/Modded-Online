"""The snapshot experiment (`mo_snapshot.on`, src/snapshotProbe.lua).

Run against a fake engine that has save states: a world of entities that moves one
step per simulated frame, player 1 driven by the pad. The real questions (does the
engine's save state restore everything; does the world replay to the same place;
what does a snapshot look like on two machines) need the real game. What is tested
here is that the experiment asks them correctly:

  * the replay feeds the RECORDED inputs, not the pad, on exactly the frames
    recorded, so a faithful engine replays to an identical world;
  * an engine whose load misses something is reported, naming the field;
  * a hosted mod's state, which no save state restores, is reported apart;
  * it never round-trips inside a room, and says so when there is no save API;
  * the networked dumps land on the same lockstep frame and diff cleanly with
    tools/snapshot_diff.py.

Run:  python -m pytest tests/test_snapshot_probe.py -q
"""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys

import lupa
import pytest

PACK = pathlib.Path(__file__).resolve().parent.parent
PROBE = (PACK / "src" / "snapshotProbe.lua").read_text(encoding="utf-8")
DIFF_TOOL = PACK / "tools" / "snapshot_diff.py"

ENGINE = r"""
SCREEN = { MENU = 4, CAMP = 11, LEVEL = 12 }
FADE = { NONE = 0 }
MASK = { ANY = 0 }
LAYER = { BOTH = -128 }
ON = { POST_UPDATE = 10 }
function SafeCall(_, fn, ...) return fn(...) end
function PackPath(rest) return DIR .. "/" .. rest end
callbacks = {}
function set_callback(fn, kind) callbacks[#callbacks + 1] = fn return #callbacks end

-- the world: entities keyed by uid, and the run's state
world = {}
state = {
    screen = SCREEN.LEVEL, loading = FADE.NONE, world = 1, level = 2, theme = 1,
    level_count = 1, time_level = 0, time_total = 0, pause = 0,
    player_inputs = { player_slots = { { buttons_gameplay = 0, buttons = 0 } } },
}
function get_local_state() return state end
function get_entities_by() local t = {} for uid in pairs(world) do t[#t + 1] = uid end table.sort(t) return t end
function get_entity(uid) return world[uid] end
prngState = 1
prng = { get_pair = function(_, class) return prngState + class, prngState * 3 end }
function get_adventure_seed() return 11, 22 end

world[0] = { uid = 0, type = { id = 194 }, x = 10.0, y = 5.0, layer = 0, health = 4, velocityx = 0.0 }
world[7] = { uid = 7, type = { id = 220 }, x = 3.25, y = 1.0, layer = 0, velocityx = 0.125 }
world[9] = { uid = 9, type = { id = 400 }, x = 0.0, y = 0.0, layer = 1, timer = 0 }

-- one simulated frame: the player walks by its input, the rest by themselves
function step()
    if state.pause ~= 0 then return end
    local input = state.player_inputs.player_slots[1].buttons_gameplay
    local p = world[0]
    p.velocityx = (input & 1 ~= 0) and 0.5 or ((input & 2 ~= 0) and -0.5 or 0.0)
    p.x = p.x + p.velocityx
    world[7].x = world[7].x + world[7].velocityx
    world[9].timer = world[9].timer + 1
    prngState = (prngState * 1103515245 + 12345 + input) % 2147483648
    state.time_level = state.time_level + 1
    state.time_total = state.time_total + 1
    modFrames = (modFrames or 0) + 1  -- a hosted mod's own Lua counter
end
ModHost = { runStateDigest = function() return modTracked and modFrames or nil end }

local function copy(v)
    if type(v) ~= "table" then return v end
    local out = {}
    for k, x in pairs(v) do out[k] = copy(x) end
    return out
end
saved = {}
leaky = nil   -- a field the load forgets to put back, to test the report
saves, loads = 0, 0
function save_state(slot)
    saves = saves + 1
    saved[slot] = { world = copy(world), prng = prngState, time_level = state.time_level,
        time_total = state.time_total }
end
function load_state(slot)
    loads = loads + 1
    local s = saved[slot]
    local keep = leaky ~= nil and world[0][leaky] or nil
    for uid in pairs(world) do world[uid] = nil end
    for uid, e in pairs(copy(s.world)) do world[uid] = e end
    if leaky ~= nil then world[0][leaky] = keep end
    prngState = s.prng
    state.time_level, state.time_total = s.time_level, s.time_total
end

-- the pad: what the device writes before every update
padAt = function(frame) return (frame % 7 < 3) and 1 or 2 end
frameNo = 0
function frame()
    frameNo = frameNo + 1
    state.player_inputs.player_slots[1].buttons_gameplay = padAt(frameNo)
    state.player_inputs.player_slots[1].buttons = 0
    SnapshotProbe.preUpdate()
    step()
    for _, cb in ipairs(callbacks) do cb() end
end
function frames(n) for _ = 1, n do frame() end end
"""


@pytest.fixture
def make(tmp_path):
    def build(flag: str | None = "frames=40\nafter=10\nruns=2", extra: str = ""):
        if flag is not None:
            (tmp_path / "mo_snapshot.on").write_text(flag, encoding="utf-8")
        rt = lupa.LuaRuntime(unpack_returned_tuples=True)
        rt.globals().DIR = str(tmp_path)
        rt.execute(ENGINE)
        rt.execute(extra)
        rt.execute(PROBE)
        return rt
    return build


def report_text(tmp_path) -> str:
    path = tmp_path / "mo_snapshot_report.txt"
    return path.read_text(encoding="utf-8") if path.exists() else ""


# ------------------------------------------------------------------ options


def test_options_default_and_parse(make):
    rt = make(None)
    o = rt.eval('SnapshotProbe.parseOptions("frames = 120\\nat=30, 90\\nslot=9\\njunk=1")')
    assert o["frames"] == 120 and o["after"] == 180
    assert list(o["at"].values()) == [30, 90]
    assert o["slot"] == 4, "clamped to the engine's four slots"


def test_without_the_flag_nothing_runs(make, tmp_path):
    rt = make(None)
    assert rt.eval("SnapshotProbe.enabled()") is False
    assert rt.eval("#callbacks") == 0
    rt.execute("frames(200)")
    assert rt.eval("saves") == 0
    assert report_text(tmp_path) == ""


# ------------------------------------------------------------------ the round trip


def test_a_faithful_engine_round_trips_identically(make, tmp_path):
    rt = make()
    # the pad during the replay is NOT what was recorded: only the recording may drive it
    rt.execute("frames(1 + 10 + 40)")  # arrive, settle, then record
    assert rt.eval("saves") == 1 and rt.eval("loads") == 1
    rt.execute("padAt = function() return 0 end")
    rt.execute("frames(40)")
    text = report_text(tmp_path)
    assert "load restores what was saved: IDENTICAL" in text, text
    assert "replay reaches the same world: IDENTICAL" in text, text


def test_the_replay_lands_where_the_recording_did(make):
    rt = make()
    rt.execute("frames(1 + 10 + 40)")
    # after the replay the player stands exactly where the recorded run left it,
    # whatever the pad does meanwhile
    rt.execute("padAt = function() return 2 end")
    rt.execute("frames(40)")
    played = json.loads((pathlib.Path(rt.globals().DIR) / "mo_snapshot_trip1_played.json").read_text())
    replayed = json.loads((pathlib.Path(rt.globals().DIR) / "mo_snapshot_trip1_replayed.json").read_text())
    assert played["snapshot"]["entities"]["0"]["x"] == replayed["snapshot"]["entities"]["0"]["x"]
    assert played["snapshot"]["state"]["time_level"] == replayed["snapshot"]["state"]["time_level"]


def test_a_load_that_misses_a_field_is_reported(make, tmp_path):
    rt = make(extra='leaky = "health"')
    rt.execute("frames(1 + 10)")
    rt.execute("world[0].health = 4")
    rt.execute("frames(20); world[0].health = 1; frames(20)")  # health changes after the save
    rt.execute("frames(40)")
    text = report_text(tmp_path)
    assert "load restores what was saved: DIFFERENT" in text, text
    assert "health x1" in text, "the report must name the field the load missed"


def test_a_hosted_mods_state_is_reported_apart(make, tmp_path):
    rt = make(extra="modTracked = true")
    rt.execute("frames(1 + 10 + 40 + 40)")
    text = report_text(tmp_path)
    assert "replay reaches the same world: IDENTICAL (hosted mod state differs)" in text, text
    assert "hosted mod state digest:" in text


def test_one_try_per_level_and_the_run_limit(make):
    rt = make("frames=5\nafter=2\nruns=2")
    rt.execute("frames(30)")
    assert rt.eval("saves") == 1, "one round trip per level"
    rt.execute("state.level = 3; frames(30)")
    assert rt.eval("saves") == 2
    rt.execute("state.level = 4; frames(30)")
    assert rt.eval("saves") == 2, "runs=2"


def test_paused_frames_are_not_counted(make):
    rt = make("frames=10\nafter=5")
    rt.execute("frames(1 + 4)")
    rt.execute("state.pause = 1; frames(50); state.pause = 0")
    assert rt.eval("saves") == 0, "the save waits for five SIMULATED frames"
    rt.execute("frames(1)")
    assert rt.eval("saves") == 1


def test_leaving_the_level_aborts(make, tmp_path):
    rt = make()
    rt.execute("frames(15)")
    rt.execute("state.screen = SCREEN.CAMP; frames(1)")
    assert "ABORTED" in report_text(tmp_path)
    assert rt.eval("loads") == 0


def test_never_inside_a_room(make):
    rt = make(extra="Network = { isActive = function() return true end }")
    rt.execute("frames(200)")
    assert rt.eval("saves") == 0, "a load inside a room puts this machine on its own timeline"


def test_no_save_api_is_said(make, tmp_path):
    rt = make(extra="save_state = nil; load_state = nil")
    rt.execute("frames(50)")
    assert "no save-state API" in report_text(tmp_path)


def test_the_load_is_announced_before_it_runs(make, tmp_path):
    """A load that takes the game down must still leave its line behind."""
    rt = make(extra='load_state = function() error("boom") end')
    rt.execute("frames(1 + 10 + 40)")
    text = report_text(tmp_path)
    assert text.index("about to load") < text.index("load FAILED")


# ------------------------------------------------------------------ dumps


def test_dumps_are_valid_deterministic_json(make, tmp_path):
    rt = make(None)
    rt.execute('world[3] = { uid = 3, type = { id = 1 }, x = 0.1, name = "a\\"b\\tc" }')
    rt.execute('SnapshotProbe.dump(SnapshotProbe.capture(), "one.json")')
    rt.execute('SnapshotProbe.dump(SnapshotProbe.capture(), "two.json")')
    one = (tmp_path / "one.json").read_bytes()
    assert one == (tmp_path / "two.json").read_bytes()
    doc = json.loads(one)
    assert set(doc["snapshot"]["entities"]) == {"0", "3", "7", "9"}, "uid 0 must survive"
    assert doc["snapshot"]["entities"]["3"]["x"] == 0.1, "floats at full precision"


NETWORK = """
Network = { slot = SLOT, room = "SPEL", isActive = function() return true end,
            isServer = function() return false end }
seq, off, held = 3, 0, false
InputSync = {
    hasStarted = function() return true end,
    heldFrame = function() return held end,
    position = function() return seq, off end,
    ordered = function(_, _, fn) callbacks[#callbacks + 1] = fn end,
}
"""


def networked(make, slot):
    rt = make("at=5,8", extra=NETWORK.replace("SLOT", str(slot)))
    for offset in range(1, 12):
        rt.execute(f"off = {offset}; frame()")
    return rt


def test_networked_dumps_land_on_the_lockstep_offsets(make, tmp_path):
    rt = networked(make, 1)
    names = sorted(p.name for p in tmp_path.glob("mo_snapshot_s*.json"))
    assert names == ["mo_snapshot_s3_f5_slot1.json", "mo_snapshot_s3_f8_slot1.json"]
    assert rt.eval("saves") == 0, "nothing is saved or loaded in a room"


def test_a_held_frame_is_not_dumped(make, tmp_path):
    rt = make("at=5", extra=NETWORK.replace("SLOT", "1"))
    rt.execute("off = 5; held = true; frame()")
    assert not list(tmp_path.glob("mo_snapshot_s*.json"))


def run_diff(*args):
    return subprocess.run([sys.executable, "-I", str(DIFF_TOOL), *map(str, args)],
                          capture_output=True, text=True)


def test_the_diff_tool_finds_two_machines_identical(make, tmp_path):
    rt = make("at=5", extra=NETWORK.replace("SLOT", "1"))
    rt.execute("off = 5; frame()")
    rt.execute('Network.slot = 2; off = 5; SnapshotProbe.dump(SnapshotProbe.capture(), '
               '"mo_snapshot_s3_f5_slot2.json", {})')
    # the second dump is a frame later in the engine: put the moving parts back
    a = json.loads((tmp_path / "mo_snapshot_s3_f5_slot1.json").read_text())
    b = json.loads((tmp_path / "mo_snapshot_s3_f5_slot2.json").read_text())
    b["snapshot"] = a["snapshot"]
    (tmp_path / "mo_snapshot_s3_f5_slot2.json").write_text(json.dumps(b))
    result = run_diff("--pairs", tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "IDENTICAL" in result.stdout
    assert "compressed" in result.stdout


def test_the_diff_tool_names_what_differs(make, tmp_path):
    rt = make(None)
    rt.execute('SnapshotProbe.dump(SnapshotProbe.capture(), "a.json")')
    rt.execute('world[7].x = 99.5; world[9] = nil; SnapshotProbe.dump(SnapshotProbe.capture(), "b.json")')
    result = run_diff(tmp_path / "a.json", tmp_path / "b.json")
    assert result.returncode == 1
    assert "DIFFERENT" in result.stdout
    assert "x " in result.stdout and "only in A: uid 9" in result.stdout


def test_what_is_missing_and_extra_is_named_by_type(make):
    # dev100: room REGR's drill said "10 missing, 38 extra" and `type 869`, to be looked up
    rt = make(None, extra="ENT_TYPE = { CHAR_ANA_SPELUNKY = 194, ITEM_LAMPFLAME = 400 }")
    rt.execute("""
        a = SnapshotProbe.capture()
        world[9] = nil
        world[11] = { uid = 11, type = { id = 400 }, x = 1.0, y = 1.0, layer = 0 }
        world[12] = { uid = 12, type = { id = 400 }, x = 2.0, y = 1.0, layer = 0 }
        world[13] = { uid = 13, type = { id = 220 }, x = 2.0, y = 1.0, layer = 0 }
        world[0].x = 11.0
        b = SnapshotProbe.capture()
        d = SnapshotProbe.diff(a, b)
    """)
    assert rt.eval("d.missing") == 1 and rt.eval("d.extra") == 3
    assert rt.eval("SnapshotProbe.typeCounts(d.missingTypes)") == "400 ITEM_LAMPFLAME x1"
    assert rt.eval("SnapshotProbe.typeCounts(d.extraTypes)") == "400 ITEM_LAMPFLAME x2, 220 x1", \
        "most first; a type the engine has no name for is its number"
    examples = [str(v) for v in rt.eval("d.examples").values()]
    assert "uid 0 type 194 CHAR_ANA_SPELUNKY x: 10.0 vs 11.0" in examples, examples
    assert rt.eval("SnapshotProbe.typeCounts({})") == "none"


def test_each_entity_that_differs_has_a_line_of_its_own(make):
    # dev101: room XWKS's drill showed four fields of one tadpole and nothing of the eight
    # other entities that had moved; and the two players listed the fields in two orders
    rt = make(None, extra="ENT_TYPE = { CHAR_ANA_SPELUNKY = 194 }")
    rt.execute("""
        a = SnapshotProbe.capture()
        world[0].y = world[0].y + 1
        world[0].x = 11.0
        world[7].x = 99.5
        b = SnapshotProbe.capture()
        d = SnapshotProbe.diff(a, b)
    """)
    lines = [str(v) for v in rt.eval("d.entityLines").values()]
    assert len(lines) == 2 and rt.eval("d.entities") == 2, lines
    assert lines[0].startswith("uid 0 194 CHAR_ANA_SPELUNKY: x 10.0 vs 11.0, y "), lines
    assert lines[1].startswith("uid 7 "), "by uid"
