"""What `get_frame()` and `get_ms()` say to a hosted mod (dev139).

Neither is the engine's for a hosted mod: that one goes on in loading screens and pauses, and each PC has another one. So `get_frame()` counts the frames of the runs that
were played. Until dev138 it went on from where it was on that PC as a run began. Whoever had played before the room was opened had another number than the others for the
whole evening, and whatever a mod does at every so-and-so-many frames (HDmod's acid bubbles, `get_frame() % 35 == 0`) came at other moments there. A line that is slower than the
others' was enough as well: a restart comes a frame later there. And as a floor was loaded again, a game that was some frames ahead took that for a new run.

Since dev139 it is the same number on every game of a run, from our own warp into the run on, and it does not go back. The relay says which one: a little more than the highest that
any of the room's games has. `get_ms()` stays each game's own on purpose. Mods go by its differences (HDmod's music), so it must not jump.

What a mod has set to come every so many frames (`set_global_interval`) had the same fault: each game counted from when the mod had set it there. On a floor of a run it comes where
`get_frame()` is a multiple of those now. (Where the relay names no number it goes by the run's time, which is the same everywhere too. But that begins at 0 with every run, so one that is longer
than a run would never come.)

All of it goes by the run's time, and so does what a mod rolls. If one game's party is through a door some frames before the others, that time was another one there for the rest of the
run, and so was every later floor. Now it is the same again behind that very door: whoever decides the door says it.

Run:  python -m pytest tests/test_mod_clock.py -q
"""

from __future__ import annotations

import collections
import random

import pytest

import evenings
import whole_game
from player_rooms import Bench, stands, the_timers
from test_joins import comes_in, walks
from test_restart_and_mods import SHORTCUT
from whole_game import FRAME

#: The mod reads both at every callback that it can have, and writes down when that was: `moment|get_frame()|get_ms()`. A moment has the same name on every game: which run and
#: which screen it is, and in a floor the frame, on the way to another screen what that way is. How many pictures there are and how often a held update is begun is another number on
#: each game, so a moment can come several times.
READS = r"""
clocks = {}
readers = {}
function reader(env, set_callback, from)
    local function reads(what, isALoad)
        local s, f = InputSync.position()
        local when
        if not Network.isInRun() or not (EventSync.warpIsUnderWay() or EventSync.hasGotThere()) then
            when = "by itself"
        elseif isALoad then
            when = string.format("run %d, screen %d, %d to %d at %d", Network.inputEpoch, s, state.screen, state.screen_next, state.loading)
        elseif state.loading == FADE.NONE and f > 0 and (state.screen == SCREEN.LEVEL or state.screen == SCREEN.TRANSITION) then
            when = string.format("run %d, screen %d, frame %d", Network.inputEpoch, s, f)
        else
            when = "between"
        end
        clocks[#clocks + 1] = string.format("%s%s, %s|%d|%.6f", when, from or "", what, env.get_frame(), env.get_ms())
    end
    for _, event in ipairs({ "RESET", "LOADING", "PRE_LOAD_SCREEN", "PRE_LEVEL_GENERATION", "POST_LEVEL_GENERATION", "POST_LOAD_SCREEN", "START", "LEVEL", "SCREEN", "TRANSITION" }) do
        set_callback(function() reads(event, true) end, ON[event])
    end
    for _, event in ipairs({ "PRE_UPDATE", "POST_UPDATE", "GAMEFRAME", "FRAME" }) do
        set_callback(function() reads(event) end, ON[event])
    end
    set_callback(function() if inPictures ~= false then reads("a picture") end end, ON.GUIFRAME)
    readers[#readers + 1] = reads
end
alsoHas = function(set_callback, env)
    reader(env, set_callback)
    intervals(set_callback, env)
end
-- (a hook that the mod has on something in the world. Its turn is in the middle of an update)
afterTick = function() for _, reads in ipairs(readers) do reads("in the update") end end
"""

#: What the mod has set to come every so many frames, by the real timers of src/modHost.lua: one as it is loaded, one at each visit to the camp, one as each run begins and one on each
#: floor. It ends none of them, but for one that it sets anew. In a floor of a run it writes down when each comes (`run and screen|which one|frame of that floor|get_frame()|the run's time`),
#: and how far it was there. (`asLongAs`: one more as it is loaded, which comes every so many. `noCamp`: the floors on which it had none from the camp yet.)
INTERVALS = the_timers() + r"""
came, furthest, noCamp = {}, {}, {}
function intervals(set_callback, env)
    local host = timerHost()
    local function here()
        local s, f = InputSync.position()
        local isAFloor = Network.isInRun() and EventSync.hasGotThere() and state.screen == SCREEN.LEVEL and state.loading == FADE.NONE and f > 0
        return isAFloor and string.format("run %d, screen %d", Network.inputEpoch, s), f
    end
    local has = {}
    local function every(name, frames)
        if has[name] ~= nil then host.endsTimer(has[name]) end
        has[name] = host.setsTimer("set_global_interval", function()
            local floor, f = here()
            if floor then came[#came + 1] = string.format("%s|%s|%d|%d|%d", floor, name, f, env.get_frame(), state.time_total) end
        end, frames, function() return true end)
    end
    set_callback(function()
        local floor, f = here()
        if floor then furthest[floor], noCamp[floor] = f, has["the camp"] == nil end
    end, ON.GAMEFRAME)
    every("its start", 35)
    if asLongAs ~= nil then every("a long one", asLongAs) end
    set_callback(function() every("the camp", 45) end, ON.CAMP)
    set_callback(function() every("the run", 50) end, ON.RESET)
    set_callback(function() -- (one game may still load a floor of the last run as the next one begins. The others never had that floor)
        every(EventSync.hasGotThere() and string.format("floor %d of run %d", state.level_count, Network.inputEpoch or 0) or "a floor passed by", 40)
    end, ON.LEVEL)
end
"""


@pytest.fixture(autouse=True)
def a_mod_that_reads_it(monkeypatch):
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE + INTERVALS + READS)


def all_of_it(game):
    """(when, get_frame(), get_ms()) for each time that the mod has read them, in that order."""
    for line in game.rt.globals().clocks.values():
        when, frame, ms = str(line).split("|")
        yield when, int(frame), float(ms)


def by_moment(game, since=1):
    out = collections.defaultdict(set)
    for when, frame, _ in all_of_it(game):
        if when.startswith("run ") and int(when.split("screen ")[1].split(",")[0]) >= since:
            out[when].add(frame)
    return out


def the_same_everywhere(games, least=1000, since=1):
    """At each moment that two of these games have in common, both had the same number. Returns how many such moments there were. (`since`: from this screen of a run on.)"""
    first, common, apart = {}, 0, []
    for game in games:
        for when, frames in by_moment(game, since).items():
            if when not in first:
                first[when] = (game.port, frames)
                continue
            common += 1
            if first[when][1] != frames:
                apart.append((when, *first[when], game.port, frames))
    assert common > least
    assert not apart, (len(apart), "of", common, apart[:4])
    return common


def goes_on_evenly(game, back=0):
    """`get_frame()` never goes back, and `get_ms()` neither goes back nor jumps: nothing that a mod waits for is late or comes at once. (`back`: but for so many times.) As a run begins it can be
    one frame more than were played: the run's time is put to 0 as the start is heard, and our warp can come an update later."""
    was = None
    for when, frame, ms in all_of_it(game):
        if was is not None:
            back -= frame < was[1]
            assert back >= 0, (was, (when, frame, ms))
            if not (when.startswith("by itself") and was[0].startswith("by itself")): # (has_played)
                assert -0.001 < ms - was[2] < 3.5 * 1000 / 60, (was, (when, frame, ms))
        was = when, frame, ms


def what_came(game):
    """(floor, which one, the frame there, what `get_frame()` says, the run's time) for each time that one of them has come."""
    for line in game.rt.globals().came.values():
        floor, which, *numbers = str(line).split("|")
        yield (floor, which, *map(int, numbers))


def every_so_often(games, least=10):
    """What comes every so many frames has come at the same frames of each floor in all of these games."""
    until, came = collections.defaultdict(dict), collections.defaultdict(lambda: collections.defaultdict(set))
    for number, game in enumerate(games):
        for floor, frame in game.rt.globals().furthest.items():
            until[floor][number] = frame
        for floor, which, frame, *_ in what_came(game):
            came[floor, which][number].add(frame)
    seen = 0
    for (floor, which), by_game in came.items():
        # (one of them may have been further on that floor than the others as it ended. Who has come later does not have what was set on a floor before, nor does somebody have what was set in the
        # camp whose game was started just as the run began: it goes there straight from the main menu)
        there = by_game if "floor" in which else [number for number in until[floor] if which != "the camp" or not games[number].rt.globals().noCamp[floor]]
        end = min(until[floor][number] for number in there)
        lists = {games[number].port: tuple(sorted(at for at in by_game.get(number, ()) if at <= end)) for number in there}
        assert len(set(lists.values())) == 1, (floor, which, end, {port: at[:4] for port, at in lists.items()})
        seen += len(there) > 1 and min(map(len, lists.values()))
    assert seen > least


def checked(room, games=None, least=1000):
    room.check()
    games = games or room.alive
    the_same_everywhere(games, least)
    for game in games:
        goes_on_evenly(game)
    if games[0]["#came"] > 0:
        every_so_often(games)


def has_played(game, frames=4321):
    """This game has played for a while before the run: alone, or in another room."""
    game.rt.execute(f"state.time_total = state.time_total + {frames}")


def screens(room, screen, seconds=60):
    room.until(lambda: all(g.at[0] >= screen and g["state.screen"] == 12 and g.at[1] > 20 for g in room.alive), seconds)


# ------------------------------------------------------------------------------------ in a room


@pytest.mark.parametrize("server, who", [(False, "the host"), (False, "the other one"), (True, "the host"), (True, "the other one"), (True, "the server's game")])
def test_somebody_has_played_before(monkeypatch, server, who):
    room = Bench(monkeypatch, server=server, hosted=True)
    game = {"the host": room.players[0], "the other one": room.players[1], "the server's game": room.sim}[who]
    has_played(game)
    room.run(1)
    room.play = walks
    room.start()
    screens(room, 3)
    room.restart()
    screens(room, 1)
    room.run(1)
    checked(room)


def names_no_number(monkeypatch):
    """The relay is one before 1.0.40."""
    monkeypatch.setattr(whole_game.Relay, "name_clock", lambda self, room, payload, why: payload.pop("clk", None))


@pytest.mark.parametrize("server", [False, True])
@pytest.mark.parametrize("named", [True, False])
def test_what_a_mod_does_every_so_many_frames(monkeypatch, named, server):
    """What it has set to come before this floor comes at the multiples of `get_frame()`, and where that is each game's own, at those of the run's time. What it sets on this floor comes from
    there on, as it would by itself."""
    if not named:
        names_no_number(monkeypatch)
    room = Bench(monkeypatch, server=server, hosted=True)
    has_played(room.players[1])
    room.run(1)
    room.play = walks
    room.start()
    screens(room, 3)
    room.run(3)
    if named:
        checked(room)
    else:
        room.check()
        every_so_often(room.alive)
    for game in room.alive:
        at = collections.defaultdict(list)
        for floor, which, frame, count, total in what_came(game):
            at[floor[-1], which].append((frame, count if named else total))
        for which, frames in {"its start": 35, "the camp": 45, "the run": 50, "floor 0 of run 1": 40}.items():
            numbers = [number for _, number in at["3", which]]
            assert numbers == list(range(numbers[0], numbers[-1] + 1, frames)) and numbers[0] % frames == 0 and len(numbers) > 3, (which, numbers)
        for number, own in (("1", "floor 0 of run 1"), ("3", "floor 1 of run 1")):
            assert [frame for frame, _ in at[number, own]][:4] == [40, 80, 120, 160]


@pytest.mark.parametrize("server", [False, True])
def test_what_takes_longer_than_a_run(monkeypatch, server):
    """A mod saves every so many minutes, say, and the party begins anew before that. It comes as often as by itself: once for so many frames of play. By the run's time alone it had its turn
    as it was set, and never again."""
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE + "asLongAs = 300\n")
    room = Bench(monkeypatch, server=server, hosted=True)
    has_played(room.players[1])
    room.run(1)
    room.start()
    dice = random.Random(1)
    for _ in range(14):
        room.run(dice.uniform(1.5, 4.5))
        number = room.restart()
        room.until(lambda: all(g["Network.inputEpoch"] == number and g.at[1] > 20 for g in room.alive), 20)
    checked(room)
    for game in room.alive:
        played = [frames for _, frames in game.rt.globals().furthest.items()]
        turns = [count for _, which, _, count, _ in what_came(game) if which == "a long one"]
        assert len(played) == 15 and max(played) < 300 and not any(count % 300 for count in turns), (played, turns)
        assert 0.5 < len(turns) * 300 / sum(played) < 1.5, (sum(played), turns)


@pytest.mark.parametrize("server", [False, True])
def test_a_run_from_another_door_of_the_camp(monkeypatch, server):
    """A shortcut's, or that of a mod's tutorial. The restarts after that begin there as well."""
    room = Bench(monkeypatch, server=server, hosted=True)
    has_played(room.players[1])
    room.run(1)
    room.players[0].rt.execute(SHORTCUT)
    room.start()
    room.run(2)
    room.restart()
    room.run(2)
    assert {(g["state.world"], g["state.level"]) for g in room.alive} == {(5, 1)}
    checked(room, least=300)


@pytest.mark.parametrize("ms", [20, 90, 170])
def test_restarts_on_a_slower_line(monkeypatch, ms):
    """What they have played of a run is some frames more or less as the next one comes. That added up."""
    room = Bench(monkeypatch, players=3, server=False, hosted=True)
    room.SLOWER = {room.players[1].port: ms}
    room.start()
    for _ in range(5):
        room.run(1.7)
        room.restart()
        room.until(lambda: all(g.at[0] == 1 and g.at[1] > 20 and g["Network.inputEpoch"] == room.room.input_epoch for g in room.alive), 20)
    checked(room)


@pytest.mark.parametrize("server", [False, True])
@pytest.mark.parametrize("late", [0, 90, 400])
def test_a_floor_is_loaded_again(monkeypatch, late, server):
    """...and one game hears of it later than the others, so that it is some frames ahead. Then the time of the run goes back there. That is no new run."""
    room = Bench(monkeypatch, players=3, server=server, hosted=True)
    one, other, third = room.players
    room.play = walks
    room.start()
    room.floor(3)
    room.play = stands
    room.run(2)
    room.bend("floor_warp", [late], way="down", port=other.port)
    third.rt.execute("EventSync.requestFloorRegen()")
    room.until(lambda: all(g.at[0] > 8 and g.at[1] > 60 for g in room.alive), 30)
    assert {(g["state.level_count"], g["state.loading"]) for g in room.alive} == {(1, 0)}
    room.play = walks
    screens(room, max(g.at[0] for g in room.players) + 2)
    checked(room)


@pytest.mark.parametrize("server", [False, True])
@pytest.mark.parametrize("before", [0, 98765])
def test_somebody_comes_in_at_a_door(monkeypatch, before, server):
    """...whose game was just started, or who has played for half an hour before."""
    room = Bench(monkeypatch, server=server, hosted=True)
    room.play = walks
    room.start()
    room.floor(1)
    new = room.newcomer()
    has_played(new, before)
    room.run(1)
    s = comes_in(room, new)
    screens(room, s + 2)
    room.restart()
    screens(room, 1)
    room.run(1)
    checked(room)


def test_the_servers_game_comes_back(monkeypatch):
    room = Bench(monkeypatch, server=True, hosted=True)
    room.play = walks
    room.start()
    room.floor(1)
    room.kill_server()
    room.run(8)
    room.start_server_again()
    room.until(lambda: {p["Network.runHostSlot"] for p in room.players} == {5}, 90)
    screens(room, room.players[0].at[0] + 2)
    checked(room)


@pytest.mark.parametrize("before", [0, 98765])
@pytest.mark.parametrize("ms", [250, 290])
def test_one_game_is_sent_past_the_door_that_somebody_comes_in_at(monkeypatch, ms, before):
    """Nothing the relay says for good reaches it for a while. Then it hears in one go who comes in at the door, where that leads, and that everybody loads another floor."""
    room = Bench(monkeypatch, players=3, server=False, hosted=True)
    room.play = walks
    room.start()
    room.floor(1)
    has_played(room.newcomer(), before)
    three = room.players[2]
    rule = room.bend(("coming", "floor_go", "floor_warp", "tready", "player_left"), [], way="down", port=three.port)
    room.until(lambda: any(p.kind == "floor_warp" for p in room.wire), 60)
    room.run(ms / 1000)
    room.rules.remove(rule)
    room.until(lambda: all(g.at[0] >= 11 and g.at[1] > 30 for g in room.players[:3]), 40)
    room.until(lambda: all(g["Network.isInRun()"] for g in room.alive), 90)
    screens(room, max(g.at[0] for g in room.players) + 2, 90)
    checked(room)


def named(room, why):
    """The numbers that the games' logs say for this, one list for each game."""
    at = f"the mods' count of frames, {why}: "
    return [[line.split(at)[1] for line in g.lines if at in line] for g in room.alive]


def test_the_games_say_how_far_they_are_and_the_log_says_where_they_go(monkeypatch):
    """With the first word already, and twice a second from then on. Both logs of a room have the same numbers in them."""
    room = Bench(monkeypatch, server=True, hosted=True)
    said = [(p.kind, p.port, p.msg.get("clk")) for p in room.wire if p.way == "up" and p.kind in ("create", "join", "ping")]
    assert {kind for kind, _, _ in said} == {"create", "join", "ping"} and len({port for _, port, _ in said}) == 3
    assert {clk for _, _, clk in said} == {0}
    has_played(room.players[1])
    room.run(1)
    room.start()
    room.run(1)
    room.restart()
    room.run(2)
    first, second, third = named(room, "a run begins")
    assert [line.split(".")[0] for line in first] == [line.split(".")[0] for line in second] == [line.split(".")[0] for line in third]
    numbers = [int(line.split()[0]) for line in first]
    assert len(numbers) == 2 and 4321 < numbers[0] < numbers[1]
    assert not any("GOES BACK" in line for lines in (first, second, third) for line in lines)
    assert [f"goes to {n} on every game, a run begins" in line for n, line in zip(numbers, room.said("mods' count of frames"))] == [True, True]


def test_a_floor_that_nobody_was_told_is_being_built(monkeypatch):
    """A script that is not hosted by us and has its turn first can keep ON.PRE_LEVEL_GENERATION from all others. The count goes on as that floor begins then."""
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE.replace("        fire(ON.PRE_LEVEL_GENERATION)\n", "        if not kept then fire(ON.PRE_LEVEL_GENERATION) end\n"))
    room = Bench(monkeypatch, server=False, hosted=True)
    has_played(room.players[1])
    room.run(1)
    for game in room.players:
        game.rt.execute("kept = true")
    room.start()
    room.run(3)
    assert the_same_everywhere(room.players, 500)
    goes_to = int(named(room, "a run begins")[0][0].split()[0])
    for game in room.players:
        goes_on_evenly(game)
        assert goes_to + 100 < max(frame for when, frame, _ in all_of_it(game) if "screen 1, frame" in when)


def test_a_room_without_hosted_mods(monkeypatch):
    """Nobody says anything of it, and nothing is named."""
    room = Bench(monkeypatch, server=False)
    room.start()
    room.run(1)
    room.restart()
    room.run(1)
    room.check()
    assert not [p for p in room.wire if "clk" in str(p.msg)]
    assert named(room, "a run begins") == [[], []] and not room.said("count of frames")


@pytest.mark.parametrize("server", [False, True])
def test_on_a_relay_that_names_none(monkeypatch, server):
    """One before 1.0.40. Then each game's own goes on, as before: evenly also where a floor is loaded again. (Until dev138 it went on by the whole run's time there.)"""
    names_no_number(monkeypatch)
    room = Bench(monkeypatch, players=3, server=server, hosted=True)
    one, other, third = room.players
    has_played(other)
    room.run(1)
    room.play = walks
    room.start()
    room.floor(3)
    room.play = stands
    room.run(2)
    room.bend("floor_warp", [90], way="down", port=other.port)
    third.rt.execute("EventSync.requestFloorRegen()")
    room.until(lambda: all(g.at[0] > 8 and g.at[1] > 60 for g in room.alive), 30)
    room.restart()
    screens(room, 1)
    room.run(1)
    room.check()
    for game in room.alive:
        goes_on_evenly(game)
    every_so_often(room.alive) # (that goes by the run's time then)
    starts, again = named(room, "a run begins"), named(room, "into a floor of the run")
    assert all("the relay names none" in line for lines in starts + again for line in lines)
    assert [len(lines) for lines in starts] == [2] * len(room.alive) and [len(lines) for lines in again] == [1] * len(room.alive)
    assert all(int(lines[0].split()[-1]) - (4321 if g is other else 0) in (0, 1) for g, lines in zip(room.alive, starts))
    ends = {g.port: max(frame for _, frame, _ in all_of_it(g)) for g in room.alive}
    assert 4321 > ends[one.port] == pytest.approx(ends[third.port], abs=60) and ends[other.port] - 4321 == pytest.approx(ends[one.port], abs=60)


@pytest.mark.parametrize("server", [False, True])
def test_who_comes_in_on_a_relay_that_names_none(monkeypatch, server):
    """...goes by their own as well, and is not sent back to where the others' is."""
    names_no_number(monkeypatch)
    room = Bench(monkeypatch, server=server, hosted=True)
    room.play = walks
    room.start()
    room.floor(1)
    new = room.newcomer()
    has_played(new, 98765)
    room.run(1)
    s = comes_in(room, new)
    screens(room, s + 2)
    room.check()
    for game in room.alive:
        goes_on_evenly(game)
    assert min(frame for when, frame, _ in all_of_it(new) if when.startswith("run ")) >= 98765


# ------------------------------------------------------------------------------------ one game's party is through a door before the others


#: The mod rolls at each step of a load, and puts a rock where that has come to once the floor is there. While it is played it rolls for one more place now and then. (Whoever comes into the
#: run has not been on the way there with the others, so with `onlyThere` it does without those.)
ROLLS = r"""
local before = alsoHas
alsoHas = function(set_callback, env)
    before(set_callback, env)
    local dice, came = env.math.random, {}
    set_callback(function() came[state.loading] = dice(20) end, ON.LOADING)
    set_callback(function() came[4] = dice(20) end, ON.PRE_LOAD_SCREEN)
    set_callback(function()
        came[3] = dice(20)
        for n = 1, 4 do
            if n == 3 or state.level_count > 0 and not onlyThere then spawn_entity(ENT_TYPE.ITEM_ROCK, 3 + came[n], 90 + n, 0) end
        end
    end, ON.LEVEL)
    set_callback(function() if state.time_level % 50 == 0 then spawn_entity(ENT_TYPE.ITEM_ROCK, 3 + dice(20), 95, 0) end end, ON.FRAME)
end
"""


def by_the_seed_alone(engine):
    """The real game builds a floor from its seed, however long the one before was played: in its daily challenge everybody gets the same ones. (This engine goes by all that it carries along,
    so that nothing of it is forgotten where a game is handed a whole run.)"""
    walks_in = "            state.shoppie_aggro = state.shoppie_aggro_next\n"
    for old, new in (('"money_shop_total", "time_total", "time_last_level", "world_start"', '"money_shop_total", "world_start"'),
                     (walks_in, walks_in + "            for c = 0, 9 do streams[c] = { seedA + c, seedB * (c + 1) } end\n")):
        assert engine.count(old) == 1
        engine = engine.replace(old, new)
    return engine


def one_door_is_elsewhere(monkeypatch, who, tiles, server=True, players=2, screen=3, **more):
    """The door of 1-1 is so many tiles nearer on one game (or further away), so its party is through it some frames earlier. All have the same inputs. Then everybody goes on to that
    screen. Returns the room, that game, and how many frames of 1-1 each had played."""
    monkeypatch.setattr(whole_game, "ENGINE", by_the_seed_alone(whole_game.ENGINE + ROLLS))
    room = Bench(monkeypatch, players=players, server=server, hosted=True, **more)
    # (Nobody takes gold or throws a bomb: whoever has some frames less there would have more or less of it. And everybody holds the button for the door, so that it goes by where that is.)
    room.play = lambda n, g: walks(n, g) & ~6 | (32 if g["state.screen"] == 12 else 0)
    room.start()
    room.floor(1)
    odd = room.sim if who == "the server's game" else room.players[who]
    odd.rt.execute(f"EXIT = EXIT - {tiles}")
    played = {}

    def all_are_through():
        for game in room.alive:
            if game.port not in played and game["state.screen"] == 13:
                played[game.port] = game["state.time_total"]
                game.rt.execute("EXIT = 22")
        return len(played) == len(room.alive)
    room.until(all_are_through, 60)
    others = {played[g.port] for g in room.alive if g is not odd}
    assert len(others) == 1 and (played[odd.port] < min(others) if tiles > 0 else played[odd.port] > min(others)), played
    if screen:
        screens(room, screen)
    return room, odd, played


def run_times(room):
    """The run's time as each game's floor began."""
    return {g.port: g["state.time_total"] - g["state.time_level"] for g in room.alive}


ODD_ONES = [(2, False, 0), (2, False, 1), (3, False, 0), (3, False, 2), (2, True, 0), (2, True, 1), (3, True, 1), (2, True, "the server's game")]


@pytest.mark.parametrize("players, server, who, tiles", [(*one, tiles) for one in ODD_ONES for tiles in (2, 9, -2) if tiles > 0 or one[-1] != "the server's game"]) # (for that one see below)
def test_one_games_party_is_through_a_door_before_the_others(monkeypatch, players, server, who, tiles):
    """The run's time was behind on that game for the rest of the run. What a mod rolls on the way to a floor and on it goes by that, so the next floor was another one there. In a room with the
    server's game all later ones were, too, or that game stepped out. Without it everybody had to load that floor again."""
    room, odd, played = one_door_is_elsewhere(monkeypatch, who, tiles, server, players, screen=5)
    assert {g.at[0] for g in room.alive} == {5} and len(room.alive) == players + server and all(g["Network.isInRun()"] for g in room.alive)
    assert len(set(run_times(room).values())) == 1, run_times(room)
    assert not [line for g in room.alive for line in g.lines if "DESYNC" in line or "SO IT GOES BACK" in line]
    room.check()
    assert room.same()
    # Whose time it is: that of whoever decides the door. The host's of two, that of the most, or the server's game's.
    whose = room.sim if server else room.players[1 if players == 3 and who == 0 else 0]
    right = played[whose.port]
    assert {total - frame for game in room.alive for floor, _, frame, _, total in what_came(game) if floor == "run 1, screen 3"} == {right + 1} # (one has passed as the floor has faded in)
    for game in room.alive:
        said = [line for line in game.lines if "the run's time is" in line]
        assert len(said) == (played[game.port] != right) and all(f"is {right} in this room, and was {played[game.port]} here" in line for line in said), said
        goes_on_evenly(game, back=played[game.port] > right)
    the_same_everywhere(room.alive, since=3)
    for game in room.alive: # (on 1-1 each had its own to the end)
        game.rt.execute("for n = #came, 1, -1 do if came[n]:find('screen 1|', 1, true) then table.remove(came, n) end end; furthest['run 1, screen 1'] = nil")
    every_so_often(room.alive)


def test_somebody_comes_in_at_that_very_door(monkeypatch):
    """...and has the run from a game whose time is put right there."""
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE + "\nonlyThere = true\n")
    room, odd, played = one_door_is_elsewhere(monkeypatch, 0, 3, server=False, players=3, screen=None)
    new = room.newcomer()
    s = comes_in(room, new)
    screens(room, s + 2)
    assert len(set(run_times(room).values())) == 1, run_times(room)
    assert not [line for g in room.alive for line in g.lines if "DESYNC" in line]
    room.check()
    assert room.same()
    the_same_everywhere(room.alive, since=s)


def test_the_servers_game_is_the_last_one_there(monkeypatch):
    """The players are through that door already, so nobody sends what it would need for its last frames there. It steps out, and comes back at a later floor with the players' time."""
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE + "\nonlyThere = true\n")
    room, _, played = one_door_is_elsewhere(monkeypatch, "the server's game", -2, screen=5)
    assert len([line for line in room.sim.lines if "stepped out of the run" in line]) == 1
    screens(room, room.alive[0].at[0] + 2)
    assert all(g["Network.isInRun()"] for g in room.alive) and room.sim in room.alive
    assert len(set(run_times(room).values())) == 1, run_times(room)
    room.check()
    assert room.same()
    the_same_everywhere(room.alive, 100, since=room.alive[0].at[0])


def test_a_relay_that_does_not_take_the_runs_time_is_not_told_it(monkeypatch):
    """One before 1.0.40 refuses a door with something in it that it does not know: everybody would stand there for 20 seconds. The floor behind it is another one on that game then, as before."""
    monkeypatch.setattr(whole_game.srv, "SERVER_VERSION", "1.0.39")
    engine = whole_game.ENGINE
    for server in (False, True):
        monkeypatch.setattr(whole_game, "ENGINE", engine)
        room, odd, _ = one_door_is_elsewhere(monkeypatch, 1, 2, server=server)
        doors = [p.msg for p in room.wire if p.kind in ("tready", "floor_go")]
        assert len(doors) > 3 and not [m for m in doors if "'tt'" in str(m)]
        assert len(set(run_times(room).values())) == (2 if server else 1), "without the server's game that floor is loaded again"
        room.check()


# ------------------------------------------------------------------------------------ when a mod asks


IN_PICTURES = r"""
alsoHas = function(set_callback, env)
    set_callback(function() env.get_frame() end, ON.GUIFRAME)
    readers[1] = function(what)
        local s, f = InputSync.position()
        if not Network.isInRun() or state.screen ~= SCREEN.LEVEL or state.loading ~= FADE.NONE or f == 0 then return end
        clocks[#clocks + 1] = string.format("run %d, screen %d, frame %d, %s|%d|%.6f", Network.inputEpoch, s, f, what, env.get_frame(), env.get_ms())
    end
end
"""


@pytest.mark.parametrize("server", [False, True])
def test_it_does_not_matter_when_a_mod_asks(monkeypatch, server):
    """One screen draws more pictures than the other, and the mod asks in each of them. What it was told in the middle of the next update was the number of the frame before or that of
    this one, by whether it had asked since. HDmod asks in both: for its music, and for the bubbles of its acid."""
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE + IN_PICTURES)
    room = Bench(monkeypatch, server=server, hosted=True)
    room.players[0].rt.execute("pictures = 0.4")
    room.players[1].rt.execute("pictures = 2.4")
    room.play = walks
    room.start()
    screens(room, 3)
    room.restart()
    screens(room, 1)
    room.run(1)
    checked(room, least=500)


AT_THE_END = r"""
ends = {}
alsoHas = function(set_callback, env)
    local before, after
    set_callback(function() before = env.get_frame() end, ON.PRE_UPDATE)
    set_callback(function() after = env.get_frame() end, ON.POST_UPDATE)
    set_callback(function()
        local _, f = InputSync.position()
        if Network.isInRun() and state.screen == SCREEN.LEVEL and state.loading == FADE.NONE and f > 1 then
            local n = env.get_frame()
            local what = string.format("%d, %d", n - before, n - after)
            ends[what] = (ends[what] or 0) + 1
        end
    end, ON.GAMEFRAME)
end
afterTick = nil
"""


@pytest.mark.parametrize("server", [False, True])
def test_what_it_is_told_as_an_update_ends(monkeypatch, server):
    """By itself a mod is told the number of that frame at ON.POST_UPDATE already, and the one of the frame before at ON.PRE_UPDATE. So what it puts off there by ten frames comes ten later."""
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE + AT_THE_END)
    room = Bench(monkeypatch, server=server, hosted=True, recording=False)
    room.play = walks
    room.start()
    screens(room, 3)
    room.run(1)
    room.check()
    for game in room.alive:
        ends = dict(game.rt.globals().ends.items())
        assert list(ends) == ["1, 0"] and ends["1, 0"] > 400, (game.port, ends)


SELDOM = r"""
seldom = {}
alsoHas = function(set_callback, env)
    -- (it asks at some moments only, and where that is goes by what the player does)
    set_callback(function() if asks then seldom[#seldom + 1] = env.get_frame() end end, ON.GUIFRAME)
    set_callback(function()
        local s, f = InputSync.position()
        if Network.isInRun() and state.screen == SCREEN.LEVEL and f % 60 == 50 then clocks[#clocks + 1] = string.format("run %d, screen %d, frame %d|%d|0", Network.inputEpoch, s, f, env.get_frame()) end
    end, ON.GAMEFRAME)
end
afterTick = nil
"""


def test_a_mod_that_asks_only_now_and_then(monkeypatch):
    """How far it was in the run before was taken from when it had last asked."""
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE + SELDOM)
    room = Bench(monkeypatch, server=False, hosted=True, recording=False)
    room.start()
    for _ in range(3):
        room.run(1.3)
        room.players[1].rt.execute("asks = true")
        room.run(0.2)
        room.players[1].rt.execute("asks = false")
        room.restart()
        room.run(3)
    room.check()
    the_same_everywhere(room.alive, 5)


# ------------------------------------------------------------------------------------ where ON.GAMEFRAME does not come


def test_a_machine_that_plays_two_updates_for_one_frame(monkeypatch):
    """The engine's own count moves by one for both, and so there is one ON.GAMEFRAME. The mod's went on there alone, so that every second frame had the number of the one before it."""
    room = Bench(monkeypatch, server=False, hosted=True)
    slow, step = room.players[1], room.step

    def at_half_the_pace():
        twice = False
        if slow.frozen_until <= room.ms + FRAME:
            twice = room.steps % 2 == 1
            slow.frozen_until = slow.frozen_until if twice else room.ms + FRAME + 0.5
        step()
        if twice and slow["busyMs"] <= 0:
            slow.rt.execute("state.player_inputs.player_slots[1].buttons_gameplay = pad; update_state()")
    room.step = at_half_the_pace
    room.play = walks
    room.start()
    screens(room, 3)
    room.restart()
    screens(room, 1)
    room.run(1)
    room.check()
    assert slow["nested"] > 300
    the_same_everywhere(room.alive)
    for game in room.alive:
        goes_on_evenly(game)


SCENE = r"""
local wasReading, played = afterTick, 0
afterTick = function()
    if state.screen == SCREEN.LEVEL and state.loading == FADE.NONE then
        played = played + 1
        if timeStands and state.pause == 4 then state.time_level, state.time_total = state.time_level - 1, state.time_total - 1 end
        state.pause = played > 60 and played <= 160 and 4 or 0
    else
        played = 0
    end
    wasReading()
end
"""


@pytest.mark.parametrize("server", [False, True])
def test_a_scene_of_the_game(monkeypatch, server):
    """A boss's: the world goes on, and there is no ON.GAMEFRAME. Overlunky's documents say that the run's time stands (PAUSE.CUTSCENE), and so do both of the mod's, on every game
    alike. Nor do they jump as it is over."""
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE + SCENE + "timeStands = true\n")
    room = Bench(monkeypatch, server=server, hosted=True)
    has_played(room.players[1])
    room.run(1)
    room.start()
    room.run(4)
    for game in room.alive:
        there = collections.defaultdict(set)
        for when, frame, _ in all_of_it(game):
            if when.startswith("run 1, screen 1, frame ") and when.endswith(", POST_UPDATE"):
                there[int(when.split("frame ")[1].split(",")[0])].add(frame)
        assert len({frame for f, frames in there.items() if 70 <= f <= 150 for frame in frames}) == 1 and len(there) > 200
        assert not any(when.endswith("FRAME") for when, _, _ in all_of_it(game) if when.startswith("run 1, screen 1, frame ") and 70 <= int(when.split("frame ")[1].split(",")[0]) <= 150)
    checked(room, least=700)


@pytest.mark.parametrize("server", [False, True])
def test_no_gameframe_while_the_time_goes_on(monkeypatch, server):
    """Both of the mod's stood until that was over, and then `get_ms()` jumped by all of it at once."""
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE + SCENE)
    room = Bench(monkeypatch, server=server, hosted=True)
    has_played(room.players[1])
    room.run(1)
    room.start()
    room.run(4)
    for game in room.alive:
        there = {int(when.split("frame ")[1].split(",")[0]): frame for when, frame, _ in all_of_it(game) if when.startswith("run 1, screen 1, frame ") and when.endswith(", FRAME")}
        assert len(there) > 200 and {b - a for a, b in zip(list(there.values()), list(there.values())[1:])} == {1}
        assert not any("GAMEFRAME" in when for when, _, _ in all_of_it(game) if when.startswith("run 1, screen 1, frame 1") and 110 < int(when.split("frame ")[1].split(",")[0]) < 150)
    checked(room, least=700)


TWO_OF_THEM = r"""
alsoHas = function(set_callback, env)
    reader(env, set_callback)
    local other = setmetatable({ set_callback = _G.set_callback, clear_callback = _G.clear_callback }, { __index = _G })
    Determinism.install(other, { active = function() return Network.isInRun() end, packDir = "another.mod" })
    reader(other, other.set_callback)
end
"""


def test_all_hosted_mods_have_the_same_one(monkeypatch):
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE + TWO_OF_THEM)
    room = Bench(monkeypatch, server=False, hosted=True)
    has_played(room.players[1])
    room.run(1)
    room.play = walks
    room.start()
    screens(room, 3)
    room.restart()
    screens(room, 1)
    room.run(1)
    assert room.players[0]["#readers"] == 2
    for game in room.players:
        assert all(len(frames) == 1 for frames in by_moment(game).values())
    checked(room)


# ------------------------------------------------------------------------------------ random evenings


#: The same in few words, because an evening is long: what the mod is told in every frame of a floor and at each step of a load that leads to one. The way to the camp or to the
#: death screen is each game's own.
KEEPS = r"""
saidAt, notEven = {}, {}
alsoHas = function(set_callback, env)
    intervals(set_callback, env)
    local was
    local FLOORS = { [SCREEN.LEVEL] = true, [SCREEN.TRANSITION] = true }
    local function reads(what)
        local n, ms, s, f = env.get_frame(), env.get_ms(), InputSync.position()
        -- (a machine that plays two updates at once has a GAMEFRAME for one of them only)
        if was ~= nil and (n < was[1] or ms < was[2] - 0.001 or ms - was[2] > 3.001 * 1000 / 60) then
            notEven[#notEven + 1] = string.format("%d, %.0f ms, and then %d, %.0f ms at %s, screen %d", was[1], was[2], n, ms, what, state.screen)
        end
        was = { n, ms }
        if not Network.isInRun() or not (EventSync.warpIsUnderWay() or EventSync.hasGotThere()) then return end
        local when
        if what ~= "GAMEFRAME" then
            when = FLOORS[state.screen_next] and string.format("run %d, screen %d, %d to %d at %d, %s", Network.inputEpoch, s, state.screen, state.screen_next, state.loading, what)
        elseif state.loading == FADE.NONE and f > 0 and FLOORS[state.screen] then
            when = string.format("run %d, screen %d, frame %d", Network.inputEpoch, s, f)
        end
        if when and saidAt[when] ~= n then saidAt[when] = saidAt[when] == nil and n or saidAt[when] .. " and " .. n end
    end
    for _, event in ipairs({ "RESET", "LOADING", "PRE_LOAD_SCREEN", "PRE_LEVEL_GENERATION", "POST_LEVEL_GENERATION", "START", "LEVEL", "SCREEN", "GAMEFRAME" }) do
        set_callback(function() reads(event) end, ON[event])
    end
end
"""


def on_the_way_from(when, one, other):
    """How many frames more of the last floor the one of these two has played, if this moment is on the way out of it: from its end to the next door. There that is put right."""
    run, screen, where = when.split(", ", 2)
    for floor in (int(screen.split()[1]), int(screen.split()[1]) - 1):
        ends = [game.rt.globals().furthest[f"{run}, screen {floor}"] for game in (one, other)]
        if None not in ends:
            return 0 if screen == f"screen {floor}" and where.startswith("frame ") else ends[0] - ends[1]
    return 0


def an_evening(monkeypatch, more_of, number, slow):
    """Returns how many moments there were on the way out of a floor that one game had left at another frame than the other."""
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE + KEEPS)
    monkeypatch.setattr(evenings, "Bench", lambda patch, players, server: Bench(patch, players=players, server=server, hosted=True))
    games, begins = [], whole_game.Game.__init__
    monkeypatch.setattr(whole_game.Game, "__init__", lambda self, *args, **more: (begins(self, *args, **more), games.append(self))[0])
    why, one = evenings.play(number, slow=slow, more_of=more_of)
    assert why is None, "\n".join([why, *(one.notes if one is not None else [])])
    first, common, apart, on_the_way = {}, 0, [], 0
    for game in games:
        for when, n in game.rt.globals().saidAt.items():
            other, there = first.setdefault(when, (game, n))
            common += other is not game
            if there != n:
                as_it_is = [type(one) for one in (there, n)] == [int, int] and there - n == on_the_way_from(when, other, game)
                on_the_way += as_it_is
                apart += [] if as_it_is else [(when, (other.port, there), (game.port, n))]
    assert common > 200 and not apart, (len(apart), "of", common, sorted(apart)[:4])
    assert not [(game.port, *game.rt.globals().notEven.values()) for game in games if game["#notEven"] > 0]
    # (a machine that plays two updates each time round its loop has one GAMEFRAME for both, and the engine's count of frames moves by one. The mod has only half of all this there by itself, too)
    every_so_often([game for game in games if getattr(game, "machine", None) != evenings.HALF])
    return on_the_way


# (In the last one a floor comes out otherwise on one game, and its party is through it 30 frames before the others.)
@pytest.mark.parametrize("more_of, number, slow", [(None, 3, False), (None, 5, False), (None, 6, True), ("comings", 1, False), ("restarts", 1, False), ("server", 1, False), ("troubles", 1, False),
                                                   (None, 68157, True)])
def test_random_evenings(monkeypatch, more_of, number, slow):
    """People press, leave, crash and come back at any moment (tests/evenings.py). Whatever happens, no two games of a run are told another number at the same moment, and what
    comes every so many frames comes at the same ones. But for the way out of a floor that one has left at another frame."""
    assert (an_evening(monkeypatch, more_of, number, slow) > 0) == (number == 68157)
