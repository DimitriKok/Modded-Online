"""A menu of a mod that all players operate together, as the level-up screen of a role-playing pack. The mod stops the world for it, and what is picked counts for
everybody. So the game passes each press on to all, in one order, and every game puts the same presses into the first spelunker's buttons (`menu` in SERVER_MODE.md).

Until dev135 a press was lost on a game whose menu was not open yet, and that game picked something else than the others. And whoever looked at such a menu for
20 seconds, or lost their line for more than 4 after a press, picked on their own for the rest of the session.

Run:  python -m pytest tests/test_menu_of_a_mod.py -q
"""
import random

import pytest

import whole_game
from player_rooms import Bench, bend_all, rich
from whole_game import walk

# The mod draws its menu and reads the pad as it draws. For the first 60 pictures it takes no press, and then a button once until it is let go.
#   menusAt     when somebody levels up, by the floor's clock: how many levels at once, so how many menus in a row...
#   between     ...and likewise on a transition
#   gap         ...so many frames of the world apart
#   byDrawing   it opens them as it draws, and not at the end of a frame
#   closes      what a pick takes: "press" JUMP, "hold" it for 40 pictures, or press the pause menu's "button"
MENU = r"""
menusAt, between, gap, byDrawing, closes, waits = {}, {}, 1, false, "press", "pictures"
picks, menuOpen, opened, cursor = {}, false, 0, 1
do
    local before, cooldown, key, left, nextAt, holding = tick, 0, 0, 0, 0, 0
    local at, floor = 0, nil
    local function opens()
        if left == 0 or menuOpen or at < nextAt or state.loading ~= FADE.NONE then return end
        menuOpen, cursor, cooldown, key, holding, opened = true, 1, 60, 0, 0, opened + 1
        state.pause = state.pause | 2
    end
    tick = function()
        if menuOpen and state.loading == FADE.NONE then
            if waits == "updates" and cooldown > 0 then cooldown = cooldown - 1 end
            return
        end
        before()
        if floor ~= loads then floor, at, left = loads, 0, 0 end
        if state.loading == FADE.NONE then
            at = state.screen == SCREEN.LEVEL and state.time_level or at + 1
            local many = (state.screen == SCREEN.LEVEL and menusAt or state.screen == SCREEN.TRANSITION and between or {})[at]
            if many then
                if left == 0 then nextAt = at end
                left = left + many
            end
        end
        if not byDrawing then opens() end
    end
    set_callback(function()
        if menuOpen and state.loading ~= FADE.NONE then menuOpen, left = false, 0 end -- somebody has warped
        if byDrawing then opens() end
        if not menuOpen then return end
        state.pause = state.pause | 2
        if cooldown > 0 then
            if waits == "pictures" then cooldown = cooldown - 1 end
            return
        end
        local b = state.player_inputs.player_slots[1].buttons & 0x7fff
        holding = b & INPUTS.JUMP ~= 0 and holding + 1 or 0
        if b ~= 0 and key == 0 then
            if b & INPUTS.RIGHT ~= 0 then cursor = cursor % 4 + 1 end
            if b & INPUTS.LEFT ~= 0 then cursor = (cursor - 2) % 4 + 1 end
        end
        if closes == "press" and b & INPUTS.JUMP ~= 0 and key == 0 or closes == "hold" and holding >= 40 or closes == "button" and b & 64 ~= 0 then
            picks[#picks + 1] = cursor
            menuOpen, left, nextAt = false, left - 1, at + gap
            state.pause = state.pause & ~2
        end
        key = b
    end, ON.GUIFRAME)
end
"""


def bench(monkeypatch, players=2, server=False, latency=None, menus="", **more):
    rich(monkeypatch)
    if latency is not None:
        monkeypatch.setattr(whole_game.Room, "LATENCY", latency)
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE + MENU)
    room = Bench(monkeypatch, server=server, players=players, **more)
    room.all = [*room.players, *([room.sim] if server else [])]
    for g in room.all:
        g.rt.execute(menus)
    i = room.players[0].rt.globals().INPUTS
    room.RIGHT, room.LEFT, room.JUMP = i.RIGHT, i.LEFT, i.JUMP
    room.play = lambda n, g: room.JUMP # (nobody gets into a run without having pressed something)
    room.run(0.1)
    room.play = lambda n, g: 0
    return room


def picks(g):
    return [g[f"picks[{k + 1}]"] for k in range(g["#picks"])]


def fine(room):
    """All have picked the same, nothing stands open any more, and the world is one."""
    first = picks(room.players[0])
    assert all(picks(g) == first and not g["menuOpen"] for g in room.all), [(picks(g), g["menuOpen"], g["cursor"]) for g in room.all]
    assert not any("ABANDONED" in line for g in room.all for line in g.lines)
    for g in room.all:
        assert not g.errors, g.errors[:3]
    return first


def evening(monkeypatch, seed):
    """Everybody runs about, and presses what they like whenever a menu is there, or as it comes."""
    dice = random.Random(seed)
    players, server = dice.choice([(2, False), (2, False), (3, False), (4, False), (2, True), (1, True)])
    room = bench(monkeypatch, players, server, dice.choice([1, 10, 25, 60]))
    at = {a: dice.choice([1, 1, 2, 3, 4]) for a in dice.sample(range(60, 700), 3)}
    gap, by_drawing = dice.choice([1, 1, 2, 5, 7, 8, 9, 12]), dice.random() < 0.3
    for g in room.all:
        g.rt.execute("menusAt, gap, byDrawing = {%s}, %d, %s" % (", ".join(f"[{a}] = {n}" for a, n in at.items()), gap, str(by_drawing).lower()))
        g.rt.globals().pictures = dice.choice([1, 1, 1, 2.4, 0.5])
    if seed % 3 == 0:
        for g in room.all:
            g.rt.execute("between = { [1] = 1, [%d] = 2 }" % (10 + seed % 30))
    hammers = dice.random() < 0.4
    if dice.random() < 0.4: # a line that loses packets, or has them twice
        noise = random.Random(seed + 7)
        room.rules.append(lambda way, who, m: [] if noise.random() < 0.08 else [noise.random() * 30] * (1 + (noise.random() < 0.08)))
    small = dice.random() < 0.7 # hitches of a few pictures
    holds = {}

    def pad(n, g):
        if g["state.screen"] != 12 and not g["menuOpen"]:
            return walk(n, g)
        held = holds.setdefault(n, [0, 0])
        if room.ms >= held[1]:
            right, left, jump = room.RIGHT, room.LEFT, room.JUMP
            held[0] = dice.choice([0, 0, 0, right, right, left, jump] if g["menuOpen"] else [0, right, right, right, left, jump, 0])
            held[1] = room.ms + dice.choice([17, 34, 50, 80] if hammers else [50, 80, 120, 200, 400, 900])
        return held[0]
    room.play = pad
    room.start()
    until, hitch = room.ms + 45000, room.ms + 3000
    while room.ms < until or any(g["menuOpen"] for g in room.all) and room.ms < until + 30000:
        if small and room.ms >= hitch:
            hitch = room.ms + dice.choice([200, 500, 1000, 2000])
            g = dice.choice(room.all)
            g.frozen_until = max(g.frozen_until, room.ms + dice.choice([20, 40, 60, 90, 120]))
        room.step()
    return room


@pytest.mark.parametrize("seed", range(1, 13))
def test_everybody_picks_the_same(monkeypatch, seed):
    fine(evening(monkeypatch, seed))


# -- one thing at a time

def scripted(room, moves):
    """What everybody presses in each menu: moves[player][menu] = [(seconds after it opened there, button, for how long), ...]. Else they walk."""
    began = {}

    def pad(n, g):
        if not g["menuOpen"]:
            return walk(n, g)
        menu = g["opened"]
        since = (room.ms - began.setdefault((n, menu), room.ms)) / 1000
        for at, button, *long in (moves.get(n, []) + [[]] * menu)[menu - 1]:
            if at <= since < at + (long[0] if long else 0.1):
                return button
        return 0
    room.play = pad


def picked(room, menus, seconds=60):
    """Until that many menus are done with everywhere."""
    room.until(lambda: all(g["#picks"] >= menus for g in room.all), seconds)
    room.run(0.5)
    return fine(room)


def late_at(room, g, frame, ms):
    """That game hangs for so long once it has played that frame of the floor."""
    def look():
        if not g["hung"] and g["state.screen"] == 12 and g["state.time_level"] >= frame:
            g.rt.globals().hung = True
            g.frozen_until = room.ms + ms
    step = room.step
    room.step = lambda: (look(), step())


@pytest.mark.parametrize("server", [False, True])
def test_a_menu_between_two_floors(monkeypatch, server):
    """One is there as the transition begins, and two at once a bit later."""
    room = bench(monkeypatch, latency=25, server=server, menus="between = { [1] = 1, [20] = 2 }")
    scripted(room, {1: [[(2, room.RIGHT), (3, room.JUMP)], [], [(2, room.LEFT), (3, room.JUMP)]], 2: [[(2.1, room.RIGHT)], [(2.5, room.JUMP)]]})
    room.start()
    room.until(lambda: all(g["state.level"] == 2 and g["state.screen"] == 12 and g["state.time_level"] > 20 for g in room.players), 60)
    assert picked(room, 3)[:3] == [3, 1, 4]
    assert not server or room.sim["Network.isInRun()"]


def test_a_press_from_before_the_menu_is_open_here(monkeypatch):
    """Player 2 is five pictures behind as it opens for player 1, who presses at once."""
    room = bench(monkeypatch, latency=1, menus="menusAt = { [100] = 1 }")
    late_at(room, room.players[1], 97, 90)
    scripted(room, {1: [[(0, room.RIGHT, 0.05), (2.5, room.JUMP)]]})
    room.start()
    assert picked(room, 1) == [2]


@pytest.mark.parametrize("at", [2, 3])
def test_a_press_from_before_the_floor_is_there(monkeypatch, at):
    """The menu comes with the floor, and player 2's machine is still loading it. (At 2, the first frame of the world: it is over before the gate comes to its first one.)"""
    room = bench(monkeypatch, latency=10, menus="menusAt = { [%d] = 1 }" % at)
    room.players[1].rt.execute("loadMs = 3000")
    scripted(room, {1: [[(0.2, room.RIGHT), (0.6, room.RIGHT)]], 2: [[(2, room.JUMP)]]})
    room.start()
    assert picked(room, 1) == [3]


@pytest.mark.parametrize("server", [False, True])
@pytest.mark.parametrize("lost", [0, 3, 6])
def test_a_press_from_before_a_newcomer_has_the_run(monkeypatch, server, lost):
    """The menu comes with the floor on which somebody comes in, and player 2 presses at once. The new one's game has not got the run yet: it is sent in parts as that floor is
    loaded, and here the first one is lost a few times. Until dev135 that press was lost on their game."""
    room = bench(monkeypatch, latency=30, server=server)
    room.play = walk
    room.start()
    room.floor(1)
    new = room.newcomer()
    room.until(lambda: room.said("waits to come into the run"), 20)
    room.all.append(new)
    for g in room.all:
        g.rt.execute("menusAt = { [2] = 1 }")
    host, gone = (room.sim if server else room.players[0]).port, []
    room.rules.append(lambda way, who, m: gone.append(1) or [] if (way, who, m.get("k")) == ("up", host, "runpart") and m["p"].get("i") == 1 and len(gone) < lost else None)
    scripted(room, {2: [[(0.1, room.RIGHT), (0.4, room.RIGHT), (4, room.JUMP)]]})
    assert picked(room, 1) == [3]
    assert new["Network.isInRun()"] and len(gone) == lost


def test_presses_of_a_run_that_somebody_is_not_in(monkeypatch):
    """They wait in the camp for its next door, and hear of each press. There is room for the last ones."""
    room = bench(monkeypatch)
    room.play = lambda n, g: 0
    room.start()
    room.floor(1)
    new = room.newcomer()
    room.until(lambda: room.said("waits to come into the run"), 20)
    for n in range(300):
        room.players[0].rt.execute(f'Network.sendEvent("menu", {{ b = 512, e = Network.inputEpoch, s = 1, n = {n + 1}, o = {{ {n} }} }})')
        room.run(0.05)
    room.run(1)
    assert new["#InputSync.menuAhead"] == 200 and new["InputSync.menuAhead[200].n"] == 300
    room.play = walk
    room.until(lambda: new["Network.isInRun()"], 30)
    assert new["#InputSync.menuAhead"] == 0
    room.until(lambda: len({g.at[0] for g in room.players}) == 1 and all(g.at[1] > 0 for g in room.players), 30)
    room.check()


@pytest.mark.parametrize("ms", [1500, 3500])
def test_the_servers_game_comes_to_the_menu_seconds_later(monkeypatch, ms):
    room = bench(monkeypatch, server=True, menus="menusAt = { [100] = 1, [300] = 2 }")
    late_at(room, room.sim, 60, ms)
    scripted(room, {1: [[(0.1, room.RIGHT), (0.3, room.RIGHT)], [(1, room.LEFT)]], 2: [[(1.6, room.JUMP)], [(1.7, room.JUMP)], [(2, room.JUMP)]]})
    room.start()
    assert picked(room, 3) == [3, 4, 1]
    assert room.sim["Network.isInRun()"] and room.players[0]["Network.runHostSlot"] == 5


def test_one_player_and_the_servers_game(monkeypatch):
    """There is nobody to agree with, but that game has to know what they pick."""
    room = bench(monkeypatch, players=1, server=True, menus="menusAt = { [100] = 1, [300] = 1 }")
    scripted(room, {1: [[(1.6, room.RIGHT), (2, room.JUMP)], [(1.6, room.LEFT), (2, room.JUMP)]]})
    room.start()
    assert picked(room, 2) == [2, 4]
    assert room.sim["Network.isInRun()"]


def test_a_pad_on_the_servers_machine_is_nobodys(monkeypatch):
    room = bench(monkeypatch, server=True, menus="menusAt = { [100] = 1 }")
    scripted(room, {1: [[(3, room.JUMP)]]})
    room.start()
    room.until(lambda: all(g["menuOpen"] for g in room.all), 30)
    for button in (room.RIGHT, 0, room.JUMP, 0):
        room.sim.set_pad(button)
        room.run(0.2)
    assert picked(room, 1) == [1]


@pytest.mark.parametrize("seconds", [25, 60])
def test_looking_at_a_menu_for_long(monkeypatch, seconds):
    room = bench(monkeypatch, menus="menusAt = { [100] = 1, [200] = 1 }")
    scripted(room, {1: [[(seconds, room.RIGHT), (seconds + 1, room.JUMP)], [(2, room.LEFT), (3, room.JUMP)]], 2: [[(seconds + 0.4, room.RIGHT)], [(2.5, room.LEFT)]]})
    room.start()
    assert picked(room, 2, 120) == [3, 3]


@pytest.mark.parametrize("waits, pictures", [("pictures", 1), ("pictures", 2.4), ("pictures", 0.34), ("updates", 1), ("updates", 2.4), ("updates", 0.34)])
@pytest.mark.parametrize("ms", [0, 3000, 5000])
def test_a_game_that_hangs_as_the_menu_opens(monkeypatch, ms, waits, pictures):
    """A mod does without what is pressed right after that: for 60 pictures here, or for 60 updates. So a press has to wait for that long on every game. One that has
    stood still for three seconds has drawn nothing in them. With 144 pictures in a second, 60 updates are over only after as many pictures as that."""
    room = bench(monkeypatch, menus='menusAt, waits = { [100] = 1, [200] = 1 }, "%s"' % waits)
    room.players[1].rt.globals().pictures = pictures
    scripted(room, {1: [[(0.2, room.RIGHT), (0.5, room.RIGHT), (0.8, room.JUMP)], [(0.1, room.LEFT), (0.3, room.JUMP)]]})
    room.start()
    room.until(lambda: room.players[1]["menuOpen"], 30)
    room.run(0.1)
    room.players[1].frozen_until = room.ms + ms
    assert picked(room, 2) == [3, 4]


def test_a_button_held_as_the_game_hangs(monkeypatch):
    """The menu is open for 20 seconds already. That it stood still for four is not that somebody has held a button for as long, and that nothing came of it."""
    room = bench(monkeypatch, menus="menusAt = { [100] = 1 }")
    scripted(room, {1: [[(30, room.JUMP)]], 2: [[(22, room.RIGHT, 5)]]})
    room.start()
    room.until(lambda: all(g["menuOpen"] for g in room.all), 30)
    room.run(22.5)
    room.players[1].frozen_until = room.ms + 4000
    assert picked(room, 1) == [2]


def test_a_line_that_is_gone_for_a_while(monkeypatch):
    """Player 2 has just pressed something. It counts as soon as the others hear of it."""
    room = bench(monkeypatch, menus="menusAt = { [100] = 1, [200] = 1 }")
    scripted(room, {1: [[(10, room.RIGHT), (11, room.JUMP)], [(2, room.LEFT), (3, room.JUMP)]], 2: [[(2, room.RIGHT)], [(2.5, room.LEFT)]]})
    room.start()
    room.until(lambda: all(g["menuOpen"] for g in room.all), 30)
    room.run(1.9)
    back = bend_all(room, [], 22002)
    room.run(6.5)
    back()
    assert picked(room, 2) == [3, 3]


@pytest.mark.parametrize("state", [1, 2, 5])
def test_somebody_has_a_journal_open_as_it_comes(monkeypatch, state):
    """They have just pressed the button for it, or they read in it, or they close it. That is no book of the mod's, so the menu is for all."""
    monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE + "\ngame_manager = { journal_ui = { state = 0, fade_timer = 0 } }\n")
    room = bench(monkeypatch, menus="menusAt = { [100] = 1 }")
    scripted(room, {1: [[(2, room.RIGHT), (4, room.JUMP)]], 2: [[(3, room.RIGHT)]]})
    room.start()
    room.until(lambda: room.players[1]["state.time_level"] > 90 and room.players[1]["state.screen"] == 12, 30)
    room.players[1].rt.execute(f"game_manager.journal_ui.state = {state}")
    assert picked(room, 1, 20) == [3]


@pytest.mark.parametrize("gap", [9, 12])
def test_a_press_that_comes_too_late_is_not_for_the_next_menu(monkeypatch, gap):
    """Both take the first thing at nearly the same time. The other press closes nothing any more."""
    room = bench(monkeypatch, latency=60, menus="menusAt, gap = { [100] = 2 }, %d" % gap)
    scripted(room, {1: [[(2, room.JUMP)], [(4, room.RIGHT), (5, room.JUMP)]], 2: [[(2.05, room.JUMP)]]})
    room.start()
    assert picked(room, 2) == [1, 2]


@pytest.mark.parametrize("epoch, picks", [("Network.inputEpoch", [2]), ("Network.inputEpoch - 1", [1]), ("nil", [1])])
def test_a_press_from_another_run_counts_nowhere(monkeypatch, epoch, picks):
    room = bench(monkeypatch, menus="menusAt = { [100] = 1 }")
    scripted(room, {1: [[(3, room.JUMP)]]})
    room.start()
    room.until(lambda: all(g["menuOpen"] for g in room.all), 30)
    room.run(0.5)
    room.players[0].rt.execute(f'local m = InputSync.menuHere Network.sendEvent("menu", {{ b = {room.RIGHT}, e = {epoch}, s = m.s, n = m.n, o = m.o }})')
    assert picked(room, 1) == picks


@pytest.mark.parametrize("closes, moves", [("hold", "JUMP"), ("button", 64)])
def test_a_menu_that_does_nothing_with_it_is_given_back(monkeypatch, closes, moves):
    """One that wants a button held for longer than we do, or one that we do not pass on. After 20 seconds the player's own pad has it, and from the third such
    menu on at once. It is better to pick on one's own than never to get out."""
    room = bench(monkeypatch, menus='menusAt, closes = { [100] = 1, [150] = 1, [200] = 1 }, "%s"' % closes)
    button = getattr(room, moves) if isinstance(moves, str) else moves
    tries = [(t, button, 4 if closes == "hold" else 0.3) for t in (2, 7, 12, 17, 22, 27, 32)]
    scripted(room, {1: [tries, tries, tries], 2: [tries, tries, tries]})
    room.start()
    took = []
    for menu in (1, 2, 3):
        room.until(lambda: all(g["opened"] == menu for g in room.all), 30)
        since = room.ms
        room.until(lambda: all(g["#picks"] == menu for g in room.all), 40)
        took.append((room.ms - since) / 1000)
    assert 20 < took[0] < 35 and 20 < took[1] < 35 and took[2] < 5, took
    assert not any(g.errors for g in room.all)


@pytest.mark.parametrize("theirs, ours, says", [
    ((1, [100]), (1, [100]), 0),
    ((1, [100]), (2, [5]), -1),                      # a screen behind
    ((2, [5]), (1, [100, 200, 300]), 1),             # and one ahead
    ((1, [107]), (1, [100]), 0),                     # opened as it is drawn, on a game that was catching up
    ((1, [100, 101, 102]), (1, [100, 109, 115]), 0), # several in a row, likewise
    ((1, [100, 109]), (1, [100, 109, 115]), -1),     # the one before
    ((1, [100, 109, 115]), (1, [100, 115]), 1),      # the one after
    ((1, [20, 300]), (1, [300]), 0),                 # one more was shown there, and it is the same menu
    ((1, [300]), (1, [20, 300]), 0),
    ((1, [20]), (1, [300]), -1),                     # that one
    ((1, [20, 300, 400]), (1, [300]), 1),
    ((1, [20, 300]), (1, [300, 400]), -1),
])
def test_which_menu_a_press_is_for(theirs, ours, says):
    """The screen, and the frames on which the menus were opened there and here."""
    source = (whole_game.PACK / "src" / "inputSync.lua").read_text(encoding="utf-8")
    start = source.index("function module.menuOf(e, here)")
    rt = whole_game.lupa.LuaRuntime()
    rt.execute("module = {}\n" + source[start:source.index("\nend\n", start) + 5])

    def said(which, last=20):
        s, o = which
        return rt.table_from({"s": s, "n": len(o), "o": rt.table_from(o[-last:])})
    sign = lambda v: (v > 0) - (v < 0)
    assert sign(rt.eval("module.menuOf")(said(theirs), said(ours))) == says
    assert sign(rt.eval("module.menuOf")(said(theirs, 2), said(ours))) == says # (of many, the first ones are not said)
