"""One bad connection no longer holds everyone (dev127): whole games in a room.

A frame is played once everyone's input for it is there. Until dev127 a player whose packets
stopped for a second stopped the game for all of them for that second. Now the relay repeats
their last input, for every game and for their own, and their game catches up.

What must hold, whatever the network does: every game plays every frame of a level on the same
inputs. So each game here keeps a tape of what the engine was fed, and of the world every few
frames, and all tapes are compared.

Run:  python -m pytest tests/test_late_player.py -q
"""

from __future__ import annotations

import random

import pytest

import whole_game
from whole_game import RELAY, Room, walk

TAPE = """
tape, worlds, lastPlayed, lastKey = {}, {}, 0, nil
function afterTick()
    local s, f = InputSync.position()
    local key, before = s .. ":" .. (f - 1), lastKey
    lastKey = key
    if state.screen ~= SCREEN.LEVEL or state.time_level == lastPlayed or state.time_level <= 1 then return end -- (a floor is loaded with its time at 1)
    lastPlayed = state.time_level
    if state.time_level == 2 and key == before then return end -- the update that ends the fade: the gate has not come to this floor yet
    local fed = {}
    for i = 1, state.items.player_count do fed[i] = state.player_inputs.player_slots[i].buttons_gameplay end
    tape[key] = table.concat(fed, " ")
    if f % 20 == 0 then worlds[key] = lookAtIt() end
end
"""


class Late(Room):
    """A room that keeps the tapes, and how long each game stood still."""

    def __init__(self, monkeypatch, files=None, **more):
        self.files = files or {}  # by player
        self.cuts = []  # (port, from, to, up, down): what does not get through
        self.still, self.worst, self.where = {}, {}, {}
        super().__init__(monkeypatch, lose=self.lost, **more)
        for g in self.games.values():
            self.record(g)

    def add_player(self, n, files=None):
        return super().add_player(n, dict(files or {}, **self.files.get(n, {})))

    def record(self, g):
        g.rt.execute("lookAtIt = " + whole_game.WORLD)
        g.rt.execute(TAPE)

    def lost(self, addr, data, port):
        for who, start, end, up, down in self.cuts:
            if start <= self.ms < end and ((up and addr == RELAY and port == who) or (down and addr[1] == who)):
                return True
        return False

    def cut(self, game, seconds, up=True, down=True, after=0.0):
        self.cuts.append((game.port, self.ms + after * 1000, self.ms + (after + seconds) * 1000, up, down))

    def freeze(self, game, seconds):
        game.frozen_until = self.ms + seconds * 1000

    def step(self):
        super().step()
        for g in self.games.values():
            at = g.at
            if self.where.get(g.port) != at or g["state.screen"] != 12 or g["state.loading"] != 0:
                self.where[g.port], self.still[g.port] = at, self.ms
            self.worst[g.port] = max(self.worst.get(g.port, 0), self.ms - self.still[g.port])

    def level(self, seconds=1.5):
        """Some way into a level that has begun."""
        self.until(lambda: all(p["state.screen"] == 12 and p["state.loading"] == 0 for p in self.players), 30)
        self.run(seconds)
        self.worst.clear()

    def together(self):
        """Every game played every frame on the same inputs, and has the same world."""
        first, *others = [g for g in self.games.values() if not g.dead]
        tapes = {g.port: dict(g["tape"]) for g in [first, *others]}
        worlds = {g.port: dict(g["worlds"]) for g in [first, *others]}
        n = 0
        for g in others:
            for key in tapes[first.port].keys() & tapes[g.port].keys():
                assert tapes[first.port][key] == tapes[g.port][key], (
                    f"{key}: {first.port} played {tapes[first.port][key]}, {g.port} {tapes[g.port][key]}\\n" + self.story())
                n += 1
            for key in worlds[first.port].keys() & worlds[g.port].keys():
                assert worlds[first.port][key] == worlds[g.port][key], (key, g.port)
        assert n > 300, "nothing to compare"
        # and nobody left a frame out
        for port, tape in tapes.items():
            last = {}
            for key in tape:
                s, f = map(int, key.split(":"))
                last[s] = max(last.get(s, 0), f)
            for s, end in last.items():
                gaps = [f for f in range(end) if f"{s}:{f}" not in tape]
                assert not gaps, (port, s, end, gaps[:10])

    def same_end(self):
        """The newest world that every game has looked at is the same one."""
        worlds = [dict(g["worlds"]) for g in self.games.values() if not g.dead]
        common = set.intersection(*(set(w) for w in worlds))
        key = max(common, key=lambda k: tuple(map(int, k.split(":"))))
        assert len({w[key] for w in worlds}) == 1, (key, self.story())
        return key


def moving(n, game):
    """To and fro on a level, everybody in their own time; nobody ever leaves it."""
    if game["state.screen"] != 12:
        return 0
    s, f = game.at
    return (512 if (f // 37 + n) % 2 else 256) | (4 if f % 50 == n else 0) | (2 if f % 31 == n else 0)


def room(monkeypatch, players=2, play=moving, **more):
    r = Late(monkeypatch, players=players, **more)
    r.play = play
    r.start()
    r.level()
    return r


CATCH = 0.15 + 0.1  # seconds the others may stand still: the relay's patience, and the way there


@pytest.mark.parametrize("seconds", [0.3, 1.0, 3.0])
def test_a_lost_connection_does_not_stop_the_others(monkeypatch, seconds):
    r = room(monkeypatch, players=2)
    late, other = r.players
    r.cut(late, seconds)
    r.run(seconds + 2)
    assert r.worst[other.port] <= CATCH * 1000, r.worst
    s, f = late.at
    assert (s, other.at[1] - f <= 8) == (other.at[0], True), "it did not catch up: " + r.story()
    r.together()
    r.check()


@pytest.mark.parametrize("seconds, after, cost", [(5, 0, 0), (6.5, 2.5, 16)])
def test_they_go_through_a_door_while_one_is_gone_and_it_follows(monkeypatch, seconds, after, cost):
    """Five seconds without a word. The others play on and leave the floor. When the late
    game hears of them again it has stood still for longer than a hard desync takes to be
    called one (4 s), and they are a screen ahead. It has everybody's input: no restart.
    Nor when its machine takes seconds to play what it missed: it is not in step with
    anybody just because nobody is left on its floor, and the others know it."""
    r = room(monkeypatch, players=2)
    late, other = r.players
    s, go = other.at[0], []

    def play(n, game):
        if game["state.screen"] != 12 or game.at[0] != s:
            return walk(n, game)
        x = game[f"players[{n}].x"]
        if n == 1:
            return moving(n, game)
        return 512 | 32 if go else 512 if x < 20 else 0

    r.play = play
    r.until(lambda: other["players[2].x"] >= 20, 20)
    for g in r.players:
        g.rt.execute("asked = 0; local ask = EventSync.requestFloorResync;"
                     " EventSync.requestFloorResync = function(...) asked = asked + 1; return ask(...) end")
    late.rt.execute(f"costMs = {cost}")
    r.cut(late, seconds)
    r.run(after)
    go.append(1)
    r.until(lambda: other.at[0] == s + 1, 2)
    assert late.at[0] == s
    r.until(lambda: other.at[0] == s + 2 == late.at[0], 30)
    r.run(2.0)
    assert [g["asked"] for g in r.players] == [0, 0]
    assert not [line for g in r.games.values() for line in g.lines if "resync" in line.lower() or "rebased" in line]
    assert other["state.world"] == late["state.world"] and other["state.level"] == late["state.level"]
    # the dice were rolled and looked at once for every frame, however many came at once
    shared = [[line.split("] ")[1] for line in g.lines if f"DICE of floor {s}:" in line] for g in r.games.values()]
    assert len(shared[0]) == 1 and shared[0] == shared[1] == shared[2], shared
    r.together()
    r.check()


@pytest.mark.parametrize("way", ["freeze", "both", "down", "down, then freeze"])
@pytest.mark.parametrize("seconds", [4.5, 5.5])
def test_one_that_is_gone_between_two_floors_is_not_taken_for_stuck(monkeypatch, way, seconds):
    """Nothing is decided on the way from floor to floor, and the others wait for that game at
    the start of the next one. When it was heard again, still a screen behind and after more
    than 4 s, that wait was called a hard desync and everybody lost the floor."""
    r = room(monkeypatch, players=2)
    late, *others = r.players
    s = late.at[0]
    r.play = walk
    r.until(lambda: late.at[0] == s + 1 and late.at[1] > 85, 20)
    for g in r.games.values():
        g.rt.execute("asked = 0; local ask = EventSync.requestFloorResync;"
                     " EventSync.requestFloorResync = function(...) asked = asked + 1; return ask(...) end")
    if way == "freeze":
        r.freeze(late, seconds)
    else:
        r.cut(late, seconds, up=way == "both")
    if way == "down, then freeze":
        r.run(0.5)
        r.freeze(late, seconds)
    r.until(lambda: all(g.at[0] == s + 2 and g.at[1] > 60 for g in r.games.values()), 20)
    assert [g["asked"] for g in r.games.values()] == [0, 0, 0]
    r.together()
    r.check()


BOMB, ROPE, DOWN = 4, 8, 2048  # the bench: DOWN is death


def uneven(r, game, most, seed=3):
    """Every packet to and from this game takes up to `most` ms longer."""
    rnd, post = random.Random(seed), r.post

    def slower(addr, data, port=None):
        usual = r.LATENCY
        if port == game.port or addr[1] == game.port:
            r.LATENCY = usual + rnd.random() * most
        post(addr, data, port)
        r.LATENCY = usual

    r.post = slower


@pytest.mark.parametrize("jitter", [0, 40, 100])
@pytest.mark.parametrize("cost", [0, 12, 19])
def test_what_the_late_one_presses_counts_again(monkeypatch, cost, jitter):
    """The relay repeats an input only for want of theirs. Once their packets come again,
    what they press has to reach everybody. Their game plays behind the others for a while,
    longer on a machine that is busy as it is, and has to send its input for the frame that
    they need when it arrives. On an uneven connection too: sent for the frame that the
    quickest packet would be in time for, most of it came too late, and for as long as that
    went on nothing they pressed did anything."""
    r = room(monkeypatch, players=2)
    late, other = r.players
    late.rt.execute(f"costMs = {cost}")
    uneven(r, late, jitter)
    r.run(1.0)
    r.cut(late, 1.0)
    r.run(1.6)
    since, pressed = other.at[1], []

    def play(n, game):
        if n != 1:
            return moving(n, game)
        pressed.append(BOMB if len(pressed) // 15 % 2 and len(pressed) < 120 else 0)
        return pressed[-1]

    r.play = play
    how = next(c for c in r.room.players() if c.slot == 1).levels[1]
    had = how.count
    r.run(2.0)
    assert (how.count - had if how.open else 0) <= 15, "of 120 frames"
    r.run(0.5)  # they press nothing any more: what is still on its way arrives
    tape = {int(k.split(":")[1]): int(str(v).split()[0]) & BOMB for k, v in dict(other["tape"]).items()}
    fed = [tape[f] for f in sorted(tape) if f > since]
    of_them, of_us = (sum(a != b for a, b in zip(v, v[1:])) for v in (pressed, fed))
    assert of_them == 8 and abs(of_us - of_them) <= 2  # the relay may have decided over one of the four
    r.together()
    r.check()


def decided(r):
    """How many frames were decided for each player on the level they are on."""
    return {c.slot: c.levels[c.place[0]].count if c.place[0] in c.levels else None
            for c in r.room.players() if not c.sim}


def in_step(r):
    ats = [p.at for p in r.players]
    return len({s for s, _ in ats}) == 1 and max(f for _, f in ats) - min(f for _, f in ats) <= 8


@pytest.mark.parametrize("latency", [5, 20, 40])
def test_in_ordinary_play_nothing_of_this_happens(monkeypatch, latency):
    """No input decided, no frame played nested, nobody careful, no wait more than before."""
    monkeypatch.setattr(Late, "LATENCY", latency)
    r = room(monkeypatch, players=3)
    frames, before = r.players[0].at[1], r.ms
    r.run(10)
    assert decided(r) == {1: 0, 2: 0, 3: 0}
    assert [g["nested"] for g in r.players] == [0, 0, 0]
    assert not any("LATE" in line for g in r.games.values() for line in g.lines)
    assert all(ms <= 17 for ms in r.worst.values()), r.worst
    assert r.players[0].at[1] - frames >= (r.ms - before) * 60 / 1000 - 2
    fills = [m for g in r.players for m in g.lines if "fill:" in m]
    assert fills == []
    r.together()
    r.check()


def test_nor_on_a_connection_that_loses_a_tenth_of_all(monkeypatch):
    r = room(monkeypatch, players=2)
    rnd, lost = random.Random(5), r.lose
    r.lose = lambda addr, data, port: lost(addr, data, port) or rnd.random() < 0.1
    r.run(15)
    assert decided(r) == {1: 0, 2: 0} and [g["nested"] for g in r.players] == [0, 0]
    assert max(r.worst.values()) <= 50
    r.together()
    r.check()


@pytest.mark.parametrize("way", ["freeze", "up", "down"])
@pytest.mark.parametrize("seconds", [0.4, 2.0])
@pytest.mark.parametrize("host", ["server", "player"])
def test_whatever_it_is_that_holds_one_of_three(monkeypatch, way, seconds, host):
    """A game that hangs, or a connection that fails in one direction. With the simulation
    server as the world's host, or after it has gone, one of the players: the late one."""
    r = room(monkeypatch, players=3)
    if host == "player":
        r.sim.dead = True
        r.run(8)
        assert r.room.run_host_slot == 1
        r.worst.clear()
    late, *others = r.players
    if way == "freeze":
        r.freeze(late, seconds)
    else:
        r.cut(late, seconds, up=way == "up", down=way == "down")
    r.run(seconds + 3)
    assert max(r.worst[g.port] for g in others) <= CATCH * 1000, r.worst
    assert in_step(r), [g.at for g in r.players]
    r.together()
    r.check()


@pytest.mark.parametrize("ms", [100, 200])
def test_a_connection_that_has_become_too_slow_slows_nobody_else(monkeypatch, ms):
    """For good. The input delay was measured at the start of the run. Every frame of
    everyone waited for that one, at 49 or at 32 frames a second."""
    r = room(monkeypatch, players=2)
    late, other = r.players
    post = r.post

    def slower(addr, data, port=None):
        usual, r.LATENCY = r.LATENCY, r.LATENCY + (ms if late.port in (port, addr[1]) else 0)
        post(addr, data, port)
        r.LATENCY = usual

    r.post = slower
    r.run(3)
    frames, before = other.at[1], r.ms
    r.run(10)
    assert other.at[1] - frames >= (r.ms - before) * 58 / 1000
    assert other.at[1] - late.at[1] <= 2 * ms * 60 / 1000 + 8
    r.together()
    r.check()


def test_two_at_once(monkeypatch):
    r = room(monkeypatch, players=4)
    one, two, *others = r.players
    r.cut(one, 1.5)
    r.cut(two, 1.0, after=0.3)
    r.run(5)
    assert max(r.worst[g.port] for g in others) <= CATCH * 1000 + 100, r.worst
    assert in_step(r)
    r.together()
    r.check()


def test_all_at_once(monkeypatch):
    """The relay's own line fails. Nobody can play on, and nobody has to catch up much."""
    r = room(monkeypatch, players=2)
    for g in r.players:
        r.cut(g, 1.0)
    r.run(4)
    assert in_step(r)
    r.together()
    r.check()


def test_over_and_over(monkeypatch):
    r = room(monkeypatch, players=2)
    late, other = r.players
    for _ in range(8):
        r.cut(late, 0.3)
        r.run(1.0)
    r.run(3)
    assert r.worst[other.port] <= CATCH * 1000
    assert in_step(r)
    r.together()
    r.check()


def test_whoever_dies_meanwhile_is_dead_everywhere(monkeypatch):
    """The late one, on a frame decided for them, and somebody else while they are away."""
    r = room(monkeypatch, players=3)
    late, other, third = r.players
    s = other.at[0]
    r.play = lambda n, game: DOWN if n == 1 and game.at[0] == s else moving(n, game)
    r.step()
    r.cut(late, 2.0)
    r.play = lambda n, game: (DOWN if n == 2 and game.at[0] == s and game.at[1] > 200 else moving(n, game))
    r.run(5)
    for g in r.games.values():
        assert [g[f"players[{n}].health > 0"] for n in (1, 2, 3)] == [False, False, True]
    assert in_step(r)
    r.together()
    r.check()


@pytest.mark.parametrize("after", [0.6, 2.5])
def test_everybody_dies_and_the_run_begins_again(monkeypatch, after):
    """The late one hears of the new run while it is still in the old one, or of the end
    of the old one first."""
    r = room(monkeypatch, players=2)
    other, late = r.players  # the first can begin the next run
    s, epoch = other.at[0], r.room.input_epoch
    r.play = lambda n, game: DOWN if game.at[0] == s and game["state.screen"] == 12 else 0
    r.step()
    r.cut(late, 2.0)
    r.until(lambda: other["state.screen"] == 14, 3)
    r.run(after)
    r.play = moving
    for _ in range(4):  # as pollRestartResend does until the new run is there
        if r.room.input_epoch == epoch:
            other.rt.execute("Network.requestRestart('r1', 'death')")
            r.run(1.5)
    assert r.room.input_epoch != epoch
    r.until(lambda: all(p["state.screen"] == 12 and p["state.loading"] == 0 for p in r.players), 20)
    r.run(4)
    assert in_step(r) and other.at[1] > 100
    assert decided(r) == {1: 0, 2: 0} and not late["InputSync.cover.careful"]
    assert int(r.same_end().split(":")[1]) > 100
    r.check()


@pytest.mark.parametrize("after", [0.1, 0.8, 2.2])
def test_a_restart_from_the_level_while_one_is_late(monkeypatch, after):
    """Nothing that was decided, or that they had pressed, in the old run is played in the
    new one, on the same screens with the same frames."""
    r = room(monkeypatch, players=2)
    other, late = r.players  # the first can begin the next run
    epoch = r.room.input_epoch
    r.cut(late, 2.0)
    r.run(after)
    other.rt.execute("Network.requestRestart('r1', 'level')")
    r.until(lambda: r.room.input_epoch != epoch, 8)
    for g in r.games.values():
        g.rt.execute("tape, worlds = {}, {}")
    r.until(lambda: all(p["state.screen"] == 12 and p["state.loading"] == 0 for p in r.players), 20)
    r.run(6)
    assert in_step(r) and other.at[1] > 200
    assert int(r.same_end().split(":")[1]) > 150
    r.check()


def test_one_that_never_comes_back_is_gone_from_one_frame_on(monkeypatch):
    """After 8 seconds they are out of the run, on the same frame for everyone, which is
    after the last one that was decided for them."""
    r = room(monkeypatch, players=3)
    late, *others = r.players
    late.dead = True
    r.run(12)
    assert max(r.worst[g.port] for g in others) <= 800, r.worst
    assert all(g.at[1] > 500 and abs(g.at[1] - others[0].at[1]) <= 8 for g in [*others, r.sim])
    r.together()
    r.check()


def test_one_that_leaves_while_it_is_late(monkeypatch):
    r = room(monkeypatch, players=3)
    late, *others = r.players
    r.cut(late, 1.0)
    r.run(1.2)
    late.rt.execute("Network.leave()")
    late.dead = True
    r.run(3)
    assert max(r.worst[g.port] for g in others) <= CATCH * 1000 + 50, r.worst
    r.together()
    r.check()


@pytest.mark.parametrize("who", ["the late one", "somebody else", "the server"])
def test_with_one_game_that_declines_it_is_as_it_was(monkeypatch, tmp_path, who):
    off = {"mo_nocover.on": ""}
    off = {"server_files": off} if who == "the server" else {"files": {1 if who == "the late one" else 2: off}}
    r = room(monkeypatch, players=2, **off)
    late, other = r.players
    r.cut(late, 1.0)
    r.run(3)
    assert 850 <= r.worst[other.port] <= 1050
    assert decided(r) == {1: None, 2: None}
    r.together()
    r.check()


def test_a_game_that_may_roll_back_is_waited_for_and_does_not_wait_itself(monkeypatch):
    """A replay plays its own input again and must find it as it was."""
    r = room(monkeypatch, players=2, files={1: {"mo_rollback.on": ""}})
    back, other = r.players
    r.cut(other, 1.0)
    r.run(3)
    assert r.worst[back.port] <= CATCH * 1000
    r.worst.clear()
    r.cut(back, 1.0)
    r.run(3)
    assert r.worst[other.port] >= 850
    r.together()
    r.check()


def test_the_test_of_it_in_the_game(monkeypatch):
    """`mo_late.on` on one player's machine: four kinds of trouble in turn."""
    r = room(monkeypatch, players=2, files={1: {"mo_late.on": ""}})
    late, other = r.players
    r.run(68)
    parts = [line for line in late.lines if "PART (mo_late.on)" in line]
    assert [p.split("alone: ")[1] for p in parts] == [
        "nothing gets through for 1.0 s", "nothing of ours gets out for 0.5 s", "everything stands still for 0.5 s",
        "nothing gets through for 3.0 s"]
    assert [p.split(" at ")[1].split(",")[0] for p in parts][0].endswith(":600")
    assert len([line for line in late.lines if "LATE: we were" in line]) >= 3
    assert len([line for line in other.lines if "LATE: slot 1 is" in line]) == 4
    assert r.worst[other.port] <= CATCH * 1000
    assert in_step(r)
    r.together()
    r.check()


def test_a_server_that_came_back_plays_on_what_was_decided_too(monkeypatch):
    """Its game died and is started again. While it is on trial, and as the world's host."""
    r = room(monkeypatch, players=2)
    late, other = r.players
    r.play = walk
    r.kill_server()
    r.until(lambda: not r.room.sim_in_run, 10)
    s = r.start_server_again()
    r.record(s)
    r.until(lambda: s["ServerReturn.onTrial()"] and s["state.screen"] == 12 and s.at[1] > 20, 40)
    r.cut(late, 1.0)
    r.run(1.5)
    r.until(lambda: r.room.run_host_slot == 5 and s["Network.isWorldHost()"], 60)
    r.until(lambda: s["state.screen"] == 12 and s["state.loading"] == 0 and s.at[1] > 60, 20)
    r.worst.clear()
    r.cut(late, 1.0)
    r.run(3.0)
    assert r.worst[other.port] <= CATCH * 1000
    assert int(r.same_end().split(":")[1]) > 60 and r.room.run_host_slot == 5
    r.check()


@pytest.mark.parametrize("who", ["the late one", "the server"])
def test_what_the_server_puts_right_goes_on_while_one_is_late(monkeypatch, who):
    """A spelunker dead on one game alone, and at that very time a connection fails. The two
    games agree on a frame ahead that nobody can be past, and a late one is far ahead with
    its input."""
    part = {"mo_part.on": ""}
    r = room(monkeypatch, players=2, files={1: {"mo_late.on": "", **(part if who == "the late one" else {})}},
             server_files=part if who == "the server" else None)
    late, other = r.players
    wrong = late if who == "the late one" else r.sim
    # this engine has no spawn_player: the last step of it is tests/test_server_takes.py's
    wrong.rt.execute("""
        local i, name, take = 1, "", nil
        while name ~= "take" do name, take = debug.getupvalue(InputSync.settleTakes, i); i = i + 1 end
        take.put = function(n, w, lines)
            local p = players[n] -- w: see take.read
            if (p.health > 0) == (w[1] > 0) then return end
            p.health, p.inventory.health, p.x, p.y, p.velocityx = w[1], w[1], w[3], w[4], w[5]
            lines[#lines + 1] = "p" .. n .. " is alive"
        end
        take.bags, take.putBags = function() return {} end, function() end
    """)
    r.until(lambda: any("PART (mo_part.on)" in line for line in wrong.lines), 20)
    r.run(12)
    assert any("PART (mo_late.on)" in line for line in late.lines)
    assert any("TAKEN from" in line for line in wrong.lines), wrong.lines[-20:]
    assert in_step(r) and r.room.run_host_slot == 5
    r.same_end()
    r.check()


@pytest.mark.parametrize("seconds", [0.6, 3.0])
def test_what_a_gap_left_behind_is_put_right_after_it(monkeypatch, seconds):
    """A line that goes bad all at once may leave a few frames that the late game had played
    on what it pressed before it learned what was decided for it: its own spelunker is a little
    off then, and its gold. That is what the server puts right in ordinary play, and a gap
    changes nothing about it. (No gap here makes it happen, so it is made to.)"""
    r = room(monkeypatch, players=2)
    late, other = r.players
    r.cut(late, seconds)
    r.run(0.1)
    late.rt.execute("players[1].x = players[1].x + 0.6; players[1].inventory.money = players[1].inventory.money + 7")
    r.run(seconds + 12)
    r.same_end()
    said = [line for line in late.lines if "PLACED by the server" in line or "GOLD from the server" in line]
    assert len(said) == 2, r.story()
    assert not [line for g in (other, r.sim) for line in g.lines if "PLACED" in line or "GOLD from" in line]
    assert r.worst[other.port] <= CATCH * 1000, r.worst
    r.check()


@pytest.mark.parametrize("latency, ms", [(5, 100), (20, 150), (30, 150), (40, 60), (40, 150), (0, 220), (15, 220)])
def test_a_connection_that_gets_slower_bit_by_bit(monkeypatch, latency, ms):
    """No answer is ever late by much more than the one before it. The others wait a frame
    here and a frame there, each too short for a packet that says so while it lasts. By how long the line is, it
    is another one of them at another moment, so there are several here (dev136: from (20, 150) on some went wrong, by luck
    not those that were tried before)."""
    monkeypatch.setattr(Late, "LATENCY", latency)
    r = room(monkeypatch, players=2)
    late, other = r.players
    post, since = r.post, r.ms

    def slower(addr, data, port=None):
        usual = r.LATENCY
        if late.port in (port, addr[1]):
            r.LATENCY = usual + ms * min(1, (r.ms - since) / 6000)
        post(addr, data, port)
        r.LATENCY = usual

    r.post = slower
    r.run(11)
    frames, before = other.at[1], r.ms
    r.worst.clear()
    r.run(10)
    assert other.at[1] - frames >= (r.ms - before) * 58 / 1000
    assert r.worst[other.port] < 70, "nor does anybody wait for them all at once"
    assert not other["InputSync.cover.careful"], "it is not the one with the slow line"
    r.together()
    r.check()


@pytest.mark.parametrize("seconds", [2.0, 5.0])
def test_the_last_one_left_waits_for_nobody(monkeypatch, seconds):
    """Nobody else plays, so nothing can be decided for them, and no answer is needed. The
    server's game needs all of it later: seconds of input that nobody has yet."""
    r = room(monkeypatch, players=2)
    last, other = r.players
    other.rt.execute("Network.leave()")
    other.dead = True
    r.run(2)
    r.worst.clear()
    size, post = [], r.post
    r.post = lambda addr, data, port=None: (size.append(len(data)), post(addr, data, port))
    r.cut(last, seconds)
    r.run(seconds)
    assert r.worst[last.port] <= 17 and last["nested"] == 0
    r.run(seconds + 2)  # 300 frames ahead of the server a game waits for it, as ever
    assert last.at[1] - r.sim.at[1] <= 150 and r.room.run_host_slot == 5
    assert max(size) <= 1300, "one packet on any network"
    r.together()
    r.check()


@pytest.mark.parametrize("players", [2, 3])
@pytest.mark.parametrize("latency, shakes, ms, longer", [(5, 50, 60, 0), (5, 80, 40, 0), (20, 80, 40, 0), (40, 50, 40, 0), (5, 80, 20, 30)])
def test_a_line_that_shakes_slows_nobody_down(monkeypatch, players, latency, shakes, ms, longer):
    """Some of its packets come in time and some do not. The others waited for those, and everybody played 47 to 53 frames a second for good (until dev135). It has
    nothing to do with who has the longest line: in one of these another one's is `longer` from the start, and even."""
    monkeypatch.setattr(Late, "LATENCY", latency)
    r = Late(monkeypatch, players=players)
    first, bad, post, net, since = r.players[0], r.players[-1], r.post, random.Random(17), None

    def send(addr, data, port=None):
        if bad.port in (port, addr[1]) and since is not None:
            r.LATENCY = latency + net.random() * shakes + ms * min(1, (r.ms - since) / 4000)
        elif first.port in (port, addr[1]):
            r.LATENCY = latency + longer
        post(addr, data, port)
        r.LATENCY = latency
    r.play, r.post = moving, send
    r.start()
    r.level()
    since = r.ms
    r.run(14)
    at, before = {g: g.at[1] for g in r.players}, r.ms
    r.run(6)
    assert min((g.at[1] - at[g]) / (r.ms - before) * 1000 for g in r.players if g is not bad) > 58
    assert not any(g["InputSync.cover.careful"] for g in r.players if g is not bad), "whose line is a good one"
    r.together()
    r.check()


def test_what_is_pressed_blindly_does_nothing(monkeypatch):
    """Half a second without a word: the picture stands still, and whoever plays there shakes
    the controller and presses everything."""
    r = room(monkeypatch, players=2)
    late, other = r.players
    since = r.ms
    r.cut(late, 0.9)
    r.play = lambda n, game: (ROPE if n == 1 and 650 < r.ms - since < 890 else moving(n, game))
    r.run(3)
    assert not any(int(str(v).split()[0]) & ROPE for v in dict(other["tape"]).values())
    r.together()
    r.check()


def test_a_game_plays_ahead_again_once_the_relay_knows_of_it(monkeypatch):
    """What the relay says of our own input, message by message."""
    r = room(monkeypatch, players=2)
    game = r.players[0]
    s, f = game.at
    game.rt.execute("""
        c, me, buf = InputSync.cover, Network.slot, nil
        function own(m) m.epoch = m.epoch or Network.inputEpoch; m.s = m.s or c.seq; m.d = m.d or -1; InputSync.onOwn(m) end
        function how() return c.careful and "careful" or c.asking ~= nil and "asking" or "free" end
    """)
    known, num = game["c.known"], game["c.num"]
    how = lambda message: (game.rt.execute(message), game["how()"])[1]
    assert how("") == "free"
    # of another run or another screen, or nonsense
    for message in (f"own({{ p = {num + 1}, n = {known}, d = {known + 5}, f = {known + 1}, i = {{ 1 }}, epoch = 99 }})",
                    f"own({{ p = {num + 1}, n = {known}, d = {known + 5}, f = {known + 1}, i = {{ 1 }}, s = {s + 1} }})",
                    f"own({{ p = 'x', n = {known}, d = {known + 5} }})", "own({})"):
        assert how(message) == "free" and game["c.known"] == known
    # some of it was decided: from here on only what is confirmed
    assert how(f"own({{ p = {num}, n = {known + 4}, d = {known + 3}, f = {known - 1},"
               f" i = {{ 7, 7, 7, 1, 2, 0 }}, u = 1 }})") == "careful"
    assert game["c.known"] == known + 4 and game["c.decided"] == known + 3
    # in step, says the relay: it is told so with the next packet, and has to say that it was
    game.rt.execute("c.num = c.num + 5")
    assert how(f"own({{ p = {num + 2}, n = {known + 4}, d = {known + 3}, u = 1, ok = 1 }})") == "asking"
    assert game["c.asking"] == num + 6 and not game["InputSync.coverSettled()"] == (game["c.known"] < game.at[1])
    game.rt.execute("c.num = c.num + 5")
    assert how(f"own({{ p = {num + 5}, n = {known + 4}, d = {known + 3}, u = 0 }})") == "asking", "an older packet"
    assert how(f"own({{ p = {num + 6}, n = {known + 4}, d = {known + 3}, u = 1 }})") == "asking", "not yet, it says"
    assert how(f"own({{ p = {num + 7}, n = {known + 4}, d = {known + 3}, u = 0 }})") == "free"
    # an answer that was overtaken changes nothing any more
    assert how(f"own({{ p = {num + 3}, n = {known + 4}, d = {known + 3}, u = 1, go = 1 }})") == "free"
    assert how(f"own({{ p = {num + 8}, n = {known + 4}, d = {known + 3}, go = 1 }})") == "careful"


def test_nobody_can_be_past_a_frame_that_a_late_game_names(monkeypatch):
    """For something to happen on in two games (take). It has said its input for far more
    frames than usual by then, and more may have been decided."""
    r = room(monkeypatch, players=2)
    late, other = r.players
    r.cut(late, 1.0)
    r.run(1.0)
    r.until(lambda: late["InputSync.cover.known"] > late.at[1] + 20, 1)
    for _ in range(60):
        r.step()
        assert late["InputSync.unsentFrame()"] > max(other.at[1], r.sim.at[1], late["InputSync.cover.known"])
    r.run(2)
    r.together()
    r.check()


def test_what_is_told_of_ones_own_input_is_played(monkeypatch):
    """Every frame decided is in our own buffer as it is in the others', and counted."""
    r = room(monkeypatch, players=2)
    late, other = r.players
    r.cut(late, 0.6, down=False)
    r.run(3)
    line, = [line for line in late.lines if "LATE: we were" in line]
    n = int(line.split(" ms: ")[1].split()[0])
    assert 1 <= n <= 40
    r.together()
    r.check()
