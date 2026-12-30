"""Random evenings in a room, in which everybody does whatever a player can do, at any moment.

    python3 tests/evenings.py FROM TO [seconds]          the evenings of these numbers, begun within so many seconds
    python3 tests/evenings.py show N FROM_MS TO_MS       one of them, with what the games and the relay did and wrote down in that time
    python3 tests/evenings.py slow ...                   likewise, with machines that are too slow for the game, and lines that are gone for longer
    python3 tests/evenings.py [slow] troubles ...        likewise, with more of one kind of thing in them (MORE_OF): comings, restarts, troubles or server

All of it goes through the engine, as it does with theirs: Quick Restart, End Adventure, the main menu, the camp's door, dying, closing the game and starting it
again. (Whatever calls our own functions instead finds only what we have thought of.) Meanwhile packets get lost, doubled and overtaken, lines are gone, games
hang, and a floor comes out differently on one of them. In the end they do what people do who want to play together. Within LIMIT they have to be in one run, on
one floor that is the same on every game.

A number is one evening, as long as nothing in here changes. What was found has a test of its own elsewhere."""

from __future__ import annotations

import random
import sys
import time
import traceback

import pytest

import test_whose_progress as progress
import whole_game
from player_rooms import OTHER_FLOOR, Bench, bend_all, player_id
from test_joins import walks
from test_restart_at_a_door import PRESS
from test_restart_at_the_end import DOWN
from whole_game import FRAME

MENU, CAMP, LEVEL, TRANSITION, DEATH = 4, 11, 12, 13, 14
LIMIT = 200_000  # ms until they are together
LONG = 25  # s in which nobody in the run plays a frame are worth a look
STARTS_MS = 4000  # no game that was closed is there again any sooner
HALF = "draws every second frame only, and plays two at once"
MACHINES = ["quick"] * 4 + ["52 frames a second", "40 frames a second", "30 frames a second"] + [HALF] * 2
SKIPS = {"52 frames a second": 8, "40 frames a second": 3, "30 frames a second": 2, HALF: 2}  # every so manieth
COUNTS = """campLoads, wipeFrames = 0, 60
    set_callback(function() campLoads = campLoads + 1 end, ON.CAMP)"""
ACTS = ["restart"] * 3 + ["all restart"] + ["end adventure"] * 3 + ["menu", "leave"] + ["door"] * 2 \
    + ["die", "close", "line", "hang", "somebody new", "other floor", "server's game"]
MORE_OF = {
    # people come and go all the time
    "comings": ["somebody new"] * 5 + ["leave"] * 3 + ["menu"] * 4 + ["close"] * 3 + ["restart"] * 5 + ["door"] * 3 + ["end adventure"] * 3 + ["line"],
    # nobody wants to play the same run for long
    "restarts": ["restart"] * 8 + ["all restart"] * 4 + ["door"] * 4 + ["end adventure"] * 5 + ["die"] * 3 + ["line"] * 2 + ["somebody new", "hang", "close"],
    # everybody's machine and line are bad
    "troubles": ["close"] * 4 + ["line"] * 5 + ["hang"] * 5 + ["restart"] * 4 + ["die"] * 3 + ["door"] * 2 + ["end adventure"] * 2
                + ["other floor", "somebody new", "all restart"],
    # every room has a server's game, and it comes and goes
    "server": ["server's game"] * 6 + ["restart"] * 5 + ["all restart"] * 2 + ["die"] * 3 + ["end adventure"] * 3 + ["door"] * 3
              + ["line", "hang", "close", "somebody new", "leave", "menu"],
}


class Evening:
    def __init__(self, monkeypatch, number, slow=False, more_of=None):
        self.dice = d = random.Random(number)
        self.acts = MORE_OF.get(more_of, ACTS)
        self.machines = random.Random(f"machines {number}") if slow else None  # (dice of its own, so the evening is the same but for that)
        self.notes, self.look = [], None
        self.keeps, server, public = d.random() < 0.4, d.random() < 0.25 or more_of == "server", d.random() < 0.45
        players = d.choice([2, 3, 3, 4])
        # with a mod that builds its floors from what its player has reached, or without one
        self.room = room = progress.bench(monkeypatch, players, server, builds=True) if self.keeps \
            else Bench(monkeypatch, players=players, server=server)
        self.of_relay.public = public
        room.relay.push_lobby(self.of_relay)
        room.play = self.pad
        self.doors, self.closed, self.lines, self.dying = {}, [], [], 0
        self.to_spoil, self.spoilt = [], set()
        self.seen, self.stood, self.longest = set(), 0.0, (0.0, 0.0)
        for g in room.players:
            self.is_a_pc(g)
        self.note(f"{players} players, {'public' if public else 'private'}{', a mod that keeps something' if self.keeps else ''}"
                  f"{', a server game' if server else ''}")

    @property
    def of_relay(self):
        return self.room.relay.rooms[self.room.code]

    @property
    def on(self):
        return [g for g in self.room.players if not g.dead]

    def note(self, what):
        self.notes.append(f"{self.room.ms / 1000:8.2f} {what}")

    def is_a_pc(self, g):
        g.rt.execute(COUNTS)
        g.rt.execute("campMs, loadMs = %d, %d" % (self.dice.choice([0, 0, 0, 1500, 4000]), self.dice.choice([0, 0, 800, 3000])))
        g.machine = "quick" if self.machines is None else self.machines.choice(MACHINES)
        if g.machine != "quick":
            self.note(f"{g.port}'s machine: {g.machine}")

    def pad(self, n, g):
        """What this player holds."""
        screen = g["state.screen"]
        if self.doors.get(g, 0) > self.room.ms:
            return 32
        if screen == LEVEL and self.dying > self.room.ms and g["Network.isInRun()"]:
            return DOWN
        return walks(n, g) if screen in (LEVEL, TRANSITION) else 0

    # -- time

    def step(self):
        """One frame of 60 in a second. Slow machines leave some out."""
        room, twice = self.room, []
        for g in self.on:
            if g.machine != "quick" and g.frozen_until <= room.ms + FRAME:
                if room.steps % SKIPS[g.machine] == 0:
                    g.frozen_until = room.ms + FRAME + 0.5
                elif g.machine == HALF:
                    twice.append(g)
        room.step()
        for g in twice:
            if not g.dead and g["busyMs"] <= 0:
                # (what the player holds is there for this one too: the gate has written the first spelunker's into that field)
                g.rt.execute("state.player_inputs.player_slots[1].buttons_gameplay = pad; update_state()")

    def until(self, ms):
        room = self.room
        while room.ms < ms:
            self.step()
            if self.look is not None:
                self.look()
            for g in [g for g in self.to_spoil if not g["otherFloor"]]:
                self.to_spoil.remove(g)
                self.spoilt.add((g["Network.inputEpoch"], g.at[0] + 1))  # (it is being built: the screen before it still counts)
            if room.steps % 6 == 0:
                room.nobody_waits_for_nobody()
                inside = [g for g in self.on if g["Network.isInRun()"]]
                now = {(g.port, g.at) for g in inside}
                if not inside or now - self.seen:
                    self.stood = room.ms
                self.seen = now
                self.longest = max(self.longest, (room.ms - self.stood, self.stood))

    def moment(self):
        """Some time goes by, or it is until somebody's screen begins to change, or has."""
        d, room = self.dice, self.room
        kind = d.choice(["short", "short", "long", "goes", "goes", "comes", "comes"])
        if kind == "short":
            self.until(room.ms + d.uniform(0, 1200))
        elif kind == "long":
            self.until(room.ms + d.uniform(1000, 6000))
        else:
            end = room.ms + 9000
            while room.ms < end and not any(g["state.loading"] == (1 if kind == "goes" else 3) for g in self.on):
                self.until(room.ms + 1)
            for _ in range(d.randrange(0, 14)):
                self.until(room.ms + 1)

    # -- what they do

    def free(self):
        """Whose engine takes a button now: not in a load, and not between the update that has just begun to leave a screen and the next one."""
        return [g for g in self.on if g["busyMs"] <= 0 and g.frozen_until <= self.room.ms
                and not (g["state.loading"] == 1 and g["state.fade_timer"] == 8)]

    def act(self):
        d, room, what = self.dice, self.room, self.dice.choice(self.acts)
        free = self.free()
        if not free:
            return
        g = d.choice(free)
        screen, loading, inside = g["state.screen"], g["state.loading"], g["Network.isInRun()"]
        was = f"{what} on {g.port} (screen {screen}, loading {loading}{', in the run' if inside else ''}, at {g.at}, {g['Network.phase']})"
        if what == "restart" and screen in (LEVEL, TRANSITION, DEATH, CAMP):
            g.rt.execute(PRESS)
        elif what == "all restart":
            for one in free:
                if one["state.screen"] in (LEVEL, TRANSITION, DEATH) and one in self.free():
                    one.rt.execute(PRESS)
                    for _ in range(d.choice([0, 1, 4, 20])):
                        self.until(room.ms + 1)
        elif what == "end adventure" and screen in (LEVEL, DEATH) and loading in (0, 3):
            g.rt.execute("play_adventure()")
        elif what == "menu" and screen in (LEVEL, DEATH, CAMP) and loading in (0, 3) and len(self.on) > 1:
            g.rt.execute("play_adventure(); state.screen_next = SCREEN.MENU")
        elif what == "leave" and screen == MENU and len(self.on) > 1:
            g.rt.execute("Network.leave()")
        elif what == "door" and screen == CAMP:
            self.goes_through_the_door(g)
        elif what == "die" and inside:
            self.dying = room.ms + 12_000
        elif what == "close" and len(self.on) > 1 and d.random() < 0.6:
            g.dead = True
            self.closed.append((room.players.index(g), room.ms))
        elif what == "line" and not self.lines:
            seconds = d.choice([0.3, 1, 2.5, 5, 9, 12])
            if self.machines is not None and self.machines.random() < 0.4:
                seconds = self.machines.choice([18, 30, 45])
            self.lines.append((room.ms + seconds * 1000, bend_all(room, [], g.port)))
            was += f", gone for {seconds} s"
        elif what == "hang":
            seconds = d.choice([0.2, 0.5, 1, 3])
            g.frozen_until = room.ms + seconds * 1000
            was += f", for {seconds} s"
        elif what == "somebody new" and len(room.players) < 4 and room.code in room.relay.rooms:
            self.starts(len(room.players), {"mo_player_id.txt": player_id(len(room.players) + 1),
                                            **(progress.saves(len(room.players) + 1) if self.keeps else {})})
        elif what == "other floor" and inside:
            g.rt.execute(OTHER_FLOOR)
            self.to_spoil.append(g)
        elif what == "server's game" and room.sim is not None and d.random() < 0.5:
            if room.sim.dead:
                room.start_server_again(files={"mo_server_id.txt": room.sim["getFile('mo_server_id.txt')"]})
                if self.keeps:
                    room.sim.rt.execute(progress.BUILDS)
            else:
                room.sim.dead = True
        else:
            return
        self.note(was)

    def goes_through_the_door(self, g):
        if g["state.screen"] == CAMP and g["state.loading"] == 0:  # (a room that has become a public one may have begun by itself)
            g.rt.execute("atTheDoor()")
            self.doors[g] = self.room.ms + 200

    def joins(self, g):
        self.note(f"{g.port} joins (screen {g['state.screen']}, {g['Network.phase']}, read {g.said[-1:]})")
        g.rt.execute('Network.config.serverHost, Network.config.serverPort = "%s", %d' % whole_game.RELAY)
        g.rt.execute('Network.room = "%s"; Network.connect({ t = "join" })' % self.room.code)

    def starts(self, n, files):
        """Player n's game is started, and joins the room by its code."""
        room = self.room
        port = max(p for p in room.games if p < 23000) + 1
        g = whole_game.Game(room, port, files=files, hosted=room.hosted, pet=n + 1)
        room.games[port] = g
        room.players[n:n + 1] = [g]
        if self.keeps:
            g.rt.execute(progress.BUILDS)
        self.is_a_pc(g)
        self.until(room.ms + 100)
        self.joins(g)

    def is_back(self, n):
        old = self.room.players[n]
        files = {"mo_player_id.txt": old.rt.eval("getFile('mo_player_id.txt')")}
        if self.keeps:
            files[progress.OF_ALL] = progress.file_of(old)
        self.starts(n, files)

    def lines_come_back(self, all_of_them=False):
        for one in list(self.lines):
            if all_of_them or self.room.ms >= one[0]:
                one[1]()
                self.lines.remove(one)

    # -- an evening

    def goes_on(self):
        d, room = self.dice, self.room
        room.run(2)
        lost, late, noise = d.choice([0, 0, 0.03, 0.1]), d.choice([0, 0, 40, 200]), random.Random(d.random())
        room.rules.append(lambda way, who, m: [] if noise.random() < lost else [noise.random() * late] * (2 if noise.random() < lost else 1))
        noisy = room.rules[-1]
        self.note(f"{lost:.0%} of the packets are lost, and as many come twice, up to {late} ms late")
        for g in room.players if self.of_relay.public else room.players[:1]:
            self.goes_through_the_door(g)
        self.until(room.ms + d.choice([200, 1500, 4000, 9000]))
        for _ in range(d.choice([4, 7, 10, 14])):
            self.moment()
            self.lines_come_back()
            self.act()
            if room.code not in room.relay.rooms:
                break
            for g in self.on:
                if g["Network.phase"] in ("idle", "error") and d.random() < 0.4:
                    self.joins(g)
            for n, since in list(self.closed):
                if d.random() < 0.3 and room.ms - since > STARTS_MS:
                    self.closed.remove((n, since))
                    self.is_back(n)
        self.lines_come_back(all_of_them=True)
        room.rules.remove(noisy)
        self.dying = 0
        for g in room.players:
            g.frozen_until = 0
        if (d.random() < 0.6 or len(self.on) == 1) and room.code in room.relay.rooms:  # (nobody plays alone in a public room)
            for n, since in self.closed:
                self.until(max(room.ms, since + STARTS_MS))
                self.is_back(n)
        self.note("from here on they want to play together")
        self.get_together()

    def get_together(self):
        room = self.room
        limit, last, newcomers = room.ms + LIMIT, room.ms, {}
        while True:
            self.until(room.ms + 500)
            if room.code not in room.relay.rooms:
                self.note("nobody was in the room any more")
                return
            relay, games = self.of_relay, self.on
            if len({g.at[0] for g in games}) == 1 and all(
                    g["Network.isInRun()"] and g["Network.inputEpoch"] == relay.input_epoch and g["state.screen"] in (LEVEL, TRANSITION)
                    and g["state.loading"] == 0 and g.at[1] > 20 for g in games):
                at, looks = room.one_frame(None, games, 60)
                if (relay.input_epoch, at[0]) in self.spoilt:
                    continue  # it is loaded again, or with a server's game put right piece by piece: the next one counts
                # In the second case what the engine counts for a whole run, such as its time, stays apart until that ends. (Every floor here is
                # made of all that a game carries, on purpose. The real one's are not.)
                uneven = room.sim is not None and any(epoch == relay.input_epoch for epoch, _ in self.spoilt)
                if not uneven and len(set(looks.values())) > 1:
                    # Whoever has the room comes back with their own progress first. If a mod builds the floor from it, theirs is another one, and the relay
                    # turns them away in a moment. They come in at the next door on that of the others. (On their first frame it has not heard yet that they are there.)
                    new = {g.port for g in games if any(c.slot == g["Network.slot"] and at[0] in (c.came_in[0], (c.joining or {}).get("s")) for c in relay.players())}
                    wait = newcomers.setdefault((relay.input_epoch, at[0]), room.ms + 15000)
                    assert len({look for port, look in looks.items() if port not in new}) == 1 and room.ms < wait, f"their floors differ at {at}"
                    continue
                room.check()
                return
            assert room.ms < limit, "they do not get together" + "".join(
                f"\n   {g.port}: screen {g['state.screen']} loading {g['state.loading']} in the run {g['Network.isInRun()']} at {g.at} "
                f"{g['Network.phase']}, read {g.said[-3:]}" for g in games) + f"\n   relay: in the run {[c.slot for c in relay.in_run()]}"
            still = [g for g in games if g["state.loading"] == 0 and g["busyMs"] <= 0]
            for g in games:
                phase, screen = g["Network.phase"], g["state.screen"]
                if phase in ("error", "idle"):
                    self.joins(g)
                elif g in still and phase == "lobby" and screen == MENU:
                    g.rt.execute("warp(1, 1, THEME.BASE_CAMP)")
                elif g in still and phase != "connecting" and screen in (LEVEL, TRANSITION) and not g["Network.isInRun()"]:
                    self.note(f"{g.port} is in a run of its own and leaves it, read {g.said[-2:]}")
                    g.rt.execute("play_adventure()")
            if room.ms - last < 9000:
                continue
            last = room.ms
            unready = [g for g in still if g["state.screen"] == CAMP and not g["Network.isInRun()"]
                       and any(c.slot == g["Network.slot"] and not c.ready for c in relay.players())]
            dead = [g for g in still if g["state.screen"] == DEATH and not g["Network.isInRun()"]]
            if relay.started and any(c.join_tries >= whole_game.srv.JOIN_TRIES and c not in relay.in_run() for c in relay.players()):
                # (both times their floor came out differently. They read "You're in the next one", so those who play begin another run)
                for g in still:
                    if g["Network.isInRun()"] and g["state.screen"] in (LEVEL, TRANSITION):
                        g.rt.execute(PRESS)
            for g in dead if relay.started else dead[:1]:
                g.rt.execute(PRESS)
            if relay.started or relay.public and not dead:
                for g in unready:
                    self.goes_through_the_door(g)
            elif not dead:
                for g in still:
                    if g["Network.isHost()"] and g["state.screen"] == CAMP:
                        self.goes_through_the_door(g)


def play(number, prepare=None, slow=False, more_of=None):
    """What went wrong (None: nothing), and the evening."""
    with pytest.MonkeyPatch.context() as monkeypatch:
        one = None
        try:
            one = Evening(monkeypatch, number, slow, more_of)
            if prepare is not None:
                prepare(one)
            one.goes_on()
            return None, one
        except Exception as error:
            if not isinstance(error, AssertionError):
                traceback.print_exc()
            return f"{type(error).__name__}: {str(error)[:3000]}", one


def show(number, first, last, slow=False, more_of=None):
    """One evening, as a list of what changed on each game, and of the lines that it and the relay wrote, in the order in which it happened."""
    out, was, read = [], {}, {}

    def prepare(one):
        def look():
            room = one.room
            here = [(g.port, g.lines) for g in room.alive] + [("relay", [line for _, _, line in room.relay_log.lines])]
            for who, lines in here:
                if first <= room.ms <= last:
                    out.extend(f"{room.ms:8.0f} {who} {line[:260]}" for line in lines[read.get(who, 0):])
                read[who] = len(lines)
            for g in room.alive:
                now = [g["state.screen"], g["state.screen_next"], g["state.loading"], g.at[0], g["Network.isInRun()"], g["Network.inputEpoch"], g.at[1]]
                if first <= room.ms <= last and was.get(g.port, [])[:6] != now[:6]:
                    out.append("%8.0f %s screen %s -> %s loading %s at %s:%s in the run %s, number %s" % (room.ms, g.port, *now[:4], now[6], *now[4:6]))
                was[g.port] = now
        one.look = look

    why, one = play(number, prepare, slow, more_of)
    print("\n".join(out + (one.notes if one is not None else []) + [why or "all is well"]))


def main(args):
    slow = args[0] == "slow"
    args = args[slow:]
    more_of = args.pop(0) if args[0] in MORE_OF else None
    kind = "slow " * slow + (f"{more_of} " if more_of else "")
    if args[0] == "show":
        show(int(args[1]), float(args[2]), float(args[3]), slow, more_of)
        return
    first, after, most = int(args[0]), int(args[1]), float(args[2]) if len(args) > 2 else 60
    began, played, bad, long = time.time(), 0, [], []
    for number in range(first, after):
        if time.time() - began > most:
            break
        why, one = play(number, slow=slow, more_of=more_of)
        played += 1
        if one is not None and one.longest[0] > LONG * 1000:
            long.append("%d: %.0f s from %.0f s on" % (number, one.longest[0] / 1000, one.longest[1] / 1000))
        if why:
            bad.append(number)
            print("\n".join([f"{kind.upper()}EVENING {number}: {why}", *(one.notes if one is not None else [])]), flush=True)
    print(f"{played} {kind}evenings from {first} on in {time.time() - began:.0f} s. Went wrong: {bad or 'none'}. All stood for longer than {LONG} s: {long or 'never'}")


if __name__ == "__main__":
    main(sys.argv[1:])
