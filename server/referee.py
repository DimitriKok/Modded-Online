"""The referee: which game is right where the games of a room differ.

Every player's game works out the whole world for itself. Until now a third game, the
simulation server's, was compared with theirs and settled what differed. A public server
cannot run Spelunky 2 for every room, so this does it from what the players' games report:
their check every 120 frames (`chk`), their view of the next floor at every door (`tready`)
and their fingerprint of every new floor (`worldchk`).

It has no world of its own, so it can only say which of the games the room goes by:

    most of the games      the largest group that says the same
    an even split          alive beats dead; then a game that just had a dropout or a repair
                           loses, or was wrong about who is alive; then the room host's game wins

Whoever has just come into the run has it from somebody else's game, and what did not come along they
all lack alike. For a while they have no say beside those who were there.

In a room without that third game its word counts (`judging`): the games that are wrong are told
what to put right, a door leads everybody to the same floor with the same things, and a floor that
came out differently is loaded again. What no difference puts right a game gets from another
player's: this one says from whose (`repair`, `things`). Where the third game plays, its word
counts, and this one only writes down what it would have said.

Here are rules only: no sockets, no clock, no files, nothing of asyncio. Frames are the only time
it knows. Whoever runs it (server.py) hands in what came and does what it answers. Everything a
game says is a stranger's word: what does not have the shape the games write is left out.

The maps in a check go by the number of a spelunker, 1 to 4. Every game has the same number for the
same player, and that is all this has to know about it.
"""

from __future__ import annotations

import math

CHECK_EVERY = 120    # frames between two checks (InputSync.CHECK_EVERY)
SERVER_GAME = 5      # the slot of a simulation server's game
KEPT_CHECKS = 8      # of one screen: an older one that is still not complete never will be
TROUBLE_FRAMES = 1200  # a dropout or a repair counts against a game for 20 seconds
NEAR = 1e-7          # closer than two neighbouring floats are, or the wire rounds (module.PLACE_NEAR)
KINDS = ("life", "kit", "supplies", "health", "place", "gold", "world")
WORLD_KINDS = ("monsters", "mounts", "items", "moving blocks", "blocks")
SHOPS = 5            # the fifth number of the gold: what the shops took and gave
RELOADS_IN_VAIN = 2  # floors that came out differently again: then no more are ordered in that run
WORLD_STEP = 20      # the k-th kind of thing is looked at so many frames times k after a check
ALIKE = 0.001        # speeds closer than this are the same (module.PLACE_ALIKE)
LOOKS_AGAIN = 8      # checks: a game that takes long to look at a kind of thing does so every
                     # fourth time only (module.WORLD_SLOW_MS). Twice that, as one report may be lost
TAKE_TRIES = 3       # spelunkers taken for the same reason, and wrong again each time
TAKE_TELLS = 6       # told to take some, and nothing came of it
WIPE_SAYS = 15       # frames after everybody died on a game that it says so (module.WIPE_OUT)
WIPE_HEARD = 18      # ...and how much longer the others get to say the same. It is said every 6
WIPE_ASKS = 40       # frames after a game was told to take spelunkers in which it asks for them
SEND_FRAMES = 240    # who was asked to send a floor has done so by then, or somebody else is asked
NEW_SCREENS = 2      # who came in on one floor is still new on the next (and there is a screen between)


# ------------------------------------------------------------------ what the games write

def whole(v, low: int, high: int) -> bool:
    """A whole number in range. True and False are not numbers here."""
    return type(v) is int and low <= v <= high


def by_index(v) -> dict:
    """A map from "1".."4" (or "5") by number. Lua's JSON writes an empty one as a list."""
    if not isinstance(v, dict):
        return {}
    return {int(k): x for k, x in v.items() if isinstance(k, str) and k in ("1", "2", "3", "4", "5")}


class Report:
    """One game's check: what it had at one frame, as far as it can be understood."""

    __slots__ = ("hash", "supplies", "gold", "where", "conditions", "world", "suspect", "auto")

    def __init__(self, h: int):
        self.hash = h           # of where each living spelunker is, its health, layer and mount
        self.supplies = {}      # i -> (bombs, ropes, health or None)
        self.gold = {}          # 1..4 and SHOPS -> how much
        self.where = {}         # i -> (x, y, speed x, speed y, state, on, layer, can be moved)
        self.conditions = {}    # i -> (0,) dead, or (1, cursed, poison, held, power-ups folded)
        self.world = {}         # 1..5 (WORLD_KINDS) -> (how many, hash)
        self.suspect = False    # a drill came back different here on this floor: no witness
        self.auto = False       # its player has AUTO RESYNC FLOOR on

    @classmethod
    def read(cls, d: dict) -> "Report | None":
        """The report in a `chk`, or None if it is not one."""
        if not whole(d.get("h"), 0, 0x7fffffff):
            return None
        out = cls(d["h"])
        out.suspect = d.get("x") == 1
        out.auto = d.get("auto") == 1
        for i, v in by_index(d.get("b")).items():
            if i <= 4 and isinstance(v, list) and len(v) in (2, 3) and all(whole(n, 0, 255) for n in v):
                out.supplies[i] = (v[0], v[1], v[2] if len(v) == 3 and v[2] > 0 else None)
        for i, n in by_index(d.get("m")).items():
            if whole(n, -0x7fffffff, 0x7fffffff):
                out.gold[i] = n
        for i, v in by_index(d.get("w")).items():
            if (i <= 4 and isinstance(v, list) and len(v) == 8
                    and all(type(n) in (int, float) and abs(n) < 1_000_000 for n in v[:4])
                    and all(whole(n, -999_999, 999_999) for n in v[4:])):
                out.where[i] = tuple(v)
        for i, v in by_index(d.get("c")).items():
            if i <= 4 and isinstance(v, list) and v and all(whole(n, -2**31, 2**32) for n in v):
                if v == [0]:
                    out.conditions[i] = (0,)
                elif v[0] == 1 and len(v) == 5:
                    out.conditions[i] = tuple(v)
        g = d.get("g")
        if isinstance(g, list) and len(g) == 10 and all(whole(n, -1, 2**53) for n in g):
            for k in range(5):
                if g[2 * k] >= 0:
                    out.world[k + 1] = (g[2 * k], g[2 * k + 1])
        return out

    def alive(self, i: int):
        """True, False, or None where this game does not say."""
        if i in self.conditions:
            return self.conditions[i][0] == 1
        return True if i in self.supplies or i in self.where else None


def same_place(a: tuple, b: tuple) -> bool:
    """As the games' position hash cuts it: to a tenth of a tile, with what it is on and the
    layer. On both sides of such a cut and still no distance apart is the same place, too."""
    return a[5:7] == b[5:7] and all(math.floor(p * 10) == math.floor(q * 10) or abs(p - q) <= NEAR
                                    for p, q in zip(a[:2], b[:2]))


def beyond(right: tuple, has: tuple) -> bool:
    """Is a spelunker somewhere else in a way that no distance is the answer to (take.beyond)? It
    is on something else or on another layer, cannot be moved, or the two games move it differently."""
    apart = any(abs(right[n] - has[n]) > NEAR for n in (0, 1))
    return right[5:7] != has[5:7] or apart and (right[7] != 1 or has[7] != 1 or right[4] != has[4]
                                                or any(abs(right[n] - has[n]) > ALIKE for n in (2, 3)))


# ------------------------------------------------------------------ who is right

class Finding:
    """One thing the games do not have alike, and which of them the room goes by."""

    __slots__ = ("kind", "key", "values", "right", "how", "wrong")

    def __init__(self, kind: str, key, values: dict, right, how: str, wrong: list[int]):
        self.kind = kind        # one of KINDS, "to", "seed", "gear" or "floor"
        self.key = key          # which spelunker, which purse, which kind of thing
        self.values = values    # slot -> what that game has
        self.right = right      # the value the room goes by
        self.how = how          # "most", "there", "alive", "trouble", "host"
        self.wrong = wrong      # the slots that have something else

    @property
    def even(self) -> bool:
        """Did the games split evenly, so that one of the rules for that had to decide?"""
        return self.how not in ("most", "there")


class Rules:
    """Which of several games the room goes by. `host`: the room host's slot.

    It counts the frames of all screens through, each as far as anybody got in it (`time`), so
    that a dropout at the end of a floor still counts at the door and on the floor behind it."""

    KEPT = 16   # screens whose beginning is known

    def __init__(self, host: int):
        self.host = host
        self.new: dict[int, int] = {}        # who came into the run when it was under way -> when
        self.taken: dict[int, int] = {}      # who took another's spelunkers since the last check -> whose
        self.looked: dict[tuple, tuple] = {}  # slot, kind of thing -> the last check with a word on it
        self.trouble: dict[int, list] = {}   # slot -> its first and last time
        self.began = {0: 0}                  # screen -> the time of its frame 0
        self.screen = self.far = 0           # the furthest that anybody is

    def reached(self, s: int, f: int):
        """Somebody is at this frame."""
        if s > self.screen:
            self.began[s] = self.now()
            self.screen, self.far = s, f
            for old in [n for n in self.began if n < s - self.KEPT]:
                del self.began[old]
        elif s == self.screen and f > self.far:
            self.far = f

    def now(self) -> int:
        return self.began[self.screen] + self.far

    def time(self, s: int, f: int) -> int:
        """When this frame was, or will be. -1: too long ago to say."""
        if s > self.screen:
            return self.now() + f
        return self.began[s] + f if s in self.began else -1

    def note_trouble(self, slot: int, s: int, first: int, last: int | None = None):
        """A dropout (frames of that player were decided by the relay) or a repair: for a while
        that game loses against one that had none."""
        start, end = self.time(s, first), self.time(s, first if last is None else last)
        known = self.trouble.get(slot)
        if start < 0:
            return
        if known is not None and start <= known[1] + TROUBLE_FRAMES:
            known[0], known[1] = min(known[0], start), max(known[1], end)
        else:
            self.trouble[slot] = [start, end]

    def troubled(self, slot: int, t: int) -> bool:
        first, last = self.trouble.get(slot, (0, -TROUBLE_FRAMES - 1))
        return first <= t <= last + TROUBLE_FRAMES

    def there(self, slots: list[int], t: int) -> list[int]:
        """Those of them who have a say: not who has come into the run just before, unless there
        is nobody else."""
        return [n for n in slots if not 0 <= t - self.new.get(n, t + 1) <= TROUBLE_FRAMES] or slots

    def noted(self, slot: int, s: int, f: int, kinds):
        """This game's report of that frame has a word on these kinds of things."""
        for k in kinds:
            self.looked[slot, k] = max(self.looked.get((slot, k), (0, 0)), (s, f))

    def looks_again(self, slot: int, k: int, s: int, f: int) -> bool:
        """This game has not looked at that kind of thing at this check. Will it before long?"""
        at, frame = self.looked.get((slot, k), (0, 0))
        return at == s and f - frame < LOOKS_AGAIN * CHECK_EVERY

    def alive(self, says: dict, t: int) -> tuple[bool, str]:
        """Is that one alive, by what each game says of it (slot -> True or False)? Most of them, and
        alive where it is even. Who has just come in cannot outvote a life, only add to one. Nor can
        who has just taken the spelunkers of a game on which that one was dead already: that is one
        game's word, and not two."""
        slots = [n for n in says if says[n] or says.get(self.taken.get(n), True)]
        yes = sum(says.values())
        if yes * 2 >= len(slots):
            return True, "alive" if yes * 2 == len(slots) else "most"
        there = self.there(slots, t)
        return (True, "there") if sum(says[n] for n in there) * 2 >= len(there) else (False, "most")

    def choose(self, groups: list[list[int]], t: int) -> tuple[list[int], str]:
        """The group of slots that is right, and why. `t`: when it was so."""
        most = max(len(g) for g in groups)
        top = [g for g in groups if len(g) == most]
        if len(top) == 1:
            return top[0], "most"
        calm = [sum(not self.troubled(slot, t) for slot in g) for g in top]
        best = [g for g, n in zip(top, calm) if n == max(calm)]
        if len(best) == 1:
            return best[0], "trouble"
        return min(best, key=lambda g: (self.host not in g, min(g))), "host"

    def settle(self, kind: str, key, values: dict, witnesses, t: int, same=None) -> "Finding | None":
        """What the room goes by of what each game has (`values`: slot -> it), or None where all
        have the same. Only `witnesses` have a say, unless there are none among them."""
        same = same or (lambda a, b: values[a] == values[b])

        def alike(slots) -> list[list[int]]:
            groups: list[list[int]] = []
            for slot in slots:
                group = next((g for g in groups if same(g[0], slot)), None)
                if group is None:
                    groups.append([slot])
                else:
                    group.append(slot)
            return groups
        voters = [slot for slot in sorted(values) if slot in witnesses] or sorted(values)
        there = self.there(voters, t)
        right, how = self.choose(alike(there), t)
        if how == "most" and len(there) < len(voters):
            everybody = self.choose(alike(voters), t)
            if everybody[1] != "most" or right[0] not in everybody[0]:
                how = "there"  # ...and not because there are more of them
        wrong = [slot for slot in sorted(values) if not same(right[0], slot)]
        return Finding(kind, key, values, values[right[0]], how, wrong) if wrong else None


class Check:
    """One judged frame: every game's report, and what came of it."""

    __slots__ = ("s", "f", "reports", "done", "findings", "alike", "compared", "gaps", "apart", "orders",
                 "kits", "rows", "open")

    def __init__(self, s: int, f: int):
        self.s, self.f = s, f
        self.reports: dict[int, Report] = {}
        self.done = False
        self.findings: list[Finding] = []
        self.alike = False
        self.compared = False
        self.gaps: dict[tuple, int] = {}      # (kind, key, slot) -> how far from the right one
        self.apart: dict[int, set[int]] = {}  # slot -> the spelunkers it has somewhere else
        self.orders: list[tuple[int, dict]] = []  # whom to tell what (Referee.order)
        self.kits: dict[int, set[int]] = {}   # slot -> the spelunkers in another condition there
        self.rows: dict[int, int] = {}        # slot -> checks in a row at which somebody stood elsewhere
        self.open: dict[tuple, tuple] = {}    # kind, key -> what differs, and whose word on it is to come

    def again(self, before: "Check | None", key: tuple) -> bool:
        """Was this off the same way at the check before, too? A timer can reach one game just
        before a check and another just after it."""
        return before is not None and before.gaps.get(key, 0) * self.gaps.get(key, 0) > 0


def judge(check: Check, players: list[int], rules: Rules, unheard=()) -> list[Finding]:
    """Every player's report is in: what do they not have alike, and who is right? `players`:
    the slots still in the run, but for the `unheard`, who have no word at this check."""
    got = {slot: check.reports[slot] for slot in players if slot in check.reports}
    witnesses = [slot for slot, r in got.items() if not r.suspect] or list(got)
    t, out = rules.time(check.s, check.f), []
    here = {i: got for i in range(1, SHOPS + 1)}  # spelunker -> the games that have a say about it
    living = {}                                   # those that live: the rest is about them alone
    unheard = [slot for slot in rules.there([*witnesses, *unheard], t) if slot in unheard]

    def settle(kind, key, values, same=None):
        """What the room goes by. None: they have it alike, or it is even without somebody who will
        have a word on it before long. That could make it most of the games."""
        finding = rules.settle(kind, key, values, witnesses, t, same) if len(values) > 1 else None
        if finding is not None and finding.even:
            rest = [slot for slot in rules.there(witnesses, t) if kind == "world" and slot not in values
                    and rules.looks_again(slot, key, check.s, check.f)] + unheard
            if rest:
                check.open[kind, key] = finding, rest
                return None
        if finding is not None:
            out.append(finding)
        return finding

    # Who lives comes first. A game that is wrong about it is another world by now: whatever that
    # one leaves behind lies there alone, and what they find is counted on the others only.
    for i in range(1, 5):
        lives = {slot: r.alive(i) for slot, r in got.items() if r.alive(i) is not None}
        if not lives:
            continue
        living[i], how = rules.alive({n: v for n, v in lives.items() if n in witnesses} or lives, t)
        here[i] = {slot: r for slot, r in got.items() if lives.get(slot, living[i]) == living[i]}
        wrong = [slot for slot in sorted(lives) if lives[slot] != living[i]]
        if wrong:
            out.append(Finding("life", i, {n: int(v) for n, v in lives.items()}, int(living[i]), how, wrong))
            for slot in wrong:
                rules.note_trouble(slot, check.s, check.f)
    for i in [i for i in living if living[i]]:
        on = {slot: r for slot, r in here[i].items() if r.alive(i)}
        settle("kit", i, {slot: r.conditions[i] for slot, r in on.items() if i in r.conditions})
        counts = {slot: r.supplies[i][:2] for slot, r in on.items() if i in r.supplies}
        finding = settle("supplies", i, counts)
        for slot in finding.wrong if finding else []:
            for n, what in enumerate(("bombs", "ropes")):
                check.gaps[what, i, slot] = counts[slot][n] - finding.right[n]
        health = {slot: r.supplies[i][2] for slot, r in on.items()
                  if i in r.supplies and r.supplies[i][2] is not None}
        finding = settle("health", i, health)
        for slot in finding.wrong if finding else []:
            check.gaps["health", i, slot] = health[slot] - finding.right
        places = {slot: r.where[i] for slot, r in on.items() if i in r.where}
        # The same hash is the same place, as the games have always counted it: a tenth of
        # a tile. Where something else makes the hashes differ, the places are cut alike.
        finding = settle("place", i, places,
                         lambda a, b: got[a].hash == got[b].hash or same_place(places[a], places[b]))
        for slot in finding.wrong if finding else []:
            check.apart.setdefault(slot, set()).add(i)
    for i in range(1, SHOPS + 1):
        gold = {slot: r.gold[i] for slot, r in here[i].items() if i in r.gold}
        finding = settle("gold", i, gold)
        for slot in finding.wrong if finding else []:
            check.gaps["gold", i, slot] = gold[slot] - finding.right
    for k in range(1, 6):
        settle("world", k, {slot: r.world[k] for slot, r in got.items() if k in r.world})
    check.findings = out
    check.done = True
    check.alike = not out and not check.open and len({r.hash for r in got.values()}) == 1
    return out


def server_has(check: Check, finding: Finding, r: Report):
    """Does the simulation server's game have what the room goes by? True, False, or None where
    it does not say."""
    i, value = finding.key, finding.right
    if finding.kind == "life":
        alive = r.alive(i)
        return None if alive is None else int(alive) == value
    if finding.kind == "place":
        right = next((check.reports[n] for n in finding.values if n not in finding.wrong), None)
        if right is not None and right.hash == r.hash:
            return True
        return None if i not in r.where else same_place(r.where[i], value)
    if finding.kind in ("supplies", "health"):
        v = r.supplies.get(i)
        return None if v is None else (v[:2] if finding.kind == "supplies" else v[2]) == value
    v = {"kit": r.conditions, "gold": r.gold, "world": r.world}[finding.kind].get(i)
    return None if v is None else v == value


# ------------------------------------------------------------------ doors and floors

class View:
    """What a player's game says about the floor behind a door: where it leads, the seed, the run's
    time, and what everyone carries there. Read by the relay's own rules for `floor_go` (server.py)."""

    __slots__ = ("to", "origin", "seed", "kit", "gear", "time")

    def __init__(self, to: tuple, origin: tuple | None, seed: tuple | None, kit: dict, gear: dict,
                 time: int | None = None):
        # `to`: world, level and theme. Or a screen alone, where the door leads to no level (the
        # end of the game, the camp): then there is no seed and nobody carries anything
        self.to, self.origin, self.seed, self.kit, self.gear = to, origin, seed, kit, gear
        self.time = time  # (None: a game before dev139)


def judge_door(views: dict[int, View], rules: Rules) -> list[Finding]:
    """What the players' views of the next floor do not have alike, and who is right."""
    out, t = [], rules.now()
    # Instant Restart pressed on a transition leaves that game with the floor it came from as
    # its destination. That is no opinion about where the door leads.
    lost = {slot for slot, v in views.items() if v.origin == v.to}
    honest = [slot for slot in views if slot not in lost] or list(views)
    out.append(rules.settle("to", 0, {slot: v.to for slot, v in views.items()}, honest, t))
    seeds = {slot: v.seed for slot, v in views.items() if v.seed is not None}
    if len(seeds) > 1:
        out.append(rules.settle("seed", 0, seeds, list(seeds), t))
    # One whose party was through the last door some frames before the others has another one. What hosted
    # mods roll and time goes by it, so each floor from here on would be another one there.
    times = {slot: v.time for slot, v in views.items() if v.time is not None}
    if len(times) > 1:
        out.append(rules.settle("time", 0, times, list(times), t))
    for i in range(1, 5):
        kits = {slot: v.kit[i] for slot, v in views.items() if i in v.kit}
        if len(kits) > 1:
            living = {slot: kit[0] > 0 for slot, kit in kits.items()}
            if len(set(living.values())) > 1:
                alive, how = rules.alive(living, t)
                right = {slot: kit for slot, kit in kits.items() if living[slot] == alive}
                word = rules.settle("kit", i, right, list(right), t)
                value = word.right if word else next(iter(right.values()))
                out.append(Finding("kit", i, kits, value, how,
                                   [slot for slot in sorted(kits) if kits[slot] != value]))
            else:
                out.append(rules.settle("kit", i, kits, list(kits), t))
        gear = {slot: v.gear[i] for slot, v in views.items() if i in v.gear}
        if len(gear) > 1:
            # what a dead one had is not what a living one carries on
            best = [slot for slot in gear if i in views[slot].kit and views[slot].kit[i][0] > 0]
            out.append(rules.settle("gear", i, gear, best or list(gear), t))
    return [f for f in out if f is not None]


# ------------------------------------------------------------------ in words

NAMES = {"supplies": "bombs/ropes", "health": "health", "gold": "gold", "life": "life", "kit": "condition",
         "place": "place", "world": "things", "to": "destination", "seed": "seed", "time": "run's time",
         "gear": "gear", "floor": "floor"}
ORDERS = {"sup": "counts", "gold": "gold", "put": "places", "take": "spelunkers", "mend": "things", "door": "doors",
          "floor": "floors"}
HOW = {"most": "most of the games", "there": "of those who were there before", "alive": "even: alive beats dead",
       "trouble": "even: no dropout or repair", "host": "even: the room host's"}


def named(to: tuple) -> str:
    """The floor behind a door: `1-2`, or `screen 16` where it is none."""
    return f"{to[0]}-{to[1]}" if len(to) == 3 else f"screen {to[0]}"


def text_of(kind: str, v) -> str:
    """What one game has, in words."""
    if kind == "life":
        return "alive" if v else "dead"
    if kind == "place":
        return f"{v[0]:.3f},{v[1]:.3f} L{v[6]}" + (f" on {v[5]}" if v[5] else "")
    if kind == "kit" and len(v) == 5:
        return f"cursed {v[1]} poison {v[2]} holds {v[3]} power-ups {v[4]:x}"
    if kind == "kit":
        return "health {} bombs {} ropes {} died {}".format(*v)
    if kind == "gear":
        powers = "+".join(str(n) for n in v[8:] if n)
        return (f"holds {v[0]}" + (f" ({v[1]})" if v[1] else "") + f" rides {v[2]}" + (f" ({v[3]})" if v[3] else "")
                + (f" poison {v[4]}" if v[4] != -1 else "") + (" cursed" if v[5] else "") + (" elixir" if v[6] else "")
                + (f" blood {v[7]}" if v[7] else "") + (f" power-ups {powers}" if powers else ""))
    if kind == "to":
        return named(v) + (f" theme {v[2]}" if len(v) == 3 else "")
    if kind == "seed":
        return "{:x}:{:x}".format(*(n & 0xffffffffffffffff for n in v))
    if kind == "world":
        return f"{v[0]} ({v[1] & 0xffffffff:08x})"
    if isinstance(v, tuple):
        return "/".join(str(n) for n in v)
    return str(v)


def label(finding: Finding) -> str:
    """What it is about: `p1 bombs/ropes`, `shops`, `monsters`, `destination`."""
    if finding.kind == "world":
        return WORLD_KINDS[finding.key - 1]
    if finding.kind == "gold" and finding.key == SHOPS:
        return "shops"
    return (f"p{finding.key} " if finding.key else "") + NAMES[finding.kind]


def describe(finding: Finding) -> str:
    """One line: `p1 bombs/ropes 3/2 on slot 1, 4/2 on slot 2: 3/2 (even: the room host's)`."""
    said: dict[tuple, list[int]] = {}
    for slot in sorted(finding.values):
        said.setdefault((text_of(finding.kind, finding.values[slot]), slot in finding.wrong), []).append(slot)
    sides = ", ".join(f"{text} on slot {'+'.join(map(str, slots))}" for (text, _), slots in said.items())
    return f"{label(finding)} {sides}: {text_of(finding.kind, finding.right)} ({HOW[finding.how]})"


def told(slot: int, d: dict) -> str:
    """An order, in words."""
    if d["k"] == "take":
        return (f"slot {slot} to take " + ("" if "who" not in d else "+".join(f"p{i}" for i in d["who"]) + " of ")
                + f"slot {d['from']}'s spelunkers")
    if d["k"] == "apart":
        return f"slot {slot} to see to the {WORLD_KINDS[d['g'] - 1]} on slot {'+'.join(map(str, d['of']))}"
    return f"slot {slot} the {ORDERS[d['k']]}"


def unlike(a: Report, b: Report) -> str:
    """What two reports of one frame do not have alike, in words ("" for nothing). Only what
    both speak of."""
    out = []
    if a.hash != b.hash:
        out.append("other places or health")
    for name, x, y in (("bombs, ropes or health", a.supplies, b.supplies), ("gold", a.gold, b.gold),
                       ("conditions", a.conditions, b.conditions)):
        if any(x[i] != y[i] for i in x.keys() & y.keys()):
            out.append("other " + name)
    for k in sorted(a.world.keys() & b.world.keys()):
        if a.world[k] != b.world[k]:
            out.append(f"other {WORLD_KINDS[k - 1]}")
    return ", ".join(out)


class Tally:
    """What was seen, of one floor or of a whole run."""

    def __init__(self):
        self.checks = self.alike = 0              # judged, and with nothing different in them
        self.lost = 0                             # never judged: a report was missing for good
        self.found = dict.fromkeys(KINDS, 0)      # what differed between the players' games
        self.even = 0                             # ...and how often one of the rules for an even split decided
        self.doors = self.doors_alike = 0
        self.floors = self.floors_alike = 0
        self.again = 0                            # floors that were sent again
        self.dropouts = 0
        # the simulation server's game: the checks it reported as well, and those in which
        # nothing at all differed; the same for the floors, and for the doors it decided
        self.server = self.server_alike = 0
        self.server_floors = self.server_floors_alike = 0
        self.server_doors = self.server_doors_alike = 0
        # where the players' games differed: was it on the side that the referee takes? And
        # the same for the even splits alone
        self.same = self.other = 0
        self.even_same = self.even_other = 0
        self.told: dict[str, int] = {}            # what it sent, by kind
        self.ordered: dict[str, int] = {}         # what the referee itself told the games, by kind

    def __bool__(self) -> bool:
        return bool(self.checks or self.lost or self.doors or self.floors or self.again)

    def text(self, lead: str) -> str:
        """In one line."""
        parts = [f"{lead}: {self.alike} of {self.checks} checks alike"]
        differed = [f"{n} {NAMES[kind]}" for kind, n in self.found.items() if n]
        if differed:
            parts.append("differed: " + ", ".join(differed) + f" ({self.even} even splits)")
        if self.lost:
            parts.append(f"{self.lost} not judged, a report was missing")
        if self.floors:
            parts.append(f"{self.floors_alike} of {self.floors} floors alike")
        if self.again:
            parts.append("1 floor was sent again" if self.again == 1 else f"{self.again} floors were sent again")
        if self.doors:
            parts.append(f"{self.doors_alike} of {self.doors} doors alike")
        if self.dropouts:
            parts.append(f"{self.dropouts} times somebody's packets stopped")
        if self.ordered:
            parts.append("orders given: " + ", ".join(f"{self.ordered[kind]} for {what}" for kind, what in ORDERS.items()
                                                      if kind in self.ordered))
        if self.server or self.server_floors or self.server_doors:
            theirs = [f"{self.server_alike} of {self.server} checks"]
            if self.server_floors:
                theirs.append(f"{self.server_floors_alike} of {self.server_floors} floors")
            if self.server_doors:
                theirs.append(f"{self.server_doors_alike} of {self.server_doors} doors")
            line = "the server's game had " + ", ".join(theirs) + " like the players"
            if self.same + self.other:
                line += f", and where they differed it was on the referee's side {self.same} of {self.same + self.other} times"
                if self.even_same + self.even_other:
                    line += f" (even splits: {self.even_same} of {self.even_same + self.even_other})"
            told = ", ".join(f"{n} {kind}" for kind, n in sorted(self.told.items()))
            parts.append(line + (f". It sent {told}" if told else ". It corrected nobody"))
        return " | ".join(parts)


# ------------------------------------------------------------------ players' games put each other right

class Take:
    """A game takes the spelunkers of another, as both have them on one frame."""

    __slots__ = ("giver", "why", "since", "n", "at", "given")

    def __init__(self, giver: int, why, since: int):
        self.giver = giver    # the slot whose spelunkers are right
        self.why = why        # "life", "kit", "place"
        self.since = since    # about the frame it was on when it was told to
        self.n = None         # the number of its question, once there is one
        self.at = None        # the frame they are taken on
        self.given = False    # they are on their way


class Repairs:
    """Who puts whom right on one floor."""

    def __init__(self, s: int):
        self.s = s
        self.takes: dict[int, Take] = {}            # slot -> what it is taking
        self.givers: dict[int, set[int]] = {}       # slot -> from whom it was told to take on this floor
        self.tries: dict[int, dict[str, int]] = {}  # slot -> why -> how often it has taken for that
        self.told: dict[int, int] = {}              # slot -> times it was told since it last took any
        self.outs: dict[int, int] = {}              # slot -> the frame since which everybody is dead there
        self.named: dict[int, tuple[int, set[int]]] = {}  # kind of thing -> whose game goes for the room, who differs
        self.lent: dict[tuple[int, int], tuple[int, int]] = {}  # (who asked, its number) -> (whom, which kind)
        self.bad: dict[int, set] = {}               # slot -> what it had wrong at the last check
        self.said: set = set()

    def taking(self, slot: int, f: int) -> bool:
        """Is what this game reported of frame `f` from before the spelunkers it is taking?"""
        take = self.takes.get(slot)
        return take is not None and take.at is not None and f < take.at

    def busy(self, slot: int, f: int) -> bool:
        """May this game still wait for another's when somebody wants its own of frame `f`?"""
        take = self.takes.get(slot)
        return take is not None and not (take.given and take.at < f)

    def over(self, f: int) -> dict[int, int]:
        """A check of frame `f` is complete. What was taken before is there, and who was told at an
        earlier check and has not asked for anything since never heard of it. Returns who has
        another's spelunkers since the check before (slot -> whose)."""
        done = {n: take for n, take in self.takes.items() if f >= (take.since + 1 if take.at is None else take.at)}
        for slot in done:
            del self.takes[slot]
        return {n: take.giver for n, take in done.items() if take.given}

    def left(self, slot: int):
        """This player is out of the run."""
        self.outs.pop(slot, None)
        for n in [n for n, take in self.takes.items() if slot in (n, take.giver)]:
            del self.takes[n]
        for k in [k for k, (whose, _) in self.named.items() if whose == slot]:
            del self.named[k]


# ------------------------------------------------------------------ one run

class Referee:
    """One run of one room. `roster`: the players' slots at its start. `host`: the room host's.
    Who comes into it later: `join`.
    What it has to say it puts into `lines`, for whoever runs it to write down."""

    LINES = 40   # that say what differs, for one floor

    def __init__(self, roster, host: int):
        self.roster = sorted(roster)
        self.players = list(self.roster)             # still in the run
        self.rules = Rules(host)
        self.checks: dict[tuple[int, int], Check] = {}
        self.floors: dict[int, dict] = {}            # screen -> slot -> what came out there
        self.views: dict[int, dict[int, View]] = {}  # screen -> slot -> View
        self.at: dict[int, tuple[int, int]] = {}     # slot -> the screen and frame of its newest input
        self.judging = False                         # does the room go by what this one says?
        self.can_take = self.can_mend = False        # may players' games put each other right (`repair`, `things`)?
        self.absent: set[int] = set()                # whose packets have stopped: nobody waits for those
        self.coming: set[int] = set()                # who is still on their way into the run: nor for those
        self.new: dict[int, int] = {}                # who came into the run at a door: slot -> first screen
        self.astray: list[int] = []                  # ...and has another floor than the rest: out again
        self.repairs = Repairs(0)                    # ...on the floor they are on
        self.next_screen = 0                         # the number that a floor sent again gets
        self.names: dict[int, dict[int, tuple]] = {}  # screen -> slot -> world, level, theme as built
        self.reload: tuple[int, tuple] | None = None  # whose floor all shall load again, and which it is
        self.asked: int | None = None                # who was asked for that, until it comes
        self.asked_for = (0, 0)                      # ...on which screen, and by which frame of it
        self.wanted = None                           # ...the floor that was right as it was asked for
        self.odd: set[int] = set()                   # those for whom that is a repair
        self.unsent: set[int] = set()                # who was asked for it, and it did not come
        self.reloaded: set[int] = set()              # the screens that came of it
        self.vain: set[int] = set()                  # ...and those of them that were different again
        self.level = 0                               # the screen of the floor that `floor` is about
        self.floor_name: str | None = None           # "1-2", where a door has said it
        self.next_name: str | None = None
        self.floor, self.total = Tally(), Tally()
        self.lines: list[str] = []
        self.said = 0

    def count(self, name: str, by: int = 1):
        for tally in (self.floor, self.total):
            setattr(tally, name, getattr(tally, name) + by)

    def ordered(self, kind: str, slot: int, s: int, f: int):
        """This game is told to put something right. For a while it loses an even split."""
        for tally in (self.floor, self.total):
            tally.ordered[kind] = tally.ordered.get(kind, 0) + 1
        self.rules.note_trouble(slot, s, f)

    def tell(self, line: str):
        """A line about something that differs: so many for each floor."""
        self.said += 1
        if self.said <= self.LINES:
            self.lines.append(line)
        elif self.said == self.LINES + 1:
            self.lines.append("(what else differs on this floor is only counted)")

    # -- where everybody is

    def place(self, slot: int, s: int, f: int) -> list[tuple[int, dict]]:
        """A player's game is on this frame, by the inputs it sends. Returns whom to tell what about
        a game on which everybody died (`wiped`)."""
        if (s, f) > self.at.get(slot, (0, 0)):
            self.at[slot] = (s, f)
        further = s > self.rules.screen
        self.rules.reached(s, f)
        if further:
            self.floor_over(s - 1)
        return self.wiped() if self.repairs.outs else []

    def floor_over(self, s: int):
        """Somebody is past screen `s`. A floor is summed up once somebody is through the
        transition behind it, so what was said about it has had that long to arrive."""
        if self.level and self.level < s:
            self.end_floor()

    def near(self, slot: int, s: int, f: int) -> bool:
        """Can this game know anything about that frame? It sends an input for every frame it
        plays, some frames before it plays it."""
        at, frame = self.at.get(slot, (self.rules.screen, 0x7fffffff))
        return (at - 2 <= s <= at + 1 or s == self.next_screen) and (s != at or f <= frame + CHECK_EVERY)

    def again(self, p, slot: int | None = None):
        """A game sends everybody to a floor again (`floor_warp`), whatever the reason. It
        gets a number far ahead of where anybody can be, `q` + 1."""
        if isinstance(p, dict) and whole(p.get("q"), 1, 0x7ffffffe):
            self.next_screen = p["q"] + 1
            if slot is not None and slot == self.asked:
                self.asked = None
                self.reloaded.add(self.next_screen)
            self.count("again")
            w, l = p.get("w"), p.get("l")
            self.next_name = f"{w}-{l}" if whole(w, 1, 255) and whole(l, 1, 255) else None

    def dropout(self, slot: int, s: int, first: int, last: int, new: bool = True):
        """The relay decided these frames of a player whose packets had stopped. `new`: just now,
        and not some time ago."""
        self.rules.note_trouble(slot, s, first, last)
        if new:
            self.count("dropouts")

    # -- checks

    def report(self, slot: int, d: dict) -> "Check | None":
        """A game's `chk`. Judged once, when everybody's is in, and never again."""
        s, f = d.get("s"), d.get("f")
        if not (whole(s, 1, 0x7fffffff) and whole(f, 1, 0x7fffffff) and f % CHECK_EVERY == 0
                and (slot in self.players or slot == SERVER_GAME) and self.near(slot, s, f)):
            return None
        report = Report.read(d)
        if report is None:
            return None
        if self.asked is not None and s == self.asked_for[0] and f >= self.asked_for[1] and slot != SERVER_GAME:
            self.ask_another()
        check = self.checks.get((s, f))
        if check is None:
            if any(key[0] == s and key[1] >= f + KEPT_CHECKS * CHECK_EVERY for key in self.checks):
                return None  # a straggler, about a frame long judged or given up
            check = self.checks[s, f] = Check(s, f)
            self.drop_old(s, f)
        if slot in check.reports or check.done and slot != SERVER_GAME:
            return None  # the first word counts: a doubled packet says nothing new
        check.reports[slot] = report
        self.rules.noted(slot, s, f, report.world)
        if slot == SERVER_GAME:
            self.compare(check)
            return None
        return self.try_check(check)

    def drop_old(self, s: int, f: int):
        """Checks nobody will complete any more: long past, or of a screen before the last."""
        for key in [k for k in self.checks
                    if k[0] < s - 1 or k[0] == s and k[1] <= f - KEPT_CHECKS * CHECK_EVERY]:
            self.give_up(self.checks.pop(key))

    def give_up(self, check: Check):
        """Somebody's report about that frame is not coming any more."""
        if not check.done and len(self.players) > 1 and any(slot != SERVER_GAME for slot in check.reports):
            self.count("lost")
        check.done = check.compared = True

    def try_check(self, check: Check) -> "Check | None":
        """Everybody's report is in? Then judge it. Returns the check, or None. It does not wait for who is
        still on their way into the run, which can take a minute. How long they have no say counts from
        when they are there (`join`)."""
        heard = [n for n in self.players if n in check.reports]
        coming = [n for n in self.players if n not in heard and n in self.coming]
        for n in coming:
            self.rules.new[n] = max(self.rules.new.get(n, 0), self.rules.time(check.s, check.f))
        if check.done or len(heard) < 2 or len(heard) + len(coming) < len(self.players):
            return None
        fix = self.fixing(check.s)
        self.rules.taken = fix.over(check.f) if fix is not None else {}
        players = [n for n in heard if fix is None or not fix.taking(n, check.f)]
        if len(players) < 2:
            check.done = check.compared = True  # it speaks of what is being put right this moment
            return None
        # Whoever takes another's spelunkers this moment is not heard, and will be at the next check.
        judge(check, players, self.rules, [n for n in heard if n not in players])
        if self.judging:
            self.order(check, players)
        self.count("checks")
        if check.alike:
            self.count("alike")
        for finding in check.findings:
            self.floor.found[finding.kind] += 1
            self.total.found[finding.kind] += 1
            if finding.even:
                self.count("even")
        orders = ", ".join(told(slot, d) for slot, d in check.orders)
        orders = f" | told {orders}" if orders else ""
        later = [f"{label(finding)} not alike on slot {'+'.join(map(str, sorted(finding.values)))}, and slot "
                 f"{'+'.join(map(str, rest))} " + ("is being put right" if rest[-1] not in players else "has not looked at them")
                 for finding, rest in check.open.values()]
        if check.findings or later:
            self.tell(f"at {check.s}:{check.f} the games differ: " + "; ".join([*map(describe, check.findings), *later]) + orders)
        elif not check.alike:
            reports = [check.reports[n] for n in players]
            hashes = ", ".join(f"{check.reports[n].hash} on slot {n}" for n in players)
            self.tell(f"at {check.s}:{check.f} the hashes of the places differ"
                      + (f", and all that is compared one by one is alike: {hashes}"
                         if all(r.where or r.conditions for r in reports)
                         else f": {hashes}. Who is alive and where is not in these reports") + orders)
        self.compare(check)
        return check

    def order(self, check: Check, players: list[int]):
        """What the games that are wrong here are to do about it, in the words they take from
        whoever judges them. They are told what they should have had at this frame, and put the
        difference on what they have by now: nothing that was done since is lost.

            sup   bombs and ropes at once, if that spelunker stands where it should. Health
                  where it was off the same way at the check before, too (0: no word on it)
            gold  as health
            put   where a spelunker was that stands somewhere else, at two checks in a row
            take  whose spelunkers to take instead, all as they are there (`repair`)
            apart for a game that has it right: what it is to see to on others (`things`)"""
        before = max((c for c in self.checks.values() if c.done and c.s == check.s and c.f < check.f),
                     key=lambda c: c.f, default=None)
        counts, gold, places = {}, {}, {}
        taking = self.repair(check, before, players) if self.can_take else set()
        if self.can_mend:
            self.things(check, players)
        for finding in check.findings:
            i = finding.key
            for slot in finding.wrong:
                if finding.kind == "supplies":
                    if (i not in check.apart.get(slot, ()) or check.again(before, ("bombs", i, slot))
                            or check.again(before, ("ropes", i, slot))):
                        counts.setdefault(slot, {})[str(i)] = [*finding.right, 0]
                elif finding.kind == "health" and check.again(before, ("health", i, slot)):
                    has = check.reports[slot].supplies[i]
                    counts.setdefault(slot, {}).setdefault(str(i), [has[0], has[1], 0])[2] = finding.right
                elif finding.kind == "gold" and check.again(before, ("gold", i, slot)):
                    gold.setdefault(slot, {})[str(i)] = finding.right
                elif (finding.kind == "place" and before is not None and i in before.apart.get(slot, ())
                        and slot not in taking and self.same_floor(check.s, slot)):
                    places.setdefault(slot, {})[str(i)] = list(finding.right)
        for kind, field, told in (("sup", "p", counts), ("gold", "m", gold), ("put", "w", places)):
            for slot, rows in sorted(told.items()):
                check.orders.append((slot, {"k": kind, "s": check.s, "f": check.f,
                                            "to": [slot] if kind == "sup" else slot, field: rows}))
                self.ordered(kind, slot, check.s, check.f)

    def same_floor(self, s: int, slot: int) -> bool:
        """Did this game build the floor that the room goes by, as far as anybody knows? On
        another one a spelunker cannot be put where the others have it."""
        here = self.floors.get(s, {})
        return "right" not in here or here.get(slot, here["right"]) == here["right"]

    # -- between two players' games

    def fixing(self, s: int) -> "Repairs | None":
        """The record of who puts whom right on that floor. None: it is not the one anybody is on."""
        if s > self.repairs.s:
            self.repairs = Repairs(s)
        return self.repairs if s == self.repairs.s else None

    def sound(self, s: int, slot: int) -> bool:
        """Can this game give or take anything now?"""
        return slot not in self.absent and self.same_floor(s, slot)

    def repair(self, check: Check, before: "Check | None", players: list[int]) -> set[int]:
        """What no difference puts right: a spelunker that is dead on one game only, cursed, holding or
        wearing something else there, or standing where no distance leads to. That game takes them
        from one that has them right, exactly as they are there on a frame just ahead, and waits
        there until it has them. Returns who does.

            life   at once
            kit    curse, poison, held thing and power-ups, at two checks in a row
            place  at two in a row where no distance is the answer, at three where one was tried

        A game that gives takes nothing meanwhile, and the other way round: two that wait for each
        other wait for nothing. Where the giver has something wrong itself, `who` names the ones
        that are taken. After three times for the same reason it is left as it is until a check
        finds it right (or, if every player has AUTO RESYNC FLOOR on, the floor starts again)."""
        fix = self.fixing(check.s)
        if fix is None:
            return set()
        wrong: dict[int, list[tuple[str, int]]] = {}  # slot -> what no difference puts right there
        bad: dict[int, set[tuple[str, int]]] = {n: set() for n in players}
        fix.bad = bad
        rights = {}
        for finding in check.findings:
            i = finding.key
            for slot in finding.wrong if finding.kind not in ("gold", "world") else ():
                bad[slot].add((finding.kind, i))
                if finding.kind == "life":
                    wrong.setdefault(slot, []).append(("life", i))
                elif finding.kind == "kit":
                    check.kits.setdefault(slot, set()).add(i)
                    if before is not None and i in before.kits.get(slot, ()):
                        wrong.setdefault(slot, []).append(("kit", i))
            if finding.kind == "place":
                rights[i] = finding
        odd = {slot: sorted(keys) for slot, keys in check.apart.items()}
        if not check.alike and not any(x.kind in ("life", "health", "place") for x in check.findings):
            hashes = {n: check.reports[n].hash for n in players}
            finding = self.rules.settle("place", 0, hashes, [n for n in players if not check.reports[n].suspect],
                                        self.rules.time(check.s, check.f))
            for slot in finding.wrong if finding else ():
                odd[slot] = [0]  # something that only the hash has
                bad[slot].add(("place", 0))
        for slot, keys in odd.items():
            rows = check.rows[slot] = 1 + (before.rows.get(slot, 0) if before is not None else 0)
            far = any(i in rights and beyond(rights[i].right, rights[i].values[slot]) for i in keys)
            if not any(why == "life" for why, _ in wrong.get(slot, ())) and (rows >= 3 or rows == 2 and far):
                wrong.setdefault(slot, []).extend(("place", i) for i in keys)
        for slot in players:
            off = {why for why, _ in bad[slot]} & {"life", "kit", "place"}
            fix.tries[slot] = {why: n for why, n in fix.tries.get(slot, {}).items() if why in off}
            if not off:
                fix.told.pop(slot, None)
            if any(check.reports[slot].alive(i) for i in range(1, 5)):
                fix.outs.pop(slot, None)
        giving = {take.giver for take in fix.takes.values()}
        for slot in sorted(wrong, key=lambda n: (wrong[n][0][0] != "life", n)):
            if slot in giving or slot in fix.takes or not self.sound(check.s, slot):
                continue
            due = [x for x in wrong[slot] if fix.tries[slot].get(x[0], 0) < TAKE_TRIES]
            if not due or fix.told.get(slot, 0) >= TAKE_TELLS:
                self.no_more_takes(check, players, slot, bad)
                continue
            # all at once, or else the first of them that somebody has right
            for some in [due] + [[x for x in due if x[0] == why] for why in ("life", "kit", "place")]:
                giver = self.giver(check, players, slot, some, bad) if some else None
                if giver is not None:
                    who = sorted({i for _, i in some if i}) if bad[giver] else None
                    check.orders.append((slot, self.tell_take(fix, slot, giver, {why for why, _ in some}, check.f, check.f, who)))
                    giving.add(giver)
                    break
        return set(fix.takes)

    def giver(self, check: Check, players: list[int], slot: int, due: list, bad: dict) -> "int | None":
        """Whose spelunkers are right in all of `due`: rather one's that has nothing wrong at all, then
        one's that has not just come in, the room host's, the lowest slot's. They come along with
        all that they have, so one that has something else about them wrong is asked for a life only."""
        there = self.rules.there(players, self.rules.time(check.s, check.f))
        whose = {i for _, i in due}  # 0: all of them
        spoilt = {n: any(0 in (i, *whose) or i in whose for _, i in bad[n]) for n in players}
        life = all(why == "life" for why, _ in due)
        fit = [(spoilt[n], bool(bad[n]), n not in there, n != self.rules.host, n) for n in players
               if n != slot and n not in self.repairs.takes and self.sound(check.s, n)
               and not check.reports[n].suspect and not bad[n] & set(due) and (life or not spoilt[n])]
        return min(fit)[-1] if fit else None

    def tell_take(self, fix: Repairs, slot: int, giver: int, why: set[str], f: int, since: int, who=None) -> dict:
        """The order to take another game's spelunkers. `f`: as of when its own were seen wrong."""
        fix.told[slot] = fix.told.get(slot, 0) + 1
        fix.takes[slot] = Take(giver, why, since)
        fix.givers.setdefault(slot, set()).add(giver)
        self.ordered("take", slot, fix.s, f)
        order = {"k": "take", "s": fix.s, "f": f, "to": [slot], "from": giver}
        return dict(order, who=who) if who else order

    def no_more_takes(self, check: Check, players: list[int], slot: int, bad: dict):
        """It was tried often enough. What is left is the next door, or the floor from its start. That is
        not for somebody who has just come in: what they lack did not come across, and would not then."""
        again = (all(check.reports[n].auto for n in players) and check.s not in self.reloaded and self.asked is None
                 and not self.is_new(slot, check.s))
        whose = self.giver(check, players, slot, sorted(bad[slot]), bad) if again else None
        if slot not in self.repairs.said:
            self.repairs.said.add(slot)
            self.tell(f"at {check.s}:{check.f} the spelunkers on slot {slot} do not stay right: left as they are"
                      + (" until the next floor" if whose is None else ", and the floor is started again"))
        if whose is not None:
            self.send_again(check.s, whose, [slot])

    def things(self, check: Check, players: list[int]):
        """The rest of the world: monsters, items, blocks. Of each kind that the games do not have
        alike one whose game goes for the room is told who differs, and who does not. It does what
        the simulation server's game does with that: it asks them which, and tells them what to do
        about it if it is the same at two looks in a row (module.onApart). What all the others have
        otherwise than it has it puts right on itself, but for those in `x`: they have no say."""
        fix = self.fixing(check.s)
        if fix is None:
            return
        differ = {x.key: x for x in check.findings if x.kind == "world"}
        for k in [k for k in fix.named if k not in differ and ("world", k) not in check.open
                  and all(k in check.reports[n].world for n in players)]:
            del fix.named[k]
        for k, finding in differ.items():
            alike = [n for n in finding.values if n not in finding.wrong and self.sound(check.s, n)]
            other = [n for n in finding.wrong if self.sound(check.s, n)]
            honest = [n for n in alike if not check.reports[n].suspect]
            if not honest or not other:
                continue
            there = self.rules.there(alike + other, self.rules.time(check.s, check.f))
            honest = [n for n in honest if n in there] or honest
            whose = self.rules.host if self.rules.host in honest else honest[0]
            fix.named[k] = whose, set(other)
            order = {"k": "apart", "s": check.s, "f": check.f - CHECK_EVERY + k * WORLD_STEP, "g": k, "to": whose,
                     "of": other, "as": [n for n in alike if n != whose]}
            silent = [n for n in other + alike if check.reports[n].suspect or n not in there]
            check.orders.append((whose, dict(order, x=silent) if silent else order))

    def out(self, slot: int, s: int, f: int) -> None:
        """Everybody is dead on this game since frame `f`. Its engine ends the run there within a
        few seconds, so if it is so on this game alone it cannot wait for a check."""
        fix = self.fixing(s) if self.judging and self.can_take and slot in self.players and self.near(slot, s, f) else None
        if fix is None:
            return
        take = fix.takes.get(slot)
        if take is not None:
            if f < take.at if take.at is not None else self.at.get(slot, (0, 0)) <= (s, take.since + WIPE_ASKS):
                return  # that is being put right
            del fix.takes[slot]
        fix.outs.setdefault(slot, f)

    def wiped(self) -> list[tuple[int, dict]]:
        """Somebody has said `out`. Once the others have had the time to say the same, it is known on
        which games everybody is dead, and decided as at a check. Whoever takes takes all, so rather
        from a game that had nothing wrong at the last check (`giver`). Returns whom to tell what."""
        fix, orders = self.repairs, []
        out = [n for n in self.players if n in fix.outs]
        living = [n for n in self.players if n not in fix.outs and self.sound(fix.s, n)]
        if not out or not living:
            return orders
        since = max(fix.outs[n] for n in out)
        if any(self.at.get(n, (0, 0)) < (fix.s, since + WIPE_SAYS + WIPE_HEARD) for n in living):
            return orders
        alive, _ = self.rules.alive({n: n in living for n in out + living}, self.rules.time(fix.s, since))
        wrong, right = (out, living) if alive else (living, [n for n in out if self.sound(fix.s, n)])
        there = self.rules.there(right, self.rules.time(fix.s, since))
        right = sorted((bool(fix.bad.get(n)), n not in there, n != self.rules.host, n) for n in right
                       if not fix.busy(n, since))
        fix.outs = {}
        for slot in wrong if right else ():
            if (not fix.busy(slot, since) and fix.told.get(slot, 0) < TAKE_TELLS
                    and fix.tries.get(slot, {}).get("life", 0) < TAKE_TRIES):
                orders.append((slot, self.tell_take(fix, slot, right[0][3], {"life"}, since,
                                                      self.at.get(slot, (0, since))[1])))
        if orders:
            self.tell(f"at {fix.s}:{since} everybody is dead on slot {'+'.join(map(str, out))} only: told "
                      + ", ".join(told(slot, d) for slot, d in orders))
        return orders

    def between(self, slot: int, d: dict) -> bool:
        """A message from one player's game to another's (`to`). Does it follow from what was said here?
        Only then it goes there. All of them name the floor (`s`), and the question or order (`n`).

            want  who takes asks whom it was told to take from, for its spelunkers on frame `f`
            have  ...and gets them, or another frame, or that it is not possible (`gone`)
            ask   whose game goes for the room in one kind of thing (`g`) asks who differs
            ans   ...and is told what they have
            mend  ...and tells them what to do. With `l` it is what was asked for with `lend`
            lend  where all the others have something otherwise: it asks one of them for it"""
        kind, to = d["k"], d["to"]
        fix = self.repairs
        if not self.judging or d["s"] != fix.s or slot == to or not {slot, to} <= set(self.players):
            return False
        if kind == "want":
            if to not in fix.givers.get(slot, ()) or fix.busy(to, d["f"]) or to in self.absent:
                return False
            take = fix.takes.get(slot)
            if take is None or take.giver != to or take.given and take.n != d["n"]:
                take = fix.takes[slot] = Take(to, (), d["f"])  # once more, a while after a life was changed
            take.n, take.at = d["n"], d["f"] if take.n != d["n"] else max(take.at, d["f"])
            return True
        if kind == "have":
            take = fix.takes.get(to)
            if take is None or take.giver != slot or take.n != d["n"]:
                return False
            if "gone" in d:
                del fix.takes[to]
            elif "f" in d:
                take.at = d["f"]
            if "p" in d and not take.given:
                take.given = True
                fix.told.pop(to, None)
                for why in take.why:
                    fix.tries.setdefault(to, {})[why] = fix.tries.get(to, {}).get(why, 0) + 1
                self.tell(f"at {fix.s}:{d['f']} slot {to} takes the spelunkers of slot {slot}")
            return True
        whose, other = fix.named.get(d["g"], (0, ()))
        if kind == "ans":
            return whose == to and slot in other
        if kind == "mend" and d.get("l") == 1:
            if fix.lent.get((to, d["n"])) != (slot, d["g"]):
                return False
        elif whose != slot or to not in other:
            return False
        if kind == "lend":
            fix.lent[slot, d["n"]] = to, d["g"]
        elif kind == "mend":
            self.ordered("mend", to, fix.s, self.rules.far)
            self.tell(f"at {fix.s}:{d['f']} slot {slot} has {len(d['o'])} of the {WORLD_KINDS[d['g'] - 1]} put right"
                      f" on slot {to}")
        return True

    def compare(self, check: Check):
        """The simulation server's game has reported the same frame: does it stand where the
        room would go by the players alone?"""
        r = check.reports.get(SERVER_GAME)
        if r is None or not check.done or check.compared:
            return
        check.compared = True
        self.count("server")
        ours = next((check.reports[n] for n in self.roster if n in check.reports), None)
        if check.alike and ours is not None:
            other = unlike(ours, r)
            if other:
                self.tell(f"at {check.s}:{check.f} the players' games have everything alike, and the server's has {other}")
            else:
                self.count("server_alike")
            return
        sides = []
        for finding in check.findings:
            has = server_has(check, finding, r)
            if has is not None:
                self.count("same" if has else "other")
                if finding.even:
                    self.count("even_same" if has else "even_other")
                sides.append(f"{label(finding)} {'as the referee' if has else 'otherwise'}")
        if sides:
            self.tell(f"at {check.s}:{check.f} the server's game had " + ", ".join(sides))

    def join(self, slot: int, s: int):
        """A player comes into the run on screen `s`. They have the world from somebody else's game,
        and what did not come across they all lack alike: for a while they have no say (`Rules.there`)."""
        for kept in (self.floors, self.names):
            for here in kept.values():
                here.pop(slot, None)  # of an earlier try, or of whoever had that slot: not where they are now
        if slot not in self.players:
            self.players = sorted([*self.players, slot])
        if slot not in self.roster:
            self.roster = sorted([*self.roster, slot])
        self.new[slot], self.at[slot] = s, (s, 0)
        self.rules.new[slot] = self.rules.time(s, 0)

    def is_new(self, slot: int, s: int) -> bool:
        return slot in self.new and s <= self.new[slot] + NEW_SCREENS

    def left(self, slot: int) -> "list[Check]":
        """A player is out of the run. What waited for them alone is judged without them."""
        if slot not in self.players:
            return []
        self.players.remove(slot)
        self.new.pop(slot, None)
        self.at.pop(slot, None)
        self.repairs.left(slot)
        if self.rules.host == slot and self.players:
            self.rules.host = min(self.players)
        if self.asked == slot:
            self.ask_another()
        for s in sorted(self.floors):
            self.try_floor(s)
        # Of two who are taken out at once the other one was still there a line ago. Not again
        # when they are back.
        self.astray = [n for n in self.astray if n in self.players]
        return [c for c in map(self.try_check, [self.checks[key] for key in sorted(self.checks)]) if c is not None]

    # -- doors

    def view(self, slot: int, s: int, view: View):
        """A player's game wants to leave transition `s`, and says what it would load."""
        if slot in self.players and self.near(slot, s, 0):
            self.views.setdefault(s, {}).setdefault(slot, view)
            for old in [n for n in self.views if n < s - 2]:
                del self.views[old]

    def door(self, s: int, said: View | None = None) -> list[Finding]:
        """Transition `s` is over. What the players' views come to, and what the simulation
        server's game decided (`said`, None: nothing)."""
        views = {slot: v for slot, v in self.views.pop(s, {}).items() if slot in self.players}
        if not views:
            return []
        self.rules.taken = {n: take.giver for n, take in self.repairs.takes.items() if take.given}
        findings = judge_door(views, self.rules)
        self.count("doors")
        first = views[min(views)]
        if self.floor_name is None and first.origin is not None:
            self.floor_name = "{}-{}".format(*first.origin)
        room = {(x.kind, x.key): x.right for x in findings}
        self.next_name = named(room.get(("to", 0), first.to))
        lead = f"the door to {self.next_name} (screen {s})"
        silent = [n for n in self.players if n not in views]
        if silent:
            self.tell(f"{lead}: slot {'+'.join(map(str, silent))} did not say what it would load")
        if findings:
            self.tell(f"{lead}: " + "; ".join(map(describe, findings)))
        elif not silent:
            self.count("doors_alike")
        if said is not None:
            self.count("server_doors")
            other = [name for name, ok in self.door_like(views, room, said) if not ok]
            if other:
                self.tell(f"{lead}: the server's game decided otherwise on " + ", ".join(other))
            else:
                self.count("server_doors_alike")
        return findings

    def decide(self, s: int) -> dict:
        """Everybody is done with transition `s`. What all of them load now, as the games take it
        (`floor_go`): the floor, its seed and the run's time, and of what the spelunkers bring only
        what the games do not have alike. `skip` alone lets them go with what they have: nobody has
        said what they would load, or it is no floor."""
        views = {slot: v for slot, v in self.views.get(s, {}).items() if slot in self.players}
        findings = self.door(s)
        right = {(x.kind, x.key): x.right for x in findings}
        to = right.get(("to", 0), views[min(views)].to) if views else ()
        seed = right.get(("seed", 0), next((v.seed for v in views.values() if v.seed is not None), None))
        if len(to) != 3 or seed is None:
            return {"skip": 1}
        out = {"w": to[0], "l": to[1], "t": to[2], "a": seed[0], "b": seed[1]}
        time = right.get(("time", 0), next((v.time for v in views.values() if v.time is not None), None))
        if time is not None:
            out["tt"] = time
        for kind in ("kit", "gear"):
            rows = {str(i): list(v) for (k, i), v in right.items() if k == kind}
            if rows:
                out[kind] = rows
        for slot in sorted({n for x in findings for n in x.wrong}):
            self.ordered("door", slot, self.rules.screen, self.rules.far)
        return out

    @staticmethod
    def door_like(views: dict[int, View], room: dict, said: View):
        """Each thing at a door, and whether the simulation server's game decided what the room
        would go by."""
        to = room.get(("to", 0), views[min(views)].to)
        yield "the destination", to == said.to or len(to) == len(said.to) == 1
        seed = room.get(("seed", 0), next((v.seed for v in views.values() if v.seed is not None), None))
        if None not in (seed, said.seed):
            yield "the seed", seed == said.seed
        time = room.get(("time", 0), next((v.time for v in views.values() if v.time is not None), None))
        if None not in (time, said.time):
            yield "the run's time", time == said.time
        for i in range(1, 5):
            for kind in ("kit", "gear"):
                theirs = getattr(said, kind).get(i)
                ours = room.get((kind, i), next((getattr(v, kind)[i] for v in views.values()
                                                 if i in getattr(v, kind)), None))
                if theirs is not None and ours is not None:
                    yield f"p{i}'s {kind}", ours == theirs

    # -- floors

    def built(self, slot: int, p: dict) -> "Finding | None":
        """A game's fingerprint of a floor it has just built (`worldchk`)."""
        s, e = p.get("s"), p.get("e")
        if not (whole(s, 1, 0x7fffffff) and whole(e, 0, 2**53)
                and (slot in self.players or slot == SERVER_GAME) and self.near(slot, s, 0)):
            return None
        if s > self.level:
            self.floor_over(s)
            self.level = s
            self.asked = None  # they are past it: what comes now is about something else
        here = self.floors.setdefault(s, {})
        if slot in here:
            return None
        here[slot] = e
        name = p.get("fl")
        if isinstance(name, list) and len(name) == 3 and all(whole(n, 0, 255) for n in name):
            self.names.setdefault(s, {})[slot] = tuple(name)
        for kept in (self.floors, self.names):
            for old in [n for n in kept if n < s - 2]:
                del kept[old]
        return self.try_floor(s)

    def try_floor(self, s: int) -> "Finding | None":
        """Every player's fingerprint is in? Then say whether they built the same floor. Nobody asks
        those who have just come in: they get what the others have, and one of them with another floor
        is out of the run again (`take_out`). It is no reason to load anybody else's once more."""
        here = self.floors.get(s)
        old = [n for n in self.players if not self.is_new(n, s)]
        if here is None or len(self.players) < 2 or any(n not in here for n in old or self.players):
            return None
        finding = None
        if "right" not in here:
            old = old or self.players
            finding = self.rules.settle("floor", 0, {n: here[n] for n in old}, old, self.rules.time(s, 0))
            here["right"] = here[old[0]] if finding is None else finding.right
            self.count("floors")
            if finding is None:
                self.count("floors_alike")
            else:
                self.tell(f"screen {s} came out differently: " + describe(finding))
                if self.judging:
                    self.load_again(s, finding)
        if SERVER_GAME in here and "compared" not in here:
            here["compared"] = True
            self.count("server_floors")
            if here[SERVER_GAME] == here["right"]:
                self.count("server_floors_alike")
            else:
                self.tell(f"screen {s} came out differently on the server's game: {here[SERVER_GAME]}, "
                          f"and {here['right']} on the players'")
        right = here["right"] if self.judging else here.get(SERVER_GAME)
        for n in self.players:
            if self.is_new(n, s) and n in here and right not in (None, here[n]) and n not in self.astray:
                self.astray.append(n)
                self.tell(f"screen {s} came out differently for slot {n}, who has just come in: {here[n]}, "
                          f"and {right} for the others")
        return finding

    def take_out(self) -> list[int]:
        out, self.astray = self.astray, []
        return out

    def newest_floor(self):
        """The newest floor is judged once more: the simulation server's game, which had to put it
        right, is gone. Not if anybody is through its door already, or if it was sent again."""
        s, here = self.level, self.floors.get(self.level, {})
        if max(self.rules.screen, self.next_screen) > s:
            return
        self.try_floor(s)  # (that one had not said whether somebody who has just come in is on it)
        old = [n for n in self.players if not self.is_new(n, s)]
        prints = {n: here[n] for n in old if n in here}
        if len(prints) < max(2, len(old)):
            return
        finding = self.rules.settle("floor", 0, prints, old, self.rules.time(s, 0))
        if finding is not None:
            here["right"] = finding.right
            self.load_again(s, finding)

    def load_again(self, s: int, finding: Finding):
        """The games stand on different floors. No piece of one can be put right, so all load it
        once more, with what a game that is right has (`reload`, for whoever runs this). The
        world host's if it is one of them: the others follow it in more than this.

        Once for a floor. One that comes out differently again has a cause that does not go
        along, such as what a mod keeps for itself, and after two of those there is no more of
        it in this run: it costs everybody a load each time and mends nothing."""
        if self.asked is not None and self.asked_for[0] == s:
            return
        if s in self.reloaded:
            if s not in self.vain and not self.came_in_with_another(s):
                self.vain.add(s)
                self.tell(f"screen {s} was loaded again and still came out differently" + (
                    ": no floor is loaded again in this run any more" if len(self.vain) >= RELOADS_IN_VAIN else ""))
            return
        right = [n for n in sorted(finding.values) if n not in finding.wrong]
        whose = self.rules.host if self.rules.host in right else right[0]
        if len(self.vain) < RELOADS_IN_VAIN:
            self.send_again(s, whose, finding.wrong)

    def came_in_with_another(self, s: int) -> bool:
        """Those who were here from the start stand on one and the same floor, and somebody who came into
        the run at a door does not, though all have loaded it from the same: what a mod keeps of the
        run did not come across with them, and shows only now. They are out, and the rest play on."""
        here = self.floors.get(s, {})
        old = {here[n] for n in self.players if n in here and n not in self.new}
        odd = [n for n in self.players if n in self.new and n in here and here[n] not in old]
        if len(old) != 1 or not odd:
            return False
        here["right"], = old
        self.astray.extend(n for n in odd if n not in self.astray)
        self.tell(f"screen {s} was loaded again and still came out differently for slot "
                  + "+".join(map(str, odd)) + ", who came into this run at a door")
        return True

    def send_again(self, s: int, whose: int, wrong):
        """Everybody loads floor `s` once more, as this slot has it. For `wrong` it is a repair."""
        name = self.names.get(s, {}).get(whose)
        if name is None:
            return
        self.odd, self.unsent, self.wanted = set(wrong), set(), self.floors[s].get("right")
        self.ask(whose, name, s)
        self.tell(f"screen {s} is loaded again on every game, as it is on slot {whose}")
        for slot in wrong:
            self.ordered("floor", slot, s, 0)

    def ask(self, whose: int, name: tuple, s: int):
        far = self.rules.far if s == self.rules.screen else 0
        self.reload, self.asked, self.asked_for = (whose, name), whose, (s, far + SEND_FRAMES)

    def ask_another(self):
        """The one who was asked for the right floor is gone, or did not send it. The next one who
        stands on it is asked. Is there none, then any other, each of them once: one floor for all
        is worth more than which one it is. If none of it comes, they stay where they are, and
        what they build there is judged by the floor that was right at first."""
        slot, s = self.asked, self.asked_for[0]
        self.reload = self.asked = None
        self.unsent.add(slot)
        here, names = self.floors.get(s, {}), self.names.get(s, {})
        rest = [n for n in self.players if n in here and n in names]
        differ = len({here[n] for n in rest}) > 1
        can = [n for n in rest if n not in self.unsent]
        can = [n for n in can if n not in self.odd] or (can if differ else [])
        if can and (differ or self.odd & set(rest)):
            whose = self.rules.host if self.rules.host in can else can[0]
            here["right"] = here[whose]
            self.odd = {n for n in rest if here[n] != here[whose]} or self.odd
            self.ask(whose, names[whose], s)
            self.tell(f"screen {s} did not come from slot {slot}: it is loaded again as it is on slot {whose}")
        elif rest and not differ:
            here["right"] = here[rest[0]]  # one floor, whichever it is
        else:
            here["right"] = self.wanted

    def take_reload(self) -> "tuple[int, tuple] | None":
        out, self.reload = self.reload, None
        return out

    # -- what the simulation server's game says to the players

    def heard(self, kind: str):
        """A decision of the simulation server's game went out. It is counted and no more: what this
        one says beside it is what it would say if that game were not there. So nobody whom that
        game puts right counts as repaired by the rule for an even split."""
        for tally in (self.floor, self.total):
            tally.told[kind] = tally.told.get(kind, 0) + 1

    # -- summaries

    def end_floor(self) -> None:
        """A floor is over: sum it up, if there was anything to see."""
        for check in self.checks.values():
            if check.s <= (self.level or self.rules.screen):
                self.give_up(check)
        if self.floor:
            self.lines.append(self.floor.text(self.floor_name or f"screen {self.level or self.rules.screen}"))
        self.floor, self.said, self.level = Tally(), 0, 0
        self.floor_name, self.next_name = self.next_name, None

    def end(self) -> None:
        """The run is over."""
        self.end_floor()
        if self.total:
            self.lines.append(self.total.text("the whole run"))
        self.total = Tally()

    def take_lines(self) -> list[str]:
        out, self.lines = self.lines, []
        return out
