"""The game gets to the relay by itself: one socket that sends and hears (Overlunky's UdpServer, dev133).

Until dev132 everything that was not on this PC went through a helper program, and with it Python was needed to play
at all. Here: no menu entry starts a program any more but HOST on this PC, only the relay is heard, nothing about
one datagram stops the rest, a connection that never came up says why, and a Playlunky without UdpServer
still gets there the old way. And whole rooms, with 64 KB for what comes in while a floor loads.

Run:  python -m pytest tests/test_own_socket.py -q
"""

from __future__ import annotations

import json

import lupa
import pytest

import test_python_detect as detect
import whole_game
from player_rooms import Bench
from whole_game import walk

RELAY = "129.213.14.228:26000"
PY = "C:\\Windows\\py.exe"

# Overlunky's class as far as this pack uses it, and a network around it
NETWORK = """
now = 0
function get_ms() return now end
ON = { GUIFRAME = 1, PRE_UPDATE = 2 }
callbacks = {}
function set_callback(fn, event) if event == ON.GUIFRAME then callbacks[#callbacks + 1] = fn end end
function tick(ms) now = now + (ms or 16); for _, fn in ipairs(callbacks) do fn() end end
names, looked, made, reads, old = { ["relay.example.org"] = "203.0.113.7" }, {}, {}, 0, {}
function udp_listen(host, port, fn) old.port, old.hear = port, fn; return {} end
function udp_send(host, port, data) old[#old + 1] = { to = host .. ":" .. port, text = data } end
UdpServer = { new = function(_, host, port)
    local s = { host = host, port = port, open = true, fault = 0, inbox = {}, sent = {} }
    if not host:match("^%d+%.%d+%.%d+%.%d+$") then
        looked[#looked + 1] = host
        s.host = names[host] or error("Host not found.")
    end
    if host == "0.0.0.0" then
        made[#made + 1] = s
        s.port = 50000 + #made
        if noPorts then s.open, s.fault = false, 10048 end
    end
    function s:address() return self.host .. ":" .. self.port end
    function s:is_open() return self.open end
    function s:last_error() return self.fault end
    function s:close() self.open = false end
    function s:send(data, to)
        if type(sendFails) == "string" then error(sendFails) end
        if sendFails or not self.open then self.fault = sendFails or 0; return -1 end
        self.sent[#self.sent + 1] = { to = to, text = data }
        return #data
    end
    function s:read(fn)
        reads = reads + 1
        local came = broken or table.remove(self.inbox, 1) or 10035
        if type(came) == "number" then self.fault = came; return -1 end
        fn(came[1], came[2])
        return #came[1]
    end
    return s
end }
"""


@pytest.fixture
def game(tmp_path, monkeypatch):
    """Without Python, unless a test says otherwise."""
    monkeypatch.chdir(tmp_path)
    helpers = tmp_path / "Mods" / "Packs" / "fyi.modded-online" / "server"
    helpers.mkdir(parents=True)
    for script in ("client_bridge.py", "server.py", "fake_player.py"):
        (helpers / script).write_text("# stand-in\n", encoding="utf-8")

    def boot(before="", python=False):
        rt = lupa.LuaRuntime(unpack_returned_tuples=True)
        rt.execute(detect.ENV + NETWORK + before)
        for name in ("json", "netCore"):
            rt.execute((detect.PACK / "src" / f"{name}.lua").read_text(encoding="utf-8"))
        rt.execute(detect.MACHINE + "\nlocal popen = io.popen; opened = 0"
                                    "\nio.popen = function(c) opened = opened + 1; return popen(c) end")
        rt.eval("function(k, v) envVars[k] = v end")("WINDIR", "C:\\Windows")
        if python:
            rt.eval("function(p) files[p] = true end")(PY)
        return rt
    return boot


def sent(rt, by="made[#made].sent"):
    if rt.eval("#made") == 0 and by.startswith("made"):
        return []
    return [(m["to"], json.loads(m["text"])) for m in rt.eval(by).values() if not isinstance(m, int) and hasattr(m, "keys")]


def said_to(rt, *packets, by=RELAY):
    """These arrive, and a frame goes by."""
    for p in packets:
        came = p if isinstance(p, int) else rt.table(json.dumps(p) if isinstance(p, dict) else p, by)
        rt.eval("function(p) table.insert(made[#made].inbox, p) end")(came)
    rt.eval("tick")()


def joined(rt, **more):
    return {"t": "joined", "room": "ABCD", "slot": 1, "srv": rt.eval("Network.OLDEST_RELAY"), "base": 0,
            "h": rt.eval("Network.connectionId"), **more}


# ------------------------------------------------------------------ no program in between

HOME = 'Network.config.serverHost, Network.config.joinHost = "%s", "%s"; '
WAYS = [
    ("Network.hostOfficial()", "create", RELAY),
    ("Network.joinOfficial('abcd')", "join", RELAY),
    ("Network.matchmake()", "matchmake", RELAY),
    ("Network.matchmake('find')", "matchmake", RELAY),
    (HOME % ("127.0.0.1", " 203.0.113.9 ") + "Network.joinGame('abcd')", "join", "203.0.113.9:26000"),
    (HOME % ("127.0.0.1", "relay.example.org") + "Network.joinGame('abcd')", "join", "203.0.113.7:26000"),
    (HOME % ("127.0.0.1", "127.0.0.1") + "Network.joinGame('abcd')", "join", "127.0.0.1:26000"),
    (HOME % ("192.168.0.20", "") + "Network.joinGame('abcd')", "join", "192.168.0.20:26000"),
    (HOME % ("relay.example.org", "") + "Network.config.serverPort = 26123; Network.hostGame()", "create",
     "203.0.113.7:26123"),
    # with its port, as everybody writes it. JOIN has no field for the port
    (HOME % ("127.0.0.1", "203.0.113.9:26100") + "Network.joinGame('abcd')", "join", "203.0.113.9:26100"),
    (HOME % ("127.0.0.1", " relay.example.org : 26100 ") + "Network.joinGame('abcd')", "join", "203.0.113.7:26100"),
    (HOME % ("192.168.0.20:26100", "") + "Network.config.serverPort = 26123; Network.hostGame()", "create",
     "192.168.0.20:26100"),
    (HOME % ("192.168.0.20:26100", "") + "Network.joinGame('abcd')", "join", "192.168.0.20:26100"),
    # ...with a full stop, which the menu makes out of the colon of many keyboards
    (HOME % ("127.0.0.1", "203.0.113.9.26100") + "Network.joinGame('abcd')", "join", "203.0.113.9:26100"),
    (HOME % ("127.0.0.1", "relay.example.org.26100") + "Network.joinGame('abcd')", "join", "203.0.113.7:26100"),
    (HOME % ("127.0.0.1", "relay.example.org.") + "names['relay.example.org.'] = '203.0.113.7'; Network.joinGame('abcd')", "join",
     "203.0.113.7:26000"),
    # ...or something after it that is no port
    (HOME % ("127.0.0.1", "203.0.113.9:0") + "Network.joinGame('abcd')", "join", "203.0.113.9:26000"),
    (HOME % ("127.0.0.1", "203.0.113.9:99999999999999999999") + "Network.joinGame('abcd')", "join",
     "203.0.113.9:26000"),
]


@pytest.mark.parametrize("menu, kind, to", WAYS)
def test_nothing_is_started_to_get_out(game, menu, kind, to):
    rt = game()
    rt.execute(menu)
    [(at, hello)] = sent(rt)
    assert (at, hello["t"], hello["port"]) == (to, kind, 0), "0: answer to where it came from"
    assert hello.get("room") == ("ABCD" if kind == "join" else None)
    assert detect.ran(rt) == [] and rt.eval("opened") == 0, "a program was started, or Python looked for"
    assert rt.eval("#old") == 0 and rt.eval("old.port") is None, "the old way was used as well"
    said_to(rt, joined(rt), by=to)
    assert rt.eval("Network.phase") == "lobby" and rt.eval("Network.room") == "ABCD"


def test_a_server_on_this_pc_is_started_and_then_it_is_the_same(game):
    rt = game(python=True)
    rt.execute(HOME % (" ", "") + "Network.hostGame()")
    started = [c for c in detect.ran(rt) if c.startswith("start ")]
    assert len(started) == 1 and "server.py" in started[0]
    [(at, hello)] = sent(rt)
    assert (at, hello["t"], hello["port"]) == ("127.0.0.1:26000", "create", 0)
    said_to(rt, 10054, 10054)  # (nobody listens there until it is up)
    for _ in range(3):
        rt.eval("tick")(1000)
    said_to(rt, joined(rt), by="127.0.0.1:26000")
    assert rt.eval("Network.phase") == "lobby"


@pytest.mark.parametrize("ip, field, port", [("127.0.0.1", 26000, 26000), ("", 26123, 26123),
                                             ("localhost:26100", 26123, 26100)])
def test_the_server_on_this_pc_listens_where_we_look_for_it(game, ip, field, port):
    """It was always started on 26000, whatever stood under SERVER PORT."""
    rt = game("names.localhost = '127.0.0.1'", python=True)
    rt.execute(HOME % (ip, "") + "Network.config.serverPort = %d; Network.hostGame()" % field)
    [started] = [c for c in detect.ran(rt) if c.startswith("start ")]
    assert started.endswith("--port %d" % port), started
    assert sent(rt)[0][0] == "127.0.0.1:%d" % port


def test_without_python_only_that_is_not_possible(game):
    rt = game()
    rt.execute(HOME % ("127.0.0.1", "") + "Network.hostGame()")
    assert "Python" in rt.eval("Network.lastError") and rt.eval("#made") == 0
    said = " ".join(detect.said(rt))
    assert "Python is not installed" in said and "official server work without it" in said
    rt.execute("Network.hostOfficial()")
    assert rt.eval("Network.lastError") is None and sent(rt)[0][0] == RELAY


# ------------------------------------------------------------------ the old way

NO_SOCKETS = ["UdpServer = nil", "UdpServer = {}"]  # before 0.17, and 0.17: a name, and no way to make one


@pytest.mark.parametrize("playlunky", NO_SOCKETS)
def test_an_older_playlunky_gets_there_through_the_bridge(game, playlunky):
    rt = game(playlunky, python=True)
    rt.execute("Network.joinOfficial('ABCD')")
    assert [c for c in detect.ran(rt) if c.startswith("start ") and "client_bridge.py" in c and "129.213.14.228" in c]
    [(at, hello)] = sent(rt, "old")
    assert (at, hello["port"]) == ("127.0.0.1:26011", 0) and rt.eval("old.port") == 26010
    rt.eval("old.hear")(json.dumps(joined(rt)))
    rt.eval("tick")()
    assert rt.eval("Network.phase") == "lobby"


@pytest.mark.parametrize("playlunky", NO_SOCKETS)
def test_without_python_either_it_is_playlunky_that_is_too_old(game, playlunky):
    """It opened the download page of Python, which nobody needs any more."""
    rt = game(playlunky)
    rt.execute("Network.joinOfficial('ABCD')")
    assert rt.eval("Network.lastError") == "This Playlunky is too old to play online. Get 0.18.0 or newer"
    assert detect.ran(rt) == [] and detect.toasts(rt) == [] and rt.eval("#old") == 0
    assert rt.eval("Network.phase") == "idle"


def test_a_way_back_without_a_new_build(game):
    rt = game(python=True)
    rt.execute("Network.config.useBridge = true; Network.joinOfficial('ABCD')")
    assert any("client_bridge.py" in c for c in detect.ran(rt)) and rt.eval("#made") == 0
    assert sent(rt, "old")[0][0] == "127.0.0.1:26011"
    rt = game(python=True)  # a relay on this PC never needed it
    rt.execute(HOME % ("127.0.0.1", "") + "Network.config.useBridge = true; Network.joinGame('ABCD')")
    [(at, hello)] = sent(rt, "old")
    assert detect.ran(rt) == [] and (at, hello["port"]) == ("127.0.0.1:26000", 26010)


@pytest.mark.parametrize("saved, old_way", [({"useBridge": True}, True), ({"useBridge": False}, False),
                                            ({"relayMode": True}, False)])
def test_what_an_older_version_saved_does_not_take_the_old_way(game, tmp_path, saved, old_way):
    """`relayMode` stood in the file since dev86. Whoever had it on needs no Python for it now."""
    (tmp_path / "Mods/Packs/fyi.modded-online/config.json").write_text(json.dumps(saved), encoding="utf-8")
    rt = game(python=True)
    rt.execute("Network.joinOfficial('ABCD')")
    assert any("client_bridge.py" in c for c in detect.ran(rt)) == old_way == (rt.eval("#made") == 0)


@pytest.mark.parametrize("address", ["2001:db8::7", "::1", "2001:db8:0:0:0:0:0:26000"])
def test_an_address_our_socket_cannot_reach(game, address):
    rt = game(python=True)
    rt.execute(HOME % ("127.0.0.1", address) + "Network.joinGame('ABCD')")
    at_home = address == "::1"
    assert at_home or any('client_bridge.py" "%s" 26000' % address in c for c in detect.ran(rt)), detect.ran(rt)
    assert rt.eval("#made") == 0


def test_what_comes_the_old_way_is_nothing_once_we_have_a_socket(game):
    """The listener stays for as long as the game runs, and hears anybody."""
    rt = game(python=True)
    rt.execute(HOME % ("127.0.0.1", "2001:db8::7") + "Network.joinGame('ABCD'); Network.leave(); Network.joinOfficial('ABCD')")
    rt.eval("old.hear")(json.dumps(joined(rt)))
    rt.eval("tick")()
    assert rt.eval("Network.phase") == "connecting"
    said_to(rt, joined(rt))
    assert rt.eval("Network.phase") == "lobby"


@pytest.mark.parametrize("playlunky, by", [("", "made[1].sent"), ("UdpServer = nil", "old")])
@pytest.mark.parametrize("host", ["127.0.0.1", "192.168.0.20"])
def test_the_simulation_server_starts_nothing(game, playlunky, by, host):
    rt = game(playlunky, python=True)
    rt.execute(HOME % (host, "") + "Network.serverMode = {}; Network.serveRoom()")
    [(at, hello)] = sent(rt, by)
    assert (at, hello["sim"], hello["port"]) == (host + ":26000", 1, 0 if by != "old" else 26010)
    assert detect.ran(rt) == [] and rt.eval("opened") == 0


# ------------------------------------------------------------------ names


def test_a_name_that_nobody_knows(game):
    rt = game()
    rt.execute(HOME % ("127.0.0.1", "relay.exmaple.org") + "Network.joinGame('ABCD')")
    assert rt.eval("Network.lastError") == "Found no server called relay.exmaple.org. Are you online?"
    assert rt.eval("Network.phase") == "idle" and rt.eval("#made") == 0 and detect.ran(rt) == []


def test_a_name_that_has_an_ipv6_address_only(game):
    """Our socket asks for the other kind. The bridge takes both, as it did when everybody went through it."""
    rt = game(python=True)
    rt.execute(HOME % ("127.0.0.1", "six.example.org:26100") + "Network.joinGame('ABCD')")
    assert any('client_bridge.py" "six.example.org" 26100' in c for c in detect.ran(rt)), detect.ran(rt)
    assert sent(rt, "old")[0][0] == "127.0.0.1:26011" and rt.eval("#made") == 0
    rt.eval("old.hear")(json.dumps(joined(rt)))
    rt.eval("tick")()
    assert rt.eval("Network.phase") == "lobby"


def test_the_simulation_server_and_a_name_without_an_address(game):
    """Nobody sits there. It tries again by itself, and starts nothing for that."""
    rt = game(python=True)
    rt.execute(HOME % ("relay.exmaple.org", "") + "Network.serverMode = {}; Network.serveRoom()")
    assert rt.eval("Network.lastError") == "Found no server called relay.exmaple.org. Are you online?"
    assert detect.ran(rt) == [] and rt.eval("opened") == 0 and rt.eval("#made") == 0 and rt.eval("#old") == 0


def test_a_wrong_name_is_no_long_wait_with_python_either(game, tmp_path):
    rt = game(python=True)
    rt.execute(HOME % ("127.0.0.1", "relay.exmaple.org") + "Network.joinGame('ABCD')")
    rt.eval("tick")(1100)
    assert rt.eval("Network.phase") == "connecting"
    (tmp_path / "Mods/Packs/fyi.modded-online/server/client_bridge.log").write_text(
        "no address for relay.exmaple.org: [Errno 11001] getaddrinfo failed\n", encoding="utf-8")
    rt.eval("tick")(1100)
    assert rt.eval("Network.lastError") == "Found no server called relay.exmaple.org. Are you online?"
    assert rt.eval("Network.phase") == "idle"
    rt.execute("Network.joinOfficial('ABCD')")  # and nothing of it is left for the next one
    rt.eval("tick")(1100)
    assert rt.eval("Network.phase") == "connecting" and rt.eval("Network.lastError") is None
    assert {to for to, _ in sent(rt)} == {RELAY}


@pytest.mark.parametrize("old", ["UdpServer = nil", "Network.config.useBridge = true"])
@pytest.mark.parametrize("then", ["Network.hostGame()", "Network.config.joinHost = '127.0.0.1'; Network.joinGame('ABCD')"])
def test_a_wrong_name_is_over_with_the_next_thing_they_do(game, tmp_path, old, then):
    """Until the review of dev133 the bridge's last words were still read when nobody went through it any more, and
    whatever was tried next on this PC was over after a second."""
    socketless = old.startswith("UdpServer")
    rt = game(old if socketless else "", python=True)
    rt.execute(("" if socketless else old + "; ") + HOME % ("127.0.0.1", "relay.exmaple.org") + "Network.joinGame('ABCD')")
    (tmp_path / "Mods/Packs/fyi.modded-online/server/client_bridge.log").write_text(
        "no address for relay.exmaple.org: [Errno 11001] getaddrinfo failed\n", encoding="utf-8")
    rt.eval("tick")(1100)
    assert rt.eval("Network.phase") == "idle"
    assert rt.eval("Network.lastError") == "Found no server called relay.exmaple.org. Are you online?"
    rt.execute(then)
    for _ in range(3):  # a server that has just been started takes its time
        rt.eval("tick")(1100)
        assert rt.eval("Network.phase") == "connecting", rt.eval("Network.lastError")
    rt.eval("old.hear")(json.dumps(joined(rt)))
    rt.eval("tick")()
    assert rt.eval("Network.phase") == "lobby"


@pytest.mark.parametrize("old", ["UdpServer = nil", "Network.config.useBridge = true"])
def test_a_wrong_name_is_over_with_the_next_name(game, tmp_path, old):
    """Windows deletes no file that somebody has open, and a bridge that nobody needs any more runs on for a minute. So the line of the
    one after it is still there while the third one starts."""
    socketless = old.startswith("UdpServer")
    rt = game(old if socketless else "", python=True)
    rt.execute(("" if socketless else old + "; ") + HOME % ("127.0.0.1", "relay.exmaple.org") + """
        local real = os.remove
        os.remove = function(path)
            if tostring(path):find("client_bridge.log", 1, true) then return nil, "Permission denied", 13 end
            return real(path)
        end
        Network.joinGame('ABCD')""")
    (tmp_path / "Mods/Packs/fyi.modded-online/server/client_bridge.log").write_text(
        "no address for relay.exmaple.org: [Errno 11001] getaddrinfo failed\n", encoding="utf-8")
    rt.eval("tick")(1100)
    assert rt.eval("Network.lastError") == "Found no server called relay.exmaple.org. Are you online?"
    rt.execute("Network.config.joinHost = 'relay.example.org'; Network.joinGame('ABCD')")
    for _ in range(3):
        rt.eval("tick")(1100)
        assert rt.eval("Network.phase") == "connecting", rt.eval("Network.lastError")


def test_nobody_answers_on_this_pc_after_the_bridge(game, tmp_path):
    """And why it did not work is not what the bridge said the last time."""
    rt = game("UdpServer = nil", python=True)
    rt.execute(HOME % ("127.0.0.1", "192.0.2.7") + "Network.joinGame('ABCD')")
    log = tmp_path / "Mods/Packs/fyi.modded-online/server/client_bridge.log"
    log.write_text("bridge up: ...\nthe game reached the bridge; waiting for the server at ...\n", encoding="utf-8")
    while rt.eval("Network.phase") == "connecting":
        rt.eval("tick")(1000)
    assert rt.eval("Network.lastError") == "Could not reach the server: the server did not answer"
    rt.execute("Network.hostGame()")
    while rt.eval("Network.phase") == "connecting":
        rt.eval("tick")(1000)
    assert rt.eval("Network.lastError") == "Could not reach the server"


def test_a_name_is_looked_up_once_a_session(game):
    """It holds the frame. And on the way back into a room there may be no line to ask on."""
    rt = game()
    rt.execute(HOME % ("127.0.0.1", "relay.example.org") + "Network.joinGame('ABCD')")
    said_to(rt, joined(rt), by="203.0.113.7:26000")
    for _ in range(20):
        rt.eval("tick")(500)
        said_to(rt, {"t": "pong", "at": rt.eval("now")}, by="203.0.113.7:26000")
    assert list(rt.eval("looked").values()) == ["relay.example.org"]
    rt.execute("names = {}")
    while rt.eval("#made") == 1:  # until it has heard nothing for so long that it joins again
        rt.eval("tick")(1000)
        assert rt.eval("now") < 90000
    assert list(rt.eval("looked").values()) == ["relay.example.org"]
    assert sent(rt)[0][0] == "203.0.113.7:26000" and sent(rt)[0][1]["t"] == "join"
    assert rt.eval("made[1].open") is False
    rt.execute("Network.leave(); names = { ['relay.example.org'] = '203.0.113.8' }; Network.joinGame('ABCD')")
    assert sent(rt)[0][0] == "203.0.113.8:26000", "a new session asks again"


# ------------------------------------------------------------------ what is heard


@pytest.mark.parametrize("who", ["203.0.113.99:26000", "129.213.14.228:26001", "127.0.0.1:26000", ""])
def test_only_the_relay_is_heard(game, who):
    """Anybody could send the game something, as long as they knew the port."""
    rt = game()
    rt.execute("Network.joinOfficial('ABCD')")
    said_to(rt, joined(rt), by=who)
    assert rt.eval("Network.phase") == "connecting"
    said_to(rt, joined(rt))
    assert rt.eval("Network.phase") == "lobby"


def test_what_goes_wrong_with_one_datagram_does_not_keep_the_next(game):
    """10054: something we sent met a closed port. 10040: too long. And one with nothing in it."""
    rt = game()
    rt.execute("Network.joinOfficial('ABCD')")
    said_to(rt, 10054, 10040, "", 10054, "{", joined(rt))
    assert rt.eval("Network.phase") == "lobby", "all of it in the same frame"


def test_a_socket_that_is_broken_does_not_hold_the_frame(game):
    rt = game()
    rt.execute("Network.joinOfficial('ABCD'); reads, broken = 0, 10038")
    rt.eval("tick")()
    assert rt.eval("reads") <= 100


def test_a_flood_does_not_hold_the_frame_for_ever(game):
    rt = game()
    rt.execute("Network.joinOfficial('ABCD'); reads, broken = 0, { '{}', '203.0.113.99:1' }")
    rt.eval("tick")()
    assert rt.eval("reads") <= 4096


def test_nothing_is_read_before_the_first_connection(game):
    rt = game()
    rt.eval("tick")()
    assert rt.eval("reads") == 0 and rt.eval("#made") == 0


# ------------------------------------------------------------------ each connection its own


def test_the_next_connection_has_another_one(game):
    rt = game()
    rt.execute("Network.joinOfficial('ABCD')")
    said_to(rt, joined(rt))
    rt.execute("Network.leave()")
    first = rt.eval("made[1]")
    assert [m["t"] for _, m in sent(rt)][-3:] == ["leave"] * 3 and first["open"], "closed with its last words in it"
    said_to(rt, {"t": "gone", "h": rt.eval("Network.connectionId"), "room": "ABCD"})
    assert rt.eval("Network.phase") == "idle"
    rt.execute("Network.hostOfficial()")
    assert first["open"] is False and rt.eval("#made") == 2
    assert [m["t"] for _, m in sent(rt)] == ["create"]


def test_out_of_a_room_nothing_is_said_to_anybody(game):
    """It went to the server under HOST, which had nothing to do with it."""
    rt = game()
    rt.execute("Network.setReady(true); Network.requestStart()")
    assert rt.eval("#made") == 0 and rt.eval("#old") == 0


@pytest.mark.parametrize("kind, ask", [("start", "Network.requestStart()"), ("restart", "Network.requestRestart('1', 'level')")])
def test_whoever_asks_for_a_run_says_which_lobby_they_have_heard_last(game, kind, ask):
    """If somebody has come since, the relay starts nothing (tests/test_house.py)."""
    rt = game()
    rt.execute("Network.joinOfficial('ABCD')")
    said_to(rt, joined(rt))
    rt.execute(ask)
    said_to(rt, {"t": "lobby", "room": "ABCD", "n": 7, "players": [{"slot": 1, "name": "one", "n": 1}]})
    rt.execute(ask)
    assert [m["ln"] for _, m in sent(rt) if m["t"] == kind] == [0, 7]


# ------------------------------------------------------------------ why it did not come up


@pytest.mark.parametrize("fault, why", [
    (10054, ": no server runs there"),
    (10051, ": no way to it from this PC. Are you online?"),
    (10065, ": no way to it from this PC. Are you online?"),
    (10013, ": a firewall does not let the game out"),
    (10099, ""),
    (None, ""),
])
@pytest.mark.parametrize("where", ["send", "read"])
def test_the_player_reads_why(game, tmp_path, fault, why, where):
    rt = game()
    if fault is not None and where == "send":
        rt.execute(f"sendFails = {fault}")
    rt.execute("Network.joinOfficial('ABCD')")
    if fault is not None and where == "read":
        said_to(rt, fault)
    for _ in range(13):
        rt.eval("tick")(1000)
    assert rt.eval("Network.phase") == "idle"
    text = rt.eval("Network.lastError")
    assert text == "Could not reach the server" + why and len(text) <= 90
    log = (tmp_path / "modded_online_connect.log").read_text(encoding="utf-8")
    assert f"to 129.213.14.228:26000 by a socket of our own, 0.0.0.0:50001 -> {RELAY}" in log
    assert f"nothing from {RELAY} in 12 s, error of the socket: {fault or 'none'}" in log


def test_no_port_to_be_had(game):
    rt = game("noPorts = true")
    rt.execute("Network.joinOfficial('ABCD')")
    assert rt.eval("Network.lastError") == "Could not open a UDP port" and rt.eval("Network.phase") == "error"
    assert any("10048" in s for s in detect.said(rt))
    rt.execute("noPorts = false; Network.joinOfficial('ABCD')")
    said_to(rt, joined(rt))
    assert rt.eval("Network.phase") == "lobby"


def test_an_error_out_of_the_engine_costs_one_datagram(game):
    rt = game()
    rt.execute("Network.joinOfficial('ABCD'); sendFails = 'socket gone'")
    rt.eval("tick")(1100)
    rt.execute("sendFails = nil")
    rt.eval("tick")(1100)
    said_to(rt, joined(rt))
    assert rt.eval("Network.phase") == "lobby"
    assert [m["t"] for _, m in sent(rt)].count("join") == 2


# ------------------------------------------------------------------ whole rooms


def plays_on(room, screens):
    for s in screens:
        room.floor(s, 90)
    assert room.same()
    room.check()


def test_a_room_with_both_kinds(monkeypatch):
    room = Bench(monkeypatch, server=False, players=3, old_wire=[2])
    room.play = walk
    room.start()
    assert room.players[1]["UdpServer"] is None and room.players[0]["UdpServer"] is not None
    plays_on(room, (1, 3, 5))


def test_the_old_way_in_a_whole_room(monkeypatch):
    room = Bench(monkeypatch, server=False, players=2, old_wire=True)
    room.play = walk
    room.start()
    plays_on(room, (1, 3, 5))


@pytest.mark.parametrize("seconds", [5, 25])
def test_a_slow_machine_and_what_does_not_fit_while_it_loads(monkeypatch, seconds):
    """Player 4 takes that long for every floor. The others stand there and say again what they have said."""
    room = Bench(monkeypatch, server=False, players=4)
    room.play = walk
    slow = room.players[3]
    slow.rt.execute(f"loadMs = {seconds * 1000}")
    for p in room.players:
        p.rt.execute("Network.setReady(true, 194)")
    room.run(0.2)
    room.players[0].rt.execute("Network.requestStart(nil)")
    plays_on(room, (1, 3, 5))
    assert all(g["Network.isInRun()"] for g in room.alive) and not room.said("timed out")
    print(seconds, "s a load,", slow["lostHere"], "datagrams lost")


def test_somebody_who_takes_long_to_come_in(monkeypatch):
    """The others play on for as long as that takes. What they pressed does not fit, and is asked for."""
    monkeypatch.setattr(whole_game, "SLOW", 1500)  # else they are through that floor before, and do not wait for so long
    room = Bench(monkeypatch, server=False, players=3)
    room.play = walk
    room.start()
    room.floor(1)
    new = room.newcomer(load_ms=0)
    new.rt.execute("loadMs = 20000")
    room.until(lambda: new["Network.isInRun()"], 60)
    room.until(lambda: new["state.screen"] == 12 and new.at[1] > 0, 60)
    new.rt.execute("loadMs = 0")
    assert new["lostHere"] > 0, "it all fitted: this shows nothing"
    room.until(lambda: room.same() and new.at[1] > 300, 60)
    assert new.at[0] == 3 and not room.said("could not come in")
    room.check()
