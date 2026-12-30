"""What the relay takes in, and how much of it (server/intake.py).

Two things have to hold at the same time. Whatever comes, in whatever shape, the relay goes on for everybody else: it
raises nothing, keeps little of it and passes nothing on that the other games could trip over. And nothing that a game
really sends is refused. The second is watched by every whole-game test there is: the relay of tests/whole_game.py has the
limits of an address on the internet, and a refusal ends the test.

Run:  python -m pytest tests/test_intake.py -q
"""

from __future__ import annotations

import json
import pathlib
import random
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "server"))
import intake  # noqa: E402
import player_rooms  # noqa: E402
import whole_game  # noqa: E402


def data(msg) -> bytes:
    return json.dumps(msg, separators=(",", ":")).encode()


HELLO = dict(cid="0a1b2c3d4e5f60718293a4b5c6d7e8f9", name="Zo\u00eb", port=0, mod="Modded Online", modv="2.0.0+a:1:2:3|b:4:5:6",
             pv=1, h="ab12-1", inputv=1, floorv=1, gearv=1, supplyv=1, healthv=1, goldv=1, dicev=1, takev=2, worldv=2, backv=1,
             coverv=1, joinv=1, refv=3, loadv=1)
WHO = dict(room="ABCD", cid=HELLO["cid"], h="ab12-1")
INPUT = {"s": 3, "f": 100, "i": [0] * 21 + [2048], "epoch": 7, "l": [3, 97, 0, 2, 1, 0, 40]}
# One of each kind, as a game writes it
SAMPLES = [
    dict(HELLO, t="create"), dict(HELLO, t="create", sim=1, code="ABCD"), dict(HELLO, t="join", room="ABCD"),
    dict(HELLO, t="matchmake"), dict(HELLO, t="matchmake", started=1), dict(HELLO, t="matchmake", find=1),
    dict(WHO, t="ready", ready=True, char=194, dest=[1, 1, 1], house={"s": 0, "f": {"shortcuts": 1}}),
    dict(WHO, t="ready", ready=False), dict(WHO, t="start", dest=[2, 1, 2], ln=4), dict(WHO, t="restart", n="12-3", e=7),
    dict(WHO, t="restart", n="12-3", e=7, ln=4, **{"from": "death"}),
    dict(WHO, t="state", d=INPUT), dict(WHO, t="state", d={"x": 1.5, "y": 2, "anim": [1, 2]}),
    dict(WHO, t="world", epoch=7, d={"k": "chk", "s": 3, "f": 120, "h": 123456, "b": [4, 4], "c": [], "m": {"1": 500}}),
    dict(WHO, t="event", cseq=1, k="tready", epoch=7, p={"k": 1, "e": 7, "s": 2, "v": {"o": [1, 1, 1]}}),
    dict(WHO, t="event", cseq=2, k="something_new", p=[1, "two", {"three": 3.5}]), dict(WHO, t="event", cseq=3, k="saveask"),
    dict(WHO, t="ack", seq=0), dict(WHO, t="fill", slot=2, s=3, f=10, epoch=7),
    dict(WHO, t="ping", at=123456.75, ping=31, sample=1234, port=0, ln=4), dict(WHO, t="loading"), dict(WHO, t="loading", b=1),
    dict(WHO, t="loading", at=123456, b=1, o=11), dict(WHO, t="endrun", e=7, s=3, f=512, at=123456), dict(WHO, t="endrun", e=7, why="floor"), dict(WHO, t="reset", e=7),
    dict(WHO, t="leave", ho=1), dict(WHO, t="resign", why="its floor differs"), dict(WHO, t="at", w="camp"),
    dict(WHO, t="at", w="level", b=1, ok=0, why="no floor"),
    dict(WHO, t="logup", op="begin", u="x1", n=12, bytes=8000, meta={"room": "ABCD"}), dict(WHO, t="logup", op="part", u="x1", i=1, d="QUJD"),
]


@pytest.mark.parametrize("msg", SAMPLES, ids=lambda m: m["t"])
def test_what_a_game_sends_comes_through_as_it_is(msg):
    assert intake.read(data(msg)) == (msg, "")


def test_there_is_a_sample_of_every_kind_and_a_handler_for_it():
    import server as srv
    assert {m["t"] for m in SAMPLES} == set(intake.MESSAGES)
    assert {name[3:] for name in dir(srv.ModdedOnlineServer) if name.startswith("on_")} == set(intake.MESSAGES)


def test_what_nobody_reads_is_left_out_and_what_is_null_too():
    msg = dict(WHO, t="ack", seq=4, extra={"a": [1] * 50}, epoch=None)
    assert intake.read(data(msg)) == (dict(WHO, t="ack", seq=4), "")
    # further in it goes on to the other games: a newer version may have something to tell them
    msg = dict(WHO, t="world", d={"k": "chk", "new": {"a": 1}})
    assert intake.read(data(msg))[0] == msg


@pytest.mark.parametrize("raw", [
    b"", b"\x00" * 40, b"{", b"[]", b"7", b"null", b'"join"', b"{}", b'{"t":null}', b'{"t":7}', b'{"t":["join"]}', b'{"t":"__init__"}',
    b'{"t":"event_ack"}', b'{"t":"joined"}', b"\xff\xfe\x00", b'{"t":"ack","seq":1', b"[" * 5000, b'{"a":' * 3000,
    b'{"t":"ack","seq":NaN}', b'{"t":"ping","at":Infinity}', b'{"t":"ack","seq":' + b"9" * 5000 + b"}",
])
def test_what_is_no_message_is_none(raw):
    msg, why = intake.read(raw)
    assert msg is None and why


WRONG = [
    ("state", "d", 7), ("state", "d", {"s": -1, "f": 0, "i": [0]}), ("state", "d", {"s": 1, "f": 0, "i": []}),
    ("state", "d", {"s": 1, "f": 0, "i": [0] * 1001}), ("state", "d", {"s": 1, "f": 2**40, "i": [0]}),
    ("state", "d", {"s": 1, "f": 0, "i": [2**31]}), ("state", "d", {"s": 1, "f": 0, "i": ["0"]}),
    ("state", "d", {"s": 1, "f": 0, "i": [True]}), ("state", "d", {"s": 1, "f": 0, "i": [0], "l": [1, 2]}),
    ("state", "d", {"s": 1, "f": 0, "i": [0], "l": [1, 2, 3, 4, 5, 6, -2]}), ("state", "d", {"s": 1.0, "f": 0, "i": [0]}),
    ("world", "d", [1]), ("world", "d", {"k": [[[[[[[[[[1]]]]]]]]]]}), ("world", "d", {"k": 1, "x": [0] * 2000}),
    ("world", "epoch", -1), ("world", "epoch", "7"), ("event", "cseq", 0), ("event", "cseq", 1.5), ("event", "k", 7),
    ("event", "k", "x" * 41), ("event", "p", {"x" * 201: 1}), ("event", "p", {"x": 2**70}), ("event", "p", [0] * 7000),
    ("ack", "seq", -1), ("ack", "seq", None), ("ack", "seq", True), ("fill", "slot", 0), ("fill", "slot", 6), ("fill", "slot", [1]),
    ("ready", "ready", "yes"), ("ready", "char", -1), ("ready", "char", "194"), ("ready", "house", {"a": [0] * 100}),
    ("start", "dest", [[[[[1]]]]]), ("restart", "n", "x" * 65), ("restart", "n", 7), ("join", "cid", 7), ("join", "cid", ""),
    ("join", "cid", "x" * 65), ("join", "room", 1234), ("join", "room", ["ABCD"]), ("join", "port", 65536), ("join", "port", -1),
    ("join", "modv", "x" * 16_001), ("join", "name", "x" * 201), ("join", "h", 5), ("join", "pv", "1"), ("join", "takev", [2]),
    ("ping", "at", "now"), ("ping", "ping", {}), ("logup", "d", "x" * 1201), ("logup", "n", 1.5), ("resign", "why", 7),
    ("leave", "ho", 2), ("at", "w", "x" * 17), ("endrun", "e", -7), ("world", "cid", 9), ("event", "room", "x" * 17),
]


@pytest.mark.parametrize("kind,field,value", WRONG)
def test_a_field_that_cannot_be_is_refused_with_its_name(kind, field, value):
    msg = dict(next(m for m in SAMPLES if m["t"] == kind), **{field: value})
    got, why = intake.read(data(msg))
    if (kind, field, value) == ("join", "cid", ""):
        assert got is not None  # (nobody: join_room leaves it)
        return
    assert got is None and kind in why and field in why


def test_how_large_one_datagram_may_be():
    state = {"cap": "x" * 19_000, "more": "y" * 6_000}  # the run that a returning server gets, all in one
    assert intake.read(data(dict(WHO, t="event", cseq=1, k="simrun", p=state)))[0]
    assert intake.read(data(dict(WHO, t="event", cseq=1, k="simrun", p=dict(state, z="z" * 4_000)))) == (None, "too big")
    assert intake.read(data(dict(WHO, t="world", d={"k": "x" * 10_000}))) == (None, "world: too big")
    assert intake.read(data(dict(HELLO, t="join", room="ABCD", modv="m" * 15_000)))[0]


# ------------------------------------------------------------ whatever comes


JUNK = [None, True, False, 0, 1, -1, 7, 2**31, 2**63, 2**70, -2**63, 0.5, -1e308, 1e308, "", "a", "\ud800", "\x00", "x" * 300, "ABCD",
        [], {}, [[]], [None], [0] * 30, {"1": 1}, {"": {}}, {"k": "chk"}, ["save.dat"], {"s": 1, "f": 1, "i": [1]}]


def bent(rng, v, depth=0):
    """The same with something in it changed, left out, doubled or added."""
    if rng.random() < 0.15 or depth > 5:
        return rng.choice(JUNK)
    if isinstance(v, dict) and v:
        v = dict(v)
        for _ in range(rng.randrange(1, 3)):
            k = rng.choice(list(v))
            how = rng.random()
            if how < 0.2:
                v.pop(k)
                if not v:
                    break
            elif how < 0.3:
                v[rng.choice(["1", "s", "f", "e", "t", "k", "x", "slot", "d", "p", "9" * 5])] = rng.choice(JUNK)
            else:
                v[k] = bent(rng, v[k], depth + 1)
        return v
    if isinstance(v, list) and v:
        v = list(v)
        i = rng.randrange(len(v))
        how = rng.random()
        if how < 0.2:
            v.pop(i)
        elif how < 0.4:
            v += v[:rng.randrange(1, 9)] * rng.choice([1, 1, 40])
        else:
            v[i] = bent(rng, v[i], depth + 1)
        return v
    return rng.choice(JUNK)


def right(kind, msg):
    return all(intake.MESSAGES[kind][k](v) for k, v in msg.items() if k != "t")


@pytest.mark.parametrize("seed", range(6))
def test_whatever_comes_is_read_or_refused(seed):
    rng = random.Random(seed)
    read = refused = 0
    for _ in range(4000):
        msg = bent(rng, rng.choice(SAMPLES))
        raw = json.dumps(msg, separators=(",", ":")).encode("utf-8", "surrogatepass")
        if rng.random() < 0.2:
            raw = bytearray(raw)
            for _ in range(rng.randrange(1, 6)):
                raw[rng.randrange(len(raw))] = rng.randrange(256)
            raw = bytes(raw[:rng.randrange(1, len(raw) + 1)])
        got, why = intake.read(raw)
        if got is None:
            refused += 1
            assert why
        else:
            read += 1
            assert right(got["t"], got) and set(got) <= {"t", *intake.MESSAGES[got["t"]]}
            assert all(k in got for k in intake.NEEDED.get(got["t"], ()))
    assert read > 400 and refused > 400


# ---------------------------------------------------- what goes on to the others


GOOD = [
    ("savedata", {"g": 1, "f": "save.dat", "c": 2, "i": 1, "n": 24, "d": "QUJD"}), ("savefields", {"shortcuts": 1, "characters": 0xffffffff}),
    ("savefields", []), ("menu", {"b": 4096}), ("menu", {"b": 16, "e": 7, "s": 3, "n": 22, "o": [100, 140, 171]}),
    ("money", {"s": 3, "m": {"1": 500, "2": -20}}), ("money", {"s": 3, "m": []}),
    ("levelseed", {"n": 3, "a": -2**63, "b": 2**63 - 1, "r": "ab-1"}),
    ("floor_warp", {"w": 1, "l": 2, "t": 1, "a": 5, "b": -6, "ord": 1, "q": 3, "st": [], "house": {}}),
    ("floor_warp", {"w": 1, "l": 2, "t": 1, "dk": []}), ("floor_warp", {"w": 1, "l": 2, "t": 1, "dk": [2, 4]}),
    ("resync_req", {"w": 1, "l": 1, "t": 1, "regen": True, "r": "x"}), ("chat", {"text": "hello"}), ("chat_typing", {"on": True}),
    ("no such kind", {"whatever": [1, 2, 3]}), ("something_new", "text"), ("saveask", None), ("worldchk", {"s": 1, "sd": 4, "fl": {"odd": 1}}),
]
BAD = [
    ("savedata", {"g": 1, "f": "../main.lua", "c": 1, "i": 1, "n": 1, "d": "QUJD"}), ("savedata", {"g": 1, "f": 7}),
    ("savedata", {"g": 1, "f": "main.lua"}), ("savedata", {"g": 1, "f": "save.dat", "c": 3}), ("savedata", "save.dat"),
    ("savefields", {"shortcuts": "1"}), ("savefields", {"shortcuts": 1e9}), ("menu", {"b": -1}), ("money", {"m": {"5": 1}}),
    ("money", {"m": {"1": "all"}}), ("money", {"m": [1]}), ("levelseed", {"a": 2**63}), ("levelseed", {"n": 0.5}),
    ("floor_warp", {"w": 256}), ("floor_warp", {"t": "x"}), ("floor_warp", 7), ("floor_warp", {"dk": 3}), ("floor_warp", {"dk": [0]}),
    ("chat", {"text": "x" * 401}), ("chat", {"text": 5}),
]


@pytest.mark.parametrize("kind,p", GOOD)
def test_what_the_others_can_use_goes_on(kind, p):
    assert intake.payload(kind, p)


@pytest.mark.parametrize("kind,p", BAD)
def test_what_they_would_trip_over_does_not(kind, p):
    assert not intake.payload(kind, p)


@pytest.mark.parametrize("fault", ["an event is refused", "the relay has a fault"])
def test_a_room_of_whole_games_ends_with_it(monkeypatch, fault):
    """The relay catches what goes wrong with one datagram and goes on, for everybody else's sake. It looks at an event in
    there, so a wrong rule in PAYLOADS went unnoticed in every room of these tests until dev132."""
    bench = player_rooms.Bench(monkeypatch, players=2, server=False)
    bench.start()
    if fault == "an event is refused":
        monkeypatch.setitem(whole_game.srv.intake.PAYLOADS, "worldchk", lambda p: False)
    else:
        monkeypatch.setattr(bench.relay, "on_world", lambda msg, addr: 1 / 0)
    with pytest.raises(whole_game.NotTaken):
        bench.run(15)


def test_the_files_of_a_save_are_those_that_the_game_writes():
    lua = (pathlib.Path(__file__).resolve().parent.parent / "src/saveShare.lua").read_text(encoding="utf-8")
    assert "local FILES = { %s }" % ", ".join('"%s"' % name for name in intake.SAVE_FILES) in lua


# ----------------------------------------------------------------- what is shown


@pytest.mark.parametrize("name,seen", [
    ("Zo\u00eb", "Zo\u00eb"), (None, "Spelunker"), ("", "Spelunker"), ("   ", "Spelunker"), ("a\nb\tc", "a?b?c"), ("  a   b ", "a b"),
    ("x" * 60, "x" * 24), ("half\ufffd", "half"), ("\u202egnp.exe", "?gnp.exe"), ("\ud800", "?"), (7, "7"), ("\x1b[31mred", "?[31mred"),
    ("x" * 23 + "  y", "x" * 23), ("\u96ea" * 30, "\u96ea" * 24),
])
def test_a_name_is_one_short_line(name, seen):
    assert intake.name_of(name) == seen


def test_a_line_of_the_log_stays_one_line():
    assert intake.shown("a\r\n2026-12-24 INFO made up\x00", 200) == "a??2026-12-24 INFO made up?"
    assert intake.shown({"a": "\n"}, 50) == "{'a': '\\n'}" and len(intake.shown("x" * 500)) == 80


# ------------------------------------------------------------------- how much


HOME, OTHER = "203.0.113.7", "198.51.100.9"


def flood(gate, address, size, seconds, t, per_s):
    """How many of so many datagrams get in."""
    n = int(seconds * per_s)
    return sum(gate.lets_in(address, size, t + i / per_s) for i in range(n))


def test_a_player_may_send_what_a_game_sends_many_times_over():
    """A game sends 110 a second in a run, and 500 with 980 bytes each while its log goes out from the lobby."""
    gate = intake.Gate(intake.Limits(), 0.0)
    gate.lets_in(HOME, 300, 0.0)
    gate.heard(HOME, "me", 0.0)
    assert flood(gate, HOME, 980, 30, 0.0, 500) == 15_000
    # sixteen of them behind one address each have as much
    for n in range(15):
        gate.heard(HOME, "me%d" % n, 30.0)
    assert flood(gate, HOME, 200, 10, 30.0, 16 * 420) == 67_200


def test_nobody_gets_the_whole_relay():
    gate = intake.Gate(intake.Limits(), 0.0)
    gate.lets_in(HOME, 300, 0.0)
    gate.heard(HOME, "me", 0.0)
    got = flood(gate, HOME, 1000, 10, 0.0, 20_000)
    assert 7_000 <= got <= 10_000, "800 a second, and two seconds of that at once"


def test_an_address_where_nobody_plays_gets_little():
    gate = intake.Gate(intake.Limits(), 0.0)
    assert flood(gate, OTHER, 400, 10, 0.0, 1) == 10, "a hello a second is what a game says"
    assert flood(gate, OTHER, 400, 10, 10.0, 5000) <= 750


def test_all_the_strangers_together_do_not_keep_the_players_waiting():
    """Addresses can be made up. However many there are, what they get together is a part of what the relay can do,
    and nothing of it is taken from those who play."""
    limits = intake.Limits()
    gate = intake.Gate(limits, 0.0)
    gate.lets_in(HOME, 300, 0.0)
    gate.heard(HOME, "me", 0.0)
    got = mine = 0
    for i in range(60_000):  # in three seconds
        t = i / 20_000
        got += gate.lets_in("10.%d.%d.%d" % (i >> 16, i >> 8 & 255, i & 255), 100, t)
        if i % 180 == 0:
            mine += gate.lets_in(HOME, 200, t)
    assert mine == 334, "all of a game's packets"
    assert got <= limits.strange_packets * limits.strangers * (limits.burst_s + 3) + 1


def test_what_it_remembers_of_addresses_has_an_end():
    limits = intake.Limits(addresses=500, strangers=1e6)
    gate = intake.Gate(limits, 0.0)
    gate.heard(HOME, "me", 0.0)
    for i in range(5000):
        gate.lets_in("10.0.%d.%d" % (i >> 8, i & 255), 100, i / 1000)
    assert len(gate.visitors) <= 501 and HOME in gate.visitors, "whoever plays is not forgotten for them"


def test_an_address_is_forgotten_once_it_has_its_share_again():
    limits = intake.Limits()
    gate = intake.Gate(limits, 0.0)
    gate.lets_in(OTHER, 100, 0.0)
    gate.lets_in(HOME, 100, 0.0)
    gate.heard(HOME, "me", 0.0)
    gate.forget(1.0)
    assert set(gate.visitors) == {HOME, OTHER} or set(gate.visitors) == {HOME}
    gate.forget(20.0)
    assert set(gate.visitors) == {HOME}
    gate.heard(HOME, "me", 30.0)
    gate.forget(30.0 + limits.known_s - 1)
    assert gate.visitors[HOME].players
    gate.forget(30.0 + limits.known_s + 1)
    assert not (HOME in gate.visitors and gate.visitors[HOME].players)
    gate.forget(30.0 + limits.known_s + 60)
    assert not gate.visitors


def test_whoever_has_used_up_something_is_not_forgotten_before_it_is_back():
    """Else a wrong code every ten seconds, with a pause in between, would begin at nothing again each time."""
    gate = intake.Gate(intake.Limits(guess=(3, 0.01)), 0.0)
    for _ in range(3):
        assert gate.allows("guess", OTHER, 0.0)
    assert not gate.allows("guess", OTHER, 0.0)
    gate.forget(100.0)
    assert gate.allows("guess", OTHER, 100.0) and not gate.allows("guess", OTHER, 100.0)
    gate.forget(1000.0)
    assert not gate.visitors


def test_a_look_takes_nothing():
    gate = intake.Gate(intake.Limits(guess=(2, 0.0)), 0.0)
    assert all(gate.allows("guess", OTHER, 0.0, look=True) for _ in range(10))
    assert gate.allows("guess", OTHER, 0.0) and gate.allows("guess", OTHER, 0.0)
    assert not gate.allows("guess", OTHER, 0.0, look=True)


def test_a_trusted_address_has_no_limits():
    gate = intake.Gate(intake.Limits(), 0.0, trusted=[OTHER])
    assert flood(gate, OTHER, 1000, 5, 0.0, 20_000) == 100_000
    assert all(gate.allows("hello", OTHER, 0.0) for _ in range(1000))


def test_a_clock_that_stands_still_or_steps_back_gives_nothing_away():
    bucket = intake.Bucket(10, 20, 100.0)
    assert sum(bucket.take(1, 100.0) for _ in range(50)) == 20
    assert not bucket.take(1, 50.0)
    assert not bucket.take(1, 50.05)
    assert bucket.take(1, 101.0)


@pytest.mark.parametrize("address,key", [
    ("203.0.113.7", "203.0.113.7"), ("2001:db8:1:2:3:4:5:6", "2001:db8:1:2::/64"), ("2001:db8:1:2:ffff::1", "2001:db8:1:2::/64"),
    ("::ffff:203.0.113.7", "203.0.113.7"), ("fe80::1%eth0", "fe80::/64"), ("no:address", "no:address"), ("::1", "::/64"),
])
def test_one_household_is_one_address(address, key):
    """With IPv6 every machine has its own, and as many more as it likes."""
    assert intake.address_key(address) == key


# ------------------------------------------------------------- the players' input


def test_the_frames_are_what_a_dict_would_have_been():
    rng = random.Random(3)
    frames, plain = intake.Frames(), {}
    for _ in range(4000):
        f, v = rng.randrange(-3, 900), rng.randrange(0, 2**31)
        how = rng.random()
        if how < 0.4 and f >= 0:
            assert frames.setdefault(f, v) == plain.setdefault(f, v)
        elif how < 0.6 and f >= 0:
            frames[f] = v
            plain[f] = v
        assert (f in frames) == (f in plain) and frames.get(f) == plain.get(f) and frames.get(f, 5) == plain.get(f, 5)
    assert dict(frames) == plain and list(frames) == sorted(plain) and frames.keys() == sorted(plain)
    assert len(frames) == max(plain) + 1
    with pytest.raises(KeyError):
        frames[-1]
    with pytest.raises(KeyError):
        frames[5000]
    assert dict(intake.Frames([0] * 6)) == dict.fromkeys(range(6), 0)


def test_an_hour_of_input_is_less_than_a_megabyte():
    frames = intake.Frames()
    for f in range(216_000):
        frames.setdefault(f, 0)
    assert len(frames.row) * frames.row.itemsize < 1_000_000
