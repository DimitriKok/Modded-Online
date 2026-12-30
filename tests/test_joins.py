"""A player comes into a run that is on, at the next door (dev131): somebody new, somebody whose game
crashed, the room's first player, with the simulation server's game in the room and without. The
shipped Lua of every game on the real relay, on the small engine of tests/whole_game.py.

Until dev131 the run was warped to the floor it was on, for everybody, once somebody waited, and only
with a hosted mod whose run could be handed over whole. The others notice nothing now.

Run:  python -m pytest tests/test_joins.py -q
"""

from __future__ import annotations

import json
import random

import pytest

from player_rooms import OTHER_FLOOR, SPOIL, Bench, apart, bend_all, full, rich
from whole_game import Game, walk, whose

INDEX = """(function()
    for i, slot in pairs(Network.coopSlots or {}) do
        if slot == Network.slot then return i end
    end
    return 0
end)()"""


def index(game):
    """The number of a player's spelunker. Not always that of their slot: who comes in later is behind."""
    return int(game[INDEX])


def walks(n, game):
    i = index(game)
    return walk(i, game) if i else 0


def opened(monkeypatch, players=2, **more):
    """A room whose run is on 1-1, and everybody walks to the door and through it."""
    more.setdefault("server", False)
    room = Bench(monkeypatch, players=players, **more)
    room.play = walks
    room.start()
    room.floor(1)
    return room


def comes_in(room, game, seconds=60):
    """This game is let in and is on the floor behind the door. Returns that screen's number."""
    room.until(lambda: game["Network.isInRun()"], seconds)
    room.until(lambda: game["state.screen"] == 12 and game.at[1] > 0, 20)
    return game.at[0]


def alike(room, games=None, look=None):
    at, looks = room.one_frame(look, games, seconds=30)
    assert len(set(looks.values())) == 1, (at, apart({k: v.replace(" ", "\n") for k, v in looks.items()}))
    return at


def goes_on(room, floors=2, look=None):
    """Everybody plays on through so many doors, on one world."""
    for _ in range(floors):
        s = max(g.at[0] for g in room.alive)
        s += s % 2 == 0
        alike(room, look=look)
        room.floor(s + 2, 60)
        alike(room, look=look)
    room.check()


def party(room):
    """slot -> number of their spelunker, as every game has it. The same on all of them."""
    seen = {str(sorted((int(s), int(i)) for i, s in g["Network.coopSlots"].items() if not g[f"InputSync.isGone({s})"]))
            for g in room.alive}
    assert len(seen) == 1, seen
    return dict(eval(seen.pop()))


# ------------------------------------------------------------------ who comes, and into what


@pytest.mark.parametrize("hosted", [False, True])
@pytest.mark.parametrize("server", [False, True])
@pytest.mark.parametrize("players", [1, 2, 3])
def test_somebody_new(monkeypatch, players, server, hosted):
    room = opened(monkeypatch, players, server=server, hosted=hosted)
    new = room.newcomer()
    s = comes_in(room, new)
    assert party(room) == {n: n for n in range(1, players + 2)}
    assert s == 3 and new["state.items.player_count"] == players + 1
    goes_on(room, 2)
    assert room.room.referee is None or not room.said("came out differently")
    assert not room.said("could not come in")


@pytest.mark.parametrize("server", [False, True])
@pytest.mark.parametrize("order", ["our last ones first", "backwards", 17, 101])
@pytest.mark.parametrize("who", ["new", "cut off"])
def test_whatever_order_the_engine_has_our_callbacks_in(monkeypatch, who, order, server):
    """It keeps all of a script's in a hash map, by their numbers. With a large mod those that we register after it can come before those from the
    start. Then the end of a load was seen to before its beginning (until dev135), and nobody could come into a run any more."""
    monkeypatch.setattr(Game, {"backwards": "BACKWARDS", "our last ones first": "LATE_FIRST"}.get(order, "MIXED"), order)
    room = opened(monkeypatch, 2, server=server)
    if who == "new":
        somebody = room.newcomer()
    else:
        somebody = room.players[1]
        back = bend_all(room, [], somebody.port)
        room.run(10)
        back()
        room.until(lambda: somebody["state.screen"] == 11, 30)
    assert comes_in(room, somebody, 90) >= 3
    goes_on(room, 2)
    assert not room.said("could not come in")


@pytest.mark.parametrize("server", [False, True])
@pytest.mark.parametrize("who", [1, 2, 3])
def test_somebody_whose_game_crashed(monkeypatch, who, server):
    """...and is started again: the same slot, the same spelunker."""
    room = opened(monkeypatch, 3, server=server)
    room.players[who - 1].dead = True
    room.run(4)
    back = room.starts_again(who)
    assert back["Network.slot"] == who
    assert comes_in(room, back) == 3
    assert party(room) == {1: 1, 2: 2, 3: 3}
    # whose word counts as the world host's has not changed with it
    host = 5 if server else 2 if who == 1 else 1
    assert {g["Network.runHostSlot"] for g in room.alive} == {host} and room.room.run_host_slot == host
    goes_on(room, 2)


def test_an_engine_that_leaves_them_out(monkeypatch):
    """The engine builds the party from what this pack puts there, as far as anybody knows. If it does not
    have them all the same, every game puts them in itself, as it does at the start of a run."""
    rich(monkeypatch)
    room = opened(monkeypatch, 2)
    new = room.newcomer()
    for g in room.alive:
        g.rt.execute("""leftOut = 0
            set_callback(function()
                if players[3] ~= nil and leftOut == 0 then
                    leftOut = players[3].uid
                    players[3]:destroy()
                    players[3] = nil
                end
            end, ON.LEVEL)""")
    comes_in(room, new)
    assert all(g["leftOut"] > 0 and g["players[3].uid"] > g["leftOut"] for g in room.alive)
    goes_on(room, 1, look=full)


def test_who_was_dead_as_their_game_crashed(monkeypatch):
    """They come in alive, and are none of those whom a coffin could bring back."""
    rich(monkeypatch)
    room = opened(monkeypatch, 3)
    room.play = lambda n, game: 0
    room.until(lambda: len({g.at for g in room.alive}) == 1, 5)
    for g in room.players:
        g.rt.execute("players[2].health = 0; diesNow(players[2])")
    room.run(1)
    assert {g["state.items.player_inventory[2].time_of_death > 0"] for g in room.players} == {True}
    room.players[1].dead = True
    room.run(4)
    back = room.starts_again(2)
    room.play = walks
    comes_in(room, back)
    assert {(g["players[2].health"], g["state.items.player_inventory[2].time_of_death"]) for g in room.alive} == {(4, 0)}
    alike(room, look=full)
    goes_on(room, 1, look=full)


def test_whose_game_crashes_twice(monkeypatch):
    """What they had by then is there for the others, the second time as well."""
    rich(monkeypatch)
    room = opened(monkeypatch, 3)
    others, left = [room.players[0], room.players[2]], []
    for _ in range(2):
        room.play = lambda n, game: 0
        room.run(3)
        at = max(g["state.time_level"] for g in room.alive) + 60
        for g in room.alive:
            g.rt.execute(f"""afterTick = function() if state.time_level == {at} then
                players[2].inventory.bombs, players[2].inventory.ropes = 9, 8 end end""")
        room.run(3)
        before = others[0]["#made"]
        room.players[1].dead = True
        room.run(12)
        assert {g["#made"] for g in others} == {others[0]["#made"]}
        left.append(others[0]["#made"] - before)
        back = room.starts_again(2)
        room.play = walks
        comes_in(room, back)
        alike(room, look=full)
    assert left[0] == left[1] > 0, left


@pytest.mark.parametrize("server", [False, True])
@pytest.mark.parametrize("seconds", [20, 40])
def test_somebody_whose_line_was_gone(monkeypatch, seconds, server):
    """Nobody presses anything. The relay gives up on them, their game finds the room again by itself,
    waits in the camp and is in the run a door later."""
    room = opened(monkeypatch, 3, server=server)
    gone = room.players[1]
    line = bend_all(room, [], gone.port)
    room.run(seconds)
    assert not any(whose(c.push_addr[1]) == gone.port for c in room.room.clients.values())
    line()
    room.until(lambda: gone["Network.phase"] == "lobby" and gone["state.screen"] == 11, 40)
    comes_in(room, gone)
    assert gone["Network.slot"] == 2 and party(room) == {1: 1, 2: 2, 3: 3}
    goes_on(room, 1)


def test_the_place_of_one_who_left_is_somebody_elses(monkeypatch):
    """The room's first player goes. A stranger gets their slot, and with it their spelunker."""
    room = opened(monkeypatch, 3)
    room.leaves(room.players[0])
    room.run(1)
    new = room.newcomer()
    assert new["Network.slot"] == 1
    comes_in(room, new)
    assert party(room) == {1: 1, 2: 2, 3: 3}
    assert {g["Network.playerNames['1']"] for g in room.alive} == {f"port{new.port}"}
    goes_on(room, 2)


def test_two_at_one_door(monkeypatch):
    room = opened(monkeypatch, 2)
    a, b = room.newcomer(), room.newcomer()
    assert comes_in(room, a) == comes_in(room, b) == 3
    assert party(room) == {1: 1, 2: 2, 3: 3, 4: 4}
    parts = [len(json.dumps(p.msg, separators=(",", ":"))) for p in room.wire if p.kind == "runpart"]
    assert len(parts) >= 6 and max(parts) < 1200, "a packet of a size that gets through everywhere"
    goes_on(room, 2)


def test_one_after_the_other(monkeypatch):
    room = opened(monkeypatch, 1)
    for n in (2, 3, 4):
        assert comes_in(room, room.newcomer()) == 2 * n - 1
        alike(room)
    assert party(room) == {1: 1, 2: 2, 3: 3, 4: 4}
    goes_on(room, 2)


def test_who_comes_in_later_has_the_next_number(monkeypatch):
    """Slot 1 is free in a room of 2 and 3, and was not in the run: it began without them."""
    room = Bench(monkeypatch, players=3, server=False)
    room.leaves(room.players[0])
    room.players.pop(0)
    room.play = walks
    room.until(lambda: all(g["Network.isHost()"] == (g["Network.slot"] == 2) for g in room.alive), 5)
    room.start()
    room.floor(1)
    new = room.newcomer()
    assert new["Network.slot"] == 1
    comes_in(room, new)
    assert party(room) == {2: 1, 3: 2, 1: 3}
    goes_on(room, 2)


@pytest.mark.parametrize("what", ["curse", "gold", "power-up", "held", "bombs", "dead"])
def test_what_everybody_has_is_the_same_there(monkeypatch, what):
    """What the others had as they came through the door they have on the new game, too."""
    rich(monkeypatch)
    room = opened(monkeypatch, 2)
    room.play = lambda n, g: 0
    new = room.newcomer()
    room.until(lambda: len({g.at for g in room.alive if g is not new}) == 1, 5)
    for g in room.players[:2]:
        g.rt.execute(SPOIL[what])
    room.play = walks
    comes_in(room, new)
    alike(room, look=full)
    goes_on(room, 1, look=full)


def test_with_empty_hands_and_what_they_had_in_the_run(monkeypatch):
    """Alive, without bombs and ropes. Somebody new has nothing. One who was here before has their gold and
    their health."""
    rich(monkeypatch)
    room = opened(monkeypatch, 2)
    room.play = lambda n, g: 0
    room.until(lambda: len({g.at for g in room.alive}) == 1, 5)
    for g in room.players:
        g.rt.execute("""local v = players[2].inventory
            v.money, v.bombs, v.ropes, players[2].health = 700, 9, 9, 3; players[2].cursed = true
            players[2].powers[ENT_TYPE.ITEM_POWERUP_ANKH] = true""")
    room.play = walks
    room.players[1].dead = True
    room.run(4)
    back = room.starts_again(2)
    new = room.newcomer()
    comes_in(room, back)
    comes_in(room, new)
    alike(room, look=full)
    has = ("(function(i) local v, p = players[i].inventory, players[i]; return string.format('%d %d %d %d %s %d', p.health,"
           " v.bombs, v.ropes, v.money + v.collected_money_total, tostring(p:is_cursed()), #p:get_powerups()) end)")
    for g in room.alive:
        assert g[has + "(2)"].startswith("3 0 0 7"), g[has + "(2)"]
        assert g[has + "(2)"].endswith("false 0")
        assert g[has + "(3)"] == "4 0 0 0 false 0"


@pytest.mark.parametrize("health", [2, 50])
def test_a_stranger_has_nothing_of_whose_place_it_was(monkeypatch, health):
    """They get the slot of somebody who has left the run, and came in with that one's health and gold."""
    rich(monkeypatch)
    room = opened(monkeypatch, 3)
    room.play = lambda n, g: 0
    room.until(lambda: len({g.at for g in room.alive}) == 1, 5)
    for g in room.players:
        g.rt.execute(f"players[1].inventory.money, players[1].health = 70000, {health}")
    room.play = walks
    room.run(0.5)
    room.leaves(room.players[0])
    room.run(1)
    new = room.newcomer()
    comes_in(room, new)
    assert new["Network.slot"] == 1
    for g in room.alive:
        assert g["players[1].health"] == 4
        assert g["players[1].inventory.money + players[1].inventory.collected_money_total"] == 0
    goes_on(room, 1, look=full)


# ------------------------------------------------------------------ the others


FLAGS = "local p = state.items.player_inventory; return {p[1].is_companion_cursed[1], p[3].is_companion_cursed[1], state.items.is_pet_cursed[1]}"


def test_what_their_last_run_has_left_in_their_game(monkeypatch):
    """The lists of true and false, too. A hired hand of player 1 stayed cursed on that game alone."""
    room = opened(monkeypatch, 2)
    new = room.newcomer()
    new.rt.execute("""for i = 1, 4 do state.items.player_inventory[i].is_companion_cursed[1] = true end
        state.items.is_pet_cursed[1], state.waddler_storage[1] = true, 500""")
    comes_in(room, new)
    alike(room)
    for g in room.alive:
        assert list(g.rt.execute(FLAGS).values()) == [False] * 3, g.port
    goes_on(room, 1)


def frames_of(room, games, seconds):
    began = [(g.at, g["ticks"], g["held"]) for g in games]
    room.run(seconds)
    return [(g["ticks"] - b[1], g["held"] - b[2]) for g, b in zip(games, began)]


@pytest.mark.parametrize("load_ms", [0, 4000])
def test_nobody_waits_for_them(monkeypatch, load_ms):
    """The games of the others play just what they play when nobody comes, whatever the new one's
    machine takes to load."""
    played = []
    for comes in (False, True):
        with monkeypatch.context() as patched:
            room = opened(patched, 2)
            if comes:
                new = room.newcomer(load_ms=load_ms)
            else:
                room.run(1)  # (as long as the other one takes to join)
            two = room.players[:2]
            room.until(lambda: all(g.at[0] == 3 and g.at[1] > 0 for g in two), 60)
            played.append(frames_of(room, two, 8))
            if comes:
                assert new.at[0] == 3
                alike(room)
    assert [p[1] for p in played[1]] == [p[1] for p in played[0]] == [0, 0], played


@pytest.mark.parametrize("server", [False, True])
@pytest.mark.parametrize("seconds", [25, 40])
def test_a_slow_machine_comes_in(monkeypatch, seconds, server):
    """The others are on that floor for longer than its load takes. They play on, what is wrong on one of
    them is put right meanwhile, and at the end it is one of them."""
    rich(monkeypatch)
    room = opened(monkeypatch, 2, server=server)
    new = room.newcomer(load_ms=seconds * 1000)
    two = room.players[:2]
    room.until(lambda: all(g.at[0] == 3 and g.at[1] > 0 for g in two), 60)
    room.play = lambda n, game: 0
    room.run(2)
    two[1].rt.execute(SPOIL["item too many"])
    held = [g["held"] for g in two]
    room.run(8)
    assert not new.at[0] == 3, "it is still loading"
    alike(room, two, full)
    room.until(lambda: new.at[0] == 3 and new.at[1] > 0, seconds)
    room.run(20)
    alike(room, look=full)
    assert [g["held"] for g in two] == held and not room.said("could not come in")
    room.play = walks
    goes_on(room, 1)


def test_a_door_that_asks_nobody(monkeypatch):
    """Alone in the run, nobody waits for the relay's word at a door unless somebody waits in the camp."""
    room = opened(monkeypatch, 1)
    room.floor(3)
    assert not room.said("floor_go")
    new = room.newcomer()
    assert comes_in(room, new) == 5
    assert len(room.said("floor_go")) == 1


def test_nobody_comes_in_after_all(monkeypatch):
    """The server's game asks for whoever waits in the camp, and they are gone by then. The run is
    not sent to nobody."""
    room = opened(monkeypatch, 2, server=True)
    there = list(room.alive)
    room.newcomer()
    room.until(lambda: room.sim["Joins.somebodyWaits()"], 20)
    monkeypatch.setattr(room.relay, "waiting", lambda room: [])
    room.until(lambda: all(g.at[0] == 3 and g.at[1] > 0 for g in there), 60)
    assert any(p.kind == "coming" for p in room.wire) and not any(p.kind == "runpart" for p in room.wire)
    alike(room, there)
    room.check()


# ------------------------------------------------------------------ on a bad line


JOINING = ("coming", "runpart", "floor_go", "tready", "ready", "lobby", "run_start", "player_left", "endrun", "ended")


@pytest.mark.parametrize("server", [False, True])
@pytest.mark.parametrize("how", [
    lambda n: [] if random.Random(n).random() < 0.5 else [0],  # half of them lost
    lambda n: [0, 45, 90],                   # all of them three times
    lambda n: [n * 37 % 160],                # in another order
], ids=["lost", "doubled", "turned round"])
def test_on_a_bad_line(monkeypatch, how, server):
    room = opened(monkeypatch, 2, server=server)
    room.bend(JOINING, how)
    new = room.newcomer()
    comes_in(room, new)
    goes_on(room, 2)
    assert not room.said("could not come in")


def test_with_every_packet_late_now_and_then(monkeypatch):
    room = opened(monkeypatch, 3)
    room.rules.append(lambda way, port, m: [70] if room.steps % 50 < 5 else None)
    new = room.newcomer()
    comes_in(room, new)
    goes_on(room, 3)


# ------------------------------------------------------------------ it does not work out


def in_the_camp_again(room, game, seconds=40):
    room.until(lambda: room.said("could not come in"), seconds)
    room.until(lambda: game["state.screen"] == 11 and not game["Network.isInRun()"], 10)


@pytest.mark.parametrize("server", [False, True])
def test_a_game_that_is_not_there_in_time(monkeypatch, server):
    """The others play on, and are not held for longer than for anybody. It comes in at the next
    door, for the machine is quick enough by then."""
    room = opened(monkeypatch, 2, server=server)
    new = room.newcomer(load_ms=45_000)
    others = [g for g in room.alive if g is not new]
    room.until(lambda: new["Network.isInRun()"], 60)
    held = [g["held"] for g in others]
    room.until(lambda: room.said("could not come in: their game was not there in time"), 40)
    room.run(1)
    assert all(g["held"] - h < 6 * 60 for g, h in zip(others, held)), "they stood still for it for too long"
    new.rt.execute("loadMs = 0")
    room.until(lambda: new["state.screen"] == 11 and not new["Network.isInRun()"], 60)
    assert party_of(others) == {1: 1, 2: 2}
    comes_in(room, new)
    goes_on(room, 1)


def party_of(games):
    seen = {str(sorted((int(s), int(i)) for i, s in g["Network.coopSlots"].items() if not g[f"InputSync.isGone({s})"]))
            for g in games}
    assert len(seen) == 1, seen
    return dict(eval(seen.pop()))


@pytest.mark.parametrize("server", [False, True])
def test_whose_floor_is_another_one(monkeypatch, server):
    """Nobody loads a floor again for somebody who has just come in: they are out, and try again."""
    room = opened(monkeypatch, 2, server=server)
    new = room.newcomer()
    new.rt.execute(OTHER_FLOOR)
    two = room.players[:2]
    in_the_camp_again(room, new)
    assert not any(p.kind == "floor_warp" for p in room.wire)
    assert {g.at[0] for g in two} == {3}
    assert room.said("could not come in: their floor came out differently")
    assert comes_in(room, new) == 5
    goes_on(room, 1)


@pytest.mark.parametrize("mode", ["off", "log"])
def test_whose_floor_is_another_one_where_the_relay_only_looks_on(monkeypatch, mode):
    """...or not even that. Then their own game says so, by the floor of the server's game."""
    room = opened(monkeypatch, 2, server=True, mode=mode)
    new = room.newcomer()
    new.rt.execute(OTHER_FLOOR)
    in_the_camp_again(room, new)
    assert room.said("could not come in: their floor came out different")
    assert comes_in(room, new) == 5
    goes_on(room, 1)
    assert {g.at[0] for g in room.players[:2]} == {7} and not any(p.kind == "floor_warp" for p in room.wire)


@pytest.mark.parametrize("server", [False, True])
def test_whose_second_floor_is_another_one(monkeypatch, server):
    """What a mod keeps of the run may show one floor later. They are still new there: they are out, and
    nobody else loads anything."""
    room = opened(monkeypatch, 2, server=server)
    new = room.newcomer()
    comes_in(room, new)
    new.rt.execute(OTHER_FLOOR)
    two = room.players[:2]
    room.until(lambda: all(g.at[0] == 5 and g.at[1] > 0 for g in two), 60)
    room.until(lambda: not new["Network.isInRun()"], 10)
    assert not any(p.kind in ("floor_warp", "resync_req") for p in room.wire)
    assert comes_in(room, new) == 7
    goes_on(room, 1)


@pytest.mark.parametrize("floors, asks", [(0, False), (1, False), (2, True)])
def test_who_is_new_asks_nobody_to_load_a_floor_again(monkeypatch, floors, asks):
    """...whatever makes their game want it. What is wrong there is its own: it did not come across."""
    room = opened(monkeypatch, 2)
    new = room.newcomer()
    comes_in(room, new)
    for _ in range(floors):
        room.floor(new.at[0] + 2)
    room.play = lambda n, game: 0
    room.run(2)
    new.rt.execute("EventSync.requestFloorRegen()")
    room.run(1)
    assert any(p.kind == "resync_req" for p in room.wire) is asks


@pytest.mark.parametrize("when", ["coming", "runpart"])
def test_who_is_not_in_the_camp_any_more(monkeypatch, when):
    """They have gone to the main menu in that second, to choose somebody else. The run cannot be put in
    there. It is one try less, and the next door is theirs once they are in the camp again."""
    room = opened(monkeypatch, 2)
    new = room.newcomer()
    room.until(lambda: any(p.kind == when for p in room.wire), 60)
    new.rt.execute("state.screen_next = SCREEN.MENU; state.loading, state.fade_timer = FADE.OUT, 8")
    room.until(lambda: room.said("could not come in: their game was not in the camp any more"), 10)
    room.run(1)
    assert new["state.screen"] == 4 and new["Network.phase"] == "lobby" and not new["Network.isInRun()"]
    new.rt.execute("warp(1, 1, THEME.BASE_CAMP)")
    assert comes_in(room, new) == 5
    goes_on(room, 1)


def test_whose_mod_is_in_another_run(monkeypatch):
    """The floor is alike, and what the mod keeps is not: it would show later. This game sees it."""
    room = opened(monkeypatch, 2, hosted=True)
    new = room.newcomer()
    new.rt.execute("local digest = ModHost.runStateDigest; ModHost.runStateDigest = function() return digest() + 1 end")
    room.until(lambda: new["Network.isInRun()"], 60)
    room.until(lambda: not new["Network.isInRun()"] and new["state.screen"] == 11, 10)
    assert room.said("could not come in: a mod's run was not the others'")
    assert not room.said("came out differently")
    assert "a mod's run was not the others'). Trying again at the next door" in new.said[-1]
    room.until(lambda: len(room.said("could not come in: a mod's run")) == 2, 60)
    room.run(1)
    assert "a mod's run was not the others'). You're in the next one" in new.said[-1]


@pytest.mark.parametrize("server", [False, True])
def test_twice_and_then_the_next_run(monkeypatch, server):
    """...whoever sees it first: the relay, or with the server's game in the room their own."""
    room = opened(monkeypatch, 2, server=server)
    new = room.newcomer()
    new.rt.execute(OTHER_FLOOR + "; set_callback(function() otherFloor = true end, ON.PRE_LOAD_SCREEN)")
    room.until(lambda: len(room.said("could not come in")) == 2, 90)
    room.until(lambda: new["state.screen"] == 11 and not new["Network.isInRun()"], 10)
    room.floor_of = None
    s = max(g.at[0] for g in room.players[:2])
    room.until(lambda: min(g.at[0] for g in room.players[:2]) >= s + 2, 60)
    assert not new["Network.isInRun()"] and len(room.said("comes in on screen")) == 2
    assert any("You're in the next one" in t for t in new.said)
    # the next run has them in it from the start
    new.rt.execute("set_callback(function() otherFloor = false end, ON.PRE_LOAD_SCREEN)")
    room.restart()
    room.until(lambda: all(g["Network.isInRun()"] and g.at == (1, 5) or g.at[0] == 1 and g.at[1] > 5 for g in room.alive), 30)
    assert party(room) == {1: 1, 2: 2, 3: 3}


@pytest.mark.parametrize("when", ["at the door", "with the run half sent"])
def test_the_one_whose_run_it_was_to_be_is_gone(monkeypatch, when):
    """The world host's game dies as somebody comes in. They come in at the next door."""
    room = opened(monkeypatch, 3)
    new = room.newcomer()
    if when == "at the door":
        room.until(lambda: any(p.kind == "coming" for p in room.wire), 60)
    else:
        room.bend("runpart", lambda n: [] if n > 1 else [0], way="up")
        room.until(lambda: any(p.kind == "runpart" and p.way == "up" for p in room.wire), 60)
    room.leaves(room.players[0], "crash")
    room.rules.clear()
    room.until(lambda: room.said("could not come in"), 40)
    comes_in(room, new)
    goes_on(room, 1)


@pytest.mark.parametrize("how", ["leave", "crash", "endrun"])
def test_who_comes_in_leaves_again(monkeypatch, how):
    """At once, before any other game has let them in: every one of them does, and they are gone there from
    the same frame on."""
    room = opened(monkeypatch, 2)
    new = room.newcomer()
    room.until(lambda: any(p.kind == "coming" for p in room.wire), 60)
    room.leaves(new, how)
    two = room.players[:2]
    room.until(lambda: all(g.at[0] == 3 and g.at[1] > 0 for g in two), 60)
    room.until(lambda: 3 not in party_of(two), 30)
    room.run(2)
    assert party_of(two) == {1: 1, 2: 2}
    alike(room, two)
    goes_on(room, 1)


@pytest.mark.parametrize("load_ms, after", [(0, 0), (3000, 0.5), (3000, 2)])
def test_the_world_host_leaves_when_the_run_is_sent(monkeypatch, load_ms, after):
    """Who comes in has the lowest slot, so they are the world host before their own game has loaded
    that floor. It was built from the seed the whole run had begun with."""
    room = opened(monkeypatch, 3)
    room.players[0].dead = True
    room.run(4)
    room.floor(3, 60)
    back = room.starts_again(1)
    back.rt.execute(f"loadMs = {load_ms}")
    room.until(lambda: room.said("goes to slot 1"), 60)
    room.run(after)
    room.leaves(room.players[1])
    assert comes_in(room, back) == 5
    assert back["Network.isWorldHost()"] and not room.said("could not come in")
    room.run(1)
    assert party(room) == {1: 1, 3: 3}
    goes_on(room, 1)


def test_the_world_host_leaves_when_who_comes_in_has_left_again(monkeypatch):
    """...before anybody has loaded that floor. The one who comes in had the lowest slot, and was still counted."""
    room = opened(monkeypatch, 3)
    room.leaves(room.players[0])
    room.run(1)
    new = room.newcomer()
    assert new["Network.slot"] == 1
    _, two, three = room.players[:3]
    room.until(lambda: three["next(Joins.doors) ~= nil"], 60)
    room.leaves(new)
    room.leaves(two)
    room.until(lambda: three["Network.runHostSlot"] != 2, 1)
    assert three["state.screen"] == 13, "it has not loaded it yet"
    assert three["Network.runHostSlot"] == room.room.run_host_slot == 3
    room.floor(3, 60)
    assert party_of([three]) == {3: 3}


@pytest.mark.parametrize("ms", [250, 290])
def test_one_game_is_sent_past_the_door_they_come_in_at(monkeypatch, ms):
    """Nothing the relay says for good reaches that game for a while. Then it hears in one go who comes
    in at the door, where it leads, and that everybody loads another floor. It went straight there,
    and had one spelunker less than the others for the rest of the run."""
    room = opened(monkeypatch, 3)
    room.newcomer()
    three = room.players[2]
    rule = room.bend(("coming", "floor_go", "floor_warp", "tready", "player_left"), [], way="down", port=three.port)
    room.until(lambda: any(p.kind == "floor_warp" for p in room.wire), 60)
    room.run(ms / 1000)
    room.rules.remove(rule)
    room.until(lambda: all(g.at[0] >= 11 and g.at[1] > 30 for g in room.players[:3]), 40)
    room.run(1)
    assert {g["state.items.player_count"] for g in room.players[:3]} == {4}
    room.until(lambda: len(party_of(room.alive)) == 4, 90)
    goes_on(room, 1)


@pytest.mark.parametrize("leaves", [True, False])
def test_one_game_is_sent_past_the_door_of_somebody_who_is_gone_again(monkeypatch, leaves):
    """They left, or their game was not there yet and the relay has them out before everybody loads that other floor. The third one
    hears all of it in one go. They are gone there from the same frame on every game."""
    room = opened(monkeypatch, 3)
    new, three = room.newcomer(), room.players[2]
    rule = room.bend(("coming", "floor_go", "floor_warp", "tready", "player_left"), [], way="down", port=three.port)
    room.until(lambda: any(p.kind == "coming" for p in room.wire), 60)
    new.rt.execute("loadMs = 60000")
    if leaves:
        room.leaves(new)
    room.players[:] = room.players[:3]
    seen = room.first_frames(room.players, 12)
    room.until(lambda: any(p.kind == "floor_warp" and p.way == "down" for p in room.wire), 60)
    room.run(0.25)
    room.rules.remove(rule)
    room.until(lambda: all(g.at[0] == 12 and g.at[1] > 30 for g in room.players), 40)
    said = [p.kind for p in room.wire if p.port == 22001 and p.way == "down" and p.kind in ("player_left", "floor_warp")]
    assert said[0] == "player_left" and "floor_warp" in said
    assert len([f for f in seen if len(seen[f]) == 3]) >= 25
    assert [f for f in seen if len(set(seen[f].values())) > 1] == []
    room.leaves(new)
    goes_on(room, 1)


def test_another_one_is_stuck_where_they_are_new(monkeypatch):
    """Nothing the relay says for good reaches the third one at the door after that. Everybody sees them
    stand behind, and asks for one floor for all. Who was new took it for a fault of their own and was out."""
    room = opened(monkeypatch, 3)
    new = room.newcomer()
    comes_in(room, new)
    three = room.players[2]
    rule = room.bend(("floor_go", "floor_warp", "tready", "player_left", "resync_req"), [], way="down", port=three.port)
    room.until(lambda: any(p.kind == "floor_warp" for p in room.wire) or room.said("could not come in"), 90)
    room.rules.remove(rule)
    room.until(lambda: all(g.at[0] > 10 and g.at[1] > 30 for g in room.alive), 30)
    assert not room.said("could not come in")
    assert party(room) == {1: 1, 2: 2, 3: 3, 4: 4}
    goes_on(room, 1)


def test_the_relay_gives_up_on_them_as_they_are_let_in(monkeypatch):
    """Their game stood still for ten seconds just then. It goes into the run, hears that the relay does not
    know it any more, and stood on that floor alone for good: not in the camp, and in no run."""
    room = opened(monkeypatch, 2)
    new = room.newcomer()
    room.until(lambda: any(p.kind == "coming" for p in room.wire), 60)
    new.frozen_until = room.ms + 10_000
    room.until(lambda: room.said("timed out"), 20)
    room.until(lambda: new["state.screen"] == 11 and new["Network.phase"] == "lobby" and not new["Network.isInRun()"]
               and new["state.loading"] == 0, 20)
    room.until(lambda: len(room.room.clients) == 3, 10)
    comes_in(room, new)
    assert party(room) == {1: 1, 2: 2, 3: 3}
    goes_on(room, 1)


# ------------------------------------------------------------------ afterwards


@pytest.mark.parametrize("server", [False, True])
def test_a_restart_has_everybody_in_it(monkeypatch, server):
    room = opened(monkeypatch, 2, server=server)
    new = room.newcomer()
    comes_in(room, new)
    room.restart()
    room.until(lambda: all(g.at[0] == 1 and g.at[1] > 0 for g in room.alive), 40)
    assert party(room) == {1: 1, 2: 2, 3: 3}
    goes_on(room, 1)


@pytest.mark.parametrize("steps", [0, 6, 12, 18, 40])
def test_a_restart_while_they_are_on_their_way(monkeypatch, steps):
    """The warp out of the camp sets where the run starts, on that game to the floor they were to come
    in on. It stayed so for all of the next run."""
    room = opened(monkeypatch, 2)
    new = room.newcomer()
    room.until(lambda: any(p.kind == "coming" for p in room.wire), 60)
    for _ in range(steps):
        room.step()
    run = room.restart()
    room.until(lambda: all(g["Network.inputEpoch"] == run and g.at[0] == 1 and g.at[1] > 60 for g in room.alive), 30)
    assert new["Network.isInRun()"] and not room.said("came out differently")
    alike(room)
    goes_on(room, 1)


@pytest.mark.parametrize("who", [0, 2])
def test_the_floor_they_come_in_on_is_loaded_again(monkeypatch, who):
    """One of those who were there has another floor than the rest. They load it again, and who was on
    the way in is out: they are in a door later, and it does not count as one of their tries."""
    rich(monkeypatch)
    room = opened(monkeypatch, 3)
    room.play = lambda n, g: 0
    new = room.newcomer()
    room.until(lambda: len({g.at for g in room.alive if g is not new}) == 1, 5)
    for g in room.alive:
        if g is not new:
            for what in ("curse", "gold", "power-up", "held", "bombs"):
                g.rt.execute(SPOIL[what])
    room.play = walks
    room.until(lambda: all(g.at[0] == 2 and g.at[1] > 10 for g in room.players[:3]), 60)
    room.players[who].rt.execute(OTHER_FLOOR)
    room.until(lambda: any(p.kind == "floor_warp" for p in room.wire), 60)
    room.until(lambda: new["state.screen"] == 11 and not new["Network.isInRun()"], 20)
    others = room.players[:3]
    alike(room, others, look=full)
    assert party_of(others) == {1: 1, 2: 2, 3: 3}
    comes_in(room, new)
    assert party(room) == {1: 1, 2: 2, 3: 3, 4: 4}
    alike(room, look=full)
    goes_on(room, 1, look=full)
    assert [line[-7:] for line in room.said("comes in on screen")] == ["(try 1)"] * 2


def test_the_servers_game_waits_for_their_word_once_they_are_there(monkeypatch):
    """Not before that. What is wrong on their game is put right on their first floor, too, though what
    they say of each frame comes after the others' word."""
    rich(monkeypatch)
    room = opened(monkeypatch, 2, server=True)
    new = room.newcomer()
    room.bend("chk", [90], way="up", port=new.port)
    s = comes_in(room, new)
    room.play = lambda n, g: 0
    room.run(1)
    new.rt.execute(SPOIL["bombs"])
    room.run(8)
    assert {g.at[0] for g in room.alive} == {s}
    alike(room, look=full)
    room.check()


def test_what_they_came_in_with_is_for_that_load_only(monkeypatch):
    """The floor is loaded again once they play on it, and something has happened there since."""
    room = opened(monkeypatch, 2)
    new = room.newcomer()
    s = comes_in(room, new)
    room.until(lambda: all(g.at[0] == s for g in room.alive), 10)
    room.one_frame()
    for g in room.alive:
        g.rt.execute("state.kali_favor = 7; state.kills_npc = 2")
    room.room.floor_from = 1
    room.relay.sequence_event(room.room, 0, "resync_req", {"regen": 1, "w": 1, "l": 2, "t": 1, "by": 1})
    room.until(lambda: all(g.at[0] > s + 1 and g.at[1] > 0 for g in room.alive), 20)
    assert [(g["state.kali_favor"], g["state.kills_npc"]) for g in room.alive] == [(7, 2)] * 3
    alike(room)
    goes_on(room, 1)


@pytest.mark.parametrize("slot", [1, 3])
def test_a_later_floor_is_loaded_again_with_them(monkeypatch, slot):
    """Not new any more, they are like everybody."""
    room = opened(monkeypatch, 3)
    new = room.newcomer()
    comes_in(room, new)
    room.floor(7, 90)
    room.players[slot].rt.execute(OTHER_FLOOR)
    room.until(lambda: any(p.kind == "floor_warp" for p in room.wire), 60)
    room.until(lambda: all(g.at[0] > 9 and g.at[1] > 0 for g in room.alive), 40)
    alike(room)
    goes_on(room, 1)
    assert party(room) == {1: 1, 2: 2, 3: 3, 4: 4}


def test_a_later_floor_that_never_comes_out_alike_for_them(monkeypatch):
    """What a mod keeps did not all come across, and shows floors later. Loading it once more did not
    help, and those who were here from the start agree: who came in is out, and nobody else."""
    room = opened(monkeypatch, 2)
    new = room.newcomer()
    comes_in(room, new)
    room.floor(7, 90)
    new.rt.execute(OTHER_FLOOR + "; set_callback(function() otherFloor = true end, ON.PRE_LOAD_SCREEN)")
    two = room.players[:2]
    room.until(lambda: room.said("could not come in"), 90)
    room.run(3)
    assert party_of(two) == {1: 1, 2: 2}
    assert room.said("who came into this run at a door")
    alike(room, two)


def test_who_came_in_can_be_the_world_host(monkeypatch):
    """The others leave one after the other. The run is theirs then, and somebody else can come in."""
    room = opened(monkeypatch, 2)
    new = room.newcomer()
    comes_in(room, new)
    for g in room.players[:2]:
        room.leaves(g)
        room.run(1)
    assert new["Network.isWorldHost()"] and room.room.run_host_slot == 3
    room.floor(max(new.at[0] + 2, 5))
    another = room.newcomer()
    comes_in(room, another)
    goes_on(room, 1)


def test_the_servers_game_comes_back_to_a_run_with_them(monkeypatch):
    room = opened(monkeypatch, 2, server=True)
    new = room.newcomer()
    comes_in(room, new)
    room.kill_server()
    room.until(lambda: not room.room.sim_in_run, 10)
    room.start_server_again()
    room.until(lambda: room.room.sim is not None and room.room.sim_in_run, 90)
    assert party_of([*room.players, room.sim]) == {1: 1, 2: 2, 3: 3}
    goes_on(room, 1)


def test_the_servers_game_and_a_player_at_one_door(monkeypatch):
    room = opened(monkeypatch, 2, server=True)
    room.kill_server()
    room.run(8)
    room.start_server_again()
    room.until(lambda: room.room.sim is not None and room.room.sim.at == "camp", 20)
    new = room.newcomer()
    comes_in(room, new)
    room.until(lambda: room.room.sim_in_run, 60)
    goes_on(room, 1)


# ------------------------------------------------------------------ turned off


def test_a_file_turns_it_off(monkeypatch):
    room = opened(monkeypatch, 2, player_files={2: {"mo_nojoin.on": ""}})
    new = room.newcomer()
    assert new["Network.roomJoins"] is None
    s = room.players[0].at[0]
    room.until(lambda: room.players[0].at[0] >= s + 4, 90)
    assert not new["Network.isInRun()"] and not any(p.kind == "coming" for p in room.wire)
