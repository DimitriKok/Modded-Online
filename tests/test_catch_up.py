"""A game that is behind plays several frames in one (dev127, Rollback.forward), with a hosted
mod on it: the real rollback, determinism, callbacks and modHost on the engine of
tests/test_rollback_timers.py, whose update_state() moves the level on but not its frame
counter, as the game's own loop does that.

These frames are no replay. They are played here for the first time, and every other game
plays them one at a time. So whatever a mod sees and does in them -- its PRE_UPDATE,
POST_UPDATE, GAMEFRAME and FRAME callbacks, its timers of both kinds, its entity hooks --
has to come once per frame, in the same order and with the same clocks.

A replay (a drill, a correction, a wrong guess) ends its updates with the same functions, so
the mods that were made up by dice for the one are played in the other as well (dev138).

Run:  python -m pytest tests/test_catch_up.py -q
"""

from __future__ import annotations

import random

import pytest

import test_rollback_timers as timers

HOW = r"""
-- the test's own word on how many frames to take: `plan` by rendered frame
plan, taken, refuse, rendered, held = {}, {}, false, 0, false
InputSync.heldFrame = function() return held end
nested = 0 -- frames of the level that came out of update_state
local plainUpdate = update_state
update_state = function()
    local before = state.time_level
    plainUpdate()
    nested = nested + state.time_level - before
end
InputSync.catchUp = function()
    rendered = rendered + 1
    local most = plan[rendered] or 0
    if most > 0 then
        taken[#taken + 1] = Rollback.forward(most, budget or 1000, function() return not refuse end)
    end
end
"""

GATE = r"""
holdAt = {}
Determinism.head(ON.PRE_UPDATE, "gate", function()
    Rollback.preUpdate()
    if state.pause & 0x3B ~= 0 then held = false; return end -- (the engine stands still: a frame for nobody)
    held = (holdAt[off] or 0) > 0
    if held then holdAt[off] = holdAt[off] - 1; return true end
    for i = 1, 2 do
        state.player_inputs.player_slots[i].buttons_gameplay = inputs[i][off] or 0
    end
    off = off + 1
    clock = clock + (costMs or 0)
end)
"""

MOD = r"""
trace = {}
local function note(what)
    trace[#trace + 1] = string.format("%s off=%d t=%d total=%d frame=%s ms=%s x=%.3f,%.3f hp=%d", what, off,
        state.time_level, state.time_total, env.get_frame(), "-", world[1].x, world[2].x, world[1].hp)
end
env.set_callback(function() note("pre") end, ON.PRE_UPDATE)
env.set_callback(function() note("post"); world[1].x = world[1].x + 0.001 end, ON.POST_UPDATE)
env.set_callback(function() note("gameframe"); world[2].x = world[2].x * 1.001 end, ON.GAMEFRAME)
env.set_callback(function() note("frame") end, ON.FRAME)
env.set_interval(function() note("interval 7"); world[1].hp = world[1].hp + 1 end, 7)
env.set_global_interval(function() note("global 11"); world[2].hp = world[2].hp + 1 end, 11)
env.set_callback(function()
    if state.time_level % 13 == 0 then
        env.set_timeout(function() note("timeout"); world[2].x = world[2].x + 1 end, 5)
        env.set_global_timeout(function() note("global timeout"); world[1].x = world[1].x - 1 end, 9)
    end
    if state.time_level % 29 == 0 then
        local id
        id = env.set_callback(function() note("one of its own"); env.clear_callback(id) end, ON.POST_UPDATE)
    end
end, ON.GAMEFRAME)
"""


@pytest.fixture
def game(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    # Overlunky catches what a callback throws
    call = "local r = callbacks[id].fn()"
    assert call in timers.ENGINE
    monkeypatch.setattr(timers, "ENGINE", timers.ENGINE.replace(
        call, "local ok, r = pcall(callbacks[id].fn); if not ok then r = nil end") + HOW)
    monkeypatch.setattr(timers, "GATE", GATE)
    monkeypatch.setattr(timers, "MOD", MOD)

    def make(name, entities=False, flag=None):
        (tmp_path / name).mkdir()
        return timers.build(tmp_path / name, flag, entities)

    return make


def play(rt, frames):
    """Rendered frames until the level is `frames` old."""
    rt.execute(f"local n = 0; while state.time_level < {frames} and n < 5000 do frames(1); n = n + 1 end")


def seen(rt, upto):
    """What the mod saw, in order, of the frames before `upto`."""
    out = [str(v) for v in rt.globals().trace.values()]
    return [line for line in out if int(line.split(" t=")[1].split()[0]) < upto]


def same(fast, plain, upto=400):
    a, b = seen(fast, upto), seen(plain, upto)
    for n, (x, y) in enumerate(zip(a, b)):
        assert x == y, f"line {n}, after {b[max(0, n - 4):n]}"
    assert len(a) == len(b) > 1500


PLANS = {
    "one at a time now and then": "plan[f] = f % 10 == 0 and 1 or 0",
    "six for a while": "plan[f] = f > 50 and f < 80 and 6 or 0",
    "all the time": "plan[f] = f % 7",
}


@pytest.mark.parametrize("entities", [False, True])
@pytest.mark.parametrize("how", PLANS)
def test_a_mod_sees_the_same_game_however_many_frames_come_at_once(game, how, entities):
    fast, plain = game("fast", entities), game("plain", entities)
    fast.execute(f"for f = 1, 2000 do {PLANS[how]} end")
    for rt in (fast, plain):
        # on every update of the game, a held one too: so not in the test after this
        rt.execute("""env.set_interval(function() world[1].hp = world[1].hp + 1 end, 0)
            env.set_global_interval(function() world[1].hp = world[1].hp + 2 end, 0)""")
        play(rt, 420)
    assert sum(fast.globals().taken.values()) > 30 and fast.eval("rendered") < 400
    same(fast, plain)
    assert fast.eval("Rollback.resimulating") is False and fast.eval("Rollback.forwarding") is False


def test_a_frame_the_gate_holds_ends_it_and_nothing_runs_twice(game):
    """The input for the next frame is not here after all, or something else holds it."""
    fast, plain = game("fast"), game("plain")
    fast.execute("for f = 1, 2000 do plan[f] = 6 end; for f = 3, 400, 5 do holdAt[f] = 1 + f % 2 end")
    for rt in (fast, plain):
        play(rt, 420)
    taken = list(fast.globals().taken.values())
    assert min(taken) < 6 and max(taken) >= 3 and sum(taken) == fast.eval("nested")
    same(fast, plain)


LEAVES = {
    "a door": """
        local plainStep = step
        step = function()
            if state.loading ~= 0 then return end
            plainStep()
            if state.time_level == 14 then state.loading, state.pause = FADE.OUT, 2 end
        end""",
    "a frame that the gate holds": """
        Determinism.head(ON.PRE_UPDATE, "warps", function()
            if state.time_level == 14 and state.loading == 0 then
                state.loading, state.pause, held = FADE.OUT, 2, true
                return true
            end
        end)
        local plainStep = step
        step = function() if state.loading == 0 then plainStep() end end""",
    "a frame that the mod holds": """
        env.set_callback(function()
            if state.time_level == 14 and state.loading == 0 then
                state.loading, state.pause = FADE.OUT, 2
                return true
            end
        end, ON.PRE_UPDATE)
        local plainStep = step
        step = function() if state.loading == 0 then plainStep() end end""",
}


@pytest.mark.parametrize("how", LEAVES)
def test_the_way_out_comes_after_the_last_frame(game, how):
    """Somebody catches up right as the floor ends. The others' mods hear of the way out once they have had everything of that frame, and so must this one's (dev138: until then
    before its ON.POST_UPDATE)."""
    fast, plain = game("fast"), game("plain")
    fast.execute("plan[2], plan[3] = 6, 6")
    for rt in (fast, plain):
        rt.execute(LEAVES[how] + """
            env.set_callback(function() trace[#trace + 1] = "leaves at " .. state.time_level .. ", " .. state.loading end, ON.LOADING)
            frames(20)
        """)
    told = []
    for rt in (fast, plain):
        lines = [str(line) for line in rt.globals().trace.values()]
        assert lines.count("leaves at 14, 1") == 1 and rt.eval("state.time_level") == 14
        told.append(lines[:lines.index("leaves at 14, 1") + 1]) # (what comes after that is updates of a floor that stands, and one of these had more of them)
    assert told[0] == told[1]
    assert list(fast.globals().taken.values()) == ([6, 5] if how == "a door" else [6, 6]) # the last of them is that one


# A mod with callbacks and timers. The n-th time each of them runs, it may put one there, take one away, stop the world for some frames, leave the floor or begin the run anew.
ANY = r"""
local plan, ids, made = { PLAN }, {}, 0
local function add(n)
    if made == 40 then return end -- (or one that puts itself there would never end)
    made = made + 1
    local one, calls = plan[n], 0
    local function runs()
        local what = one.event or one.timer
        if state.loading == 0 or not what:find("UPDATE") then -- (while the screen fades a game has as many updates as it takes)
            hears(string.format("%d %s off=%d t=%d loading=%d", n, what, offset(), state.time_level, state.loading))
        end
        calls = calls + 1
        local act = one[calls]
        if act == nil or state.loading ~= 0 then return end
        if act == "holds the world" then state.pause = state.pause | 4
        elseif act == "leaves" or act == "restarts" then
            state.loading, state.pause = FADE.OUT, state.pause | 2
            if act == "restarts" then state.quest_flags = state.quest_flags | 1 end
        elseif act == "holds this update" then return true -- (at ON.PRE_UPDATE, and nowhere else)
        elseif act > 0 then add(act)
        elseif ids[-act] ~= nil then clear_callback(ids[-act]) end
    end
    ids[n] = one.timer and _ENV[one.timer](runs, one.frames) or set_callback(runs, ON[one.event])
end
for n = 1, #plan do add(n) end
"""

#: What it has heard, outside of what a load puts back. With the engine's saves and loads, and whether it was a replay that told it.
HEARS = """
told = {}
env.offset = function() return off end
env.hears = function(line) told[#told + 1] = (Rollback.resimulating and not Rollback.forwarding and "again: " or "") .. line end
local save, load = save_state, load_state
save_state = function(slot) told[#told + 1] = "SAVE " .. slot; save(slot) end
load_state = function(slot) told[#told + 1] = "LOAD " .. slot; load(slot) end
"""


def is_mark(line):
    return line.startswith(("SAVE ", "LOAD "))


def counts(told):
    """What counts of it in the end: a load takes back what the game has heard since that save."""
    heard, kept = [], {}
    for line in told:
        what, _, slot = line.partition(" ")
        if what == "SAVE":
            kept[slot] = list(heard)
        elif what == "LOAD":
            heard = list(kept[slot])
        else:
            heard.append(line.replace("again: ", ""))
    return heard


# Replays that are asked for once the game is on that frame, or behind it.
ASKS = """
asks, failures = {}, {}
function go(upto)
    local n = 0
    while off < upto and n < 2500 do
        for i, ask in pairs(asks) do
            if off >= ask.when then asks[i] = nil; Rollback.request(ask) end
        end
        frames(1)
        n = n + 1
    end
end
"""


def ask(rt, when, kind, frame):
    """A correction for this frame, or a guess that was wrong from this one on, as the gate asks for it: back to there, and that stretch is played again."""
    rt.execute(f"asks[#asks + 1] = {{ when = {when}, seq = 1, kind = '{kind}', failed = function(why) failures[#failures + 1] = why end, "
               + (f"fixAt = {frame}, fix = function() end }}" if kind == "correct" else f"at = {frame}, target = {frame} }}"))

# What the engine does in an update: the world stands for some of them, or the screen fades, and then it would load. (What it counts is in its save.)
FADES = """
local plainStep = step
state.stands, state.fades = 0, 0
step = function()
    if state.loading == FADE.OUT then
        state.fades = state.fades + 1
        if state.fades >= %d then state.loading = FADE.LOAD end
    elseif state.pause & 4 ~= 0 then
        state.stands = state.stands + 1
        if state.stands %% %d == 0 then state.pause = state.pause & ~4 end
    elseif state.loading == 0 then
        plainStep()
    end
end
"""


def any_mod(dice, last=30, leaves=True):
    many, rows = dice.randint(3, 10), []
    for _ in range(many):
        if dice.random() < 0.3:
            what = "timer = '%s', frames = %d" % (dice.choice(["set_interval", "set_timeout", "set_global_interval", "set_global_timeout"]), dice.randint(1, 9))
        else:
            what = "event = '%s'" % dice.choice(["FRAME", "FRAME", "GAMEFRAME", "GAMEFRAME", "LOADING", "LOADING", "RESET", "RESET", "PRE_UPDATE", "POST_UPDATE"])
        acts = ["'holds the world'", "'holds this update'", str(-dice.randint(1, many)), str(dice.randint(1, many))] + ["'leaves'", "'restarts'"] * leaves
        rows.append("{ %s%s }" % (what, "".join(f", [{dice.randint(1, last)}] = {dice.choice(acts)}" for _ in range(dice.randint(0, 2)))))
    return ANY.replace("PLAN", ", ".join(rows))


def load(rt, mod):
    rt.eval('function(source) assert(load(source, "@Mods/Packs/fake.mod/main.lua", "t", env))() end')(mod)


@pytest.mark.parametrize("first", range(0, 160, 20))
def test_any_mod_is_told_the_same_as_on_a_game_in_step(game, first):
    """One can leave a floor by itself, from a callback for a frame or from a timer. The others' mods hear of that way out, and see to it where it leads (dev138)."""
    for seed in range(first, first + 20):
        dice = random.Random(seed)
        mod, fades = any_mod(dice), FADES % (dice.randint(1, 4), dice.randint(1, 4))
        plans = ["", "".join(f"plan[{n}] = {dice.randint(0, 7)}; " for n in range(1, 60)), "for n = 1, 60 do plan[n] = 1 end"]
        holds = "".join(f"holdAt[{n}] = {dice.randint(0, 2)}; " for n in range(1, 60, 3))
        ways = []
        for number, plan in enumerate(plans):
            rt = game(f"{seed} {number}")
            rt.execute(HEARS + fades + plan + (holds if number < 2 else ""))
            load(rt, mod)
            rt.execute("local n = 0; while off < 60 and n < 500 do frames(1); n = n + 1 end")
            ways.append([str(line) for line in rt.globals().told.values() if int(str(line).split("off=")[1].split()[0]) < 60])
        assert ways[0] == ways[1] == ways[2], (seed, fades + plans[1], mod)


@pytest.mark.parametrize("first", range(0, 48, 6))
def test_and_the_same_as_the_first_time_when_frames_are_played_again(game, first):
    """A drill goes back to a save and plays 119 frames anew, and then the game goes on from where it was. The mod takes the same away there and puts the same there. With a correction or
    a wrong guess it is that replay that counts."""
    for seed in range(first, first + 6):
        dice = random.Random(seed)
        mod, fades = any_mod(dice, last=280, leaves=False), FADES % (1, dice.randint(1, 4))
        holds = "".join(f"holdAt[{n}] = {dice.randint(0, 2)}; " for n in range(1, 280, 3))
        ways = []
        for flag in ("drill=2", None):
            rt = game(f"{seed} {flag}", flag=flag)
            rt.execute(HEARS + fades + holds)
            load(rt, mod)
            rt.execute("local n = 0; while off < 270 and n < 900 do frames(1); n = n + 1 end")
            ways.append([str(line) for line in rt.globals().told.values()])
            assert rt.eval("Rollback.drills.made") == (1 if flag else 0)
        drilled, plain = ways
        assert counts(drilled) == [line for line in drilled if not is_mark(line) and not line.startswith("again: ")] == plain, (seed, fades + holds, mod)
        kept = next(n for n, line in enumerate(drilled) if is_mark(line))
        back, home = [n for n, line in enumerate(drilled) if line.startswith("LOAD ")]
        again = [line for line in drilled[back:home] if not is_mark(line)]
        assert again == ["again: " + line for line in drilled[kept:back] if not is_mark(line)], (seed, fades + holds, mod)


@pytest.mark.parametrize("first", range(0, 32, 8))
def test_and_when_the_game_is_corrected_or_has_guessed_wrong(game, first):
    """At any moment, several times in one game, and while the gate holds it. In the end each mod has heard just what it hears in a game that this never happens to."""
    for seed in range(first, first + 8):
        dice = random.Random(seed)
        mod, fades = any_mod(dice, last=420, leaves=False), FADES % (1, dice.randint(1, 4))
        holds = "".join(f"holdAt[{n}] = {dice.randint(0, 2)}; " for n in range(1, 420, 3))
        asks = []
        for _ in range(dice.randint(1, 5)):
            when = dice.randint(125, 400)
            kept = dice.choice([n for n in (120, 240, 360) if n < when]) # (these are the frames of which a checkpoint is kept)
            asks.append((when, *dice.choice([("correct", kept), ("predict", dice.randint(max(kept, when - 60), when))])))
        ways = []
        for flag in ("correct=1", None):
            rt = game(f"{seed} {flag}", flag=flag)
            rt.execute(HEARS + ASKS + fades + holds)
            load(rt, mod)
            for one in asks if flag else ():
                ask(rt, *one)
            rt.execute("go(420)")
            assert list(rt.globals().failures.values()) == [], (seed, asks, fades + holds, mod)
            ways.append([str(line) for line in rt.globals().told.values()])
        assert "LOAD " in " ".join(ways[0]) and counts(ways[0]) == ways[1], (seed, asks, fades + holds, mod)


# One that hears of every frame, and has a timer of each kind.
HEARS_ALL = """
for _, event in ipairs({ "FRAME", "GAMEFRAME", "PRE_UPDATE", "POST_UPDATE" }) do set_callback(function() hears(event .. " off=" .. offset()) end, ON[event]) end
set_interval(function() hears("a timer off=" .. offset()) end, 3)
set_global_interval(function() hears("a global timer off=" .. offset()) end, 4)
"""


@pytest.mark.parametrize("asks", [
    [(250, "correct", 120), (260, "correct", 240)], # its checkpoint was made anew in the first replay. The mod's global timers came a frame late after that until dev138
    [(250, "predict", 235), (260, "correct", 240)], # that frame's checkpoint was thrown away, and its frame has been played again. There was none any more until dev138
    [(250, "predict", 235), (259, "predict", 245), (300, "correct", 240)],
], ids=["made in a replay", "thrown away", "thrown away, and once more behind it"])
def test_a_second_time_goes_back_to_a_checkpoint_that_is_right(game, asks):
    ways = []
    for flag in ("correct=1", None):
        rt = game(str(flag), flag=flag)
        rt.execute(HEARS + ASKS)
        load(rt, HEARS_ALL)
        for one in asks if flag else ():
            ask(rt, *one)
        rt.execute("go(320)")
        assert list(rt.globals().failures.values()) == []
        ways.append([str(line) for line in rt.globals().told.values()])
    assert len([line for line in ways[0] if line.startswith("LOAD ")]) == len(asks)
    assert counts(ways[0]) == ways[1]


@pytest.mark.parametrize("kind", ["set_interval", "set_timeout", "set_global_interval", "set_global_timeout"])
def test_a_timer_that_the_mod_takes_away_again_in_a_replay_stays_away(game, kind):
    """The way back has brought it back, and it goes at the same frame as the first time. (It went on from there until dev138: its number counted as gone already.)"""
    ways = []
    for flag in ("correct=1", None):
        rt = game(str(flag), flag=flag)
        rt.execute(HEARS + ASKS)
        load(rt, """
            set_callback(function()
                if offset() == 100 then id = KIND(function() hears("the timer off=" .. offset()) end, 45)
                elseif offset() == 130 then hears("it goes off=130"); clear_callback(id) end
            end, ON.GAMEFRAME)
        """.replace("KIND", kind))
        if flag:
            ask(rt, 140, "correct", 120)
        rt.execute("go(240)")
        assert list(rt.globals().failures.values()) == []
        told = [str(line) for line in rt.globals().told.values() if not is_mark(str(line))]
        ways.append(told[told.index("it goes off=130"):])
    assert ways == [["it goes off=130", "again: it goes off=130"], ["it goes off=130"]]


@pytest.mark.parametrize("holds", [False, True])
def test_a_replay_that_begins_while_the_gate_holds_the_game(game, holds):
    """A correction can come then. The frame that it goes back to was not held, so the mod hears of its end as it did the first time (dev138: until then it heard nothing of that one).
    What the real gate puts back is in tests/test_rollback_net.py."""
    ways = []
    for flag in ("correct=1", None):
        rt = game(str(flag), flag=flag)
        rt.execute(HEARS + ASKS + ("holdAt[130] = 2" if holds else ""))
        load(rt, HEARS_ALL)
        if flag:
            ask(rt, 130, "correct", 120)
        rt.execute("go(142)")
        ways.append([str(line) for line in rt.globals().told.values()])
    corrected, plain = ways
    back = [n for n, line in enumerate(corrected) if line.startswith("LOAD ")]
    first = next(line for line in corrected[back[0]:] if not is_mark(line)) # (the checkpoint is made anew right after the load, with the correction in it)
    assert len(back) == 1 and first.startswith("again: ") and first.endswith(" off=120")
    assert counts(corrected) == plain, "from there on as if it had never been away"


def test_it_takes_no_more_than_it_may(game):
    """Neither frames nor time: what is played here is seen by nobody until it is drawn."""
    fast = game("fast")
    fast.execute("plan[1], plan[2], plan[3] = 6, 6, 6; frames(1)")
    assert fast.eval("taken[1]") == 6
    fast.execute("budget, costMs = 20, 9; frames(1)")
    assert fast.eval("taken[2]") == 3, "the third ends past 20 ms"
    fast.execute("refuse = true; frames(1)")
    assert fast.eval("taken[3]") == 0


@pytest.mark.parametrize("what", ["state.loading = FADE.OUT", "state.pause = 1", "state.pause = 4", "state.pause = 32",
                                  "seq = 2", "refuse = true"])
def test_it_ends_where_the_level_does_or_stands_still(game, what):
    """A load, a mod's own menu, a cutscene: that belongs to frames of its own."""
    fast = game("fast")
    fast.execute(f"local s = step; step = function() s(); if state.time_level == 4 then {what} end end")
    fast.execute("plan[1] = 6; frames(1)")
    assert fast.eval("taken[1]") == 3 and fast.eval("state.time_level") == 4


@pytest.mark.parametrize("what", ["state.loading = FADE.OUT", "state.pause = 1", "state.screen = SCREEN.TRANSITION"])
def test_nor_does_it_begin_there(game, what):
    fast = game("fast")
    fast.execute(f"plan[1] = 6; {what}; frames(1)")
    assert fast.eval("taken[1]") == 0


def test_not_inside_a_replay(game):
    """Both would run the same nested frames."""
    fast = game("fast")
    fast.execute("Rollback.resimulating = true")
    assert fast.eval("Rollback.forward(6, 1000, function() return true end)") == 0
    fast.execute("Rollback.resimulating = false; plan[1] = 6; frames(1)")
    assert fast.eval("taken[1]") == 6


def test_an_engine_that_cannot_is_left_alone(game):
    fast = game("fast")
    fast.execute("update_state = nil; plan[1] = 6; frames(1)")
    assert fast.eval("taken[1]") == 0


def test_a_mods_error_in_it_leaves_nothing_behind(game):
    fast, plain = game("fast"), game("plain")
    for rt in (fast, plain):
        rt.execute("env.set_callback(function() if state.time_level == 60 then error('oh') end end, ON.POST_UPDATE)")
    fast.execute("for f = 1, 2000 do plan[f] = 4 end")
    for rt in (fast, plain):
        play(rt, 420)
    assert fast.eval("Rollback.resimulating") is False
    same(fast, plain)
