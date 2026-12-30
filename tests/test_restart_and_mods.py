"""What a hosted mod hears of Instant Restart (dev136). Many begin their run anew at ON.RESET, which the game's flag for a restart sets off. One
player's press that the others do not go along with was heard by the mods of that game, so their run was another one from then on. And of a run
that did begin again, only the mods of those who had pressed it heard."""

from __future__ import annotations

import pytest

import whole_game
from player_rooms import OTHER_FLOOR, Bench, bend_all, stands
from test_player_comes_back import AT_THE_DOOR
from test_restart_at_a_door import PRESS, to_the_door
from test_restart_at_the_end import about_to_die
from whole_game import Game, walk

HOW = {"in an update": f"afterTick = function() afterTick = nil; {PRESS} end",  # (the game makes it, and tells the scripts right after that update)
       "between two": PRESS,
       "after one": f"anotherScript = function() anotherScript = nil; {PRESS} end",  # (some script does)
       "twice": f"""local first; first = function() afterTick = function()  -- (and the way there alone begins once more, without the flag)
           afterTick = nil; {PRESS[PRESS.index("state.world_next"):]} end; {PRESS} end; afterTick = first"""}
rooms = pytest.mark.parametrize("server", [False, True], ids=["players' room", "with the server's game"])
# how long the fade before a warp of our own is. Nobody knows that of the real game, and Overlunky sets none
fades = pytest.mark.parametrize("fade", [8, 0], ids=["with a fade", "at once"])
ONE_STEP = "in one step"  # (and in case that there is no update between the fade and the load)
all_fades = pytest.mark.parametrize("fade", [8, 0, ONE_STEP], ids=["with a fade", "at once", ONE_STEP])
OTHER_WAY = "backwards = true"  # (Overlunky's hash map has them in another order)
orders = pytest.mark.parametrize("order", ["", OTHER_WAY], ids=["one order", "the other order"])


def fades_out(monkeypatch, fade):
    monkeypatch.setattr(Game, "FADE", 0 if fade == ONE_STEP else fade)
    monkeypatch.setattr(Game, "AT_ONCE", fade == ONE_STEP)


def heard(room, what="#resets"):
    """How often each game's mod has been told to begin its run, has seen the flag for that, or has been told of a load."""
    return [g[what] for g in room.alive]


def everything_heard(room):
    return [heard(room, what) for what in ("#resets", "sawIt", "loadings")]


def in_one_run(room):
    assert len({g["modRun"] for g in room.alive}) == 1, [g["modRun"] for g in room.alive]
    assert room.same()


def same_dice(room):
    assert len({g["rolled[#rolled]"] for g in room.alive}) == 1, [g["rolled[#rolled]"] for g in room.alive]


def a_new_run(room, epoch):
    """Everybody plays on the first floor of another run than that one."""
    room.until(lambda: room.room.input_epoch != epoch and all(
        g["Network.inputEpoch"] == room.room.input_epoch and g["state.screen"] == 12 and g.at[0] == 1 and g.at[1] > 0 for g in room.alive), 15)


def on_a_floor(monkeypatch, server=False, hosted=True):
    room = Bench(monkeypatch, server=server, hosted=hosted)
    room.play = stands
    room.start()
    room.floor(1)
    room.run(4)
    return room


def the_run_goes_on(room, floors=2):
    room.play = walk
    screen = max(g.at[0] for g in room.alive)
    for _ in range(floors):
        screen += 2 if room.alive[0]["state.screen"] == 12 else 1
        room.floor(screen)
        in_one_run(room)
    room.check()


@rooms
@pytest.mark.parametrize("who", [0, 1])
@pytest.mark.parametrize("how", HOW)
@orders
def test_nobody_goes_along_on_a_floor(monkeypatch, server, who, how, order):
    room = on_a_floor(monkeypatch, server)
    for g in room.alive:
        g.rt.execute(order)
    before, epoch = everything_heard(room), room.room.input_epoch
    room.players[who].rt.execute(HOW[how])
    room.run(2)
    assert everything_heard(room) == before
    assert any("restart vote CAST" in line for line in room.players[who].lines) and room.room.input_epoch == epoch
    in_one_run(room)
    the_run_goes_on(room)


@rooms
@pytest.mark.parametrize("who", [0, 1])
@pytest.mark.parametrize("how", ["in an update", "between two", "after one"])  # ("twice" is the door's own way there, for all that is known)
def test_nobody_goes_along_on_a_transition(monkeypatch, server, who, how):
    room = to_the_door(monkeypatch, server, hosted=True)
    before = everything_heard(room)
    room.players[who].rt.execute(HOW[how])
    room.run(2)
    assert everything_heard(room) == before
    the_run_goes_on(room)


# A hosted mod presses it by itself (`presses`: at which event), or goes to where a run begins without the game's flag (`itsWay`).
BY_ITSELF = """alsoHas = function(set_callback)
    for _, name in ipairs({ "PRE_UPDATE", "POST_UPDATE", "GUIFRAME", "GAMEFRAME" }) do
        set_callback(function()
            if presses == name then presses = nil; %s end
            if itsWay == name then itsWay = nil; %s end
        end, ON[name])
    end
end
""" % (PRESS, PRESS[PRESS.index("state.world_next"):])


@rooms
@pytest.mark.parametrize("who", [0, 1])
@pytest.mark.parametrize("at", ["PRE_UPDATE", "POST_UPDATE", "GUIFRAME", "GAMEFRAME"])
@pytest.mark.parametrize("what", ["presses", "itsWay"])
def test_a_mod_does_it_by_itself(monkeypatch, server, who, at, what):
    """It has a button of its own for that. Or it has seen the game's, and a moment later it takes them there. That way is a restart's as well, and not one
    that this game was on before. (In PRE_UPDATE: the world of that game stood still for one frame, and was behind the others' from then on.)"""
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE + BY_ITSELF)
    room = on_a_floor(monkeypatch, server)
    before, epoch, one = everything_heard(room), room.room.input_epoch, room.players[who]
    if what == "itsWay":
        one.rt.execute(HOW["in an update"])
        room.run(0.1)
    one.rt.execute(f"{what} = '{at}'")
    room.run(2)
    assert one[what] is None and everything_heard(room) == before and room.room.input_epoch == epoch
    assert any("restart vote CAST" in line for line in one.lines)
    in_one_run(room)
    the_run_goes_on(room)


@pytest.mark.parametrize("who", [0, 1])
@pytest.mark.parametrize("at", ["POST_UPDATE", "GAMEFRAME"])
@pytest.mark.parametrize("first", ["LOADING", "RESET"])
def test_and_the_game_comes_to_that_one_first(monkeypatch, who, at, first):
    """The same where the engine has the callbacks for that event before all others. It comes to them because of the mod's own press, and that has been taken back by the time that they have
    their turn. (Before dev138 was given out they heard of a load that there was none of.)"""
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE + BY_ITSELF)
    room = on_a_floor(monkeypatch)
    for g in room.alive:
        g.rt.execute(f"leads = ON.{first}")
    before, epoch, one = everything_heard(room), room.room.input_epoch, room.players[who]
    one.rt.execute(f"presses = '{at}'")
    room.run(2)
    assert one["presses"] is None and everything_heard(room) == before and room.room.input_epoch == epoch
    in_one_run(room)
    the_run_goes_on(room)


def test_nothing_is_taken_back_again_in_a_replay(monkeypatch):
    """(And whatever is replayed is on its own way. When a game that was late catches up it is no replay: Rollback.forwarding.)"""
    room = on_a_floor(monkeypatch)
    g = room.players[0]
    g.rt.execute(f"{PRESS}; Rollback.resimulating = true")
    for event in ("POST_UPDATE", "RESET", "LOADING"):
        assert g[f"EventSync.hidePress(ON.{event})"] is None and g["state.quest_flags"] == 1 and g["state.loading"] == 1
    g.rt.execute("Rollback.forwarding = true")
    assert g["EventSync.hidePress(ON.RESET)"] is False and g["state.quest_flags"] == 0 and g["state.loading"] == 0
    g.rt.execute("Rollback.resimulating, Rollback.forwarding = false, false")
    the_run_goes_on(room)


@rooms
@all_fades
@pytest.mark.parametrize("how", HOW)
@pytest.mark.parametrize("where", ["a floor", "a transition"])
def test_everybody_goes_along(monkeypatch, server, how, where, fade):
    """The mods of all games are told once, and as the new run begins: the server's game has nobody who presses."""
    fades_out(monkeypatch, fade)
    room = on_a_floor(monkeypatch, server) if where == "a floor" else to_the_door(monkeypatch, server, hosted=True)
    before, epoch = heard(room), room.room.input_epoch
    for p in room.players:
        assert heard(room) == before
        p.rt.execute(HOW[how])
        room.run(0.2)
    a_new_run(room, epoch)
    assert heard(room) == [n + 1 for n in before]
    same_dice(room)
    assert [(g["state.world"], g["state.level"], g["modRun"]) for g in room.alive] == [(1, 1, 1)] * len(room.alive)
    in_one_run(room)
    the_run_goes_on(room)


@rooms
@all_fades
@pytest.mark.parametrize("who", [0, 1])
@pytest.mark.parametrize("how", HOW)
def test_from_the_death_screen(monkeypatch, server, who, how, fade):
    """Whoever presses it there has been told at once. The others are told with the start, and so are they."""
    fades_out(monkeypatch, fade)
    room = about_to_die(monkeypatch, server=server, hosted=True)
    room.over = True
    room.until(lambda: not room.room.started and all(g["state.screen"] == 14 and g["state.loading"] == 0 for g in room.alive), 15)
    room.run(1)
    room.over, before, epoch = False, heard(room), room.room.input_epoch
    presser = room.players[who]
    presser.rt.execute(HOW[how])
    a_new_run(room, epoch)
    assert heard(room) == [n + 1 + (g is presser and how != "between two") for g, n in zip(room.alive, before)]
    same_dice(room)
    in_one_run(room)
    the_run_goes_on(room)


@rooms
@all_fades
@orders
@pytest.mark.parametrize("since", ["the camp", "a floor", "the death screen"])
def test_the_flag_is_up_as_alone(monkeypatch, server, fade, order, since):
    """The mods hear of a load as the screen begins to fade out and once more right before it, and alone the flag is up both times."""
    fades_out(monkeypatch, fade)
    if since == "the camp":
        room = Bench(monkeypatch, server=server, hosted=True)
        room.play = stands
    elif since == "a floor":
        room = on_a_floor(monkeypatch, server)
    else:
        room = about_to_die(monkeypatch, server=server, hosted=True)
        room.over = True
        room.until(lambda: not room.room.started and all(g["state.screen"] == 14 and g["state.loading"] == 0 for g in room.alive), 15)
        room.over = False
    for g in room.alive:
        g.rt.execute("told = {}; " + order)
    epoch, once = room.room.input_epoch, "1:1" if fade == ONE_STEP else "1:1 2:1"
    if since == "the camp":
        room.start()
        room.until(lambda: room.room.started, 15)
    elif since == "a floor":
        everybody_presses(room)
    else:
        everybody_presses(room, room.players[:1])
    a_new_run(room, epoch)
    for g in room.alive:  # (on the death screen a press is taken back a moment later. Whoever has made it has heard of that one as well)
        assert g["table.concat(told, ' ')"] == ("1:1 " if since == "the death screen" and g is room.players[0] else "") + once
    in_one_run(room)


@rooms
@all_fades
def test_from_the_camp(monkeypatch, server, fade):
    """There the game's own flag is up for it, and nobody hears of it twice."""
    fades_out(monkeypatch, fade)
    room = Bench(monkeypatch, server=server, hosted=True)
    before, epoch = heard(room), room.room.input_epoch
    room.play = stands
    room.start()
    a_new_run(room, epoch)
    assert heard(room) == [n + 1 for n in before]
    same_dice(room)
    in_one_run(room)
    the_run_goes_on(room)


def everybody_presses(room, players=None, how="in an update"):
    for n, p in enumerate(players or room.players):
        room.run(0.2 if n else 0)
        p.rt.execute(HOW[how])


def where(room, players=None):
    return {(g["state.screen"], g["state.world"], g["state.level"]) for g in players or room.alive}


ELSEWHERE = "elsewhere = { 3, 4, 2, SCREEN.%s }"


@rooms
@fades
@orders
@pytest.mark.parametrize("screen", ["LEVEL", "TRANSITION"])
def test_a_mod_with_another_place_in_mind(monkeypatch, server, fade, order, screen):
    """Where a run begins again is the room's to say. Until dev135 no mod had a say in it at ON.RESET either."""
    fades_out(monkeypatch, fade)
    room = on_a_floor(monkeypatch, server)
    for g in room.alive:
        g.rt.execute(ELSEWHERE % screen + "; " + order)
    before, epoch = heard(room), room.room.input_epoch
    everybody_presses(room)
    a_new_run(room, epoch)
    assert heard(room) == [n + 1 for n in before] and where(room) == {(12, 1, 1)}
    in_one_run(room)
    the_run_goes_on(room)


@rooms
@fades
@orders
@pytest.mark.parametrize("watches", ["GUIFRAME", "PRE_UPDATE", "BLOCKED_UPDATE", "GAMEFRAME", "LOADING"])
def test_a_mod_that_looks_for_the_flag_itself(monkeypatch, server, fade, order, watches):
    """...and has a place for it that is no floor of a run. The flag is up for a moment more than until dev135."""
    fades_out(monkeypatch, fade)
    room = on_a_floor(monkeypatch, server)
    for g in room.alive:
        g.rt.execute(ELSEWHERE % "CAMP" + f"; heldFrames, watches = true, '{watches}'; " + order)
    before, epoch = heard(room), room.room.input_epoch
    everybody_presses(room)
    a_new_run(room, epoch)
    assert heard(room) == [n + 1 for n in before] and where(room) == {(12, 1, 1)}
    in_one_run(room)
    the_run_goes_on(room)


@orders
def test_a_mod_that_changes_the_way_in_the_fade(monkeypatch, order):
    """Whether a flag is up or not, and at no event of the load. Where a run begins again is the room's to say, to the very last, and that is what the mods
    are told."""
    room = on_a_floor(monkeypatch)
    for g in room.alive:
        g.rt.execute(order + """; set_callback(function() if (state.loading == FADE.OUT or state.loading == FADE.LOAD) and state.quest_flags & 1 == 0 then
            state.world_next, state.level_next, state.theme_next = 3, 4, 2 end end, ON.GUIFRAME)""")
    epoch = room.room.input_epoch
    everybody_presses(room)
    a_new_run(room, epoch)
    assert where(room) == {(12, 1, 1)} and heard(room, "toldWhere") == ["1-1"] * 2
    in_one_run(room)


@rooms
@fades
@pytest.mark.parametrize("order", [f"mixed = {n}" for n in (17, 101, 313, 499, 700)])
def test_a_mod_that_hears_of_no_load(monkeypatch, server, fade, order):
    """The flag is up once more for those who do, right before the load. It hears nothing of that, and nobody sees it there who looks between two updates."""
    fades_out(monkeypatch, fade)
    monkeypatch.setattr(whole_game, "HOSTED", "deafTo = ON.LOADING\n" + whole_game.HOSTED)
    room = on_a_floor(monkeypatch, server)
    for g in room.alive:
        g.rt.execute(order + """; looked, seen = 0, 0; set_callback(function()
            if state.loading == FADE.LOAD then looked, seen = looked + 1, seen + (state.quest_flags & 1) end end, ON.GUIFRAME)""")
    before, epoch = heard(room), room.room.input_epoch
    everybody_presses(room)
    a_new_run(room, epoch)
    assert heard(room) == [n + 1 for n in before] and heard(room, "loadings") == [0] * len(room.alive)
    assert [(g["looked"], g["seen"]) for g in room.alive] == [(1, 0)] * len(room.alive)
    in_one_run(room)
    the_run_goes_on(room)


@rooms
@fades
@orders
def test_a_mod_with_another_place_in_mind_from_the_camp(monkeypatch, server, fade, order):
    """There the game itself raises the flag, alone too, and goes where the mod wants it. So does every game in the room."""
    fades_out(monkeypatch, fade)
    room = Bench(monkeypatch, server=server, hosted=True)
    for g in room.alive:
        g.rt.execute(ELSEWHERE % "LEVEL" + "; " + order)
    epoch = room.room.input_epoch
    room.play = stands
    room.start()
    a_new_run(room, epoch)
    assert where(room) == {(12, 3, 4)}
    in_one_run(room)
    the_run_goes_on(room)


SHORTCUT = ("atTheDoor = function()" + AT_THE_DOOR.replace("STARTING_EXIT", "?").replace("MAIN_EXIT", "STARTING_EXIT").replace("?", "MAIN_EXIT")
            + "local there = get_entity(door); function there:get_target() return 5, 1, 8 end end")


@rooms
@fades
@orders
@pytest.mark.parametrize("what, begins_at", [("", (12, 5, 1)), (ELSEWHERE % "LEVEL", (12, 3, 4))], ids=["any mod", "another place"])
def test_from_another_door_of_the_camp(monkeypatch, server, fade, order, what, begins_at):
    """A shortcut's, or that of a mod's tutorial. It leads where it leads alone, and there a mod can have another place in mind too. An Instant Restart
    after that leads to the same door, whatever the mod has in mind."""
    fades_out(monkeypatch, fade)
    room = Bench(monkeypatch, server=server, hosted=True)
    for g in room.alive:
        g.rt.execute(f"{what}; {order}")
    room.players[0].rt.execute(SHORTCUT)
    epoch = room.room.input_epoch
    room.play = stands
    room.start()
    a_new_run(room, epoch)
    assert room.room.start_dest == [5, 1, 8] and where(room) == {begins_at}
    in_one_run(room)
    epoch = room.room.input_epoch
    everybody_presses(room)
    a_new_run(room, epoch)
    assert where(room) == {(12, 5, 1)}
    in_one_run(room)
    the_run_goes_on(room)


@fades
@orders
@pytest.mark.parametrize("what", [ELSEWHERE % "LEVEL", "shuffles = ON.LOADING"], ids=["another place", "shuffled floors"])
def test_from_the_camp_without_somebody(monkeypatch, fade, order, what):
    """Player 2 stands on the death screen still. The game itself does not raise the flag there, and goes where the others go all the same."""
    fades_out(monkeypatch, fade)
    room = about_to_die(monkeypatch, hosted=True)
    room.over = True
    room.until(lambda: not room.room.started and all(g["state.screen"] == 14 and g["state.loading"] == 0 for g in room.alive), 15)
    room.over = False
    room.players[0].rt.execute("warp(1, 1, THEME.BASE_CAMP)")
    room.run(2)
    assert [g["state.screen"] for g in room.alive] == [11, 14]
    for g in room.alive:
        g.rt.execute(f"{what}; {order}")
    before, epoch = heard(room), room.room.input_epoch
    room.relay.start_run(room.room, frm="camp")
    a_new_run(room, epoch)
    assert heard(room) == [n + 1 for n in before]
    assert len(where(room)) == 1 and where(room) != {(12, 1, 1)}
    in_one_run(room)
    the_run_goes_on(room)


@rooms
@fades
@orders
@pytest.mark.parametrize("since", ["the camp", "a floor", "the death screen"])
def test_a_mod_that_shuffles_the_floors(monkeypatch, server, fade, order, since):
    """It rolls for the floor at ON.LOADING. All roll the same there, so that is where the run begins, also if somebody presses it once more
    while the screen still fades out."""
    fades_out(monkeypatch, fade)
    on_a_shuffled_floor(monkeypatch, server, order, since, "LOADING", fade)


@orders
@pytest.mark.parametrize("since", ["the camp", "a floor", "the death screen"])
def test_a_mod_that_shuffles_them_at_the_load_itself(monkeypatch, order, since):
    """The last one to say where it leads is the mod there, as alone (ON.PRE_LOAD_SCREEN)."""
    on_a_shuffled_floor(monkeypatch, False, order, since, "PRE_LOAD_SCREEN")


def on_a_shuffled_floor(monkeypatch, server, order, since, at, fade=0):
    if since == "the camp":
        room = Bench(monkeypatch, server=server, hosted=True)
        room.play = stands
    elif since == "a floor":
        room = on_a_floor(monkeypatch, server)
    else:
        room = about_to_die(monkeypatch, server=server, hosted=True)
        room.over = True
        room.until(lambda: not room.room.started and all(g["state.screen"] == 14 and g["state.loading"] == 0 for g in room.alive), 15)
        room.run(1)
        room.over = False
    for g in room.alive:
        g.rt.execute(f"shuffles = ON.{at}; {order}")
    epoch, warps, one = room.room.input_epoch, room.players[1]["#warps"], room.players[1]
    if since == "the camp":
        room.start()
    else:
        everybody_presses(room, room.players if since == "a floor" else room.players[:1])
    if fade and since != "the camp":  # (nobody can press it in the camp)
        room.until(lambda: one["#warps"] == warps + 1 and one["state.loading"] == 1 and one["state.fade_timer"] == fade - 3, 15)
        one.rt.execute(HOW["in an update"])
    a_new_run(room, epoch)
    assert len(where(room)) == 1 and where(room) != {(12, 1, 1)}
    in_one_run(room)
    the_run_goes_on(room)


def with_a_map_of_its_own(room, order="", at="LOADING"):
    for g in room.alive:
        g.rt.execute(f"ownMap = ON.{at}; {order}")


def in_the_fade(monkeypatch, order, own, since, left):
    """Three players. The screen of the third one fades out for a warp of ours."""
    if since == "the death screen":
        room = about_to_die(monkeypatch, players=3, hosted=True)
        room.over = True
        room.until(lambda: not room.room.started and all(g["state.screen"] == 14 and g["state.loading"] == 0 for g in room.alive), 15)
        room.run(1)
        room.over = False
    else:
        room = Bench(monkeypatch, players=3, server=False, hosted=True)
        room.play = stands
        if since == "a floor":
            room.start()
            room.run(2)
    for g in room.alive:
        g.rt.execute(order)
    if own is not None:
        with_a_map_of_its_own(room, at=own)
    one = room.players[2]
    warps = one["#warps"]
    if since == "a floor loaded again":
        warps, left = 2, min(left, 7)  # (no update is held then: the fade goes on in the one in which it began)
        room.players[1].rt.execute(OTHER_FLOOR)
        room.start()
    else:
        everybody_presses(room, room.players if since == "a floor" else room.players[:1])
    room.until(lambda: one["#warps"] == warps + 1 and one["state.loading"] == 1 and one["state.fade_timer"] == left, 15)
    return room, one


def the_others_play(room, one):
    others = [g for g in room.alive if g is not one]
    assert where(room, others) == {(12, 1, 1)} and len({g["modRun"] for g in others}) == 1 and room.same(games=others)
    room.play = walk
    screen = others[0].at[0]
    room.until(lambda: all(g.at[0] >= screen + 4 and g.at[1] > 30 for g in others), 60)
    assert len({g["modRun"] for g in others}) == 1 and room.same(games=others)


@rooms
@all_fades
@orders
@pytest.mark.parametrize("since", ["a floor", "a transition", "the death screen"])
def test_a_mod_with_its_own_order_of_levels(monkeypatch, server, fade, order, since):
    """From its 1-1 the way out leads to 2-1. It knows a restart by the flag, as alone, and that leads to 1-1. Until dev135 it did not in a room."""
    fades_out(monkeypatch, fade)
    if since == "a floor":
        room = on_a_floor(monkeypatch, server)
    elif since == "a transition":
        room = to_the_door(monkeypatch, server, hosted=True)
    else:
        room = about_to_die(monkeypatch, server=server, hosted=True)
        room.over = True
        room.until(lambda: not room.room.started and all(g["state.screen"] == 14 and g["state.loading"] == 0 for g in room.alive), 15)
        room.run(1)
        room.over = False
    with_a_map_of_its_own(room, order)
    epoch = room.room.input_epoch
    everybody_presses(room, room.players[:1] if since == "the death screen" else None)
    a_new_run(room, epoch)
    assert where(room) == {(12, 1, 1)}
    in_one_run(room)
    room.play = walk
    room.floor(3)
    assert where(room) == {(12, 2, 1)}
    the_run_goes_on(room)


@all_fades
@orders
@pytest.mark.parametrize("at", ["LOADING", "PRE_LOAD_SCREEN"])
def test_a_floor_loaded_again_with_such_a_mod(monkeypatch, fade, order, at):
    """The flag is not up then, because the run goes on. The floor is the same one all the same, wherever it says that."""
    fades_out(monkeypatch, fade)
    room = Bench(monkeypatch, server=False, hosted=True)
    with_a_map_of_its_own(room, order, at)
    room.players[1].rt.execute(OTHER_FLOOR)
    room.play = stands
    room.start()
    room.until(lambda: all(g["#warps"] == 3 and g["state.screen"] == 12 and g["state.loading"] == 0 for g in room.players), 15)
    room.run(1)
    assert where(room) == {(12, 1, 1)}
    in_one_run(room)
    room.play = walk
    room.until(lambda: where(room) == {(12, 2, 1)}, 30)
    the_run_goes_on(room)


@pytest.mark.parametrize("order", ["", OTHER_WAY, "mixed = 313", "mixed = 700"])
@pytest.mark.parametrize("hosted", [False, True], ids=["no mod", "a mod"])
def test_the_next_door_after_a_floor_loaded_again(monkeypatch, order, hosted):
    """It leads on, whatever our own callbacks for that load come first. What is noted there is for one load."""
    room = Bench(monkeypatch, server=False, hosted=hosted)
    for g in room.alive:
        g.rt.execute(order)
    room.players[1].rt.execute(OTHER_FLOOR)
    room.play = walk
    room.start()
    room.floor(12)
    level = room.alive[0]["state.level"]
    room.floor(13)
    assert {g["state.screen"] for g in room.alive} == {13} and [g["#warps"] for g in room.alive] == [3, 3]
    room.floor(14)
    assert where(room) == {(12, 1, level + 1)} and room.same()
    room.check()


@orders
@pytest.mark.parametrize("own", [None, "LOADING", "PRE_LOAD_SCREEN"], ids=["any mod", "its own order", "its own order, said as it is loaded"])
@pytest.mark.parametrize("since", ["a floor", "the death screen", "a floor loaded again"])
@pytest.mark.parametrize("left", [8, 4, 1])
def test_somebody_leaves_for_the_main_menu_in_the_fade(monkeypatch, order, own, since, left):
    """In the pause menu, which was open as the warp came. They get there, and the others play. Their mods hear of no restart then."""
    room, one = in_the_fade(monkeypatch, order, own, since, left)
    one.rt.execute("afterTick = function() afterTick = nil; play_adventure(); state.screen_next = SCREEN.MENU end")
    room.until(lambda: one["state.screen"] == 4 and one["state.loading"] == 0, 3)
    assert one["told[#told]"] == "2:0"
    assert not one["Network.isInRun()"] and one["Network.phase"] == ("lobby" if since == "the death screen" else "idle")
    room.run(3)
    the_others_play(room, one)


@orders
@pytest.mark.parametrize("own", [None, "LOADING", "PRE_LOAD_SCREEN"], ids=["any mod", "its own order", "its own order, said as it is loaded"])
@pytest.mark.parametrize("left", [8, 4, 1])
def test_somebody_ends_their_adventure_in_the_fade(monkeypatch, order, own, left):
    """As a floor is loaded again. They come to the camp, and the others to the floor."""
    room, one = in_the_fade(monkeypatch, order, own, "a floor loaded again", left)
    one.rt.execute("afterTick = function() afterTick = nil; play_adventure() end")
    room.run(3)
    assert one["state.screen"] == 11 and one["state.loading"] == 0 and not one["Network.isInRun()"]
    assert where(room, [one]) == {(11, 1, 1)} and one["state.theme"] == 17
    the_others_play(room, one)


@all_fades
@orders
@pytest.mark.parametrize("at", ["LOADING", "PRE_LOAD_SCREEN"])
def test_the_way_to_the_camp_with_such_a_mod(monkeypatch, fade, order, at):
    """Player 2's line is gone, so their game takes them there from the mod's 1-1. At a door they come in again, at the place where the others are."""
    fades_out(monkeypatch, fade)
    room = on_a_floor(monkeypatch)
    with_a_map_of_its_own(room, order, at)
    gone = room.players[1]
    back = bend_all(room, [], 22002)
    room.until(lambda: gone["state.screen"] == 11, 40)
    assert [gone[f"lastLoad.at[{n}]"] for n in (1, 2, 3)] == [1, 1, 17]
    back()
    room.until(lambda: gone["#Network.lobbyPlayers"] == 2 and gone["Network.phase"] == "lobby", 40)
    room.play = walk
    room.until(lambda: gone["Network.isInRun()"] and all(g["state.screen"] == 12 and g["state.loading"] == 0 and g.at[1] > 200 for g in room.alive)
               and len(where(room)) == 1, 60)
    in_one_run(room)
    room.check()


@rooms
@fades
@orders
def test_somebody_comes_along_from_the_camp(monkeypatch, server, fade, order):
    """They have left the run, and it begins again: out of the camp for them, from a floor for the others. It is one run all the same, and the flag is up
    for no longer than on the others' games, although their own warp has raised it."""
    fades_out(monkeypatch, fade)
    room = Bench(monkeypatch, players=3, server=server, hosted=True)
    room.play = stands
    room.start()
    room.floor(1)
    room.run(2)
    out = room.players[2]
    out.rt.execute("Network.endMyRun(); InputSync.endSession(); warp(1, 1, THEME.BASE_CAMP)")
    room.until(lambda: out["state.screen"] == 11 and out["state.loading"] == 0, 10)
    room.run(2)
    for g in room.alive:
        g.rt.execute(ELSEWHERE % "LEVEL" + "; " + order)
    before, saw, epoch = heard(room), heard(room, "sawIt"), room.room.input_epoch
    everybody_presses(room, room.players[:2])
    a_new_run(room, epoch)
    assert heard(room) == [n + 1 for n in before] and where(room) == {(12, 1, 1)} and heard(room, "sawIt") == saw
    same_dice(room)
    in_one_run(room)
    the_run_goes_on(room)


@rooms
@pytest.mark.parametrize("since", ["a floor", "the death screen"])
def test_the_run_is_over_for_somebody_right_as_their_mods_hear_of_it(monkeypatch, server, since):
    """The flag is up for that, and nobody has pressed anything. So they ask for no run, and get to the camp."""
    if since == "a floor":
        room = on_a_floor(monkeypatch, server)
    else:
        room = about_to_die(monkeypatch, server=server, hosted=True)
        room.over = True
        room.until(lambda: not room.room.started and all(g["state.screen"] == 14 and g["state.loading"] == 0 for g in room.alive), 15)
        room.run(1)
        room.over = False
    one = room.players[1]
    everybody_presses(room, None if since == "a floor" else room.players[:1])
    room.until(lambda: one["EventSync.ownWarp ~= nil and EventSync.ownWarp.tells == 'heard'"], 15)
    assert one["state.quest_flags & 1"] == 1 and not one["EventSync.ownWarp.raised"]
    asked = len(room.wire)
    is_put_out(monkeypatch, room, one)
    comes_back(room, one, asked)


@pytest.mark.parametrize("since", ["a floor", "the death screen"])
@pytest.mark.parametrize("order", ["", OTHER_WAY, "mixed = 313", "mixed = 700"])
def test_the_run_is_over_for_somebody_in_the_fade(monkeypatch, order, since):
    """The flag is down again by then, and stays down as the mods are told of the load: outside a run nobody can say which callback comes first. So one
    that comes after ours would hear once more that a run begins."""
    room, one = in_the_fade(monkeypatch, order, None, since, 5)
    assert one["state.quest_flags & 1"] == 0 and one["EventSync.ownWarp.run"] == "again"
    before, asked = one["#resets"], len(room.wire)
    is_put_out(monkeypatch, room, one)
    room.until(lambda: one["EventSync.ownWarp.through"], 1)
    assert one["#resets"] == before and one["state.quest_flags & 1"] == 0
    comes_back(room, one, asked)


def is_put_out(monkeypatch, room, one):
    """By the relay, and they hear it at once."""
    with monkeypatch.context() as at_once:
        at_once.setattr(type(room), "LATENCY", 0)
        theirs = next(c for c in room.room.players() if c.slot == one["Network.slot"])
        room.relay.drop_client(room.room, theirs, "a test")
        room.relay.send(theirs.push_addr, {"t": "gone", "room": room.code, "h": one["Network.connectionId"]})
        room.step()
    assert not one["Network.isInRun()"]


def comes_back(room, one, asked):
    """They get to the camp without asking for a run, and come in at a door."""
    room.until(lambda: one["state.screen"] == 11 and one["Network.phase"] == "lobby", 20)
    room.run(3)
    assert not [p for p in room.wire[asked:] if p.way == "up" and p.port == one.port and p.kind in ("start", "restart", "event:restart")]
    room.play = walk
    room.until(lambda: one["Network.isInRun()"] and one["state.screen"] == 12 and room.same(), 60)
    room.check()


CALLED_OFF = "state.screen_next, state.loading = SCREEN.LEVEL, FADE.%s"


@pytest.mark.parametrize("to", ["NONE", "IN"])
@pytest.mark.parametrize("times", [1, 200])
def test_the_way_to_the_camp_is_called_off(monkeypatch, to, times):
    """Some script does that. (A press does not, see test_fades.py.) There is nowhere else to go, so it goes on, and what is loaded after it goes where the
    player goes. Until dev135 they stayed on that floor, in no run."""
    room = on_a_floor(monkeypatch)
    g = room.players[1]
    bend_all(room, [], 22002)
    g.rt.execute("EventSync.outOfRun('a test', true)")
    room.until(lambda: g["state.loading"] == 1, 2)
    assert g["state.screen_next"] == 11
    for _ in range(times):
        g.rt.execute(CALLED_OFF % to)
        room.step()
        assert g["state.screen"] == 12 and g["EventSync.loadIsOurs()"]
    room.until(lambda: g["state.screen"] == 11 and g["state.loading"] == 0, 1)
    room.run(1)
    assert g["EventSync.loadIsOurs()"] is False and g["state.screen"] == 11 and g["state.loading"] == 0
    g.rt.execute("state.screen_next, state.loading, state.fade_timer = SCREEN.MENU, FADE.OUT, 8")
    room.run(0.5)
    assert g["state.screen"] == 4


@pytest.mark.parametrize("to", ["NONE", "IN"])
@pytest.mark.parametrize("since", ["a floor", "the death screen"])
def test_the_way_into_a_run_that_is_over_is_called_off(monkeypatch, since, to):
    """That one does not go on. They get to the camp, and come in at a door."""
    room, one = in_the_fade(monkeypatch, "", None, since, 5)
    asked = len(room.wire)
    is_put_out(monkeypatch, room, one)
    one.rt.execute(CALLED_OFF % to)
    comes_back(room, one, asked)


@rooms
@pytest.mark.parametrize("who", [0, 1])
@pytest.mark.parametrize("since", ["a floor", "a transition"])
def test_a_game_that_hangs_right_after_our_warp(monkeypatch, server, who, since):
    """The flag is still up from telling the mods that a run begins. It is no press, however long the hang."""
    room = on_a_floor(monkeypatch, server) if since == "a floor" else to_the_door(monkeypatch, server, hosted=True)
    one, before, epoch = room.players[who], heard(room), room.room.input_epoch
    everybody_presses(room)
    room.until(lambda: one["EventSync.ownWarp ~= nil and EventSync.ownWarp.tells"] == "heard", 5)
    votes = len([line for line in one.lines if "restart vote CAST" in line])
    assert one["state.quest_flags & 1"] == 1 and votes == 1
    one.frozen_until = room.ms + 3500
    a_new_run(room, epoch)
    assert heard(room) == [n + 1 for n in before] and where(room) == {(12, 1, 1)}
    assert len([line for line in one.lines if "restart vote CAST" in line]) == votes
    same_dice(room)
    in_one_run(room)
    assert not room.said("loaded again")
    the_run_goes_on(room)


@rooms
def test_a_load_that_the_scripts_are_not_told_of(monkeypatch, server):
    """Should the game load the first floor of a run without ON.PRE_LOAD_SCREEN: that load is our warp's all the same. The floor is not loaded a second
    time for it, and the way out of that floor is not our warp's any more. (With Overlunky each load has it.)"""
    told = "    if fire(ON.PRE_LOAD_SCREEN) == true then"
    assert whole_game.ENGINE.count(told) == 1
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE.replace(
        told, "    if not (state.screen == SCREEN.DEATH and state.screen_next == SCREEN.LEVEL) and fire(ON.PRE_LOAD_SCREEN) == true then"))
    room = about_to_die(monkeypatch, server=server, hosted=True)
    room.over = True
    room.until(lambda: not room.room.started and all(g["state.screen"] == 14 and g["state.loading"] == 0 for g in room.alive), 15)
    room.run(1)
    room.over, epoch, loads = False, room.room.input_epoch, heard(room, "loads")
    everybody_presses(room, room.players[:1])
    a_new_run(room, epoch)
    assert where(room) == {(12, 1, 1)} and heard(room, "loads") == [n + 1 for n in loads]
    room.play = walk
    for screen, level in ((3, 2), (5, 3)):
        room.floor(screen)
        assert where(room) == {(12, 1, level)} and room.same()
    room.check()


@rooms
def test_a_mod_that_lets_no_floor_fade_in(monkeypatch, server):
    """Each one is there at once with it, and nothing but the load itself says that our warp has got there: out of the camp, and as the run begins again."""
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE + """alsoHas = function(set_callback)
        set_callback(function()
            if state.loading == FADE.IN then state.loading, state.pause, atOnce = FADE.NONE, state.pause & ~2, (atOnce or 0) + 1 end
        end, ON.LOADING)
    end""")
    room = on_a_floor(monkeypatch, server)
    epoch = room.room.input_epoch
    everybody_presses(room)
    a_new_run(room, epoch)
    assert min(heard(room, "atOnce")) >= 2 and where(room) == {(12, 1, 1)}
    the_run_goes_on(room)


@rooms
@orders
def test_another_script_calls_the_load_off_as_it_hears_of_it(monkeypatch, server, order):
    """One that we do not host, after the last of ours. The way goes on with the next update, and the mods have heard of that load already. Or before the
    first of ours: they hear of nothing else than those of the other games."""
    room = on_a_floor(monkeypatch, server)
    for g in room.alive:
        g.rt.execute(order)
    one, epoch = room.players[1], room.room.input_epoch
    one.rt.execute("""set_callback(function()
        if calledOff == nil and state.loading == FADE.OUT and state.screen == SCREEN.LEVEL then calledOff, state.loading = true, FADE.IN end
    end, ON.LOADING)""")
    everybody_presses(room)
    a_new_run(room, epoch)
    assert one["calledOff"]
    for what in ("table.concat(told, ' ')", "loadings", "#resets"):
        assert len(set(heard(room, what))) == 1, (what, heard(room, what))
    same_dice(room)
    the_run_goes_on(room)


@orders
@pytest.mark.parametrize("left", [6, 2])
def test_after_a_run_that_was_over_before_it_began(monkeypatch, order, left):
    """Our warp into it was called off, before we had looked if there still is a run. The next one out of the camp is not ours: a mod's own way into
    a run begins one for everybody."""
    room = Bench(monkeypatch, server=False, hosted=True)
    g = room.players[0]
    for p in room.players:
        p.rt.execute(order + """; set_callback(function() if itIsOver then itIsOver = nil; Network.endMyRun(); InputSync.endSession() end end, ON.GUIFRAME)""")
    room.play = stands
    for p in room.players:
        p.rt.execute("Network.setReady(true, 194)")
    room.run(0.2)
    g.rt.execute("atTheDoor()")
    room.play = lambda n, game: 32 if game is g else 0
    room.until(lambda: g["state.screen"] == 11 and g["state.loading"] == 1 and g["state.fade_timer"] <= left and g["EventSync.ownWarp ~= nil and EventSync.ownWarp.run"] == "camp", 20)
    room.play = stands
    for p in room.players:
        p.rt.execute("itIsOver = true")
    room.run(4)
    epoch = room.room.input_epoch
    assert [(p["state.screen"], p["state.loading"], p["Network.isInRun()"]) for p in room.players] == [(11, 0, False)] * 2
    g.rt.execute("warp(1, 1, THEME.DWELLING)")
    a_new_run(room, epoch)
    assert where(room) == {(12, 1, 1)}
    in_one_run(room)


@pytest.mark.parametrize("order", ["", OTHER_WAY, "mixed = 313", "mixed = 700"])
def test_the_camps_door_after_the_line_is_gone(monkeypatch, order):
    """It leads into a run of their own. Out of a room the engine has a mod's callbacks and ours in its own order, and what we have noted for the way to
    the camp is for that load alone."""
    room = on_a_floor(monkeypatch)
    g = room.players[1]
    g.rt.execute(order)
    bend_all(room, [], 22002)
    room.until(lambda: g["state.screen"] == 11 and g["state.loading"] == 0, 40)
    room.run(1)
    g.rt.execute("state.screen_next, state.world_next, state.level_next, state.theme_next = SCREEN.LEVEL, 1, 1, THEME.DWELLING")
    g.rt.execute("state.loading, state.fade_timer = FADE.OUT, 8")
    room.run(1)
    assert (g["state.screen"], g["state.world"], g["state.level"], g["state.loading"]) == (12, 1, 1, 0)


@all_fades
def test_the_scripts_are_not_told_while_the_game_is_held(monkeypatch, fade):
    """Overlunky's are. If one should not do that, the game goes on after three updates, and what is pressed later is taken back as always."""
    fades_out(monkeypatch, fade)
    room = on_a_floor(monkeypatch)
    for g in room.alive:
        g.rt.execute("deafWhenHeld = true")
    before, epoch = heard(room), room.room.input_epoch
    everybody_presses(room)
    a_new_run(room, epoch)
    told = [n + (fade != ONE_STEP) for n in before]
    assert heard(room) == told and where(room) == {(12, 1, 1)}
    for g in room.alive:
        assert any(f"after our warp (3 held), and the hosted mods have {'NOT heard' if fade == ONE_STEP else 'heard'}" in line for line in g.lines)
    room.run(1)
    room.players[0].rt.execute(HOW["in an update"])
    room.run(2)
    assert heard(room) == told
    room.play = walk
    room.floor(3)
    room.check()


@pytest.mark.parametrize("who", [0, 1])
@pytest.mark.parametrize("how", HOW)
@pytest.mark.parametrize("fade", [6, 2])
def test_while_a_floor_is_loaded_again(monkeypatch, who, how, fade):
    """Our own warp is on its way, and goes where it was to go. The run is the same one."""
    room = on_a_floor(monkeypatch)
    before = heard(room)
    room.players[1].rt.execute(OTHER_FLOOR)
    presser = room.players[who]
    room.play = walk
    room.until(lambda: presser["#warps"] == 3 and presser["state.loading"] == 1 and presser["state.fade_timer"] == fade, 30)
    presser.rt.execute(HOW[how])
    room.floor(12, 20)
    assert heard(room) == before
    in_one_run(room)
    the_run_goes_on(room)
