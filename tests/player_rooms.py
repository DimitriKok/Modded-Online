"""Whole rooms without the simulation server's game, and what else tests/whole_game.py has not:

  * Bench       a room with that game or without it (`server=False`: player 1 opens it, as HOST
                does), the same in every run, with every packet written down;
  * bend        what becomes of packets on the way, by kind: lost, doubled, late, turned round;
  * use_relay   the next room plays on another server.py: the old one next to the new one;
  * replay      what the games of one room said, said once more to a relay of its own, or to one
                relay in many rooms at once: no Lua, so a minute of a room takes a moment;
  * rich        an engine with curses, power-ups, things in one's hands, bags of the dead,
                monsters, blocks at a place, and a spawn_player that puts one where it is told;
  * the_timers  src/modHost.lua's timers for the hosted mod, as they are;
  * SPOIL       what goes wrong on one game alone;
  * full        everything of a game that two games can be compared by.

A room repeats itself exactly: the clock, the seeds, the room's code and the ids are the test's.
Lua writes the fields of a message in another order each time, so compare messages with text().
"""

from __future__ import annotations

import collections
import heapq
import importlib.util
import json
import logging
import pathlib
import random
import sys
import time

import whole_game
from whole_game import FRAME, RELAY, Game, Room, whose

SIM = 5
SERVER_ID = "5e" * 16  # mo_server_id.txt: 32 hex digits, or the server's game makes one up


def player_id(n):
    """mo_player_id.txt of player n: their id, and the mark of a computer without a name."""
    return f"{n:032x}\n{(5381 * 33 + ord('/')) & 0xffffffff:08x}\n"


Packet = collections.namedtuple("Packet", "ms way port kind msg")


def the_timers():
    """For the engine: the timers of src/modHost.lua as they are, because `ModHost` is a stand-in here. `timerHost()` lets this game go by them. It returns what a mod sets one with,
    `setsTimer("set_interval", fn, frames, inARoom)`, which gives a number, and what ends it, `endsTimer(number)`."""
    source, end = (pathlib.Path(__file__).resolve().parent.parent / "src" / "modHost.lua").read_text(encoding="utf-8"), "\nModHost = module\nreturn module"
    assert source.count(end) == 1
    return "MOD_HOST = [=====[" + source.replace(end, "\nmodule.setsTimer, module.endsTimer = hostTimer, forgetHostedTimer\nreturn module") + "]=====]\n" + r"""
function timerHost()
    if hostOfTimers == nil then
        hostOfTimers = assert(_G.load(MOD_HOST, "@modHost.lua"))() -- (`load` alone is this engine's)
        for name, fn in pairs(hostOfTimers) do
            if name:lower():find("timers") ~= nil then ModHost[name] = fn end
        end
    end
    return hostOfTimers
end
"""


def kind(m):
    """`chk`, `sup`, `tready`...: what is said, whatever channel it goes on."""
    if m["t"] == "world":
        return str(m["d"].get("k")) if isinstance(m.get("d"), dict) else "world"
    return str(m.get("k")) if m["t"] == "event" else m["t"]


class RelayLog(logging.Handler):
    """What the relay writes down, with the room's own time."""

    def __init__(self, room):
        super().__init__(logging.INFO)
        self.room, self.lines = room, []

    def emit(self, record):
        said = record.getMessage() + (f": {record.exc_info[1]!r}" if record.exc_info else "")
        self.lines.append((round(self.room.ms, 3), record.levelname, said))


class Bench(Room):
    def __init__(self, monkeypatch, players=2, server=True, recording=True, server_files=None, player_files=None,
                 hosted=False, lose=None, seed=1, server_load_ms=0, mode=None, old_wire=()):
        """`mode`: how much of the referee's word counts (server.py --referee), None: as it is.
        `player_files`: name -> text of files on every player's game, or that by the player's number.
        `old_wire`: the players without a socket of their own, True: all of them."""
        self.old_wire = range(99) if old_wire is True else old_wire or ()
        self.steps, self.wire, self.arrived, self.rules, self.recording = 0, [], [], [], recording
        self.ms, self.relay_log = 0.0, RelayLog(self)
        logger = logging.getLogger("modded-online")
        monkeypatch.setattr(logger, "handlers", [*logger.handlers, self.relay_log])
        monkeypatch.setattr(logger, "level", logging.INFO)
        logger.manager._clear_cache()
        srv = whole_game.srv
        if server:
            super().__init__(monkeypatch, players=players, hosted=hosted, lose=lose, seed=seed,
                             server_files={"mo_server_id.txt": SERVER_ID, **(server_files or {})},
                             player_files=player_files, server_load_ms=server_load_ms)
            self.relay.referee_mode = mode or self.relay.referee_mode
            return
        self.ms, self.mail, self.count = 0.0, [], 0
        monkeypatch.setattr(srv, "now", lambda: 1000.0 + self.ms / 1000)
        monkeypatch.setattr(srv.random, "getrandbits", random.Random(seed).getrandbits)
        self.lose, self.relay = lose, whole_game.Relay(self)
        self.relay.referee_mode = mode or self.relay.referee_mode
        self.hosted, self.server_files, self.server_load_ms = hosted, {}, 0
        self.games, self.players, self.play = {}, [], lambda n, game: 0
        self.sim_port, self.sim, self.code = 21000, None, None
        for n in range(1, players + 1):
            self.add_player(n, player_files)
        self.until(lambda: all(p["state.screen"] == 11 for p in self.players), 20)

    def add_player(self, n, files=None):
        if files and all(isinstance(name, int) for name in files):
            files = files.get(n)
        files = {"mo_player_id.txt": player_id(n), **(files or {})}
        if self.code is not None:
            return super().add_player(n, files, old_wire=n in self.old_wire)
        g = Game(self, 22000 + n, files=files, hosted=self.hosted, pet=n, old_wire=n in self.old_wire)
        self.games[22000 + n] = g
        self.players.append(g)
        self.run(0.1)
        g.rt.execute(f'Network.config.serverHost, Network.config.serverPort = "{RELAY[0]}", {RELAY[1]}')
        g.rt.execute('Network.connect({ t = "create" })')
        self.until(lambda: g["Network.slot"] == n and self.relay.rooms, 5)
        self.code = next(iter(self.relay.rooms))
        g.rt.execute("warp(1, 1, THEME.BASE_CAMP)")
        return g

    # -- the line

    def post(self, addr, data, port=None):
        up, to = addr == RELAY, (addr[0], whose(addr[1]))
        way, who = ("up", whose(port)) if up else ("down", to[1])
        m = json.loads(data) if self.recording or self.rules else None
        if self.recording:
            self.wire.append(Packet(round(self.ms, 3), way, who, kind(m), m))
        if self.lose is not None and self.lose(to, data, whose(port)):
            return
        copies = [0.0]
        for rule in self.rules:
            got = rule(way, who, m)
            if got is not None:
                copies = got
                break
        for extra in copies:
            self.count += 1
            at = self.ms + self.LATENCY + self.SLOWER.get(to[1], 0) + extra
            heapq.heappush(self.mail, (at, self.count, addr, data, port))

    def bend(self, kinds, how, way=None, port=None, when=lambda m: True):
        """From here on, packets of these kinds (a name or several) take this way: `how` is the
        extra ms of each copy -- [] lost, [0, 40] doubled, [150] late -- or what gives them for
        the n-th such packet from or to that game. Counted by game, so that one packet more from
        one game does not change what becomes of another's. Returns the rule, to take it out again."""
        kinds = {kinds} if isinstance(kinds, str) else set(kinds)
        seen = collections.Counter()

        def rule(w, who, m):
            if kind(m) not in kinds or way not in (None, w) or port not in (None, who) or not when(m):
                return None
            seen[w, who] += 1
            return how(seen[w, who]) if callable(how) else how
        self.rules.append(rule)
        return rule

    # -- time

    def step(self):
        """As whole_game's, but the relay's own tick goes by the clock (every third frame, 50 ms)
        and not by how many packets there were: one message more, and that one ticked at other
        moments from then on. In a room where nobody spoke it did not tick at all."""
        self.ms += FRAME
        self.steps += 1
        while self.mail and self.mail[0][0] <= self.ms:
            _, _, addr, data, port = heapq.heappop(self.mail)
            if addr == RELAY:
                if self.recording:
                    self.arrived.append((self.ms, port, data))
                self.relay.datagram_received(data.encode("utf-8"), ("127.0.0.1", port))
            else:
                self.deliver(addr, data)
        if self.steps % 3 == 0:
            for room in list(self.relay.rooms.values()):
                self.relay.tick_room(room)
        for n, game in enumerate(self.players, start=1):
            if not game.dead:
                game.set_pad(self.play(n, game))
        for game in list(self.games.values()):
            if not game.dead and self.ms >= game.frozen_until:
                game.frame()

    # -- who is there

    @property
    def alive(self):
        return [g for g in self.games.values() if not g.dead]

    def story(self):
        out = [f"t={self.ms / 1000:.1f}"]
        for g in self.games.values():
            out.append(f"{g.port}{' (dead)' if g.dead else ''}: at {g.at} screen {g['state.screen']} loading "
                       f"{g['state.loading']} host {g['Network.runHostSlot']} phase {g['Network.phase']} error "
                       f"{g['Network.lastErrorCode']} {g.errors[-3:]}\n   "
                       + "\n   ".join(g.lines[-whole_game.STORY:]))
        return "\n".join(out)

    def said(self, part, level=None):
        """What the relay wrote down with this in it."""
        return [line for _, how, line in self.relay_log.lines if part in line and level in (None, how)]

    def check(self):
        """No error in any game, nor in the relay: it catches its own and goes on."""
        for g in self.alive:
            assert not g.errors, (g.port, g.errors[:5])
        assert not self.said("", "ERROR"), self.said("", "ERROR")[:5]
        self.nobody_waits_for_nobody()

    def floor(self, screen, seconds=60):
        """Everybody who is there is on this screen, and plays."""
        self.until(lambda: all(g.at[0] == screen and g.at[1] > 0 for g in self.alive), seconds)

    # -- what happens to them

    def leaves(self, game, how="leave"):
        """`leave`: out of the room, in the menu. `endrun`: End Adventure. `crash`: no word."""
        if how == "leave":
            game.rt.execute("Network.leave()")
        elif how == "endrun":
            game.rt.execute("Network.endMyRun(); Network.leave(true)")
        game.dead = True

    def newcomer(self, files=None, **more):
        """Somebody who was not there when the run began: JOIN with the room's code, and into the camp."""
        n, port = len(self.players) + 1, max(p for p in self.games if p < 23000) + 1
        g = Game(self, port, files={"mo_player_id.txt": player_id(n), **(files or {})}, hosted=self.hosted, pet=n, **more)
        self.games[port] = g
        self.players.append(g)
        self.run(0.1)
        self.joins(g)
        return g

    def starts_again(self, n, files=None):
        """The game of player n is started again, with the pack folder it had, and joins by the code."""
        old = self.players[n - 1]
        old.dead = True
        kept = old.rt.eval("getFile('mo_player_id.txt')")
        port = max(p for p in self.games if p < 23000) + 1
        g = Game(self, port, files={"mo_player_id.txt": kept, **(files or {})}, hosted=self.hosted, pet=n)
        self.games[port] = self.players[n - 1] = g
        self.run(0.1)
        self.joins(g)
        return g

    def joins(self, g):
        """JOIN with the room's code. At the end this game is in the camp."""
        g.rt.execute(f'Network.config.serverHost, Network.config.serverPort = "{RELAY[0]}", {RELAY[1]}')
        g.rt.execute(f'Network.room = "{self.code}"; Network.connect({{ t = "join" }})')
        self.until(lambda: g["Network.phase"] == "lobby", 5)
        g.rt.execute("warp(1, 1, THEME.BASE_CAMP)")
        self.until(lambda: g["state.screen"] == 11, 5)

    def relay_starts_again(self):
        """The relay's process is a new one: nothing of its rooms is left."""
        mode, self.relay = self.relay.referee_mode, whole_game.Relay(self)
        self.relay.referee_mode = mode

    def restart(self, seed=None, frm="level", who=0):
        """A new run, with the seed of this one (`seed="same"`), a given pair, or the next one.
        Returns the run's number once the relay has started it."""
        rnd = whole_game.srv.random
        if seed is not None:
            pair, plain = list(self.room.seed if seed == "same" else seed), rnd.getrandbits
            rnd.getrandbits = lambda bits: pair.pop(0) if pair else plain(bits)
        before = self.room.input_epoch
        self.players[who].rt.execute(f"Network.requestRestart('r{self.steps}', '{frm}')")
        self.until(lambda: self.room.input_epoch != before, 10)
        return self.room.input_epoch

    def one_frame(self, look=None, games=None, seconds=10):
        """Every game once on the very same frame of the same screen: is all of it the same?"""
        look, games, seen = look or (lambda g: g.world()), games or self.alive, {}
        end = self.ms + seconds * 1000
        while self.ms < end:
            for g in games:
                at = (*g.at, g["state.screen"])
                if at[1] > 0:
                    seen.setdefault(at, {})[g.port] = look(g)
                    if len(seen[at]) == len(games):
                        return at, seen[at]
            self.step()
        raise AssertionError("never on one frame: " + self.story())

    def first_frames(self, games, screen, frames=30):
        """From now on: how each of these games looks on the first frames of that level, by frame and port."""
        seen, step = {}, self.step

        def stepping():
            step()
            for g in games:
                s, f = g.at
                if s == screen and 0 < f <= frames and g["state.screen"] == 12 and g.port not in seen.setdefault(f, {}):
                    seen[f][g.port] = f"{g['state.items.player_count']} players\n{full(g)}"
        self.step = stepping
        return seen

    def same(self, look=None, games=None):
        """...and is it?"""
        at, looks = self.one_frame(look, games)
        return len(set(looks.values())) == 1


def bend_all(room, how, port):
    """Everything from and to this game takes that way (Bench.bend), until what this returns is
    called."""
    def rule(w, who, m):
        return how if who == port else None
    room.rules.insert(0, rule)
    return lambda: room.rules.remove(rule)


def apart(looks):
    """What only some of the games have, by port."""
    lines = {port: set(text.split("\n")) for port, text in looks.items()}
    common = set.intersection(*lines.values())
    return {port: sorted(have - common) for port, have in lines.items() if have - common}


# ---------------------------------------------------------------- another server.py


def relay_from(path, name="another_server"):
    """The server.py at this path as a module of its own, on the modules that lie beside it
    (referee.py) and not on those this process has loaded already."""
    path = pathlib.Path(path).resolve()
    beside = {p.stem for p in path.parent.glob("*.py")}
    held = {n: sys.modules.pop(n) for n in beside & sys.modules.keys()}
    sys.path.insert(0, str(path.parent))
    try:
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(path.parent))
        for n in beside & sys.modules.keys():
            del sys.modules[n]
        sys.modules.update(held)
    return module


def as_sent(module, msg):
    """A message as this relay puts it on the wire."""
    packed = getattr(module, "packed", None)  # since 1.0.36
    return packed(msg).decode("utf-8") if packed is not None else json.dumps(msg, separators=(",", ":"))


def use_tree(monkeypatch, folder):
    """Rooms from here on run on this copy of the pack: its Lua modules and its relay."""
    folder = pathlib.Path(folder)
    monkeypatch.setattr(whole_game, "PACK", folder)
    return use_relay(monkeypatch, relay_from(folder / "server" / "server.py"))


def use_relay(monkeypatch, module):
    """Rooms from here on run on this module's relay (relay_from), on the room's clock."""

    class Relay(whole_game.Strict, module.ModdedOnlineServer):
        def __init__(self, room):
            super().__init__(dedicated=True)
            self.room = room

        def send(self, addr, msg):
            self.room.post(addr, as_sent(module, msg))

    monkeypatch.setattr(whole_game, "srv", module)
    monkeypatch.setattr(whole_game, "Relay", Relay)
    return Relay


def text(m, without=()):
    """A message as text two runs can be compared by: the order of its fields is chance.
    `without`: fields to leave out, "srv" at the top or "p.refv" further in."""
    if without:
        m = json.loads(json.dumps(m))
        for path in without:
            *way, last = path.split(".")
            at = m
            for step in way:
                at = at.get(step) if isinstance(at, dict) else None
            if isinstance(at, dict):
                at.pop(last, None)
    return json.dumps(m, sort_keys=True)


def talk(wire, way="down", leave_out=(), without=()):
    """What was said, in its order: (ms, port, text)."""
    return [(p.ms, p.port, text(p.msg, without)) for p in wire if p.way == way and p.kind not in leave_out]


def first_difference(a, b):
    """None, or (where, what the one has, what the other)."""
    for i in range(max(len(a), len(b))):
        x, y = a[i] if i < len(a) else None, b[i] if i < len(b) else None
        if x != y:
            return i, x, y
    return None


# ---------------------------------------------------------------- a room without games


class Tape:
    """What reached the relay of a room and when, and the seeds it drew: for replay()."""

    def __init__(self, room):
        self.arrived, self.ends, self.code, self.seeds, starts = list(room.arrived), room.ms, room.code, [], set()
        for p in room.wire:
            if p.kind == "run_start" and p.way == "down" and p.msg["seq"] not in starts:
                starts.add(p.msg["seq"])
                self.seeds.append(p.msg["p"]["seed"])


def replay(monkeypatch, tapes, module=None, without=()):
    """The same packets at the same moments to a fresh relay, without a game. Of several tapes (or
    one several times) each is a room of its own on that relay. Returns what it sent to each room,
    as talk() gives it for the room itself, and the relay (`took`: seconds of a CPU).

    If a room hears here what it heard then, its games would have said the same again, packet by
    packet, since nothing else reaches them. So no message a game acts on has changed."""
    module, tapes, clock = module or whole_game.srv, tapes if isinstance(tapes, list) else [tapes], [0.0]
    names = ["".join(chr(65 + (n + 1) // 26 ** i % 26) for i in (3, 2, 1, 0)) for n in range(len(tapes))]
    names = [t.code if len(tapes) == 1 else name for t, name in zip(tapes, names)]
    seeds = {name: iter(t.seeds) for t, name in zip(tapes, names)}
    sent = []
    monkeypatch.setattr(module, "now", lambda: 1000.0 + clock[0] / 1000)

    class Relay(whole_game.Strict, module.ModdedOnlineServer):
        opened = None  # whose packet is being taken: a room it opens gets that tape's name

        def send(self, addr, msg):
            sent.append((round(clock[0], 3), addr, as_sent(module, msg)))

        def new_room_code(self):
            return names[self.opened]

        def start_run(self, room, seed=None, **more):
            super().start_run(room, seed=next(seeds[room.code], None), **more)

    mail = []
    for n, tape in enumerate(tapes):
        for i, (ms, port, data) in enumerate(tape.arrived):
            if len(tapes) > 1:  # other names and other ids; the address is another one too
                m = json.loads(data)
                m["cid"] = f"{m.get('cid')}-{n}"
                if m.get("room") is not None:
                    m["room"] = names[n]
                data = json.dumps(m, separators=(",", ":"))
            mail.append((ms, i, n, data.encode(), (f"127.{n >> 8}.{n & 255}.1", port)))
    mail.sort(key=lambda v: v[:3])
    relay, step, i, ends = Relay(dedicated=True), 0, 0, max(t.ends for t in tapes)
    began = time.process_time()
    while clock[0] < ends:
        clock[0] += FRAME
        step += 1
        while i < len(mail) and mail[i][0] <= clock[0]:
            relay.opened = mail[i][2]
            relay.datagram_received(mail[i][3], mail[i][4])
            i += 1
        if step % 3 == 0:
            for room in list(relay.rooms.values()):
                relay.tick_room(room)
    relay.took = time.process_time() - began
    heard = [[] for _ in tapes]
    for ms, (ip, port), data in sent:
        _, high, low, _ = map(int, ip.split("."))
        n = high * 256 + low
        if ms <= tapes[n].ends + 1:
            heard[n].append((ms, whose(port), text(json.loads(data.replace(f'"{names[n]}"', f'"{tapes[n].code}"')), without)))
    return heard, relay


# ---------------------------------------------------------------- a richer engine

# Goes behind whole_game.ENGINE in one chunk, so its locals (put, all, order, draw, tick...) are at hand.
RICH = r"""
ENT_FLAG.SOLID, ENT_FLAG.IS_PLATFORM, ENT_FLAG.PICKUPABLE, ENT_FLAG.SHOP_ITEM = 3, 8, 18, 23
FLOOR_SIDE = { TOP = 0, BOTTOM = 1, LEFT = 2, RIGHT = 3 }
for name, id in pairs({ MONS_BAT = 223, ITEM_GOLDBAR = 495, ITEM_CRATE = 436, ITEM_PICKUP_PLAYERBAG = 543,
    ITEM_POWERUP_PASTE = 540, ITEM_POWERUP_ANKH = 541, ITEM_POWERUP_COMPASS = 542, MOUNT_TURKEY = 890,
    FLOOR_SPIKES = 38 }) do ENT_TYPE[name] = id end
AABB = { new = function(_, l, t, r, b) return { left = l, top = t, right = r, bottom = b } end }
local KIND = { CHAR = MASK.PLAYER, MOUNT = MASK.MOUNT, MONS = MASK.MONSTER, ITEM = MASK.ITEM, FLOOR = MASK.FLOOR,
    FLOORSTYLED = MASK.FLOOR, ACTIVEFLOOR = MASK.ACTIVEFLOOR, DECORATION = MASK.DECORATION }
local known = {}
local function typeOf(id)
    if known[id] == nil then
        for name, n in pairs(ENT_TYPE) do
            if n == id then known[id] = { name = name, mask = KIND[name:match("^[A-Z]+")] or 0 } end
        end
    end
    return known[id] or { name = "ID_" .. tostring(id), mask = 0 }
end
function get_type(id) return { id = id, texture = id, search_flags = typeOf(id).mask } end
rawset(DesyncLog, "entName", function(id) return typeOf(id).name end)

local plainPut = put
put = function(kind, mask, x, y)
    local e = plainPut(kind, mask, x, y)
    e.powers, e.cursed = {}, false
    if mask == MASK.FLOOR or mask == MASK.ACTIVEFLOOR then e.flags = set_flag(0, ENT_FLAG.SOLID) end
    if mask == MASK.ITEM then e.flags = set_flag(0, ENT_FLAG.PICKUPABLE) end
    if mask == MASK.MONSTER then e.walk_pause_timer = 0 end
    function e:get_absolute_position()
        local on = self.overlay
        return on == nil and { x = self.x, y = self.y } or { x = on.x + self.x, y = on.y + self.y }
    end
    function e:set_cursed(on) self.cursed = on end
    function e:get_powerups()
        local out = {}
        for id in pairs(self.powers) do out[#out + 1] = id end
        return out
    end
    function e:give_powerup(id) self.powers[id] = true end
    function e:remove_powerup(id) self.powers[id] = nil end
    function e:pick_up(what)
        assert(self.holding_uid == -1, "already holding something")
        what.overlay, what.x, what.y, self.holding_uid = self, 0, 0, what.uid
    end
    function e:drop()
        local held = all[self.holding_uid]
        if held ~= nil then
            local at = held:get_absolute_position()
            held.overlay, held.x, held.y = nil, at.x, at.y
        end
        self.holding_uid = -1
    end
    function e:kill(corpse, by)
        if self.mask == MASK.FLOOR then self:destroy(); return end
        self.health = 0
        if self.slot ~= nil then diesNow(self) end
    end
    return e
end
-- who dies in co-op leaves its bombs and ropes in a bag, and drops what it holds (room SDKY)
function diesNow(p)
    local inv, at = p.inventory, p:get_absolute_position()
    p:drop()
    inv.health, inv.time_of_death = 0, state.time_total
    if inv.bombs > 0 or inv.ropes > 0 then
        local bag = put(ENT_TYPE.ITEM_PICKUP_PLAYERBAG, MASK.ITEM, at.x, at.y)
        bag.layer, bag.bombs, bag.ropes, bag.flags = p.layer, inv.bombs, inv.ropes, 0
        inv.bombs, inv.ropes = 0, 0
    end
end
function get_entities_by(kind, mask, layer)
    local found, kinds = {}, type(kind) == "table" and kind or { kind or 0 }
    for _, uid in ipairs(order) do
        local e = all[uid]
        if e ~= nil and ((mask or 0) == 0 or e.mask & mask ~= 0) and (layer == nil or layer == LAYER.BOTH or e.layer == layer) then
            for _, k in ipairs(kinds) do
                if k == 0 or k == e.type.id then found[#found + 1] = uid; break end
            end
        end
    end
    return found
end
get_entities_by_type = function(first, ...)
    return get_entities_by(type(first) == "table" and first or { first, ... }, 0, LAYER.BOTH)
end
function get_position(uid)
    local e = all[uid]
    if e ~= nil then local at = e:get_absolute_position(); return at.x, at.y, e.layer end
end
function entity_get_items_by(uid, kind, mask)
    local out = {}
    for _, other in ipairs(order) do
        local e = all[other]
        if e ~= nil and e.overlay ~= nil and e.overlay.uid == uid and (mask == 0 or e.mask & mask ~= 0) then out[#out + 1] = other end
    end
    return out
end
function get_grid_entity_at(x, y, layer)
    for _, uid in ipairs(get_entities_by(0, MASK.FLOOR, layer)) do
        if math.abs(all[uid].x - x) < 0.5 and math.abs(all[uid].y - y) < 0.5 then return uid end
    end
    return -1
end
function get_hitbox(uid, extrude, dx, dy)
    local at, r = all[uid]:get_absolute_position(), 0.3 + (extrude or 0)
    return { left = at.x + (dx or 0) - r, right = at.x + (dx or 0) + r, top = at.y + (dy or 0) + r, bottom = at.y + (dy or 0) - r }
end
function get_entities_overlapping_hitbox(kind, mask, box, layer)
    local out = {}
    for _, uid in ipairs(get_entities_by(kind, mask, layer)) do
        local at, r = all[uid]:get_absolute_position(), test_flag(all[uid].flags, ENT_FLAG.SOLID) and 0.5 or 0.3
        if at.x + r > box.left and at.x - r < box.right and at.y + r > box.bottom and at.y - r < box.top then out[#out + 1] = uid end
    end
    return out
end
local function anew(kind, x, y, layer, vx, vy)
    made[#made + 1] = kind
    local e = put(kind, typeOf(kind).mask ~= 0 and typeOf(kind).mask or MASK.ITEM, x, y)
    e.layer, e.velocityx, e.velocityy = layer or 0, vx or 0, vy or 0
    return e.uid
end
spawn_entity, spawn_entity_nonreplaceable = anew, anew
function spawn_grid_entity(kind, x, y, layer) return anew(kind, math.floor(x + 0.5), math.floor(y + 0.5), layer) end
function spawn_entity_over(kind, over, x, y) local uid = anew(kind, x, y, all[over].layer); all[uid].overlay = all[over]; return uid end
function update_liquid_collision_at() end
local plainSpawn = spawn_player
function spawn_player(i, x, y, layer)
    assert(state.items.player_inventory[i].health > 0, "a ghost stays one")
    local uid = plainSpawn(i)
    if x ~= nil then all[uid].x, all[uid].y, all[uid].layer = x, y, layer or 0 end
    return uid
end
-- blocks lie one to a place and in nobody's way, and there is something alive
local plainBuild = buildFloor
buildFloor = function()
    plainBuild()
    local n = 0
    for _, uid in ipairs(order) do
        local e = all[uid]
        if e.mask == MASK.FLOOR then
            n = n + 1
            e.x, e.y = 3 * n + math.floor(e.x) % 3, 60 + math.floor(e.y) % 20
        end
    end
    for i = 1, 3 do put(ENT_TYPE.MONS_SNAKE, MASK.MONSTER, 6 * i + draw(5) % 4, 105) end
    put(ENT_TYPE.ITEM_GOLDBAR, MASK.ITEM, 30 + draw(5) % 9, 104)
    put(ENT_TYPE.ITEM_CRATE, MASK.ITEM, 40 + draw(5) % 9, 104)
end
local plainTick = tick
tick = function()
    local before, alive = state.time_level, {}
    for i = 1, 4 do alive[i] = players[i] ~= nil and players[i].health > 0 end
    plainTick()
    if state.screen ~= SCREEN.LEVEL or state.time_level == before then return end
    for i = 1, 4 do
        if alive[i] and players[i] ~= nil and players[i].health <= 0 then diesNow(players[i]) end
    end
    for _, uid in ipairs(get_entities_by(0, MASK.MONSTER, LAYER.BOTH)) do
        local e = all[uid]
        if e.health > 0 and e.velocityx ~= 0 then e.x, e.walk_pause_timer = e.x + e.velocityx, e.walk_pause_timer + 1 end
    end
    for _, uid in ipairs(get_entities_by(ENT_TYPE.ITEM_PICKUP_PLAYERBAG, 0, LAYER.BOTH)) do
        local bag = all[uid]
        for i = 1, 4 do
            local p = players[i]
            if bag ~= nil and p ~= nil and p.health > 0 and p.layer == bag.layer and math.abs(p.x - bag.x) < 0.5
                and math.abs(p.y - bag.y) < 0.8 and not test_flag(p.flags, ENT_FLAG.PASSES_THROUGH_EVERYTHING) then
                p.inventory.bombs, p.inventory.ropes = p.inventory.bombs + bag.bombs, p.inventory.ropes + bag.ropes
                bag:destroy(); bag = nil
            end
        end
    end
end
"""

# What two games are compared by, line by line. WORLD of whole_game leaves out curse, poison, layer,
# hands, power-ups, what the inventory says and who carries what.
FULL = r"""function()
    local out = {}
    local function add(...) out[#out + 1] = string.format(...) end
    for _, uid in ipairs(get_entities_by(0, 0, LAYER.BOTH)) do
        local e = get_entity(uid)
        if e.slot == nil then
            local x, y, layer = get_position(uid)
            add("%d at %.3f,%.3f L%d hp%d on %d", e.type.id, x, y, layer, e.health, e.overlay ~= nil and e.overlay.type.id or 0)
        end
    end
    table.sort(out)
    for i = 1, state.items.player_count do
        local p, v = players[i], state.items.player_inventory[i]
        if p ~= nil and p.health > 0 then
            local held, powers = get_entity(p.holding_uid), {}
            for _, id in ipairs(p:get_powerups()) do powers[#powers + 1] = id end
            table.sort(powers)
            add("p%d hp%d %.3f,%.3f L%d v%.3f cursed %s poison %d holds %d powers %s", i, p.health, p.x, p.y, p.layer,
                p.velocityx, tostring(p:is_cursed()), p.poison_tick_timer, held ~= nil and held.type.id or 0,
                table.concat(powers, ","))
        else
            add("p%d dead since %d", i, v.time_of_death)
        end
        add("p%d has %d bombs %d ropes %d money %d before", i, v.bombs, v.ropes, v.money, v.collected_money_total)
    end
    add("%d-%d theme %d count %d time %d flags %d shops %d seed %d %d", state.world, state.level, state.theme, state.level_count,
        state.time_total, state.quest_flags, state.money_shop_total, get_adventure_seed())
    return table.concat(out, "\n")
end"""


def rich(monkeypatch):
    """Rooms from here on have the richer engine."""
    if RICH not in whole_game.ENGINE:
        monkeypatch.setattr(whole_game, "ENGINE", whole_game.ENGINE + RICH)


def full(game):
    if "full" not in game.asked:
        game.asked["full"] = game.rt.eval(FULL)
    return str(game.asked["full"]())


FIRST = "local e = get_entity(get_entities_by(%s, 0, LAYER.BOTH)[1]); "
# (for `rich`) p1's spelunker and the world, wrong on the one game this is executed on
SPOIL = {
    "bombs": "players[1].inventory.bombs = 7",
    "ropes": "players[1].inventory.ropes = 9",
    "health": "players[1].health = 9",
    "gold": "players[1].inventory.money = players[1].inventory.money + 500",
    "place": "players[1].x = players[1].x + 3",
    "layer": "players[1].layer = 1",
    "curse": "players[1].cursed = true",
    "poison": "players[1].poison_tick_timer = 200",
    "power-up": "players[1].powers[ENT_TYPE.ITEM_POWERUP_PASTE] = true",
    "held": FIRST % "ENT_TYPE.ITEM_ROCK" + "players[1]:pick_up(e)",
    "dead": "players[1].health = 0; diesNow(players[1])",
    "item gone": FIRST % "ENT_TYPE.ITEM_CRATE" + "e:destroy()",
    "item too many": "spawn_entity(ENT_TYPE.ITEM_ROCK, 7.5, 95, 0)",
    "item elsewhere": FIRST % "ENT_TYPE.ITEM_GOLDBAR" + "e.x = 12.25",
    "monster gone": FIRST % "ENT_TYPE.MONS_SNAKE" + "e:destroy()",
    "monster dead": FIRST % "ENT_TYPE.MONS_SNAKE" + "e.health = 0",
    "monster too many": "spawn_entity(ENT_TYPE.MONS_BAT, 14.5, 107, 0)",
    "block gone": FIRST % "ENT_TYPE.FLOOR_GENERIC" + "e:destroy()",
    "block too many": "spawn_grid_entity(ENT_TYPE.FLOOR_GENERIC, 33, 84, 0)",
}

# (at a transition, before anybody leaves it) what one game alone would take through the door
SPOIL_DOOR = {
    "where to": "state.world_next, state.level_next, state.theme_next = 3, 2, 3",
    "seed, second value": "local a, b = get_adventure_seed(); set_adventure_seed(a, b + 1)",
    "bombs": "state.items.player_inventory[1].bombs = 55",
    "health": "state.items.player_inventory[1].health = 9",
    "gear": "local v = state.items.player_inventory[1]; v.cursed, v.held_item, v.acquired_powerups[3] = true, ENT_TYPE.ITEM_ROCK, 540",
    "the run's time": "state.time_total = state.time_total - 37",
}

# the next floor of this game comes out otherwise than its seed says: once
OTHER_FLOOR = """
otherFloor = true
if otherFloorSet == nil then
    otherFloorSet = true
    set_callback(function()
        if otherFloor and state.screen_next == SCREEN.LEVEL then
            otherFloor = false
            for c = 0, 2 do prng:set_pair(c, 77 + c, 78) end
        end
    end, ON.PRE_LEVEL_GENERATION)
end"""


# where a game drops the bag of somebody who left: "screen:frame" for each
DROPS = """drops = {}
local spawn = spawn_entity
spawn_entity = function(what, ...)
    if what == ENT_TYPE.ITEM_PICKUP_PLAYERBAG then
        local s, f = InputSync.position()
        drops[#drops + 1] = s .. ":" .. f
    end
    return spawn(what, ...)
end"""


def stands(n, game):
    """Nobody presses anything."""
    return 0
