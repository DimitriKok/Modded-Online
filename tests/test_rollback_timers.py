"""Drills over a hosted mod's timers, end to end (dev99): the real rollback, determinism,
callbacks and modHost on one fake engine that keeps its timers as Overlunky does --
outside the save, the level ones counting state.time_level and the global ones the
frame counter, which the save does hold -- and whose update_state() moves the level on
but not the frame counter, as the game's own loop does that.

A hosted mod sets a timeout every so often from its POST_UPDATE that moves a spelunker
when it fires, 70 frames on: across the checkpoints a drill goes back to, and past the
frame it comes back to. It also keeps a global interval that does the same. With the
engine keeping the mod's timers, a drill that went back over one never saw it fire, and
one set inside the stretch fired twice; with them ours, every drill comes back to the
world it left, and the game goes on exactly as it does without drills.

Run:  python -m pytest tests/test_rollback_timers.py -q
"""

from __future__ import annotations

import pathlib
import re
import textwrap

import lupa
import pytest

from entity_engine import ENTITY_ENGINE

PACK = pathlib.Path(__file__).resolve().parent.parent
CALLBACKS = (PACK / "src" / "callbacks.lua").read_text(encoding="utf-8")
DETERMINISM = (PACK / "src" / "determinism.lua").read_text(encoding="utf-8")
MOD_HOST = (PACK / "src" / "modHost.lua").read_text(encoding="utf-8")
ROLLBACK = (PACK / "src" / "rollback.lua").read_text(encoding="utf-8")
ENTITY_HOOKS = (PACK / "src" / "entityHooks.lua").read_text(encoding="utf-8")
HOSTED_STATE = (PACK / "src" / "hostedState.lua").read_text(encoding="utf-8")
REVISION = int(re.search(r"^module\.REVISION = (\d+)$", ROLLBACK, re.M).group(1))

ENGINE = r"""
ON = {
    FRAME = 1, GAMEFRAME = 2, LOADING = 3, LEVEL = 4,
    PRE_LEVEL_GENERATION = 5, POST_LEVEL_GENERATION = 6,
    PRE_LOAD_LEVEL_FILES = 7, PRE_LOAD_SCREEN = 8,
    PRE_UPDATE = 9, POST_UPDATE = 10, GUIFRAME = 11, BLOCKED_UPDATE = 12,
    POST_LOAD_SCREEN = 13, POST_LEVEL_DESTRUCTION = 14, RESET = 15,
}
SCREEN = { MENU = 4, OPTIONS = 5, CAMP = 11, LEVEL = 12, TRANSITION = 13, DEATH = 14 }
FADE = { NONE = 0, OUT = 1, LOAD = 2, IN = 3 }
meta = { version = "2.0.0-test" }
function PackPath(rest) return DIR .. "/" .. rest end
clock = 0
function get_ms() return clock end
function errorf() end
function dbg() end
toasts = {}
function toast(m) toasts[#toasts + 1] = m end
function SafeCall(_, fn, ...) return fn(...) end
function get_adventure_seed() return 0x5EEDF00D, 0xD125E0C4 end
function seed_prng() end
prng = { get_pair = function(_, c) return c, c end, set_pair = function() end }

local function copy(v)
    if type(v) ~= "table" then return v end
    local out = {}
    for k, x in pairs(v) do out[k] = copy(x) end
    return out
end

state = {
    screen = SCREEN.LEVEL, screen_next = SCREEN.LEVEL, loading = FADE.NONE, pause = 0,
    world = 1, level = 2, theme = 1, level_count = 1, time_level = 0, time_total = 0,
    screen_last = SCREEN.TRANSITION, quest_flags = 0,
    player_inputs = { player_slots = { { buttons_gameplay = 0 }, { buttons_gameplay = 0 } } },
}
function get_local_state() return state end
world = { { x = 0.0, vx = 0.0, hp = 4 }, { x = 10.0, vx = 0.0, hp = 4 } }
frameNo = 1000            -- the engine's frame counter: in the heap, moved by the game loop, but not in a fade
function get_frame() return frameNo end

-- the engine's callbacks, run in id order
callbacks, nextId, cleared, current = {}, 0, {}, nil
function set_callback(fn, kind)
    nextId = nextId + 1
    callbacks[nextId] = { fn = fn, kind = kind }
    return nextId
end
function clear_callback(id)
    if id == nil then id = current end
    if id ~= nil then cleared[id] = true end
end
-- Once through all of them, and at each one's own turn: is this for it?
local function through(isFor)
    local ids, last, result = {}, nextId, nil
    for id in pairs(callbacks) do ids[#ids + 1] = id end
    table.sort(ids)
    local i = 1
    while i <= #ids or last < nextId do -- (one that is put there meanwhile is at the end)
        if i > #ids then last = last + 1; ids[i] = last end
        local id = ids[i]
        if callbacks[id] ~= nil and not cleared[id] and isFor(callbacks[id].kind) then
            local outer = current
            current = id
            local r = callbacks[id].fn()
            current = outer
            if r ~= nil then result = r end
        end
        i = i + 1
    end
    return result
end
function fire(kind) return through(function(k) return k == kind end) end

-- the engine's timers, outside the heap (Overlunky's maps)
levelTimers, globalTimers = {}, {}
function set_interval(fn, frames)
    nextId = nextId + 1
    levelTimers[nextId] = { fn = fn, interval = frames, lastRan = state.time_level }
    return nextId
end
function set_timeout(fn, frames)
    nextId = nextId + 1
    levelTimers[nextId] = { fn = fn, timeout = state.time_level + frames }
    return nextId
end
function set_global_interval(fn, frames)
    nextId = nextId + 1
    globalTimers[nextId] = { fn = fn, interval = frames, lastRan = -1 }
    return nextId
end
function set_global_timeout(fn, frames)
    nextId = nextId + 1
    globalTimers[nextId] = { fn = fn, timeout = frameNo + frames }
    return nextId
end
-- a spawn hook: registered and given an id (no entity of this engine spawns through it)
function set_post_entity_spawn(cb, flags, mask, ...)
    nextId = nextId + 1
    return nextId
end
local function runTimers(list, now)
    local ids = {}
    for id in pairs(list) do ids[#ids + 1] = id end
    table.sort(ids)
    for _, id in ipairs(ids) do
        local t = list[id]
        if t ~= nil and cleared[id] then
            list[id] = nil
        elseif t ~= nil then
            local outer = current
            current = id
            if t.interval ~= nil then
                if now >= t.lastRan + t.interval then
                    local keep = t.fn()
                    t.lastRan = now
                    if keep == false then list[id] = nil end
                end
            elseif now >= t.timeout then
                list[id] = nil
                t.fn()
            end
            current = outer
        end
    end
end

-- one simulated frame: each spelunker walks by its input slot
function step()
    for i = 1, 2 do
        local input = state.player_inputs.player_slots[i].buttons_gameplay & 0xFFFF
        local e = world[i]
        if input & 1 ~= 0 then e.vx = 0.25 elseif input & 2 ~= 0 then e.vx = -0.25 else e.vx = e.vx * 0.5 end
        e.x = e.x + e.vx
    end
    state.time_level = state.time_level + 1
    state.time_total = state.time_total + 1
end

-- StateUpdate: PRE_UPDATE, the update, POST_UPDATE (or BLOCKED_UPDATE), then every
-- script's update (LuaBackend::update) -- global timers, once through all callbacks, each run
-- if its event has come, level timers, and at the very end the note of what it compares with
was = { time_level = 0, frame = nil, loading = 0, reset = 0 } -- a script's locals, which a slot's load puts back
local function hasCome(kind)
    if kind == ON.FRAME then return state.time_level ~= was.time_level and state.screen == SCREEN.LEVEL
    elseif kind == ON.GAMEFRAME then return state.pause == 0 and frameNo ~= was.frame and state.screen >= SCREEN.CAMP and state.screen <= SCREEN.DEATH
    elseif kind == ON.LOADING then return state.loading > 0 and state.loading ~= was.loading
    elseif kind == ON.RESET then return state.quest_flags & 1 > 0 and was.reset == 0
    end
    return false
end
function stateUpdate()
    if fire(ON.PRE_UPDATE) == true then
        fire(ON.BLOCKED_UPDATE)
    else
        step()
        fire(ON.POST_UPDATE)
    end
    runTimers(globalTimers, frameNo)
    through(hasCome)
    runTimers(levelTimers, state.time_level)
    was = { time_level = state.time_level, frame = frameNo, loading = state.loading, reset = state.quest_flags & 1 }
end
update_state = stateUpdate                       -- moves the level, not the counter
function frames(n)
    for _ = 1, n do
        if state.pause & 0x22 == 0 then frameNo = frameNo + 1 end
        stateUpdate()
    end
end

-- the engine's four slots: the heap (world, state, frame counter) and a script's locals
saves, loads = 0, 0
local function snapshot()
    return { world = copy(world), state = copy(state), frameNo = frameNo, was = copy(was) }
end
local function restore(s)
    world = copy(s.world)
    for k, v in pairs(copy(s.state)) do state[k] = v end
    frameNo, was = s.frameNo, copy(s.was)
end
slots = {}
function save_state(slot) saves = saves + 1; slots[slot] = snapshot() end
function load_state(slot) loads = loads + 1; restore(slots[slot]) end

-- the room
Network = {
    isInRun = function() return true end,
    isServer = function() return false end,
    isActive = function() return true end,
    modSignature = function() return "m:1:abc" end,
}
regens = 0
EventSync = { runToken = 77, requestFloorRegen = function() regens = regens + 1 end }
SnapshotProbe = {
    enabled = function() return true end,
    capture = function() return copy(world) end,
    diff = function(a, b)
        local d = { fields = {} }
        for i = 1, 2 do
            for k, v in pairs(a[i]) do
                if b[i][k] ~= v then d.fields[k] = true end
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

-- the lockstep gate, as far as rollback sees it: the frame's inputs in, the frame counted
seq, off = 1, 0
inputs = { {}, {} }
InputSync = {
    position = function() return seq, off end,
    hasStarted = function() return true end,
    heldFrame = function() return false end,
    CHECK_EVERY = 120,
    rollbackState = function() return { off = off } end,
    setRollbackState = function(s) off, held = s.off, false end,
    rollbackVeto = function() return nil end,
    guessing = function() return false end,
    gateFirst = function(fn) return fn end,
    ordered = function(event, name, fn, tail)
        if tail then return Determinism.tail(event, name, fn) end
        return Determinism.head(event, name, fn)
    end,
}
"""

ENTITY_WORLD = r"""
-- the update moves the entities too, and the engine's update of the scripts follows it
local stepWorld = step
step = function() stepWorld(); runEntities() end
local updateWorld = stateUpdate
stateUpdate = function() updateWorld(); clearPending() end
update_state = stateUpdate
-- a bare clear_callback() inside an entity hook clears that hook
local clearOne = clear_callback
clear_callback = function(id)
    if id == nil and currentHook ~= nil then
        return engineBareClear()
    end
    return clearOne(id)
end
-- the entities are in the save: put back by a load like the rest of the heap
local saveWorld, loadWorld = save_state, load_state
local heaps = {}
save_state = function(slot) heaps[slot] = deepcopy(heap); saveWorld(slot) end
load_state = function(slot) heap = deepcopy(heaps[slot]); loadWorld(slot) end
-- the stretch the first drill plays again (offsets 120..239) has a critter born in it
-- and one that dies in it; another is there all along
CRITTER = 7
local stepAll = step
step = function()
    stepAll()
    if off == 10 then spawn(CRITTER) end
    if off == 60 then doomed = spawn(CRITTER) end
    if off == 180 and doomed ~= nil then destroy(doomed) end
    if off == 150 then spawn(CRITTER) end
end
"""

GATE = """
Determinism.head(ON.PRE_UPDATE, "gate", function()
    if Rollback ~= nil then Rollback.preUpdate() end
    for i = 1, 2 do
        state.player_inputs.player_slots[i].buttons_gameplay = inputs[i][off] or 0
    end
    off = off + 1
end)
"""

MOD = """
-- a hosted mod: a timeout set every 50 frames, 70 frames on; a global interval
inReplay = 0
env.set_callback(function()
    if state.time_level % 50 == 0 then
        env.set_timeout(function()
            world[2].x = world[2].x + 1
            if Rollback.resimulating then inReplay = inReplay + 1 end
        end, 70)
    end
end, ON.POST_UPDATE)
env.set_global_interval(function() world[1].hp = world[1].hp + 1 end, 45)
"""


def build(tmp_path, flag, entities=False):
    if flag is not None:
        (tmp_path / "mo_rollback.on").write_text(flag, encoding="utf-8")
    (tmp_path / "mo_rollback_verdict.txt").write_text(
        f"PASS\nmods=m:1:abc\nrollback={REVISION}\nversion=2.0.0-test\n", encoding="utf-8")
    (tmp_path / "Mods" / "Packs" / "fake.mod").mkdir(parents=True, exist_ok=True)
    rt = lupa.LuaRuntime(unpack_returned_tuples=True)
    rt.globals().DIR = str(tmp_path)
    rt.execute(ENGINE)
    if entities:
        # Overlunky's per-entity hooks (entity_engine.py) in this engine's update and save
        rt.execute(ENTITY_ENGINE)
        rt.execute(ENTITY_WORLD)
        rt.execute(ENTITY_HOOKS)
    rt.execute(CALLBACKS)
    rt.execute(DETERMINISM)
    rt.execute(GATE)
    rt.execute(HOSTED_STATE)
    rt.execute(ROLLBACK)
    rt.execute(MOD_HOST)
    rt.execute("""report = { ok = false, modules = {}, callbacks = {}, missing = {}, files = 0,
        refused = 0, missingModules = {}, missingTextures = {}, skippedTextures = {} }""")
    # a live sandbox for the pack `fake.mod`: code loaded as Mods/Packs/fake.mod/... is its
    rt.execute("env = ModHost.newSandbox(report, {inert = false, packDir = 'fake.mod'})")
    rt.execute(MOD)
    rt.execute("for f = 0, 2000 do inputs[2][f] = (f % 13 < 6) and 1 or 2; inputs[1][f] = (f % 9 < 4) and 1 or 0 end")
    return rt


def world(rt):
    return [(rt.eval(f"world[{i}].x"), rt.eval(f"world[{i}].vx"), rt.eval(f"world[{i}].hp"))
            for i in (1, 2)]


@pytest.fixture
def pair(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    return build(tmp_path / "a", "drill=2"), build(tmp_path / "b", None)


def test_drills_over_a_mods_timers_come_back_to_the_world_they_left(pair):
    drilled, plain = pair
    for rt in (drilled, plain):
        rt.execute("frames(1000)")
    made = int(drilled.eval("Rollback.drills.made"))
    assert made >= 6, made
    assert int(drilled.eval("Rollback.drills.different")) == 0, (
        (pathlib.Path(str(drilled.globals().DIR)) / "mo_rollback_report.txt").read_text())
    assert int(drilled.eval("Rollback.drills.same")) == made
    assert int(drilled.eval("inReplay")) > 0, "no timeout fired inside a drill: the test proves nothing"


def test_and_the_game_goes_on_as_it_does_without_them(pair):
    drilled, plain = pair
    for rt in (drilled, plain):
        rt.execute("frames(1000)")
    assert world(drilled) == world(plain)
    assert drilled.eval("off") == plain.eval("off")
    assert drilled.eval("regens") == 0


EACH_FRAME = ["""
    env.set_callback(function() world[1].x = world[1].x * 1.0001 + state.time_level % 3 end, ON.FRAME)
""", """
    env.set_callback(function() world[2].x = world[2].x * 1.0002 end, ON.GAMEFRAME)
    env.set_callback(function() world[2].x = world[2].x + 0.5 end, ON.FRAME)
    env.set_callback(function() world[2].x = world[2].x * 0.9998 end, ON.GAMEFRAME)
"""]


@pytest.mark.parametrize("mod", EACH_FRAME)
def test_a_drill_runs_what_a_mod_has_for_every_frame_as_the_game_did(pair, mod):
    """Those for ON.FRAME and for ON.GAMEFRAME together, each once a frame, in the order in which they were registered (dev138). What they do comes to
    something else in another order, or once more, or once less."""
    drilled, plain = pair
    for rt in (drilled, plain):
        rt.execute(mod + "frames(1000)")
    made = int(drilled.eval("Rollback.drills.made"))
    assert made >= 6 and int(drilled.eval("Rollback.drills.same")) == made, (
        (pathlib.Path(str(drilled.globals().DIR)) / "mo_rollback_report.txt").read_text())
    assert world(drilled) == world(plain)


# ------------------------------------------------------------------ where a replay parts (dev100)

READ_THE_WORLD = """
-- the random streams read off the world, so a world that parts shows in them
prng.get_pair = function(_, c) return math.floor((world[1].x + world[2].x) * 1000) + c, c end
"""


def test_a_drill_that_comes_back_different_says_after_which_update_it_parted(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rt = build(tmp_path, "drill=2")
    rt.execute(READ_THE_WORLD + """
        local realStep = step
        step = function()
            realStep()
            if Rollback.resimulating and off == 150 then world[2].x = world[2].x + 1 end
        end
        frames(260)
    """)
    text = (tmp_path / "mo_rollback_report.txt").read_text(encoding="utf-8")
    assert "drill 1 at 1:239: the replay came back to the world it left: DIFFERENT" in text, text
    assert ("the replay first parted from the first play at 1:150, after its update (frame 30"
            " of the 119 replayed): the random streams") in text, text


def test_or_after_which_gameframe(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rt = build(tmp_path, "drill=2")
    rt.execute(READ_THE_WORLD + """
        env.set_callback(function()
            if Rollback.resimulating and off == 150 then world[1].x = world[1].x + 1 end
        end, ON.GAMEFRAME)
        frames(260)
    """)
    text = (tmp_path / "mo_rollback_report.txt").read_text(encoding="utf-8")
    assert ("the replay first parted from the first play at 1:150, after its GAMEFRAME (frame 30"
            " of the 119 replayed)") in text, text


def test_a_drill_that_comes_back_identical_says_nothing_of_it(pair):
    drilled, _ = pair
    drilled.execute(READ_THE_WORLD + "frames(700)")
    text = (pathlib.Path(str(drilled.globals().DIR)) / "mo_rollback_report.txt").read_text(encoding="utf-8")
    assert "IDENTICAL" in text and "first parted" not in text and "every frame read" not in text, text


def test_each_thing_read_is_said_where_it_first_parts(tmp_path, monkeypatch):
    # what parts first need not be all that parts: the camera parting later is said too
    monkeypatch.chdir(tmp_path)
    rt = build(tmp_path, "drill=2")
    rt.execute(READ_THE_WORLD + """
        state.camera, state.camera_layer = { adjusted_focus_x = 0, adjusted_focus_y = 0 }, 0
        local realStep = step
        step = function()
            realStep()
            if Rollback.resimulating and off == 150 then world[2].x = world[2].x + 1 end
            if Rollback.resimulating and off == 170 then state.camera.adjusted_focus_x = 5 end
        end
        frames(260)
    """)
    text = (tmp_path / "mo_rollback_report.txt").read_text(encoding="utf-8")
    first = text.index("the replay first parted from the first play at 1:150, after its update")
    then = text.index("then at 1:170, after its update (frame 50 of the 119 replayed): the camera"
                      " (0.00000,0.00000 layer 0, then 5.00000,0.00000 layer 0)")
    assert first < then, text
    assert text.count("the random stream") == 1, "a stream that parted is said once"


def test_a_replay_that_parts_on_the_frame_it_went_back_to_says_so(tmp_path, monkeypatch):
    # the checkpoint's own GAMEFRAME, the first thing a replay plays
    monkeypatch.chdir(tmp_path)
    rt = build(tmp_path, "drill=2")
    rt.execute(READ_THE_WORLD + """
        env.set_callback(function()
            if Rollback.resimulating and off == 120 then world[1].x = world[1].x + 1 end
        end, ON.GAMEFRAME)
        frames(260)
    """)
    text = (tmp_path / "mo_rollback_report.txt").read_text(encoding="utf-8")
    assert ("the replay first parted from the first play at 1:120, after its GAMEFRAME"
            " (the frame it went back to): the random streams") in text, text


# ------------------------------------------------------------------ dev101: names, the log, the stretch

def test_a_stream_with_two_names_is_called_by_both(tmp_path, monkeypatch):
    # room XWKS: one player's report said EXTRA_SPAWNS (5), the other's AI (5)
    monkeypatch.chdir(tmp_path)
    rt = build(tmp_path, "drill=2")
    rt.execute("""
        PRNG_CLASS = { PROCEDURAL_SPAWNS = 0, PARTICLES = 2, EXTRA_SPAWNS = 5, AI = 5, FX = 9 }
        prng.get_pair = function(_, c)
            if c == 5 then return math.floor(world[2].x * 1000), c end
            return c, c
        end
        local realStep = step
        step = function()
            realStep()
            if Rollback.resimulating and off == 150 then world[2].x = world[2].x + 1 end
        end
        frames(260)
    """)
    text = (tmp_path / "mo_rollback_report.txt").read_text(encoding="utf-8")
    assert "after its update (frame 30 of the 119 replayed): the random stream AI/EXTRA_SPAWNS (5)" in text, text


def test_the_trace_goes_in_the_desync_log_once(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rt = build(tmp_path, "drill=2")
    rt.execute(READ_THE_WORLD + """
        logged = {}
        DesyncLog = { earlyEvent = function(fmt, ...) logged[#logged + 1] = string.format(fmt, ...) end,
                      event = function(fmt, ...) logged[#logged + 1] = string.format(fmt, ...) end }
        local realStep = step
        step = function()
            realStep()
            if Rollback.resimulating and off == 150 then world[2].x = world[2].x + 1 end
        end
        frames(260)
    """)
    logged = [str(v) for v in rt.eval("logged").values()]
    assert sum("first parted" in line for line in logged) == 1, logged


ENTITIES = """
-- the level's entities, as the engine lists them: uid -> type, moved by the update
MASK, LAYER = { ANY = 0, MONSTER = 4, ITEM = 8 }, { BOTH = -128 }
ents = { [10] = 300, [11] = 301, [12] = 419 }
nextUid = 13
types = { [300] = { search_flags = 4 }, [301] = { search_flags = 4 }, [419] = { search_flags = 8 },
          [500] = { search_flags = 8 } }
function get_type(ty) return types[ty] end
function get_entity_type(uid) return ents[uid] end
function get_entities_by(_, mask)
    local out = {}
    for uid, ty in pairs(ents) do
        if mask == 0 or (types[ty].search_flags & mask) ~= 0 then out[#out + 1] = uid end
    end
    table.sort(out)
    return out
end
-- the engine's list is in the save: put back by a load like the rest of the heap
local realSave, realLoad = save_state, load_state
local kept = {}
save_state = function(slot)
    local c = {}
    for k, v in pairs(ents) do c[k] = v end
    kept[slot] = { ents = c, nextUid = nextUid }
    realSave(slot)
end
load_state = function(slot)
    local c = {}
    for k, v in pairs(kept[slot].ents) do c[k] = v end
    ents, nextUid = c, kept[slot].nextUid
    realLoad(slot)
end
-- in the stretch the drill plays again (offsets 120..239): a monster spawns, an item goes
local realStep = step
step = function()
    realStep()
    if off == 170 then ents[nextUid] = 301; nextUid = nextUid + 1 end
    if off == 200 then ents[12] = nil end
end
"""


def test_a_drill_says_which_entities_came_and_went_in_its_stretch(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rt = build(tmp_path, "drill=2")
    rt.execute(ENTITIES + """
        env.set_post_entity_spawn(function() end, 0, MASK.ANY, { 301 })
        frames(260)
    """)
    text = (tmp_path / "mo_rollback_report.txt").read_text(encoding="utf-8")
    assert "IDENTICAL" in text, text
    assert ("(its stretch: 1 entity came and 1 went, 1 and 0 of them of types a hosted mod's"
            " spawn callbacks watch)") in text, text
    assert "came: " not in text, "the types are listed only for a drill that came back different"


def test_and_for_one_that_came_back_different_by_type(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rt = build(tmp_path, "drill=2")
    rt.execute(ENTITIES + READ_THE_WORLD + """
        env.set_post_entity_spawn(function() end, 0, MASK.MONSTER)
        local stepped = step
        step = function()
            stepped()
            if Rollback.resimulating and off == 150 then world[2].x = world[2].x + 1 end
        end
        frames(260)
    """)
    text = (tmp_path / "mo_rollback_report.txt").read_text(encoding="utf-8")
    assert "    came: 301 x1*" in text, text
    assert "    went: 419 x1\n" in text, text


def test_what_the_hosted_spawn_callbacks_watch_is_kept_until_they_are_cleared(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rt = build(tmp_path, "drill=2")
    rt.execute(ENTITIES + """
        a = env.set_post_entity_spawn(function() end, 0, MASK.ANY, 300, 419)
        b = env.set_post_entity_spawn(function() end, 0, MASK.ITEM)
    """)
    watched = rt.eval("function(t) return ModHost.spawnWatched(t) end")
    assert (watched(300), watched(419), watched(301), watched(500)) == (True, True, False, True)
    rt.execute("env.clear_callback(b)")
    assert (watched(419), watched(500)) == (True, False)
    rt.execute("env.clear_callback(a)")
    assert not watched(300)


# ------------------------------------------------------------------ dev102: entity hooks across a load

HOOKED_MOD = """
-- a hosted mod that hooks every critter at its spawn: its update moves spelunker 2
env.set_post_entity_spawn(function(ent)
    ent:set_post_update_state_machine(function(self)
        world[2].x = world[2].x + 0.001 * self.uid
    end)
end, 0, 0, CRITTER)
"""


def test_a_drill_over_hooked_entities_born_and_dying_in_its_stretch_comes_back_identical(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rt = build(tmp_path, "drill=2", entities=True)
    rt.execute(HOOKED_MOD + "frames(260)")
    text = (tmp_path / "mo_rollback_report.txt").read_text(encoding="utf-8")
    assert "entity hooks: watched on 1 entity metatable;" in text, text
    assert "drill 1 at 1:239: the replay came back to the world it left: IDENTICAL" in text, text
    # off: the critter born in the stretch (the replay brings its own), then going home
    # the replay's hook of it and the hook of the critter that died again in the replay;
    # on: the born critter's first hook; hooked again: the critter that had died
    assert "(entity hooks over its loads: 3 turned off, 1 turned back on, 1 hooked again)" in text, text


def test_unwatched_the_same_drill_comes_back_different(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rt = build(tmp_path, "drill=2\nhooks=0", entities=True)
    rt.execute(HOOKED_MOD + "frames(260)")
    text = (tmp_path / "mo_rollback_report.txt").read_text(encoding="utf-8")
    assert "entity hooks: not watched (hooks=0)" in text, text
    assert "drill 1 at 1:239: the replay came back to the world it left: DIFFERENT" in text, text


def _spelunkers(rt):
    return [(rt.eval(f"world[{i}].x"), rt.eval(f"world[{i}].hp")) for i in (1, 2)]


def test_and_after_its_drills_the_game_goes_on_as_without_them(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    drilled = build(tmp_path / "a", "drill=2", entities=True)
    plain = build(tmp_path / "b", None, entities=True)
    for rt in (drilled, plain):
        rt.execute(HOOKED_MOD + "frames(700)")
    assert int(drilled.eval("Rollback.drills.same")) == int(drilled.eval("Rollback.drills.made")) >= 4
    assert _spelunkers(drilled) == _spelunkers(plain)


def test_unwatched_a_drill_leaves_the_born_critters_hooks_doubled(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    drilled = build(tmp_path / "a", "drill=2\nhooks=0", entities=True)
    plain = build(tmp_path / "b", None, entities=True)
    for rt in (drilled, plain):
        rt.execute(HOOKED_MOD + "frames(400)")
    born = drilled.eval("heap.nextUid - 1")
    assert drilled.eval(f"hooksOf({born})") == 2 and plain.eval(f"hooksOf({born})") == 1
    assert _spelunkers(drilled) != _spelunkers(plain)


SELF_CLEARING_MOD = """
-- a hosted mod whose critter hook clears itself, bare, on its 20th run: the critter born
-- at 150 does that at 170, inside the stretch a drill plays again -- in the replay,
-- inside our own tail
env.set_post_entity_spawn(function(ent)
    local runs = 0
    ent:set_post_update_state_machine(function(self)
        runs = runs + 1
        world[2].x = world[2].x + 0.01
        if runs == 20 then env.clear_callback() end -- the mod's: through its sandbox
    end)
end, 0, 0, CRITTER)
"""


def test_a_hook_clearing_itself_inside_a_replay_is_cleared_as_in_the_first_play(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rt = build(tmp_path, "drill=2", entities=True)
    rt.execute(SELF_CLEARING_MOD + "frames(260)")
    text = (tmp_path / "mo_rollback_report.txt").read_text(encoding="utf-8")
    assert "drill 1 at 1:239: the replay came back to the world it left: IDENTICAL" in text, text
    assert "refused a bare clear_callback()" not in text


# ------------------------------------------------------------------ dev103: a hosted mod's own state across a load

def _hosted(code):
    """Code loaded as the hosted pack's own file, into its sandbox: what a load puts back."""
    return f"""
local hostedChunk = assert(load([==[{code}]==], "@Mods/Packs/fake.mod/main.lua", "t", env))
hostedChunk()
"""


def _report(tmp_path):
    return (tmp_path / "mo_rollback_report.txt").read_text(encoding="utf-8")


COUNTER_MOD = _hosted("""
-- its own counter, in a closure: spelunker 2 moves once, on its 150th update -- inside the
-- stretch the first drill plays again (offsets 120..239)
local n = 0
set_callback(function()
    n = n + 1
    if n == 150 then world[2].x = world[2].x + 5 end
end, ON.POST_UPDATE)
""")


def test_a_drill_over_a_mods_own_counter_comes_back_identical(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rt = build(tmp_path, "drill=2")
    rt.execute(COUNTER_MOD + "frames(260)")
    text = _report(tmp_path)
    assert "hosted mods' Lua state: kept by every save, with what they registered" in text, text
    assert "hosted mods' Lua state: the first save kept " in text, text
    assert "drill 1 at 1:239: the replay came back to the world it left: IDENTICAL" in text, text
    # the counter, back to what it was at the checkpoint; going home it is where the
    # replay brought it, the first play's
    assert ("(hosted mods over its loads: Lua state put back in 0 tables and 1 upvalues;"
            " 0 of their registrations shut, 0 opened again)") in text, text
    # dev104: what the checkpoints since the last drill took (JOSE gave only the first's)
    assert "(hosted mods' Lua state since the last drill: " in text, text
    assert " ms on average, " in text and " ms at worst; " in text, text


def test_without_it_the_same_drill_comes_back_different(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rt = build(tmp_path, "drill=2\nluastate=0")
    rt.execute(COUNTER_MOD + "frames(260)")
    text = _report(tmp_path)
    assert "hosted mods' Lua state: not kept (luastate=0)" in text, text
    assert "drill 1 at 1:239: the replay came back to the world it left: DIFFERENT" in text, text
    assert "hosted mods over its loads" not in text
    assert "hosted mods' Lua state since the last drill" not in text


REGISTERS_MOD = _hosted("""
-- a callback registered inside the stretch, at 150: until then the replay must not run it,
-- and from then once
set_callback(function()
    if state.time_level == 150 then
        set_callback(function() world[2].x = world[2].x + 0.01 end, ON.POST_UPDATE)
    end
end, ON.POST_UPDATE)
""")


def test_a_drill_over_a_callback_registered_in_its_stretch_comes_back_identical(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rt = build(tmp_path, "drill=2")
    rt.execute(REGISTERS_MOD + "frames(260)")
    text = _report(tmp_path)
    assert "drill 1 at 1:239: the replay came back to the world it left: IDENTICAL" in text, text
    # shut: the first play's at the load, then the replay's going home; opened: the first
    # play's going home
    assert "2 of their registrations shut, 1 opened again)" in text, text


def test_unkept_it_runs_from_the_replays_first_frame_and_twice_after(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rt = build(tmp_path, "drill=2\nluastate=0")
    rt.execute(REGISTERS_MOD + "frames(260)")
    assert "drill 1 at 1:239: the replay came back to the world it left: DIFFERENT" in _report(tmp_path)


CLEARS_MOD = _hosted("""
-- a callback it had all along, cleared inside the stretch, at 170: the replay must run it
-- until then
local id
id = set_callback(function()
    world[2].x = world[2].x + 0.01
    if state.time_level == 170 then clear_callback(id) end
end, ON.POST_UPDATE)
""")


def test_a_drill_over_a_callback_cleared_in_its_stretch_comes_back_identical(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rt = build(tmp_path, "drill=2")
    rt.execute(CLEARS_MOD + "frames(260)")
    text = _report(tmp_path)
    assert "drill 1 at 1:239: the replay came back to the world it left: IDENTICAL" in text, text
    assert "0 of their registrations shut, 1 opened again)" in text, text


def test_unkept_the_cleared_one_is_missing_from_the_replay(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rt = build(tmp_path, "drill=2\nluastate=0")
    rt.execute(CLEARS_MOD + "frames(260)")
    assert "drill 1 at 1:239: the replay came back to the world it left: DIFFERENT" in _report(tmp_path)


# an event outside the ordered passes, fired by the engine's update: the gate alone keeps it
OUTSIDE_THE_PASSES = """
ON.POST_PROCESS_INPUT = 40
local stepPlain = step
step = function() stepPlain(); fire(ON.POST_PROCESS_INPUT) end
"""

SELF_CLEARING_OUTSIDE = OUTSIDE_THE_PASSES + _hosted("""
-- clears itself, bare, on its 170th run: inside the stretch
local runs = 0
set_callback(function()
    runs = runs + 1
    world[2].x = world[2].x + 0.02
    if runs == 170 then clear_callback() end
end, ON.POST_PROCESS_INPUT)
""")


def test_a_bare_clear_in_a_callback_outside_the_passes_is_shut_and_comes_back(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rt = build(tmp_path, "drill=2")
    rt.execute(SELF_CLEARING_OUTSIDE + "frames(260)")
    text = _report(tmp_path)
    assert "drill 1 at 1:239: the replay came back to the world it left: IDENTICAL" in text, text
    assert "0 of their registrations shut, 1 opened again)" in text, text
    assert "refused a bare clear_callback()" not in text


ORDERED_MOD = _hosted("""
-- three callbacks whose order shows in the world; the middle one leaves at 160 and the
-- replay must run it, in its place, until then
trail = {}
set_callback(function() world[2].x = world[2].x * 1.001 + 1 end, ON.POST_UPDATE)
local mid
mid = set_callback(function()
    world[2].x = world[2].x * 0.999 + 2
    if state.time_level == 160 then clear_callback(mid) end
end, ON.POST_UPDATE)
set_callback(function() world[2].x = world[2].x * 1.0005 - 3 end, ON.POST_UPDATE)
""")


def test_an_ordered_callback_comes_back_in_its_place(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rt = build(tmp_path, "drill=2")
    rt.execute(ORDERED_MOD + "frames(260)")
    text = _report(tmp_path)
    assert "drill 1 at 1:239: the replay came back to the world it left: IDENTICAL" in text, text


TABLES_MOD = _hosted("""
-- what it tracks, by frame, added and dropped as it goes, and walked with pairs: the
-- order it is walked in shows in the world
tracked = {}
set_callback(function()
    local t = state.time_level
    if t % 7 == 0 then tracked[t] = { born = t, w = (t % 5) + 1 } end
    for k, v in pairs(tracked) do
        world[2].x = world[2].x * 0.99 + v.w * 0.01
        if t - v.born > 40 then tracked[k] = nil end
    end
end, ON.POST_UPDATE)
""")


def test_a_drill_over_a_table_it_adds_to_and_walks_comes_back_identical(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rt = build(tmp_path, "drill=2")
    rt.execute(TABLES_MOD + "frames(260)")
    text = _report(tmp_path)
    assert "drill 1 at 1:239: the replay came back to the world it left: IDENTICAL" in text, text


ALL_OF_IT = (COUNTER_MOD + REGISTERS_MOD + CLEARS_MOD + SELF_CLEARING_OUTSIDE + ORDERED_MOD
             + TABLES_MOD)


def test_after_drills_over_all_of_it_the_game_goes_on_as_without_them(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    drilled = build(tmp_path / "a", "drill=2")
    plain = build(tmp_path / "b", None)
    for rt in (drilled, plain):
        rt.execute(ALL_OF_IT + "frames(800)")
    made = int(drilled.eval("Rollback.drills.made"))
    assert made >= 5 and int(drilled.eval("Rollback.drills.same")) == made, _report(tmp_path / "a")
    assert world(drilled) == world(plain)


def test_unkept_the_game_does_not(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    drilled = build(tmp_path / "a", "drill=2\nluastate=0")
    plain = build(tmp_path / "b", None)
    for rt in (drilled, plain):
        rt.execute(ALL_OF_IT + "frames(800)")
    assert world(drilled) != world(plain)


def test_a_shut_registration_is_cleared_for_good_once_no_save_can_want_it(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rt = build(tmp_path, "drill=2")
    rt.execute(CLEARS_MOD + "frames(260)")
    # cleared at 170: shut, while the checkpoint at 120 (and a drill's) may want it back
    assert rt.eval("select(2, ModHost.regCounts())") == 1
    # three checkpoints a ring keeps: by 480 the one at 120 is written over, and with it
    # goes the last save that had it open (let go of at once, not when Lua collects it)
    rt.execute("collectgarbage('stop'); frames(400)")
    assert rt.eval("select(2, ModHost.regCounts())") == 0
    assert int(rt.eval("ModHost.regStats.swept")) == 1


def test_clearing_it_once_more_after_that_is_no_refusal(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rt = build(tmp_path, "drill=2")
    rt.execute("""kept = env.set_callback(function() end, ON.POST_UPDATE)
        frames(150); env.clear_callback(kept); env.clear_callback(kept)
        collectgarbage('stop'); frames(500)""")
    assert int(rt.eval("ModHost.regStats.swept")) == 1
    rt.execute("env.clear_callback(kept)")
    assert (rt.eval("report.refused") or 0) == 0


def test_alone_a_clear_is_the_engines_at_once(tmp_path, monkeypatch):
    # no rollback here, so no save to go back to: nothing is shut, everything is cleared
    monkeypatch.chdir(tmp_path)
    rt = build(tmp_path, None)
    rt.execute(CLEARS_MOD + "frames(260)")
    assert rt.eval("select(2, ModHost.regCounts())") == 0
    assert int(rt.eval("ModHost.regStats.shut")) == 0


# ------------------------------------------------------------------ an entity's user_data (dev106)
#
# Overlunky keeps `ent.user_data` by uid, outside the save (tests/test_entity_user_data.py).
# Rooms JOSE, ZMAQ and XPUI: each drill that came back different had a monster die in the
# replay and not in the first play, or the other way round.

USER_DATA_MOD = _hosted("""
-- what it makes of each critter is in the critter's user_data: how many updates it has
-- had. A critter without one is no longer its critter, and it says so in the world.
set_post_entity_spawn(function(ent)
    ent.user_data = { n = 0 }
    ent:set_post_update_state_machine(function(self)
        local d = self.user_data
        if d == nil then
            world[1].x = world[1].x + 100
            return
        end
        d.n = d.n + 1
        world[2].x = world[2].x + 0.001 * d.n
    end)
end, 0, 0, CRITTER)
""")


def test_a_drill_over_what_a_mod_keeps_in_user_data_comes_back_identical(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rt = build(tmp_path, "drill=2", entities=True)
    rt.execute(USER_DATA_MOD + "frames(260)")
    text = _report(tmp_path)
    assert "userdata=1" in text and "entity user_data: kept by every save; every load puts each entity's back" in text, text
    assert "entity user_data: the first save found one on 2 entities" in text, text
    assert "drill 1 at 1:239: the replay came back to the world it left: IDENTICAL" in text, text
    # back to the checkpoint: the critter that had died has its own again (put back);
    # the one born in the stretch is not in that world, and the replay gives it a new one
    # at its spawn before anything reads the old (0 cleared when read again). Going home:
    # the born critter has the first play's table again (put back), and the one that died
    # again in the replay is not in that world.
    assert ("(entity user_data over its loads: 2 put back, 0 cleared, 2 of entities not in the"
            " world loaded, 0 of those cleared when read again; 2 entities have one)") in text, text


def test_unkept_the_same_drill_comes_back_different(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rt = build(tmp_path, "drill=2\nuserdata=0", entities=True)
    rt.execute(USER_DATA_MOD + "frames(260)")
    text = _report(tmp_path)
    assert "entity user_data: not kept (userdata=0)" in text, text
    assert "drill 1 at 1:239: the replay came back to the world it left: DIFFERENT" in text, text
    assert "entity user_data over its loads" not in text


def test_after_drills_over_user_data_the_game_goes_on_as_without_them(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    drilled = build(tmp_path / "a", "drill=2", entities=True)
    plain = build(tmp_path / "b", None, entities=True)
    for rt in (drilled, plain):
        rt.execute(USER_DATA_MOD + "frames(700)")
    assert int(drilled.eval("Rollback.drills.same")) == int(drilled.eval("Rollback.drills.made")) >= 4
    assert _spelunkers(drilled) == _spelunkers(plain)
    for uid in (1, 3):
        assert drilled.eval(f"get_entity({uid}).user_data.n") == plain.eval(f"get_entity({uid}).user_data.n")


def test_unkept_identical_looking_drills_leave_the_players_another_game(tmp_path, monkeypatch):
    """ZMAQ: twelve drills came back identical, and the server still parted from both
    players. What a drill does to user_data stays after it has gone home."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    drilled = build(tmp_path / "a", "drill=2\nuserdata=0", entities=True)
    plain = build(tmp_path / "b", None, entities=True)
    for rt in (drilled, plain):
        rt.execute(USER_DATA_MOD + "frames(700)")
    assert drilled.eval("get_entity(1).user_data.n") != plain.eval("get_entity(1).user_data.n")
    assert _spelunkers(drilled) != _spelunkers(plain)


def test_without_the_entity_watch_user_data_is_not_kept_and_the_report_says_so(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rt = build(tmp_path, "drill=2\nhooks=0", entities=True)
    rt.execute("frames(130)")
    assert "entity user_data: NOT kept: the entity classes are not watched (hooks=0)" in _report(tmp_path)


def test_a_restart_vote_does_not_forget_the_current_levels_hooks(tmp_path):
    rt = build(tmp_path, "drill=10", entities=True)
    rt.execute("""
        local e = get_entity(spawn(7))
        e.user_data = {held = true}
        e:set_post_update_state_machine(function() end)
        Determinism.head(ON.PRE_LOAD_SCREEN, "restart vote", function() return true end)
        env.set_callback(function() error("blocked load reached the mod") end, ON.PRE_LOAD_SCREEN)
        before = EntityHooks.capture()
        blocked = fire(ON.PRE_LOAD_SCREEN)
        held = EntityHooks.capture()
        data = EntityHooks.dataCapture()
        fire(ON.POST_LEVEL_DESTRUCTION)
        gone = EntityHooks.capture()
    """)
    assert rt.eval("blocked")
    assert rt.eval("held.screen == before.screen and #held.on == 1")
    assert rt.eval("data.screen == before.screen")
    assert rt.eval("gone.screen ~= before.screen and #gone.on == 0")
