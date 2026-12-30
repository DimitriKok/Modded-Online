"""A hosted mod hears of what comes at the end of an update in the order in which it would without us (dev138).

The game does not send ON.START, ON.SCREEN, ON.LEVEL, ON.FRAME and the like one after the other. At the end of each update it goes once through all callbacks of a script and
runs every one whose event has come. So a mod hears of a new floor in the order in which it registered its callbacks, whatever each of them is for. In a room each of these events
had a pass of its own until dev137, so that all games have the same order. But those events that we have a callback for ourselves came first, ON.LEVEL among them, and ON.START after
it. What HDmod sets up for its ghost as a run begins was not there yet on the first floor: the ghost came after 3:00 on a game that had just been started, and after 2:30 on one that
had played before. By itself HDmod has it at 2:30 always.

Here a mod runs by itself, hosted alone, and hosted in a room, in an engine that goes about it as the game does (tests/update_engine.py), and has to hear the same.

Run:  python -m pytest tests/test_end_of_an_update.py -q
"""

from __future__ import annotations

import random

import pytest

import whole_game
from player_rooms import Bench
from update_engine import LOGS, ORDERS, WARPS, any_mod, by_update, errors, game, heard, said, says, tour, tour_of_warps, way_out_last

SCREENS = ["CAMP", "LEVEL", "TRANSITION", "DEATH", "SPACESHIP", "WIN", "CREDITS", "SCORES", "CONSTELLATION", "RECAP"]
EVENTS = SCREENS + ["START", "SCREEN", "LOADING", "RESET", "FRAME", "GAMEFRAME"]
#: How a mod is hosted, and in which order the engine goes through our callbacks. Alone each of them runs when the engine comes to it, so there it is the engine's order.
HOSTED = [("alone", "as registered"), *(("in a room", order) for order in ORDERS)]


def expected(how, lines):
    """What it hears by itself. In a room a restart and the way out of a screen come after the rest of that update (and by itself where they were registered)."""
    return way_out_last(lines) if how == "in a room" else by_update(lines)


def one_for_each(seed):
    """Two callbacks for each of these events, in an order of its own."""
    events = EVENTS * 2
    random.Random(seed).shuffle(events)
    return "".join(says(f"{n} {event}", event) for n, event in enumerate(events))


# --------------------------------------------------------------------------- as without us


@pytest.mark.parametrize("how, order", HOSTED)
def test_a_mod_hears_all_of_it_in_the_order_in_which_it_registered_it(how, order):
    for seed in range(6):
        mod, moves = one_for_each(seed), seed % 2 == 0
        own = tour("by itself", mod, moves=moves)
        assert {event for _, _, event, *_ in own} == set(EVENTS)
        assert by_update(tour(how, mod, order, moves)) == expected(how, own), seed


@pytest.mark.parametrize("how, order", HOSTED)
def test_a_run_has_begun_before_its_first_floor(how, order):
    """Most mods have it in this order."""
    rt = game(how, "".join(says("a", event) for event in ["START", "SCREEN", "LEVEL", "FRAME", "GAMEFRAME", "LOADING"]), order,
              ours='Determinism.head(ON.LEVEL, "ours", function() end)')
    rt.execute("go(SCREEN.CAMP); updates(2); heard = {}; go(SCREEN.LEVEL, 0)")
    first = [update for update in by_update(heard(rt)) if update[0][2] == 12][0]
    assert [event for _, event, *_ in first] == ["START", "SCREEN", "LEVEL", "FRAME", "LOADING"]


GHOST = """
after, was = 180, {}                                          -- (what is in the file)
set_callback(function() after = 150 end, ON.START)            -- (what a run has)
set_callback(function() was[#was + 1] = after end, ON.LEVEL)
"""


@pytest.mark.parametrize("order", ORDERS)
def test_what_a_mod_did_before_the_room_does_not_show_on_the_first_floor(order):
    """The case with HDmod's ghost: one of two players has played alone before."""
    fresh, played = (game("in a room", GHOST, order, 'Determinism.head(ON.LEVEL, "ours", function() end)') for _ in range(2))
    played.execute("inARoom = false; go(SCREEN.CAMP); go(SCREEN.LEVEL, 0); updates(3); go(SCREEN.DEATH); go(SCREEN.CAMP); inARoom = true; env.was = {}")
    for rt in (fresh, played):
        rt.execute("go(SCREEN.CAMP); updates(2); go(SCREEN.LEVEL, 0); updates(3); go(SCREEN.TRANSITION); go(SCREEN.LEVEL, 1)")
        assert list(rt.eval("env.was").values()) == [150, 150]


@pytest.mark.parametrize("holds", [False, True])
@pytest.mark.parametrize("first", range(0, 100, 20))
def test_any_mod_hears_what_it_would_without_us(first, holds):
    """Random mods whose callbacks go, take each other away, put new ones there, and with `holds` stop the world or let it go. The same on every machine, in whatever order the
    engine has our callbacks there."""
    for seed in range(first, first + 20):
        mod, moves = any_mod(seed, holds=holds), seed % 2 == 0
        own = tour("by itself", mod, moves=moves)
        assert by_update(tour("alone", mod, moves=moves)) == expected("alone", own), (seed, mod)
        for order in ORDERS:
            assert by_update(tour("in a room", mod, order, moves)) == expected("in a room", own), (seed, order, mod)


def an_update(dice, stays=0):
    """What the game does in one update, in states as it never has them, and what a script does before the next one. `stays`: how much it keeps to one floor."""
    does, between = [], []
    if dice.random() < .35:
        does.append(f"state.pause = {dice.choice([0, 0, 0, 1, 2, 4, 6, 32])}")
    if dice.random() < .3 * (1 - stays):
        does.append(f"state.loading = {dice.choice([0, 1, 2, 3, 3])}")
    elif dice.random() < stays:
        does.append("state.loading = 0")
    if dice.random() < .2 * (1 - stays):
        does.append(f"state.screen_last, state.screen = state.screen, SCREEN.{dice.choice(SCREENS + ['LEVEL'] * 2 + ['ARENA_MATCH', 'MENU', 'OPTIONS'])}")
    elif dice.random() < stays:
        does.append("state.screen = SCREEN.LEVEL")
    if dice.random() < .3:
        does.append(f"state.level_count = {dice.choice([0, 0, 1])}")
    if dice.random() < .15:
        does.append(f"state.quest_flags = {dice.choice([0, 1])}")
    if dice.random() < .8:
        does.append("state.time_level = " + dice.choice(["state.time_level + 1"] * 6 + ["0", "1"]))
    if dice.random() < .25:
        between.append(f"state.pause = {dice.choice([0, 1, 2, 2, 4])}")
        if dice.random() < .4 * (1 - stays):
            between.append(f"state.loading = {dice.choice([1, 2])}")
        if dice.random() < .2:
            between.append("state.quest_flags = state.quest_flags | 1")
    return "; ".join(does), "; ".join(between)


def a_walk(seed, steps=150):
    """The game in states at random, one after another. A script changes something between two updates as well: in a picture, or as the next one begins."""
    dice = random.Random(seed)
    lines = []
    for _ in range(steps):
        does, between = an_update(dice)
        lines.append(f"pictures = {str(dice.random() < .6).lower()}; update(function() {does} end)")
        if dice.random() < .25:
            lines.append(f"if inARoom then pictures = {str(dice.random() < .6).lower()}; update(nil, true) end") # (our gate waits for somebody)
        if between:
            lines.append(f"later = function() {between} end")
            if dice.random() < .6:
                lines.append("tell(ON.GUIFRAME)")
    return "\n".join(lines)


BETWEEN = "".join(f"set_callback(function() local f = later; _G.later = nil; if f then f() end end, ON.{event})\n" for event in ["GUIFRAME", "PRE_UPDATE"])


@pytest.mark.parametrize("first", range(0, 60, 15))
def test_whatever_the_game_does_and_whenever(first):
    """What has come is worked out as the game does it, for every state that it can be in and for none that we have thought of."""
    many = 0
    for seed in range(first, first + 15):
        mod = one_for_each(seed)
        own = game("by itself", BETWEEN + mod)
        own.execute(a_walk(seed))
        many += len(heard(own))
        for order in ORDERS:
            rt = game("in a room", mod, order, BETWEEN)
            rt.execute(a_walk(seed))
            assert by_update(heard(rt)) == way_out_last(heard(own)), (seed, order)
            assert errors(rt) == [] and said(rt) == []
    assert many > 15 * 150


#: What src/rollback.lua does in the middle of an update, in small: a game that is late plays some more of them there (Rollback.forward), and one that is put right loads a save of its own and plays
#: those since then once more (Rollback.replay). What the mod hears is noted between the marks "begins" (an update) and "after" (its ON.POST_UPDATE). "back": to there, before its end.
LATE = """
    Rollback = { resimulating = false }
    local n, inARow, kept = 0, 0, {}
    local function inside() n = n + 1; walk[n].inside() end
    local function mark(what) heard[#heard + 1] = string.format("0|%s|%d|0|0|0", what, n) end
    local function onAFloor() return state.screen == SCREEN.LEVEL and state.loading == 0 end
    local function endOfIt() Determinism.replayPass("GAMEFRAME"); Determinism.replayed() end
    local function another()
        later, nested = walk[n].later, inside
        update_state()
        Determinism.replayPass("POST_UPDATE")
        endOfIt()
    end
    Determinism.head(ON.PRE_UPDATE, "later", function()
        if not isHeld then mark("begins") end
        local f = later
        later = nil
        if f then f() end
    end)
    Determinism.tail(ON.POST_UPDATE, "late", function()
        mark("after")
        inARow = onAFloor() and inARow + 1 or 0
        if late and not Rollback.resimulating then
            local to, row = n, walk[n]
            local save = row.back > 0 and inARow > row.back and kept[n - row.back]
            if save then
                load_state(save[1]); Determinism.notedRestore(save[2]); inARow, n = save[3], n - row.back
                mark(save[2].had and "goes on" or "back") -- (one that was made after the game has caught up has the end of that update in it)
                Rollback.resimulating, corrected = true, corrected + 1
                endOfIt()
                while n < to and onAFloor() do another() end
            elseif row.late > 0 and n < #walk and onAFloor() and state.pause == 0 then
                to = math.min(#walk, n + row.late)
                Rollback.resimulating, caughtUp = true, caughtUp + 1
                endOfIt()
                repeat another() until n >= to or not onAFloor() or state.pause ~= 0
            end
            Rollback.resimulating = false
        end
        if onAFloor() then kept[n] = { save_state(), Determinism.notedCapture(), inARow } end
    end)
    corrected, caughtUp = 0, 0
    function goThrough()
        while n < #walk do
            pictures = walk[n + 1].picture
            update(inside)
            later = walk[n].later
            if walk[n].held then update(nil, true) end
        end
    end
"""


@pytest.mark.parametrize("first", range(0, 24, 6))
def test_nor_does_a_game_that_catches_up_or_is_put_right_hear_anything_else(first):
    """After each update a mod hears what it hears on a game that is on time, and once more after one that is played once more. Also where the world has just begun to move again, or stopped."""
    def parts(rt):
        found = [("begins", -1, [])]
        for _, what, n, *rest in heard(rt):
            if what in ("begins", "after", "back", "goes on"):
                found.append((what, n, []))
            else:
                found[-1][2].append((what, n, *rest))
        assert errors(rt) == [] and said(rt) == []
        return found

    corrected = caught_up = 0
    for seed in range(first, first + 6):
        dice = random.Random(seed)
        stays, rows = dice.choice([.3, .8, .9]), []
        for _ in range(150):
            does, between = an_update(dice, stays)
            rows.append("{ inside = function() %s end, later = %s, picture = %s, held = %s, late = %d, back = %d }" % (
                does, f"function() {between} end" if between else "nil", str(dice.random() < .6).lower(), str(not between and dice.random() < .2).lower(),
                dice.choice([0, 0, 0, 1, 2, 5, 12]), dice.choice([0, 0, 1, 2, 3, 6, 12])))
        walk, mod = "walk = {\n" + ",\n".join(rows) + "\n}\ngoThrough()", one_for_each(seed)
        on_time = game("in a room", mod, "as registered", LATE)
        on_time.execute(walk)
        right = {(what, n): part for what, n, part in parts(on_time)}
        for order in ORDERS:
            rt = game("in a room", mod, order, LATE)
            rt.execute("late = true; " + walk)
            found = parts(rt)
            for (what, n, part), (then, _, _) in zip(found, found[1:] + [("", 0, [])]):
                if what == "goes on" or what == "after" and then in ("back", "goes on"):
                    assert part == [], (seed, order, what, n)
                else:
                    assert part == right["after" if what == "back" else what, n], (seed, order, what, n)
            assert found[-1][:2] == ("after", 150)
            corrected, caught_up = corrected + rt.eval("corrected"), caught_up + rt.eval("caughtUp")
    assert corrected > 200 and caught_up > 100


@pytest.mark.parametrize("order", ORDERS)
@pytest.mark.parametrize("who", WARPS)
def test_a_load_that_a_script_begins_outside_of_an_update(who, order):
    """Our own warps are done when a picture is drawn. The game is noted before that, so the mods hear of it as of any other: a restart first, then the way out."""
    for seed in range(4):
        mod = one_for_each(seed)
        own = tour_of_warps("by itself", mod, who)
        assert [line[2] for line in own].count("RESET") == 8
        for how in ["alone", "in a room"] if order == "as registered" else ["in a room"]:
            assert by_update(tour_of_warps(how, mod, who, order)) == expected(how, own), (seed, how)


@pytest.mark.parametrize("order", ORDERS)
def test_a_room_can_begin_and_end_between_any_two_updates(order):
    """Nothing is heard twice then, and nothing is lost."""
    for seed in range(12):
        mod, dice = any_mod(seed, acts=False), random.Random(seed)
        own = tour("by itself", mod)
        when = sorted(dice.sample(range(1, 400), 40))
        rt = game("alone", mod, order)
        rt.execute("""
            local when, was = { %s }, 0
            anotherScript = function() -- (the last thing in an update)
                was = was + 1
                for _, n in ipairs(when) do if n == was then inARoom = not inARoom end end
            end
            inARoom = false
            aTour(false)
        """ % ", ".join(map(str, when)))
        assert errors(rt) == []
        # (in a room there are some more updates, which the gate holds: nothing is heard in those)
        assert [sorted(update) for update in by_update(heard(rt))] == [sorted(update) for update in by_update(own)], seed


# ------------------------------------------------------------------------------ with ours around it

ALL = "".join(says("mod", event) for event in ["START", "FRAME", "LEVEL", "SCREEN", "LOADING", "GAMEFRAME", "RESET", "DEATH"])
OURS = """
for _, name in ipairs({ "LEVEL", "SCREEN", "GAMEFRAME", "LOADING", "DEATH", "RESET" }) do
    Determinism.head(ON[name], name, function() env.hears("head", name); if ours ~= nil then return ours("head", name) end end)
    Determinism.tail(ON[name], name, function() env.hears("tail", name); if ours ~= nil then return ours("tail", name) end end)
end
"""


def events(rt, screen=None):
    """What has been heard, update by update."""
    return [[f"{who} {event}" for who, event, at, *_ in update] for update in by_update(heard(rt)) if screen in (None, update[0][2])]


@pytest.mark.parametrize("order", ORDERS)
def test_our_heads_come_before_all_of_theirs_and_our_tails_after(order):
    rt = game("in a room", ALL, order, OURS)
    rt.execute("go(SCREEN.CAMP); updates(2); heard = {}; go(SCREEN.LEVEL, 0); updates(1)")
    seen = events(rt, 12)
    assert seen[0] == ["head LEVEL", "head SCREEN", "head LOADING", "mod START", "mod FRAME", "mod LEVEL", "mod SCREEN", "mod LOADING", "tail LEVEL", "tail SCREEN", "tail LOADING"]
    assert seen[-1] == ["head GAMEFRAME", "mod FRAME", "mod GAMEFRAME", "tail GAMEFRAME"]


@pytest.mark.parametrize("order", ORDERS)
def test_a_restart_comes_after_the_last_frame_and_the_way_out_after_that(order):
    rt = game("in a room", ALL, order, OURS)
    rt.execute("""
        go(SCREEN.LEVEL, 0); updates(3); heard = {}
        update(function()
            state.time_level = state.time_level + 1
            state.quest_flags, state.loading, state.pause = state.quest_flags | 1, 1, 2
        end)
    """)
    assert events(rt) == [["mod FRAME", "head RESET", "mod RESET", "tail RESET", "head LOADING", "mod LOADING", "tail LOADING"]]


@pytest.mark.parametrize("order", ORDERS)
@pytest.mark.parametrize("what", ["RESET", "LOADING"])
def test_the_mods_do_not_hear_of_what_a_head_of_ours_takes_back(what, order):
    """...and of all the rest they do. (The restart that somebody presses alone, `hidePress` in src/eventSync.lua.)"""
    rt = game("in a room", ALL, order, OURS)
    rt.execute("""
        go(SCREEN.LEVEL, 0); updates(3); heard = {}
        ours = function(what, name) if what == "head" and name == "%s" and state.loading ~= 3 then return false end end
        update(function()
            state.time_level = state.time_level + 1
            state.quest_flags, state.loading, state.pause = state.quest_flags | 1, 1, 2
        end)
    """ % what)
    lines = events(rt)[0]
    assert f"mod {what}" not in lines and lines.count("mod FRAME") == 1
    assert [line for line in lines if line.startswith("mod")] == ["mod FRAME", "mod LOADING" if what == "RESET" else "mod RESET"]


@pytest.mark.parametrize("order", ORDERS)
@pytest.mark.parametrize("who", ["our head", "the mod's ON.FRAME", "the mod's ON.GAMEFRAME"])
@pytest.mark.parametrize("what", ["a restart", "a door"])
@pytest.mark.parametrize("last", ["FRAME", "LOADING", "RESET"])
def test_nobody_hears_of_a_way_out_that_has_been_called_off(last, what, who, order):
    """...by one of those that run before it. Not on that machine either where the engine comes to ON.LOADING or ON.RESET first (`last`, and backwards): it asks for that one, and by
    the time we are through with what comes before, there is no load any more."""
    others = "".join(says("another", event, f"if off == '{event}' then callOff() end") for event in ["FRAME", "GAMEFRAME"])
    mod = ALL + others if last == "FRAME" else others + "".join(says("mod", event) for event in ["START", "FRAME", "LEVEL", "SCREEN", "GAMEFRAME", *sorted(["LOADING", "RESET"], key=last.__eq__)])
    rt = game("in a room", mod, order, OURS)
    rt.execute("""
        local restarts, who = %s, "%s"
        function callOff()
            if state.loading == 1 then state.quest_flags, state.loading, state.pause = state.quest_flags & ~1, 0, 0; called = true; return true end
        end
        go(SCREEN.LEVEL, 0); updates(3); heard = {}
        ours = function(what, name)
            if who == "our head" and what == "head" and (name == "RESET" or name == "LOADING") and callOff() then return false end
        end
        env.off = who:match("ON%%.(.*)")
        update(function()
            state.time_level = state.time_level + 1
            -- (what a script begins does not hold the world yet. If it is held, no ON.GAMEFRAME comes)
            state.quest_flags, state.loading, state.pause = state.quest_flags | (restarts and 1 or 0), 1, who == "the mod's ON.FRAME" and 2 or 0
        end)
    """ % (str(what == "a restart").lower(), who))
    lines = events(rt)[0]
    assert rt.eval("called") is True and "mod FRAME" in lines and "mod LOADING" not in lines and "mod RESET" not in lines
    rt.execute("heard = {}; update()")
    assert [line for line in events(rt)[0] if line.startswith("mod")] == ["mod FRAME", "mod GAMEFRAME"]
    assert said(rt) == [] and errors(rt) == []


@pytest.mark.parametrize("order", ORDERS)
def test_nor_of_a_load_that_is_through_if_a_head_of_ours_says_so(order):
    """That comes along with the new screen, and of that one they do hear."""
    rt = game("in a room", ALL, order, OURS)
    rt.execute("""
        go(SCREEN.CAMP); updates(2); heard = {}
        ours = function(what, name) if what == "head" and name == "LOADING" and state.loading == 3 then return false end end
        go(SCREEN.LEVEL, 0)
    """)
    first = events(rt, 12)[0]
    assert [line for line in first if line.startswith("mod")] == ["mod START", "mod FRAME", "mod LEVEL", "mod SCREEN"]
    assert [first.count(f"{who} LOADING") for who in ["head", "tail"]] == [1, 1]
    assert events(rt, 11)[-1] == ["head LOADING", "mod LOADING", "tail LOADING"], "of the way there they have heard"


@pytest.mark.parametrize("order", ORDERS)
@pytest.mark.parametrize("who", ["another script", "the mod", "nobody"])
def test_a_load_of_ours_that_somebody_calls_off_goes_on(who, order):
    """The mods hear of it once and as on the other games. (`carryOn` and `hidePress` in src/eventSync.lua: they are told of each part of a load only once.)"""
    rt = game("in a room", says("a", "LOADING") + says("b", "GAMEFRAME", "if callsOff == 'the mod' then state.loading = 3 end") + says("c", "LEVEL"), order, """
        local told = {}
        Determinism.head(ON.LOADING, "ours", function()
            if ourWay and told[state.loading] then return false end
            told[state.loading] = ourWay
        end)
        Determinism.beforeLoaded(function(st) if ourWay and st.loading ~= 2 then st.loading = 1 end end)
    """)
    rt.execute(f"""
        go(SCREEN.LEVEL, 0); updates(2)
        heard, ourWay, callsOff = {{}}, true, "{who}"
        update(function() state.loading = callsOff == "another script" and 3 or 1 end)
        callsOff = nil
        update(function() state.pause = 2 end); update(function() state.loading = 2 end)
    """)
    assert [(who, loading) for _, who, _, _, _, loading in heard(rt)] == [("b", 1), ("a", 1), ("a", 2)]
    assert errors(rt) == []


@pytest.mark.parametrize("order", ORDERS)
@pytest.mark.parametrize("which", ["head SCREEN", "head DEATH", "tail DEATH", "tail LOADING"])
def test_nothing_is_lost_or_heard_twice_if_one_of_ours_leaves_the_run(which, order):
    """As the death screen comes our own callback for it ends the run on this game."""
    rt = game("in a room", ALL, order, OURS)
    rt.execute(f"""
        go(SCREEN.LEVEL, 0); updates(3); heard = {{}}
        ours = function(what, name) if what .. " " .. name == "{which}" then inARoom = false end end
        go(SCREEN.DEATH); updates(2)
    """)
    for update in events(rt, 14):
        assert len(update) == len(set(update)), update
    first = events(rt, 14)[0]
    assert sorted(first) == sorted(f"{who} {event}" for event in ["DEATH", "SCREEN", "LOADING"] for who in ["head", "mod", "tail"])
    assert [sorted(update) for update in events(rt, 14)[1:]] == [["head GAMEFRAME", "mod GAMEFRAME", "tail GAMEFRAME"]] * 2
    assert errors(rt) == []


@pytest.mark.parametrize("order", ORDERS)
def test_a_mod_that_goes_elsewhere_as_the_run_ends_hears_of_its_own_way_out(order):
    """The run ends on this game in that very pass. All that the mod has for ON.LOADING hear of it once, wherever the engine has them."""
    rt = game("in a room", says("a", "LOADING") + says("b", "DEATH", "state.loading, state.pause, state.quest_flags = 1, 2, 1") + says("c", "LOADING") + says("d", "RESET"), order, OURS)
    rt.execute(LOGS + """
        go(SCREEN.LEVEL, 0); updates(3); heard = {}
        ours = function(what, name) if what == "tail" and name == "DEATH" then inARoom = false end end
        go(SCREEN.DEATH)
    """)
    assert rt.eval("inARoom") is False
    of_the_mod = [(who, loading) for _, who, _, screen, _, loading in heard(rt) if screen == 14 and who in "abcd"]
    assert of_the_mod[:5] == [("a", 3), ("b", 3), ("d", 1), ("a", 1), ("c", 1)]
    assert ("a", 1) not in of_the_mod[5:] and ("c", 1) not in of_the_mod[5:]
    assert said(rt) == [] and errors(rt) == []


@pytest.mark.parametrize("order", ORDERS)
def test_ours_run_also_if_the_very_last_of_theirs_lets_the_world_go_on(order):
    """Too late for the mod's own in that update, as it is by itself. But what we do in every frame is not left out."""
    rt = game("in a room", says("a", "GAMEFRAME") + says("b", "FRAME", "state.pause = 0"), order, OURS)
    rt.execute(LOGS + "go(SCREEN.LEVEL, 0); updates(2); heard = {}; update(function() state.pause, state.time_level = 4, state.time_level + 1 end); updates(1)")
    assert events(rt)[0] == ["b FRAME", "head GAMEFRAME", "tail GAMEFRAME"]
    assert sorted(events(rt)[1]) == ["a GAMEFRAME", "b FRAME", "head GAMEFRAME", "tail GAMEFRAME"]
    assert said(rt) == [] and errors(rt) == []


@pytest.mark.parametrize("how, order", HOSTED)
def test_an_error_is_the_mods_and_the_others_still_run(how, order):
    """The game shows it once, as it would without us."""
    rt = game(how, says("a", "START") + says("b", "LEVEL", "if broken == nil then broken = true; error('of its own') end") + says("c", "LEVEL") + says("d", "FRAME"), order)
    rt.execute("go(SCREEN.LEVEL, 0); updates(1)")
    assert [who for _, who, *_ in heard(rt)] == ["a", "b", "c", "d", "d"]
    assert ["of its own" in line for line in errors(rt)] == [True]


@pytest.mark.parametrize("order", ORDERS)
def test_one_that_is_put_there_in_the_middle_of_it_runs_after_the_others(order):
    """...and in the same update: that is where the game nearly always has a new one. On every machine, also where the game would not have come to it any more."""
    rt = game("in a room", says("a", "START", "set_callback(function() hears('new', 'LEVEL') end, ON.LEVEL)") + says("b", "LEVEL") + says("c", "FRAME"), order)
    rt.execute("go(SCREEN.LEVEL, 0)")
    assert [who for _, who, *_ in heard(rt)] == ["a", "b", "c", "new"]


@pytest.mark.parametrize("order", ORDERS)
def test_also_after_many_of_them_have_gone(order):
    """The list is made anew once enough of them are gone, and never while somebody goes through it."""
    rt = game("in a room", "for _ = 1, 40 do set_callback(function() clear_callback() end, ON.FRAME) end\n"
              + says("a", "LEVEL", "set_callback(function() hears('new', 'LEVEL') end, ON.LEVEL)"), order)
    rt.execute("go(SCREEN.LEVEL, 0)")
    assert [who for _, who, *_ in heard(rt)] == ["a", "new"]


@pytest.mark.parametrize("order", ORDERS)
def test_updates_without_a_picture_between_them(order):
    """The game is noted as the next one begins then, also where no callback has come at the end of the last one. Else a floor that comes after another is no new one."""
    rt = game("in a room", says("a", "LEVEL") + says("b", "START"), order)
    rt.execute(LOGS + "pictures = false; for _ = 1, 3 do go(SCREEN.LEVEL, 0) end")
    assert [[who for who, *_ in update] for update in by_update(heard(rt))] == [["a", "b"]] * 3
    assert said(rt) == [] and errors(rt) == []


@pytest.mark.parametrize("order", ORDERS)
def test_a_floors_report_names_what_ran_for_the_floor_and_nothing_else(order):
    """The games compare that list (`level order` in the log)."""
    mod = one_for_each(2)
    rt = game("in a room", mod, order)
    rt.execute("go(SCREEN.LEVEL, 0); updates(2)")
    report = rt.eval("Determinism.waterReport()")
    lines = [number for number, line in enumerate(mod.splitlines(), 1) if "ON.LEVEL)" in line]
    assert report["wire"]["oc"] == len(lines) == 2
    assert str(report["lines"][1]).endswith(": " + " ".join(f"main.lua:{number}" for number in lines))


# --------------------------------------------------------------------------- a replay, and the way back


@pytest.mark.parametrize("order", ORDERS)
def test_a_replayed_frame_has_what_that_one_would_have_had(order):
    """ON.FRAME if it has moved the floor's time, ON.GAMEFRAME if nothing pauses, both in one order, and nothing else. The game's own come to nothing then."""
    mod = says("a", "GAMEFRAME") + says("b", "FRAME", "if letsGo then state.pause = 0 end") + says("c", "LEVEL") + says("d", "GAMEFRAME") + says("e", "SCREEN")
    rt = game("in a room", mod, order, ours="""
        Determinism.tail(ON.POST_UPDATE, "replays", function()
            if replays then Determinism.replayPass("GAMEFRAME"); Determinism.replayed() end
        end)
    """)
    rt.execute("go(SCREEN.LEVEL, 0); updates(3); replays = true")
    for pause, moved, wanted in [(0, 1, "abd"), (0, 0, "ad"), (4, 1, "b"), (4, 0, "")]:
        rt.execute(f"heard = {{}}; update(function() state.pause, state.time_level = {pause}, state.time_level + {moved} end)")
        assert "".join(who for _, who, *_ in heard(rt)) == wanted
    rt.execute("env.letsGo, heard = true, {}; update(function() state.pause, state.time_level = 4, state.time_level + 1 end)")
    assert "".join(who for _, who, *_ in heard(rt)) == "bd", "too late for the first of them, also when the game comes to it"
    assert said(rt) == [] and errors(rt) == []


#: Three frames, played in the middle of an update as the replay in src/rollback.lua does. In the last of them the way out begins (`leaves`).
REPLAYS = """
    leaves = true
    Rollback = { resimulating = false }
    Determinism.tail(ON.POST_UPDATE, "replays", function()
        if not replays or Rollback.resimulating then return end
        replays = false
        Rollback.resimulating = true
        local function endOfIt() Determinism.replayPass("GAMEFRAME"); Determinism.replayed() end
        endOfIt()
        for frame = 1, 3 do
            nested = function()
                state.time_level = state.time_level + 1
                if frame == 3 and leaves then state.loading, state.pause = 1, 2 end
            end
            update_state()
            Determinism.replayPass("POST_UPDATE")
            endOfIt()
        end
        Rollback.resimulating = false
    end)
"""
FOUR = says("a", "LOADING") + says("b", "FRAME") + says("c", "GAMEFRAME") + says("d", "POST_UPDATE")


@pytest.mark.parametrize("order", ORDERS)
def test_the_games_own_go_unheard_in_a_replay_and_after_it(order):
    """update_state() tells the scripts of the frame that it plays, before our replay has run what comes before that. Whatever else has come waits until then."""
    rt = game("in a room", FOUR, order, ours=REPLAYS)
    rt.execute("go(SCREEN.LEVEL, 0); updates(3); heard = {}; replays = true; update()")
    assert "".join(who for _, who, *_ in heard(rt)) == "d" + "bc" + "dbc" + "dbc" + "dba"
    rt.execute("heard = {}; state.loading, state.pause = 0, 0; updates(1)")
    assert "".join(who for _, who, *_ in heard(rt)) == "dbc", "the next frame as ever"


@pytest.mark.parametrize("order", ORDERS)
def test_a_replay_where_nobody_can_tell_what_has_come_has_no_frame_that_stands(order):
    """(An engine that does not name its screens. In the replay's last update the game leaves that floor, and holds the world for it. That load has a pass of its own then.)"""
    rt = game("in a room", FOUR, order, ours="SCREEN = nil" + REPLAYS)
    rt.execute("go(12, 0); updates(3); heard = {}; replays = true; update()")
    came = "".join(who for _, who, *_ in heard(rt))
    assert came[:9] == "dbc" * 3 and sorted(came[9:]) == ["a", "d"]
    assert errors(rt) == []


@pytest.mark.parametrize("order", ORDERS)
def test_nor_where_nobody_can_tell_what_has_come(order):
    """(An engine that does not name its screens. A frame comes with each update of a replay then, and the game's own is let go all the same.)"""
    rt = game("in a room", FOUR, order, ours="SCREEN = nil" + REPLAYS)
    rt.execute("leaves = false; go(12, 0); updates(3); heard = {}; replays = true; update()")
    assert "".join(who for _, who, *_ in heard(rt)) == "d" + "bc" + "dbc" * 3
    rt.execute("heard = {}; updates(1)")
    assert sorted(who for _, who, *_ in heard(rt)) == ["b", "c", "d"] # (each has a pass of its own then)


@pytest.mark.parametrize("order", ORDERS)
@pytest.mark.parametrize("pause, then", [(2, "dd"), (0, "dbcdbc")])
def test_what_another_script_does_right_after_a_replay_is_heard_of(order, pause, then):
    """It has its turn at that event after ours, so after the replay. The mod hears of a way out that it begins in that very update, and once. (With 0 the world has not stopped yet.) But
    not of that frame again, also if it has moved the floor's time."""
    rt = game("in a room", FOUR, order, ours=REPLAYS)
    rt.execute(LOGS + f"""
        leaves = false
        afterOurs = function()
            if booked and not Rollback.resimulating then booked = false; state.loading, state.pause, state.time_level = 1, {pause}, state.time_level + 1 end
        end
        go(SCREEN.LEVEL, 0); updates(3); heard = {{}}; replays, booked = true, true; update()
    """)
    assert "".join(who for _, who, *_ in heard(rt)) == "d" + "bc" + "dbc" + "dbc" + "dbc" + "a"
    rt.execute("heard = {}; update(); update()")
    assert "".join(who for _, who, *_ in heard(rt)) == then
    assert said(rt) == [] and errors(rt) == []


@pytest.mark.parametrize("order", ORDERS)
def test_a_replay_in_the_middle_of_the_end_of_an_update_leaves_that_alone(order):
    """A mod plays a frame by itself as it hears of one (update_state), just when a replay is due. What we do in every frame still comes once, and the next one is as ever."""
    mod = says("b", "FRAME", "if nests then nests = false; _G.replays = true; update_state() end") + says("c", "GAMEFRAME") + says("d", "POST_UPDATE")
    rt = game("in a room", mod, order, ours=REPLAYS + OURS)
    rt.execute(LOGS + "leaves = false; go(SCREEN.LEVEL, 0); updates(3); heard = {}; env.nests = true; update()")
    assert [line for line in sum(events(rt), []) if line.startswith(("head", "tail"))] == ["head GAMEFRAME", "tail GAMEFRAME"]
    rt.execute("heard = {}; update()")
    assert events(rt) == [["d POST_UPDATE", "head GAMEFRAME", "b FRAME", "c GAMEFRAME", "tail GAMEFRAME"]]
    assert said(rt) == [] and errors(rt) == []


@pytest.mark.parametrize("order", ORDERS)
@pytest.mark.parametrize("many", [1, 20])
def test_a_load_brings_one_back_to_where_it_was(order, many):
    """A rollback goes back to before the mod took it away. (What src/modHost.lua does with the engine's own registration is in tests/test_hosted_state.py.) With many of them the
    list has been cleared of those by then."""
    rt = game("in a room", "ids = {}\n" + "".join(f'ids[#ids + 1] = {says(who, event)}' for who, event in [("a", "FRAME"), *[("b", "GAMEFRAME"), ("c", "FRAME"), ("d", "LEVEL")] * many]), order,
              registry=False)
    rt.execute("""
        go(SCREEN.LEVEL, 0); updates(2)
        kept = Determinism.orderedCapture()
        local clear = clear_callback
        clear_callback = function() end -- (the engine keeps it as long as there is a way back)
        for n = 2, #env.ids do env.clear_callback(env.ids[n]) end
        heard = {}; updates(1)
    """)
    assert "".join(who for _, who, *_ in heard(rt)) == "a"
    rt.execute("heard = {}; Determinism.orderedRestore(kept); updates(1)")
    assert "".join(who for _, who, *_ in heard(rt)) == "a" + "bc" * many
    rt.execute("heard = {}; go(SCREEN.LEVEL, 1)")
    assert "".join(who for _, who, _, screen, _, loading in heard(rt) if loading == 3) == "a" + "cd" * many


def test_a_mod_that_puts_one_there_for_each_frame_leaves_no_trail():
    """(It would be gone through on every frame, for hours.)"""
    rt = game("in a room", """
        set_callback(function()
            for _ = 1, 5 do set_callback(function() hears("once", "FRAME"); clear_callback() end, ON.FRAME) end
        end, ON.POST_UPDATE)
        set_callback(function() end, ON.GAMEFRAME)
    """)
    rt.execute("go(SCREEN.LEVEL, 0); updates(1); heard = {}; updates(200)")
    assert len(heard(rt)) == 5 * 200
    rt.execute("""
        for i = 1, 60 do
            local name, value = debug.getupvalue(Determinism.replayed, i)
            if name == "ending" then long = #value.lists[2] end
        end
    """)
    assert rt.eval("long") <= 40


# ------------------------------------------------------------------ if the engine has it otherwise than we think


@pytest.mark.parametrize("order", ORDERS)
def test_nothing_of_that_is_said_in_ordinary_play(order):
    rt = game("in a room", one_for_each(1), order, OURS)
    rt.execute(LOGS + "aTour(false); aTour(true); aTourOfWarps()")
    assert said(rt) == [] and errors(rt) == []


@pytest.mark.parametrize("order", ORDERS)
def test_another_script_that_moves_the_floors_time(order):
    """It has its turn after ours, so the game has the time before it noted, and we have the one after it. The mod hears of each frame once all the same, and the log says so."""
    rt = game("in a room", says("a", "FRAME") + says("b", "GAMEFRAME"), order)
    rt.execute(LOGS + """
        go(SCREEN.LEVEL, 0); updates(2)
        heard = {}
        anotherScript = function() state.time_level = state.time_level + 1 end
        update(function() end) -- (for the game its time has moved in this one, by what that script did in the one before)
        update(function() end)
    """)
    assert [sorted(who for who, *_ in update) for update in by_update(heard(rt))] == [["b"], ["a", "b"]]
    assert said(rt) and all("ON.FRAME" in line for line in said(rt))


@pytest.mark.parametrize("order", ORDERS)
def test_another_script_that_begins_a_load(order):
    """Then the restart and the way out come when the game says so, once each."""
    rt = game("in a room", ALL, order, OURS)
    rt.execute("""
        go(SCREEN.LEVEL, 0); updates(2); heard = {}
        anotherScript = function() anotherScript = nil; state.quest_flags, state.loading, state.pause = state.quest_flags | 1, 1, 2 end
        update(); heard = {}
        update(function() end)
    """)
    lines = events(rt)
    assert len(lines) == 1 and sorted(lines[0]) == sorted(f"{who} {event}" for event in ["RESET", "LOADING"] for who in ["head", "mod", "tail"])
    assert errors(rt) == []


@pytest.mark.parametrize("pause", [2, 0])
def test_an_engine_that_does_not_say_that_an_update_was_held(pause):
    """What has come at the end of that one is no news at the end of the next. (With 0 the game has not stopped its clock for that load yet.)"""
    rt = game("in a room", says("a", "LOADING") + says("b", "FRAME"), ours=f"""
        ON.BLOCKED_UPDATE = nil
        Determinism.tail(ON.GAMEFRAME, "ours", function() if leaving then leaving = false; state.loading, state.pause = 1, {pause} end end)
    """)
    rt.execute("""
        go(SCREEN.LEVEL, 0); updates(2)
        pictures, heard, leaving = false, {}, true
        update(nil, true); update(function() state.time_level = state.time_level + 1 end)
    """)
    assert [who for _, who, *_ in heard(rt)] == ["a", "b"]


def test_nor_the_frame_of_that_one():
    """ON.GAMEFRAME comes once for each frame of the game, and for the game that was in the update that we held. Its clock stands still after that, because a script has begun
    something, and so there is no other one in the next."""
    rt = game("in a room", says("a", "FRAME") + says("b", "GAMEFRAME"), ours="ON.BLOCKED_UPDATE = nil")
    rt.execute("""
        go(SCREEN.LEVEL, 0); updates(2)
        pictures, heard = false, {}
        update(nil, true)
        state.pause = 2
        update(function() state.pause, state.time_level = 0, state.time_level + 1 end); update()
    """)
    assert [[who for who, *_ in update] for update in by_update(heard(rt))] == [["a"], ["a", "b"]]


@pytest.mark.parametrize("order", ORDERS)
def test_an_engine_that_has_no_such_event_then(order):
    """The mod has it from us all the same, and the log says that nobody asked for it: the engine has another idea than we have of when it comes."""
    rt = game("in a room", says("a", "FRAME") + says("b", "GAMEFRAME"), order)
    rt.execute(LOGS + "go(SCREEN.LEVEL, 0); updates(2); heard = {}; silentOn = ON.FRAME; update(); silentOn = nil; updates(2)")
    assert [[who for who, *_ in update] for update in by_update(heard(rt))] == [["a", "b"]] * 3
    assert [line.split(" (")[0] for line in said(rt)] == ["ORDER: ON.FRAME has run, and the engine has not asked for it"]


def test_that_is_said_a_few_times_and_no_more():
    rt = game("in a room", says("a", "FRAME") + says("b", "GAMEFRAME"))
    rt.execute(LOGS + "go(SCREEN.LEVEL, 0); anotherScript = function() state.time_level = state.time_level - 1 end; updates(100)")
    assert 0 < len(said(rt)) <= 6


@pytest.mark.parametrize("order", ORDERS)
def test_an_engine_that_does_not_name_its_screens(order):
    """Then nobody can work out what has come. Each event has a pass of its own as until dev137, when the engine comes with it."""
    for seed in range(4):
        mod = one_for_each(seed)
        own = tour("by itself", mod)
        rt = game("in a room", mod, order, "SCREEN = nil")
        rt.execute("aTour(false)")
        assert errors(rt) == []
        assert [sorted(update) for update in by_update(heard(rt))] == [sorted(update) for update in by_update(own)]
        for update in by_update(heard(rt)):
            for event in {line[1] for line in update}:
                numbers = [int(who.split()[0]) for who, what, *_ in update if what == event]
                assert numbers == sorted(numbers), (seed, event)


# ------------------------------------------------------------------------------------------ in whole rooms

# The world of the first floor stands for a while, and the engine counts no frames. In a screen of the mod's own, which the players close together, or in the ankh's scene. `went`: it goes on.
STANDS = {
    "a screen of the mod's": """
        hears, went = {}, false
        alsoHas = function(set_callback)
            local open, since = false, nil
            set_callback(function()
                if state.time_level == 100 and state.level == 1 and since == nil then open, since = true, 0; state.pause = state.pause | 2 end
            end, ON.FRAME)
            set_callback(function()
                if not open then return end
                since = since + 1
                if since > 30 and state.player_inputs.player_slots[1].buttons & INPUTS.JUMP ~= 0 then open, went = false, true; state.pause = state.pause & ~2 end
            end, ON.POST_UPDATE)
            hearsFrames(set_callback)
        end""",
    "the ankh's scene": """
        hears, went = {}, false
        local stood = 0
        afterTick = function() -- (the engine's own)
            if state.screen ~= SCREEN.LEVEL or state.level ~= 1 or state.time_level ~= 100 or state.loading ~= FADE.NONE then return end
            stood = stood + 1
            if stood == 1 then state.pause = state.pause | 0x20 elseif stood == 120 then went = true; state.pause = state.pause & ~0x20 end
        end
        alsoHas = function(set_callback) hearsFrames(set_callback) end""",
}
FRAMES = """
function hearsFrames(set_callback)
    for _, event in ipairs({ "FRAME", "GAMEFRAME" }) do
        set_callback(function() if Network.isInRun() and state.screen == SCREEN.LEVEL then hears[#hears + 1] = event .. " " .. state.time_level end end, ON[event])
    end
end
"""


@pytest.mark.parametrize("server", [False, True], ids=["players' room", "with the server's game"])
@pytest.mark.parametrize("what", STANDS)
def test_a_late_game_has_no_frame_too_many_as_the_world_goes_on(monkeypatch, what, server):
    """One has no line for a second, or their machine hangs for one before that. So on their game the world goes on later than on the others', and they catch up from that very update on. Its frame was not
    counted by the engine, and the mod must not hear of one there either. (It had a frame more than the others from then on, and with dev137 two.)"""
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE + STANDS[what] + FRAMES)
    room = Bench(monkeypatch, server=server, hosted=True, recording=False)
    one, late = room.players
    cut = None
    room.lose = lambda to, data, port: cut is not None and cut <= room.ms < cut + 1000 and late.port in (port, to[1])
    room.play = lambda n, g: whole_game.walk(n, g) if g["state.screen"] != 12 else 0
    room.start()
    room.until(lambda: all(g["state.time_level"] == 100 and g["state.pause & 0x22"] != 0 for g in room.alive), 30)
    if what == "the ankh's scene": # (two seconds)
        late.frozen_until = room.ms + 1000
        room.run(1.8)
        cut = room.ms
    else:
        room.run(1.5)
        cut = room.ms
        room.run(0.3)
        room.play = lambda n, g: 1 if n == 1 and not g["went"] else 0 # (JUMP)
    room.until(lambda: all(g["went"] for g in room.alive), 20)
    room.play = lambda n, g: 0
    room.run(4)
    assert late["nested"] > 20 and one["nested"] == 0 # (the frames that it has caught up)
    heard_by = [[str(line) for line in g["hears"].values()] for g in room.alive]
    upto = min(int(lines[-1].split()[1]) for lines in heard_by)
    assert upto > 200
    first, *others = [[line for line in lines if int(line.split()[1]) < upto] for lines in heard_by]
    assert all(lines == first for lines in others)
    assert [g.errors for g in room.alive] == [[]] * len(room.alive)
    room.check()


# What a run has is set as it begins. A ghost goes by that as each floor begins, and by how many floors there were.
A_GHOST = r"""
after, ghosts = 180, {}
alsoHas = function(set_callback)
    set_callback(function() after = 150 end, ON.START)
    set_callback(function() ghosts[#ghosts + 1] = state.level .. ": " .. after; after = after - 10 end, ON.LEVEL)
end
EXIT = 6
"""


def to_the_exit(n, game):
    screen, (_, f) = game["state.screen"], game.at
    if screen == 13:
        return 1 if f > 5 else 0
    if screen != 12 or f < 5:
        return 0
    return 512 | (32 if game[f"players[{n}] ~= nil and players[{n}].x or 0"] >= 6 else 0)


@pytest.mark.parametrize("server", [False, True], ids=["players' room", "with the server's game"])
@pytest.mark.parametrize("order", ["as registered", "BACKWARDS", "LATE_FIRST", "MIXED"])
def test_a_ghost_comes_at_the_same_time_for_everybody(monkeypatch, order, server):
    """...whoever has played by themselves before, and in a run that begins anew too. (`order`: the one in which the engine has our callbacks.)"""
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE + A_GHOST)
    if order != "as registered":
        monkeypatch.setattr(whole_game.Game, order, 17 if order == "MIXED" else True)
    room = Bench(monkeypatch, server=server, hosted=True, recording=False)
    room.play = to_the_exit
    room.players[0].rt.execute("after = 90")  # (what their last run has left)
    room.start()
    room.until(lambda: all(g["#ghosts"] == 3 for g in room.alive), 60)
    room.restart()
    room.until(lambda: all(g["#ghosts"] == 5 for g in room.alive), 60)
    for g in room.alive:
        assert list(g["ghosts"].values()) == ["1: 150", "2: 140", "3: 130", "1: 150", "2: 140"]
        assert g.errors == []
    room.check()
