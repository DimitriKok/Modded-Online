"""One relay for everybody: many rooms, strangers in them, and an operator who has to read its log (relay 1.0.36).

Until then the relay was for a few people who knew each other. It opened as many rooms as anybody asked for, kept what
anybody sent it, said everything again four times a second to whoever had stopped listening, and wrote every
player's address into its log.

Run:  python -m pytest tests/test_public_relay.py -q
"""

from __future__ import annotations

import json
import logging
import pathlib
import random
import re
import shutil
import subprocess
import sys

import pytest

import player_rooms
import test_intake
import test_sim_server as sims

srv, intake = sims.srv, test_intake.intake
SERVER = pathlib.Path(srv.__file__).resolve().parent
ANNA, BEN, CARL, SIX = "203.0.113.7", "198.51.100.9", "192.0.2.55", "2001:db8:1:2:3:4:5:6"
MODS = "2.0.0+a:1:2:3"


class Net(srv.ModdedOnlineServer):
    """The real relay on a clock of the test's own. What comes, comes as bytes from an address."""

    def __init__(self, monkeypatch, **more):
        self.clock = 1000.0
        monkeypatch.setattr(srv, "now", lambda: self.clock)
        super().__init__(dedicated=True, **more)
        self.sent = []
        self.people = {}  # cid -> (address, port, room)

    def send(self, addr, msg):
        self.sent.append((addr, json.loads(srv.packed(msg))))

    def say(self, address, port, msg):
        self.datagram_received(msg if isinstance(msg, bytes) else json.dumps(msg).encode(), (address, port))

    def hello(self, kind, cid, address, port, **more):
        """A game says hello, and says something else as soon as it has an answer. Returns that."""
        self.say(address, port, dict({"t": kind, "cid": cid, "name": cid.title(), "port": 0, "mod": "m", "modv": MODS,
                                      "h": cid + "-1", "inputv": 1}, **more))
        got = [m for a, m in self.sent if a == (address, port) and m["t"] in ("joined", "error")]
        if got and got[-1]["t"] == "joined":
            self.people[cid] = (address, port, got[-1]["room"])
            self.talk(cid, {"t": "ping", "at": 1})
        return got[-1] if got else None

    def talk(self, cid, msg):
        address, port, room = self.people[cid]
        self.say(address, port, dict(msg, room=room, cid=cid, h=cid + "-1"))

    def client(self, cid):
        return next(room.clients[cid] for room in self.rooms.values() if cid in room.clients)

    def heard(self, cid, kind=None):
        return [m for a, m in self.sent if a == self.people[cid][:2] and kind in (None, m["t"])]

    def passes(self, seconds, quiet=(), deaf=()):
        """Time goes by. Everybody but `quiet` is heard from, and has what the relay said, but for `deaf`."""
        end = self.clock + seconds
        while self.clock < end - 1e-9:
            self.clock += 0.05
            for cid in list(self.people):
                room = self.rooms.get(self.people[cid][2])
                if room is not None and cid in room.clients and cid not in quiet and round(self.clock * 20) % 10 == 0:
                    self.talk(cid, {"t": "ping", "at": self.clock})
                    if cid not in deaf:
                        self.talk(cid, {"t": "ack", "seq": room.event_seq})
            for room in list(self.rooms.values()):
                self.tick_room(room)
            self.gate.forget(self.clock)

    def runs(self, *cids, screen=1, f=0):
        """The room of the first of them starts a run."""
        for cid in cids:
            self.talk(cid, {"t": "ready", "ready": True, "char": 194})
        self.talk(cids[0], {"t": "start"})
        room = self.rooms[self.people[cids[0]][2]]
        assert room.started
        return room


@pytest.fixture
def net(monkeypatch):
    return Net(monkeypatch)


@pytest.fixture
def lines(caplog):
    caplog.set_level(logging.DEBUG, logger="modded-online")
    return lambda: [r.getMessage() + (r.exc_text or "") for r in caplog.records]


# ----------------------------------------------------------------------- addresses


def a_long_evening(net):
    """Everything that the relay has a line for."""
    code = net.hello("create", "anna", ANNA, 5001)["room"]
    net.hello("join", "ben", BEN, 5002, room=code)
    net.hello("join", "six", SIX, 5003, room=code.lower())
    assert net.hello("join", "carl", CARL, 5004, room="ZZZZ")["err"] == "no_such_room"
    assert net.hello("join", "carl", CARL, 5004)["err"] == "no_such_room", "without a code"
    assert net.hello("join", "carl", CARL, 5004, room=code, modv="other")["err"] == "mod_mismatch"
    net.hello("matchmake", "carl", CARL, 5004)
    assert net.hello("join", "anna", CARL, 5005, room=code, h="another-1")["err"] == "id_in_use"
    net.hello("create", "sim", BEN, 5006, sim=1, code="SIMS")
    net.hello("create", "sim2", CARL, 5007, sim=1, code="SIMS")
    net.hello("create", "sim", BEN, 5016, sim=1, code="SIMS", h="sim-2")
    for raw in (b"\xff\x00", b"[]", b'{"t":"nothing"}', b'{"t":"ack","seq":"x"}'):
        net.say(CARL, 5009, raw)
        net.say(SIX, 5009, raw)
    room = net.runs("anna", "ben", "six")
    net.talk("ben", {"t": "event", "cseq": 9, "k": "chat", "p": {"text": "out of turn"}})
    net.talk("ben", {"t": "event", "cseq": 1, "k": "chat", "p": {"text": 7}})
    net.talk("ben", {"t": "resign", "why": "x"})
    net.passes(12, quiet=("six",))
    net.talk("anna", {"t": "endrun", "e": room.input_epoch})
    for n in range(3000):
        net.say(CARL, 5100, {"t": "join", "cid": "x%d" % n, "room": "ZZZY", "modv": "", "mod": ""})
    net.passes(1)
    net.talk("anna", {"t": "leave"})
    net.talk("ben", {"t": "leave"})
    net.statistics()


def test_no_line_of_the_log_has_an_address(net, lines):
    a_long_evening(net)
    text = "\n".join(lines())
    assert len(lines()) > 25 and "Anna" in text and "Six" in text and "timed out" in text
    for part in (ANNA, BEN, CARL, SIX, "203.0.113", "198.51.100", "192.0.2", "2001:db8"):
        assert part not in text


def test_the_operator_can_have_them(monkeypatch, lines):
    a_long_evening(Net(monkeypatch, log_addresses=True))
    text = "\n".join(lines())
    assert all(address in text for address in (ANNA, BEN, CARL, SIX))


def test_a_mark_says_which_lines_belong_together(monkeypatch):
    one, other = Net(monkeypatch), Net(monkeypatch)
    assert one.who((ANNA, 1)) == one.who((ANNA, 1)) != one.who((BEN, 1))
    assert one.who((ANNA, 1)).split(":")[0] == one.who((ANNA, 2)).split(":")[0]
    assert one.who((SIX, 1)) == one.who(("2001:db8:1:2::77", 1)), "one household"
    assert one.who((ANNA, 1)) != other.who((ANNA, 1)), "nobody can look it up in a list of all addresses"


@pytest.mark.parametrize("line,left", [
    (b"server 129.213.14.228:26000 (v1.0.36)", b"server x.x.x.x:26000 (v1.0.36)"),
    (b"peer 2001:db8:1:2:3:4:5:6 slow", b"peer x:x slow"), (b"peer fe80::1ff:fe23:4567:890a slow", b"peer x:x slow"),
    (b"at ::1 and ::", b"at x:x and x:x"), (b"[20:03:05] 1:240 at 3:1200", b"[20:03:05] 1:240 at 3:1200"),
    (b"[12:34:56 7:120] x", b"[12:34:56 7:120] x"), (b"v1.0.36, 2.0.0-dev132", b"v1.0.36, 2.0.0-dev132"),
    (rb"C:\Users\Some One\Desktop\x", rb"C:\Users\<user>\Desktop\x"), (b"D:/Users/me/x", b"D:/Users/<user>/x"),
    (b"/home/deck/.local/share/Steam", b"/home/<user>/.local/share/Steam"), (rb"Z:\home\deck\.steam", rb"Z:\home\<user>\.steam"),
    (b"id 76561198000000001.", b"id <steam id>."), (b"n=765611980000000012", b"n=765611980000000012"),
    (b"a::b lua:12: x", b"a::b lua:12: x"), (b"Mods/Packs/a/main.lua:120: bad", b"Mods/Packs/a/main.lua:120: bad"),
])
def test_what_leaves_for_discord_says_nothing_of_the_computer(line, left):
    if b"a::b" in line:
        assert srv.redact_log(line) in (left, line.replace(b"a::b", b"x:x"))  # (that is an address, too)
        return
    assert srv.redact_log(line) == left


# ---------------------------------------------------------------------- how many rooms


def test_so_many_rooms_and_no_more(monkeypatch):
    net = Net(monkeypatch, limits=intake.Limits(rooms=3))
    addresses = ["10.0.0.%d" % n for n in range(1, 6)]
    got = [net.hello("create", "c%d" % n, a, 5000) for n, a in enumerate(addresses)]
    assert [m.get("err") for m in got] == [None, None, None, "server_full", "server_full"]
    assert net.hello("matchmake", "m", "10.0.0.9", 5000)["err"] == "server_full"
    # into one that is there anybody still gets
    assert net.hello("join", "late", "10.0.0.8", 5000, room=got[0]["room"])["t"] == "joined"
    assert net.hello("matchmake", "m", "10.0.0.9", 5000)["err"] == "server_full", "(those three are private)"
    net.talk("c1", {"t": "leave"})
    assert net.hello("create", "c4", addresses[4], 5000)["t"] == "joined"


def test_so_many_from_one_address(net):
    limits = net.limits
    got = [net.hello("create", "c%d" % n, ANNA, 5000 + n) for n in range(limits.rooms_of_one + 2)]
    assert [m["t"] for m in got] == ["joined"] * limits.rooms_of_one + ["error"] * 2
    assert got[-1]["err"] == "too_many_here"
    assert net.hello("create", "ben", BEN, 5000)["t"] == "joined", "it is nobody else's trouble"
    net.talk("c0", {"t": "leave"})
    assert net.hello("create", "again", ANNA, 5900)["t"] == "joined"


def test_so_many_players_from_one_address(net):
    limits, codes = net.limits, []
    for n in range(4):
        codes.append(net.hello("create", "h%d" % n, "10.0.0.%d" % n, 5000)["room"])
    got = [net.hello("join", "p%d" % n, ANNA, 5000 + n, room=codes[n // 3 % 4]) for n in range(12)]
    assert all(m["t"] == "joined" for m in got)
    more = [net.hello("create", "q%d" % n, ANNA, 5100 + n) for n in range(6)]
    assert [m.get("err") for m in more] == [None] * (limits.players_of_one - 12) + ["too_many_here"] * 2
    code = net.hello("create", "z", BEN, 5000)["room"]
    assert net.hello("join", "zz", ANNA, 5200, room=code)["err"] == "too_many_here"
    # the same game again is not one more
    assert net.hello("join", "p0", ANNA, 5000, room=codes[0], h="p0-2")["t"] == "joined"


def test_a_household_with_a_tunnel_on_this_machine_is_no_household(monkeypatch):
    net = Net(monkeypatch, trusted=[BEN])
    for address in ("127.0.0.1", BEN):
        got = [net.hello("create", "%s-%d" % (address[:3], n), address, 5000 + n) for n in range(20)]
        assert all(m["t"] == "joined" for m in got)


def test_a_machine_that_cannot_keep_up_opens_no_more(net, lines):
    code = net.hello("create", "anna", ANNA, 5001)["room"]
    net.lag = srv.LAG_MOST_S + 0.05
    assert net.hello("create", "ben", BEN, 5002)["err"] == "server_full"
    assert net.hello("join", "carl", CARL, 5003, room=code)["t"] == "joined", "those who are there may have their friends"
    assert any("what comes waits 150 ms" in line for line in lines())
    net.lag = 0.01
    assert net.hello("create", "ben", BEN, 5002)["t"] == "joined"


def test_whoever_never_answers_is_gone_soon(net):
    """An address can be made up: whoever does that never sees our answer. Until then a room in which nobody is
    heard was kept for 95 seconds, and with a hello for each the relay was full."""
    net.say(ANNA, 5001, {"t": "create", "cid": "ghost", "name": "x", "mod": "m", "modv": MODS, "h": "g-1"})
    net.hello("create", "real", BEN, 5002)
    assert len(net.rooms) == 2
    net.passes(16, quiet=("real",))
    assert [c.client_id for r in net.rooms.values() for c in r.clients.values()] == ["real"]
    net.passes(srv.EVERYBODY_SILENT_S - 20, quiet=("real",))
    assert len(net.rooms) == 1, "one that has been here is waited for"
    net.passes(25, quiet=("real",))
    assert not net.rooms


# ---------------------------------------------------------------------- room codes


def test_whoever_tries_code_after_code_has_to_wait(net):
    code = net.hello("create", "anna", ANNA, 5001)["room"]
    tries = [net.hello("join", "carl", CARL, 5003, room="Q%03d" % n)["err"] for n in range(30)]
    most = net.limits.guess[0]
    assert tries == ["no_such_room"] * most + ["slow_down"] * (30 - most)
    assert net.hello("join", "carl", CARL, 5003, room=code)["err"] == "slow_down", "or the answer would tell that it is one"
    assert net.hello("join", "ben", BEN, 5002, room=code)["t"] == "joined"
    net.passes(11)
    assert net.hello("join", "carl", CARL, 5003, room=code)["t"] == "joined"


def test_nobody_can_tell_the_next_code_from_the_last(monkeypatch):
    """They came out of the same generator as the seeds of the runs, which every player is told."""
    for a, b in ((1, 1), (2, 2)):
        random.seed(a)
        net = Net(monkeypatch)
        one = [net.new_room_code() for _ in range(20)]
        random.seed(b)
        assert one != [net.new_room_code() for _ in range(20)]
        assert all(re.fullmatch("[A-Z]{4}", code) for code in one)


# ------------------------------------------------------------------------ versions


def test_a_game_that_is_too_old_is_told_so(net, monkeypatch):
    monkeypatch.setattr(srv, "OLDEST_PROTOCOL", 3)
    assert net.hello("create", "anna", ANNA, 5001, pv=2)["err"] == "old_game"
    assert net.hello("create", "ben", BEN, 5001)["err"] == "old_game", "one that says nothing is the first there was"
    assert net.hello("create", "carl", CARL, 5001, pv=3)["t"] == "joined"
    assert len(net.rooms) == 1


def test_every_game_that_was_given_out_is_served():
    assert srv.OLDEST_PROTOCOL == srv.PROTOCOL_VERSION == 1


def test_players_of_the_public_version_are_not_asked_to_update_the_server(net):
    """It asks for that whenever the relay has another number than the one that it came with (dev86, src/netCore.lua)."""
    said = [net.hello("create", cid, "9.9.9.%d" % n, 5001, modv=modv)["srv"] for n, (cid, modv) in enumerate([
        ("anna", "2.0.0-dev86 + some.mod 1.2"), ("ben", "2.0.0-dev860 + some.mod 1.2"), ("carl", "2.0.0-dev133 + some.mod 2.0.0-dev86")], 1)]
    assert said == ["1.0.13", srv.SERVER_VERSION, srv.SERVER_VERSION]


class OldGame:
    """A game from before dev131, and today's public one: its hellos do not say which connection of it they are from. It says
    one again each second until it is answered, and what it says beside that has the room's code in it as soon as it knows
    that. Its events and the relay's are counted from 0 again with every connection, up from the answer's `base`."""

    def __init__(self, net, cid, address, port):
        self.net, self.cid, self.at, self.read, self.room = net, cid, (address, port), len(net.sent), None

    def connects(self, kind, hears=True, **more):
        self.hello = dict({"t": kind, "name": self.cid.title(), "port": 0, "mod": "m", "modv": MODS, "pv": 1, "inputv": 1}, **more)
        self.room = more.get("room", self.room)
        self.applied, self.said, self.kinds, self.waiting = 0, 0, [], True
        self.told = []
        return self.says_hello(hears)

    def says_hello(self, hears=True):
        self.say(self.hello)
        self.hears(hears)
        return not self.waiting

    def say(self, msg):
        self.net.say(*self.at, dict(msg, cid=self.cid, **({"room": self.room} if self.room else {})))

    def event(self, kind, **p):
        self.said += 1
        self.say({"t": "event", "cseq": self.said, "k": kind, "p": p})

    def hears(self, does=True):
        """What was sent since the last time gets there, or is lost."""
        new, self.read = self.net.sent[self.read:], len(self.net.sent)
        for m in (m for a, m in new if does and a == self.at):
            self.told.append(m)
            if m["t"] == "joined":
                self.room, self.waiting, self.applied = m["room"], False, max(self.applied, m.get("base") or 0)
            elif m["t"] == "event" and not self.waiting and m["seq"] == self.applied + 1:
                self.applied += 1
                self.kinds.append(m["k"])
        if does and not self.waiting:
            self.say({"t": "ack", "seq": self.applied})

    def plays(self, seconds, hears=True):
        """Time goes by for it, on a line that is there or is not."""
        for _ in range(round(seconds)):
            if hears:
                self.say({"t": "ping", "at": 1})
            self.net.passes(1)
            self.hears(hears)


@pytest.mark.parametrize("gone", [10, 40, 90])
def test_an_old_game_that_lost_its_line_gets_its_room_back(net, gone):
    """Alone in it, their game gives up after 30 seconds, and they host again. The relay holds the room for longer. It
    said nothing of what had been said there, and the start of the next run never got to them."""
    anna = OldGame(net, "anna", ANNA, 5001)
    assert anna.connects("create")
    anna.event("savefields", a=1)
    anna.event("savefields", a=2)
    anna.plays(3)
    assert anna.kinds == ["savefields"] * 2
    room, anna.at = anna.room, (ANNA, 5011)
    anna.plays(gone, hears=False)
    assert anna.connects("create") and anna.room == room, "their friends have that code"
    anna.event("savefields", a=3)
    anna.say({"t": "ready", "ready": True, "char": 194})
    anna.say({"t": "start"})
    anna.plays(2)
    assert anna.kinds == ["savefields", "run_start"]


def test_and_a_run_they_had_started_alone_is_over(net):
    anna = OldGame(net, "anna", ANNA, 5001)
    anna.connects("create")
    anna.say({"t": "ready", "ready": True, "char": 194})
    anna.say({"t": "start"})
    anna.plays(3)
    assert anna.kinds == ["run_start"]
    anna.plays(40, hears=False)
    assert anna.connects("create") and not net.rooms[anna.room].started
    anna.say({"t": "ready", "ready": True, "char": 194})
    anna.say({"t": "start"})
    anna.plays(2)
    assert anna.kinds[-1] == "run_start" and net.rooms[anna.room].started


@pytest.mark.parametrize("lost", [1, 3, 11])
def test_an_old_game_whose_first_answer_was_lost(net, lost):
    """There was something said in that room before. The second answer did not say so, and they never heard a word of it."""
    net.hello("create", "ben", BEN, 5002)
    for k in range(1, 6):
        net.talk("ben", {"t": "event", "cseq": k, "k": "early", "p": {}})
    code = net.people["ben"][2]
    anna = OldGame(net, "anna", ANNA, 5001)
    anna.connects("join", room=code, hears=False)
    for n in range(lost):
        anna.say({"t": "ping", "at": 1})
        if n == 0:
            net.talk("ben", {"t": "event", "cseq": 6, "k": "late", "p": {}})
        net.passes(1)
        anna.hears(False)
        anna.says_hello(hears=n == lost - 1)
    assert not anna.waiting
    anna.plays(2)
    assert anna.kinds == ["late"]
    anna.event("mine")
    anna.event("mine")
    anna.plays(2)
    assert anna.kinds == ["late", "mine", "mine"] and anna.applied == net.rooms[code].event_seq


def test_an_old_game_that_is_back_in_a_run_is_not_in_it(net):
    """What it says of itself starts anew, and it stands in the camp. The others were waiting for its input."""
    net.hello("create", "ben", BEN, 5002)
    code = net.people["ben"][2]
    anna = OldGame(net, "anna", ANNA, 5001)
    anna.connects("join", room=code)
    anna.say({"t": "ready", "ready": True, "char": 194})
    room = net.runs("ben")
    anna.plays(3)
    assert anna.kinds == ["run_start"] and net.client("anna") in room.in_run()
    slot = net.client("anna").slot
    anna.plays(4, hears=False)
    anna.at = (ANNA, 5011)
    assert anna.connects("join", room=code)
    now_there = net.client("anna")
    assert now_there not in room.in_run() and now_there.late_pending and now_there.slot == slot and room.started
    assert [m["p"]["slot"] for m in net.heard("ben", "event") if m["k"] == "player_left"] == [slot]
    net.talk("ben", {"t": "event", "cseq": 1, "k": "next", "p": {}})
    anna.plays(2)
    assert anna.kinds == ["next"], "and nothing of the run they are not in"


def test_an_old_game_that_hosts_has_a_room_of_its_own(net):
    """They were in a friend's when their line was gone, or in one from matchmaking."""
    net.hello("create", "ben", BEN, 5002)
    anna = OldGame(net, "anna", ANNA, 5001)
    anna.connects("join", room=net.people["ben"][2])
    net.talk("ben", {"t": "event", "cseq": 1, "k": "x", "p": {}})
    anna.plays(3)
    anna.plays(5, hears=False)
    assert anna.connects("create") and anna.room != net.people["ben"][2]
    assert [c.client_id for c in net.rooms[net.people["ben"][2]].clients.values()] == ["ben"]
    anna.plays(3)
    anna.connects("matchmake")
    assert net.rooms[anna.room].public
    anna.plays(3)
    public = anna.room
    anna.event("x")
    anna.plays(2)
    assert anna.connects("create") and anna.room != public and not net.rooms[anna.room].public
    assert public not in net.rooms


def test_an_old_game_that_says_hello_twice_is_there_once(net):
    """In the same moment, or as its answer took longer than a second."""
    anna = OldGame(net, "anna", ANNA, 5001)
    anna.connects("matchmake", hears=False)
    first = net.client("anna")
    anna.says_hello()
    net.passes(0.4)
    anna.says_hello()
    assert net.client("anna") is first and len(net.rooms) == 1
    assert [m["base"] for m in anna.told if m["t"] == "joined"] == [0, 0]


# -------------------------------------------------------------------- the others' mods


def test_an_answer_is_not_much_longer_than_the_question(net):
    """The relay's longest answer goes to anybody, at whatever address the question claims to be from."""
    mods = "2.0.0+" + "|".join("mod%03d:12:abcdef:123456" % n for n in range(300))
    code = net.hello("create", "anna", ANNA, 5001, modv=mods)["room"]
    net.sent.clear()
    got = net.hello("join", "carl", CARL, 5003, room=code, modv="v")
    assert got["err"] == "mod_mismatch" and len(got["modv"]) < 1300 and mods.startswith(got["modv"] + "|")
    # whoever has as many mods gets the whole list, and can be told what differs
    got = net.hello("join", "carl", CARL, 5003, room=code, modv=mods + "|one:1:2:3")
    assert got["modv"] == mods
    # a test player begins with nothing and takes what it is told, until that is all of it
    mine = "v"
    for tries in range(1, 12):
        got = net.hello("join", "carl", CARL, 5003, room=code, modv=mine)
        if got["t"] == "joined":
            break
        mine = got["modv"]
    assert got["t"] == "joined" and tries <= 9


def test_what_is_cut_of_the_others_mods_is_not_what_they_have_too(net):
    """Their game says what differs. A mod of theirs that was cut off was one "the room does not have"."""
    entry = "%s:4:0000%04x:none"
    room = [entry % ("Some Mod %03d" % n, n) for n in range(200)] + [entry % ("Zebra Skins", 7), entry % ("Zoo", 8)]
    code = net.hello("create", "anna", ANNA, 5001, modv="2.0.0 + " + "|".join(room))["room"]
    mine = [entry % ("Aardvark", 1), entry % ("Some Mod 150", 1), entry % ("Zebra Skins", 7), entry % ("Zoo", 99)]
    got = net.hello("join", "carl", CARL, 5003, room=code, modv="2.0.0 + " + "|".join(mine))["modv"]
    version, _, rest = got.partition(" + ")
    told = rest.split("|")
    assert version == "2.0.0" and len(got) < 1500 and set(told) <= set(room)
    assert told[:3] == [room[150], room[200], room[201]], "as the room has them"
    assert told[3:] == room[:len(told) - 3] and len(told) > 20


def test_a_full_room_behind_one_router_can_send_all_its_logs(net, monkeypatch):
    """One that desynced on every floor of an evening: four players with as many as one may send in an hour."""
    monkeypatch.setattr(srv.DiscordForwarder, "enabled", property(lambda self: True))
    code = net.hello("create", "p1", ANNA, 5001)["room"]
    for n in range(2, 5):
        net.hello("join", "p%d" % n, ANNA, 5000 + n, room=code)
    for turn in range(srv.LOG_UPLOADS_PER_HOUR + 1):
        net.sent.clear()
        for n in range(1, 5):
            net.talk("p%d" % n, {"t": "logup", "op": "begin", "u": "u%d-%d" % (n, turn), "n": 1, "bytes": 10, "meta": {}})
        ops = [net.heard("p%d" % n, "logup")[0]["op"] for n in range(1, 5)]
        assert ops == (["ready"] if turn < srv.LOG_UPLOADS_PER_HOUR else ["refused"]) * 4, turn
        net.passes(srv.LOG_UPLOAD_IDLE_S + 1)


# ----------------------------------------------------------------------- the channel


def flood_of_events(net, n=200, size=100):
    """Anna's game says so many, and Ben's hears nothing of what comes back."""
    net.hello("create", "anna", ANNA, 5001)
    net.hello("join", "ben", BEN, 5002, room=net.people["anna"][2])
    net.passes(0.5)
    net.sent.clear()
    for k in range(1, n + 1):
        net.talk("anna", {"t": "event", "cseq": k, "k": "x", "p": {"n": k, "d": "x" * size}})


def test_sixty_four_events_are_under_way_at_a_time(net):
    flood_of_events(net)
    room = net.rooms[net.people["ben"][2]]
    before = room.event_seq - 200
    seqs = [m["seq"] - before for m in net.heard("ben", "event")]
    assert seqs == list(range(1, 65)) and seqs == [m["seq"] - before for m in net.heard("anna", "event")]
    net.sent.clear()
    net.talk("ben", {"t": "ack", "seq": before + 10})
    assert [m["seq"] - before for m in net.heard("ben", "event")] == list(range(65, 75)), "at once, not with the next tick"
    assert not net.heard("anna", "event")
    net.sent.clear()
    while net.client("ben").acked_up_to < room.event_seq:
        got = [m["seq"] for m in net.heard("ben", "event")]
        net.sent.clear()
        net.talk("ben", {"t": "ack", "seq": max(got, default=before + 74)})
    assert net.client("ben").said == {}


def test_all_of_them_arrive_in_a_line_that_loses_every_third(net):
    flood_of_events(net, n=300)
    room, rng, have, seen, said = net.rooms[net.people["ben"][2]], random.Random(1), room_start(net), set(), 0
    for _ in range(2000):
        for m in net.heard("ben", "event"):
            said += 1
            if rng.random() < 0.67:
                seen.add(m["seq"])
        net.sent.clear()
        while have + 1 in seen:
            have += 1
        if have == room.event_seq:
            break
        if rng.random() < 0.67:
            net.talk("ben", {"t": "ack", "seq": have})
        net.clock += 0.05
        net.tick_room(room)
    assert have == room.event_seq, "one of them never came"
    assert said < 300 * 6


def room_start(net):
    return net.client("ben").acked_up_to


def test_somebody_who_hears_nothing_is_not_told_everything_again(net):
    """All there was, four times a second: with a hello in somebody else's name, and a run, that went to them. (After 15 seconds of that
    they are out of the room: tests/test_who_is_waited_for.py.)"""
    flood_of_events(net, n=300, size=1000)
    for _ in range(5):
        net.talk("anna", {"t": "ack", "seq": net.rooms[net.people["anna"][2]].event_seq})
    net.sent.clear()
    net.passes(srv.CLIENT_TIMEOUT_S - 1, deaf=("ben",))
    again = sum(len(json.dumps(m)) for m in net.heard("ben", "event"))
    assert 300_000 < again < srv.AGAIN_BYTES + srv.CLIENT_TIMEOUT_S * srv.AGAIN_BYTES_PER_S * 1.1
    assert not net.heard("anna", "event"), "she has all of them"


def test_one_who_is_hopelessly_behind_is_let_go(net, monkeypatch, lines):
    monkeypatch.setattr(srv, "EVENTS_BEHIND", 250)
    flood_of_events(net, n=240)
    room = net.rooms[net.people["ben"][2]]
    net.passes(0.6, deaf=("ben",))
    assert "ben" in room.clients
    for k in range(241, 260):
        net.talk("anna", {"t": "event", "cseq": k, "k": "x", "p": {}})
    net.passes(0.6, deaf=("ben",))
    assert "ben" not in room.clients and "anna" in room.clients
    assert any("has taken none of the last" in line for line in lines())
    net.passes(0.6)
    assert not room.event_log and room.event_bytes == 0


def test_what_is_kept_of_the_events_is_counted_right(net):
    rng = random.Random(4)
    net.hello("create", "anna", ANNA, 5001)
    for cid, address, port in (("ben", BEN, 5002), ("carl", CARL, 5003)):
        net.hello("join", cid, address, port, room=net.people["anna"][2])
    room, n = net.rooms[net.people["anna"][2]], 0
    for _ in range(600):
        if rng.random() < 0.6:
            n += 1
            net.talk("anna", {"t": "event", "cseq": n, "k": "x", "p": {"d": "x" * rng.randrange(900)}})
        cid = rng.choice(["anna", "ben", "carl"])
        net.talk(cid, {"t": "ack", "seq": rng.randrange(room.event_seq + 5)})
        net.clock += 0.02
        net.tick_room(room)
        assert room.event_bytes == sum(len(srv.packed(e["said"])) for e in room.event_log)
        assert [e["seq"] for e in room.event_log] == list(range(room.event_seq - len(room.event_log) + 1, room.event_seq + 1))
    assert max(c.acked_up_to for c in room.clients.values()) <= room.event_seq, "nobody has what was not said yet"


def test_a_message_to_four_is_written_once(net, monkeypatch):
    net.hello("create", "p1", ANNA, 5001)
    for n in range(2, 5):
        net.hello("join", "p%d" % n, "10.0.0.%d" % n, 5000, room=net.people["p1"][2])
    room, count, real = net.runs("p1", "p2", "p3", "p4"), [0], srv.json.dumps

    def counted(*a, **k):
        count[0] += 1
        return real(*a, **k)
    monkeypatch.setattr(srv.json, "dumps", counted)
    net.sent.clear()
    state = json.loads('{"s":1,"f":3,"i":[0,0,0,0],"epoch":%d}' % room.input_epoch)
    msg = real({"t": "state", "room": room.code, "cid": "p1", "d": state}).encode()
    count[0] = 0
    net.say(ANNA, 5001, msg)
    assert len([m for _, m in net.sent if m["t"] == "state"]) == 3
    assert count[0] == 1


# --------------------------------------------------------------------- whatever comes


@pytest.mark.parametrize("seed", range(8))
def test_whatever_comes_nothing_in_the_relay_fails(net, seed, lines):
    """Messages of a run with something changed in them, among those that are right, from people in the room, from
    the simulation server and from strangers. What a handler trips over is written down as a fault, and there must be none."""
    rng = random.Random(seed)
    caps = {k: v for k, v in test_intake.HELLO.items() if k.endswith("v") and k not in ("modv", "pv")}
    code = net.hello("create", "sim" if seed % 2 else "p1", "10.0.0.5", 5000, sim=seed % 2, **caps)["room"]
    for n in range(1, 4):
        if "p%d" % n not in net.people:
            net.hello("join", "p%d" % n, "10.0.1.%d" % n, 5000 + n, room=code, **caps)
    room = net.rooms[code]
    if "sim" in net.people:
        net.talk("sim", {"t": "at", "w": "camp"})
    net.runs("p1", "p2", "p3")
    cseq = dict.fromkeys(net.people, 0)
    for step in range(2500):
        cid = rng.choice(list(net.people))
        msg = json.loads(json.dumps(rng.choice(test_intake.SAMPLES)))
        msg.update({k: v for k, v in (("room", code), ("cid", cid), ("h", cid + "-1")) if k in msg})
        for part in (msg, msg.get("d"), msg.get("p")):
            if isinstance(part, dict):
                for k in ("epoch", "e"):
                    if k in part:
                        part[k] = room.input_epoch
        if msg["t"] == "leave" and rng.random() < 0.9:
            continue
        if msg["t"] == "event":
            cseq[cid] = max(cseq[cid], net.client(cid).next_client_seq - 1 if cid in room.clients else 0) + 1
            msg["cseq"] = cseq[cid]
            msg["k"] = rng.choice([msg["k"], "tready", "floor_go", "floor_warp", "money", "chat", "player_left", "worldchk", "savedata"])
        if rng.random() < 0.6:
            msg = test_intake.bent(rng, msg)
        address, port, _ = net.people[cid]
        net.say(*rng.choice([(address, port), (address, port), (CARL, 7000)]),
                json.dumps(msg).encode("utf-8", "surrogatepass"))
        net.clock += 0.01
        if step % 5 == 0:
            for r in list(net.rooms.values()):
                net.tick_room(r)
        if step % 400 == 399:
            if code not in net.rooms:
                break
            for p in ("p1", "p2", "p3"):
                if p not in room.clients:
                    net.hello("join", p, *net.people[p][:2], room=code, h=p + "-1", **caps)
            if not room.started and "p1" in room.clients:
                for p in [c.client_id for c in room.players()]:
                    net.talk(p, {"t": "ready", "ready": True})
                net.talk(room.host().client_id, {"t": "start"})
    assert net.count["failed"] == 0, [line for line in lines() if "error handling" in line][:3]
    assert not [line for line in lines() if "Traceback" in line or "upkeep" in line]
    assert net.count["refused"] > 50


def test_input_far_past_what_was_played_is_none(net):
    """One frame far away would have taken as much memory as all before it."""
    net.hello("create", "anna", ANNA, 5001)
    net.hello("join", "ben", BEN, 5002, room=net.people["anna"][2])
    room = net.runs("anna", "ben")

    def plays(f, n=10):
        net.sent.clear()
        net.talk("anna", {"t": "state", "d": {"s": 1, "f": f, "i": [1] * n, "epoch": room.input_epoch}})
        return len(net.heard("ben", "state"))
    assert plays(0) == 1 and plays(5) == 1
    assert plays(2_000_000_000) == 0 and plays(intake.FRAMES_AHEAD + 20) == 0
    assert len(net.client("anna").inputs[1]) == 15
    assert plays(400) == 1, "a gap is well possible"
    # as many frames as a game that was cut off for two minutes has to say, and then no more than it can play
    got = sum(plays(410 + 500 * k, 500) for k in range(40))
    assert 13 <= got <= 15
    net.clock += 10
    assert plays(410 + 500 * got, 500) == 1


def test_one_player_cannot_fill_the_others_lines(net):
    net.hello("create", "anna", ANNA, 5001)
    net.hello("join", "ben", BEN, 5002, room=net.people["anna"][2])
    net.sent.clear()
    for k in range(20_000):  # in ten seconds
        net.clock += 0.0005
        net.talk("anna", {"t": "world", "d": {"k": "x", "d": "x" * 1000}})
    got = sum(len(json.dumps(m)) for m in net.heard("ben", "world"))
    assert got < 1.1 * srv.PASSED_ON_BYTES * (srv.PASSED_ON_BURST_S + 10)
    # and what a game says in a run fits in there many times over
    net.clock += 30
    net.sent.clear()
    for k in range(110 * 30):
        net.clock += 1 / 110
        net.talk("anna", {"t": "world", "d": {"k": "x", "d": "x" * 150}})
    assert len(net.heard("ben", "world")) == 110 * 30


def test_an_event_that_there_is_no_room_for_now_comes_a_moment_later(net):
    """It is not acknowledged, so the game says it again. An acknowledged one would be lost."""
    net.hello("create", "anna", ANNA, 5001)
    net.hello("join", "ben", BEN, 5002, room=net.people["anna"][2])
    n, seq = 0, net.rooms[net.people["anna"][2]].event_seq
    for _ in range(60 * 60):
        net.clock += 1 / 60
        waiting = range(net.client("anna").next_client_seq, min(net.client("anna").next_client_seq + 4, 1500))
        for k in waiting:  # a save of 1.2 MB, four pieces a frame
            net.talk("anna", {"t": "event", "cseq": k, "k": "savedata",
                              "p": {"g": 1, "f": "save.dat", "c": 1, "i": k, "n": 1500, "d": "A" * 800}})
        for cid in ("anna", "ben"):
            net.talk(cid, {"t": "ack", "seq": net.rooms[net.people["anna"][2]].event_seq})
        n += 1
        if net.client("anna").next_client_seq >= 1500:
            break
    assert net.client("anna").next_client_seq == 1500
    assert [m["p"]["i"] for m in {m["seq"]: m for m in net.heard("ben", "event") if m["seq"] > seq}.values()
            if m["k"] == "savedata"] == list(range(1, 1500))
    assert 10 < n / 60 < 40, "seconds"


@pytest.mark.parametrize("size,loss,most", [(200_000, 0.03, 10), (100_000, 0.05, 10), (800_000, 0.0, 20)])
def test_a_save_gets_through_on_a_line_that_loses_packets(monkeypatch, size, loss, most):
    """Whole games. Behind a piece that got lost the game says the next 64 again, four times a second. Only what goes on to
    the others may count against its share: with every copy counted 200 kB took them 26 seconds and 800 kB over a minute, and
    what the run waits for at a door stands behind it in the same line."""
    save, dice = "".join(chr(33 + k * 7 % 90) for k in range(size)), random.Random(5)
    kept = "save.dat.some.mod.mo_kept"
    room = player_rooms.Bench(monkeypatch, players=3, server=False, seed=3, recording=False, hosted=True,
                              lose=lambda addr, data, port: 22001 in (port, addr[1]) and dice.random() < loss,
                              player_files={1: {kept: save}, 2: {kept: "own"}, 3: {kept: "own"}})
    since = room.ms
    room.until(lambda: all(g["reached"] == save for g in room.players[1:]), most)
    assert (room.ms - since) / 1000 < most


# ---------------------------------------------------------------------- the operator


def test_the_log_says_how_much_there_was_to_do(net, lines):
    net.hello("create", "anna", ANNA, 5001)
    net.say(CARL, 1, b"junk")
    net.clock += srv.STATISTICS_S
    net.statistics()
    line = lines()[-1]
    assert "in the last 10 minutes" in line and "1 refused: 1 x no message" in line and "1 rooms with 1 players" in line
    before = len(lines())
    net.statistics()
    assert len(lines()) == before, "nothing came, nothing to say"


def test_the_sorts_of_lines_that_are_held_back_are_forgotten(net):
    for n in range(5000):
        net.clock += 0.5
        assert net.quiet.lets("a gap in room %d" % n)
    assert len(net.quiet.sorts) < 600


def test_lines_that_anybody_can_cause_do_not_fill_the_log(net, lines):
    for n in range(5000):
        net.clock += 0.01
        net.say(CARL, 5000 + n % 50, b"junk %d" % n)
        net.say("10.0.%d.%d" % (n >> 8, n & 255), 5000, {"t": "join", "cid": "x", "room": "ZZZZ", "mod": "m", "modv": "v"})
    assert len(lines()) < 60, "of ten thousand"
    assert any("more like the last of these" in line for line in lines())


def test_a_relay_without_the_rest_of_its_folder_says_so(tmp_path):
    shutil.copy(SERVER / "server.py", tmp_path)
    got = subprocess.run([sys.executable, "server.py", "--port", "0"], cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert got.returncode != 0 and "intake.py is missing" in got.stderr and "Traceback" not in got.stderr


def test_the_options_reach_the_relay():
    got = subprocess.run([sys.executable, "server.py", "--help"], cwd=SERVER, capture_output=True, text=True, timeout=30)
    assert all(option in got.stdout for option in ("--max-rooms", "--trust", "--log-addresses", "--referee"))
