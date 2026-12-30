"""A hosted mod's timers are Modded Online's, not the engine's (dev99, modHost "hosted timers").

Overlunky keeps a script's timers in maps of its own, outside the game's heap: level
timers (set_timeout, set_interval) count state.time_level, global ones the engine's
frame counter, which IS in the heap. A rollback loads a save of the heap and plays its
frames again, and neither map goes back with it: a timeout that fired after the
checkpoint never fires in the replay, one set after it fires twice, the engine fires
level timers from inside update_state() ahead of the passes the replay runs after it,
and a load takes the frame counter back, so an engine interval stands still until the
counter is past where it last ran.

So each hosted timer is ours -- an id of our own, run in order by one dispatcher of each
kind that is an engine timer -- and a rollback keeps and puts back all of it. The engine
here keeps timers as Overlunky does, and a load puts back only the frame counter and
the level's time.

Run:  python -m pytest tests/test_hosted_timers.py -q
"""

from __future__ import annotations

import pathlib
import textwrap

import lupa
import pytest

PACK = pathlib.Path(__file__).resolve().parent.parent
DETERMINISM = (PACK / "src" / "determinism.lua").read_text(encoding="utf-8")
CALLBACKS = (PACK / "src" / "callbacks.lua").read_text(encoding="utf-8")
MOD_HOST = (PACK / "src" / "modHost.lua").read_text(encoding="utf-8")

BASE = 0x40000000

ENGINE = """
ON = {
    FRAME = 1, GAMEFRAME = 2, LOADING = 3, LEVEL = 4,
    PRE_LEVEL_GENERATION = 5, POST_LEVEL_GENERATION = 6,
    PRE_LOAD_LEVEL_FILES = 7, PRE_LOAD_SCREEN = 8,
    PRE_UPDATE = 9, POST_UPDATE = 10, GUIFRAME = 11, BLOCKED_UPDATE = 12,
    POST_LOAD_SCREEN = 13,
}
SCREEN = { MENU = 4, OPTIONS = 5, CAMP = 11, LEVEL = 12, TRANSITION = 13 }
frameNo = 1000
st = { world = 2, level = 1, theme = 2, time_total = 900, time_level = 10,
       screen = SCREEN.LEVEL, screen_next = SCREEN.LEVEL }
function get_frame() return frameNo end
function get_local_state() return st end
function get_adventure_seed() return 0x5EEDF00D, 0xD125E0C4 end
function seed_prng() end
prng = { get_pair = function(_, c) return c, c end, set_pair = function() end }

callbacks, nextId, cleared, current = {}, 0, {}, nil
engineErrors, spawnHooks = {}, {}
function set_callback(fn, kind)
    nextId = nextId + 1
    callbacks[nextId] = { fn = fn, kind = kind }
    return nextId
end
function set_post_entity_spawn(fn, ...)
    nextId = nextId + 1
    spawnHooks[nextId] = fn
    return nextId
end
function clear_callback(id)
    if id == nil then id = current end
    if id ~= nil then cleared[id] = true end
end
--- The engine calls back into Lua from native code (a spawn): string.gsub stands in
--- for that, a C function between the caller and the hook.
function spawnSomething()
    for id, fn in pairs(spawnHooks) do
        if not cleared[id] then
            local outer = current
            current = id
            local _ = ("x"):gsub(".", function() fn() end)
            current = outer
        end
    end
end
function fire(kind, ...)
    local ids = {}
    for id, cb in pairs(callbacks) do
        if cb.kind == kind and not cleared[id] then ids[#ids + 1] = id end
    end
    table.sort(ids)
    local result
    for _, id in ipairs(ids) do
        local outer = current
        current = id
        local ok, r = pcall(callbacks[id].fn, ...)
        current = outer
        if not ok then engineErrors[#engineErrors + 1] = tostring(r) end
        if ok and r ~= nil then result = r end
    end
    return result
end

-- the engine's timers, as Overlunky keeps them (lua_vm.cpp, lua_backend.cpp)
levelTimers, globalTimers = {}, {}
function set_interval(fn, frames)
    nextId = nextId + 1
    levelTimers[nextId] = { fn = fn, interval = frames, lastRan = st.time_level }
    return nextId
end
function set_timeout(fn, frames)
    nextId = nextId + 1
    if type(frames) ~= "number" then
        badFrames = frames -- whatever the engine makes of it, it is the engine's
        return nextId
    end
    levelTimers[nextId] = { fn = fn, timeout = st.time_level + frames }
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
local function runTimers(list, now)
    local ids = {}
    for id in pairs(list) do ids[#ids + 1] = id end
    table.sort(ids)
    for _, id in ipairs(ids) do
        local t = list[id]
        if t ~= nil and cleared[id] then
            list[id] = nil
        elseif t ~= nil then
            if t.interval ~= nil then
                if now >= t.lastRan + t.interval then
                    local outer = current
                    current = id
                    local ok, keep = pcall(t.fn)
                    current = outer
                    t.lastRan = now
                    if not ok then engineErrors[#engineErrors + 1] = tostring(keep)
                    elseif keep == false then list[id] = nil end
                end
            elseif now >= t.timeout then
                local outer = current
                current = id
                local ok, err = pcall(t.fn)
                current = outer
                list[id] = nil
                if not ok then engineErrors[#engineErrors + 1] = tostring(err) end
            end
        end
    end
end
held = false
--- One engine update (StateUpdate): PRE_UPDATE, the update -- the level's time moves
--- unless the gate held it -- POST_UPDATE, then every script's update: global timers,
--- the callbacks (GAMEFRAME), level timers.
function update(isHeld)
    held = isHeld == true
    frameNo = frameNo + 1
    fire(ON.PRE_UPDATE)
    if not held then
        st.time_level = st.time_level + 1
        st.time_total = st.time_total + 1
        fire(ON.POST_UPDATE)
    else
        fire(ON.BLOCKED_UPDATE)
    end
    runTimers(globalTimers, frameNo)
    fire(ON.GAMEFRAME)
    runTimers(levelTimers, st.time_level)
end
function frames(n) for _ = 1, n do update(false) end end
--- A save state's load: the heap's frame counter and the level's time go back; the
--- engine's timer maps do not.
function load(frame, timeLevel)
    frameNo = frame
    st.time_level = timeLevel
end
InputSync = { heldFrame = function() return held end, gateFirst = function(fn) return fn end }
inRoom = true
Network = { isInRun = function() return inRoom end }
Rollback = { resimulating = false }
"""


@pytest.fixture
def rt(tmp_path, monkeypatch):
    (tmp_path / "Mods" / "Packs" / "fake.mod").mkdir(parents=True, exist_ok=True)
    monkeypatch.chdir(tmp_path)
    r = lupa.LuaRuntime(unpack_returned_tuples=True)
    r.execute(ENGINE)
    r.execute(textwrap.dedent("""
        printed = {}
        function errorf(fmt, ...) printed[#printed + 1] = tostring(fmt) end
        function dbg() end
        function get_ms() return 0 end
        packRoot = "."
        function PackPath(n) return packRoot .. "/" .. n end
    """))
    r.execute(CALLBACKS)
    r.execute(DETERMINISM)
    r.execute(MOD_HOST)
    r.execute("""report = { ok = false, modules = {}, callbacks = {}, missing = {}, files = 0,
        refused = 0, missingModules = {}, missingTextures = {}, skippedTextures = {} }""")
    r.execute("env = ModHost.newSandbox(report, {inert = false})")
    return r


def ints(rt, expr):
    return [int(v) for v in rt.eval(expr).values()]


def engine_level_timers(rt):
    return list(rt.eval("levelTimers").keys())


# ------------------------------------------------------------------ level timers


def test_a_timeout_in_a_room_is_ours_and_fires_on_its_level_frame(rt):
    rt.execute("firedAt = {}; id = env.set_timeout(function() firedAt[#firedAt + 1] = st.time_level end, 5)")
    assert int(rt.eval("id")) >= BASE, "the engine was handed the mod's timeout"
    assert len(engine_level_timers(rt)) == 1, "one engine timer: ours, which runs every hosted one"
    rt.execute("frames(8)")
    assert ints(rt, "firedAt") == [15], "fired where the engine's would: time_level 10 + 5"
    assert rt.eval("ModHost.hostedTimerCount()")[0] == 0


def test_alone_a_level_timer_is_the_engines(rt):
    rt.execute("inRoom = false; id = env.set_timeout(function() end, 5)")
    assert int(rt.eval("id")) < BASE
    assert int(rt.eval("id")) in engine_level_timers(rt)


def test_an_interval_fires_every_frames_and_a_false_ends_it(rt):
    rt.execute("""
        firedAt = {}
        env.set_interval(function()
            firedAt[#firedAt + 1] = st.time_level
            if #firedAt == 3 then return false end
        end, 4)
    """)
    rt.execute("frames(20)")
    assert ints(rt, "firedAt") == [14, 18, 22]


def test_a_held_frame_moves_no_level_timer(rt):
    rt.execute("firedAt = {}; env.set_timeout(function() firedAt[#firedAt + 1] = st.time_level end, 2)")
    for held in (True, True, False, True, False):
        rt.execute(f"update({'true' if held else 'false'})")
    assert ints(rt, "firedAt") == [12]


def test_timers_run_in_the_order_the_mod_set_them(rt):
    rt.execute("""
        order = {}
        for i = 1, 6 do env.set_timeout(function() order[#order + 1] = i end, 3) end
        frames(4)
    """)
    assert ints(rt, "order") == [1, 2, 3, 4, 5, 6]


def test_clearing_one_of_ours_by_its_id(rt):
    rt.execute("""
        fired = 0
        local id = env.set_timeout(function() fired = fired + 1 end, 3)
        env.clear_callback(id)
        frames(5)
    """)
    assert int(rt.eval("fired")) == 0
    assert int(rt.eval("report.refused")) == 0, "the mod's own timer id was refused"
    assert all(int(k) < BASE for k in rt.eval("cleared").keys()), "an id of ours reached the engine"


def test_a_bare_clear_inside_a_timer_clears_that_timer_and_not_the_dispatcher(rt):
    rt.execute("""
        a, b = 0, 0
        env.set_interval(function() a = a + 1; if a == 2 then env.clear_callback() end end, 1)
        env.set_interval(function() b = b + 1 end, 1)
        frames(6)
    """)
    assert int(rt.eval("a")) == 2, "the timer that cleared itself ran on"
    assert int(rt.eval("b")) == 6, "the bare clear reached our dispatcher, and the other timer died"


def test_a_bare_clear_in_an_engine_callback_inside_a_timer_is_that_callbacks(rt):
    """A spawn the timer sets off calls a hook of the mod's, whose bare clear means the
    hook -- the engine's current callback -- not the timer it happens to sit in."""
    rt.execute("""
        hookRan, timerRan = 0, 0
        hookId = env.set_post_entity_spawn(function() hookRan = hookRan + 1; env.clear_callback() end, 0)
        env.set_interval(function() timerRan = timerRan + 1; spawnSomething() end, 1)
        frames(4)
    """)
    assert int(rt.eval("timerRan")) == 4, "the hook's bare clear took the timer"
    assert int(rt.eval("hookRan")) == 1
    assert rt.eval("cleared[hookId]") is True


def test_the_level_timers_end_with_the_screen(rt):
    rt.execute("""
        fired = 0
        env.set_timeout(function() fired = fired + 1 end, 30)
        st.screen_next = SCREEN.TRANSITION
        fire(ON.PRE_LOAD_SCREEN)
        frames(40)
    """)
    assert int(rt.eval("fired")) == 0, "a timer of the floor left behind fired on the next"
    rt.execute("again = 0; env.set_timeout(function() again = again + 1 end, 2); frames(3)")
    assert int(rt.eval("again")) == 1, "set after the load, it did not run: no dispatcher"


def test_the_options_screen_keeps_them(rt):
    rt.execute("""
        fired = 0
        env.set_timeout(function() fired = fired + 1 end, 5)
        st.screen_next = SCREEN.OPTIONS
        fire(ON.PRE_LOAD_SCREEN)
        frames(6)
    """)
    assert int(rt.eval("fired")) == 1


def test_a_frame_count_the_engine_would_not_take_goes_to_it_as_it_is(rt):
    rt.execute("id = env.set_timeout(function() end, 'soon')")
    assert int(rt.eval("id")) < BASE
    assert rt.eval("badFrames") == "soon"


def test_the_watchdog_sets_a_dropped_dispatcher_again(rt):
    rt.execute("""
        fired = 0
        env.set_interval(function() fired = fired + 1 end, 1)
        frames(2)
        for id in pairs(levelTimers) do levelTimers[id] = nil end   -- the engine lost it
        frames(6)
    """)
    assert int(rt.eval("fired")) >= 5, "the timers stopped for good"


# ------------------------------------------------------------------ a rollback


def replay(rt, n):
    """What rollback.lua's replay does with the timers, frame by frame, on a world the
    test has just loaded: a frame simulated, its global timers, its level timers."""
    rt.execute(f"""
        Rollback.resimulating = true
        ModHost.beginReplayTimers()
        for _ = 1, {n} do
            ModHost.replayFrameTimers()
            st.time_level = st.time_level + 1
            ModHost.replayGlobalTimers()
            ModHost.replayLevelTimers()
        end
        ModHost.endReplayTimers(true, true)
        Rollback.resimulating = false
    """)


def test_a_rollback_puts_a_fired_timeout_back_and_it_fires_again_once(rt):
    rt.execute("""
        firedAt = {}
        env.set_timeout(function() firedAt[#firedAt + 1] = st.time_level end, 3)
        kept = ModHost.timersCapture()       -- the checkpoint, at time_level 10
        frames(5)                             -- fired at 13
        load(1000, 10)
        ModHost.timersRestore(kept)
    """)
    replay(rt, 5)
    rt.execute("frames(5)")
    assert ints(rt, "firedAt") == [13, 13], "the replay did not fire it, or fired it twice"


def test_one_set_after_the_checkpoint_is_not_left_to_fire_twice(rt):
    rt.execute("""
        firedAt = {}
        kept = ModHost.timersCapture()       -- the checkpoint, at time_level 10
        frames(2)
        env.set_timeout(function() firedAt[#firedAt + 1] = st.time_level end, 20)
        load(1000, 10)
        ModHost.timersRestore(kept)          -- before it was set
    """)
    replay(rt, 2)
    rt.execute("env.set_timeout(function() firedAt[#firedAt + 1] = st.time_level end, 20); frames(25)")
    assert ints(rt, "firedAt") == [32]


def test_a_replay_gives_a_timer_the_id_it_had(rt):
    rt.execute("""
        kept = ModHost.timersCapture()
        first = env.set_timeout(function() end, 5)
        ModHost.timersRestore(kept)
        second = env.set_timeout(function() end, 5)
    """)
    assert int(rt.eval("first")) == int(rt.eval("second"))


def test_a_global_timer_counts_the_frames_a_replay_plays_again(rt):
    rt.execute("""
        firedOn = {}
        env.set_global_interval(function() firedOn[#firedOn + 1] = st.time_level end, 3)
        frames(4)                             -- 11 (at once) and 14
        kept = ModHost.timersCapture()       -- after 14: 15, 16, 17 to count
        frames(5)                             -- 17
        load(1004, 14)
        ModHost.timersRestore(kept)
    """)
    replay(rt, 5)                             # 17 again
    rt.execute("frames(6)")                   # 20 and 23: the count goes on, nothing stands still
    assert ints(rt, "firedOn") == [11, 14, 17, 17, 20, 23]


def every(rt, name, frames, api="set_global_interval"):
    rt.execute(f"{name} = {{}}; env.{api}(function() {name}[#{name} + 1] = st.time_total end, {frames})")


#: What `get_frame()` says to the mods on every game of the run, as a floor begins: here that is three more than the run's time.
A_FLOOR_BEGINS = "ModHost.timersGoBy(st.time_total + 3)"


def test_on_a_floor_of_a_run_a_global_interval_goes_by_what_every_game_has(rt):
    """One from before had counted another number of frames on each game (dev139)."""
    every(rt, "old", 7)
    rt.execute("frames(5)")                   # 901 at once, and 5 of 7
    rt.execute("fire(ON.PRE_LEVEL_GENERATION)")
    every(rt, "new", 7)                       # this floor's: at once, and every 7 from there
    rt.execute(f"frames(1); {A_FLOOR_BEGINS}; frames(15)")
    assert ints(rt, "old") == [901, 907, 914, 921], "not at the multiples of that number (907 + 3 = 130 * 7)"
    assert ints(rt, "new") == [906, 913, 920]
    rt.execute(f"fire(ON.PRE_LEVEL_GENERATION); frames(3); {A_FLOOR_BEGINS}; frames(6)")
    assert ints(rt, "new") == [906, 913, 920, 928], "on the next floor it is one from before"


def test_a_floor_that_nobody_was_told_is_being_built(rt):
    """Then all of them are from before, whatever the last floor was."""
    rt.execute(f"fire(ON.PRE_LEVEL_GENERATION); {A_FLOOR_BEGINS}")
    every(rt, "one", 7)
    rt.execute(f"frames(5); {A_FLOOR_BEGINS}; frames(16)")
    assert ints(rt, "one") == [901, 907, 914, 921]


def test_a_floor_that_begins_leaves_the_other_timers_alone(rt):
    """A timeout comes once, that many frames after it was set. An interval of no frames or one comes in every update as it is."""
    every(rt, "once", 7, "set_global_timeout")
    every(rt, "none", 0)
    every(rt, "one", 1)
    every(rt, "less", -3)
    every(rt, "level", 7, "set_interval")
    rt.execute(f"frames(5); {A_FLOOR_BEGINS}; frames(3)")
    assert ints(rt, "once") == [907]
    assert ints(rt, "none") == ints(rt, "one") == ints(rt, "less") == list(range(901, 909))
    assert ints(rt, "level") == [907]


def test_after_a_load_the_count_goes_on_from_the_frame_it_put_back(rt):
    """The engine's own interval of ours would wait for the frame counter a load took
    back: the replay sets the dispatchers again, and the count misses no frame."""
    rt.execute("""
        firedOn = {}
        env.set_global_interval(function() firedOn[#firedOn + 1] = st.time_level end, 1)
        frames(3)
        load(990, 13)                         -- the counter ten frames back
        ModHost.endReplayTimers(true, false)
        frames(3)
    """)
    assert ints(rt, "firedOn") == [11, 12, 13, 14, 15, 16]


def test_a_load_nobody_said_costs_the_watchdog_one_frame(rt):
    """A load outside a replay: the watchdog sees the dispatcher behind the counter and
    sets it again on the next frame; the frame the counter went back is not counted."""
    rt.execute("""
        firedOn = {}
        env.set_global_interval(function() firedOn[#firedOn + 1] = st.time_level end, 1)
        frames(3)
        load(990, 13)
        frames(3)
    """)
    assert ints(rt, "firedOn") == [11, 12, 13, 15, 16]


def test_the_frame_a_replay_ended_on_does_not_run_its_timers_twice(rt):
    rt.execute("""
        n = 0
        env.set_interval(function() n = n + 1 end, 1)
        frames(2)
        load(1002, 12)
        Rollback.resimulating = true
        ModHost.beginReplayTimers()
        ModHost.replayLevelTimers()           -- the replay ran this frame's timers itself
        ModHost.endReplayTimers(true, true)
        Rollback.resimulating = false
    """)
    before = int(rt.eval("n"))
    rt.execute("runTimersAgain = true")
    # the engine's script update for the same engine frame: its level timers are not run again
    rt.execute("""
        for id, t in pairs(levelTimers) do
            if not cleared[id] and t.interval ~= nil and st.time_level >= t.lastRan + t.interval then
                t.fn(); t.lastRan = st.time_level
            end
        end
    """)
    assert int(rt.eval("n")) == before


def test_while_a_replay_runs_the_engines_calls_do_nothing(rt):
    rt.execute("""
        n = 0
        env.set_interval(function() n = n + 1 end, 1)
        Rollback.resimulating = true
        frames(3)
        Rollback.resimulating = false
    """)
    assert int(rt.eval("n")) == 0, "a hosted timer ran inside update_state(), ahead of the replayed passes"
