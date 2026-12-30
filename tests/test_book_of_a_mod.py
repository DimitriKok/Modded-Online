"""A mod that opens a book of its own at the start of every floor and holds the game until this player closes it, as a tutorial does that tells its story in
the journal. Each player reads for as long as they like, and the run goes on as if nobody had read anything.

Nobody sits at the simulation server's game. Until dev135 the book stood open there for good. That game was still heard, so it stayed the run's world host
without deciding anything, and the players waited for it at every door, 20 seconds each time.

Run:  python -m pytest tests/test_book_of_a_mod.py -q
"""
import random

import pytest

import whole_game
from journal_engine import BACK, BUTTON, ROOT, Game
from player_rooms import Bench, bend_all, full, rich
from test_restart_and_mods import HOW, a_new_run, all_fades, fades_out, rooms
from whole_game import walk

# The engine's journal opens and closes in 15 frames each. The mod holds the game with the loading pause while nothing loads, and lets the floor fade in when its
# book is gone. `own`: it draws that book by itself, and the engine knows nothing of it. (A warp goes on whatever is open.)
# `when`: it opens the book as it holds the game. Or "late", some frames after that, or "early", and holds the game when the floor has faded in behind the book.
# `between`: it has one for each transition as well. It opens it by show_journal, as src/modHost.lua sees it.
# `stays`: it stays open whoever warps. That fade stands still behind the book, and as this player closes it the mod lets the floor fade in, as always.
# If the mod is a hosted one, it lets the floor fade in at its next turn for `closesAt`, because a mod can do nothing but in its callbacks.
BOOK = r"""
readFor, booksRead, own, when, between, closing, closesAt, stays = nil, 0, false, nil, false, false, "PRE_UPDATE", false
game_manager = { journal_ui = { state = 0, fade_timer = 0 } }
do
    local before, open, untilMs, seen, ui = tick, false, nil, -1, game_manager.journal_ui
    local wait, early = 0, false
    local function opens()
        ui.state, ui.fade_timer = 1, 15
        ModHost = ModHost or { hostedPacks = function() return {} end }
        ModHost.modsJournal = function() return ui.state ~= 0 end -- (nobody else opens it here)
    end
    tick = function()
        if ui.state == 1 or ui.state == 5 then
            ui.fade_timer = ui.fade_timer - 1
            if ui.fade_timer <= 0 then ui.state = ui.state == 1 and 2 or 0 end
        end
        if early then
            before()
            if state.loading == FADE.NONE then early, open, state.pause = false, true, state.pause | 2 end
            return
        end
        if open and state.loading ~= FADE.NONE and not stays then
            open = false -- somebody has warped
        elseif open and wait > 0 then
            wait = wait - 1
            if wait == 0 then opens() end
            return
        elseif open then
            if own then
                if clock < untilMs then return end
            else
                if clock >= untilMs and ui.state == 2 then ui.state, ui.fade_timer = 5, 15 end
                if ui.state ~= 0 then return end
            end
            open, booksRead = false, booksRead + 1
            if hostTheMod ~= nil then closing = true return end
            state.loading, state.fade_timer = FADE.IN, 8
        elseif (state.screen == SCREEN.LEVEL or between and state.screen == SCREEN.TRANSITION) and state.loading == FADE.IN and seen ~= loads and readFor ~= nil then
            seen = loads
            local ms = readFor(loads)
            if ms > 0 then
                untilMs = clock + ms
                if when == "early" then
                    opens()
                    early, state.fade_timer = true, 30
                    return
                end
                open, wait = true, when == "late" and 12 or 0
                if not own and wait == 0 then opens() end
                state.loading, state.pause = FADE.NONE, state.pause | 2
                return
            end
        end
        before()
    end
    alsoHas = function(set_callback)
        for _, name in ipairs({ "PRE_UPDATE", "POST_UPDATE", "GUIFRAME" }) do
            set_callback(function()
                if closing and closesAt == name then closing, state.loading, state.fade_timer = false, FADE.IN, 8 end
            end, ON[name])
        end
    end
end
"""
NEVER = 10 ** 9


def readers(monkeypatch, players, server, longest, seed, own=False):
    """`longest`: seconds. Nobody closes a book on the server's game."""
    rich(monkeypatch)
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE + BOOK)
    room = Bench(monkeypatch, server=server, players=players)
    dice, took = random.Random(seed), {}

    def reads(n):
        def ms(load):
            took[n, load] = dice.choice([300, 2000, 6000, 15000, longest * 1000])
            return took[n, load]
        return ms
    for n, g in enumerate(room.players, 1):
        g.rt.globals().readFor = reads(n)
        g.rt.globals().own = own
    if server:
        room.sim.rt.globals().readFor = lambda load: NEVER
        room.sim.rt.globals().own = own
    room.play = walk
    room.start()
    return room, took


def plays_on(room, floor, seconds):
    """Everybody is on that floor, nobody reads any more, and it is the same one."""
    room.until(lambda: all(p["state.level"] == floor and p["state.screen"] == 12 and p["state.loading"] == 0 and p["state.pause"] == 0
                           for p in room.players), seconds)
    room.run(1)
    assert room.same(full, room.players)


@pytest.mark.parametrize("players, server, longest, seed", [(1, False, 30, 1), (2, False, 30, 1), (2, True, 30, 2), (4, False, 30, 2),
                                                             (2, False, 100, 2), (2, True, 100, 1), (3, False, 100, 1)])
def test_everybody_reads_for_as_long_as_they_like(monkeypatch, players, server, longest, seed):
    room, took = readers(monkeypatch, players, server, longest, seed)
    for floor in (2, 3, 4):
        plays_on(room, floor, 60 + 2 * longest)
        assert len([c for c in room.room.in_run() if not c.sim]) == players, took
    assert not room.said("timed out") and not room.said("loaded again")
    for g in room.players:
        assert g["booksRead"] >= 3
        assert not g.errors, g.errors[:3]


@pytest.mark.parametrize("server", [False, True])
def test_a_book_between_two_floors(monkeypatch, server):
    """Until dev135 we closed it at once: on a transition we took every open journal for the one that is left over from the death screen."""
    rich(monkeypatch)
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE + BOOK)
    room = Bench(monkeypatch, server=server, players=2)
    took = {1: 9000, 2: 4000}
    for n, g in enumerate(room.players, 1):
        g.rt.globals().readFor, g.rt.globals().between = lambda load, ms=took[n]: ms, True
    if server:
        room.sim.rt.globals().readFor, room.sim.rt.globals().between = lambda load: NEVER, True
    room.play = walk
    room.start()
    stood = {g: 0 for g in room.players}

    def look():
        for g in room.players:
            if g["state.screen"] == 13 and g["game_manager.journal_ui.state"] == 2:
                stood[g] += whole_game.FRAME
    step = room.step
    room.step = lambda: (step(), look())
    for floor in (2, 3):
        plays_on(room, floor, 90)
    for n, g in enumerate(room.players, 1):
        assert g["booksRead"] >= 5 and not g.errors
        assert stood[g] > 2 * took[n] - 1500, stood
    assert not room.said("timed out") and not room.said("loaded again")


@pytest.mark.parametrize("when", [None, "late", "early"])
def test_a_book_is_everybodys_own(monkeypatch, when):
    """Player 1 presses this and that while they read. Until dev135 that was in player 2's buttons as well, as in a menu that all have in common, and nobody's own
    pad was in their book for the first 20 seconds."""
    rich(monkeypatch)
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE + BOOK + """
seen, stands = {}, 0
set_callback(function()
    stands = game_manager.journal_ui.state == 2 and state.loading == FADE.NONE and stands + 1 or 0
    if stands > 2 then seen[state.player_inputs.player_slots[1].buttons & 0x7fff] = true end -- (before that a load still keeps the buttons still)
end, ON.GUIFRAME)
""")
    room = Bench(monkeypatch, server=False, players=2)
    for g in room.players:
        g.rt.globals().readFor, g.rt.globals().when = lambda load: 12000, when
    room.play = lambda n, g: walk(n, g) if g["state.pause"] == 0 else (1 if room.ms % 1000 < 100 else 512 if room.ms % 1000 < 200 else 0) if n == 1 else 2
    room.start()
    plays_on(room, 2, 60)
    first, second = ({b for b in (0, 1, 2, 512) if g[f"seen[{b}]"]} for g in room.players)
    assert first == {0, 1, 512} and second == {2}
    assert all(g["InputSync.menuHere"] is None or g["InputSync.menuHere.n"] == 0 for g in room.players), "none of them counts as a menu"
    assert when == "late" or not [m for m in room.wire if m.kind == "menu"]


def doors(room, floors):
    """How long each door took, in seconds: from the first player on the transition to the last one in the next level."""
    took = []
    for floor in range(2, 2 + floors):
        room.until(lambda: any(p["state.screen"] == 13 for p in room.players), 120)
        since = room.ms
        room.until(lambda: all(p["state.screen"] == 12 and p["state.level"] == floor for p in room.players), 60)
        took.append((room.ms - since) / 1000)
    return took


def test_the_book_on_the_servers_game_closes_by_itself(monkeypatch):
    room, _ = readers(monkeypatch, 2, True, 6, 1)
    assert max(doors(room, 3)) < 5
    room.run(20)
    assert room.sim["booksRead"] >= 3
    assert room.sim["Network.isInRun()"] and room.players[0]["Network.runHostSlot"] == 5
    assert room.said("referee") and not room.said("stepped out")
    assert not room.sim.errors and not any(g.errors for g in room.players)


def test_the_servers_game_steps_out_if_nothing_closes_that_book(monkeypatch):
    room, _ = readers(monkeypatch, 2, True, 6, 1, own=True)
    assert max(doors(room, 3)) < 5
    assert not room.sim["Network.isInRun()"] and room.players[0]["Network.runHostSlot"] == 1
    assert not room.sim.errors and not any(g.errors for g in room.players)


MOMENTS = {"as it opens": lambda g: g["state.pause"] == 2 and g["state.loading"] == 0,
           "while they read": lambda g: g["game_manager.journal_ui.state"] == 2 and g["clock"] % 1000 > 900,
           "as it closes": lambda g: g["game_manager.journal_ui.state"] == 5 and g["game_manager.journal_ui.fade_timer"] == 1,
           "as the mod lets the floor fade in": lambda g: g["closing"],
           "as the floor fades in": lambda g: g["booksRead"] == 2 and g["state.loading"] == 3 and g["state.fade_timer"] <= 7,
           "at the end of that": lambda g: g["booksRead"] == 2 and g["state.loading"] == 3 and g["state.fade_timer"] == 1}


@pytest.mark.parametrize("server", [False, True])
@pytest.mark.parametrize("moment", MOMENTS)
@pytest.mark.parametrize("how", ["in an update", "between two"])
@pytest.mark.parametrize("both", [False, True], ids=["one of them", "both"])
def test_instant_restart_around_a_book(monkeypatch, server, moment, how, both):
    """Of one player alone it changes nothing: the book stays as it is, and the floor fades in after it. If both do it, the run begins again."""
    rich(monkeypatch)
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE + BOOK)
    room = Bench(monkeypatch, server=server, players=2, hosted=True)
    for g in room.players:
        g.rt.globals().readFor = lambda load: 3000
    if server:
        room.sim.rt.globals().readFor = lambda load: NEVER
    room.play = walk
    room.start()
    epoch = room.room.input_epoch
    for g in room.players[0 if both else 1:]:
        room.until(lambda: g["loads"] == 4 and MOMENTS[moment](g), 60)
        g.rt.execute(HOW[how])
    if both:
        room.until(lambda: room.room.input_epoch > epoch, 5)
        for g in room.players:
            g.rt.globals().booksRead = 0
        epoch = room.room.input_epoch
        room.until(lambda: all((g["state.world"], g["state.level"], g["state.screen"], g["state.loading"]) == (1, 1, 12, 0) for g in room.players), 10)
    plays_on(room, 2, 60)
    for g in room.players:
        assert g["booksRead"] == 2 and not g.errors
    plays_on(room, 3, 60)
    assert room.room.input_epoch == epoch
    assert not room.said("timed out") and not room.said("loaded again")


@pytest.mark.parametrize("closes", ["PRE_UPDATE", "POST_UPDATE", "GUIFRAME"])
@pytest.mark.parametrize("how", ["in an update", "between two"])
def test_instant_restart_right_as_a_book_closes(monkeypatch, closes, how):
    """Wherever the mod lets the floor fade in: a press in that update, or right after that callback, does not take it back."""
    rich(monkeypatch)
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE + BOOK)
    room = Bench(monkeypatch, server=False, players=2, hosted=True)
    for g in room.players:
        g.rt.globals().readFor = lambda load: 3000
        g.rt.globals().closesAt = closes
    room.play = walk
    room.start()
    one, epoch = room.players[1], room.room.input_epoch
    if closes == "PRE_UPDATE":
        room.until(lambda: one["loads"] == 4 and one["closing"], 60)
    else:
        room.until(lambda: one["booksRead"] == 2 and one["state.loading"] == 3 and one["state.fade_timer"] == 8, 60)
    one.rt.execute(HOW[how])
    plays_on(room, 2, 60)
    plays_on(room, 3, 60)
    assert room.room.input_epoch == epoch and not any(g.errors for g in room.players)
    assert not room.said("timed out") and not room.said("loaded again")


# A book that stays open whatever happens to the floor behind it. As the player closes it the mod writes `state.loading = FADE.IN`, as if nothing had come in between, and that
# is over the fade of a warp of ours. HDmod does it (seen in the real game: applyPendingWarp in src/eventSync.lua).
closings = pytest.mark.parametrize("closes", ["PRE_UPDATE", "POST_UPDATE", "GUIFRAME", None], ids=["before an update", "after one", "for a picture", "a mod that is not hosted"])


def books_that_stay(monkeypatch, closes, read, players=2, server=False, floor=2):
    """`read`: for how many seconds each player reads on that floor. On all others there is no book. On the server's game nobody closes it."""
    rich(monkeypatch)
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE + BOOK)
    room = Bench(monkeypatch, players=players, server=server, hosted=closes is not None)
    for g, seconds in zip([*room.players, room.sim], [*read, NEVER] if server else read):
        g.rt.globals().stays, g.rt.globals().closesAt = True, closes or "PRE_UPDATE"
        g.rt.globals().readFor = lambda load, g=g, seconds=seconds: seconds * 1000 if g["state.level"] == floor else 0
    room.play = walk
    room.start()
    return room


def begins_anew(room, epoch):
    """All of them play one run from its first floor on, and nobody had to be put right for that."""
    a_new_run(room, epoch)
    assert [(g["state.world"], g["state.level"]) for g in room.alive] == [(1, 1)] * len(room.alive)
    assert room.same(full, [g for g in room.players if not g.dead])
    if room.hosted:
        # (the mods hear of that load as often as those of the others, however often the way there was called off: they may roll for it)
        assert len({(g["modRun"], g["#resets"], g["rolled[#rolled]"], g["table.concat(told, ' ')"]) for g in room.alive}) == 1
    epoch = room.room.input_epoch
    for floor in (2, 3):
        room.floor(2 * floor - 1)
        assert room.same(full, [g for g in room.players if not g.dead])
    assert room.room.input_epoch == epoch and not room.said("loaded again") and not room.said("timed out")
    assert not any("DESYNC" in line for g in room.alive for line in g.lines)
    room.check()


@rooms
@closings
@all_fades
def test_a_run_begins_again_while_somebody_reads(monkeypatch, server, closes, fade):
    """Player 2 has voted for it on the floor before, and still reads as player 1 does. Until dev135 their warp was called off as they closed the book, and they
    began the new run on the old floor."""
    fades_out(monkeypatch, fade)
    room = books_that_stay(monkeypatch, closes, (1, 5), server=server)
    (one, two), epoch = room.players, room.room.input_epoch
    room.until(lambda: two["state.time_level"] > 250, 20)
    two.rt.execute(HOW["in an update"])
    room.until(lambda: one["booksRead"] == 1 and one["state.loading"] in (0, 3) and not one["closing"], 30)
    one.rt.execute(HOW["in an update"])
    room.until(lambda: room.room.input_epoch != epoch, 5)
    room.until(lambda: two["#warps"] > 0 and two["state.loading"] == 1, 5)
    assert two["game_manager.journal_ui.state"] == 2 and two["booksRead"] == 0
    begins_anew(room, epoch)


@rooms
def test_a_run_begins_again_while_both_read(monkeypatch, server):
    """Two of three have voted. On the next floor all of them read, and the third one leaves: that was the last one who did not want it."""
    room = books_that_stay(monkeypatch, "PRE_UPDATE", (6, 3, 60), players=3, server=server)
    epoch = room.room.input_epoch
    room.until(lambda: room.players[0]["state.time_level"] > 250, 20)
    for g in room.players[:2]:
        g.rt.execute(HOW["in an update"])
    room.until(lambda: all(g["game_manager.journal_ui.state"] == 2 for g in room.players), 30)
    assert room.room.input_epoch == epoch
    room.leaves(room.players[2])
    begins_anew(room, epoch)


@closings
def test_somebody_who_comes_in_reads_for_too_long(monkeypatch, closes):
    """The others are through that floor, and at its end for five seconds: they go on without the new one, who has to go back to the camp. Until dev135 their game stood
    on that floor for good, in no run, and said that it would try again at the next door. One comes in from the camp only."""
    room = books_that_stay(monkeypatch, closes, (1, 1))
    room.floor(1)
    new, reads = room.newcomer(), [25, 1, 1, 1, 1]
    new.rt.globals().stays, new.rt.globals().closesAt = True, closes or "PRE_UPDATE"
    new.rt.globals().readFor = lambda load: reads.pop(0) * 1000
    room.until(lambda: new["game_manager.journal_ui.state"] == 2, 40)
    room.until(lambda: room.said("could not come in"), 30)
    assert new["booksRead"] == 0
    room.until(lambda: new["state.screen"] == 11 and new["state.loading"] == 0, 30)
    assert new["booksRead"] == 1 and not new["Network.isInRun()"]
    room.until(lambda: new["Network.isInRun()"] and new["booksRead"] == 2 and len({g.at[0] for g in room.players}) == 1 and all(g.at[1] > 0 for g in room.players), 60)
    assert room.same(full)
    room.check()


@closings
def test_the_line_is_gone_while_somebody_reads(monkeypatch, closes):
    """...and for so long that they are out of the run. Their game takes them to the camp for that, and they come in at a door again."""
    room = books_that_stay(monkeypatch, closes, (1, 1, 35), players=3)
    gone = room.players[2]
    room.until(lambda: gone["game_manager.journal_ui.state"] == 2, 40)
    back = bend_all(room, [], gone.port)
    room.until(lambda: gone["#warps"] > 0 and gone["state.theme_next"] == 17 and gone["state.loading"] == 1, 34)
    assert gone["booksRead"] == 0
    room.until(lambda: gone["state.screen"] == 11 and gone["state.loading"] == 0, 30)
    assert gone["booksRead"] == 1
    back()
    room.until(lambda: gone["Network.isInRun()"] and len({g.at[0] for g in room.players}) == 1 and all(g.at[1] > 0 for g in room.players), 90)
    assert room.same(full)
    room.check()


def test_the_host_says_whose_journal_it_is(tmp_path, monkeypatch):
    """The part for which the games above have a stand-in. A hosted mod opens the journal through the real src/modHost.lua, and then its pause is a book. If the
    player has opened it, a pause that comes then is a menu's."""
    monkeypatch.chdir(tmp_path)
    game = Game(tmp_path, {"Tale": """
        set_callback(function(chapter)
            if chapter == 8 then return { 601, 602, 603, 604, 605, 606, 607, 608, 609, 610, 611, 612 } end
        end, ON.POST_LOAD_JOURNAL_CHAPTER)"""})
    source = (ROOT / "src" / "inputSync.lua").read_text(encoding="utf-8").replace("\r\n", "\n")
    game.do("module = {}\n" + "".join(source[source.index(f"function module.{name}("):].split("\nend\n")[0] + "\nend\n" for name in ("modPause", "modsBook")))

    def is_a_book():
        game.do("module.modPause(true)")
        return game.ask("module.menuIsBook"), game.ask("module.modsBook()")
    assert is_a_book() == (False, False)
    game.stand(BUTTON)
    assert game.real[0] == 2 and is_a_book() == (False, False)
    game.stand(BACK)
    game.later("Tale", "show_journal(JOURNALUI_PAGE_SHOWN.STORY, 10)")
    game.frame()
    assert is_a_book() == (True, True)
    assert game.stand() == ["609", "610"] and is_a_book() == (True, True)
    game.stand(BACK)
    assert game.real[0] == 0 and is_a_book() == (False, False)
    game.check()
