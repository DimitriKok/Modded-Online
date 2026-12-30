"""In a room, a hosted mod's callbacks run in the order it registered them, for every
event they can interact in -- on every machine, whatever order the engine keeps.

Overlunky keeps a script's callbacks in a std::unordered_map, which on Microsoft's
library is a list in registration order but for the callbacks whose ids happened to
share a bucket: those sit next to each other, out of turn. Which ids share one depends
on the ids, and the ids on everything the script ever registered, so two machines keep
the same mod's callbacks in slightly different orders -- and a player who comes back
into a run under way, whose whole history is shorter, in a different order on every
floor. dev77 ran the mod's ON.LEVEL callbacks in registration order (test_level_order).
dev86 does the same for every event a floor is built in and every per-frame event, and
runs ours that must come first (heads) before them and ours that must come last
(tails) after, and keeps what each event does with an answer: PRE_LOAD_SCREEN stops at
the first true, PRE_UPDATE and PRE_LEVEL_GENERATION block on any, the rest ignore it.

The engine here reaches an event's callbacks in an order of its own: a salted hash of
the id (two "machines" that disagree), registration order with new ones last (what
Microsoft's map mostly does), or a list a test spells out.

Run:  python -m pytest tests/test_ordered_passes.py -q
"""

from __future__ import annotations

import pathlib

import lupa
import pytest

PACK = pathlib.Path(__file__).resolve().parent.parent
DETERMINISM = (PACK / "src" / "determinism.lua").read_text(encoding="utf-8")
CALLBACKS = (PACK / "src" / "callbacks.lua").read_text(encoding="utf-8")

ENGINE = """
ON = {
    FRAME = 1, GAMEFRAME = 2, LOADING = 3, LEVEL = 4,
    PRE_LEVEL_GENERATION = 5, POST_LEVEL_GENERATION = 6,
    PRE_LOAD_LEVEL_FILES = 7, PRE_LOAD_SCREEN = 8,
    PRE_UPDATE = 9, POST_UPDATE = 10, GUIFRAME = 11, BLOCKED_UPDATE = 12,
    POST_LOAD_SCREEN = 13, TRANSITION = 14, RESET = 15,
}
STOPS = { [ON.PRE_LOAD_SCREEN] = true }
frameNo = 100
function get_frame() return frameNo end
function get_adventure_seed() return 0x5EEDF00D, 0xD125E0C4 end
st = { world = 2, level = 1, theme = 2, time_total = 900 }
function get_local_state() return st end
function seed_prng() end
prng = { get_pair = function(_, c) return c, c end, set_pair = function() end }

callbacks, nextId, cleared, current = {}, 0, {}, nil
engineErrors, reached, answers = {}, {}, {}
salt = 0
mode = "hash"     -- "hash": a salted order; "append": registration order, new ones last
script = nil      -- a list of ids: the order the engine reaches them in, once
function set_callback(fn, kind)
    nextId = nextId + 1
    callbacks[nextId] = { fn = fn, kind = kind }
    return nextId
end
function clear_callback(id)
    if id == nil then id = current end
    if id ~= nil then cleared[id] = true end
end
local function rank(id) return ((id * 2654435761) ~ (salt * 2246822519)) % 1000003 end
local function nextPick(kind, visited)
    if script ~= nil then
        while #script > 0 do
            local id = table.remove(script, 1)
            if callbacks[id] ~= nil and callbacks[id].kind == kind and not cleared[id] then
                return id
            end
        end
        return nil
    end
    local pick = nil
    if mode == "append" then
        for id = 1, nextId do
            local cb = callbacks[id]
            if cb ~= nil and cb.kind == kind and not visited[id] and not cleared[id] then
                return id
            end
        end
        return nil
    end
    for id, cb in pairs(callbacks) do
        if cb.kind == kind and not visited[id] and not cleared[id]
            and (pick == nil or rank(id) < rank(pick)) then
            pick = id
        end
    end
    return pick
end
--- One firing of `kind`: the engine reaches its callbacks in this machine's order,
--- converts each answer strictly, as handle_function does, and stops at the first
--- true where the event does. Returns what the engine decided.
function fire(kind, ...)
    reached[kind] = {}
    answers[kind] = {}
    local visited, blocked = {}, false
    while true do
        local pick = nextPick(kind, visited)
        if pick == nil then break end
        visited[pick] = true
        reached[kind][#reached[kind] + 1] = pick
        local outer = current
        current = pick
        local ok, ret = pcall(callbacks[pick].fn, ...)
        current = outer
        answers[kind][pick] = ret
        if not ok then
            engineErrors[#engineErrors + 1] = tostring(ret)
        elseif ret ~= nil and type(ret) ~= "boolean" then
            engineErrors[#engineErrors + 1] = "Unexpected return type from function..."
        elseif ret == true then
            blocked = true
            if STOPS[kind] then
                return true
            end
        end
    end
    script = nil
    return blocked
end
--- One update, as StateUpdate runs it: PRE_UPDATE, the update, POST_UPDATE (or
--- BLOCKED_UPDATE when PRE_UPDATE blocked it), then the scripts' own update.
function frame()
    frameNo = frameNo + 1
    if fire(ON.PRE_UPDATE) then
        fire(ON.BLOCKED_UPDATE)
    else
        st.time_total = st.time_total + 1
        fire(ON.POST_UPDATE)
    end
    fire(ON.GAMEFRAME)
end
--- One level load, inside one update.
function levelLoad()
    frameNo = frameNo + 1
    if fire(ON.PRE_LOAD_SCREEN) then return "blocked" end
    fire(ON.PRE_LOAD_LEVEL_FILES)
    fire(ON.PRE_LEVEL_GENERATION)
    fire(ON.POST_LEVEL_GENERATION)
    fire(ON.POST_LOAD_SCREEN)
    return "loaded"
end
"""


def machine(salt=0, active=True, mode="hash", callbacks_module=False, now="nil"):
    rt = lupa.LuaRuntime(unpack_returned_tuples=True)
    rt.execute(ENGINE)
    rt.execute(f'salt = {salt}; mode = "{mode}"')
    if callbacks_module:
        rt.execute(f"nowValue = 0; get_ms = function() return nowValue end")
        rt.execute(CALLBACKS)
    rt.execute(DETERMINISM)
    rt.execute("""
        env = setmetatable({}, {__index = _G})
        -- the host's two wrappers, as modHost puts them in the sandbox: straight through
        env.set_callback = function(fn, kind) return set_callback(fn, kind) end
        env.clear_callback = function(id)
            if id == nil then return clear_callback() end
            return clear_callback(id)
        end
        if Callbacks ~= nil then
            -- ...and as modHost does it with the registry loaded: the engine's own
            -- set_callback, the callback wrapped as a hosted one
            env.set_callback = function(fn, kind)
                return Callbacks.rawSetCallback(Callbacks.hosted(fn, "ON " .. kind), kind)
            end
            env.clear_callback = function(id)
                if id == nil then return Callbacks.rawClearCallback() end
                return Callbacks.rawClearCallback(id)
            end
        end
    """)
    rt.execute(f"activeFlag = {str(active).lower()}; held = false")
    rt.eval("Determinism.install")(rt.eval("env"), rt.eval(
        "{ active = function() return activeFlag end, heldFrame = function() return held end }"))
    rt.execute("ran = {}; ids = {}")
    return rt


def register(rt, n, kind, body="", tag=None):
    """`n` callbacks of the mod for `kind`, each in a file of its own and run in the
    sandbox, as a mod's are. Each notes its tag; `{n}` in `body` is its number."""
    for i in range(1, n + 1):
        label = f"{tag or ''}{i}"
        src = (f"return function(...) ran[#ran + 1] = {label!r}; "
               f"{body.replace('{n}', str(i))} end")
        rt.execute(f'ids[{label!r}] = env.set_callback(load({src!r}, "@hooks/{kind}{i}.lua",'
                   f' "t", env)(), ON.{kind})')


def ran(rt):
    return [str(v) for v in rt.eval("ran").values()]


def clear_ran(rt):
    rt.execute("ran = {}")


def mod_ids(rt):
    return {int(v) for v in rt.eval("ids").values()}


def engine_order(rt, kind):
    ids = {int(v): str(k) for k, v in rt.eval("ids").items()}
    return [ids[int(i)] for i in rt.eval(f"reached[ON.{kind}]").values() if int(i) in ids]


# ----------------------------------------------------------------------- the order

@pytest.mark.parametrize("kind", ["POST_UPDATE", "PRE_UPDATE", "GAMEFRAME"])
def test_two_machines_whose_engines_disagree_run_a_frame_in_one_order(kind):
    host, peer = machine(salt=0), machine(salt=7919)
    for rt in (host, peer):
        register(rt, 6, kind)
        rt.execute("frame(); frame()")
    assert engine_order(host, kind) != engine_order(peer, kind), "the two engines agree; no test"
    assert ran(host) == ran(peer) == ["1", "2", "3", "4", "5", "6"] * 2


@pytest.mark.parametrize("kind", ["PRE_LOAD_SCREEN", "PRE_LOAD_LEVEL_FILES",
                                  "PRE_LEVEL_GENERATION", "POST_LEVEL_GENERATION",
                                  "POST_LOAD_SCREEN"])
def test_two_machines_build_a_floor_in_one_order(kind):
    host, peer = machine(salt=0), machine(salt=104729)
    for rt in (host, peer):
        register(rt, 5, kind)
        rt.execute("levelLoad(); levelLoad()")
    assert ran(host) == ran(peer) == ["1", "2", "3", "4", "5"] * 2


def test_alone_each_runs_at_the_engines_own_turn():
    """Solo play is not lockstep: the engine's order, untouched."""
    rt = machine(salt=7919, active=False)
    register(rt, 6, "POST_UPDATE")
    rt.execute("frame()")
    assert ran(rt) == engine_order(rt, "POST_UPDATE")


def test_each_runs_once_a_frame_however_the_engine_calls():
    rt = machine(salt=31)
    register(rt, 4, "POST_UPDATE")
    rt.execute("for _ = 1, 5 do frame() end")
    assert ran(rt) == ["1", "2", "3", "4"] * 5


def test_two_updates_in_one_engine_frame_are_two_passes():
    """The update's own end, POST_UPDATE, closes a PRE_UPDATE pass: a second update
    on the same frame counter is a second pass, not a repeat of the first."""
    rt = machine(salt=31)
    register(rt, 3, "PRE_UPDATE")
    rt.execute("fire(ON.PRE_UPDATE); fire(ON.POST_UPDATE); fire(ON.PRE_UPDATE)")
    assert ran(rt) == ["1", "2", "3"] * 2


def test_the_same_event_twice_in_one_load_is_two_passes():
    """With nothing that closes it in between, every callback having had its turn is
    what ends the pass: the next one the engine reaches starts the next."""
    rt = machine(salt=31)
    register(rt, 3, "PRE_LOAD_LEVEL_FILES")
    rt.execute("fire(ON.PRE_LOAD_LEVEL_FILES); fire(ON.PRE_LOAD_LEVEL_FILES)")
    assert ran(rt) == ["1", "2", "3"] * 2


def test_one_the_engine_reaches_twice_in_a_pass_runs_once():
    rt = machine(mode="append")
    register(rt, 3, "POST_UPDATE")
    a, b, c = (int(rt.eval(f"ids['{i}']")) for i in "123")
    rt.execute(f"frameNo = frameNo + 1; script = {{ {a}, {b}, {a}, {c} }}; fire(ON.POST_UPDATE)")
    assert ran(rt) == ["1", "2", "3"]


# ---------------------------------------------------- one registered during a pass

@pytest.mark.parametrize("mode", ["append", "hash"])
def test_one_registered_during_the_pass_runs_in_it_after_the_others(mode):
    """The engine nearly always reaches a callback added mid-pass, at the end of its
    list, after every other: it is the pass's, and it runs once, not twice."""
    rt = machine(salt=31, mode=mode)
    register(rt, 3, "POST_UPDATE", body=(
        "if {n} == 2 and not grew then grew = true;"
        " env.set_callback(function() ran[#ran + 1] = 'new' end, ON.POST_UPDATE) end"))
    rt.execute("frame()")
    assert ran(rt) == ["1", "2", "3", "new"]
    clear_ran(rt)
    rt.execute("frame()")
    assert ran(rt) == ["1", "2", "3", "new"]


def test_a_callback_cleared_by_an_earlier_one_does_not_run():
    rt = machine(salt=7919)
    register(rt, 4, "PRE_LEVEL_GENERATION", body="if {n} == 1 then clear_callback(ids['3']) end")
    rt.execute("levelLoad()")
    assert ran(rt) == ["1", "2", "4"]


def test_a_bare_clear_clears_the_callback_that_made_it():
    rt = machine(salt=7919)
    register(rt, 4, "POST_UPDATE", body="if {n} == 3 then clear_callback() end")
    rt.execute("frame(); frame()")
    assert ran(rt) == ["1", "2", "3", "4", "1", "2", "4"]
    assert [int(k) for k in rt.eval("cleared").keys()] == [int(rt.eval("ids['3']"))]


# ------------------------------------------------------------ what an answer does

def test_a_load_screen_stops_at_the_first_true_in_registration_order():
    """PRE_LOAD_SCREEN: the engine stops at the first callback returning true. In the
    batch that is the first in the mod's order, the ones after it do not run, and the
    engine stops when it reaches that one -- the load is blocked, on every machine."""
    for salt in (0, 31, 7919):
        rt = machine(salt=salt)
        register(rt, 4, "PRE_LOAD_SCREEN", body="if {n} == 2 then return true end")
        assert rt.eval("levelLoad()") == "blocked", f"salt {salt}"
        assert ran(rt) == ["1", "2"], f"salt {salt}"


def test_only_a_real_true_stops_it():
    """The engine converts strictly: a 1 is an "Unexpected return type", not a true."""
    rt = machine(salt=31)
    register(rt, 3, "PRE_LOAD_SCREEN", body="if {n} == 1 then return 1 end")
    assert rt.eval("levelLoad()") == "loaded"
    assert ran(rt)[:3] == ["1", "2", "3"]
    assert "Unexpected return type from function..." in list(rt.eval("engineErrors").values())


def test_pre_update_runs_them_all_and_any_true_blocks_the_update():
    for salt in (0, 31, 7919):
        rt = machine(salt=salt)
        register(rt, 4, "PRE_UPDATE", body="if {n} == 1 then return true end")
        rt.execute("blocked = fire(ON.PRE_UPDATE)")
        assert rt.eval("blocked") is True, f"salt {salt}"
        assert ran(rt) == ["1", "2", "3", "4"], f"salt {salt}"


def test_the_engine_gets_each_callbacks_own_answer_at_its_turn():
    rt = machine(salt=7919)
    register(rt, 3, "PRE_LEVEL_GENERATION", body="return {n} == 2")
    rt.execute("levelLoad()")
    by_id = {int(rt.eval(f"ids['{i}']")): i for i in "123"}
    got = {by_id[int(k)]: v for k, v in rt.eval("answers[ON.PRE_LEVEL_GENERATION]").items()
           if int(k) in by_id}
    assert got == {"1": False, "2": True, "3": False}


def test_an_error_stops_nothing_else_and_is_raised_at_its_own_turn():
    rt = machine(salt=7919)
    register(rt, 4, "POST_UPDATE", body="if {n} == 2 then error('boom') end")
    rt.execute("frame()")
    assert ran(rt) == ["1", "2", "3", "4"]
    errors = list(rt.eval("engineErrors").values())
    assert len(errors) == 1 and "boom" in errors[0], errors


# ------------------------------------------------------------ ours, first and last

def own(rt, kind, phase, name):
    rt.execute(f'Determinism.{phase}(ON.{kind}, "{name}", function() ran[#ran + 1] = "{name}" end)')


@pytest.mark.parametrize("salt", [0, 31, 7919, 104729])
def test_our_heads_run_before_the_mod_and_our_tails_after(salt):
    rt = machine(salt=salt)
    own(rt, "PRE_LOAD_SCREEN", "head", "sync")
    register(rt, 3, "PRE_LOAD_SCREEN")
    own(rt, "PRE_LOAD_SCREEN", "tail", "hide")
    rt.execute("levelLoad()")
    assert ran(rt) == ["sync", "1", "2", "3", "hide"]


THREE_OF_OURS = """
    own = {}
    for _, name in ipairs({ "a", "b", "z" }) do
        local register = name == "z" and Determinism.tail or Determinism.head
        own[register(ON.POST_LOAD_SCREEN, name, function() ran[#ran + 1] = name end)] = name
    end
"""


def as_the_engine_has_them(rt):
    order = [rt.eval(f"own[{int(i)}]") for i in rt.eval("reached[ON.POST_LOAD_SCREEN]").values()]
    return [str(name) for name in order if name is not None]


@pytest.mark.parametrize("room", [True, False])
@pytest.mark.parametrize("salt", [0, 31, 7919, 104729])
def test_without_a_hosted_callback_ours_run_in_order_too(salt, room):
    """Our heads, then our tails, each as they were registered. (Until dev135 as the engine had them. With a large mod those that we register
    after it can come before those from the start: the engine keeps all of a script's in a hash map, by their numbers.)"""
    rt = machine(salt=salt)
    rt.execute(THREE_OF_OURS + f"inRun = {str(room).lower()}")
    rt.execute("levelLoad()")
    assert sorted(as_the_engine_has_them(rt)) == ["a", "b", "z"]
    assert ran(rt) == ["a", "b", "z"]
    if salt == 7919:
        assert as_the_engine_has_them(rt) != ["a", "b", "z"], "pick a salt where the engine's order is not ours; no test"


@pytest.mark.parametrize("first, second", ["az", "za"])
def test_two_of_ours_are_enough_for_that(first, second):
    rt = machine()
    rt.execute(THREE_OF_OURS.replace('"a", "b", "z"', '"a", "z"'))
    rt.execute(f"script = {{}}; for id, name in pairs(own) do script[name == '{first}' and 1 or 2] = id end; fire(ON.POST_LOAD_SCREEN)")
    assert as_the_engine_has_them(rt) == [first, second]
    assert ran(rt) == ["a", "z"]


def test_one_of_ours_alone_is_just_called():
    rt = machine(salt=31)
    rt.execute('Determinism.head(ON.POST_LOAD_SCREEN, "one", function() ran[#ran + 1] = tostring(Determinism.inPass(ON.POST_LOAD_SCREEN)) end)')
    rt.execute("levelLoad()")
    assert ran(rt) == ["false"]


@pytest.mark.parametrize("salt", [0, 31, 7919])
def test_a_head_that_blocks_the_load_is_the_last_head_without_a_mod_too(salt):
    """...and our tail still runs: it takes away what a head has shown."""
    rt = machine(salt=salt)
    own(rt, "PRE_LOAD_SCREEN", "head", "first")
    rt.execute('Determinism.head(ON.PRE_LOAD_SCREEN, "skip", function() ran[#ran + 1] = "skip"; return true end)')
    own(rt, "PRE_LOAD_SCREEN", "head", "not any more")
    own(rt, "PRE_LOAD_SCREEN", "tail", "hide")
    assert rt.eval("levelLoad()") == "blocked"
    assert ran(rt) == ["first", "skip", "hide"]


def test_a_head_that_blocks_the_load_keeps_the_mods_callbacks_out_of_it():
    """Our PRE_LOAD_SCREEN returns true to skip a load (an instant restart being
    voted on, a menu screen): the mod's callbacks are for a load that is not happening
    and do not run. Our tail still does."""
    for salt in (0, 31, 7919):
        rt = machine(salt=salt)
        rt.execute('Determinism.head(ON.PRE_LOAD_SCREEN, "skip", function()'
                   ' ran[#ran + 1] = "skip"; return true end)')
        register(rt, 3, "PRE_LOAD_SCREEN")
        own(rt, "PRE_LOAD_SCREEN", "tail", "hide")
        assert rt.eval("levelLoad()") == "blocked", f"salt {salt}"
        assert ran(rt) == ["skip", "hide"], f"salt {salt}"


@pytest.mark.parametrize("salt", [0, 31, 7919, 104729])
@pytest.mark.parametrize("kind", ["RESET", "LOADING"])
def test_what_one_of_our_heads_has_taken_back_no_mod_hears_of(salt, kind):
    """The engine looks at the state anew before each callback for these two, and a head says with false that it is not so any more: a restart that
    one player pressed alone (dev136). In a room the first callback that the engine reaches runs them all, the mods' too."""
    rt = machine(salt=salt)
    rt.execute(f'taken = true; Determinism.head(ON.{kind}, "back", function() ran[#ran + 1] = "back"; if taken then return false end end)')
    own(rt, kind, "head", "ours")
    register(rt, 3, kind)
    own(rt, kind, "tail", "last")
    rt.execute(f"frame(); fire(ON.{kind})")
    assert ran(rt) == ["back", "last"] and rt.eval("#engineErrors") == 0
    clear_ran(rt)
    rt.execute(f"taken = false; frame(); fire(ON.{kind})")
    assert ran(rt) == ["back", "ours", "1", "2", "3", "last"]


@pytest.mark.parametrize("kind", ["PRE_UPDATE", "POST_UPDATE", "GAMEFRAME", "PRE_LOAD_SCREEN", "PRE_LEVEL_GENERATION", "POST_LEVEL_GENERATION"])
def test_a_false_of_ours_says_nothing_anywhere_else(kind):
    rt = machine(salt=31)
    rt.execute(f'Determinism.head(ON.{kind}, "no", function() ran[#ran + 1] = "no"; return false end)')
    register(rt, 2, kind)
    rt.execute(f"fire(ON.{kind})")
    assert ran(rt) == ["no", "1", "2"]


def test_a_mods_own_false_says_nothing_either():
    rt = machine(salt=31)
    register(rt, 3, "RESET", body="return false")
    rt.execute("fire(ON.RESET)")
    assert ran(rt) == ["1", "2", "3"]


def test_a_heads_error_is_raised_at_its_own_turn_and_stops_nothing():
    rt = machine(salt=7919)
    rt.execute('Determinism.head(ON.POST_UPDATE, "boom", function() error("head boom") end)')
    register(rt, 2, "POST_UPDATE")
    rt.execute("frame()")
    assert ran(rt) == ["1", "2"]
    assert any("head boom" in e for e in rt.eval("engineErrors").values())


# --------------------------------------------------------- the mod's random numbers

def test_the_mods_update_draws_depend_on_the_frame_not_on_what_ran_between():
    """GAMEFRAME reseeds the mod's generator; between it and the next PRE_UPDATE come
    the render callbacks, which run as often as a machine draws. A draw there moved
    the stream the mod's next update read."""
    def draws(renders):
        rt = machine(salt=31)
        rt.execute("got = {}")
        rt.execute("""
            env.set_callback(load("return function() got[#got + 1] = math.random(1, 1000000) end",
                "@hooks/pre.lua", "t", env)(), ON.PRE_UPDATE)
            env.set_callback(load("return function() got[#got + 1] = math.random(1, 1000000) end",
                "@hooks/post.lua", "t", env)(), ON.POST_UPDATE)
            renderDraw = load("return function() math.random() end", "@hooks/render.lua", "t", env)()
        """)
        for n in renders:
            rt.execute(f"for _ = 1, {n} do renderDraw() end; frame()")
        return [int(v) for v in rt.eval("got").values()]
    assert draws([0, 3, 1]) == draws([5, 0, 2])


def test_alone_the_mods_update_draws_are_left_alone():
    rt = machine(active=False)
    rt.execute("""
        env.set_callback(load("return function() got = math.random(1, 1000000) end",
            "@hooks/pre.lua", "t", env)(), ON.PRE_UPDATE)
        math_state = env.math.random(1, 1000000)
    """)
    rt.execute("env.math.randomseed(42); expect = env.math.random(1, 1000000)")
    rt.execute("env.math.randomseed(42); fire(ON.PRE_UPDATE)")
    assert int(rt.eval("env.got")) == int(rt.eval("expect"))


# --------------------------------------------------- run as Callbacks would run them

def test_through_one_of_ours_the_mod_still_runs_at_depth_zero():
    """The engine can start a batch from one of OUR callbacks, where our depth is
    one: the mod's bare clear_callback() would then be refused as one of ours. Each
    of the mod's runs at depth zero, as inside Callbacks.hosted."""
    rt = machine(salt=0, mode="append", callbacks_module=True)
    rt.execute('Determinism.head(ON.POST_UPDATE, "ours", function() end)')
    rt.execute("depths = {}")
    register(rt, 2, "POST_UPDATE", body="depths[#depths + 1] = Callbacks.depth()")
    rt.execute("frame()")
    assert [int(v) for v in rt.eval("depths").values()] == [0, 0]


def test_a_batch_charges_each_callback_on_its_own_name():
    """The profile names the callback that costs the time: each of the mod's, not the
    one the engine happened to start the batch from."""
    rt = machine(salt=0, mode="append", callbacks_module=True)
    rt.execute("""
        lines = {}
        DesyncLog = { event = function(fmt, ...) lines[#lines + 1] = string.format(fmt, ...) end }
    """)
    rt.execute('Determinism.head(ON.POST_UPDATE, "ours", function() end)')
    # the mod's chunk writes its globals into the sandbox: the clock is the engine's
    register(rt, 3, "POST_UPDATE", body="_G.nowValue = _G.nowValue + 2 * {n}")
    rt.execute("for _ = 1, 1500 do nowValue = nowValue + 8; frame() end")
    rows = [str(v) for v in rt.eval("lines").values() if "% of window" in str(v)]
    share = {}
    for row in rows:
        pct = float(row.split("PROFILE")[1].split("%")[0])
        name = row.split("spikes")[1].split(None, 1)[1]
        share[name] = max(pct, share.get(name, 0.0))
    mods = {n: v for n, v in share.items() if "POST_UPDATE" in n and n.startswith("mod")}
    assert len(mods) == 3, rows
    third = [v for n, v in mods.items() if "POST_UPDATE3.lua" in n][0]
    first = [v for n, v in mods.items() if "POST_UPDATE1.lua" in n][0]
    assert third > first * 2, ("each of the mod's callbacks should carry its own time", rows)
    for name, pct in share.items():
        if name.startswith("ours"):
            assert pct < 1.0, ("the batch's time was charged again to the callback of"
                               " ours it ran inside", name, rows)


# ----------------------------------------------------------------------- a rollback replay


def test_a_replay_runs_its_own_passes_and_the_engines_nested_ones_run_nothing():
    """rollback.lua replays frames with update_state() from inside our POST_UPDATE tail.
    The engine's own POST_UPDATE and GAMEFRAME inside it are let go (the first finds the
    pass batching, the second does not come at all), and the replay runs one pass of
    each itself: heads, the mod's, tails, in that order, leaving the pass it is inside
    to finish as it would have. The last frame's GAMEFRAME is one of those that it runs, so
    if the engine should come with one after all, that is let go too (dev138)."""
    rt = machine(salt=7919)
    register(rt, 3, "POST_UPDATE", tag="p")
    register(rt, 2, "GAMEFRAME", tag="g")
    rt.execute("""
        Rollback = { resimulating = false }
        Determinism.head(ON.POST_UPDATE, "test:head", function() ran[#ran + 1] = "head" end)
        Determinism.tail(ON.POST_UPDATE, "test:replay", function()
            if Rollback.resimulating or not doReplay then
                ran[#ran + 1] = "tail"
                return
            end
            doReplay = false
            ran[#ran + 1] = "replay:"
            Rollback.resimulating = true
            fire(ON.PRE_UPDATE); fire(ON.POST_UPDATE); fire(ON.GAMEFRAME)  -- the engine's
            ran[#ran + 1] = "passes:"
            Determinism.replayPass("POST_UPDATE")
            Determinism.replayPass("GAMEFRAME")
            Rollback.resimulating = false
            ran[#ran + 1] = ":done"
        end)
        Determinism.tail(ON.POST_UPDATE, "test:last", function() ran[#ran + 1] = "last" end)
    """)
    rt.execute("frame()")
    clear_ran(rt)
    rt.execute("doReplay = true; frame()")
    assert ran(rt) == [
        "head", "p1", "p2", "p3", "replay:",
        "passes:", "head", "p1", "p2", "p3", "tail", "last", "g1", "g2",
        ":done", "last",
    ]
    clear_ran(rt)
    rt.execute("frame()")
    assert ran(rt) == ["head", "p1", "p2", "p3", "tail", "last", "g1", "g2"], "the next frame as ever"
    assert rt.eval("#engineErrors") == 0


def test_a_replay_pass_of_an_event_nobody_registered_runs_nothing():
    rt = machine()
    register(rt, 1, "LEVEL", tag="l")
    clear_ran(rt)
    rt.execute('for _, name in ipairs({ "POST_UPDATE", "GAMEFRAME", "LEVEL", "nonsense" }) do Determinism.replayPass(name) end')
    assert ran(rt) == [], "only POST_UPDATE and GAMEFRAME, and nobody has registered for those"


def test_the_hosted_wrapper_reads_the_streams_around_a_mods_callback_while_probing():
    """rollback.lua's random-stream probe: callbacks.lua reads before and after each of a
    hosted mod's callbacks while a self-test trip records, naming the callback."""
    rt = machine(callbacks_module=True)
    register(rt, 1, "GUIFRAME", tag="g")
    rt.execute("""
        probed = {}
        Rollback = { probing = function() return probeOn end,
                     probeAt = function(at) probed[#probed + 1] = at end }
        probeOn = false
        fire(ON.GUIFRAME)
        probeOn = true
        fire(ON.GUIFRAME)
    """)
    at = [str(v) for v in rt.eval("probed").values()]
    assert len(at) == 2, at
    assert at[0].startswith("before mod ") and at[1].startswith("after mod "), at
    assert "GUIFRAME1.lua" in at[0] and at[0][len("before mod "):] == at[1][len("after mod "):], at
    assert ran(rt) == ["g1", "g1"]


# Room BSKU: the first 1-1 differed even though every gen[pre] stream matched.
# The first place a mod can choose that floor is earlier than gen[pre].
def fresh_load(salt, camp, kind, seed=0x2553AF10, active=True, fail=False):
    rt = machine(salt=salt, active=active)
    rt.globals().camp, rt.globals().fresh = camp, seed
    rt.execute("""
        EventSync = { freshLoadSeed = function() return fresh end }
        -- Neither the previous screen's world nor camp's RNG is shared.
        st.world = camp
        env.math.randomseed(camp)
        streams = {}
        for i = 0, 9 do streams[i] = camp + i end
        function prng:get_pair(i) return streams[i], 0 end
        function prng:set_pair(i, v) streams[i] = v end
        function seed_prng(n) for i = 0, 9 do streams[i] = n + i end end
        rolls = {}
        function draw()
            rolls[#rolls+1] = env.math.random()
            rolls[#rolls+1] = streams[0]
            streams[0] = streams[0] + 1
        end
    """)
    register(rt, 2, kind, body="draw()" + ("; error('load error')" if fail else ""))
    rt.execute(f"fire(ON.{kind})")
    assert rt.eval("#engineErrors") == (2 if fail else 0)
    assert rt.eval("#rolls") == 4
    return rt


@pytest.mark.parametrize("kind", ["RESET", "LOADING", "PRE_LOAD_SCREEN", "PRE_LOAD_LEVEL_FILES"])
def test_camp_randomness_cannot_pick_the_first_floor(kind):
    a = fresh_load(31, 10, kind)
    b = fresh_load(908, 17, kind)
    c = fresh_load(31, 10, kind, seed=0x9B3A701E)
    for index in (1, 2, 3, 4):
        assert a.eval(f"rolls[{index}]") == b.eval(f"rolls[{index}]"), kind
        assert a.eval(f"rolls[{index}]") != c.eval(f"rolls[{index}]"), kind
    assert a.eval("rolls[1] ~= rolls[3]"), "each hook must get the next Lua roll"
    for r in (a, b, c):
        assert r.eval("streams[0] == camp"), "the engine's stream leaked"


@pytest.mark.parametrize("kind", ["RESET", "PRE_LOAD_SCREEN", "PRE_LOAD_LEVEL_FILES"])
def test_first_load_restores_streams_on_a_mod_error(kind):
    rt = fresh_load(20, 17, kind, fail=True)
    assert all(rt.eval(f"streams[{i}]") == 17 + i for i in range(10))


@pytest.mark.parametrize("kind", ["RESET", "PRE_LOAD_SCREEN", "PRE_LOAD_LEVEL_FILES"])
def test_solo_and_later_loads_still_draw_normally(kind):
    for r in (fresh_load(20, 17, kind, active=False), fresh_load(20, 17, kind, seed=None)):
        its_own = kind == "PRE_LOAD_SCREEN" and r.eval("fresh") is None  # (dev138, see tests/test_mod_dice.py)
        assert r.eval("rolls[1] == Determinism.newGenerator(camp).random()") is not its_own
        assert r.eval("rolls[2] == camp and rolls[4] == camp+1 and streams[0] == camp+2")


def test_first_load_names_the_pass_that_changed_the_run_and_restores_before_the_tail():
    rt = machine(salt=412)
    rt.execute("""
        EventSync = {freshLoadSeed = function() return 0x2553AF10 end}
        records = {}
        DesyncLog = {event = function(fmt, ...)
            records[#records+1] = string.format(fmt, ...)
        end}
        stateHash = 10
        ModHost = {runStateDigest = function() return env.stateHash end}
        stream = 7
        function prng:get_pair(i) return stream, 0 end
        function prng:set_pair(i, x) stream = x end
        function seed_prng(x) stream = x end
        Determinism.tail(ON.PRE_LOAD_SCREEN, "tail", function() after = stream end)
    """)
    register(rt, 2, "PRE_LOAD_SCREEN", body="stateHash = 34; return true")
    assert rt.eval("levelLoad()") == "blocked"
    assert rt.eval("after") == 7
    assert list(rt.eval("records").values()) == [
        "first load: before PRE_LOAD_SCREEN, run state #0000000A",
        "first load: after PRE_LOAD_SCREEN (1 hosted callback), run state #00000022",
    ]


def test_an_unreadable_stream_prevents_temporary_engine_seeding():
    rt = machine()
    rt.execute("""
        EventSync = {freshLoadSeed = function() return 17 end}
        function prng:get_pair(i) if i < 9 then return 3, 4 end end
        function seed_prng() seeded = true end
    """)
    register(rt, 1, "PRE_LOAD_SCREEN")
    assert rt.eval("levelLoad()") == "loaded" and ran(rt) == ["1"]
    assert rt.eval("seeded") is None
