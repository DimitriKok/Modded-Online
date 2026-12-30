"""The simulation server comes back into a run at the next floor (dev125), in whole rooms:
the shipped Lua of every game and the real relay (tests/whole_game.py). The relay's half on its
own is tests/test_server_return.py."""

from __future__ import annotations

import pytest

import whole_game
from whole_game import Room, walk

SIM = 5


def screen(game):
    return game.at[0]


def hosts(room):
    return [p["Network.runHostSlot"] for p in room.players]


def playing(monkeypatch, until=1, **more):
    """A run on the way, by default on its first floor."""
    room = Room(monkeypatch, **more)
    room.play = walk
    room.start()
    room.until(lambda: screen(room.players[0]) == until, 60)
    room.run(1)
    assert set(hosts(room)) == {SIM}
    return room


def out(room):
    """The server's game dies, and the players hear of it."""
    room.kill_server()
    room.until(lambda: SIM not in hosts(room), 10)


def back(room, seconds=60):
    room.until(lambda: set(hosts(room)) == {SIM} and room.sim["Network.isWorldHost()"], seconds)


def the_same_world(room, games=None):
    """Every game once on the very same frame, everything compared."""
    games = games or [*room.players, room.sim]
    seen = {}
    want = None
    for _ in range(600):
        for g in games:
            # a game that has just left a floor still counts by it, and is on the next screen
            seen.setdefault((*g.at, g["state.screen"]), {})[id(g)] = g.world()
        whole = [at for at, w in seen.items() if len(w) == len(games) and at[1] > 0]
        if whole:
            want = seen[whole[-1]]
            break
        room.step()
    assert want is not None, "never on one frame: " + room.story()
    assert len(set(want.values())) == 1, "\n".join(want.values())


def lines(game, part):
    return [line for line in game.lines if part in line]


# ------------------------------------------------------------------------------- it comes back


@pytest.mark.parametrize("hosted", [False, True], ids=["plain", "hosted mod"])
def test_after_its_game_died_it_is_the_host_again_at_the_next_floor(monkeypatch, hosted):
    room = playing(monkeypatch, hosted=hosted)
    out(room)
    assert screen(room.players[0]) == 1
    room.start_server_again()
    room.until(lambda: screen(room.players[0]) == 3, 30)
    assert SIM not in hosts(room)
    back(room, 8)
    assert screen(room.players[0]) == 3, "on the very next floor"
    the_same_world(room)
    room.until(lambda: screen(room.players[0]) == 9, 60)
    assert set(hosts(room)) == {SIM}
    the_same_world(room)
    room.check()


def test_the_players_are_not_warped_nor_told_to_wait(monkeypatch):
    room = playing(monkeypatch)
    warps = [p["#warps"] for p in room.players]
    out(room)
    room.start_server_again()
    room.until(lambda: screen(room.players[0]) == 3 and room.players[0].at[1] > 10, 40)
    held = [p["held"] for p in room.players]
    back(room)
    room.run(0.5)
    assert [p["#warps"] for p in room.players] == warps
    assert [p["held"] for p in room.players] == held, "nobody stood still for it"
    assert all(p.said[-1] == "The server is back in this run" for p in room.players)


def history(room, seconds):
    """Every player's world at every fifth frame, until the time is up."""
    seen = [{} for _ in room.players]
    end = room.ms + seconds * 1000
    while room.ms < end:
        room.step()
        for kept, p in zip(seen, room.players):
            at = p.at
            if at[1] % 5 == 0:
                kept[at] = p.world()
    return seen


def test_the_players_games_play_the_same_as_without_it(monkeypatch):
    """The whole of what the players' games do, frame by frame, with a server that comes back
    and with one that never does."""
    worlds = []
    for again in (False, True):
        room = playing(monkeypatch, hosted=True)
        out(room)
        if again:
            room.start_server_again()
        worlds.append(history(room, 35))
        assert (SIM in hosts(room)) == again
        room.check()
    for without, with_it in zip(*worlds):
        both = without.keys() & with_it.keys()
        assert len(both) > 300 and max(both)[0] >= 7
        assert all(without[at] == with_it[at] for at in both)


def test_it_then_does_its_work_as_before(monkeypatch):
    """On the floor it came back on: what is wrong on one game is put right again."""
    room = playing(monkeypatch)
    out(room)
    room.start_server_again()
    back(room)
    room.play = lambda n, game: 0
    room.run(0.5)
    room.players[1].rt.execute("players[1].inventory.bombs = 77")
    room.run(7)
    assert room.players[1]["players[1].inventory.bombs"] == room.sim["players[1].inventory.bombs"] != 77
    # ...and it decides the next floor at the door
    room.play = walk
    first = screen(room.sim) + 1
    room.until(lambda: screen(room.players[0]) == first + 2, 60)
    assert [line for line in lines(room.sim, f"screen={first} ") if line.endswith("sent")], room.story()
    assert [line for line in lines(room.players[1], f"screen={first} ") if "applied changes=0" in line]
    room.check()


def test_a_block_gone_on_the_floor_it_came_back_on(monkeypatch):
    """What the floor began with is noted at its start only, when the server was not the host yet."""
    monkeypatch.setattr(whole_game, "SLOW", 1500)
    room = playing(monkeypatch)
    out(room)
    room.start_server_again()
    back(room)
    room.players[1].rt.execute("""
        for _, uid in ipairs(get_entities_by(0, MASK.FLOOR, LAYER.BOTH)) do
            get_entity(uid):destroy()
            break
        end""")
    at = screen(room.players[1])
    room.until(lambda: [x for x in lines(room.sim, "WORLD") if "blocks: " in x and "gone only there" in x], 10)
    assert screen(room.players[1]) == at
    room.check()


def test_a_server_that_steps_out_on_purpose_comes_back_too(monkeypatch):
    """mo_back.on: the way to see it in the real game."""
    monkeypatch.setattr(whole_game, "SLOW", 700)
    room = Room(monkeypatch, server_files={"mo_back.on": ""}, hosted=True)
    room.play = walk
    room.start()
    room.until(lambda: SIM not in hosts(room), 40)
    assert screen(room.players[0]) == 1
    back(room)
    assert screen(room.players[0]) == 3
    room.until(lambda: screen(room.players[0]) == 6, 60)
    assert set(hosts(room)) == {SIM}, "once every three floors"
    room.until(lambda: SIM not in hosts(room), 60)
    assert screen(room.players[0]) == 7
    back(room)
    the_same_world(room)
    room.check()


def test_a_server_that_was_not_there_at_the_start_comes_in_later(monkeypatch):
    room = Room(monkeypatch, hosted=True)
    room.play = walk
    room.kill_server()
    room.run(0.5)
    room.start()
    room.run(8)
    assert SIM not in hosts(room)
    room.start_server_again()
    back(room)
    the_same_world(room)
    room.check()


def test_twice_in_one_run(monkeypatch):
    room = playing(monkeypatch, hosted=True)
    for _ in range(2):
        out(room)
        room.start_server_again()
        back(room)
        room.until(lambda: room.players[0]["state.screen"] == 13, 30)
        room.until(lambda: room.players[0].at[1] > 60 and room.players[0]["state.screen"] == 12, 30)
    the_same_world(room)
    room.check()


# ---------------------------------------------------------------------- what comes with the run


CARRIED = """
state.kali_favor, state.kali_status, state.kali_altars_destroyed, state.outposts_spawned = -7, 1, 2, 3
state.money_shop_total, state.shoppie_aggro_next, state.merchant_aggro = -12500, 2, 3
state.saved_dogs, state.damage_taken, state.world2_coffin_spawned, state.coffin_contents = 2, 9, true, 197
state.quest_flags, state.presence_flags, state.time_total = state.quest_flags | 0x11200, 0x14, 123456
state.quests.van_horsing_state, state.quests.beg_state, state.quests.madame_tusk_state = 3, 2, 1
state.waddler_storage[3], state.waddler_metadata[3], state.waddler_storage[99] = 578, -4, 379
local a, b = state.items.player_inventory[1], state.items.player_inventory[2]
a.held_item, a.held_item_metadata, a.mount_type, a.mount_metadata = 377, -3, 868, 12
a.companion_count, a.companions[1], a.companion_health[1], a.companion_trust[1] = 1, 230, 3, 2
a.acquired_powerups[1], a.acquired_powerups[4], b.cursed, b.poison_tick_timer = 552, 558, true, 900
b.elixir_buff, b.kapala_blood_amount, b.collected_money_total, b.kills_total = true, 6, 31000, 44
state.items.saved_pets_count, state.items.saved_pets[1], state.items.is_pet_cursed[1] = 1, 330, true
"""


def test_everything_the_engine_carries_from_floor_to_floor(monkeypatch):
    """The made-up engine builds its floors out of all of it, so one value too few and the floor
    is another one."""
    room = playing(monkeypatch)
    out(room)
    room.until(lambda: all(p["state.screen"] == 13 for p in room.players), 30)
    for p in room.players:
        p.rt.execute(CARRIED)
    room.start_server_again()
    room.until(lambda: room.sim.at[0] == 3 and room.sim.at[1] > 5, 30)
    ours, theirs = (g.rt.eval("""(function()
        local n = {}
        local rec = ServerReturn.capture(true)
        local function flat(v, at)
            if type(v) == "table" then
                for k, x in pairs(v) do flat(x, at .. "." .. tostring(k)) end
            else
                n[#n + 1] = at .. "=" .. tostring(v)
            end
        end
        rec.r = nil
        rec.m[8], rec.m[9], rec.m[11] = 0, 0, 0 -- the clocks: not on the same frame
        flat(rec, "")
        table.sort(n)
        return table.concat(n, " ")
    end)()""") for g in (room.sim, room.players[0]))
    assert set(ours.split()) ^ set(theirs.split()) == set()
    assert "=-12500" in ours and "=552" in ours and "=true" in ours
    back(room)
    the_same_world(room)
    assert room.sim["state.quest_flags & 1"] == 0
    room.check()


@pytest.mark.parametrize("rec", ["{ m = theirs }", "nil", "{}"], ids=["its own is up", "none", "empty"])
def test_the_flag_that_resets_a_run_is_down_after_it(monkeypatch, rec):
    """The warp out of the camp puts it up here. The host's own can be up too: a hosted mod may
    have asked for a restart at that very load."""
    room = Room(monkeypatch)
    room.sim.rt.execute("""
        state.quest_flags = 8 + 1
        theirs = ServerReturn.capture(true).m
        ServerReturn.apply(%s)""" % rec)
    assert room.sim["state.quest_flags"] == 8


def test_where_the_run_is_goes_along_once_the_engine_has_moved_on(monkeypatch):
    """At generation the server is where the host is, whatever its own warp made of it. Before the
    load the host still names the floor it leaves, so that says nothing of it."""
    room = Room(monkeypatch)
    room.sim.rt.execute("""
        local function at(...)
            state.world, state.level, state.theme, state.world_next, state.level_next, state.theme_next = ...
        end
        at(2, 3, 4, 2, 4, 4)
        local load, gen = ServerReturn.capture(false), ServerReturn.capture(true)
        at(1, 1, 17, 2, 3, 4)
        ServerReturn.apply(load)
        before = state.world .. state.level .. state.theme
        ServerReturn.apply(gen)
        after = state.world .. state.level .. state.theme .. state.world_next .. state.level_next""")
    assert (room.sim["before"], room.sim["after"]) == ("1117", "23424")


def test_from_one_world_into_the_next(monkeypatch):
    """The engine rolls otherwise there, and otherwise again for a warp."""
    room = playing(monkeypatch, until=7)
    out(room)
    assert room.players[0]["state.world"] == 1 and room.players[0]["state.level"] == 4
    room.start_server_again()
    back(room)
    assert room.players[0]["state.world"] == 2 and screen(room.players[0]) == 9
    the_same_world(room)
    room.check()


def test_a_dead_player_stays_dead_there_too(monkeypatch):
    room = playing(monkeypatch)
    out(room)
    room.play = lambda n, game: 2048 if n == 2 and game.at[0] == 1 and game.at[1] > 400 else walk(n, game)
    room.until(lambda: all(p["state.items.player_inventory[2].health"] == 0 for p in room.players), 10)
    room.start_server_again()
    back(room)
    assert room.sim["players[2]"] is None and room.sim["players[1].health"] == 4
    the_same_world(room)
    room.check()


def test_a_player_who_left_meanwhile_is_gone_there_too(monkeypatch):
    """Their things lie where they dropped them, a floor ago: not once more on this one."""
    room = playing(monkeypatch, players=3)
    out(room)
    left = room.players[2]
    left.rt.execute("Network.leave()")
    left.dead = True
    stay = room.players[:2]
    room.players = stay
    room.until(lambda: all(p["#made"] == 1 for p in stay), 20)
    room.start_server_again()
    back(room)
    the_same_world(room)
    assert room.sim["#made"] == 0 and room.sim["state.items.player_count"] == 2
    room.until(lambda: screen(stay[0]) == 5, 60)
    the_same_world(room)
    room.check()


def test_a_player_in_the_middle_who_left_meanwhile(monkeypatch):
    room = playing(monkeypatch, players=3)
    out(room)
    left = room.players[1]
    left.rt.execute("Network.leave()")
    left.dead = True
    p1, _, p3 = room.players
    room.play = lambda n, game: walk(1 if game is p1 else 3, game)
    room.players = [p1, p3]
    room.until(lambda: all(p["#made"] == 1 for p in room.players), 20)
    room.start_server_again()
    back(room)
    the_same_world(room)
    assert room.sim["#made"] == 0
    room.until(lambda: screen(p1) == 5, 60)
    the_same_world(room)
    room.check()


def test_who_hosts_the_run_leaves_after_the_server_asked(monkeypatch):
    room = playing(monkeypatch)
    out(room)
    room.start_server_again()
    room.until(lambda: all(p["ServerReturn.ask"] is not None for p in room.players), 20)
    first, second = room.players
    first.rt.execute("Network.leave()")
    first.dead = True
    room.play = lambda n, game: walk(2, game)
    room.players = [second]
    back(room)
    the_same_world(room)
    room.check()


# -------------------------------------------------------------------- it does not come out right


def quiet(room, warps):
    """The players' games were never told a thing about it."""
    for p in room.players:
        assert p["#warps"] == warps
        assert not lines(p, "ERROR") and not lines(p, "CORRECTION") and not lines(p, "TAKE")
        assert "The server is back in this run" not in p.said


def without(room, answer="nil, 'no'"):
    """The hosted mod's run is there, and nobody can hand it over."""
    for g in room.players:
        g.rt.execute("wholeRun = wholeRun or ModHost.captureRunState")
        g.rt.execute("ModHost.captureRunState = function() return %s end" % answer)


def test_a_hosted_mod_with_a_run_nobody_can_hand_over(monkeypatch):
    """Its floor comes out different then, and it would at the next one too. The server is sent
    into this run once and not again (room FTXT: into every floor and out of it)."""
    room = playing(monkeypatch, hosted=True)
    out(room)
    without(room)
    s = room.start_server_again()
    room.until(lambda: lines(s, "not this time"), 60)
    assert "generated differently from every player's" in lines(s, "not this time")[0]
    room.until(lambda: s["state.screen"] == 11, 10)
    warps = s["#warps"]
    room.until(lambda: len(lines(s, "not this time")) == 3, 90)
    room.run(40)
    assert len(lines(s, "on trial")) == 1 and s["#warps"] == warps, "it stayed in the camp"
    assert all("without the hosted mods' run" in line for line in lines(s, "not this time")[1:])
    assert SIM not in hosts(room) and s["state.screen"] == 11
    quiet(room, 2)
    the_same_world(room, room.players)
    # the next run is its again
    room.players[0].rt.execute("Network.requestRestart('again', 'level')")
    room.run(30)
    room.check()


def test_and_in_the_next_run_it_is_tried_again(monkeypatch):
    """Another run: the mod may start it alike in every game."""
    room = playing(monkeypatch, hosted=True)
    out(room)
    without(room)
    s = room.start_server_again()
    room.until(lambda: len(lines(s, "not this time")) == 2, 60)
    assert len(lines(s, "on trial")) == 1
    epoch = s["ServerReturn.useless.ep"]
    room.players[0].rt.execute("Network.requestRestart('again', 'level')")
    room.until(lambda: len(lines(s, "on trial")) == 2, 60)
    assert s["Network.inputEpoch"] != epoch
    room.check()


@pytest.mark.parametrize("problem", ["floor", "run", "late", "last", "way"])
def test_only_what_was_built_otherwise_says_that_the_mods_run_is_needed(monkeypatch, problem):
    """However it is found out. Spelunkers who went another way on a floor that was right are
    something else."""
    room = playing(monkeypatch, hosted=problem in ("late", "last"))
    out(room)
    s = room.start_server_again()
    if problem in ("late", "last"):
        without(room)
        # their floors are known after the server's own, and the host's before the other's or after
        for g, ms in zip(room.players, (1500, 1500) if problem == "late" else (2500, 1500)):
            g.rt.execute("loadMs = %d" % ms)
        room.until(lambda: lines(s, "not this time"), 60)
        assert ("every player's" in lines(s, "not this time")[0]) == (problem == "last")
    else:
        s.rt.execute("""ModHost = { hostedPacks = function() return { "some.mod" } end,
            applyRunState = function() return {}, true end }""")
        room.until(lambda: s.at[0] == 3 and s.at[1] > 5, 40)
        if problem == "way":
            s.rt.execute("players[1].x = players[1].x + 1")
        else:
            s.rt.execute("ServerReturn.onFloor(3, '%s')" % problem)
        room.until(lambda: lines(s, "not this time"), 20)
    assert (s["ServerReturn.useless"] is None) == (problem == "way")
    if problem == "way":
        back(room, 60)
        the_same_world(room)
    room.check()


def test_what_could_not_be_handed_over_before_and_can_now_is(monkeypatch):
    """A player's game that is only just starting its mods, say: not for the rest of the run."""
    room = playing(monkeypatch, hosted=True)
    out(room)
    without(room)
    s = room.start_server_again()
    room.until(lambda: lines(s, "not this time"), 60)
    for g in room.players:
        g.rt.execute("ModHost.captureRunState = wholeRun")
    back(room, 60)
    the_same_world(room)
    assert len(lines(s, "on trial")) == 2
    room.check()


def test_a_mod_this_game_could_not_take_the_run_into(monkeypatch):
    """It came, and it could not be put in here. The next one could not either."""
    room = playing(monkeypatch, hosted=True)
    out(room)
    s = room.start_server_again()
    s.rt.execute("ModHost.applyRunState = function() return { 'some.mod: NOT applied, no' }, false end")
    room.until(lambda: len(lines(s, "not this time")) == 3, 90)
    assert len(lines(s, "on trial")) == 1
    quiet(room, 2)


@pytest.mark.parametrize("hosted", [True, False])
def test_a_floor_that_differs_for_another_reason_is_not_the_end_of_it(monkeypatch, hosted):
    """The mods' run came across whole, or no mod is hosted. The next floor is worth a try."""
    room = playing(monkeypatch, hosted=hosted)
    out(room)
    if not hosted:
        for g in room.players:
            g.rt.execute("""ModHost = { hostedPacks = function() return {} end,
                captureRunState = function() return nil, "no mod is hosted" end,
                applyRunState = function() return {}, true end }""")
    s = room.start_server_again()
    if not hosted:
        s.rt.execute("""ModHost = { hostedPacks = function() return {} end,
            applyRunState = function() return {}, true end }""")
    s.rt.execute("""spoiled = 0
        set_callback(function()
            if state.screen_next == SCREEN.LEVEL and spoiled == 0 then
                spoiled = 1
                for c = 0, 9 do prng:set_pair(c, 77, 78) end
            end
        end, ON.PRE_LEVEL_GENERATION)""")
    room.until(lambda: lines(s, "not this time"), 60)
    assert "generated differently" in lines(s, "not this time")[0] and s["spoiled"] == 1
    back(room, 60)
    the_same_world(room)
    assert len(lines(s, "on trial")) == 2
    room.check()


def test_the_run_goes_out_with_what_there_is_of_it(monkeypatch):
    """Room FTXT: one variable the mod had no more, and nothing of its run was sent at all."""
    room = playing(monkeypatch, hosted=True)
    out(room)
    for g in room.players:
        g.rt.execute("""
            wholeRun = ModHost.captureRunState
            ModHost.captureRunState = function(partly)
                if partly ~= true then return nil, "some.mod: x was not found" end
                return wholeRun(), nil, { "some.mod: x was not found", "other.mod: not set up for it" }
            end""")
    s = room.start_server_again()
    back(room)
    the_same_world(room)
    assert len(lines(s, "on trial")) == 1 and not lines(s, "not this time")
    said = lines(room.players[0], "the hosted mods' run goes without")
    assert len(said) == 1 and "some.mod: x was not found, other.mod: not set up for it" in said[0]
    assert not lines(room.players[0], "BACK: without")
    room.check()


def test_a_hosted_mod_whose_run_does_not_matter(monkeypatch):
    """Tried without its run, the floor is the same, and that settles it."""
    room = playing(monkeypatch)
    out(room)
    room.start_server_again()
    back(room)
    assert lines(room.players[0], "without the hosted mods' run")


def test_a_server_whose_spelunkers_go_another_way(monkeypatch):
    room = playing(monkeypatch)
    out(room)
    s = room.start_server_again()
    room.until(lambda: s.at[0] == 3 and s.at[1] > 5, 40)
    s.rt.execute("players[1].x = players[1].x + 1")
    room.until(lambda: lines(s, "not this time"), 20)
    assert "went another way" in lines(s, "not this time")[0]
    back(room, 60)  # and at a later floor it is all right
    the_same_world(room)
    room.check()


def test_one_wrong_check_is_not_the_end_of_it(monkeypatch):
    """What reaches one game just before a check and another just after."""
    room = playing(monkeypatch)
    out(room)
    s = room.start_server_again()
    room.until(lambda: s.at[0] == 3 and s.at[1] == 110, 40)
    s.rt.execute("players[1].x = players[1].x + 1")
    room.until(lambda: s.at == (3, 130), 10)
    s.rt.execute("players[1].x = players[1].x - 1")
    back(room, 20)
    assert screen(room.players[0]) == 3 and not lines(s, "not this time")


def test_a_player_alone_who_is_wrong_does_not_keep_it_out(monkeypatch):
    """Two players who are apart from each other: it is with one of them, and that will do."""
    room = playing(monkeypatch)
    out(room)
    s = room.start_server_again()
    room.until(lambda: room.players[1].at[0] == 3 and room.players[1].at[1] > 5, 40)
    room.players[1].rt.execute("players[1].x = players[1].x + 1")
    back(room, 30)
    assert not lines(s, "not this time")


def test_a_later_floor_that_differs_is_the_servers_fault_then(monkeypatch):
    """Alone against one player it would be right, but what it knows of this run it has from
    the players."""
    room = playing(monkeypatch, players=1, hosted=True)
    out(room)
    s = room.start_server_again()
    back(room)
    s.rt.execute("modRun = 6; ModHost.runStateDigest = nil")
    for g in room.players:
        g.rt.execute("ModHost.runStateDigest = nil")
    room.until(lambda: SIM not in hosts(room), 40)
    assert room.players[0]["#warps"] == 2, "the player is not sent anywhere for it"
    room.check()


# ------------------------------------------------------------------------------ slow, lost, late


def test_spelunkers_in_the_right_places_on_a_floor_nobody_has_judged_yet(monkeypatch):
    """What the host's floor came out like is still on its way: two good checks are not enough."""
    room = playing(monkeypatch)
    lua = room.sim.rt.execute
    lua("Network.runHostSlot = 1 ServerReturn.trial = { n = 1, s = 3, clean = 0, wrong = 0 }")
    assert room.sim["ServerReturn.onTrial()"]
    lua("for f = 120, 480, 120 do ServerReturn.onCheck(3, f, 2, 2) end")
    assert room.sim["ServerReturn.trial.ok"] is None
    lua("ServerReturn.onFloor(2, nil) for f = 600, 960, 120 do ServerReturn.onCheck(3, f, 2, 2) end")
    assert room.sim["ServerReturn.trial.ok"] is None, "that was the floor before"
    lua("ServerReturn.onFloor(3, nil) ServerReturn.onCheck(3, 1080, 2, 2)")
    assert room.sim["ServerReturn.trial.ok"] is None
    lua("ServerReturn.onCheck(3, 1200, 2, 2)")
    assert room.sim["ServerReturn.trial.ok"] == 1


def test_nobody_stands_still_when_it_comes_back_some_seconds_behind(monkeypatch):
    """It came in later than they did, so it is behind them. Players hold for a server that far
    behind, but not for this: the next door lets it catch up."""
    monkeypatch.setattr(whole_game, "SLOW", 1500)
    room = playing(monkeypatch)
    out(room)
    s = room.start_server_again(load_ms=6000)
    held = {}

    def almost():
        held[1] = [p["held"] for p in room.players]
        return SIM in hosts(room)
    room.until(almost, 60)
    behind = s["InputSync.behind()"]
    assert 200 < behind < 480
    room.run(5)
    assert [p["held"] for p in room.players] == held[1]
    room.until(lambda: screen(room.players[0]) > screen(s) and s["held"] is not None, 60)
    the_same_world(room)
    assert set(hosts(room)) == {SIM}
    room.check()


def test_a_slow_load_waits_for_a_door_that_lets_it_catch_up(monkeypatch):
    """It is in step but far behind: not the host yet, because everyone would stand at the next
    door for it."""
    monkeypatch.setattr(whole_game, "SLOW", 1500)
    room = playing(monkeypatch)
    out(room)
    s = room.start_server_again(load_ms=11000)
    room.until(lambda: lines(s, "behind the players"), 60)
    room.run(5)
    assert SIM not in hosts(room)


def test_one_that_never_catches_up_is_not_waited_for(monkeypatch):
    room = playing(monkeypatch)
    out(room)
    s = room.start_server_again(load_ms=25000)
    room.until(lambda: lines(s, "not this time"), 90)
    assert "the players are on screen" in lines(s, "not this time")[0]
    quiet(room, 2)


@pytest.mark.parametrize("seed", range(4))
def test_on_a_bad_line(monkeypatch, seed):
    import random
    dice = random.Random(seed)
    room = playing(monkeypatch, hosted=True)
    room.lose = lambda addr, data, port: dice.random() < 0.15
    out(room)
    room.start_server_again()
    back(room, 90)
    room.lose = None
    the_same_world(room)
    room.until(lambda: screen(room.players[0]) >= 8, 120)
    the_same_world(room)
    room.check()


@pytest.mark.parametrize("slow", [0, 60, 100, 120, 130, 140, 150, 170, 200, 240])
def test_the_players_at_a_door_while_it_becomes_the_host(monkeypatch, slow):
    """Whenever it is, no door is shut and no two games go through to different floors."""
    monkeypatch.setattr(whole_game, "SLOW", slow)
    room = playing(monkeypatch, hosted=True)
    out(room)
    room.start_server_again()
    back(room, 60)
    at = screen(room.players[0])
    began = room.ms
    room.until(lambda: screen(room.players[0]) >= at + 6, 60)
    assert room.ms - began < 40_000
    the_same_world(room)
    assert set(hosts(room)) == {SIM}
    room.check()


@pytest.mark.parametrize("frame", range(214, 232, 4))
def test_one_player_is_through_the_door_when_it_becomes_the_host(monkeypatch, frame):
    """The other has yet to hear that everyone was done, and from then on waits for the server's
    word. The server heard them all while it was still on the floor before, and must not need
    the first one to say so again, who is gone."""
    room = playing(monkeypatch)
    out(room)
    s = room.start_server_again()
    a, b = room.players
    late = []

    def lose(addr, data, port):
        """What a says of the door reaches the relay after the server is the host."""
        if port == a.port and '"tready"' in data and a.at[0] == 4 and not room.room.sim_in_run:
            late.append(room.ms)
            return True
        return False

    def play(n, game):
        if game.at[0] == 4:
            return 1 if s.at[0] == 3 and s.at[1] >= frame or s.at[0] > 3 else 0
        return walk(n, game)

    monkeypatch.setattr(whole_game, "SLOW", 30)
    room.lose, room.play = lose, play
    s.rt.execute("loadMs = 4000")
    room.until(lambda: all(p.at[0] >= 5 and p.at[1] > 60 for p in (a, b)), 60)
    assert late and SIM in hosts(room)
    assert not lines(a, "RESYNC WARP") and not lines(b, "RESYNC WARP")
    the_same_world(room)
    room.check()


# ----------------------------------------------------------------- something else happens meanwhile


def on_trial(room):
    room.until(lambda: room.sim["ServerReturn.onTrial()"] and room.sim["state.screen"] == 12
               and room.sim.at[1] > 20, 40)


@pytest.mark.parametrize("wrong", ["bombs = 55", "cursed = true", "health = 1"])
def test_a_door_while_it_is_on_trial(monkeypatch, wrong):
    """The relay says where it leads and with what (dev129), and this one goes by it as the players
    do. It has the run from the first player's game: what is wrong there is wrong here, too."""
    monkeypatch.setattr(whole_game, "SLOW", 0)  # through the door before two checks are done
    room = playing(monkeypatch, players=3)
    out(room)
    s = room.start_server_again()
    room.until(lambda: s["ServerReturn.onTrial()"] and s["state.screen"] == 13 and screen(s) % 2 == 0, 60)
    at = screen(s)
    for g in (s, room.players[0]):
        g.rt.execute(f"state.items.player_inventory[1].{wrong}")
    room.until(lambda: screen(s) > at and s.at[1] > 0, 20)
    for g, changes in ((s, 1), (room.players[0], 1), (room.players[1], 0), (room.players[2], 0)):
        line = lines(g, f"floor_go epoch={g['Network.inputEpoch']} screen={at} ")[-1]
        assert "from the relay" in line and f"changes={changes}" in line
    the_same_world(room)
    back(room)
    room.check()


def test_a_restart_while_it_is_on_trial(monkeypatch):
    room = playing(monkeypatch, hosted=True)
    out(room)
    room.start_server_again()
    on_trial(room)
    room.players[0].rt.execute("Network.requestRestart('r1', 'level')")
    room.until(lambda: all(p["state.level_count"] == 0 and p["state.level"] == 1 for p in room.players), 20)
    room.until(lambda: set(hosts(room)) == {SIM}, 60)
    room.run(2)
    the_same_world(room)
    room.check()


def test_a_restart_just_after_the_run_was_asked_for(monkeypatch):
    room = playing(monkeypatch, hosted=True)
    out(room)
    room.start_server_again()
    room.until(lambda: room.players[0]["ServerReturn.ask"] is not None, 20)
    room.players[0].rt.execute("Network.requestRestart('r1', 'level')")
    room.until(lambda: all(p["state.level_count"] == 0 and p["state.level"] == 1 for p in room.players), 20)
    room.until(lambda: set(hosts(room)) == {SIM}, 90)
    room.run(2)
    the_same_world(room)
    room.check()


def test_it_leaves_just_before_it_hears_that_it_is_back(monkeypatch):
    """It has told the relay that it fits, and steps out before the answer. The run must not be
    left with a host that is not in it."""
    room = playing(monkeypatch, hosted=True)
    out(room)
    s = room.start_server_again()
    room.until(lambda: room.room.sim_in_run, 60)
    assert s["ServerReturn.onTrial()"], "the answer is still on its way"
    s.rt.execute('EventSync.serverStepOut("a test")')
    room.run(3)
    assert SIM not in hosts(room) and len(set(hosts(room))) == 1
    assert not room.room.sim_in_run and not s["Network.isWorldHost()"]
    room.until(lambda: set(hosts(room)) == {SIM}, 60)  # ...and it comes in at a later floor
    the_same_world(room)
    room.check()


def test_everyone_dies_while_it_is_on_trial(monkeypatch):
    room = playing(monkeypatch)
    out(room)
    room.start_server_again()
    on_trial(room)
    room.play = lambda n, game: 2048 if game["state.screen"] == 12 else 0
    room.until(lambda: all(p["state.screen"] == 14 for p in room.players), 20)
    room.run(3)
    room.play = walk
    room.players[0].rt.execute("Network.requestRestart('r1', 'death')")
    room.until(lambda: all(p["state.screen"] == 12 for p in room.players), 20)
    room.until(lambda: set(hosts(room)) == {SIM}, 90)
    room.run(2)
    the_same_world(room)
    room.check()


def test_a_player_leaves_while_it_is_on_trial(monkeypatch):
    room = playing(monkeypatch, players=3)
    out(room)
    room.start_server_again()
    on_trial(room)
    left = room.players[2]
    left.rt.execute("Network.leave()")
    left.dead = True
    room.players = room.players[:2]
    back(room)
    the_same_world(room)
    assert room.sim["#made"] == room.players[0]["#made"] == 1
    room.check()


def leaves(room, n):
    left = room.players[n]
    left.rt.execute("Network.leave()")
    left.dead = True
    return [p for p in room.players if p is not left]


@pytest.mark.parametrize("trial", [False, True], ids=["as the host", "on trial"])
@pytest.mark.parametrize("frame", [70, 78, 82, 86, 89, 92])
@pytest.mark.parametrize("who", [1, 3], ids=["the first", "the last"])
def test_a_player_leaves_as_the_screen_changes(monkeypatch, who, frame, trial):
    """The last inputs of one who leaves can reach past the end of the screen. Then the others
    walk on into the next, some having heard of it and some not yet: they were to be of one
    mind about the frame from which that player is gone, and about the party the floor has."""
    monkeypatch.setattr(whole_game, "SLOW", 60)
    room = playing(monkeypatch, players=3)
    if trial:
        out(room)
        room.start_server_again()
    a, b = [p for n, p in enumerate(room.players, 1) if n != who]
    slot = {id(p): n for n, p in enumerate(room.players, 1)}
    room.play = lambda n, game: walk(slot[id(game)], game)
    room.until(lambda: a.at[0] % 2 == 0 and a.at[1] >= frame
               and (not trial or a["ServerReturn.expected()"]), 60)
    last = a.at[0]
    room.SLOWER = {b.port: 90, room.sim.port: 45}
    room.players = leaves(room, who - 1)
    seen = {}
    until = room.ms + 9000
    while room.ms < until:
        room.step()
        for g in (a, b, room.sim):
            if g is room.sim and not (g["ServerReturn.onTrial()"] or SIM in hosts(room)):
                continue
            if g["state.screen"] == 12 and g.at[0] > last:
                seen.setdefault(g.at, {})[g.port] = g.world()
    several = [v for v in seen.values() if len(v) > 1]
    assert len(several) > 200 and max(map(len, several)) == 3
    for at, worlds in seen.items():
        assert len(set(worlds.values())) == 1, at
    assert all(g["#made"] == 1 for g in (a, b, room.sim)), "what they had, once, for the others"
    room.check()


@pytest.mark.parametrize("frame", [84, 90, 93])
def test_a_restart_as_the_screen_changes(monkeypatch, frame):
    """One game has the next floor loaded already, another not yet: the new run is the same."""
    monkeypatch.setattr(whole_game, "SLOW", 60)
    room = playing(monkeypatch)
    out(room)
    a, b = room.players
    room.until(lambda: a.at[0] % 2 == 0 and a.at[1] >= frame, 40)
    room.SLOWER = {b.port: 130}
    before = a["Network.inputEpoch"]
    a.rt.execute("Network.requestRestart('again', 'level')")
    room.until(lambda: all(g["Network.inputEpoch"] != before and g.at[0] == 1 and g.at[1] > 100 for g in (a, b)), 20)
    room.SLOWER = {}
    the_same_world(room, [a, b])
    room.check()


def test_a_player_who_leaves_while_the_server_is_away_leaves_the_others_together(monkeypatch):
    """The room is the server's, there or not: the lowest slot leaving does not close it."""
    room = playing(monkeypatch, players=3)
    out(room)
    room.until(lambda: room.room.sim is None, 90)  # gone for the relay as well
    p2, p3 = room.players = leaves(room, 0)
    room.play = lambda n, game: walk(2 if game is p2 else 3, game)
    room.run(3)
    assert p2["Network.isInRun()"] and p3["Network.isInRun()"]
    room.start_server_again()
    back(room, 40)
    the_same_world(room)
    room.check()


@pytest.mark.parametrize("trial", [False, True], ids=["as the host", "on trial"])
def test_a_player_leaves_at_the_start_of_a_floor_it_is_still_loading(monkeypatch, trial):
    """They play a little of that floor, so they are of the party on it, on every game."""
    room = playing(monkeypatch, players=3, server_load_ms=800)
    if trial:
        out(room)
        room.start_server_again()
    room.until(lambda: screen(room.players[0]) == 3 and room.players[0].at[1] >= 15, 40)
    assert room.sim.at[0] < 3
    room.players = leaves(room, 2)
    room.until(lambda: room.sim.at[0] == 3 and room.sim.at[1] > 5, 20)
    assert room.sim["state.items.player_count"] == room.players[0]["state.items.player_count"] == 3
    the_same_world(room)
    room.until(lambda: screen(room.players[0]) == 5 and screen(room.sim) == 5, 40)
    assert room.sim["state.items.player_count"] == room.players[0]["state.items.player_count"] == 2
    the_same_world(room)
    room.check()


def test_its_game_dies_again_while_it_is_on_trial(monkeypatch):
    room = playing(monkeypatch)
    out(room)
    room.start_server_again()
    on_trial(room)
    room.kill_server()
    room.run(8)
    quiet(room, 2)
    room.start_server_again()
    back(room)
    the_same_world(room)
    room.check()


# ----------------------------------------------------------------------------- who may, who may not


@pytest.mark.parametrize("who", ["player", "server"])
def test_one_game_that_declines_it_is_enough(monkeypatch, who):
    files = {"mo_noback.on": ""}
    room = playing(monkeypatch, **{f"{who}_files": files})
    out(room)
    s = room.start_server_again()
    room.run(40)
    assert SIM not in hosts(room) and not lines(s, "on trial")


def test_a_game_started_again_finds_its_own_room(monkeypatch):
    room = playing(monkeypatch)
    first = room.sim["getFile('mo_server_id.txt')"]
    assert len(first.strip()) == 32
    out(room)
    s = room.start_server_again()
    room.run(2)
    assert s["Network.room"] == room.code and list(room.relay.rooms) == [room.code]
    assert s["getFile('mo_server_id.txt')"] == first


def test_a_copy_of_the_pack_folder_gets_a_room_of_its_own(monkeypatch):
    """Two games with one id: the first keeps its room, the second becomes another server."""
    room = Room(monkeypatch)
    id = room.sim["getFile('mo_server_id.txt')"]
    first = room.sim
    second = room.add_server(files={"mo_server_id.txt": id})
    room.until(lambda: len(room.relay.rooms) == 2, 60)
    room.run(3)
    assert first["Network.room"] == room.code and first["Network.phase"] == "lobby"
    assert second["Network.room"] != room.code
    assert second["getFile('mo_server_id.txt')"] != id == first["getFile('mo_server_id.txt')"]
