"""ON.FRAME of a hosted mod runs when the game would run it (dev138): on floors only, and once for each frame that moves the floor's time, the first one too.

The owner's report of 28 December 2026, HDmod in a room, on the screen after 4-2: `idol.lua:251: sol: cannot set (new_index) into this object`. HDmod has its idol's
trap at ON.FRAME, and looks there if the idol still lies where it was. The game runs ON.FRAME on floors and nowhere else. Until dev137 a hosted one ran as ON.GAMEFRAME,
which is also for the camp, the screen between two floors, the death screen and the arena. There the idol's number belongs to something else, so the trap went off, and
what it then took for its walls were none.

The same move had lost a call: as a floor begins the game runs ON.FRAME together with ON.LEVEL, with `state.time_level` at 1, and ON.GAMEFRAME only once the screen has
faded in, at 2. A mod that sets something up at 1 never did.

Here a mod runs in a game that goes through a script's callbacks as Overlunky does (tests/update_engine.py), once hosted and once by itself, and must hear the same.

Run:  python -m pytest tests/test_frame_on_floors.py -q
"""

from __future__ import annotations

import pytest

import whole_game
from player_rooms import Bench
from update_engine import ORDERS, any_mod, by_update, errors, game, heard, says, tour, way_out_last

#: How a mod is hosted, and in which order the engine goes through our callbacks. (Alone each of them runs when the engine comes to it.)
HOSTED = [("alone", "as registered"), *(("in a room", order) for order in ORDERS)]
BOTH = says("frame", "FRAME") + says("gameframe", "GAMEFRAME")


@pytest.mark.parametrize("how, order", HOSTED)
def test_it_runs_on_floors_only(how, order):
    lines = tour(how, BOTH, order)
    assert {screen for _, who, _, screen, *_ in lines if who == "frame"} == {12}
    assert {screen for _, who, _, screen, *_ in lines if who == "gameframe"} == {11, 12, 13, 14, 26}


@pytest.mark.parametrize("how, order", HOSTED)
def test_it_runs_once_for_every_frame_of_a_floor_the_first_one_too(how, order):
    """Not on the frames that the gate holds, and not while the game is paused."""
    rt = game(how, BOTH, order)
    rt.execute("""
        go(SCREEN.CAMP); updates(4)
        go(SCREEN.LEVEL, 0); updates(4); pauses(3); updates(2)
        go(SCREEN.TRANSITION); updates(3)
        go(SCREEN.LEVEL, 1); updates(3)
        go(SCREEN.LEVEL, 2, 0); updates(3)
    """)
    assert [at for _, who, _, _, at, _ in heard(rt) if who == "frame"] == [*range(1, 9), *range(1, 5), *range(0, 4)]
    assert errors(rt) == []


MODS = {
    "one that sets something up as a floor begins": """
        local ready = false
        set_callback(function() ready = false; hears("a floor") end, ON.LEVEL)
        set_callback(function() if state.time_level == 1 then ready = true end; hears(ready and "ready" or "not ready") end, ON.FRAME)
        set_callback(function() hears(ready and "ready, too" or "not ready yet") end, ON.LEVEL)
    """,
    "one that has it the other way round": """
        local ready = false
        set_callback(function() if state.time_level == 1 then ready = true end; hears(ready and "ready" or "not ready") end, ON.FRAME)
        set_callback(function() ready = false; hears("a floor") end, ON.LEVEL)
    """,
    "one that is done after the first": """
        set_callback(function() hears("once"); clear_callback() end, ON.FRAME)
        set_callback(function() hears("each") end, ON.FRAME)
    """,
    "one that is done after the first, by its number": """
        local id
        id = set_callback(function() hears("once"); clear_callback(id) end, ON.FRAME)
        set_callback(function() hears("each") end, ON.FRAME)
    """,
    "one that is done in the middle of a floor": """
        set_callback(function() hears("until 4"); if state.time_level == 4 then clear_callback() end end, ON.FRAME)
        set_callback(function() hears("each") end, ON.FRAME)
    """,
    "one that is taken away just before": """
        local id
        set_callback(function() hears("a floor"); if id then clear_callback(id) end end, ON.LEVEL)
        id = set_callback(function() hears("never") end, ON.FRAME)
    """,
    "one that is put there for each floor": """
        local id
        set_callback(function()
            if id ~= nil then clear_callback(id) end
            local floor = state.time_total
            id = set_callback(function() hears("of the floor at " .. floor) end, ON.FRAME)
        end, ON.LEVEL)
    """,
    "one that is put there on the way": """
        local id
        set_callback(function()
            if state.loading ~= 2 then return end
            if id ~= nil then clear_callback(id) end
            id = set_callback(function() hears("from the way") end, ON.FRAME)
        end, ON.LOADING)
    """,
    "one that can be called and is no function": """
        set_callback(setmetatable({}, { __call = function() hears("called") end }), ON.FRAME)
    """,
}


@pytest.mark.parametrize("how, order", HOSTED)
@pytest.mark.parametrize("which", MODS)
def test_it_is_as_without_us(which, how, order):
    alone, hosted = tour("by itself", MODS[which]), tour(how, MODS[which], order)
    assert alone, "this one hears nothing"
    assert by_update(hosted) == (way_out_last(alone) if how == "in a room" else by_update(alone))


@pytest.mark.parametrize("how, order", HOSTED)
@pytest.mark.parametrize("first", range(0, 80, 20))
def test_any_mod_hears_what_it_would_without_us(first, how, order):
    """Random ones that have nothing but these. (With all that a mod can have: tests/test_end_of_an_update.py.)"""
    for seed in range(first, first + 20):
        mod = any_mod(seed, events=["FRAME", "FRAME", "FRAME", "LEVEL", "GAMEFRAME"])
        assert by_update(tour(how, mod, order)) == by_update(tour("by itself", mod)), (seed, mod)


SETTLES = """
    wet = { [3] = true }
    function is_liquid_at(x, y) return wet[x] == true end
    function get_bounds() return 0.5, 20.5, 10.5, 0.5 end
    set_callback(function() if settles ~= nil then settles() end end, ON.POST_LOAD_SCREEN)
"""


@pytest.mark.parametrize("order", ORDERS)
def test_the_first_of_a_floor_goes_by_what_is_the_same_on_every_game(order):
    """A mod decorates a floor in it as at ON.LEVEL. So there it is told of the water as that was generated, its rolls come from the floor alone, and what comes after it doesn't see that
    anybody has drawn. The frames after that go by the game as it is."""
    games = []
    for flows, stream in [(3, 7), (5, 99)]: # the water has settled otherwise on the second one, and something has drawn there
        rt = game("in a room", """
            drawn = {}
            POSTTILE_STARTBOOL = false -- (it builds its own floors)
            set_callback(function() drawn[#drawn + 1] = { wet = is_liquid_at(3, 3), roll = prng:random() } end, ON.FRAME)
        """, order, SETTLES)
        rt.execute(f"control.detectAdapters(); go(SCREEN.CAMP); updates(2); settles = function() wet, streams = {{ [{flows}] = true }}, {stream} end; go(SCREEN.LEVEL, 0)")
        assert rt.eval("streams") == stream
        rt.execute("updates(1)")
        assert rt.eval("streams") != stream
        games.append([(one["wet"], one["roll"]) for one in rt.eval("env.drawn").values()])
    assert [len(one) for one in games] == [2, 2]
    (first, second), (first_there, second_there) = games
    assert first == first_there and first[0] is True
    assert second[0] is True and second_there[0] is False and second[1] != second_there[1]


@pytest.mark.parametrize("how, order", HOSTED)
def test_an_error_in_the_first_is_the_mods_and_no_more(how, order):
    """The next one runs all the same, and this one again on the next frame."""
    rt = game(how, says("breaks", "FRAME", "if state.time_level == 1 then error('of its own') end") + says("goes on", "FRAME"), order)
    rt.execute("go(SCREEN.LEVEL); updates(1)")
    assert [(who, at) for _, who, _, _, at, _ in heard(rt)] == [(who, at) for at in (1, 2) for who in ("breaks", "goes on")]
    assert ["of its own" in line for line in errors(rt)] == [True]


@pytest.mark.parametrize("how", ["alone", "in a room"])
@pytest.mark.parametrize("event", ["FRAME", "LEVEL", "GAMEFRAME", "GUIFRAME"])
def test_the_mod_gets_one_number_for_each(how, event):
    """`ids[#ids + 1], n = set_callback(...), n + 1` counts on that. And it can take it away by that number."""
    rt = game(how, f"""
        many = select('#', set_callback(function() end, ON.{event}))
        id = {says("one", event)}
        {says("the other", event)}
    """)
    assert rt.eval("env.many") == 1 and isinstance(rt.eval("env.id"), int)
    rt.execute("env.clear_callback(env.id); go(SCREEN.LEVEL); updates(2)")
    assert {who for _, who, *_ in heard(rt)} == {"the other"}


# ------------------------------------------------------------------------- with what there is around it


def test_a_rollback_brings_it_back():
    """One that the mod clears on a frame that is played again is there again, for that frame and as the next floor begins."""
    rt = game("in a room", "id = " + says("frame", "FRAME"), registry=False)
    rt.execute("""
        go(SCREEN.LEVEL); updates(1)
        kept = Determinism.orderedCapture()
        gone = {}
        local clear = clear_callback
        clear_callback = function(id) gone[#gone + 1] = id end -- (the engine keeps it as long as there is a way back)
        env.clear_callback(env.id)
        heard = {}
        updates(2)
    """)
    assert heard(rt) == [] and list(rt.globals().gone.values()) == [rt.eval("env.id")]
    rt.execute("Determinism.orderedRestore(kept); updates(2); go(SCREEN.TRANSITION); updates(2); go(SCREEN.LEVEL); updates(1)")
    assert [at for *_, at, _ in heard(rt)] == [5, 6, 1, 2]


@pytest.mark.parametrize("home", [False, True])
def test_a_replay_runs_it_on_every_frame_that_it_plays(home):
    """The first is the one it went back to, whose end was still to come when it was kept. What the game goes by there is in its save, and ours is kept with it: a frame in which the world
    stands is none, the second time either. `home`: a drill puts the game back to where it was after that, and the rest of that update is the game's own."""
    rt = game("in a room", says("frame", "FRAME") + says("each", "GAMEFRAME"), ours="""
        Rollback = { resimulating = false }
        local function save() return { save_state(), Determinism.notedCapture() } end
        local function load(kept)
            load_state(kept[1]); Determinism.notedRestore(kept[2])
        end
        local function endOfIt() Determinism.replayPass("GAMEFRAME"); Determinism.replayed() end
        Determinism.tail(ON.POST_UPDATE, "replays", function()
            if Rollback.resimulating then return end
            if keeps then keeps, kept = false, save() end
            if not goesBack then return end
            goesBack = false
            Rollback.resimulating = true
            local now = save()
            load(kept)
            endOfIt()
            for _, plays in ipairs(again) do nested = plays; update_state(); Determinism.replayPass("POST_UPDATE"); endOfIt() end
            if home then load(now) end
            Rollback.resimulating = false
        end)
    """)
    rt.globals().home = home
    rt.execute("""
        local function moves() state.time_level = state.time_level + 1 end
        local function stands() end
        again = { moves, stands, moves }
        go(SCREEN.LEVEL); updates(1)
        heard = {}
        update(moves); keeps = true; update(stands)
        for i, plays in ipairs(again) do goesBack = i == 3; update(plays) end
        update(moves)
    """)
    kept, first, last, after = [("each", 3)], [("frame", 4), ("each", 4), ("each", 4)], [("frame", 5), ("each", 5)], [("frame", 6), ("each", 6)]
    replay = kept + first + last
    assert [(who, at) for _, who, _, _, at, _ in heard(rt)] == [("frame", 3), ("each", 3)] + kept + first + replay + (last if home else []) + after


@pytest.mark.parametrize("how", ["alone", "in a room"])
def test_an_engine_that_names_no_screens(how):
    """(As those of some tests do.) Then it runs when that engine has it, and in a replay."""
    rt = game(how, says("frame", "FRAME"), ours="SCREEN = nil")
    rt.execute("go(ON.LEVEL); updates(3); heard[#heard + 1] = '0|a replay'; Determinism.replayPass('GAMEFRAME')")
    assert [line[4] if len(line) > 2 else line[1] for line in heard(rt)] == [1, 2, 3, 4, "a replay", 4]
    assert errors(rt) == []


# ----------------------------------------------------------------------------------- a trap in a room


# As HDmod has it: it knows its idol and its walls by their numbers, and looks at every ON.FRAME if the idol still lies there. The numbers begin anew with each
# screen, as in the real game, so between two floors they belong to other things. What is no wall has nothing that such a trap could set.
TRAP = r"""
idol, walls, wentOff, begun = -1, {}, {}, 0
set_callback(function() state.next_entity_uid = 0 end, ON.PRE_LOAD_SCREEN)
set_callback(function() for i = 1, 40 do spawn_entity(ENT_TYPE.BG_LEVEL_BACKWALL, i, 90) end end, ON.TRANSITION)
alsoHas = function(set_callback)
    set_callback(function()
        walls = { spawn_entity(ENT_TYPE.ACTIVEFLOOR_SLIDINGWALL, 9, 100), spawn_entity(ENT_TYPE.ACTIVEFLOOR_SLIDINGWALL, 12, 100) }
        idol = spawn_entity(ENT_TYPE.ITEM_IDOL, 10, 100)
        armed = true
    end, ON.POST_LEVEL_GENERATION)
    set_callback(function()
        if state.time_level == 1 then begun = begun + 1 end
        if not armed or get_position(idol) == 10 then return end
        armed = false
        wentOff[#wentOff + 1] = string.format("on screen %d at %d", state.screen, state.time_level)
        for _, uid in ipairs(walls) do
            local wall = get_entity(uid)
            if wall ~= nil then
                if wall.type.id ~= ENT_TYPE.ACTIVEFLOOR_SLIDINGWALL then error("sol: cannot set (new_index) into this object") end
                wall.state = 0
            end
        end
    end, ON.FRAME)
end
EXIT = 6
afterTick = function() -- somebody takes the idol of the third floor
    if state.screen == SCREEN.LEVEL and state.level == 3 and state.time_level == 20 then get_entity(idol).x = 11 end
end
"""


@pytest.mark.parametrize("server", [False, True])
def test_a_trap_goes_off_when_somebody_takes_the_idol_and_at_no_other_time(monkeypatch, server):
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE + TRAP)
    room = Bench(monkeypatch, server=server, hosted=True, recording=False)

    def play(n, game):
        screen, (_, f) = game["state.screen"], game.at
        if screen == 13:
            return 1 if f > 5 else 0
        if screen != 12 or f < 30:
            return 0
        return 512 | (32 if game[f"players[{n}] ~= nil and players[{n}].x or 0"] >= 6 else 0)

    room.play = play
    room.start()
    room.until(lambda: all(g["state.level"] == 4 and g["state.time_level"] > 5 for g in room.alive), 90)
    for g in room.alive:
        assert g.errors == []
        assert list(g["wentOff"].values()) == ["on screen 12 at 20"]
        assert g["begun"] == 4
    room.check()
    room.until(lambda: all(g["state.screen"] == 13 for g in room.alive), 60)
    room.run(1)
    assert [list(g["wentOff"].values()) for g in room.alive] == [["on screen 12 at 20"]] * len(room.alive)
