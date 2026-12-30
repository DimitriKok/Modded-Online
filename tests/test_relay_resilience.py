"""The relay outlives a client that dies on its own machine (1.0.18).

Room XWKS: the simulation server's game stopped on a floor load, and six seconds later
both players heard nothing more from the relay -- not an event, not a pong -- though
the room was built to go on without its server. The relay runs on the server's box,
and on Windows a send to a port on the same machine that has just closed comes back
to the relay's own socket as a ConnectionResetError on its next receive. asyncio's
default Windows loop (the proactor) stopped receiving for good on that error until a
recent Python fixed it. On Windows the relay now runs on a selector loop, which
reports the error and goes on receiving; a room whose upkeep throws no longer takes
the process down with it; and the relay keeps its own log file.

Run:  python -m pytest tests/test_relay_resilience.py -q
"""

from __future__ import annotations

import asyncio
import json
import logging
import pathlib
import socket
import sys

SERVER_DIR = pathlib.Path(__file__).resolve().parent.parent / "server"
sys.path.insert(0, str(SERVER_DIR))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import server as srv  # noqa: E402
import test_sim_server as sim  # noqa: E402


# ------------------------------------------------------------------ the loop


def test_on_windows_the_relay_runs_on_a_selector_loop(monkeypatch):
    monkeypatch.setattr(srv.sys, "platform", "win32")
    assert srv.relay_loop_factory() is asyncio.SelectorEventLoop


def test_elsewhere_it_keeps_asyncios_default(monkeypatch):
    monkeypatch.setattr(srv.sys, "platform", "linux")
    assert srv.relay_loop_factory() is None


class _ResetOnce:
    """A socket whose next receive fails as Windows reports a closed local port."""

    def __init__(self, sock):
        self._sock = sock
        self.resets = 1

    def recvfrom(self, *args):
        if self.resets > 0:
            self.resets -= 1
            raise ConnectionResetError(10054, "An existing connection was forcibly closed")
        return self._sock.recvfrom(*args)

    def __getattr__(self, name):
        return getattr(self._sock, name)


def test_on_a_selector_loop_a_reset_does_not_stop_the_relay_receiving():
    """What the selector loop is chosen for: the relay answers after the error."""

    async def scenario():
        loop = asyncio.get_running_loop()
        relay = srv.ModdedOnlineServer(dedicated=True)
        transport, _ = await loop.create_datagram_endpoint(
            lambda: relay, local_addr=("127.0.0.1", 0))
        port = transport.get_extra_info("sockname")[1]
        reset = _ResetOnce(transport._sock)
        transport._sock = reset  # the next receive fails once
        client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        client.bind(("127.0.0.1", 0))
        client.setblocking(False)
        hello = {"t": "create", "cid": "c1", "name": "c1", "port": client.getsockname()[1],
                 "mod": "m", "modv": "v"}
        try:
            client.sendto(json.dumps(hello).encode(), ("127.0.0.1", port))  # meets the reset
            await asyncio.sleep(0.2)
            client.sendto(json.dumps(hello).encode(), ("127.0.0.1", port))  # a resend
            for _ in range(40):
                await asyncio.sleep(0.05)
                try:
                    data, _ = client.recvfrom(65536)
                except BlockingIOError:
                    continue
                assert reset.resets == 0, "the receive never failed: the test proves nothing"
                return json.loads(data.decode())
            return None
        finally:
            client.close()
            transport.close()

    loop = asyncio.SelectorEventLoop()
    try:
        reply = loop.run_until_complete(scenario())
    finally:
        loop.close()
    assert reply is not None and reply.get("t") == "joined", reply


# ------------------------------------------------------------------ the tick


def test_a_room_whose_upkeep_throws_does_not_end_the_relay(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(srv, "now", lambda: clock[0])
    server = sim.Recorder()
    broken = sim.sim_room(server, players=1, code="BRKN")
    fine = sim.sim_room(server, players=2, code="FINE")
    sim.start(server, fine)
    real_upkeep = server.sim_upkeep

    def upkeep(room):
        if room is broken:
            raise RuntimeError("a bug in one room's upkeep")
        real_upkeep(room)

    server.sim_upkeep = upkeep

    async def scenario():
        task = asyncio.create_task(server.tick())
        for _ in range(6):  # the other room's player 2 goes quiet mid-run
            clock[0] += srv.RUN_TIMEOUT_S / 4
            for cid in ("p1",):
                sim.send_from(server, fine, cid, {"t": "ping", "ping": 0, "at": 0})
            await asyncio.sleep(srv.TICK_INTERVAL_S * 2)
        alive = not task.done()
        server.shutdown = True
        await asyncio.wait_for(task, 2)
        return alive

    assert asyncio.run(scenario()), "tick() ended on the broken room"
    assert "p2" not in fine.clients, "the other room's upkeep stopped too"
    assert "p1" in fine.clients


# ------------------------------------------------------------------ the log


def test_the_relay_keeps_a_log_file_of_its_own(tmp_path):
    handler = srv.relay_log_handler(str(tmp_path))
    assert handler is not None
    assert handler.maxBytes == srv.RELAY_LOG_BYTES and handler.backupCount == srv.RELAY_LOG_KEEP
    logger = logging.getLogger("modded-online.test-relay-log")
    logger.propagate = False
    logger.addHandler(handler)
    try:
        logger.warning("room XWKS: sim (slot 5) timed out")
    finally:
        logger.removeHandler(handler)
        handler.close()
    text = (tmp_path / srv.RELAY_LOG).read_text(encoding="utf-8")
    assert "WARNING room XWKS: sim (slot 5) timed out" in text


def test_a_relay_that_cannot_write_its_log_runs_without_one(tmp_path):
    assert srv.relay_log_handler(str(tmp_path / "no" / "such" / "folder")) is None
