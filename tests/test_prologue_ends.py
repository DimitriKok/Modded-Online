"""The first time in the camp is over once somebody has gone out through its main exit, in a room as well.

The game keeps how far that is in the save, `savegame.tutorial_state`: 0 nothing, 1 the journal is taken, 2 the key is there, 3 the main exit is
unlocked, 4 the first adventure has begun. It counts up by itself, the last two as somebody unlocks that door and goes through it. In a room
nobody does: the door is shut there, whoever presses UP at it is ready, and the run begins on every game at once (src/eventSync.lua). So it was
never over. HDmod has a prologue of its own that goes by that number (up to 2 it is on), with a story journal, a rope and locked doors.

The owner, 28 December 2026: "If you play though the tutorial in multiplayer and start real runs. When you go back to the camp, the journal still
spawns as if its your first time playing but you still get some save progression, you can see the camp changed and the journal has entries in
it." What the mod had saved was there, and what the game counts in the journal, but not that number. There was an answer to that for HDmod alone
(dev64, tests/test_prologue_exit.py). It did nothing if somebody had left the journal where it was, and since dev133 nothing for anybody but
the room's host, because everybody plays on the host's save there and has their own back afterwards.

Real is src/saveShare.lua, on the PCs of tests/save_pc.py. At the end there are whole games with the real src/eventSync.lua and the real relay.

Run:  python -m pytest tests/test_prologue_ends.py -q
"""

from __future__ import annotations

import pytest

from player_rooms import OTHER_FLOOR, Bench
from save_pc import FILES, PLACE, SCRIPT, Pc, Room, game
from test_joins import comes_in, in_the_camp_again, walks
from test_save_share import SAV, lobby, player

#: A mod with a prologue. Until that is over each visit to the camp is the first one: with the story journal, and with the doors locked.
STORY = r"""
meta = { name = "%(name)s", version = "%(version)s", author = "somebody" }
set_callback(function()
    if get_local_state().screen == SCREEN.CAMP then
        given.visit = savegame.tutorial_state <= 2 and "the first" or "one of many"
    end
end, ON.SCREEN)
set_callback(function(context)
    local text = context:load()
    given["%(name)s"], reached["%(name)s"] = text, text ~= "" and text or "a new game"
end, ON.LOAD)
set_callback(function(context) context:save(reached["%(name)s"]) end, ON.SAVE)
"""

TUTORIAL = (1, 1, 1)    # a door of a mod's own, and its first level has the same number as that of a real run
SHORTCUT = (3, 1, 6)
FIRST, MANY = "the first", "one of many"


def new(n, state=0):
    """Somebody who has that mod and plays it for the first time. `state`: how far their prologue is."""
    pc = Pc(ways={SCRIPT: STORY})
    pc.put(SAV, game("the player %d" % n, tutorial_state=state))
    pc.own(FILES, game("hd as installed", tutorial_state=state), file=SAV)
    pc.ticks(FILES, SCRIPT)
    pc.menu()
    assert pc.value("tutorial_state") == state
    return pc


def old(n):
    """...and somebody who has played it for long."""
    pc = player(n, ways={SCRIPT: STORY})
    assert pc.value("tutorial_state") == 4
    return pc


def visit(pc):
    """They go into the camp. What does the mod take that for?"""
    pc.go("CAMP")
    return pc.given("visit")


def visits(room):
    out = [visit(pc) for pc in room.pcs]
    room.talk()
    return out


def dies(room):
    """Everybody. That is where the game writes its save."""
    for pc in room.running:
        pc.go("LEVEL")
    for pc in room.running:
        pc.go("DEATH")
    room.run(False)


def own(pc):
    """How far the player's own prologue is, whatever is in there just now: once they are by themselves, and as the game starts again."""
    pc.go("MENU")
    now = pc.value("tutorial_state")
    pc.close()
    assert pc.value("tutorial_state") == now, "it was not in the file"
    return now


# ------------------------------------------------------------------- what was reported


@pytest.mark.parametrize("state", [0, 1, 2, 3])
def test_the_camp_after_the_first_real_run(state):
    """The room is new to the mod. They play its tutorial, then a real run, and are back in the camp. Then each of them plays alone."""
    room = Room(*[new(n, state) for n in (1, 2, 3)])
    before = FIRST if state <= 2 else MANY
    assert visits(room) == [before] * 3
    room.run(at=TUTORIAL)
    dies(room)
    assert visits(room) == [before] * 3, "the tutorial alone does not end it: the door is still locked"
    room.run()
    dies(room)
    assert visits(room) == [MANY] * 3
    for pc in list(room.pcs):
        room.leave(pc)
        assert visit(pc) == MANY
        assert own(pc) == 4
        assert visit(pc) == MANY


@pytest.mark.parametrize("host, guest", [(0, 4), (1, 0), (2, 1), (4, 0), (4, 2), (4, 3), (4, 4)])
def test_how_far_the_two_of_them_were(host, guest):
    """The host has played for long, or the guest has, or one of them has got further."""
    pcs = [old(n) if state == 4 else new(n, state) for n, state in ((1, host), (2, guest))]
    room = Room(*pcs)
    assert visits(room) == [FIRST if host <= 2 else MANY] * 2, "in a room it is the host's camp"
    room.run()
    dies(room)
    assert visits(room) == [MANY] * 2
    for pc in pcs:
        room.leave(pc)
        assert own(pc) == 4


@pytest.mark.parametrize("state", [0, 2])
def test_they_were_in_that_state_already(state):
    """With an older version of ours. The next run through the main exit puts it right, whatever they have played by then."""
    pcs = [new(1, state), new(2, state)]
    for pc in pcs:
        pc.reach(SCRIPT, "a camp that has changed, and records")
        pc.plays("a journal with entries in it", plays=7, deaths=7)
        assert visit(pc) == FIRST, "what was reported"
        pc.menu()
    room = Room(*pcs)
    assert visits(room) == [FIRST] * 2
    room.run()
    dies(room)
    assert visits(room) == [MANY] * 2
    for pc in pcs:
        room.leave(pc)
        assert visit(pc) == MANY
        assert pc.reached(SCRIPT) == "a camp that has changed, and records"
        pc.go("MENU")
        assert pc.memory == game("a journal with entries in it", plays=7, deaths=7)


# -------------------------------------------------------------- what is no first adventure


@pytest.mark.parametrize("door", [TUTORIAL, SHORTCUT, (1, 1, 17), (0, 0, 0)])
def test_another_door_of_the_camp_changes_nothing(door):
    """The game counts only the main exit. And nobody can say what a mod has behind a door of its own. It may be a tutorial that leads back."""
    room = Room(new(1, 1), new(2, 0))
    visits(room)
    for _ in range(2):      # and once more after the death of all, where the relay keeps the door
        room.run(at=door)
        for pc in room.pcs:
            pc.go("LEVEL")
            assert pc.value("tutorial_state") == 1, "the host's, as in everything"
        dies(room)
    assert visits(room) == [FIRST] * 2
    for pc, state in zip(list(room.pcs), (1, 0)):
        room.leave(pc)
        assert own(pc) == state


def test_the_camp_alone_changes_nothing():
    """Somebody comes into the room, looks around in the camp and leaves."""
    pcs = [new(1, 0), new(2, 1)]
    room = Room(*pcs)
    visits(room)
    room.talk(20)
    for pc, state in zip(pcs, (0, 1)):
        room.leave(pc)
        assert own(pc) == state


def test_who_is_not_in_the_run():
    """They wait in the camp, and it goes on without them. The camp that they are in next is as the others have it by then, and their own is as it was."""
    first, second, third = room_of = [new(1, 0), new(2, 0), new(3, 1)]
    room = Room(*room_of)
    visits(room)
    room.run(only=[first, second])
    room.talk()
    assert visit(third) == MANY
    dies(room)
    assert visits(room) == [MANY] * 3
    room.leave(third)
    assert visit(third) == FIRST and own(third) == 1
    room.leave(second)
    assert own(second) == 4


@pytest.mark.parametrize("screen", ["CAMP", "CHARACTER_SELECT"])
def test_who_is_not_in_the_run_and_has_missed_what_was_said(screen):
    """They stay on what the run before was played on, with the host's in force on their screen or not. The others' prologue is over in that as well."""
    first, second, third = pcs = [new(1, 0), new(2, 0), new(3, 1)]
    room = Room(*pcs)
    visits(room)
    room.run(at=TUTORIAL)
    dies(room)
    third.go(screen)
    room.deaf = {third}
    visit(first), visit(second)
    room.talk()
    room.run(only=[first, second])
    assert third.rt.eval("SaveShare.borrowing()") and third.value("tutorial_state") == (4 if screen == "CAMP" else 1)
    assert visit(third) == MANY
    room.leave(third)
    assert own(third) == 1


def test_the_host_is_not_in_the_run():
    """The others begin another one while the host is in the camp. It is on the host's progress, so nobody's prologue is on in it."""
    first, second, third = pcs = [new(1, 0), new(2, 0), old(3)]
    room = Room(*pcs)
    visits(room)
    room.run(only=[second, third])
    for pc in (second, third):
        pc.go("LEVEL")
        assert pc.value("tutorial_state") == 4
    dies(room)
    room.leave(second)
    assert own(second) == 4
    room.leave(third)
    room.leave(first)
    assert own(first) == 0, "they have been in no run"


# --------------------------------------------------------------------- how it is done


def test_what_the_host_has_said_for_the_run_is_put_right_with_it():
    """Else the host would have come to something since, and the first floor of the first real run is loaded twice (`onceMore`). So it was with what
    there was for HDmod."""
    room = Room(new(1, 1), new(2, 1))
    visits(room)
    room.run()
    for pc in room.pcs:
        assert not pc.rt.eval("SaveShare.beginsAgain()") and not pc.rt.eval("SaveShare.onceMore()")
        assert not any("begins once more" in line for line in pc.said)
        pc.go("LEVEL")
    room.talk()
    assert [pc.value("tutorial_state") for pc in room.pcs] == [4, 4]


def test_a_screen_was_still_loading():
    """As they hear of the run. Everybody goes back to what was said for it then (`backTo`), and that has it."""
    pcs = [new(1, 1), new(2, 0)]
    room = Room(*pcs)
    visits(room)
    room.run()
    for pc in pcs:
        pc.rt.execute("comesToItsEnd = function() go(SCREEN.TRANSITION) end")
    room.run()      # the next one, from the middle of this one
    for pc in pcs:
        pc.go("LEVEL")
        assert pc.value("tutorial_state") == 4
    assert not any("begins once more" in line for line in pcs[0].said)


@pytest.mark.parametrize("state", [0, 2])
def test_what_is_said_does_not_come(state):
    """The run is played on what the last one was. That is somebody's who had not finished it."""
    pcs = [new(1, state), new(2, 0)]
    room = Room(*pcs)
    visits(room)
    room.deaf = {pcs[1]}
    room.run(waits=False)
    for pc in pcs:
        pc.go("LEVEL")
        assert pc.value("tutorial_state") == 4
    room.deaf = set()
    dies(room)
    assert visits(room) == [MANY] * 2
    room.leave(pcs[1])
    assert own(pcs[1]) == 4


@pytest.mark.parametrize("from_the_start", [False, True])
def test_who_comes_in_at_a_door(from_the_start):
    """...of a run that somebody has begun through the main exit. They had waited for it in the camp, or have only just come into the room."""
    pcs = [new(1, 0), new(2, 0)]
    room = Room(*pcs)
    third = new(3, 1)
    if from_the_start:
        room.come(third)
    visits(room)
    room.run(only=pcs)
    for pc in pcs:
        pc.go("LEVEL")
    if not from_the_start:
        room.come(third)
        third.go("CAMP")
    room.talk()
    room.door(third)
    for pc in room.pcs:
        pc.go("LEVEL")
        assert pc.value("tutorial_state") == 4
    dies(room)
    assert visits(room) == [MANY] * 3
    room.leave(third)
    assert own(third) == 4


@pytest.mark.parametrize("host", [0, 4])
@pytest.mark.parametrize("state", [0, 1, 3])
@pytest.mark.parametrize("tries, comes", [(1, False), (2, False), (2, True)])
def test_a_try_at_a_door_that_did_not_work_out(tries, comes, state, host):
    """Their floor came out different, for one. They have been in no run then, so their own is as it was. If the next door lets them in, they have."""
    pcs = [old(1) if host == 4 else new(1, host), new(2, 0)]
    room = Room(*pcs)
    third = new(3, state)
    room.come(third)
    visits(room)
    room.run(only=pcs)
    for pc in pcs:
        pc.go("LEVEL")
    room.talk()
    for n in range(tries):
        room.door(third, tries=1 - n)
        third.go("LEVEL")
        assert third.value("tutorial_state") == 4, "that is the others' world"
        if n < tries - 1 or not comes:
            room.out(third)
            assert third.value("tutorial_state") == 4, "...and it goes on without them"
    if comes:
        dies(room)
    room.leave(third)
    assert own(third) == (4 if comes else state)


def at_a_door(state=1):
    """Somebody whose own is at that is let into the run of two others, and has not loaded that floor yet."""
    pcs = [new(1, 0), new(2, 0)]
    room = Room(*pcs)
    third = new(3, state)
    room.come(third)
    visits(room)
    room.run(only=pcs)
    for pc in pcs:
        pc.go("LEVEL")
    room.talk()
    room.door(third)
    return room, third


def test_who_comes_in_at_a_door_and_was_told_something_older():
    """What was said for the run is from before it had ended there. No way is known to that, but their first floor would be another than the others'."""
    pcs = [new(1, 0), new(2, 0)]
    room = Room(*pcs)
    visits(room)
    room.run()
    for pc in pcs:
        pc.go("LEVEL")
    pcs[0].gets(tutorial_state=2)
    third = new(3, 1)
    room.come(third)
    third.go("CAMP")
    room.talk()
    assert third.value("tutorial_state") == 2, "what the others are on has not come"
    room.door(third)
    pcs[0].gets(tutorial_state=4)
    third.go("LEVEL")
    assert third.value("tutorial_state") == 4 and not said_of_it(third)


def said_of_it(pc):
    return [line for line in pc.said if "prologue" in line and "our own save" in line]


@pytest.mark.parametrize("frames, then, over", [
    (300, None, False), (1199, None, False), (1200, None, True), (300, "TRANSITION", True), (300, "DEATH", False), (1500, "DEATH", True),
    (1199, "closed", False), (1200, "closed", True),
])
def test_when_somebody_is_really_in_the_run(frames, then, over):
    """They have come in at a door, and that floor may still come out different, or their machine may be too slow. So their own is over once they have
    gone through another door, or have been there for as long as the relay takes for being there. Then they leave, or everybody dies, or their game is
    closed right there."""
    room, third = at_a_door()
    third.go("LEVEL")
    assert third.value("tutorial_state") == 4 and not said_of_it(third)
    third.rt.globals()["played"] = frames
    third.frames(3)
    assert len(said_of_it(third)) == (frames >= 1200)
    if then == "closed":
        third.start(killed=True)
    elif then is not None:
        third.go(then)
        assert len(said_of_it(third)) == over
    room.run(False)
    room.leave(third)
    assert own(third) == (4 if over else 1)


@pytest.mark.parametrize("then", ["LEVEL", "TRANSITION"])
def test_who_is_put_out_of_the_run_later(then):
    """Something that did not come across can show on any later floor, and then the relay has them out of the run (`came_in_with_another` in
    server/referee.py). They have been in it all the same. Theirs was set back then (found by a reviewer before dev137 was given out)."""
    room, third = at_a_door()
    third.go("LEVEL")
    third.go(then)
    room.out(third)
    room.leave(third)
    assert own(third) == 4


@pytest.mark.parametrize("how", ["closed", "left", "another run", "turned away"])
@pytest.mark.parametrize("state", [0, 2])
def test_who_never_gets_there(state, how):
    """Their game is still loading that floor as it is closed, or they leave, or the others begin another run without them. They have been in none."""
    room, third = at_a_door(state)
    third.rt.execute("place.loading, place.screen_next = FADE.OUT, SCREEN.LEVEL; frame() frame() frame()")
    third.rt.execute("place.loading = FADE.LOAD; begins(true) begins()")
    if how == "closed":
        third.start(killed=True)
    elif how == "another run":
        room.running.remove(third)
        room.run(only=list(room.running), waits=False)
    elif how == "turned away":
        room.out(third)
    if how != "closed":
        room.leave(third)
    assert own(third) == state and not said_of_it(third)


def test_a_try_that_fails_after_one_that_did_not():
    """They were in that run and have left it. At a later door it does not work out. They have been in it all the same."""
    room, third = at_a_door()
    third.go("LEVEL")
    third.go("LEVEL")
    room.running.remove(third)          # End Adventure
    third.rt.globals()["inRun"] = False
    third.go("CAMP")
    room.roster()
    room.talk()
    room.door(third)
    third.go("LEVEL")
    room.out(third)
    room.leave(third)
    assert own(third) == 4 and len(said_of_it(third)) == 0  # (that was a start of the game ago)


@pytest.mark.parametrize("server", [False, True])
def test_the_simulation_servers_game_at_a_door(server):
    """It comes back into a run in another way (src/serverReturn.lua), and nobody could ever go through a door there."""
    room, third = at_a_door()
    room.leave(third)
    third.rt.globals()["Network"]["isServer"] = third.rt.eval("function() return %s end" % str(server).lower())
    third.rt.execute("Joins = nil")
    lobby(third, 5, 1, 2)
    third.rt.eval("begins_a_run")(1, True, True)
    third.go("LEVEL")
    third.rt.execute("inRun = false; SaveShare.restoreOwn(); inRoom = false")
    third.go("MENU")
    assert third.value("tutorial_state") == 4   # (whoever is no server plays on their own there: nobody has said anything)


@pytest.mark.parametrize("then", ["another door", "put out"])
def test_a_try_at_a_door_where_nobody_has_anything_to_share(then):
    """What they go by on that floor is their own, and it has to be as far as the others'. So it is over at once, whatever comes of it."""
    pcs = []
    for n, state in ((1, 0), (2, 1)):
        pc = Pc(keeps=())
        pc.put(SAV, game("the player %d" % n, tutorial_state=state))
        pc.ticks()
        pc.menu()
        pcs.append(pc)
    room = Room(*pcs)
    room.run(only=pcs[:1])
    room.talk()
    room.door(pcs[1])
    assert len(said_of_it(pcs[1])) == 1
    pcs[1].go("LEVEL")
    assert pcs[1].value("tutorial_state") == 4
    if then == "another door":
        pcs[1].go("LEVEL")
        dies(room)
    else:
        room.out(pcs[1])
        assert pcs[1].value("tutorial_state") == 4
    room.leave(pcs[1])
    pcs[1].go("MENU")
    assert pcs[1].value("tutorial_state") == 4 and len(said_of_it(pcs[1])) == 1
    pcs[1].close()
    # (all of it is in their own save, which the game writes as they die. It has not been at that yet, as if they had played by themselves)
    assert pcs[1].value("tutorial_state") == (4 if then == "another door" else 1)


def test_who_comes_into_a_tutorial_at_a_door():
    pcs = [new(1, 1), new(2, 1)]
    room = Room(*pcs)
    third = new(3, 0)
    room.come(third)
    visits(room)
    room.run(only=pcs, at=TUTORIAL)
    room.talk()
    room.door(third)
    for pc in room.pcs:
        for screen in ("LEVEL", "TRANSITION", "LEVEL"):
            pc.go(screen)
    dies(room)
    assert visits(room) == [FIRST] * 3
    room.leave(third)
    assert own(third) == 0


@pytest.mark.parametrize("server", [False, True])
def test_the_simulation_servers_game(server):
    """It is in no roster, plays the run like everybody, and has nobody who could ever go through that door."""
    pc = new(1, 0)
    pc.rt.globals()["Network"]["isServer"] = pc.rt.eval("function() return %s end" % str(server).lower())
    lobby(pc, 5, 1, 2)
    pc.go("CAMP")
    pc.rt.eval("begins_a_run")(1, server, False, None, 1, 2)
    pc.rt.execute("inRun = false; SaveShare.restoreOwn(); inRoom = false")
    pc.go("MENU")
    assert pc.value("tutorial_state") == (4 if server else 0)


@pytest.mark.parametrize("ticked", [(), (FILES,), (SCRIPT,)])
def test_where_nobody_has_anything_to_share(ticked):
    """No mod is hosted, or the host's has nothing. Then each of them plays on their own, and the door is shut all the same."""
    pcs = []
    for n, state in ((1, 0), (2, 2)):
        pc = Pc(keeps=())
        pc.put(SAV, game("the player %d" % n, tutorial_state=state))
        pc.own(FILES, game("hd as installed", tutorial_state=state), file=SAV)
        pc.ticks(*ticked)
        pc.menu()
        assert pc.value("tutorial_state") == state
        pcs.append(pc)
    room = Room(*pcs)
    room.run()
    for pc in pcs:
        pc.go("LEVEL")
        assert pc.value("tutorial_state") == 4
    dies(room)
    for pc in pcs:
        room.leave(pc)
        assert own(pc) == 4


def test_a_run_from_the_death_screen():
    """Each player's own is in force there, and the run begins from it."""
    pcs = [new(1, 0), new(2, 0)]
    room = Room(*pcs)
    visits(room)
    room.run(at=TUTORIAL)
    dies(room)
    room.run()
    for pc in pcs:
        assert pc.value("tutorial_state") == 4 and "tutorial_state" not in pc.memory
        pc.go("LEVEL")
        assert pc.value("tutorial_state") == 4
    dies(room)
    for pc in pcs:
        room.leave(pc)
        assert own(pc) == 4


# ------------------------------------------------------------------- the player's file


def test_the_game_is_closed_in_the_middle_of_that_run():
    """It has not written its save since. What was noted as the floor was loaded brings a guest's back (`mo_fields`). The host's is as far as the
    game itself has written it, as it is without us, and their next run ends it."""
    first, second = pcs = [new(1, 0), new(2, 0)]
    room = Room(*pcs)
    visits(room)
    room.run()
    for pc in pcs:
        pc.go("LEVEL")
    second.start(killed=True)
    assert second.value("tutorial_state") == 4
    second.menu()
    assert visit(second) == MANY


def foreign(pc):
    """Does it say that the file has somebody else's values in it?"""
    return [line for line in pc.said if "the unlocks of somebody in a room" in line]


@pytest.mark.parametrize("host", [0, 4])
@pytest.mark.parametrize("state", [0, 1, 2, 3])
@pytest.mark.parametrize("auto", [False, True])
def test_the_game_is_closed_before_it_has_written_that(auto, state, host):
    """They leave that run without dying, and close the game from the main menu. Its file is from before the run, and it is the player's own: what
    is less in it is only what we have ended ourselves. It was taken for somebody else's, and then it could not be synced (found by a reviewer
    before dev137 was given out). It is so for as many starts as it takes until the game writes."""
    first, second = pcs = [old(1) if host == 4 else new(1, host), new(2, state)]
    room = Room(*pcs)
    visits(room)
    room.run()
    for pc in pcs:
        pc.go("LEVEL")
    room.leave(second)
    second.menu()
    before = second.file(PLACE + SAV)
    second.rt.globals()["autoSync"] = auto
    for _ in range(3):
        second.close()
        assert second.value("tutorial_state") == 4 and not foreign(second)
        assert len([line for line in second.said if "prologue" in line]) == 1
        if auto:
            second.menu()
            second.frames(60, 100)
            assert "could not" not in second.rt.eval("SaveShare.lastResult()")
        else:
            assert "could not" not in second.sync()
        assert second.file(PLACE + SAV) == before and second.own(FILES, file=SAV) == before
        assert visit(second) == MANY
    assert second.ours("savegame.sav.%s.mo_fields" % FILES) is not None
    second.plays("they have played by themselves", plays=1, deaths=1)
    for _ in range(2):
        second.close()
        assert second.value("tutorial_state") == 4 and not foreign(second)
        assert second.ours("savegame.sav.%s.mo_fields" % FILES) is None
        assert not [line for line in second.said if "prologue" in line]


NOTE = "savegame.sav.%s.mo_fields" % FILES


def before_the_game_has_written(state=1):
    """Somebody has been in a real run for the first time and has closed the game since. Their file is as it was before it."""
    first, second = pcs = [old(1), new(2, state)]
    room = Room(*pcs)
    visits(room)
    room.run()
    for pc in pcs:
        pc.go("LEVEL")
    room.leave(second)
    second.close()
    assert second.value("tutorial_state") == 4 and second.ours(NOTE) is not None
    return second


def test_evenings_alone_before_the_game_has_written_that():
    """They reach something and close the game in the middle of a run, so it does not write that either. It is lost, as it is without us. But the note
    of what is theirs grew along with it, and so their file was taken for somebody else's, and was not synced (found by a reviewer before dev137 was
    given out)."""
    pc = before_the_game_has_written()
    note = pc.ours(NOTE)
    for n in range(2):
        pc.go("CAMP")
        pc.go("LEVEL")
        pc.gets(deepest_area=3, shortcuts=1)
        pc.go("TRANSITION")
        pc.go("LEVEL")
        pc.close()
        assert (pc.value("tutorial_state"), pc.value("deepest_area"), pc.value("shortcuts")) == (4, 1, 0)
        assert not foreign(pc) and pc.ours(NOTE) == note and "could not" not in pc.sync()
    pc.go("LEVEL")
    pc.gets(deepest_area=3, shortcuts=1)
    pc.go("DEATH")
    for n in range(2):
        pc.close()
        assert (pc.value("tutorial_state"), pc.value("deepest_area"), pc.value("shortcuts")) == (4, 3, 1)
        assert not foreign(pc) and pc.ours(NOTE) is None and "could not" not in pc.sync()


@pytest.mark.parametrize("counted", [False, True])
@pytest.mark.parametrize("then", ["alone", "with the room"])
def test_they_reach_just_what_that_host_had(then, counted):
    """...some other evening, and the game writes it before it has counted that run (any script may have it do so). The note that stays had that
    host's in it, so what they had reached themselves was taken for the host's and was gone (found by a reviewer before dev137 was given out)."""
    pc = before_the_game_has_written()
    assert "shortcuts" not in pc.ours(NOTE) and pc.value("shortcuts") == 0
    if then == "alone":
        pc.go("CAMP")
    else:
        room = Room(pc, new(3))
        visits(room)
        room.run()
    if counted:
        pc.gets(plays=pc.value("plays") + 1)
    pc.go("LEVEL")
    pc.gets(shortcuts=old(1).value("shortcuts"))
    pc.go("TRANSITION")
    pc.go("LEVEL")
    pc.rt.execute("gameSaves()")
    for n in range(2):
        pc.start(killed=True)
        assert pc.value("shortcuts") == old(1).value("shortcuts") > 0 and pc.value("tutorial_state") == 4
        assert not foreign(pc) and pc.ours(NOTE) is None


def test_the_mod_by_itself_before_the_game_has_written_that():
    """...and after an evening alone in which the mod has saved something. What they reach there counts when they come back, as always."""
    pc = before_the_game_has_written()
    pc.go("LEVEL")
    pc.gets(deepest_area=3)
    pc.reach(FILES, "a record")
    pc.go("LEVEL")
    pc.close()
    pc.sync()
    pc.own(FILES, game("the mod by itself", plays=5, deaths=5, shortcuts=2, tutorial_state=1), file=SAV)
    pc.own(FILES, "five runs of the mod by itself")
    pc.close()
    pc.close()      # (the game has read the older one before, so it takes one more start)
    assert pc.reached(FILES) == "five runs of the mod by itself"
    assert (pc.value("shortcuts"), pc.value("plays"), pc.value("tutorial_state")) == (2, 5, 4) and not foreign(pc)


@pytest.mark.parametrize("which", ["the save", "all but the note"])
def test_who_begins_anew_right_after_it(which):
    """They have deleted what we have, and the mod has the save that it came with. So the first time in the camp is there again."""
    pc = before_the_game_has_written()
    pc.menu()
    pc.own(FILES, game("hd as installed", tutorial_state=0), file=SAV)
    for name in pc.here:
        if name.startswith(SAV) and (which == "all but the note" and not name.endswith("mo_fields") or name == SAV):
            pc.put(PLACE + name, None)
    for n in range(2):
        pc.start(killed=True)
        pc.menu()
        assert pc.ours(NOTE) is None
    assert pc.value("tutorial_state") == 0 and not foreign(pc)
    assert visit(pc) == FIRST


def test_a_text_comes_into_the_mods_folder_where_there_was_none():
    """...as an update may bring one. It is the save that the note is about, and not that. Else a guest keeps the host's shortcuts for good."""
    host = old(1)
    guest = Pc(ways={SCRIPT: STORY}, keeps=())      # (theirs has never written a text)
    guest.own(FILES, game("hd of player 2", shortcuts=1, characters=3), file=SAV)
    guest.ticks(FILES, SCRIPT)
    guest.menu()
    assert (guest.value("shortcuts"), guest.value("characters")) == (1, 3) and guest.ours("save.dat.%s.mo_kept" % FILES) is None
    room = Room(host, guest)
    visits(room)
    room.run()
    for pc in (host, guest):
        pc.go("LEVEL")
    guest.rt.execute("gameSaves()")                 # with the host's in force
    guest.own(FILES, "the text that an update came with")
    for n in range(2):                              # (and closed again before the game has written anything)
        guest.start(killed=True)
        assert (guest.value("shortcuts"), guest.value("characters")) == (1, 3)
        assert foreign(guest) and guest.ours(NOTE) is not None


@pytest.mark.parametrize("theirs, back", [
    ({"tutorial_state": 0, "shortcuts": 0, "characters": 7}, True),     # less of something else as well
    ({"tutorial_state": 0, "shortcuts": 3, "characters": 7}, True),     # the others' in everything else
    ({"tutorial_state": 4, "shortcuts": 0, "characters": 7}, True),
    ({"tutorial_state": 0, "shortcuts": 1, "characters": 3}, False),    # as it was
])
def test_a_file_with_somebody_elses_values_is_still_known(theirs, back):
    """The game has written it where the host's were in force, and nobody has played since."""
    host, guest = new(1, 0), new(2, 0)
    host.plays("the host", shortcuts=theirs["shortcuts"], characters=theirs["characters"])
    guest.plays("the guest", shortcuts=1, characters=3)
    for pc in (host, guest):
        pc.menu()
    room = Room(host, guest)
    visits(room)
    room.run()
    for pc in (host, guest):
        pc.go("LEVEL")
    guest.gets(tutorial_state=theirs["tutorial_state"])
    guest.rt.execute("gameSaves()")
    if not back:
        guest.put(PLACE + SAV, guest.file(PLACE + SAV).replace("shortcuts=%d" % theirs["shortcuts"], "shortcuts=1"))
    guest.start(killed=True)
    assert [guest.value(name) for name in ("tutorial_state", "shortcuts", "characters")] == [4, 1, 3]
    assert bool(foreign(guest)) is back
    assert ("could not" in guest.sync()) is back


def test_nothing_else_of_the_players_save_changes():
    """And no file is written because of it."""
    pcs = [new(1, 0), new(2, 0)]
    for n, pc in enumerate(pcs, 1):
        pc.plays("saved by player %d" % n, shortcuts=n, characters=n, plays=n)
        pc.menu()
    room = Room(*pcs)
    visits(room)
    disks = [pc.file(SAV) for pc in pcs]
    saves = [pc.rt.eval("saves") for pc in pcs]
    room.run()
    assert [pc.rt.eval("saves") for pc in pcs] == saves and [pc.file(SAV) for pc in pcs] == disks
    dies(room)
    for n, pc in enumerate(pcs, 1):
        room.leave(pc)
        pc.go("MENU")
        assert (pc.value("shortcuts"), pc.value("characters"), pc.value("plays")) == (n, n, n)
        assert pc.memory.startswith("saved by player %d | " % n)


def test_a_game_that_does_not_have_it():
    """Or whose number cannot be read. Nothing goes wrong with the run."""
    pcs = [new(1, 0), new(2, 0)]
    for pc in pcs:
        pc.rt.execute("savegame.tutorial_state = nil")
    room = Room(*pcs)
    room.run()
    for pc in pcs:
        pc.go("LEVEL")
        assert pc.value("tutorial_state") is None
    room.talk()


def test_it_says_so_once():
    pcs = [new(1, 1), new(2, 0)]
    room = Room(*pcs)
    visits(room)
    for _ in range(3):
        room.run()
        dies(room)
    for pc in pcs:
        lines = [line for line in pc.said if "prologue" in line]
        assert len(lines) == 1, lines


@pytest.mark.parametrize("host, guest, hosts, guests", [
    (0, 1, "at 0 of 4 in what the run is played on, and at 0 in our own save", "at 0 of 4 in what the run is played on, and at 1 in our own save"),
    (4, 2, None, "at 2 of 4 in our own save"),
    (2, 4, "at 2 of 4 in what the run is played on, and at 2 in our own save", "at 2 of 4 in what the run is played on"),
])
def test_it_says_what_it_has_ended(host, guest, hosts, guests):
    """...and nothing of what was over already."""
    pcs = [old(n) if state == 4 else new(n, state) for n, state in ((1, host), (2, guest))]
    room = Room(*pcs)
    visits(room)
    room.run()
    for pc, says in zip(pcs, (hosts, guests)):
        lines = [line for line in pc.said if "prologue" in line]
        assert len(lines) == (says is not None), lines
        assert says is None or lines[0].endswith("(it was %s)" % says), lines


def test_it_says_it_where_nobody_has_anything_to_share():
    pcs = []
    for n in (1, 2):
        pc = Pc(keeps=())
        pc.put(SAV, game("the player %d" % n, tutorial_state=0))
        pc.ticks()
        pc.menu()
        pcs.append(pc)
    Room(*pcs).run()
    for pc in pcs:
        line, = [line for line in pc.said if "prologue" in line]
        assert line.endswith("(it was at 0 of 4 in our own save)"), line


# -------------------------------------------------------- whole games, and the real relay


SAVES = {n: {"save.dat.some.mod.mo_kept": "save of %d" % n} for n in range(6)}


def whole(monkeypatch, states, door=None, **more):
    """The run begins at that door: the relay hears it from the host, and tells everybody."""
    room = Bench(monkeypatch, players=len(states), hosted=True, player_files=SAVES, server_files=SAVES[5], **more)
    for g, state in zip(room.players, states):
        g.rt.execute("savegame.tutorial_state = %d" % state)
    if door is not None:
        room.players[0].rt.execute("""
            local ask = Network.requestStart
            function Network.requestStart() return ask({ %d, %d, %d }) end""" % door)
    room.play = walks
    room.start()
    room.floor(1)
    return room


@pytest.mark.parametrize("server", [False, True])
@pytest.mark.parametrize("door", [None, TUTORIAL])
def test_with_the_relay(monkeypatch, door, server):
    states = [0, 2, 4]
    room = whole(monkeypatch, states, door, server=server)
    want = [4] * 3 if door is None else [0] * 3
    assert [int(g["savegame.tutorial_state"]) for g in room.players] == want
    room.floor(3)
    new = room.newcomer(files=SAVES[4])
    new.rt.execute("savegame.tutorial_state = 1")
    screen = comes_in(room, new)
    assert int(new["savegame.tutorial_state"]) == want[0]
    room.floor(screen + 2, 60)
    for g, state in zip(room.players, [*states, 1]):
        g.rt.execute("Network.leave()")
        room.run(0.5)
        assert int(g["savegame.tutorial_state"]) == (4 if door is None else state)
    room.check()


@pytest.mark.parametrize("server", [False, True])
def test_with_the_relay_and_a_restart(monkeypatch, server):
    """It goes to where the run has begun, so a restart of a tutorial is the tutorial again."""
    for door, want in ((TUTORIAL, 1), (None, 4)):
        room = whole(monkeypatch, [1, 0], door, server=server)
        room.restart()
        room.floor(1)
        assert [int(g["savegame.tutorial_state"]) for g in room.players] == [want] * 2
        room.check()


@pytest.mark.parametrize("server", [False, True])
@pytest.mark.parametrize("again", [False, True])
def test_with_the_relay_and_a_floor_that_came_out_different(monkeypatch, again, server):
    """They are out of the run again before they were really in it."""
    room = whole(monkeypatch, [0, 2], server=server)
    new = room.newcomer(files=SAVES[4])
    new.rt.execute("savegame.tutorial_state = 1; " + OTHER_FLOOR)
    in_the_camp_again(room, new)
    if again:
        room.floor(comes_in(room, new) + 2, 60)
    new.rt.execute("Network.leave()")
    room.run(0.5)
    assert int(new["savegame.tutorial_state"]) == (4 if again else 1)
    room.check()


def test_with_the_relay_and_a_later_floor_that_came_out_different(monkeypatch):
    """...because of something that a mod keeps and that did not come across. The relay has them out of the run for it, as they are."""
    room = whole(monkeypatch, [0, 2], server=False)
    new = room.newcomer(files=SAVES[4])
    new.rt.execute("savegame.tutorial_state = 1")
    room.floor(comes_in(room, new) + 2, 60)
    new.rt.execute(OTHER_FLOOR + "; set_callback(function() otherFloor = true end, ON.PRE_LOAD_SCREEN)")
    in_the_camp_again(room, new, 90)
    new.rt.execute("Network.leave()")
    room.run(0.5)
    assert int(new["savegame.tutorial_state"]) == 4


@pytest.mark.parametrize("how", ["left", "too slow, and the others restart"])
def test_with_the_relay_and_a_machine_that_is_slow(monkeypatch, how):
    """It is still loading the floor behind that door."""
    room = whole(monkeypatch, [0, 2], server=False)
    new = room.newcomer(files=SAVES[4], load_ms=8000 if how == "left" else 45_000)
    new.rt.execute("savegame.tutorial_state = 1")
    room.until(lambda: new["Network.isInRun()"], 60)
    if how != "left":
        room.until(lambda: room.said("could not come in: their game was not there in time"), 60)
        room.restart()
        room.until(lambda: new["state.screen"] == 11 and not new["Network.isInRun()"], 60)
    new.rt.execute("Network.leave()")
    room.run(0.5)
    assert int(new["savegame.tutorial_state"]) == 1
