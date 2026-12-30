"""Which relay a game plays on, what it does with the answers of one, and what it says of itself.

The relay is another program, often on somebody else's machine: the official one, a friend's, or one that was left
running from an older pack. Too old a one is refused with both numbers, in words a player can act on. One that is newer is
none of the player's business. And whatever it sends is not trusted with more than it needs: a room's code ends up in
a command line when the test players are on.

Run:  python -m pytest tests/test_which_relay.py -q
"""

from __future__ import annotations

import json

import pytest

import test_mod_signature as signature
import test_restart_inputs as bench
import test_sim_server as relay
from test_restart_inputs import client, joined, pump, start  # noqa: F401 (client is a fixture)

OURS = relay.srv.SERVER_VERSION


def notices(rt):
    return [rt.eval("notices[%d]" % i) for i in range(1, rt.eval("#notices") + 1)]


def sent(rt, kind):
    return [i for i in range(1, rt.eval("#sent") + 1) if rt.eval("sent[%d].t" % i) == kind]


def answer(rt, err, **more):
    return dict(t="error", err=err, h=rt.eval("Network.connectionId"), **more)


# ------------------------------------------------------------------ which relay


def older(version, by=1):
    major, minor, patch = map(int, version.split("."))
    return "%d.%d.%d" % (major, minor, patch - by)


@pytest.mark.parametrize("version", ["1.0.18", "1.0.34", "0.9.99", None, "", "newest", "1.0", 1.0])
def test_a_relay_that_is_too_old_is_refused_with_both_numbers(client, version):
    pump(client, joined(version), start(1, epoch=1))
    assert client.eval("starts") == 0 and not client.eval("Network.isActive()")
    text = client.eval("Network.lastError")
    assert OURS in text and "server" in text.lower()
    if version in ("1.0.18", "1.0.34", "0.9.99"):
        assert version in text
    assert len(text) <= 90, "one line of the menu"
    assert client.eval("Network.lastErrorCode") == "old_server"
    assert client.eval("sent[#sent].t") == "leave", "it did not stay in the room"
    client.execute("connect()")
    pump(client, joined(), start(1, epoch=1))
    assert client.eval("starts") == 1 and client.eval("Network.isInRun()")


def test_the_oldest_relay_we_play_on_is_no_newer_than_our_own():
    def number(version):
        return tuple(map(int, version.split(".")))
    import re
    text = (bench.game.PACK / "src/netCore.lua").read_text(encoding="utf-8")
    oldest = re.search(r'module\.OLDEST_RELAY = "([0-9.]+)"', text).group(1)
    assert number("1.0.35") <= number(oldest) <= number(OURS), "1.0.35: `ended`, `gone` and the connection's number"


@pytest.mark.parametrize("version", ["1.0.%d" % (int(OURS.split(".")[2]) + 1), "1.1.0", "2.0.0"])
def test_a_newer_relay_is_none_of_the_players_business(client, version):
    """The official server is updated on its own. Every player had read "tested with" on every start after that."""
    pump(client, joined(version), start(1, epoch=1))
    assert client.eval("starts") == 1
    assert not [n for n in notices(client) if "erver" in n], notices(client)


@pytest.mark.parametrize("version, takes", [("1.0.35", False), ("1.0.39", False), ("1.0.40", True), (OURS, True), ("1.1.0", True), ("2.0.0", True)])
def test_only_a_relay_that_takes_the_runs_time_is_told_it(client, version, takes):
    """One before 1.0.40 refuses a door with something in it that it does not know. (dev139)"""
    pump(client, joined(version), start(1, epoch=1))
    assert client.eval("starts") == 1 and client.eval("Network.takesRunTime()") is takes


def test_our_own_relay_is_nothing_to_speak_of(client):
    pump(client, joined(OURS), start(1, epoch=1))
    assert client.eval("starts") == 1 and notices(client) == []


def test_one_that_is_older_and_will_do_is_said_once(client):
    if older(OURS) < client.eval("Network.OLDEST_RELAY"):
        pytest.skip("there is no such relay")
    pump(client, joined(older(OURS)), start(1, epoch=1))
    assert client.eval("starts") == 1
    said = [n for n in notices(client) if older(OURS) in n and OURS in n]
    assert len(said) == 1
    client.execute("Network.leave(); connect()")
    pump(client, joined(older(OURS)))
    assert [n for n in notices(client) if older(OURS) in n] == said


# ------------------------------------------------------------------ what it says


@pytest.mark.parametrize("err,word", [
    ("server_full", "full"), ("too_many_here", "network"), ("slow_down", "wait"), ("old_game", "update"),
    ("no_such_room", "code"), ("room_full", "full"),
])
def test_every_refusal_is_in_words(client, err, word):
    pump(client, answer(client, err))
    text = client.eval("Network.lastError")
    assert word in text.lower() and "_" not in text and len(text) <= 90, text
    assert client.eval("Network.lastErrorCode") == err
    assert client.eval("Network.phase") == "idle"


def test_every_refusal_of_the_relay_is_known_to_the_client():
    """One that is not is shown as it is written on the wire."""
    import re
    server = (bench.game.PACK / "server/server.py").read_text(encoding="utf-8")
    lua = "".join((bench.game.PACK / "src" / name).read_text(encoding="utf-8")
                  for name in ("netCore.lua", "menuUI.lua", "eventSync.lua"))
    codes = set(re.findall(r'self\.refuse\(msg, addr, "(\w+)"', server)) | set(re.findall(r'"err": "(\w+)"', server))
    codes |= set(re.findall(r'return "(server_full|too_many_here)"', server))
    codes |= set(re.findall(r'"(no_started_game|no_unstarted_game)"', server))
    assert len(codes) >= 14, codes
    assert not {c for c in codes if '"%s"' % c not in lua}


def test_a_refusal_we_do_not_know_yet_is_shown_as_it_is(client):
    pump(client, answer(client, "something_new"))
    assert client.eval("Network.lastError") == "something_new"


# -------------------------------------------------------- what it is trusted with


ODD_CODES = ['AB" & calc & "', "A B", "", "AB/..", "TEST\n", 7, None, {"a": 1}, "A" * 40]


@pytest.mark.parametrize("room", ODD_CODES)
def test_a_room_has_a_code_of_letters_or_it_is_none(client, room):
    """It goes into a command line for the test players, and into a file on the simulation server."""
    client.execute("""
        commands = {}
        os.execute = function(c) commands[#commands + 1] = c end
        Network.requirePython = function() return "py" end
        Network.config.testPlayer = 2
        Network.leave()
        Network.config.joinHost = "127.0.0.1"
        Network.joinGame("test")
    """)
    pump(client, dict(joined(), room=room))
    assert client.eval("#commands") == 0 and client.eval("Network.phase") == "connecting"
    pump(client, joined())
    ran = [client.eval("commands[%d]" % i) for i in range(1, client.eval("#commands") + 1)]
    assert client.eval("Network.phase") == "lobby"
    assert len([c for c in ran if '"TEST"' in c]) == 2


@pytest.mark.parametrize("given_out,started", [(False, 2), (True, 0)])
def test_a_released_build_brings_nobody_along(client, given_out, started):
    """The setting is kept in config.json, from a test build that was in this folder before."""
    client.execute("""
        released = %s
        commands = {}
        os.execute = function(c) commands[#commands + 1] = c end
        Network.requirePython = function() return "py" end
        Network.config.testPlayer = 2
        Network.leave()
        Network.config.joinHost = "127.0.0.1"
        Network.joinGame("test")
    """ % str(given_out).lower())
    pump(client, joined())
    client.execute("Network.launchTestPlayer()")
    ran = [client.eval("commands[%d]" % i) for i in range(1, client.eval("#commands") + 1)]
    assert client.eval("Network.phase") == "lobby" and len([c for c in ran if '"TEST"' in c]) == started


# ------------------------------------------------------------- what we say of us


@pytest.mark.parametrize("name,seen", [
    ("a" + "\u0416" * 12, "a" + "\u0416" * 11),       # the 24th byte is the first half of a letter
    ("\u0416" * 12, "\u0416" * 12),
    ("\u96ea" * 9, "\u96ea" * 8),
    ("ab" + "\U0001f40d" * 6, "ab" + "\U0001f40d" * 5),
    ("x" * 30, "x" * 24), ("Zo\u00eb", "Zo\u00eb"), ("  me  ", "me"),
])
def test_a_long_name_is_not_cut_in_the_middle_of_a_letter(client, name, seen):
    client.execute("online = { local_player = { player_name = %s } }" % json.dumps(name, ensure_ascii=False))
    assert client.eval("Network.steamName()") == seen


def test_a_player_with_such_a_name_gets_into_a_room(client):
    """Until dev131 the relay could not read that hello, and said nothing: the player was told that nobody answers."""
    client.execute("""
        online = { local_player = { player_name = "a" .. ("\\208\\150"):rep(12) } }
        raw = {}
        local send = udp_send
        function udp_send(host, port, data) raw[#raw + 1] = data; send(host, port, data) end
        Network.leave()
        Network.refreshSteamName()
        Network.connect({ t = "create" })
    """)
    server = relay.Recorder()
    data = client.eval("raw[#raw]")
    server.datagram_received(data.encode("utf-8"), relay.addr(50))
    assert len(server.rooms) == 1
    (room,) = server.rooms.values()
    assert [c.name for c in room.clients.values()] == ["a" + "\u0416" * 11]


# ------------------------------------------------------------ events not acked


def test_at_most_sixty_four_events_are_under_way_at_once(client):
    """The relay takes them in order. Those behind one that got lost are sent for nothing, and with a large save
    that was hundreds every quarter of a second."""
    pump(client, joined(), start(1, epoch=1))
    client.execute("nowMs = 0; get_ms = function() return nowMs end")
    client.execute("for i = 1, 200 do Network.sendEvent('x', { i = i }) end; sent = {}")

    def numbers():
        got = [client.eval("sent[%d].cseq" % i) for i in sent(client, "event")]
        client.execute("sent = {}")
        return got

    client.execute("nowMs = 1000; Network.flushEvents(nowMs)")
    first = numbers()
    assert len(first) == 64 and first == sorted(first)
    client.execute("nowMs = 1010; Network.flushEvents(nowMs)")
    assert numbers() == [], "nothing is due"
    pump(client, *(dict(t="event_ack", cseq=n) for n in first[:10]))
    assert numbers() == list(range(first[-1] + 1, first[-1] + 11)), "ten were heard, so ten more"
    client.execute("nowMs = 1020; Network.flushEvents(nowMs, true)")
    assert numbers() == list(range(first[10], first[10] + 64)), "before a load, those that count"


def test_all_of_them_get_there(client):
    pump(client, joined(), start(1, epoch=1))
    client.execute("nowMs = 0; get_ms = function() return nowMs end")
    client.execute("for i = 1, 500 do Network.sendEvent('x', { i = i }) end")
    heard, numbers = [], []
    for ms in range(16, 800, 16):
        client.execute("sent = {}; nowMs = %d" % ms)
        pump(client, *(dict(t="event_ack", cseq=n) for n in numbers))
        numbers = [client.eval("sent[%d].cseq" % i) for i in sent(client, "event")]
        heard += numbers
    assert heard == list(range(1, 501)), "each once, and in order"
