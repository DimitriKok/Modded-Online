"""How many rooms does a relay take?

    python3 load_test.py                          20 rooms of 4 on a relay of its own, here on this machine
    python3 load_test.py --rooms 60 --seconds 120
    python3 load_test.py 203.0.113.5 --rooms 8 --players 2   on the relay that runs over there

It fills rooms with simulated players and has them play for a while. Each says what a game says in a run, as often and
as much: its input 75 times a second, what it found every two seconds, a ping, the door between two levels. And each
waits, as a game does, until it has everybody's input for a frame. So one line is what players would notice: how long their
games stood still.

From one address a relay takes 8 rooms and 16 players. For more it has to be told that address:
`python3 server.py --dedicated --trust <address>` over there, with the one that this machine has on the internet.

This program takes more of a processor than the relay does. When it cannot keep up itself it says so, and then its
numbers say nothing about the relay. It goes on another machine then, or gets fewer rooms.
"""

from __future__ import annotations

import argparse
import asyncio
import concurrent.futures
import dataclasses
import json
import multiprocessing
import os
import random
import socket
import subprocess
import sys
import tempfile
import threading
import time
from array import array

HERE = os.path.dirname(os.path.abspath(__file__))
clock = time.perf_counter
FRAME_S = 1 / 60
WINDOW = 26            # frames of input in one packet (src/inputSync.lua)
BETWEEN_FRAMES = 90    # the transition behind a level
LOAD_S = 0.4           # a game that loads says nothing for so long
LOBBY_S = 3.0          # so long everybody has been in the lobby when the run starts: the relay needs a few pings
OPENING_S = 20.0       # until then all of them have to be in a run
CAPS = dict(inputv=1, floorv=1, gearv=1, supplyv=1, healthv=1, goldv=1, dicev=1, takev=2, worldv=2, backv=1, coverv=1,
            joinv=1, refv=3, pv=1, clk=0)
GEAR = [0, 0, 0, 0, -1, False, False] + [0] * 31


class Times:
    """Many times in ms, by the tenth of one. From two seconds on they are all the same."""

    def __init__(self):
        self.n, self.most = array("Q", [0] * 20_001), 0.0

    def add(self, ms: float):
        self.n[min(20_000, int(ms * 10))] += 1
        self.most = max(self.most, ms)

    def join(self, other: "Times"):
        self.n = array("Q", map(sum, zip(self.n, other.n)))
        self.most = max(self.most, other.most)

    def count(self) -> int:
        return sum(self.n)

    def share(self, part: float) -> float:
        """This part of them took so many ms at most."""
        left = part * self.count()
        for tenths, n in enumerate(self.n):
            left -= n
            if left <= 0:
                return (tenths + 1) / 10
        return self.most


@dataclasses.dataclass
class Result:
    seconds: float = 0.0
    rooms: int = 0          # that a run began in
    sent: int = 0           # frames of input
    due: int = 0            # ...and how many of them the others should have had, each in a packet of its own
    lost: int = 0
    doors: int = 0
    came: Times = dataclasses.field(default_factory=Times)   # from one player to another
    late: Times = dataclasses.field(default_factory=Times)   # this program with a frame of its own
    still: list = dataclasses.field(default_factory=list)    # ms that each player's game stood still in the run
    delays: list = dataclasses.field(default_factory=list)   # the input delay that the relay gave each room
    errors: list = dataclasses.field(default_factory=list)   # what the relay refused
    heard: bool = False     # anything at all from it
    began: float = 0.0      # by the clock on the wall
    ended: float = 0.0
    cpu: float | None = None  # how much of a processor core the relay took, if it was one of ours
    faults: int = 0           # in the log of that one


class Player(asyncio.DatagramProtocol):
    def __init__(self, room: "Room", n: int):
        self.test, self.room, self.n = room.test, room, n
        self.cid, self.h = "%032x" % random.getrandbits(128), "%012x-1" % random.getrandbits(48)
        self.transport = None
        self.slot, self.code = 0, None
        self.cseq, self.unheard = 0, {}       # our events that the relay has not said it has
        self.upto, self.waiting = 0, {}       # the relay's, in their order
        self.screen, self.frame, self.mine = 0, 0, -1
        self.have: dict[int, int] = {}        # another's slot -> their input is here up to this frame
        self.ahead: dict[int, set] = {}       # ...and what came before one that is missing
        self.early: dict[int, list] = {}      # input for a screen that we have not come to yet
        self.packets, self.known = 0, -1
        self.loads_until, self.ping_at, self.ticks = 0.0, 0.0, 0
        self.pings, self.sample = [], None
        self.still, self.waits_since, self.fill_at = 0.0, None, 0.0
        self.at_door = False                  # on a transition, and we have said that we are ready to go on

    # ------------------------------------------------------------------ the line

    def connection_made(self, transport):
        self.transport = transport

    def error_received(self, exc):
        self.test.nobody_there = str(exc)

    def say(self, msg: dict):
        self.transport.sendto(json.dumps(dict(msg, room=self.code, cid=self.cid), separators=(",", ":")).encode())

    def event(self, kind: str, payload: dict):
        self.cseq += 1
        msg = {"t": "event", "h": self.h, "cseq": self.cseq, "k": kind, "epoch": self.room.epoch, "p": payload}
        self.unheard[self.cseq] = [msg, clock()]
        self.say(msg)

    def hello(self):
        self.say(dict(CAPS, t="join" if self.n else "create", name=f"load{self.n + 1}", port=0, mod="load test",
                      modv=f"load|{self.room.number}", h=self.h))

    def datagram_received(self, data, addr):
        t, msg = clock(), json.loads(data)
        kind = msg["t"]
        self.test.result.heard = True
        if kind == "state":
            if msg["d"].get("epoch") == self.room.epoch:
                self.hear_input(msg["slot"], msg["d"], t)
        elif kind == "fill":
            if msg.get("epoch") == self.room.epoch and msg["s"] == self.screen:
                self.take(msg["slot"], msg["f"], msg["f"] + len(msg["i"]) - 1)
        elif kind == "own":
            if msg["s"] == self.screen:
                self.known = max(self.known, msg["n"])
        elif kind == "event":
            if msg["seq"] > self.upto:
                self.waiting[msg["seq"]] = msg
                while self.upto + 1 in self.waiting:
                    self.upto += 1
                    self.hear_event(self.waiting.pop(self.upto))
            self.say({"t": "ack", "h": self.h, "seq": self.upto})
        elif kind == "event_ack":
            self.unheard.pop(msg["cseq"], None)
        elif kind == "pong":
            self.sample = msg["at"]
            self.pings = self.pings[-7:] + [max(1, int(t * 1000) - msg["at"])]
        elif kind == "joined" and not self.slot:
            self.slot, self.code, self.upto = msg["slot"], msg["room"], msg.get("base") or 0
            self.room.code, self.room.last_in = msg["room"], t
        elif kind == "error":
            if msg.get("err") != "not_all_ready":  # (else one of them has said it, and that was lost. They all say it again in a second)
                self.room.over = msg.get("err")
                self.test.result.errors.append(str(msg.get("err")))
        elif kind == "gone":
            self.test.result.errors.append("gone")

    def hear_input(self, slot: int, d: dict, t: float):
        s, first, end = d["s"], d["f"], d["f"] + len(d["i"]) - 1
        if slot != self.slot:
            self.room.arrives(self.slot, slot, s, end, t)
            if s == self.screen:
                self.take(slot, first, end)
            elif s > self.screen:
                self.early.setdefault(s, []).append((slot, first, end))

    def take(self, slot: int, first: int, end: int):
        have = self.have[slot]
        if first <= have + 1:
            have, early = max(have, end), self.ahead.get(slot)
            while early and have + 1 in early:
                have += 1
            self.have[slot] = have
        else:
            self.ahead.setdefault(slot, set()).update(range(first, end + 1))

    def hear_event(self, msg: dict):
        kind, p = msg["k"], msg["p"]
        if kind == "run_start":
            self.room.begins(p)
            self.engage(1)
        elif kind == "floor_go" and self.screen == p.get("s"):
            self.test.result.doors += self.n == 0
            self.engage(self.screen + 1)
            self.event("worldchk", {"s": self.screen, "e": 938932442, "sd": 1584240370, "fl": [1, 2, 1], "rt": 17498465})

    # ------------------------------------------------------------------ the game

    def engage(self, screen: int):
        """The next screen loads. Nobody's input is needed for its first frames."""
        self.screen, self.frame, self.at_door = screen, 0, False
        self.mine = self.known = self.room.delay - 1
        self.have, self.ahead = {p.slot: self.room.delay - 1 for p in self.room.players if p is not self}, {}
        for slot, first, end in self.early.pop(screen, ()):
            self.take(slot, first, end)
        self.say({"t": "loading", "h": self.h})
        self.loads_until = clock() + LOAD_S

    def tick(self, t: float):
        for waiting in self.unheard.values():
            if t - waiting[1] > 0.25:
                waiting[1] = t
                self.say(waiting[0])
        if self.slot and t - self.ping_at >= 0.5:
            self.ping_at = t
            self.say({"t": "ping", "h": self.h, "at": int(t * 1000), "ping": self.pings[-1] if self.pings else 0,
                      "sample": self.sample, "port": 0, "ln": 1, "clk": self.ticks})
            self.sample = None
        if not self.screen or t < self.loads_until:
            return
        self.ticks += 1
        level = self.screen % 2 == 1
        missing = None if self.at_door else next((slot for slot, have in self.have.items() if have < self.frame), None)
        if missing is not None:
            self.waits(missing, t)
        elif not self.at_door:
            self.waits_since = None
            # one that is behind plays a few frames at once until it is with the others again
            for _ in range(max(1, min(4, min(self.have.values()) - self.frame - self.room.delay))):
                self.step(level)
        for _ in range(1 + (self.ticks % 4 == 0)):  # (a game sends some of them twice)
            self.say_input()
        if level and self.frame >= self.test.level:
            self.engage(self.screen + 1)
        elif not level and self.frame >= BETWEEN_FRAMES and not self.at_door:
            self.at_door = True
            self.event("tready", {"e": self.room.epoch, "k": 0, "s": self.screen, "house": [3, 3, 48], "v": self.view()})

    def step(self, level: bool):
        self.frame += 1
        self.mine += 1
        if level and self.frame % 120 == 0:
            self.report()
        if level and self.frame % 20 == 0 and self.slot == 1:
            self.say({"t": "world", "epoch": self.room.epoch,
                      "d": {"k": "seed", "n": self.screen, "a": 577090037, "b": 2444712010, "r": 17498465}})

    def waits(self, slot: int, t: float):
        """A frame of theirs is not here: the relay is asked for it after a while."""
        if self.waits_since is None:
            self.waits_since = t
        if t - self.waits_since >= 0.2 and t - self.fill_at >= 0.3:
            self.fill_at = t
            self.say({"t": "fill", "slot": slot, "s": self.screen, "f": self.have[slot] + 1, "epoch": self.room.epoch})
        if self.test.measuring:
            self.still += FRAME_S * 1000

    def say_input(self):
        self.packets += 1
        first = max(0, self.mine - WINDOW + 1)
        if self.screen % 2 == 1:
            first = min(first, self.known + 1)  # all that the relay has not said it has
        low, high = (min(self.pings), max(self.pings)) if self.pings else (0, 0)
        self.say({"t": "state", "d": {"epoch": self.room.epoch, "s": self.screen, "f": first,
                                      "i": [512] * (self.mine - first + 1),
                                      "l": [self.packets, self.frame, self.known, 0, low, high, 0]}})
        self.room.leaves(self.slot, self.screen, self.mine, clock())

    def report(self):
        """What a game says of itself every two seconds, for the referee."""
        four, s, f = [str(p.slot) for p in self.room.players], self.screen, self.frame
        self.say({"t": "world", "epoch": self.room.epoch, "d": {
            "k": "chk", "s": s, "f": f, "t": f, "h": s * 100_003 + f, "rt": 17498465, "r": [s * 7919 + f + k for k in range(10)],
            "p": [[int(k), 820, 10000, 4, 0, 0] for k in four], "w": {k: [8.2, 100, 0.1, 0, 1, 0, 0, 1] for k in four},
            "b": {k: [4, 4, 4] for k in four}, "c": {k: [1, 0, -1, 0, 0] for k in four}, "m": {"5": 0, **dict.fromkeys(four, 1500)},
            "g": [1, s * 31 + f, 0, 0, 5, s * 37 + f, 0, 0, 6, s * 41 + f]}})

    def view(self) -> dict:
        """Where this game would go from here, and with what."""
        four, level = [str(p.slot) for p in self.room.players], (self.screen // 2 - 1) % 4 + 1
        return {"o": [1, level, 1], "w": 1, "l": level % 4 + 1, "t": 1, "a": 577090037 + self.screen, "b": 2444712010,
                "kit": {k: [4, 4, 4, 0] for k in four}, "gear": dict.fromkeys(four, GEAR)}


class Room:
    def __init__(self, test: "Test", number: int, players: int):
        self.test, self.number = test, number
        self.players = [Player(self, n) for n in range(players)]
        self.code, self.epoch, self.delay, self.over = None, None, 3, None
        self.last_in, self.asked = 0.0, 0.0
        self.sent_at: dict[tuple, array] = {}      # (slot, screen) -> when each frame of theirs first went out
        self.arrived: dict[tuple, bytearray] = {}  # (who has it, whose, screen) -> which of them have come

    def begins(self, p: dict):
        if self.epoch is None:
            self.epoch, self.delay = p["epoch"], p["delay"]
            self.test.result.delays.append(self.delay)

    def leaves(self, slot: int, screen: int, frame: int, t: float):
        times = self.sent_at.setdefault((slot, screen), array("d"))
        if frame >= len(times):
            # 0: before the time that counts, or a frame that nobody has to send (the first few)
            times.extend([0.0] * (frame - len(times)) + [t if self.test.measuring else 0.0])
            if self.test.measuring:
                self.test.result.sent += 1
                self.test.result.due += len(self.players) - 1

    def arrives(self, here: int, slot: int, screen: int, frame: int, t: float):
        times = self.sent_at.get((slot, screen))
        if times is None or frame >= len(times) or not times[frame]:
            return
        come = self.arrived.setdefault((here, slot, screen), bytearray())
        if frame >= len(come):
            come.extend(bytes(frame + 1 - len(come)))
        if not come[frame]:
            come[frame] = 1
            self.test.result.lost -= 1
            self.test.result.came.add((t - times[frame]) * 1000)

    def tick(self, t: float):
        if self.over is not None:
            return
        if self.epoch is None and t >= self.asked:
            self.asked = t + 1.0
            if self.code is None:
                self.players[0].hello()
            else:
                for player in self.players:
                    if not player.slot:
                        player.code = self.code
                        player.hello()
            if all(player.slot for player in self.players) and t - self.last_in >= LOBBY_S:
                for player in self.players:
                    player.say({"t": "ready", "h": player.h, "ready": True, "char": 193 + player.slot})
                self.players[0].say({"t": "start", "h": self.players[0].h})
        for player in self.players:
            player.tick(t)


class Test:
    """The rooms of one process."""

    def __init__(self, numbers, players: int, seconds: float, level: int):
        self.level, self.seconds, self.measuring = level, seconds, False
        self.result = Result(seconds=seconds)
        self.nobody_there = ""
        self.rooms = [Room(self, number, players) for number in numbers]

    def all_in(self) -> bool:
        return all(room.over or room.epoch is not None for room in self.rooms)

    async def connect(self, host: str, port: int, here: bool):
        loop = asyncio.get_running_loop()
        for room in self.rooms:
            for player in room.players:
                # here every room gets an address of its own, as in life
                local = (f"127.{1 + room.number // 250}.{room.number % 250}.1", 0) if here else None
                try:
                    await loop.create_datagram_endpoint(lambda: player, local_addr=local, remote_addr=(host, port))
                except OSError:
                    if local is None:
                        raise
                    await loop.create_datagram_endpoint(lambda: player, remote_addr=(host, port))  # macOS has only one

    async def play(self, host: str, port: int, here: bool) -> Result:
        await self.connect(host, port, here)
        opened, start, due = clock(), None, clock()
        while start is None or clock() < start + self.seconds:
            t = clock()
            if start is None and (self.all_in() or t - opened > OPENING_S):
                if not self.result.heard:
                    break  # nobody is there
                start = t + 2.0  # (the first level loads)
            if start is not None and not self.measuring and t >= start:
                self.measuring, self.result.began = True, time.time()
            for i, room in enumerate(self.rooms):
                # one after the other through the frame: the players of different rooms are not in step
                wait = due + i / len(self.rooms) * FRAME_S - clock()
                await asyncio.sleep(max(0.0, wait))  # (and what has come is read, or it would seem late)
                room.tick(clock())
                if self.measuring:
                    self.result.late.add(max(0.0, -wait) * 1000)
            due = max(due + FRAME_S, clock() - 0.5)  # it does not run after all that it has missed
        self.measuring, self.result.ended = False, time.time()
        await asyncio.sleep(0.5)  # what is still under way
        return self.sums_up()

    def sums_up(self) -> Result:
        result = self.result
        result.lost += result.due
        for room in self.rooms:
            if room.epoch is None:
                continue
            result.rooms += 1
            result.still += [player.still for player in room.players]
            for player in room.players:
                for _ in range(2):
                    player.say({"t": "leave", "h": player.h})
        if self.nobody_there and not result.heard:
            result.errors.append(self.nobody_there)
        return result


def part(args) -> Result:
    host, port, here, numbers, players, seconds, level = args
    if sys.platform == "win32":  # (server.py, relay_loop_factory)
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    return asyncio.run(Test(numbers, players, seconds, level).play(host, port, here))


def side_by_side(jobs: list) -> list:
    """Each of them in a process of its own, all at the same time."""
    with concurrent.futures.ProcessPoolExecutor(len(jobs), multiprocessing.get_context("spawn")) as pool:
        running = [pool.submit(part, job) for job in jobs]
        while concurrent.futures.wait(running, timeout=0.5).not_done:
            pass  # in short pieces: on Windows Ctrl+C does not end a wait that has no end
        return [job.result() for job in running]


def together(results: list) -> Result:
    total = results[0]
    for r in results[1:]:
        for field in ("rooms", "sent", "due", "lost", "doors", "still", "delays", "errors"):
            setattr(total, field, getattr(total, field) + getattr(r, field))
        total.came.join(r.came)
        total.late.join(r.late)
        total.heard = total.heard or r.heard
        total.began, total.ended = max(total.began, r.began), min(total.ended, r.ended)
    return total


class OwnRelay:
    """A relay on this machine, on a port that nobody has. It is watched for how much of the processor it takes."""

    def __init__(self, rooms: int, folder: str):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.bind(("0.0.0.0", 0))
            self.port = sock.getsockname()[1]
        self.log = os.path.join(folder, "relay_log.txt")
        self.process = subprocess.Popen([sys.executable, os.path.join(HERE, "server.py"), "--dedicated", "--port",
                                         str(self.port), "--max-rooms", str(rooms), "--log-folder", folder],
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.used, self.over = [], threading.Event()
        self.watcher = threading.Thread(target=self.watch, daemon=True)
        self.watcher.start()

    def watch(self):
        while not self.over.wait(0.5):
            seconds = cpu_of(self.process.pid)
            if seconds is not None:
                self.used.append((time.time(), seconds))

    def took(self, began: float, ended: float) -> float | None:
        """Its share of one processor core in that time."""
        there = [(t, used) for t, used in self.used if began <= t <= ended]
        if len(there) < 2:
            return None
        return (there[-1][1] - there[0][1]) / (there[-1][0] - there[0][0])

    def faults(self) -> int:
        try:
            with open(self.log, encoding="utf-8") as f:
                return sum("error handling" in line or "the referee failed" in line for line in f)
        except OSError:
            return 0

    def close(self):
        self.over.set()
        self.watcher.join()
        self.process.kill()
        self.process.wait()


def cpu_of(pid: int) -> float | None:
    """Seconds of a processor that a process has taken so far. Linux only."""
    try:
        with open(f"/proc/{pid}/stat", encoding="ascii") as f:
            user, system = f.read().rpartition(")")[2].split()[11:13]
        return (int(user) + int(system)) / os.sysconf("SC_CLK_TCK")
    except (OSError, ValueError, AttributeError):
        return None


def measure(host: str | None, port: int, rooms: int, players: int, seconds: float, processes: int = 0,
            level: int = 1200) -> Result:
    """`host` None: on a relay of our own. `level`: so many frames is a level long."""
    processes = min(rooms, 60, processes or max(1, min((os.cpu_count() or 2) - 1, (rooms + 9) // 10)))
    with tempfile.TemporaryDirectory() as folder:
        relay = OwnRelay(rooms, folder) if host is None else None
        try:
            jobs = [(host or "127.0.0.1", relay.port if relay else port, relay is not None, range(rooms)[k::processes],
                     players, seconds, level) for k in range(processes)]
            result = part(jobs[0]) if processes == 1 else together(side_by_side(jobs))
            if relay is not None:
                result.cpu, result.faults = relay.took(result.began, result.ended), relay.faults()
            return result
        finally:
            if relay is not None:
                relay.close()


WHAT_TO_DO = {
    "too_many_here": "It takes 8 rooms and 16 players from one address. Start it with --trust and the address of this machine.",
    "server_full": "It has as many rooms as it may have (--max-rooms), or it could not keep up with those that it had.",
    "slow_down": "Too much from this address at once. Start it with --trust and the address of this machine.",
    "gone": "It did not know a player any more: nothing of theirs had come for a while, or it was started again.",
}


def told(r: Result, rooms: int, players: int) -> str:
    """The result in words."""
    if not r.heard:
        return ("Nobody answers there. Is it running, and is that UDP port open and forwarded to it?"
                + (f" ({r.errors[0]})" if r.errors else ""))
    lines = [f"{r.rooms} of {rooms} rooms with {players} players each were in a run, and went through {r.doors} doors in"
             f" {r.seconds:.0f} seconds."]
    for error in sorted(set(r.errors)):
        lines.append(f"The relay said \"{error}\", {r.errors.count(error)} times. {WHAT_TO_DO.get(error, '')}".rstrip())
    if r.faults:
        lines.append(f"THE RELAY HAD {r.faults} FAULTS OF ITS OWN.")
    if r.came.count():
        lines.append(f"From one player to another: half of it within {r.came.share(0.5):.1f} ms, 99 of 100 within"
                     f" {r.came.share(0.99):.1f} ms, the slowest took {r.came.most:.0f} ms. {max(0, r.lost)} of {r.due} packets"
                     f" were lost. The relay chose an input delay of {min(r.delays)} to {max(r.delays)} frames.")
    if r.cpu is not None and r.rooms:
        lines.append(f"The relay took {100 * r.cpu:.0f} % of one processor core. " + (
            f"THAT IS MORE THAN IT CAN DO: try about {r.rooms * 0.7:.0f} rooms." if r.cpu > 0.9 or r.lost > r.due / 100 else
            f"With some to spare it is good for about {r.rooms / max(r.cpu, 0.001) * 0.7:.0f} such rooms on a core like this one."))
    if r.still:
        still = sorted(ms * 60 / r.seconds for ms in r.still)
        lines.append(f"The games stood still for {still[len(still) // 2]:.0f} ms in a minute, the worst one for {still[-1]:.0f} ms.")
    if r.late.share(0.99) > 25:
        lines.append(f"THIS PROGRAM ITSELF COULD NOT KEEP UP: one frame in 100 was {r.late.share(0.99):.0f} ms late or more."
                     " Its times say nothing about the relay then. Take fewer rooms, or run it on another machine.")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Fills a relay with simulated players and says how it does.")
    parser.add_argument("host", nargs="?", help="the relay's address. Without one: a relay of its own on this machine")
    parser.add_argument("--port", type=int, default=26000)
    parser.add_argument("--rooms", type=int, default=20)
    parser.add_argument("--players", type=int, default=4, choices=(2, 3, 4), help="in each room")
    parser.add_argument("--seconds", type=float, default=60)
    parser.add_argument("--processes", type=int, default=0, help="of this program (one for every ten rooms)")
    args = parser.parse_args()
    print(f"{args.rooms} rooms on {args.host or 'a relay of its own'}. This takes about {args.seconds + 10:.0f} seconds.", flush=True)
    try:
        result = measure(args.host, args.port, args.rooms, args.players, args.seconds, args.processes)
    except KeyboardInterrupt:
        print("Stopped.")
        return 130
    print(told(result, args.rooms, args.players))
    return 0 if result.rooms == args.rooms and not result.faults and not result.errors else 1


if __name__ == "__main__":
    sys.exit(main())
