"""A late player's input is decided by the relay (dev127): the relay's half, on its own clock.

A frame is played once everyone's input for it is there. So a player whose packets stopped
stopped the game for everyone. Now the relay repeats their last input for the frames the
others need, tells everyone, the late player's own game too, and that is their input.

It must never decide what their game may already have played otherwise. So nothing is decided
  * before LATE_S of silence, while whoever needs the frame was heard all the time, or
  * their game says that it plays confirmed frames only.

Run:  python -m pytest tests/test_late_inputs.py -q
"""

from __future__ import annotations

import pytest

import test_server_return as back
from test_sim_server import client, send_from

srv = back.srv
MS = 1 / 1000
RIGHT, LEFT, JUMP = 512, 256, 1


class Play:
    """Players on level `s`. Each one's packets are the test's to send."""

    def __init__(self, monkeypatch, players=2, delay=4, **caps):
        self.server, self.room = back.playing(monkeypatch, players=players, **dict({"coverv": 1}, **caps))
        self.room.input_delay = delay
        self.D, self.n, self.s = delay, {}, 1
        for c in self.room.players():
            c.ping_ms = 40
        self.wait(1000)
        self.server.sent.clear()

    def wait(self, ms):
        self.server.clock += ms * MS

    def say(self, who, frame, values=RIGHT, known=None, careful=0, low=40, high=40, waits=0, base=None, s=None,
            num=None, place=True):
        """The packet that `who`'s game sends on `frame`: input up to INPUT_DELAY later."""
        end = frame + self.D
        base = max(0, end - 11) if base is None else base
        given = values if isinstance(values, list) else [values if f >= self.D else 0 for f in range(base, end + 1)]
        d = {"s": self.s if s is None else s, "f": base, "i": given, "epoch": self.room.input_epoch}
        self.n[who] = self.n.get(who, 0) + 1
        if place:
            d["l"] = [self.n[who] if num is None else num, frame, end - 3 if known is None else known, careful,
                      low, high, waits]
        send_from(self.server, self.room, who, {"t": "state", "d": d})

    def both(self, frames, start=0, who=("p1", "p2"), **more):
        """Everybody plays, a frame every 17 ms."""
        for f in range(start, start + frames):
            for cid in who:
                self.say(cid, f, **more)
            self.wait(17)

    def alone(self, who, frames, start, **more):
        self.both(frames, start, (who,), **more)

    def decided(self, to="p1"):
        """frame -> input, as `to` was told by the relay itself."""
        out = {}
        for m in self.server.to(client(self.room, to)):
            if m.get("t") == "state" and m["d"].get("by"):
                assert m["slot"] == 2 and m["d"]["epoch"] == self.room.input_epoch
                for j, v in enumerate(m["d"]["i"]):
                    assert out.setdefault(m["d"]["f"] + j, v) == v, "one frame, two inputs"
        return out

    def own(self, who="p2"):
        return [m for m in self.server.to(client(self.room, who)) if m.get("t") == "own"]

    def kept(self, who="p2", s=None):
        return client(self.room, who).inputs[self.s if s is None else s]

    def late(self, who="p2"):
        return client(self.room, who).levels.get(self.s)


# ------------------------------------------------------------------ who can


def test_the_run_says_so_when_every_game_can(monkeypatch):
    p = Play(monkeypatch)
    for cid in ("p1", "p2", "sim"):
        start, = p.server.got(client(p.room, cid), "run_start")[-1:] or [None]
        assert start is None or start["coverv"] == 1
    assert p.room.covers


@pytest.mark.parametrize("who", ["a player", "the server"])
def test_not_with_one_game_that_does_not_know(monkeypatch, who):
    """It would not take the relay's word for its own input, or play another one."""
    server = back.Relay(monkeypatch)
    caps = dict(back.CAPS, coverv=1)
    server.on_create(back.hello("create", "sim", 200, sim=1, h="s", **{**caps, "coverv": 0 if who == "the server" else 1}),
                     back.addr(200))
    room = next(iter(server.rooms.values()))
    for n in (1, 2):
        able = 0 if who == "a player" and n == 2 else 1
        server.on_join(back.hello("join", f"p{n}", 200 + n, room=room.code, **{**caps, "coverv": able}), back.addr(200 + n))
    back.at(server, room, "camp")
    back.relay.start(server, room)
    start, = server.got(client(room, "p1"), "run_start")
    assert "coverv" not in start and not room.covers


def test_a_room_without_a_server_can_as_well(monkeypatch):
    server = back.Relay(monkeypatch)
    server.on_create(back.hello("create", "p1", 201, inputv=1, coverv=1), back.addr(201))
    room = next(iter(server.rooms.values()))
    server.on_join(back.hello("join", "p2", 202, room=room.code, inputv=1, coverv=1), back.addr(202))
    back.relay.start(server, room)
    start, = server.got(client(room, "p2"), "run_start")
    assert start["coverv"] == 1


def test_a_game_that_never_says_where_it_is_is_waited_for(monkeypatch):
    """One that has a rollback on, or cannot play several frames at once."""
    p = Play(monkeypatch)
    for f in range(60):
        p.say("p1", f)
        p.say("p2", f, place=False)
        p.wait(17)
    p.alone("p1", 60, 60)
    assert p.decided() == {} and p.own() == [] and p.own("p1") != []


# ------------------------------------------------------------------ when


def test_nothing_is_decided_while_everyone_is_heard(monkeypatch):
    p = Play(monkeypatch)
    p.both(600)
    assert p.decided() == {} and p.decided("p2") == {}
    assert all(m["d"] == -1 and m["u"] == 0 and "i" not in m and "go" not in m for m in p.own())
    assert p.own()[-1]["n"] == 599 + p.D and p.own()[-1]["p"] == p.n["p2"]


def test_a_silent_players_last_input_is_repeated_and_then_nothing(monkeypatch):
    p = Play(monkeypatch)
    p.both(60)
    last = 59 + p.D
    p.alone("p1", 6, 60)
    assert p.decided() == {}, "that was a tenth of a second"
    p.alone("p1", 60, 66)
    got = p.decided()
    needed = 125 + srv.math.ceil(40 / srv.FRAME_MS) + 2
    assert {f: v for f, v in got.items() if f <= last} == {f: RIGHT for f in range(min(got), last + 1)}
    assert {f: v for f, v in got.items() if f > last} == {
        f: RIGHT if f <= last + srv.LATE_REPEAT else 0 for f in range(last + 1, needed + 1)}
    assert p.decided("sim") == got, "the server plays the same"
    assert p.decided("p2") == {}, "their own game is told in its own way"
    for f, v in got.items():
        assert p.kept()[f] == v


def test_only_as_far_as_it_is_needed(monkeypatch):
    """The more is left to the player, the less is decided for them."""
    p = Play(monkeypatch)
    p.both(60)
    p.wait(200)
    p.alone("p1", 1, 60)
    assert p.decided() == {}, "whoever needs it was not heard either"
    p.alone("p1", 12, 61)
    assert max(p.decided()) == 72 + 3 + 2


def test_the_relay_standing_still_is_nobodys_silence(monkeypatch):
    """Everybody's packets wait at a relay that hangs, and the first it reads are one
    player's. The other's are right behind them."""
    p = Play(monkeypatch)
    p.both(60)
    p.wait(700)
    for f in range(60, 90):
        p.say("p1", f)
    p.wait(1)
    for f in range(60, 90):
        p.say("p2", f, JUMP)
    p.both(30, 90)
    assert p.decided() == {}


def test_a_game_that_loads_is_waited_for(monkeypatch):
    p = Play(monkeypatch)
    p.both(60)
    send_from(p.server, p.room, "p2", {"t": "loading"})
    p.alone("p1", 120, 60)
    assert p.decided() == {}
    p.say("p2", 60)  # it plays again
    p.alone("p1", 5, 180)
    assert p.decided() == {}
    p.alone("p1", 10, 185)
    assert p.decided() != {}


def test_the_servers_game_needs_no_one(monkeypatch):
    p = Play(monkeypatch)
    p.both(60)
    for _ in range(60):
        send_from(p.server, p.room, "sim", {"t": "world", "d": {"k": "sv", "s": 1, "f": 40}})
        p.wait(17)
    assert p.decided() == {}


def test_never_ten_seconds_past_where_they_were(monkeypatch):
    p = Play(monkeypatch)
    p.both(60)
    p.alone("p1", 59 + srv.LATE_MAX + 50, 60)
    assert max(p.decided()) == 59 + srv.LATE_MAX


def test_what_got_lost_of_a_floor_they_have_left(monkeypatch):
    """They are through the door, so the end of their input here never comes again."""
    p = Play(monkeypatch)
    p.both(60)
    p.say("p2", 0, s=2)
    p.alone("p1", 1, 63)
    assert max(p.decided()) == 63 + 5 and min(p.decided()) <= 64
    assert p.late().open is False


def test_and_who_is_late_there_gets_it_as_well(monkeypatch):
    """The one who is still on that floor plays confirmed frames only. The other one's game is
    through the exit, so nobody says any more what its player did here: on this game they have
    not got there yet. Without it that one stood still until the floor was loaded again."""
    p = Play(monkeypatch)
    p.both(60)
    p.say("p2", 0, s=2)
    for f in (60, 61, 62):
        p.say("p1", f, careful=1)
        p.wait(17)
    assert p.late("p1").open and max(p.decided()) == 62 + 5
    assert not set(p.decided().values()) - {0, RIGHT}


def test_but_not_from_one_who_is_still_there(monkeypatch):
    """Two who are late wait for each other, as long as either of them may still say it."""
    p = Play(monkeypatch)
    p.both(60)
    p.wait(17)
    for f in (60, 61, 62):
        p.say("p2", 60, careful=1)
        p.say("p1", f, careful=1)
        p.wait(17)
    assert not p.decided()


def test_a_floor_only_the_late_one_has_reached_is_nobodys_need(monkeypatch):
    p = Play(monkeypatch)
    p.both(60)
    p.wait(17)
    p.say("p2", 0, s=2)
    p.s = 2
    p.wait(400)
    p.alone("p1", 12, 63, s=1)
    assert max(client(p.room, "p2").inputs[2]) == p.D


# ------------------------------------------------------------------ what stands


def test_the_first_word_on_a_frame_stands(monkeypatch):
    """What the late one sent comes after all. The others have played those frames."""
    p = Play(monkeypatch)
    p.both(60)
    p.alone("p1", 30, 60)
    got = p.decided()
    p.server.sent.clear()
    p.say("p2", 60, [JUMP] * 60, base=60)  # it had sent up to 119, on frame 60: all but lost
    p.alone("p1", 3, 90)
    for f in range(64, 120):
        assert p.kept()[f] == got.get(f, JUMP)
    # and the others are given them so, whoever sent them
    for m in p.server.to(client(p.room, "p1")):
        if m.get("t") == "state":
            for j, v in enumerate(m["d"]["i"]):
                assert v == p.kept()[m["d"]["f"] + j]


def test_their_own_game_is_told_all_of_it(monkeypatch):
    p = Play(monkeypatch)
    p.both(60)
    p.alone("p1", 40, 60)
    told = p.own()[-1]
    assert told["d"] >= max(p.decided()) - 3 and told["u"] == 1
    p.say("p2", 60, JUMP, known=61, careful=1)
    told = p.own()[-1]
    assert (told["f"], told["n"]) == (62, max(p.kept()))
    assert told["i"] == [p.kept()[f] for f in range(62, told["n"] + 1)]
    assert told["w"] == 99 + 5 and told["a"] == 100
    p.say("p2", 61, JUMP, known=told["n"], careful=1)
    assert "i" not in p.own()[-1], "it knows"


def test_it_is_told_while_it_says_nothing(monkeypatch):
    """What is lost may be only what it sends."""
    p = Play(monkeypatch)
    p.both(60)
    p.server.sent.clear()
    p.alone("p1", 60, 60)
    told = p.own()
    assert 12 <= len(told) <= 20, "every 50 ms or so"
    assert told[-1]["n"] >= 119 and told[-1]["i"][-1] == p.kept()[told[-1]["n"]]


def test_a_repair_brings_the_same(monkeypatch):
    p = Play(monkeypatch)
    p.both(60)
    p.alone("p1", 40, 60)
    p.server.sent.clear()
    send_from(p.server, p.room, "sim", {"t": "fill", "slot": 2, "s": 1, "f": 60, "epoch": p.room.input_epoch})
    fill, = [m for m in p.server.to(client(p.room, "sim")) if m.get("t") == "fill"]
    assert fill["i"] == [p.kept()[f] for f in range(60, 60 + len(fill["i"]))] and len(fill["i"]) > 40


def test_if_what_was_decided_got_lost_it_comes_again(monkeypatch):
    p = Play(monkeypatch)
    p.both(60)
    p.alone("p1", 30, 60)
    p.server.sent.clear()
    p.say("p1", 88)
    assert p.decided() != {} and p.decided("sim") == {}, "to the one who needs it alone"


def test_who_leaves_leaves_after_what_was_decided(monkeypatch):
    """Everybody plays a leaver's input to one frame. The others are past the last one
    they sent."""
    p = Play(monkeypatch, players=3)
    p.both(60, who=("p1", "p2", "p3"))
    p.both(60, 60, who=("p1", "p3"))
    kept = p.kept()
    send_from(p.server, p.room, "p2", {"t": "leave"})
    gone, = p.server.got(client(p.room, "p1"), "player_left")
    played = max(p.decided())
    assert played >= 119 + 5 - 1
    end = gone["last"]["f"] + len(gone["last"]["i"]) - 1
    assert (gone["last"]["s"], end) == (1, played)
    assert gone["last"]["i"] == [kept[f] for f in range(gone["last"]["f"], end + 1)]


def test_a_new_run_begins_with_nothing_decided(monkeypatch):
    """The same seed even, the same screens: another epoch."""
    p = Play(monkeypatch)
    p.both(60)
    p.alone("p1", 60, 60)
    assert p.late().open
    old = p.room.input_epoch
    p.server.begin_run(p.room, "level")
    assert p.room.input_epoch != old
    assert all(c.levels == {} and c.inputs == {} for c in p.room.players())
    p.server.sent.clear()
    p.n.clear()
    p.both(60)
    assert p.decided() == {} and p.own()[-1]["d"] == -1


def test_what_is_left_over_of_the_old_run_is_not_heard(monkeypatch):
    p = Play(monkeypatch)
    p.both(60)
    epoch = p.room.input_epoch
    p.room.input_epoch += 1
    p.server.sent.clear()
    send_from(p.server, p.room, "p2", {"t": "state", "d": {"s": 1, "f": 60, "i": [1], "epoch": epoch,
                                                           "l": [99, 60, 60, 1, 0, 0, 0]}})
    assert p.server.sent == [] and p.late().num == 60


@pytest.mark.parametrize("place", [None, 3, [], [1, 2], ["1"] * 7, [1.5] * 7, [True] * 7, [1, 2, 3, 4, 5, 6, None]])
def test_nonsense_about_where_it_is_is_none(monkeypatch, place):
    p = Play(monkeypatch)
    p.both(10)
    send_from(p.server, p.room, "p2", {"t": "state", "d": {"s": 1, "f": 10, "i": [1] * 6, "l": place,
                                                           "epoch": p.room.input_epoch}})
    assert p.kept()[15] == 1 and p.late().num == 10
    assert all("l" not in m["d"] for m in p.server.to(client(p.room, "p1")) if m.get("t") == "state")


def test_old_packets_say_nothing_of_where_it_is(monkeypatch):
    p = Play(monkeypatch)
    p.both(60)
    p.say("p2", 12, num=13, careful=1)
    p.say("p2", 12, num=13, careful=1)
    assert p.late().at == 59 and not p.late().open


# ------------------------------------------------------------------ a careful game


def test_a_careful_game_is_not_waited_for_at_all(monkeypatch):
    """It plays confirmed frames only, so there is nothing it could have played otherwise."""
    p = Play(monkeypatch)
    p.both(60)
    for f in range(60, 80):
        p.say("p2", 60, careful=1)
        p.say("p1", f)
        p.wait(17)
    assert max(p.decided()) == 79 + 5
    assert max(p.decided()) - min(f for f in p.decided() if f > 64) >= 19


def test_what_it_presses_ahead_is_its_input(monkeypatch):
    """A game that is behind sends its player's buttons for the frame the others need next.
    They must win over a repeated input, or a late player could never act again."""
    p = Play(monkeypatch)
    p.both(60)
    p.alone("p1", 30, 60)
    at = p.own()[-1]["w"] + 6
    held = max(p.kept())
    p.say("p2", 60, [JUMP] * 10, base=held + 1, careful=1)
    assert at <= held + 11
    p.alone("p1", 14, 90)
    assert [p.kept()[f] for f in range(held + 1, held + 11)] == [JUMP] * 10
    assert not any(held < f <= held + 10 and v != JUMP for f, v in p.decided().items())


def back_in_step(p, start, frames, **more):
    """The late one plays on, right with the others, and waits to be let go."""
    for f in range(start, start + frames):
        p.say("p1", f)
        p.say("p2", f, [RIGHT] * 12, base=f, careful=1, known=max(p.kept()), **more)
        p.wait(17)


def test_it_is_let_go_when_nothing_had_to_be_decided_for_a_second(monkeypatch):
    p = Play(monkeypatch)
    p.both(60)
    p.alone("p1", 30, 60)
    p.server.sent.clear()
    p.say("p2", 90, careful=1, known=max(p.kept()))
    back_in_step(p, 90, 50)
    assert not any("ok" in m for m in p.own())
    back_in_step(p, 140, 20)
    assert p.own()[-1]["ok"] == 1 and p.own()[-1]["u"] == 1
    # and only when its game has said that it plays ahead is anyone told so
    p.say("p2", 160, careful=0, known=max(p.kept()))
    assert p.own()[-1]["u"] == 0 and not p.late().open


def test_not_while_its_game_is_behind(monkeypatch):
    p = Play(monkeypatch)
    p.both(60)
    p.alone("p1", 30, 60)
    p.server.sent.clear()
    for f in range(90, 170):
        p.say("p1", f)
        p.say("p2", f - 8, [RIGHT] * 40, base=f - 10, careful=1, known=max(p.kept()))
        p.wait(17)
    assert not any("ok" in m for m in p.own())


def test_not_while_it_does_not_know_what_was_decided(monkeypatch):
    """It says it is not careful, in a packet from before it was told."""
    p = Play(monkeypatch)
    p.both(60)
    p.alone("p1", 30, 60)
    p.say("p2", 60, careful=0, known=61)
    assert p.late().open and p.own()[-1]["u"] == 1


def test_a_connection_too_slow_for_the_delay_is_told(monkeypatch):
    """There and back in 200 ms, with 4 frames of delay: the others would wait for nearly
    every frame of theirs, for the rest of the run."""
    p = Play(monkeypatch)
    p.both(200, low=200, high=220)
    assert not any("go" in m for m in p.own()), "but nobody waited"
    p.server.sent.clear()
    for f in range(200, 230):  # every frame of theirs a frame late
        p.say("p1", f, waits=2)
        p.say("p2", f, low=200, high=220)
        p.wait(34)
    assert p.own()[-1]["go"] == 1
    assert not any("go" in m for m in p.own("p1")), "it is not the other's fault"


def test_nor_one_that_was_slow_for_a_moment(monkeypatch):
    p = Play(monkeypatch)
    p.both(60)
    for f in range(60, 90):
        p.say("p1", f, waits=2)
        p.say("p2", f, low=40, high=400)
        p.wait(34)
    assert not any("go" in m for m in p.own())


def test_nor_one_that_costs_the_others_no_time(monkeypatch):
    """Waited for now and then, and yet a frame comes from them every 17 ms."""
    p = Play(monkeypatch)
    p.both(200, low=200, high=220)
    for f in range(200, 330):
        p.say("p1", f, waits=2)
        p.say("p2", f, low=200, high=220)
        p.wait(17)
    assert not any("go" in m for m in p.own())


def wait_for_each_other(p, *players, steps=140, start=200, mute=None, shake=None):
    """`players` are (who, round trip, of so many steps one that they stand in, whom they wait for). A game that holds a frame sends
    its packet all the same. The one of `mute` never says where it is. In `shake` is how much longer some of whose packets take."""
    at = {who: start for who, *_ in players}
    for n in range(steps):
        if mute:
            p.say(mute, start + n, place=False)
        for who, low, every, whom in players:
            held = every and n % every == every - 1
            p.say(who, at[who], low=low, high=low + 20 + (shake or {}).get(who, 0), waits=whom if held or every and n % every == 0 else 0)
            at[who] += not held
        p.wait(17)
    return {who: [m for m in p.own(who) if "go" in m] for who, *_ in players}


def test_whoever_holds_a_frame_goes_on_sending(monkeypatch):
    """One frame in five, and a packet every 17 ms: by the packets alone nobody would wait (until dev135)."""
    p = Play(monkeypatch)
    p.both(200, low=200, high=220)
    client(p.room, "p2").ping_ms = 200
    told = wait_for_each_other(p, ("p1", 40, 5, 2), ("p2", 200, 0, 0))
    assert told["p2"] and not told["p1"]


def test_a_frame_in_twenty_is_nothing_to_speak_of(monkeypatch):
    p = Play(monkeypatch)
    p.both(200, low=200, high=220)
    client(p.room, "p2").ping_ms = 200
    told = wait_for_each_other(p, ("p1", 40, 20, 2), ("p2", 200, 0, 0), steps=400)
    assert not told["p2"] and not told["p1"]


def test_a_machine_that_hangs_has_not_waited_for_the_others_all_that_time(monkeypatch):
    """A tenth of a second now and then, and in it a frame that the other one was late with. No more than a twentieth of it counts."""
    p = Play(monkeypatch)
    p.both(200, low=200, high=220)
    client(p.room, "p2").ping_ms = 200
    for n in range(300):
        hangs = n % 30 == 29
        p.wait(127 if hangs else 17)
        p.say("p1", 200 + n, low=40, high=60, waits=2 if hangs else 0)
        p.say("p2", 200 + n, low=200, high=220)
    assert not [m for m in p.own("p2") if "go" in m]


def told_after(p, who="p2"):
    """After how many of their packets somebody's game was told, or None."""
    return next((n for n, m in enumerate(p.own(who)) if "go" in m), None)


def a_spell(p, frame, steps, every):
    """p1 waits for one in so many frames of p2's, whose line shakes. Returns the frame that p1 is on afterwards."""
    for n in range(steps):
        held = every and n % every == every - 1
        p.say("p1", frame, waits=2 if held or every and n % every == 0 else 0)
        p.say("p2", frame + 3, low=60, high=380)
        frame += not held
        p.wait(17)
    return frame


def shaky(monkeypatch, *spells, delay=4):
    """In each of these spells of (steps, every)."""
    p, frame = Play(monkeypatch, delay=delay), 200
    p.both(200)
    p.server.sent.clear()
    for steps, every in spells:
        frame = a_spell(p, frame, steps, every)
    return p


def test_a_line_that_shakes_is_told_once_that_goes_on(monkeypatch):
    """Its shortest way fits in the delay, and yet one frame in five comes too late. Until dev135 everybody played about 50 a second then, for good."""
    p = shaky(monkeypatch, (600, 5))
    assert 4.5 / 0.017 < told_after(p) < 6.5 / 0.017, "after six seconds or so"
    assert told_after(p, "p1") is None


def careful(p, frame, seconds, high, behind=3):
    """p2's game plays only what is confirmed. Returns the frame that p1 is on afterwards, and what p2 has been told."""
    p.server.sent.clear()
    for n in range(round(seconds / 0.017)):
        p.say("p1", frame + n)
        p.say("p2", frame + n - behind, [RIGHT] * 40, base=frame + n - behind, careful=1, known=max(p.kept()), low=60, high=high)
        p.wait(17)
    return frame + round(seconds / 0.017), p.own()


def test_it_goes_back_once_that_has_been_over_for_some_seconds(monkeypatch):
    """One second without it says little of such a line. Then everybody waited again for some seconds, and so on."""
    p = shaky(monkeypatch, (400, 5))
    frame, told = careful(p, 520, 5, high=380)
    assert not any("ok" in m for m in told)
    frame, told = careful(p, frame, 8, high=70)
    assert not any("ok" in m for m in told)
    frame, told = careful(p, frame, 5, high=70)
    assert told[-1]["ok"] == 1
    p.say("p2", frame, careful=0, known=max(p.kept()), low=60, high=70)
    assert not p.late().open and not p.late().shaky


def test_on_the_next_level_it_is_told_right_away(monkeypatch):
    p = shaky(monkeypatch, (400, 5))
    careful(p, 520, 1, high=380)
    p.server.sent.clear()
    p.s = 2
    for f in range(20):
        p.say("p1", f)
        p.say("p2", f, low=60, high=380)
        p.wait(17)
    assert told_after(p) < 5 and told_after(p, "p1") is None


def test_but_not_if_it_does_not_shake_any_more(monkeypatch):
    p = shaky(monkeypatch, (400, 5))
    careful(p, 520, 1, high=380)
    p.server.sent.clear()
    p.s = 2
    p.both(60, low=60, high=70)
    assert told_after(p) is None and told_after(p, "p1") is None


@pytest.mark.parametrize("level, after", [(2, 12), (3, 1)], ids=["some seconds later", "a level further"])
def test_nor_because_of_a_single_packet_long_after_that(monkeypatch, level, after):
    p, frames = shaky(monkeypatch, (400, 5)), round(after / 0.017)
    careful(p, 520, 1, high=380)
    for p.s in range(2, level + 1):
        p.both(frames, low=60, high=70)
    p.server.sent.clear()
    p.both(5, frames, low=60, high=380)
    assert told_after(p) is None and told_after(p, "p1") is None


def test_a_slow_machine_on_such_a_line_plays_evenly(monkeypatch):
    """It falls behind and does not catch up, so the others have to wait for it whatever it does. All at once every few seconds would be worse than a
    little all the time. So it goes back as soon as it is with them again, and is not told once more on that level."""
    p = shaky(monkeypatch, (400, 5))
    frame, told = careful(p, 520, 4, high=380, behind=40)
    assert p.late().stuck and not any("ok" in m for m in told)
    had = max(p.kept())
    p.server.sent.clear()
    p.say("p2", frame - 3, [RIGHT] * 20, base=had + 1, careful=1, known=had, low=60, high=380)
    assert p.own()[-1]["ok"] == 1
    p.wait(17)
    known = max(p.kept())
    p.say("p1", known + 5)
    assert max(p.kept()) == known and p.late().stuck, "nothing is decided while their game has not heard that"
    p.say("p2", frame - 1, [RIGHT] * 20, base=had + 1, careful=0, known=had + 5, low=60, high=380)
    assert not p.late().open
    p.server.sent.clear()
    a_spell(p, frame, 700, 5)
    assert told_after(p) is None


@pytest.mark.parametrize("spells", [[(600, 12)], [(100, 5), (300, 0), (100, 5)]], ids=["a frame in twelve", "twice for a moment"])
def test_nor_one_that_shakes_and_costs_little(monkeypatch, spells):
    """That player would pay for it with a tenth of a second or two between a press and what comes of it."""
    p = shaky(monkeypatch, *spells)
    assert told_after(p) is None and told_after(p, "p1") is None


def test_two_who_wait_a_little_are_not_one_who_waits_much(monkeypatch):
    """They wait at the same time, so everybody plays as fast as with one of them."""
    p = Play(monkeypatch, players=3)
    p.both(200, who=("p1", "p2", "p3"))
    for n in range(600):
        for who, frame in (("p1", 200 + n), ("p3", 200 + n)):
            p.say(who, frame - n // 14, waits=2 if n % 14 in (13, 0) else 0)
        p.say("p2", 200 + n - n // 14 + 3, low=60, high=380)
        p.wait(17)
    assert not any(told_after(p, who) is not None for who in ("p1", "p2", "p3"))


def test_nor_one_that_shakes_no_more_than_the_delay_has_room_for(monkeypatch):
    """Then it is something else that the others wait for."""
    p = shaky(monkeypatch, (600, 5), delay=14)
    assert told_after(p) is None and told_after(p, "p1") is None


@pytest.mark.parametrize("one, other", [("p1", "p2"), ("p2", "p1")])
def test_it_is_for_the_one_that_shakes_and_not_for_the_longest_one(monkeypatch, one, other):
    """What the others send comes late to that one too, so both wait for each other. The longer line is even."""
    p = Play(monkeypatch)
    p.both(200)
    client(p.room, other).ping_ms = 90
    number = {who: client(p.room, who).slot for who in ("p1", "p2")}
    told = wait_for_each_other(p, (one, 40, 5, number[other]), (other, 90, 5, number[one]), steps=600, shake={one: 40})
    assert told[one] and not told[other]


@pytest.mark.parametrize("slow, other", [("p2", "p1"), ("p1", "p2")])
def test_whoever_waits_on_a_slow_line_is_not_told_that_the_other_one_is_slow(monkeypatch, slow, other):
    """What the others send comes late to them as well, so they wait for the others as much as the others for them, and here even more."""
    p = Play(monkeypatch)
    p.both(200, low=40)
    client(p.room, slow).ping_ms = 200
    number = {who: client(p.room, who).slot for who in ("p1", "p2")}
    told = wait_for_each_other(p, (slow, 200, 4, number[other]), (other, 40, 6, number[slow]))
    assert told[slow] and not told[other]


def test_of_two_that_are_equally_slow_one_is_told(monkeypatch):
    """Once that one plays only what is confirmed, it has what the other one sends in time, and the other way round."""
    p = Play(monkeypatch)
    p.both(200, low=40)
    for who in ("p1", "p2"):
        client(p.room, who).ping_ms = 200
    told = wait_for_each_other(p, ("p1", 200, 5, 2), ("p2", 200, 5, 1))
    assert sorted(bool(t) for t in told.values()) == [False, True]


def test_and_then_the_next_one(monkeypatch):
    p = Play(monkeypatch, players=3)
    who = ("p1", "p2", "p3")
    p.both(200, low=40, who=who)
    client(p.room, "p2").ping_ms, client(p.room, "p3").ping_ms = 200, 300
    lines = ("p1", 40, 5, 2), ("p2", 200, 5, 3), ("p3", 300, 5, 1)
    told = wait_for_each_other(p, *lines)
    assert told["p3"] and not told["p2"] and not told["p1"]
    p.server.sent.clear()
    p.late("p3").open = True  # (its game goes by what is confirmed now)
    told = wait_for_each_other(p, ("p1", 40, 5, 2), ("p2", 200, 5, 1), start=320)
    assert told["p2"] and not told["p1"]


def test_a_game_that_never_says_where_it_is_does_not_stop_that(monkeypatch):
    """With a rollback on, say. Nobody knows how long that line is, so it does not count as the longest."""
    p = Play(monkeypatch, players=3)
    for f in range(200):
        p.both(1, f, low=40)
        p.say("p3", f, place=False)
    client(p.room, "p2").ping_ms = 200
    told = wait_for_each_other(p, ("p1", 40, 5, 2), ("p2", 200, 0, 0), mute="p3")
    assert told["p2"] and not told["p1"]


def test_such_a_one_is_not_let_go_either(monkeypatch):
    """Or it would be told to go right back."""
    p = Play(monkeypatch)
    p.both(60)
    p.alone("p1", 30, 60)
    p.server.sent.clear()
    p.say("p2", 90, careful=1, known=max(p.kept()), high=200)
    back_in_step(p, 90, 120, high=200)
    assert not any("ok" in m for m in p.own())


def test_one_that_does_not_catch_up_is_waited_for(monkeypatch):
    """A machine that is busy enough as it is stays as far behind as it was."""
    p = Play(monkeypatch)
    p.both(60)
    p.alone("p1", 60, 60)
    for f in range(120, 400):
        p.say("p1", f)
        p.say("p2", f - 60, careful=1, known=max(p.kept()), base=max(p.kept()) + 1, values=[0])
        p.wait(17)
        if p.late().stuck:
            break
    assert 120 + srv.LATE_STUCK_S * 58 < f < 120 + srv.LATE_STUCK_S * 58 + 15
    p.server.sent.clear()
    p.say("p2", f - 59, careful=1, known=max(p.kept()))
    assert "w" not in p.own()[-1] and p.own()[-1]["a"] >= f, "nothing of theirs is wanted ahead"
    had = max(p.kept())
    for _ in range(30):
        p.say("p1", f + 10)
        p.say("p2", f - 58, careful=1, known=had, base=0, values=[0] * 5)
        p.wait(17)
    assert max(p.kept()) == had, "the others wait"
    # it is with them again: as before
    p.say("p2", f + 8, careful=1, known=had)
    assert not p.late().stuck


@pytest.mark.parametrize("low, high, behind, stuck", [(440, 460, 12, False), (440, 460, 13, False), (440, 460, 20, True),
                                                       (400, 520, 15, False), (400, 420, 15, True)])
def test_nobody_can_be_nearer_than_their_line_is_long(monkeypatch, low, high, behind, stuck):
    """450 ms there and back: whoever plays only what is confirmed is 14 frames behind for good, and more if some of it takes longer. Until dev135
    the others waited for them, a fifth of a second every four."""
    p = Play(monkeypatch)
    p.both(60)
    p.alone("p1", 14, 60)
    for f in range(74, 420):
        p.say("p1", f)
        p.say("p2", f - behind - round(low / 2 / 1000 * 60), careful=1, known=max(p.kept()), base=max(p.kept()) + 1, values=[0], low=low, high=high)
        p.wait(17)
    assert p.server.frames_behind(p.room, client(p.room, "p2"), p.late()) in (behind, behind + 1), "is it what the test means?"
    assert p.late().stuck == stuck
    assert ("w" in p.own()[-1]) != stuck


def test_a_slow_machine_that_falls_silent_is_late_like_any_other(monkeypatch):
    p = Play(monkeypatch)
    p.both(60)
    p.alone("p1", 60, 60)
    p.say("p2", 60, careful=1, known=max(p.kept()))
    p.late().stuck = True
    had = max(p.kept())
    p.alone("p1", 5, had)
    assert max(p.kept()) == had
    p.alone("p1", 10, had + 5)
    assert max(p.kept()) > had + 10 and not p.late().stuck


def test_two_late_ones_at_once(monkeypatch):
    """Neither is what the other is measured by."""
    p = Play(monkeypatch, players=3)
    p.both(60, who=("p1", "p2", "p3"))
    p.alone("p1", 40, 60)
    for cid in ("p2", "p3"):
        assert max(p.kept(cid)) == 99 + 5, cid
    p.say("p2", 60, careful=1, known=63)
    p.say("p3", 60, careful=1, known=63)
    assert p.own("p2")[-1]["a"] == p.own("p3")[-1]["a"] == 100


def test_nobody_is_in_step_because_the_one_ahead_is_late_too(monkeypatch):
    """Let go, it would play on far behind, and the others would take it for lost."""
    p = Play(monkeypatch)
    p.both(60)
    p.alone("p1", 120, 60)  # and then it is silent as well
    p.server.sent.clear()
    for f in range(60, 160):
        p.say("p2", f, careful=1, known=max(p.kept()))
        p.wait(17)
    assert p.own()[-1]["a"] == 180 and not any("ok" in m for m in p.own())


def test_nor_because_they_have_all_left_the_level(monkeypatch):
    p = Play(monkeypatch)
    p.both(60)
    p.alone("p1", 120, 60)
    p.server.sent.clear()
    for f in range(60, 160):
        p.say("p1", 0, s=2)
        p.say("p2", f, careful=1, known=max(p.kept()))
        p.wait(17)
    assert not any("ok" in m for m in p.own())


def test_all_of_them_late(monkeypatch):
    """Nobody is in step. Whoever is heard first is not kept waiting for the rest for ever."""
    p = Play(monkeypatch)
    p.both(60)
    p.wait(1000)
    for f in range(60, 100):
        p.say("p1", f, careful=1, known=max(p.kept("p1")))
        p.wait(17)
    assert all(m["d"] == -1 for m in p.own("p1"))
    p.say("p2", 60, careful=1)
    assert p.own()[-1]["n"] == max(p.kept())


def test_what_came_after_a_hole_is_theirs(monkeypatch):
    """Packets got lost, and the first to arrive after them starts further on. Only what is
    missing in between is made up."""
    p = Play(monkeypatch)
    p.both(60)
    had = max(p.kept())
    p.say("p2", had + 6, base=had + 4, values=[LEFT, 0, LEFT, 0], known=had)
    assert had + 1 not in p.kept() and p.kept()[had + 4] == LEFT
    p.alone("p1", 30, 60)
    kept = p.kept()
    assert [kept[had + k] for k in range(1, 8)] == [kept[had + 1]] * 3 + [LEFT, 0, LEFT, 0]
    told = p.decided()
    assert [told[f] for f in sorted(told) if f > had] == [kept[f] for f in sorted(told) if f > had]


def test_nothing_is_decided_for_one_that_left_the_run(monkeypatch):
    p = Play(monkeypatch, players=3)
    p.both(60, who=("p1", "p2", "p3"))
    send_from(p.server, p.room, "p2", {"t": "endrun"})
    had = max(p.kept())
    p.both(60, 60, ("p1", "p3"))
    assert p.decided() == {} and max(p.kept()) == had


# ------------------------------------------------- what somebody who has left had not said


def asks_for(p, who, slot, s, f):
    """What this game is answered: the first frame, and the input from there on."""
    p.server.sent.clear()
    send_from(p.server, p.room, who, {"t": "fill", "slot": slot, "s": s, "f": f, "epoch": p.room.input_epoch})
    got = [(m["f"], m["i"]) for m in p.server.to(client(p.room, who)) if m.get("t") == "fill"]
    return got[0] if got else None


def goes(p, who, how):
    if how == "ends the adventure":
        send_from(p.server, p.room, who, {"t": "endrun"})
    else:
        p.server.drop_client(p.room, client(p.room, who), "timed out")


@pytest.mark.parametrize("how", ["ends the adventure", "is gone"])
def test_they_stand_still_where_they_had_left_a_floor_alone(monkeypatch, how):
    """Their game was a screen further than the others' when they went. Nobody sends what the others need on this one, and they
    stood for good (dev133)."""
    p = Play(monkeypatch, players=3)
    p.both(60, who=("p1", "p2", "p3"))
    had = max(p.kept())
    p.say("p2", 6, s=2)
    assert asks_for(p, "p1", 2, 1, had + 1) is None, "they may say it yet"
    kept = p.kept()
    goes(p, "p2", how)
    first, still = asks_for(p, "p1", 2, 1, had + 1)
    assert (first, still) == (had + 1, [0] * srv.FILL_MAX_FRAMES)
    assert kept[had] == RIGHT and asks_for(p, "p3", 2, 1, had - 1) == (had - 1, ([RIGHT] * 2 + still)[:srv.FILL_MAX_FRAMES]), "the same for everybody"
    first, still = asks_for(p, "p3", 2, 1, had + 1 + srv.FILL_MAX_FRAMES)
    assert first == had + 1 + srv.FILL_MAX_FRAMES and not any(still), "and as long as that floor goes on"
    # not on the screen that they have left from, nor on a later one: `last` says from where on they are gone
    end = 6 + p.D
    assert asks_for(p, "p1", 2, 2, end) == (end, [RIGHT]) and asks_for(p, "p1", 2, 2, end + 1) is None and asks_for(p, "p1", 2, 3, p.D) is None


@pytest.mark.parametrize("how", ["ends the adventure", "is gone"])
def test_they_stand_still_in_a_gap_that_they_have_left(monkeypatch, how):
    """Their line was gone for a moment, the first packet after it came, and then they went. What was said after the gap is theirs."""
    p = Play(monkeypatch)
    p.both(60)
    had = max(p.kept())
    p.say("p2", had + 30, base=had + 25, values=[LEFT, 0, LEFT], known=had)
    kept = p.kept()
    goes(p, "p2", how)
    first, said = asks_for(p, "p1", 2, 1, had + 1)
    assert (first, said) == (had + 1, [0] * 24 + [LEFT, 0, LEFT]) and len(kept) == had + 28
    assert asks_for(p, "p1", 2, 1, had + 28) is None


def test_a_floor_of_which_nothing_came(monkeypatch):
    p = Play(monkeypatch, players=3)
    p.both(20, who=("p1", "p2", "p3"))
    p.say("p2", 6, s=3)
    goes(p, "p2", "is gone")
    assert asks_for(p, "p1", 2, 2, p.D) == (p.D, [0] * srv.FILL_MAX_FRAMES)


def test_what_is_only_forgotten_is_not_made_up(monkeypatch):
    """Some of the games have it, and played on with it."""
    p = Play(monkeypatch)
    for s in range(1, srv.INPUT_HISTORY_SEQS + 3):
        p.say("p2", 8, s=s)
    goes(p, "p2", "is gone")
    assert asks_for(p, "p1", 2, 1, p.D) is None and asks_for(p, "p1", 2, 3, p.D) is not None


def test_nothing_is_made_up_for_all_the_screens_before_one_far_ahead(monkeypatch):
    """No game of ours says that it is there. Whoever does could have the relay keep something for each screen in between, and write a line on it."""
    p = Play(monkeypatch)
    p.both(20)
    p.say("p2", 6, s=5000)
    goes(p, "p2", "is gone")
    for s in [*range(2, 40), *range(4960, 5000)]:
        asks_for(p, "p1", 2, s, 0)
    kept = p.room.departed_inputs[2]
    assert sorted(kept) == [1, *range(5000 - srv.INPUT_HISTORY_SEQS + 1, 5001)] and len(p.room.stood_still) == srv.INPUT_HISTORY_SEQS - 1


def test_nobody_asks_for_more_than_is_played(monkeypatch):
    """The next frame that is lacking, and no other. And no more a second than anybody plays."""
    p = Play(monkeypatch, players=3)
    p.both(20, who=("p1", "p2", "p3"))
    p.say("p2", 6, s=2)
    goes(p, "p2", "is gone")
    kept = p.room.departed_inputs[2][1]
    known = len(kept)
    assert asks_for(p, "p1", 2, 1, known + 1000) is None and len(kept) == known
    for _ in range(200):
        asks_for(p, "p1", 2, 1, len(kept))
    assert len(kept) < known + srv.intake.FRAMES_BURST + srv.FILL_MAX_FRAMES


def test_somebody_else_has_their_place_in_the_room_since(monkeypatch):
    """They wait in the camp and have pressed nothing in this run. It is about the one who was there before."""
    p = Play(monkeypatch, players=3)
    p.both(20, who=("p1", "p2", "p3"))
    had = max(p.kept())
    p.say("p2", 6, s=2)
    goes(p, "p2", "is gone")
    p.server.on_join(back.hello("join", "p9", 209, room=p.room.code, **dict(back.CAPS, coverv=1)), back.addr(209))
    assert client(p.room, "p9").slot == 2 and client(p.room, "p9").late_pending
    assert asks_for(p, "p1", 2, 1, had + 1) == (had + 1, [0] * srv.FILL_MAX_FRAMES)
    assert asks_for(p, "p1", srv.SIM_SLOT, 1, 0) is None, "the server's game presses nothing"


def test_one_that_creeps_nearer_is_not_catching_up(monkeypatch):
    """A frame every second or so: that would take a minute, and all that time nothing its
    player sees is what they play."""
    p = Play(monkeypatch)
    p.both(60)
    p.alone("p1", 60, 60)
    for f in range(120, 400):
        p.say("p1", f)
        p.say("p2", f - 60 + (f - 120) // 50, careful=1, known=max(p.kept()), base=max(p.kept()) + 1, values=[0])
        p.wait(17)
    assert p.late().stuck and "w" not in p.own()[-1]
