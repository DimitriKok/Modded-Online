"""Many rooms at the same time on one relay (server/load_test.py and what it needs of server.py).

The simulated players of the load test say what a real game says (tests/whole_game.py has real ones). Here they play
without sockets on a clock of the test's own, so that every datagram can be looked at, and once for real."""
import asyncio
import collections
import contextlib
import heapq
import json
import os
import random
import signal
import socket
import subprocess
import sys
import time

import pytest

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))
import load_test  # noqa: E402
import server as srv  # noqa: E402


class Wire:
    """The players of the load test and the real relay. What is sent takes `ms` to get there, `loss` of it never does."""

    def __init__(self, monkeypatch, sizes, level=130, ms=20, loss=0.0, seed=1):
        self.t, self.ms, self.loss, self.dice = 1000.0, ms, loss, random.Random(seed)
        monkeypatch.setattr(srv, "now", lambda: self.t)
        monkeypatch.setattr(load_test, "clock", lambda: self.t)
        self.relay = srv.ModdedOnlineServer(dedicated=True)
        self.relay.connection_made(self)
        self.wire, self.n, self.turn = [], 0, None
        self.home, self.by_address, self.sent = {}, {}, collections.Counter()
        self.tests = []
        for number, players in enumerate(sizes):
            test = load_test.Test([number], players, 0, level)
            test.measuring = True
            self.tests.append(test)
            for n, player in enumerate(test.rooms[0].players):
                address = (f"10.0.{number}.{n + 1}", 5000)
                self.home[address], self.by_address[address] = number, player
                player.transport = Up(self, address)
        self.rooms = [test.rooms[0] for test in self.tests]

    def get_extra_info(self, name):
        return None

    def post(self, data, address, up):
        if self.dice.random() >= self.loss:
            self.n += 1
            heapq.heappush(self.wire, (self.t + self.ms / 1000, self.n, data, address, up))

    def sendto(self, data, address):
        """The relay says something."""
        kind = json.loads(data)["t"]
        assert self.turn == self.home[address], f"{kind} of room {self.turn} went to one of room {self.home[address]}"
        self.sent[kind] += 1
        self.post(data, address, False)

    def run(self, seconds):
        for _ in range(round(seconds * 60)):
            self.t += load_test.FRAME_S
            while self.wire and self.wire[0][0] <= self.t:
                _, _, data, address, up = heapq.heappop(self.wire)
                if up:
                    self.turn = self.home[address]
                    self.relay.datagram_received(data, address)
                else:
                    self.by_address[address].datagram_received(data, None)
            for room in list(self.relay.rooms.values()):
                self.turn = self.home[next(iter(room.clients.values())).push_addr]
                self.relay.tick_room(room)
            self.turn = None
            for room in self.rooms:
                room.tick(self.t)


class Up:
    def __init__(self, wire, address):
        self.wire, self.address = wire, address

    def sendto(self, data):
        self.wire.post(data, self.address, True)


# --------------------------------------------------------------------- without sockets


def test_thirty_rooms_play_and_none_hears_of_another(monkeypatch):
    wire = Wire(monkeypatch, [2, 3, 4] * 10)
    wire.run(16)
    relay = wire.relay
    assert len(relay.rooms) == 30 and sum(len(r.players()) for r in relay.rooms.values()) == 90
    assert relay.count["refused"] == relay.count["failed"] == 0, relay.refusals
    for test in wire.tests:
        result = test.sums_up()
        assert result.rooms == 1 and not result.errors
        assert result.doors >= 2, "it goes on to the next level, and the one after that"
        assert result.lost <= 60 and result.due > 500  # (what is still under way)
        assert max(result.still) == 0, "with 20 ms to the relay nobody waits for anybody"
        assert 40 <= result.came.share(0.5) <= 70
    assert not wire.sent["take"] and not wire.sent["put"] and not wire.sent["apart"], "they are all alike"


def test_what_is_kept_of_a_room_goes_with_it(monkeypatch):
    wire = Wire(monkeypatch, [2, 4] * 4)
    before = {k: len(v) for k, v in vars(wire.relay).items() if hasattr(v, "__len__")}
    wire.run(6)
    assert len(wire.relay.rooms) == 8 and len(wire.relay.gate.visitors) == 24
    for test in wire.tests:
        test.sums_up()  # everybody leaves
        test.rooms = []
    wire.rooms = []
    wire.run(1)
    assert not wire.relay.rooms
    wire.t += 400
    wire.relay.gate.forget(wire.t)
    after = {k: len(v) for k, v in vars(wire.relay).items() if hasattr(v, "__len__")}
    assert not wire.relay.gate.visitors
    grown = {k for k in after if after[k] > before[k]} - {"count", "ways"}
    assert not grown, grown


@pytest.mark.parametrize("loss, seed", [(0.05, 1), (0.05, 5), (0.2, 1), (0.2, 2), (0.2, 3)])
def test_with_packets_lost_everybody_still_gets_to_the_next_level(monkeypatch, loss, seed):
    """If it is somebody's word that they are ready, the relay refuses the start. They all say it again a second later. (Until dev133 that
    was the end of the room, and the test said that the relay had refused something.)"""
    wire = Wire(monkeypatch, [2, 3, 4, 4], loss=loss, seed=seed)
    wire.run(32)
    for test in wire.tests:
        result = test.sums_up()
        assert result.rooms == 1 and not result.errors and result.doors >= 2
        assert 0.4 * loss < result.lost / result.due < 2.5 * loss
        screens = [player.screen for player in test.rooms[0].players]
        assert max(screens) - min(screens) <= 1, screens


# --------------------------------------------------------------------- with more than it can do


class Transport:
    """The relay's own socket, as far as it matters here."""

    def __init__(self, host="0.0.0.0", port=26000, family=socket.AF_INET):
        self.name, self.family, self.sent = (host, port) + ((0, 0) if family == socket.AF_INET6 else ()), family, []

    def get_extra_info(self, what):
        return self if what == "socket" else None

    def getsockname(self):
        return self.name

    def sendto(self, data, addr):
        self.sent.append((data, addr))


@pytest.fixture
def busy(monkeypatch):
    clock = [50.0]
    monkeypatch.setattr(srv, "now", lambda: clock[0])
    relay = srv.ModdedOnlineServer(dedicated=True)
    relay.clock = clock
    relay.own = Transport()
    relay.connection_made(relay.own)
    under_way = []

    def passes(seconds, waits=0.0, lost=()):
        """What it says to itself comes back after `waits` seconds, but for the words that are `lost`."""
        end = clock[0] + seconds
        while clock[0] < end - 1e-9:
            clock[0] += srv.TICK_INTERVAL_S
            for at, data in list(under_way):
                if at <= clock[0] + 1e-9:
                    under_way.remove((at, data))
                    relay.datagram_received(data, ("127.0.0.1", 26000))
            relay.own.sent.clear()
            relay.feel_own_port(clock[0])
            for data, addr in relay.own.sent:
                assert addr == ("127.0.0.1", 26000)
                if lost is not True and int(data) not in lost:
                    under_way.append((clock[0] + waits, data))
    relay.passes = passes
    return relay


def new_room(relay, n=1):
    relay.own.sent.clear()
    relay.datagram_received(json.dumps({"t": "create", "cid": f"c{n}", "port": 0, "mod": "m", "modv": "v", "h": "h-1"}).encode(),
                            ("198.51.100.7", 4000 + n))
    return [json.loads(data).get("err") or json.loads(data)["t"] for data, _ in relay.own.sent][0]


def test_with_time_to_spare_it_takes_new_rooms(busy):
    assert new_room(busy, 1) == "joined"
    busy.passes(10, waits=0.001)
    assert busy.lag < 0.06 and new_room(busy, 2) == "joined"
    assert busy.count["in"] == 2, "what it says to itself is not counted"


def test_with_what_comes_waiting_too_long_it_takes_no_new_room(busy, caplog):
    busy.passes(5)
    busy.passes(10, waits=0.4)
    assert busy.lag > srv.LAG_MOST_S and new_room(busy) == "server_full"
    assert "no new room" in caplog.text and "waits" in caplog.text
    busy.passes(15)
    assert new_room(busy) == "joined", "and again when it has caught up"


def test_with_its_own_words_thrown_away_it_takes_no_new_room(busy):
    """The queue of the system is short: with too much to do what comes does not wait long. A part of it never comes."""
    busy.passes(5)
    busy.passes(2, lost=True)
    assert new_room(busy) == "server_full"
    busy.passes(15)
    assert new_room(busy) == "joined"


def test_one_lost_word_is_soon_forgotten(busy):
    busy.passes(5)
    busy.passes(1.5, lost={busy.word + 1})
    assert busy.lag > srv.LAG_MOST_S
    busy.passes(9)
    assert new_room(busy) == "joined"


def test_after_an_hour_of_sleep_it_takes_rooms_again_soon(busy):
    busy.passes(5)
    busy.clock[0] += 3600
    busy.passes(22)
    assert new_room(busy) == "joined"


def test_where_its_own_words_never_come_it_takes_rooms_as_ever(busy):
    """A firewall on this machine may be in the way of them. That says nothing."""
    busy.passes(60, lost=True)
    assert busy.lag == 0 and new_room(busy) == "joined"


def test_nobody_else_can_say_its_words(busy):
    busy.passes(5)
    word = busy.word
    busy.feel_own_port(busy.clock[0] + 1)
    for addr in (("127.0.0.1", 26001), ("198.51.100.7", 26000)):
        busy.datagram_received(b"%d" % (word + 1), addr)
    assert busy.word_at is not None and busy.count["refused"] == 2


@pytest.mark.parametrize("name,family,own", (
    (("0.0.0.0", 26000), socket.AF_INET, ("127.0.0.1", 26000)), (("192.168.1.9", 7), socket.AF_INET, ("192.168.1.9", 7)),
    (("::", 26000), socket.AF_INET6, ("::1", 26000, 0, 0)), (("::1", 9), socket.AF_INET6, ("::1", 9, 0, 0))))
def test_its_own_address_is_the_one_it_sees(name, family, own):
    relay = srv.ModdedOnlineServer(dedicated=True)
    relay.connection_made(Transport(*name, family))
    assert relay.own_port == own


def test_each_address_is_answered_from_the_socket_of_its_kind():
    relay = srv.ModdedOnlineServer(dedicated=True)
    four, six = Transport(), Transport("::", 26000, socket.AF_INET6)
    relay.connection_made(four)
    relay.connection_made(six)
    relay.send(("198.51.100.7", 5), {"t": "a"})
    relay.send(("2001:db8::7", 5, 0, 0), {"t": "b"})
    assert [json.loads(d)["t"] for d, _ in four.sent] == ["a"] and [json.loads(d)["t"] for d, _ in six.sent] == ["b"]


def test_a_real_relay_notices_that_it_cannot_keep_up(monkeypatch):
    """On a real socket, with a relay that takes 4 ms for each ping."""
    async def story():
        loop = asyncio.get_running_loop()
        relay = srv.ModdedOnlineServer(dedicated=True)
        transport, _ = await loop.create_datagram_endpoint(lambda: relay, local_addr=("127.0.0.1", 0))
        address = transport.get_extra_info("sockname")
        ticks = asyncio.ensure_future(relay.tick())
        await asyncio.sleep(1.0)
        calm = relay.lag
        monkeypatch.setattr(relay, "on_ping", lambda msg, addr: time.sleep(0.004), raising=False)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            busy_since = time.monotonic()
            while relay.lag <= srv.LAG_MOST_S and time.monotonic() - busy_since < 20:
                for _ in range(60):
                    sock.sendto(b'{"t":"ping","at":1}', address)
                await asyncio.sleep(0.05)
        late = relay.lag
        relay.shutdown = True
        await ticks
        transport.close()
        return calm, late
    calm, late = asyncio.run(story())
    assert calm < srv.LAG_MOST_S < late


# --------------------------------------------------------------------- IPv6


class Socket:
    made = []

    def __init__(self, family, kind):
        assert family == socket.AF_INET6 and kind == socket.SOCK_DGRAM
        self.did = []
        Socket.made.append(self)

    def setsockopt(self, *what):
        self.did.append(what)

    def setblocking(self, flag):
        self.did.append(("blocking", flag))

    def bind(self, where):
        self.did.append(("bind", where))
        if where[1] == 1:
            raise OSError("in use")

    def close(self):
        self.did.append("closed")


def test_the_socket_for_ipv6_is_for_that_alone(monkeypatch):
    """Until 1.0.36 it was asked for on "::", which on Linux is the whole port, and there it was taken already."""
    Socket.made = []
    monkeypatch.setattr(srv.socket, "socket", Socket)
    sock = srv.ipv6_socket(26000)
    only = (getattr(socket, "IPPROTO_IPV6", 41), socket.IPV6_V6ONLY, 1)
    assert sock.did == [only, ("blocking", False), ("bind", ("::", 26000))]
    with pytest.raises(OSError):
        srv.ipv6_socket(1)
    assert Socket.made[-1].did[-1] == "closed"


def test_both_kinds_on_one_port_for_real():
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_DGRAM) as sock:
            sock.bind(("::1", 0))
    except OSError:
        pytest.skip("this machine has no IPv6")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as four:
        four.bind(("0.0.0.0", 0))
        srv.ipv6_socket(four.getsockname()[1]).close()


# --------------------------------------------------------------------- the load test itself


def test_a_real_relay_with_three_rooms():
    result = load_test.measure(None, 0, 3, 4, 8, processes=1, level=150)
    said = load_test.told(result, 3, 4)
    assert result.rooms == 3 and not result.errors and not result.faults, said
    assert result.doors >= 6 and result.lost <= result.due / 50, said
    assert "3 of 3 rooms with 4 players" in said and "From one player to another" in said
    if sys.platform == "linux":
        assert 0 < result.cpu < 1.1 and "% of one processor core" in said


def test_two_processes_and_what_they_found_together():
    result = load_test.measure(None, 0, 2, 2, 3, processes=2, level=150)
    assert result.rooms == 2 and len(result.still) == 4 and not result.errors
    assert result.came.count() == result.due - result.lost and len(result.delays) == 2


def test_nobody_is_there():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    test = load_test.Test(range(1), 2, 30, 100)
    load_test_opening, began = load_test.OPENING_S, time.time()
    load_test.OPENING_S = 1.0
    try:
        result = asyncio.run(test.play("127.0.0.1", port, False))
    finally:
        load_test.OPENING_S = load_test_opening
    assert not result.heard and load_test.told(result, 1, 2).startswith("Nobody answers there")
    assert time.time() - began < 6, "there is nothing to measure for half a minute"


@pytest.mark.skipif(sys.platform != "linux", reason="finds the processes in /proc")
def test_it_ends_when_only_its_other_processes_were_interrupted():
    """Ctrl+C goes to all of them. On Windows the main one could not be woken from a wait without an end, and the others
    were gone: it stood there for ever."""
    main = subprocess.Popen([sys.executable, str(ROOT / "server" / "load_test.py"), "--rooms", "2", "--players", "2", "--seconds", "60",
                             "--processes", "2"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True,
                            # (a shell has whatever it starts with "&" ignore Ctrl+C, these tests and all that they start too)
                            preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
    try:
        workers, until = [], time.time() + 30
        while len(workers) < 2 and time.time() < until:
            time.sleep(0.2)
            workers = [int(p.name) for p in Path("/proc").glob("[0-9]*") if is_worker_of(p, main.pid)]
        assert len(workers) == 2
        time.sleep(2)  # (until they are at work)
        for pid in workers:
            os.kill(pid, signal.SIGINT)
        out = main.communicate(timeout=30)[0].decode()
        assert main.returncode == 130 and "Stopped" in out and "Traceback" not in out, out
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(main.pid, signal.SIGKILL)
        main.wait()


def is_worker_of(process, parent):
    try:
        return (int((process / "stat").read_text().rpartition(")")[2].split()[1]) == parent
                and b"spawn_main" in (process / "cmdline").read_bytes())
    except (OSError, ValueError, IndexError):
        return False


def test_what_it_says():
    r = load_test.Result(seconds=60, rooms=20, sent=100, due=300, lost=0, doors=40, heard=True, cpu=0.5, delays=[3, 4],
                         still=[0.0, 30.0, 60.0])
    for ms in range(100):
        r.came.add(ms / 10)
        r.late.add(1)
    said = load_test.told(r, 20, 4)
    assert "20 of 20 rooms" in said and "50 % of one processor core" in said and "28 such rooms" in said
    assert "within 5.0 ms" in said and "3 to 4 frames" in said and "30 ms in a minute, the worst one for 60 ms" in said
    assert "COULD NOT" not in said and "MORE THAN" not in said and "FAULTS" not in said
    r.lost = 30
    assert "MORE THAN IT CAN DO: try about 14 rooms" in load_test.told(r, 20, 4)
    r.errors, r.rooms = ["too_many_here"] * 12, 8
    assert "\"too_many_here\", 12 times" in load_test.told(r, 20, 4) and "--trust" in load_test.told(r, 20, 4)
    for _ in range(50):
        r.late.add(80)
    r.faults = 2
    assert "THIS PROGRAM ITSELF COULD NOT KEEP UP" in load_test.told(r, 20, 4) and "2 FAULTS" in load_test.told(r, 20, 4)


@pytest.mark.parametrize("wrong,code", [({}, 0), ({"rooms": 1}, 1), ({"faults": 1}, 1), ({"errors": ["gone"]}, 1)])
def test_what_it_ends_with(monkeypatch, capsys, wrong, code):
    """For a script. A relay that is started again in the middle of it lets go of everybody, and the rooms had been in a run."""
    result = load_test.Result(**dict(dict(seconds=60, rooms=2, sent=100, due=300, doors=40, heard=True, delays=[3], still=[0.0]), **wrong))
    monkeypatch.setattr(load_test, "measure", lambda *a: result)
    monkeypatch.setattr(load_test.sys, "argv", ["load_test.py", "--rooms", "2"])
    assert load_test.main() == code
    assert "2 rooms on a relay of its own" in capsys.readouterr().out


def test_times():
    times, more = load_test.Times(), load_test.Times()
    for ms in (1, 2, 3, 4):
        times.add(ms)
    more.add(5000)
    assert 2 <= times.share(0.5) <= 2.2 and times.most == 4
    times.join(more)
    assert times.count() == 5 and times.most == 5000 and times.share(1) == 2000.1


@pytest.mark.parametrize("error", ("too_many_here", "server_full", "slow_down"))
def test_each_refusal_has_its_advice(error):
    assert error in (ROOT / "server" / "server.py").read_text(encoding="utf-8")
    assert load_test.WHAT_TO_DO[error]
