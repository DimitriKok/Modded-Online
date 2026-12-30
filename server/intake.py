"""What the relay takes in: rules only. No socket, no clock, no file and no log of its own.

A relay on the internet gets whatever anybody sends to its port. Every datagram goes through here
before server.py does anything with it (ModdedOnlineServer.datagram_received):

  Gate      how much an address may send. One where somebody is in a room may send what games send.
            All those whom nobody knows share a small part, so that they can't keep the others waiting
  read      is it a message that a game sends, and has everything in it that this relay reads the
            type and the size it counts on?
  payload   the same for what goes on to the other games of the room, where a game does something with it
  Frames    the players' input, in a small part of the memory of a dict

What is not known here is left out at the top of a message. Further in it goes on to the other games,
within limits: a newer version of the game can tell the others something new, and an older one may still
say what no newer one does, without another relay.

The rules are as wide as they can be. A game of any version that was ever given out has to get through
(tests/test_intake.py plays them), and whoever is refused gets no answer.
"""

from __future__ import annotations

import dataclasses
import functools
import ipaddress
import json
from array import array

MOST = 0x7fffffff            # the largest number for a screen, a frame, a count or an id
MOST_BYTES = 28_000          # one datagram. The run for a returning server is up to 26,000
MOST_BYTES_ELSE = 10_000     # any other than an event
MOST_TEXT = 20_000           # one string in what is only handed on (the state of a hosted mod's run)
MOST_INPUTS = 1000           # frames of input in one datagram
# So far past the last frame that is known of a player on a screen their input may start, and their game may be.
# A machine that loads is silent for a minute at most (LOADING_GRACE_S), which is 3600.
FRAMES_AHEAD = 6000
# New frames of input from one player: a game records 60 a second, and one that was cut off sends
# what it has at once.
FRAMES_BURST, FRAMES_PER_S = 7000, 120


# ------------------------------------------------------------------ how much


@dataclasses.dataclass
class Limits:
    """How much of everything. The packets of one game in a run are about 110 a second with 22 kB, and a log
    that is being sent from the lobby makes that 500 with 500 kB."""
    rooms: int = 100                    # on this relay (--max-rooms)
    rooms_of_one: int = 8               # opened from one address
    players_of_one: int = 16            # in rooms from one address
    packets: float = 800                # per second, for each player at an address
    bytes: float = 800_000
    burst_s: float = 2.0                # so many seconds' worth at once
    strange_packets: float = 50         # per second from an address where nobody is in a room
    strange_bytes: float = 50_000
    strange_burst_s: float = 4.0
    strangers: float = 60               # ...and from all of those together: as much as so many of them
    known_s: float = 60.0               # an address stays known this long after its last player was heard
    addresses: int = 50_000             # to keep in mind
    uploads: int = 8                    # desync logs that arrive at the same time
    # From one address: so many at once, and so many per second from then on
    hello: tuple = (60, 2.0)            # a game says it once a second until it has an answer
    guess: tuple = (20, 0.1)            # room codes that do not exist
    upload: tuple = (24, 24 / 3600)     # desync logs: a room of four, with as many as each may send in an hour


class Bucket:
    """So much at once, and so much per second from then on."""
    __slots__ = ("rate", "most", "left", "at")

    def __init__(self, rate: float, most: float, t: float):
        self.rate, self.most, self.left, self.at = rate, most, most, t

    def take(self, n: float, t: float) -> bool:
        self.left = min(self.most, self.left + max(0.0, t - self.at) * self.rate)
        self.at = t
        if self.left < n:
            return False
        self.left -= n
        return True

    def full(self, t: float) -> bool:
        return self.left + (t - self.at) * self.rate >= self.most


class Share:
    """So many packets, and so many bytes."""
    __slots__ = ("packets", "bytes")

    def __init__(self, packets: float, size: float, burst_s: float, t: float):
        self.packets, self.bytes = Bucket(packets, packets * burst_s, t), Bucket(size, size * burst_s, t)

    def take(self, size: int, t: float) -> bool:
        return self.packets.take(1, t) and self.bytes.take(size, t)

    def full(self, t: float) -> bool:
        return self.packets.full(t) and self.bytes.full(t)


class Visitor:
    """An address that something came from."""
    __slots__ = ("share", "players", "counts")

    def __init__(self, limits: Limits, t: float):
        self.share = Share(limits.strange_packets, limits.strange_bytes, limits.strange_burst_s, t)
        self.players: dict[str, float] = {}  # who is in a room from here: the id of their game -> when it was heard
        self.counts: dict[str, Bucket] = {}  # "hello", "guess" and "upload" of Limits, each from the first one on


class Gate:
    """Who may take how much of this relay's time. Times are passed in."""

    def __init__(self, limits: Limits, t: float, trusted=()):
        self.limits = limits
        self.visitors: dict[str, Visitor] = {}
        self.strangers = Share(limits.strange_packets * limits.strangers, limits.strange_bytes * limits.strangers,
                               limits.burst_s, t)
        self.trusted = {address_key(a) for a in trusted}

    def lets_in(self, address: str, size: int, t: float) -> bool:
        """Is this datagram looked at at all?"""
        key = address_key(address)
        if key in self.trusted:
            return True
        visitor = self.visitors.get(key)
        if visitor is not None and not visitor.share.take(size, t):
            return False
        if (visitor is None or not visitor.players) and not self.strangers.take(size, t):
            return False
        return visitor is not None or self.visitor(key, t).share.take(size, t)

    def visitor(self, key: str, t: float) -> Visitor:
        visitor = self.visitors.get(key)
        if visitor is None:
            if len(self.visitors) >= self.limits.addresses:
                self.forget(t)
            if len(self.visitors) >= self.limits.addresses:  # (that many can only be made up)
                self.visitors = {k: v for k, v in self.visitors.items() if v.players}
            visitor = self.visitors[key] = Visitor(self.limits, t)
        return visitor

    def heard(self, address: str, player: str, t: float):
        """A player who is in a room was heard from there."""
        visitor = self.visitor(address_key(address), t)
        new = player not in visitor.players
        visitor.players[player] = t
        if new:
            self.measure(visitor, t)

    def measure(self, visitor: Visitor, t: float):
        """An address may send as much as the players there need."""
        n, limits = len(visitor.players), self.limits
        if n:
            visitor.share = Share(limits.packets * n, limits.bytes * n, limits.burst_s, t)
        else:
            visitor.share = Share(limits.strange_packets, limits.strange_bytes, limits.strange_burst_s, t)

    def is_trusted(self, address: str) -> bool:
        return address_key(address) in self.trusted

    def allows(self, what: str, address: str, t: float, look: bool = False) -> bool:
        """May this address do another of these, "hello", "guess" or "upload"? It counts as done, unless this
        is only a `look`."""
        key = address_key(address)
        if key in self.trusted:
            return True
        count = self.visitor(key, t).counts.get(what)
        if count is None:
            most, per_s = getattr(self.limits, what)
            count = self.visitors[key].counts[what] = Bucket(per_s, most, t)
        return count.take(0, t) and count.left >= 1 if look else count.take(1, t)

    def forget(self, t: float):
        """Now and then: let go of every address that has all of its share again."""
        for key, visitor in list(self.visitors.items()):
            gone = [p for p, at in visitor.players.items() if t - at > self.limits.known_s]
            for player in gone:
                del visitor.players[player]
            if gone:
                self.measure(visitor, t)
            if not visitor.players and visitor.share.full(t) and all(c.full(t) for c in visitor.counts.values()):
                del self.visitors[key]


@functools.lru_cache(maxsize=10_000)  # (asked for everybody who is here with each hello)
def address_key(address: str) -> str:
    """What counts as one address: with IPv6 the first half of it, which is one household."""
    if ":" not in address:
        return address
    try:
        ip = ipaddress.IPv6Address(address.partition("%")[0])
    except ValueError:
        return address
    if ip.ipv4_mapped is not None:
        return str(ip.ipv4_mapped)
    return str(ipaddress.IPv6Address(int(ip) >> 64 << 64)) + "/64"


# ------------------------------------------------------------------ what


def whole(low: int = 0, high: int = MOST):
    return lambda v: type(v) is int and low <= v <= high


def number(most: float = 1e15):
    """A clock, a place. (Not "not a number": that is neither smaller nor larger than anything.)"""
    return lambda v: type(v) in (int, float) and -most <= v <= most


def text(most: int):
    return lambda v: type(v) is str and len(v) <= most


def one_of(*words):
    return lambda v: type(v) is str and v in words


def row(check, least: int, most: int):
    return lambda v: type(v) is list and least <= len(v) <= most and all(map(check, v))


def fields(**checks):
    """A table of these fields, each of them there or not, and others as `plain` lets them through. Lua has one kind of
    table, and an empty one arrives as a list."""
    def check(v):
        if type(v) is not dict:
            return v == [] and type(v) is list
        return (len(v) <= 64 and all(x is None or checks[k](x) for k, x in v.items() if k in checks)
                and all(plain(x) for k, x in v.items() if k not in checks))
    return check


def by_player(check, keys="1234"):
    """What each of the four spelunkers has: {"1": .., "3": ..}."""
    def well(v):
        if type(v) is not dict:
            return v == [] and type(v) is list
        return all(len(k) == 1 and k in keys and check(x) for k, x in v.items())
    return well


def flag(v) -> bool:
    return type(v) is bool or type(v) is int and 0 <= v <= 1


def plain(v, depth: int = 12, most: int = 6000) -> bool:
    """Something that is only handed on: no deeper, no longer and no larger than anything a game writes."""
    todo = [(v, depth)]
    while todo:
        most -= 1
        if most < 0:
            return False
        v, depth = todo.pop()
        kind = type(v)
        if kind is int:
            if not -2**63 <= v < 2**64:
                return False
        elif kind is float:
            if not -1e300 <= v <= 1e300:
                return False
        elif kind is str:
            if len(v) > MOST_TEXT:
                return False
        elif kind is list or kind is dict:
            if depth == 0 or len(v) > most:
                return False
            if kind is dict:
                if any(len(k) > 200 for k in v):
                    return False
                v = v.values()
            todo.extend((x, depth - 1) for x in v)
    return True


def small(v) -> bool:
    """...and only a few of them: what the relay looks at more closely by itself."""
    return plain(v, 3, 60)


SEED = whole(-2**63, 2**63 - 1)
COUNT = whole(-0x7fffffff, 0x7fffffff)
BYTE = whole(0, 255)


def token(v) -> bool:
    """What a game calls the run it is in."""
    return v is None or type(v) is str and len(v) <= 64 or type(v) is int and abs(v) < 2**64


def inputs(d) -> bool:
    """A player's input, as every game sends it many times a second: {"s": screen, "f": first frame, "i": [..]}, with
    where their game is in `l`. Before that it was whatever a game had to say about its player."""
    if type(d) is not dict or len(d) > 16:
        return False
    i = d.get("i")
    if i is None:
        return plain(d, 4, 200)
    s, f, place = d.get("s"), d.get("f"), d.get("l")
    return (type(s) is int and 0 <= s <= MOST and type(f) is int and 0 <= f <= MOST
            and type(i) is list and 0 < len(i) <= MOST_INPUTS
            and all(type(v) is int and 0 <= v <= MOST for v in i)
            and (place is None or type(place) is list and len(place) == 7
                 and all(type(v) is int and -1 <= v <= MOST for v in place))
            and all(small(v) for k, v in d.items() if k not in ("s", "f", "i", "l")))


HELLO = {"cid": text(64), "h": text(64), "room": text(16), "code": text(16), "name": text(200), "port": whole(0, 65535),
         "mod": text(200), "modv": text(16_000), "pv": whole(0, 100_000),
         "sim": flag, "started": flag, "find": flag, "noworld": flag,
         **dict.fromkeys(("inputv", "floorv", "gearv", "supplyv", "healthv", "goldv", "takev", "worldv", "dicev",
                          "backv", "coverv", "joinv", "refv", "loadv"), whole(0, 1000)), "clk": whole()}
FROM = {"room": text(16), "cid": text(64), "h": text(64)}  # who says it, in every other message
NUMBERS = {"epoch": whole()}
# Every kind of message that this relay answers to, and what of it is read. `on_<kind>` in server.py takes it.
MESSAGES = {
    "create": HELLO, "join": HELLO, "matchmake": HELLO,
    "ready": {**FROM, "ready": flag, "char": whole(0, 100_000), "house": small, "dest": small},
    "start": {**FROM, "ln": whole(), "house": small, "dest": small},
    "restart": {**FROM, "ln": whole(), "n": text(64), "from": text(16), "e": whole()},
    "state": {**FROM, "d": inputs},
    "world": {**FROM, **NUMBERS, "d": lambda d: type(d) is dict and plain(d, 8, 1500)},
    "event": {**FROM, **NUMBERS, "cseq": whole(1), "k": text(40), "p": plain},
    "ack": {**FROM, "seq": whole()},
    "fill": {**FROM, **NUMBERS, "slot": whole(1, 5), "s": whole(), "f": whole()},
    "ping": {**FROM, "at": number(), "ping": number(), "sample": number(), "port": whole(0, 65535), "ln": whole(), "clk": whole()},
    "loading": {**FROM, "b": flag, "at": number(), "o": whole(0, 1000)},
    "endrun": {**FROM, "e": whole(), "s": whole(), "f": whole(), "why": text(40), "at": number()},
    "reset": {**FROM, "e": whole()},
    "leave": {**FROM, "ho": flag},
    "resign": {**FROM, "why": text(2000)},
    "at": {**FROM, "w": text(16), "b": whole(), "ok": flag, "why": text(2000)},
    "logup": {**FROM, "op": text(16), "u": text(64), "n": whole(), "bytes": whole(), "i": whole(), "d": text(1200),
              "meta": lambda v: plain(v, 3, 200)},
}
NEEDED = {"state": ("d",), "world": ("d",), "event": ("cseq", "k"), "ack": ("seq",), "fill": ("slot", "s", "f"),
          "create": ("cid",), "join": ("cid",), "matchmake": ("cid",)}


def refuse_constant(name):
    raise ValueError(name)  # NaN and Infinity: JSON has neither, and the games could not read it


def read(data: bytes) -> tuple[dict | None, str]:
    """A datagram as (message, ""), or as (None, what is wrong with it)."""
    if len(data) > MOST_BYTES:
        return None, "too big"
    try:
        # (a name may have been cut in the middle of a character: until 1.0.36 that player never got an answer)
        msg = json.loads(data.decode("utf-8", "replace"), parse_constant=refuse_constant)
    except (ValueError, RecursionError):
        return None, "no message"
    kind = msg.get("t") if type(msg) is dict else None
    known = MESSAGES.get(kind) if type(kind) is str else None
    if known is None:
        return None, "unknown kind"
    if len(data) > MOST_BYTES_ELSE and kind != "event" and known is not HELLO:
        return None, f"{kind}: too big"
    out = {"t": kind}
    for key, value in msg.items():
        check = known.get(key)
        if check is None or value is None:
            continue
        if not check(value):
            return None, f"{kind}: {key}"
        out[key] = value
    for key in NEEDED.get(kind, ()):
        if key not in out:
            return None, f"{kind}: no {key}"
    return out, ""


# What a game tells the others through the relay's reliable channel, by its kind. Only where the others' games
# do something with it that has to be of a certain shape. A kind that is not here goes on as it is.
WORLD_LEVEL_THEME = {"w": BYTE, "l": BYTE, "t": BYTE}
SAVE_FILES = ("save.dat", "savegame.sav")
PAYLOADS = {
    "money": fields(s=whole(), m=by_player(COUNT)),
    "levelseed": fields(n=whole(), a=SEED, b=SEED, r=token),
    "floor_warp": fields(**WORLD_LEVEL_THEME, a=SEED, b=SEED, ord=whole(), q=whole(), st=fields(), house=small,
                         dk=row(whole(1, 5), 0, 5)),
    "resync_req": fields(**WORLD_LEVEL_THEME, r=token, regen=flag, death=flag, auto=whole(), frame=whole()),
    "menu": fields(b=whole(0, 0xffffffff)),
    "modstate": fields(s=whole(), m=COUNT, h=COUNT, floor=flag, rt=token),
    "worldchk": fields(s=whole(), sd=SEED, e=SEED, rt=token),  # (its `fl` is for the referee, which knows what to do with it)
    "desyncseen": fields(r=text(400), now=flag),
    "chat": fields(text=text(400)),
    "chat_typing": fields(on=flag),
    # What a player has reached in the mods, for the others' games to play with (src/saveShare.lua). A pack before dev133 writes it into a
    # file of that name, and sends `savefields` ahead of it. Later ones say with it for which run it is (`r`).
    "savedata": fields(g=whole(), c=whole(1, len(SAVE_FILES)), i=whole(1, 20_000), n=whole(1, 20_000), d=text(1200),
                       f=one_of(*SAVE_FILES)),
    "savefields": lambda v: v == [] or type(v) is dict and len(v) <= 64 and all(whole(0, 0xffffffff)(x) for x in v.values()),
}


def payload(kind: str, p) -> bool:
    """May this go on to the other games of the room? An event is acknowledged first: a game says it again
    until it is, and everything after it waits for that."""
    check = PAYLOADS.get(kind)
    return check is None or p is None or check(p)


def shown(v, most: int = 80) -> str:
    """Something from outside as it goes into a line of the log, or onto the others' screens: on one line, and not long."""
    return "".join(ch if ch.isprintable() else "?" for ch in str(v)[:most])


def name_of(v) -> str:
    """A player's name, as everybody in the room sees it."""
    name = " ".join(shown("" if v is None else v, 200).replace("\ufffd", "").split())[:24].strip()
    return name or "Spelunker"


# ------------------------------------------------------------------ the players' input


class Frames:
    """One player's input on one screen: frame -> what was pressed, like a dict. The frames begin at 0 and have few
    gaps, so they are kept in a row of 4 bytes each. As a dict four players took 8 MB in two hours."""
    __slots__ = ("row",)

    def __init__(self, values=()):
        self.row = array("i", values)

    def __contains__(self, f: int) -> bool:
        return 0 <= f < len(self.row) and self.row[f] >= 0

    def __len__(self) -> int:
        """How far it goes, gaps included."""
        return len(self.row)

    def __getitem__(self, f: int) -> int:
        if f not in self:
            raise KeyError(f)
        return self.row[f]

    def get(self, f: int, default=None):
        return self.row[f] if f in self else default

    def __setitem__(self, f: int, value: int):
        missing = f + 1 - len(self.row)
        if missing > 0:
            self.row.extend([-1] * missing)
        self.row[f] = value

    def setdefault(self, f: int, value: int) -> int:
        if f not in self:
            self[f] = value
        return self.row[f]

    def keep(self, first: int, values: list) -> list:
        """setdefault for a row of frames from `first` on. A packet has 26 of them, and all but the last are known."""
        row = self.row
        if first > len(row):
            row.extend([-1] * (first - len(row)))
        known = row[first:first + len(values)].tolist()
        if known and min(known) < 0:
            for k, value in enumerate(known):
                if value < 0:
                    known[k] = row[first + k] = values[k]
        new = values[len(known):]
        row.extend(new)
        return known + new

    def keys(self):
        return [f for f, value in enumerate(self.row) if value >= 0]

    def __iter__(self):
        return iter(self.keys())
