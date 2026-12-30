"""The referee in whole rooms (dev128): the shipped Lua of every game on the real relay.

First that it changes nothing: with it and without it every game is sent the same datagrams at the
same moments, whatever happens in the room. Then what it finds where one game goes wrong, next to
what the simulation server's game makes of it.

Run:  python -m pytest tests/test_referee_rooms.py -q
"""

from __future__ import annotations

import heapq
import json
import logging
import random
import re
import zlib

import pytest

from whole_game import RELAY, Room, walk

import referee
import whole_game


class Taped(Room):
    """Keeps every datagram that a game is sent. Its relay ticks by the clock alone, so that one
    message more or less on the way up moves nothing else."""

    def __init__(self, monkeypatch, mode="log", loss=0, twice=0, late=0, **more):
        random.seed(7)
        self.tape, self.steps = [], 0
        self.loss = self.twice = self.late = 0
        super().__init__(monkeypatch, **more)
        self.relay.referee_mode = mode
        self.line = loss, twice, late  # in a hundred, once the run is on

    def start(self):
        super().start()
        self.loss, self.twice, self.late = self.line

    def dice(self, addr, data, port, salt):
        """0 to 99, by who sends what kind of thing and when: the same with the referee and
        without it."""
        msg = json.loads(data)
        kind = msg.get("k") or isinstance(msg.get("d"), dict) and msg["d"].get("k")
        return zlib.crc32(f"{salt} {addr} {port} {round(self.ms)} {msg.get('t')} {kind}".encode()) % 100

    def post(self, addr, data, port=None):
        if addr != RELAY:
            self.tape.append((round(self.ms), addr[1], data))
        if self.loss and self.dice(addr, data, port, "lost") < self.loss:
            return
        super().post(addr, data, port)
        if self.twice and self.dice(addr, data, port, "twice") < self.twice:
            super().post(addr, data, port)
        if self.late and self.dice(addr, data, port, "late") < self.late:
            at, n, *what = self.mail.pop(max(range(len(self.mail)), key=lambda i: self.mail[i][1]))
            heapq.heapify(self.mail)
            heapq.heappush(self.mail, (at + 70, n, *what))

    def step(self):
        kept, self.relay.tick_room = self.relay.tick_room, lambda room: None
        try:
            super().step()
        finally:
            self.relay.tick_room = kept
        self.steps += 1
        if self.steps % 3 == 0:
            for room in list(self.relay.rooms.values()):
                self.relay.tick_room(room)

    def on(self, s, f=1):
        """Until every player is on frame `f` of screen `s`, or past it."""
        self.until(lambda: all(p.at >= (s, f) for p in self.players if not p.dead), 60)


def heard(room):
    """What the games were sent, without the one word that says there is a referee. Read: Lua
    writes the fields of one message in another order each time."""
    def without(v):
        if isinstance(v, dict):
            return {k: without(x) for k, x in v.items() if k != "refv"}
        return [without(x) for x in v] if isinstance(v, list) else v
    out = []
    for ms, port, data in room.tape:
        m = without(json.loads(data))
        if m.get("h"):  # which connection of which launch: every launch has another one
            m["h"] = m["h"].rpartition("-")[2]
        out.append((ms, port, m))
    return out


# ------------------------------------------------------------------ what goes wrong in a game

FAULTS = {
    "bombs": "players[{i}].inventory.bombs = 9",
    "health": "players[{i}].health = players[{i}].health + 3",
    "gold": "players[{i}].inventory.money = players[{i}].inventory.money + 500",
    "place": "players[{i}].x = players[{i}].x + 0.7",
    "dead": "players[{i}].health = 0; players[{i}].inventory.health = 0",
    "cursed": "players[{i}].cursed = true",
    "thing": "spawn_entity(ENT_TYPE.ITEM_ROCK, 9, 100)",
}


def go_wrong(game, what, i=1):
    game.rt.execute(FAULTS[what].format(i=i))


# ------------------------------------------------------------------ it changes nothing


def plain(room):
    room.on(5, 200)


def faults(room):
    """Something goes wrong on a player's game every floor, and once on the server's. The
    server's game puts it right, by messages."""
    for s, game, what in ((1, 1, "bombs"), (1, 0, "health"), (3, 1, "gold"), (3, 1, "place"), (5, 0, "cursed"),
                          (5, None, "bombs")):
        room.on(s, 130 if what in ("bombs", "gold", "cursed") else 250)
        go_wrong(room.sim if game is None else room.players[game], what)
    room.on(7, 300)


def restart(room):
    room.on(3, 100)
    room.players[0].rt.execute("Network.requestRestart()")
    room.run(1)
    room.on(3, 100)


def same_seed(room):
    """A restart that draws the same seed again: the same screens and frames, and another run."""
    seed = room.room.seed
    again = iter(seed * 2)
    kept, whole_game.srv.random.getrandbits = whole_game.srv.random.getrandbits, lambda bits: next(again)
    restart(room)
    whole_game.srv.random.getrandbits = kept
    assert room.room.seed == seed


def leaves(room):
    room.on(3, 60)
    room.players[-1].rt.execute("Network.leave()")
    room.players[-1].dead = True
    room.on(7, 100)


def server_dies(room):
    room.on(3, 60)
    room.kill_server()
    room.on(5, 60)
    room.start_server_again()
    room.on(9, 300)


STORIES = [plain, faults, restart, same_seed, leaves, server_dies]


@pytest.mark.parametrize("players, story", [(2, s) for s in STORIES] + [(4, plain), (3, faults), (4, leaves)],
                         ids=lambda v: v if isinstance(v, int) else v.__name__)
@pytest.mark.parametrize("line", ["good", "bad"])
def test_every_game_is_sent_the_same_with_it_and_without(monkeypatch, players, story, line):
    more = {} if line == "good" else dict(loss=5, twice=5, late=5)
    rooms = {}
    for mode in ("log", "off"):
        room = rooms[mode] = Taped(monkeypatch, mode, players=players, **more)
        room.play = walk
        room.start()
        assert (room.room.referee is not None) is (mode == "log")
        story(room)
        room.check()
    with_it, without = heard(rooms["log"]), heard(rooms["off"])
    assert len(without) > 5000
    other = next((n for n, (a, b) in enumerate(zip(with_it, without)) if a != b), None)
    assert other is None, (other, with_it[other], without[other])
    assert len(with_it) == len(without)
    assert [g.world() for g in rooms["log"].games.values()] == [g.world() for g in rooms["off"].games.values()]
    assert '"refv":1' in "".join(d for _, _, d in rooms["log"].tape if "run_start" in d)
    assert '"v":' not in "".join(d for _, _, d in rooms["log"].tape if "tready" in d), "a view went on to a game"


@pytest.mark.parametrize("mode", ["log", "off"])
def test_a_game_says_no_more_than_it_is_asked_for(monkeypatch, mode):
    """A relay before 1.0.32 refuses a tready with a view in it, and then nobody gets through the
    door. So without `refv` in the run_start no game sends one, nor the server's its own check."""
    room = Taped(monkeypatch, mode)
    room.play, up = walk, []
    kept = room.post
    room.post = lambda addr, data, port=None: (up.append((port, json.loads(data))) if addr == RELAY else None,
                                               kept(addr, data, port))[1]
    room.start()
    room.on(5, 200)
    views = [m for _, m in up if m.get("k") == "tready" and "v" in m["p"]]
    checks = [m for port, m in up if port == room.sim_port and m["t"] == "world" and m["d"]["k"] == "chk"]
    assert bool(views) is bool(checks) is (mode == "log")


# ------------------------------------------------------------------ what it finds


@pytest.fixture(autouse=True)
def everything_is_logged(caplog):
    caplog.set_level(logging.INFO)


def said(caplog):
    return [r.getMessage().split(" referee: ", 1)[1] for r in caplog.records if " referee: " in r.getMessage()]


def stay(n, game):
    """To and fro, and never through the door."""
    if game["state.screen"] != 12:
        return 0
    s, f = game.at
    return (512 if (f // 37 + n) % 2 else 256) | (4 if f % 50 == n else 0) | (2 if f % 31 == n else 0)


def playing(monkeypatch, players=2, play=walk, **more):
    room = Taped(monkeypatch, players=players, **more)
    room.play = play
    room.start()
    return room


def over(room):
    """The run is over: everything the referee has to say about it."""
    total = room.room.referee.total
    room.relay.end_referee(room.room)
    room.check()
    return total


@pytest.mark.parametrize("players", [2, 3, 4])
def test_a_clean_run(monkeypatch, caplog, players):
    room = playing(monkeypatch, players=players)
    room.on(7, 200)
    total = over(room)
    assert total.checks >= 10 and total.alike == total.checks and total.lost == 0
    assert (total.doors, total.doors_alike, total.floors, total.floors_alike) == (3, 3, 4, 4)
    assert (total.server_alike, total.server_doors_alike, total.server_floors_alike) == (total.server, 3, 4)
    assert total.server >= total.checks - 1 and total.told == {}
    lines = said(caplog)
    assert [line.split(":")[0] for line in lines] == ["1-1", "1-2", "1-3", "1-4", "the whole run"]
    assert all("It corrected nobody" in line for line in lines)


@pytest.mark.parametrize("latency, jitter", [(20, 0), (90, 5)])
def test_a_clean_run_on_a_bad_line(monkeypatch, caplog, latency, jitter):
    monkeypatch.setattr(Room, "LATENCY", latency)
    room = playing(monkeypatch, loss=10, twice=10, late=jitter)
    room.on(9, 200)
    total = over(room)
    assert total.alike == total.checks >= 8, said(caplog)
    assert total.lost > 0, "a check or two is lost, and then nobody is judged by it"
    assert total.server_alike == total.server
    assert (total.doors, total.doors_alike, total.floors_alike) == (4, 4, 5)


KINDS = {"bombs": "supplies", "health": "health", "gold": "gold", "place": "place", "dead": "life", "cursed": "kit",
         "thing": "world"}


def first_said(caplog, room, what):
    """The first time that the referee found this, and what the server's game had there."""
    name = referee.NAMES[KINDS[what]] if what != "thing" else "items"
    lines = said(caplog)
    n = next(n for n, line in enumerate(lines) if " the games differ: " in line and name in line)
    where = lines[n].split(" the games")[0]
    part = next(part for part in lines[n].split(" the games differ: ")[1].split("; ") if name in part)
    theirs = next((line for line in lines[n:] if line.startswith(where + " the server's game had")), "")
    side = re.search(rf"{name} (as the referee|otherwise)", theirs)
    return part, side and side.group(1)


@pytest.mark.parametrize("what", list(FAULTS))
def test_the_other_player_goes_wrong(monkeypatch, caplog, what):
    """The host's game is right by the rule for two, and the server's game says so as well."""
    room = playing(monkeypatch, play=stay)
    room.on(1, 130)
    go_wrong(room.players[1], what)
    room.on(1, 610)
    total = over(room)
    part, side = first_said(caplog, room, what)
    assert ("(even: alive beats dead)" if what == "dead" else "(even: the room host's)") in part
    assert side == "as the referee", said(caplog)
    assert total.found[KINDS[what]] >= 1 and total.other == 0
    assert total.told, "and it put that right"


@pytest.mark.parametrize("what", list(FAULTS))
def test_the_hosts_own_game_goes_wrong(monkeypatch, caplog, what):
    """Here the rule for two picks the wrong side, but for a life. That is what the owner
    wants counted: how often it does. Once the server's game has put the host's right, that
    game counts as repaired and is not believed for a while."""
    room = playing(monkeypatch, play=stay)
    room.on(1, 130)
    go_wrong(room.players[0], what, 2)
    room.on(1, 610)
    total = over(room)
    part, side = first_said(caplog, room, what)
    if what == "dead":
        assert "(even: alive beats dead)" in part and side == "as the referee", said(caplog)
    else:
        assert "(even: the room host's)" in part and side == "otherwise", said(caplog)
        assert total.even_other >= 1


@pytest.mark.parametrize("what, who", [*((what, 0) for what in FAULTS), ("bombs", 2), ("dead", 2)])
def test_one_of_three_goes_wrong(monkeypatch, caplog, what, who):
    room = playing(monkeypatch, players=3, play=stay)
    room.on(1, 130)
    go_wrong(room.players[who], what)
    room.on(1, 610)
    total = over(room)
    part, side = first_said(caplog, room, what)
    assert "(most of the games)" in part and side == "as the referee", said(caplog)
    assert total.other == 0 and total.even == 0, said(caplog)


def test_the_servers_own_game_goes_wrong(monkeypatch, caplog):
    room = playing(monkeypatch, players=3, play=stay)
    room.on(1, 130)
    go_wrong(room.sim, "bombs")
    room.on(1, 610)
    total = over(room)
    assert total.alike == total.checks
    assert total.server_alike < total.server
    assert any("the players' games have everything alike, and the server's has other bombs, ropes or health" in line
               for line in said(caplog))


def test_a_floor_that_comes_out_differently(monkeypatch, caplog):
    room = playing(monkeypatch)
    room.on(1, 200)
    room.players[1].rt.execute("state.kali_favor = 99")  # something the engine carries along
    room.on(3, 200)
    over(room)
    line = next(line for line in said(caplog) if "came out differently" in line)
    assert re.search(r"screen 3 came out differently: floor \d+ on slot 1, \d+ on slot 2: \d+ \(even: the room host's\)",
                     line)


@pytest.mark.parametrize("line", [dict(), dict(late=40), dict(loss=10, twice=10)], ids=["good", "late", "lossy"])
def test_a_floor_that_is_sent_again(monkeypatch, caplog, line):
    """By whatever asks for it (AUTO RESYNC FLOOR, a stall). It gets a screen number nine further
    on, and its fingerprint is sent once, sometimes before anything else of that screen."""
    room = playing(monkeypatch, play=stay, **line)
    room.on(1, 200)
    room.players[1].rt.execute("EventSync.requestFloorRegen()")
    room.on(10, 200)
    total = over(room)
    assert (total.again, total.floors, total.floors_alike, total.server_floors_alike) == (1, 2, 2, 2), said(caplog)
    assert [text.split(":")[0] for text in said(caplog)] == ["screen 1", "1-1", "the whole run"]


@pytest.mark.parametrize("there", ["WIN", "CAMP"])
def test_a_door_to_no_level(monkeypatch, caplog, there):
    room = playing(monkeypatch)
    room.on(2, 30)
    for game in room.games.values():
        game.rt.execute(f"state.screen_next = SCREEN.{there}; state.loading = 1")
    room.run(2)
    if room.room.referee is not None:  # in the camp the run is over, and summed up
        over(room)
    line = said(caplog)[-1]
    assert line.startswith("the whole run") and "1 of 1 doors alike | the server's game had" in line
    assert "1 of 1 doors like the players" in line and said(caplog)[0].startswith("1-1: ")


def test_a_door_that_leads_elsewhere(monkeypatch, caplog):
    room = playing(monkeypatch)
    room.on(2, 30)
    room.players[1].rt.execute("state.items.player_inventory[1].bombs = 77; state.level_next = 4")
    room.on(3, 30)
    total = over(room)
    line = next(line for line in said(caplog) if line.startswith("the door to 1-2"))
    assert "destination 1-2 theme 1 on slot 1, 1-4 theme 1 on slot 2: 1-2 theme 1" in line
    assert "p1 condition health 4 bombs" in line and "bombs 77" in line
    assert total.server_doors_alike == total.server_doors


def test_who_dropped_out_is_not_believed(monkeypatch, caplog):
    """With two players the one whose packets had stopped has it wrong, even if it is the host."""
    room = playing(monkeypatch)
    room.on(3, 40)
    host = room.players[0]
    until = room.ms + 700
    lose = room.lose
    room.lose = lambda addr, data, port: room.ms < until and (port == host.port or addr[1] == host.port)
    room.run(0.8)
    room.lose = lose
    go_wrong(host, "gold")
    room.on(3, 400)
    total = over(room)
    line = next(line for line in said(caplog) if " the games differ: " in line)
    assert "even: no dropout or repair" in line, line
    assert total.even_same >= 1 and total.even_other == 0
    assert total.dropouts == 1


def test_the_server_is_gone_and_the_players_are_compared_on(monkeypatch, caplog):
    room = playing(monkeypatch)
    room.on(3, 60)
    room.kill_server()
    room.until(lambda: room.players[0]["Network.runHostSlot"] == 1, 10)
    before = room.room.referee.total.checks
    room.on(5, 60)
    go_wrong(room.players[1], "bombs")
    room.on(5, 350)
    total = over(room)
    assert total.checks > before + 1
    assert any("bombs/ropes" in line for line in said(caplog))


def test_a_restart_begins_a_new_account(monkeypatch, caplog):
    room = playing(monkeypatch)
    room.on(3, 200)
    room.players[0].rt.execute("Network.requestRestart()")
    room.run(1)
    room.on(3, 200)
    assert len([line for line in said(caplog) if line.startswith("the whole run")]) == 1
    total = over(room)
    assert total.alike == total.checks and total.lost <= 1
    assert [line.split(":")[0] for line in said(caplog)] == ["1-1", "1-2", "the whole run"] * 2
