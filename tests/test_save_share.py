"""In a room everybody plays on the progress of whoever has the room, so that a mod that goes by its own builds the same world on every
game. And nobody's own progress is touched by that.

Until dev132 the host's files were written over everybody else's and put back later. A game that was closed or killed in between,
or one death on the host's unlocks, cost the player their own. Since dev133 no progress of a host is written to a file at all
(src/saveShare.lua). tests/save_pc.py has the PCs that this is played on, and tests/test_progress.py what one PC keeps. Whose progress
it is when the host changes, or somebody comes into a run, is in tests/test_whose_progress.py.

Run:  python -m pytest tests/test_save_share.py -q
"""

from __future__ import annotations

import base64
import fnmatch
import importlib.util
import random
import re
import struct

import pytest

from save_pc import COMMA, FILES, OTHER, PACK, PLACE, SCRIPT, Pc, Room, game, source
from test_progress import DAT, OLD, Life, live

SAV = "savegame.sav"


def player(n, *ticked, closed=True, **how):
    """Somebody who has reached something in each mod and in the game itself. They are in the main menu, and the game is fresh."""
    pc = Pc(**how)
    pc.put(SAV, game("the player %d" % n, shortcuts=n, characters=10 + n))
    pc.own(FILES, game("hd as installed"), file=SAV)
    pc.ticks(*(ticked or (FILES, SCRIPT)))
    for name in pc.hosted:
        if name in pc.keeps:
            pc.reach(name, "%s of player %d" % (name, n))
    pc.plays("saved by player %d" % n, shortcuts=3 + n, characters=100 + n, wins_normal=n)
    if closed:
        pc.close()
    pc.menu()
    return pc


def lobby(pc, slot, *others, started=False):
    """They are in a room, in that slot. The slots of all who are in it, the host's first."""
    pc.rt.eval("lobby")(slot, started, *others)
    pc.frames(2)


def guest(**how):
    """...in a room of player 1, who has not sent anything yet."""
    pc = player(2, **how)
    lobby(pc, 2, 1, 2)
    return pc


def said(pc, kind):
    return sum(pc.rt.eval("sent[%d].kind" % n) == kind for n in range(1, int(pc.rt.eval("#sent")) + 1))


def as_text(values):
    return " ".join("%s=%s" % both for both in values.items())


def parts(texts, number=1, run=False, values=""):
    """What a host sends, written down here a second time: the values under no name, then each mod and its text. Every one of them has its
    length ahead of it. All of that in pieces of 600 bytes, each as base64."""
    blob = b"".join(struct.pack("<I", len(one)) + one for both in {"": values, **texts}.items() for one in (text.encode() for text in both))
    count = max(1, -(-len(blob) // 600))
    return [{"g": number, "f": "save.dat", "c": 1, "i": n + 1, "n": count, "d": base64.b64encode(blob[n * 600:(n + 1) * 600]).decode(),
             **({"r": 1} if run else {})} for n in range(count)]


def comes(pc, payload, slot=1, kind="savedata"):
    pc.rt.eval("function(kind, payload, slot) takes[kind](payload, slot) end")(kind, pc.rt.table_from(payload), slot)


def sends(pc, texts, slot=1, number=1, run=False, **values):
    for part in parts(texts, number, run, as_text(values)):
        comes(pc, part, slot)


def reached(pc):
    return {name: pc.reached(name) for name in pc.hosted}


# ---------------------------------------------------------------- everybody on one


def test_everybody_plays_on_the_progress_of_who_has_the_room():
    pcs = [player(n) for n in (1, 2, 3)]
    room = Room(*pcs)
    assert [pc.borrowing for pc in pcs] == [False, True, True]
    for pc in pcs:
        assert reached(pc) == {FILES: "hdmod of player 1", SCRIPT: "randomizer of player 1"}
    for by in range(3):     # whoever hosts the run
        pcs[by].go("CHARACTER_SELECT")      # where the player's own are in force
        room.run(by=by)
        for screen in ("CAMP", "LEVEL", "TRANSITION", "LEVEL"):
            for pc in pcs:
                pc.go(screen)
                assert (pc.value("shortcuts"), pc.value("characters"), pc.value("wins_normal")) == (4, 101, 1), (pc.slot, screen)
    for pc in pcs:
        assert list(pc.rt.eval("built").values()) == ["4/101"] * 12, "a floor was built with somebody's own"


def test_what_is_a_yes_or_no_stays_one():
    """A number where the engine has a boolean is an error there."""
    host, peer = player(1), player(2)
    host.gets(seeded_unlocked=True)
    Room(host, peer)
    peer.go("CAMP")
    assert peer.value("seeded_unlocked") is True
    peer.go("MENU")
    assert peer.value("seeded_unlocked") is False


def test_who_is_unlocked_has_a_bit_for_each_up_to_the_highest():
    """And floors are built from all of them (src/house.lua)."""
    host, peer = player(1), player(2)
    host.gets(characters=0xFFFFFFFF)
    Room(host, peer)
    peer.go("CAMP")
    assert peer.value("characters") == 0xFFFFFFFF


def test_what_the_host_does_not_have_nobody_has():
    """The host's mod begins anew. The others' go on from their own otherwise, and build other floors."""
    host = Pc()
    host.ticks(FILES, SCRIPT)
    host.menu()
    peer = player(2)
    host.rt.execute("reached = {}")     # it has not even begun
    room = Room(host, peer)
    assert reached(peer) == {FILES: "a new game", SCRIPT: "a new game"}
    room.leave(peer)
    assert reached(peer) == {FILES: "hdmod of player 2", SCRIPT: "randomizer of player 2"}


def test_a_text_can_have_any_bytes_and_a_mod_any_name():
    """The wire is JSON, so a text goes over it as base64. Every byte and every length modulo 3."""
    mods = (FILES, SCRIPT, OTHER, COMMA)
    host, peer = (player(n, *mods, installed=mods, keeps=mods) for n in (1, 2))
    host.rt.execute("""
        local all = {}
        for n = 0, 255 do all[#all + 1] = string.char(n) end
        all = table.concat(all)
        for n, name in ipairs(ModHost.hostedPacks()) do reached[name] = all:rep(n * 9) .. ("x"):rep(n - 1) end""")
    host.go("OPTIONS")      # they save
    host.menu()
    Room(host, peer)
    hexed = "function(name) return (reached[name]:gsub('.', function(c) return ('%02x'):format(c:byte()) end)) end"
    for name in mods:
        assert peer.rt.eval(hexed)(name) == host.rt.eval(hexed)(name), name


@pytest.mark.parametrize("careless", [(), (FILES, SCRIPT)])
@pytest.mark.parametrize("name", [FILES, SCRIPT])
def test_a_host_who_has_just_installed_the_mod(careless, name):
    """They have ticked Modded Online in the main menu and opened a room from there, so their mod has not saved once. A loader may take an
    empty text for no news. Then the others would stay on their own, and have other worlds."""
    host, peer = Pc(careless=careless), player(2, name, careless=careless)
    host.ticks(name)
    host.put(PLACE + "save.dat.%s.mo_kept" % name, None)
    host.start(killed=True, late={})
    Room(host, peer)
    assert (host.reached(name), peer.reached(name)) == ("a new game", "a new game")


@pytest.mark.parametrize("new", [FILES, SCRIPT])
def test_a_host_with_an_older_mod_and_a_new_one(new):
    """Only the new one is asked to save, and it gets into its own file."""
    host, peer = player(1), player(2)
    for what in ("kept", "played"):
        host.put(PLACE + "save.dat.%s.mo_%s" % (new, what), None)
    host.start(killed=True, late={})
    Room(host, peer)
    texts = {**{FILES: "hdmod of player 1", SCRIPT: "randomizer of player 1"}, new: "a new game"}
    assert reached(host) == texts and reached(peer) == texts
    assert {name: host.ours("save.dat.%s.mo_kept" % name) for name in texts} == texts


def test_a_mod_that_loads_or_saves_later_gets_the_hosts_as_well():
    host, peer = player(1), player(2)
    Room(host, peer)
    assert peer.rt.eval("function(mod) return SaveShare.context(mod, ON.LOAD).load() end")(FILES) == "hdmod of player 1"
    peer.reach(FILES, "further on in the room")
    assert peer.rt.eval("function(mod) return SaveShare.context(mod, ON.LOAD).load() end")(FILES) == "further on in the room"


# ------------------------------------------------------- and everybody's own is safe


def own(pc, n):
    """Everything is that of player `n` again."""
    assert not pc.borrowing
    assert reached(pc) == {FILES: "hdmod of player %d" % n, SCRIPT: "randomizer of player %d" % n}
    assert (pc.value("shortcuts"), pc.value("characters"), pc.value("wins_normal")) == (3 + n, 100 + n, n)


def nothing_of(pc, n):
    """No file has anything of player `n` in it."""
    for path, text in pc.disk.items():
        assert "player %d" % n not in text, "%s: %r" % (path, text)
        if path.endswith(SAV):
            assert "shortcuts=%d" % (3 + n) not in text and "characters=%d" % (100 + n) not in text, "%s: %r" % (path, text)


@pytest.mark.parametrize("careless", [(), (FILES, SCRIPT)])
@pytest.mark.parametrize("name", [FILES, SCRIPT])
@pytest.mark.parametrize("end", ["they leave", "closed"])
def test_the_first_evening_of_somebody_who_has_just_installed_the_mod(careless, name, end):
    """...and goes into a friend's room from the main menu. What the mod begins with has to be there for afterwards, or it stays on the
    friend's in memory and writes that down as theirs."""
    host, peer = player(1, name, careless=careless), Pc(careless=careless)
    peer.tick(name)
    peer.menu()
    peer.start(late={})
    room = Room(host, peer)
    room.run()
    assert peer.reached(name) == "%s of player 1" % name
    peer.go("CAMP")
    if end == "they leave":
        room.leave(peer)
        peer.go("MENU")
        peer.go("CAMP")
        assert peer.reached(name) == "a new game"
    peer.start(late={})
    peer.go("CAMP")
    assert peer.reached(name) == "a new game"
    nothing_of(peer, 1)


def an_evening(room, peer):
    """They play a while in the room, and die in it."""
    room.run()
    for pc in room.pcs:
        pc.go("CAMP")
    for n in range(2):
        peer.reach(FILES, "in the room %d" % n)
        peer.gets(wins_normal=7 + n, deepest_area=5)     # the game notes that by itself
        peer.go("DEATH")
        peer.go("CAMP")


ENDS = {
    "they leave in the camp": lambda room, pc: room.leave(pc),
    "they leave in a level": lambda room, pc: (pc.go("LEVEL"), room.leave(pc), pc.go("MENU")),
    "they leave in the main menu": lambda room, pc: (room.run(False), pc.menu(), room.leave(pc)),
    "the host is gone, and they have the room": lambda room, pc: (room.run(False), pc.menu(), room.leave(room.pcs[0]), room.leave(pc)),
    "the game is closed in the camp": lambda room, pc: pc.start(),
    "the game is closed in a level": lambda room, pc: (pc.go("LEVEL"), pc.start()),
    "the game is closed on the death screen": lambda room, pc: (pc.go("LEVEL"), pc.go("DEATH"), pc.start()),
    "the game is closed in the main menu, in the room": lambda room, pc: (pc.menu(), pc.start()),
    "the game is closed before they play": None,
}


@pytest.mark.parametrize("end", ENDS)
def test_nothing_of_the_hosts_ever_comes_to_a_disk(end):
    host, peer = player(1), player(2)
    before = peer.disk
    room = Room(host, peer)
    nothing_of(peer, 1)
    if ENDS[end] is None:
        peer.start()
    else:
        an_evening(room, peer)
        nothing_of(peer, 1)
        assert peer.borrowing
        ENDS[end](room, peer)
    own(peer, 2)
    nothing_of(peer, 1)
    peer.close()
    own(peer, 2)
    assert peer.restarts == 0
    assert peer.disk == {**before, "~/" + SAV: before["~/" + SAV]}, "what one PC keeps is another one after it"


@pytest.mark.parametrize("quick, silent", [(False, False), (True, False), (False, True), (True, True)])
def test_a_death_in_the_room_writes_the_players_own(quick, silent):
    """The game saves as the death screen begins, all that it has in its memory. Until dev132 the host's unlocks stood in it then, and one
    death was enough to have them in one's own save for good. Not every load has a frame before it, nor is a script told of every
    one. If neither is so the host's get into the file, and the next start puts it right."""
    host, peer = player(1), player(2, SCRIPT)
    room = Room(host, peer)
    room.run()
    peer.go("LEVEL", quick, silent)
    peer.gets("further on")
    peer.go("DEATH", quick, silent)
    right = game("further on", shortcuts=5, characters=102, wins_normal=2)
    if quick and silent:
        assert peer.file(SAV) == game("further on", shortcuts=4, characters=101, wins_normal=1)
        peer.start()
        peer.plays("further on")
    assert peer.file(SAV) == right


@pytest.mark.parametrize("call", ["save_progress", "load_death_screen"])
def test_so_does_a_mod_that_has_the_game_save_in_a_level(call):
    host, peer = player(1), player(2)
    room = Room(host, peer)
    room.run()
    peer.go("LEVEL")
    assert peer.value("shortcuts") == 4
    peer.rt.execute(call + "()")
    peer.fine()
    assert peer.ours(SAV) == game("saved by player 2", shortcuts=5, characters=102, wins_normal=2)
    if call == "save_progress":
        assert peer.value("shortcuts") == 4, "the level goes on with the player's own"


def test_what_is_reached_on_the_hosts_unlocks_is_not_the_players():
    """It goes on with them for as long as they play on them."""
    host, peer = player(1), player(2)
    room = Room(host, peer)
    room.run()
    peer.go("LEVEL")
    peer.gets(wins_normal=9)
    peer.go("DEATH")
    assert peer.value("wins_normal") == 2
    peer.go("LEVEL")
    assert peer.value("wins_normal") == 9
    for _ in range(20):
        peer.go("TRANSITION")
        peer.go("LEVEL")
    assert len(peer.ours("savegame.sav.hdmod.mo_fields")) < 200, "it grows with every floor"
    room.leave(peer)
    assert peer.value("wins_normal") == 2


@pytest.mark.parametrize("ticked", [(FILES, SCRIPT), (SCRIPT,)])
@pytest.mark.parametrize("end", ["closed", "they leave"])
@pytest.mark.parametrize("then", ["they die", "nothing"])
def test_the_game_has_saved_at_a_moment_that_nobody_knows_of(ticked, end, then):
    """Then the file has the host's unlocks. What the player's were is written down, and the next start puts them right."""
    host, peer = player(1, *ticked), player(2, *ticked)
    room = Room(host, peer)
    room.run()
    peer.go("LEVEL")
    peer.rt.execute("gameSaves()")
    path = PLACE + SAV if FILES in ticked else SAV
    assert "shortcuts=4" in peer.file(path)
    if end == "they leave":
        room.leave(peer)
    for _ in range(2):
        peer.start()
        assert (peer.value("shortcuts"), peer.value("characters"), peer.value("wins_normal")) == (5, 102, 2)
        assert any("Yours are back" in line for line in peer.said)
    if then == "they die":
        peer.plays("further on")
        assert peer.file(path) == game("further on", shortcuts=5, characters=102, wins_normal=2)
        peer.start()
        assert not any("Yours are back" in line for line in peer.said)
        assert not [name for name in peer.here if name.endswith("mo_fields")], "it is right, and still written down"


@pytest.mark.parametrize("ticked", [(FILES, SCRIPT), (SCRIPT,)])
@pytest.mark.parametrize("killed", [False, True])
def test_and_has_counted_something_since_that_floor_was_built(ticked, killed):
    """The host has more of everything. As the player leaves, how far the game has counted is written down as well, or it would look as if they had
    played alone since. Then what is more would be theirs."""
    host, peer = player(1, *ticked), player(2, *ticked)
    host.gets(shortcuts=10, characters=ALL, wins_normal=9)
    host.go("DEATH")
    room = Room(host, peer)
    room.run()
    peer.go("LEVEL")
    peer.gets(time_total=7777, deaths=40)
    peer.rt.execute("gameSaves()")
    room.leave(peer)
    peer.start(killed=killed)
    assert (peer.value("shortcuts"), peer.value("characters"), peer.value("wins_normal")) == (5, 102, 2)


def test_what_the_player_has_reached_since_is_not_put_back():
    """The game has written the player's own after that, with us or without, and they have got on."""
    host, peer = player(1), player(2)
    room = Room(host, peer)
    room.run()
    peer.go("LEVEL")
    peer.rt.execute("gameSaves()")
    peer.go("DEATH")
    for theirs in ("characters=102 101\nshortcuts=5 4\nwins_normal=2 1", "characters=102 103\nshortcuts=5 6\nwins_normal=2 3"):
        for has in (dict(shortcuts=6, characters=102, wins_normal=3), dict(shortcuts=6, characters=102), dict(shortcuts=5, characters=102)):
            for plays in (20, 21):       # (20: no run has been begun since)
                has = dict(dict(wins_normal=2, plays=plays), **has)
                peer.put(PLACE + SAV, game("further on", **has))
                peer.put(PLACE + "savegame.sav.hdmod.mo_fields", theirs + "\ncounts=20,0,0,0")
                peer.start()
                assert peer.memory == game("further on", **has)
                assert not [name for name in peer.here if name.endswith("mo_fields")]


def test_one_that_is_the_hosts_by_chance_and_another_that_can_never_be():
    """The player has unlocked a shortcut and a character since, and nothing was counted for it. The shortcuts are just what the host has. But the
    character that the host had is not there, and in one save nothing ever goes. So the file is the player's."""
    peer = player(2)
    has = dict(shortcuts=6, characters=103, wins_normal=2, plays=20)
    peer.put(PLACE + SAV, game("further on", **has))
    peer.put(PLACE + "savegame.sav.hdmod.mo_fields", "characters=102 1024\nshortcuts=5 6\nwins_normal=2 2\ncounts=20,0,0,0")
    peer.start()
    assert peer.memory == game("further on", **has) and not any("Yours are back" in line for line in peer.said)
    # (with the host's among the characters it can be the host's, who has got on)
    peer.put(PLACE + SAV, game("further on", **dict(has, characters=1127)))
    peer.put(PLACE + "savegame.sav.hdmod.mo_fields", "characters=102 1024\nshortcuts=5 6\nwins_normal=2 2\ncounts=20,0,0,0")
    peer.start()
    assert (peer.value("shortcuts"), peer.value("characters")) == (5, 102)


ALL = 2 ** 20 - 1    # every character


@pytest.mark.parametrize("ticked", [(FILES, SCRIPT), (SCRIPT,), (OTHER,)])      # (the last one keeps nothing, so only what the run is built from counts)
@pytest.mark.parametrize("since", [
    dict(shortcuts=10, characters=ALL, wins_normal=7),     # exactly what the host has, as all who have everything
    dict(shortcuts=10, characters=ALL, wins_normal=3),
    dict(shortcuts=10, characters=4095, wins_normal=3),
    dict(shortcuts=4, characters=ALL, wins_normal=1),
])
def test_weeks_alone_after_an_evening_with_somebody_who_has_everything(ticked, since):
    """Then the player reaches the same without us. Until dev132 the next start here put them back to where they were on that evening, if the
    game had been closed in that room."""
    host, peer = player(1, *ticked), player(2, *ticked)
    host.gets(shortcuts=10, characters=ALL, wins_normal=7)
    peer.gets(shortcuts=3, characters=255, wins_normal=0, plays=20)
    peer.go("DEATH")
    room = Room(host, peer)
    room.run()
    peer.go("LEVEL")
    assert peer.borrowing == (OTHER not in ticked) and host.rt.eval("built[#built]") is None
    host.go("LEVEL")
    assert host.rt.eval("built[#built]") == peer.rt.eval("built[#built]") == "10/%d" % ALL
    assert [name for name in peer.here if name.endswith("mo_fields")]
    reached_alone = game("alone for weeks", plays=60, **since)
    peer.put(PLACE + SAV if FILES in ticked else SAV, reached_alone)
    for _ in range(3):
        peer.start()
        assert peer.memory == reached_alone
        assert not any("Yours are back" in line for line in peer.said)
    assert not [name for name in peer.here if name.endswith("mo_fields")]


@pytest.mark.parametrize("ticked", [(FILES, SCRIPT), (SCRIPT,)])
@pytest.mark.parametrize("wins", [2, 8])      # (2 is what the player had, and one more than the host)
def test_weeks_alone_on_the_hosts_unlocks(ticked, wins):
    """The game had written the host's at that moment that nobody knows of, and it went on from there without us. Whatever the player had
    comes back, and nothing that was reached since goes."""
    host, peer = player(1, *ticked), player(2, *ticked)
    host.gets(shortcuts=2, characters=0b1001, wins_normal=1)
    peer.gets(shortcuts=5, characters=0b0111, wins_normal=2, plays=20)
    peer.go("DEATH")
    room = Room(host, peer)
    room.run()
    peer.go("LEVEL")
    path = PLACE + SAV if FILES in ticked else SAV
    peer.put(path, game("alone for weeks", shortcuts=2, characters=0b11001, wins_normal=wins, plays=60))
    for _ in range(2):
        peer.start()
        assert peer.memory == game("alone for weeks", shortcuts=5, characters=0b11111, wins_normal=wins, plays=60)
        assert any("Yours are back" in line for line in peer.said)
    peer.plays("further on")
    peer.start()
    assert peer.memory == game("further on", shortcuts=5, characters=0b11111, wins_normal=wins, plays=60)
    assert not any("Yours are back" in line for line in peer.said)


@pytest.mark.parametrize("counted", ["plays", "deaths", "score_total", "time_total"])
def test_one_run_alone_after_an_evening_closed_in_a_run(counted):
    """The game had counted a run in that room and never written it, so one more run brings its file to the same number. Any of the four
    says that somebody has played. What that run brings is just what was missing to where the host is."""
    host, peer = player(1), player(2)
    host.gets(shortcuts=10, characters=ALL, wins_normal=7)
    peer.gets(shortcuts=9, characters=ALL >> 1, wins_normal=6, plays=20)
    peer.go("DEATH")
    room = Room(host, peer)
    room.run()
    peer.gets(plays=21)
    peer.go("LEVEL")
    now = {"plays": 21, counted: 22}
    reached_alone = game("alone", shortcuts=10, characters=ALL, wins_normal=7, **now)
    peer.put(PLACE + SAV, reached_alone)
    peer.start()
    assert peer.memory == reached_alone


def test_weeks_alone_after_the_start_that_has_put_it_right():
    """It is right in the game's memory then, and the file still has the host's until the game writes it. If it never does, and the player goes on
    from there without us, nothing in it may be exactly anybody's any more. What was theirs still comes back, at each start until it is written."""
    host, peer = player(1), player(2)
    host.gets(shortcuts=2, characters=0b1001, wins_normal=1)
    peer.gets(shortcuts=5, characters=0b0111, wins_normal=2, plays=20)
    peer.go("DEATH")
    room = Room(host, peer)
    room.run()
    peer.go("LEVEL")
    peer.rt.execute("gameSaves()")
    peer.start()
    assert peer.memory == game("saved by player 2", shortcuts=5, characters=0b0111, wins_normal=2, plays=20)
    peer.put(PLACE + SAV, game("alone for weeks", shortcuts=3, characters=0b11001, wins_normal=8, plays=60))
    for _ in range(3):
        peer.start()
        assert peer.memory == game("alone for weeks", shortcuts=5, characters=0b11111, wins_normal=8, plays=60)


def test_a_win_on_the_hosts_unlocks_that_makes_the_players_own_number():
    """That one is as it was, and the rest is the host's all the same."""
    host, peer = player(1), player(2)
    host.gets(shortcuts=2, characters=0b1001, wins_normal=1)
    peer.gets(shortcuts=5, characters=0b0111, wins_normal=2)
    peer.go("DEATH")
    room = Room(host, peer)
    room.run()
    peer.go("LEVEL")
    peer.gets(wins_normal=2)
    peer.rt.execute("gameSaves()")
    assert peer.ours(SAV) == game("saved by player 2", shortcuts=2, characters=0b1001, wins_normal=2)
    for _ in range(2):
        peer.start()
        assert peer.memory == game("saved by player 2", shortcuts=5, characters=0b0111, wins_normal=2)


@pytest.mark.parametrize("ticked", [(OTHER,), (FILES, SCRIPT)])
def test_what_is_reached_in_the_last_level_of_an_evening(ticked):
    """Where no mod keeps anything everybody plays on their own. The game has written what they have just reached, one of it exactly what the
    host has, and is closed before anything is counted. The other one says whose it is: what somebody has only ever grows, and nobody who
    has every character gets to have these. Where they play on the host's, the same is nobody's but the host's."""
    host, peer = player(1, *ticked), player(2, *ticked)
    host.gets(shortcuts=10, characters=ALL if ticked == (OTHER,) else 0b10001, wins_normal=2)
    peer.gets(shortcuts=9, characters=0b0111)
    peer.go("DEATH")
    room = Room(host, peer)
    room.run()
    peer.go("LEVEL")
    assert peer.borrowing == (ticked != (OTHER,))
    peer.gets(shortcuts=10, characters=0b10111)
    peer.rt.execute("gameSaves()")
    for _ in range(2):
        peer.start()
        assert (peer.value("shortcuts"), peer.value("characters")) == ((9, 0b0111) if FILES in ticked else (10, 0b10111))


def test_a_shortcut_that_is_reached_in_a_room_where_only_those_differ():
    """The floors were built with the host's three. It is more than those, and exactly nobody else's."""
    host, peer = player(1, OTHER), player(2, OTHER)
    host.gets(shortcuts=3, characters=0b0111)
    peer.gets(shortcuts=5, characters=0b0111)
    peer.go("DEATH")
    room = Room(host, peer)
    room.run()
    peer.go("LEVEL")
    assert host.rt.eval("built[#built]") is None and peer.rt.eval("built[#built]") == "3/7"
    peer.gets(shortcuts=6)
    peer.rt.execute("gameSaves()")
    peer.start()
    assert peer.value("shortcuts") == 6


@pytest.mark.parametrize("ticked", [(FILES, SCRIPT), (SCRIPT,)])
@pytest.mark.parametrize("alone", [False, True])
def test_fewer_wins_are_all_that_tells(ticked, alone):
    """Both have everything, and on the host's they have just won. So nothing in the file is exactly anybody's. But in one save nothing ever
    gets less."""
    host, peer = player(1, *ticked), player(2, *ticked)
    host.gets(shortcuts=10, characters=ALL, wins_normal=0)
    peer.gets(shortcuts=10, characters=ALL, wins_normal=4, plays=20)
    peer.go("DEATH")
    room = Room(host, peer)
    room.run()
    peer.go("LEVEL")
    peer.gets(wins_normal=1)
    peer.rt.execute("gameSaves()")
    path = PLACE + SAV if FILES in ticked else SAV
    assert "wins_normal=1" in peer.file(path)
    if alone:
        peer.put(path, game("alone for a while", shortcuts=10, characters=ALL, wins_normal=2, plays=25))
    for _ in range(2):
        peer.start()
        assert peer.value("wins_normal") == 4


@pytest.mark.parametrize("note", [
    "", "\0" * 300, "=", "shortcuts", "shortcuts=", "shortcuts=x 1", "shortcuts=5 x", "shortcuts=5 - -- 4", "shortcuts=- 4", "shortcuts=%s 4" % ("9" * 40),
    "characters=5 %s" % ("9" * 40), "characters=-1 -2\ncounts=-\nfrom=-", "counts=,,,\nfrom=,,,", "from=0,0,0,0,7", "from=0", "counts=?\nfrom=?",
    "seeded_unlocked=2 7\nshortcuts=5 4\ncounts=0,0,0,0\nfrom=-,0,0,0", "nonsense=3 4\ncounts=0,0,0,0", "\xff\xfe s=1",
])
@pytest.mark.parametrize("name", ["savegame.sav.hdmod.mo_fields", "mo_own_fields.txt"])
def test_a_note_that_is_damaged(name, note):
    """After a power cut a file can have anything in it. This is read while Modded Online loads, so a fault there would be the end of it."""
    pc = player(2)
    before = pc.memory
    pc.put(PLACE + name, note)
    for _ in range(2):
        pc.start()
        assert pc.hosted == [FILES, SCRIPT] and reached(pc) == {FILES: "hdmod of player 2", SCRIPT: "randomizer of player 2"}
        if "shortcuts=5 4" not in note and "characters=" not in note:
            assert pc.memory == before


@pytest.mark.parametrize("plays", [0, 5])
def test_a_player_who_begins_anew_after_an_evening(plays):
    """They have deleted the game's save, which has counted from the beginning since then. What they had is not put into the new one."""
    host, peer = player(1, SCRIPT), player(2, SCRIPT)
    peer.plays("many hours", plays=20, deaths=19)
    peer.close()
    room = Room(host, peer)
    room.run()
    peer.go("LEVEL")
    new = game("anew", plays=plays, deaths=plays) if plays else None
    peer.put(SAV, new)
    for _ in range(2):
        peer.start()
        assert peer.memory == (new or game("new"))


@pytest.mark.parametrize("ticked", [(FILES,), (SCRIPT,)])
@pytest.mark.parametrize("begun", [0, 1])
def test_a_run_before_modded_online_was_ticked(ticked, begun):
    """The game has written the host's on that evening. The next day a run is begun and left, and then Modded Online is ticked. The game has
    counted that run and not written it, so its file has counted less than we have seen. It is the same save all the same."""
    host, peer = player(1, *ticked), player(2, *ticked)
    peer.gets(plays=20)
    peer.go("DEATH")
    room = Room(host, peer)
    room.run()
    peer.go("LEVEL")
    peer.rt.execute("gameSaves()")
    peer.start(late=dict(plays=20 + begun))
    for _ in range(3):
        assert (peer.value("shortcuts"), peer.value("wins_normal")) == (5, 2)
        peer.start()                                        # closed without a death, so the file has not changed


@pytest.mark.parametrize("ticked", [(FILES,), (SCRIPT,)])
@pytest.mark.parametrize("then", ["free in the main menu", "another evening", "free at the next start"])
def test_the_note_is_in_use_as_the_game_starts(ticked, then):
    host, peer = player(1, *ticked), player(2, *ticked)
    room = Room(host, peer)
    room.run()
    peer.go("LEVEL")
    peer.rt.execute("gameSaves()")
    note = PLACE + ("savegame.sav.%s.mo_fields" % FILES if FILES in ticked else "savegame.sav.mo_fields")
    assert peer.file(note) is not None
    peer.lock(note)
    peer.start()
    assert peer.value("shortcuts") == 4
    if then == "another evening":
        room.pcs = []
        room = Room(host, peer)
        room.run()
        peer.go("LEVEL")
        room.leave(peer)
    peer.unlock()
    if then == "free in the main menu":
        peer.menu()
        assert (peer.value("shortcuts"), peer.value("characters"), peer.value("wins_normal")) == (5, 102, 2)
    for _ in range(2):
        peer.start()
        assert (peer.value("shortcuts"), peer.value("characters"), peer.value("wins_normal")) == (5, 102, 2)


@pytest.mark.parametrize("dies", [False, True])
def test_the_note_was_in_use_and_the_button_after_that(dies):
    """The game has written the host's unlocks into the mod's save, and at the next start nobody can read what the player's were. They are back
    as soon as it can be read, and the file has the host's until the game writes it. By then it may have written it once more."""
    host, peer = player(1, FILES), player(2, FILES)
    room = Room(host, peer)
    room.run()
    peer.go("LEVEL")
    peer.rt.execute("gameSaves()")
    note = PLACE + "savegame.sav.%s.mo_fields" % FILES
    assert peer.file(note) is not None
    peer.lock(note)
    peer.start()
    assert (peer.value("shortcuts"), peer.value("wins_normal")) == (4, 1), "the host's, and nobody can know that yet"
    peer.go("LEVEL")
    if dies:
        peer.gets("another death", deaths=1)
        peer.go("DEATH")
    peer.unlock()
    peer.menu()
    assert (peer.value("shortcuts"), peer.value("wins_normal")) == (5, 2)
    peer.sync()
    assert "shortcuts=4" not in str(peer.own(FILES, file=SAV)), "the mod's own folder"
    peer.go("LEVEL")
    peer.gets("one more", deaths=1)
    peer.go("DEATH")
    peer.menu()
    peer.sync()
    assert "shortcuts=5" in str(peer.own(FILES, file=SAV))


def test_how_many_runs_somebody_has_begun_stays_their_own():
    host, peer = player(1), player(2)
    host.gets(plays=500)
    peer.gets(plays=20)
    room = Room(host, peer)
    room.run()
    peer.go("LEVEL")
    assert peer.value("wins_normal") == 1 and peer.value("plays") == 20
    lobby(host, 1, 1, 2, 3, started=True)       # somebody is new
    assert b"wins_normal=1" in whole(host) and b"plays" not in whole(host)


@pytest.mark.parametrize("ticked", [(FILES,), (SCRIPT,)])
@pytest.mark.parametrize("where", ["MENU", "CAMP", "LEVEL", "TRANSITION"])
@pytest.mark.parametrize("then", ["a death", "another floor and a death"])
def test_modded_online_is_unticked_in_the_room(ticked, where, then):
    """In Playlunky's panel. The game goes on, and nothing of ours runs any more that could give the player their own unlocks back."""
    host, peer = player(1, *ticked), player(2, *ticked)
    mine = {"shortcuts": 9, "characters": 5000, "wins_normal": 4}
    peer.plays("the player gets on", **mine)
    host.gets(shortcuts=10, characters=ALL, wins_normal=2)
    peer.menu()
    room = Room(host, peer)
    room.run()
    for screen in ("CAMP", "LEVEL", "TRANSITION", "MENU")[:("CAMP", "LEVEL", "TRANSITION", "MENU").index(where) + 1]:
        peer.go(screen)
    peer.panel(False)
    if then != "a death" or where == "MENU":
        peer.go("LEVEL")
    peer.gets("without us", deaths=1)
    peer.go("DEATH")
    path = PLACE + SAV if FILES in ticked else SAV
    assert peer.file(path) == game("without us", deaths=1, **mine)
    peer.start()
    assert peer.memory == game("without us", deaths=1, **mine)


def test_modded_online_is_unticked_while_a_floor_is_built_from_the_runs_values():
    """That can be in the middle of a load, and then these are in there (src/house.lua)."""
    pc = player(2, SCRIPT)
    mine = pc.memory
    lobby(pc, 1, 1, started=True)
    pc.rt.execute("inRun = true; House.take({ 0, 7, 77 })")
    pc.rt.execute("place.loading, place.screen_next = FADE.LOAD, SCREEN.LEVEL; begins(true)")
    assert pc.value("shortcuts") == 7
    pc.panel(False)
    assert pc.memory == mine


def changes_of_an_evening():
    host, peer = player(1), player(2)
    peer.stop(10 ** 6)
    an_evening(Room(host, peer), peer)
    return len(peer.trail)


@pytest.mark.parametrize("after", range(changes_of_an_evening() + 1))
def test_killed_at_any_moment_of_an_evening(after):
    host, peer = player(1), player(2)
    peer.stop(after)
    an_evening(Room(host, peer), peer)
    peer.start()
    own(peer, 2)
    nothing_of(peer, 1)
    peer.close()
    own(peer, 2)


def test_what_a_mod_does_in_the_lobby_before_the_hosts_is_there_is_the_players():
    pc = guest()
    pc.reach(SCRIPT, "a moment before")
    sends(pc, {FILES: "the host's", SCRIPT: "the host's"})
    pc.reach(SCRIPT, "in the room")
    pc.rt.execute("inRoom = false")
    pc.frames(2)
    assert pc.reached(SCRIPT) == "a moment before"
    pc.start()
    assert pc.reached(SCRIPT) == "a moment before"


def test_a_change_of_the_ticks_in_the_room():
    """The game goes on with the mods that it has, and with the host's. The next start has the player's."""
    host, peer = player(1), player(2)
    room = Room(host, peer)
    peer.tick(FILES, False)
    assert reached(peer) == {FILES: "hdmod of player 1", SCRIPT: "randomizer of player 1"}
    peer.go("CAMP")
    peer.go("LEVEL")
    peer.go("DEATH")
    room.leave(peer)
    peer.close()
    assert reached(peer) == {SCRIPT: "randomizer of player 2"}
    assert peer.memory == game("the player 2", shortcuts=2, characters=12)
    nothing_of(peer, 1)
    peer.ticks(FILES, SCRIPT)
    own(peer, 2)


@pytest.mark.parametrize("evening", ["they die", "nobody dies"])
@pytest.mark.parametrize("end", ["they leave", "closed", "killed"])
@pytest.mark.parametrize("since", ["nothing", "only looks at it", "plays here", "has a room"])
def test_hours_alone_after_an_evening_as_a_guest(evening, end, since):
    """The game counts that evening's deaths in the player's own save. That is another file then than the mod has, but nothing in it is
    anything that the player has reached. If they play here by themselves after it, that goes on."""
    host, peer = player(1), player(2)
    peer.sync()
    room = Room(host, peer)
    room.run()
    for _ in range(2):
        peer.go("CAMP")
        peer.go("LEVEL")
        if evening == "they die":
            peer.gets("seen as a guest", deaths=peer.value("deaths") + 1)
            peer.go("DEATH")
    if end == "they leave":
        room.leave(peer)
        peer.menu()
    peer.start(killed=end == "killed")
    if since == "plays here":
        peer.plays("here again")
    elif since == "has a room":
        own_room = Room(peer, host)
        peer.plays("here again, with others")
        own_room.leave(peer)
    elif since == "only looks at it":
        peer.menu()
        peer.go("OPTIONS")
    peer.ticks(SCRIPT)                                      # and now they play hd by itself
    peer.own(FILES, "twenty hours")
    peer.own(FILES, game("hd alone", shortcuts=9), file=SAV)
    peer.ticks(FILES)
    here = since in ("plays here", "has a room")
    assert peer.reached(FILES) == ("hdmod of player 2" if here else "twenty hours")
    peer.close()
    assert peer.value("shortcuts") == (5 if here else 9) and peer.restarts == 0
    assert "here again" in peer.memory if here else peer.memory.startswith("hd alone")
    if not here:
        peer.plays("further on here")                       # from now on that is newer again
        peer.menu()
        peer.own(FILES, "a day alone")
        peer.start()
        assert peer.reached(FILES) == "twenty hours"


def dies_as_a_guest(host, peer):
    room = Room(host, peer)
    room.run()
    peer.go("CAMP")
    peer.go("LEVEL")
    peer.gets("seen as a guest", deaths=peer.value("deaths") + 1)
    peer.go("DEATH")
    return room


def hours_alone(pc):
    pc.ticks(SCRIPT)
    pc.own(FILES, "twenty hours")
    pc.own(FILES, game("hd alone", deaths=9, shortcuts=9), file=SAV)
    pc.ticks(FILES)


def test_two_of_those_evenings_and_the_button_between_them():
    """In one session. The two are the same after it, and the second evening is written down as well."""
    host, peer = player(1), player(2)
    dies_as_a_guest(host, peer).leave(peer)
    peer.menu()
    assert peer.sync() == "3 file(s) synced"
    dies_as_a_guest(host, peer).leave(peer)
    hours_alone(peer)
    assert peer.reached(FILES) == "twenty hours"


def test_a_file_is_in_use_as_the_second_of_those_evenings_begins():
    """It is written down already. What they play here by themselves after it has to count all the same."""
    host, peer = player(1), player(2)
    peer.sync()
    dies_as_a_guest(host, peer).leave(peer)
    peer.menu()
    peer.lock(PLACE + SAV + ".%s.mo_synced" % FILES)
    dies_as_a_guest(host, peer).leave(peer)
    peer.unlock()
    peer.menu()
    peer.plays("here again")
    hours_alone(peer)
    assert peer.memory.startswith("here again") and peer.reached(FILES) == "hdmod of player 2"


def test_the_camp_is_their_own_again_if_they_come_from_the_main_menu():
    """That evening is over then, wherever it has ended. What a mod gives them in the camp counts."""
    host, peer = player(1), player(2)
    peer.sync()
    room = dies_as_a_guest(host, peer)
    peer.go("CAMP")
    peer.go("LEVEL")
    room.leave(peer)
    peer.menu()
    peer.go("CAMP")
    peer.rt.eval("function(name) reached[name] = 'a present in the camp' end")(FILES)
    peer.go("CAMP")
    peer.menu()
    hours_alone(peer)
    assert peer.reached(FILES) == "a present in the camp"


def without_orders(pc):
    return {path: re.sub(r" in order [0-9]+", "", text) for path, text in pc.disk.items()}


def test_every_mod_is_asked_what_it_has_and_that_is_nothing_played():
    """It may have something in its memory that it has not saved yet. In the main menu nobody plays, so another text is only another order."""
    host, peer = player(1, restless=(FILES, SCRIPT)), player(2, restless=(FILES, SCRIPT))
    for pc in (host, peer):
        pc.sync()
    before = [without_orders(pc) for pc in (host, peer)]
    Room(host, peer)
    assert reached(peer) == {FILES: "hdmod of player 1", SCRIPT: "randomizer of player 1"}
    assert [without_orders(pc) for pc in (host, peer)] == before
    assert not any("mo_played" in path for path in {**host.disk, **peer.disk})


def test_no_mod_is_asked_anything_in_a_run():
    """It may do something else as it saves, and then it would do that on one game alone."""
    host = player(1, restless=(FILES, SCRIPT))
    lobby(host, 1, 1, 2)
    host.rt.execute("inRun, worldHost, roster = true, 1, { true, true }")
    host.go("LEVEL")
    before = host.disk
    lobby(host, 1, 1, 2, 3, started=True)
    host.frames(300)
    assert said(host, "savedata") > 0 and host.disk == before


@pytest.mark.parametrize("where", ["a floor", "a door", "the camp", "the death screen"])
@pytest.mark.parametrize("back", [True, False])
@pytest.mark.parametrize("since", ["nothing", "plays here"])
def test_the_line_is_lost_on_that_evening(where, back, since):
    """Then the pack sends the player into the camp by themselves, until they are back in the room. That is nothing played here yet, and a mod's
    text is another one each time that it saves. If they go on by themselves, it counts."""
    host, peer = player(1), player(2, restless=(FILES, SCRIPT))
    peer.sync()
    room = dies_as_a_guest(host, peer)
    if where != "the death screen":
        peer.go("CAMP")
    if where in ("a floor", "a door"):
        peer.go("LEVEL")
    if where == "a door":
        peer.go("TRANSITION")
        peer.rt.execute("place.loading, place.screen_next = FADE.OUT, SCREEN.LEVEL")   # it waits there
    room.leave(peer)
    peer.go("CAMP")
    peer.frames(60)
    if back:
        dies_as_a_guest(host, peer).leave(peer)
        peer.go("CAMP")
    if since == "plays here":
        peer.go("LEVEL")
        peer.reach(FILES, "here again")
    peer.menu()
    hours_alone(peer)
    here = since == "plays here"
    assert peer.reached(FILES) == ("here again" if here else "twenty hours")
    assert peer.value("shortcuts") == (5 if here else 9) and peer.restarts == 0


def test_what_was_played_here_before_that_evening_still_counts():
    host, peer = player(1), player(2)
    peer.sync()
    peer.plays("here", shortcuts=6)
    peer.menu()
    room = Room(host, peer)
    room.run()
    peer.go("LEVEL")
    peer.go("DEATH")
    room.leave(peer)
    peer.ticks(SCRIPT)
    peer.own(FILES, game("hd alone", shortcuts=9, characters=102, wins_normal=2), file=SAV)
    peer.ticks(FILES)
    assert peer.memory == game("here", shortcuts=6, characters=102, wins_normal=2) and peer.restarts == 0


@pytest.mark.parametrize("path", [SAV, SAV + ".mo_of", SAV + ".%s.mo_synced" % FILES])
def test_a_file_is_in_use_as_that_evening_begins(path):
    """It is one of those that say whether something was played here before. Nobody knows then, and it must not become a part of the evening."""
    host, peer = player(1), player(2)
    peer.sync()
    peer.plays("here", shortcuts=6)
    peer.menu()
    room = Room(host, peer)
    room.run()
    peer.lock(PLACE + path)
    peer.go("LEVEL")
    peer.unlock()
    peer.go("DEATH")
    room.leave(peer)
    peer.ticks(SCRIPT)
    peer.own(FILES, game("hd alone", shortcuts=9, characters=102, wins_normal=2), file=SAV)
    peer.ticks(FILES)
    assert peer.memory == game("here", shortcuts=6, characters=102, wins_normal=2) and peer.restarts == 0


@pytest.mark.parametrize("path", [
    SAV, SAV + ".mo_of", SAV + ".%s.mo_synced" % FILES, "save.dat.%s.mo_kept" % FILES, "save.dat.%s.mo_synced" % FILES])
@pytest.mark.parametrize("since", ["nothing", "plays here"])
def test_a_file_is_in_use_as_the_button_is_pressed(path, since):
    """The player reads that it did not work. Whatever has got into the mod by then, what is here still counts, and the button does the rest."""
    pc = player(2)
    pc.sync()
    has = pc.reached(FILES), pc.memory
    if since == "plays here":
        pc.reach(FILES, "further")
        pc.plays("further", shortcuts=6, characters=102, wins_normal=2)
        has = "further", game("further", shortcuts=6, characters=102, wins_normal=2)
        pc.menu()
    pc.lock(PLACE + path)
    assert pc.sync().endswith("mod(s) could not be synced")
    pc.unlock()
    pc.close()
    assert (pc.reached(FILES), pc.memory) == has and pc.restarts == 0
    pc.menu()
    assert pc.sync().endswith("synced") and "could not" not in pc.sync()
    assert (pc.own(FILES), pc.own(FILES, file=SAV)) == has


def test_the_button_does_nothing_with_the_hosts():
    """What the player sees then is not theirs to keep."""
    host, peer = player(1), player(2)
    before = peer.own(FILES), peer.own(FILES, file=SAV)
    room = Room(host, peer)
    assert "borrow" in peer.sync()
    assert (peer.own(FILES), peer.own(FILES, file=SAV)) == before
    assert host.sync() == "3 file(s) synced"
    room.leave(peer)
    assert peer.sync() == "3 file(s) synced"
    assert peer.own(FILES) == "hdmod of player 2" and peer.own(SCRIPT) == "randomizer of player 2"


def test_the_button_after_the_game_has_written_the_hosts():
    """At a moment that nobody knows of. The next start puts it right in the memory, and the file has the host's until the game writes."""
    host, peer = player(1), player(2)
    before = peer.own(FILES, file=SAV)
    room = Room(host, peer)
    room.run()
    peer.go("LEVEL")
    peer.rt.execute("gameSaves()")
    peer.start()
    peer.menu()
    assert (peer.value("shortcuts"), peer.value("characters"), peer.value("wins_normal")) == (5, 102, 2)
    assert peer.sync() == "1 mod(s) could not be synced"
    assert peer.own(FILES, file=SAV) == before and any("It is not synced before that" in line for line in peer.said)
    peer.plays("a run alone")
    peer.menu()
    assert peer.sync() == "3 file(s) synced"
    assert peer.own(FILES, file=SAV) == peer.memory == game("a run alone", shortcuts=5, characters=102, wins_normal=2)


@pytest.mark.parametrize("auto", [False, True])
def test_hours_alone_on_what_the_game_has_written_in_a_room(auto):
    """It is copied into the mod before anybody can know that it has the host's, and comes back from there with what was played alone.
    What the player had more than the host is written down for that one too."""
    host, peer = player(1), player(2)
    room = Room(host, peer)
    room.run()
    peer.go("LEVEL")
    peer.rt.execute("gameSaves()")
    room.leave(peer)
    if auto:
        peer.rt.execute("Network.config.autoSyncSave = true")
    peer.menu()
    if not auto:
        peer.sync()
    assert peer.own(FILES, file=SAV) == game("saved by player 2", shortcuts=4, characters=101, wins_normal=1)       # the host's
    peer.own(FILES, game("alone", deaths=1, shortcuts=4, characters=101 | 1 << 9, wins_normal=1), file=SAV)
    peer.start()
    peer.close()
    assert peer.memory == game("alone", deaths=1, shortcuts=5, characters=101 | 102 | 1 << 9, wins_normal=2) and peer.restarts == 0


def test_what_was_noted_for_another_file_of_the_same_name():
    """If a newer one of the mod's own comes here as the game starts, the one that it has read goes on under the name "(older)". That can
    have happened before, with an evening in that session, and what was noted then is not this one's."""
    host, peer = player(1), player(2)
    for n in range(2):
        peer.sync()
        peer.own(FILES, "alone %d" % n)
        peer.own(FILES, game("alone %d" % n, deaths=10 * n + 5, shortcuts=6 + n, characters=1 << 9 + n), file=SAV)
        peer.start()
        assert peer.restarts == 1               # they do not do it, and play on with the one that the game has read
        if n == 0:
            room = Room(host, peer)
            room.run()
            peer.go("LEVEL")
            peer.go("DEATH")
            room.leave(peer)
            peer.close()
            peer.plays("here", deaths=peer.value("deaths") + 1)
            peer.menu()
    read = peer.memory
    peer.start()                                # (and it is not closed from the main menu, so the next start reads the same)
    assert peer.memory == read and "here" in read


# ------------------------------------------------------- what the other side may say


ELSEWHERE = [
    "main.lua", "src/netCore.lua", "../someone.else/main.lua", "..\\someone.else\\main.lua",
    "/etc/passwd", "C:\\Users\\me\\start.bat", "save.dat.mo_mine", "savegame.sav.mo_absent", "mo_own_fields.txt",
    "SAVE.DAT", "save.dat ", "./save.dat", "sub/save.dat", "savegame.sav", "",
]


@pytest.mark.parametrize("name", ELSEWHERE)
def test_no_file_is_ever_written_under_a_name_from_the_wire(name):
    """Until dev131 each file went wherever the host's game said, so whoever had the room could put a file anywhere on the others'
    computers. Now nothing that comes is written at all."""
    pc = guest()
    before = {str(path): pc.file(path) for path in pc.rt.eval("files").keys()}
    for part in parts({FILES: "the host's"}):
        comes(pc, {**part, "f": name})
    assert not pc.borrowing
    sends(pc, {name: "the host's", FILES: "the host's"}, number=2)
    assert pc.reached(FILES) == "the host's"
    pc.frames(100)
    assert {str(path): pc.file(path) for path in pc.rt.eval("files").keys()} == before


@pytest.mark.parametrize("name", ["nil", "7", "true", "{}", "{'save.dat'}"])
def test_a_name_that_is_no_text_is_none(name):
    pc = guest()
    pc.rt.eval("function(d) takes.savedata({ g = 1, f = %s, c = 1, i = 1, n = 1, d = d }, 1) end" % name)(parts({FILES: "x"})[0]["d"])
    assert not pc.borrowing and pc.reached(FILES) == "hdmod of player 2"


@pytest.mark.parametrize("numbers", [
    "i = 2, n = 1", "i = 0, n = 1", "i = 1, n = 0", "i = 1, n = 2001", "i = 1.5, n = 2", "i = 1, n = 1e300", "i = 1, n = 1 / 0",
    "i = -1, n = -1", "i = 1", "n = 1", "i = 'x', n = 1", "i = {}, n = 1",
])
def test_a_part_whose_numbers_cannot_be_is_left(numbers):
    pc = guest()
    text = parts({FILES: "the host's"})[0]["d"]
    pc.rt.eval("function(d) takes.savedata({ g = 1, f = 'save.dat', c = 1, d = d, %s }, 1) end" % numbers)(text)
    assert not pc.borrowing
    # and it is in nobody's way: the real one that comes after it is taken, and nothing is put behind that
    sends(pc, {FILES: "the host's"})
    assert pc.reached(FILES) == "the host's"
    pc.rt.eval("function(d) takes.savedata({ g = 1, f = 'save.dat', c = 1, d = d, %s }, 1) end" % numbers)(parts({FILES: "more"})[0]["d"])
    assert pc.reached(FILES) == "the host's"


@pytest.mark.parametrize("count, taken", [(2000, True), (2001, False)])
def test_one_with_more_parts_than_a_host_sends_is_not_kept(count, taken):
    """Else whoever has the room could fill the memory of the others' games."""
    pc = guest()
    blob = b"".join(base64.b64decode(part["d"]) for part in parts({FILES: "x" * 2100}))
    for n in range(count):
        piece = blob[n:n + 1] if n < count - 1 else blob[n:]
        comes(pc, {"g": 1, "f": "save.dat", "c": 1, "i": n + 1, "n": count, "d": base64.b64encode(piece).decode()})
    assert pc.borrowing == taken and (pc.reached(FILES) == "x" * 2100) == taken


@pytest.mark.parametrize("text", ["nil", "7", "{}", "('A'):rep(801)", "'AAAA'", "'!!!!'", "''", "b64_of_a_mod_and_no_values"])
def test_a_text_that_cannot_be_one(text):
    """None at all, one that is too long, and one that is not what it should be."""
    pc = guest()
    pc.rt.globals()["b64_of_a_mod_and_no_values"] = base64.b64encode(struct.pack("<I", 5) + b"hdmod" + struct.pack("<I", 1) + b"x").decode()
    pc.rt.execute("takes.savedata({ g = 1, f = 'save.dat', c = 1, i = 1, n = 1, d = %s }, 1)" % text)
    assert not pc.borrowing, "a mod was given something"
    pc.fine()


def test_one_save_has_one_number_of_parts():
    """A second number for the same one made the first wait for ever, or end too soon. With the first part it begins anew."""
    pc = guest()
    one, two = parts({FILES: "x" * 1000})
    comes(pc, one)
    comes(pc, {**two, "n": 3})
    assert not pc.borrowing
    comes(pc, two)
    assert pc.reached(FILES) == "x" * 1000
    one, two = parts({FILES: "y" * 1000}, 2)
    comes(pc, one)
    comes(pc, {**one, "n": 1})
    comes(pc, two)
    assert pc.reached(FILES) == "x" * 1000
    comes(pc, one)
    comes(pc, two)
    assert pc.reached(FILES) == "y" * 1000


def test_parts_come_in_their_order():
    """All that is said in a room does. So if the first one is not there, the beginning was before this game was. And a part that is there twice
    counts once."""
    pc = guest()
    one, two, three = parts({FILES: "x" * 1300})
    for part in (two, three, one, three, two, two, two):
        comes(pc, part)
        assert not pc.borrowing
    comes(pc, three)
    assert pc.reached(FILES) == "x" * 1300


def test_one_that_does_not_come_whole_changes_nothing():
    pc = guest()
    for part in parts({FILES: "x" * 5000})[:-1]:
        comes(pc, part)
    assert not pc.borrowing and pc.reached(FILES) == "hdmod of player 2"
    sends(pc, {FILES: "the host's next one"}, number=2)      # ...and no part of it gets into the one after it
    assert pc.reached(FILES) == "the host's next one"


def test_what_a_version_before_dev133_sends():
    """Two files, each by itself, and the values as something else. They cannot be in one room with us, and if they were nothing would come of it."""
    pc = guest()
    assert pc.rt.eval("takes.savefields") is None
    for name, n in (("save.dat", 1), (SAV, 2)):
        comes(pc, {"g": 1, "f": name, "c": 2, "i": 1, "n": 1, "d": base64.b64encode(b"ten hours in the mod").decode()})
    assert not pc.borrowing and reached(pc) == {FILES: "hdmod of player 2", SCRIPT: "randomizer of player 2"}


@pytest.mark.parametrize("value", ["inf", "-1", "2.5", "1e3", "4294967296", "9" * 40, "x", "", " 7", "0x10"])
def test_an_unlock_that_is_no_count_is_left(value):
    pc = guest()
    sends(pc, {FILES: "the host's"}, shortcuts=value, deepest_area=6, places=9)
    pc.go("CAMP")
    assert pc.borrowing and (pc.value("shortcuts"), pc.value("deepest_area")) == (5, 6)
    assert pc.rt.eval("savegame.places") is None, "only what a floor is built from is taken"


def test_only_who_has_the_room_says_it():
    """The relay passes on nobody else's (tests/test_relay_joins.py), and whoever has the room takes nobody's."""
    host = player(1)
    lobby(host, 1, 1, 2)
    sends(host, {FILES: "somebody else's"}, slot=2, shortcuts=9)
    host.go("CAMP")
    host.frames(400)
    assert not host.borrowing and host.value("shortcuts") == 4 and said(host, "saveask") == 0


# ------------------------------------------------------------------ how it is sent


def outbox(pc, frames=600):
    """What a game sends of it, frame by frame, until there is nothing more."""
    out = []
    for _ in range(frames):
        pc.frames(1)
        count = int(pc.rt.eval("#sent"))
        out.append([dict(pc.rt.eval("sent[%d].payload" % n)) for n in range(1, count + 1) if pc.rt.eval("sent[%d].kind" % n) == "savedata"])
        pc.rt.execute("sent = {}")
        if len(out) > 1 and not out[-1] and not out[-2]:
            break
    return [frame for frame in out if frame]


def whole(pc):
    """...and what is in it."""
    pc.frames(100)
    out = b""
    for n in range(1, int(pc.rt.eval("#sent")) + 1):
        if pc.rt.eval("sent[%d].kind" % n) == "savedata":
            part = dict(pc.rt.eval("sent[%d].payload" % n))
            out = (b"" if part["i"] == 1 else out) + base64.b64decode(part["d"])
    return out


def has_a_room(pc):
    """...and somebody is in it."""
    pc.rt.execute("sent = {}")
    pc.rt.eval("lobby")(1, False, 1, 2)


OF_PLAYER_1 = "shortcuts=4 characters=101 tutorial_state=4 deepest_area=1 seeded_unlocked=0 wins_normal=1"


def test_it_is_what_is_written_down_here():
    """The unlocks and the texts, a few parts in each frame, and each part small enough for one datagram."""
    host = player(1)
    host.reach(FILES, "ten hours " * 2000)
    host.menu()
    has_a_room(host)
    frames = outbox(host)
    everything = [part for frame in frames for part in frame]
    number = everything[0]["g"]
    # (`o`: it is the host's own. `u`: up to whom they know of the others. Nobody has a number in this lobby)
    assert everything == [{**part, "o": 1, "u": 0} for part in parts({name: host.reached(name) for name in host.hosted}, number, values=OF_PLAYER_1)]
    assert len(everything) > 30 and max(len(frame) for frame in frames) <= 4 and max(len(part["d"]) for part in everything) <= 800
    host.frames(4, 1000)
    assert outbox(host) == [], "nothing has changed since"
    has_a_room(host)
    lobby(host, 1, 1, 2, 3)
    assert outbox(host)[0][0]["g"] == number + 1


def test_one_that_is_too_large_is_not_sent_and_the_host_reads_why():
    """Nor are the unlocks. With them alone the others' mods would be given an empty text, as if the host had none. So everybody plays on their own."""
    host, peer = player(1), player(2)
    host.reach(SCRIPT, "x" * (2000 * 600))
    host.menu()
    room = Room(host, peer)
    for asks in (host, peer):
        room.run(asks=asks)
        assert not peer.borrowing and peer.reached(SCRIPT) == "randomizer of player 2"
        room.run(False)
        room.come(player(3))
        host.frames(10, 1000)
        room.leave(room.pcs[2])
    toasts = [str(v) for v in host.rt.eval("toasts").values()]
    assert ["too large" in one for one in toasts] == [True]


def test_the_largest_one_that_is_sent_is_taken():
    host, pc = player(1), guest()
    size = 2000 * 600 - 8 - len(OF_PLAYER_1) - sum(8 + len(name) for name in host.hosted) - len(host.reached(FILES))
    host.reach(SCRIPT, "x" * size)
    host.menu()
    has_a_room(host)
    for frame in outbox(host):
        for payload in frame:
            comes(pc, payload)
    assert payload["i"] == payload["n"] == 2000 and pc.reached(SCRIPT) == "x" * size


def test_where_no_mod_keeps_anything_nobody_says_anything():
    """What they unlock in the game is theirs then, as without mods."""
    pcs = [player(n, SCRIPT, keeps=()) for n in (1, 2)]
    for pc, slot in zip(pcs, (1, 2)):
        lobby(pc, slot, 1, 2)
        pc.frames(20, 1000)
        assert pc.rt.eval("#sent") == 0 and pc.rt.eval("SaveShare.mayStart()")


# ------------------------------------------------------------- who asks, and when


def test_whoever_has_nothing_after_a_while_asks():
    """The room's host says it to everybody who is new. But a slot can have been somebody else's a moment ago, and then they are not."""
    pc = guest()
    pc.frames(200)
    assert said(pc, "saveask") == 0
    pc.frames(100)
    assert said(pc, "saveask") == 1
    pc.frames(100, 1000)
    assert said(pc, "saveask") == 5, "a room without an answer is not asked for ever"
    pc.rt.execute("sent = {}")
    sends(pc, {FILES: "the host's"})
    pc.frames(100, 1000)
    assert said(pc, "saveask") == 0


def test_whoever_has_the_room_asks_nobody():
    """Nor if their own word does not come back to them for a while, because it is large or the line is bad."""
    host = player(1)
    has_a_room(host)
    host.frames(1000)
    assert said(host, "savedata") > 0 and said(host, "saveask") == 0


def test_not_while_it_comes():
    """A large one takes longer than that."""
    pc = guest()
    for part in parts({FILES: "x" * 6000}):
        pc.frames(100)
        comes(pc, part)
    pc.frames(300)
    assert said(pc, "saveask") == 0 and pc.reached(FILES) == "x" * 6000


def test_they_ask_once_there_is_somebody_to_ask():
    """The simulation server's game opens its room, and is alone in it for a while. Until dev131 it asked into an empty room, once,
    and had no answer for as long as the room was there."""
    pc = player(2)
    lobby(pc, 5)
    pc.frames(100, 1000)
    assert said(pc, "saveask") == 0
    lobby(pc, 5, 1)
    pc.frames(300)
    assert said(pc, "saveask") == 1


def test_who_asks_is_answered_and_not_more_often_than_that():
    """Else one of them could keep it from ever coming whole."""
    host = player(1)
    has_a_room(host)
    outbox(host)
    host.frames(300)
    answers = []
    for n in range(1000):
        host.rt.execute("takes.saveask({}, 2); sent = {}")
        host.frames(1)
        if said(host, "savedata") and host.rt.eval("sent[1].payload.i") == 1:
            answers.append(16 * n)
    assert answers[0] <= 3000 and 4 <= len(answers) <= 6
    assert min(b - a for a, b in zip(answers, answers[1:])) >= 3000


def test_a_third_one_comes_later():
    host, peer, third = (player(n) for n in (1, 2, 3))
    room = Room(host, peer)
    room.come(third)
    for pc in (peer, third):
        assert reached(pc) == {FILES: "hdmod of player 1", SCRIPT: "randomizer of player 1"}


def test_the_next_hosts_is_not_mixed_with_what_was_on_its_way():
    """The host left, perhaps in the middle of sending. Each game counts from 1, so by the number alone it is one save. Nor is that of somebody
    who has got the slot of who has left."""
    pc = guest()
    old, new, newer = (parts({FILES: "the %s one's" % which * 200}) for which in ("old", "new", "3rd"))
    for part in old[:-1]:
        comes(pc, part)
    lobby(pc, 2, 3, 2)
    for part in new[:-1]:
        comes(pc, part, slot=3)
    comes(pc, old[-1])
    pc.frames(2)
    assert pc.reached(FILES) == "hdmod of player 2", "they do not have the room any more"
    comes(pc, new[-1], slot=3)
    assert pc.reached(FILES) == "the new one's" * 200
    for part in old[:-1] + newer:
        comes(pc, part)
    pc.frames(2)
    assert pc.reached(FILES) == "the new one's" * 200
    lobby(pc, 2, 1, 2)
    pc.frames(1)
    assert pc.reached(FILES) == "the 3rd one's" * 200, "that they have it can be said a moment later"


def test_the_beginning_of_one_and_the_end_of_the_next():
    """The relay passes it on only from whoever has the room. That can be somebody else for a moment, while the one before is back."""
    pc = guest()
    first, second = [parts({SCRIPT: what * 3000}, number) for number, what in enumerate("xy", 1)]
    for part in first[:2] + second[2:]:
        comes(pc, part)
    assert len(first) == len(second) == 6 and pc.reached(SCRIPT) == "randomizer of player 2" and not pc.borrowing
    for part in second:
        comes(pc, part)
    assert pc.reached(SCRIPT) == "y" * 3000


def test_the_next_hosts_unlocks_take_effect_where_they_are():
    """In the camp, on the first one's. It is not the player's own that these come in place of."""
    pc = guest()
    sends(pc, {FILES: "the old one's"}, shortcuts=7)
    pc.go("CAMP")
    lobby(pc, 2, 3, 2)
    assert pc.value("shortcuts") == 7
    sends(pc, {FILES: "the new one's"}, slot=3, shortcuts=8)
    assert pc.value("shortcuts") == 8 and pc.reached(FILES) == "the new one's"
    pc.go("DEATH")
    assert pc.value("shortcuts") == 5 and "shortcuts=5" in pc.ours(SAV)


def test_nobody_is_given_another_one_in_the_middle_of_a_run():
    """Somebody comes into the room while the others play. What is sent to them goes to everybody in the room, and until
    dev131 every one of them put it in: a mod on player 2's game had its save read again on 1-3, and on the host's it had not."""
    pc = guest()
    sends(pc, {FILES: "the host's"}, shortcuts=7)
    pc.go("CAMP")
    pc.rt.execute("inRun = true")
    sends(pc, {FILES: "the host's later"}, number=2, run=True, shortcuts=9)
    pc.frames(5)
    assert pc.reached(FILES) == "the host's" and pc.value("shortcuts") == 7
    pc.rt.execute("inRun = false")
    pc.frames(5)
    assert pc.reached(FILES) == "the host's" and pc.value("shortcuts") == 7, "nor after it: what they have themselves is newer"


def test_one_that_comes_before_a_game_has_ended_its_run_is_taken_after_it():
    """The run is over for the others, and the room's host says what the next one is on. This game is not that far yet."""
    pc = guest()
    pc.go("CAMP")
    pc.rt.execute("inRun = true")
    sends(pc, {FILES: "the host's"}, shortcuts=7)
    pc.frames(5)
    assert not pc.borrowing
    pc.rt.execute("inRun = false")
    pc.frames(5)
    assert pc.reached(FILES) == "the host's" and pc.value("shortcuts") == 7 and said(pc, "saveask") == 0


def test_or_as_the_next_one_begins():
    pc = guest()
    pc.go("CAMP")
    pc.rt.execute("inRun = true")
    sends(pc, {FILES: "the host's"}, shortcuts=7)
    pc.rt.execute("SaveShare.beforeRun(false)")
    assert pc.reached(FILES) == "the host's" and pc.value("shortcuts") == 7


@pytest.mark.parametrize("at_door", [False, True])
def test_what_has_not_come_whole_by_then_is_nobodys(at_door):
    """Everything comes to everybody in the same order, so nobody has all of it. It is for the run after that. At a door it is what that run is
    played on, and they are in it by now. So this game is on its own for that run."""
    pc = guest()
    all_of_it = parts({FILES: "x" * 2000}, run=at_door)
    for part in all_of_it[:-1]:
        comes(pc, part)
    pc.rt.execute("SaveShare.beforeRun(%s); inRun = true" % str(at_door).lower())
    comes(pc, all_of_it[-1])
    pc.frames(500)
    assert any("a run begins, and we are on our own progress" in line for line in pc.said) and said(pc, "saveask") == 0 and not pc.borrowing
    pc.rt.execute("inRun = false")
    pc.frames(5)
    assert pc.borrowing is not at_door


def test_what_the_next_run_is_on_may_come_whole_behind_a_door():
    """Whoever has the room is back, and says theirs while we come into that run."""
    pc = guest()
    all_of_it = parts({FILES: "x" * 2000})
    lobby(pc, 2, 1, 2, started=True)
    for part in all_of_it[:-1]:
        comes(pc, part)
    pc.rt.execute("SaveShare.beforeRun(true); inRun = true")
    comes(pc, all_of_it[-1])
    pc.frames(5)
    assert not pc.borrowing
    pc.rt.execute("SaveShare.beforeRun(false)")
    assert pc.reached(FILES) == "x" * 2000


def test_a_host_whose_own_text_could_not_be_read_keeps_what_the_room_plays_on():
    """Their mod has begun anew, and so have all the others. As the file can be read again, they do not get another one than the rest."""
    host, peer = player(1), player(2)
    host.lock(PLACE + "save.dat.%s.mo_kept" % SCRIPT)
    host.start()
    host.menu()
    room = Room(host, peer)
    assert host.reached(SCRIPT) == peer.reached(SCRIPT) == "a new game"
    host.unlock()
    room.talk()
    assert host.reached(SCRIPT) == peer.reached(SCRIPT) == "a new game"
    room.leave(peer)
    room.leave(host)
    host.frames(40)
    own(host, 1)
    own(peer, 2)


# ------------------------------------------------------- with the values of a run (src/house.lua)


def unlocked(pc):
    return pc.value("shortcuts"), pc.value("characters")


def loads(pc, *values):
    """In the middle of the load of a level, in a run that is built from these."""
    pc.go("CAMP")
    pc.rt.eval("""function(values)
        inRun = true
        House.take(values)
        place.loading, place.screen_next = FADE.LOAD, SCREEN.LEVEL
        begins(true)
        begins()
    end""")(pc.rt.table_from([0, *values]))
    assert unlocked(pc) == values


@pytest.mark.parametrize("borrows", [False, True])
def test_what_a_run_has_in_there_is_not_taken_for_the_players_own(borrows):
    """House has the run's shortcuts and characters in the save across a load, and gives back what was there when it is over. Taken
    for the player's own in between, they would be so for good."""
    pc = guest()
    if borrows:
        sends(pc, {FILES: "the host's"}, shortcuts=8, characters=77)
    loads(pc, 3, 9)
    pc.rt.execute("place.screen, place.loading = SCREEN.LEVEL, FADE.NONE")
    pc.frames(3)
    assert unlocked(pc) == ((8, 77) if borrows else (5, 102))
    pc.go("DEATH")
    assert "characters=102" in pc.ours(SAV) and "shortcuts=5" in pc.ours(SAV)
    pc.start()
    assert unlocked(pc) == (5, 102)


@pytest.mark.parametrize("borrows", [False, True])
def test_leaving_in_the_middle_of_a_load_gives_back_what_was_theirs(borrows):
    """What the run had in there is let go of first. Later it would put back what they had borrowed."""
    pc = guest()
    if borrows:
        sends(pc, {FILES: "the host's"}, shortcuts=8, characters=77)
    loads(pc, 3, 9)
    pc.rt.execute("inRoom = false; SaveShare.restoreOwn(); House.over()")
    assert unlocked(pc) == (5, 102)
    pc.frames(3)
    assert unlocked(pc) == (5, 102)


@pytest.mark.parametrize("borrows", [False, True])
@pytest.mark.parametrize("silent", [False, True])
@pytest.mark.parametrize("shortcuts, characters", [(3, 9), (10, 2 ** 20 - 1)])
def test_the_game_saves_in_the_middle_of_a_load(borrows, silent, shortcuts, characters):
    """Then the player's save has what the run is built from, for good: whoever is unlocked with somebody else is, and nobody besides."""
    pc = guest()
    if borrows:
        sends(pc, {FILES: "the host's"}, shortcuts=8, characters=77)
    pc.go("CAMP")
    pc.rt.execute("inRun = true; House.take({ 0, %d, %d })" % (shortcuts, characters))
    pc.rt.eval("function(silent) set_callback(function() gameSaves() end, ON.PRE_LEVEL_GENERATION) go(SCREEN.LEVEL, false, silent) end")(silent)
    assert "characters=%d " % characters in pc.ours(SAV) and "shortcuts=%d " % shortcuts in pc.ours(SAV)
    for _ in range(2):
        pc.start()
        assert unlocked(pc) == (5, 102)
    pc.plays("further on", shortcuts=6)
    pc.start()
    assert unlocked(pc) == (6, 102)


@pytest.mark.parametrize("ticked", [FILES, SCRIPT])
@pytest.mark.parametrize("first", [False, True])
def test_the_game_is_closed_in_the_middle_of_a_run_and_its_file_is_older_than_the_note(ticked, first):
    """In the run before this one it had saved with the host's in there. As the game ends we write down once more what the player has, and by
    then it has counted another run. So the note has counted more than the file, and the player was not even here since."""
    host, peer = player(1, ticked), player(2, ticked)
    room = Room(host, peer)
    room.run()
    peer.gets(plays=1)
    peer.go("LEVEL")
    peer.rt.execute("gameSaves()")
    peer.menu()
    assert unlocked(peer) == (5, 102)
    room.run()
    if first:                       # (nobody knows whether the game counts a run before its first floor is there or after that)
        peer.gets(plays=2)
        peer.go("LEVEL")
    else:
        peer.go("LEVEL")
        peer.gets(plays=2)
    peer.start()
    assert unlocked(peer) == (5, 102), "%s was in the file" % peer.file(PLACE + SAV if ticked == FILES else SAV)
    for _ in range(2):
        peer.start()
        assert unlocked(peer) == (5, 102)


def test_the_host_sends_their_own_in_the_middle_of_a_load_too():
    host = player(1)
    lobby(host, 1, 1, started=True)
    host.rt.execute("worldHost, roster = 1, { true }")
    loads(host, 3, 9)
    host.rt.eval("lobby")(1, True, 1, 2)
    text = whole(host)
    assert b"shortcuts=4 characters=101 " in text
    assert unlocked(host) == (3, 9), "and the load goes on with the run's"


# ------------------------------------------------------- many evenings, and hours alone in between


def most(*those):
    """What somebody has who has all of this."""
    out = dict(those[0])
    for one in those[1:]:
        out = {name: out[name] | one[name] if name == "characters" else max(out[name], one[name]) for name in out}
    return out


class Evenings:
    """What a player has unlocked in the game itself, over many evenings in rooms and hours alone. `mine` is what they have reached,
    and `sure` what of it the game has written. `mixed`: they have played on with a host's unlocks where nobody could see it."""

    FIELDS = ("shortcuts", "characters", "wins_normal")
    COUNTED = ("plays", "deaths", "time_total")

    def __init__(self, seed):
        self.dice = random.Random(seed)
        self.pc = player(2, *self.dice.choice([(FILES, SCRIPT), (SCRIPT,), (OTHER,)]))
        self.host = player(1, *self.pc.hosted)
        self.path = PLACE + SAV if FILES in self.pc.hosted else SAV
        self.mine, self.mixed, self.log = self.now(), False, []
        self.dies()

    def now(self, names=FIELDS):
        return {name: int(self.pc.value(name)) for name in names}

    def written(self, names=FIELDS):
        text = dict(part.split("=") for part in self.pc.file(self.path).split(" | ")[1].split())
        return {name: int(text.get(name, 0)) for name in names}

    def gets_on(self, has):
        """Now and then a run brings something."""
        more = dict(has)
        for name in self.dice.sample(self.FIELDS, self.dice.choice([0, 0, 1, 1, 2])):
            more[name] = has[name] | 1 << self.dice.randrange(20) if name == "characters" else min(has[name] + 1, 10)
        return more

    def counts(self, begins, has):
        """What the game counts as a run begins, and when somebody dies."""
        if begins:
            return dict(has, plays=has["plays"] + 1)
        return dict(has, deaths=has["deaths"] + 1, time_total=has["time_total"] + self.dice.randrange(1, 10 ** 6))

    def go(self, screen, *how):
        self.noted = self.now(self.COUNTED)
        self.pc.go(screen, *how)

    def begins(self):
        if self.dice.random() < 0.5:        # nobody knows whether the game counts it before the first floor is there or after that
            self.pc.gets(**self.counts(True, self.now(self.COUNTED)))
            self.go("LEVEL")
        else:
            self.go("LEVEL")
            self.pc.gets(**self.counts(True, self.now(self.COUNTED)))

    def dies(self):
        self.pc.gets(**self.counts(False, self.now(self.COUNTED)))
        self.go("DEATH", *self.dice.choice([(False, False), (True, False), (False, True)]))
        self.sure = self.mine
        assert self.written() == self.mine, "the game has written %s" % self.written()

    # what happens

    def evening(self):
        """One room, or two after each other. Then the game is closed, in the room or not."""
        while self.a_room() and self.dice.random() < 0.4:
            pass
        self.start()

    def a_room(self):
        """Is it over before the game is?"""
        dice, pc, host = self.dice, self.pc, self.host
        theirs = dice.choice([dict(shortcuts=10, characters=ALL, wins_normal=dice.randrange(4)), dict(shortcuts=0, characters=15, wins_normal=0),
                              dict(shortcuts=dice.randrange(11), characters=dice.randrange(ALL), wins_normal=dice.randrange(4))])
        host.menu()
        host.gets(**theirs)
        pc.menu()
        room = Room(host, pc)
        room.run()
        for _ in range(dice.randrange(1, 4)):
            self.begins()
            if dice.random() < 0.3:
                got = self.gets_on(self.now())
                pc.gets(**got)
                self.mine = self.mine if pc.borrowing else got      # (a mod that keeps nothing: then everybody plays on their own)
            for _ in range(dice.randrange(2)):
                self.go("TRANSITION")
                self.go("LEVEL")
            end = dice.choice(["they die", "they die", "it goes on", "the game saves"])
            self.log.append("an evening with somebody who has %s: %s" % (theirs, end))
            if end == "they die":
                self.dies()
            elif end == "the game saves":
                pc.rt.execute("gameSaves()")
                self.sure = self.sure if pc.borrowing else self.mine
        leaves = dice.random() < 0.5
        if leaves:
            self.log.append("they leave")
            self.noted = self.now(self.COUNTED)
            room.leave(pc)
            assert self.now() == self.mine
            if dice.random() < 0.5:
                self.alone()
        room.pcs = [host]
        room.leave(host)
        return leaves

    def alone(self):
        """A run with us, and in no room."""
        self.begins()
        self.mine = self.gets_on(self.mine)
        self.pc.gets(**self.mine)
        self.dies()
        self.log.append("alone, and has %s" % self.mine)

    def without_us(self):
        """Some runs on whatever is in the file."""
        has, counted = self.written(), self.written(self.COUNTED)
        self.mixed = self.mixed or most(has, self.mine) != self.mine
        for _ in range(self.dice.randrange(1, 5)):
            before, has = has, self.gets_on(has)
            counted = self.counts(False, self.counts(True, counted))
            self.sure = most(self.sure, {name: has[name] if has[name] != before[name] else self.sure[name] for name in self.FIELDS})
        self.mine = most(self.mine, self.sure)
        self.pc.put(self.path, game("without us", **counted, **has))
        self.log.append("without us, and has %s" % has)
        self.start()

    def start(self):
        has = self.written()
        # Something is more than theirs, and the game has counted since the last load, or nothing is less and one is as it was. Then
        # nobody can say whose that is
        unclear = most(has, self.mine) != self.mine and (self.written(self.COUNTED) != self.noted or most(has, self.mine) == has and any(
            has[name] == self.mine[name] for name in self.FIELDS))
        self.pc.start()
        now = self.now()
        self.log.append("a start: %s, and the file had %s" % (now, has))
        assert most(now, self.sure) == now, "%s was reached" % self.sure
        if self.mixed or unclear:
            assert most(now, has, self.mine) == most(has, self.mine), "nobody has that"
            self.mine = now
        # (what they had reached and the game had not written comes back as well, as far as it was noted at a load)
        assert most(now, self.mine) == self.mine, "%s, and theirs is %s" % (now, self.mine)
        self.mine, self.mixed = now, False


@pytest.mark.parametrize("seed", range(40))
def test_random_evenings(seed, steps=12):
    """Whatever the player has unlocked stays, and what somebody else has goes again unless they have played on with it without us."""
    life = Evenings(seed)
    try:
        for _ in range(steps):
            life.dice.choice([life.evening, life.evening, life.evening, life.without_us, life.without_us, life.alone, life.start])()
    except AssertionError as error:
        raise AssertionError("seed %d: %s\n  %s\n%s" % (seed, error, "\n  ".join(life.log[-10:]), "\n".join(
            "%s: %r" % both for both in life.pc.disk.items()))) from error


class SomebodysPc(Pc):
    """Modded Online is ticked sooner or later, and the game is closed, or the task manager has to do it."""
    dice = None

    def start(self, stop=None, killed=False, late=None):
        if self.dice is not None:
            killed = killed or self.dice.random() < 0.3
            late = {} if self.dice.random() < 0.5 else None
        super().start(stop, killed, late)
        if late is not None:
            self.go("OPTIONS")      # (every mod saves with that, as it does on the way to the title)


class InRooms(Life):
    """A life with all of that, with evenings in the rooms of others and with a careless mod or two. What a room's host has in a mod is
    THE HOST's, and no file may ever have that. Whatever is played alone brings more than there was, as in the game itself, and the game
    counts what is played."""

    MORE_THAN_THEY_HAD = dict(shortcuts=10, characters=2 ** 20 - 1, wins_normal=99, deepest_area=8)

    def __init__(self, seed, auto=False, **how):
        super().__init__(seed, **how)
        self.pc.dice = self.dice
        self.auto, self.rooms = auto, 0
        self.pc.rt.globals()["autoSync"] = auto
        self.pc.rt.execute("Network.config.autoSyncSave = %s" % str(auto).lower())

    def computer(self):
        self.careless = self.dice.sample(self.MODS, self.dice.randrange(3))
        return SomebodysPc(keeps=self.MODS, careless=self.careless)

    def more(self):
        return [self.evening] * 5 + [self.panel] * 2

    def at_the_menu(self):
        super().at_the_menu()
        if self.auto and not self.pc.borrowing:
            self.from_the_disk(self.news_of_the_menu())

    def news_of_the_menu(self):
        news = super().news_of_the_menu()
        if self.auto:
            news.update({(name, file): self.here.get((name, file)) for name in self.runs for file in (DAT, SAV)})
        return news

    def open(self, killed=False):
        super().open(killed)
        noted = {name for name in self.MODS if self.pc.ours("%s.%s.mo_guest" % (SAV, name)) is not None}
        assert self.locks or noted == self.guests, "an evening as a guest is noted for %s and not for %s" % (noted, self.guests)
        self.guests = noted

    def counted(self):
        """What the game has counted by now. It is never less in a later save."""
        return dict(deaths=self.count)

    def unlocks(self):
        """Nor is anything else."""
        return dict(shortcuts=max(self.pc.value("shortcuts"), self.dice.randrange(11)), characters=self.pc.value("characters") | self.dice.randrange(2 ** 20))

    def alone(self):
        def more(who, **_):
            return game(who, **self.MORE_THAN_THEY_HAD, **self.counted())
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr("test_progress.game", more)
            super().alone()

    # ---------------------------------------------------------------- an evening

    def as_a_guest(self):
        """The host's are in force for the first time, and nothing else has been played here since the two were the same."""
        if (self.has, SAV) in self.same and not self.played_here(self.has):
            self.guests.add(self.has)

    def comes_in(self):
        """Into somebody's room, or the next one has it."""
        pc, dice = self.pc, self.dice
        self.rooms += 1
        slot = 1 + (self.rooms % 2) * 2
        lobby(pc, 2, slot, 2)
        pc.frames(1)
        theirs = {name: "THE HOST %d in %s" % (self.rooms, name) for name in self.runs}
        if theirs and dice.random() < 0.1:
            theirs.pop(dice.choice(list(theirs)))       # they have not begun with that one
        sends(pc, theirs, slot, self.rooms, shortcuts=dice.randrange(11), characters=dice.randrange(1, 2 ** 20),
              wins_normal=dice.randrange(100, 200), deepest_area=dice.randrange(1, 8))
        pc.frames(2)
        for name in self.runs:
            assert name in self.careless and name not in theirs or pc.reached(name) == theirs.get(name, "a new game")
        if pc.rt.eval("place.screen == SCREEN.CAMP"):
            self.as_a_guest()

    def evening(self):
        pc, dice = self.pc, self.dice
        self.say("an evening as a guest")
        pc.unlock()
        pc.menu()
        self.at_the_menu()
        self.comes_in()
        mine = {name: pc.value(name) for name in self.MORE_THAN_THEY_HAD}
        for _ in range(dice.randrange(1, 9)):
            what = dice.choice(["camp", "level", "level", "a mod", "a mod", "die", "die", "menu", "tick", "sync", "another host", "a run", "line"])
            how = dice.choice([(False, False), (True, False), (False, True)])
            running = pc.rt.eval("inRun")
            self.say("  in the room:", what)
            if what in ("camp", "level"):
                pc.go("CAMP" if what == "camp" else "LEVEL", *how)
                self.as_a_guest()
                assert pc.value("wins_normal") >= 100
            elif what == "a mod" and self.runs:
                pc.reach(dice.choice(self.runs), "THE HOST's, further on")
                self.as_a_guest()
            elif what == "die":
                who = self.something(self.has or "the player")
                pc.go("LEVEL")
                self.as_a_guest()
                pc.gets(who, wins_normal=dice.randrange(100, 200), shortcuts=dice.randrange(11), **self.counted())
                pc.go("DEATH", *how)
                self.written(game(who, **mine, **self.counted()))
                assert game(who, **mine, **self.counted()) in pc.disk.values(), "the game has written something else"
            elif what == "menu":
                pc.rt.execute("inRun = false")
                pc.menu()
                self.at_the_menu()
            elif what == "tick" and not running:
                name = dice.choice(self.MODS)
                self.say("    ", name)
                pc.tick(name, name not in self.ticked)
                self.ticked ^= {name}
                if pc.rt.eval("place.screen == SCREEN.MENU"):
                    pc.unlock()
                    pc.frames(20, 100)
                    self.at_the_menu()
            elif what == "sync":
                before = pc.disk
                assert "borrow" in pc.sync() and pc.disk == before
            elif what == "another host" and not running:
                self.comes_in()
            elif what == "a run":
                pc.rt.eval("function(on, s, c) inRun = on if on then House.over() House.take({ 0, s, c }) end end")(
                    dice.random() < 0.7, dice.randrange(11), dice.randrange(1, 2 ** 20))
            elif what == "line":            # it is lost, and the pack sends them into the camp until they are back in the room
                self.leaves(mine)
                pc.go("CAMP")
                self.comes_in()
        assert not any("THE HOST" in text for text in pc.disk.values())
        in_the_menu = pc.rt.eval("place.screen == SCREEN.MENU")
        end = dice.choice(["they leave", "they leave", "closed", "unticked"])
        self.say("  ...", end)
        if end == "they leave":
            self.leaves(mine)
            pc.go("CAMP")
        elif end == "unticked":
            self.unticked(in_the_menu)
        elif in_the_menu:
            pc.unlock()
            pc.frames(20, 100)
            self.at_the_menu()
            self.open()             # (there the place is for the next start already)
            self.as_asked()
        else:
            self.ends()
        assert not any("THE HOST" in text for text in pc.disk.values())

    def leaves(self, mine):
        pc = self.pc
        played = pc.rt.eval("place.screen >= SCREEN.CAMP")
        pc.rt.execute("inRoom, inRun = false, false; SaveShare.restoreOwn()")
        pc.frames(3)
        assert {name: pc.value(name) for name in mine} == mine
        for name in self.runs:
            assert pc.reached(name) == self.here[name, DAT]
        if not played:
            self.by_themselves()    # (from the main menu into the camp is a beginning, and from a floor it is still the end of that evening)

    # ---------------------------------------------------------------- our own tick

    def panel(self):
        pc = self.pc
        self.say("our own tick is taken away")
        pc.unlock()
        in_the_menu = self.dice.random() < 0.6
        if in_the_menu:
            pc.menu()
            self.at_the_menu()
        else:
            pc.go(self.dice.choice(["CAMP", "LEVEL"]))
            self.by_themselves()
        self.unticked(in_the_menu)

    def unticked(self, in_the_menu):
        """The game goes on without us, with the save that it has read."""
        pc, dice = self.pc, self.dice
        pc.unlock()
        pc.panel(False)
        for _ in range(dice.randrange(3)):
            who = self.something(self.has or "the player")
            self.say("  without us the game saves", who)
            pc.plays(who, **self.MORE_THAN_THEY_HAD, **self.counted())
            self.written(pc.memory)
        if dice.random() < 0.4:
            self.say("  ...and is there again")
            pc.rt.execute("inRoom, inRun = false, false")
            pc.panel(True)
            pc.frames(3)
            pc.menu()
            self.at_the_menu()
            pc.go("CAMP")
            self.by_themselves()
        else:
            self.ends()


@pytest.mark.parametrize("seed", range(80))
def test_random_lives_with_evenings_in_rooms(seed):
    """A third of them have AUTOMATICALLY SYNC DATA."""
    live(seed, kind=InRooms, kills=seed % 5 > 2, locks=seed % 4 > 1, auto=seed % 3 == 0)


# ------------------------------------------------------- AUTOMATICALLY SYNC DATA


def automatic(on=True):
    """Player 2 has the setting on. Nothing has got into the mods yet."""
    pc = player(2, closed=False)
    pc.go("CAMP")
    pc.rt.execute("Network.config.autoSyncSave = %s" % str(on).lower())
    assert pc.own(FILES) is None
    return pc


def test_it_copies_once_the_main_menu_has_settled():
    """The same as SYNC SAVE DATA, but not on the first frame of the menu. A run has usually just ended, and the game may still save."""
    pc = automatic()
    pc.go("MENU")
    assert pc.own(FILES) is None
    pc.frames(20, 100)
    assert pc.own(FILES) == "hdmod of player 2" and pc.own(SCRIPT) == "randomizer of player 2"
    assert pc.own(FILES, file=SAV) == game("saved by player 2", shortcuts=5, characters=102, wins_normal=2)
    assert pc.rt.eval("SaveShare.lastResult()") == "3 file(s) synced"


@pytest.mark.parametrize("config", ["Network.config.autoSyncSave = false", "Network.config = {}", "Network.config = nil"])
def test_it_does_nothing_unless_it_is_switched_on(config):
    """A config.json from before the setting existed has no such key."""
    pc = automatic()
    pc.rt.execute(config)
    pc.go("MENU")
    pc.frames(50, 100)
    assert pc.own(FILES) is None and pc.rt.eval("SaveShare.lastResult()") is None


def test_only_in_the_main_menu():
    pc = automatic()
    for screen in ("CAMP", "LEVEL", "CHARACTER_SELECT", "TITLE", "OPTIONS"):
        pc.go(screen)
        pc.frames(50, 100)
    assert pc.own(FILES) is None


def test_once_in_each_visit():
    """Sitting in the menu must not write the mod's files again and again."""
    pc = automatic()
    pc.menu()
    pc.rt.execute("reached['%s'] = 'later'; save_script()" % FILES)
    pc.frames(100, 100)
    assert pc.own(FILES) == "hdmod of player 2"
    pc.go("CAMP")
    pc.menu()
    assert pc.own(FILES) == "later"


def test_it_waits_for_the_menu_to_fade_in():
    pc = automatic()
    pc.rt.execute("place.screen, place.loading = SCREEN.MENU, FADE.IN")
    pc.frames(30, 100)
    assert pc.own(FILES) is None
    pc.rt.execute("place.loading = FADE.NONE")
    pc.frames(20, 100)
    assert pc.own(FILES) == "hdmod of player 2"


def test_switched_on_in_the_menu():
    pc = automatic(on=False)
    pc.menu()
    pc.rt.execute("Network.config.autoSyncSave = true")
    pc.frames(2)
    assert pc.own(FILES) == "hdmod of player 2"


def test_never_what_is_the_hosts():
    host, peer = player(1), automatic()
    peer.go("CAMP")
    room = Room(host, peer)
    peer.menu()
    assert peer.own(FILES) is None and "borrow" in peer.rt.eval("SaveShare.lastResult()")
    peer.go("CAMP")
    room.leave(peer)
    peer.menu()
    assert peer.own(FILES) == "hdmod of player 2"


def test_the_log_says_which_of_the_two_it_was():
    pc = automatic()
    pc.menu()
    pc.sync()
    assert [line.split("save share: ")[-1] for line in pc.said if "->" in line] == [
        "AUTOMATICALLY SYNC DATA -> 3 file(s) synced", "SYNC SAVE DATA -> 3 file(s) synced"]


# ------------------------------------------------------------------ around it


def test_the_log_has_the_progress_that_is_played_on():
    """The head of it has a hash of what each mod has (Network.packSaveHashes). In a room that is the host's on every game."""
    of = "function(name) return SaveShare.textOf(name) end"
    host, peer = player(1, FILES, SCRIPT, OTHER), player(2, FILES, SCRIPT, OTHER)
    assert peer.rt.eval(of)(FILES) == "hdmod of player 2" and peer.rt.eval(of)(SCRIPT) == "randomizer of player 2"
    assert peer.rt.eval(of)(OTHER) is None, "it keeps nothing"
    room = Room(host, peer)
    assert peer.rt.eval(of)(FILES) == host.rt.eval(of)(FILES) == "hdmod of player 1"
    room.leave(peer)
    assert peer.rt.eval(of)(FILES) == "hdmod of player 2"


def test_the_log_says_whose_progress_it_is():
    """The one line of a desync log that tells it (src/desyncLog.lua puts it into the head)."""
    host, peer = player(1), player(2)
    assert peer.status == "on your own progress | savegame.sav: that of hdmod"
    room = Room(host, peer)
    assert peer.status == "on the room host's progress | savegame.sav: that of hdmod"
    room.leave(peer)
    peer.ticks(SCRIPT)
    assert peer.status == "on your own progress | savegame.sav: that of the player"
    log = source("src/desyncLog.lua")
    assert "saveshare=" in log and "SaveShare.status()" in log


def test_both_settings_are_off_by_default():
    """AUTOMATICALLY SYNC DATA writes into another pack's folder, and AUTOMATICALLY SEND LOGS sends a log that names the players: neither
    happens unless asked for."""
    net = source("src/netCore.lua")
    at = net.index("    config = {")
    block = net[at:net.index("\n    },", at)]
    assert "autoSyncSave = false," in block
    assert "autoSendLogs = false," in block


def test_the_others_do_their_part():
    assert "SaveShare.restoreOwn" in source("src/netCore.lua"), "leaving the room does not give the player's own back"
    menu = source("src/menuUI.lua")
    assert "SYNC SAVE DATA" in menu and "syncSaveItem()," in menu
    main = source("main.lua")
    assert main.index("ModHost.hostOne") < main.index("SaveShare.noteHosted") < main.index("SaveShare.settle")
    setup = source("src/packSetup.lua")
    at = setup.index("local COPY_FILES = {")
    assert "SaveShare.handOver(" in setup
    assert "save" not in setup[at:setup.index("}", at)], "copied at every change of the ticks, over what was reached"


def test_every_file_that_is_made_stays_on_this_machine():
    """One player's progress must not get to another one, in a zip of the folder or in a commit."""
    host, pc = player(1), player(2, FILES, OTHER, keeps=(FILES, OTHER))
    made = set(pc.here)
    pc.put(SAV + ".pl", game("the player with Playlunky"))
    pc.own(FILES, "as installed")
    for n in range(3):
        pc.reach(FILES, "further on %d" % n)
        pc.plays("saved %d" % n)
        made.update(pc.here)
        pc.sync()
        pc.own(FILES, "alone %d" % n)
        made.update(pc.here)
    pc.own(FILES, game("alone"), file=SAV)
    pc.start()
    pc.menu()
    made.update(pc.here)
    room = Room(host, pc)
    room.run()
    pc.go("LEVEL")
    room.run(False)
    pc.tick(FILES, False)
    pc.menu()
    made.update(pc.here)
    kinds = {name.rsplit(".mo_", 1)[-1] for name in made}
    assert {"of", "kept", "synced", "played", "first", "older", "before", "fields"} <= kinds, sorted(made)
    assert "savegame.sav.hdmod (older).mo_kept" in made and "savegame.sav.pl.mo_before" in made, sorted(made)
    spec = importlib.util.spec_from_file_location("spike2", PACK / "tools" / "spike2.py")
    spike2 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(spike2)
    ignored = [line.lstrip("/") for line in (PACK / ".gitignore").read_text(encoding="utf-8").splitlines()
               if line and not line.startswith("#")]
    old = {"save.dat", "save.dat.mo_mine", "savegame.sav.mo_absent", "mo_own_fields.txt", "savegame.bak"}
    for name in made | old | {"savegame.sav.mo_new", "save.dat.hdmod.mo_kept.mo_old"}:
        assert any(fnmatch.fnmatch(name, rule) for rule in ignored), name + " could be committed"
        assert spike2.personal()(name), name + " would be in the zip"
