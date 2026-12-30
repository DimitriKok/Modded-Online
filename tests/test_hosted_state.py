"""A hosted mod's own Lua state across a load (src/hostedState.lua, dev103).

A save and a load hold the game's heap and nothing of Lua. What a hosted mod keeps in Lua
-- the upvalues of its functions, the fields of its tables, their metatables -- is
captured at every save and put back at every load, in place, whatever the mod: these
tests host code loaded as a pack's (Mods/Packs/fake.mod/...), change its state, and put
it back. What is not the mod's (our globals, Lua's libraries, our own functions) is never
touched.

Run:  python -m pytest tests/test_hosted_state.py -q
"""

from __future__ import annotations

import pathlib

import lupa
import pytest

PACK = pathlib.Path(__file__).resolve().parent.parent
HOSTED_STATE = (PACK / "src" / "hostedState.lua").read_text(encoding="utf-8")

SETUP = r"""
clock = 0
function get_ms() return clock end
env = setmetatable({}, { __index = _G })
extraRoots = {}
-- the mod host, as far as a capture asks it: the pack, its sandbox, its functions we hold
ModHost = {
    stateRoots = function()
        local values = { env }
        for _, v in ipairs(extraRoots) do values[#values + 1] = v end
        return { packs = { "fake.mod" }, values = values }
    end,
}
-- hosted code: loaded as the pack's own file, into its sandbox
function host(src, name)
    local f = assert(load(src, "@Mods/Packs/fake.mod/" .. (name or "main.lua"), "t", env))
    return f()
end
"""


@pytest.fixture
def rt():
    r = lupa.LuaRuntime(unpack_returned_tuples=True)
    r.execute(SETUP)
    r.execute(HOSTED_STATE)
    return r


def test_a_counter_in_a_closure_goes_back_to_what_it_was_at_the_save(rt):
    rt.execute("""
        host([[
            local n = 0
            function tick() n = n + 1; return n end
        ]])
        env.tick(); env.tick()
        saved = HostedState.capture()
        env.tick(); env.tick(); env.tick()
        put = HostedState.restore(saved)
    """)
    assert rt.eval("env.tick()") == 3
    assert rt.eval("put.cells") == 1


def test_a_tables_fields_go_back_in_place(rt):
    rt.execute("""
        host([[
            state = { hp = 4, list = { 1, 2, 3 }, gone = "here" }
            kept = state
        ]])
        saved = HostedState.capture()
        env.state.hp = 1
        env.state.list[4] = 9
        env.state.gone = nil
        env.state.added = true
        HostedState.restore(saved)
    """)
    assert rt.eval("rawequal(env.state, env.kept)"), "the table is the same one, put back in place"
    assert rt.eval("env.state.hp") == 4
    assert rt.eval("#env.state.list") == 3
    assert rt.eval("env.state.gone") == "here"
    assert rt.eval("env.state.added") is None


def test_a_field_pointing_at_a_table_made_after_the_save_points_back(rt):
    rt.execute("""
        host([[ holder = { cur = { name = "first" } } ]])
        T = { first = env.holder.cur } -- (a global of ours would not be the mod's: one level down)
        saved = HostedState.capture()
        env.holder.cur = { name = "second" }
        T.first.name = "changed"
        HostedState.restore(saved)
    """)
    assert rt.eval("rawequal(env.holder.cur, T.first)")
    assert rt.eval("env.holder.cur.name") == "first"


def test_cycles_and_tables_as_keys(rt):
    rt.execute("""
        host([[
            a = { }
            b = { back = a }
            a.next = b
            byTable = { [a] = 1, [b] = 2 }
        ]])
        saved = HostedState.capture()
        env.byTable[env.a] = 10
        env.b.back = nil
        HostedState.restore(saved)
    """)
    assert rt.eval("env.byTable[env.a]") == 1
    assert rt.eval("rawequal(env.b.back, env.a)")


def test_a_metatable_set_after_the_save_goes_and_one_taken_off_comes_back(rt):
    rt.execute("""
        host([[
            proto = { kind = "crate" }
            item = setmetatable({}, { __index = proto })
            plain = {}
        ]])
        saved = HostedState.capture()
        setmetatable(env.item, nil)
        setmetatable(env.plain, { __index = function() return "x" end })
        HostedState.restore(saved)
    """)
    assert rt.eval("env.item.kind") == "crate"
    assert rt.eval("env.plain.anything") is None


def test_an_upvalue_two_closures_share_is_put_back_for_both(rt):
    rt.execute("""
        host([[
            local count = 0
            function add() count = count + 1 end
            function read() return count end
        ]])
        env.add()
        saved = HostedState.capture()
        env.add(); env.add()
        HostedState.restore(saved)
    """)
    assert rt.eval("env.read()") == 1


def test_a_closure_only_we_hold_is_reached_through_the_roots_we_give(rt):
    rt.execute("""
        local cb = host([[
            local seen = 0
            return function() seen = seen + 1; return seen end
        ]])
        extraRoots[1] = cb   -- as a registration of ours holds the mod's callback
        heldCb = cb
        cb()
        saved = HostedState.capture()
        cb(); cb()
        HostedState.restore(saved)
    """)
    assert rt.eval("heldCb()") == 2


def test_a_function_the_engine_holds_in_the_registry_is_reached_too(rt):
    rt.execute("""
        local cb = host([[
            local fired = 0
            return function() fired = fired + 1; return fired end
        ]])
        local reg = debug.getregistry()
        reg[#reg + 1] = cb      -- a reference the engine holds (luaL_ref)
        engineHeld = cb
        cb()
        saved = HostedState.capture()
        cb(); cb(); cb()
        HostedState.restore(saved)
    """)
    assert rt.eval("engineHeld()") == 2


def test_what_is_not_the_mods_is_never_touched(rt):
    rt.execute("""
        OURS = { count = 1 }      -- a global of our state, which the mod reads
        ourCounter = 0
        local function bump() ourCounter = ourCounter + 1 end  -- our own function
        local mine = { n = 0 }
        function ourNext() mine.n = mine.n + 1; return mine.n end
        env.bump = bump
        env.ourNext = ourNext
        host([[ ref = OURS; f = ourNext ]])
        saved = HostedState.capture()
        OURS.count = 5
        env.ourNext(); env.ourNext()
        HostedState.restore(saved)
    """)
    assert rt.eval("OURS.count") == 5, "a global table of ours is not the mod's"
    assert rt.eval("ourNext()") == 3, "our own function's upvalues are not the mod's"
    assert rt.eval("rawequal(env.ref, OURS)")


def test_a_table_unchanged_since_the_last_capture_keeps_its_record(rt):
    rt.execute("""
        host([[ big = {}; for i = 1, 100 do big[i] = { i = i } end; small = { a = 1 } ]])
        first = HostedState.capture()
        changedFirst = HostedState.stats.changed
        env.small.a = 2
        second = HostedState.capture()
        changedSecond = HostedState.stats.changed
    """)
    assert rt.eval("changedFirst") >= 102
    assert rt.eval("changedSecond") == 1, "only the table that changed is copied again"
    # and the first capture still puts back what it saw
    rt.execute("HostedState.restore(first)")
    assert rt.eval("env.small.a") == 1


def test_a_changed_table_that_did_not_grow_is_walked_in_the_order_it_was(rt):
    rt.execute("""
        host([[ byUid = {} ; for uid = 1000, 1040, 3 do byUid[uid] = uid end ]])
        local function order(t)
            local out = {}
            for k in pairs(t) do out[#out + 1] = k end
            return table.concat(out, ",")
        end
        before = order(env.byUid)
        saved = HostedState.capture()
        env.byUid[1003] = nil
        env.byUid[1009] = nil
        env.byUid[1000] = "changed"
        put = HostedState.restore(saved)
        after = order(env.byUid)
    """)
    assert rt.eval("after") == rt.eval("before")
    assert rt.eval("put.tables") == 1 and rt.eval("put.reordered") == 0


def test_a_field_holding_nan_is_not_a_change(rt):
    rt.execute("""
        host([[ odd = { v = 0/0 } ]])
        HostedState.capture()
        HostedState.capture()
        changed = HostedState.stats.changed
        saved = HostedState.capture()
        put = HostedState.restore(saved)
    """)
    assert rt.eval("changed") == 0
    assert rt.eval("put.tables") == 0


def test_putting_back_twice_is_putting_back_once(rt):
    rt.execute("""
        host([[ s = { a = 1 } ; local n = 0 ; function inc() n = n + 1 end ; function get() return n end ]])
        saved = HostedState.capture()
        env.s.a = 2; env.inc()
        HostedState.restore(saved)
        again = HostedState.restore(saved)
    """)
    assert rt.eval("again.tables") == 0 and rt.eval("again.cells") == 0
    assert rt.eval("env.s.a") == 1 and rt.eval("env.get()") == 0


def test_a_coroutine_is_counted_not_put_back(rt):
    rt.execute("""
        host([[ co = coroutine.create(function() coroutine.yield(1) end) ]])
        HostedState.capture()
    """)
    assert rt.eval("HostedState.stats.threads") == 1
    assert "coroutines, whose own stacks are not put back" in rt.eval("HostedState.describe()")


def test_a_state_past_the_limit_is_not_kept_and_a_load_leaves_it(rt):
    rt.execute("""
        host([[ big = {} ; for i = 1, 50 do big[i] = i end ]])
        HostedState.LIMIT = 20
        saved = HostedState.capture()
        env.big[1] = "changed"
        put = HostedState.restore(saved)
    """)
    assert "more than 20" in rt.eval("saved.failed")
    assert rt.eval("put") is None
    assert rt.eval("env.big[1]") == "changed"


def test_turned_off_it_keeps_nothing(rt):
    rt.execute("HostedState.enabled = false; saved = HostedState.capture()")
    assert rt.eval("saved") is None


def test_with_nothing_hosted_it_keeps_nothing(rt):
    rt.execute("""
        ModHost.stateRoots = function() return { packs = {}, values = {} } end
        saved = HostedState.capture()
    """)
    assert rt.eval("saved") is None


def test_the_report_says_what_a_capture_kept(rt):
    rt.execute("""
        host([[ local n = 0 ; function f() n = n + 1 end ; t = { 1, 2, 3 } ]])
        HostedState.capture()
    """)
    text = rt.eval("HostedState.describe()")
    assert "tables" in text and "upvalues of 1 of its functions" in text and "a capture took" in text, text


def test_each_window_says_what_its_captures_cost(rt):
    """JOSE's report gave the first capture's cost only (every table new). Each drill's
    line now says what the checkpoints since the last one took, which is what a hitch
    every two seconds would be."""
    rt.execute("""
        host([[ t = { 1, 2, 3 } ]])
        -- each capture reads the clock as it starts and as it ends: it took `took` ms
        for _, took in ipairs({ 10, 40, 20 }) do
            local c = 0
            get_ms = function() local v = c; c = c + took; return v end
            HostedState.capture()
        end
        n, avg, worst = HostedState.window()
        n2 = HostedState.window()
    """)
    assert rt.eval("n") == 3
    assert rt.eval("avg") == pytest.approx(70 / 3)
    assert rt.eval("worst") == 40
    assert rt.eval("n2") == 0, "a window is taken once"


# ------------------------------------------------------------------ a mod's weak tables (dev108)
#
# Room MHFA: the two players' mod states were the same size at every drill up to 2-1 and
# 2,118 tables apart on 2-2, with their logs alike until then. Until dev108 a capture held
# every field of every table, weak or not, and the last record of each table was kept: from
# the first save on, nothing a hosted mod held weakly was ever collected, where on a
# machine that keeps no saves (the simulation server) it was.

WEAK_CACHE = """
host([[
    cache = setmetatable({}, { __mode = "v" })   -- what the mod has made of things, by number
    function fill(n) for i = 1, n do cache[i] = { n = i } end end
    function size() local n = 0 for _ in pairs(cache) do n = n + 1 end return n end
]])
function gc() collectgarbage(); collectgarbage() end
"""


def test_without_a_capture_what_a_mod_holds_weakly_is_collected(rt):
    rt.execute(WEAK_CACHE + "env.fill(100); gc()")
    assert rt.eval("env.size()") == 0


def test_a_capture_does_not_keep_alive_what_the_mod_holds_weakly(rt):
    rt.execute(WEAK_CACHE + "env.fill(100); saved = HostedState.capture(); gc()")
    assert rt.eval("env.size()") == 0, "a capture held the mod's cache: it can only grow"
    assert rt.eval("saved.failed") is None


def test_nor_does_what_is_kept_for_the_next_capture(rt):
    """The last record of every table is kept to compare the next with: it held the cache
    after the capture itself was gone."""
    rt.execute(WEAK_CACHE + """
        for round = 1, 5 do
            env.fill(100)
            saved = HostedState.capture()
            saved = nil
            gc()
            sizes = sizes or {}
            sizes[round] = env.size()
        end
    """)
    assert list(rt.eval("sizes").values()) == [0, 0, 0, 0, 0]


def test_the_mods_state_does_not_grow_with_what_it_let_go_of(rt):
    rt.execute(WEAK_CACHE + """
        counts = {}
        for round = 1, 4 do
            env.fill(200)
            gc()                               -- the mod's garbage, as on any machine
            HostedState.capture()
            counts[round] = HostedState.stats.tables
        end
    """)
    counts = list(rt.eval("counts").values())
    assert counts == [counts[0]] * 4, counts


def test_what_a_weak_table_holds_that_is_alive_goes_back(rt):
    rt.execute(WEAK_CACHE + """
        host([[ keep = { n = 7 }; cache.a = keep; cache.count = 3 ]])
        saved = HostedState.capture()
        env.cache.a = nil            -- the stretch: the mod drops it from its cache
        env.cache.count = 9
        env.cache.b = env.keep
        env.keep.n = 8
        put = HostedState.restore(saved)
    """)
    assert rt.eval("rawequal(env.cache.a, env.keep)"), "an entry whose object is alive was not put back"
    assert rt.eval("env.cache.b") is None and rt.eval("env.cache.count") == 3
    assert rt.eval("env.keep.n") == 7
    assert rt.eval("put.reordered") == 0


def test_what_was_collected_since_the_save_does_not_come_back(rt):
    rt.execute(WEAK_CACHE + """
        env.fill(10)
        host([[ keep = cache[4] ]])
        saved = HostedState.capture()
        gc()
        HostedState.restore(saved)
    """)
    assert rt.eval("env.size()") == 1 and rt.eval("rawequal(env.cache[4], env.keep)")


def test_what_is_kept_under_a_live_key_is_the_mods_state(rt):
    """The private data of an object, kept under the object in a weak-keyed table: alive
    as long as the object is, and reached from nowhere else."""
    rt.execute("""
        host([[
            private = setmetatable({}, { __mode = "k" })
            thing = {}
            private[thing] = { hits = 2, parts = { 1, 2 } }
            function hits() return private[thing].hits end
        ]])
        saved = HostedState.capture()
        env.private[env.thing].hits = 5
        env.private[env.thing].parts[3] = 3
        HostedState.restore(saved)
    """)
    assert rt.eval("env.hits()") == 2 and rt.eval("#env.private[env.thing].parts") == 2


def test_and_under_a_key_reached_only_after_the_weak_table_was(rt):
    rt.execute("""
        host([[
            a_private = setmetatable({}, { __mode = "k" })   -- walked before `z_thing` is
            local thing = {}
            a_private[thing] = { hits = 2 }
            z_holder = { thing }
        ]])
        saved = HostedState.capture()
        env.a_private[env.z_holder[1]].hits = 5
        HostedState.restore(saved)
    """)
    assert rt.eval("env.a_private[env.z_holder[1]].hits") == 2


def test_what_is_kept_under_a_dead_key_is_not_held(rt):
    rt.execute("""
        host([[
            private = setmetatable({}, { __mode = "k" })
            private[{}] = { big = {} }
            function size() local n = 0 for _ in pairs(private) do n = n + 1 end return n end
        ]])
        saved = HostedState.capture()
        collectgarbage(); collectgarbage()
    """)
    assert rt.eval("env.size()") == 0


def test_a_userdata_key_the_mod_holds_counts_as_reached(rt):
    """An entity kept in a field, and what the mod makes of it kept under it."""
    rt.globals().ent = object()
    rt.execute("""
        host([[
            private = setmetatable({}, { __mode = "k" })
            mine = ent
            private[ent] = { hits = 2 }
        ]])
        saved = HostedState.capture()
        env.private[ent].hits = 5
        HostedState.restore(saved)
    """)
    assert rt.eval("env.private[ent].hits") == 2


def test_a_weak_tables_plain_fields_are_ordinary_fields(rt):
    rt.execute("""
        host([[ cache = setmetatable({ hits = 1, name = "x" }, { __mode = "kv" }) ]])
        saved = HostedState.capture()
        env.cache.hits = 9; env.cache.name = nil; env.cache.more = true
        HostedState.restore(saved)
    """)
    assert rt.eval("env.cache.hits") == 1 and rt.eval("env.cache.name") == "x"
    assert rt.eval("env.cache.more") is None


def test_the_report_says_how_much_the_mod_holds_weakly(rt):
    rt.execute(WEAK_CACHE + "host([[ keep = {}; cache.a = keep; cache.n = 1 ]]); HostedState.capture()")
    text = rt.eval("HostedState.describe()")
    assert "1 weak table, 1 of their entries held as weakly as the mod holds them" in text, text


# ------------------------------------------------------------------ how big it is, on every machine

INPUT_SYNC = (PACK / "src" / "inputSync.lua").read_text(encoding="utf-8").replace("\r\n", "\n")
NL = "\n"


def _fn(text, start):
    i = text.index(start)
    return text[i:text.index(NL + "end" + NL, i) + len(NL + "end" + NL)]


def test_the_size_counts_what_is_held_strongly_apart_from_what_is_held_weakly(rt):
    rt.execute(WEAK_CACHE + """
        host([[ keep = { a = 1, b = { 2 } }; cache.k = keep; cache.n = 5 ]])
        -- Lua 5.4 can collect all 50 weak values during the first size call.
        -- Make the two measurements straddle a known collection on both runtimes.
        collectgarbage("stop")
        env.fill(50)
        size = HostedState.size()
        collectgarbage("restart")
    """)
    # env, keep, keep.b, cache, cache's metatable: tables; the 50 in the cache are not the mod's to count
    assert rt.eval("size.weakTables") == 1 and rt.eval("size.weakEntries") == 51
    before = (rt.eval("size.tables"), rt.eval("size.values"))
    rt.execute("gc(); size = HostedState.size()")
    assert rt.eval("size.weakEntries") == 1, "the cache's garbage was held by the measuring"
    assert (rt.eval("size.tables"), rt.eval("size.values")) == before, (
        "what the collector took changed the count of what the mod holds strongly")


def test_measuring_keeps_nothing(rt):
    rt.execute(WEAK_CACHE + "env.fill(100); for _ = 1, 3 do HostedState.size() end; gc()")
    assert rt.eval("env.size()") == 0
    assert rt.eval("HostedState.stats.captures") == 0, "a size is not a capture"


def test_the_size_agrees_with_a_capture(rt):
    rt.execute("""
        host([[
            local n = 0
            function tick() n = n + 1 end
            state = { list = { 1, 2, 3 }, deep = { { } } }
        ]])
        size = HostedState.size()
        HostedState.capture()
    """)
    assert rt.eval("size.tables") == rt.eval("HostedState.stats.tables")
    assert rt.eval("size.values") == rt.eval("HostedState.stats.values")


def test_nothing_hosted_has_no_size(rt):
    rt.execute("ModHost.stateRoots = function() return { packs = {}, values = {} } end")
    assert rt.eval("HostedState.size()") is None


def test_every_machine_says_it_at_every_floor_and_sends_it_with_its_fingerprint():
    send = _fn(INPUT_SYNC, "function module.sendWorldDigest()")
    assert "pcall(hs.size)" in send
    assert "ms = myFloorDigest.mod" in send, "the world host's is not sent"
    assert "hosted mods' Lua state: %d tables, %d fields and" in send, "it is not in the floor's block"
    assert 'mod = type(payload.ms) == "table" and payload.ms or nil' in INPUT_SYNC


def test_a_size_that_differs_from_the_world_hosts_is_said_once_a_floor():
    check = _fn(INPUT_SYNC, "function module.checkFloorDigest(s)")
    r = lupa.LuaRuntime(unpack_returned_tuples=True)
    r.execute("""
        module = {}
        Network = { isWorldHost = function() return false end }
        lines = {}
        DesyncLog = { event = function(fmt, ...) lines[#lines + 1] = string.format(fmt, ...) end,
            floorMismatch = function() end }
        function errorf() end
        local myFloorDigest, hostFloorDigests = nil, {}
        local runMismatchSeq, floorMismatchSeq = nil, nil
    """ + check + """
        function set(mine, host)
            myFloorDigest = { seq = 11, ent = 5, mod = mine }
            hostFloorDigests[11] = { ent = 5, mod = host }
        end
    """)
    r.execute("set({ 12856, 70000 }, { 12856, 70000 }); module.checkFloorDigest(11)")
    assert list(r.eval("lines").values()) == []
    r.execute("set({ 10738, 61000 }, { 12856, 70000 }); module.checkFloorDigest(11); module.checkFloorDigest(11)")
    lines = list(r.eval("lines").values())
    assert lines == ["HOSTED LUA STATE on seq 11 DIFFERS in size from the world host's: 10738 tables and"
                     " 61000 fields here, 12856 and 70000 there -- the mod is not in the same state on"
                     " the two machines"], lines
    r.execute("lines = {}; set(nil, { 1, 1 }); module.checkFloorDigest(11)")  # an older build's
    assert list(r.eval("lines").values()) == []


@pytest.mark.parametrize("setup", [
    "env.t = {}; for i=1,50000 do env.t[i] = i end",
    "env.t = {}; for i=1,5000 do env.t[i] = { n=i } end",
    "env.t = setmetatable({}, {__mode='k'}); for i=1,50000 do env.t[i] = i end",
])
def test_prediction_can_stop_a_large_walk_without_poisoning_the_next_save(rt, setup):
    rt.execute(setup)
    rt.execute("""
        function get_ms() clock = clock + 1; return clock end
        ok, why = pcall(HostedState.capture, 5)
        assert(not ok and tostring(why):find("deadline"))
        assert(HostedState.stats.captures == 0)
        saved = HostedState.capture()
        env.t[1] = -1
        HostedState.restore(saved)
        assert(env.t[1] ~= -1)
    """)
