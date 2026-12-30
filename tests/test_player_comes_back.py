"""A player's connection (dev131): who they are to the relay, what their game does when the line or
the relay was gone, and how a run ends for a party that died together. The shipped Lua of every
game, on the real relay.

Until dev130 a game that was started again was a stranger. One the relay had given up on stood
still for half a minute, and then its session was over. A party that had died together was torn
apart by one lost datagram, or by one game some seconds behind.

Run:  python -m pytest tests/test_player_comes_back.py -q
"""

from __future__ import annotations

import json

import pytest

import whole_game
from player_rooms import Bench, bend_all, kind, player_id
from test_restart_at_a_door import PRESS
from whole_game import RELAY, Game, walk, whose

DOWN, MENU, CAMP, LEVEL, DEATH = 2048, 4, 11, 12, 14  # in this engine DOWN is the end of one's spelunker


def in_a_run(monkeypatch, players=2, play=lambda n, game: 0, **more):
    room = Bench(monkeypatch, players=players, **{"server": False, **more})
    room.play = play
    room.start()
    room.floor(1)
    return room


def cut(room, game):
    """Nothing gets from or to this game any more, until what this returns is called."""
    return bend_all(room, [], game.port)


def member(room, game):
    """What the relay has of this game, or None."""
    here = room.relay.rooms.get(room.code)
    return here and next((c for c in here.clients.values() if whose(c.push_addr[1]) == game.port), None)


def waits_in_the_camp(room, game):
    c = member(room, game)
    return (game["state.screen"] == CAMP and game["Network.phase"] == "lobby" and not game["InputSync.hasStarted()"]
            and c is not None and c.ready and c.left_run)


def plaque(game):
    """What the sign in this player's camp says of the run (src/menuUI.lua)."""
    if "plaque" not in game.asked:
        menu = (whole_game.PACK / "src" / "menuUI.lua").read_text(encoding="utf-8").replace("\r\n", "\n")
        parts = [menu[(i := menu.index(f"local function {name}(")):menu.index("\nend\n", i) + 5] for name in ("shownCode", "campView")]
        game.asked["plaque"] = game.rt.eval(
            "(function() " + "".join(parts) + " return function() local _, hint = campView(); return hint end end)()")
    return str(game.asked["plaque"]())


def hello_of(room, game, what="join"):
    return [p.msg for p in room.wire if p.way == "up" and p.port == game.port and p.kind == what]


# ------------------------------------------------------------------------- who they are


def test_a_game_started_again_is_who_it_was(monkeypatch):
    """It crashed, and was up again before the relay had given up on it. It has its place back."""
    room = in_a_run(monkeypatch, 3)
    first = room.players[1]
    room.leaves(first, "crash")
    room.run(4)
    again = room.starts_again(2)
    a, b = hello_of(room, first)[0], hello_of(room, again)[0]
    assert a["cid"] == b["cid"] and a["h"] != b["h"]
    assert again["Network.slot"] == 2
    room.until(lambda: waits_in_the_camp(room, again), 5)
    room.run(1)
    assert room.players[0]["InputSync.activePlayers()"] == 2, "the run goes on without it for now"
    room.check()


@pytest.mark.parametrize("players", [2, 4])
@pytest.mark.parametrize("hello", [[], [120]], ids=["is lost", "is overtaken"])
def test_and_its_first_hello(monkeypatch, players, hello):
    """Its heartbeat was there first, and kept the place of the crashed one. So it was somebody else in that room, or found it full for up to a minute."""
    room = in_a_run(monkeypatch, players)
    first = room.players[1]
    room.leaves(first, "crash")
    room.run(4)
    room.bend("join", lambda n: hello if n == 1 else [0], way="up")
    again = room.starts_again(2)
    assert again["Network.slot"] == 2 and again.said == [] and len(room.room.players()) == players
    assert {m["cid"] for m in hello_of(room, again)} == {hello_of(room, first)[0]["cid"]}
    room.until(lambda: waits_in_the_camp(room, again), 5)
    room.check()


def test_the_relay_knows_a_line_with_the_second_heartbeat(monkeypatch):
    """The first one is there before the game is in the room, so it counts for nobody. Without an answer to it the relay knew nothing of the line of whoever
    joins for half a second more, and a run that began by then had its input delay without it."""
    room = Bench(monkeypatch, server=False, players=2)
    joined = room.ms
    room.until(lambda: room.room.players()[1].ping_ms > 0, 5)
    assert room.ms - joined <= 500 + 2 * room.LATENCY
    room.start()
    assert not room.said("worst player ping=0 ms")


def test_an_id_is_made_once(monkeypatch):
    room = Bench(monkeypatch, server=False, players=1, player_files={"mo_player_id.txt": ""})
    game = room.players[0]
    kept = game.rt.eval("getFile('mo_player_id.txt')")
    (hello,) = hello_of(room, game, "create")
    assert len(hello["cid"]) == 32 and kept.split("\n")[0] == hello["cid"]
    room.leaves(game, "crash")
    room.run(9)
    again = room.starts_again(1)
    assert hello_of(room, again)[0]["cid"] == hello["cid"]
    room.check()


def test_a_pack_folder_from_another_computer_gets_an_id_of_its_own(monkeypatch):
    """Somebody passed on their whole pack folder. The relay would take the two for one player."""
    room = Bench(monkeypatch, server=False, players=1)
    friend = Game(room, 22050, files={"mo_player_id.txt": player_id(1)})
    friend.rt.execute("os.getenv = function(name) return name == 'COMPUTERNAME' and 'OTHER-PC' or nil end")
    room.games[22050] = friend
    room.players.append(friend)
    room.joins(friend)
    assert friend["Network.slot"] == 2 and room.players[0]["Network.slot"] == 1
    assert hello_of(room, friend)[0]["cid"] != player_id(1)[:32]
    assert friend.rt.eval("getFile('mo_player_id.txt')").split("\n")[0] == hello_of(room, friend)[0]["cid"]
    room.check()


def test_two_games_from_one_folder(monkeypatch):
    """On one computer, for a test. The second one takes another id for this launch, and leaves the
    file alone, which is the first one's."""
    room = Bench(monkeypatch, server=False, players=1)
    second = Game(room, 22050, files={"mo_player_id.txt": player_id(1)})
    room.games[22050] = second
    room.players.append(second)
    room.joins(second)
    assert second["Network.slot"] == 2 and room.players[0]["Network.slot"] == 1
    ids = [m["cid"] for m in hello_of(room, second)]
    assert ids[0] == player_id(1)[:32] and ids[-1] != ids[0] and len(ids[-1]) == 32
    assert second.rt.eval("getFile('mo_player_id.txt')") == player_id(1)
    room.check()


@pytest.mark.parametrize("copies", ([0, 40], [0, 900, 1800], [1500]))
@pytest.mark.parametrize("what", ("join", "error"))
def test_and_it_takes_one_other_id(monkeypatch, what, copies):
    """It is told twice that its id is another game's, or late, when it has said its hello again. It took
    a new one each time, and the relay had it in the room under one that it did not use any more. A
    minute later it was out (story 210 of the random ones)."""
    room = Bench(monkeypatch, server=False, players=1)
    room.bend(what, copies, port=22050)
    second = Game(room, 22050, files={"mo_player_id.txt": player_id(1)})
    room.games[22050] = second
    room.players.append(second)
    room.joins(second)
    room.run(6)
    assert second["Network.phase"] == "lobby" and second["Network.slot"] == 2 and len(room.room.players()) == 2
    c = member(room, second)
    assert c.hello == second["Network.connectionId"] and room.ms / 1000 - c.last_seen < 1
    assert len({m["cid"] for m in hello_of(room, second)}) == 2
    room.check()


# --------------------------------------------------------------- the line was gone


@pytest.mark.parametrize("seconds", (10, 40))
def test_a_player_whose_line_was_gone_is_back_in_the_room_by_itself(monkeypatch, seconds):
    """10 s: the relay had given up on them, and says so to the first word it hears. 40 s: their own
    game had given up as well, and asks until somebody answers."""
    room = in_a_run(monkeypatch, 3)
    game = room.players[1]
    back = cut(room, game)
    room.run(seconds)
    back()
    room.until(lambda: waits_in_the_camp(room, game), 5)
    assert game["Network.slot"] == 2 and not game["InputSync.hasStarted()"]
    assert any("Getting back into the room" in t for t in game.said) and "Back in the room" in game.said
    for other in (room.players[0], room.players[2]):
        assert other["InputSync.activePlayers()"] == 2 and other["state.screen"] == LEVEL
    room.check()


def test_the_host_too(monkeypatch):
    room = in_a_run(monkeypatch, 2)
    host, other = room.players
    back = cut(room, host)
    room.run(10)
    back()
    room.until(lambda: waits_in_the_camp(room, host), 5)
    assert host["Network.slot"] == 1 and host["Network.isHost()"]
    assert other["Network.runHostSlot"] == 2 and other["state.screen"] == LEVEL
    room.check()


def test_a_line_that_was_gone_in_the_camp(monkeypatch):
    room = Bench(monkeypatch, server=False, players=2)
    room.run(1)
    game = room.players[1]
    back = cut(room, game)
    room.run(20)
    assert member(room, game) is None
    back()
    room.until(lambda: member(room, game) is not None and member(room, game).ready, 5)
    room.start()
    room.floor(1)
    assert game["InputSync.activePlayers()"] == 2
    room.check()


@pytest.mark.parametrize("server", (False, True))
@pytest.mark.parametrize("seconds, screen", [(5, 1), (11, 2), (27, 1), (27, 2)])
def test_everybodys_line_was_gone_at_once(monkeypatch, seconds, screen, server):
    """The relay's own, or one that they all share. They play on as if nothing had been."""
    room = in_a_run(monkeypatch, 3, play=walk, server=server)
    if screen == 2:
        room.until(lambda: all(g.at[0] == 2 for g in room.players), 30)
    lines = [cut(room, g) for g in room.players]
    room.run(seconds)
    for back in lines:
        back()
    room.floor(5, 60)
    room.play = lambda n, game: 0
    room.run(1)
    assert room.same()
    assert not [p for p in room.wire if p.kind == "player_left"] and len(room.room.in_run()) == 3 + server
    room.check()


@pytest.mark.parametrize("server", (False, True))
def test_everybodys_line_was_gone_for_long(monkeypatch, server):
    """Every game has given up on the relay by itself, and finds its room again. That run is over."""
    room = in_a_run(monkeypatch, 3, server=server)
    lines = [cut(room, g) for g in room.players]
    room.run(50)
    for back in lines:
        back()
    room.until(lambda: all(g["Network.phase"] == "lobby" and g["state.screen"] == CAMP for g in room.players), 10)
    room.until(lambda: all(c.ready for c in room.room.players()), 5)
    assert [g["Network.slot"] for g in room.players] == [1, 2, 3] and not room.room.started
    room.start()
    room.floor(1)
    assert room.same()
    room.check()


def test_a_place_that_is_lost_is_not_asked_for_for_ever(monkeypatch):
    room = in_a_run(monkeypatch)
    game = room.players[1]
    cut(room, game)
    room.run(95)
    assert game["Network.phase"] == "error" and game["Network.lastError"] == "Connection to server lost"
    assert game["state.screen"] == CAMP
    asked = len(hello_of(room, game))
    room.run(5)
    assert len(hello_of(room, game)) == asked
    room.check()


def test_who_goes_to_the_menu_meanwhile_is_out(monkeypatch):
    room = in_a_run(monkeypatch)
    game = room.players[1]
    back = cut(room, game)
    room.run(40)
    assert game["Network.phase"] == "connecting"
    game.rt.execute("state.screen_next = SCREEN.MENU; state.loading, state.fade_timer = FADE.OUT, 8")
    room.run(1)
    assert game["Network.phase"] == "idle"
    back()
    room.run(3)
    assert game["Network.phase"] == "idle" and member(room, game) is None
    room.check()


def test_a_relay_that_was_started_again(monkeypatch):
    """Its rooms are gone. Everybody is told so within a second or two, and stands in the camp."""
    room = in_a_run(monkeypatch)
    room.relay_starts_again()
    room.run(3)
    for game in room.players:
        assert game["Network.phase"] == "idle" and game["state.screen"] == CAMP
        assert "the server has no such room any more" in game["Network.lastError"]
    room.check()


def to_the_menu(room, game):
    game.rt.execute("state.screen_next = SCREEN.MENU; state.loading, state.fade_timer = FADE.OUT, 8")
    room.until(lambda: game["state.screen"] == MENU and game["state.loading"] == 0, 5)


def by_the_menu(room, game, how="{ t = 'create' }"):
    """HOST, JOIN or QUEUE in the main menu. The character select and the camp come by themselves then."""
    said = len(game.said)
    game.rt.execute(f"Network.connect({how})")
    room.until(lambda: game["state.screen"] == CAMP and game["state.loading"] == 0, 10)
    assert "Pick your character!" in game.said[said:]
    room.run(1)


@pytest.mark.parametrize("over", ["the relay was started again", "their line was gone", "they left it", "they went to the menu"])
def test_the_next_room_after_one_without_a_run(monkeypatch, over):
    """No character select came, and three seconds later they were out: "Left the online session". It was taken for somebody who had
    been through it in this room, and had gone back to the menu."""
    room = Bench(monkeypatch, players=1, server=False)
    game = room.players[0]
    to_the_menu(room, game)
    game.rt.execute("Network.leave()")
    by_the_menu(room, game)
    if over == "the relay was started again":
        room.relay_starts_again()
        room.run(4)
    elif over == "their line was gone":
        back = cut(room, game)
        room.run(100)
        back()
    to_the_menu(room, game)
    if over == "they left it":  # (the menu has a row for it)
        game.rt.execute("Network.leave()")
    assert (game["Network.phase"] == "lobby") == (over == "they went to the menu")
    by_the_menu(room, game)
    room.run(5)
    assert game["Network.phase"] == "lobby" and "Left the online session" not in game.said
    assert [c.ready for c in room.relay.rooms[game["Network.room"]].players()] == [True]
    room.check()


def test_who_was_ready_in_one_public_room_is_not_so_in_the_next(monkeypatch):
    """A run began with them there while they were in the main menu, without a character select and without a door."""
    room = Bench(monkeypatch, players=2, server=False)
    one, two = room.players
    for g in (one, two):
        to_the_menu(room, g)
        g.rt.execute("Network.leave()")

    def through_the_door(game):
        game.rt.execute("atTheDoor()")
        room.play = lambda n, g: 32 if g is game else 0
        room.run(0.3)
        room.play = lambda n, g: 0
    by_the_menu(room, one, "{ t = 'matchmake' }")
    through_the_door(one)
    assert one.said[-1] == "Ready! The run starts once everyone is ready"
    room.relay_starts_again()
    room.run(4)
    by_the_menu(room, two, "{ t = 'matchmake' }")
    through_the_door(two)
    to_the_menu(room, one)
    by_the_menu(room, one, "{ t = 'matchmake', find = 1 }")
    room.run(5)
    here = room.relay.rooms[one["Network.room"]]
    assert not here.started and {c.slot: c.ready for c in here.players()} == {two["Network.slot"]: True, one["Network.slot"]: False}
    through_the_door(one)
    room.until(lambda: all(g["Network.isInRun()"] and g.at[1] > 20 for g in room.players), 20)
    room.check()


@pytest.mark.parametrize("how", ["{ t = 'create' }", "{ t = 'matchmake' }"], ids=["their own room", "a public one"])
def test_a_restart_that_was_open_in_one_room_is_not_so_in_the_next(monkeypatch, how):
    """It waited for the server's game. A relay on the same PC answers before the next frame, so this game never saw itself without a room, and
    asked again in the new one: a run began there with nobody else in it."""
    room = Bench(monkeypatch, players=2, server=True)
    room.LATENCY = 0
    room.play = lambda n, g: 0
    game = room.players[0]
    room.sim.frozen_until, room.room.sim.at = room.ms + 60000, "death"
    game.rt.execute(PRESS)
    room.run(0.1)
    assert room.room.held_start is not None
    to_the_menu(room, game)
    mark = len(room.wire)
    by_the_menu(room, game, how)
    room.run(8)
    assert not [p.kind for p in room.wire[mark:] if p.port == game.port and p.kind in ("restart", "start")]
    assert not room.relay.rooms[game["Network.room"]].started and game["state.screen"] == CAMP
    room.check()


def test_nor_is_the_end_of_a_run_that_nobody_knew_of(monkeypatch):
    """They had died, and somebody else's game stood still. The next room, which has no run, was taken for the answer."""
    room = in_a_run(monkeypatch)
    room.LATENCY = 0
    game, mate = room.players
    mate.frozen_until = room.ms + 60000
    game.rt.execute("for i = 1, 2 do players[i].health = 0 end")
    room.until(lambda: game["state.screen"] == DEATH, 20)
    room.run(1)
    assert game["Network.endAnswer()"] == "wait"
    to_the_menu(room, game)
    said = len(game.said)
    by_the_menu(room, game)
    room.run(5)
    assert game.said[said:] == ["Pick your character!"] and game["Network.phase"] == "lobby"
    room.check()


@pytest.mark.parametrize("others", ["leave", "are at its end too"])
def test_who_they_have_picked_is_known_though_one_datagram_was_lost(monkeypatch, others):
    """Somebody new in a public room asks for a run with Quick Restart in the camp, without having been through a door there. The one word that said whom they
    play as was lost, and it was the character that the relay takes for whoever has said nothing."""
    room = in_a_run(monkeypatch)
    room.room.public = True
    room.relay.push_lobby(room.room)
    room.run(0.5)
    new = room.games[22050] = Game(room, 22050, files={"mo_player_id.txt": player_id(3)}, pet=3)
    room.players.append(new)
    new.rt.execute("state.items.player_select[1].character = 200")
    room.bend("ready", lambda n: [] if n == 1 else [0], "up", new.port)
    room.joins(new)
    room.run(2)
    if others == "leave":
        for g in room.players[:2]:
            room.leaves(g)
    else:
        room.play = lambda n, g: DOWN if g is not new and g["state.screen"] == LEVEL else 0
        room.until(lambda: all(g["state.screen"] == DEATH for g in room.players[:2]), 30)
        room.play = lambda n, g: 0
    room.until(lambda: not room.room.started, 20)
    room.run(1)
    epoch = room.room.input_epoch
    new.rt.execute(PRESS)
    room.until(lambda: room.room.started and room.room.input_epoch != epoch and new["Network.isInRun()"] and new.at[1] > 20, 20)
    assert room.room.run_payload["chars"][str(member(room, new).slot)] == 200
    room.check()


@pytest.mark.parametrize("server", [False, True], ids=["players' room", "with the server's game"])
def test_who_is_still_saying_hello_is_not_told_that_nobody_knows_them(monkeypatch, server):
    """The first heartbeat goes out with the hello, and has no room in it yet."""
    room = Bench(monkeypatch, server=server)
    room.run(3)
    assert not [p for p in room.wire if p.kind == "gone"]
    assert all(len(hello_of(room, g, "create") + hello_of(room, g)) == 1 for g in room.alive)
    room.check()


def test_nor_when_the_heartbeat_was_faster(monkeypatch):
    room = Bench(monkeypatch, server=False, players=1)
    second = Game(room, 22050, files={})
    room.games[22050] = second
    room.players.append(second)
    room.bend("join", [100])
    room.joins(second)
    room.run(3)
    assert len(hello_of(room, second)) == 1 and second["Network.phase"] == "lobby"
    assert not any("Getting back into the room" in t for t in second.said)
    room.check()


def test_every_word_but_those_of_play_says_which_connection_it_is(monkeypatch):
    """What still arrives from the one before is nothing then. Inputs and checks have the run's number."""
    room = in_a_run(monkeypatch, play=walk)
    room.floor(3)
    game = room.players[1]
    game.rt.execute("Network.endMyRun()")
    room.run(1)
    sent = {}
    for p in room.wire:
        if p.way == "up" and p.port == game.port and (p.kind != "ping" or p.ms > 1000):  # (not before `joined`)
            sent.setdefault(p.msg["t"], set()).add(p.msg.get("h"))
    own = {game["Network.connectionId"]}
    assert {kind for kind, h in sent.items() if h != own} == {"state", "world"}
    assert {"join", "ready", "event", "ack", "ping", "endrun", "loading"} <= set(sent)
    room.check()


def test_a_word_from_a_stranger_changes_nothing(monkeypatch):
    """`gone` counts with the name of this very connection."""
    room = in_a_run(monkeypatch)
    game = room.players[1]
    for text in ('{"t":"gone"}', '{"t":"gone","room":"%s","h":"0-1"}' % room.code):
        room.post(("127.0.0.1", game.at_port), text)
    room.run(2)
    assert game["Network.phase"] == "ingame" and len(hello_of(room, game)) == 1
    room.check()


# --------------------------------------------------------------------- how a run ends


def dies_at(f):
    return lambda n, game: DOWN if game["state.screen"] == LEVEL and game.at[1] >= f else 0


def test_a_party_that_dies_together_stays_together(monkeypatch):
    """Player 2's game stood still for five seconds just then."""
    room = in_a_run(monkeypatch, play=dies_at(150))
    first, second = room.players
    for g in room.players:
        g.rt.execute("wipeFrames = 60")
    room.until(lambda: second.at >= (1, 165), 10)
    second.frozen_until = room.ms + 5000
    room.until(lambda: first["state.screen"] == DEATH, 5)
    assert second.at < first.at or second["state.screen"] == LEVEL
    room.run(4)
    assert first["Network.phase"] == "lobby" and member(room, first) is not None, "it left the room"
    room.until(lambda: second["state.screen"] == DEATH, 10)
    room.run(1)
    assert room.room.started is False and len(room.room.clients) == 2
    room.play = lambda n, game: 0
    room.restart(frm="death", who=1)
    room.until(lambda: all(g["InputSync.activePlayers()"] == 2 and g["state.screen"] == LEVEL
                           for g in room.players), 10)
    assert room.same()
    room.check()


@pytest.mark.parametrize("wire", ("own", "old"))
@pytest.mark.parametrize("late", ("lobby", "chat", "joined", "error"))
def test_what_was_still_under_way_from_the_room_before(monkeypatch, late, wire):
    """They left and opened a room of their own at once. A lobby of the old room had a higher number than
    those of the new one, which changed nothing any more. An event was taken for the new room's. The
    answer to an earlier hello was taken for the one to this. (A connection with a socket of its own
    does not even hear what was for the one before.)"""
    room = Bench(monkeypatch, server=False, players=2, old_wire=wire == "old")
    one, two = room.players
    for n in range(12):  # a lobby with some history
        one.rt.execute(f"Network.setReady({'true' if n % 2 else 'false'}, 194)")
        room.run(0.1)
    if late == "error":  # a code that nobody has, typed on the way
        two.rt.execute("Network.leave()")
        room.run(0.02)
    rule = room.bend(late, [60 if late in ("lobby", "chat") else 90], way="down", port=two.port)
    if late == "lobby":
        one.rt.execute("Network.setReady(true, 194)")
    elif late == "chat":
        one.rt.execute("Network.sendEvent('chat', { text = 'x' })")
    elif late == "joined":  # the answer to a hello that had been sent twice
        again = next(p.msg for p in room.wire if p.way == "up" and p.port == two.port and p.kind == "join")
        room.relay.datagram_received(json.dumps(again).encode(), ("127.0.0.1", two.at_port))
    else:
        two.rt.execute('Network.connect({ t = "join", room = "NOPE" })')
    room.run(0.05)
    room.rules.remove(rule)
    assert [p.kind for p in room.wire if p.way == "down" and p.port == two.port and p.kind == late]
    two.rt.execute("""told = {}
        Network.onEvent("chat", function(p) told[#told + 1] = "chat" end)
        Network.onEvent("mark", function(p) told[#told + 1] = p.n end)
        Network.leave()""")
    room.run(0.02)
    two.rt.execute('Network.connect({ t = "create" })')
    room.run(3)
    own = next(r for r in room.relay.rooms.values() if r.code != room.code)
    for n in range(1, 31):  # until the number of the stray one has come
        room.relay.sequence_event(own, 0, "mark", {"n": n})
        room.run(0.02)
    room.run(1)
    assert two["Network.room"] == own.code and two["Network.isHost()"] and two["#Network.lobbyPlayers"] == 1
    assert two["Network.lobbyN"] == own.lobby_n and two["Network.lastError"] is None
    assert list(two.rt.eval("told").values()) == list(range(1, 31))


def test_a_lobby_that_was_overtaken_by_the_next(monkeypatch):
    room = Bench(monkeypatch, server=False, players=2)
    two = room.players[1]
    room.run(1)
    before = room.relay.lobby(room.relay.rooms[room.code])
    room.newcomer()
    room.run(1)
    room.relay.send(("127.0.0.1", two.at_port), before)
    for _ in range(10):
        room.run(0.02)
        assert two["#Network.lobbyPlayers"] == 3


@pytest.mark.parametrize("wire", ("own", "old"))
def test_an_answer_of_the_room_before_is_none_to_what_was_said_in_this_one(monkeypatch, wire):
    """The numbers of what a game says begin anew with each connection. The late receipt for the first
    thing it had said in the old room, and it let go of the first thing it had said in the new one,
    which had been lost: the relay waited for that one for ever, and heard nothing that came after it."""
    room = Bench(monkeypatch, server=False, players=2, old_wire=wire == "old")
    one, two = room.players
    room.run(1)
    rule = room.bend("event_ack", [300], way="down", port=two.port)
    two.rt.execute("Network.sendEvent('chat', { text = 'x' })")
    room.run(0.05)
    room.rules.remove(rule)
    two.rt.execute("Network.leave()")
    room.run(0.02)
    two.rt.execute('Network.connect({ t = "create" })')
    room.until(lambda: two["Network.phase"] == "lobby", 2)
    rule = room.bend("chat", [None], way="up", port=two.port)
    for n in range(3):
        two.rt.execute(f"Network.sendEvent('chat', {{ text = '{n}' }})")
    room.run(0.05)
    room.rules.remove(rule)
    room.run(2)
    own = next(r for r in room.relay.rooms.values() if r.code != room.code)
    assert own.event_seq == 3 and next(iter(own.clients.values())).next_client_seq == 4


# Server IP 127.0.0.1: this game starts the relay, and has it end
RUNS_THE_RELAY = """
    ran = {}
    os.execute = function(command)
        if command:find("Modded Online Server", 1, true) then
            ran[#ran + 1] = command:match("^%w+")
        end
        return true
    end
    Network.requirePython = function() return "py" end
    local open = io.open
    io.open = function(path, how)
        return path:find("server.py", 1, true) and { close = function() end } or open(path, how)
    end
    Network.launchLocalServer()
"""


def ran(game):
    return [game[f"ran[{i}]"] for i in range(1, int(game["#ran"]) + 1)]


def test_the_relay_on_a_players_machine_stays_for_the_others(monkeypatch):
    """The host left by the menu. Their game ended the relay, and with it what everybody else was
    playing. It ends by itself with its last room."""
    room = in_a_run(monkeypatch, 3)
    host = room.players[0]
    host.rt.execute(RUNS_THE_RELAY)
    assert ran(host) == ["taskkill", "start"], "one from before could be of another version"
    host.rt.execute("Network.leave()")
    assert ran(host)[2:] == []
    assert "Their server runs on this PC" in host.said[-1]
    # a room of their own on it, and out again: still nobody else's end
    host.rt.execute("Network.launchLocalServer()")
    assert ran(host)[2:] == ["start"], "(which exits at once where one is running)"
    host.rt.execute("Network.leave()")
    assert ran(host)[3:] == []


@pytest.mark.parametrize("how", ("alone", "it does not answer"))
def test_and_ends_with_the_game_otherwise(monkeypatch, how):
    room = in_a_run(monkeypatch, 1 if how == "alone" else 2)
    host = room.players[0]
    host.rt.execute(RUNS_THE_RELAY)
    if how == "alone":
        host.rt.execute("Network.leave()")
    else:
        cut(room, host)
        room.until(lambda: host["Network.phase"] == "error", 90)
    assert ran(host) == ["taskkill", "start", "taskkill"]


@pytest.mark.parametrize("seconds", (4, 7, 20))
def test_a_party_dies_together_and_one_of_them_is_cut_off(monkeypatch, seconds):
    """The relay cannot say how the run went on. Three seconds of that, and the game left the room."""
    room = in_a_run(monkeypatch, 3, play=dies_at(150))
    for g in room.players:
        g.rt.execute("wipeFrames = 60")
    third = room.players[2]
    room.until(lambda: third["state.screen"] == DEATH, 10)
    back = cut(room, third)
    room.run(seconds)
    back()
    room.run(6)
    assert third["Network.phase"] == "lobby" and member(room, third) is not None, third.said[-3:]
    assert not any("You left the room" in t for t in third.said)
    assert not room.room.started and len(room.room.clients) == 3
    room.check()


def test_the_others_play_on_and_one_who_died_alone_is_cut_off(monkeypatch):
    """It hears that as soon as it hears anything."""
    room = in_a_run(monkeypatch, 3)
    third = room.players[2]
    third.rt.execute("for i = 1, 3 do players[i].health = 0 end")
    room.until(lambda: third["state.screen"] == DEATH, 5)
    back = cut(room, third)
    room.run(6)
    assert third["Network.phase"] == "lobby"
    back()
    room.until(lambda: third["Network.phase"] == "idle", 3)
    room.run(0.2)
    assert room.room.started and len(room.room.clients) == 2
    room.check()


@pytest.mark.parametrize("lost", ("up", "down"))
def test_the_end_of_a_run_that_was_not_heard(monkeypatch, lost):
    room = in_a_run(monkeypatch, play=dies_at(150))
    room.bend(["endrun", "ended"], lambda n: [] if n < 4 else [0], way=lost)
    room.until(lambda: all(g["state.screen"] == DEATH for g in room.players), 10)
    room.run(4)
    assert room.room.started is False and len(room.room.clients) == 2
    assert all(g["Network.phase"] == "lobby" for g in room.players)
    asked = len([p for p in room.wire if p.kind == "endrun"])
    room.run(3)
    assert len([p for p in room.wire if p.kind == "endrun"]) == asked, "the answer has come"
    room.check()


def test_who_gives_up_alone_leaves(monkeypatch):
    """End Adventure: everybody dies, on one game. The others play on, and are not kept waiting."""
    room = in_a_run(monkeypatch, 3)
    game = room.players[2]
    game.rt.execute("for i = 1, 3 do players[i].health = 0 end")
    room.until(lambda: game["state.screen"] == DEATH, 5)
    room.until(lambda: game["Network.phase"] == "idle", 5)
    room.run(1)
    assert len(room.room.clients) == 2 and room.room.started
    for other in room.players[:2]:
        assert other["InputSync.activePlayers()"] == 2 and other["state.screen"] == LEVEL
    room.check()


def test_a_relay_that_never_answers(monkeypatch):
    """One before 1.0.35. As until dev130: three seconds decide."""
    room = in_a_run(monkeypatch, 3)
    room.bend("ended", [])
    game = room.players[2]
    game.rt.execute("Network.serverVersion = '1.0.34'")
    game.rt.execute("for i = 1, 3 do players[i].health = 0 end")
    room.until(lambda: game["Network.phase"] == "lobby", 5)
    room.run(2)
    assert game["Network.phase"] == "lobby"
    room.run(2)
    assert game["Network.phase"] == "idle"
    assert len([p for p in room.wire if p.kind == "endrun"]) <= 7
    room.check()


# ------------------------------------------------------------------ and the next begins


# a camp with its main door, and this game's player in front of it
AT_THE_DOOR = """
    local door = spawn_entity(ENT_TYPE.FLOOR_DOOR_MAIN_EXIT, 3, 100)
    local plain = get_entities_by
    get_entities_by = function(kind, mask, layer)
        if kind == ENT_TYPE.FLOOR_DOOR_MAIN_EXIT then return { door } end
        if kind == ENT_TYPE.FLOOR_DOOR_STARTING_EXIT then return {} end
        return plain(kind, mask, layer)
    end
    get_entity(door).set_pre_update_state_machine = function() return 1 end
    spawn_player(1); players[1].x, players[1].y = 3, 100
"""


def test_the_camps_door_while_a_run_is_on(monkeypatch):
    """The room's host is back after a crash, and goes through it as usual. The relay has nothing to
    start: "Starting the run!", and ten seconds later "The server does not answer"."""
    room = in_a_run(monkeypatch, 3)
    room.leaves(room.players[0], "crash")
    room.run(4)
    back = room.starts_again(1)
    room.until(lambda: waits_in_the_camp(room, back), 5)
    assert back["Network.isHost()"]
    back.rt.execute(AT_THE_DOOR)
    room.play = lambda n, game: 32 if game is back else 0
    said = len(back.said)
    room.run(0.3)
    room.play = lambda n, game: 0
    room.run(12)
    assert back.said[said:] == ["A run is on. You come in at its next door"]
    assert not [p for p in room.wire if p.kind == "start" and p.port == back.port]
    room.check()


def dead_and_away(monkeypatch, players=2):
    """They all died, and the last one's line was gone before anybody pressed anything. The others are in
    their next run when it is there again, and that game still stands on the death screen."""
    room = in_a_run(monkeypatch, players, play=dies_at(150))
    for g in room.players:
        g.rt.execute("wipeFrames = 60")
    late = room.players[-1]
    room.until(lambda: all(g["state.screen"] == DEATH for g in room.players), 10)
    room.run(1)
    back = cut(room, late)
    room.run(20)
    room.play = lambda n, game: 0
    room.players[0].rt.execute(PRESS)
    room.run(16)
    back()
    room.until(lambda: late["Network.phase"] == "lobby" and "Back in the room" in late.said, 5)
    room.run(1)
    assert late["state.screen"] == DEATH and room.room.started
    return room, late


@pytest.mark.parametrize("public", (False, True), ids=("a private room", "a public one"))
@pytest.mark.parametrize("players", (2, 3, 4))
def test_restart_on_the_death_screen_while_the_others_play(monkeypatch, players, public):
    """The relay restarts nothing for somebody who is not in the run. Nothing was to be seen of that, however
    often it was pressed (story 214 of the random ones). In a public room it took a door as well until dev132, as if they were
    new there."""
    room, late = dead_and_away(monkeypatch, players)
    room.room.public = public
    room.relay.push_lobby(room.room)
    room.run(0.5)
    epoch, said = room.room.input_epoch, len(late.said)
    late.rt.execute(PRESS)
    room.until(lambda: waits_in_the_camp(room, late), 5)
    assert late.said[said:] == ["A run is on. You come in at its next door"]
    room.run(12)
    assert late["state.screen"] == CAMP and late.said[said + 1:] == [], "and that was all"
    room.play = walk
    room.floor(3)
    assert late["Network.isInRun()"] and room.room.input_epoch == epoch
    assert len(room.room.in_run()) == players and room.same()
    room.check()


def test_in_the_camp_of_a_public_room_it_takes_a_door(monkeypatch):
    """There one is ready who has gone through a door of it, and whoever has left the run for the camp has not."""
    room = in_a_run(monkeypatch, 3)
    room.room.public = True
    room.relay.push_lobby(room.room)
    room.run(0.5)
    late = room.players[-1]
    late.rt.execute("play_adventure()")
    room.until(lambda: late["state.screen"] == CAMP and late["state.loading"] == 0, 5)
    room.run(5)
    said = len(late.said)
    late.rt.execute(PRESS)
    room.run(5)
    assert late.said[said:] == ["A run is on. Enter a door to come into it"]
    assert late["state.screen"] == CAMP and not member(room, late).ready
    assert plaque(late) == "Enter a DOOR to come into the run"
    late.rt.execute(AT_THE_DOOR)
    room.play = lambda n, game: 32 if game is late else 0
    room.run(0.3)
    assert late.said[said + 1:] == ["Ready! You come in at the run's next door"]  # (it was the text for a new run)
    assert plaque(late) == "You come in at the run's next door"
    room.play = walk
    room.floor(3)
    assert late["Network.isInRun()"] and room.same()
    room.check()


@pytest.mark.parametrize("public", (True, False), ids=("a public room", "a private one"))
def test_where_nobody_comes_in_at_a_door(monkeypatch, public):
    """One of the games cannot let anybody in. Whoever is new in a public room is in the next run only if they have gone through a door
    of the camp. They read that they were in it, run after run, and stood there."""
    room = in_a_run(monkeypatch, 2, player_files={"mo_nojoin.on": ""})
    room.room.public = public
    room.relay.push_lobby(room.room)
    room.run(1)
    new = room.newcomer()
    room.run(5)
    assert new["Network.roomJoins"] is None and new["Network.roomStarted"]
    if not public:
        assert new.said[-1] == plaque(new) == "A run is on. You're in the next one"
        room.restart()
        room.until(lambda: len(room.room.in_run()) == 3 and all(g.at == (1, 20) for g in room.players), 20)
        return
    assert new.said[-1] == "A run is on. Enter a door to be in the next one"
    room.restart()
    room.run(5)
    assert not new["Network.isInRun()"] and new.said[-1] == "A run is on. Enter a door to be in the next one"
    assert plaque(new) == "Enter a DOOR to be in the next run"
    new.rt.execute(AT_THE_DOOR)
    room.play = lambda n, game: 32 if game is new else 0
    room.run(0.3)
    room.play = lambda n, game: 0
    assert new.said[-1] == "Ready! A run is on, and you're in the next one"
    assert plaque(new) == "A run is on. You're in the next one"
    new.rt.execute(PRESS)
    room.run(1)
    assert new.said[-1] == "A run is on. You're in the next one"
    room.restart()
    room.until(lambda: len(room.room.in_run()) == 3 and all(g.at == (1, 20) for g in room.players), 20)
    room.check()


@pytest.mark.parametrize("frames", (7, 8))
@pytest.mark.parametrize("public", (True, False), ids=("a public room", "a private one"))
def test_at_the_door_while_it_is_open_if_the_run_is_over(monkeypatch, public, frames):
    """The third one is dead, and their line is gone. The other two die as well, and for some seconds nobody knows if that was all of
    them. Whoever was at the door by then was ready, and not ready, and ready with every frame that the button was down. When the run
    was over they were not, whatever they had read, and everybody waited for them."""
    room = in_a_run(monkeypatch, 3)
    room.room.public = public
    room.relay.push_lobby(room.room)
    room.run(1)
    one, two, gone = room.players
    room.play = lambda n, game: DOWN if game is gone else 0
    room.run(0.5)
    cut(room, gone)
    room.run(0.3)
    room.play = lambda n, game: DOWN if game is not gone else 0
    room.until(lambda: one["state.screen"] == DEATH and two["state.screen"] == DEATH, 20)
    room.play = lambda n, game: 0
    one.rt.execute("play_adventure()")
    room.until(lambda: one["state.screen"] == CAMP and one["state.loading"] == 0, 5)
    room.run(1)
    one.rt.execute(AT_THE_DOOR)
    said = len(one.said)
    assert room.room.started
    room.play = lambda n, game: 32 if game is one else 0
    for _ in range(frames):
        room.step()
    room.play = lambda n, game: 0
    room.run(0.5)
    assert one.said[said:] == ["Ready! You come in at the run's next door" if public else "A run is on. You come in at its next door"]
    room.until(lambda: not room.room.started, 20)
    room.run(3)
    assert member(room, one).ready and [p["ready"] for p in one["Network.lobbyPlayers"].values()][0]
    assert one.said[-1] == "Run over — pick your character for the next one!"
    # and the next run begins as ever
    two.rt.execute("play_adventure()")
    room.until(lambda: two["state.screen"] == CAMP and two["state.loading"] == 0, 5)
    presses = two if public else one
    presses.rt.execute(AT_THE_DOOR)
    room.play = lambda n, game: 32 if game is presses else 0
    room.run(0.2)
    room.play = lambda n, game: 0
    room.until(lambda: all(g["Network.isInRun()"] and g.at[1] > 20 for g in (one, two)), 20)
    room.check()


def test_who_is_ready_at_a_shortcut_when_the_others_restart(monkeypatch):
    """A run that is restarted begins at 1-1, for whoever comes into it from another door of the camp too. They read: "This server is
    out of date — the camp door you started at was ignored"."""
    room = in_a_run(monkeypatch, 2, player_files={"mo_nojoin.on": ""})
    room.room.public = True
    room.relay.push_lobby(room.room)
    room.run(1)
    new = room.newcomer()
    shortcut = AT_THE_DOOR.replace("MAIN_EXIT", "?").replace("STARTING_EXIT", "MAIN_EXIT").replace("?", "STARTING_EXIT")
    new.rt.execute(shortcut + "local there = get_entity(door); function there:get_target() return 5, 1, 8 end")
    room.play = lambda n, game: 32 if game is new else 0
    room.run(0.3)
    room.play = lambda n, game: 0
    assert member(room, new).start_dest == [5, 1, 8] and new.said[-1] == "Ready! A run is on, and you're in the next one"
    room.restart()
    room.until(lambda: len(room.room.in_run()) == 3 and all(g.at == (1, 20) for g in room.players), 20)
    assert new.said[-1] == room.players[0].said[-1] == "Here we go — good luck!"
    assert room.same() and [(g["state.world"], g["state.level"]) for g in room.players] == [(1, 1)] * 3
    room.check()


def test_in_the_camp_of_a_public_room_that_the_others_have_left(monkeypatch):
    """There is no run to come into any more, so it begins one, with whoever has pressed. It had nobody in it: they read that they are in the next one, and there
    was never another one, for whoever came after them neither."""
    room = in_a_run(monkeypatch, 2)
    room.room.public = True
    room.relay.push_lobby(room.room)
    new = room.newcomer()
    for g in room.players[:2]:
        room.leaves(g)
    room.run(1)
    assert not room.room.started and not member(room, new).ready
    new.rt.execute(PRESS)
    room.until(lambda: new["Network.isInRun()"] and new["state.screen"] == 12 and new.at[1] > 20, 10)
    another = room.newcomer()
    room.run(2)  # (until they stand in it)
    another.rt.execute(AT_THE_DOOR)
    room.play = lambda n, game: 32 if game is another else 0
    room.run(0.3)
    room.play = lambda n, game: walk(1, game) if game is new else 0  # (alone in the run, so theirs is the first spelunker)
    room.until(lambda: another["Network.isInRun()"] and another.at[0] == new.at[0] and another.at[1] > 20, 60)
    assert room.same()
    room.check()


def test_and_so_in_the_camp(monkeypatch):
    """Instant Restart works anywhere in the camp. The player is where they have to be. The third press
    began a run of that game's own."""
    room = in_a_run(monkeypatch, 3)
    room.leaves(room.players[1], "crash")
    room.run(4)
    back = room.starts_again(2)
    room.until(lambda: waits_in_the_camp(room, back), 5)
    epoch, said = room.room.input_epoch, len(back.said)
    for n in range(5):
        back.rt.execute(PRESS)
        room.run((3, 11)[n % 2])
        assert back.said[said:] == (n + 1) * ["A run is on. You come in at its next door"]
        assert waits_in_the_camp(room, back) and room.room.input_epoch == epoch
    room.play = walk
    room.floor(3)
    assert back["Network.isInRun()"] and room.same()
    room.check()


def test_whoever_ends_the_adventure_again_and_again_comes_in_each_time(monkeypatch):
    """That is how somebody who has died comes back at the next door. After the second time they read "You're in the next one", and stood in the camp until the others were through with
    that run (dev134, story 890143 of the random ones)."""
    room = in_a_run(monkeypatch, 2, play=walk)
    late, other = room.players[1], room.players[0]
    for n in range(4):
        late.rt.execute("play_adventure()")
        room.until(lambda: waits_in_the_camp(room, late), 10)
        room.until(lambda: late["Network.isInRun()"] and late["state.screen"] == 12 and late.at[0] == other.at[0] and late.at[1] > 30, 60)
        s = late.at[0]
        room.until(lambda: all(g["state.screen"] == 12 and g.at[0] == s + 2 and g.at[1] > 30 for g in room.players), 60)
    assert room.same() and len(room.said("comes in on screen")) == 4
    room.check()


def test_who_has_had_their_tries_is_told_so(monkeypatch):
    room = in_a_run(monkeypatch, 2)
    room.leaves(room.players[1], "crash")
    room.run(4)
    back = room.starts_again(2)
    room.until(lambda: waits_in_the_camp(room, back), 5)
    member(room, back).join_tries = whole_game.srv.JOIN_TRIES
    room.relay.push_lobby(room.room)
    room.run(0.5)
    said = len(back.said)
    back.rt.execute(PRESS)
    room.run(3)
    assert back.said[said:] == ["A run is on. You're in the next one"]
    assert back["state.screen"] == CAMP
    room.check()


def test_between_two_runs_only_the_host_starts_one(monkeypatch):
    """In the camp of a private room. The others' press did nothing, and the third began a run of their own."""
    room = Bench(monkeypatch, players=2, server=False)
    room.run(2)
    guest = room.players[1]
    said = len(guest.said)
    for n in range(5):
        guest.rt.execute(PRESS)
        room.run((3, 11)[n % 2])
        assert guest.said[said:] == (n + 1) * ["Only the host can start the run!"]
        assert guest["state.screen"] == CAMP and not room.room.started
    room.players[0].rt.execute(PRESS)
    room.floor(1)
    room.check()


def test_a_vote_is_heard_while_the_host_is_in_the_camp(monkeypatch):
    """Only the lobby host's game asked for the new run, and it had no vote to count."""
    room = in_a_run(monkeypatch, 3)
    host = room.players[0]
    host.rt.execute("Network.endMyRun(); InputSync.endSession(); warp(1, 1, THEME.BASE_CAMP)")
    room.until(lambda: host["state.screen"] == CAMP, 5)
    before = room.room.input_epoch
    for g in room.players[1:]:
        g.rt.execute("Network.sendEvent('restart_vote', {})")
    room.until(lambda: room.room.input_epoch != before, 5)
    room.floor(1)
    assert room.players[1]["InputSync.activePlayers()"] == room.players[2]["InputSync.activePlayers()"]
    room.check()


def test_a_run_that_starts_without_somebody_is_not_theirs(monkeypatch):
    """They came into the room and are still picking their character. The others restart."""
    room = in_a_run(monkeypatch)
    third = Game(room, 22003, files={"mo_player_id.txt": player_id(3)})
    room.games[22003] = third
    room.players.append(third)
    room.run(0.1)
    third.rt.execute(f'Network.config.serverHost, Network.config.serverPort = "{RELAY[0]}", {RELAY[1]}')
    third.rt.execute(f'Network.room = "{room.code}"; Network.connect({{ t = "join" }})')
    third.rt.execute("state.screen, state.screen_next = SCREEN.CHARACTER_SELECT, SCREEN.CHARACTER_SELECT")
    room.until(lambda: third["Network.phase"] == "lobby", 5)
    room.restart()
    room.run(2)
    assert third["Network.phase"] == "lobby" and not third["InputSync.hasStarted()"]
    assert third["state.screen"] == 9 and third["#warps"] == 0
    assert [g["InputSync.activePlayers()"] for g in room.players[:2]] == [2, 2]
    room.check()


def test_a_readiness_that_was_lost_while_the_others_play(monkeypatch):
    room = in_a_run(monkeypatch)
    room.add_player(3)
    room.bend("ready", lambda n: [] if n < 3 else [0], port=22003)
    third = room.players[2]
    third.rt.execute("Network.setReady(false)")
    room.until(lambda: member(room, third).ready, 8)
    room.check()


def test_a_start_that_was_lost_comes_again(monkeypatch):
    """The host pressed at the door of the camp once, and the door stayed dead."""
    room = Bench(monkeypatch, server=False, players=2)
    room.until(lambda: all(c.ready for c in room.room.players()), 5)
    host = room.players[0]
    room.bend("start", lambda n: [] if n < 3 else [0])
    host.rt.execute("""
        local door = spawn_entity(ENT_TYPE.FLOOR_DOOR_MAIN_EXIT, 5, 100)
        local e = get_entity(door)
        e.type.id, e.mask = ENT_TYPE.FLOOR_DOOR_MAIN_EXIT, MASK.FLOOR
        function e:set_pre_can_enter() end
        players[1] = { x = 5, y = 100, health = 4 }
        local plain = get_entities_by
        get_entities_by = function(kind, mask, layer)
            if kind == ENT_TYPE.FLOOR_DOOR_MAIN_EXIT then return { door } end
            if kind == ENT_TYPE.FLOOR_DOOR_STARTING_EXIT then return {} end
            return plain(kind, mask, layer)
        end""")
    room.play = lambda n, game: 32 if n == 1 and game["state.screen"] == CAMP else 0
    room.until(lambda: room.room.started, 8)
    room.floor(1)
    room.check()
