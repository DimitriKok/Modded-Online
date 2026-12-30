"""Rollback (src/rollback.lua, dev90): checkpoints, replays and the solo self-test.

Run against a fake engine with save states and an update_state() that fires the
update callbacks again, nested, the way the real one does: a world of two spelunkers
driven by their input slots, a lockstep "gate" that puts each frame's inputs in and
counts the frame, and the engine's four save slots plus SaveState:new(). The real
questions (does the engine's save restore everything; does update_state() replay the
world exactly; what does it cost) need the real game -- the self-test asks them there.
What is tested here is that rollback asks and acts on them correctly:

  * a checkpoint keeps the engine's save and every participant's Lua state, over the
    oldest, or over the one already kept for the same frame;
  * a replay loads, puts the Lua state back, applies a correction on its own frame
    (before the checkpoints taken on the way), plays forward to the frame the game was
    on, and refuses or stops when it must;
  * requests are served from the earliest checkpoint any of them needs;
  * the self-test reports IDENTICAL for a faithful engine and names what differs for
    one that is not, writes its verdict with the mods it was measured with, and never
    runs in a room;
  * nothing is used in a room without a passing verdict for these mods.

Run:  python -m pytest tests/test_rollback.py -q
"""

from __future__ import annotations

import hashlib
import pathlib
import re

import lupa
import pytest

PACK = pathlib.Path(__file__).resolve().parent.parent
ROLLBACK = (PACK / "src" / "rollback.lua").read_text(encoding="utf-8")
REVISION = int(re.search(r"^module\.REVISION = (\d+)$", ROLLBACK, re.M).group(1))

ENGINE = r"""
SCREEN = { MENU = 4, CAMP = 11, LEVEL = 12, TRANSITION = 13, DEATH = 14 }
FADE = { NONE = 0, OUT = 1, LOAD = 2, IN = 3 }
ON = { PRE_UPDATE = 1, POST_UPDATE = 2, GAMEFRAME = 3, BLOCKED_UPDATE = 4 }
cbs = { {}, {}, {}, {} }
function set_callback(fn, ev) table.insert(cbs[ev], fn) return #cbs[ev] end
function SafeCall(_, fn, ...) return fn(...) end
function PackPath(rest) return DIR .. "/" .. rest end
meta = { version = "2.0.0-test" }
toasts = {}
function toast(m) toasts[#toasts + 1] = m end
clock = 0
function get_ms() return clock end
MS_PER_UPDATE = 0  -- what one update costs on the fake clock

local function copy(v)
    if type(v) ~= "table" then return v end
    local out = {}
    for k, x in pairs(v) do out[k] = copy(x) end
    return out
end

state = {
    screen = SCREEN.LEVEL, loading = FADE.NONE, pause = 0,
    world = 1, level = 2, theme = 1, level_count = 1, time_level = 0, time_total = 0,
    player_inputs = { player_slots = { { buttons_gameplay = 0, buttons = 0 },
                                       { buttons_gameplay = 0, buttons = 0 } } },
}
function get_local_state() return state end
world = { { x = 0.0, vx = 0.0, hp = 4 }, { x = 10.0, vx = 0.0, hp = 4 } }

-- one simulated frame: each spelunker walks by its input slot
function step()
    if state.pause ~= 0 then return end
    for i = 1, 2 do
        local input = state.player_inputs.player_slots[i].buttons_gameplay & 0xFFFF
        local e = world[i]
        if input & 1 ~= 0 then e.vx = 0.25 elseif input & 2 ~= 0 then e.vx = -0.25 else e.vx = e.vx * 0.5 end
        e.x = e.x + e.vx
    end
    state.time_level = state.time_level + 1
    state.time_total = state.time_total + 1
    modCounter = (modCounter or 0) + 1  -- a hosted mod's own Lua state
end

-- one engine update: PRE_UPDATE (any may block it), the state update, GAMEFRAME,
-- POST_UPDATE -- or BLOCKED_UPDATE instead when something blocked
updates = 0
function update()
    updates = updates + 1
    clock = clock + MS_PER_UPDATE
    for _, fn in ipairs(cbs[ON.PRE_UPDATE]) do
        if fn() == true then
            for _, b in ipairs(cbs[ON.BLOCKED_UPDATE]) do b() end
            return
        end
    end
    step()
    if afterStep ~= nil then afterStep() end
    for _, fn in ipairs(cbs[ON.GAMEFRAME]) do fn() end
    for _, fn in ipairs(cbs[ON.POST_UPDATE]) do fn() end
end
update_state = update

-- the engine's save states
leaky = nil  -- a field of spelunker 1 the load forgets to put back
saves, loads = 0, 0
local function snapshot() return { world = copy(world), state = copy(state) } end
local function restore(s)
    local keep = leaky ~= nil and world[1][leaky] or nil
    world = copy(s.world)
    if leaky ~= nil then world[1][leaky] = keep end
    for k, v in pairs(copy(s.state)) do state[k] = v end
end
slots = {}
function save_state(slot) saves = saves + 1; slots[slot] = snapshot() end
function load_state(slot) loads = loads + 1; restore(slots[slot]) end
SaveState = {
    new = function()
        newStates = (newStates or 0) + 1
        local h = {}
        function h:save() saves = saves + 1; h.data = snapshot() end
        function h:load() loads = loads + 1; restore(h.data) end
        h:save()
        return h
    end,
}

-- the room
inRun, server, inRoom, mods = true, false, true, "m:1:abc"
Network = {
    isInRun = function() return inRun end,
    isServer = function() return server end,
    isActive = function() return inRoom end,
    modSignature = function() return mods end,
}
regens = 0
EventSync = { runToken = 77, requestFloorRegen = function() regens = regens + 1 end }
modClock = 0
ModHost = {
    runStateDigest = function() return modDigestOn and modCounter or nil end,
    rollbackCapture = function() return { clock = modClock } end,
    rollbackRestore = function(d) modClock = d.clock end,
}
SnapshotProbe = {
    enabled = function() return snapshotOn == true end,
    capture = function() return copy(world) end,
    diff = function(a, b)
        local d = { fields = {}, examples = {} }
        for i = 1, 2 do
            for k, v in pairs(a[i]) do
                if b[i][k] ~= v then
                    d.fields[k] = true
                    d.examples[#d.examples + 1] = string.format("spelunker %d %s: %s then %s", i, k, tostring(v), tostring(b[i][k]))
                end
            end
        end
        return d
    end,
    identical = function(d) return next(d.fields) == nil end,
    describe = function(d)
        local names = {}
        for k in pairs(d.fields) do names[#names + 1] = k end
        table.sort(names)
        return next(names) and ("DIFFERENT (" .. table.concat(names, ", ") .. ")") or "IDENTICAL"
    end,
}

-- the lockstep gate, as far as rollback sees it: each frame's inputs in, the frame counted
seq, off = 1, 0
inputs = { {}, {} }   -- [slot][offset] = buttons
veto = nil
hasStarted, held = true, false
InputSync = {
    position = function() return seq, off end,
    hasStarted = function() return hasStarted end,
    heldFrame = function() return held end,
    CHECK_EVERY = 120,
    rollbackState = function() return { seq = seq, off = off } end,
    setRollbackState = function(s) off = s.off end,
    rollbackVeto = function() return veto end,
    guessing = function() return guessFrom ~= nil end,
    firstGuessedFrame = function() return guessFrom end,
    stopGuessing = function() stopped = (stopped or 0) + 1; guessFrom = nil end,
    forgetGuessesFrom = function(f) forgotFrom = f end,
}
function gate()
    if Rollback ~= nil then Rollback.preUpdate() end
    if not inRun then return end
    for i = 1, 2 do
        state.player_inputs.player_slots[i].buttons_gameplay = inputs[i][off] or 0
    end
    off = off + 1
end
set_callback(gate, ON.PRE_UPDATE)
function frames(n) for _ = 1, n do update() end end
"""


def build(tmp_path, flag: str | None = "", extra: str = "", verdict: str | None = None):
    if flag is not None:
        (tmp_path / "mo_rollback.on").write_text(flag, encoding="utf-8")
    if verdict is not None:
        (tmp_path / "mo_rollback_verdict.txt").write_text(verdict, encoding="utf-8")
    rt = lupa.LuaRuntime(unpack_returned_tuples=True)
    rt.globals().DIR = str(tmp_path)
    rt.execute(ENGINE)
    rt.execute(extra)
    rt.execute(ROLLBACK)
    return rt


PASS = f"PASS\nmods=m:1:abc\nrollback={REVISION}\nversion=2.0.0-test\n"


def report(tmp_path) -> str:
    path = tmp_path / "mo_rollback_report.txt"
    return path.read_text(encoding="utf-8") if path.exists() else ""


def verdict(tmp_path) -> str:
    path = tmp_path / "mo_rollback_verdict.txt"
    return path.read_text(encoding="utf-8") if path.exists() else ""


# ------------------------------------------------------------------ options


def test_no_flag_is_no_rollback(tmp_path):
    rt = build(tmp_path, flag=None)
    assert rt.eval("Rollback.enabled()") is False
    assert rt.eval("#cbs[ON.POST_UPDATE]") == 0, "nothing registered without the flag"
    rt.execute("frames(200)")
    assert rt.eval("saves") == 0


def test_options_and_their_bounds(tmp_path):
    rt = build(tmp_path, flag=None)
    parse = rt.eval("Rollback.parseOptions")
    o = parse("")
    assert (o.test, o.frames, o.correct, o.predict, o.force) == (3, 120, 1, 0, 0)
    o = parse("predict=40\nevery=9\nframes=0\nbudget=-3\nnonsense=1")
    assert o.predict == 6, "each predicted frame costs a 32 MiB save state"
    assert o.every == 6 and o.frames == 1 and o.budget == 1200
    assert parse("").hooks == 1, "entity hooks are watched unless said otherwise (dev102)"
    assert parse("hooks=0").hooks == 0 and parse("hooks=5").hooks == 1
    assert parse("").luastate == 1, "a hosted mod's Lua state is kept unless said otherwise (dev103)"
    assert parse("luastate=0").luastate == 0 and parse("luastate=3").luastate == 1


# ------------------------------------------------------------------ participants and checkpoints


def test_a_checkpoint_keeps_the_engine_and_the_lua_state(tmp_path):
    rt = build(tmp_path, verdict=PASS)
    rt.execute("""
        ring = Rollback.newRing("t", { Rollback.slotHandle(1), Rollback.slotHandle(2) })
        off, modClock = 5, 42
        cp = Rollback.checkpoint(ring, 1, 5, 77)
    """)
    assert rt.eval("cp ~= nil") and rt.eval("saves") == 1
    assert rt.eval("cp.lua.inputSync.off") == 5
    assert rt.eval("cp.lua.hostedMods.clock") == 42
    assert rt.eval("Rollback.find(ring, 1, 5, 77) == cp")
    assert rt.eval("Rollback.find(ring, 1, 5, 78)") is None, "never another run's"


def test_the_ring_writes_over_its_oldest_and_over_the_same_frame(tmp_path):
    rt = build(tmp_path, verdict=PASS)
    rt.execute("""
        ring = Rollback.newRing("t", { Rollback.slotHandle(1), Rollback.slotHandle(2) })
        a = Rollback.checkpoint(ring, 1, 10, 77)
        b = Rollback.checkpoint(ring, 1, 20, 77)
        b2 = Rollback.checkpoint(ring, 1, 20, 77)
        c = Rollback.checkpoint(ring, 1, 30, 77)
    """)
    assert rt.eval("b2.index == b.index"), "the same frame again goes over itself"
    assert rt.eval("Rollback.find(ring, 1, 10, 77)") is None, "the oldest went"
    assert rt.eval("Rollback.latest(ring, 1, 25, 77).offset") == 20
    assert rt.eval("Rollback.latest(ring, 1, 35, 77).offset") == 30
    assert rt.eval("Rollback.latest(ring, 2, 35, 77)") is None, "another screen's"
    rt.execute("Rollback.forget(ring)")
    assert rt.eval("Rollback.latest(ring, 1, 35, 77)") is None


def test_a_vetoed_frame_is_not_kept(tmp_path):
    rt = build(tmp_path, verdict=PASS)
    rt.execute("""
        ring = Rollback.newRing("t", { Rollback.slotHandle(1) })
        veto = "a mod's menu is open"
        cp, why = Rollback.checkpoint(ring, 1, 5, 77)
    """)
    assert rt.eval("cp") is None and "menu" in rt.eval("why")
    assert rt.eval("saves") == 0


# ------------------------------------------------------------------ replay


def played_world(rt):
    return [(rt.eval(f"world[{i}].x"), rt.eval(f"world[{i}].vx")) for i in (1, 2)]


def test_a_replay_reaches_the_same_world_from_the_same_inputs(tmp_path):
    rt = build(tmp_path, verdict=PASS)
    rt.execute("""
        for f = 0, 60 do inputs[1][f] = (f % 5 < 3) and 1 or 2; inputs[2][f] = (f % 7 < 2) and 2 or 0 end
        frames(10)
        ring = Rollback.newRing("t", { Rollback.slotHandle(1) })
        cp = Rollback.checkpoint(ring, 1, off, 77)
        frames(30)
    """)
    before = played_world(rt)
    target = rt.eval("off")
    ok, why = rt.eval(f"Rollback.replay(cp, {target})")
    assert ok, why
    assert rt.eval("off") == target
    assert played_world(rt) == before
    assert rt.eval("Rollback.resimulating") is False


def test_a_replay_with_other_inputs_reaches_their_world(tmp_path):
    """What prediction rests on: the inputs changed in the buffer, played again."""
    rt = build(tmp_path, verdict=PASS)
    rt.execute("""
        frames(10)
        ring = Rollback.newRing("t", { Rollback.slotHandle(1) })
        cp = Rollback.checkpoint(ring, 1, off, 77)
        frames(20)
        for f = 10, 29 do inputs[2][f] = 1 end
        target = off
        Rollback.replay(cp, target)
    """)
    replayed = played_world(rt)
    ref = build(tmp_path / "ref" if (tmp_path / "ref").mkdir() is None else tmp_path, verdict=PASS)
    ref.execute("for f = 10, 29 do inputs[2][f] = 1 end; frames(30)")
    assert replayed == played_world(ref)


def test_the_lua_state_goes_back_with_the_load(tmp_path):
    rt = build(tmp_path, verdict=PASS)
    rt.execute("""
        ring = Rollback.newRing("t", { Rollback.slotHandle(1) })
        modClock = 7
        cp = Rollback.checkpoint(ring, 1, off, 77)
        modClock = 99
        frames(5)
        Rollback.replay(cp, off)
    """)
    assert rt.eval("modClock") == 7


def test_a_correction_is_applied_on_its_frame_before_its_checkpoint_is_taken(tmp_path):
    rt = build(tmp_path, verdict=PASS)
    rt.execute("""
        ring = Rollback.newRing("t", { Rollback.slotHandle(1), Rollback.slotHandle(2) })
        frames(4)
        cp = Rollback.checkpoint(ring, 1, off, 77)
        frames(6)
        target = off
        fixes = { [7] = function() world[2].x = 500.0 end }
        -- a checkpoint taken by the replay's nested tail at frame 7 must hold the fix
        Rollback.participate("probe", { capture = function() return world[2].x end, restore = function() end })
        local function onTail()
            if Rollback.resimulating then
                local _, o = InputSync.position()
                if o == 7 then seenAt7 = world[2].x end
            end
        end
        set_callback(onTail, ON.POST_UPDATE)
        ok, why = Rollback.replay(cp, target, fixes)
    """)
    assert rt.eval("ok"), rt.eval("why")
    assert rt.eval("seenAt7") == 500.0, "applied before anything else saw frame 7"
    assert rt.eval("world[2].x") > 400


def test_a_replay_refuses_another_screen_and_a_target_before_it(tmp_path):
    rt = build(tmp_path, verdict=PASS)
    rt.execute("""
        ring = Rollback.newRing("t", { Rollback.slotHandle(1) })
        frames(10)
        cp = Rollback.checkpoint(ring, 1, off, 77)
    """)
    ok, why = rt.eval("Rollback.replay(cp, 5)")
    assert not ok and "past" in why
    rt.execute("seq = 2")
    ok, why = rt.eval("Rollback.replay(cp, 20)")
    assert not ok and "another screen" in why
    assert rt.eval("loads") == 0, "nothing was loaded"


def test_a_replay_too_long_or_too_slow_is_refused(tmp_path):
    rt = build(tmp_path, flag="maxreplay=50\nbudget=100", verdict=PASS)
    rt.execute("""
        ring = Rollback.newRing("t", { Rollback.slotHandle(1), Rollback.slotHandle(2) })
        cp = Rollback.checkpoint(ring, 1, off, 77)
        frames(60)
    """)
    ok, why = rt.eval("Rollback.replay(cp, off)")
    assert not ok and "longer" in why, why
    rt.execute("""
        cp = Rollback.checkpoint(ring, 1, off, 77)
        MS_PER_UPDATE = 10
        frames(8)
        ok1 = Rollback.replay(cp, off)   -- 8 frames at 10 ms: fine, and now measured
        frames(12)
    """)
    assert rt.eval("ok1")
    assert rt.eval("Rollback.msPerFrame()") >= 10
    ok, why = rt.eval("Rollback.replay(cp, off)")  # 20 frames at 10+ ms is over 100 ms
    assert not ok and "budget" in why, why
    assert rt.eval("Rollback.stats.refused") == 2
    assert rt.eval("loads") == 1, "a refused replay loads nothing"


def test_a_level_ending_inside_a_replay_ends_it_there(tmp_path):
    """With these inputs the level ends at that frame: the load goes on from there."""
    rt = build(tmp_path, verdict=PASS)
    rt.execute("""
        ring = Rollback.newRing("t", { Rollback.slotHandle(1) })
        cp = Rollback.checkpoint(ring, 1, off, 77)
        frames(20)
        target = off
        afterStep = function() if Rollback.resimulating and off == 8 then state.loading = FADE.OUT end end
        ok, why = Rollback.replay(cp, target)
    """)
    assert rt.eval("ok") is True and "the level ended there" in rt.eval("why")
    assert rt.eval("off") == 8, "not one frame past the end of the level"
    assert rt.eval("state.loading") == 1, "the load is left to go on"
    assert rt.eval("Rollback.resimulating") is False


def test_a_level_ending_inside_a_replay_on_a_guess_fails_it(tmp_path):
    rt = build(tmp_path, verdict=PASS)
    rt.execute("""
        ring = Rollback.newRing("t", { Rollback.slotHandle(1) })
        cp = Rollback.checkpoint(ring, 1, off, 77)
        frames(20)
        target = off
        guessFrom = 5
        afterStep = function() if Rollback.resimulating and off == 8 then state.loading = FADE.OUT end end
        ok, why = Rollback.replay(cp, target)
    """)
    assert rt.eval("ok") is False and "on a guess" in rt.eval("why")


def test_a_replay_hitting_a_load_on_a_guess_goes_back_before_the_guesses_at_once(tmp_path):
    """In the same tail: the next update's gate would see the fade and start a new
    sequence on the same level."""
    rt = room_rt(tmp_path)
    rt.execute("""
        frames(20)
        guessFrom = 17
        afterStep = function() if Rollback.resimulating and off == 19 then state.loading = FADE.OUT end end
        Rollback.request({ kind = "predict", at = 18 })
        frames(1)
    """)
    assert rt.eval("stopped") == 1
    assert rt.eval("off") == 17 and rt.eval("state.loading") == 0


def test_a_replay_that_stops_advancing_gives_up(tmp_path):
    rt = build(tmp_path, verdict=PASS)
    rt.execute("""
        ring = Rollback.newRing("t", { Rollback.slotHandle(1) })
        cp = Rollback.checkpoint(ring, 1, off, 77)
        frames(10)
        target = off
        -- held ahead of the gate, as an engine pause or a hold would: no frame counts
        table.insert(cbs[ON.PRE_UPDATE], 1, function() if Rollback.resimulating then return true end end)
        ok, why = Rollback.replay(cp, target)
    """)
    assert rt.eval("ok") is False and "stopped" in rt.eval("why")
    assert rt.eval("updates") < 100, "bounded"


# ------------------------------------------------------------------ requests


def room_rt(tmp_path, flag="predict=4\nevery=2", **kw):
    rt = build(tmp_path, flag=flag, verdict=PASS, **kw)
    return rt


def test_in_a_room_checkpoints_are_kept_on_the_judged_frames_and_for_prediction(tmp_path):
    rt = room_rt(tmp_path)
    rt.execute("frames(250)")
    correct = rt.eval("Rollback.rings.correct")
    offsets = sorted(cp.offset for cp in correct.entries.values())
    assert offsets == [120, 240], "the frames the server judges"
    predict = sorted(cp.offset for cp in rt.eval("Rollback.rings.predict").entries.values())
    assert predict and all(o % 2 == 0 for o in predict) and predict[-1] == 250
    assert len(predict) == 4, "ceil(predict / every) + 2 save states"


def test_no_checkpoints_on_held_frames_off_a_level_or_for_the_server(tmp_path):
    rt = room_rt(tmp_path)
    rt.execute("held = true; frames(10); held = false")
    rt.execute("state.screen = SCREEN.TRANSITION; frames(10); state.screen = SCREEN.LEVEL")
    rt.execute("server = true; frames(10); server = false")
    assert rt.eval("saves") == 0
    rt.execute("frames(2)")
    assert rt.eval("saves") >= 1


def test_a_new_screen_forgets_the_last_ones_checkpoints(tmp_path):
    rt = room_rt(tmp_path)
    rt.execute("frames(10); seq = 2; off = 0; frames(1)")
    for name in ("correct", "predict"):
        ring = rt.eval(f"Rollback.rings.{name}")
        assert all(cp.seq == 2 for cp in ring.entries.values())


def test_a_wrong_guess_is_replayed_from_the_checkpoint_before_it(tmp_path):
    rt = room_rt(tmp_path)
    rt.execute("""
        frames(20)
        for f = 17, 19 do inputs[2][f] = 1 end   -- what they really pressed
        failed = nil
        Rollback.request({ kind = "predict", at = 17, failed = function(w) failed = w end })
        frames(1)
    """)
    assert rt.eval("failed") is None
    ref = build(tmp_path, verdict=PASS, flag=None)
    ref.execute("for f = 17, 19 do inputs[2][f] = 1 end; frames(21)")
    assert played_world(rt) == played_world(ref)
    assert rt.eval("Rollback.stats.replays") == 1


def test_a_correction_needs_its_own_frame_kept(tmp_path):
    rt = room_rt(tmp_path, flag="")
    rt.execute("""
        frames(130)
        failed = nil
        Rollback.request({ kind = "correct", fixAt = 60, fix = function() end,
            failed = function(w) failed = w end })
        frames(1)
    """)
    assert "no checkpoint" in rt.eval("failed")
    rt.execute("""
        applied = 0
        Rollback.request({ kind = "correct", fixAt = 120, fix = function() applied = applied + 1; world[1].x = 77.0 end,
            failed = function(w) failed = w end })
        frames(1)
    """)
    assert rt.eval("applied") == 1


def test_requests_for_another_screen_fail(tmp_path):
    rt = room_rt(tmp_path)
    rt.execute("""
        frames(10)
        Rollback.request({ kind = "predict", seq = 9, at = 5, failed = function(w) failed = w end })
        frames(1)
    """)
    assert "another screen" in rt.eval("failed")


def test_a_screen_load_on_a_guess_goes_back_before_it_and_stops_guessing(tmp_path):
    rt = room_rt(tmp_path)
    rt.execute("""
        frames(20)
        guessFrom = 19
        afterStep = function() if not Rollback.resimulating and off == 22 then state.loading = FADE.OUT end end
        frames(2)
    """)
    assert rt.eval("stopped") == 1
    assert rt.eval("state.loading") == 0, "the load put the level back, fade and all"
    assert rt.eval("off") == 19, "back to before the first guess, to wait for the real inputs"
    assert rt.eval("forgotFrom") == 19
    ring = rt.eval("Rollback.rings.predict")
    assert all(cp.offset <= 19 for cp in ring.entries.values()), "the stretch after it is to be played again"


def test_a_correction_past_a_rewind_is_dropped_quietly(tmp_path):
    rt = room_rt(tmp_path)
    rt.execute("""
        frames(121)
        failed = nil
        Rollback.request({ kind = "predict", at = 119, target = 119 })
        Rollback.request({ kind = "correct", fixAt = 120, fix = function() end, failed = function(w) failed = w end })
        frames(1)
    """)
    assert rt.eval("failed") is None, "not a failure: the stretch is played again anyway"
    assert rt.eval("off") == 119


# ------------------------------------------------------------------ in a room: the verdict decides


def test_without_a_verdict_nothing_is_used_in_a_room(tmp_path):
    rt = build(tmp_path, flag="predict=4\ncorrect=1")
    ok, why = rt.eval("Rollback.correctionEnabled()")
    assert ok is False and "not been run" in why
    rt.execute("frames(250)")
    assert rt.eval("saves") == 0, "not even a save state made for prediction: 32 MiB each"
    assert rt.eval("Rollback.predictionFrames()") == 0


def test_a_verdict_for_other_mods_does_not_count(tmp_path):
    rt = build(tmp_path, flag="", verdict="PASS\nmods=other\n")
    ok, why = rt.eval("Rollback.correctionEnabled()")
    assert ok is False and "other mods" in why


def test_a_verdict_from_another_rollback_revision_does_not_count(tmp_path):
    # how this mod puts its own state back across a load is part of what was measured
    rt = build(tmp_path, flag="",
               verdict=f"PASS\nmods=m:1:abc\nrollback={REVISION + 1}\nversion=2.0.0-dev99\n")
    ok, why = rt.eval("Rollback.correctionEnabled()")
    assert ok is False and f"rollback revision {REVISION + 1}" in why


def test_a_verdict_from_before_revisions_does_not_count(tmp_path):
    rt = build(tmp_path, flag="", verdict="PASS\nmods=m:1:abc\nversion=2.0.0-dev93\n")
    ok, why = rt.eval("Rollback.correctionEnabled()")
    assert ok is False and "older build (2.0.0-dev93)" in why


def test_a_verdict_holds_across_builds_of_the_same_revision(tmp_path):
    # dev94 and dev95 threw every verdict away; a build that does not touch the code a
    # verdict vouches for keeps it
    rt = build(tmp_path, flag="",
               verdict=f"PASS\nmods=m:1:abc\nrollback={REVISION}\nversion=2.0.0-dev12\n")
    assert rt.eval("Rollback.correctionEnabled()")[0] is True


def test_a_failed_verdict_does_not_count_unless_forced(tmp_path):
    rt = build(tmp_path, flag="", verdict="FAIL: 1 of 3 trips replayed to a different world\nmods=m:1:abc\n")
    assert rt.eval("Rollback.correctionEnabled()")[0] is False
    rt2 = build(tmp_path, flag="force=1", verdict="FAIL: x\nmods=m:1:abc\n")
    ok, why = rt2.eval("Rollback.correctionEnabled()")
    assert ok is True and "forced" in why


def test_never_on_the_simulation_server_or_out_of_a_run(tmp_path):
    rt = build(tmp_path, flag="predict=4", verdict=PASS)
    rt.execute("server = true")
    assert rt.eval("Rollback.correctionEnabled()")[0] is False
    rt.execute("server = false; inRun = false")
    assert rt.eval("Rollback.predictionFrames()") == 0


# ------------------------------------------------------------------ the self-test


def solo_rt(tmp_path, flag="test=2\nframes=30\nafter=10", **kw):
    rt = build(tmp_path, flag=flag, **kw)
    rt.execute("inRun, inRoom = false, false")
    # three frames right and two left: it gets somewhere, so a position not put back shows
    rt.execute("padAt = function(n) return (n % 5 < 3) and 1 or 2 end; padN = 0")
    rt.execute("""
        -- solo: the pad drives spelunker 1, read before every update
        set_callback(function()
            padN = padN + 1
            state.player_inputs.player_slots[1].buttons_gameplay = padAt(padN)
        end, ON.PRE_UPDATE)
        table.insert(cbs[ON.PRE_UPDATE], 1, table.remove(cbs[ON.PRE_UPDATE]))  -- the device first
    """)
    return rt


def next_level(rt):
    rt.execute("state.level = state.level + 1")


def test_the_self_test_passes_on_a_faithful_engine(tmp_path):
    rt = solo_rt(tmp_path)
    rt.execute("frames(60)")
    next_level(rt)
    rt.execute("frames(60)")
    text = report(tmp_path)
    assert text.count("the replay reaches the world the first play did: IDENTICAL") == 2, text
    assert "VERDICT: PASS" in text
    v = verdict(tmp_path)
    assert v.startswith("PASS\nmods=m:1:abc\n"), v
    assert ("callbacks per update_state: PRE_UPDATE 1.00, POST_UPDATE 1.00, GAMEFRAME 1.00"
            " (the engine's own: 1.00)") in v


def test_the_replay_puts_the_recorded_pad_back_not_the_live_one(tmp_path):
    rt = solo_rt(tmp_path)
    rt.execute("frames(30)")  # settle 10 + the first 20 recorded
    rt.execute("padAt = function() return 0 end")  # the pad changes: must not matter
    rt.execute("frames(30)")
    assert "IDENTICAL" in report(tmp_path).split("the replay reaches")[1].splitlines()[0]


def test_a_load_that_misses_a_field_fails_and_names_it(tmp_path):
    rt = solo_rt(tmp_path, flag="test=1\nframes=30\nafter=10")
    rt.execute("leaky = 'x'; frames(80)")
    text = report(tmp_path)
    assert "DIFFERENT" in text and "x" in text
    assert "the load puts back what was saved: DIFFERENT" in text
    assert verdict(tmp_path).startswith("FAIL: 1 of 1 trips replayed to a different world")


def test_a_hosted_mods_own_state_outside_the_save_fails_it(tmp_path):
    rt = solo_rt(tmp_path, flag="test=1\nframes=30\nafter=10")
    rt.execute("modDigestOn = true; frames(80)")
    text = report(tmp_path)
    assert "the hosted mods' run state" in text
    assert verdict(tmp_path).startswith("FAIL")


def test_a_trip_runs_the_hosted_mods_as_in_a_room_and_only_then(tmp_path):
    rt = solo_rt(tmp_path, flag="test=1\nframes=30\nafter=10")
    seen = rt.eval("{}")
    rt.globals().seen = seen
    rt.execute("""
        set_callback(function() seen[#seen + 1] = Rollback.roomLike end, ON.POST_UPDATE)
        frames(80)
    """)
    values = list(seen.values())
    assert values[0] is False and True in values and values[-1] is False


def test_the_self_test_never_runs_in_a_room(tmp_path):
    rt = solo_rt(tmp_path)
    rt.execute("inRoom = true; frames(200)")
    assert rt.eval("loads") == 0
    assert "trip" not in report(tmp_path)


def test_the_self_test_gives_way_to_the_snapshot_experiment(tmp_path):
    rt = solo_rt(tmp_path)
    rt.execute("snapshotOn = true; frames(200)")
    assert rt.eval("loads") == 0
    assert "mo_snapshot.on" in report(tmp_path)


def test_a_build_without_update_state_says_so(tmp_path):
    rt = solo_rt(tmp_path)
    rt.execute("update_state = nil; frames(40)")
    assert "no update_state" in report(tmp_path)
    assert verdict(tmp_path).startswith("FAIL: no save state or no update_state()")


def test_leaving_the_level_mid_trip_stops_it(tmp_path):
    rt = solo_rt(tmp_path, flag="test=1\nframes=30\nafter=10")
    rt.execute("frames(20); next_level = true; state.level = 9; frames(5)")
    assert "stopped during record: the level changed" in report(tmp_path)
    assert rt.eval("Rollback.roomLike") is False


def test_a_passed_self_test_is_not_run_again(tmp_path):
    rt = solo_rt(tmp_path, flag="test=1\nframes=30\nafter=10", verdict=PASS)
    rt.execute("frames(200)")
    assert rt.eval("loads") == 0 and rt.eval("saves") == 0
    assert "not run again" in report(tmp_path)
    assert verdict(tmp_path) == PASS, "the verdict is left as it was"


def test_a_failed_or_other_mods_verdict_runs_it_again(tmp_path):
    rt = solo_rt(tmp_path, flag="test=1\nframes=30\nafter=10", verdict="PASS\nmods=other\nversion=2.0.0-test\n")
    rt.execute("frames(80)")
    assert rt.eval("loads") == 1
    assert verdict(tmp_path).startswith("PASS\nmods=m:1:abc\n")


def test_a_trip_cut_short_is_not_counted_and_the_next_level_tries_again(tmp_path):
    # a player who leaves the level (or dies) while a trip records: nothing was replayed,
    # so it is no failure -- before, it counted, and the verdict said a trip "replayed to
    # a different world"
    rt = solo_rt(tmp_path)
    rt.execute("frames(20)")  # settle 10, then 10 of the 30 recorded
    next_level(rt)
    rt.execute("frames(60)")
    next_level(rt)
    rt.execute("frames(60)")
    text = report(tmp_path)
    assert "(not counted: the next level tries again)" in text
    assert text.count("the replay reaches the world the first play did: IDENTICAL") == 2, text
    assert verdict(tmp_path).startswith("PASS"), verdict(tmp_path)
    assert "trips=2" in verdict(tmp_path)


def test_every_trip_uses_one_save_state(tmp_path):
    rt = solo_rt(tmp_path)
    rt.execute("frames(60)")
    next_level(rt)
    rt.execute("frames(60)")
    assert rt.eval("newStates") == 1


def test_the_verdict_is_read_back(tmp_path):
    rt = solo_rt(tmp_path, flag="test=1\nframes=30\nafter=10")
    rt.execute("frames(80); inRun, inRoom = true, true")
    ok, why = rt.eval("Rollback.verdictOk()")
    assert ok is True and "passed" in why



# ------------------------------------------------------------------ the engine's update_state()

# Overlunky's update_state(), as the dev90 self-test measured it in the game: PRE_UPDATE
# and the update, but no GAMEFRAME (a script's update runs it only when the engine's
# frame count has moved on), and nothing of the ordered POST_UPDATE pass it is called
# from inside (that pass is batching). determinism.lua's replayPass runs those.
REAL_LIKE = """
ordered = { POST_UPDATE = {}, GAMEFRAME = {} }
replayPasses = { POST_UPDATE = 0, GAMEFRAME = 0 }
Determinism = { replayPass = function(name)
    replayPasses[name] = replayPasses[name] + 1
    for _, fn in ipairs(ordered[name]) do fn() end
    return #ordered[name]
end }
InputSync.ordered = function(ev, name, fn, tail) table.insert(ordered.POST_UPDATE, fn) end
local function pre()
    for _, fn in ipairs(cbs[ON.PRE_UPDATE]) do
        if fn() == true then
            for _, b in ipairs(cbs[ON.BLOCKED_UPDATE]) do b() end
            return false
        end
    end
    return true
end
-- the rendered frame: the update, its POST_UPDATE (plain, then the ordered pass), and
-- the scripts' update, GAMEFRAME
function update()
    updates = updates + 1
    if pre() then
        step()
        for _, fn in ipairs(cbs[ON.POST_UPDATE]) do fn() end
        for _, fn in ipairs(ordered.POST_UPDATE) do fn() end
    end
    for _, fn in ipairs(cbs[ON.GAMEFRAME]) do fn() end
    for _, fn in ipairs(ordered.GAMEFRAME) do fn() end
end
function update_state()
    if pre() then
        step()
        for _, fn in ipairs(cbs[ON.POST_UPDATE]) do fn() end
    end
end
-- a hosted mod's GAMEFRAME that moves the world (2.5 drawing from the game's random
-- generator there would): a replay that leaves it out reaches another world
table.insert(ordered.GAMEFRAME, function()
    if state.screen == SCREEN.LEVEL then world[1].x = world[1].x + 0.001 end
end)
"""


def test_a_replay_runs_what_the_engines_update_state_does_not(tmp_path):
    rt = solo_rt(tmp_path, flag="test=1\nframes=30\nafter=10", extra=REAL_LIKE)
    rt.execute("frames(80)")
    text = report(tmp_path)
    assert "the replay reaches the world the first play did: IDENTICAL" in text, text
    assert ("per call: PRE_UPDATE 1.00, POST_UPDATE 1.00, GAMEFRAME 1.00 (the engine's own: 0.00)"
            in text), text
    # the checkpoint's frame's GAMEFRAME, then one per replayed frame
    assert rt.eval("replayPasses.GAMEFRAME") == 31
    assert rt.eval("replayPasses.POST_UPDATE") == 30
    assert verdict(tmp_path).startswith("PASS")


def test_our_own_gameframe_polls_run_in_a_replay(tmp_path):
    rt = solo_rt(tmp_path, flag="test=1\nframes=30\nafter=10", extra=REAL_LIKE + """
        EventSync = { gameframeTick = function()
            if Rollback ~= nil and Rollback.resimulating then polled = (polled or 0) + 1 end
        end }
    """)
    rt.execute("frames(80)")
    assert rt.eval("polled") == 31


# ------------------------------------------------------------------ the random streams' probe

PROBE_ENGINE = """
PRNG_CLASS = { PROCEDURAL_SPAWNS = 0, EXTRA_SPAWNS = 5, FX = 9 }
streams = {}
for c = 0, 9 do streams[c] = 0 end
prng = { get_pair = function(_, c) return streams[c], 7 end }
ON.GUIFRAME = 5
cbs[5] = {}
-- the update draws from the procedural stream; something drawing the screen, from FX
local plainStep = step
function step() plainStep(); streams[0] = streams[0] + 1 end
local plainUpdate = update
function update()
    plainUpdate()
    for _, fn in ipairs(cbs[ON.GUIFRAME]) do fn() end
    streams[9] = streams[9] + 1
end
"""


def test_the_probe_says_where_a_stream_moved_outside_the_update(tmp_path):
    rt = solo_rt(tmp_path, flag="test=1\nframes=30\nafter=10", extra=PROBE_ENGINE)
    rt.execute("frames(80)")
    text = report(tmp_path)
    assert "the random streams while it recorded, 30 frames: drawn from between" in text, text
    # the update's own draws, between our gate and the next reading (this fake engine
    # runs GAMEFRAME before POST_UPDATE)
    assert "PRE_UPDATE (our gate, first of the update)  ->  GAMEFRAME (after all of it): PROCEDURAL_SPAWNS x30" in text, text
    # and the draw after the frame's callbacks, before the next update: named by where
    assert "GUIFRAME (one of ours)  ->  PRE_UPDATE (our gate, first of the update): FX x" in text, text


def test_the_probe_names_a_hosted_mods_callback(tmp_path):
    rt = solo_rt(tmp_path, flag="test=1\nframes=30\nafter=10", extra=PROBE_ENGINE)
    rt.execute("""
        -- a mod's GUIFRAME that draws from EXTRA_SPAWNS, through probeAt as
        -- callbacks.lua's hosted wrapper calls it
        set_callback(function()
            Rollback.probeAt("before mod hooks/draw.lua:12 ON GUIFRAME")
            streams[5] = streams[5] + 1
            Rollback.probeAt("after mod hooks/draw.lua:12 ON GUIFRAME")
        end, ON.GUIFRAME)
        frames(80)
    """)
    text = report(tmp_path)
    assert ("before mod hooks/draw.lua:12 ON GUIFRAME  ->  after mod hooks/draw.lua:12 ON GUIFRAME:"
            " EXTRA_SPAWNS x") in text, text
    assert rt.eval("Rollback.probing()") is False, "not reading once the trip is over"


# The engine's streams, kept in its save states, and a draw from one outside the update
# (once a rendered frame, after the frame's callbacks, as the dev92 probe found FX
# drawn): a replay leaves it out.
STREAMS_ENGINE = """
PRNG_CLASS = { PROCEDURAL_SPAWNS = 0, EXTRA_SPAWNS = 5, FX = 9 }
state.streams = {}
for c = 0, 9 do state.streams[c] = 0 end
prng = { get_pair = function(_, c) return state.streams[c], 7 end }
local plainCapture, plainDiff = SnapshotProbe.capture, SnapshotProbe.diff
local plainIdentical, plainDescribe = SnapshotProbe.identical, SnapshotProbe.describe
SnapshotProbe.capture = function()
    local w = plainCapture()
    w.prng = {}
    for c = 0, 9 do w.prng[c + 1] = { state.streams[c], 7 } end
    return w
end
SnapshotProbe.diff = function(a, b)
    local d = plainDiff(a, b)
    for i = 1, 10 do
        if a.prng[i][1] ~= b.prng[i][1] then d.prng = true end
    end
    return d
end
SnapshotProbe.identical = function(d) return plainIdentical(d) and not d.prng end
SnapshotProbe.describe = function(d) return plainDescribe(d) .. (d.prng and ", prng DIFFERS" or "") end
local plainStep = step
function step() plainStep(); state.streams[0] = state.streams[0] + 1 end
local plainUpdate = update  -- update_state stays the plain update: no draw outside
function update()
    plainUpdate()
    if drawOutside ~= nil and state.time_level % 7 == 0 then
        state.streams[drawOutside] = state.streams[drawOutside] + 1
    end
end
"""


def test_the_fx_stream_drawn_outside_the_simulation_is_said_not_counted(tmp_path):
    rt = solo_rt(tmp_path, flag="test=1\nframes=30\nafter=10", extra=STREAMS_ENGINE)
    rt.execute("drawOutside = 9; frames(80)")
    text = report(tmp_path)
    assert "the replay reaches the world the first play did: IDENTICAL" in text, text
    assert ("(the random generator's FX (9) stream differs: drawn outside the simulation, so not"
            " compared (PHASE2_3.md))") in text, text
    assert verdict(tmp_path).startswith("PASS")


def test_any_other_stream_drawn_outside_the_simulation_still_fails_it(tmp_path):
    rt = solo_rt(tmp_path, flag="test=1\nframes=30\nafter=10", extra=STREAMS_ENGINE)
    rt.execute("drawOutside = 5; frames(80)")
    text = report(tmp_path)
    assert "the replay reaches the world the first play did: DIFFERENT" in text, text
    assert "the random generator's streams that differ: EXTRA_SPAWNS (5)" in text, text
    assert verdict(tmp_path).startswith("FAIL")


def test_streams_the_update_draws_from_are_replayed_and_compared(tmp_path):
    rt = solo_rt(tmp_path, flag="test=1\nframes=30\nafter=10", extra=STREAMS_ENGINE)
    rt.execute("frames(80)")
    text = report(tmp_path)
    assert "IDENTICAL" in text.split("the replay reaches")[1].splitlines()[0]
    assert "not compared" not in text


# ------------------------------------------------------------------ drills


def test_a_drill_goes_back_and_comes_out_where_it_was(tmp_path):
    # their inputs change all the time, so a drill that replayed anything else would show
    drilled = room_rt(tmp_path / "a" if (tmp_path / "a").mkdir() is None else tmp_path,
                      flag="drill=2")
    plain = room_rt(tmp_path / "b" if (tmp_path / "b").mkdir() is None else tmp_path, flag="")
    for rt in (drilled, plain):
        rt.execute("for f = 0, 1000 do inputs[2][f] = (f % 13 < 6) and 1 or 2 end; frames(700)")
    assert int(drilled.eval("Rollback.stats.replays")) >= 3, "every 2 s of the level"
    assert int(plain.eval("Rollback.stats.replays")) == 0
    assert played_world(drilled) == played_world(plain)
    assert drilled.eval("off") == plain.eval("off")
    assert drilled.eval("Rollback.stats.failed") == 0


def test_no_drill_off_a_level(tmp_path):
    rt = room_rt(tmp_path, flag="drill=1")
    rt.execute("state.screen = SCREEN.TRANSITION; frames(400)")
    assert int(rt.eval("Rollback.stats.replays")) == 0


def test_drills_need_no_verdict_and_earn_one(tmp_path):
    # dev97: three sessions went by with no solo self-test, and so with nothing tried
    rt = build(tmp_path, flag="drill=1")  # no verdict here
    assert rt.eval("Rollback.correctionEnabled()")[0] is False
    rt.execute("for f = 0, 2000 do inputs[2][f] = (f % 13 < 6) and 1 or 2 end; frames(1000)")
    assert int(rt.eval("Rollback.drills.same")) >= 6
    v = verdict(tmp_path)
    assert v.startswith(f"PASS\nmods=m:1:abc\nrollback={REVISION}\n"), v
    assert "measured by 6 drills in a room" in v and "replay ms/frame=" in v
    assert rt.eval("Rollback.correctionEnabled()")[0] is True, "corrections on from here"
    assert "corrections are on" in toasts(rt)[-1]


def test_a_drill_that_comes_back_different_fails_it_stops_and_resyncs(tmp_path):
    rt = build(tmp_path, flag="drill=1")
    rt.execute("leaky = 'x'; for f = 0, 2000 do inputs[1][f] = 1 end; frames(300)")
    assert int(rt.eval("Rollback.drills.different")) == 1
    assert verdict(tmp_path).startswith("FAIL: a drill in a room came back to another world:")
    assert rt.eval("regens") == 1, "this machine's world is not the others': the floor is resynced"
    replays = int(rt.eval("Rollback.stats.replays"))
    rt.execute("frames(400)")
    assert int(rt.eval("Rollback.stats.replays")) == replays, "drills stop once one has failed"
    assert rt.eval("Rollback.correctionEnabled()")[0] is False


def test_drills_never_write_over_a_measured_verdict(tmp_path):
    rt = room_rt(tmp_path, flag="drill=1")  # a solo PASS for these mods
    rt.execute("frames(1000)")
    assert int(rt.eval("Rollback.drills.same")) >= 6
    assert verdict(tmp_path) == PASS


def test_no_drills_against_a_failed_verdict_for_these_mods(tmp_path):
    rt = build(tmp_path, flag="drill=1",
               verdict=f"FAIL: 1 of 3 trips replayed to a different world\nmods=m:1:abc\nrollback={REVISION}\n")
    rt.execute("frames(400)")
    assert int(rt.eval("Rollback.stats.replays")) == 0


def test_a_drill_with_nothing_kept_to_go_back_to_is_only_said(tmp_path):
    rt = room_rt(tmp_path, flag="drill=1\ncorrect=0")
    rt.execute("save_state, load_state = nil, nil")  # a build with no save slots: nothing kept
    rt.execute("frames(200)")
    assert int(rt.eval("Rollback.stats.replays")) == 0
    assert rt.eval("regens") == 0, "a drill that cannot be made resyncs nothing"


# ------------------------------------------------------------------ what a verdict vouches for

INPUT_SYNC = (PACK / "src" / "inputSync.lua").read_text(encoding="utf-8").replace("\r\n", "\n")
EVENT_SYNC = (PACK / "src" / "eventSync.lua").read_text(encoding="utf-8").replace("\r\n", "\n")


def _function(text: str, start: str) -> str:
    assert start in text, start
    i = text.index(start)
    return text[i:text.index("\nend\n", i) + 5]


def vouched_code() -> str:
    """The code a self-test verdict vouches for (Rollback.REVISION): what runs, solo, in a
    trip and its replay. Whole files for rollback itself, the hosted mods' host and the
    world capture; the parts of the gate and of eventSync a load puts back or a replay
    runs. The lockstep gate in a room is the drills' to vouch for, not the verdict's."""
    parts = []
    # entityHooks since revision 7: the entity hooks a load sets right (dev102);
    # hostedState since revision 8: a hosted mod's Lua state a load puts back (dev103)
    for name in ("rollback.lua", "determinism.lua", "callbacks.lua", "snapshotProbe.lua",
                 "modHost.lua", "entityHooks.lua", "hostedState.lua"):
        parts.append((PACK / "src" / name).read_text(encoding="utf-8").replace("\r\n", "\n"))
    for start in ("function module.rollbackState()", "function module.setRollbackState(st)",
                  "function module.rollbackVeto()", "function module.gameframeTick()"):
        parts.append(_function(INPUT_SYNC, start))
    head = INPUT_SYNC.index("local function preUpdate()")
    stop = "    if not active or not Network.isInRun() then\n"
    parts.append(INPUT_SYNC[head:INPUT_SYNC.index(stop, head) + len(stop)])
    for start in ("function module.rollbackState()", "function module.setRollbackState(s)",
                  "function module.rollbackVeto()", "function module.gameframeTick()",
                  "function module.lateRollbackState()", "function module.setLateRollbackState(s)"):
        parts.append(_function(EVENT_SYNC, start))
    # where the per-frame polls run in a frame: heads of the GAMEFRAME pass (dev99)
    for text in (INPUT_SYNC, EVENT_SYNC):
        head = text.index("module.gameframeOrdered = ")
        parts.append(text[head:text.index("\nend)\n", head) + 6])
    return "\n\f\n".join(parts)


# revision -> the hash of vouched_code() at it. Never change a hash already here: other
# code is another revision.
VOUCHED = {
    1: "9278e3603d73b6ab50360a1cd1e39cb2d4e3b926e1ac81e1755ccfd822e4876c",
    2: "77a24e37c3a5c9c404405fbbc4c504701dca35dcad030c590842e9a31692ecfc",
    3: "36ad302966cd4595321941d0cfee29b90986d0ee31394b6daf7a03b78d5f4493",
    4: "2da7c7921838ae9060d5fa151469cd986013ff88dbb8566fca87ae2a265acd57",
    5: "a9601d303cead8b72bea9854aa7cdc18af6950d8b6f538154ba65e31298d3cf8",
    6: "d21bec3a80cca01cd68bad6f7ba3b04f313360fbd1ea985fb198dfd32d797324",
    7: "8545d85dc2367b873a0f33a99f3c7ce44de090f19d6768aa70308b95f7be4f29",
    8: "8e476df0e91dab11d583e92f28ca2fe4f1b3c1c7fe15f3451ddf88201106cc33",
    9: "5e1742bacd58e730d7c2d03895f04ecd861d91b37f01b80789812ecf3522d1c5",
    10: "e38fe3f88cf5c171d721f476d44dc5cfedbd418d5edfed078353845433adbdab",
    11: "6baa1eb6427df237ca783a41427279687a7d1296751776027f9b81b2f275f88b",
    12: "326e4a3aae3fa85f8d99958e907a4a95700b05b05fdd6c4d474fd390e2dddd7a",
    13: "fd209f44cec3291629195714d50b95de45a2f744b6f539d2d67e80ee337dc34e",
    14: "b71dfa5bcc975b78e2f331ae2e854d0b8b722df5ec06fc7615f09a591a69dee6",
    15: "13439919216b19e011494d029b1529a1341f283168132ee6f923249ced8db37e",
    16: "ddbc57a4b34b85032bfeae04b823e77a85a4818ef22ddf4b1fc00ac0d37f48b4",
    17: "53ddb35c5c32cbce1b43f46897e253ff0b1fc8634b7a180100817e10ea9d5f98",
    18: "60f51ab3b9f142b0cce704d7e4554c3add180c120ab6362f02bf946fb191ff7b",
    19: "fd6c7ca449a0b34cb686cfa602f9e4d9b7d5c10d00b6f28370eaf3f5fe911b1e",
    20: "befffbfb852c28c15bd025cecb5eea012b723d655f82392e0880e39e704e1a5b",
    21: "fdf364a6a399bf5c732699dca29337ecedf81f2779202a3541ee6dc045096f44",
    22: "e03d62bb3fc5b08692fc38d719f45d04d355bb69f1fe612d5e8fc14cc4d5caf3",
    23: "565c7573feca8b488b4a9852fd196e735d9afe699a96c39ee56e0b511279917a",
    24: "59fa13cc63e575d522003de7a4bc4e6f3b0ccdb538a0e84cf9d42c2c6de64da4",
    25: "828db7c25440de7e4be538e9cb70cbab64be0a77bf666e9c2ef986959f2bd823",
    26: "36538a8c273b150c3e4a5189894bfcd815ef97957aa77bc8a17e42d9f0ff8739",
}


def test_the_per_frame_polls_are_heads_of_the_gameframe_pass():
    # dev99: as callbacks of their own the engine ran them wherever its hash map put
    # them, and a replay after the hosted mod's GAMEFRAME callbacks
    for text, name in ((INPUT_SYNC, "inputSync:gameframe"), (EVENT_SYNC, "eventSync:gameframe")):
        assert f'module.ordered(ON.GAMEFRAME, "{name}", function()' in text, name
        assert "end, ON.GAMEFRAME)" not in text, "a GAMEFRAME callback of its own is back"


def test_the_rollback_revision_moves_with_the_code_a_verdict_vouches_for():
    digest = hashlib.sha256(vouched_code().encode("utf-8")).hexdigest()
    assert max(VOUCHED) == REVISION, "the newest revision here is not the one in rollback.lua"
    assert VOUCHED[REVISION] == digest, (
        "the code a rollback verdict vouches for has changed: bump module.REVISION in "
        f"src/rollback.lua (every verdict measured before stops counting) and add "
        f"{REVISION + 1}: \"{digest}\" to VOUCHED -- or, if this is that bump, set it to that hash")


# ------------------------------------------------------------------ said, once a run


def toasts(rt):
    return [str(v) for v in rt.eval("toasts").values()]


def test_a_room_says_on_screen_when_rollback_is_off_and_why(tmp_path):
    rt = build(tmp_path, flag="")  # corrections asked for, and no verdict here
    rt.execute("frames(5)")
    shown = toasts(rt)
    assert len(shown) == 1 and shown[0].startswith("Rollback off: the self-test has not been run"), shown


def test_a_room_says_when_drills_stand_in_for_the_self_test(tmp_path):
    rt = build(tmp_path, flag="drill=10")
    rt.execute("frames(5)")
    assert toasts(rt) == ["Rollback drills on, every 10 s: corrections start after 6 identical ones"]
    assert "a drill every 10 s" in report(tmp_path)
    assert "6 identical drills will do instead" in report(tmp_path)


def test_a_room_says_what_rollback_does_in_it(tmp_path):
    rt = room_rt(tmp_path, flag="drill=10")
    rt.execute("frames(5)")
    assert toasts(rt) == ["Rollback on: corrections, a drill every 10 s"]
    assert "in a room: corrections ON, prediction off, a drill every 10 s (the self-test passed)" in report(tmp_path)


def test_said_once_a_run_and_again_for_the_next(tmp_path):
    rt = room_rt(tmp_path, flag="")
    rt.execute("frames(300)")
    assert len(toasts(rt)) == 1
    rt.execute("EventSync.runToken = 78; seq = 2; off = 0; frames(5)")
    assert len(toasts(rt)) == 2


def test_nothing_shown_when_nothing_is_asked_for(tmp_path):
    rt = build(tmp_path, flag="correct=0")
    rt.execute("frames(5)")
    assert toasts(rt) == []


# ------------------------------------------------------------------ drills check the world


def test_a_drill_finds_the_world_it_left(tmp_path):
    rt = room_rt(tmp_path, flag="drill=2")
    rt.execute("for f = 0, 1000 do inputs[2][f] = (f % 13 < 6) and 1 or 2 end; frames(700)")
    made = int(rt.eval("Rollback.drills.made"))
    assert made >= 3 and int(rt.eval("Rollback.drills.same")) == made
    assert "drill 1 at 1:" in report(tmp_path) and "the world it left: IDENTICAL" in report(tmp_path)


def test_a_drill_whose_load_misses_something_says_what(tmp_path):
    rt = room_rt(tmp_path, flag="drill=2")
    rt.execute("leaky = 'x'; for f = 0, 1000 do inputs[1][f] = 1 end; frames(400)")
    assert int(rt.eval("Rollback.drills.different")) >= 1
    assert "the world it left: DIFFERENT" in report(tmp_path)


def test_a_drill_is_only_compared_when_it_is_the_one_replayed(tmp_path):
    rt = room_rt(tmp_path, flag="")
    rt.execute("""
        frames(130)
        compared = 0
        Rollback.request({ kind = "drill", seq = 1, at = off, reached = function() compared = compared + 1 end })
        Rollback.request({ kind = "predict", seq = 1, at = off - 1 })
        frames(1)
        Rollback.request({ kind = "drill", seq = 1, at = off, reached = function() compared = compared + 1 end })
        frames(1)
    """)
    assert int(rt.eval("compared")) == 1


def test_a_drill_plays_a_whole_stretch_again(tmp_path):
    # room NQQR: every drill fired one frame after a checkpoint and replayed one frame
    rt = room_rt(tmp_path, flag="drill=2")
    rt.execute("for f = 0, 1000 do inputs[2][f] = (f % 13 < 6) and 1 or 2 end; frames(700)")
    replays, frames_ = int(rt.eval("Rollback.stats.replays")), int(rt.eval("Rollback.stats.frames"))
    assert replays >= 3 and frames_ / replays >= 110, (replays, frames_)
    assert int(rt.eval("Rollback.drills.same")) == int(rt.eval("Rollback.drills.made")) >= 3


def test_a_replays_cost_counts_its_frames_not_a_drills_comparison(tmp_path):
    # NQQR's earned verdict said 59.4 ms a frame: the world capture a drill makes was
    # timed as replay, and a correction of 20 frames would have been over budget
    rt = room_rt(tmp_path, flag="drill=2")
    rt.execute(
        "MS_PER_UPDATE = 1\n"
        "local capture = SnapshotProbe.capture\n"
        "SnapshotProbe.capture = function() clock = clock + 200; return capture() end\n"
        "frames(700)\n")
    assert int(rt.eval("Rollback.drills.made")) >= 3
    per = float(rt.eval("Rollback.msPerFrame()"))
    assert 0.9 <= per <= 1.1, per


BREADCRUMBS = (
    "notes, marks = {}, {}\n"
    "DesyncLog = {\n"
    "    traceNote = function(fmt, ...) notes[#notes + 1] = string.format(fmt, ...) end,\n"
    "    frameMark = function(name) marks[#marks + 1] = 'IN ' .. name end,\n"
    "    frameDone = function(name) marks[#marks + 1] = 'OUT ' .. name end,\n"
    "    event = function() end,\n"
    "}\n"
)


def test_every_load_leaves_a_breadcrumb_for_a_crash(tmp_path):
    rt = room_rt(tmp_path, flag="drill=2", extra=BREADCRUMBS)
    rt.execute("frames(400)")
    notes = [str(v) for v in rt.eval("notes").values()]
    assert any(n.startswith("rollback: back to 1:120 (slot ") and n.endswith("to play forward to 239")
               for n in notes), notes
    assert "rollback:   back on the frame after 119 frames" in notes, notes
    marks = [str(v) for v in rt.eval("marks").values()]
    for name in ("rollback:save", "rollback:load", "rollback:replay"):
        assert "IN " + name in marks and "OUT " + name in marks, name


# ------------------------------------------------------------------ a drill changes nothing (dev99)

# A replay that is not faithful while the world it loaded is: spelunker 2 drifts, but only
# while a replay runs, so the save and its load hold everything and the replay does not.
UNFAITHFUL = "afterStep = function() if Rollback.resimulating then world[2].x = world[2].x + 0.5 end end"
VARIED = "for f = 0, 1000 do inputs[2][f] = (f % 13 < 6) and 1 or 2 end"


def _two(tmp_path, flag_a, flag_b):
    a = room_rt(tmp_path / "a" if (tmp_path / "a").mkdir() is None else tmp_path, flag=flag_a)
    b = room_rt(tmp_path / "b" if (tmp_path / "b").mkdir() is None else tmp_path, flag=flag_b)
    return a, b


def test_a_drill_that_comes_back_different_goes_back_to_the_world_it_left(tmp_path):
    # room OAJZ: player 2 went on from drill 23's replayed world, one hit of health
    # from the other machine's for the rest of the run
    drilled, plain = _two(tmp_path, "drill=2", "")
    for rt in (drilled, plain):
        rt.execute(VARIED)
    drilled.execute(UNFAITHFUL)
    for rt in (drilled, plain):
        rt.execute("frames(700)")
    assert int(drilled.eval("Rollback.drills.different")) == 1
    assert played_world(drilled) == played_world(plain), "it went on from the replayed world"
    assert drilled.eval("off") == plain.eval("off")
    assert drilled.eval("regens") == 0, "back on the room's world, there is nothing to resync"
    text = report(tmp_path / "a")
    assert "the world it left: DIFFERENT" in text and "back on the world it left: IDENTICAL" in text, text
    assert verdict(tmp_path / "a").startswith("FAIL: a drill in a room came back to another world")


def test_an_identical_drill_also_goes_back_to_its_save(tmp_path):
    rt = room_rt(tmp_path, flag="drill=2")
    rt.execute(VARIED + "; frames(260)")
    assert int(rt.eval("Rollback.drills.same")) == 1
    assert rt.eval("slots[4] ~= nil"), "the world it left was not kept"
    assert int(rt.eval("Rollback.stats.loads")) == 2, "the checkpoint, then the world it left"


def test_after_one_that_went_back_a_check_that_disagrees_resyncs_the_floor(tmp_path):
    rt = room_rt(tmp_path, flag="drill=2")
    rt.execute("mismatchN = 0; InputSync.mismatchCount = function() return mismatchN end")
    rt.execute(VARIED + "; " + UNFAITHFUL + "; frames(260)")
    assert int(rt.eval("Rollback.drills.different")) == 1 and rt.eval("regens") == 0
    rt.execute("mismatchN = 1; frames(2)")
    assert rt.eval("regens") == 1
    rt.execute("mismatchN = 2; frames(2)")
    assert rt.eval("regens") == 1, "the watch is over once it has asked"


def test_the_watch_ends_when_the_checks_agree(tmp_path):
    rt = room_rt(tmp_path, flag="drill=2")
    rt.execute("mismatchN = 0; InputSync.mismatchCount = function() return mismatchN end")
    rt.execute(VARIED + "; " + UNFAITHFUL + "; frames(260)")
    rt.execute("frames(400); mismatchN = 1; frames(2)")
    assert rt.eval("regens") == 0, "three agreeing checks later, a disagreement is not the drill's"


def test_a_floor_a_drill_came_back_different_on_is_suspect_until_it_ends(tmp_path):
    # room JOSE (dev103): both players drilled alike, came back different alike, and went on
    # agreeing with each other; only the server, which drills nothing, could tell
    rt = room_rt(tmp_path, flag="drill=2")
    rt.execute("mismatchN = 0; InputSync.mismatchCount = function() return mismatchN end")
    assert rt.eval("Rollback.suspect()") is False
    rt.execute(VARIED + "; " + UNFAITHFUL + "; frames(260)")
    assert int(rt.eval("Rollback.drills.different")) == 1
    assert rt.eval("Rollback.suspect()") is True
    rt.execute("frames(500)")
    assert rt.eval("Rollback.suspect()") is True, "past the watch: still this floor"
    assert "a simulation server that disagrees with them holds" in report(tmp_path)
    rt.execute("seq = 2; off = 0")
    assert rt.eval("Rollback.suspect()") is False, "another floor is generated alike everywhere"


def test_a_resync_ends_the_suspicion(tmp_path):
    rt = room_rt(tmp_path, flag="drill=2")
    rt.execute("mismatchN = 0; InputSync.mismatchCount = function() return mismatchN end")
    rt.execute(VARIED + "; " + UNFAITHFUL + "; frames(260)")
    rt.execute("mismatchN = 1; frames(2)")
    assert rt.eval("regens") == 1 and rt.eval("Rollback.suspect()") is False
    rt.execute(VARIED + "; frames(2)")
    rt.execute("Rollback.clearSuspect()")
    assert rt.eval("Rollback.suspect()") is False


def test_an_identical_drill_leaves_no_suspicion(tmp_path):
    rt = room_rt(tmp_path, flag="drill=2")
    rt.execute(VARIED + "; frames(260)")
    assert int(rt.eval("Rollback.drills.same")) == 1 and rt.eval("Rollback.suspect()") is False


def test_the_resync_a_drill_asks_for_is_asked_for_outside_the_replay(tmp_path):
    # Network sends nothing while a replay runs: OAJZ's request went nowhere
    rt = build(tmp_path, flag="drill=1")
    rt.execute("duringReplay = nil")
    rt.execute("EventSync.requestFloorRegen = function() regens = regens + 1; duringReplay = Rollback.resimulating end")
    rt.execute("leaky = 'x'; for f = 0, 2000 do inputs[1][f] = 1 end; frames(300)")
    assert rt.eval("regens") == 1
    assert rt.eval("duringReplay") is False
    assert "back on the world it left: still DIFFERENT" in report(tmp_path)


def test_a_drill_not_made_is_in_the_report(tmp_path):
    # room OAJZ's player 1 refused every drill of the session; its report said nothing
    rt = room_rt(tmp_path, flag="drill=2\nbudget=50")
    rt.execute(VARIED + "; MS_PER_UPDATE = 1; frames(700)")
    text = report(tmp_path)
    assert "not made (1 so far)" in text and "over the 50 ms budget" in text, text
    assert int(rt.eval("Rollback.drills.notMade")) >= 1


def test_a_verdict_for_another_revision_sets_no_replay_cost(tmp_path):
    # OAJZ's player 1: a revision-2 verdict's 59.4 ms a frame refused every drill
    old = f"PASS\nmods=m:1:abc\nrollback={REVISION - 1}\nversion=2.0.0-old\nreplay ms/frame=59.40\n"
    rt = build(tmp_path, flag="drill=2", verdict=old)
    assert rt.eval("Rollback.msPerFrame()") is None
    rt.execute(VARIED + "; frames(260)")
    assert int(rt.eval("Rollback.drills.made")) == 1


def test_a_verdict_for_this_revision_still_sets_it(tmp_path):
    now = f"PASS\nmods=m:1:abc\nrollback={REVISION}\nversion=2.0.0-test\nreplay ms/frame=59.40\n"
    rt = build(tmp_path, flag="drill=2", verdict=now)
    assert abs(float(rt.eval("Rollback.msPerFrame()")) - 59.4) < 1e-9


def test_with_drills_the_checkpoints_keep_three_slots_and_a_drill_the_fourth(tmp_path):
    drilled, plain = _two(tmp_path, "drill=2", "")
    for rt in (drilled, plain):
        rt.execute("frames(5)")
    assert int(drilled.eval("#Rollback.rings.correct.handles")) == 3
    assert drilled.eval("Rollback.homeHandle.name") == "slot 4"
    assert int(plain.eval("#Rollback.rings.correct.handles")) == 4
    assert plain.eval("Rollback.homeHandle") is None


def test_a_drill_whose_replay_ends_the_level_is_different_and_goes_back(tmp_path):
    rt = room_rt(tmp_path, flag="drill=2")
    rt.execute("afterStep = function() if Rollback.resimulating and off == 200 then state.loading = FADE.OUT end end")
    rt.execute(VARIED + "; frames(260)")
    assert int(rt.eval("Rollback.drills.different")) == 1
    assert rt.eval("state.loading") == 0, "it went on from a world whose level had ended"
    assert "the replay ended the level, which the first play did not" in report(tmp_path)
    assert verdict(tmp_path).startswith("FAIL")


def test_a_drill_replayed_with_a_correction_keeps_the_corrected_world(tmp_path):
    rt = room_rt(tmp_path, flag="drill=2")
    rt.execute(VARIED)
    rt.execute("""
        -- a correction for the checkpoint's frame arrives on the drill's frame
        table.insert(cbs[ON.POST_UPDATE], 1, function()
            if off == 239 and not Rollback.resimulating and not asked then
                asked = true
                Rollback.request({ kind = "correct", seq = 1, fixAt = 120,
                    fix = function() world[1].x = 99 end })
            end
        end)
        frames(260)
    """)
    assert int(rt.eval("Rollback.drills.made")) == 0
    assert int(rt.eval("Rollback.drills.notMade")) == 1
    assert float(rt.eval("world[1].x")) > 90, "the drill went back over the correction"


def test_a_drill_after_a_correction_goes_back_to_the_corrected_world(tmp_path):
    """Room MHFA (dev107), the first corrections ever taken in the game: one for 11:3000
    was made at 3009. The checkpoint of 3000 stayed as it was before the correction, the
    drill at 3119 went back to it and played the stretch again without the correction,
    and came back "different": a FAIL verdict, rollback off, for a replay that was right."""
    rt = room_rt(tmp_path, flag="drill=2")
    rt.execute(VARIED)
    rt.execute("""
        table.insert(cbs[ON.POST_UPDATE], 1, function()
            if off == 130 and not Rollback.resimulating and not asked then
                asked = true
                Rollback.request({ kind = "correct", seq = 1, fixAt = 120,
                    fix = function() world[1].x = world[1].x + 50 end })
            end
        end)
        frames(260)
    """)
    text = report(tmp_path)
    assert int(rt.eval("Rollback.drills.made")) == 1, text
    assert int(rt.eval("Rollback.drills.different")) == 0, text
    assert "drill 1 at 1:239: the replay came back to the world it left: IDENTICAL" in text, text
    assert verdict(tmp_path).startswith("PASS"), "a correction and a drill after it cost the verdict"


def test_the_corrected_checkpoint_is_the_one_a_later_correction_goes_back_to(tmp_path):
    rt = room_rt(tmp_path, flag="")
    rt.execute(VARIED)
    rt.execute("""
        table.insert(cbs[ON.POST_UPDATE], 1, function()
            if Rollback.resimulating then return end
            if off == 130 and not first then
                first = true
                Rollback.request({ kind = "correct", seq = 1, fixAt = 120,
                    fix = function() world[1].x = world[1].x + 50 end })
            elseif off == 140 and not second then
                second = true
                before = world[1].x
                -- the same frame judged again, with nothing more to put right
                Rollback.request({ kind = "correct", seq = 1, fixAt = 120, fix = function() end })
            end
        end)
        frames(141)
    """)
    assert rt.eval("second") is True
    assert rt.eval("world[1].x") == rt.eval("before"), "the second went back to before the first"


# ------------------------------------------------------------------ a drill's trace (dev100)

COUNT_THE_READS = """
MASK, LAYER = { LIQUID = 0x4000, ANY = 0 }, { BOTH = -128 }
reads = { first = 0, replay = 0 }
function get_entity() return nil end
function get_entities_by(_, mask)
    if mask == MASK.ANY then -- the trace's count of the entities: one a reading after an update
        local k = Rollback.resimulating and "replay" or "first"
        reads[k] = reads[k] + 1
    end
    return {}
end
"""


def test_a_drill_alone_in_its_replay_reads_its_frames_again(tmp_path):
    rt = room_rt(tmp_path, flag="drill=2")
    rt.execute(VARIED)
    rt.execute(COUNT_THE_READS + "frames(260)")
    assert int(rt.eval("Rollback.drills.same")) == 1
    assert int(rt.eval("reads.first")) >= 119 and int(rt.eval("reads.replay")) >= 100, (
        rt.eval("reads.first"), rt.eval("reads.replay"))


def test_a_drill_replayed_with_a_correction_reads_none_of_its_frames(tmp_path):
    # it is not compared: its replay is the correction's, and reading it is only cost
    rt = room_rt(tmp_path, flag="drill=2")
    rt.execute(VARIED)
    rt.execute(COUNT_THE_READS + """
        table.insert(cbs[ON.POST_UPDATE], 1, function()
            if off == 239 and not Rollback.resimulating and not asked then
                asked = true
                Rollback.request({ kind = "correct", seq = 1, fixAt = 120,
                    fix = function() world[1].x = 99 end })
            end
        end)
        frames(260)
    """)
    assert int(rt.eval("Rollback.drills.notMade")) == 1
    assert int(rt.eval("reads.first")) >= 119 and int(rt.eval("reads.replay")) == 0


def _trace(rt):
    # the trace's state, an upvalue of the tail's reading
    return rt.eval("""(function()
        local function up(fn, name)
            for i = 1, 255 do
                local n, v = debug.getupvalue(fn, i)
                if n == nil then return nil end
                if n == name then return v end
            end
        end
        return up(up(up(Rollback.tail, "traceTick"), "traceRecord"), "trace")
    end)()""")


def test_what_the_trace_holds_is_the_coming_drills_stretch_not_every_drills(tmp_path):
    # a drill every 10 s reads one stretch in five: what an earlier one read is let go
    rt = room_rt(tmp_path, flag="drill=10")
    rt.execute("for f = 0, 4000 do inputs[2][f] = (f % 13 < 6) and 1 or 2 end")
    rt.execute(COUNT_THE_READS + "frames(3100)")
    assert int(rt.eval("Rollback.drills.same")) >= 4, rt.eval("Rollback.drills.made")
    held = sum(1 for _ in _trace(rt).points.keys())
    assert 0 < held <= 2 * 120, held


def test_a_drill_names_what_is_missing_and_extra_by_type(tmp_path):
    # REGR's drill 19 said only "10 missing, 38 extra"
    rt = room_rt(tmp_path, flag="drill=2")
    rt.execute(VARIED)
    rt.execute("""
        local plainDiff = SnapshotProbe.diff
        SnapshotProbe.diff = function(a, b)
            local d = plainDiff(a, b)
            if Rollback.resimulating then
                d.missing, d.extra = 1, 2
                d.missingTypes, d.extraTypes = { [419] = 1 }, { [1043] = 2 }
                d.fields.entities = true
            end
            return d
        end
        SnapshotProbe.typeCounts = function(counts)
            local parts = {}
            for t, n in pairs(counts) do parts[#parts + 1] = t .. " x" .. n end
            return table.concat(parts, ", ")
        end
        frames(260)
    """)
    text = report(tmp_path)
    assert "DIFFERENT: the world: DIFFERENT (entities)" in text, text
    assert "missing: 419 x1; extra: 1043 x2" in text, text


def test_report_separates_first_load_from_restart_and_ignores_old_fail(tmp_path):
    # One report from BSKU held many sessions. The new run even repeated a
    # previous revision's "35 entities differ" while every drill here passed.
    rt = build(tmp_path, flag="drill=10",
               verdict=f"FAIL: 35 entities differ\nmods=m:1:abc\nrollback={REVISION-1}\n")
    rt.execute("""
        Network.room, Network.slot = "BSKU", 1
        frames(5)
        EventSync.runToken = 78; off = 0; frames(5)
    """)
    text = report(tmp_path)
    assert "35 entities differ" not in text
    assert f"rollback revision {REVISION-1}" in text
    for token in (77, 78):
        assert text.count(f"room BSKU, slot 1, run {token}, revision {REVISION}") == 1
    assert not rt.eval("Rollback.correctionEnabled()")[0]


def test_same_revision_still_says_why_the_drill_failed(tmp_path):
    rt = build(tmp_path, flag="drill=10",
               verdict=f"FAIL: 35 entities differ\nmods=m:1:abc\nrollback={REVISION}\n")
    ok, reason = rt.eval("Rollback.correctionEnabled()")
    assert not ok and "35 entities differ" in reason


def test_swtl_stream_only_failure_keeps_strict_verdict_and_names_stream(tmp_path):
    rt = build(tmp_path, flag="drill=2", extra=STREAMS_ENGINE + """
        PRNG_CLASS.LEVEL_DECO = 8
        local normal = step
        function step()
            normal()
            if not Rollback.resimulating and off == 168 then state.streams[8] = 1 end
        end
    """)
    rt.execute("frames(300)")
    assert rt.eval("Rollback.drills.different") == 1
    assert "back on the world it left: IDENTICAL" in report(tmp_path)
    assert verdict(tmp_path).startswith("FAIL:")
    assert "random streams only: LEVEL_DECO (8)" in verdict(tmp_path)
    assert "moved in original only" in report(tmp_path)
    assert rt.eval("regens") == 0
    assert not rt.eval("Rollback.correctionEnabled()")[0]


def test_drilling_before_pass_skips_saves_that_cannot_be_used(tmp_path):
    rt = build(tmp_path, flag="drill=10")
    rt.execute("frames(720)")
    assert rt.eval("Rollback.drills.same") == 1
    assert rt.eval("Rollback.stats.saves") == 2, "only the drill's starting point and home save"
    rt = room_rt(tmp_path, flag="drill=10")
    rt.execute("frames(720)")
    assert rt.eval("Rollback.stats.saves") == 7, "all six correction frames plus home"


def test_stream_and_entity_difference_is_not_stream_only(tmp_path):
    rt = build(tmp_path, flag="drill=2", extra=STREAMS_ENGINE + """
        PRNG_CLASS.LEVEL_DECO = 8
        afterStep = function()
            if Rollback.resimulating and off == 168 then
                state.streams[8] = 1
                world[2].hp = 2
            end
        end
    """)
    rt.execute("frames(300)")
    assert verdict(tmp_path).startswith("FAIL:")
    assert "random streams only" not in verdict(tmp_path)
    assert "hp" in verdict(tmp_path)
    assert "moved in replay only" in report(tmp_path)


def test_prediction_declines_a_known_slow_checkpoint_before_capturing(tmp_path):
    rt = build(tmp_path, flag="predict=3\ncorrect=0",
               verdict=PASS + "checkpoint max ms=139.0\n")
    rt.execute("InputSync.predictionNeeded = function() return true end; frames(60)")
    assert rt.eval("saves") == 0
    assert rt.eval("Rollback.predictionFrames()") == 0
    assert "139" in report(tmp_path)


def test_qualifying_drills_include_lua_time_in_prediction_cost(tmp_path):
    rt = build(tmp_path, flag="drill=2\ncorrect=0")
    rt.execute("""
        Rollback.participate("slow", {
            capture = function() clock = clock + 139; return {} end,
            restore = function() end,
        })
        frames(1600)
    """)
    assert verdict(tmp_path).startswith("PASS")
    assert "checkpoint max ms=139.0" in verdict(tmp_path)
