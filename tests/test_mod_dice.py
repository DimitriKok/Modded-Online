"""What a hosted mod rolls (dev138): one roll must say nothing about another.

`math.random` of a hosted mod is a generator of its own. In a room it gets a new seed at every moment that all games have in common: as a run
begins, at each step of a load, for each floor and for each frame. The game's own generator gets one for each of the mod's callbacks in
which it builds a floor. All these seeds of one run are the seed of that run with a few bits turned.

Until dev137 the first of the two could not make anything of so small a difference. What `math.random(4)` came to as a run began said for certain what
it would come to on the way to any later floor. With the game's own, two callbacks for one floor began with the very same numbers. Each choice by itself was
as likely as it should be, so nothing but a look at two of them together shows it: here over some hundred runs each.

Run:  python -m pytest tests/test_mod_dice.py -q
"""

from __future__ import annotations

import collections
import itertools
import pathlib
import random

import lupa
import pytest

import update_engine
import whole_game
from player_rooms import OTHER_FLOOR, Bench, stands

PACK = pathlib.Path(__file__).resolve().parent.parent
DETERMINISM = (PACK / "src" / "determinism.lua").read_text(encoding="utf-8")

# The game's own generator, as Overlunky has it (prng.cpp), on ten streams.
GAMES_OWN = r"""
streams = {}
prng = {}
function prng:get_pair(c) return streams[c][1], streams[c][2] end
function prng:set_pair(c, a, b) streams[c] = { a, b } end
do
    local K, C = -0x61939c2f98956567, -0x7cc4ab2b38000000
    function seed_prng(u)
        for c = 0, 9 do
            local lo = u & 0xffffffff
            u = ((lo == 0 and 1 or 0) - lo) * K
            u = (((u >> 0x1c) ~ u) >> 0x17) ~ u
            local f = u * K
            local s = ((u * C) | (f >> 0x25)) * K
            f = ((f >> 0x1c ~ f) >> 0x17) ~ f
            streams[c] = { f, s }
        end
    end
    function prng:random_index(n, c)
        local first, second = self:get_pair(c)
        self:set_pair(c, second * -0x2c7cc17fb0b3a8b5, (second - first) * 0x8000000 | (second - first) >> 0x25)
        return 1 + (first - 1) % n
    end
end
"""

ENGINE = GAMES_OWN + r"""
ON = {}
for i, name in ipairs({ "FRAME", "GAMEFRAME", "LOADING", "LEVEL", "PRE_LEVEL_GENERATION", "POST_LEVEL_GENERATION", "PRE_LOAD_LEVEL_FILES",
    "PRE_LOAD_SCREEN", "POST_LOAD_SCREEN", "PRE_UPDATE", "POST_UPDATE", "BLOCKED_UPDATE", "GUIFRAME", "RESET", "TRANSITION", "CAMP", "SCREEN", "START" }) do
    ON[name] = i
end
ENT_TYPE, MASK = {}, {}
frameNo, runSeed, firstLoad = 0, 0, false
function get_frame() return frameNo end
function get_adventure_seed() return runSeed, 5 end
st = { world = 1, level = 1, theme = 1, time_total = 0, screen = 12, loading = 0 }
function get_local_state() return st end
EventSync = { freshLoadSeed = function() return firstLoad and runSeed or nil end }
local callbacks = {}
function set_callback(fn, event)
    callbacks[#callbacks + 1] = { fn = fn, event = event }
    return #callbacks
end
function clear_callback(id) callbacks[id].event = nil end
function fire(event)
    frameNo = frameNo + 1
    for _, cb in ipairs(callbacks) do
        if cb.event == event then cb.fn() end
    end
end
seed_prng(1)

--- A hosted mod that rolls once in each of its callbacks. `rolls`: what it came to, by the callback's name.
rolls = {}
function aMod(name, active, what)
    local env = setmetatable({}, { __index = _G })
    env.set_callback = function(fn, event) return set_callback(fn, event) end
    env.clear_callback = function(id) return clear_callback(id) end
    Determinism.install(env, { packDir = name, active = function() return active end })
    env.rolls, env.modName = rolls, name
    -- each callback is written in a place of its own, as they are in a real one
    for _, event in ipairs({ "RESET", "LOADING", "PRE_LOAD_SCREEN", "PRE_LEVEL_GENERATION", "GAMEFRAME", "PRE_UPDATE", "POST_UPDATE",
        "POST_LEVEL_GENERATION", "LEVEL" }) do
        local source = string.format("return function() rolls[modName .. ' %s' .. (moment or '')] = %s end", event, what)
        env.set_callback(load(source, "@" .. event .. ".lua", "t", env)(), ON[event])
        if event == "POST_LEVEL_GENERATION" or event == "LEVEL" or event == "LOADING" then
            source = source:gsub(event, event .. " again")
            env.set_callback(load(source, "@" .. event .. "2.lua", "t", env)(), ON[event])
        end
    end
    return env
end

--- One run, from the camp's door to a later floor.
function aRun(seed)
    for k in pairs(rolls) do rolls[k] = nil end
    runSeed, st.world, st.level, st.theme, st.time_total, firstLoad = seed, 1, 1, 17, 0, true
    moment = " as it begins"
    local function leaves()
        st.loading = 1
        fire(ON.LOADING); fire(ON.PRE_LOAD_SCREEN)
        st.loading = 0
    end
    st.screen = 11
    fire(ON.RESET); leaves()
    firstLoad, st.screen = false, 12
    for _, floor in ipairs({ { 1, 1, 1 }, { 1, 4, 1 }, { 3, 1, 4 } }) do
        st.world, st.level, st.theme = floor[1], floor[2], floor[3]
        moment = " of " .. floor[1] .. "-" .. floor[2]
        fire(ON.PRE_LEVEL_GENERATION); fire(ON.POST_LEVEL_GENERATION); fire(ON.LEVEL)
        for _ = 1, 2 do
            st.time_total = st.time_total + 700
            moment = " of " .. floor[1] .. "-" .. floor[2] .. " at " .. st.time_total
            fire(ON.PRE_UPDATE); fire(ON.POST_UPDATE); fire(ON.GAMEFRAME)
        end
        leaves()
    end
end
"""

RUNS = 500


def machine():
    rt = lupa.LuaRuntime(unpack_returned_tuples=True)
    rt.execute(ENGINE)
    rt.execute(DETERMINISM)
    return rt


def played(what, mods=("one.mod",), active=True, runs=RUNS, seed=3):
    """What each roll came to, in that many runs: name of the roll -> list."""
    rt, dice = machine(), random.Random(seed)
    for name in mods:
        rt.eval("aMod")(name, active, what)
    run, rolls, out = rt.eval("aRun"), rt.globals().rolls, collections.defaultdict(list)
    for _ in range(runs):
        run(dice.getrandbits(32))
        for name, value in rolls.items():
            out[str(name)].append(value)
    assert {len(v) for v in out.values()} == {runs}
    return out


def told(one, other):
    """How often the second can be told from the first, by whoever has seen all these runs."""
    seen = collections.defaultdict(collections.Counter)
    for a, b in zip(one, other):
        seen[a][b] += 1
    return sum(max(c.values()) for c in seen.values()) / len(one)


def the_worst(rolls, pairs=None):
    pairs = pairs or itertools.combinations(sorted(rolls), 2)
    return max((told(rolls[a], rolls[b]), f"{b}, told from {a}") for a, b in pairs)


def by_chance(ways):
    """The most that chance alone comes to here, for the worst of some hundred pairs."""
    return 1 / ways + 0.12


STEPS = r"""
SCREEN = { LEVEL = 12, TRANSITION = 13 }
InputSync = { position = function() return number, 9 end }
--- All steps from one floor to the next: { the screen, state.loading (4: right before the next one is loaded) }
function steps(screens, time)
    for k in pairs(rolls) do rolls[k] = nil end
    runSeed, number, st.time_total = 77, screens, time
    for _, step in ipairs({ { 12, 1 }, { 12, 2 }, { 12, 4 }, { 13, 3 }, { 13, 1 }, { 13, 2 }, { 13, 4 }, { 12, 3 } }) do
        st.screen, st.loading, moment = step[1], step[2] % 4, string.format(" %d %d", step[1], step[2])
        fire(step[2] == 4 and ON.PRE_LOAD_SCREEN or ON.LOADING)
    end
end
"""


def test_the_way_to_a_floor_goes_by_the_screen_and_not_by_the_runs_time():
    """That time is not the same on every game there if one's party was through the door some frames before the others' (tests/test_mod_clock.py plays that in rooms). As the floor is there it is,
    and who has come into the run on it has had other screens. (dev139)"""
    def rolled(screens, time):
        rt = machine()
        rt.execute(STEPS)
        rt.eval("aMod")("one.mod", True, "math.random(1 << 53)")
        rt.eval("steps")(screens, time)
        return {str(name): roll for name, roll in rt.globals().rolls.items()}
    first, earlier, later = rolled(3, 900), rolled(3, 880), rolled(5, 900)
    assert len(first) == 14 and len(set(first.values())) == 14
    assert {name for name in first if first[name] != earlier[name]} == {"one.mod LOADING 12 3", "one.mod LOADING again 12 3"}
    assert {name for name in first if first[name] == later[name]} == {"one.mod LOADING 12 3", "one.mod LOADING again 12 3"}


@pytest.mark.parametrize("ways", [2, 3, 4, 5, 6, 8, 10])
def test_no_roll_of_a_run_says_what_another_one_is(ways):
    how_often, which = the_worst(played(f"math.random({ways})"))
    assert how_often < by_chance(ways), f"math.random({ways}): {which}, in {how_often:.0%} of all runs"


@pytest.mark.parametrize("what", ["math.random() < 0.5", "math.random(1, 100) <= 50", "math.random(0, 1)", "math.random(6) > 3"])
def test_nor_what_somebody_makes_of_it(what):
    how_often, which = the_worst(played(what))
    assert how_often < by_chance(2), f"{what}: {which}, in {how_often:.0%} of all runs"


@pytest.mark.parametrize("active", [True, False])
@pytest.mark.parametrize("ways", [2, 4, 10])
def test_the_games_own_generator_says_nothing_either(active, ways):
    """In the callbacks in which it gets a seed for each: as a load begins and as a floor is built (alone as well), and in a room as it is there."""
    rolls = played(f"prng:random_index({ways}, 3)", active=active)
    seeded = [n for n in rolls if any(event in n for event in ("LOADING", "POST_LEVEL_GENERATION", *(["LEVEL"] if active else [])))]
    assert len(seeded) >= 12
    how_often, which = the_worst({n: rolls[n] for n in seeded})
    assert how_often < by_chance(ways), f"random_index({ways}): {which}, in {how_often:.0%} of all runs"


def test_nor_does_one_function_for_two_events():
    rt, dice, came = machine(), random.Random(5), collections.defaultdict(list)
    rt.execute("""
        env = setmetatable({}, { __index = _G })
        env.set_callback = set_callback
        Determinism.install(env, { packDir = "one.mod" })
        local function both() rolled = prng:random_index(4, 3) end
        for _, event in ipairs({ ON.POST_LEVEL_GENERATION, ON.LEVEL, ON.LOADING }) do env.set_callback(both, event) end
    """)
    for _ in range(RUNS):
        rt.execute(f"runSeed = {dice.getrandbits(32)}")
        for event in ("POST_LEVEL_GENERATION", "LEVEL", "LOADING"):
            rt.execute(f"fire(ON.{event})")
            came[event].append(rt.globals().rolled)
    how_often, which = the_worst(came)
    assert how_often < by_chance(4), f"{which}, in {how_often:.0%} of all runs"


def test_nor_does_one_function_for_a_floor_and_for_its_frames():
    """In a room the first ON.FRAME of a floor gets a seed as well, in the same update as ON.LEVEL."""
    rt, dice, came = update_engine.game("in a room", """
        rolled = {}
        local function both() rolled[#rolled + 1] = prng:random() % 4 end
        set_callback(both, ON.LEVEL); set_callback(both, ON.FRAME)
    """), random.Random(5), collections.defaultdict(list)
    for _ in range(RUNS):
        rt.execute(f"function get_adventure_seed() return {dice.getrandbits(32)}, 5 end; env.rolled = {{}}; go(SCREEN.CAMP); updates(1); go(SCREEN.LEVEL, 0)")
        for n, roll in enumerate(rt.eval("env.rolled").values()):
            came[n].append(roll)
    assert [len(came[n]) for n in range(2)] == [RUNS] * 2
    assert told(came[0], came[1]) < by_chance(4)


#: Where a mod's callback was written: what Lua says of it, and the line.
WRITTEN = [("@Mods/Packs/one.mod/main.lua", 1), ("@Mods/Packs/one.mod/main.lua", 2), ("@Mods/Packs/one.mod/bosses/init.lua", 1), ("@Mods/Packs/one.mod/traps/init.lua", 1),
           ("a text that the mod gave to `load`", 1), ("another one of these", 1)]


def first_roll(source, line, pack="one.mod"):
    """What a callback that is written there gets from the game's own dice as a floor is built."""
    rt = machine()
    rt.execute('env = setmetatable({}, { __index = _G }); env.set_callback = set_callback; runSeed = 20261228')
    rt.eval("function(pack) Determinism.install(env, { packDir = pack }) end")(pack)
    text = "\n" * (line - 1) + "set_callback(function() rolled = prng:random_index(1000000, 3) end, ON.POST_LEVEL_GENERATION)"
    rt.eval("function(text, source) assert(load(text, source, 't', env))() end")(text, source)
    rt.execute("fire(ON.POST_LEVEL_GENERATION)")
    return rt.eval("env.rolled")


def test_each_place_in_a_mod_has_dice_of_its_own():
    """Two files of a mod can have the same name, in two of its folders. Until just before its release dev138 took them for one."""
    assert len({first_roll(source, line) for source, line in WRITTEN}) == len(WRITTEN)


@pytest.mark.parametrize("where", ["@C:/Program Files (x86)/Steam/steamapps/common/Spelunky 2/Mods/Packs/", "@D:\\Games\\Spelunky 2\\Mods\\Packs\\", "@mods/packs/", "@/home/deck/Spelunky 2/Mods/Packs/"])
def test_that_place_is_the_same_on_every_pc(where):
    """...wherever the game is on it."""
    for source, line in WRITTEN[:4]:
        elsewhere = where + source[len("@Mods/Packs/"):]
        if "\\" in where:
            elsewhere = elsewhere.replace("/", "\\")
        assert first_roll(elsewhere, line) == first_roll(source, line)


@pytest.mark.parametrize("what", ["math.random(4)", "math.random(100) <= 50", "math.random() < 0.5"])
def test_two_mods_do_not_roll_alike(what):
    rolls = played(what, mods=("one.mod", "two.mod"))
    pairs = [(n, n.replace("one.mod", "two.mod")) for n in rolls if n.startswith("one.mod")]
    how_often, which = the_worst(rolls, pairs)
    assert how_often < by_chance(4 if "(4)" in what else 2), f"{what}: {which}, in {how_often:.0%} of all runs"


@pytest.mark.parametrize("what", ["math.random(4)", "math.random()", "math.random(0)", "prng:random_index(4, 3)"])
def test_every_game_rolls_the_same(what):
    """The order in which it hears of the moments apart, a game goes by nothing of its own. (`prng` is the game's own on the frames of a level: tests/test_shared_dice.py.)"""
    one, other = played(what, mods=("one.mod", "two.mod"), runs=20), played(what, mods=("one.mod", "two.mod"), runs=20)
    assert one == other
    assert len({str(v) for v in one.values()}) > len(one) / 2


@pytest.mark.parametrize("ways", [2, 3, 4, 7, 10])
def test_every_way_comes_as_often_as_any_other(ways):
    for name, came in played(f"math.random({ways})", runs=1500).items():
        count = collections.Counter(came)
        assert set(count) == set(range(1, ways + 1)), name
        assert max(count.values()) / 1500 < 1 / ways + 0.06 and min(count.values()) / 1500 > 1 / ways - 0.06, (name, count)


# ------------------------------------------------------------------------------------- what Lua's own does


@pytest.fixture(scope="module")
def dice():
    return machine().eval("Determinism.newGenerator(20261228)")


def test_a_zero_is_all_bits(dice):
    """It raised an error until dev137."""
    seen = [int(dice.random(0)) for _ in range(400)]
    assert len(set(seen)) == 400 and min(seen) < -2 ** 60 and max(seen) > 2 ** 60
    assert all(120 < sum(v >> bit & 1 for v in seen) < 280 for bit in range(64))


@pytest.mark.parametrize("low, high", [(1, 1), (0, 1), (-3, 3), (5, 7), (0, 2 ** 53), (1, 2 ** 62), (0, 2 ** 63 - 1), (-1, 2 ** 63 - 1),
                                       (-2 ** 63, 0), (-2 ** 63, 2 ** 63 - 2), (-2 ** 63, 2 ** 63 - 1), (2 ** 63 - 2, 2 ** 63 - 1), (-2 ** 63, -2 ** 63)])
def test_it_stays_within_what_was_asked_for(dice, low, high):
    """(Whatever is wider than half of all whole numbers was an error, too.)"""
    seen = [int(dice.random(low, high)) for _ in range(300)]
    assert all(low <= v <= high for v in seen)
    if high - low < 8:
        assert set(seen) == set(range(low, high + 1))
    else:
        assert min(seen) < low + (high - low) / 8 and max(seen) > high - (high - low) / 8


def test_a_number_with_a_point_will_do(dice):
    """`math.random(10 ^ 3)`: a power is one in Lua, and so is what a division gives."""
    seen = {dice.random(3.0) for _ in range(100)} | {dice.random(1.0, 6 / 2) for _ in range(100)}
    assert seen == {1, 2, 3} and all(isinstance(v, int) for v in seen)


@pytest.mark.parametrize("asked", [(7, 2), (-1,), (0, -1)])
def test_what_is_empty_is_an_error(dice, asked):
    with pytest.raises(lupa.LuaError, match="interval is empty"):
        dice.random(*asked)


def some(dice, n=6):
    return [dice.random(1000) for _ in range(n)]


def test_a_seed_of_the_mods_own():
    """The same one gives the same rolls again, as a mod counts on that builds one thing twice. And both halves of it count: `math.randomseed(get_adventure_seed())`."""
    a, b = machine().eval("Determinism.newGenerator(1)"), machine().eval("Determinism.newGenerator(2)")
    seen = []
    for seed in [(5,), (6,), (5, 1), (5, 2), (6, 1), (5.7,), (-5,), (2 ** 63 - 1,), (0,), (0, 5)]:
        a.randomseed(*seed)
        b.randomseed(*seed)
        rolls = some(a)
        assert rolls == some(b)
        a.randomseed(*seed)
        assert rolls == some(a)
        seen.append(tuple(rolls))
    assert len(set(seen)) == 9  # (5 and 5.7 are the same one)
    a.randomseed(5, 0)
    assert tuple(some(a)) == seen[0], "Lua takes 0 where there is only one"


@pytest.mark.parametrize("seed", ["", "5", "5, 7"])
def test_what_it_went_by_can_be_had_again(seed):
    """`local a, b = math.randomseed()`, and later `math.randomseed(a, b)`: Lua's own says what it has gone by."""
    rt = machine()
    rt.execute(f"g = Determinism.newGenerator(1, 77); g.random(); a, b = g.randomseed({seed})")
    rolls = some(rt.eval("g"))
    assert rt.eval("math.type(a) == 'integer' and math.type(b) == 'integer'")
    rt.execute("g.randomseed(a, b)")
    assert some(rt.eval("g")) == rolls


def test_a_seed_by_chance():
    """`math.randomseed()` asks Lua for one that nobody knows. Until dev137 it was the same here each time, so whatever a mod rolled after it came out the same in
    each run. It must be another one each time, and the same on every game."""
    a, b, seen = machine().eval("Determinism.newGenerator(1)"), machine().eval("Determinism.newGenerator(1)"), []
    for _ in range(20):
        a.randomseed()
        b.randomseed()
        rolls = some(a)
        assert rolls == some(b)
        seen.append(tuple(rolls))
    assert len(set(seen)) == 20


def test_a_seed_by_chance_in_each_run():
    how_often, which = the_worst(played("(math.randomseed() or true) and math.random(4)"))
    assert how_often < by_chance(4), f"{which}, in {how_often:.0%} of all runs"
    for name, came in played("(math.randomseed() or true) and math.random(4)", runs=60).items():
        assert set(came) == {1, 2, 3, 4}, name


@pytest.mark.parametrize("seed", ["1e300", "-1e300", "1/0", "0/0", "'12'", "'abc'"])
def test_no_seed_is_an_error(seed):
    """What a mod has made of a clock, say. It goes on with something, and that is the same on every game."""
    rolls = []
    for _ in range(2):
        rt = machine()
        rt.execute("g = Determinism.newGenerator(1)")
        rt.execute(f"g.randomseed({seed})")
        rolls.append(some(rt.eval("g")))
    assert rolls[0] == rolls[1] and len(set(rolls[0])) > 1


# ---------------------------------------------------------------------------------------- in a room


# It chooses where the run begins as it hears that one does, and who waits at the end of the second floor on the way there. (Both with its second roll of that moment:
# the mod of tests/whole_game.py has rolled once already as a run begins.)
AREA_AND_BOSS = r"""
runs = {}
alsoHas = function(set_callback, env)
    local dice, area, boss = env.math.random, 0, 0
    set_callback(function() area, boss = dice(4), 0 end, ON.RESET)
    set_callback(function()
        if state.loading == FADE.OUT and state.screen == SCREEN.TRANSITION and state.level == 1 then dice(4); boss = dice(4) end
    end, ON.LOADING)
    set_callback(function()
        if state.screen == SCREEN.LEVEL and state.level == 2 and state.time_level == 5 then runs[#runs + 1] = area .. " " .. boss end
    end, ON.POST_UPDATE)
end
EXIT = 6
"""


def hurries(n, game):
    screen, (_, f) = game["state.screen"], game.at
    if screen == 13:
        return 1 if f > 5 else 0
    if screen != 12 or f < 5:
        return 0
    return 512 | (32 if game[f"players[{n}] ~= nil and players[{n}].x or 0"] >= 6 else 0)


@pytest.mark.parametrize("server", [False, True])
def test_who_waits_at_the_end_does_not_go_by_where_a_run_begins(monkeypatch, server):
    """With the owner's report of 28 December 2026: "you get a random boss normally. since the update, we have only gotten olmec". On dev137 each beginning had one
    boss of its own, in every run."""
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE + AREA_AND_BOSS)
    room = Bench(monkeypatch, server=server, hosted=True, recording=False)
    room.play = hurries
    room.start()
    for many in range(1, 19):
        room.until(lambda: all(g["#runs"] >= many for g in room.alive), 60)
        room.restart()
    all_of_it = [[g[f"runs[{i}]"] for i in range(1, 19)] for g in room.alive]
    assert all(one == all_of_it[0] for one in all_of_it)
    came = collections.defaultdict(set)
    for run in all_of_it[0]:
        area, boss = run.split()
        came[area].add(boss)
    assert len(came) == 4 and "0" not in set().union(*came.values()), all_of_it[0]
    assert max(len(bosses) for bosses in came.values()) >= 3, all_of_it[0]
    room.check()


# It rolls once at each of these moments, and at one of those that come along with a new screen (`comes`). The number is how many screens have been loaded since the run began.
ONCE_AT_EACH = r"""
rolls, moments = {}, {}
alsoHas = function(set_callback, env)
    local dice, screens = env.math.random, nil
    local function once(event, what, is)
        set_callback(function()
            if event == "RESET" then screens = 0 end
            if screens == nil or is ~= nil and not is() then return end
            local name = what .. ", " .. screens
            if rolls[name] == nil then rolls[name] = dice(1 << 53); moments[#moments + 1] = name end
        end, ON[event])
    end
    once("RESET", "RESET")
    for n = 1, 2 do once("LOADING", "LOADING " .. n, function() return state.loading == n end) end
    once("PRE_LOAD_SCREEN", "PRE_LOAD_SCREEN")
    set_callback(function() screens = screens ~= nil and screens + 1 or nil end, ON.PRE_LOAD_SCREEN)
    once("PRE_LEVEL_GENERATION", "PRE_LEVEL_GENERATION")
    once(comes, "it is there", function() return comes == "LOADING" and state.loading == 3 or comes == "FRAME" and state.time_level <= 1 or comes ~= "LOADING" and comes ~= "FRAME" end)
    if comes ~= "SCREEN" and comes ~= "LOADING" then once("TRANSITION", "it is there") end
    once("GAMEFRAME", "a frame")
end
EXIT = 6
"""


@pytest.mark.parametrize("comes", ["SCREEN", "LOADING", "START", "LEVEL", "FRAME"])
def test_what_comes_with_a_new_screen_has_dice_of_its_own(monkeypatch, comes):
    """The seeds go by the run's time, and that stands from the way out of one screen until the next one has faded in, and between two floors as well. So what a mod rolled as the first floor
    of a run was there was what it had rolled on the way to it: an area picked at ON.LOADING had one boss picked at ON.START, in every run. And what it rolled as it left the screen between two
    floors was what it had rolled as that one came. (Each by itself went by the run, and was the same on every game.)"""
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE + ONCE_AT_EACH + f'comes = "{comes}"')
    room = Bench(monkeypatch, server=False, hosted=True, recording=False)
    room.play = hurries
    room.start()
    room.until(lambda: all(g["state.level"] == 2 and g["state.screen"] == 12 and g["state.time_level"] > 10 for g in room.alive), 60)
    one, other = ({str(name): g.rt.globals().rolls[name] for name in g.rt.globals().moments.values()} for g in room.alive)
    assert one == other and len(one) == (17 if comes == "START" else 18), one
    assert one.pop("LOADING 2, 0") == one["LOADING 1, 0"]  # (a game can miss one of the two as a run begins, and has to come to the same all the same)
    same = [(a, b) for a, b in itertools.combinations(one, 2) if one[a] == one[b]]
    assert same == [], same


ON_THE_WAY = r"""
eachLoad = {}
alsoHas = function(set_callback, env)
    local dice, rolls = env.math.random, {}
    set_callback(function() if state.loading == 1 and state.screen_next == SCREEN.LEVEL then rolls = {}; eachLoad[#eachLoad + 1] = rolls end end, ON.LOADING)
    for _, event in ipairs({ "LOADING", "PRE_LOAD_SCREEN", "PRE_LEVEL_GENERATION", "START", "LEVEL", "FRAME" }) do
        set_callback(function()
            local name = event .. (event == "LOADING" and " " .. state.loading or "")
            rolls[name] = rolls[name] or dice(1 << 53)
        end, ON[event])
    end
end
"""


@pytest.mark.parametrize("floor, late", [(1, 0), (1, 90), (2, 0), (2, 90), (2, 400), (2, "at the door")])
def test_a_floor_that_is_loaded_again(monkeypatch, floor, late):
    """One game hears of it a moment after the others, and is some frames further by then. Or it is a screen behind, because it has not heard where the door leads, and is sent there past that.
    What a mod rolled on the way out went by the run's time and by the floor that it left. So that game came to another boss than the others, and nobody loads a floor again but to have the same."""
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE + ON_THE_WAY)
    room = Bench(monkeypatch, players=3, server=False, hosted=True)
    one, other, third = room.players
    go = [floor == 2]
    room.play = lambda n, g: whole_game.walk(n, g) if go[0] or g["state.screen"] != 12 else stands(n, g)
    if floor == 2:
        room.start()
        room.until(lambda: all(g["state.screen"] == 13 for g in room.players), 60)
    if late == "at the door":
        rule = room.bend(("floor_go", "floor_warp", "tready", "player_left"), [], way="down", port=other.port)
        room.until(lambda: any(p.kind == "floor_warp" for p in room.wire), 60)
        assert other["state.screen"] == 13 and one["state.screen"] == third["state.screen"] == 12
        room.rules.remove(rule)
    else:
        room.bend("floor_warp", [late], way="down", port=other.port)
        third.rt.execute(OTHER_FLOOR)
    go[0] = False
    if floor == 1:
        room.start()
    left = {}

    def gone():
        for g in room.players:
            if g["state.loading"] == 1 and any(p.kind == "floor_warp" for p in room.wire):
                left.setdefault(g.port, (g["state.screen"], g["state.time_total"]))
        return len(left) == 3
    room.until(gone, 60)
    assert (len(set(left.values())) > 1) is (late != 0), left  # (else this says nothing)
    room.run(4)
    assert {(g["state.screen"], g["state.level_count"], g["state.loading"]) for g in room.players} == {(12, floor - 1, 0)}
    again = len([p for p in room.wire if p.kind == "floor_warp" and p.way == "down" and p.port == one.port])
    assert again == (2 if late == "at the door" else 1)  # (whoever was behind builds another one there, and then it is loaded once more)
    loads = [[{str(name): load[name] for name in load.keys()} for load in g.rt.globals().eachLoad.values()][-again:] for g in room.players]
    assert [len(load) for load in loads[0]] == [8 - (floor == 2)] * again, loads[0]
    for game in loads[1:]:
        assert [{name: (roll, its.get(name)) for name, roll in load.items() if its.get(name) != roll} for load, its in zip(loads[0], game)] == [{}] * again
