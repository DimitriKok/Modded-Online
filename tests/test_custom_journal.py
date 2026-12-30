"""A hosted mod's own pages in the journal.

A mod can put pages of its own into the journal: ON.POST_LOAD_JOURNAL_CHAPTER gets the numbers of the pages that the game has
built for a chapter, and what it returns takes their place. In the real game every list that was longer than the game's own
closed it as soon as the journal opened (12 and 20 pages for 8), while 8 never did. A mod with a tutorial in the journal
could not be played because of that: its book has 20 pages in the camp, and 8, 12, 16 and 20 on the floors of the tutorial.

So the game never gets more pages than it has built. It gets a window onto the mod's list, with the pages in it that are being
opened, and the mod goes on counting in its own numbers. When the reader comes to the end of the window it moves on.

The game around it is made up (journal_engine.py). It does what Overlunky's code does, and closes where the real one did.

Run:  python -m pytest tests/test_custom_journal.py -q
"""

from __future__ import annotations

import random

import pytest

from journal_engine import BACK, BUTTON, LEFT, RIGHT, Game

STORY, BESTIARY, PEOPLE, FEATS, TRAPS = 8, 5, 4, 9, 7

# What nobody has measured of the real journal, both ways: is its own first pair in the list that is drawn, when do the new
# pages come, how long does a page take to turn, and in which order do callbacks run?
WAYS = [
    dict(),
    dict(menu_first=False, transfer=0, flip=1, salt=3),
    dict(transfer=3, fade=2, salt=11, asks="GUIFRAME"),
    dict(transfer=-1, fade=1, flip=2, salt=5),
]


@pytest.fixture
def play(tmp_path, monkeypatch):
    """Starts games, each in a folder of its own."""
    monkeypatch.chdir(tmp_path)
    started = []

    def start(mods, **ways):
        folder = tmp_path / f"game{len(started)}"
        folder.mkdir()
        started.append(Game(folder, mods, **ways))
        return started[-1]

    return start


def pages(*numbers):
    return [str(n) for n in numbers]


# A mod whose story has pages of its own, from 601. How many there are changes from floor to floor, and so does which of them the
# reader can turn to: LEFT does nothing on the first pair of a floor, and RIGHT closes the book on the last one.
TALE = """
local STORY = JOURNALUI_PAGE_SHOWN.STORY
many, held, at, drew = 20, nil, nil, {}
function read(first, count, all)
    many, held = all, { first = first, count = count }
    show_journal(STORY, first + 1)
end
set_callback(function(chapter)
    if chapter == STORY then
        local list = {}
        for i = 1, many do list[i] = 600 + i end
        return list
    elseif chapter == JOURNALUI_PAGE_SHOWN.JOURNAL and found ~= nil then
        local page = found
        found = nil
        read(table.unpack(page))
    end
end, ON.POST_LOAD_JOURNAL_CHAPTER)
set_callback(function(_, kind, page)
    if kind == JOURNAL_PAGE_TYPE.STORY then drew[page.page_number - 600] = page:is_right_side_page() and "right" or "left" end
end, ON.RENDER_POST_JOURNAL_PAGE)
set_callback(function()
    local ui, props = game_manager.journal_ui, game_manager.game_props
    if ui.state == JOURNALUI_STATE.INVISIBLE or ui.chapter_shown ~= STORY then return end
    at = ui.flipping_to_page
    if held == nil then return end
    if at <= held.first + 1 then
        ui.arrow_left.y = 100
        props.input_menu = props.input_menu & ~MENU_INPUT.LEFT
    end
    if at >= held.first + held.count - 1 and props.input_menu & MENU_INPUT.RIGHT ~= 0 then props.input_menu = MENU_INPUT.BACK end
end, ON.POST_UPDATE)
"""


def book(chapter, numbers, more=""):
    """A mod that puts these numbers in the place of a chapter's pages. `numbers` is Lua, what its callback returns."""
    return f"""
        set_callback(function(chapter, pages)
            if chapter == {chapter} then return {numbers} end
        end, ON.POST_LOAD_JOURNAL_CHAPTER)
        {more}"""


def count_up(base, n):
    return "(function() local list = {} for i = 1, %d do list[i] = %d + i end return list end)()" % (n, base)


# -------------------------------------------------------------------- what the made-up game does by itself


@pytest.mark.parametrize("all_of_them, closes", [(8, False), (12, True), (20, True)])
def test_the_made_up_game_closes_where_the_real_one_did(play, all_of_them, closes):
    g = play({"tale": TALE}, hosted=False)
    g.later("tale", f"read(1, 4, {all_of_them})")
    if closes:
        with pytest.raises(Exception, match="the game has closed: one page more than the 8"):
            g.stand()
    else:
        assert g.stand() == pages(601, 602)
        g.check()


# -------------------------------------------------------------------- a mod with a tutorial in the journal


@pytest.mark.parametrize("ways", WAYS)
@pytest.mark.parametrize("in_run", [False, True], ids=["alone", "in a room"])
def test_every_page_can_be_read_forth_and_back(play, ways, in_run):
    """In the camp nothing holds the reader, and all 20 pages are there. (Before, the game closed as the chapter opened.)"""
    g = play({"tale": TALE}, in_run=in_run, **ways)
    assert g.from_menu(STORY) == pages(601, 602)
    for left in range(1, 20, 2):
        assert g.of("tale", "at") == left + 1, "the mod reads the page of its own list"
        assert g.shown == pages(600 + left, 601 + left)
        assert g.of("tale", f"drew[{left}]") == "left" and g.of("tale", f"drew[{left + 1}]") == "right"
        g.stand(RIGHT)
    assert g.shown == pages(619, 620), "nothing comes behind the last one"
    for left in range(19, 0, -2):
        assert g.shown == pages(600 + left, 601 + left)
        assert g.of("tale", "at") == left + 1
        g.stand(LEFT)
    assert g.shown == ["game 0", "game 1"], "and before the first is the journal's own first pair"
    g.check()


def test_the_window_moves_as_seldom_as_it_can(play):
    """Moving it is what nobody has seen in the real game yet. Each time it goes as far as it can."""
    g = play({"tale": TALE})
    g.from_menu(STORY)
    moved = []
    for button, times in ((RIGHT, 9), (LEFT, 9)):
        for _ in range(times):
            before = g.ask("renumbered")
            g.stand(button)
            if g.ask("renumbered") != before:
                assert g.ask("renumbered") == before + 8, "every page that the game has gets another number, once"
                moved.append(g.of("tale", "at"))
    assert moved == [8, 12, 16, 14, 10, 6]
    g.check()


@pytest.mark.parametrize("ways", WAYS)
@pytest.mark.parametrize("in_run", [False, True], ids=["alone", "in a room"])
@pytest.mark.parametrize("all_of_them, first", [(8, 5), (12, 9), (16, 13), (20, 17)])
def test_the_pages_of_each_floor_of_a_tutorial(play, ways, in_run, all_of_them, first):
    g = play({"tale": TALE}, in_run=in_run, **ways)
    g.later("tale", f"read({first}, 4, {all_of_them})")
    assert g.stand() == pages(600 + first, 601 + first)
    assert g.of("tale", "at") == first + 1
    # These floors rest on what has been seen working in the real game: the pages are opened in the middle of what the game has, as
    # on the first floor, and none of them ever gets another number.
    assert g.real[1:3] == (6, 6)
    assert g.stand(LEFT) == pages(600 + first, 601 + first), "the mod holds the reader here"
    assert g.stand(RIGHT) == pages(602 + first, 603 + first)
    assert g.of("tale", "at") == first + 3
    assert g.stand(LEFT) == pages(600 + first, 601 + first)
    assert g.stand(RIGHT) == pages(602 + first, 603 + first)
    assert g.stand(RIGHT) == [], "the mod closes the book behind the last page of the floor"
    assert g.ask("renumbered") == 0
    assert [got for chapter, _, got, _ in g.lists if chapter == STORY] == [8]
    g.check()


@pytest.mark.parametrize("ways", WAYS)
def test_a_book_that_is_opened_from_inside_another_chapter(play, ways):
    """The mod opens its story in the callback for the journal's own first pair, so one chapter loads inside the other."""
    g = play({"tale": TALE}, **ways)
    g.later("tale", "found = { 13, 4, 16 }")
    g.frame()
    assert g.stand(BUTTON) == pages(613, 614)
    assert g.of("tale", "at") == 14
    assert g.stand(RIGHT) == pages(615, 616)
    assert g.stand(RIGHT) == []
    g.check()


def test_one_floor_after_the_other(play):
    """Each opening has a window of its own, and none is left over from the one before."""
    g = play({"tale": TALE})
    for all_of_them, first in [(8, 1), (8, 5), (12, 9), (16, 13), (20, 17), (20, 1), (12, 9)]:
        g.later("tale", f"read({first}, 4, {all_of_them})")
        assert g.stand() == pages(600 + first, 601 + first)
        assert g.stand(RIGHT) == pages(602 + first, 603 + first)
        assert g.of("tale", "at") == first + 3
        assert g.stand(RIGHT) == []
    g.do("held = nil")
    g.later("tale", "held, many = nil, 20")
    g.frame()
    assert g.from_menu(STORY) == pages(601, 602), "picked in the menu it opens at the first page again"
    assert g.of("tale", "at") == 2
    g.check()


@pytest.mark.parametrize("asks", ["POST_UPDATE", "GUIFRAME", "PRE_UPDATE", "GAMEFRAME", "FRAME"])
def test_a_book_can_be_opened_from_any_callback(play, asks):
    g = play({"tale": TALE}, asks=asks)
    if asks == "FRAME":
        g.do("state.screen, state.screen_next = SCREEN.LEVEL, SCREEN.LEVEL") # (it comes on floors only)
    g.later("tale", "read(13, 8, 20)")
    assert g.stand() == pages(613, 614)
    assert g.stand(RIGHT) == pages(615, 616)
    assert g.stand(RIGHT) == pages(617, 618)
    assert g.stand(RIGHT) == pages(619, 620)
    assert g.stand(RIGHT) == []
    g.check()


# -------------------------------------------------------------------- any mod, any chapter


@pytest.mark.parametrize("chapter, had", [(3, 16), (4, 38), (5, 78), (6, 54), (7, 28), (8, 8)])
@pytest.mark.parametrize("more", [2, 6, 40])
def test_any_chapter_with_any_numbers(play, chapter, had, more):
    """Nothing in it knows a chapter, a number to begin with or how many there are."""
    g = play({"mod": book(chapter, count_up(4242, had + more))})
    last = had + more
    for page in (2, had, had + 2, last):
        g.later("mod", f"show_journal({chapter}, {page})")
        assert g.stand() == pages(4241 + page, 4242 + page)
        assert g.of("mod", "game_manager.journal_ui.current_page") == page
        if page > 2:
            assert g.stand(LEFT) == pages(4239 + page, 4240 + page)
            assert g.of("mod", "game_manager.journal_ui.flipping_to_page") == page - 2
            g.stand(RIGHT)
        if page < last:
            assert g.stand(RIGHT) == pages(4243 + page, 4244 + page)
        g.stand(BACK)
    g.check()


@pytest.mark.parametrize("ways", WAYS)
def test_a_chapter_with_room_for_four(play, ways):
    """There is no pair to spare on both sides then. All pages can be opened and read on from there, and what is before the opened pair
    is the journal's own first one."""
    g = play({"mod": book(FEATS, count_up(600, 12))}, **ways)
    assert g.from_menu(FEATS) == pages(601, 602)
    for left in range(3, 12, 2):
        assert g.stand(RIGHT) == pages(600 + left, 601 + left)
        assert g.of("mod", "game_manager.journal_ui.current_page") == left + 1
    assert g.stand(RIGHT) == pages(611, 612)
    for page in range(2, 13, 2):
        g.stand(BACK)
        g.later("mod", f"show_journal({FEATS}, {page})")
        assert g.stand() == pages(599 + page, 600 + page)
        if page < 12:
            assert g.stand(RIGHT) == pages(601 + page, 602 + page)
        for _ in range(3):
            if g.ask("journal.chapter_shown") == FEATS:
                g.stand(LEFT)
    g.check()


def test_a_chapter_with_room_for_two(play):
    """It has the pair that was opened, and nowhere to go from there. (No mod is known that does this.)"""
    g = play({"mod": book(TRAPS, count_up(600, 12))})
    g.do(f"built[{TRAPS}] = 2")
    for page in range(2, 13, 2):
        g.later("mod", f"show_journal({TRAPS}, {page})")
        assert g.stand() == pages(599 + page, 600 + page)
        assert g.of("mod", "game_manager.journal_ui.current_page") == page
        assert g.stand(RIGHT) == pages(599 + page, 600 + page)
        g.stand(BACK)
    g.do(f"built[{TRAPS}] = 1")                         # (and with half a pair of its own the game gets no more than that)
    g.later("mod", f"show_journal({TRAPS}, 0)")
    g.frame()
    assert g.lists[-1][:3] == (TRAPS, 1, 1)


@pytest.mark.parametrize("chapter", [1, 10, 11])
@pytest.mark.parametrize("page", [0, 2, 6, 12])
def test_a_chapter_whose_page_nobody_writes_down(play, chapter, page):
    """show_journal has a page for the chapters 3 to 9 only. The others open at their beginning, whatever page the mod says."""
    seen = []
    for hosted in (False, True):
        g = play({"mod": book(chapter, count_up(600, 20))}, hosted=hosted, endless=not hosted)
        g.do(f"built[{chapter}] = 8")
        g.later("mod", f"show_journal({chapter}, {page})")
        seen.append([g.stand()] + [g.stand(RIGHT) for _ in range(11)])
    assert seen[0] == seen[1]
    assert seen[1][0] == pages(601, 602) and seen[1][-1] == pages(619, 620)


EXAMPLE = """
-- (examples/custom_journal_pages.lua of Overlunky)
set_callback(function(chapter) if chapter == JOURNALUI_PAGE_SHOWN.FEATS then return true end end, ON.PRE_LOAD_JOURNAL_CHAPTER)
set_callback(function(chapter, pages)
    if chapter == JOURNALUI_PAGE_SHOWN.BESTIARY then
        table.insert(pages, 100)
        table.insert(pages, 101)
        return pages
    end
    if chapter == JOURNALUI_PAGE_SHOWN.PEOPLE then
        table.remove(pages, 4)
        table.insert(pages, 4, 110)
        return pages
    end
end, ON.POST_LOAD_JOURNAL_CHAPTER)
"""


@pytest.mark.parametrize("ways", WAYS)
def test_overlunkys_own_example(play, ways):
    """It adds two pages to the game's own 78. Those cannot get other numbers, because the game has drawn on them already, so
    turning the pages ends at the 78th. The two new ones are there when they are opened."""
    g = play({"example": EXAMPLE}, **ways)
    assert g.from_menu(BESTIARY) == ["game 2", "game 3"]
    for page in range(4, 80, 2):
        assert g.stand(RIGHT) == [f"game {page}", f"game {page + 1}"]
    assert g.stand(RIGHT) == ["game 78", "game 79"]
    g.stand(BACK)
    g.later("example", f"show_journal({BESTIARY}, 80)")
    assert g.stand() == pages(100, 101)
    assert g.of("example", "game_manager.journal_ui.current_page") == 80
    assert g.stand(LEFT) == ["game 78", "game 79"]
    g.stand(BACK)
    assert g.from_menu(PEOPLE) == ["game 2", "game 3"]
    assert g.stand(RIGHT) == ["game 4", "110"]
    g.stand(BACK)
    g.later("example", f"show_journal({FEATS}, 2)")
    assert g.stand() == ["game 0", "game 1"], "a chapter that a mod does not let load"
    g.check()


@pytest.mark.parametrize("n", [2, 4, 6, 8])
def test_a_list_that_is_no_longer_than_the_games_goes_through_as_it_is(play, n):
    g = play({"mod": book(STORY, "mine", f"mine = {count_up(500, n)} was = table.concat(mine, ' ')")})
    assert g.from_menu(STORY) == pages(501, 502)
    assert g.lists[-1] == (STORY, 8, n, [500 + i for i in range(1, n + 1)])
    for page in range(4, n + 1, 2):
        assert g.stand(RIGHT) == pages(499 + page, 500 + page)
    assert g.ask("ModHost.journalWindow") is None
    assert g.ask("renumbered") == 0 and g.of("mod", "table.concat(mine, ' ') == was")
    g.check()


def test_never_a_page_more_than_the_game_has_built(play):
    """The one rule, for every number of pages of the game's own up to 12 and every list up to twice that and a bit, wherever it is opened.
    And the page that is opened is always one that is there, on the side that the mod means it to be on."""
    for word in (None, "restore"):
        g = play({"mod": "many = 0\n" + book(STORY, "(function() local list = {} for i = 1, many do list[i] = 600 + i end return list end)()")},
                 files={} if word is None else {"mo_nojournalpages.on": word})
        wrong = g.ask("""function(env, restore)
            local first, wrong, tried = math.huge, {}, 0
            for id, one in pairs(callbacks) do -- (the mod's. A probe of ours can come after it)
                if one.event == ON.POST_LOAD_JOURNAL_CHAPTER then first = math.min(first, id) end
            end
            local fn = callbacks[first].fn
            for had = 0, 12 do
                for many = 0, 27 do
                    for page = 0, many + 3 do
                        local own = {}
                        for i = 1, had do own[i] = i + 1 end
                        env.many = many
                        ModHost.pendingJournalOpen = page > 0 and { chapter = 8, page = page } or nil
                        local got = fn(8, { table.unpack(own) })
                        tried = tried + 1
                        local w = ModHost.journalWindow
                        local n = #got
                        local there = many == 0 and had or n -- (an empty list leaves the game its own)
                        local ok = n <= had and (restore or n == math.min(many, had) or many > had and had % 2 == 1 and n == had - 1)
                        if w ~= nil then
                            local at = math.min(page, w.last) - w.offset
                            ok = ok and w.offset % 2 == 0 and w.offset + w.size <= w.last + had % 2
                            if page >= 2 then ok = ok and at >= 1 and at <= there + there % 2 end
                            for i = 1, n do
                                ok = ok and (restore and got[i] == i + 1 or got[i] == w.list[w.offset + i])
                            end
                        elseif not restore and many <= had then
                            for i = 1, n do ok = ok and got[i] == 600 + i end
                        end
                        if not ok then wrong[#wrong + 1] = string.format("%d built, %d in the list, opened at %d: %d", had, many, page, n) end
                    end
                end
            end
            ModHost.pendingJournalOpen = nil
            return tried .. " " .. table.concat(wrong, ", ")
        end""")(g.envs["mod"], word == "restore")
        assert str(wrong) == "6370 ", str(wrong)[:600]


def test_a_chapter_for_which_the_game_builds_nothing(play):
    """As far as this made-up game goes that is the journal's own first pair. There is no room for a mod's pages in it."""
    g = play({"mod": book(2, count_up(600, 4))})
    assert g.stand(BUTTON) == ["game 0", "game 1"]
    assert not g.lists and any("the game has built 0. It gets none of them" in s for s in g.said)
    g.ask("pick")(STORY)
    assert g.stand() == ["game 2", "game 3"]
    g.check()


def test_the_mods_own_table_is_never_changed(play):
    g = play({"mod": book(STORY, "mine", f"mine = {count_up(500, 20)} was = table.concat(mine, ' ')")})
    for _ in range(2):
        assert g.from_menu(STORY) == pages(501, 502)
        for page in range(4, 22, 2):
            assert g.stand(RIGHT) == pages(499 + page, 500 + page)
        g.stand(BACK)
    assert g.of("mod", "table.concat(mine, ' ') == was")
    g.check()


@pytest.mark.parametrize("returned", ["nil", "{}", "'twenty'", "20", "true", "{ 'a', 'b' }", "{ {} }", "io.stdout", "function() end"])
def test_what_is_no_list_of_numbers_leaves_the_games_own_pages(play, returned):
    """(Overlunky reads whatever is no table as if it were one if it is userdata, and that closes the game.)"""
    g = play({"mod": book(STORY, returned)})
    assert g.from_menu(STORY) == ["game 2", "game 3"]
    assert g.of("mod", "game_manager.journal_ui.current_page") == 2
    assert g.stand(RIGHT) == ["game 4", "game 5"]
    assert not g.lists
    g.check()


@pytest.mark.parametrize("numbers", [
    "{ 601.0, 602.0, 603.0, 604.0, 605.0, 606.0, 607.0, 608.0, 609.0, 610.0 }",
    "{ 601, 'x', 602, {}, 603, true, 604, 605, 606, 607, 608, 609, 610 }",
    "{ 601, 602, x = 603, 604, y = 605, 606, z = 607, 608, 609, 610, 611, 612 }",
    "{ 1.5, -3, 2^40, 1/0, 0, 1, 7.25, 8, 9, 10, 11, 12 }",
    "{ 601, 601, 601, 601, 601, 601, 601, 601, 601, 601, 601, 601 }",
    "{ 2, 2, 2, 2, 2, 2, 2, 2, 2, 2 }",
])
def test_odd_things_in_a_long_list(play, numbers):
    """Only the numbers count, in the order in which Overlunky finds them."""
    g = play({"mod": book(STORY, numbers)})
    whole = g.of("mod", "(function(l) local n = 0 for _, v in next, l do if type(v) == 'number' then n = n + 1 end end return n end)(%s)" % numbers)
    g.from_menu(STORY)
    assert g.lists[-1][2] == 8
    for _ in range(whole // 2 + 2):
        g.stand(RIGHT)
        g.stand(RIGHT)
        g.stand(LEFT)
    for page in (2, 8, 10, whole):
        g.later("mod", f"show_journal({STORY}, {page})")
        g.stand()
        assert g.of("mod", "game_manager.journal_ui.current_page") == page
    g.check()


@pytest.mark.parametrize("n", [9, 11, 21])
def test_a_long_list_with_an_odd_number_of_pages(play, n):
    """The game draws two pages at a time, so there has to be one beside the last. It is an empty one."""
    g = play({"mod": book(STORY, count_up(600, n))})
    g.from_menu(STORY)
    for left in range(1, n, 2):
        assert g.shown == pages(600 + left, 601 + left)
        g.stand(RIGHT)
    assert g.shown[0] == str(600 + n)
    blank = int(g.shown[1])
    assert 9 < blank < 600, "none that the game draws something on, and none of the mod's"
    assert g.stand(RIGHT)[0] == str(600 + n)
    g.later("mod", f"show_journal({STORY}, {n + 1})")
    assert g.stand() == pages(600 + n, blank)
    g.check()


@pytest.mark.parametrize("n, page, shown", [(8, 12, (607, 608)), (4, 8, (603, 604)), (20, 30, (619, 620)), (20, 4000, (619, 620))])
def test_a_page_that_the_mods_own_list_has_not_got(play, n, page, shown):
    """Overlunky writes down whatever page it is told, and the game closes at one that is not there."""
    g = play({"mod": book(STORY, count_up(600, n))})
    g.later("mod", f"show_journal({STORY}, {page})")
    assert g.stand() == pages(*shown)
    assert g.of("mod", "game_manager.journal_ui.current_page") == n
    g.check()


WALKS = ["L", "R", "LL", "RR", "LR", "RL", "LLR", "RRL", "RRR", "LLL", "LRLR", "RLRL"]


def turned(g, page, walk, chapter=STORY):
    """The mod opens this page and the reader turns them. What is there and what the mod reads after each step, and why the game has closed if it has."""
    g.later("mod", f"show_journal({chapter}, {page})")
    trail = []
    try:
        for step in " " + walk:
            shown = g.stand() if step == " " else g.stand(LEFT if step == "L" else RIGHT)
            trail.append((shown, g.of("mod", "game_manager.journal_ui.current_page")))
            if g.ask("journal.chapter_shown") != chapter:
                break
        if g.real[0] != 0:
            g.stand(BACK)
    except Exception:
        assert g.ask("over") is not None
        trail.append("closed")
    return trail


@pytest.mark.parametrize("had", [8, 10, 16])
@pytest.mark.parametrize("many", [12, 20])
def test_an_odd_page_is_turned_as_in_a_game_that_takes_any_list(play, had, many):
    """Overlunky says "use even page numbers only". Whoever does not gets half of one pair and half of the next, and the game goes on from there by two
    as well. With the third page of the game's own shown it goes back to its first, which is none of the mod's."""
    if many <= had:
        return
    mod = {"mod": book(STORY, count_up(600, many))}
    ideal, g = play(mod, hosted=False, endless=True), play(mod)
    for game in (ideal, g):
        game.do(f"built[{STORY}] = {had}")
    seen = 0
    for page in range(1, many, 2):
        for walk in WALKS:
            there = turned(ideal, page, walk)
            if there[-1] == "closed":               # (at the end of the list, where that game has no pair for an odd page either)
                ideal = play(mod, hosted=False, endless=True)
                ideal.do(f"built[{STORY}] = {had}")
                continue
            assert turned(g, page, walk) == there, (page, walk)
            seen += 1
    assert seen > 40
    g.check()


def test_a_window_does_not_move_as_a_page_is_opened(play):
    """An odd page has room on both sides from the start as well."""
    g = play({"mod": book(STORY, count_up(600, 20))})
    for page in range(1, 21):
        g.later("mod", f"show_journal({STORY}, {page})")
        g.stand()
        assert g.ask("renumbered") == 0, page
        g.stand(BACK)
    g.check()


@pytest.mark.parametrize("had", [2, 4, 6])
def test_an_odd_page_where_there_is_little_room(play, had):
    """There is no room for a pair on each side then, and with two steps to the right the game would be behind the end of its list. So it is the
    pair that this page is the left one of."""
    g = play({"mod": book(STORY, count_up(600, 20))})
    g.do(f"built[{STORY}] = {had}")
    for page in range(1, 20, 2):
        for walk in WALKS:
            trail = turned(g, page, walk)
            assert trail[0] == (pages(600 + page, 601 + page), page + 1), (page, walk)
            assert trail == turned(g, page + 1, walk), (page, walk)
    g.check()


@pytest.mark.parametrize("how", ["show_journal({c}, {p})", "force_journal({c}, {p}) toggle_journal()",
                                 "show_journal({c}, 2) game_manager.journal_ui.current_page = {p} game_manager.journal_ui.flipping_to_page = {p}"])
def test_an_odd_page_among_the_games_own(play, how):
    """A list with some of the game's own pages has a window that stays where it is. The reader can come to its end, and an odd page has none there."""
    for page in (1, 3, 9, 77, 79, 81):
        g = play({"example": EXAMPLE.replace("table.insert(pages, 101)", "table.insert(pages, 101) for i = 1, 8 do pages[#pages + 1] = 200 + i end")})
        g.later("example", how.format(c=BESTIARY, p=page))
        g.stand()
        for _ in range(45):
            g.stand(RIGHT)
        assert g.of("example", "game_manager.journal_ui.current_page") % 2 == 0
        for _ in range(45):
            if g.ask("journal.chapter_shown") == BESTIARY:
                g.stand(LEFT)
        g.check()


# -------------------------------------------------------------------- more than one mod


@pytest.mark.parametrize("salt", range(6))
@pytest.mark.parametrize("other, wins", [
    ("nil", (105, 106, 6)), ("'text'", (105, 106, 6)),
    (count_up(900, 12), (905, 906, 6)), (count_up(900, 8), (905, 906, 6)), (count_up(900, 4), (903, 904, 4)), ("{}", ("game 6", "game 7", 6)),
])
def test_two_mods_on_one_chapter(play, salt, other, wins):
    """The list that is returned last stands, and nobody can count on which one that is. Whichever it is, the numbers that the mods
    read are those of that list."""
    g = play({"one": book(STORY, count_up(100, 20)), "other": book(STORY, other)}, salt=salt)
    g.later("one", f"show_journal({STORY}, 6)")
    shown = g.stand()
    outcomes = [pages(105, 106), pages(*wins[:2])]
    assert shown in outcomes
    page = 6 if shown == outcomes[0] else wins[2]
    for mod in ("one", "other"):
        assert g.of(mod, "game_manager.journal_ui.current_page") == page
    if shown == outcomes[0]:
        for left in range(107, 120, 2):
            assert g.stand(RIGHT) == pages(left, left + 1)
    g.check()


def test_a_page_beyond_the_list_that_won(play):
    """One mod opens page 14 of its 20, and the list of the other one, which has 4, comes after it. Or none at all."""
    for salt in range(6):
        for other in (count_up(900, 4), "{}"):
            g = play({"one": book(STORY, count_up(100, 20)), "other": book(STORY, other)}, salt=salt)
            g.later("one", f"show_journal({STORY}, 14)")
            assert g.stand() in (pages(113, 114), pages(903, 904), ["game 8", "game 9"])
            g.check()


@pytest.mark.parametrize("word", [None, "", "restore"])
@pytest.mark.parametrize("returned", [count_up(600, 8), count_up(600, 6), count_up(600, 20), count_up(600, 2), "{}", "pages"])
def test_a_chapter_inside_another_one(play, returned, word):
    """A mod opens a chapter with 4 pages from inside its callback for one with 8, and then returns its 8. The game has 4 at that time."""
    g = play({"mod": f"""
        set_callback(function(chapter, pages)
            if chapter == {STORY} then
                if not inside then
                    inside = true
                    show_journal({FEATS}, 2)
                    inside = false
                end
                return {returned}
            end
        end, ON.POST_LOAD_JOURNAL_CHAPTER)"""}, files={} if word is None else {"mo_nojournalpages.on": word})
    g.later("mod", f"show_journal({STORY}, 6)")
    g.stand()
    for _ in range(4):
        g.stand(RIGHT)
    g.check()


# -------------------------------------------------------------------- what the mod reads and writes


@pytest.mark.parametrize("ways", WAYS)
@pytest.mark.parametrize("page", [2, 4, 8, 10, 14, 20])
def test_a_mod_can_turn_to_a_page_by_itself(play, ways, page):
    g = play({"mod": book(STORY, count_up(600, 20))}, **ways)
    g.from_menu(STORY)
    g.later("mod", f"local ui = game_manager.journal_ui ui.current_page = {page} ui.flipping_to_page = {page}")
    assert g.stand() == pages(599 + page, 600 + page)
    assert g.of("mod", "game_manager.journal_ui.current_page") == page
    assert g.of("mod", "game_manager.journal_ui.flipping_to_page") == page
    if page < 20:
        assert g.stand(RIGHT) == pages(601 + page, 602 + page)
    if page > 2:
        g.stand(LEFT)
        g.stand(LEFT)
        assert g.of("mod", "game_manager.journal_ui.current_page") == (page - 2 if page < 20 else page - 4)
    g.check()


@pytest.mark.parametrize("ways", WAYS)
@pytest.mark.parametrize("page", [4, 8, 10, 14, 20, 26])
def test_a_mod_can_say_the_page_while_the_book_still_opens(play, ways, page):
    """It opens at the beginning, and the mod writes down another page at once. It reads that one from then on, and it is there as
    soon as the journal stands still."""
    g = play({"mod": book(STORY, count_up(600, 20))}, **ways)
    g.later("mod", f"""show_journal({STORY}, 2)
        local ui = game_manager.journal_ui
        ui.current_page = {page}
        ui.flipping_to_page = {page}
        note(ui.current_page, ui.flipping_to_page)""")
    page = min(page, 20)                            # there are no more
    g.stand()
    assert g.notes == [f"{page} {page}"]
    assert g.stand() == pages(599 + page, 600 + page)
    assert g.of("mod", "game_manager.journal_ui.current_page") == page
    g.check()


@pytest.mark.parametrize("ways", WAYS)
def test_a_mod_can_turn_a_page_as_the_game_does(play, ways):
    """With the picture of a page that turns: it says where to and that it turns."""
    g = play({"mod": book(STORY, count_up(600, 20))}, **ways)
    g.later("mod", f"show_journal({STORY}, 12)")
    assert g.stand() == pages(611, 612)
    g.later("mod", """local ui = game_manager.journal_ui
        ui.flipping_to_page, ui.state, ui.page_timer = ui.current_page + 2, JOURNALUI_STATE.FLIPPING_RIGHT, 3
        note(ui.current_page, ui.flipping_to_page)""")
    assert g.stand() == pages(613, 614)
    assert g.notes == ["12 14"]
    assert g.of("mod", "game_manager.journal_ui.current_page") == 14
    g.check()


@pytest.mark.parametrize("menu_first", [True, False])
@pytest.mark.parametrize("theirs", ["ui.pages[#ui.pages].page_number = 777", "ui.pages[#ui.pages - 7].page_number = 777"])
def test_pages_that_somebody_else_has_changed_stay_as_they_are(play, menu_first, theirs):
    """Whoever writes other numbers on the pages means something by it. Then the window stays where it is, and that is said once."""
    g = play({"mod": book(STORY, count_up(600, 20))}, menu_first=menu_first)
    assert g.from_menu(STORY) == pages(601, 602)
    g.later("mod", "local ui = game_manager.journal_ui " + theirs)
    g.stand()
    changed = g.ask("renumbered")
    seen = [g.shown] + [g.stand(RIGHT) for _ in range(5)] + [g.stand(LEFT) for _ in range(2)]
    if "7]" in theirs:
        assert seen[0] == pages(777, 602) and seen[3:] == [pages(607, 608)] * 3 + [pages(605, 606), pages(603, 604)]
    else:
        assert seen[0] == pages(601, 602) and seen[3:] == [pages(607, 777)] * 3 + [pages(605, 606), pages(603, 604)]
    assert g.ask("renumbered") == changed
    assert len([s for s in g.said if "They stay as they are" in s]) == 1
    g.check()


@pytest.mark.parametrize("salt", range(4))
@pytest.mark.parametrize("n", [2, 6, 8])
def test_another_script_whose_list_the_game_takes(play, salt, n):
    """Playlunky can run a script that nobody hosts beside us, and its list may be the one that stands. We know nothing of that, and its
    pages must not get the numbers of ours."""
    g = play({"mod": book(STORY, count_up(600, 20))}, salt=salt)
    g.do("""set_callback(function(chapter)
            if chapter == %d then local list = {} for i = 1, %d do list[i] = 900 + i end return list end
        end, ON.POST_LOAD_JOURNAL_CHAPTER)""" % (STORY, n))
    g.from_menu(STORY)
    ours = g.shown == pages(601, 602)
    for left in range(3, 10, 2):
        g.stand(RIGHT)
        if not ours:
            assert g.shown == pages(*((900 + left, 901 + left) if left < n else (899 + n, 900 + n)))
    assert ours or g.ask("renumbered") == 0
    g.check()


@pytest.mark.parametrize("ways", WAYS)
@pytest.mark.parametrize("page", [2, 6, 14, 20])
def test_another_page_of_the_book_that_is_open(play, ways, page):
    """show_journal with the journal open on that chapter: it is loaded anew, unless a mod does not let it. Then the pages that are there stay
    and the page is written down all the same."""
    for blocked in (False, True):
        g = play({"mod": book(STORY, count_up(600, 20), """
            set_callback(function() return blocked end, ON.PRE_LOAD_JOURNAL_CHAPTER)""")}, **ways)
        g.later("mod", f"show_journal({STORY}, 4)")
        assert g.stand() == pages(603, 604)
        g.later("mod", f"blocked = {str(blocked).lower()} show_journal({STORY}, {page})")
        assert g.stand() == pages(599 + page, 600 + page)
        assert g.of("mod", "game_manager.journal_ui.current_page") == page
        g.check()


@pytest.mark.parametrize("ways", WAYS)
@pytest.mark.parametrize("popup_first", [False, True])
@pytest.mark.parametrize("page", [4, 8, 10, 14, 20, 24])
def test_a_page_that_the_journal_button_opens(play, ways, popup_first, page):
    """force_journal: the button opens the journal on that page, until the mod says otherwise."""
    g = play({"mod": book(STORY, count_up(600, 20))}, popup_first=popup_first, **ways)
    g.later("mod", f"force_journal({STORY}, {page})")
    g.frame()
    shown = min(page, 20)
    for _ in range(2):
        assert g.stand(BUTTON) == pages(599 + shown, 600 + shown)
        assert g.of("mod", "game_manager.journal_ui.current_page") == shown
        assert g.of("mod", "game_manager.save_related.journal_popup_ui.entry_to_show") == page
        if shown > 2:
            assert g.stand(LEFT) == pages(597 + shown, 598 + shown)
        assert g.stand(BUTTON) == []
    g.later("mod", "force_journal(JOURNALUI_PAGE_SHOWN.JOURNAL, 0)")
    g.frame()
    assert g.stand(BUTTON) == ["game 0", "game 1"]
    g.check()


def test_a_page_of_the_games_own_that_the_button_opens(play):
    """The game does the same by itself when somebody has found something new. There is nothing to do for a mod's list there."""
    g = play({"example": EXAMPLE})
    g.later("example", f"force_journal({BESTIARY}, 60)")
    g.frame()
    assert g.stand(BUTTON) == ["game 60", "game 61"]
    assert g.stand(RIGHT) == ["game 62", "game 63"]
    g.check()


def test_another_chapter_has_its_own_numbers(play):
    """The window belongs to one chapter. What is read of the others is what the game has."""
    g = play({"mod": book(STORY, count_up(600, 20))})
    g.later("mod", f"show_journal({STORY}, 18)")
    assert g.stand() == pages(617, 618)
    g.later("mod", f"show_journal({TRAPS}, 6)")
    assert g.stand() == ["game 6", "game 7"]
    assert g.of("mod", "game_manager.journal_ui.current_page") == 6
    g.later("mod", "game_manager.journal_ui.current_page = 8 game_manager.journal_ui.flipping_to_page = 8")
    assert g.stand() == ["game 8", "game 9"]
    g.stand(BACK)
    assert g.of("mod", "game_manager.journal_ui.current_page") == 8
    assert g.ask("ModHost.journalWindow") is None, "over with the journal"
    g.check()


def test_a_mod_that_changes_its_mind(play):
    """The next time it leaves the chapter to the game. Nothing of the window from before may be left."""
    g = play({"mod": book(STORY, "mine", f"mine = {count_up(600, 20)}")})
    g.later("mod", f"show_journal({STORY}, 18)")
    assert g.stand() == pages(617, 618)
    g.later("mod", f"mine = nil show_journal({STORY}, 6)")
    assert g.stand() == ["game 6", "game 7"]
    assert g.of("mod", "game_manager.journal_ui.current_page") == 6
    g.check()


LOOKS_AROUND = """
    function around()
        local gm = game_manager
        local ui = gm.journal_ui
        note("the same", tostring(gm == game_manager), tostring(rawequal(ui, ui)))
        note(gm.game_props.input_menu, tostring(gm.game_props.game_has_focus), gm.pause_ui.visibility)
        gm.game_props.input_menu = 7
        gm.save_related.journal_popup_ui.timer = 90
        note(game_manager.game_props.input_menu, game_manager.save_related.journal_popup_ui.timer)
        note(tostring(gm.no_such_thing), tostring(ui.no_such_thing))
        note(ui.state, ui.chapter_shown, ui.current_page, ui.flipping_to_page, ui.max_page_count, ui.fade_timer, ui.page_timer, ui.opacity, #ui.pages)
        for _, name in ipairs({ "arrow_left", "arrow_right", "entire_book", "book_background" }) do
            ui[name].y = ui[name].y + 1
            note(name, ui[name].x, ui[name].y)
        end
        note(pcall(function() gm.no_such_thing = 1 end) and "written" or "refused", pcall(function() ui.no_such_thing = 1 end) and "written" or "refused",
            pcall(function() ui.pages = {} end) and "written" or "refused", pcall(function() ui.current_page = "x" end) and "written" or "refused")
        ui.max_page_count, ui.page_timer = 12, 3
        note(ui.max_page_count, ui.page_timer, ui.pages[1] and ui.pages[1].page_number or "none")
    end"""


@pytest.mark.parametrize("numbers", ["nil", count_up(600, 8), count_up(600, 20)])
def test_the_rest_of_game_manager_is_as_it_was(play, numbers):
    """The same mod run by Playlunky itself, in a game that takes any list, sees the same things."""
    notes = []
    for hosted in (False, True):
        g = play({"mod": book(STORY, numbers, LOOKS_AROUND)}, hosted=hosted, endless=not hosted)
        g.later("mod", "around()")
        g.stand()
        g.later("mod", f"show_journal({STORY}, 2) around()")
        g.stand()
        g.later("mod", "around() game_manager.journal_ui.state = JOURNALUI_STATE.INVISIBLE")
        g.stand()
        assert g.real[0] == 0
        g.later("mod", "around()")
        g.stand()
        notes.append([n for n in g.notes])
        g.check() if hosted else None
    native, ours = notes
    if "20" in numbers.split("do")[0]:                 # how many pages there are is the one thing that is otherwise
        native = [n.replace(" 1 22", " 1 10").replace(" 0 22", " 0 10") for n in native]
    assert ours == native


# -------------------------------------------------------------------- who has opened it


def mods(g):
    """What the rest of this pack is told. inputSync asks because a mod that holds the game may show a menu, which all players share, or a book, which each
    of them reads alone."""
    return g.ask("ModHost.modsJournal()")


def until_it_is_closed(g, whose, button=0):
    """Every picture of it. Closed is what is gone from the screen."""
    g.frame(button)
    for _ in range(200):
        if g.real[0] == 0:
            assert mods(g) is False
            return
        assert mods(g) is whose
        g.frame()
    raise AssertionError("it never closes")


@pytest.mark.parametrize("ways", WAYS)
@pytest.mark.parametrize("opens", [f"show_journal({STORY}, 2)", f"show_journal({STORY}, 14)", f"show_journal({TRAPS}, 4)", "show_journal(2, 0)",
                                   "toggle_journal()", f"force_journal({STORY}, 12) toggle_journal()", f"show_journal({STORY}.0, 6.0)"])
def test_a_journal_that_a_mod_opens(play, ways, opens):
    """It is the mod's from the first moment to the last, whatever the reader does in it, with a list that is longer than the game's and without."""
    for numbers in (count_up(600, 20), count_up(600, 8), "nil"):
        if numbers == "nil" and (" 14)" in opens or " 12)" in opens):
            continue                                    # (the game has not got that page, and closes over it by itself)
        g = play({"mod": book(STORY, numbers)}, **ways)
        assert mods(g) is False
        g.later("mod", opens)
        g.frame()
        assert g.real[0] != 0 and mods(g) is True
        g.stand()
        if g.ask("journal.chapter_shown") == 2:
            g.ask("pick")(STORY)
            assert mods(g) is True, "the player picks a chapter in it"
            g.stand()
        for button in (RIGHT, RIGHT, LEFT):
            g.frame(button)
            assert mods(g) is True
            g.stand()
            assert mods(g) is True
        until_it_is_closed(g, True, BACK)
        g.check()


@pytest.mark.parametrize("ways", WAYS)
@pytest.mark.parametrize("before", ["", f"show_journal({STORY}, 14)", "toggle_journal()"])
def test_a_journal_that_the_player_opens(play, ways, before):
    """It is none of a mod's, whether a mod has opened one before or not. A mod that closes it changes nothing in that."""
    g = play({"mod": book(STORY, count_up(600, 20))}, **ways)
    if before:
        g.later("mod", before)
        g.stand()
        assert mods(g) is True
        until_it_is_closed(g, True, BUTTON)
    for closes in (BACK, BUTTON, "mod"):
        g.frame(BUTTON)
        assert g.real[0] != 0 and mods(g) is False
        g.stand()
        g.ask("pick")(STORY)
        g.stand()
        g.stand(RIGHT)
        assert mods(g) is False
        if closes == "mod":
            g.later("mod", "toggle_journal()")
        until_it_is_closed(g, False, 0 if closes == "mod" else closes)
    g.check()


def test_a_page_that_a_button_opens_for_a_mod_is_the_players(play):
    """force_journal says what the button is to open. It is still the player who presses it."""
    g = play({"mod": book(STORY, count_up(600, 20))})
    g.later("mod", f"force_journal({STORY}, 14)")
    g.frame()
    assert g.stand(BUTTON) == pages(613, 614)
    assert mods(g) is False
    g.check()


@pytest.mark.parametrize("asked", [True, False])
def test_a_journal_that_the_player_opens_again_as_it_fades_out(play, asked):
    """Between the mod's and the player's there is no picture without a journal then."""
    g = play({"mod": book(STORY, count_up(600, 20))}, reopens=True, fade=6)
    g.later("mod", f"show_journal({STORY}, 14)")
    g.stand()
    g.frame(BACK)
    g.frame()
    assert g.real[0] == 5 and (not asked or mods(g) is True)
    g.frame(BUTTON)
    assert g.real[0] == 1 and (not asked or mods(g) is False)
    g.stand()
    assert mods(g) is False
    g.later("mod", f"show_journal({STORY}, 4)")
    g.frame()
    assert mods(g) is True
    g.check()


@pytest.mark.parametrize("salt", range(6))
def test_a_mod_that_closes_it_just_before_the_player_opens_it(play, salt):
    """Whichever of the two callbacks comes first in that picture, ours that looks at it or the mod's that closes it."""
    g = play({"mod": book(STORY, count_up(600, 20))}, reopens=True, fade=6, asks="GUIFRAME", salt=salt)
    g.later("mod", f"show_journal({STORY}, 14)")
    g.stand()
    g.later("mod", "toggle_journal()")
    g.frame()
    assert g.real[0] == 5
    g.frame(BUTTON)
    assert g.real[0] == 1 and mods(g) is False
    g.check()


def test_a_mod_that_opens_it_again_as_it_fades_out(play):
    g = play({"mod": book(STORY, count_up(600, 20))}, reopens=True, fade=6)
    for again in (f"show_journal({STORY}, 14)", "toggle_journal()"):
        for first in (BUTTON, "mod"):
            if first == "mod":
                g.later("mod", "toggle_journal()")
            g.stand(first if first == BUTTON else 0)
            assert mods(g) is (first == "mod")
            g.frame(BACK)
            assert g.real[0] == 5
            g.later("mod", again)
            g.frame()
            assert g.real[0] == 1 and mods(g) is True
            g.stand()
            until_it_is_closed(g, True, BACK)
    g.check()


@pytest.mark.parametrize("ways", WAYS)
def test_a_mod_that_shows_a_page_in_the_journal_that_is_open(play, ways):
    """From then on it shows what the mod wants to be read, as in the game of a player who had it closed. Both have to say the same of it."""
    g = play({"mod": book(STORY, count_up(600, 20))}, **ways)
    g.stand(BUTTON)
    assert mods(g) is False
    g.later("mod", f"show_journal({STORY}, 14)")
    g.frame()
    assert mods(g) is True
    assert g.stand() == pages(613, 614)
    until_it_is_closed(g, True, BACK)
    g.stand(BUTTON)
    assert mods(g) is False
    g.check()


def test_a_chapter_that_does_not_load_opens_nothing(play):
    """Whoever returns true from ON.PRE_LOAD_JOURNAL_CHAPTER keeps it closed, or on what it shows."""
    g = play({"mod": book(STORY, count_up(600, 20), """
        set_callback(function(chapter) return blocked == true or blocked == chapter end, ON.PRE_LOAD_JOURNAL_CHAPTER)""")})
    for what in (f"show_journal({STORY}, 14)", "toggle_journal()"):
        g.later("mod", "blocked = true " + what)
        g.stand()
        assert g.real[0] == 0 and mods(g) is False
    g.later("mod", "blocked = nil")
    g.frame()
    g.stand(BUTTON)
    g.later("mod", f"blocked = {STORY} show_journal({STORY}, 14)")
    g.stand()
    assert g.shown == ["game 0", "game 1"] and mods(g) is False
    g.check()


def test_a_mod_whose_book_takes_the_place_of_the_players(play):
    """The player presses the button, and the mod opens its own from inside that. In a callback before the chapter loads, and in one after it."""
    for more in (f"""set_callback(function(chapter)
            if chapter == 2 and not inside then inside = true show_journal({STORY}, 14) inside = false return true end
        end, ON.PRE_LOAD_JOURNAL_CHAPTER)""", f"""set_callback(function(chapter)
            if chapter == 2 and not inside then inside = true show_journal({STORY}, 14) inside = false end
        end, ON.POST_LOAD_JOURNAL_CHAPTER)"""):
        g = play({"mod": book(STORY, count_up(600, 20), more)})
        assert g.stand(BUTTON) == pages(613, 614)
        assert mods(g) is True
        until_it_is_closed(g, True, BACK)
        g.check()


def test_whichever_mod_it_was(play):
    g = play({"one": book(STORY, count_up(600, 20)), "other": book(TRAPS, count_up(900, 40)), "none": "x = 1"})
    for mod in ("one", "other", "none"):
        g.later(mod, f"show_journal({TRAPS}, 4)")
        g.stand()
        assert mods(g) is True
        until_it_is_closed(g, True, BACK)
    g.check()


@pytest.mark.parametrize("opens", ["show_journal(8)", "show_journal('story', 2)", "show_journal()", "show_journal({}, 2)"])
def test_a_call_that_the_game_refuses(play, opens):
    g = play({"mod": "x = 1"})
    for before in (0, BUTTON):
        g.stand(before)
        g.later("mod", f"note(tostring(pcall(function() {opens} end)))")
        g.frame()
        assert g.notes[-1] == "false" and mods(g) is False
    g.check()


@pytest.mark.parametrize("first", ["game_manager = nil", "game_manager = {}", "game_manager = nil JournalUI = 5",
                                   "game_manager = setmetatable({}, { __index = function() error('no such thing', 0) end })"])
def test_where_nobody_can_read_the_journal(play, first):
    """A mod can still open it, and nobody can tell that it is open. That must not be an error, for the mod or for whoever asks."""
    g = play({"mod": book(STORY, count_up(600, 8))}, first=first)
    for what in (f"show_journal({STORY}, 4)", "toggle_journal()", "toggle_journal()"):
        g.later("mod", what)
        g.frame()
        assert mods(g) is False
    g.stand()
    g.check()


def test_a_journal_that_is_gone_all_at_once(play):
    """A load can take it away without fading it out, and so can a mod."""
    g = play({"mod": "x = 1"})
    g.later("mod", f"show_journal({STORY}, 4)")
    g.stand()
    g.later("mod", "game_manager.journal_ui.state = JOURNALUI_STATE.INVISIBLE")
    g.frame()
    assert mods(g) is False
    g.stand(BUTTON)
    assert mods(g) is False
    g.check()


def test_asking_costs_nothing_while_no_mod_has_opened_one(play):
    """inputSync may ask in every update, and the player may have the journal open all evening."""
    g = play({"mod": "x = 1"})

    def looks():
        before, was = g.ask("looks"), []
        for _ in range(50):
            g.frame()
            was.append(mods(g))
        return g.ask("looks") - before, set(was)

    assert looks() == (0, {False})
    g.stand(BUTTON)
    assert looks() == (0, {False})
    g.stand(BUTTON)
    g.later("mod", f"show_journal({STORY}, 4)")
    g.stand()
    assert looks() == (100, {True}), "one for the picture, and one for whoever asks"
    until_it_is_closed(g, True, BACK)
    assert looks() == (0, {False})
    g.check()


@pytest.mark.parametrize("seed", range(20))
def test_a_random_evening_with_the_journal(play, seed):
    """Whoever opens and closes it, and whenever somebody asks: the answer is what the game itself knows about it."""
    r = random.Random(seed)
    g = play({"mod": book(STORY, count_up(600, r.choice([8, 20])), """
            set_callback(function(chapter) return blocked == chapter end, ON.PRE_LOAD_JOURNAL_CHAPTER)"""), "other": "x = 1"},
             reopens=r.random() < 0.5, salt=seed, **{k: v for k, v in r.choice(WAYS).items() if k != "salt"})
    seen = set()
    for _ in range(900):
        what = r.random()
        if what < 0.03:
            g.later(r.choice(["mod", "other"]), r.choice([
                f"show_journal({STORY}, 6)", f"show_journal({TRAPS}, 2)", "if game_manager.journal_ui.state == 0 then show_journal(2, 0) end",
                "toggle_journal()", "toggle_journal()", f"force_journal({TRAPS}, 4)", "force_journal(2, 0)", "pcall(show_journal, 8)"]))
        elif what < 0.04:
            g.later("mod", r.choice([f"blocked = {STORY}", "blocked = 2", "blocked = nil", "blocked = nil"]))
        press = r.choice([0] * 12 + [BUTTON, BACK, LEFT, RIGHT])
        if g.real[0] == 2 and g.ask("journal.chapter_shown") == 2 and r.random() < 0.1:
            g.ask("pick")(r.choice([STORY, TRAPS]))
        g.frame(press)
        if r.random() < 0.6:
            is_theirs = g.real[0] != 0 and g.ask("whose") == "script"
            assert mods(g) is is_theirs
            seen.add((g.real[0], is_theirs))
    assert len(seen) > 6
    g.check()


# -------------------------------------------------------------------- the switches for tests


@pytest.mark.parametrize("version", ["2.0.0-dev1", "2.0.0"])
@pytest.mark.parametrize("word", ["", "sameids", "SameIds \n", "grow", "banana", "restore"])
def test_the_switch_never_makes_it_worse(play, word, version):
    """mo_nojournalpages.on was the way to play such a mod until now, so somebody may still have it. Whatever is in it, no list is longer than
    the game's own and the mod counts in its own numbers. `restore` gives the game's own pages back, to compare with."""
    g = play({"tale": TALE}, files={"mo_nojournalpages.on": word}, version=version)
    own = word == "restore"
    for all_of_them, first in [(8, 5), (12, 9), (16, 13), (20, 17)]:
        g.later("tale", f"read({first}, 4, {all_of_them})")
        assert g.stand() == (["game 6", "game 7"] if own else pages(600 + first, 601 + first))
        assert g.of("tale", "at") == first + 1
        assert g.stand(RIGHT) == (["game 8", "game 9"] if own else pages(602 + first, 603 + first))
        assert g.stand(RIGHT) == []
    g.later("tale", "held, many = nil, 20")
    g.frame()
    g.from_menu(STORY)
    if not own:
        for left in range(1, 20, 2):
            assert g.shown == pages(600 + left, 601 + left)
            g.stand(RIGHT)
    g.stand(RIGHT)
    g.check()


@pytest.mark.parametrize("n", [2, 4, 8, 20])
@pytest.mark.parametrize("page", [2, 6, 8, 14])
def test_restore_has_all_of_the_games_own_pages(play, n, page):
    """Also where the mod's list is the shorter one."""
    g = play({"mod": book(STORY, count_up(600, n))}, files={"mo_nojournalpages.on": "restore"})
    g.from_menu(STORY)
    assert g.lists[-1] == (STORY, 8, 8, list(range(2, 10)))
    for left in range(2, 10, 2):
        assert g.shown == [f"game {left}", f"game {left + 1}"]
        g.stand(RIGHT)
    g.stand(BACK)
    g.later("mod", f"show_journal({STORY}, {page})")
    shown = g.stand()
    if page <= 8:
        assert shown == [f"game {page}", f"game {page + 1}"]
        assert g.of("mod", "game_manager.journal_ui.current_page") == page
    g.check()


@pytest.mark.parametrize("files", [{}, {"mo_journalprobe.on": ""}, {"mo_nowrap.on": ""}, {"mo_nodeterminism.on": ""},
                                   {"mo_nowrap.on": "", "mo_nodeterminism.on": ""}, {"mo_trace.on": ""}])
@pytest.mark.parametrize("in_run", [False, True], ids=["alone", "in a room"])
def test_it_needs_no_switch_and_none_takes_it_away(play, files, in_run):
    g = play({"tale": TALE}, files=files, in_run=in_run)
    g.later("tale", "read(13, 4, 16)")
    assert g.stand() == pages(613, 614)
    assert g.of("tale", "at") == 14
    assert g.stand(RIGHT) == pages(615, 616)
    assert g.stand(RIGHT) == []
    g.check()


def test_a_released_build_does_the_same_and_writes_no_file(play):
    g = play({"tale": TALE}, version="2.0.0")
    g.later("tale", "read(9, 4, 12)")
    assert g.stand() == pages(609, 610)
    g.stand(BACK)
    g.later("tale", "held, many = nil, 20")
    g.frame()
    g.from_menu(STORY)
    for left in range(1, 20, 2):
        assert g.shown == pages(600 + left, 601 + left)
        g.stand(RIGHT)
    g.check()
    assert not (g.folder / "mo_journal.txt").exists()


def test_what_is_written_down(play):
    """Before the game gets the list, so that the file has it should the game close there."""
    g = play({"tale": TALE})
    g.later("tale", "read(9, 4, 12)")
    g.frame()
    line = [s for s in g.said if "journal chapter 8" in s]
    assert len(line) == 1, g.said
    assert "12 pages" in line[0] and "8" in line[0] and "5 to 12" in line[0] and "page 10" in line[0]
    assert line[0] in (g.folder / "mo_journal.txt").read_text(encoding="utf-8")


def test_a_list_of_the_usual_size_is_not_worth_a_line(play):
    g = play({"tale": TALE})
    g.later("tale", "read(5, 4, 8)")
    g.stand()
    assert not [s for s in g.said if "journal chapter 8" in s]


@pytest.mark.parametrize("log", ["DesyncLog = nil", "DesyncLog.earlyEvent = function() error('no log', 0) end"])
def test_the_pages_do_not_need_the_log(play, log):
    g = play({"tale": TALE})
    g.do(log)
    g.later("tale", "read(9, 4, 12)")
    assert g.stand() == pages(609, 610)
    assert g.of("tale", "at") == 10
    g.check()


@pytest.mark.parametrize("page", [2, 6, 14, 20])
def test_a_fault_of_ours_leaves_the_games_own_pages(play, page):
    """And the mod's page is not opened then: the game has not got it."""
    g = play({"tale": TALE})
    g.do("""local real, calls = table.move, 0
        function table.move(...)
            calls = calls + 1
            if calls == 3 then error("broken on purpose", 0) end      -- (the numbers of two chapters are copied before it)
            return real(...)
        end""")
    g.later("tale", f"show_journal({STORY}, {page})")
    first = min(page, 8)
    shown = g.stand()
    assert any("broken on purpose" in s for s in g.said), g.said
    assert shown == [f"game {first}", f"game {first + 1}"]
    assert g.of("tale", "game_manager.journal_ui.current_page") == first
    for button in (RIGHT, RIGHT, RIGHT, RIGHT, LEFT, LEFT):
        g.stand(button)
    g.stand(BACK)
    assert g.from_menu(STORY) == pages(601, 602), "the next time it is as it should be"
    g.check()


# -------------------------------------------------------------------- what it costs


def test_nothing_looks_at_the_journal_while_no_window_is_there(play):
    g = play({"mod": book(STORY, "mine", f"mine = {count_up(600, 20)}")})
    g.frame()
    before = g.ask("looks")
    for _ in range(50):
        g.frame()
    assert g.ask("looks") == before
    g.of("mod", "(function() mine = nil end)()")
    g.from_menu(STORY)                                 # the game's own pages
    before = g.ask("looks")
    for _ in range(50):
        g.frame()
    assert g.ask("looks") == before
    g.of("mod", f"(function() mine = {count_up(600, 20)} end)()")
    g.stand(BACK)
    g.from_menu(STORY)
    before = g.ask("looks")
    for _ in range(50):
        g.frame()
    assert 0 < g.ask("looks") - before <= 50, "one look in each picture, as long as it is open"
    g.stand(BACK)
    g.frame()
    before = g.ask("looks")
    for _ in range(50):
        g.frame()
    assert g.ask("looks") == before
    g.check()


def test_no_callback_comes_or_goes_with_a_book(play):
    """A list of callbacks that changes while the game goes through it would be one more thing that nobody has tried."""
    g = play({"tale": TALE})
    g.frame()
    before = g.ask("nextId")
    g.later("tale", "read(13, 4, 16)")
    g.stand()
    g.stand(RIGHT)
    g.stand(RIGHT)
    assert g.ask("nextId") == before and not list(g.ask("cleared").values())
    g.check()


# -------------------------------------------------------------------- the same as in a game that takes any list


def random_evening(r):
    """A mod with one or two books, what it does at which picture, and what the player presses."""
    books, does, presses = {}, {}, {}
    for chapter in r.sample([3, 5, 7, 8], r.choice([1, 2])):
        books[chapter] = r.choice([2, 4, 6, 8, 10, 12, 14, 16, 20, 20, 30, 44, 90])
    at = r.randint(2, 20)
    while at < 260:
        chapter = r.choice(list(books))
        page = r.randrange(2, books[chapter] + 1, 2)
        what = r.random()
        if what < 0.7:
            does[at] = f"if game_manager.journal_ui.state == 0 then show_journal({chapter}, {page}) end"
        elif what < 0.8:
            does[at] = f"show_journal({chapter}, {page})"
        elif what < 0.9:
            does[at] = f"force_journal({chapter}, {page})"
        else:
            does[at] = "force_journal(2, 0)"
        at += r.randint(8, 60)
    at = r.randint(2, 30)
    while at < 260:
        presses[at] = r.choice([BUTTON, RIGHT, RIGHT, RIGHT, RIGHT, LEFT, LEFT, LEFT, BACK, "pick"])
        at += r.choice([1, 2, 5, 9, 14])
    # (never both on one event: which one comes first there is nobody's to say, and is not the same for the two)
    reads, asks = r.sample(["GUIFRAME", "POST_UPDATE", "PRE_UPDATE"], 2)
    mod = """
        BOOKS = { %s }
        set_callback(function(chapter)
            if BOOKS[chapter] == nil then return end
            local list = {}
            for i = 1, BOOKS[chapter] do list[i] = chapter * 1000 + i end
            return list
        end, ON.POST_LOAD_JOURNAL_CHAPTER)
        set_callback(function()
            local ui = game_manager.journal_ui
            if ui.state ~= 0 then note(ui.state, ui.chapter_shown, ui.current_page, ui.flipping_to_page) end
        end, ON.%s)""" % (", ".join(f"[{c}] = {n}" for c, n in books.items()), reads)
    ways = dict(salt=r.randrange(100), transfer=r.choice([-1, 0, 1, 3]), fade=r.choice([1, 4, 9]), flip=r.choice([1, 3, 8]), popup_first=r.random() < 0.5,
                asks=asks)
    return mod, books, does, presses, ways


def evening(g, books, does, presses, seed):
    """All that is seen and read, picture by picture."""
    r = random.Random(seed)
    seen = []
    for at in range(1, 270):
        if at in does:
            g.later("mod", does[at])
        press = presses.get(at, 0)
        if press == "pick":
            press = 0
            if g.real[0] == 2 and g.ask("journal.chapter_shown") == 2:
                g.ask("pick")(r.choice(list(books)))
        shown = g.frame(press)
        seen.append((at, press, shown, g.notes))
        g.do("notes = {}")
    return seen


@pytest.mark.parametrize("menu_first", [True, False])
@pytest.mark.parametrize("seed", range(12))
def test_random_evenings_look_as_in_a_game_that_takes_any_list(play, seed, menu_first):
    mod, books, does, presses, ways = random_evening(random.Random(seed))
    ideal = evening(play({"mod": mod}, hosted=False, endless=True, menu_first=menu_first, **ways), books, does, presses, seed)
    g = play({"mod": mod}, menu_first=menu_first, in_run=seed % 2 == 0, **ways)
    ours = evening(g, books, does, presses, seed)
    g.check()
    for a, b in zip(ideal, ours):
        assert a == b


@pytest.mark.parametrize("eager, keeps_chapter", [(True, False), (False, True), (True, True)])
@pytest.mark.parametrize("many", [10, 12, 20, 44])
def test_a_reader_in_a_hurry(play, eager, keeps_chapter, many):
    """Buttons at any time, in a journal that turns the next page before this one lies still, or that stays in its chapter on its own first
    pair. Whenever it stands still, what is drawn is what the mod reads, and the book can still be read to its end."""
    r = random.Random(many)
    for ways in WAYS:
        g = play({"mod": book(STORY, count_up(600, many))}, eager=eager, keeps_chapter=keeps_chapter, **{**ways, "flip": 6})

        def fits():
            if g.real[0] != 2 or g.ask("journal.chapter_shown") != STORY:
                return
            at = g.of("mod", "game_manager.journal_ui.current_page")
            assert at == g.of("mod", "game_manager.journal_ui.flipping_to_page")
            assert g.shown == (["game 0", "game 1"] if at < 2 else pages(599 + at, 600 + at))

        g.from_menu(STORY)
        for _ in range(500):
            if g.real[0] == 2 and g.ask("journal.chapter_shown") == 2:
                g.ask("pick")(STORY)
            elif g.real[0] == 0:
                g.later("mod", f"show_journal({STORY}, {r.randrange(2, many + 1, 2)})")
            g.frame(r.choice([0, 0, RIGHT, RIGHT, RIGHT, LEFT, LEFT] + [BACK] * (r.random() < 0.1)))
            fits()
        g.stand()
        if g.real[0] != 0:
            g.stand(BACK)
        g.from_menu(STORY)
        for left in range(1, many, 2):
            assert g.shown == pages(600 + left, 601 + left)
            g.stand(RIGHT)
        g.check()
