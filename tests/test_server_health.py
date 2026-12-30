"""Health during a level, decided by the simulation server (dev118).

Health is in the position checksum. A game whose spelunkers stood where everybody
else's did, with one heart more, counted as a world of its own: the player was sent a
position correction ordinary play does not take, or the server left the run after
three checks. Nothing put the heart right before the door.

Now such a difference is judged by itself, in the same message as bombs and ropes and
applied the same way, as a difference. What has to hold: a hit or a cure since the
judged frame survives it, it neither kills nor revives, and an event that reaches one
game a moment before another is no difference at all.

Three games run the shipped gate, checksum and judge through the real Python relay
(tests/test_server_supplies.py).

Run:  python -m pytest tests/test_server_health.py -q
"""
import pytest

import test_checksum_detail as chk
import test_rollback_net as net
import test_server_supplies as three
import test_sim_server as relay

HEAL = "w[1].health = w[1].health + 1"
HIT = "w[1].health = math.max(0, w[1].health - 1)"


class Room(three.Room):
    """...with a count of the health this mod wrote, not the engine."""

    def __init__(self, healthv=1):
        super().__init__(healthv=healthv)
        for rt in self.games.values():
            rt.execute("""
                healthWrites = 0
                local plain = spelunker
                function spelunker(...)
                    local v = plain(...)
                    return setmetatable({}, { __index = v, __newindex = function(_, k, x)
                        if k == "health" and not playing then healthWrites = healthWrites + 1 end
                        v[k] = x
                    end })
                end
                world = { spelunker(10, 4, 4), spelunker(20, 4, 4) }
            """)

    def health(self, player=1):
        return tuple(rt.eval(f"world[{player}].health") for rt in self.games.values())

    def wrote(self):
        return tuple(rt.eval("healthWrites") for rt in self.games.values())

    def quiet(self):
        """Nobody left, nobody was told its spelunkers moved differently, no errors."""
        for slot, rt in self.games.items():
            assert rt.eval("steppedOut") is None, slot
            assert rt.eval("desyncReported") is False, slot
            assert rt.eval("#errors") == 0, slot
            assert self.lines(slot, "CORRECTION") == [], slot
        assert self.games[5].eval("serverLink.chkStreak") == 0


@pytest.mark.parametrize("change,health", [(HEAL, 5), (HIT, 3)])
def test_a_heart_one_player_has_alone_is_put_right_during_the_level(change, health):
    room = Room()
    assert room.start.get("healthv") == 1
    room.act((1, 5), 50, change)  # player 2's game missed it
    room.play(239)
    assert room.health() == (health, 4, health), "one check is not enough"
    room.play(250)
    assert room.health() == (health, health, health)
    assert room.decisions == 1 and room.wrote() == (0, 1, 0)
    assert f"health 4 -> {health}" in room.lines(2)[0]
    room.play(1000)
    assert room.decisions == 1 and room.wrote() == (0, 1, 0)
    room.quiet()


def test_a_room_in_agreement_sends_and_writes_nothing():
    room = Room()
    for at, change in ((50, HIT), (119, HIT), (120, HEAL), (300, HEAL), (400, HIT)):
        room.act((1, 2, 5), at, change)
    room.play(700)
    assert room.health() == (3, 3, 3) and room.decisions == 0 and room.wrote() == (0, 0, 0)
    room.quiet()


@pytest.mark.parametrize("slots", [(1,), (2,), (5,), (1, 5), (1, 2)])
def test_the_same_event_a_moment_apart_is_no_difference(slots):
    """A poison tick or a mod's timer just before a check here and just after it there.
    Answering it takes a heart from a spelunker about to lose that one anyway: with two
    left, that is a death on one game only."""
    room = Room()
    others = [n for n in (1, 2, 5) if n not in slots]
    for rt in room.games.values():
        rt.execute("world[1].health = 2; healthWrites = 0")
    room.act(slots, 100, HIT)
    room.act(others, 200, HIT)
    room.play(700)
    assert room.health() == (1, 1, 1) and room.decisions == 0 and room.wrote() == (0, 0, 0)
    room.quiet()


@pytest.mark.parametrize("later,now", [(HIT, 4), (HEAL, 6)])
def test_a_hit_or_a_cure_since_the_judged_frame_survives(later, now):
    room = Room()
    room.act((1, 5), 50, HEAL)
    room.act((1, 2, 5), 260, later)  # after 240 was judged, before its answer lands
    room.play(280, hold=True)
    assert room.health() == (now, now - 1, now)
    room.release()
    room.play(290)
    assert room.health() == (now, now, now), "an absolute 5 would have undone the newer event"


def test_an_answer_later_than_the_next_sample_is_not_applied_twice():
    room = Room()
    room.act((1, 5), 50, HEAL)
    room.play(370, hold=True)  # 240 and 360 both answered, neither has arrived
    assert room.decisions == 2
    late = [p for slot, p in room.late if slot == 2]
    for packet in (late[0], late[1], late[0], late[1]):
        room.deliver(2, packet)
        room.play(room.games[1].eval("offset") + 3, hold=True)
        assert room.health() == (5, 5, 5)
    assert room.wrote() == (0, 1, 0)


@pytest.mark.parametrize("lost", [120, 240])
def test_a_lost_answer_or_a_lost_checksum_only_delays_it(lost):
    room = Room()
    room.act((1, 5), 50, HEAL)
    room.play(lost)
    for rt in room.games.values():
        rt.execute("frame()")
    if lost == 120:
        room.games[2].execute("out = {}")  # its checksum
        room.carry()
    else:
        room.carry(hold=True)
        room.late = []
    room.play(359)
    assert room.health() == (5, 4, 5)
    room.play(370)
    assert room.health() == (5, 5, 5)
    room.quiet()


def test_a_difference_that_keeps_growing_is_put_right_too():
    room = Room()
    for at in range(100, 1000, 100):
        room.act((2,), at, HEAL)  # a mod that heals on one game alone
    room.play(1100)
    assert room.health()[0] == 4 and room.health()[1] <= 5
    room.quiet()
    room.play(1450)
    assert room.health() == (4, 4, 4)


def test_it_never_kills():
    room = Room()
    room.act((1, 5), 50, "w[1].health = 1")
    room.act((2,), 260, "w[1].health = 2")  # hurt here, on its way to no health at all
    room.play(280, hold=True)
    room.release()
    room.play(300, hold=True)
    assert room.health() == (1, 1, 1)


@pytest.mark.parametrize("change", ["world[1].health = 0", "world[1] = nil", "world[1] = spelunker(11, 4, 4)"])
def test_it_never_revives_and_leaves_a_spelunker_that_came_back_alone(change):
    room = Room()
    room.act((1, 5), 50, HEAL)
    room.play(260, hold=True)
    room.games[2].execute(change + "; healthWrites = 0")
    room.release()
    room.play(270, hold=True)
    assert room.games[2].eval("healthWrites") == 0


def test_never_past_what_one_spelunker_can_have():
    room = Room()
    room.act((1, 5), 50, "w[1].health = 99")
    room.act((2,), 50, "w[1].health = 98")
    room.act((1, 2, 5), 260, "w[1].health = math.min(99, w[1].health + 6)")
    room.play(280, hold=True)
    room.release()
    room.play(300)
    assert room.health() == (99, 99, 99)


# ------------------------------------------------- the server is the odd one out


def test_two_players_who_agree_outvote_the_server_and_it_stays_in_the_run():
    room = Room()
    room.act((5,), 50, HIT)
    room.play(250)
    assert room.health() == (4, 4, 4)
    room.play(1000)
    assert room.health() == (4, 4, 4) and room.decisions == 0 and room.wrote() == (0, 0, 1)
    room.quiet()
    assert any("every player agrees on another count: taken" in l for l in room.lines(5))
    assert "from the players" in room.lines(5)[-1] and "health 3 -> 4" in room.lines(5)[-1]


def test_a_floor_a_drill_came_back_different_on_is_no_witness():
    room = Room()
    room.act((5,), 50, HIT)
    for n in (1, 2):
        room.games[n].execute("Rollback = { suspect = function() return true end }")
    room.play(250)
    assert room.health() == (3, 3, 3)


def test_bombs_and_health_are_each_decided_on_their_own():
    room = Room()
    room.act((5,), 50, three.THROW)     # the server alone missed a bomb
    room.act((1, 5), 50, HEAL)          # and player 2 alone a cure
    room.play(130)
    assert room.bombs() == (4, 4, 4) and room.health() == (5, 4, 5)
    room.play(250)
    assert room.bombs() == (4, 4, 4) and room.health() == (5, 5, 5)
    room.quiet()


def test_bombs_are_put_right_where_health_differs_as_well():
    room = Room()
    room.act((1, 5), 50, three.THROW + "; " + HEAL)
    room.play(130)
    assert room.bombs() == (3, 3, 3), "at once, as before"
    room.play(250)
    assert room.health() == (5, 5, 5)


@pytest.mark.parametrize("players,room_has,players_decide", [
    ("{4,4,5},{4,4,5},{4,4,5}", 5, True), ("{4,4,5},{4,4,5},{4,4,3}", 3, False),
    ("{4,4,5}", 3, False), ("", 3, False), ("{4,4,3},{4,4,3}", 3, False)])
def test_only_every_player_together_outvotes_the_server(players, room_has, players_decide):
    rt = three.machine(5)
    rt.execute(f"numbers, theirs = module.roomSupplies({{4,4,3}}, {{ {players} }}, 3, 3)")
    assert rt.eval("numbers[3]") == room_has and rt.eval("theirs") is players_decide


# ------------------------------------------------- what is not health alone


@pytest.mark.parametrize("change", ["w[1].x = 30.5", "w[1].layer = 1", "w[1].overlay = { type = { id = 15 } }",
                                    "w[2].x = 40.5", "w[2].health = 0", "w[2] = nil"])
def test_a_world_that_differs_in_more_is_left_to_the_position_correction(change):
    room = Room()
    room.act((2,), 50, HEAL + "; " + change)
    room.play(500)
    assert room.decisions == 0 and room.health()[1] == 5
    assert room.lines(5, "CORRECTION sent for 3:120 to slot(s) 2")


@pytest.mark.parametrize("change", ["w[1].health = 0", "w[1] = nil"])
def test_dead_on_the_server_alone_still_moves_it_out(change):
    room = Room()
    room.act((5,), 50, change)
    room.play(370)
    assert "moved differently" in room.games[5].eval("steppedOut")


def test_the_players_alarm_waits_while_the_server_settles_it_and_not_after_it_has_gone():
    room = Room()
    room.act((1, 5), 50, HEAL)
    room.play(700, hold=True)  # every answer lost
    for n in (1, 2):
        assert room.games[n].eval("desyncReported") is False
        assert room.lines(n, "CHECKSUM MISMATCH at 3:120"), "written down all the same"
    for rt in room.games.values():
        rt.execute("host = 1")
    room.play(1090, hold=True)
    assert room.games[1].eval("desyncReported") is True and room.games[2].eval("desyncReported") is True


def test_no_floor_is_restarted_for_a_heart():
    room = Room()
    for rt in room.games.values():
        rt.execute("Network.config.autoFloorResync = true")
    room.act((1, 5), 50, HEAL)
    room.play(500, hold=True)  # every answer lost
    assert room.games[5].eval("module.canRecover(2, 3, 480)") is False
    room.quiet()


# ------------------------------------------------- the wire


def test_the_players_own_checksum_is_the_one_it_was():
    """Players compare checksums among themselves too, and after the server has gone."""
    rt = chk.runtime()
    rt.execute("""players[1].overlay = { type = { id = 900 } }; players[2].layer = 1
        coopSlots[3], coopSlots[4] = 3, 4; players[3] = { x = 1.0, y = 2.0, health = 0, layer = 0 }""")
    want = 0
    for part in (34 + 1090 * 1000, 2 * 7 + 900 * 13, 42 + 1090 * 1000, 3 * 7 + 17, 1, 1):
        want = (want * 31 + part) % 2147483647
    assert chk.send(rt)["h"] == want


def test_health_is_negotiated_for_every_participant():
    room = Room(healthv=0)
    assert room.start.get("supplyv") == 1 and "healthv" not in room.start
    room.act((1, 5), 50, HEAL)
    room.play(490)
    assert room.health() == (5, 4, 5) and room.decisions == 0, "the door puts it right, as before"
    assert room.lines(5, "CORRECTION sent for 3:120 to slot(s) 2")
    room.games[1].execute("sampled = module.sampleSupplies()")
    assert room.games[1].eval("#sampled['1']") == 2


def test_a_room_without_supply_decisions_has_none_about_health():
    assert "healthv" not in three.Room(supplyv=0, healthv=1).start


@pytest.mark.parametrize("p,passes", [([3, 4, 2], True), ([3, 4, 0], True), ([3, 4, 255], True), ([3, 4], False),
                                      ([3, 4, 256], False), ([3, 4, -1], False), ([3, 4, True], False),
                                      ([3, 4, 1.5], False), ([3, 4, 2, 1], False)])
def test_the_relay_checks_the_health_it_passes_on(p, passes):
    room = Room()
    d = dict(three.GOOD, p={"1": p})
    assert three.passed(room, "sim", d) == ([d] if passes else [])
    assert three.passed(room, "p1", d) == []


@pytest.mark.parametrize("b", [None, {}, {"1": [4, 4]}, {"1": [4, 4, 0]}, {"1": [4, 4, "5"]}, "5"])
def test_a_report_without_a_readable_health_is_judged_as_before(b):
    room = Room()
    room.act((2,), 50, HEAL)
    room.play(118)
    room.games[2].globals().fake = net_table(room.games[2], b)
    room.games[2].execute("module.sampleSupplies = function() return fake end")
    room.play(130)
    assert room.games[5].eval("#errors") == 0 and room.decisions == 0
    assert room.lines(5, "CORRECTION sent for 3:120 to slot(s) 2")


def net_table(rt, value):
    if not isinstance(value, dict):
        return value
    t = rt.eval("{}")
    for k, row in value.items():
        t[k] = rt.table(*row)
    return t


# ------------------------------------------------------------------ with rollback


def test_a_replay_across_the_frame_it_was_applied_on_applies_it_again(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    drilled = three.rollback_rt(tmp_path / "a", "drill=1\ncorrect=1")
    plain = three.rollback_rt(tmp_path / "b", None)
    for rt in (drilled, plain):
        rt.execute("Network.serverHealth = true; world[1].health = 50")
        rt.execute("""
            function get_player(i)
                local e = world[i]
                local function put(_, k, v) e[k] = v end
                return setmetatable({ inventory = setmetatable({}, { __index = e, __newindex = put }) },
                    { __index = e, __newindex = put })
            end
            local before = step
            function step() before(); if st.time_level % 90 == 0 then world[1].health = world[1].health - 1 end end""")
        net.run_to(rt, 135)
        had = [rt.eval(f"module.supply.samples[120][1][{i}]") for i in (1, 2, 3)]
        rt.execute(f"""module.onSupplies({{ s = seq, f = 120, to = {{ 1 }}, r = 77,
            p = {{ ['1'] = {{ {had[0]}, {had[1]}, {had[2] + 5} }} }} }}, 5)""")
        net.run_to(rt, 600)
        assert rt.eval("#module.supply.made") == 1 and rt.eval("module.supply.made[1].at") == 135
        assert rt.eval("#errors") == 0
    assert drilled.eval("Rollback.stats.replays") >= 2 and drilled.eval("Rollback.stats.failed") == 0
    assert drilled.eval("world[1].health") == plain.eval("world[1].health")
    ticks = sum(1 for f in range(1, plain.eval("st.time_level") + 1) if f % 90 == 0)
    assert plain.eval("world[1].health") == 55 - ticks
