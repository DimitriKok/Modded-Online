"""What a player has reached in a mod, and in the game itself, is never lost: not to a tick, a start, another mod, somebody's room, a
file that is in use, a full disk, or a game that is killed in the middle of it.

Until dev132 all hosted mods had one `save.dat` and one `savegame.sav`, those in Modded Online's own folder. Both were deleted at
every change of the ticks, and at every start for a mod without files of its own. Now each mod has a text of its own, and
`savegame.sav` changes hands (src/saveShare.lua). tests/save_pc.py is the PC on which this is played.

Run:  python -m pytest tests/test_progress.py -q
"""

from __future__ import annotations

import random

import pytest

from save_pc import COMMA, FILES, MORE, OTHER, PLACE, SCRIPT, Pc, game, mod_text

SAV = "savegame.sav"


def disk_has(pc, what):
    """Is it kept somewhere, in whatever file?"""
    return any(what in text for text in pc.disk.values())


# ---------------------------------------------------------------- a mod that stays ticked


@pytest.mark.parametrize("name", [SCRIPT, FILES])
def test_an_ordinary_start_keeps_it(name):
    """Until dev132 every start deleted what had been reached in a mod without files of its own."""
    pc = Pc()
    pc.own(name, "as it was installed")
    pc.ticks(name)
    assert pc.reached(name) == "as it was installed"
    for n in range(3):
        pc.reach(name, "level %d" % n)
        pc.start()
        assert pc.reached(name) == "level %d" % n and pc.restarts == 0
    assert pc.own(name) == "as it was installed", "nobody asked for it to be copied there"


@pytest.mark.parametrize("names", [(SCRIPT,), (FILES,), (FILES, SCRIPT), (SCRIPT, OTHER)])
@pytest.mark.parametrize("synced", [False, True])
def test_a_start_with_nothing_new_writes_nothing(names, synced):
    """Each write is one more moment in which the game can end, or in which something else can have the file."""
    pc = Pc()
    pc.ticks(*names)
    pc.reach(names[0], "ten hours")
    pc.plays("a long game", shortcuts=2, characters=7)
    if synced:
        pc.menu()
        pc.sync()
    pc.close()
    for _ in range(2):
        pc.close()
        assert pc.trail == [] and pc.reached(names[0]) == "ten hours"
        pc.menu()
        assert pc.trail == []


@pytest.mark.parametrize("name", [SCRIPT, FILES])
@pytest.mark.parametrize("more", ["tick", "take away", "tick one too many", "take that one away"])
@pytest.mark.parametrize("closed", ["in the main menu", "wherever they were"])
def test_another_mod_comes_or_goes(name, more, closed):
    pc = Pc(keeps=(name,))
    pc.own(name, "as it was installed")
    pc.ticks(name, *([OTHER] if more == "take away" else [MORE] if more == "take that one away" and name == FILES else []))
    pc.reach(name, "ten hours")
    if more == "tick":
        pc.tick(OTHER)
    elif more == "take away":
        pc.tick(OTHER, False)
    elif name == FILES:
        pc.tick(MORE, more == "tick one too many")
    pc.reach(name, "eleven hours")      # the game goes on until it is closed
    if closed == "in the main menu":
        pc.menu()
    for _ in range(2):
        pc.start()
        assert pc.reached(name) == "eleven hours"


def test_while_the_game_has_the_mods_files_open():
    """Then nothing is changed until the next start, and the mod that runs goes on."""
    pc = Pc()
    pc.own(FILES, "as it was installed")
    pc.ticks(FILES)
    pc.reach(FILES, "ten hours")
    pc.rt.execute("""
        whole = io.popen
        io.popen = function(cmd)
            if cmd:find('^rmdir') and not cmd:find('%.db') then
                return { read = function() return "" end, close = function() end }
            end
            return whole(cmd)
        end""")
    pc.tick(FILES, False)
    pc.tick(MORE)
    pc.reach(FILES, "eleven hours")
    pc.rt.execute("io.popen = whole")
    pc.start()     # the change is made now...
    pc.start()     # ...and holds from here on
    assert pc.hosted == [MORE] and pc.reached(MORE) == "a new game"
    pc.reach(MORE, "an hour")
    pc.ticks(FILES)
    assert pc.reached(FILES) == "eleven hours"
    pc.ticks(MORE)
    assert pc.reached(MORE) == "an hour"


@pytest.mark.parametrize("text", ["", "one line\nand another\n", "with\ta tab and \"quotes\"", "x" * 100000, "ümläute ✓"])
def test_whatever_a_mod_keeps_comes_back_as_it_was(text):
    """A mod's text is a text file: on Windows the end of a line is two characters in it, as with Playlunky."""
    pc = Pc()
    pc.ticks(SCRIPT)
    pc.reach(SCRIPT, text)
    if "\n" in text:
        assert pc.ours("save.dat.%s.mo_kept" % SCRIPT) == text.replace("\n", "\r\n")
    assert pc.sync() == ("1 file(s) synced" if text else "nothing to sync")
    assert (pc.own(SCRIPT) or "").replace("\r\n", "\n") == text
    pc.start()
    assert pc.given(SCRIPT) == text


def test_a_number_is_a_text_too_and_a_table_is_an_error():
    """As it is with the engine's own `save`."""
    pc = Pc()
    pc.ticks(SCRIPT)
    pc.reach(SCRIPT, 42)
    pc.start()
    assert pc.reached(SCRIPT) == "42"
    ok, why = pc.rt.eval("function(mod) return pcall(SaveShare.context(mod, ON.SAVE).save, nil, {}) end")(SCRIPT)
    assert not ok and "a string is expected" in why


# ------------------------------------------------------------------- a tick that goes


@pytest.mark.parametrize("name", [SCRIPT, FILES])
@pytest.mark.parametrize("undo", [False, True])
def test_it_is_back_with_the_tick(name, undo):
    pc = Pc()
    pc.own(name, "as it was installed")
    pc.ticks(name)
    pc.reach(name, "ten hours")
    if undo:
        pc.undo()
        pc.start()
    else:
        pc.ticks()
    assert pc.hosted == []
    pc.start()
    pc.ticks(name)
    assert pc.reached(name) == "ten hours"
    assert pc.own(name) == "as it was installed"


@pytest.mark.parametrize("one,two", [(FILES, MORE), (FILES, SCRIPT), (SCRIPT, FILES), (SCRIPT, OTHER)])
def test_two_mods_in_turn(one, two):
    pc = Pc(keeps=(one, two))
    pc.own(one, "one as installed")
    for n in range(3):
        pc.ticks(one)
        assert pc.reached(one) == ("one %d" % (n - 1) if n else "one as installed")
        pc.reach(one, "one %d" % n)
        pc.ticks(two)
        assert pc.reached(two) == ("two %d" % (n - 1) if n else "a new game")
        pc.reach(two, "two %d" % n)


def test_what_the_last_mod_writes_after_the_tick_is_its_own():
    """It runs until the game is closed, and saves at every change of screen. Until dev132 that went to the next one."""
    pc = Pc()
    pc.own(MORE, "more as installed")
    pc.ticks(FILES)
    pc.reach(FILES, "ten hours")
    pc.tick(FILES, False)
    pc.tick(MORE)
    pc.reach(FILES, "ten hours and a bit")
    pc.start()
    assert pc.reached(MORE) == "more as installed"
    pc.ticks(FILES)
    assert pc.reached(FILES) == "ten hours and a bit"


def test_a_mod_whose_folder_is_gone():
    """The player deleted it to install a new version, and started the game in between. That takes the tick away."""
    pc = Pc()
    pc.ticks(SCRIPT)
    pc.reach(SCRIPT, "ten hours")
    main = pc.own(SCRIPT, file="main.lua")
    pc.put("Mods/Packs/%s/main.lua" % SCRIPT, None)
    pc.start()
    pc.start()
    assert pc.hosted == []
    pc.own(SCRIPT, main, file="main.lua")
    pc.start()
    pc.ticks(SCRIPT)
    assert pc.reached(SCRIPT) == "ten hours"


# --------------------------------------------------------------- the game's own save


def with_saves(*ticked, player=game("the player", shortcuts=3, characters=255), **how):
    """A player with a good deal reached in the game itself, and a mod that comes with a `savegame.sav`."""
    pc = Pc(**how)
    pc.put(SAV, player)
    pc.own(FILES, game("hd as installed"), file=SAV)
    if ticked:
        pc.ticks(*ticked)
    return pc


def test_the_game_starts_with_the_save_of_the_mod_that_runs():
    """It reads that file before any script, so it has to be there when the game starts and not a moment later."""
    pc = with_saves()
    pc.start()
    assert pc.memory == game("the player", shortcuts=3, characters=255)
    pc.ticks(FILES)
    assert pc.memory == game("hd as installed")
    pc.plays("hd", shortcuts=1)
    pc.start()
    assert pc.memory == game("hd", shortcuts=1)
    pc.ticks(MORE)      # it has none of its own
    assert pc.memory == game("the player", shortcuts=3, characters=255)
    pc.plays("the player gets on", wins_normal=1)
    pc.ticks(FILES)
    assert pc.memory == game("hd", shortcuts=1)
    pc.ticks()
    assert pc.memory == game("the player gets on", shortcuts=3, characters=255, wins_normal=1)
    assert pc.own(FILES, file=SAV) == game("hd as installed")


def test_a_mod_without_other_files_has_it_from_the_first_start_on():
    """Until dev132 it was copied after the game had read the player's own, which then went into it."""
    pc = Pc()
    pc.put(SAV, game("the player", shortcuts=3))
    pc.own(SCRIPT, game("fresh"), file=SAV)
    pc.ticks(SCRIPT)
    assert pc.memory == game("fresh")


@pytest.mark.parametrize("to", [None, MORE, SCRIPT])
@pytest.mark.parametrize("closed", ["in the main menu", "wherever they were"])
def test_after_a_tick_the_game_that_runs_still_writes_into_its_own(to, closed):
    """Until dev132 the file was gone with the tick, and the game wrote the mod's save over the player's own. It does so as
    the death screen begins, so one death after a change of the ticks was enough."""
    pc = with_saves(FILES)
    pc.tick(FILES, False)
    if to is not None:
        pc.tick(to)
    pc.plays("hd", shortcuts=1)
    assert pc.file(SAV) == game("the player", shortcuts=3, characters=255)
    if closed == "in the main menu":
        pc.menu()
    pc.start()
    if closed != "in the main menu":
        assert pc.restarts == 1, "the game has read the mod's, and nobody says so"
        pc.close()
    assert pc.memory == game("the player", shortcuts=3, characters=255) and pc.restarts == 0
    pc.ticks(FILES)
    assert pc.memory == game("hd", shortcuts=1)


def test_from_the_main_menu_on_it_is_for_the_next_start_and_back_as_they_go_on():
    pc = with_saves(FILES)
    pc.tick(FILES, False)
    for n in range(3):
        pc.menu()
        assert pc.ours(SAV) is None, "closed now, the next start would read the mod's"
        pc.go("CAMP")
        assert pc.ours(SAV) is not None, "the game would write the mod's over the player's own"
        pc.plays("hd %d" % n)
    assert pc.file(SAV) == game("the player", shortcuts=3, characters=255)
    pc.close()
    assert pc.memory == game("the player", shortcuts=3, characters=255)
    pc.ticks(FILES)
    assert pc.memory == game("hd 2")


@pytest.mark.parametrize("quick", [False, True])
@pytest.mark.parametrize("silent", [False, True])
def test_out_of_the_menu_there_is_no_moment_without_it(quick, silent):
    """A load without a frame before it, and one that nobody is told of."""
    pc = with_saves(FILES)
    pc.tick(FILES, False)
    pc.menu()
    pc.go("CAMP", quick, silent)
    pc.go("LEVEL", quick, silent)
    pc.gets("hd", shortcuts=2)
    pc.go("DEATH", quick, silent)
    assert pc.file(SAV) == game("the player", shortcuts=3, characters=255) and pc.ours(SAV) == game("hd", shortcuts=2)


def test_a_file_that_is_free_again_just_before_the_load():
    """What did not work is tried again four times a second. A load does not wait for that, and the game may write at its end."""
    pc = with_saves(FILES)
    pc.tick(FILES, False)
    pc.menu()
    pc.lock(PLACE + "savegame.sav.mo_of")
    pc.rt.execute("place.loading, place.screen_next = FADE.OUT, SCREEN.DEATH")
    pc.frames(1)
    assert pc.ours(SAV) is None
    pc.unlock()
    pc.rt.execute("place.loading = FADE.LOAD; begins(true)")
    assert pc.ours(SAV) is not None, "the game would write the mod's over the player's own"


def test_the_file_of_the_running_one_is_in_use_as_they_go_on():
    """The game needs one in the place at once. What it wrote last comes there, and not what it began with: it may not write again."""
    pc = with_saves(FILES)
    pc.plays("hd", shortcuts=1)
    pc.tick(FILES, False)
    pc.menu()
    pc.lock(PLACE + "savegame.sav.%s.mo_kept" % FILES)
    pc.go("CAMP")
    assert pc.ours(SAV) == game("hd", shortcuts=1)
    pc.unlock()
    pc.close()
    assert pc.memory == game("the player", shortcuts=3, characters=255)
    pc.ticks(FILES)
    assert pc.memory == game("hd", shortcuts=1)


@pytest.mark.parametrize("call", ["save_progress", "load_death_screen"])
def test_a_mod_that_has_the_game_save_in_the_main_menu(call):
    pc = with_saves(FILES)
    pc.tick(FILES, False)
    pc.menu()
    pc.gets("hd", shortcuts=2)
    pc.rt.execute(call + "()")
    pc.fine()
    assert pc.file(SAV) == game("the player", shortcuts=3, characters=255)
    pc.close()
    assert pc.memory == game("the player", shortcuts=3, characters=255)
    pc.ticks(FILES)
    assert pc.memory == game("hd", shortcuts=2)


def test_a_tick_that_comes_back_at_once():
    pc = with_saves(FILES)
    pc.reach(FILES, "ten hours")
    pc.plays("hd", shortcuts=1)
    pc.tick(FILES, False)
    pc.tick(FILES)
    pc.start()
    assert pc.reached(FILES) == "ten hours" and pc.memory == game("hd", shortcuts=1) and pc.restarts == 0


def test_the_next_ones_is_kept_beside_it_in_case_the_game_writes_as_it_is_closed():
    """Nobody knows whether it ever does. If so, it writes over what the next start goes by."""
    pc = with_saves(FILES)
    pc.tick(FILES, False)
    pc.menu()
    pc.rt.execute("gameSaves()")      # over the player's own
    assert pc.ours("savegame.sav.mo_before") == game("the player", shortcuts=3, characters=255)
    pc = with_saves(FILES)
    pc.plays("hd", shortcuts=1)
    pc.ticks()
    pc.tick(FILES)
    pc.menu()
    pc.rt.execute("gameSaves()")      # the player's over the mod's
    assert pc.ours("savegame.sav.%s.mo_before" % FILES) == game("hd", shortcuts=1)


def test_the_one_of_the_players_that_playlunky_keeps_apart():
    """`use_playlunky_save`: the player's own is called savegame.sav.pl then."""
    pc = with_saves(FILES)
    pc.put(SAV + ".pl", game("the player with Playlunky"))
    pc.tick(FILES, False)
    pc.menu()
    assert pc.ours("savegame.sav.pl.mo_before") == game("the player with Playlunky")


# ------------------------------------------------- our own tick in Playlunky's panel, and the end of the game


@pytest.mark.parametrize("way", ["a tick goes", "undo", "a tick comes"])
@pytest.mark.parametrize("closed", ["in the main menu", "wherever they were"])
def test_modded_online_is_unticked_after_a_change_of_the_ticks(way, closed):
    """In the main menu the place is for the next start already. The game goes on without us, and what it writes has to get where it belongs."""
    mine, hd = game("the player", shortcuts=3, characters=255), game("hd", shortcuts=1)
    pc = with_saves(FILES)
    pc.plays("hd", shortcuts=1)
    if way == "a tick comes":
        pc.ticks()
        mine = game("the player gets on", shortcuts=3, characters=255)
    else:
        hd = game("hd gets on", shortcuts=1)
    pc.menu()
    if way == "undo":
        pc.undo()
    else:
        pc.tick(FILES, way == "a tick comes")
    pc.menu()
    assert (pc.ours(SAV) is None) == (way != "a tick comes"), "it is not for the next start"
    pc.panel(False)
    pc.plays("the player gets on" if way == "a tick comes" else "hd gets on")
    assert pc.file(SAV) == mine and hd in pc.disk.values(), pc.disk
    if closed == "in the main menu":
        pc.menu()
    pc.start()
    assert pc.restarts == 1, "the game has read the other one, and nobody says so"
    pc.close()
    assert pc.memory == (hd if way == "a tick comes" else mine) and pc.restarts == 0
    pc.ticks(*([FILES] if way != "a tick comes" else []))
    assert pc.memory == (hd if way != "a tick comes" else mine)


def test_modded_online_is_unticked_before_the_place_could_be_put_back():
    """They have gone on from the main menu, and a file was in use. This is the last moment for it."""
    pc = with_saves(FILES)
    pc.tick(FILES, False)
    pc.menu()
    pc.lock(PLACE + "savegame.sav.mo_of")
    pc.go("CAMP")
    pc.go("LEVEL")
    assert pc.ours(SAV) is None
    pc.unlock()
    pc.panel(False)
    pc.plays("hd gets on")
    assert pc.ours(SAV) == game("hd gets on") and pc.file(SAV) == game("the player", shortcuts=3, characters=255)


def test_while_the_main_menu_fades_in_the_place_is_for_the_game_that_runs():
    """However long that takes. The game may still be writing then."""
    pc = with_saves(FILES)
    pc.tick(FILES, False)
    pc.go("CAMP")
    pc.rt.execute("place.screen, place.screen_next, place.loading = SCREEN.MENU, SCREEN.MENU, FADE.IN")
    pc.frames(50, 100)
    assert pc.ours(SAV) is not None
    pc.rt.execute("place.loading = FADE.NONE")
    pc.frames(20, 100)
    assert pc.ours(SAV) is None


def test_modded_online_is_unticked_and_ticked_again():
    pc = with_saves(FILES)
    pc.menu()
    pc.tick(FILES, False)
    pc.menu()
    for _ in range(2):
        pc.panel(False)
        assert pc.ours(SAV) is not None
        pc.panel(True)
        pc.menu()
        assert pc.ours(SAV) is None, "closed now, the next start would read the mod's"
    pc.panel(False)
    pc.go("LEVEL")
    pc.panel(True)
    pc.plays("hd gets on")
    pc.close()
    assert pc.memory == game("the player", shortcuts=3, characters=255) and pc.restarts == 0


@pytest.mark.parametrize("to", ["LOGO", "TITLE", "MENU"])
def test_the_main_menu_fades_out_as_the_game_is_closed(to):
    """Nobody knows whether it does. That would be a load, and at the start of one the place is for the game that runs. Then no change of the
    ticks would ever take effect."""
    pc = with_saves(FILES)
    pc.tick(FILES, False)
    pc.menu()
    pc.rt.execute("place.loading, place.screen_next = FADE.OUT, SCREEN." + to)
    pc.frames(60)
    pc.start()
    assert pc.memory == game("the player", shortcuts=3, characters=255) and pc.restarts == 0


# ------------------------------------------------- SYNC SAVE DATA, and the mod played by itself


def alone(pc, name, dat=None, sav=None):
    """The mod is played for a while without Modded Online."""
    if dat is not None:
        pc.own(name, dat)
    if sav is not None:
        pc.own(name, sav, file=SAV)


def test_the_time_without_us_counts_if_the_two_were_the_same():
    """SYNC SAVE DATA, the tick away, some hours without us, and the tick again."""
    pc = with_saves(FILES)
    pc.reach(FILES, "ten hours")
    pc.plays("hd", shortcuts=1)
    assert pc.sync() == "2 file(s) synced"
    pc.ticks()
    alone(pc, FILES, "twenty hours", game("hd alone", shortcuts=2))
    pc.start()
    pc.ticks(FILES)
    assert pc.reached(FILES) == "twenty hours" and pc.memory == game("hd alone", shortcuts=2)


def test_one_more_screen_after_the_sync_does_not_hide_it():
    """The mod writes its text again with the next change of the screen, the same as before."""
    pc = with_saves(FILES)
    pc.reach(FILES, "ten hours")
    pc.menu()
    assert pc.sync() == "2 file(s) synced"
    pc.tick(FILES, False)
    pc.go("CAMP")
    pc.menu()
    pc.start()
    alone(pc, FILES, "twenty hours")
    pc.start()
    pc.ticks(FILES)
    assert pc.reached(FILES) == "twenty hours"


def test_nor_does_a_text_that_only_has_another_order():
    """Many write a table, and that comes in another order each time."""
    pc = Pc()
    pc.ticks(SCRIPT)
    pc.reach(SCRIPT, "a=1 b=2")
    pc.menu()
    assert pc.sync() == "1 file(s) synced"
    pc.rt.execute("reached['%s'] = 'b=2 a=1'" % SCRIPT)
    pc.go("OPTIONS")
    pc.menu()
    pc.ticks()
    alone(pc, SCRIPT, "a=3 b=2")
    pc.ticks(SCRIPT)
    assert pc.reached(SCRIPT) == "a=3 b=2"


def test_a_mod_that_was_ticked_once_and_never_played_here():
    """It had nothing yet, began a new game, and wrote that. What the player reaches in it alone is not hidden by it."""
    pc = Pc()
    pc.ticks(SCRIPT)
    assert pc.reached(SCRIPT) == "a new game"
    pc.ticks()
    assert disk_has(pc, "a new game")
    alone(pc, SCRIPT, "ten hours alone")
    pc.ticks(SCRIPT)
    assert pc.reached(SCRIPT) == "ten hours alone"


@pytest.mark.parametrize("synced", [False, True])
def test_a_mod_that_was_played_here_and_without_us_loses_neither(synced):
    """What was reached here goes on here, and the mod's own stays in the mod. SYNC SAVE DATA puts it aside before it writes there."""
    pc = Pc()
    pc.ticks(FILES)
    pc.reach(FILES, "an hour")
    if synced:
        assert pc.sync() == "1 file(s) synced"
    pc.reach(FILES, "ten hours")
    pc.ticks()
    alone(pc, FILES, "two hours without")
    pc.ticks(FILES)
    assert pc.reached(FILES) == "ten hours" and pc.own(FILES) == "two hours without"
    assert pc.sync() == "1 file(s) synced"
    assert pc.own(FILES) == "ten hours" and disk_has(pc, "two hours without")


def test_what_a_mod_came_with_is_kept_once():
    pc = Pc()
    pc.own(FILES, "as it was installed")
    pc.ticks(FILES)
    for hour in ("one hour", "two hours"):
        pc.reach(FILES, hour)
        assert pc.sync() == "1 file(s) synced" and pc.own(FILES) == hour
    assert pc.ours("save.dat.%s.mo_first" % FILES) == "as it was installed"
    assert not [name for name in pc.here if "mo_older" in name], "it is there twice"
    assert not [path for path in pc.disk if path.endswith(".before_mo")], "nothing but its save is written into the mod"


@pytest.mark.parametrize("dat", [None, "fresh"])
@pytest.mark.parametrize("version", ["1.0", "2.0"])
@pytest.mark.parametrize("synced", [False, True])
def test_a_mod_that_is_installed_anew_goes_on(dat, version, synced):
    """The folder is replaced by a new one, which has no save or one that nobody has played. That is not somebody's progress."""
    pc = with_saves()
    if dat is not None:
        pc.own(FILES, dat)
    pc.ticks(FILES)
    pc.reach(FILES, "ten hours")
    pc.plays("hd", shortcuts=1)
    if synced:
        assert pc.sync() == "2 file(s) synced"
    pc.ticks()
    pc.install(FILES, version, **{"savegame_sav": game("hd as installed" if version == "1.0" else "hd 2.0")},
               **({"save_dat": dat if version == "1.0" else "fresh 2.0"} if dat is not None else {}))
    pc.start()
    pc.ticks(FILES)
    assert pc.reached(FILES) == "ten hours" and pc.memory == game("hd", shortcuts=1)


def test_a_mod_that_is_installed_anew_and_was_played_before_us():
    """What was in its folder first is the player's own then. So nobody knows the one that comes with it now, but its text is gone."""
    pc = Pc()
    alone(pc, FILES, "an hour alone", game("hd alone", shortcuts=1))
    pc.ticks(FILES)
    pc.reach(FILES, "ten hours")
    pc.plays("hd", shortcuts=2)
    assert pc.sync() == "2 file(s) synced"
    pc.ticks()
    pc.install(FILES, "1.0", savegame_sav=game("hd as installed"))
    pc.ticks(FILES)
    assert pc.reached(FILES) == "ten hours" and pc.memory == game("hd", shortcuts=2)


@pytest.mark.parametrize("way", ["comes here", "goes into the mod"])
def test_what_is_written_over_is_kept_five_times(way):
    """The newest first."""
    pc = Pc()
    pc.ticks(SCRIPT)
    for n in range(8):
        pc.reach(SCRIPT, "here %d" % n)
        if way == "comes here":
            pc.sync()
        alone(pc, SCRIPT, "alone %d" % n)
        if way == "comes here":
            pc.start()
        else:
            assert pc.sync() == "1 file(s) synced"
        now, before = ("alone %d", "here %d") if way == "comes here" else ("here %d", "alone %d")
        assert pc.reached(SCRIPT) == pc.own(SCRIPT) == now % n
        kept = [pc.ours("save.dat.%s.mo_older%s" % (SCRIPT, k)) for k in ("", 2, 3, 4, 5)]
        assert kept == [before % k if k >= 0 else None for k in range(n, n - 5, -1)]


@pytest.mark.parametrize("many, which", [(2, "mo_older"), (5, "mo_older"), (5, "mo_older3"), (5, "mo_older5")])
def test_one_of_those_is_in_use_and_it_is_tried_again_and_again(many, which):
    """Four times a second. Only the oldest makes room for the new one, and only once."""
    pc = with_saves(FILES)
    for n in range(many):
        pc.sync()
        alone(pc, FILES, "alone %d" % n)
        pc.reach(FILES, "here %d" % n)
        pc.menu()
        pc.sync()                       # (what was reached alone makes room, and is kept)
    pc.ticks()
    alone(pc, FILES, "alone at last")
    pc.menu()
    pc.lock(PLACE + "save.dat.%s.%s" % (FILES, which), "name")
    pc.tick(FILES)
    pc.frames(40, 100)

    def older():
        kept = [pc.ours("save.dat.%s.mo_older%s" % (FILES, n)) for n in ("", 2, 3, 4, 5)]
        return [text for text in kept if text is not None]

    before = ["alone %d" % n for n in reversed(range(many))][:4]
    assert older()[:4] == before
    pc.unlock()
    pc.menu()
    assert pc.ours("save.dat.%s.mo_kept" % FILES) == "alone at last"
    assert older() == ["here %d" % (many - 1)] + before


def test_an_empty_text_is_nobodys_progress():
    """A mod may write one before anything is reached in it. But if it had something that both knew of, it has been thrown away."""
    pc = Pc()
    pc.ticks(SCRIPT)
    pc.reach(SCRIPT, "")
    pc.ticks()
    alone(pc, SCRIPT, "ten hours alone")
    pc.ticks(SCRIPT)
    assert pc.reached(SCRIPT) == "ten hours alone"
    pc.reach(SCRIPT, "")
    pc.start()
    assert pc.given(SCRIPT) == "" and pc.own(SCRIPT) == "ten hours alone"


def test_a_new_version_over_the_old_one():
    """Its archive has no save, so the player's stays in the folder. The time without us goes on counting after that."""
    pc = Pc()
    pc.ticks(FILES)
    pc.reach(FILES, "ten hours")
    assert pc.sync() == "1 file(s) synced"
    pc.own(FILES, mod_text(FILES, version="2.0"), file="main.lua")
    pc.start()
    assert pc.reached(FILES) == "ten hours"
    pc.ticks()
    alone(pc, FILES, "twenty hours")
    pc.ticks(FILES)
    assert pc.reached(FILES) == "twenty hours"


def test_a_new_version_that_was_played_without_us_before_it_came_here():
    """Nobody can tell its save from one that came with it. Beginning with that would be the worse mistake, so what was reached here goes on. The
    other one stays where it is, and SYNC SAVE DATA keeps it."""
    pc = Pc()
    pc.ticks(FILES)
    pc.reach(FILES, "ten hours")
    assert pc.sync() == "1 file(s) synced"
    pc.ticks()
    pc.own(FILES, mod_text(FILES, version="2.0"), file="main.lua")
    alone(pc, FILES, "twelve hours")
    pc.ticks(FILES)
    assert pc.reached(FILES) == "ten hours" and pc.own(FILES) == "twelve hours"
    assert any("another version" in line for line in pc.said), "and nothing says so"
    assert pc.sync() == "1 file(s) synced"
    assert pc.own(FILES) == "ten hours" and disk_has(pc, "twelve hours")
    pc.start()
    assert not any("another version" in line for line in pc.said)


def test_the_same_mod_was_played_without_us_while_it_kept_its_tick():
    """They switched Modded Online off in between. The mod's text is read at the start, and `savegame.sav` before any script. So the
    game asks for one more start, and what it has read is not written over what they reached."""
    pc = with_saves(FILES)
    pc.reach(FILES, "ten hours")
    pc.plays("hd", shortcuts=1)
    assert pc.sync() == "2 file(s) synced"
    alone(pc, FILES, "twenty hours", game("hd alone", shortcuts=2))
    pc.start()
    assert pc.reached(FILES) == "twenty hours" and pc.memory == game("hd", shortcuts=1) and pc.restarts == 1
    pc.close()
    assert pc.reached(FILES) == "twenty hours" and pc.memory == game("hd alone", shortcuts=2) and pc.restarts == 0
    pc.plays("hd goes on", shortcuts=2)
    pc.close()
    assert pc.memory == game("hd goes on", shortcuts=2) and pc.restarts == 0
    assert pc.own(FILES, file=SAV) == game("hd alone", shortcuts=2)


@pytest.mark.parametrize("closed", ["in the main menu", "wherever they were"])
def test_they_play_on_without_that_start(closed):
    """The hours without us are not lost to that. The mod's text goes on from them at once. What the game writes into the older
    `savegame.sav` meanwhile is kept, but the next start has the newer one."""
    pc = with_saves(FILES)
    pc.reach(FILES, "ten hours")
    pc.plays("hd", shortcuts=1)
    assert pc.sync() == "2 file(s) synced"
    alone(pc, FILES, "twenty hours", game("hd alone", shortcuts=2))
    pc.start()
    for n in range(2):
        pc.menu()
        assert pc.ours(SAV) == game("hd alone", shortcuts=2), "closed now, the next start would read the older one"
        pc.plays("hd plays on %d" % n, shortcuts=1)
        assert pc.ours(SAV) == game("hd plays on %d" % n, shortcuts=1), "the game would write the older one over the newer one"
        pc.reach(FILES, "twenty-one hours")
    if closed == "in the main menu":
        pc.menu()
    pc.start()
    if closed != "in the main menu":
        assert pc.restarts == 1 and pc.reached(FILES) == "twenty-one hours"
        pc.close()
    assert pc.reached(FILES) == "twenty-one hours" and pc.memory == game("hd alone", shortcuts=2) and pc.restarts == 0
    assert pc.ours("savegame.sav.%s (older).mo_kept" % FILES) == game("hd plays on 1", shortcuts=1)
    assert pc.own(FILES) == "twenty hours" and pc.own(FILES, file=SAV) == game("hd alone", shortcuts=2)


def test_they_go_back_to_the_mod_itself_instead_of_that_start():
    """They close the game as it asks for it, and play the mod without us once more. That counts as well."""
    pc = with_saves(FILES)
    pc.reach(FILES, "ten hours")
    pc.plays("hd", shortcuts=1)
    assert pc.sync() == "2 file(s) synced"
    for n, hours in enumerate(("twenty hours", "thirty hours", "forty hours")):
        alone(pc, FILES, hours, game("hd alone", shortcuts=n))
        pc.close()
        assert pc.reached(FILES) == hours and pc.restarts == 1
    pc.close()
    assert pc.reached(FILES) == "forty hours" and pc.memory == game("hd alone", shortcuts=2) and pc.restarts == 0


def test_the_two_files_of_a_mod_come_at_one_moment():
    """Another mod has the place, so the game does not read this one's `savegame.sav`. It still belongs to the text."""
    pc = with_saves(FILES, OTHER, keeps=(FILES, OTHER))
    pc.own(OTHER, "ten hours alone")
    pc.own(OTHER, game("the other's", shortcuts=1), file=SAV)
    pc.start()
    assert pc.reached(OTHER) == "ten hours alone" and pc.memory == game("hd as installed")
    alone(pc, OTHER, "twenty hours", game("the other's later", shortcuts=2))
    pc.start()
    pc.reach(OTHER, "twenty-one hours")
    alone(pc, OTHER, "thirty hours", game("the other's later still", shortcuts=3))
    pc.ticks(OTHER)
    assert pc.reached(OTHER) == "twenty-one hours" and pc.memory == game("the other's later", shortcuts=2)


def test_a_mod_that_writes_its_own_file_by_itself():
    """It has never asked to be called for that. The button does not write an older copy over it."""
    pc = with_saves(keeps=(SCRIPT,))
    pc.own(FILES, "by itself 1")
    pc.ticks(FILES)
    pc.own(FILES, "by itself 2")
    pc.plays("hd", shortcuts=1)
    assert pc.sync() == "1 file(s) synced"
    assert pc.own(FILES) == "by itself 2" and pc.own(FILES, file=SAV) == game("hd", shortcuts=1)


def test_the_button_writes_only_into_the_mod_whose_it_is():
    """Until dev132 every ticked mod got the same file."""
    pc = Pc(keeps=(FILES,))
    pc.own(SCRIPT, "the script's own")
    pc.ticks(FILES, SCRIPT)
    pc.reach(FILES, "ten hours")
    assert pc.sync() == "1 file(s) synced"
    assert pc.own(FILES) == "ten hours" and pc.own(SCRIPT) == "the script's own"


def test_the_button_does_not_write_over_hours_that_could_not_come_here():
    """The mod was played without us, and the disk was full as it came back. So what is here is older than what the mod has."""
    pc = Pc()
    pc.ticks(SCRIPT)
    pc.reach(SCRIPT, "ten hours")
    assert pc.sync() == "1 file(s) synced"
    pc.ticks()
    alone(pc, SCRIPT, "twenty hours")
    pc.tick(SCRIPT)
    pc.menu()
    pc.full()
    pc.start()
    assert pc.reached(SCRIPT) == "ten hours"
    pc.unlock()
    assert pc.sync() == "nothing to sync" and pc.own(SCRIPT) == "twenty hours"
    pc.start()
    assert pc.reached(SCRIPT) == "twenty hours"


def test_only_one_of_the_two_files_got_into_the_mod():
    """It was played here and without us: here the game's own save got on, and there the text. The button writes the first, and something has the second
    open. So the mod has one of each now. That is not newer than what is here."""
    pc = with_saves(FILES)
    pc.reach(FILES, "ten hours")
    pc.plays("hd", shortcuts=1)
    assert pc.sync() == "2 file(s) synced"
    pc.plays("hd gets on", shortcuts=2)
    alone(pc, FILES, "twenty hours")
    pc.start()
    pc.lock("Mods/Packs/%s/save.dat" % FILES)
    assert pc.sync() == "1 mod(s) could not be synced"
    assert pc.own(FILES, file=SAV) == game("hd gets on", shortcuts=2)
    pc.unlock()
    for _ in range(2):
        pc.close()
        assert pc.reached(FILES) == "ten hours" and pc.memory == game("hd gets on", shortcuts=2)
    assert pc.sync() == "2 file(s) synced"
    assert pc.own(FILES) == "ten hours" and disk_has(pc, "twenty hours")


def test_a_mod_that_has_only_a_save_of_the_games():
    """After the button the time without us counts for it as well."""
    pc = with_saves(FILES, keeps=(SCRIPT,))
    pc.plays("hd", shortcuts=1)
    assert pc.sync() == "1 file(s) synced" and pc.own(FILES, file=SAV) == game("hd", shortcuts=1)
    pc.ticks()
    alone(pc, FILES, sav=game("hd alone", shortcuts=2))
    pc.start()
    pc.ticks(FILES)
    assert pc.memory == game("hd alone", shortcuts=2)


def test_the_button_right_after_a_full_disk():
    """What the mod wrote last is still waiting for room. It is written first, or the mod would get the one before."""
    pc = Pc()
    pc.ticks(SCRIPT)
    pc.reach(SCRIPT, "ten hours")
    pc.full()
    pc.reach(SCRIPT, "eleven hours")
    pc.unlock()
    assert pc.sync() == "1 file(s) synced" and pc.own(SCRIPT) == "eleven hours"


def test_the_automatic_one_between_a_tick_and_the_restart():
    """The last mod still runs. Until dev132 the main menu copied its save into the one that had just been ticked."""
    pc = Pc()
    pc.rt.execute("autoSync = true")
    pc.own(FILES, game("fresh"), file=SAV)
    pc.own(MORE, "more's own")
    pc.own(MORE, game("more's engine save"), file=SAV)
    pc.ticks(FILES)
    pc.reach(FILES, "ten hours")
    pc.plays("hd", shortcuts=1)
    pc.tick(FILES, False)
    pc.tick(MORE)
    pc.menu()
    assert pc.own(FILES) == "ten hours" and pc.own(FILES, file=SAV) == game("hd", shortcuts=1), "it did not run at all"
    assert pc.own(MORE) == "more's own" and pc.own(MORE, file=SAV) == game("more's engine save")


# ----------------------------------------------------------------------- several mods


def test_each_of_several_mods_has_its_own():
    """Until dev132 there was one file for all of them, so each got what the last one had written."""
    mods = (FILES, SCRIPT, OTHER, COMMA)
    pc = Pc(installed=mods, keeps=mods)
    pc.own(OTHER, "the other's own")
    pc.ticks(*mods)
    assert [pc.reached(name) for name in mods] == ["a new game", "a new game", "the other's own", "a new game"]
    for name in mods:
        pc.reach(name, "ten hours of " + name)
    pc.ticks(SCRIPT, COMMA)
    pc.reach(COMMA, "eleven hours")
    pc.ticks(*mods)
    assert [pc.reached(name) for name in mods] == ["ten hours of hdmod", "ten hours of randomizer", "ten hours of a second script",
                                                   "eleven hours"]
    assert pc.sync() == "4 file(s) synced"
    assert [pc.own(name) for name in mods] == [pc.reached(name) for name in mods]


def test_two_with_a_save_of_the_games_the_one_with_files_of_its_own_has_the_place():
    pc = with_saves()
    pc.own(SCRIPT, game("the script's"), file=SAV)
    pc.ticks(SCRIPT)
    assert pc.memory == game("the script's")
    pc.plays("the script's gets on")
    pc.ticks(SCRIPT, FILES)
    assert pc.memory == game("hd as installed")
    pc.ticks(SCRIPT)
    assert pc.memory == game("the script's gets on")


@pytest.mark.parametrize("one, two", [(SCRIPT, OTHER), (OTHER, SCRIPT)])
def test_of_two_that_are_alike_the_one_that_has_the_place_keeps_it(one, two):
    pc = Pc()
    for name in (one, two):
        pc.own(name, game("the save of " + name), file=SAV)
    pc.ticks(one)
    pc.plays("further on")
    pc.ticks(one, two)
    assert pc.memory == game("further on") and pc.restarts == 0
    pc.start()
    assert pc.memory == game("further on") and pc.restarts == 0


# ------------------------------------------------------------ after an older version


def older(ticked=(FILES,), keeps=(FILES, SCRIPT), **files):
    """What a version before dev133 leaves: one of each file for all mods, with nobody's name to it."""
    pc = Pc(keeps=keeps)
    pc.put(SAV, game("the player", shortcuts=3))
    pc.own(FILES, game("hd as installed"), file=SAV)
    pc.ticks(*ticked)
    for path in pc.here:
        pc.put(PLACE + path, None)
    for name, what in files.items():
        pc.put(PLACE + name.replace("__", ".mo_").replace("_dat", ".dat").replace("_sav", ".sav"), what)
    return pc


@pytest.mark.parametrize("ticked", [(FILES,), (SCRIPT,), (FILES, OTHER), (OTHER, SCRIPT)])
def test_the_first_start_after_the_update_keeps_it(ticked):
    mine = next(name for name in ticked if name != OTHER)
    pc = older(ticked, save_dat="ten hours", **({"savegame_sav": game("hd", shortcuts=1)} if mine == FILES else {}))
    pc.start()
    assert pc.reached(mine) == "ten hours" and pc.restarts == 0
    assert pc.memory == (game("hd", shortcuts=1) if mine == FILES else game("the player", shortcuts=3))
    assert not [name for name in pc.here if "unknown" in name], "only one keeps a text, so there is nothing to guess"
    pc.ticks(MORE)
    pc.ticks(*ticked)
    assert pc.reached(mine) == "ten hours" and pc.restarts == 0
    assert pc.memory == (game("hd", shortcuts=1) if mine == FILES else game("the player", shortcuts=3))


@pytest.mark.parametrize("ticked", [(FILES, SCRIPT), (SCRIPT, FILES), (FILES, SCRIPT, OTHER)])
@pytest.mark.parametrize("room", [False, True])
def test_the_one_text_of_two_mods_is_that_of_the_last_one(ticked, room):
    """Every ticked mod was given the same file, and wrote it, one after the other. So what is in it is what the last one wrote. The engine may
    have had them in another order all the same, so it is kept for the player as well."""
    pc = older(ticked)
    last = [name for name in pc.hosted if name != OTHER][-1]
    pc.put(PLACE + ("save.dat.mo_mine" if room else "save.dat"), "ten hours in " + last)
    if room:
        pc.put(PLACE + "save.dat", "the host's")
    pc.start()
    assert pc.reached(last) == "ten hours in " + last
    assert [pc.reached(name) for name in (FILES, SCRIPT) if name != last] == ["a new game"]
    pc.reach(last, "a day in " + last)
    assert pc.ours("save.dat.unknown.mo_older") == "ten hours in " + last


@pytest.mark.parametrize("synced", [False, True])
def test_the_mods_own_that_an_older_version_began_with_does_not_come_back(synced):
    pc = older(save_dat="ten hours")
    pc.own(FILES, "ten hours" if synced else "as it was installed")
    pc.start()
    assert pc.reached(FILES) == "ten hours"
    pc.close()
    assert pc.reached(FILES) == "ten hours"
    if synced:
        alone(pc, FILES, "twenty hours")
        pc.start()
        assert pc.reached(FILES) == "twenty hours"


def test_a_tick_that_waited_through_the_update():
    """It was taken away during a run and the game closed before the run was over. The next start makes the change."""
    pc = older(save_dat="ten hours", savegame_sav=game("hd", shortcuts=1))
    pc.rt.execute("options[PackSetup.optionKey('%s')] = false; options[PackSetup.optionKey('%s')] = true" % (FILES, SCRIPT))
    pc.start()
    pc.close()
    assert pc.reached(SCRIPT) == "a new game" and pc.memory == game("the player", shortcuts=3)
    pc.ticks(FILES)
    assert pc.reached(FILES) == "ten hours" and pc.memory == game("hd", shortcuts=1)


@pytest.mark.parametrize("before, after, whose", [
    ((FILES, SCRIPT), (FILES, SCRIPT), [SCRIPT]),               # nothing has waited
    ((FILES, SCRIPT), (FILES, SCRIPT, OTHER), [SCRIPT]),
    ((FILES, SCRIPT), (SCRIPT,), [SCRIPT]),
    ((FILES, SCRIPT), (FILES,), [FILES, SCRIPT]),               # nobody can ask the second one any more if it keeps a text
    ((FILES, SCRIPT), (), [FILES, SCRIPT]),
    ((OTHER, SCRIPT, FILES), (FILES,), [FILES, SCRIPT]),        # (it is asked by the order in which they run)
    ((OTHER, FILES), (FILES,), [FILES]),
    ((FILES,), (SCRIPT,), [FILES]),
])
def test_the_one_text_of_two_mods_and_a_tick_that_waited_through_the_update(before, after, whose):
    """The change is made as that start begins, and no mod runs by then. The text went to the one with files of its own, whoever had written it."""
    pc = older(before, keeps=(FILES, SCRIPT, MORE), save_dat="ten hours in one of them")
    for name in {*before, *after}:
        pc.rt.eval("function(name, on) options[PackSetup.optionKey(name)] = on end")(name, name in after)
    pc.start()
    assert sorted(name for name in (FILES, SCRIPT, OTHER) if pc.ours("save.dat.%s.mo_kept" % name) == "ten hours in one of them") == sorted(whose)
    assert pc.ours("save.dat") is None
    copy = pc.ours("save.dat.unknown.mo_older")
    assert copy == ("ten hours in one of them" if len(before) > 1 else None), "for the player, wherever that is a guess"
    pc.close()
    pc.ticks(*before)
    assert [name for name in before if pc.reached(name) == "ten hours in one of them"] == [name for name in before if name in whose]


def test_a_folder_of_the_setup_is_missing_at_the_update():
    """No tick has waited, and still everything is made anew before any mod runs."""
    pc = older((FILES, SCRIPT), keeps=(FILES, SCRIPT, MORE), save_dat="ten hours in randomizer")
    ours = PLACE.rstrip("/")
    of_setup = [d for d in map(str, pc.rt.eval("dirs").keys()) if d.startswith(ours + "/") and d.count("/") == ours.count("/") + 1
                and not d.endswith("/src")]
    assert of_setup
    for d in of_setup:
        pc.rt.eval("""function(d)
            dirs[d] = nil
            for path in pairs(files) do if path:sub(1, #d + 1) == d .. "/" then files[path] = nil end end
        end""")(d)
    pc.start()
    pc.start()
    assert pc.reached(SCRIPT) == "ten hours in randomizer" and pc.reached(FILES) == "a new game"


@pytest.mark.parametrize("own_dat", [None, "an hour"])
def test_the_update_and_what_the_button_of_the_older_version_has_put_into_the_mod(own_dat):
    """The one text is the script's. The other mod has none here then, and goes on from the one in its folder. Its `savegame.sav` here is the
    newer one all the same."""
    pc = older((FILES, SCRIPT), save_dat="ten hours in randomizer", savegame_sav=game("hd, ten hours", shortcuts=9))
    if own_dat is not None:
        pc.own(FILES, own_dat)
        pc.own(FILES, game("hd, an hour", shortcuts=1), file=SAV)
    pc.start()
    pc.close()
    assert pc.reached(SCRIPT) == "ten hours in randomizer" and pc.reached(FILES) == (own_dat or "a new game")
    assert pc.memory == game("hd, ten hours", shortcuts=9) and pc.restarts == 0


@pytest.mark.parametrize("after", range(0, 12))
@pytest.mark.parametrize("still", [False, True])
def test_a_file_that_nobody_may_rename_and_the_game_is_killed(after, still):
    """Something has it open. It can be written, and is empty while that happens. `still`: it has it open at the next start, too."""
    pc = Pc()
    pc.ticks(SCRIPT)
    pc.reach(SCRIPT, "ten hours")
    pc.close()
    kept = PLACE + "save.dat.%s.mo_kept" % SCRIPT
    pc.lock(kept, "name")
    pc.stop(after)
    pc.go("LEVEL")
    pc.rt.eval("function(name, what) reached[name] = what end")(SCRIPT, "eleven hours")
    pc.go("TRANSITION")
    pc.start(killed=True)
    if still:
        assert pc.reached(SCRIPT) in ("ten hours", "eleven hours"), pc.disk
    pc.unlock()
    pc.start()
    assert pc.reached(SCRIPT) in ("ten hours", "eleven hours"), pc.disk
    assert not [name for name in pc.here if name.endswith((".mo_all", ".mo_old"))], "(a `mo_new` is written over the next time)"


def test_what_an_older_version_left_with_nothing_ticked_goes_to_nobody():
    pc = older((), save_dat="of some mod", savegame_sav=game("of some mod"))
    pc.start()
    pc.close()
    assert pc.memory == game("the player", shortcuts=3)
    assert pc.ours("save.dat") is None and pc.ours(SAV) is None
    assert pc.ours("save.dat.unknown.mo_kept") == "of some mod" and pc.ours("savegame.sav.unknown.mo_kept") == game("of some mod")
    pc.ticks(FILES)
    assert pc.reached(FILES) == "a new game" and pc.memory == game("hd as installed")


@pytest.mark.parametrize("stopped", [None, *range(0, 26)])
def test_an_older_version_was_closed_in_somebodys_room(stopped):
    """The host's files are in the place then, and the player's own beside them. The host's are nobody's progress here. And the
    game may be killed at any moment of that first start."""
    pc = older(save_dat="the host's", savegame_sav=game("the host's", shortcuts=9), save_dat__mine="ten hours",
               savegame_sav__mine=game("hd", shortcuts=1), mo_own_fields_txt=None)
    pc.put(PLACE + "mo_own_fields.txt", "characters=1\nshortcuts=1")
    pc.start(stop=stopped)
    if stopped is None:
        assert pc.reached(FILES) == "ten hours" and pc.restarts == 1
        assert pc.value("shortcuts") == 1, "a floor would be built with the host's"
        for _ in range(2):
            pc.plays("on the host's")     # it goes on with what it has read, and that is thrown away
            pc.menu()
        pc.close()
    else:
        pc.start()
        pc.close()
    assert pc.reached(FILES) == "ten hours" and pc.memory == game("hd", shortcuts=1) and pc.restarts == 0
    assert pc.file(SAV) == game("the player", shortcuts=3), "the game has written the host's over the player's own"
    assert not [name for name in pc.here if "mine" in name or "absent" in name or "own" in name or name == "save.dat"], pc.here


def test_an_older_version_was_closed_in_a_room_and_there_was_nothing_before():
    pc = older(save_dat="the host's", savegame_sav=game("the host's", shortcuts=9), save_dat__absent="", savegame_sav__absent="",
               save_dat__mine="the host's, of another room", savegame_sav__mine=game("the host's, of another room"))
    pc.start()
    assert pc.reached(FILES) == "a new game" and pc.restarts == 1
    pc.close()
    assert pc.memory == game("hd as installed") and pc.restarts == 0
    assert not disk_has(pc, "the host's"), pc.disk


def test_what_the_mod_came_with_is_put_back_over_a_synced_one():
    """By unpacking it once more, or by hand. Versions before dev133 kept it in the mod's folder, and it is no progress."""
    pc = older(save_dat="ten hours", savegame_sav=game("hd", shortcuts=1))
    alone(pc, FILES, "ten hours", game("hd", shortcuts=1))
    pc.own(FILES, game("hd as installed"), file=SAV + ".before_mo")
    pc.start()
    pc.ticks()
    alone(pc, FILES, sav=game("hd as installed"))
    pc.ticks(FILES)
    assert pc.reached(FILES) == "ten hours" and pc.memory == game("hd", shortcuts=1)


@pytest.mark.parametrize("mine", [FILES, SCRIPT])
def test_a_death_on_a_hosts_unlocks_in_an_older_version(mine):
    """The game wrote them into the player's save. If it was closed in that room, a file still says what the player's were. They are
    back at once, and stay so for as long as the game has not written its save itself. Nothing says whether the player has played alone since. So what is
    more than they had stays."""
    has = game("saved in a room", shortcuts=1, characters=0b1001, wins_normal=5)
    pc = older((mine,), save_dat="ten hours", **({"savegame_sav": has} if mine == FILES else {}))
    if mine == SCRIPT:
        pc.put(SAV, has)
    pc.put(PLACE + "mo_own_fields.txt", "characters=7\nshortcuts=3\nwins_normal=2")
    for _ in range(3):
        pc.start()
        assert pc.memory == game("saved in a room", shortcuts=3, characters=0b1111, wins_normal=5)
    pc.plays("further on")
    pc.start()
    assert pc.memory == game("further on", shortcuts=3, characters=0b1111, wins_normal=5)
    assert not [name for name in pc.here if "fields" in name], pc.here


@pytest.mark.parametrize("mine", [FILES, SCRIPT])
def test_weeks_alone_after_a_room_of_an_older_version(mine):
    """It was closed in that room, and the player got on without us. Every version before dev133 put them back to where they were on that evening."""
    has = game("alone for weeks", shortcuts=10, characters=255, wins_normal=5)
    pc = older((mine,), save_dat="ten hours", **({"savegame_sav": has} if mine == FILES else {}))
    if mine == SCRIPT:
        pc.put(SAV, has)
    pc.put(PLACE + "mo_own_fields.txt", "characters=7\nshortcuts=3\nwins_normal=2")
    for _ in range(2):
        pc.start()
        assert pc.memory == has
    assert not [name for name in pc.here if "fields" in name], pc.here


@pytest.mark.parametrize("name", ["save.dat", "save.dat.mo_mine", SAV, SAV + ".mo_mine"])
@pytest.mark.parametrize("how", ["all", "write", "name"])
@pytest.mark.parametrize("until", ["the main menu", "the next start"])
def test_a_file_of_the_older_version_is_in_use_at_that_start(name, how, until):
    """Nothing is written before it is known what the mod should have. It gets it as soon as the file is free."""
    pc = older(save_dat="the host's", savegame_sav=game("the host's", shortcuts=9), save_dat__mine="ten hours",
               savegame_sav__mine=game("hd", shortcuts=1))
    pc.lock(PLACE + name, how)
    pc.start()
    if until == "the main menu":
        pc.unlock()
        pc.menu()
        assert pc.reached(FILES) == "ten hours", "it is there, and the mod does not have it"
        pc.start()
    else:
        pc.menu()
        pc.plays("on the host's")
        pc.unlock()
        pc.start()
        pc.close()
    assert pc.reached(FILES) == "ten hours" and pc.memory == game("hd", shortcuts=1) and pc.restarts == 0
    assert not disk_has(pc, "the host's"), pc.disk


# ------------------------------------------------------------ files that are in use, and a full disk


def ten_hours():
    """Two mods have something reached in them, and the first one runs."""
    pc = with_saves()
    pc.own(MORE, game("more as installed"), file=SAV)
    pc.ticks(MORE)
    pc.reach(MORE, "an hour")
    pc.plays("more", shortcuts=2)
    pc.ticks(FILES)
    pc.reach(FILES, "ten hours")
    pc.plays("hd", shortcuts=1)
    return pc


def everything_is_there(pc, files="ten hours", hd=game("hd", shortcuts=1), more="an hour", sav=game("more", shortcuts=2),
                        player=game("the player", shortcuts=3, characters=255)):
    """Each in turn has what it had, and the player's own save is as it was."""
    for name, text, memory in ((FILES, files, hd), (MORE, more, sav), (None, None, player), (FILES, files, hd)):
        pc.ticks(*([name] if name else []))
        if name is not None:
            assert pc.reached(name) == text, (name, pc.reached(name), pc.disk)
        assert pc.memory == memory, (name, pc.memory, pc.disk)
        assert pc.restarts == 0
    assert pc.file(SAV) == player


@pytest.mark.parametrize("how", ["all", "write", "name"])
@pytest.mark.parametrize("which", [
    SAV, "savegame.sav.mo_of", "savegame.sav.%s.mo_kept" % MORE, "savegame.sav.%s.mo_kept" % FILES, "savegame.sav.%s.mo_synced" % MORE,
    "save.dat.%s.mo_kept" % MORE, "save.dat.%s.mo_kept" % FILES, "save.dat.%s.mo_synced" % MORE, "save.dat.%s.mo_played" % MORE])
@pytest.mark.parametrize("when", ["the tick", "the start"])
def test_a_file_that_something_else_has_open(which, how, when):
    """A virus scanner, say. Until dev132 that was taken for a file that is not there."""
    pc = ten_hours()
    if when == "the tick":
        pc.lock(PLACE + which, how)
    pc.tick(FILES, False)
    pc.tick(MORE)
    pc.menu()
    pc.lock(PLACE + which, how)
    pc.start()
    pc.go("MENU")
    pc.go("CAMP")          # everybody writes with that
    pc.unlock()
    pc.go("MENU")
    pc.close()
    assert pc.reached(MORE) == "an hour" and pc.memory == game("more", shortcuts=2)
    everything_is_there(pc)


def test_a_text_that_cannot_be_read_is_given_to_the_mod_as_soon_as_it_can():
    """The mod has begun anew meanwhile. That is written nowhere."""
    pc = Pc()
    pc.ticks(SCRIPT)
    pc.reach(SCRIPT, "ten hours")
    pc.lock(PLACE + "save.dat.%s.mo_kept" % SCRIPT)
    pc.start()
    assert pc.reached(SCRIPT) == "a new game"
    pc.reach(SCRIPT, "an hour of a new game")
    assert pc.sync() == "1 mod(s) could not be synced"
    pc.unlock()
    pc.frames(20)
    assert pc.reached(SCRIPT) == "an hour of a new game", "not in the middle of a run"
    pc.go("DEATH")
    pc.menu()
    assert pc.reached(SCRIPT) == "ten hours"
    pc.start()
    assert pc.reached(SCRIPT) == "ten hours"


def test_the_mods_own_cannot_be_read_at_its_first_start_here():
    pc = Pc()
    pc.own(SCRIPT, "ten hours alone")
    pc.tick(SCRIPT)
    pc.menu()
    pc.lock("Mods/Packs/%s/save.dat" % SCRIPT)
    pc.start()
    assert pc.reached(SCRIPT) == "a new game"
    pc.go("MENU")
    pc.unlock()
    pc.frames(12, 100)
    assert pc.reached(SCRIPT) == "ten hours alone"


def hours_alone(name=FILES):
    """The two were the same, and then the mod was played without us."""
    pc = with_saves(name)
    pc.reach(name, "ten hours")
    pc.plays("hd", shortcuts=1)
    pc.menu()
    assert pc.sync() == "%d file(s) synced" % (2 if name == FILES else 1)
    alone(pc, name, "twenty hours", game("hd alone", shortcuts=2) if name == FILES else None)
    return pc


#: What that is decided by, besides what a mod has here.
OWN_ONES = ["Mods/Packs/%s/save.dat", "Mods/Packs/%s/savegame.sav", PLACE + "save.dat.%s.mo_synced", PLACE + "savegame.sav.%s.mo_synced",
            PLACE + "save.dat.%s.mo_first", PLACE + "savegame.sav.%s.mo_first"]


@pytest.mark.parametrize("path", OWN_ONES)
@pytest.mark.parametrize("until", ["the title", "the main menu", "a minute of play"])
def test_after_hours_alone_a_file_is_in_use_at_the_start(path, until):
    """It is looked at again. Once something is played here, that goes on."""
    pc = hours_alone()
    there = pc.file(path % FILES) is not None
    pc.lock(path % FILES)
    pc.start()
    assert pc.reached(FILES) == ("ten hours" if there else "twenty hours")
    if until == "the main menu":
        pc.menu()
    elif until == "a minute of play":
        pc.reach(FILES, pc.reached(FILES) + " and a minute")
    pc.unlock()
    pc.menu()
    if until == "a minute of play" and there:
        assert pc.reached(FILES) == "ten hours and a minute"
        pc.close()
        assert pc.reached(FILES) == "ten hours and a minute" and pc.memory == game("hd", shortcuts=1) and pc.restarts == 0
        assert pc.own(FILES) == "twenty hours", "and it is written over"
        return
    assert pc.reached(FILES).startswith("twenty hours"), "it is there, and the mod does not have it"
    assert pc.restarts == 1, "the game has read the other one, and nobody says so"
    pc.close()
    assert pc.reached(FILES).startswith("twenty hours") and pc.memory == game("hd alone", shortcuts=2) and pc.restarts == 0


@pytest.mark.parametrize("path", OWN_ONES + ["Mods/Packs/%s/main.lua"])
def test_after_hours_alone_a_file_is_in_use_as_the_mod_is_ticked(path):
    """It is taken as soon as that is possible, so that the next start has the right one and needs no other."""
    pc = with_saves(FILES)
    pc.reach(FILES, "ten hours")
    pc.plays("hd", shortcuts=1)
    pc.menu()
    pc.sync()
    pc.ticks()
    alone(pc, FILES, "twenty hours", game("hd alone", shortcuts=2))
    pc.start()
    pc.lock(path % FILES)
    pc.tick(FILES)
    pc.menu()
    pc.unlock()
    pc.menu()
    pc.start()
    assert pc.reached(FILES) == "twenty hours" and pc.memory == game("hd alone", shortcuts=2) and pc.restarts == 0


def test_the_mods_main_lua_is_in_use_as_the_two_become_the_same():
    """Which version of the mod that was is noted with it. With an unknown one it would be another version from then on, and hours alone would not count."""
    pc = with_saves(FILES)
    pc.reach(FILES, "ten hours")
    pc.menu()
    pc.lock("Mods/Packs/%s/main.lua" % FILES)
    assert pc.sync() == "1 mod(s) could not be synced"
    pc.unlock()
    assert pc.sync() == "2 file(s) synced"
    alone(pc, FILES, "twenty hours", game("hd alone", shortcuts=2))
    pc.close()
    assert pc.reached(FILES) == "twenty hours"


@pytest.mark.parametrize("both", [True, False])
def test_the_mods_main_lua_is_in_use_as_its_files_come_here(both):
    """It is noted later then, as soon as that is possible. Without the note nobody could tell that the mod was played by itself after that."""
    pc = with_saves()
    pc.own(FILES, "ten hours alone")
    pc.menu()
    pc.lock("Mods/Packs/%s/main.lua" % FILES)
    pc.tick(FILES)
    pc.menu()
    pc.unlock()
    pc.menu()
    alone(pc, FILES, "twenty hours" if both else None, game("hd alone", shortcuts=2))
    pc.start()
    pc.close()
    assert pc.reached(FILES) == ("twenty hours" if both else "ten hours alone") and pc.memory == game("hd alone", shortcuts=2)


def test_a_mod_that_has_the_right_text_already_is_not_loaded_again():
    """It may have more in its memory than that, and what is played goes by it."""
    pc = with_saves(FILES)
    pc.reach(FILES, "ten hours")
    pc.menu()
    pc.sync()
    pc.lock(PLACE + "save.dat.%s.mo_synced" % FILES)
    pc.start()
    pc.rt.execute("""loads = 0
        local plain = ModHost.reloadSaveData
        ModHost.reloadSaveData = function(...) loads = loads + 1 return plain(...) end""")
    pc.menu()
    pc.unlock()
    pc.menu()
    assert pc.rt.eval("loads") == 0 and pc.reached(FILES) == "ten hours"


def test_a_file_that_stays_in_use_is_looked_at_once_a_second():
    """All of the mod's files are read for that. And the log says once what it says."""
    pc = hours_alone()
    pc.install(FILES, "2.0", save_dat="as installed", savegame_sav=game("hd as installed"))
    pc.lock(PLACE + "savegame.sav.%s.mo_synced" % FILES)
    pc.start()
    pc.menu()
    pc.rt.execute("""looks = 0
        local plain = io.open
        io.open = function(path, ...)
            looks = looks + (norm(path) == "Mods/Packs/%s/save.dat" and 1 or 0)
            return plain(path, ...)
        end""" % FILES)
    pc.frames(100, 100)
    ten_seconds = pc.rt.eval("looks")
    pc.rt.execute("looks = 0; SaveShare.settle()")
    assert 0 < ten_seconds <= 11 * pc.rt.eval("looks")
    assert sum("is another version now" in line for line in pc.said) == 1
    assert pc.reached(FILES) == "ten hours"


@pytest.mark.parametrize("path", OWN_ONES[:1] + OWN_ONES[2:3])
def test_the_same_for_a_mod_with_a_text_only(path):
    pc = hours_alone(SCRIPT)
    pc.lock(path % SCRIPT)
    pc.start()
    assert pc.reached(SCRIPT) == "ten hours"
    pc.unlock()
    pc.menu()
    assert pc.reached(SCRIPT) == "twenty hours" and pc.restarts == 0
    pc.reach(SCRIPT, "a day")
    pc.close()
    assert pc.reached(SCRIPT) == "a day"


@pytest.mark.parametrize("path", OWN_ONES)
def test_a_mod_is_installed_anew_and_a_file_is_in_use_at_the_start(path):
    """What it came with is no progress. As long as nobody can say whether it is that, nothing is written over."""
    pc = with_saves()
    pc.own(FILES, "as installed")
    pc.ticks(FILES)
    pc.reach(FILES, "ten hours")
    pc.plays("hd", shortcuts=1)
    pc.menu()
    pc.sync()
    alone(pc, FILES, "as installed", game("hd as installed"))
    pc.lock(path % FILES)
    pc.start()
    assert pc.reached(FILES) == "ten hours"
    pc.unlock()
    for _ in range(2):
        pc.close()
        assert pc.reached(FILES) == "ten hours" and pc.memory == game("hd", shortcuts=1) and pc.restarts == 0


@pytest.mark.parametrize("name", ["save.dat", SAV])
@pytest.mark.parametrize("in_use", [False, True])
def test_the_same_with_what_an_older_version_has_kept_in_the_mods_folder(name, in_use):
    """That is the file as the mod came with it, too (`before_mo`)."""
    pc = with_saves()
    pc.own(FILES, "as installed")
    pc.ticks(FILES)
    pc.reach(FILES, "ten hours")
    pc.plays("hd", shortcuts=1)
    pc.menu()
    pc.sync()
    for one in ("save.dat", SAV):       # as it is after an update from there
        pc.put("Mods/Packs/%s/%s.before_mo" % (FILES, one), pc.ours("%s.%s.mo_first" % (one, FILES)))
        pc.put(PLACE + "%s.%s.mo_first" % (one, FILES), None)
    alone(pc, FILES, "as installed", game("hd as installed"))
    if in_use:
        pc.lock("Mods/Packs/%s/%s.before_mo" % (FILES, name))
    pc.start()
    assert pc.reached(FILES) == "ten hours"
    pc.unlock()
    pc.close()
    assert pc.reached(FILES) == "ten hours" and pc.memory == game("hd", shortcuts=1) and pc.restarts == 0


@pytest.mark.parametrize("path", OWN_ONES[:2])
@pytest.mark.parametrize("until", ["they are in the main menu", "the place is for the next start already"])
def test_the_mods_own_cannot_be_read_as_it_comes_here(path, until):
    """Both files, and the next start has them."""
    pc = with_saves()
    pc.own(FILES, "ten hours alone")
    pc.tick(FILES)
    pc.lock(path % FILES)
    pc.start()
    pc.go("MENU")
    if until == "the place is for the next start already":
        pc.frames(20, 100)
    pc.unlock()
    pc.menu()
    assert pc.reached(FILES) == "ten hours alone"
    pc.close()
    assert pc.reached(FILES) == "ten hours alone" and pc.memory == game("hd as installed") and pc.restarts == 0


def test_a_full_disk():
    """Nothing says that a file did not get there whole. So it is read again, and the old one goes only after that."""
    pc = ten_hours()
    for bytes_left in (0, 5, 40):
        pc.full(bytes_left)
        pc.reach(FILES, "eleven hours and a good deal more than that")
        assert pc.ours("save.dat.%s.mo_kept" % FILES) == "ten hours"
        assert pc.sync() == "1 mod(s) could not be synced"
        pc.unlock()
        pc.start()
        assert pc.reached(FILES) == "ten hours"
    pc.full(5)
    pc.reach(FILES, "eleven hours")
    pc.unlock()
    pc.frames(20)        # and it is written as soon as there is room
    pc.start()
    assert pc.reached(FILES) == "eleven hours"
    everything_is_there(pc, files="eleven hours")


def test_a_full_disk_after_the_tick_is_gone():
    """The game still needs its own in the place as they go on. It is renamed for that, which takes no room."""
    pc = with_saves(FILES)
    pc.plays("hd", shortcuts=1)
    pc.tick(FILES, False)
    pc.menu()
    pc.full()
    pc.go("CAMP")
    pc.unlock()
    pc.plays("hd gets on", shortcuts=2)
    pc.start()
    pc.close()
    assert pc.memory == game("the player", shortcuts=3, characters=255)
    pc.ticks(FILES)
    assert pc.memory == game("hd gets on", shortcuts=2)


@pytest.mark.parametrize("bytes_left", [0, 5, 60])
def test_a_full_disk_as_the_ticks_change(bytes_left):
    pc = ten_hours()
    pc.full(bytes_left)
    pc.tick(FILES, False)
    pc.tick(MORE)
    pc.menu()
    pc.go("CAMP")
    pc.menu()
    pc.unlock()
    pc.close()
    pc.ticks(MORE)
    assert pc.reached(MORE) == "an hour" and pc.memory == game("more", shortcuts=2)
    everything_is_there(pc)


# ------------------------------------------------------------ killed in the middle of it


def changes_of(act):
    """How many changes of the disk a step makes."""
    pc = ten_hours()
    pc.stop(10 ** 6)
    act(pc)
    return len(pc.trail)


def sync(pc):
    pc.sync()


def saves(pc):
    pc.reach(FILES, "eleven hours")


def next_one(pc):
    pc.tick(FILES, False)
    pc.tick(MORE)
    pc.menu()


def and_back(pc):
    next_one(pc)
    pc.go("CAMP")
    pc.go("LEVEL")
    pc.go("DEATH")


STEPS = [(act, n) for act in (sync, saves, next_one, and_back) for n in range(changes_of(act) + 1)]


@pytest.mark.parametrize("act,after", STEPS, ids=["%s %d" % (act.__name__, n) for act, n in STEPS])
def test_killed_at_any_moment(act, after):
    """After every single change of the disk that there is in it. Nothing is lost, and each has what it had."""
    pc = ten_hours()
    pc.stop(after)
    act(pc)
    pc.start()
    pc.start()
    files = pc.disk["~/save.dat.%s.mo_kept" % FILES]
    assert files in ("ten hours", "eleven hours") and (files == "ten hours" or act is saves)
    everything_is_there(pc, files=files)


def the_last_sync(pc):
    """Of a mod that will not be ticked with the next start."""
    pc.reach(FILES, "eleven hours")
    pc.tick(FILES, False)
    pc.go("MENU")
    pc.sync()


@pytest.mark.parametrize("after", range(changes_of(the_last_sync) + 1))
def test_killed_as_the_button_writes_into_a_mod_that_is_ticked_no_more(after):
    """Nobody looks into its folder any more then. But the player may start the mod by itself, and its files have to be there."""
    pc = ten_hours()
    pc.sync()
    pc.stop(after)
    the_last_sync(pc)
    pc.start()
    assert pc.own(FILES) in ("ten hours", "eleven hours") and pc.own(FILES, file=SAV) == game("hd", shortcuts=1)
    assert sorted(path for path in pc.disk if path.startswith("Mods/Packs/%s/" % FILES)) == [
        "Mods/Packs/%s/%s" % (FILES, name) for name in ("save.dat", SAV)], "something is left over"


@pytest.mark.parametrize("after", range(0, 14))
def test_killed_at_any_moment_of_the_first_start_with_a_mod(after):
    pc = with_saves()
    pc.own(FILES, "ten hours alone")
    pc.tick(FILES)
    pc.menu()
    pc.start(stop=after)
    pc.start()
    assert pc.reached(FILES) == "ten hours alone" and pc.memory == game("hd as installed")
    assert pc.own(FILES) == "ten hours alone" and pc.own(FILES, file=SAV) == game("hd as installed")


# ------------------------------------------------------------------------- long stories


DAT = "save.dat"
OLD = "an older one"


class Life:
    """A player's life with the mods, and what has to come of it by the rule in src/saveShare.lua ("whose is newer"). By mod and file:
    `here` is what Modded Online has, `own` what is in the mod's folder, `same` what both had last, `first` what the mod
    came with, `behind` what the disk still has while a file cannot be written. `played`: the mods whose text has got on here. `guests`:
    those whose `savegame.sav` only an evening as a guest has changed (tests/test_save_share.py has these). `left`: what had to make room."""

    MODS = (FILES, MORE, SCRIPT, OTHER)
    WITH_SAVE = (FILES, MORE, OTHER)    # they bring a `savegame.sav`

    def __init__(self, seed, kills=True, locks=True):
        self.dice = random.Random(seed)
        self.kills, self.locks = kills, locks
        self.pc = self.computer()
        self.pc.rt.execute("unkind = %s" % ("true" if seed % 2 else "false"))
        self.player = game("the player 0", shortcuts=3, characters=255)
        self.pc.put(SAV, self.player)
        self.own = {(name, SAV): game(name + " as installed") for name in self.WITH_SAVE}
        for (name, file), what in self.own.items():
            self.pc.own(name, what, file=file)
        self.first, self.here, self.same, self.same_version, self.behind = {}, {}, {}, {}, {}   # by mod and file
        self.version = dict.fromkeys(self.MODS, "1.0")
        self.played, self.guests, self.ticked, self.left = set(), set(), set(), []
        self.runs = []                      # the mods in this session
        self.has = self.next = None         # whose save the game has read, and whose the next start is to read. None: the player's
        self.older = None                   # ...and what is in it, if there is a newer one of that mod by now (OLD)
        self.count, self.log = 0, []
        self.pc.start()

    def computer(self):
        return Pc(keeps=self.MODS)

    # ---------------------------------------------------------------- the rule

    def played_here(self, name):
        sav = (name, SAV)
        return name in self.played or name not in self.guests and sav in self.same and self.here.get(sav) != self.same[sav]

    def played_alone(self, name):
        """Has the player gone on in it without us, and not here?"""
        keys = [(name, SAV), (name, DAT)]
        if self.played_here(name) or any(key in self.same and key not in self.own for key in keys):
            return False    # (it has been installed anew)
        for key in keys:
            own = self.own.get(key)
            if own not in (None, self.same.get(key)):
                if key not in self.same and key[1] == DAT:
                    return True     # it had no text yet when it came here
                if key in self.same and own != self.first.get(key) and self.same_version[key] == self.version[name]:
                    return True
        return False

    def take(self, name):
        """Both files come from the mod, or none. One that we do not have comes in any case."""
        keys = [(name, SAV), (name, DAT)]
        for key in keys:
            own = self.own.get(key)
            if own is not None and own == self.here.get(key):
                self.are_the_same(key)
            elif own is not None and own == self.same.get(key):
                self.same_version[key] = self.version[name]
        alone = self.played_alone(name)
        for key in keys:
            own = self.own.get(key)
            if own not in (None, self.here.get(key)) and (alone or key not in self.here):
                if key != (self.has, SAV):
                    self.makes_room(key, self.here.get(key))
                self.here[key] = own
                self.first.setdefault(key, own)
                self.are_the_same(key)

    def are_the_same(self, key):
        self.same[key], self.same_version[key] = self.own[key], self.version[key[0]]
        (self.played if key[1] == DAT else self.guests).discard(key[0])

    def by_themselves(self):
        """They play here, and not as a guest."""
        self.guests.discard(self.has)

    def counted(self):
        """What the game has counted by now, if it does."""
        return {}

    def unlocks(self):
        return dict(shortcuts=self.dice.randrange(10), characters=self.dice.randrange(256))

    def makes_room(self, key, what):
        if what is not None:
            self.left.append((key, what))

    def nothing_is_gone(self):
        """The last five of each that something else was written over. (A kill can come after the copy, and before anything is written over.
        And where the record of what both had last is in use, there is a copy more: of what the mod had, and we have it too.)"""
        everything = "\n".join(self.pc.disk.values())
        for key in {key for key, _ in self.left}:
            for what in [what for one, what in self.left if one == key][-3 if self.kills else -4 if self.locks else -5:]:
                assert what in everything, "%s of %s is nowhere: %r" % (key[1], key[0], what)

    def holder(self):
        """Whose `savegame.sav` the game should have: of those with one the one with files of its own, and there is one of these."""
        first = self.pc.rt.eval("PackSetup.assetHolder()")
        return first if first is not None else OTHER if OTHER in self.ticked else None

    # -------------------------------------------------------- closed and started

    def shut(self):
        """From the main menu, as the notice asks for it. A mod that was ticked in this session comes here now."""
        self.pc.unlock()
        self.pc.menu()
        self.at_the_menu()

    def at_the_menu(self):
        self.behind = {}
        self.next = self.holder()
        if self.next is not None and self.next not in self.runs:
            self.take(self.next)

    def open(self, killed=False):
        """`next` is whose the place is for. Then every mod that runs has its newest."""
        pc = self.pc
        first = self.first_of(self.next)
        apart = {name: [self.own.get((name, file)) not in (None, self.here.get((name, file))) for file in (DAT, SAV)] for name in self.MODS}
        pc.unlock()
        pc.start(killed=killed)
        assert pc.memory == first, "the game has %r and not %r of %s" % (pc.memory, first, self.next or "the player")
        if killed:
            self.ticked = {str(name) for name in pc.rt.eval("SetupUI.wanted()").values()}
        holder = pc.rt.eval("PackSetup.assetHolder()")
        assert killed or sorted(pc.hosted) == sorted(name for name in self.ticked if name not in (FILES, MORE) or name == holder)
        self.runs, self.has = pc.hosted, self.next
        for name in self.runs:
            self.take(name)
            want = self.here.setdefault((name, DAT), "a new game")
            assert pc.reached(name) == want, "%s has %r and not %r" % (name, pc.reached(name), want)
            if all(apart[name]) and (name, SAV) in self.here:
                took = [self.here[name, file] == self.own[name, file] for file in (DAT, SAV)]
                assert took[0] == took[1], "one file of %s is from here and the other one is the mod's own" % name
        if self.first_of(self.has) != first:
            self.has, self.older = OLD, first
        assert killed or pc.restarts == (self.has != self.holder()), "the notice: %d" % pc.restarts

    def first_of(self, who):
        return self.player if who is None else self.older if who == OLD else self.here[who, SAV]

    # ---------------------------------------------------------------- what happens

    def say(self, *what):
        self.log.append(" ".join(str(w) for w in what))

    def something(self, who):
        self.count += 1
        return "%s %d" % (who, self.count)

    def start(self):
        self.say("closed and started")
        self.shut()
        self.open()
        self.as_asked()

    def as_asked(self):
        """The game may ask for one more start. Some do that, and some play on."""
        if self.pc.restarts and self.dice.random() < 0.5:
            self.say("...and once more")
            self.shut()
            self.open()
            assert self.pc.restarts == 0, "one more start is asked for again"

    def ends(self):
        """The game is closed wherever they are."""
        self.say("ends")
        self.from_the_disk({}, killed=True)
        self.next = self.has
        self.open()
        self.as_asked()

    def visit(self):
        """Into the main menu, and on from there."""
        self.say("visits the main menu")
        self.pc.unlock()    # (what could not be written gets on the disk now, but for a kill before that)
        if not self.maybe_killed(lambda: (self.pc.menu(), self.pc.go("CAMP")), self.news_of_the_menu()):
            self.at_the_menu()
            self.by_themselves()

    def news_of_the_menu(self):
        """What may be written there."""
        holder = self.holder()
        return {(holder, file): self.own.get((holder, file)) for file in (DAT, SAV)}

    def tick(self):
        name = self.dice.choice(self.MODS)
        on = name not in self.ticked
        self.say("tick" if on else "tick away", name)
        if not self.maybe_killed(lambda: self.pc.tick(name, on)):
            self.ticked ^= {name}

    def mod(self):
        if self.runs:
            name = self.dice.choice(self.runs)
            key, text = (name, DAT), self.something(name)
            self.say("reached", text)
            had = self.behind.get(key, self.here.get(key))
            if not self.maybe_killed(lambda: self.pc.reach(name, text), {key: text}):
                self.by_themselves()
                self.here[key] = text
                self.played.add(name)
                self.behind.pop(key, None)
                disk = self.on_disk("~/save.dat.%s.mo_kept" % name)
                if disk != text:
                    assert self.locks and disk == had, "%r is on the disk" % disk
                    self.behind[key] = had

    def game(self):
        """The game itself has something to write. (If that goes wrong halfway, it is not our doing.)"""
        who = self.something(self.has or "the player")
        self.say("the game saves", who)
        self.pc.plays(who, **self.unlocks(), **self.counted())
        self.by_themselves()
        self.written(self.pc.memory)

    def written(self, what):
        if self.has is None:
            self.player = what
        elif self.has == OLD:
            self.older = what
        else:
            self.here[self.has, SAV] = what

    def sync(self):
        self.say("sync", self.runs)
        news = {(name, file): self.here.get((name, file)) for name in self.runs for file in (DAT, SAV)}
        if not self.maybe_killed(self.pc.sync, news):
            self.from_the_disk(news)

    def alone(self):
        if self.dice.random() < 0.7:
            self.sync()     # (some have that done by itself)
        self.shut()
        for name in self.dice.sample(self.MODS, self.dice.choice([1, 1, 2])):
            self.say("alone", name)
            self.own[name, DAT] = self.something(name + " alone")
            if name in self.WITH_SAVE and self.dice.random() < 0.8:
                self.own[name, SAV] = game(self.something(name + " alone"))
            for file in (DAT, SAV):
                if (name, file) in self.own:
                    self.pc.own(name, self.own[name, file], file=file)
        self.open()
        self.as_asked()

    def install(self):
        self.shut()
        name = self.dice.choice(self.MODS)
        self.say("install", name)
        if self.dice.random() < 0.7:
            self.version[name] = "%d.0" % (int(self.version[name][0]) + 1)
        self.own.pop((name, DAT), None)
        files = {}
        if name in self.WITH_SAVE:
            fresh = " as installed" if self.version[name] == "1.0" else " %s as installed" % self.version[name]
            files["savegame_sav"] = self.own[name, SAV] = game(name + fresh)
        self.pc.install(name, self.version[name], **files)
        self.open()
        self.as_asked()

    def lock(self):
        paths = [path for path in self.pc.disk if path.startswith("~/")]
        if self.locks and paths:
            path, how = self.dice.choice(paths), self.dice.choice(["all", "write", "name"])
            self.say("something has", path, "open:", how)
            self.pc.lock(path.replace("~/", PLACE), how)

    # ---------------------------------------------------------------- killed in the middle of it

    def on_disk(self, path):
        """A file as the next start finds it: after a kill between two names the new one is there and whole. So it is while the old one is
        being written over, because something else has it open."""
        disk = self.pc.disk
        return disk.get(path + ".mo_all") or (disk[path] if path in disk else disk.get(path + ".mo_new") if path + ".mo_old" in disk else None)

    def from_the_disk(self, news, killed=False):
        """`news`: what may have come into a file. Whatever there is besides has to be as it was."""
        for name in self.MODS:
            for file in (DAT, SAV):
                key = (name, file)
                own = self.on_disk("Mods/Packs/%s/%s" % (name, file))
                if own != self.own.get(key):
                    assert own is not None and own == news.get(key), "%s of %s is %r now" % (file, name, own)
                    if key in self.own:
                        self.first.setdefault(key, self.own[key])
                        if self.own[key] != self.same.get(key):
                            self.makes_room(key, self.own[key])
                    self.own[key] = own
                kept = "~/%s.%s.mo_" % (file, name)
                place = file == SAV and self.on_disk("~/savegame.sav.mo_of") == name and self.on_disk("~/" + SAV) or None
                here = place or self.on_disk(kept + "kept")
                assert here in (self.here.get(key), news.get(key), self.behind.get(key)), "here %s of %s is %r now" % (file, name, here)
                if here is not None and (killed or here != self.behind.get(key)):
                    self.here[key] = here
                version, _, same = (self.on_disk(kept + "synced") or "").partition("\n")
                if version:
                    self.same[key], self.same_version[key] = same, version.split(",")[0]
                first = self.on_disk(kept + "first")
                if killed and first is not None:
                    self.first[key] = first
            if self.on_disk("~/savegame.sav.%s.mo_guest" % name) is None:
                self.guests.discard(name)
            elif killed:
                self.guests.add(name)
            if self.on_disk("~/save.dat.%s.mo_played" % name) is not None:
                self.played.add(name)
            elif killed or (name, DAT) not in self.behind:
                self.played.discard(name)
        if killed:
            self.behind = {}

    def more(self):
        """What else can happen."""
        return []

    def maybe_killed(self, act, news=None):
        """Every fourth time the game ends after some change of the disk in the middle of it. It is started again."""
        if not self.kills or self.dice.random() > 0.25:
            act()
            return False
        pc = self.pc
        pc.stop(self.dice.randrange(24))
        act()
        if not pc.killed:
            pc.rt.execute("stopAt = nil")
            return False
        self.say("...killed after", (pc.trail or ["nothing"])[-1])
        pc.rt.execute("thaw()")
        self.from_the_disk(news or {}, killed=True)
        # whoever has the place now is whom the game goes by
        mark, place = self.on_disk("~/savegame.sav.mo_of"), self.on_disk("~/" + SAV)
        self.next = None if place is None else OLD if mark.endswith(" (older)") else mark
        if self.next == OLD:
            self.older = place
        self.open(killed=True)
        if self.dice.random() < 0.5:
            self.game()          # they play before they close it from the main menu
        self.start()
        return True


def live(seed, steps=50, kind=Life, **how):
    life = kind(seed, **how)
    what = [life.tick] * 3 + [life.start] * 2 + [life.mod] * 4 + [life.game] * 3 + [life.alone] * 6 + [life.visit] * 2 + [life.ends] * 2 + \
        [life.sync, life.install, life.lock] + life.more()
    try:
        for _ in range(steps):
            life.dice.choice(what)()
            life.nothing_is_gone()
        life.start()
        life.nothing_is_gone()
        assert life.pc.file(SAV) == life.player
        for (name, file), text in life.own.items():
            assert life.pc.own(name, file=file) == text, "%s in the folder of %s was changed" % (file, name)
    except AssertionError as error:
        raise AssertionError("seed %d: %s\n  %s\n%s" % (seed, error, "\n  ".join(life.log[-12:]), "\n".join(
            "%s: %r" % both for both in life.pc.disk.items()))) from error
    return life


@pytest.mark.parametrize("seed", range(60))
def test_random_stories(seed):
    """Ticks, starts, hours of play, deaths, SYNC SAVE DATA, the mods without us, and new versions of them, in any order. In every
    third story nothing else happens. In the others a file is in use now and then, and in every third one the game is killed too."""
    live(seed, kills=seed % 3 == 2, locks=seed % 3 > 0)
