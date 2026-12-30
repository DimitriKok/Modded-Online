"""Whose progress in the mods counts in a room: who says it, when a game takes it, and what becomes of it when the players change.

A mod that goes by what is reached in it builds another world for each player. So everybody plays on one player's: that of
whoever opened the room. It was said once, to whoever came. So two games were on two of them as soon as something was reached
or bought in between, and after a crash the room went on with somebody else's (dev132 and before). Now it is said again before every start, and to
whoever comes into a run right before the run itself. See "in a room" in src/saveShare.lua.

What a PC keeps of an evening like that is in tests/test_save_share.py, on the same PCs (tests/save_pc.py).

Run:  python -m pytest tests/test_whose_progress.py -q
"""

from __future__ import annotations

import pytest

import whole_game
from party import Party
from player_rooms import Bench, bend_all, stands
from save_pc import FILES, OTHER, SCRIPT, Pc, Room, source
from test_joins import comes_in, walks
from test_restart_at_a_door import PRESS
from test_restart_at_the_end import DOWN
from test_save_share import comes, guest, lobby, nothing_of, own, parts, player, said, sends

KEPT = "save.dat.%s.mo_kept" % SCRIPT


def on(room):
    """What the script's save is on, on every PC."""
    return [pc.reached(SCRIPT) for pc in room.pcs]


def everybody(room, screen):
    for pc in room.pcs:
        pc.go(screen)


def changes(pc, what, name=SCRIPT):
    """In a level, or in the camp: a shop there, or the mod's own settings."""
    pc.rt.eval("function(name, what) reached[name] = what end")(name, what)


def party(*numbers):
    room = Room(*[player(n) for n in numbers or (1, 2, 3)])
    everybody(room, "CAMP")
    room.talk()
    return room


def plays_on(room, what):
    """A run in which something is reached, up to the death of everybody, and everybody is in the camp again."""
    room.run()
    for pc in room.running:
        pc.reach(SCRIPT, what)
    ends(room)


def plays_until(room, what, begins=None):
    """...and the run goes on. It begins here if none is on."""
    if begins is None and not room.running:
        room.run()
    for pc in room.running:
        pc.reach(SCRIPT, what)
    room.talk()


def ends(room):
    for pc in room.running:
        pc.go("DEATH")
    room.run(False)
    everybody(room, "CAMP")
    room.talk()


# ------------------------------------------------------------------ from one run to the next


@pytest.mark.parametrize("who", [0, 1])
def test_something_is_bought_in_the_camp(who):
    """There everybody is by themselves. Until dev132 the run then began on two different ones."""
    room = party(1, 2)
    changes(room.pcs[who], "randomizer of player 1, and an upgrade")
    room.run()
    everybody(room, "LEVEL")
    assert on(room) == ["randomizer of player 1" + (", and an upgrade" if who == 0 else "")] * 2


def test_somebody_has_not_heard_what_was_said_as_they_came():
    """They ask for it after some seconds. Nothing has changed, and it goes out all the same."""
    first, second = player(1), player(2)
    room = Room(first)
    room.deaf = {second}
    room.come(second)
    room.deaf = set()
    for _ in range(90):
        for pc in room.pcs:
            pc.frames(1, 100)
        passes_on(room)
    assert on(room) == ["randomizer of player 1"] * 2


@pytest.mark.parametrize("size, seconds", [(0, 3), (100_000, 5)])
def test_it_does_not_go_out_at_every_change(size, seconds):
    """Somebody tries on one thing after the other in the camp. A start gets the last one in any case."""
    pc = player(1)
    pc.go("CAMP")
    lobby(pc, 1, 1, 2)
    began = pc.rt.eval("get_ms()")
    for n in range(8 * seconds):
        pc.reach(SCRIPT, "x" * size + "upgrade %d" % n)
        pc.frames(5, 100)
    most = 1 + (pc.rt.eval("get_ms()") - began) / (1000 * seconds)
    assert most > 5 and most - 2 < sum(part["i"] == 1 for part in payloads(pc)) <= most


def test_it_is_taken_once():
    """What somebody changes there for themselves stays, until the host's is said again."""
    room = party(1, 2)
    peer = room.pcs[1]
    changes(peer, "a setting of their own")
    room.talk(20)
    assert peer.reached(SCRIPT) == "a setting of their own"
    assert sum("now on the progress" in line for line in peer.said) == 1


def test_who_waits_in_the_camp_for_the_next_run():
    """They have come into the room while the others play, and are not let in at a door."""
    room = party(1, 2)
    room.run()
    for pc in room.running:
        pc.reach(SCRIPT, "a mile")
    third = player(3)
    room.come(third)
    third.go("CAMP")
    room.talk()
    assert third.reached(SCRIPT) == "a mile", "what the others are on by now"
    for pc in room.running:
        pc.reach(SCRIPT, "ten miles")
    ends(room)
    room.run()
    assert on(room) == ["ten miles"] * 3


def test_somebody_waits_through_two_runs_and_comes_into_the_second_one():
    """What they have heard in the first one is not what the others are on now. (With a large one there is no time to say it once more at the door.)"""
    room = party()
    first, second, third = room.pcs
    room.run(only=[first, second])
    for pc in room.running:
        pc.reach(SCRIPT, "x" * 70_000)
    room.talk(600)
    assert third.reached(SCRIPT)[0] == "x"
    for pc in room.running:
        pc.reach(SCRIPT, "y" * 70_000)
    room.run(only=[first, second])
    room.door(third)
    assert [what[0] for what in on(room)] == ["y"] * 3


def test_and_whoever_opened_the_room_through_the_second_one():
    """They were back after a crash and did not get into the first one. The second one is on theirs, and so they have to be on theirs as well with
    their last try. (What was said about the first one is a large one, as above.)"""
    room = party()
    first, second, third = room.pcs
    room.run()
    room.leave(first, crash=True)
    for pc in room.running:
        pc.reach(SCRIPT, "x" * 70_000)
    first.start(killed=True)
    first.reach(SCRIPT, "y" * 70_000)
    first.menu()
    room.back(first)
    first.go("CAMP")
    room.talk(600)
    room.run(only=[second, third], asks=second)
    room.door(first, tries=0)
    assert [what[0] for what in on(room)] == ["y"] * 3


def test_a_word_of_somebody_who_does_not_have_the_room():
    """They had it a moment ago. Or they have it in a moment, and then it counts."""
    pc = player(3)
    lobby(pc, 3, 1, 2, 3)
    for slot in (1, 2):
        sends(pc, {SCRIPT: "that of player %d" % slot}, slot)
        pc.frames(2)
        assert pc.reached(SCRIPT) == "that of player 1"
    lobby(pc, 3, 2, 3)
    assert pc.reached(SCRIPT) == "that of player 2"


@pytest.mark.parametrize("says, n, counts", [("{ w = 1 }", 4, False), ("{ w = 1 }", 1, True), ("{}", 4, True)])
def test_what_they_had_said_before_they_dropped_out_is_over(says, n, counts):
    """That they have too much to share, for the run after this one. They are there again, as somebody new, and say theirs in a moment."""
    pc = player(3)
    lobby(pc, 3, 1, 2, 3)
    sends(pc, {SCRIPT: "that of player 1"}, 1)
    lobby(pc, 3, 1, 2, 3, started=True)
    pc.rt.execute("takes.saveown(%s, 1)" % says)
    for started in ("true", "false"):
        pc.rt.execute("lobby(3, %s, 1, 2, 3); Network.lobbyPlayers[1].n = %d" % (started, n))
        pc.frames(2)
    assert pc.borrowing != counts and pc.reached(SCRIPT) == ("randomizer of player 3" if counts else "that of player 1")


@pytest.mark.parametrize("what", ["nil", "7", "'nothing'", "{}"])
def test_that_they_have_nothing_is_heard_whatever_else_comes_with_it(what):
    pc = player(2)
    lobby(pc, 2, 1, 2)
    sends(pc, {SCRIPT: "that of player 1"}, 1)
    pc.rt.execute("takes.saveown(%s, 1)" % what)
    assert not pc.borrowing and pc.reached(SCRIPT) == "randomizer of player 2"


@pytest.mark.parametrize("keeps", [True, False])
def test_nobody_says_anything_before_they_have_heard_who_is_there(keeps):
    """Their line was gone for a while, and they are in the room again with another connection. The list that their game has by then is from before,
    and so is the number in it. The others would take that word for one of somebody who has left since."""
    host, peer = player(1), player(2)
    if not keeps:
        host.keeps = ()
        host.install(SCRIPT, "2.0")
        host.ticks(SCRIPT, OTHER)
        host.menu()
    room = Room(host, peer)
    everybody(room, "CAMP")
    room.talk()
    host.rt.execute("inRoom = false")
    host.frames(2)
    host.rt.execute("inRoom, Network.lobbyN, sent = true, nil, {}")
    host.rt.execute("takes.saveask({ s = 1 }, 2)")
    host.frames(20)
    assert host.rt.eval("#sent") == 0
    room.arrives(host)
    room.lobby()
    host.frames(5)
    assert {part["w"] for part in payloads(host) + payloads(host, "saveown")} == {3}
    room.talk()
    assert peer.borrowing == keeps


def test_what_is_reached_belongs_to_who_has_the_room():
    room = party()
    plays_on(room, "a mile")
    plays_on(room, "ten miles")
    assert on(room) == ["ten miles"] * 3
    host, peer, _ = room.pcs
    assert host.ours(KEPT) == "ten miles" and peer.ours(KEPT) == "randomizer of player 2"
    nothing_of(peer, 1)
    room.leave(peer)
    own(peer, 2)


def wipe(room):
    """Everybody in the run dies, and looks at the death screen."""
    for pc in room.running:
        pc.go("DEATH")
    room.run(False)
    room.talk()


@pytest.mark.parametrize("who", [0, 2])
def test_something_is_bought_while_the_others_look_at_the_death_screen(who):
    """Player 1 or 3 is in the camp already, and player 2 presses Quick Restart. Until dev132 that run was on two different ones, and the next too."""
    room = party()
    room.run()
    everybody(room, "LEVEL")
    wipe(room)
    room.pcs[who].go("CAMP")
    room.talk()
    changes(room.pcs[who], "randomizer of player 1, and an upgrade")
    for _ in range(2):
        room.run(asks=room.pcs[1])
        everybody(room, "LEVEL")
        assert on(room) == ["randomizer of player 1" + (", and an upgrade" if who == 0 else "")] * 3


def test_something_is_changed_in_the_camp_by_who_comes_in_at_a_door():
    """The others play on what the mods had as the run began."""
    room = party(1, 2)
    room.run()
    everybody(room, "LEVEL")
    third = player(3)
    room.come(third)
    third.go("CAMP")
    room.talk()
    changes(third, "a setting of their own")
    room.talk(100)
    assert third.reached(SCRIPT) == "a setting of their own"
    room.door(third)
    assert on(room) == ["randomizer of player 1"] * 3


@pytest.mark.parametrize("who", [0, 1, 2])
@pytest.mark.parametrize("asks", [0, 1])
def test_something_is_reached_on_one_game_alone(who, asks):
    """It has parted from the others for a moment, or somebody has changed a setting of the mod. The next run is on what the host has all the same."""
    room = party()
    room.run()
    everybody(room, "LEVEL")
    room.pcs[who].reach(SCRIPT, "a coffin")
    room.run(asks=room.pcs[asks])
    assert on(room) == ["a coffin" if who == 0 else "randomizer of player 1"] * 3


def test_the_room_goes_to_somebody_who_is_on_their_own_in_that_run():
    """The host's word has never reached player 2, who has the room next."""
    room = Room(player(1))
    second, third = player(2), player(3)
    room.deaf = {second}
    room.come(second)
    room.come(third)
    everybody(room, "CAMP")
    room.run()
    everybody(room, "LEVEL")
    assert on(room) == ["randomizer of player 1", "randomizer of player 2", "randomizer of player 1"]
    room.deaf = set()
    room.leave(room.host)
    room.run(asks=third)
    assert on(room) == ["randomizer of player 2"] * 2 and not second.borrowing


@pytest.mark.parametrize("asks", [0, 1])
def test_the_next_host_has_more_than_can_be_shared(asks):
    """So everybody plays on their own, and what the host reaches is theirs."""
    second = player(2)
    second.reach(SCRIPT, "z" * 1_300_000)
    second.menu()
    room = Room(player(1), second, player(3))
    everybody(room, "CAMP")
    room.talk()
    assert on(room) == ["randomizer of player 1"] * 3
    room.leave(room.host)
    for _ in range(2):
        room.run(asks=room.pcs[asks])
        assert [pc.borrowing for pc in room.pcs] == [False, False] and [what[:12] for what in on(room)] == ["z" * 12, "randomizer o"]
    second.reach(SCRIPT, "a mile")
    assert second.ours(KEPT) == "a mile"


def test_nothing_of_that_goes_out():
    """2,200 packets that nobody could use."""
    pc = player(1)
    pc.reach(SCRIPT, "z" * 1_300_000)
    pc.rt.execute("lobby(1, false, 1, 2); Network.lobbyPlayers[1].n = 7")
    pc.frames(5)
    assert said(pc, "savedata") == 0 and payloads(pc, "saveown") == [{"w": 7}], "whose word that is, and for no start in particular"


def test_whoever_has_the_room_has_a_mod_that_keeps_nothing_there():
    """Theirs is another version of it. They say so once. Nobody waits for more than that, and everybody plays on their own."""
    host, peer, third = player(1), player(2), player(3)
    for pc in (host, third):
        pc.keeps = ()
        pc.install(SCRIPT, "2.0")
        pc.ticks(SCRIPT, OTHER)
        pc.menu()
    room = Room(host, peer, third)
    everybody(room, "CAMP")
    room.talk()
    assert not may(peer)
    passes_on(room)
    for pc in room.pcs:
        pc.frames(5)
    assert [payloads(pc, "saveown") for pc in room.pcs] == [[{"w": 1, "s": 1}], [], []]
    room.talk(3)
    assert may(peer) and not peer.borrowing and peer.reached(SCRIPT) == "randomizer of player 2"


def test_the_one_who_had_the_room_has_not_heard_that_the_first_one_is_back():
    """So both of them say theirs for the run. The relay passes on what the one says who has the room."""
    room = party()
    first, second, third = room.pcs
    room.run()
    room.leave(first, crash=True)
    room.talk()
    for pc in room.running:
        pc.reach(SCRIPT, "ten miles")
    first.start(killed=True)
    first.menu()
    room.back(first)
    first.go("CAMP")
    room.talk()
    lobby(second, 2, 2, 3, started=True)
    for order in ((first, second), (second, first)):
        assert not may(third)
        passes_on(room)
        for pc in order:
            pc.frames(3)
            passes_on(room)
        assert may(third)
        room.run(waits=False)
        assert on(room) == ["randomizer of player 1"] * 3
        everybody(room, "LEVEL")
        lobby(second, 2, 2, 3, started=True)


@pytest.mark.parametrize("asks", [0, 1])
@pytest.mark.parametrize("before", [True, False])
def test_somebody_hears_that_the_host_is_back_only_after_what_they_have_said(asks, before):
    """Their game was closed, and they were in the room again within a few seconds. The message that says so was lost on the way to player 3. It comes
    a moment later, and does not take back what the host has said since. `before`: nor had player 3 heard that they were gone."""
    room = party()
    room.run()
    everybody(room, "LEVEL")
    first, second, third = room.pcs
    for pc in room.running:
        pc.reach(SCRIPT, "ten miles")
    heard = third.rt.eval("Network.lobbyPlayers")
    first.start(killed=True)
    first.menu()
    room.leave(first, crash=True)
    if not before:
        heard = third.rt.eval("Network.lobbyPlayers")
    first.reach(SCRIPT, "a mile alone")
    room.back(first)
    third.rt.globals()["Network"]["lobbyPlayers"] = heard
    room.word(room.pcs[asks])
    room.lobby()
    third.frames(2)
    room.run(waits=False)
    assert on(room) == ["a mile alone"] * 3


# ------------------------------------------------------------------ the one who has the room goes


def test_the_next_one_plays_on_their_own_at_once():
    """Whoever opened the room has left it. What is reached from here on is player 2's, so they have to be on what is theirs."""
    room = party()
    plays_on(room, "a mile")
    first = room.host
    room.leave(first)
    room.talk()
    assert on(room) == ["randomizer of player 2"] * 2
    assert any("yours now" in str(v) for v in room.host.rt.eval("toasts").values())
    plays_on(room, "two miles")
    assert on(room) == ["two miles"] * 2
    assert room.host.ours(KEPT) == "two miles" and first.reached(SCRIPT) == "a mile"


def test_not_in_the_middle_of_a_run():
    """The others would be on something else than the floor is built from."""
    room = party()
    room.run()
    for pc in room.running:
        pc.reach(SCRIPT, "a mile")
    room.leave(room.host)
    room.talk()
    assert on(room) == ["a mile"] * 2
    for pc in room.running:
        pc.reach(SCRIPT, "two miles")
    assert "two miles" not in room.host.disk.values()
    ends(room)
    assert on(room) == ["randomizer of player 2"] * 2


def test_after_a_crash_they_stay_on_it():
    """Whoever has crashed is back in a moment, and it is theirs. Two minutes later nobody expects them any more."""
    room = party()
    plays_on(room, "a mile")
    room.leave(room.host, crash=True)
    room.talk()
    assert on(room) == ["a mile"] * 2
    plays_on(room, "two miles")
    assert on(room) == ["two miles"] * 2 and "two miles" not in room.host.disk.values()
    room.awaits = False     # as the relay says it
    room.lobby()
    room.talk(100)
    assert on(room) == ["randomizer of player 2"] * 2


def test_the_relay_does_not_say_whether_they_may_be_back():
    """One from before 1.0.37 says nothing. The game counts by itself then."""
    room = party()
    room.old = True
    room.leave(room.host, crash=True)
    room.talk()
    for pc in room.pcs:
        pc.frames(120, 990)
    room.talk()
    assert on(room) == ["randomizer of player 1"] * 2
    for pc in room.pcs:
        pc.frames(3, 1000)
    room.talk()
    assert on(room) == ["randomizer of player 2"] * 2


def test_whoever_opened_it_is_back():
    """They have it again, whenever that is (Room.ranks in server/server.py), with what is in their own file."""
    room = party()
    plays_on(room, "a mile")
    first = room.host
    room.leave(first, crash=True)
    room.talk()
    plays_on(room, "two miles")
    first.start(killed=True)
    first.menu()
    room.back(first)
    assert on(room) == ["a mile"] * 3 and not first.borrowing
    everybody(room, "CAMP")
    plays_on(room, "three miles")
    assert first.ours(KEPT) == "three miles"


@pytest.mark.parametrize("crash", [False, True])
def test_everybody_else_goes(crash):
    """Who is alone in the room plays for themselves, and what they reach there has to be theirs."""
    room = party(1, 2)
    first, second = room.pcs
    room.leave(first, crash=crash)
    room.talk()
    assert second.reached(SCRIPT) == "randomizer of player 2" and not second.borrowing
    assert second.rt.eval("SaveShare.mayStart()")
    plays_on(room, "alone")
    assert second.ours(KEPT) == "alone"


@pytest.mark.parametrize("crash", [False, True])
@pytest.mark.parametrize("asked", [False, True])
def test_and_in_the_middle_of_a_run(crash, asked):
    """The last one does not change on that floor either, only after the run. `asked`: whoever has left was about to restart it."""
    room = party(1, 2)
    room.run()
    everybody(room, "LEVEL")
    first, second = room.pcs
    if asked:
        assert not may(first)
        passes_on(room)
    room.leave(first, crash=crash)
    room.talk()
    assert second.reached(SCRIPT) == "randomizer of player 1" and second.borrowing
    ends(room)
    assert second.reached(SCRIPT) == "randomizer of player 2" and not second.borrowing


def test_the_host_goes_as_the_run_is_about_to_begin():
    """What they have said is not whole, and the next one says all of it again before the run may begin."""
    room = party()
    first = room.host
    first.reach(FILES, "x" * 9000)
    assert not first.rt.eval("SaveShare.mayStart()")
    for _ in range(2):
        first.frames(1)
        room.hears()
    room.tells()
    room.leave(first)
    room.run()
    assert on(room) == ["randomizer of player 2"] * 2
    assert [pc.reached(FILES) for pc in room.pcs] == ["hdmod of player 2"] * 2


# ------------------------------------------------------------------ before a run begins


def may(pc, ms=0):
    """Asked in every frame, for so long or until it may."""
    for _ in range(ms // 16):
        if pc.rt.eval("SaveShare.mayStart()"):
            return True
        pc.frames(1)
    return bool(pc.rt.eval("SaveShare.mayStart()"))


def passes_on(room):
    """What has been said gets to everybody, and nobody's game goes on meanwhile."""
    room.hears()
    room.tells()


def payloads(pc, kind="savedata"):
    """The parts that they have said and nobody has heard yet, or something else."""
    return [dict(pc.rt.eval("sent[%d].payload" % n)) for n in range(1, int(pc.rt.eval("#sent")) + 1)
            if pc.rt.eval("sent[%d].kind" % n) == kind]


def test_nobody_waits_for_who_is_alone():
    pc = player(1)
    assert may(pc)
    lobby(pc, 1, 1)
    assert may(pc) and said(pc, "saveask") == said(pc, "savedata") == 0
    pc.frames(5)
    assert not any("nobody else is in the room" in line for line in pc.said), "there is nothing to go back from"


def test_the_servers_game_has_to_have_it_too():
    """It builds the same floors. In a lobby it is not among the players."""
    pc = player(1)
    lobby(pc, 1, 1)
    pc.rt.execute("Network.lobbySim = { slot = 5 }")
    pc.frames(5)
    assert said(pc, "savedata") == 1 and not may(pc)


def test_nor_where_no_mod_keeps_anything():
    room = Room(player(1, OTHER), player(2, OTHER))
    assert all(may(pc) and said(pc, "saveask") == 0 for pc in room.pcs)


@pytest.mark.parametrize("who", [0, 1])
def test_a_run_waits_until_everybody_has_it(who):
    """Whichever game is about to ask for one asks the host first. The start is said after the host's word, and comes to everybody in that order."""
    host, peer = player(1), player(2)
    room = Room(host, peer)
    asks = room.pcs[who]
    changes(host, "an upgrade")
    assert not may(asks)
    passes_on(room)
    assert not may(asks)
    host.frames(2)
    room.hears()
    line, room.deaf = list(room.line), {host, peer} - {asks}
    room.tells()
    assert may(asks), "it has come to the one who asks, so it is on its way to the others too"
    room.line, room.deaf = line, {asks}
    room.tells()
    room.deaf = set()
    room.run(waits=False)
    assert on(room) == ["an upgrade"] * 2


def test_so_does_a_restart_in_the_middle_of_a_run():
    """One game alone has reached something, so the two are not on the same."""
    room = party(1, 2)
    room.run()
    everybody(room, "LEVEL")
    room.pcs[1].reach(SCRIPT, "ten miles")
    assert not may(room.pcs[1])
    room.run(asks=room.pcs[1])
    assert on(room) == ["randomizer of player 1"] * 2


def test_somebody_drops_out_of_the_run_as_a_restart_waits():
    """They hear what this run is played on, a part now and then. The restart waits for what the next one is played on, and for no more."""
    room = party()
    host, _, third = room.pcs
    changes(host, "x" * 9000)
    room.run()
    everybody(room, "LEVEL")
    assert not may(host)
    passes_on(room)
    host.frames(2)
    assert 1 <= len(payloads(host)) < 16
    room.out(third)
    for _ in range(6):
        passes_on(room)
        host.frames(1)
    assert any(part.get("r") for part in payloads(host)), "that is still on its way"
    assert may(host)


def test_nothing_is_said_for_the_next_run_as_this_one_begins():
    """The relay says it with one message, and who is in the room with another one. The first floor needs the line for itself."""
    room = party(1, 2)
    room.run()
    host = room.host
    host.rt.execute("sent = {}; Network.roomStarted = false")
    host.frames(5)
    assert said(host, "savedata") == 0


def test_nor_does_anybody_take_it_then():
    """Somebody restarts at once, and that the first run is on has not come from the relay yet."""
    room = party(1, 2)
    room.run()
    everybody(room, "LEVEL")
    first, second = room.pcs
    changes(first, "an upgrade")
    second.rt.execute("Network.roomStarted = false")
    room.word(asks=second)
    room.talk(2)
    assert second.reached(SCRIPT) == "randomizer of player 1"
    room.run(waits=False)
    assert on(room) == ["an upgrade"] * 2


@pytest.mark.parametrize("who", [0, 1])
@pytest.mark.parametrize("heard", ["before the question", "after it"])
def test_what_the_host_has_said_before_that_is_no_answer(who, heard):
    """All of it has gone out and is still on its way as somebody asks. By then it is something else already."""
    room = party(1, 2)
    host, asks = room.host, room.pcs[who]
    host.reach(SCRIPT, "x" * 9000)
    host.go("CAMP")
    while not any(part["n"] == part["i"] > 10 for part in payloads(host)):
        host.frames(1)
    room.hears()
    changes(host, "y" * 9000)
    assert not may(asks)
    if heard == "after it":     # the question gets to the relay before the last part
        *line, last = room.line
        room.line = line
        room.hears()
        room.line.append(last)
    passes_on(room)
    assert not may(asks)
    room.word(asks)
    room.run(waits=False)
    assert on(room) == ["y" * 9000] * 2


@pytest.mark.parametrize("who", [0, 1])
def test_nor_that_they_had_too_much_to_share(who):
    """They say it anew for every start. If it is still so, nobody waits any longer."""
    host, peer = player(1), player(2)
    host.reach(SCRIPT, "z" * 1_300_000)
    room = Room(host, peer)
    asks = room.pcs[who]
    assert not may(asks)
    asks.rt.execute("takes.saveown({ w = 1 }, 1)")      # it was still on its way
    assert not may(asks)
    passes_on(room)
    host.frames(1)
    passes_on(room)
    assert may(asks)
    room.run(waits=False)
    assert not peer.borrowing and peer.reached(SCRIPT) == "randomizer of player 2"


def test_a_start_that_comes_later_asks_again():
    """The first one was not answered, or somebody took their word back. It is another moment, and something may have changed by then."""
    host, peer = player(1), player(2)
    room = Room(host, peer)
    for what in ("an upgrade", "two upgrades"):
        changes(host, what)
        assert not may(peer)
        room.word(asks=peer)
        assert peer.reached(SCRIPT) == what
    assert not may(peer)
    room.talk(4)                    # it is there, and nobody looks at it any more
    peer.frames(100)
    changes(host, "three upgrades")
    assert not may(peer)
    room.word(asks=peer)
    assert peer.reached(SCRIPT) == "three upgrades"


@pytest.mark.parametrize("who", [0, 1])
def test_somebody_comes_as_it_is_about_to_begin(who):
    """They have not heard it, or only the end of it. So it is asked for once more."""
    room = Room(player(1), player(2))
    asks, third = room.pcs[who], player(3)
    assert not may(asks)
    room.talk(3)
    room.come(third, talk=False)
    assert not may(asks)
    room.talk(3)
    assert may(asks) and on(room) == ["randomizer of player 1"] * 3


def in_two_halves(room):
    """What is on its way by now gets there, the second half of it after what happens in between."""
    room.hears()
    half = len(room.line) // 2
    for line in (room.line[:half], room.line[half:]):
        room.line = line
        room.tells()
        yield


@pytest.mark.parametrize("who", [0, 1])
def test_somebody_comes_in_the_middle_of_the_answer(who):
    """All of it had gone out before the host heard of them, and they get the end of it only. So it is no answer for whoever knows that they are there."""
    room = party(1, 2)
    asks, third, large = room.pcs[who], player(3), "x" * 9000
    changes(room.host, large)
    assert not may(asks)
    passes_on(room)
    room.host.frames(5)
    assert [part["i"] for part in payloads(room.host)] == list(range(1, 17))
    rest = in_two_halves(room)
    next(rest)
    room.come(third, talk=False)
    assert not may(asks)
    next(rest)
    assert not may(asks) and third.reached(SCRIPT) == "randomizer of player 3"
    room.word(asks)
    room.run(waits=False)
    assert on(room) == [large] * 3


def knows_of(room, pc, *pcs):
    """The last message about who is in the room that has come to them names these."""
    pc.rt.eval("lobby")(pc.slot, bool(room.running), *[one.slot for one in pcs])
    pc.rt.eval("function(...) for i, n in ipairs({ ... }) do Network.lobbyPlayers[i].n = n end end")(*[one.came for one in pcs])


def test_the_host_hears_later_that_somebody_has_come():
    """They answer the question and cannot know that it does not go for everybody. What they say when they have heard of them does."""
    room = party(1, 2)
    host, asks = room.pcs
    room.come(player(3), talk=False)
    knows_of(room, host, host, asks)
    assert not may(asks)
    room.talk(3)
    assert not may(asks), "whoever asks does not know whether they were there"
    room.lobby()
    assert not may(asks)
    room.talk(3)
    assert may(asks)
    room.run(waits=False)
    assert on(room) == ["randomizer of player 1"] * 3


def asks_for(room, asks, ms):
    """They want a run to begin, and everything that is said comes to everybody. How often they have asked in that time, and whether it has begun."""
    times, until = 0, asks.rt.eval("get_ms()") + ms
    while asks.rt.eval("get_ms()") < until:
        begins = may(asks)
        times += said(asks, "saveask")
        if begins:
            return times, True
        room.talk(1)
    return times, False


@pytest.mark.parametrize("where", ["in the camp", "in a run"])
def test_the_host_hears_it_only_after_their_answer(where):
    """What said so to them was lost, and is said again. In a run they say nothing by themselves, and that answer was all that came. So whoever asks
    does it again, once a second."""
    room = party(1, 2)
    host, asks = room.pcs
    if where == "in a run":
        room.run()
        everybody(room, "LEVEL")
    room.come(player(3), talk=False)
    knows_of(room, host, host, asks)
    times, begins = asks_for(room, asks, 3500)
    assert 3 <= times <= 4 and not begins
    room.lobby()
    times, begins = asks_for(room, asks, 1500)
    assert times <= 2 and begins
    room.run(waits=False)
    assert on(room) == ["randomizer of player 1"] * 3


def test_nobody_asks_again_as_long_as_no_answer_has_come():
    """It is on its way, and the question is an event: that comes to everybody in the end."""
    room = party(1, 2)
    host, asks = room.pcs
    changes(host, "an upgrade")
    assert not may(asks, 9000) and said(asks, "saveask") == 1


def test_and_once_for_each_answer():
    """A large one takes longer than the second after which it asks again. A question that comes as it is through would have the host say all of it
    another time, for nothing."""
    room = party(1, 2)
    host, asks = room.pcs
    changes(host, "x" * 300_000)
    room.come(player(3), talk=False)
    knows_of(room, host, host, asks)
    times, begins = asks_for(room, asks, 9000)
    answers = sum("for the next run" in line for line in host.said)
    assert not begins and answers >= 3 and times <= answers + 1


@pytest.mark.parametrize("rounds", [24, 30, 56])
def test_nor_do_they_ask_who_has_the_room_after_that(rounds):
    """The host leaves after such an answer. The next one has heard the question as well and says theirs by themselves, all of it once."""
    second = player(2)
    second.reach(SCRIPT, "z" * 40_000)
    second.menu()
    room = Room(player(1), second, player(3))
    everybody(room, "CAMP")
    room.talk(400)
    host, heir, asks = room.pcs
    room.come(player(4), talk=False)
    knows_of(room, host, host, heir, asks)
    for _ in range(rounds):
        assert not may(asks)
        room.talk(1)
    said(asks, "saveask")
    room.leave(host)
    assert asks_for(room, asks, 5000) == (0, True)
    room.talk(200)
    assert sum("goes out" in line for line in heir.said) == 1


def test_nor_for_ever():
    """The host never hears of them, and gives the same answer every time."""
    room = party(1, 2)
    host, asks = room.pcs
    room.run()
    everybody(room, "LEVEL")
    room.come(player(3), talk=False)
    knows_of(room, host, host, asks)
    times, begins = asks_for(room, asks, 68_000)
    assert 30 <= times <= 36 and not begins
    times, begins = asks_for(room, asks, 4000)
    assert times == 0 and begins and any("The run starts without it" in line for line in asks.said)


def test_nor_does_it_wait_for_somebody_who_has_gone_again():
    """The host has never heard of them."""
    room = party(1, 2)
    host, asks = room.pcs
    third = player(3)
    room.come(third, talk=False)
    knows_of(room, host, host, asks)
    assert not may(asks)
    room.talk(3)
    assert not may(asks)
    room.leave(third)
    assert may(asks)


@pytest.mark.parametrize("who", [0, 1])
def test_somebody_else_comes_in_the_place_of_one_who_leaves_then(who):
    """One lobby message says both, so there are as many as before, in the same slots. The new one has not heard the beginning of it."""
    room = party()
    asks, large = room.pcs[who], "x" * 9000
    changes(room.host, large)
    assert not may(asks)
    passes_on(room)
    room.host.frames(2)
    assert 1 <= len(payloads(room.host)) < 16
    passes_on(room)
    room.pcs.pop()
    room.come(player(4), talk=False)
    room.word(asks)
    room.run(waits=False)
    assert room.pcs[2].slot == 3 and on(room) == [large] * 3


@pytest.mark.parametrize("who", [0, 1])
def test_somebody_comes_as_the_next_hosts_first_word_is_on_its_way(who):
    """It gets to everybody whole. The host says another one because of who has come, and the run begins before that is through."""
    room = party()
    plays_until(room, "a mile")
    room.leave(room.host)
    host, peer = room.pcs
    asks = room.pcs[who]
    assert on(room) == ["a mile"] * 2 and not may(asks)
    passes_on(room)
    host.frames(2)
    room.hears()
    room.come(player(4), talk=False)
    host.frames(1)
    assert not may(asks)
    room.tells()
    room.word(asks)
    room.run(waits=False, only=[host, peer])
    assert on(room)[:2] == ["randomizer of player 2"] * 2


@pytest.mark.parametrize("who", [0, 1])
def test_a_start_does_not_wait_for_ever(who):
    """An event is said until it is acknowledged, and whoever has the room is out of it if they are not heard. So this is a relay that does not
    pass it on, or a fault of ours. Nobody plays on it then."""
    room = Room(player(1), player(2))
    asks = room.pcs[who]
    assert not may(asks, 34_900)
    assert may(asks, 200) and any("The run starts without it" in line for line in asks.said)


@pytest.mark.parametrize("who", [1, 2])
def test_nor_does_it_wait_for_what_goes_to_who_is_out_of_the_run(who):
    """That comes the same way, and is not what a start waits for."""
    pc = player(who)
    lobby(pc, who, 1, 2)
    began = pc.rt.eval("get_ms()")
    while not may(pc, 900):
        assert pc.rt.eval("get_ms()") - began < 37_000
        sends(pc, {SCRIPT: "ten miles"}, 1, run=True)
    assert pc.rt.eval("get_ms()") - began > 35_000


def test_our_own_comes_back_after_everybody_else_has_gone():
    """And the run that it was for has begun and is over."""
    pc = player(1)
    lobby(pc, 1, 1, 2)
    pc.frames(5)
    said_then = payloads(pc)
    pc.rt.execute("begins_a_run(1, false)")
    lobby(pc, 1, 1)
    pc.frames(2)
    for part in said_then:
        comes(pc, {**part, "s": 1}, 1)
    assert said_then and may(pc) and not pc.borrowing


@pytest.mark.parametrize("who", [0, 1])
def test_but_for_a_large_one_as_long_as_something_comes(who):
    """On a slow line 100 kB take a while."""
    host, peer = player(1), player(2)
    room = Room(host, peer)
    asks = room.pcs[who]
    changes(host, "x" * 6000)
    assert not may(asks)
    passes_on(room)
    host.frames(10)
    room.hears()
    line, room.line = room.line, []
    assert len(line) > 10
    for one in line:
        assert not may(asks, 3000)
        room.line = [one]
        room.tells()
    assert may(asks) and peer.reached(SCRIPT) == "x" * 6000


@pytest.mark.parametrize("who", [0, 1])
def test_and_whoever_asks_reads_why_it_takes_so_long(who):
    """Else they would press again. An ordinary save is through long before that."""
    room = party()
    asks = room.pcs[who]
    room.word(asks)
    assert list(asks.rt.eval("toasts").values()) == []
    room.run(waits=False)
    everybody(room, "LEVEL")
    assert not may(asks, 1400) and list(asks.rt.eval("toasts").values()) == []
    assert not may(asks, 3000)
    assert list(asks.rt.eval("toasts").values()) == ["The run starts as soon as everybody has the host's progress in the mods"]


@pytest.mark.parametrize("where", ["in the camp", "in a run"])
def test_the_host_goes_before_they_have_answered(where):
    """Whoever has the room next has heard the question as well. (In a run they say nothing by themselves.)"""
    room = party()
    if where == "in a run":
        room.run()
        everybody(room, "LEVEL")
    first, second, third = room.pcs
    assert not may(third)
    passes_on(room)
    room.leave(first)
    assert not may(third)
    room.talk(2)
    assert may(third)
    room.run(waits=False)
    assert on(room) == ["randomizer of player 2"] * 2


def test_the_host_goes_right_after_they_have_answered():
    """All of theirs is there, and in that moment somebody else has the room. So it is not what this run is for."""
    room = party()
    first, second, third = room.pcs
    assert not may(third)
    passes_on(room)
    first.frames(3)
    passes_on(room)
    room.leave(first)
    assert not may(third)
    room.talk(2)
    assert may(third)
    room.run(waits=False)
    assert on(room) == ["randomizer of player 2"] * 2


@pytest.mark.parametrize("who", [0, 1])
def test_the_relay_has_not_passed_on_all_of_it(who):
    """The one who had the room before was in it again for a moment, and nobody has heard of that. So what came from the next one just then was not
    theirs to say. They see by what comes back to them that nobody has it, and say it once more."""
    room = party(1, 2)
    changes(room.host, "x" * 9000)
    refused = [5, 6]

    def may_say(pc, kind, payload):
        return not (kind == "savedata" and payload["i"] in refused and not refused.remove(payload["i"]))

    room.may_say = may_say
    room.run(asks=room.pcs[who])
    assert not refused and on(room) == ["x" * 9000] * 2
    assert sum("for the next run" in line for line in room.host.said) == 2


def test_two_ask_at_the_same_time():
    """Two votes, or two who press it on the death screen. It is said once for both of them."""
    room = party()
    first, second, third = room.pcs
    changes(first, "an upgrade")
    assert not may(second) and not may(third)
    passes_on(room)
    first.frames(3)
    assert sum(part["i"] == 1 for part in payloads(first)) == 1
    passes_on(room)
    assert may(second) and may(third) and on(room) == ["an upgrade"] * 3


# ------------------------------------------------------------------ while a run is on


class Run:
    """The world host's game in a run, by itself, and somebody is out of it."""

    def __init__(self, size=3000, out=(3,)):
        self.pc = pc = player(1)
        changes(pc, "x" * size)
        pc.go("CAMP")
        lobby(pc, 1, 1, 2)
        pc.rt.execute("inRun, worldHost, roster, Network.inputEpoch = true, 1, { true, true }, 7")
        pc.go("LEVEL")
        lobby(pc, 1, 1, 2, started=True)
        pc.rt.execute("sent = {}; Joins = { doors = {}, left = 1 }")
        if out:
            pc.rt.eval("lobby")(1, True, 1, 2, *out)

    def sent(self):
        out = payloads(self.pc)
        self.pc.rt.execute("sent = {}")
        return out


def test_nobody_is_out_of_the_run():
    run = Run(out=())
    run.pc.frames(500)
    assert run.sent() == []


def test_no_mod_is_asked_to_save_while_they_play():
    """It would do that on one game alone. Whatever it does besides, the other games would not do."""
    run = Run()
    run.pc.rt.execute("asked = 0; local plain = ModHost.saveNow; function ModHost.saveNow(...) asked = asked + 1 return plain(...) end")
    run.pc.frames(3)
    assert run.sent() and run.pc.rt.eval("asked") == 0


@pytest.mark.parametrize("asks", ["{ s = 1 }", "{ s = 1, e = 6 }"], ids=["from the camp", "in the run before"])
def test_nor_because_somebody_who_is_not_in_it_asks_for_another_one(asks):
    """The relay will not give them one. Or their question has crossed with the start of this run. It is answered when this run is over."""
    run = Run()
    run.pc.rt.execute("asked = 0; local plain = ModHost.saveNow; function ModHost.saveNow(...) asked = asked + 1 return plain(...) end")
    run.pc.rt.execute("takes.saveask(%s, 3)" % asks)
    run.pc.frames(300)
    got = run.sent()
    assert got and all(part.get("r") == 1 for part in got) and run.pc.rt.eval("asked") == 0
    run.pc.rt.execute("inRun = false")
    run.pc.frames(3)
    assert [part["i"] for part in run.sent() if part.get("s") == 1 and "r" not in part] == [1, 2, 3, 4, 5, 6]


@pytest.mark.parametrize("others", ["{ s = 1 }", "{ s = 1, e = 6 }"], ids=["from the camp", "in the run before"])
def test_and_that_does_not_cut_an_answer_short(others):
    """Somebody in the run asks as well, and the next run waits for the whole of it."""
    run = Run(size=9000)
    run.pc.rt.execute("takes.saveask({ s = 1, e = 7 }, 2)")
    run.pc.frames(3)
    run.pc.rt.execute("takes.saveask(%s, 3)" % others)
    run.pc.frames(5)
    assert [part["i"] for part in run.sent() if part.get("s") == 1 and "r" not in part] == list(range(1, 17))


@pytest.mark.parametrize("waits", ["Joins.doors[1] = {}", "ServerReturn = { ask = {} }", "takes.saveask({ s = 1, e = 7 }, 2)"],
                         ids=["a door", "a door, the server's game", "a start"])
def test_it_does_not_get_into_the_way_of_the_inputs(waits):
    """The relay passes on 400 packets a second of one player, and their inputs are among them. But the run has to wait for it if somebody
    comes in at the next door, and so has the next one, an instant restart."""
    run = Run(size=30_000)
    run.pc.frames(1000 // 16)
    got = run.sent()
    assert 20 <= len(got) <= 30 and all(part["r"] == 1 for part in got)
    run.pc.rt.execute(waits)
    run.pc.frames(6)
    got = run.sent()
    assert 20 <= len(got) <= 26
    run.pc.frames(30)
    assert [part["i"] for part in got + run.sent() if part.get("r")][0] > 20, "it goes on from where it was"


def test_right_before_the_run_itself():
    """All of it, with what was reached a moment ago. After that no Lua runs until the floor is built."""
    run = Run()
    run.pc.frames(1000)
    before = run.sent()
    assert before
    run.pc.rt.execute("Joins.doors[1] = {}")
    changes(run.pc, "y" * 3000)
    run.pc.go("TRANSITION")
    run.sent()
    changes(run.pc, "z" * 3000)
    run.pc.rt.execute("save_script()")
    run.pc.rt.execute("SaveShare.beforeJoin()")
    got = run.sent()
    assert got[0]["g"] > before[-1]["g"] and [part["i"] for part in got] == list(range(1, got[0]["n"] + 1))
    third = player(3)
    lobby(third, 3, 1, 2, 3, started=True)
    for part in got:
        comes(third, part)
    assert third.reached(SCRIPT) == "z" * 3000


def test_and_the_run_after_that_start_is_one_like_any_other():
    run = Run(size=30_000)
    run.pc.rt.execute("takes.saveask({ s = 1, e = 7 }, 2)")
    run.pc.frames(3)
    assert len(run.sent()) >= 8
    run.pc.rt.execute("begins_a_run(8, true)")
    run.pc.frames(20)
    assert 5 <= len(run.sent()) <= 12


def test_only_if_they_do_not_have_it():
    run = Run()
    run.pc.frames(1000)
    first = run.sent()
    run.pc.rt.execute("SaveShare.beforeJoin()")
    assert first and run.sent() == []
    run.pc.rt.execute("takes.saveask({}, 3); SaveShare.beforeJoin()")   # its beginning was before they were there
    assert [part["d"] for part in run.sent()] == [part["d"] for part in first]


def test_a_large_one_only_as_far_as_there_is_time_for_it():
    """The run does not wait for 100 kB. Whoever comes in has what was reached until a while ago."""
    run = Run(size=100_000)
    run.pc.frames(4000)
    before = run.sent()
    assert before[-1]["i"] == before[-1]["n"]
    changes(run.pc, "y" * 100_000)
    run.pc.rt.execute("save_script(); SaveShare.beforeJoin()")
    assert run.sent() == []


def test_nobody_in_the_run_takes_it():
    pc = guest()
    sends(pc, {SCRIPT: "the host's"})
    pc.go("CAMP")
    pc.rt.execute("SaveShare.beforeRun(false); inRun = true")
    pc.go("LEVEL")
    pc.reach(SCRIPT, "a mile")
    sends(pc, {SCRIPT: "half a mile"}, number=2, run=True)
    pc.rt.execute("inRun = false")
    pc.frames(300)
    assert pc.reached(SCRIPT) == "a mile" and said(pc, "saveask") == 0


def test_both_words_of_one_player_can_come_at_the_same_time():
    """Whoever hosts the run has the room too, and somebody waits in the camp."""
    pc = guest()
    lobby(pc, 2, 1, 2, started=True)
    this, after = parts({SCRIPT: "a mile " * 300}, number=1, run=True), parts({SCRIPT: "theirs " * 300}, number=2)
    assert len(this) == len(after) > 3
    for a, b in zip(this, after):
        comes(pc, a)
        comes(pc, b)
    assert pc.reached(SCRIPT) == "a mile " * 300
    pc.rt.execute("begins_a_run(1, true)")
    assert pc.reached(SCRIPT) == "theirs " * 300


def test_the_world_host_of_a_run_does_not_have_the_room():
    """The relay gives the run to somebody else as soon as the first one is out of it (server/server.py, `run_host_slot`)."""
    room = party()
    first = room.host
    room.run(only=room.pcs[1:])
    for pc in room.running:
        pc.reach(SCRIPT, "a mile")
    room.talk()
    assert room.running[0].rt.eval("Network.isWorldHost()") and not first.rt.eval("Network.isWorldHost()")
    assert first.reached(SCRIPT) == "randomizer of player 1", "they have the room, and what is theirs"


# ------------------------------------------------------------------ whoever opened the room comes back into the run


@pytest.mark.parametrize("old", [False, True])
def test_they_come_in_on_their_own(old):
    """Everybody plays on for their benefit, also on the evening on which their game has crashed. The others have what was in their file. A
    relay before 1.0.37 does not say whether somebody may be back. Nobody can who had the room before them, because what they are on is their own."""
    room = party(1, 2)
    room.old = old
    first = room.host
    room.run()
    for pc in room.running:
        pc.reach(SCRIPT, "a mile")
    room.leave(first, crash=True)
    room.talk()
    first.start(killed=True)
    first.menu()
    room.back(first)
    first.go("CAMP")
    room.talk()
    assert first.reached(SCRIPT) == "a mile" and not first.borrowing
    room.door(first)
    first.reach(SCRIPT, "two miles")
    assert first.ours(KEPT) == "two miles"


@pytest.mark.parametrize("camp", [True, False])
def test_and_with_the_others_if_that_does_not_work_out(camp):
    """Their floor came out different: the others have reached something since that it is built from. So the last try is with that."""
    room = party(1, 2)
    first, second = room.pcs
    room.run()
    room.leave(first, crash=True)
    room.talk()
    second.reach(SCRIPT, "ten miles")
    first.start(killed=True)
    first.menu()
    room.back(first)
    first.go("CAMP")
    room.talk()
    assert first.reached(SCRIPT) == "randomizer of player 1"
    room.door(first, tries=0)
    assert first.reached(SCRIPT) == "ten miles" and first.borrowing
    first.reach(SCRIPT, "eleven miles"), second.reach(SCRIPT, "eleven miles")
    assert "eleven miles" not in first.disk.values()
    if camp:
        ends(room)
    else:
        room.talk(100)
        assert on(room) == ["eleven miles"] * 2
        room.run()
    assert on(room) == ["randomizer of player 1"] * 2, "from the next run on it is theirs again"
    assert [pc.borrowing for pc in room.pcs] == [False, True]


def back_in_the_run(room, since):
    """Whoever opened the room has crashed in a run, and is in it again on what is their own. The others have reached `since` meanwhile."""
    first = room.host
    room.run()
    room.leave(first, crash=True)
    room.talk()
    for pc in room.running:
        pc.reach(SCRIPT, since)
    first.start(killed=True)
    first.menu()
    room.back(first)
    first.go("CAMP")
    room.talk()
    room.door(first)
    first.go("LEVEL")
    assert on(room) == ["randomizer of player 1"] + [since] * (len(room.pcs) - 1)
    return first


def test_the_run_after_that_begins_without_the_camp():
    """An instant restart: the relay begins another run while this one is on. By then the others have what they need for it."""
    room = party()
    first = back_in_the_run(room, "ten miles")
    room.talk(200)
    assert on(room) == ["randomizer of player 1", "ten miles", "ten miles"], "nobody changes in the middle of a run"
    first.reach(SCRIPT, "a mile")
    room.run()
    assert on(room) == ["a mile"] * 3
    plays = [pc.reach(SCRIPT, "two miles") for pc in room.pcs]
    room.talk(400)
    assert len(plays) == 3 and not room.line and all(said(pc, "savedata") == 0 for pc in room.pcs), "from here on it is one again"
    assert first.ours(KEPT) == "two miles" and "two miles" not in str([pc.disk for pc in room.pcs[1:]])


@pytest.mark.parametrize("old", [False, True])
@pytest.mark.parametrize("who", [1, 2])
def test_and_if_somebody_else_asks_for_it(who, old):
    """It is the game with the lowest slot (EventSync, tallyRestartVotes). The host says theirs for it all the same."""
    room = party()
    room.old = old
    first = back_in_the_run(room, "ten miles")
    first.reach(SCRIPT, "a mile")
    room.run(asks=room.pcs[who])
    assert on(room) == ["a mile"] * 3


def test_nothing_of_it_is_said_before_that():
    """The line is for the inputs of the run that is on."""
    room = party(1, 2)
    first = back_in_the_run(room, "ten miles")
    first.reach(SCRIPT, "a mile")
    room.talk(100)
    first.frames(500)
    assert said(first, "savedata") == 0


@pytest.mark.parametrize("door", [False, True])
@pytest.mark.parametrize("since", [None, "eleven miles"])
def test_whoever_waits_in_the_camp_then(door, since):
    """For the run that is on they need what it is played on, and for the next one what the host has. Both are said to them."""
    room = party(1, 2)
    first = back_in_the_run(room, "ten miles")
    third = player(3)
    room.come(third)
    third.go("CAMP")
    room.talk(100)
    if since is not None:
        room.pcs[1].reach(SCRIPT, since)
        room.talk(200)
    first.reach(SCRIPT, "a mile")
    room.talk(200)
    assert third.reached(SCRIPT) == (since or "ten miles")
    if door:
        room.door(third)
        assert third.reached(SCRIPT) == (since or "ten miles")
    room.run()
    assert on(room) == ["a mile"] * 3


@pytest.mark.parametrize("word", [True, False])
def test_a_run_begins_without_the_camp_before_they_are_in_the_one_that_is_on(word):
    """They are in the camp. If their word for it is lost it goes on with what this one is on, for them too."""
    room = party()
    first = room.host
    room.run()
    room.leave(first, crash=True)
    room.talk()
    for pc in room.running:
        pc.reach(SCRIPT, "ten miles")
    first.start(killed=True)
    first.menu()
    room.back(first)
    first.go("CAMP")
    room.talk(100)
    assert on(room) == ["randomizer of player 1", "ten miles", "ten miles"]
    room.run(waits=word, asks=room.pcs[1])
    assert on(room) == ["randomizer of player 1" if word else "ten miles"] * 3 and first.borrowing != word


def large_and_back(room, first):
    """Whoever opened the room has crashed, and is in the camp again. What they have to say takes some seconds."""
    first.start(killed=True)
    first.menu()
    room.back(first)
    first.go("CAMP")
    room.talk(20)
    assert first.reached(SCRIPT) == "x" * 60_000 and not first.borrowing


def cut_off(room, asks, parts=20):
    """The line of whoever has the room is gone in the middle of what they say for a run, and the run begins without the rest."""
    assert not may(asks)
    passes_on(room)
    while parts > 0:
        room.host.frames(1)
        room.hears()
        parts -= sum(kind == "savedata" for kind, _, _ in room.line)
        room.tells()
    room.run(waits=False)


def test_and_before_all_of_it_is_said():
    """Nobody has it whole, so that run goes on with what this one is played on. They are in it with that too, and the next one is on theirs."""
    room = party()
    first = room.host
    plays_until(room, "x" * 60_000)
    room.leave(first, crash=True)
    plays_until(room, "ten miles")
    large_and_back(room, first)
    cut_off(room, room.pcs[1])
    assert on(room) == ["ten miles"] * 3
    room.run(asks=room.pcs[1])
    assert on(room) == ["x" * 60_000] * 3 and not first.borrowing


@pytest.mark.parametrize("twice", [False, True])
def test_and_if_the_next_one_had_the_room_for_good_by_then(twice):
    """Two minutes after the crash they have said theirs for a run that did not begin. That is not what counts any more, and not what the one who is
    back has said when they were back the last time (`twice`)."""
    room = party()
    first = room.host
    plays_until(room, "x" * 60_000)
    room.leave(first, crash=True)
    plays_until(room, "a mile")
    if twice:
        large_and_back(room, first)
        room.word(asks=room.pcs[1])
        room.leave(first, crash=True)
        plays_until(room, "ten miles")
    room.awaits = False     # as the relay says it
    room.lobby()
    room.word()
    has = on(room)
    large_and_back(room, first)
    cut_off(room, room.pcs[1])
    assert has == ["ten miles" if twice else "a mile"] * 2 and on(room) == has[:1] * 3


def test_and_the_others_go_to_the_camp_after_it():
    """The next one had the room for good, and said theirs for a run that did not begin. What counts is what was said last."""
    room = party()
    first = room.host
    plays_until(room, "a mile")
    room.leave(first, crash=True)
    plays_until(room, "ten miles")
    room.awaits = False     # as the relay says it
    room.lobby()
    room.word()
    first.start(killed=True)
    first.menu()
    room.back(first)
    first.go("CAMP")
    room.talk(100)
    ends(room)
    assert on(room) == ["a mile"] * 3 and [pc.borrowing for pc in room.pcs] == [False, True, True]
    room.run()
    assert on(room) == ["a mile"] * 3


@pytest.mark.parametrize("word", [False, True])
def test_and_a_second_one_after_it(word):
    """The first of the two was on theirs, and they were not in it. If their `word` for the next one is lost, that goes on with what this one is on. They
    have taken it by then, because it did not work out with them (`Joins.left`)."""
    room = party()
    first = room.host
    plays_until(room, "x" * 60_000)
    room.leave(first, crash=True)
    plays_until(room, "a mile")
    large_and_back(room, first)
    room.run(asks=room.pcs[1], only=room.pcs[1:])
    assert on(room) == ["x" * 60_000] * 3
    plays_until(room, "ten miles", begins=False)
    first.rt.execute("Joins = { left = 0, doors = {} }")
    room.talk(400)
    assert on(room) == ["ten miles"] * 3
    room.run(waits=word, asks=room.pcs[1])
    assert on(room) == ["x" * 60_000 if word else "ten miles"] * 3


@pytest.mark.parametrize("again", [False, True])
def test_and_after_they_were_in_it_for_a_moment(again):
    """Their floor came out different, so they are in the camp again. `again`: they have just heard that they come in at this door."""
    room = party()
    first = back_in_the_run(room, "ten miles")
    room.out(first)
    first.rt.execute("Joins.left = %s" % ("0" if again else "nil"))
    room.talk(100)
    assert first.reached(SCRIPT) == ("ten miles" if again else "randomizer of player 1")
    room.run(asks=room.pcs[1])
    assert on(room) == ["randomizer of player 1"] * 3 and not first.borrowing


@pytest.mark.parametrize("others", [1, 2])
def test_the_host_goes_in_the_middle_of_a_run_and_the_next_one_begins_without_the_camp(others):
    """What is reached on somebody else's is nobody's. So it is player 2's from there on, also if they are alone now."""
    room = party(*range(1, others + 2))
    room.run()
    for pc in room.running:
        pc.reach(SCRIPT, "a mile")
    room.leave(room.host)
    room.talk(100)
    assert on(room) == ["a mile"] * others
    room.run()
    assert on(room) == ["randomizer of player 2"] * others
    assert any("yours now" in str(v) for v in room.host.rt.eval("toasts").values())
    for pc in room.running:
        pc.reach(SCRIPT, "two miles")
    assert room.host.ours(KEPT) == "two miles"


@pytest.mark.parametrize("who", [0, 1])
def test_what_this_run_is_on_and_the_next_one_at_the_same_time(who):
    """Whoever hosts the run has the room too by now. They say the one to who waits in the camp, and the other for a restart to everybody. Both take
    many parts, and some of the one and some of the other go out in every frame."""
    first, second, third, fourth = [player(n) for n in (1, 2, 3, 4)]
    changes(second, "theirs " * 1000)
    room = Room(first, second, third, fourth)
    everybody(room, "CAMP")
    room.talk()
    room.run(only=[first, second, third])
    room.leave(first)
    plays_until(room, "a mile " * 1000)
    room.run(asks=room.pcs[who])
    assert on(room) == ["theirs " * 1000] * 3


def test_the_next_host_comes_into_the_run_that_is_on():
    """They were in the camp, on the progress of whoever has left. What is theirs is for the next run, and in this one they are on what it is
    played on, with all that has been reached since."""
    room = party()
    first, second, third = room.pcs
    room.run(only=[first, third])
    plays_until(room, "a mile")
    room.leave(first)
    plays_until(room, "ten miles")
    room.talk(100)
    room.door(second)
    assert on(room) == ["ten miles"] * 2 and second.borrowing
    room.talk(100)
    room.run(asks=third)
    assert on(room) == ["randomizer of player 2"] * 2 and not second.borrowing


@pytest.mark.parametrize("others", [1, 2])
def test_and_if_they_may_be_back(others):
    """Their game has crashed. So long everybody plays on what is theirs, one run after the other."""
    room = party(*range(1, others + 2))
    room.run()
    room.leave(room.host, crash=True)
    for miles in ("a mile", "two miles"):
        for pc in room.running:
            pc.reach(SCRIPT, miles)
        room.talk(100)
        room.run()
        assert on(room) == [miles] * others
    room.awaits = False     # as the relay says it, two minutes after the crash
    room.lobby()
    room.talk(100)
    assert on(room) == ["two miles"] * others
    room.run()
    assert on(room) == ["randomizer of player 2"] * others


@pytest.mark.parametrize("since", ["reached", "bought"])
def test_the_next_one_hears_what_the_run_was_on_after_their_own_word(since):
    """Whoever had the room crashes as somebody asks for a restart. The next one waits in the camp, and says for it what they are on. What the run is
    on that is still on comes to them after that: the others have `reached` something since, or it is them who have `bought` something. The run
    begins on their word for everybody else, so for them as well, whatever they are on by then."""
    room = party()
    first, second, third = room.pcs
    room.run(only=[first, third])
    plays_until(room, "ten miles")
    room.talk(100)
    assert on(room) == ["ten miles"] * 3
    has = "ten miles"
    if since == "bought":
        has += ", and an upgrade"
        changes(second, has)
    else:
        third.reach(SCRIPT, "eleven miles")
    assert not may(third)
    passes_on(room)
    room.leave(first, crash=True)
    room.talk(6)
    heard = second.reached(SCRIPT)
    assert may(third) and heard == ("eleven miles" if since == "reached" else "ten miles") and heard != has
    room.run(waits=False)
    assert on(room) == [has] * 2 and second.borrowing
    room.talk(200)
    assert on(room) == [has] * 2


def test_and_buys_something_after_it():
    """They are on somebody else's, so nothing of it stays theirs. In that run it is nobody's."""
    room = party()
    room.run()
    plays_until(room, "ten miles")
    room.leave(room.host, crash=True)
    ends(room)
    second, third = room.pcs
    room.word(asks=third)
    changes(second, "ten miles, and an upgrade")
    room.run(waits=False)
    assert on(room) == ["ten miles"] * 2 and second.borrowing


def test_but_not_in_the_camp():
    """There nobody plays yet. They have what they bought, and with the next run everybody has it."""
    room = party()
    room.run()
    plays_until(room, "ten miles")
    room.leave(room.host, crash=True)
    ends(room)
    room.come(player(4))
    second = room.host
    room.come(player(5), talk=False)        # they have just come, so it is said to them
    second.frames(3)
    assert payloads(second)
    changes(second, "ten miles, and an upgrade")
    room.talk(20)
    assert on(room) == ["ten miles, and an upgrade"] + ["ten miles"] * 3
    room.run()
    assert on(room) == ["ten miles, and an upgrade"] * 4 and second.borrowing


def test_but_alone_they_keep_what_they_have():
    """They have said it for a restart that did not come, and by now the others are gone. So there is nobody who has to be on the same."""
    room = party()
    room.run()
    plays_until(room, "ten miles")
    first, second, third = room.pcs
    room.leave(first, crash=True)
    room.word(asks=third)
    room.leave(third, crash=True)
    room.awaits = True      # (for the one who has opened it)
    room.lobby()
    plays_until(room, "eleven miles")
    room.run()
    assert on(room) == ["eleven miles"] and second.borrowing


@pytest.mark.parametrize("later", [False, True])
def test_they_are_gone_again_after_they_have_said_theirs(later):
    """That run did not begin, and the others have it ready for the next one. Whoever has come since has never heard it. So if nothing else comes it is
    played on what this one is."""
    room = party()
    room.run()
    first = room.host
    room.leave(first, crash=True)
    for pc in room.running:
        pc.reach(SCRIPT, "ten miles")
    first.start(killed=True)
    first.menu()
    room.back(first)
    first.go("CAMP")
    room.word(asks=room.pcs[1])
    room.leave(first, crash=True)
    if later:
        fourth = player(4)
        room.come(fourth)
        fourth.go("CAMP")
    room.talk(100)
    room.run(waits=False)
    assert on(room) == ["ten miles"] * (2 + later)


@pytest.mark.parametrize("word", [False, True])
def test_what_has_been_said_before_a_run_and_comes_after_it(word):
    """The line stands still for some seconds, so that run begins without it, on what this one is played on. Nobody changes in the middle of it. The
    next one is on the host's, if there is another `word` for it. Else they all go on as they are."""
    room = party()
    first = back_in_the_run(room, "ten miles")
    first.reach(SCRIPT, "a mile")
    assert not may(room.pcs[1])
    passes_on(room)
    first.frames(3)
    assert [part["n"] for part in payloads(first)] == [1], "all of it"
    room.run(waits=False)
    passes_on(room)
    room.talk(20)
    assert on(room) == ["ten miles"] * 3
    room.run(waits=word, asks=room.pcs[1])
    assert on(room) == ["a mile" if word else "ten miles"] * 3 and first.borrowing != word


def test_two_who_were_there_before_have_crashed():
    """Player 2 is back, and plays with the others on what is player 1's, who may be back in a moment. Two minutes later it is player 2's."""
    room = party()
    first, second, third = room.pcs
    room.run()
    room.leave(first, crash=True)
    room.leave(second, crash=True)
    room.talk()
    third.reach(SCRIPT, "ten miles")
    second.start(killed=True)
    second.menu()
    room.back(second, awaits=True)
    second.go("CAMP")
    room.talk(50)
    assert on(room) == ["ten miles"] * 2 and second.borrowing
    room.run(asks=third)
    assert on(room) == ["ten miles"] * 2 and second.borrowing
    room.awaits = False
    room.lobby()
    room.talk(100)
    room.run(asks=third)
    assert on(room) == ["randomizer of player 2"] * 2 and not second.borrowing


@pytest.mark.parametrize("who", [0, 1])
def test_a_quick_restart_with_somebody_in_the_camp(who):
    """They are in the run that begins. Whoever asks for it waits until they have what the mods have come to a moment ago."""
    room = party(1, 2)
    room.run()
    third = player(3)
    room.come(third)
    third.go("CAMP")
    room.talk(100)
    for pc in room.running:
        pc.reach(SCRIPT, "a mile")
        pc.go("LEVEL")
        changes(pc, "a mile, and more on this floor")
    room.run(asks=room.pcs[who])
    assert on(room) == ["a mile, and more on this floor"] * 3


@pytest.mark.parametrize("asks", [0, 1, 2])
def test_something_is_bought_between_the_hosts_word_and_the_start(asks):
    """In the camp a word is taken as soon as it is there. The run begins a moment later, or some seconds if the relay waits for the server's game."""
    room = party()
    room.word(asks=room.pcs[asks])
    changes(room.pcs[1], "an upgrade that the others do not have")
    room.run(waits=False)
    assert on(room) == ["randomizer of player 1"] * 3


def test_or_after_the_last_word_of_a_host_who_is_not_heard_any_more():
    """The run begins without another one. They all have had the last one."""
    room = party()
    plays_on(room, "a mile")
    changes(room.pcs[2], "a mile, and an upgrade that the others do not have")
    room.run(waits=False)
    assert on(room) == ["a mile"] * 3


@pytest.mark.parametrize("crash", [False, True])
@pytest.mark.parametrize("camp", [False, True])
def test_the_host_goes_between_their_word_and_the_start(camp, crash):
    """The relay waits for the server's game, and the next one has said nothing yet by then. But everybody has what the one before has said."""
    room = party()
    room.run()
    everybody(room, "LEVEL")
    if camp:
        ends(room)
    changes(room.pcs[2], "something that the others do not have")
    room.word(asks=room.pcs[1])
    room.leave(room.host, crash)
    room.run(waits=False)
    assert on(room) == ["randomizer of player 1"] * 2


def test_the_next_one_has_said_theirs_by_then():
    """It is the later one, and theirs is the room as the run begins."""
    room = party()
    room.run()
    everybody(room, "LEVEL")
    room.word(asks=room.pcs[1])
    room.leave(room.host)
    room.word(asks=room.pcs[1])
    room.run(waits=False)
    assert on(room) == ["randomizer of player 2"] * 2


def somebody_waits_in_the_camp():
    """The third one, while the others play. They have what these are on."""
    room = party(1, 2)
    room.run()
    everybody(room, "LEVEL")
    third = player(3)
    room.come(third)
    third.go("CAMP")
    room.talk(100)
    return room, third


def test_nothing_is_said_and_somebody_in_the_camp_has_bought_something():
    """Whoever has the room is not heard for some seconds, so the run begins without a word. The others go on with what the run before was
    played on, and whoever was out of it goes back to that."""
    room, third = somebody_waits_in_the_camp()
    changes(third, "randomizer of player 1, and an upgrade")
    room.run(waits=False)
    assert on(room) == ["randomizer of player 1"] * 3


@pytest.mark.parametrize("over", [False, True])
def test_and_somebody_has_come_into_that_run_at_a_door(over):
    """They have come further with the others since."""
    room, third = somebody_waits_in_the_camp()
    room.door(third)
    everybody(room, "LEVEL")
    room.talk(2)
    for pc in room.pcs:
        changes(pc, "ten miles")
    if over:
        room.run(False)
    room.run(waits=False)
    assert on(room) == ["ten miles"] * 3


def test_the_room_has_gone_there_and_back_and_somebody_has_come_in_between():
    """The first one leaves right after their last word. The second one had said something too, before the fourth one came. That is over."""
    room = party()
    first, second, _ = room.pcs
    room.run()
    everybody(room, "LEVEL")
    first.reach(SCRIPT, "a mile")
    first.start(killed=True)
    first.menu()
    room.leave(first, crash=True)
    room.word(asks=second)
    room.back(first)
    first.go("CAMP")
    fourth = player(4)
    room.come(fourth)
    fourth.go("CAMP")
    room.word(asks=second)
    room.leave(first)
    room.run(waits=False)
    assert len(room.pcs) == 3 and on(room) == ["a mile"] * 3


@pytest.mark.parametrize("asks", [0, 1])
def test_a_run_begins_before_the_end_of_what_was_said_for_it(asks):
    """The end of it gets to the relay while they play, and everybody is further on by the next run. So if whoever has the room is not heard then, it
    counts for nobody."""
    room = party()
    host = room.host
    changes(host, "x" * 9000)
    assert not may(room.pcs[asks])
    passes_on(room)
    host.frames(2)
    passes_on(room)
    host.frames(3)
    assert [part["i"] for part in payloads(host)] == list(range(5, 17))
    room.run(waits=False)
    passes_on(room)
    everybody(room, "LEVEL")
    for pc in room.pcs:
        changes(pc, "ten miles")
    room.run(waits=False)
    assert on(room) == ["ten miles"] * 3
    room.run(asks=room.pcs[asks])
    assert on(room) == ["ten miles"] * 3


def test_and_its_end_does_not_stop_the_answer_to_the_next_question():
    """The host's line is slow. Somebody asks for another run already, right after this one has begun."""
    room = party(1, 2)
    host, asks = room.pcs
    changes(host, "x" * 9000)
    assert not may(asks)
    passes_on(room)
    host.frames(5)
    late, host.rt.globals()["sent"] = payloads(host), host.rt.table()
    assert late[-1]["i"] == late[-1]["n"] == 16
    room.run(waits=False)
    everybody(room, "LEVEL")
    assert not may(asks)
    passes_on(room)
    host.frames(2)
    for part in late:
        if room.may_say(host, "savedata", part):
            comes(host, part, 1)
    host.frames(3)
    assert [part["i"] for part in payloads(host) if part.get("s") == 1] == list(range(1, 17))


def test_but_not_what_was_said_before_the_run_before():
    """Whoever was in that run has come further since."""
    room = party()
    room.run()
    everybody(room, "LEVEL")
    for pc in room.pcs:
        changes(pc, "ten miles")
    room.run(waits=False)
    assert on(room) == ["ten miles"] * 3


@pytest.mark.parametrize("asks", [0, 1])
def test_somebody_has_not_heard_that_they_are_not_alone_any_more(asks):
    """The others had left, and one is back. The message that says so is lost on its way to who was alone. The word gets there, and the start says who
    is in the run."""
    room = party(1, 2)
    first, second = room.pcs
    room.leave(first, crash=True)
    room.awaits = False
    room.lobby()
    room.talk()
    alone = second.rt.eval("Network.lobbyPlayers")
    assert on(room) == ["randomizer of player 2"]
    first.start(killed=True)
    first.menu()
    room.back(first)
    first.go("CAMP")
    changes(first, "an upgrade")
    room.word(asks=room.pcs[asks])
    second.rt.globals()["Network"]["lobbyPlayers"] = alone
    second.frames(2)
    room.run(waits=False)
    assert on(room) == ["an upgrade"] * 2


def test_whoever_is_alone_in_the_run_begins_it_on_their_own():
    """The one who had the room has left it, and what they had said is all there. Nobody else would play on it."""
    room = party(1, 2)
    room.run()
    everybody(room, "LEVEL")
    room.word(asks=room.pcs[1])
    room.leave(room.host)
    room.run(waits=False)
    assert on(room) == ["randomizer of player 2"] and not room.host.borrowing


def test_whoever_is_alone_in_the_run_and_not_in_the_room():
    """Somebody waits in the camp, and has what was said for that run. So it counts for both, also if the two minutes after a crash are over as it begins."""
    room, third = somebody_waits_in_the_camp()
    room.leave(room.host, crash=True)
    second = room.host
    room.word(asks=second)
    room.awaits = False     # as the relay says it
    room.lobby()
    room.run(only=[second], waits=False)
    assert room.pcs == [second, third] and on(room) == ["randomizer of player 1"] * 2


def test_whoever_has_the_first_place_and_has_not_heard_who_is_there():
    """Somebody new has slot 1, because whoever opened the room has left. As long as nothing else is known the game takes slot 1 for the host."""
    pc = player(3)
    pc.rt.execute("inRoom, Network.slot, Network.lobbyPlayers, Network.lobbyN = true, 1, {}, nil")
    pc.frames(2)
    sends(pc, {SCRIPT: "that of player 2"}, 2)
    pc.frames(2)
    assert said(pc, "savedata") == said(pc, "saveown") == 0
    pc.rt.execute("begins_a_run(1, true)")
    assert pc.reached(SCRIPT) == "that of player 2"


def once_more(room):
    """Which of the games ask for the run that has just begun to begin once more?"""
    return [pc.rt.eval("SaveShare.onceMore()") for pc in room.pcs]


def test_what_was_reached_between_the_hosts_word_and_the_start():
    """It is missing on the others in that run. So the host's game asks for it to begin once more, and then everybody has it."""
    room = party()
    first = back_in_the_run(room, "ten miles")
    first.reach(SCRIPT, "a mile")
    room.word(asks=room.pcs[1])
    first.reach(SCRIPT, "two miles")
    room.run(waits=False)
    assert on(room) == ["two miles", "a mile", "a mile"]
    assert once_more(room) == [True, False, False] and once_more(room) == [False] * 3
    room.run(asks=first)
    assert on(room) == ["two miles"] * 3 and once_more(room) == [False] * 3
    room.run(asks=room.pcs[1])
    assert on(room) == ["two miles"] * 3 and once_more(room) == [False] * 3


@pytest.mark.parametrize("before, since, counts", [
    ("a mile", "two miles", "always"),
    ("a mile", "a new game", "always"),
    ("a mile in 71 seconds", "a mile in 175 seconds", "if it is saved"),
    ('{"seconds":71,"coffins":["a"]}', '{"coffins":["a"],"seconds":7.5}', "if it is saved"),
    ('{"coffins":3,"open":false}', '{"open":false,"coffins":4}', "if it is saved"),
    ('{"open":false,"coffins":["a"]}', '{"coffins":["a"],"open":false}', "never"),
    ('{"open":false,"coffins":["a"]}', '{"coffins":["a","b"],"open":false}', "always"),
    ('{"open":false,"coffins":["a"]}', '{"coffins":["a"],"open":true}', "always"),
])
@pytest.mark.parametrize("saved", [False, True])
def test_what_counts_as_reached_by_then(before, since, counts, saved):
    """Whatever the mod has saved by itself. It is asked as well, because it may do that only at the next change of the screen. But one can keep for how
    long it has been played: then it has other numbers at every start, and no run would begin only once."""
    room = party(1, 2)
    room.host.rt.execute(source("src/json.lua"))
    room.run()
    everybody(room, "LEVEL")
    changes(room.host, before)
    room.word()
    changes(room.host, since)
    if saved:
        room.host.go("TRANSITION")
    room.run(waits=False)
    assert once_more(room) == [counts == "always" or counts == "if it is saved" and saved, False]


@pytest.mark.parametrize("what", [{}, {"deepest_area": 4}, {"characters": 7}, {"seeded_unlocked": True}])
def test_something_is_unlocked_in_the_game_by_then(what):
    room = party(1, 2)
    room.run()
    everybody(room, "LEVEL")
    room.word()
    room.host.gets(**what)
    room.run(waits=False)
    assert once_more(room) == [bool(what), False]


#: A mod whose text is another one each time, and not only in its numbers.
TALLY = r"""
meta = { name = "%(name)s", version = "%(version)s", author = "somebody" }
local NAME = "%(name)s"
set_callback(function(context)
    local text = context:load()
    given[NAME] = text
    reached[NAME] = text ~= "" and text:gsub(" I+$", "") or "a new game"
end, ON.LOAD)
set_callback(function(context)
    if reached[NAME] ~= nil then
        tally = (tally or 0) + 1
        context:save(reached[NAME] .. " " .. ("I"):rep(tally))
    end
end, ON.SAVE)
"""


def test_a_mod_that_has_something_else_each_time():
    """One run begins twice for that, no run three times, and none after it. (Unless another mod has come to something.)"""
    room = Room(*[player(n, SCRIPT, FILES, ways={SCRIPT: TALLY}) for n in (1, 2)])
    everybody(room, "CAMP")
    room.talk()
    for expected in (True, False, False, False):
        room.run()
        assert once_more(room) == [expected, False]
    everybody(room, "LEVEL")
    room.word()
    changes(room.host, "a coffin", FILES)
    room.run(waits=False)
    assert once_more(room) == [True, False]
    room.run()
    assert once_more(room) == [False, False] and [pc.reached(FILES) for pc in room.pcs] == ["a coffin"] * 2


def goes_through_a_door(pc, what, name=SCRIPT, saved=True, **values):
    """A screen is loading there as the game hears of the run. With its end the mod comes to something and saves it, or has it in its memory only. Then comes the
    game's own warp into the run."""
    def comes_to_its_end():
        pc.rt.globals()["comesToItsEnd"] = None
        if not saved:
            pc.go("TRANSITION")
        changes(pc, what, name)
        pc.gets(**values)
        if saved:
            pc.go("TRANSITION")
    pc.rt.globals()["comesToItsEnd"] = comes_to_its_end


@pytest.mark.parametrize("saved", [True, False])
@pytest.mark.parametrize("who", [[0], [1], [2], [1, 2], [0, 1, 2]])
def test_a_run_is_heard_of_as_some_go_through_a_door(who, saved):
    """The others have heard of it before that door, or after it. Everybody begins with what was said, and if the host has come to more, the run begins once more."""
    room = party()
    room.run()
    for pc in room.pcs:
        pc.reach(SCRIPT, "a mile")
    everybody(room, "LEVEL")
    for n in who:
        goes_through_a_door(room.pcs[n], "two miles", saved=saved)
    room.run()
    first = "two miles" if 0 in who else "a mile"
    assert on(room) == [first, "a mile", "a mile"]
    assert once_more(room) == [0 in who, False, False]
    room.run()
    assert on(room) == [first] * 3 and once_more(room) == [False] * 3


@pytest.mark.parametrize("who", [0, 1])
def test_something_is_unlocked_in_the_game_at_that_door(who):
    room = party(1, 2)
    room.run()
    everybody(room, "LEVEL")
    has = {name: room.host.value(name) for name in ("shortcuts", "deepest_area")}
    goes_through_a_door(room.pcs[who], "a mile", shortcuts=9, deepest_area=7)
    room.run()
    everybody(room, "LEVEL")
    assert once_more(room) == [who == 0, False]
    assert {name: room.pcs[1].value(name) for name in has} == has
    room.run()
    everybody(room, "LEVEL")
    has = {"shortcuts": 9, "deepest_area": 7} if who == 0 else has
    assert [{name: pc.value(name) for name in has} for pc in room.pcs] == [has] * 2


def test_a_mod_that_looks_at_what_is_unlocked_finds_the_hosts_at_that_door():
    """It is given its text with the host's values in force, there as well."""
    room = Room(*[with_mod(LOOKS, what) for what in ("the host's", "mine")])
    second = room.pcs[1]
    for pc, shortcuts in zip(room.pcs, (6, 2)):
        pc.gets(shortcuts=shortcuts)
    everybody(room, "CAMP")
    room.run()
    everybody(room, "LEVEL")
    second.rt.execute("reached.saw = nil")
    goes_through_a_door(second, "something new", shortcuts=9)
    room.run()
    assert second.reached(SCRIPT) == "the host's" and second.reached("saw") == 6


@pytest.mark.parametrize("saved", [True, False])
def test_a_floor_of_that_run_is_loaded_again(saved):
    """That is a warp of ours too. What the mods have come to in the run by then stays, and the run does not begin once more for it."""
    room = party()
    room.run()
    for pc in room.pcs:
        pc.reach(SCRIPT, "a mile")
        if not saved:
            changes(pc, "two miles")
        pc.rt.execute("SaveShare.atOurWarp()")
    assert on(room) == ["a mile" if saved else "two miles"] * 3 and once_more(room) == [False] * 3


def test_the_next_host_goes_through_a_door_as_the_run_is_heard_of():
    """They are on what somebody else has said, and what they come to on that is nobody's."""
    room = party()
    room.run()
    room.leave(room.host, crash=True)
    room.talk()
    everybody(room, "LEVEL")
    goes_through_a_door(room.host, "two miles")
    room.run()
    assert on(room) == ["randomizer of player 1"] * 2 and not any(once_more(room))


def test_a_mod_is_given_its_text_again_only_if_it_has_come_to_something():
    """One that adds it to what it has would count some of it twice."""
    room = Room(*[with_mod(ADDS, what) for what in ("the host's", "mine")])
    second = room.pcs[1]
    everybody(room, "CAMP")
    second.rt.execute("""
        local load = ModHost.reloadSaveData
        loads = 0
        function ModHost.reloadSaveData(mod) loads = loads + 1 return load(mod) end
    """)
    room.run()
    everybody(room, "LEVEL")
    second.rt.execute("loads = 0")
    room.run()
    assert second.rt.eval("loads") == 1 and second.reached(SCRIPT) == "mine,the host's"
    everybody(room, "LEVEL")
    goes_through_a_door(second, "something new")
    room.run()
    assert second.rt.eval("loads") == 3 and not any(once_more(room))


@pytest.mark.parametrize("then", ["is let in at a door", "hears of another run without them"])
def test_the_host_goes_out_of_the_run_before_it_begins_once_more(then):
    """The others go on in it, and it is theirs. When the host is in it again it is a long time since."""
    room = party()
    room.run()
    everybody(room, "LEVEL")
    room.word()
    changes(room.host, "two miles")
    room.run(waits=False)
    host = room.host
    if then == "is let in at a door":
        room.out(host)
        room.talk(1)
        room.door(host)
    else:
        room.run(waits=False, only=room.pcs[1:])
    assert once_more(room) == [False] * 3


@pytest.mark.parametrize("who", ["is not in the run", "is alone in it", "is alone in the room", "plays on somebody else's"])
def test_nobody_begins_it_once_more_whom_it_does_not_concern(who):
    """Only whoever has said what everybody is on, and is in that run with somebody else."""
    room = party(1, 2) if who != "plays on somebody else's" else party()
    first, second = room.pcs[:2]
    if who == "plays on somebody else's":
        room.run()
        room.leave(first, crash=True)
        room.awaits = True
        room.lobby()
        room.talk()
    host = room.host
    room.word()
    changes(host, "something else")
    if who == "is alone in the room":
        room.leave(second)
    room.run(waits=False, only={"is not in the run": [second], "is alone in it": [host]}.get(who))
    assert not any(once_more(room))
    if who == "plays on somebody else's":
        assert on(room) == ["randomizer of player 1"] * 2


@pytest.mark.parametrize("door", [False, True])
def test_whoever_begins_a_run_without_it_has_it_in_the_next(door):
    """It has not reached them, for whatever reason. They play that run on their own."""
    room = party(1, 2)
    third = player(3)
    if door:
        room.run()
        everybody(room, "LEVEL")
    room.deaf = {third}
    room.come(third)
    third.go("CAMP")
    if door:
        room.door(third)
    else:
        room.run()
    assert on(room) == ["randomizer of player 1"] * 2 + ["randomizer of player 3"]
    assert any("a run begins, and we are on our own progress" in line for line in third.said)
    room.deaf = set()
    room.talk(200)
    assert on(room) == ["randomizer of player 1"] * 2 + ["randomizer of player 3"]
    room.run(asks=room.pcs[1])
    assert on(room) == ["randomizer of player 1"] * 3


@pytest.mark.parametrize("host_plays, world", [(True, 1), (True, 2), (False, 1)])
def test_whoever_comes_in_with_an_older_one_has_the_same_in_the_next(host_plays, world):
    """A large one does not go out once more right before the run itself, and they cannot know that theirs is an older one. (`world`: another one can
    host the run, such as the server's game.)"""
    room = party(1, 2)
    first, second = room.pcs
    room.run()
    room.world = world
    room.roster()
    for pc in room.running:
        pc.reach(SCRIPT, "x" * 70_000)
    third = player(3)
    room.come(third)
    third.go("CAMP")
    room.talk(600)
    assert third.reached(SCRIPT) == "x" * 70_000
    for pc in room.running:
        pc.reach(SCRIPT, "y" * 70_000)
    if not host_plays:
        first.reach(SCRIPT, "z" * 70_000)
        room.out(first)
    room.door(third)
    assert third.reached(SCRIPT)[0] == "x" and second.reached(SCRIPT)[0] == "y"
    everybody(room, "LEVEL")
    room.run(asks=second)
    assert {what[0] for what in on(room)} == {"y" if host_plays else "z"}, [what[0] for what in on(room)]


def test_somebody_whose_game_was_closed_waits_for_the_next_door():
    """They have been in this run. Now they are out of it, and hear what it is played on like anybody else. That takes a while with a large one."""
    room = party(1, 2)
    first, second = room.pcs
    room.run()
    everybody(room, "LEVEL")
    first.reach(SCRIPT, "x" * 80_000)
    second.start(killed=True)
    second.menu()
    room.leave(second, crash=True)
    room.come(second)
    second.go("CAMP")
    room.talk(200)
    room.door(second)
    assert second.reached(SCRIPT) == "x" * 80_000


def test_a_stranger_who_comes_in_has_what_the_others_have():
    room = party(1, 2)
    third = player(3)
    room.run()
    for pc in room.running:
        pc.reach(SCRIPT, "a mile")
    room.come(third)
    third.go("CAMP")
    for pc in room.running:
        pc.reach(SCRIPT, "two miles")
    room.door(third)
    assert on(room) == ["two miles"] * 3
    room.leave(third)
    own(third, 3)
    nothing_of(third, 1)


@pytest.mark.parametrize("seed", range(40))
def test_random_parties(seed):
    Party(seed).play()


@pytest.mark.parametrize("where", ["DEATH", "MENU"])
def test_a_start_from_where_the_players_own_unlocks_are_in_the_game(where):
    """The game writes its save there. The room goes on with the unlocks of the one who has crashed all the same."""
    room = party(1, 2, 3)
    room.run()
    everybody(room, "LEVEL")
    room.leave(room.host, crash=True)
    everybody(room, where)
    second, third = room.pcs
    assert (second.value("shortcuts"), third.value("shortcuts")) == (5, 6)
    room.run(False)
    room.run()
    everybody(room, "LEVEL")
    assert (second.value("shortcuts"), third.value("shortcuts")) == (4, 4)


def test_a_mod_that_has_it_already_is_not_given_it_again():
    """It is said before every run, and a loader can take its time."""
    room = party(1, 2)
    room.run()
    everybody(room, "LEVEL")
    ends(room)
    second = room.pcs[1]
    second.rt.execute("given = {}")
    room.run()
    assert second.borrowing and second.given(SCRIPT) is None and second.given(FILES) is None
    ends(room)
    changes(room.host, "a mile")
    room.run()
    assert second.given(SCRIPT) == "a mile" and second.given(FILES) is None, "only the one that has something new"


# ------------------------------------------------------------------ mods that load and save in ways of their own

HEAD = """
meta = { name = "%(name)s", version = "%(version)s", author = "somebody" }
local NAME = "%(name)s"
"""

#: What it is given comes on top of what it has: `for k, v in pairs(decoded) do save[k] = v end`.
ADDS = HEAD + r"""
local has = {}
local function all()
    local out = {}
    for what in pairs(has) do out[#out + 1] = what end
    table.sort(out)
    return table.concat(out, ",")
end
reached[NAME] = ""
set_callback(function(context)
    given[NAME] = context:load()
    for what in given[NAME]:gmatch("[^,]+") do has[what] = true end
    reached[NAME] = all()
end, ON.LOAD)
set_callback(function(context)
    for what in reached[NAME]:gmatch("[^,]+") do has[what] = true end   -- (what the test has it reach)
    context:save(all())
end, ON.SAVE)
"""

#: It saves only when something has changed since the last time, and an empty text is no news to it.
WHAT_IS_NEW = HEAD + r"""
reached[NAME] = "a new game"
local last = reached[NAME]
set_callback(function(context)
    given[NAME] = context:load()
    if given[NAME] ~= "" then reached[NAME], last = given[NAME], given[NAME] end
end, ON.LOAD)
set_callback(function(context)
    if reached[NAME] ~= last then
        context:save(reached[NAME])
        last = reached[NAME]
    end
end, ON.SAVE)
"""

#: It is told nothing until the first level or camp is built.
LATE = HEAD + r"""
reached[NAME] = "a new game"
local asked = false
set_callback(function()
    if asked then return end
    asked = true
    set_callback(function(context)
        given[NAME] = context:load()
        if given[NAME] ~= "" then reached[NAME] = given[NAME] end
    end, ON.LOAD)
    set_callback(function(context) context:save(reached[NAME]) end, ON.SAVE)
end, ON.PRE_LEVEL_GENERATION)
"""

#: It cannot load a second time.
ONCE = HEAD + r"""
reached[NAME] = "a new game"
set_callback(function(context)
    assert(given[NAME] == nil, "loaded twice")
    given[NAME] = context:load()
    if given[NAME] ~= "" then reached[NAME] = given[NAME] end
end, ON.LOAD)
set_callback(function(context) context:save(reached[NAME]) end, ON.SAVE)
"""

#: It saves only on the way into the camp.
IN_THE_CAMP = HEAD + r"""
reached[NAME] = "a new game"
set_callback(function(context)
    given[NAME] = context:load()
    if given[NAME] ~= "" then reached[NAME] = given[NAME] end
end, ON.LOAD)
set_callback(function(context)
    if get_local_state().screen_next == SCREEN.CAMP then context:save(reached[NAME]) end
end, ON.SAVE)
"""

#: It looks at what is unlocked in the game as it loads.
LOOKS = HEAD + r"""
set_callback(function(context)
    given[NAME] = context:load()
    reached[NAME], reached.saw = given[NAME], savegame.shortcuts
end, ON.LOAD)
set_callback(function(context) context:save(reached[NAME]) end, ON.SAVE)
"""

#: Whoever has got that far in the mod has the shortcuts of the game as well.
UNLOCKS = HEAD + r"""
set_callback(function(context)
    given[NAME] = context:load()
    reached[NAME] = given[NAME] ~= "" and given[NAME] or "0"
    savegame.shortcuts = math.max(savegame.shortcuts, tonumber(reached[NAME]) or 0)
end, ON.LOAD)
set_callback(function(context) context:save(reached[NAME]) end, ON.SAVE)
"""

#: ...and it sees to that with every new screen.
KEEPS_AT_IT = UNLOCKS + "set_callback(function() savegame.shortcuts = math.max(savegame.shortcuts, tonumber(reached[NAME]) or 0) end, ON.SCREEN)\n"


def with_mod(way, what=None):
    """Somebody who has that mod and no other one, and has reached `what` in it. They are in the main menu, and the game is fresh."""
    pc = Pc(ways={SCRIPT: way})
    pc.ticks(SCRIPT)
    if what is not None:
        pc.reach(SCRIPT, what)
        if way is not IN_THE_CAMP:
            pc.go("DEATH")
        else:
            pc.go("CAMP")
        pc.close()
    pc.menu()
    return pc


def evening(way, *has):
    room = Room(*[with_mod(way, what) for what in has])
    everybody(room, "CAMP")
    room.run()
    everybody(room, "LEVEL")
    return room


@pytest.mark.parametrize("way", [LATE, IN_THE_CAMP, WHAT_IS_NEW], ids=["late", "in the camp", "what is new"])
def test_everybody_is_on_the_hosts_with_those_too(way):
    room = evening(way, "the host's", "mine")
    assert on(room) == ["the host's"] * 2
    ends(room)
    peer = room.pcs[1]
    room.leave(peer)
    peer.go("CAMP")
    assert peer.reached(SCRIPT) == "mine" and peer.ours(KEPT) == "mine"
    peer.close()
    peer.go("CAMP")
    assert peer.reached(SCRIPT) == "mine"


def test_one_that_adds_has_both_until_the_game_is_closed():
    """Only its own code could take the host's out of it again. So nothing of it is written down, and the player reads that a restart puts it
    right."""
    room = evening(ADDS, "the host's", "mine")
    host, peer = room.pcs
    assert on(room) == ["the host's", "mine,the host's"]
    assert any("says something else than the text that it was given" in line for line in peer.said)
    ends(room)
    room.leave(peer)
    assert [("Restart the game" in str(v)) for v in peer.rt.eval("toasts").values()] == [True]
    for screen in ("CAMP", "LEVEL", "TRANSITION", "DEATH", "MENU"):
        peer.go(screen)
        assert "the host's" not in str(peer.disk)
    peer.close()
    assert peer.reached(SCRIPT) == "mine" and host.ours(KEPT) == "the host's"


def test_and_if_they_play_on_with_it_their_own_is_kept_beside_it():
    room = evening(ADDS, "the host's", "mine")
    peer = room.pcs[1]
    room.leave(peer)
    peer.go("CAMP")
    peer.reach(SCRIPT, "a mile")
    assert peer.ours(KEPT) == "a mile,mine,the host's", "nobody can take it apart, and the mile is theirs"
    assert peer.ours("save.dat.%s.mo_older" % SCRIPT) == "mine"


@pytest.mark.parametrize("next_one", ["mine", None], ids=["the same", "nothing"])
def test_what_was_left_over_stays_out_after_another_room_too(next_one):
    """The host of that one has nothing that the player does not have. But the mod still has the first one's."""
    room = evening(ADDS, "the host's", "mine")
    peer = room.pcs[1]
    ends(room)
    room.leave(peer)
    peer.go("CAMP")
    room = Room(with_mod(ADDS, next_one), peer)
    everybody(room, "CAMP")
    room.run()
    everybody(room, "LEVEL")
    ends(room)
    room.leave(peer)
    for screen in ("CAMP", "LEVEL", "TRANSITION", "DEATH", "MENU"):
        peer.go(screen)
        assert "the host's" not in str(peer.disk)
    assert sum("says something else than the text that it was given" in line for line in peer.said) == 1, "the log says it once"
    peer.close()
    assert peer.reached(SCRIPT) == "mine"


def test_nor_does_what_was_reached_in_a_run_without_the_host():
    """The host waits in the camp, and what they say for the next run does not have it. But the mod of whoever was in that run still does."""
    room = Room(*[with_mod(ADDS, what) for what in (None, "mine", "hers")])
    everybody(room, "CAMP")
    host, *others = room.pcs
    room.run(only=others)
    for pc in others:
        pc.go("LEVEL")
        changes(pc, "a mile")
        pc.go("TRANSITION")
    room.run(asks=others[0])
    everybody(room, "LEVEL")
    assert on(room) == ["", "a mile,mine", "a mile,hers"] and [pc.borrowing for pc in room.pcs] == [False, True, True]
    ends(room)
    for pc in others:
        room.leave(pc)
        for screen in ("CAMP", "LEVEL", "TRANSITION", "DEATH", "MENU"):
            pc.go(screen)
            assert "a mile" not in str(pc.disk)
        pc.close()
    assert [pc.reached(SCRIPT) for pc in others] == ["mine", "hers"]


def test_one_that_is_rid_of_it_again_is_like_any_other():
    """It begins anew in the camp only, and adds elsewhere. So what is reached after the second room is the player's alone, and nothing has to
    be kept beside it."""
    room = evening(ADDS.replace("    given[NAME] =", "    if get_local_state().screen == SCREEN.CAMP then has = {} end\n    given[NAME] =", 1),
                   "the host's", "mine")
    host, peer = room.pcs
    room.leave(peer)
    assert "the host's" in peer.reached(SCRIPT)
    room = Room(host, peer)
    everybody(room, "CAMP")
    assert peer.borrowing
    room.leave(peer)
    assert peer.reached(SCRIPT) == "mine"
    peer.go("LEVEL")
    peer.reach(SCRIPT, "a mile")
    peer.go("DEATH")
    assert peer.ours(KEPT) == "a mile,mine" and not any("mo_older" in name for name in peer.disk)


def test_the_next_host_does_not_give_the_others_what_was_left_over_from_somebody_else():
    """What their mod says is a mixture, and all of the room is on that. But nothing else would be the same for everybody."""
    room = evening(ADDS, "the host's", "mine", "hers")
    ends(room)
    first, second, third = room.pcs
    room.leave(first)
    room.talk()
    assert second.reached(SCRIPT) == "mine,the host's"
    assert set(third.reached(SCRIPT).split(",")) >= {"mine", "the host's"}
    late = with_mod(ADDS)
    late.go("CAMP")
    room.come(late)
    assert late.reached(SCRIPT) == "mine,the host's", "somebody who never met the first one"
    assert "the host's" not in str(second.disk) + str(third.disk) + str(late.disk)


def test_somebody_comes_into_a_run_that_is_played_with_something_left_over():
    """Its floors are built with what the mod of whoever opened the room has just now, and that is more than their own."""
    room = evening(ADDS, "the host's", "mine")
    second = room.pcs[1]
    ends(room)
    room.leave(second)
    room = Room(second)
    room.run()
    second.go("LEVEL")
    late = with_mod(ADDS)
    room.come(late)
    late.go("CAMP")
    room.talk()
    assert late.reached(SCRIPT) == second.reached(SCRIPT) == "mine,the host's"
    room.door(late)
    assert late.reached(SCRIPT) == "mine,the host's" and "the host's" not in str(late.disk) + str(second.disk)


def test_one_that_never_saved_and_takes_no_empty_text():
    """The host has just installed it. It has no text, so nothing can be given to the others' mods. The log says so."""
    room = evening(WHAT_IS_NEW, None, "ten hours")
    host, peer = room.pcs
    assert any("got no text, because the host's has never saved" in line for line in peer.said)
    assert on(room) == ["a new game", "ten hours"]
    # ...but by the next run it has one
    host.reach(SCRIPT, "a mile")
    peer.reach(SCRIPT, "ten hours and a mile")
    everybody(room, "LEVEL")
    room.talk()
    room.run()
    assert on(room) == ["a mile"] * 2 and "a mile" not in str(peer.disk)


@pytest.mark.parametrize("way", [None, ADDS, WHAT_IS_NEW], ids=["any other", "adds", "what is new"])
def test_the_next_host_right_after_a_quick_restart(way):
    """Whoever had the room leaves, and the next run begins from the level that everybody is in. That is a run on the next one's own progress from its
    first level on."""
    first, second = (player(1), player(2)) if way is None else (with_mod(way, "the host's"), with_mod(way))
    second.sync()
    assert second.ours("save.dat.%s.mo_played" % SCRIPT) is None
    room = Room(first, second)
    everybody(room, "CAMP")
    room.run()
    everybody(room, "LEVEL")
    room.leave(first)
    room.run()
    everybody(room, "LEVEL")
    assert not second.borrowing
    second.reach(SCRIPT, "a mile")
    assert "a mile" in second.ours(KEPT) and second.ours("save.dat.%s.mo_played" % SCRIPT) is not None


def test_the_line_is_lost_and_the_mod_counts_something_until_they_are_back():
    """It still has something of the host's, and counts how often the player was in the camp. That is nothing that they have reached."""
    counts = "    if get_local_state().screen_next == SCREEN.CAMP then camps = (camps or 0) + 1; has['camp ' .. camps] = true end\n"
    room = evening(ADDS.replace("    context:save(all())", counts + "    context:save(all())"), "the host's", "mine")
    host, peer = room.pcs
    room.leave(peer)        # (what the game does by itself then)
    peer.go("CAMP")
    room.come(peer)
    room.talk()
    host.go("TRANSITION")
    room.door(peer)
    everybody(room, "LEVEL")
    assert peer.borrowing and "the host's" not in str(peer.disk)
    everybody(room, "DEATH")
    room.leave(peer)
    peer.close()
    assert "mine" in peer.reached(SCRIPT) and "the host's" not in peer.reached(SCRIPT)


def test_what_is_bought_in_the_camp_right_after_the_evening():
    """The mod still has something of the host's, and says only what is new. It says this once, on the way out of the camp."""
    room = evening(WHAT_IS_NEW, "the host's", None)
    peer = room.pcs[1]
    ends(room)
    room.leave(peer)
    changes(peer, "the host's and a lamp")
    for screen in ("LEVEL", "DEATH"):
        peer.go(screen)
    assert peer.ours(KEPT) == "the host's and a lamp"


def test_what_the_next_host_buys_in_the_camp_right_after_that():
    """Their mod still has something of the one before. Everybody gets what it has as the run begins."""
    room = evening(ADDS, "the host's", "mine", None)
    ends(room)
    first, second, third = room.pcs
    room.leave(first)
    room.talk()
    changes(second, "mine,the host's,a lamp")
    room.run()
    assert set(third.reached(SCRIPT).split(",")) == {"mine", "the host's", "a lamp"}


def test_a_new_player_and_one_that_saves_only_what_is_new():
    """Their mod has never said what it begins with. So on the way out nothing can be given back to it, but by a restart."""
    room = evening(WHAT_IS_NEW, "the host's", None)
    peer = room.pcs[1]
    assert peer.reached(SCRIPT) == "the host's"
    room.leave(peer)
    assert any("Restart the game" in str(v) for v in peer.rt.eval("toasts").values())
    peer.go("LEVEL")
    peer.go("DEATH")
    peer.close()
    assert peer.reached(SCRIPT) == "a new game" and "the host's" not in str(peer.disk)


def test_one_that_can_only_load_once_stays_on_the_players():
    room = evening(ONCE, "the host's", "mine")
    host, peer = room.pcs
    assert on(room) == ["the host's", "mine"]
    assert any("load only once" in line for line in peer.said)
    ends(room)
    room.leave(peer)
    peer.close()
    assert peer.reached(SCRIPT) == "mine" and host.reached(SCRIPT) == "the host's"


def test_one_that_asks_for_its_text_late_does_not_save_before_it_has_it():
    """It gets the text in the frame after it has asked for it. The room had every mod save in between, and what the player had reached
    was gone: "a new game" was written over it."""
    host, peer = with_mod(LATE, "the host's"), with_mod(LATE, "mine")
    Room(host, peer)
    for pc in (host, peer):
        pc.rt.execute("""
            place.loading = FADE.LOAD
            begins(true) begins() fire(ON.PRE_LEVEL_GENERATION)
            place.screen, place.screen_next, place.loading = SCREEN.CAMP, SCREEN.CAMP, FADE.NONE""")
        pc.frames(1)
        assert pc.given(SCRIPT) is not None, "it comes behind the first frame"
    assert (host.ours(KEPT), peer.ours(KEPT)) == ("the host's", "mine")


@pytest.mark.parametrize("where", ["MENU", "CAMP"])
@pytest.mark.parametrize("way", [UNLOCKS, KEEPS_AT_IT], ids=["as it loads", "with every screen"])
def test_unlocks_that_a_mod_puts_into_the_games_save(where, way):
    """The host's do not get into the player's own save. Nor do the player's get into the host's while they are in the room."""
    host, peer = with_mod(way, "9"), with_mod(way, "1")
    peer.go(where)
    assert (host.value("shortcuts"), peer.value("shortcuts")) == (9, 1)
    room = Room(host, peer)
    everybody(room, "CAMP")
    room.talk()
    room.run()
    everybody(room, "LEVEL")
    assert [pc.value("shortcuts") for pc in room.pcs] == [9, 9]
    everybody(room, "DEATH")
    assert peer.value("shortcuts") == 1 and "shortcuts=1 " in str(peer.disk)
    room.run(False)
    everybody(room, "CHARACTER_SELECT")
    everybody(room, "CAMP")
    room.leave(peer)
    for screen in ("CHARACTER_SELECT", "CAMP", "LEVEL", "DEATH"):
        peer.go(screen)
    assert peer.value("shortcuts") == 1
    peer.close()
    assert (peer.reached(SCRIPT), peer.value("shortcuts")) == ("1", 1)


@pytest.mark.parametrize("where", ["MENU", "CAMP", "DEATH"])
def test_a_mod_unlocks_no_more_here_than_on_the_hosts_game(where):
    """It does so only as it loads. On the host's game that was when it was started, and more has been reached in it since. Everybody else's
    loads the newest."""
    room = Room(with_mod(UNLOCKS, "2"), with_mod(UNLOCKS, "1"))
    host, peer = room.pcs
    everybody(room, "CAMP")
    peer.go(where)
    room.talk()
    changes(host, "7")
    room.run()
    everybody(room, "LEVEL")
    assert on(room) == ["7", "7"] and [pc.value("shortcuts") for pc in room.pcs] == [2, 2]
    ends(room)
    room.leave(peer)
    assert (peer.reached(SCRIPT), peer.value("shortcuts")) == ("1", 1) and "shortcuts=1 " in str(peer.disk)


def test_nor_does_what_is_left_over_in_a_mod_unlock_anything_of_the_players():
    """The mod adds what it is given to what it has, and gives a shortcut of the game for each of these things as it loads."""
    counts = "    savegame.shortcuts = math.max(savegame.shortcuts, select(2, all():gsub('[^,]+', '')))\n"
    room = evening(ADDS.replace("    reached[NAME] = all()\nend, ON.LOAD", "    reached[NAME] = all()\n" + counts + "end, ON.LOAD"), "a,b,c,d", "mine")
    host, peer = room.pcs
    assert peer.reached(SCRIPT) == "a,b,c,d,mine" and [pc.value("shortcuts") for pc in room.pcs] == [4, 4]
    ends(room)
    room.leave(peer)
    assert peer.reached(SCRIPT) == "a,b,c,d,mine" and peer.value("shortcuts") == 1
    for screen in ("CAMP", "LEVEL", "DEATH"):
        peer.go(screen)
    assert peer.value("shortcuts") == 1 and "shortcuts=1 " in str(peer.disk)
    peer.close()
    assert (peer.reached(SCRIPT), peer.value("shortcuts")) == ("mine", 1)


def test_whoever_had_the_room_leaves_in_the_middle_of_a_level():
    """All of it was their own the whole time. So what they reach in that level is something played here, as everywhere else."""
    room = party(1, 2)
    first = room.host
    first.sync()
    room.run()
    everybody(room, "LEVEL")
    room.leave(first)
    assert first.ours("save.dat.%s.mo_played" % SCRIPT) is None and not any("your own progress again" in line for line in first.said)
    first.reach(SCRIPT, "a mile")
    assert first.ours(KEPT) == "a mile" and first.ours("save.dat.%s.mo_played" % SCRIPT) is not None


def test_what_a_mod_has_not_saved_yet_as_the_room_is_opened():
    """It says it on the way into the camp, and there everybody passes before the run."""
    host, peer = with_mod(IN_THE_CAMP), with_mod(IN_THE_CAMP)
    host.go("LEVEL")
    changes(host, "an evening alone")
    host.menu()
    room = Room(host, peer)
    assert on(room) == ["an evening alone", "a new game"]
    everybody(room, "CAMP")
    room.run()
    assert on(room) == ["an evening alone"] * 2


def test_a_mod_that_has_the_games_save_and_no_text():
    """It brings a `savegame.sav`, and reads what is unlocked out of the engine. So those values are what everybody has to share."""
    room = Room(*[player(n, FILES, keeps=()) for n in (1, 2, 3)])
    everybody(room, "CAMP")
    room.run(asks=room.pcs[1])
    everybody(room, "LEVEL")
    assert [(pc.value("shortcuts"), pc.value("wins_normal")) for pc in room.pcs] == [(4, 1)] * 3
    room.leave(room.pcs[2])
    room.leave(room.host)
    ends(room)
    assert (room.host.value("shortcuts"), room.host.value("wins_normal")) == (5, 2)


def test_a_mod_that_keeps_nothing_and_goes_by_the_games_own_unlocks():
    """Where no mod keeps anything the others' unlocks stay their own, so that what they unlock in a room is theirs. A floor is
    built from the shortcuts and characters of one player all the same (src/house.lua), and from no other value."""
    room = Room(player(1, OTHER), player(2, OTHER))
    room.run()
    everybody(room, "LEVEL")
    assert [pc.value("wins_normal") for pc in room.pcs] == [1, 2] and not room.pcs[1].borrowing
    assert [list(pc.rt.eval("built").values())[-1] for pc in room.pcs] == ["4/101"] * 2


# ------------------------------------------------------------------ whole games on the real relay

OF_ALL = "save.dat.some.mod.mo_kept"

#: The mod builds its floors by what is reached in it: whoever is not free yet has a coffin somewhere.
BUILDS = """
set_callback(function()
    if state.screen_next ~= SCREEN.LEVEL then return end
    local n = 0
    for i = 1, #reached do n = (n * 31 + reached:byte(i)) % 1000003 end
    for c = 0, 2 do local a, b = prng:get_pair(c); prng:set_pair(c, a ~ n, b) end
end, ON.PRE_LEVEL_GENERATION)"""


def saves(n):
    return {OF_ALL: "save of %s" % n}


def bench(monkeypatch, players=2, server=False, builds=False):
    """The mod adds a dot to what is reached in it at each door (tests/whole_game.py)."""
    room = Bench(monkeypatch, players=players, server=server, hosted=True, player_files={n: saves(n) for n in range(1, 8)},
                 server_files=saves(5))
    room.play = walks
    if builds:
        for g in room.alive:
            g.rt.execute(BUILDS)
    return room


def newcomer(room, n, builds=False):
    g = room.newcomer(files=saves(n))
    if builds:
        g.rt.execute(BUILDS)
    return g


def has(room, games=None):
    return {g.port: (g["reached"], int(g["savegame.shortcuts"]), int(g["savegame.characters"])) for g in games or room.alive}


def on_one(room):
    """Every game that is in the run, on the same frame of it."""
    room.one_frame(lambda g: "", seconds=30)
    assert len(set(has(room).values())) == 1, has(room)


def file_of(g):
    return g.rt.eval("getFile('%s')" % OF_ALL)


def crashes(room, game, seconds):
    game.dead = True
    kept = {OF_ALL: file_of(game)}
    room.run(seconds)
    return room.starts_again(1, files=kept)


def restarts(room, *by):
    """These press Instant Restart, or everybody does, and the first level is there."""
    epoch = room.room.input_epoch
    room.run(3)     # (for so long after a start the pack takes the flag for its own warp's)
    room.play = lambda n, g: 0
    room.run(1)
    for g in by or room.players:
        if not g.dead:
            g.rt.execute(PRESS)
    room.until(lambda: room.room.input_epoch != epoch, 10)
    room.play = walks
    room.run(1)
    room.until(lambda: all(g["state.screen"] == 12 and g.at[1] > 0 for g in room.players if not g.dead), 60)


def everybody_to_the_camp(room):
    for g in room.players:
        g.rt.execute("Network.backToLobby(); InputSync.endSession(); warp(1, 1, THEME.BASE_CAMP)")
    room.run(8)


def told(room, *words):
    return [line for _, _, line in room.relay_log.lines if any(word in line for word in words)]


def test_which_run_it_is_that_begins(monkeypatch):
    """The relay says it with the start itself, that everybody in it has what was said last, and who is in it. Whoever comes in at a door hears from
    their own game that it is one."""
    notes = """
begun = {}
local was = SaveShare.beforeRun
function SaveShare.beforeRun(atDoor, number, word, slots)
    local who = {}
    for slot in pairs(slots or {}) do who[#who + 1] = tostring(slot) end
    table.sort(who)
    begun[#begun + 1] = string.format("%s %s %s of %s", tostring(atDoor), tostring(number), tostring(word), table.concat(who, "+"))
    return was(atDoor, number, word, slots)
end"""
    room = bench(monkeypatch, 2)
    room.run(1)
    room.leaves(room.players[0])
    room.players.pop(0)
    third = newcomer(room, 3)
    for g in (room.players[0], third):
        g.rt.execute(notes)
    room.run(2)
    room.start()
    number = room.room.input_epoch
    assert number > 0 and [list(g.rt.eval("begun").values()) for g in room.alive] == [["false %d 1 of 1+2" % number]] * 2  # (in the free slot)
    fourth = newcomer(room, 4)
    fourth.rt.execute(notes)
    comes_in(room, fourth)
    assert [word.split()[:2] for word in fourth.rt.eval("begun").values()] == [["true", str(number)]]


@pytest.mark.parametrize("server", [False, True])
def test_who_comes_in_has_what_the_others_have_reached(monkeypatch, server):
    room = bench(monkeypatch, 2, server, builds=True)
    room.start()
    room.floor(1)
    on_one(room)
    comes_in(room, newcomer(room, 4, builds=True))
    room.floor(3)
    on_one(room)
    restarts(room)
    on_one(room)
    assert not told(room, "came out diff", "loaded again", "could not come in")
    room.check()


@pytest.mark.parametrize("server", [False, True])
@pytest.mark.parametrize("away", [25, 150])
def test_whoever_opened_the_room_crashes_and_is_back(monkeypatch, server, away):
    """What they reach from there on is theirs, however long they were away. And after an instant restart everybody is on one again."""
    room = bench(monkeypatch, 3, server)
    room.start()
    room.floor(3)
    host = room.players[0]
    before = host["reached"]
    assert before == file_of(host) == "save of 1."
    host = crashes(room, host, away)
    comes_in(room, host)
    room.floor(host.at[0] + 4, 120)
    since = host["reached"]
    assert since.startswith(before + "..") and file_of(host) == since
    assert {g["reached"] for g in room.alive if g is not host} != {since}, "the others are on what was reached meanwhile as well"
    restarts(room)
    on_one(room)
    assert host["reached"].startswith(since)
    room.floor(3)
    on_one(room)
    room.check()


@pytest.mark.parametrize("server", [False, True])
def test_whoever_opened_the_room_had_no_line_for_a_while(monkeypatch, server):
    """Their game runs on, and has the camp's save in force until it is back."""
    room = bench(monkeypatch, 2, server)
    room.start()
    room.floor(1)
    host = room.players[0]
    line = bend_all(room, [], host.port)
    room.run(25)
    line()
    room.until(lambda: host["Network.phase"] == "lobby" and host["state.screen"] == 11, 40)
    comes_in(room, host)
    assert host["Network.slot"] == 1 and host["Network.isHost()"] and file_of(host) == host["reached"]
    everybody_to_the_camp(room)
    room.start()
    on_one(room)
    assert host["reached"] == file_of(host)


@pytest.mark.parametrize("server", [False, True])
def test_the_others_floors_are_built_from_more_by_then(monkeypatch, server):
    """Theirs came out different, so they come in at the door after that, with what the others have. Nobody else has a floor loaded
    again for it, and all that comes afterwards is one."""
    room = bench(monkeypatch, 2, server, builds=True)
    room.start()
    room.floor(3)
    host = crashes(room, room.players[0], 50)
    host.rt.execute(BUILDS)
    comes_in(room, host)
    room.until(lambda: told(room, "could not come in"), 5)
    room.until(lambda: not host["Network.isInRun()"], 5)
    comes_in(room, host)
    room.run(5)
    seen = told(room, "came out diff")
    assert len(seen) == 2 and host["reached"] == room.players[1]["reached"], "the referee's line, and what came of it"
    for _ in range(2):
        restarts(room)
        on_one(room)
        room.floor(3)
    assert told(room, "came out diff") == seen and not told(room, "loaded again")
    everybody_to_the_camp(room)
    room.start()
    on_one(room)
    assert host["reached"] == file_of(host), "from the next run on it is theirs"


@pytest.mark.parametrize("server", [False, True])
def test_somebody_comes_into_a_run_that_is_not_played_on_the_hosts(monkeypatch, server):
    """Whoever opened the room is back in it on their own, and the mod builds nothing by what is reached. (It does so from the third one
    on.) The third one has what the others play on, and with an instant restart everybody has the host's."""
    room = bench(monkeypatch, 2, server)
    room.start()
    room.floor(3)
    host = crashes(room, room.players[0], 25)
    comes_in(room, host)
    room.floor(host.at[0] + 2, 120)
    other = room.players[1]
    assert host["reached"] != other["reached"]
    third = newcomer(room, 4)
    comes_in(room, third)
    room.one_frame(lambda g: "", seconds=30)
    assert third["reached"] == other["reached"] != host["reached"]
    for g in room.alive:
        g.rt.execute(BUILDS)
    for _ in range(2):
        restarts(room)
        on_one(room)
        room.floor(3)
    assert host["reached"] == file_of(host) and not told(room, "came out diff", "loaded again", "could not come in")
    room.check()


def reaches(what, *games):
    """On this floor, or in the camp. (By itself the bench's mod reaches something at each door.)"""
    for g in games:
        g.rt.execute("reached = reached .. '%s'" % what)


def twice(room, host, *by):
    """These press Instant Restart, and in the run after that everybody does. Both are played on what the host has."""
    for who in (by, room.players):
        restarts(room, *who)
        host_has = host["reached"]
        assert [g["reached"] for g in room.players] == [host_has] * len(room.players)
    assert host_has == file_of(host)
    room.floor(3)
    on_one(room)
    assert not told(room, "came out diff", "loaded again")
    room.check()
    return host_has


def the_wipe(room):
    """Everybody in the run dies, and stands on the death screen."""
    for g in room.alive:
        g.rt.execute("wipeFrames = 60")
    room.play = lambda n, g: DOWN if g["state.screen"] == 12 else 0
    room.until(lambda: all(g["state.screen"] == 14 and g["state.loading"] == 0 for g in room.players), 20)
    room.play = lambda n, g: 0
    room.run(4)


@pytest.mark.parametrize("server", [False, True])
def test_something_is_reached_on_this_floor_and_somebody_waits_in_the_camp(monkeypatch, server):
    """They have what was reached before the last door."""
    room = bench(monkeypatch, 2, server, builds=True)
    room.start()
    room.floor(3)
    room.play = stands
    third = newcomer(room, 3, builds=True)
    room.run(8)
    playing = room.players[:2]
    assert not third["Network.isInRun()"] and third["reached"] == playing[0]["reached"] == "save of 1."
    reaches(" and a coffin", *playing, *[room.sim] if server else [])
    room.run(4)
    assert twice(room, playing[0], *playing) == "save of 1. and a coffin"


@pytest.mark.parametrize("server", [False, True])
@pytest.mark.parametrize("who", [0, 2])
def test_something_is_bought_in_the_camp_and_somebody_else_restarts(monkeypatch, who, server):
    """The one is back in the camp, player 2 is on the death screen still."""
    room = bench(monkeypatch, 3, server, builds=True)
    room.start()
    room.floor(1)
    the_wipe(room)
    one = room.players[who]
    one.rt.execute("warp(1, 1, THEME.BASE_CAMP)")
    room.until(lambda: one["state.screen"] == 11, 10)
    room.run(2)
    reaches(" and an upgrade", one)
    room.run(1)
    assert twice(room, room.players[0], room.players[1]) == "save of 1" + (" and an upgrade" if who == 0 else "")


@pytest.mark.parametrize("server", [False, True])
def test_whoever_comes_in_at_a_door_has_bought_something_in_the_camp(monkeypatch, server):
    """What the others are on has not changed since they came, so nobody says it again."""
    room = bench(monkeypatch, 2, server, builds=True)
    room.start()
    room.floor(1)
    room.play = stands
    third = newcomer(room, 3, builds=True)
    room.run(8)
    assert not third["Network.isInRun()"] and third["reached"] == "save of 1"
    for g in room.alive:    # nothing is reached at the doors
        g.rt.execute("set_callback(function() reached = reached:sub(1, -2); ModHost.saveNow() end, ON.TRANSITION)")
    reaches(" and an upgrade", third)
    room.run(1)
    room.play = walks
    comes_in(room, third)
    on_one(room)
    assert not told(room, "came out diff", "could not come in")
    assert twice(room, room.players[0]) == "save of 1"


@pytest.mark.parametrize("server", [False, True])
@pytest.mark.parametrize("who", [0, 1])
def test_something_is_reached_on_one_game_only(monkeypatch, who, server):
    """As a coffin that is there on that game alone. The floors after it may come out different, but not the next run."""
    room = bench(monkeypatch, 2, server)
    room.start()
    room.floor(1)
    reaches(" and a coffin", room.players[who])
    room.floor(3)
    for g in room.alive:
        g.rt.execute(BUILDS)
    assert twice(room, room.players[0]) == "save of 1%s." % (" and a coffin" if who == 0 else "")


def test_the_host_of_the_room_is_not_player_1(monkeypatch):
    """Whoever opened the room has gone, and somebody new has their place. After a vote it is player 1's game that asks for the restart."""
    room = bench(monkeypatch, 2, builds=True)
    room.leaves(room.players[0])
    room.players.pop(0)
    room.run(1)
    host, first = room.players[0], newcomer(room, 3, builds=True)
    room.run(2)
    assert host["Network.isHost()"] and [host["Network.slot"], first["Network.slot"]] == [2, 1]
    room.start()
    room.floor(1)
    room.play = stands
    third = newcomer(room, 4, builds=True)
    room.run(8)
    reaches(" and a coffin", host, first)
    room.run(1)
    assert third["reached"] == "save of 2"
    assert twice(room, host, host, first) == "save of 2 and a coffin"


def one_more_game(room, n):
    """Somebody has started theirs, and is in no room yet."""
    g = whole_game.Game(room, 22000 + n, files=saves(n), hosted=True, pet=n)
    g.rt.execute(BUILDS)
    room.games[g.port] = g
    room.players.append(g)
    room.run(0.1)
    return g


def joins(room, g):
    g.rt.execute('Network.config.serverHost, Network.config.serverPort = "%s", %d' % whole_game.RELAY)
    g.rt.execute('Network.room = "%s"; Network.connect({ t = "join" })' % room.code)


def presses_join(room, n):
    """Somebody presses JOIN, and nothing is waited for."""
    g = one_more_game(room, n)
    joins(room, g)
    return g


def after_a_wipe(monkeypatch, players=2, server=False, size=0):
    """Everybody looks at the death screen of a run. What the host has reached in the mod has some `size`: 24 kB are 41 parts, 0.3 s."""
    files = {n: saves(n) for n in range(1, 8)}
    files[1] = {OF_ALL: "save of 1" + "x" * size}
    room = Bench(monkeypatch, players=players, server=server, hosted=True, player_files=files, server_files=saves(5))
    for g in room.alive:
        g.rt.execute(BUILDS)
    room.start()
    room.floor(1)
    the_wipe(room)
    return room


def the_next_run(room, epoch):
    """...has begun, and everybody in it is on its first level. How much has each of them, and whose?"""
    room.until(lambda: room.room.input_epoch != epoch, 40)
    room.run(1)
    room.until(lambda: all(g["state.screen"] == 12 and g.at[1] > 0 for g in room.alive if g["Network.isInRun()"]), 60)
    return [(g["reached"][:9], len(g["reached"])) for g in room.alive if g["Network.isInRun()"]]


@pytest.mark.parametrize("who", [0, 1])
@pytest.mark.parametrize("after", [2, 6, 9, 11, 13, 16, 19])
def test_somebody_comes_while_a_run_waits_for_what_the_host_has(monkeypatch, who, after):
    """`after`: so many frames after somebody has pressed Quick Restart they press JOIN. Theirs is a game that is in the room from then on, so it
    is in the run too."""
    room = after_a_wipe(monkeypatch, size=24_000)
    epoch = room.room.input_epoch
    room.players[who].rt.execute(PRESS)
    for _ in range(after - 6):
        room.step()
    presses_join(room, 3)
    assert room.room.input_epoch == epoch, "the run has begun, so this tests nothing"
    assert the_next_run(room, epoch) == [("save of 1", 24_009)] * 3
    assert not told(room, "came out diff")


@pytest.mark.parametrize("size", [24_000, 300_000])
def test_somebodys_join_crosses_the_request_for_a_run(monkeypatch, size):
    """The relay begins nothing before the game that asks has heard of them, and what the host has goes out once more. If that is much, it takes longer than
    the ten seconds for which a game waits for an answer: it gave up, and the player who had pressed it did not know."""
    room = after_a_wipe(monkeypatch, size=size)
    room.run(12)
    host, other = room.players
    third, crossed = one_more_game(room, 3), []

    def rule(way, port, m):
        if way == "up" and m["t"] == "restart" and not crossed:
            crossed.append(room.ms)
            joins(room, third)
            return [60]

    room.rules.append(rule)
    epoch = room.room.input_epoch
    other.rt.execute(PRESS)
    assert the_next_run(room, epoch) == [("save of 1", size + 9)] * 3 and crossed
    assert not told(room, "came out diff") and "The server does not answer" not in other.said


@pytest.mark.parametrize("comes", [False, True])
@pytest.mark.parametrize("closed", [False, True])
def test_whoever_has_the_room_is_not_heard_as_somebody_asks_for_a_run(monkeypatch, closed, comes):
    """Their machine takes 7 s to load the camp, or their game is closed on the death screen. A run without their word is one that somebody who has just come
    plays on their own progress, and if they are gone everybody stands on its first floor until the relay has noticed. So it waits: until they are heard,
    or out of the room."""
    room = after_a_wipe(monkeypatch)
    host, other = room.players
    if closed:
        host.dead = True
    else:
        host.rt.execute("campMs = 7000; warp(1, 1, THEME.BASE_CAMP)")
        room.run(0.5)
    third = presses_join(room, 3) if comes else None
    room.run(0.7)
    epoch, began = room.room.input_epoch, room.ms
    other.rt.execute(PRESS)
    playing = the_next_run(room, epoch)
    assert playing == [("save of 2" if closed and not comes else "save of 1", 9)] * (len(room.players) - closed), (
        "whoever is alone plays on their own, and two of them on what whoever may be back in a moment has")
    assert room.ms - began < (17_000 if closed else 9_000), "they play %d ms after it was pressed" % (room.ms - began)
    assert ("The run starts as soon as everybody has the host's progress in the mods" in other.said) and not told(room, "came out diff")
    assert third is None or third["Network.isInRun()"]


@pytest.mark.parametrize("closed", [False, True])
def test_somebody_has_waited_in_the_camp_through_the_run_before(monkeypatch, closed):
    """The mod counts something as that run ends, and the host's game may be closed in the load of the death screen, before it could say so. Whoever has the
    room next says it."""
    room = bench(monkeypatch, 2, builds=True)
    room.start()
    room.floor(1)
    host, other = room.players
    room.play = stands
    third = newcomer(room, 3, builds=True)
    room.run(6)
    assert third["reached"] == other["reached"] and not third["Network.isInRun()"]
    for g in room.alive:
        g.rt.execute("wipeFrames = 60")
    gone = []
    if closed:
        def rule(way, port, m):
            if way == "up" and port == host.port:
                if gone:
                    return []
                if m["t"] == "loading" and m.get("b") == 1 and host["state.screen_next"] == 14:
                    gone.append(room.ms)    # its engine loads that now, and it never comes back
        room.rules.append(rule)
    room.play = lambda n, g: DOWN if g["state.screen"] == 12 else 0
    room.until(lambda: other["state.screen"] == 14 and other["state.loading"] == 0 and (gone or host["state.screen"] == 14), 20)
    host.dead = closed
    room.play = lambda n, g: 0
    reaches(" and a coffin", *[g for g in (host, other) if not g.dead])
    room.run(1)
    epoch = room.room.input_epoch
    other.rt.execute(PRESS)
    assert the_next_run(room, epoch) == [("save of 1", 22)] * (3 - closed)
    assert not told(room, "came out diff")


def test_something_is_bought_while_a_start_waits_for_the_servers_game(monkeypatch):
    """The players are back in the camp, and its game is on its way there. It was asked for by then, and what the host has was there for everybody."""
    room = after_a_wipe(monkeypatch, server=True)
    host, other = room.players
    room.sim.rt.execute("campMs = 2500")
    for g in room.players:
        g.rt.execute("warp(1, 1, THEME.BASE_CAMP)")
    room.until(lambda: all(g["state.screen"] == 11 and g["state.loading"] == 0 for g in room.players), 10)
    epoch = room.room.input_epoch
    for g in room.players:
        g.rt.execute("Network.setReady(true, 194)")
    room.run(0.2)
    host.rt.execute("atTheDoor()")
    room.play = lambda n, g: 32 if g is host else 0
    room.until(lambda: room.room.held_start is not None, 15)
    room.play = lambda n, g: 0
    room.run(0.1)
    reaches(" and an upgrade", other)
    assert room.room.held_start is not None and room.room.input_epoch == epoch
    assert the_next_run(room, epoch) == [("save of 1", 9)] * 3
    assert not told(room, "came out diff")


def starts(room):
    return len(told(room, " starting, seed="))


def a_late_start(room, seconds):
    """What asks the relay for a run is so long on its way from here on."""
    return room.bend(("restart", "start"), [1000 * seconds], "up")


def begins_twice(room, host_has, before):
    """The run has begun without something that the host has, and a moment later once more. From there on everybody has it, and is in one world."""
    room.until(lambda: starts(room) == before + 1, 10)
    first = room.ms
    room.until(lambda: starts(room) == before + 2, 10)
    assert room.ms - first < 2500, "the relay takes them for one: %s ms" % (room.ms - first)
    differed = told(room, "came out diff")
    room.play = walks
    room.run(2)
    room.floor(3, 60)
    on_one(room)
    assert room.same() and all(g["reached"].startswith(host_has) for g in room.alive)
    assert starts(room) == before + 2 and told(room, "came out diff") == differed
    room.check()


@pytest.mark.parametrize("players, server", [(2, False), (3, False), (2, True), (1, True)])
def test_everybody_goes_through_a_door_while_a_restart_is_on_its_way(monkeypatch, players, server):
    """All have pressed Quick Restart, and what the host's mod has is said. Then they pass the door of that floor, with which the mod reaches something, and only
    then the start is there: random stories have found it. The others went back to what was said, the host did not. So that run was played in two worlds,
    and nobody could come into it."""
    room = bench(monkeypatch, players, server, builds=True)
    room.start()
    host = room.players[0]
    room.until(lambda: host.at[1] >= 480, 20)
    a_late_start(room, 1.5)
    for g in room.players:
        g.rt.execute(PRESS)
    room.until(lambda: host["reached"] == "save of 1.", 5)
    room.rules.clear()
    assert starts(room) == 1, "the run has begun, so this tests nothing"
    begins_twice(room, "save of 1.", 1)


@pytest.mark.parametrize("who", [0, 1])
@pytest.mark.parametrize("where", ["camp", "death"])
def test_the_host_buys_something_while_a_start_is_on_its_way(monkeypatch, where, who):
    """In the camp behind everybody's back, or on the death screen, for a mod that does it there. It has not saved that yet."""
    room = after_a_wipe(monkeypatch)
    host = room.players[0]
    if where == "camp":
        for g in room.players:
            g.rt.execute("warp(1, 1, THEME.BASE_CAMP)")
        room.until(lambda: all(g["state.screen"] == 11 and g["state.loading"] == 0 for g in room.players), 10)
        room.run(2)
    a_late_start(room, 1)
    if where == "camp":
        host.rt.execute("atTheDoor()")
        room.play = lambda n, g: 32 if g is host else 0
    else:
        room.players[who].rt.execute(PRESS)
    room.run(0.8)
    room.rules.clear()
    reaches(" and an upgrade", host)
    assert starts(room) == 1, "the run has begun, so this tests nothing"
    begins_twice(room, "save of 1 and an upgrade", 1)


def one_world(room, begins):
    """Everybody plays, on the same progress and on the same floor, in the last of so many runs."""
    room.play = walks
    room.run(4)
    assert starts(room) == begins
    room.floor(3, 60)
    on_one(room)
    assert room.same() and starts(room) == begins
    room.check()


@pytest.mark.parametrize("players, slower, frames, begins", [
    (2, {22002: 60}, 6, 3),     # the host's screen fades out already, and the other one's does not
    (2, {22002: 100}, -1, 2),   # the host is still a frame before the door, and the other one is through it
    (2, {22002: 100}, -2, 2),
    (2, {22001: 60}, 6, 3),
    (3, {22003: 40}, 8, 3),
])
def test_a_start_comes_to_the_games_as_they_go_through_a_door(monkeypatch, players, slower, frames, begins):
    """A load under way comes to its end before the warp into the run, and in that the mod adds what it has reached with the door: on some games, and on others not.
    So they were in two worlds, and each floor of that run came out differently. `frames`: after the host has begun to leave 1-1."""
    def bench_():
        room = bench(monkeypatch, players, builds=True)
        room.SLOWER = slower
        room.start()
        room.until(lambda: room.players[0].at[1] >= 480, 20)
        return room, room.players[0]
    room, host = bench_()
    while host["state.loading"] == 0:
        last = host.at
        room.step()
    room, host = bench_()
    room.rules.append(lambda way, who, m: [] if way == "up" and m["t"] == "restart" else None)
    for g in room.players:
        g.rt.execute(PRESS)
    room.until(lambda: host.at[1] >= last[1] + min(frames, 0), 10)
    for _ in range(max(frames + 1, 0)):
        room.step()
    room.rules.clear()
    room.relay.start_run(room.room, frm="level")    # the relay's answer, at that moment
    one_world(room, begins)


@pytest.mark.parametrize("builds", [True, False])
@pytest.mark.parametrize("behind, loading", [(250, 1), (150, 3)])
def test_a_start_comes_to_the_servers_game_as_it_goes_through_a_door(monkeypatch, behind, loading, builds):
    """It plays a little behind the players, who are through that door already. What the mod adds there came on top of what it had been given for the run: it
    had to leave it for a floor then, or was on another progress than the players until the next one. `loading`: how far its screen was."""
    room = bench(monkeypatch, 2, True, builds)
    room.start()
    host, sim, epoch = room.players[0], room.sim, room.room.input_epoch
    room.until(lambda: host.at[1] >= 440, 20)
    sim.frozen_until = room.ms + behind
    room.until(lambda: host["state.loading"] == 1 and host["state.fade_timer"] == 7, 10)  # (its word for the run comes right after its door)
    for g in room.players:
        g.rt.execute(PRESS)
    room.until(lambda: sim["Network.inputEpoch"] == room.room.input_epoch != epoch, 10)
    assert (sim["state.screen_next"], sim["state.loading"], sim["reached"]) == (13, loading, "save of 1.")
    one_world(room, 2)
    assert room.room.sim_in_run and not told(room, "stepped out")


def test_the_host_ends_the_adventure_before_the_run_begins_once_more(monkeypatch):
    """Somebody's game closes as the first floor loads, and the host does not want to wait. The others go on without them. When the host comes in at the next
    door, that run is not begun once more."""
    room = bench(monkeypatch, 3)    # (the mod does not go by it here. Else the host is out of the run again for another floor)
    room.start()
    room.floor(1)
    the_wipe(room)
    host, second, third = room.players
    a_late_start(room, 1)
    second.rt.execute(PRESS)
    room.run(0.8)
    room.rules.clear()
    reaches(" and an upgrade", host)
    room.until(lambda: starts(room) == 2, 10)
    third.dead = True
    room.play = stands
    room.until(lambda: host["state.screen"] == 12 and host["state.loading"] == 0, 20)
    room.run(6)
    host.rt.execute("warp(1, 1, THEME.BASE_CAMP)")
    room.run(3)
    assert not host["Network.isInRun()"]
    room.play = walks
    room.until(lambda: host["Network.isInRun()"] and host["state.screen"] == 12 and host.at[1] > 0, 120)
    assert second.at[0] >= 3 and starts(room) == 2
    room.run(6)
    assert starts(room) == 2 and second["Network.isInRun()"]


def test_the_servers_game_has_not_said_yet_that_it_is_in_the_run_that_begins_once_more(monkeypatch):
    """It says every second where it is, and that can be lost. The run went on without it, and it came back at the next door."""
    room = after_a_wipe(monkeypatch, 2, True)
    a_late_start(room, 1)
    room.players[1].rt.execute(PRESS)
    room.run(0.8)
    room.rules.clear()
    reaches(" and an upgrade", room.players[0])
    room.bend(("at",), [], "up")
    begins_twice(room, "save of 1 and an upgrade", 1)
    assert room.room.sim_in_run and not told(room, "without the simulation server", "did not get to")


@pytest.mark.parametrize("server", [False, True])
@pytest.mark.parametrize("slow", [0, 1, 2])
def test_one_machine_needs_longer_for_the_floor_with_which_a_run_begins_twice(monkeypatch, slow, server):
    """The host's game asks for it only when everybody is on that floor: no other game is still on its way there from another screen."""
    room = after_a_wipe(monkeypatch, 3, server)
    late = room.players[slow]
    a_late_start(room, 1)
    room.players[1].rt.execute(PRESS)
    room.run(0.8)
    room.rules.clear()
    reaches(" and an upgrade", room.players[0])
    late.rt.execute("loadMs = 2500")
    room.until(lambda: starts(room) == 2, 10)
    room.until(lambda: late.at == (0, 0), 1)
    room.until(lambda: starts(room) == 3 or late.at[0] == 1 and late.at[1] > 0, 10)
    assert starts(room) == 2, "it was still loading"
    room.until(lambda: starts(room) == 3, 10)
    room.play = walks
    room.run(6)
    room.floor(3, 60)
    on_one(room)
    assert room.same() and all(g["reached"].startswith("save of 1 and an upgrade") for g in room.alive) and starts(room) == 3
    room.check()


@pytest.mark.parametrize("load", [100, 300, 800])
@pytest.mark.parametrize("players, server", [(2, False), (3, False), (2, True)])
def test_no_floor_is_loaded_again_just_before_a_run_begins_twice(monkeypatch, players, server, load):
    """The first floor comes out differently for that very reason. If another machine needs a moment longer for it than the host's, the relay had time to have it loaded again. With
    a mod that comes to something as each level begins the host had one more from that than what it had said for the second start, and that run was played in two worlds."""
    room = after_a_wipe(monkeypatch, players, server)
    for g in room.alive:
        g.rt.execute("""set_callback(function() reached = reached .. "l"; ModHost.saveNow() end, ON.LEVEL)""")
    host, other = room.players[0], room.players[-1]
    other.rt.execute("loadMs = %d" % load)
    a_late_start(room, 1)
    other.rt.execute(PRESS)
    room.run(0.8)
    room.rules.clear()
    reaches(" and an upgrade", host)
    assert starts(room) == 1, "the run has begun, so this tests nothing"
    room.play = walks
    room.until(lambda: starts(room) == 3, 10)
    assert not told(room, "came out diff", "loaded again")
    one_world(room, 3)
    assert not told(room, "came out diff", "loaded again") and not any("each time" in line for line in host.lines)


@pytest.mark.parametrize("who", ["nobody", "somebody else"])
def test_a_run_begins_once_if_the_host_has_reached_nothing_by_then(monkeypatch, who):
    room = after_a_wipe(monkeypatch, 3)
    a_late_start(room, 1)
    room.players[1].rt.execute(PRESS)
    room.run(0.8)
    room.rules.clear()
    if who == "somebody else":
        reaches(" and an upgrade", room.players[2])
    epoch = room.room.input_epoch
    assert starts(room) == 1 and the_next_run(room, epoch) == [("save of 1", 9)] * 3
    room.run(6)
    assert starts(room) == 2 and not told(room, "came out diff")


def test_somebody_in_the_camp_presses_restart_while_the_others_play(monkeypatch):
    """It is not theirs to restart. The host's game was asked first for what the mods are on, and had them all save in the middle of the run. Whatever
    else a mod does as it saves, it did on that game alone."""
    room = bench(monkeypatch, 2, builds=True)
    room.start()
    room.floor(1)
    room.play = stands
    third = newcomer(room, 3, builds=True)
    room.run(8)
    third.rt.execute("warp(1, 1, THEME.BASE_CAMP); state.quest_flags = 0")  # (that is no press yet)
    room.run(3)
    for g in room.alive:
        g.rt.execute("asked = 0; local was = ModHost.saveNow; function ModHost.saveNow(...) asked = asked + 1 return was(...) end")
    epoch, before, heard = room.room.input_epoch, len(room.wire), len(third.said)
    for _ in range(3):
        third.rt.execute(PRESS)
        room.run(2)
    assert third.said[heard:] == ["A run is on. You come in at its next door"] * 3 and third["state.screen"] == 11
    assert not [p.kind for p in room.wire[before:] if p.kind in ("saveask", "restart", "savedata", "saveown")]
    assert [g["asked"] for g in room.alive] == [0, 0, 0] and room.room.input_epoch == epoch
    room.play = walks
    comes_in(room, third)
    on_one(room)


@pytest.mark.parametrize("after", [18, 20, 22, 24, 26, 30])
def test_two_press_restart_one_after_the_other(monkeypatch, after):
    """The question of the second one can get to the host when the run has begun: no mod is asked to save in it, but once right before the game's own warp into it.
    And it is one run, whenever that was."""
    room = after_a_wipe(monkeypatch, 3, size=24_000)
    for g in room.alive:
        g.rt.execute("""asked, before = 0, 0
            local was = ModHost.saveNow
            function ModHost.saveNow(...)
                if Network.isInRun() and state.screen == SCREEN.DEATH then
                    before = before + 1
                elseif Network.isInRun() then
                    asked = asked + 1
                end
                return was(...)
            end""")
    epoch = room.room.input_epoch
    room.players[1].rt.execute(PRESS)
    for _ in range(after):
        room.step()
    room.players[2].rt.execute(PRESS)
    assert the_next_run(room, epoch) == [("save of 1", 24_009)] * 3
    began = room.room.input_epoch
    room.run(8)
    assert room.room.input_epoch == began and [(g["asked"], g["before"]) for g in room.alive] == [(0, 1)] * 3 and room.same()


@pytest.mark.parametrize("kinds", ["joined", "lobby", ("joined", "lobby")])
@pytest.mark.parametrize("lost", [1, 3])
def test_somebody_comes_and_what_the_relay_says_first_is_lost(monkeypatch, kinds, lost):
    """The host starts at once. The relay waits with it until the host's game has heard of them, and theirs has all of it as the run begins."""
    room = bench(monkeypatch, 1, builds=True)
    room.run(2)
    room.bend(kinds, lambda n: [] if n <= lost else [0], way="down")
    third = presses_join(room, 2)
    room.until(lambda: len(room.room.players()) == 2, 5)
    room.start()
    room.run(1)
    if not third["Network.isInRun()"]:
        room.play = walks
        comes_in(room, third)
    on_one(room)
    assert third["reached"].startswith("save of 1") and not told(room, "came out diff", "loaded again")
    room.floor(3)
    on_one(room)


@pytest.mark.parametrize("lost", [0, 1, 4])
def test_the_one_before_has_not_heard_that_whoever_opened_the_room_is_back(monkeypatch, lost):
    """Player 2 had the room for so long, restarts the run, and takes it still for theirs."""
    room = bench(monkeypatch, 3, builds=True)
    room.start()
    room.floor(3)
    first = crashes(room, room.players[0], 30)
    first.rt.execute(BUILDS)
    room.bend("lobby", lambda n: [] if n <= lost else [0], way="down", port=room.players[1].port)
    room.play = stands
    room.run(3)
    assert twice(room, first, *room.players[1:]).startswith("save of 1")


def test_who_asks_for_a_run_says_what_their_game_has_heard(monkeypatch):
    """The latest message that says who is in the room. So the relay can tell if somebody has come since (tests/test_house.py)."""
    room = bench(monkeypatch, 2)
    room.run(2)
    for ask, begin in (("start", room.start), ("restart", lambda: restarts(room))):
        begin()
        said = [p.msg.get("ln") for p in room.wire if p.way == "up" and p.kind == ask]
        assert said and all(room.room.people_n <= ln <= room.room.lobby_n for ln in said)
        room.floor(1)


@pytest.mark.parametrize("server", [False, True])
@pytest.mark.parametrize("players", [2, 3])
def test_whoever_opened_the_room_leaves_in_the_middle_of_a_run(monkeypatch, server, players):
    """The others press Instant Restart, and do not go to the camp in between. From there on it is the next one's, on their disk as well."""
    room = bench(monkeypatch, players, server, builds=True)
    room.start()
    room.floor(3)
    room.leaves(room.players[0])
    room.players.pop(0)
    room.run(3)
    second = room.players[0]
    assert second["reached"].startswith("save of 1") and file_of(second) == "save of 2"
    restarts(room)
    on_one(room)
    room.floor(3)
    on_one(room)
    assert second["reached"].startswith("save of 2.") and file_of(second) == second["reached"]
    if players == 3:
        assert file_of(room.players[1]) == "save of 3"
    assert not told(room, "came out diff", "loaded again")
    room.check()


@pytest.mark.parametrize("last", [1, 2])
@pytest.mark.parametrize("between", [0, 1, 6])
def test_the_servers_game_and_the_next_people(monkeypatch, last, between):
    """Its room stays open. The first ones go home, one after the other, and others come."""
    room = bench(monkeypatch, 2, True, builds=True)
    room.start()
    room.floor(1)
    for g in room.players[:] if last == 2 else room.players[::-1]:
        room.leaves(g)
        room.run(between)
    room.run(20)
    assert room.sim["state.screen"] == 11
    room.players.clear()
    for n in (3, 4):
        room.run(1)
        newcomer(room, n, builds=True)
    room.run(3)
    room.start()
    room.run(2)
    on_one(room)
    assert room.sim["reached"] == "save of 3"
    room.floor(3)
    assert not told(room, "came out diff", "stepped out")


def test_the_same_player_the_next_evening(monkeypatch):
    """They have played the mod alone in between."""
    room = bench(monkeypatch, 1, True)
    room.start()
    room.floor(1)
    room.leaves(room.players[0])
    room.run(20)
    room.players.clear()
    room.newcomer(files={OF_ALL: "save of 1 and an evening alone"})
    room.run(3)
    room.start()
    room.run(2)
    on_one(room)
    assert room.sim["reached"] == "save of 1 and an evening alone"


@pytest.mark.parametrize("lost", [0, 1, 3])
def test_the_next_one_does_not_know_yet_that_they_have_the_room(monkeypatch, lost):
    """The first player leaves in the moment in which a third one comes, and the message that says who is in the room does not get through to the
    second one."""
    room = bench(monkeypatch, 2)
    room.run(2)
    first, second = room.players
    third = whole_game.Game(room, 22003, files=saves(3), hosted=True, pet=3)
    room.games[22003] = third
    room.players.append(third)
    room.run(0.1)
    third.rt.execute('Network.config.serverHost, Network.config.serverPort = "%s", %d' % whole_game.RELAY)
    third.rt.execute('Network.room = "%s"; Network.connect({ t = "join" })' % room.code)
    room.until(lambda: any(p.kind == "savedata" and p.port == 22003 for p in room.wire), 5)
    room.bend("lobby", lambda n: [] if n <= lost else [0], way="down", port=22002)
    room.leaves(first)
    room.run(12)
    assert second["Network.isHost()"] and has(room, [second])[22002][0] == third["reached"] == "save of 2"


@pytest.mark.parametrize("size, wait", [(5_000, 1), (100_000, 1), (100_000, 4), (600_000, 2), (600_000, 10)])
def test_the_run_begins_soon_after_somebody_has_come(monkeypatch, size, wait):
    """The host has a save of that size. A friend comes in, and so many seconds later the host goes through the camp's door."""
    room = Bench(monkeypatch, players=1, server=False, hosted=True, player_files={1: {OF_ALL: "x" * size}})
    room.play = walks
    room.newcomer(files=saves(2))
    room.run(wait)
    began = room.ms
    room.start()
    assert (room.ms - began) / 1000 < {5_000: 3, 100_000: 5, 600_000: 16}[size]
    assert [len(g["reached"]) for g in room.alive] == [size] * 2
    room.floor(3)
    on_one(room)
