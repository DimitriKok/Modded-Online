"""Tests the determinism core a hosted mod runs under.

This is the whole reason the project exists. A networked run generates its world
locally on every machine from one shared seed and sends only inputs, so if any of
these guarantees slips, two machines play different games from identical data.

Every mechanism here has a real desync behind it, and the tests are written to fail
the way those desyncs failed rather than to restate the implementation:

  * unordered iteration changed how many times the shared PRNG was drawn
  * a wall-clock-derived frame number put mods out of phase on frame one
  * a restart that zeroed `time_total` made every pending deadline either minutes
    away or instantly overdue, depending on which direction the clock jumped
  * a per-hook anchor keyed to hook ORDER broke when a mid-run joiner registered a
    different number of hooks

Run:  python -m pytest tests/test_determinism.py -q
"""

from __future__ import annotations

import collections
import pathlib

import lupa
import pytest

PACK = pathlib.Path(__file__).resolve().parent.parent
DETERMINISM = (PACK / "src" / "determinism.lua").read_text(encoding="utf-8")

NL = chr(10)

ENGINE = """
timeTotal, seedFirst, worldNo, levelNo, themeNo = 0, 0x1EAF9223, 1, 1, 1
inRun = true
registered = {}
prngPairs = {}
seeded = {}
function get_adventure_seed() return seedFirst, 0xCA8F7F71 end
function get_local_state()
    if not inRun then return nil end
    return {world = worldNo, level = levelNo, theme = themeNo, time_total = timeTotal}
end
function seed_prng(v) seeded[#seeded + 1] = v end
prng = {
    get_pair = function(_, c) return 100 + c, 200 + c end,
    set_pair = function(_, c, a, b) prngPairs[#prngPairs + 1] = {c, a, b} end,
}
ON = {
    FRAME = 1, GAMEFRAME = 2, LOADING = 3, LEVEL = 4,
    PRE_LEVEL_GENERATION = 5, POST_LEVEL_GENERATION = 6,
    PRE_LOAD_LEVEL_FILES = 7, PRE_LOAD_SCREEN = 8,
}
function set_callback(fn, id)
    registered[#registered + 1] = {fn = fn, id = id}
    return #registered
end
function fire(id, ...)
    for _, entry in ipairs(registered) do
        if entry.id == id then entry.fn(...) end
    end
end
"""


def runtime():
    rt = lupa.LuaRuntime(unpack_returned_tuples=True)
    rt.execute(ENGINE)
    rt.execute(DETERMINISM)
    return rt


def sandbox(rt, **opts):
    rt.execute("env = setmetatable({}, {__index = _G})")
    lua_opts = rt.table_from(opts) if opts else rt.eval("{}")
    return rt.eval("Determinism.install")(rt.eval("env"), lua_opts)


# ------------------------------------------------------------ ordered iteration

def test_iteration_order_is_the_same_whatever_the_hash_order():
    """Lua seeds string hashing per state, so two machines walk a table differently
    — and order decides how many times the shared PRNG is drawn."""
    a, b = runtime(), runtime()
    keys = ["floor", "jungle", "temple", "ice", "sunken", "eggplant", "olmec"]
    orders = []
    for rt, seq in ((a, keys), (b, list(reversed(keys)))):
        rt.execute("t = {}")
        setter = rt.eval("function(k, v) t[k] = v end")
        for i, k in enumerate(seq):
            setter(k, i)
        got = rt.eval("""
function()
    local out = {}
    for k in Determinism.orderedPairs(t) do out[#out + 1] = k end
    return out
end""")()
        orders.append([str(v) for v in got.values()])
    assert orders[0] == orders[1] == sorted(keys)


def test_a_sequence_iterates_in_index_order_without_sorting():
    rt = runtime()
    rt.execute("t = {'a', 'b', 'c', 'd'}")
    got = rt.eval("""
function()
    local ks, vs = {}, {}
    for k, v in Determinism.orderedPairs(t) do ks[#ks+1] = k; vs[#vs+1] = v end
    return {ks = ks, vs = vs}
end""")()
    assert [int(v) for v in got["ks"].values()] == [1, 2, 3, 4]
    assert [str(v) for v in got["vs"].values()] == ["a", "b", "c", "d"]


def test_mixed_keys_do_not_lose_the_hash_half():
    """The bug this replaced: `next(t, n) == nil` only proves key n is last in hash
    order, and a table holding both t[1] and string keys satisfies that — which
    silently dropped every string key."""
    rt = runtime()
    rt.execute("t = {'one', 'two'}; t.alpha = 'a'; t.beta = 'b'; t[10] = 'ten'")
    n = rt.eval("""
function()
    local c = 0
    for _ in Determinism.orderedPairs(t) do c = c + 1 end
    return c
end""")()
    assert int(n) == 5, f"expected all 5 keys, iterated {int(n)}"


def test_exotic_key_types_still_all_appear():
    rt = runtime()
    rt.execute("""
t = {}
t[1] = 'n'; t['s'] = 's'; t[true] = 'b'; t[false] = 'b2'
t[{}] = 'table'; t[print] = 'function'
""")
    n = rt.eval("""
function()
    local c = 0
    for _ in Determinism.orderedPairs(t) do c = c + 1 end
    return c
end""")()
    assert int(n) == 6, f"exotic key types: {int(n)} (expect 6)"


def test_a_custom_iterator_is_left_alone():
    rt = runtime()
    rt.execute("""
t = setmetatable({}, {__pairs = function(tt) return function() return nil end, tt, nil end})
""")
    n = rt.eval("""
function()
    local c = 0
    for _ in Determinism.orderedPairs(t) do c = c + 1 end
    return c
end""")()
    assert int(n) == 0, "a mod's own __pairs was overridden"


# ------------------------------------------------------ the mod's own generator

def test_the_same_seed_gives_the_same_stream_on_two_machines():
    a, b = runtime(), runtime()
    draws = []
    for rt in (a, b):
        g = rt.eval("Determinism.newGenerator")(20260825)
        draws.append([int(g.random(1, 10 ** 6)) for _ in range(5000)])
    assert draws[0] == draws[1]


def test_different_seeds_diverge():
    rt = runtime()
    one = [int(rt.eval("Determinism.newGenerator")(1).random(1, 10 ** 9)) for _ in range(200)]
    two = [int(rt.eval("Determinism.newGenerator")(2).random(1, 10 ** 9)) for _ in range(200)]
    assert one != two


def test_random_covers_the_whole_unit_interval():
    """It did not, once: masking the state to 63 bits cost the top bit of every
    output and `random()` only ever returned [0, 0.5)."""
    rt = runtime()
    g = rt.eval("Determinism.newGenerator")(7)
    vals = [float(g.random()) for _ in range(40000)]
    assert all(0.0 <= v < 1.0 for v in vals)
    buckets = collections.Counter(int(v * 10) for v in vals)
    assert set(buckets) == set(range(10)), f"empty deciles: {sorted(set(range(10)) - set(buckets))}"
    assert min(buckets.values()) > 3000, dict(sorted(buckets.items()))


def test_the_integer_forms_match_lua_s_contract():
    rt = runtime()
    g = rt.eval("Determinism.newGenerator")(99)
    assert set(int(g.random(6)) for _ in range(4000)) == {1, 2, 3, 4, 5, 6}
    assert set(int(g.random(5, 7)) for _ in range(4000)) == {5, 6, 7}
    assert int(g.random(3, 3)) == 3


def test_an_empty_interval_raises_like_lua_does():
    rt = runtime()
    g = rt.eval("Determinism.newGenerator")(1)
    with pytest.raises(lupa.LuaError):
        g.random(7, 2)


def test_the_mods_generator_cannot_reach_ours():
    """Hosting puts the mod in OUR Lua state. netCore seeds math.random from the wall
    clock to build a client id, so a shared generator would let an unsynced value
    into the mod's stream — and let the mod's reseeds perturb ours."""
    rt = runtime()
    sandbox(rt)
    rt.execute("beforeOurs = {}; for i = 1, 5 do beforeOurs[i] = math.random(1, 10^9) end")
    rt.execute("math.randomseed(4242)")
    ours_before = [int(v) for v in rt.eval("beforeOurs").values()]
    # the mod reseeds hard, repeatedly
    rt.execute("for i = 1, 50 do env.math.randomseed(i * 1000) end")
    rt.execute("math.randomseed(4242)")
    ours_after = [int(rt.eval("math.random")(1, 10 ** 9)) for _ in range(5)]
    rt.execute("math.randomseed(4242)")
    ours_control = [int(rt.eval("math.random")(1, 10 ** 9)) for _ in range(5)]
    assert ours_after == ours_control, "the hosted mod moved our generator"
    # compared IN Lua: lupa hands back a fresh wrapper per eval, so `is not` between
    # two eval calls is vacuously true and tests nothing
    assert rt.eval("env.math ~= math") is True
    assert rt.eval("env.math.random ~= math.random") is True


def test_the_mod_still_gets_the_rest_of_math():
    rt = runtime()
    sandbox(rt)
    assert float(rt.eval("env.math.floor")(3.7)) == 3.0
    assert float(rt.eval("env.math.pi")) == pytest.approx(3.14159, rel=1e-4)


# --------------------------------------------------------------------- the clock

def test_the_clock_follows_simulated_time_not_the_render_loop():
    rt = runtime()
    sandbox(rt)
    rt.execute("timeTotal = 0")
    rt.eval("fire")(rt.eval("ON.GAMEFRAME"))
    first = int(rt.eval("env.get_frame()"))
    # many render frames, no simulated ones: the clock must not move
    for _ in range(50):
        assert int(rt.eval("env.get_frame()")) == first
    rt.execute("timeTotal = 1")
    rt.eval("fire")(rt.eval("ON.GAMEFRAME"))
    assert int(rt.eval("env.get_frame()")) == first + 1


def test_a_restart_carries_the_clock_forward_never_backward():
    """Both directions have been shipped and both broke the HD mod's music: back
    left every deadline minutes away, forward made the whole queue fire at once."""
    rt = runtime()
    sandbox(rt)
    for t in range(1, 400):
        rt.execute(f"timeTotal = {t}")
        rt.eval("fire")(rt.eval("ON.GAMEFRAME"))
    before = int(rt.eval("env.get_frame()"))
    rt.execute("timeTotal = 0")                       # the restart
    rt.eval("fire")(rt.eval("ON.LOADING"))
    after = int(rt.eval("env.get_frame()"))
    assert after > before, f"clock went backwards: {before} -> {after}"


def test_get_ms_tracks_get_frame():
    rt = runtime()
    sandbox(rt)
    rt.execute("timeTotal = 120")
    rt.eval("fire")(rt.eval("ON.GAMEFRAME"))
    assert float(rt.eval("env.get_ms()")) == pytest.approx(
        int(rt.eval("env.get_frame()")) * (1000.0 / 60.0))


def test_outside_a_run_the_clock_still_advances():
    rt = runtime()
    sandbox(rt)
    rt.execute("inRun = false")
    seen = []
    for _ in range(10):
        rt.eval("fire")(rt.eval("ON.GAMEFRAME"))
        seen.append(int(rt.eval("env.get_frame()")))
    assert seen == sorted(seen) and seen[-1] > seen[0]


def frames(rt, *times):
    """The floor is played: one GAMEFRAME for each of these times of the run. Returns what the mod is told at each."""
    out = []
    for t in times:
        rt.execute(f"timeTotal = {t}")
        rt.eval("fire")(rt.eval("ON.GAMEFRAME"))
        out.append(int(rt.eval("env.get_frame()")))
    return out


def loads(rt, to, *, generation=True, seen=None, late=False):
    """The way to a floor, on which the run's time is `to` from its load on. late: only as it is built. We put it there ourselves then (applyStateSync in EventSync)."""
    for event, at in (("LOADING", None), ("LOADING", None), ("PRE_LOAD_SCREEN", None if late else to), ("PRE_LEVEL_GENERATION", to), ("LOADING", to), ("LOADING", to)):
        if at is not None:
            rt.execute(f"timeTotal = {at}")
        if event != "PRE_LEVEL_GENERATION" or generation:
            rt.eval("fire")(rt.eval(f"ON.{event}"))
        if seen is not None:
            seen.append(int(rt.eval("env.get_frame()")))


@pytest.mark.parametrize("event", ["LOADING", "PRE_LOAD_SCREEN", "PRE_LEVEL_GENERATION", "GAMEFRAME"])
def test_every_step_of_a_load_has_the_time_of_that_moment(event):
    """Wherever the game puts the run's time back to 0, the next callback of the mod hears of it, and not a later one."""
    rt = runtime()
    sandbox(rt)
    frames(rt, 300)
    rt.execute("timeTotal = 0")
    rt.eval("fire")(rt.eval(f"ON.{event}"))
    assert int(rt.eval("env.get_frame()")) == 301


def ms(rt):
    return float(rt.eval("env.get_ms()")) * 60 / 1000


@pytest.mark.parametrize("to", [0, 777, 20_000])
@pytest.mark.parametrize("generation", [True, False])
def test_every_game_goes_to_the_number_that_is_named_and_on_from_there(to, generation):
    """However long each of them has been played before, how many frames of the old floor it plays on the way, and what the run's time is on the floor that they all load: 0 on
    a run's first, any on one that is loaded again. Without PRE_LEVEL_GENERATION it is told as that floor begins (EventSync.onGateEngaged)."""
    told, own = [], []
    for before, on_the_way, late in ((3, 0, False), (4321, 1, True), (250, 40, False), (250, 40, True)):
        rt = runtime()
        sandbox(rt)
        frames(rt, before)
        was = ms(rt)
        rt.execute("Determinism.clockTo(5000, 'a test')")
        seen = [int(rt.eval("env.get_frame()"))]
        seen += frames(rt, *range(before + 1, before + 1 + on_the_way))
        loads(rt, to, generation=generation, seen=seen, late=late)
        assert set(seen) == {5000}
        assert ms(rt) == pytest.approx(was), "get_ms has jumped"
        if not generation:
            rt.execute("Determinism.clockGoesOn()")
        told.append(frames(rt, *range(to + 1, to + 50)))
        own.append(ms(rt) - was)
    assert told == [list(range(5001, 5050))] * 4
    assert own == pytest.approx([49] * 4)


def test_it_goes_there_even_if_it_was_further():
    """To be the same comes first. (The relay names one that nobody has reached: tests/test_relay_clock.py.)"""
    rt = runtime()
    sandbox(rt)
    frames(rt, 9000)
    was = ms(rt)
    rt.execute("Determinism.clockTo(5000, 'a test')")
    loads(rt, 0)
    assert frames(rt, 1, 2) == [5001, 5002] and ms(rt) == pytest.approx(was + 2)


def test_a_number_as_json_may_have_it():
    rt = runtime()
    sandbox(rt)
    rt.execute("Determinism.clockTo(5000.0, 'a test')")
    assert str(rt.eval("env.get_frame()")) == "5000"
    for nothing in ("'x'", "{}", "0/0", "1.5"):
        rt.execute(f"Determinism.clockTo({nothing}, 'a test')")
        assert str(rt.eval("env.get_frame()")) == "5000"


def test_a_relay_that_names_none():
    """One before 1.0.40. Each game goes on from its own then. A floor that is loaded again puts the run's time to where it was as they all came to it: that is no new run, and until
    dev138 `get_frame` and `get_ms` went on by the whole run's time there."""
    rt = runtime()
    sandbox(rt)
    frames(rt, *range(6000, 6010))
    was = ms(rt)
    rt.execute("Determinism.clockTo(nil, 'a test')")
    loads(rt, 5500)
    assert frames(rt, 5501, 5502) == [6010, 6011]
    assert ms(rt) == pytest.approx(was + 2)


@pytest.mark.parametrize("raw", [0, 6500])
def test_a_floor_that_is_never_reached(raw):
    """The run is over before it is there. The clock goes on in the camp, or wherever this game is."""
    rt = runtime()
    rt.execute("playing = true")
    sandbox(rt, active=rt.eval("function() return playing end"))
    frames(rt, 6000)
    was = ms(rt)
    rt.execute("Determinism.clockTo(9000, 'a test')")
    rt.eval("fire")(rt.eval("ON.LOADING"))
    rt.execute("playing = false")
    first, second, third = frames(rt, raw, raw + 1, raw + 2)
    assert 9000 <= first and (second, third) == (first + 1, first + 2)
    assert was <= ms(rt) == pytest.approx(was + third - 9000)


@pytest.mark.parametrize("by", [-37, 20])
@pytest.mark.parametrize("named", [True, False])
def test_the_runs_time_is_put_right(by, named):
    """At a door, on a game whose party was through the last one before the others' or after them (EventSync, tbar.timeIs). That is no new run: the count goes along, so it is the others'
    again, and `get_ms` does not jump. (dev139)"""
    rt = runtime()
    sandbox(rt)
    frames(rt, 100)
    if named:
        rt.execute("Determinism.clockTo(5000, 'a test')")
        loads(rt, 0)
    at, was = frames(rt, *range(101, 401))[-1], ms(rt)
    rt.execute(f"timeTotal = {400 + by}; Determinism.timeIs({400 + by})")
    assert int(rt.eval("env.get_frame()")) == at + by and ms(rt) == pytest.approx(was)
    loads(rt, 400 + by)
    assert frames(rt, 401 + by, 402 + by) == [at + by + 1, at + by + 2] and ms(rt) == pytest.approx(was + 2)
    loads(rt, 0)  # a new run after that
    assert frames(rt, 1) == [at + by + 4] and ms(rt) == pytest.approx(was + 4)


def test_that_time_is_put_right_while_the_count_stands():
    """The room has begun another run meanwhile. The number that was named for that one stays."""
    rt = runtime()
    sandbox(rt)
    frames(rt, 900)
    was = ms(rt)
    rt.execute("Determinism.clockTo(5000, 'a test'); timeTotal = 880; Determinism.timeIs(880)")
    assert int(rt.eval("env.get_frame()")) == 5000 and ms(rt) == pytest.approx(was)
    loads(rt, 0)
    assert frames(rt, 1, 2) == [5001, 5002] and ms(rt) == pytest.approx(was + 2)
    runtime().execute("Determinism.timeIs(5)")  # (nobody has a hosted mod)


def test_a_second_run_before_the_first_floor_is_there():
    rt = runtime()
    sandbox(rt)
    frames(rt, 100)
    was = ms(rt)
    rt.execute("Determinism.clockTo(5000, 'a test')")
    rt.eval("fire")(rt.eval("ON.LOADING"))
    rt.execute("Determinism.clockTo(5600, 'a test')")
    loads(rt, 0)
    assert frames(rt, 1, 2) == [5601, 5602] and ms(rt) == pytest.approx(was + 2)


@pytest.mark.parametrize("asks", [True, False])
def test_what_it_is_told_does_not_depend_on_what_it_has_asked_before(asks):
    """The run's time goes on somewhere in the middle of an update. A mod that was asking in pictures was told the number from before that for the rest of it, and one that was not
    the number after it."""
    rt = runtime()
    sandbox(rt)
    told = []
    for t in range(1, 30):
        if asks:
            rt.eval("env.get_frame()")  # (a picture)
        rt.execute(f"timeTotal = {t}")
        told.append(int(rt.eval("env.get_frame()")))  # (a hook of the mod's on something in the world)
        rt.eval("fire")(rt.eval("ON.GAMEFRAME"))
        assert int(rt.eval("env.get_frame()")) == t
    assert told == list(range(29))


def test_how_long_the_last_run_was_does_not_depend_on_when_it_last_asked():
    ends = []
    for asked in (True, False):
        rt = runtime()
        sandbox(rt)
        for t in range(1, 400):
            rt.execute(f"timeTotal = {t}")
            rt.eval("fire")(rt.eval("ON.GAMEFRAME"))
            if asked or t < 100:
                rt.eval("env.get_frame()")
        loads(rt, 0)
        ends.append(int(rt.eval("env.get_frame()")))
    assert ends[0] == ends[1] == 400


def test_all_hosted_mods_have_the_same_clock():
    rt = runtime()
    sandbox(rt)
    frames(rt, 300)
    rt.execute("""
        rt = setmetatable({}, { __index = _G })
        inRun = false -- (then it goes by its own count)
        Determinism.install(rt, {})
        inRun = true
    """)
    assert rt.eval("rt.get_frame() == env.get_frame()") is True
    rt.execute("Determinism.clockTo(5000, 'a test')")
    loads(rt, 0)
    assert frames(rt, 1, 2) == [5001, 5002]
    assert rt.eval("rt.get_frame() == env.get_frame() and rt.get_ms() == env.get_ms()") is True
    rt.execute("inRun = false")
    before = int(rt.eval("env.get_frame()"))
    for _ in range(3):
        rt.eval("fire")(rt.eval("ON.GAMEFRAME"))
    assert int(rt.eval("env.get_frame()")) <= before + 4, "each of them has counted that frame"


def test_nobody_to_tell_it():
    rt = runtime()
    assert rt.eval("Determinism.clockNow()") is None
    rt.execute("Determinism.clockTo(5000, 'a test'); Determinism.clockGoesOn()")
    sandbox(rt)
    assert int(rt.eval("Determinism.clockNow()")) == 0


@pytest.mark.parametrize("where", ["playing", "standing"])
def test_a_checkpoint_has_all_of_the_clock(where):
    """...whatever happens after it, a new run too. And it is a copy."""
    def told(rt):
        out = [int(rt.eval("env.get_frame()")), round(ms(rt), 3)]
        if where == "standing":
            loads(rt, 40)
        return [*out, *frames(rt, 41, 42), round(ms(rt), 3)]

    answers = []
    for back in (False, True):
        rt = runtime()
        control = sandbox(rt)
        frames(rt, 900)
        rt.execute("Determinism.clockTo(5000, 'a test')")
        loads(rt, 30)
        frames(rt, *range(31, 41))
        if where == "standing":
            rt.execute("Determinism.clockTo(7000, 'a test')")
            rt.eval("fire")(rt.eval("ON.LOADING"))
        kept = control.clockState()
        if back:
            frames(rt, *range(41, 60))
            rt.execute("Determinism.clockTo(12000, 'a test')")
            loads(rt, 0)
            frames(rt, 1, 2, 3)
            if where == "playing":
                rt.execute("Determinism.clockTo(13000, 'a test')")
            rt.execute("timeTotal = 40")  # (the engine's save)
            control.setClockState(kept)
        answers.append(told(rt))
    assert answers[0] == answers[1]


def test_the_log_says_where_it_went():
    rt = runtime()
    sandbox(rt)
    rt.execute("said = {}; DesyncLog = { event = function(...) said[#said + 1] = string.format(...) end }")
    frames(rt, 700)
    for n in ("5000", "300", "nil"):
        rt.execute(f"Determinism.clockTo({n}, 'a run begins')")
    assert list(rt.eval("said").values()) == [
        "the mods' count of frames, a run begins: 5000 on every game. Here it was at 700",
        "the mods' count of frames, a run begins: 300 on every game. Here it was at 5000, SO IT GOES BACK",
        "the mods' count of frames, a run begins: the relay names none, so ours goes on from 300",
    ]


# ----------------------------------------------------------------- the callbacks

def test_a_callback_for_on_frame_stays_one():
    """It follows the floor's own time already. Until dev137 it was moved to ON.GAMEFRAME, which also comes where there is no floor (tests/test_frame_on_floors.py)."""
    rt = runtime()
    sandbox(rt)
    before = [int(e["id"]) for e in rt.eval("registered").values()]
    rt.execute("env.set_callback(function() end, ON.FRAME)")
    ids = [int(e["id"]) for e in rt.eval("registered").values()]
    assert ids.count(int(rt.eval("ON.FRAME"))) == before.count(int(rt.eval("ON.FRAME"))) + 1
    assert ids.count(int(rt.eval("ON.GAMEFRAME"))) == before.count(int(rt.eval("ON.GAMEFRAME")))


def test_post_generation_hooks_are_anchored_to_the_floor_not_to_hook_order():
    """v7 keyed the anchor to a run-ORDER index, which broke whenever the machines
    registered a different NUMBER of hooks — a mid-run joiner does exactly that."""
    rt = runtime()
    sandbox(rt)
    rt.execute("""
seedsSeen = {}
for i = 1, 4 do
    env.set_callback(function() seedsSeen[#seedsSeen + 1] = seeded[#seeded] end,
                     ON.POST_LEVEL_GENERATION)
end
""")
    rt.eval("fire")(rt.eval("ON.POST_LEVEL_GENERATION"))
    seeds = [int(v) for v in rt.eval("seedsSeen").values()]
    assert len(seeds) == 4
    assert len(set(seeds)) == 1, f"hooks got different bases: {seeds}"


def test_the_anchor_puts_every_prng_stream_back():
    """Leaving the streams reseeded leaked our value into everything the mod did for
    the rest of the floor — and a mod that owns its own generation draws from them."""
    rt = runtime()
    sandbox(rt)
    rt.execute("env.set_callback(function() end, ON.POST_LEVEL_GENERATION)")
    rt.eval("fire")(rt.eval("ON.POST_LEVEL_GENERATION"))
    restored = [(int(p[1]), int(p[2]), int(p[3])) for p in rt.eval("prngPairs").values()]
    assert [c for c, _, _ in restored] == list(range(10)), "not every stream restored"
    assert all(a == 100 + c and b == 200 + c for c, a, b in restored)


def test_loading_is_always_anchored():
    """v11 did not anchor here and a layer-door press booked a travel that never
    fired; v14 did, and is the build 2.5 demonstrably worked under."""
    rt = runtime()
    sandbox(rt)
    rt.execute("sawSeed = nil; env.set_callback(function() sawSeed = seeded[#seeded] end, ON.LOADING)")
    rt.eval("fire")(rt.eval("ON.LOADING"))
    assert rt.eval("sawSeed") is not None


def test_pre_generation_is_not_anchored_for_a_mod_without_a_run_plan():
    rt = runtime()
    sandbox(rt)
    rt.execute("""
sawSeed = nil
env.set_callback(function() sawSeed = #seeded end, ON.PRE_LEVEL_GENERATION)
""")
    rt.execute("seeded = {}")
    rt.eval("fire")(rt.eval("ON.PRE_LEVEL_GENERATION"))
    assert int(rt.eval("sawSeed")) == 0, "anchored a mod that does not need it"


# -------------------------------------------------------------------- adapters

def test_a_run_plan_mod_is_recognised_and_cleared_on_a_new_run():
    """Only the machine whose player pressed restart sees QUEST_FLAG.RESET; peers are
    warped, so they kept the DEAD run's plan and regenerated the floor they had just
    restarted away from."""
    rt = runtime()
    control = sandbox(rt)
    rt.execute("env.level_order = {'dwelling', 'jungle', 'temple'}")
    names = [str(a["name"]) for a in control.detectAdapters().values()]
    assert "run-plan" in names
    rt.eval("fire")(rt.eval("ON.LOADING"))          # establishes the baseline seed
    rt.execute("seedFirst = 0x5EED0001")            # a new run
    rt.eval("fire")(rt.eval("ON.LOADING"))
    assert int(rt.eval("#env.level_order")) == 0, "the dead run's plan survived"


def test_the_hd_mods_flag_is_recognised_and_cleared():
    rt = runtime()
    control = sandbox(rt)
    rt.execute("env.POSTTILE_STARTBOOL = true")
    names = [str(a["name"]) for a in control.detectAdapters().values()]
    assert "posttile-start" in names
    rt.eval("fire")(rt.eval("ON.LOADING"))
    rt.execute("seedFirst = 0x5EED0002")
    rt.eval("fire")(rt.eval("ON.LOADING"))
    assert rt.eval("env.POSTTILE_STARTBOOL") is False


def test_a_mod_matching_no_adapter_still_gets_the_whole_core():
    """The point of the rewrite: the injected payload tested for specific mods
    inline, so a mod nobody had written an `if` for got nothing."""
    rt = runtime()
    control = sandbox(rt)
    assert len(control.detectAdapters()) == 0
    assert rt.eval("env.pairs == Determinism.orderedPairs") is True
    assert rt.eval("env.math.random ~= math.random") is True
    rt.execute("timeTotal = 5")
    rt.eval("fire")(rt.eval("ON.GAMEFRAME"))
    assert int(rt.eval("env.get_frame()")) > 0


def test_ordered_pairs_can_be_switched_off_for_a_mod_that_cannot_afford_it():
    rt = runtime()
    sandbox(rt, orderedPairs=False)
    # nothing written into the sandbox, so the mod reads the stock `pairs` through
    # the environment's fallthrough
    assert rt.eval('rawget(env, "pairs") == nil') is True
    assert rt.eval("env.pairs == pairs") is True


def test_a_new_run_is_detected_from_the_seed_not_the_reset_flag():
    rt = runtime()
    control = sandbox(rt)
    rt.eval("fire")(rt.eval("ON.LOADING"))
    assert int(control.stats()["newRuns"]) == 0, "first sighting is not a new run"
    rt.eval("fire")(rt.eval("ON.LOADING"))
    assert int(control.stats()["newRuns"]) == 0, "same seed is not a new run"
    rt.execute("seedFirst = 0xFEEDFACE")
    rt.eval("fire")(rt.eval("ON.LOADING"))
    assert int(control.stats()["newRuns"]) == 1


def test_the_generator_is_reseeded_every_floor_and_every_frame():
    rt = runtime()
    control = sandbox(rt)
    before = int(control.stats()["reseeds"])
    rt.eval("fire")(rt.eval("ON.PRE_LEVEL_GENERATION"))
    assert int(control.stats()["reseeds"]) == before + 1
    # and two machines on the same floor agree, whatever they drew before
    a, b = runtime(), runtime()
    draws = []
    for rt2, junk in ((a, 0), (b, 500)):
        sandbox(rt2)
        g = rt2.eval("env.math")
        for _ in range(junk):
            g.random()
        rt2.eval("fire")(rt2.eval("ON.PRE_LEVEL_GENERATION"))
        draws.append([int(g.random(1, 10 ** 6)) for _ in range(50)])
    assert draws[0] == draws[1], "a floor's stream depended on earlier gameplay draws"

def test_the_mods_generator_is_not_reseeded_outside_a_run():
    """Determinism is for agreeing with another machine. Outside a room there is no
    other machine, and forcing it there is a bug the player sees: seeding the mod's
    math.random from the floor base on every floor gave every single 1-1 the same
    level feeling, run after run, in ordinary single-player. Hosting a mod must not
    change how it plays alone."""
    rt = runtime()
    rt.execute("""
env = {}
live = false
report = Determinism.install(env, { active = function() return live end })
local function fireFloor() fire(ON.PRE_LEVEL_GENERATION) end
fireFloor(); fireFloor(); fireFloor()
soloReseeds = report.stats().reseeds
live = true
fireFloor(); fireFloor()
roomReseeds = report.stats().reseeds
""")
    assert int(rt.eval("soloReseeds")) == 0, "solo play was reseeded -- every floor comes out feeling identical"
    assert int(rt.eval("roomReseeds")) == 2, "in a room the floor anchor must still reseed"
