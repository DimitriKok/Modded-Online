"""Long evenings of up to four people in a room, as chance has it. People leave, their games crash, they come back or somebody else does, and one
run follows the other, with the camp in between or without it. Everybody has a PC of their own (save_pc.py), and the room goes by the rules of the relay.

What has to be so all the time: whoever begins a run is on the same as the others in it, it is the progress of who has the room, and
nobody's own has anything of somebody else's in it (`Party.begins`, `Party.check`). Whatever made two games differ before it, and whoever asks for it.
Some have reached so much that it takes a while until everybody has it, and the evening goes on meanwhile (`Party.meanwhile`). And now and then
nothing is heard of who has the room just then. The run waits until they are heard again or out of the room (`Party.falls_silent`). Some are in the camp
for the first time. That is over for all who are in a run that has begun through the main exit. Whoever comes in at a door is in it once they have gone through
another one or have been there for a while, and not if it does not work out before that (`Party.goes_on_with_them`).

`Party(seed).play()`. tests/test_whose_progress.py has some of them. For a thousand others: a loop over other seeds, some ten a second.
"""

from __future__ import annotations

import random
import re

from save_pc import FILES, SCRIPT, Room
from test_save_share import player

MODS = (FILES, SCRIPT)
GAME = ("shortcuts", "characters", "wins_normal", "tutorial_state")
MAIN, TUTORIAL, SHORTCUT = None, (1, 1, 1), (3, 1, 6)     # the doors of the camp. The first one ends the game's prologue (tests/test_prologue_ends.py)
KEPT_MS = 120_000   # PLACE_KEPT_S in server/server.py
OUT_MS = {True: 8000, False: 15_000}    # RUN_TIMEOUT_S and CLIENT_TIMEOUT_S: does whoever is not heard play?
NEVER = float("inf")


class Ranked(Room):
    """The bench's room as the relay runs it: whoever crashes has their slot and their rank again when they are back, and for two minutes somebody
    may be waited for. Everybody hears everything in the same order. `rough`: but not at the same time, and a lobby message can be lost, or
    the answer to who has just joined."""

    def __init__(self, dice, rough, *pcs):
        self.dice, self.rough, self.ms = dice, rough, 0
        self.ranks, self.places = {}, {}
        self.said, self.word = None, None
        Room.__init__(self, *pcs)

    @property
    def awaits(self):
        kept = [pc for pc, (_, when) in self.places.items() if self.ms - when < KEPT_MS]
        return bool(self.pcs) and any(self.ranks.get(pc, 1e9) < self.pcs[0].nth for pc in kept)

    @awaits.setter
    def awaits(self, _):
        pass

    def there(self):
        return [pc for pc in self.pcs if self.ms >= pc.quiet]

    def later(self, *seconds):
        """A moment from now, if the line is bad."""
        return self.ms + 1000 * (self.dice.choice(seconds) if self.rough else 0)

    def come(self, pc, slot=None, talk=True):
        kept = {other: at for other, (at, when) in self.places.items() if self.ms - when < KEPT_MS}
        free = [n for n in range(1, 5) if n not in [other.slot for other in self.pcs]]
        if not self.pcs and not kept:
            self.ranks = {}
        self.places.pop(pc, None)
        if kept.get(pc) in free:
            pc.slot = kept[pc]
        else:
            pc.slot = next((n for n in free if n not in kept.values()), free[0])
        self.arrives(pc)
        pc.nth, pc.queue, pc.stale, pc.inside, pc.heard = self.ranks.pop(pc, None) or self.arrivals, [], None, False, None
        pc.enters, pc.quiet = self.later(0, 0, 0, 0.3, 2), 0
        pc.leads, pc.first = False, None        # does their game know that they have the room, and since when?
        pc.rt.execute("sent, inRun, inRoom, Network.lobbyPlayers, Joins = {}, false, false, {}, nil")
        self.pcs.append(pc)
        self.pcs.sort(key=lambda one: one.nth)
        self.roster()
        if talk:
            self.talk()

    def answer(self, pc):
        """...to who has joined. What was said to them before it comes behind it, because they have not acknowledged that."""
        pc.inside = True
        pc.rt.eval("""function(slot) roster, inRoom, Network.slot, Network.lobbyPlayers = {}, true, slot, {}
            Network.lobbyN, Network.roomStarted, Network.awaitsHost = nil, nil, nil end""")(pc.slot)
        self.tell_roster(pc)
        if self.rough and self.dice.random() < 0.25:
            pc.stale = self.later(0.05, 0.2, 2)
        else:
            self.tell_lobby(pc)

    def lobby(self):
        for pc in self.pcs:
            if self.rough and self.dice.random() < 0.25:
                pc.stale = self.later(0.05, 0.05, 0.2, 2)       # (it is said again)
            else:
                self.tell_lobby(pc)

    def people(self):
        return [one.came for one in self.pcs]

    def tell_lobby(self, pc):
        self.said = (bool(self.running), self.awaits, [one.slot for one in self.pcs])
        if not pc.inside:
            return
        if self.ms < pc.quiet:
            pc.stale = pc.quiet
            return
        pc.stale, pc.heard = None, self.people()
        pc.leads = self.host is pc
        pc.rt.eval("lobby")(pc.slot, bool(self.running), *[one.slot for one in self.pcs])
        pc.rt.eval("function(...) for i, n in ipairs({ ... }) do Network.lobbyPlayers[i].n = n end end")(*[one.came for one in self.pcs])
        pc.rt.globals()["Network"]["awaitsHost"] = self.awaits

    def roster(self):
        slots = [one.slot for one in self.running]
        if slots and self.world not in slots:
            self.world = min(slots)
        for pc in self.pcs:
            if pc.inside and not any(kind == "start" for kind, _, _ in pc.queue):
                self.tell_roster(pc)
        self.lobby()

    def tell_roster(self, pc):
        pc.rt.eval("function(...) roster = {} for _, slot in ipairs({ ... }) do roster[slot] = true end end")(*[one.slot for one in self.running])
        pc.rt.globals()["worldHost"] = self.world

    def tells(self):
        line, self.line = self.line, []
        for one in line:
            for pc in self.pcs:
                pc.queue.append(one)
        for pc in self.pcs:
            if not pc.inside and self.ms >= pc.enters:
                self.answer(pc)
            if pc.inside and pc in self.there() and (not self.rough or self.dice.random() < 0.7):
                self.deliver(pc)

    def deliver(self, pc):
        if not pc.inside:
            self.answer(pc)
        while pc.queue:
            kind, payload, slot = pc.queue.pop(0)
            if kind == "start":
                house, slots, epoch, word = payload
                self.by_that_door(pc)       # (no other run begins before everybody has heard of this one)
                pc.rt.eval("begins_a_run")(epoch, pc.slot in slots, False, word, *slots)
                if pc.slot in slots:
                    pc.rt.eval("function(values) House.over() House.take(values) end")(pc.rt.table_from(house))
                self.tell_roster(pc)
                pc.tries = 2
            else:
                pc.rt.eval("function(kind, payload, slot) takes[kind](payload, slot) end")(kind, pc.rt.table_from(payload), slot)

    def talk(self, rounds=12, frames=2, ms=16):
        for _ in range(rounds):
            self.ms += frames * ms
            now = (bool(self.running), self.awaits, [one.slot for one in self.pcs])
            if self.pcs and now != self.said:
                self.lobby()
            for pc in self.pcs:
                if pc.quiet == NEVER:
                    continue
                pc.frames(frames, ms)
                pc.first = (pc.first or self.ms) if pc.leads else None
                if pc.stale is not None and self.ms >= pc.stale:
                    self.tell_lobby(pc)
            self.hears()
            self.tells()

    def settle(self):
        """Everything that is under way has come."""
        rough, self.rough = self.rough, False
        for pc in self.pcs:
            self.deliver(pc)
        self.lobby()
        self.talk(6)
        self.rough = rough

    def start(self, who, at=MAIN):
        """The relay has said that a run begins, and by which door. That is one of the things that come to everybody in their order."""
        if self.rough:
            self.talk(self.dice.choice([0, 0, 1, 3]))
        else:
            self.hears()
        self.running = [pc for pc in who if pc in self.pcs]
        self.world = self.host.slot if self.host in self.running else min(pc.slot for pc in self.running)
        house = list(next(pc for pc in self.running if pc.slot == self.world).rt.eval("House.own()").values())
        self.epoch += 1
        self.at, self.word = at, self.counts()
        self.line.append(("start", (house, [pc.slot for pc in self.running], self.epoch, self.word), 0))
        for pc in self.pcs:
            if pc.quiet != NEVER:
                pc.quiet = 0        # (it hears of the run a moment later, and what it had to say till then comes too late)
        self.tells()
        for _ in range(self.dice.randrange(3) if self.rough else 0):
            self.talk(1)
        for pc in self.pcs:
            if pc.quiet != NEVER:
                self.deliver(pc)
        self.lobby()

    def over(self):
        self.running = []
        for pc in self.pcs:
            self.deliver(pc)
            pc.rt.globals()["inRun"] = False
        self.roster()

    def door(self, pc, tries=1):
        first = next(one for one in self.running if one.slot == self.world)
        pc.rt.globals()["Joins"] = pc.rt.table_from({"left": tries, "doors": pc.rt.table()})
        house = list(first.rt.eval("House.own()").values())
        first.rt.execute("SaveShare.beforeJoin()")
        self.hears()
        self.tells()
        self.deliver(pc)
        self.by_that_door(pc)
        pc.rt.eval("begins_a_run")(self.epoch, True, True)
        pc.rt.execute("Joins.arriveAt = floors + 1")
        pc.rt.eval("function(values) House.over() House.take(values) end")(pc.rt.table_from(house))
        self.running.append(pc)
        self.roster()

    def leave(self, pc, crash=False):
        if crash:
            self.places[pc], self.ranks[pc] = (pc.slot, self.ms), pc.nth
        self.pcs.remove(pc)
        self.running = [one for one in self.running if one is not pc]
        if not crash:
            pc.rt.execute("SaveShare.restoreOwn(); inRoom, inRun, Joins, Network.lobbyPlayers = false, false, nil, {}")
            pc.frames(2)
        self.roster()


class Party:
    """What somebody has reached themselves is in their `mine` and `game`. `rough`: see Ranked. `log` has the story, and an error says it."""

    def __init__(self, seed, rough=None):
        self.dice = dice = random.Random(seed)
        self.rough = dice.random() < 0.5 if rough is None else rough
        self.people = [player(n) for n in range(1, 5)]
        for n, pc in enumerate(self.people, 1):
            pc.n, pc.crashed, pc.tries, pc.since, pc.waits, pc.at, pc.new = n, False, 2, -1e9, False, "CAMP", False
            pc.mine = {FILES: "hdmod of player %d" % n, SCRIPT: "randomizer of player %d" % n}
            pc.game = {"shortcuts": 3 + n, "characters": 100 + n, "wins_normal": n, "tutorial_state": dice.choice([0, 1, 2, 3, 4, 4])}
            pc.gets(tutorial_state=pc.game["tutorial_state"])
            pc.rt.execute("gameSaves()")
            size = dice.choice([0, 0, 3000, 9000, 20_000])
            if size > 0:
                pc.mine[SCRIPT] += ", %d bytes" % size + "." * size
                pc.reach(SCRIPT, pc.mine[SCRIPT])
                pc.go("CAMP")
        self.log, self.count, self.askers, self.silent = [], 0, set(), None
        order = dice.sample(self.people, 4)
        self.room = Ranked(dice, self.rough, *order[:dice.randrange(2, 5)])
        for pc in self.room.pcs:
            pc.go("CAMP")
        self.say("in the room: %s" % self.names(self.room.pcs))
        self.settled()

    # ------------------------------------------------------------ what is so

    def say(self, what):
        self.log.append("%6.1f s  %s" % (self.room.ms / 1000 if hasattr(self, "room") else 0, what))

    def names(self, pcs):
        return ", ".join("%d in slot %d%s" % (pc.n, pc.slot, "*" if pc.borrowing else "") for pc in pcs)

    def on(self, pc):
        return {name: pc.reached(name) for name in MODS}

    def values(self, pc):
        return {name: pc.value(name) for name in GAME}

    def settled(self):
        self.room.settle()
        self.check()

    def soon(self):
        """After whatever has happened, as much time as it happens to be."""
        if self.rough:
            self.room.talk(self.dice.choice([0, 1, 2, 5, 12]))
        else:
            self.room.talk(12)
        self.check()

    def check(self):
        """Nobody's own progress has anything of somebody else's in it, and none of it is lost."""
        for pc in self.people:
            pc.fine()
            for name in MODS:
                has = pc.ours("save.dat.%s.mo_kept" % name)
                assert pc.mine[name].startswith(has), "player %d has %r on the disk, and has reached %r" % (pc.n, has, pc.mine[name])
        for pc in self.people:
            if pc not in self.room.pcs and not pc.crashed:
                self.at_home(pc)

    def at_home(self, pc):
        assert not pc.borrowing and self.on(pc) == pc.mine and self.values(pc) == pc.game, "player %d is by themselves on %s %s, and has %s %s" % (
            pc.n, self.on(pc), self.values(pc), pc.mine, pc.game)

    # ------------------------------------------------------------ what happens

    def play(self):
        try:
            for _ in range(self.dice.randrange(12, 30)):
                self.step()
            self.goes_home()
        except AssertionError as error:
            raise AssertionError(re.sub(r"\.{9,}", "...", "%s\n  %s" % (error, "\n  ".join(self.log[-26:])))) from error
        return self

    def step(self):
        room, dice = self.room, self.dice
        away = [pc for pc in self.people if pc not in room.pcs]
        can = ["waits"] * 2 + ["comes"] * (2 if away else 0) + ["leaves", "crashes"] * (len(room.pcs) > 1)
        if not room.pcs:
            can = ["comes"]     # (the last one's game was closed, and whoever had asked for a run has left)
        elif room.running:
            can += ["reaches"] * 3 + ["unlocks", "alone"] + ["restarts"] * 3 + ["ends"] + ["door"] * (4 if self.outside() else 0)
        else:
            can += ["starts"] * 4 + ["restarts", "camps"] * (2 if self.dead() else 0)
        can += ["buys"] * (2 if self.in_the_camp() else 0) + ["looks_around"] * (1 if self.in_the_camp() else 0)
        getattr(self, dice.choice(can))()
        self.soon()

    def outside(self):
        """Who could come in at the next door: they have to say READY for that."""
        room = self.room
        return [pc for pc in room.pcs if pc not in room.running and pc.tries > 0 and room.ms - pc.since >= 2500]

    def in_the_camp(self):
        return [pc for pc in self.room.pcs if pc not in self.room.running and pc.at == "CAMP" and pc.quiet != NEVER]

    def dead(self):
        """Who looks at the death screen."""
        return [pc for pc in self.room.pcs if pc not in self.room.running and pc.at == "DEATH"]

    def go(self, pc, screen):
        pc.go(screen)
        pc.at = screen

    def waits(self):
        long = self.dice.choice([1, 4, 4, 4, 125])
        self.say("%d s" % long)
        self.pause(long)

    def pause(self, seconds):
        if seconds > 20:
            self.room.talk(seconds // 5, 5, 1000)
        else:
            self.room.talk(seconds * 4, 10, 25)

    def comes(self):
        pc = self.dice.choice([pc for pc in self.people if pc not in self.room.pcs])
        if pc.crashed:
            pc.start(killed=True)
            pc.menu()
            pc.crashed = False
            now = self.on(pc)
            for name in MODS:
                assert pc.mine[name].startswith(now[name]), "player %d has %r after the crash, and had %r" % (pc.n, now[name], pc.mine[name])
            has, grows = self.values(pc), {"shortcuts": 0, "tutorial_state": 0}   # (what the game has not written yet is lost)
            assert {**has, **grows} == {**pc.game, **grows} and 3 + pc.n <= has["shortcuts"] <= pc.game["shortcuts"] and (
                has["tutorial_state"] <= pc.game["tutorial_state"]), "player %d has %s after the crash, and had %s" % (pc.n, has, pc.game)
            pc.mine, pc.game = now, has
        elif self.dice.random() < 0.4:
            self.count += 1
            name = self.dice.choice(MODS)
            pc.mine[name] += " +%d alone" % self.count
            pc.reach(name, pc.mine[name])
            pc.go("CAMP")
            self.at_home(pc)
        self.enters(pc)

    def enters(self, pc):
        """`waits`: a run is on, and they are not in the next one either before they have said READY."""
        pc.tries, pc.since, pc.waits = 2, self.room.ms, bool(self.room.running)
        self.room.come(pc, talk=False)
        self.say("%s comes%s" % (self.names([pc]), ", and has the room" if self.room.host is pc else ""))
        self.go(pc, "CAMP")

    def leaves(self, crash=False, who=None):
        pc = who or self.dice.choice(self.room.there())
        self.say("%s %s%s" % (self.names([pc]), "crashes" if crash else "leaves", ", who had the room" if self.room.host is pc else ""))
        pc.crashed, pc.new = crash, False
        ran = bool(self.room.running)
        self.room.leave(pc, crash)
        if not crash:
            self.at_home(pc)
        if ran and not self.room.running:
            for one in self.room.pcs:
                if one.rt.eval("place.screen ~= SCREEN.CAMP"):
                    self.go(one, "CAMP")

    def crashes(self):
        self.leaves(crash=True)

    def buys(self):
        """In the camp, also while the others play or look at the death screen."""
        pc, name = self.dice.choice(self.in_the_camp()), self.dice.choice(MODS)
        self.count += 1
        self.gets(pc, name, " +%d in the camp" % self.count)
        self.say("%s buys something in %s: +%d" % (self.names([pc]), name, self.count))

    def looks_around(self):
        """In the camp the game counts on by itself, up to the door that is unlocked. In somebody else's room that is none of theirs."""
        pc = self.dice.choice(self.in_the_camp())
        now = pc.value("tutorial_state")
        if now < 3:
            self.say("%s: the prologue goes on to %d" % (self.names([pc]), now + 1))
            pc.gets(tutorial_state=now + 1)
            if not pc.borrowing:
                pc.game["tutorial_state"] = now + 1

    def is_past_it(self, *pcs):
        """They are in a run that has begun by the camp's door `at`. `new`: whoever has come in later goes by the others'. Theirs is over once they are
        really in."""
        for pc in pcs:
            if self.room.at is MAIN:
                assert pc.value("tutorial_state") == 4, "player %d is in a real run, and in their prologue" % pc.n
                pc.game["tutorial_state"] = pc.game["tutorial_state"] if pc.new and pc.borrowing else 4

    def goes_on_with_them(self, pc):
        """They are in the run now, if they had come in at the last door."""
        if pc.new:
            pc.new = False
            self.is_past_it(pc)

    def gets(self, pc, name, more):
        now = pc.reached(name) + more
        if not pc.borrowing:
            pc.mine[name] = now
        pc.rt.eval("function(name, what) reached[name] = what end")(name, now)

    def reaches(self, who=None):
        self.count += 1
        name, who = self.dice.choice(MODS), who or self.room.running
        self.say("%s reach%s +%d in %s" % (self.names(who), "es alone" if who is not self.room.running else "", self.count, name))
        for pc in who:
            self.gets(pc, name, " +%d" % self.count)
        for pc in self.room.running:
            pc.go("TRANSITION")
            self.goes_on_with_them(pc)
            if not pc.borrowing:
                assert pc.ours("save.dat.%s.mo_kept" % name) == pc.mine[name], "player %d has reached something, and it is not on the disk" % pc.n
        for pc in self.room.running:
            pc.go("LEVEL")

    def alone(self):
        """On one game only: the two were not on the same, or somebody has changed a setting of the mod."""
        self.reaches([self.dice.choice(self.room.running)])

    def unlocks(self):
        self.say("%s unlock a shortcut" % self.names(self.room.running))
        for pc in self.room.running:
            now = min(pc.value("shortcuts") + 1, 10)
            pc.gets(shortcuts=now)
            if not pc.borrowing:
                pc.game["shortcuts"] = now

    def ends(self):
        """Some go to the camp at once, and others look at the death screen."""
        self.say("they die")
        ran = list(self.room.running)
        for pc in ran:
            pc.go("DEATH")
        self.room.over()
        for pc in ran:
            pc.at, pc.new = "DEATH", False
            if self.dice.random() < 0.5:
                self.go(pc, "CAMP")

    def camps(self):
        pc = self.dice.choice(self.dead())
        self.say("%s goes to the camp" % self.names([pc]))
        self.go(pc, "CAMP")

    def starts(self):
        """Whoever has the room presses START, once everybody is in the camp and ready."""
        room, asks = self.room, self.room.host
        for pc in self.dead():
            self.go(pc, "CAMP")
        while any(room.ms - pc.since < 1000 or not pc.inside for pc in room.pcs) or not asks.rt.eval(
                "Network.isHost() and Network.roomStarted == false"):
            room.talk(4)
            assert room.host is asks
        for pc in room.pcs:
            pc.waits = False
        self.begins("a run from the camp", asks, self.dice.choice([MAIN, MAIN, MAIN, TUTORIAL, SHORTCUT]))

    def restarts(self):
        """Anybody who is in the run, or looks at the death screen."""
        asks = self.dice.choice(self.room.running or self.dead())
        if self.dice.random() < 0.6:
            self.pause(self.dice.choice([1, 4]))
        self.begins("a quick restart", asks, self.room.at)

    def with_them(self):
        """Who is in the run that begins."""
        room = self.room
        for pc in room.pcs:
            if room.ms - pc.since >= 1000 and self.dice.random() < 0.7:
                pc.waits = False
        return [pc for pc in room.pcs if pc in room.running or not pc.waits]

    def meanwhile(self):
        """Something happens while a run is about to begin: whoever asks for it waits for the host's word, the relay has not heard of it yet, or it
        waits for somebody as well."""
        dice, room = self.dice.random(), self.room
        if dice < 0.25 and len(room.pcs) < 4:
            self.comes()
        elif dice < 0.4 and len(room.pcs) > 1:
            self.leaves(crash=dice < 0.33)
        elif dice < 0.55 and any(pc is not self.asks for pc in room.there()):
            one = self.dice.choice([pc for pc in room.there() if pc is not self.asks])
            self.say("%s asks for it too" % self.names([one]))
            self.askers.add(one)
        elif self.in_the_camp():
            self.buys()

    def goes_on(self, chance):
        """A moment of that time."""
        if self.dice.random() < (chance / 5 if self.silent else chance):
            self.meanwhile()
        if self.quiet_at is not None and self.room.ms >= self.quiet_at and self.asks is not self.room.host:
            self.falls_silent()
        self.room.talk(1)
        for one in self.askers & set(self.room.pcs):
            if one.quiet != NEVER:
                one.rt.eval("SaveShare.mayStart()")
        self.is_heard_again()
        self.look()

    def falls_silent(self):
        """Nothing is heard of whoever has the room, for some seconds. Or their game is closed, and the relay notices that when their time is over."""
        room, pc, self.quiet_at = self.room, self.room.host, None
        out = OUT_MS[pc in room.running]
        long = self.dice.choice([ms for ms in (2000, 4000, 7000, 14_000) if ms < out] + [NEVER])
        self.silent, pc.quiet = (pc, room.ms + out), room.ms + long
        self.say("   nothing is heard of %d%s" % (pc.n, ": the game is closed" if long == NEVER else " for %d s" % (long // 1000)))

    def is_heard_again(self, now=False):
        """...or out of the room. `now`: a run begins, or there will be none."""
        if self.silent is None:
            return
        pc, out = self.silent
        if pc.quiet == NEVER and (now or self.room.ms >= out):
            self.silent = None
            self.leaves(crash=True, who=pc)
        elif pc.quiet != NEVER and (now or self.room.ms >= pc.quiet):
            self.silent, pc.quiet = None, 0

    def look(self):
        """What whoever has the room was on in that time, one after the other, and whether that was somebody else's."""
        host = self.room.host
        now = host, self.on(host), host.borrowing
        if self.seen[-1:] != [now]:
            self.seen.append(now)

    def begins(self, what, asks, at):
        room = self.room
        self.say("%s of %s, asked for by %d%s%s" % (what, self.names(room.pcs), asks.n, "" if at is MAIN else ", by the door to %d-%d" % at[:2],
                                                   ", and somebody may be back" if room.awaits else ""))
        if asks in self.askers:
            room.talk(50)               # (what they had asked for has come to nothing)
        self.asks, self.askers, began, was_on = asks, set(), room.ms, bool(room.running)
        self.quiet_at = room.ms + self.dice.choice([0, 0, 0, 50, 150, 400]) if self.dice.random() < 0.2 else None
        while True:
            self.seen = []
            self.look()
            while asks in room.pcs and not asks.rt.eval("SaveShare.mayStart()"):
                assert room.ms - began < 60_000, "the run does not start"
                self.goes_on(0.04)
            host, awaits, heard = room.host, room.awaits, asks.heard
            if self.dice.random() < 0.15:
                self.meanwhile()        # it is on its way to the relay
            there = room.people()
            waits = asks in room.pcs and heard == there and self.dice.choice([0, 0, 0, 5, 30])
            for _ in range(waits or 0):
                self.goes_on(0.03)      # the relay waits for the server's game
            if asks not in room.pcs or was_on and not room.running:
                self.say("   that comes to nothing")
                self.is_heard_again(now=True)
                return
            elif heard == there and not set(room.people()) - set(there):
                break
            self.say("   the relay does not begin it, because whoever asks has not heard who is there" if heard != there else
                     "   somebody has come since, so it has to be asked for again")
            room.talk(30)
        took = room.ms - began
        lent = all(borrows for who, _, borrows in self.seen if who is host)
        room.start(self.with_them(), at)
        self.look()
        assert room.word or len(room.pcs) == 1, "nothing was said for it"
        self.is_heard_again(now=True)
        for pc in room.pcs:
            pc.new = False
        for pc in room.running:
            self.go(pc, "LEVEL")
            pc.waits = False
        self.is_past_it(*room.running)
        self.say("   now on it: %s after %.1f s" % (self.names(room.running), took / 1000))
        self.is_right(host, lent, awaits)

    def is_right(self, host, lent, awaits):
        """Who is in the run that has just begun is on the right progress. `host`: who had the room as all of theirs was there. `lent`: they were on
        somebody else's all the time that it took. `awaits`: somebody could be back then who had the room before them."""
        room = self.room
        has, values = [self.on(pc) for pc in room.running if pc is not room.host], [self.values(pc) for pc in room.running]
        assert all(one == has[0] for one in has) and all(one == values[0] for one in values), "they do not play on the same: %s %s" % (has, values)
        if room.host is not host:
            return  # it is gone as the run begins. (Then they play on theirs once more, or on that of the next one.)
        was = [on for who, on, _ in self.seen if who is host]
        late = has and has[0] != was[-1]
        assert not late or has[0] in was, "they play on something else than player %d has said: %s, not %s" % (host.n, has[0], was)
        assert not late or len(was) > 1, "player %d has reached nothing since" % host.n
        if has and host.borrowing:      # (what they reach since on their own stays theirs. On somebody else's they go by what they have said, too)
            assert self.on(host) == has[0], "player %d has said %s, and is on %s" % (host.n, has[0], self.on(host))
        if awaits and room.awaits and lent and len(room.pcs) > 1 and room.ms - (host.first or room.ms) < KEPT_MS:
            assert host.borrowing, "somebody may be back who had the room before player %d, and it is played on player %d's already" % (host.n, host.n)
        if not awaits and not room.awaits:
            assert not host.borrowing, "the room is player %d's, and they play on somebody else's" % host.n
            assert self.on(host) == host.mine, "not on what is player %d's" % host.n

    def door(self):
        room = self.room
        pc = self.dice.choice(self.outside())
        pc.tries -= 1
        pc.waits, pc.new = False, True
        for one in room.running:
            one.go("TRANSITION")
            self.goes_on_with_them(one)
        room.door(pc, tries=pc.tries)
        for one in room.running:
            self.go(one, "LEVEL")
        self.is_past_it(pc)
        others = [(self.on(one), self.values(one)) for one in room.running if one is not pc and one.slot == room.world]
        same = (self.on(pc), self.values(pc)) == others[0]
        self.say("%s comes in at a door, with %d more to try: %s" % (self.names([pc]), pc.tries, "on the same" if same else "on something else"))
        assert same or pc is room.host and not pc.borrowing and pc.tries > 0, "%s, and the others have %s" % ((self.on(pc), self.values(pc)), others)
        if self.dice.random() < (0.15 if same else 0.7):    # (their game can be too slow, whatever it is on)
            self.say("   and it does not work out")
            room.out(pc)
            pc.at, pc.new = "CAMP", False
        elif self.dice.random() < 0.3:
            self.say("   and they are there for a while")
            pc.rt.execute("played = 1200")
            pc.frames(2)
            self.goes_on_with_them(pc)

    def goes_home(self):
        """In the end everybody is on their own again."""
        self.room.settle()
        for pc in list(self.room.pcs):
            self.room.leave(pc)
            self.at_home(pc)
        self.check()
