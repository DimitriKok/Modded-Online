"""Bombs and ropes during a level, decided by the simulation server (dev115).

The position checksum covers where a spelunker is, its health, layer and mount. Two
games could agree on all of it and hold different bomb counts until the next door.

Here three games run the shipped gate, checksum, judge and world-channel handler, and
talk through the real Python relay. The engine is faked: a spelunker is a table, and a
bomb thrown or picked up is a change to its inventory on a given frame of every game.

What has to hold: the answer about frame F arrives after F, so whatever a player threw
or picked up since F must survive it.

Run:  python -m pytest tests/test_server_supplies.py -q
"""
import json
import sys

import pytest

import test_checksum_detail as chk
import test_rollback_net as net
import test_sim_server as relay
import test_transition_menu_sync as gate

SRC = net.INPUT_SYNC
SECTION = net.between(SRC, "-- ------------------------------------------------- the server decides bombs and ropes",
                      "-- ------------------------------------------------- what happened to each spelunker")
JSON_LUA = (net.PACK / "src" / "json.lua").read_text(encoding="utf-8")

CHUNK = (gate.CHUNK + net.extract(SRC, "local function inRoster(netSlot)")
         + net.JUDGE + SECTION
         + net.between(SRC, "local CORE_SETTABLE", "-- ------------------------------------------------- phase 3")
         + net.MAJORITY + chk._block() + "local function onServerBeacon() end\n"
         + net.extract(SRC, "function module.rollbackVeto()")
         + net.extract(SRC, "function module.onFix(d, originSlot)")
         + net.extract(SRC, "local function onWorldMsg(slot, data)")
         + "\nonWorldMsgG, coreG, lookG = onWorldMsg, coreRecord, look\n")

MACHINE = """
me = %d
function sendServerBeacon() end
observer = me == 5
engagedScreen, seq = SCREEN.LEVEL, 3
levelScreen = SCREEN.LEVEL
module.supply = { samples = {}, made = {}, judged = 0 }
module.CHECK_EVERY = 120
serverLink.chk, serverLink.chkStreak, serverLink.MINORITY_STREAK = {}, 0, 3
serverLink.fixSeen, serverLink.fixes = {}, 0
checksums, desyncStreak, desyncReported, mismatchLines, mismatchTotal = {}, 0, false, 0, 0
DESYNC_STREAK_ALARM, MISMATCH_LINES = 3, 3
inputBuf = { [1] = { [3] = {} }, [2] = { [3] = {} } }
for f = 0, 3000 do inputBuf[1][3][f], inputBuf[2][3][f] = 0, 0 end
REDUNDANCY = 2000
host, out, lines, writes = 5, {}, {}, 0
local function inventory(b, r)
    local v = { bombs = b, ropes = r }
    return setmetatable({}, { __index = v, __newindex = function(_, k, x)
        if not playing then writes = writes + 1 end
        v[k] = x
    end })
end
function spelunker(uid, b, r)
    return { uid = uid, x = uid + 0.5, y = 100, velocityx = 0, velocityy = 0, health = 4, layer = 0,
        state = 0, move_state = 0, holding_uid = -1, inventory = inventory(b, r) }
end
world = { spelunker(10, 4, 4), spelunker(20, 4, 4) }
function get_player(i) return world[i] end
function get_entity() return nil end
prng, MASK = nil, {} -- no streams and nothing but spelunkers: tests/test_server_world.py
get_local_state = function() return {
    screen = levelScreen, loading = 0, pause = 0, time_level = offset,
    player_inputs = { player_slots = slots } } end
slots = { {}, {}, {}, {} }
Network = { slot = me, serverSupplies = true, config = {},
    isInRun = function() return true end, hostSlot = function() return host end,
    isServer = function() return me == 5 end,
    isWorldHost = function() return me == host end,
    sendWorld = function(m) out[#out + 1] = NetJson.encode(m) end }
EventSync = { runToken = 77, sameRun = function(r) return r == nil or r == 77 end,
    serverStepOut = function(why) steppedOut = why end }
DesyncLog = { event = function(fmt, ...) lines[#lines + 1] = string.format(fmt, ...) end,
    positionDesync = function() end }
function toast() end
-- frame -> what the engine does to this game's world in that frame
acts = {}
function frame()
    assert(preUpdateG() ~= true, "held")
    playing = true
    local act = acts[offset - 1]
    if act then act(world) end
    playing = false
end
"""


def machine(slot):
    rt = net.lua()
    rt.execute(gate.ENV % {"hold": gate.HOLD, "delay": gate.INPUT_DELAY, "seq": 3, "slot": slot})
    rt.execute(JSON_LUA)
    rt.execute(CHUNK)
    rt.execute(MACHINE % slot)
    return rt


HEALTH = 0  # whether a room's games also take health from the server (dev118)


@pytest.fixture(params=[0, 1], ids=["supplies", "with_health"], autouse=True)
def health(request, monkeypatch):
    """All of this holds whether or not the same message carries health."""
    monkeypatch.setattr(sys.modules[__name__], "HEALTH", request.param)
    return request.param


class Room:
    """Three games on one relay. `late` holds back what the server decided."""

    def __init__(self, supplyv=1, healthv=None):
        healthv = HEALTH if healthv is None else healthv
        self.relay = relay.Recorder()
        self.relay.on_create(relay.hello("create", "sim", 200, sim=1, inputv=1, supplyv=supplyv, healthv=healthv),
                             relay.addr(200))
        self.room = next(iter(self.relay.rooms.values()))
        for n in (1, 2):
            self.relay.on_join(relay.hello("join", f"p{n}", 200 + n, room=self.room.code, inputv=1, supplyv=1,
                                           healthv=1), relay.addr(200 + n))
        self.relay.start_run(self.room)
        self.start = relay.run_starts(self.relay, self.room.sim)[-1]
        self.games = {n: machine(n) for n in (1, 2, 5)}
        self.cids = {1: "p1", 2: "p2", 5: "sim"}
        self.late = []
        self.decisions = 0
        for rt in self.games.values():
            rt.globals().Network.serverSupplies = self.start.get("supplyv") == 1
            rt.globals().Network.serverHealth = self.start.get("healthv") == 1

    def act(self, slots, at, code):
        for n in slots:
            self.games[n].execute(f"acts[{at}] = function(w) {code} end")

    def carry(self, hold=False):
        """Everything the games sent, through the relay, to the others."""
        for n, rt in self.games.items():
            for text in list(rt.eval("out").values()):
                msg = {"t": "world", "d": json.loads(text), "epoch": self.room.input_epoch}
                self.relay.sent.clear()
                relay.send_from(self.relay, self.room, self.cids[n], msg)
                for other, cid in self.cids.items():
                    for packet in self.relay.to(self.room.clients[cid]):
                        if packet["d"]["k"] == "sup":
                            self.decisions += other == 1
                            if hold:
                                self.late.append((other, packet))
                                continue
                        self.deliver(other, packet)
            rt.execute("out = {}")

    def deliver(self, slot, packet):
        rt = self.games[slot]
        data, error = rt.eval("NetJson.decode")(json.dumps(packet["d"]))
        assert error is None
        rt.eval("onWorldMsgG")(packet["slot"], data)

    def release(self, order=lambda late: late):
        for slot, packet in order(self.late):
            self.deliver(slot, packet)
        self.late = []

    def play(self, upto, hold=False):
        while self.games[1].eval("offset") < upto:
            for rt in self.games.values():
                rt.execute("frame()")
            self.carry(hold)

    def bombs(self, player=1):
        return tuple(rt.eval(f"world[{player}].inventory.bombs") for rt in self.games.values())

    def lines(self, slot, word="SUPPLIES"):
        return [str(l) for l in self.games[slot].eval("lines").values() if word in str(l)]


THROW = "w[1].inventory.bombs = math.max(0, w[1].inventory.bombs - 1)"
PICKUP = "w[1].inventory.bombs = w[1].inventory.bombs + 3"


def test_same_positions_with_other_supplies_are_put_right_during_the_level():
    room = Room()
    assert room.start.get("supplyv") == 1
    room.act((1, 5), 50, THROW)  # player 2's game missed this one
    room.play(119)
    assert room.bombs() == (3, 4, 3)
    room.play(130)
    assert room.bombs() == (3, 3, 3)
    assert room.decisions == 1
    assert "p1 bombs 4 -> 3 ropes 4 -> 4" in room.lines(2)[0]
    assert room.games[1].eval("writes") == 0 and room.games[5].eval("writes") == 0
    assert not any(rt.eval("#errors") for rt in room.games.values())
    room.play(500)
    assert room.decisions == 1 and room.games[2].eval("writes") == 1, "settled: nothing more to say"


def test_a_room_in_agreement_sends_and_writes_nothing():
    room = Room()
    room.act((1, 2, 5), 50, THROW)
    room.act((1, 2, 5), 150, PICKUP)
    room.play(500)
    assert room.bombs() == (6, 6, 6) and room.decisions == 0
    assert all(rt.eval("writes") == 0 for rt in room.games.values())


@pytest.mark.parametrize("later,now", [(THROW, 2), (PICKUP, 6)])
def test_what_was_thrown_or_picked_up_since_the_judged_frame_survives(later, now):
    room = Room()
    room.act((1, 5), 50, THROW)
    room.act((1, 2, 5), 140, later)  # after 120 was judged, before its answer lands
    room.play(160, hold=True)
    assert room.bombs() == (now, now + 1, now)
    room.release()
    room.play(170)
    assert room.bombs() == (now, now, now), "an absolute 3 would have undone the newer action"


def test_an_answer_later_than_the_next_sample_is_not_applied_twice():
    room = Room()
    room.act((1, 5), 50, THROW)
    room.play(250, hold=True)  # 120 and 240 both judged; neither has arrived
    assert room.decisions == 2
    first, second = [p for slot, p in room.late if slot == 2]
    room.deliver(2, first)
    room.play(255)
    assert room.bombs() == (3, 3, 3)
    room.deliver(2, second)  # about a sample taken before the first was applied
    room.play(260)
    assert room.bombs() == (3, 3, 3)
    room.play(400)
    assert room.bombs() == (3, 3, 3)


@pytest.mark.parametrize("order", [lambda late: late + late, lambda late: late[::-1] + late])
def test_duplicates_and_reordering_change_nothing_more(order):
    room = Room()
    room.act((1, 5), 50, THROW)
    room.play(250, hold=True)
    late = list(room.late)
    room.release(order)
    room.play(255)
    assert room.bombs() == (3, 3, 3)
    room.late = late
    room.release(order)
    room.play(300)
    assert room.bombs() == (3, 3, 3) and room.games[2].eval("writes") == 1


def test_an_older_answer_after_a_newer_one_was_applied_is_dropped():
    room = Room()
    room.act((1, 5), 50, THROW)
    room.play(250, hold=True)
    first, second = [p for slot, p in room.late if slot == 2]
    for packet in (second, first):
        room.deliver(2, packet)
        room.play(room.games[1].eval("offset") + 5)
        assert room.bombs() == (3, 3, 3)


def test_a_lost_answer_is_given_again_at_the_next_check():
    room = Room()
    room.act((1, 5), 50, THROW)
    room.play(200, hold=True)
    room.late = []  # lost
    room.play(250)
    assert room.bombs() == (3, 3, 3)


def test_ropes_and_a_count_at_the_limit():
    room = Room()
    room.act((5, 1), 50, "w[2].inventory.ropes = 99")
    room.act((2,), 50, "w[2].inventory.ropes = 98")
    room.act((1, 2, 5), 140, "w[2].inventory.ropes = math.min(99, w[2].inventory.ropes + 3)")
    room.play(245, hold=True)
    assert [rt.eval("world[2].inventory.ropes") for rt in room.games.values()] == [99, 99, 99]
    room.release()
    room.play(250)
    assert room.games[2].eval("module.supply.judged") == 120
    assert [rt.eval("world[2].inventory.ropes") for rt in room.games.values()] == [99, 99, 99]


def test_never_below_none():
    room = Room()
    room.act((1, 5), 50, "w[1].inventory.bombs = 0")
    room.act((2,), 50, "w[1].inventory.bombs = 1")
    room.act((2,), 140, THROW)  # it had one to throw here, and nowhere else
    room.play(160, hold=True)
    room.release()
    room.play(300)
    assert room.bombs() == (0, 0, 0)


def test_both_players_wrong_differently_are_both_put_right():
    room = Room()
    room.act((1,), 50, "w[1].inventory.bombs = 7")
    room.act((2,), 50, "w[1].inventory.bombs = 1")
    room.play(130)
    assert room.bombs() == (4, 4, 4)


def test_two_players_who_agree_outvote_the_server_and_it_takes_their_count():
    """Dev115 left the server with its own count, which the door then gave everyone."""
    room = Room()
    room.act((5,), 50, THROW)
    room.play(500)
    assert room.bombs() == (4, 4, 4) and room.decisions == 0
    assert [rt.eval("writes") for rt in room.games.values()] == [0, 0, 1]
    assert "every player agrees on another count: taken" in room.lines(5)[0]


def test_what_the_server_threw_since_survives_taking_the_players_count():
    room = Room()
    room.act((5,), 50, PICKUP)
    room.act((1, 2, 5), 120, THROW)  # the frame after the sample, before it is judged
    room.play(130)
    assert room.bombs() == (3, 3, 3)
    room.play(500)
    assert room.bombs() == (3, 3, 3) and room.games[5].eval("writes") == 1


def test_a_floor_a_drill_came_back_different_on_is_no_witness():
    room = Room()
    room.act((5,), 50, THROW)
    for n in (1, 2):
        room.games[n].execute("Rollback = { suspect = function() return true end }")
    room.play(130)
    assert room.bombs() == (3, 3, 3)


def test_a_player_whose_positions_differ_is_left_to_the_position_correction():
    room = Room()
    room.act((2,), 50, THROW + "; w[1].x = 30.5")
    room.play(130)
    assert room.bombs() == (4, 3, 4) and room.decisions == 0
    assert room.lines(5, "CORRECTION sent for 3:120 to slot(s) 2")


@pytest.mark.parametrize("change", ["world[1].health = 0", "world[1] = nil",
                                    "world[1] = spelunker(11, 4, 4)"])
def test_a_spelunker_that_died_or_came_back_since_keeps_its_own_kit(change):
    room = Room()
    room.act((1, 5), 50, THROW)
    room.play(140, hold=True)
    room.games[2].execute(change)
    room.release()
    room.play(150, hold=True)
    assert room.games[2].eval("writes") == 0


@pytest.mark.parametrize("change", [
    "seq = 4", "EventSync.runToken = 5; EventSync.sameRun = function(r) return r == 5 end",
    "host = 1", "Network.serverSupplies = false", "active = false"])
def test_an_answer_for_another_screen_run_or_host_is_refused(change):
    room = Room()
    room.act((1, 5), 50, THROW)
    room.play(140, hold=True)
    room.games[2].execute(change)
    room.release()
    assert room.games[2].eval("module.supply.waiting") is None


def test_a_handoff_or_a_warp_before_the_next_frame_still_stops_it():
    room = Room()
    room.act((1, 5), 50, THROW)
    room.play(140, hold=True)
    room.release()
    room.games[2].execute("awaitLoadBoundary = true; module.settleSupplies(false)")
    assert room.games[2].eval("writes") == 0
    room.games[2].execute("awaitLoadBoundary = false; host = 1; module.settleSupplies(false)")
    assert room.games[2].eval("writes") == 0 and room.games[2].eval("module.supply.waiting") is None


def test_an_answer_can_arrive_before_a_slower_player_reaches_the_frame():
    room = Room()
    room.games[2].execute("world[1].inventory.bombs = 5; writes = 0")
    room.play(118)
    room.deliver(2, {"slot": 5, "d": {"k": "sup", "s": 3, "f": 120, "to": [2], "p": {"1": [4, 4, 0]}, "r": 77}})
    room.play(120, hold=True)
    assert room.games[2].eval("writes") == 0
    room.play(123, hold=True)
    assert room.bombs() == (4, 4, 4)


def test_a_departed_spelunker_is_left_out():
    room = Room()
    for rt in room.games.values():
        rt.execute("goneSlots[1] = { seq = 3, upto = 60 }; Rollback = nil")
    room.act((5,), 50, THROW)
    room.play(130)
    assert room.decisions == 0


def test_an_unreadable_inventory_is_not_a_count_of_none():
    room = Room()
    room.games[2].execute("world[1].inventory = nil")
    room.play(300)
    assert room.decisions == 0 and not room.games[2].eval("#errors")


# ------------------------------------------------------------------ the relay


GOOD = {"k": "sup", "s": 3, "f": 120, "to": [2], "p": {"1": [3, 4]}, "r": 77}
GOOD_HEALTH = dict(GOOD, p={"1": [3, 4, 2]})


def passed(room, cid, d, epoch=None):
    room.relay.sent.clear()
    relay.send_from(room.relay, room.room, cid,
                    {"t": "world", "d": d, "epoch": room.room.input_epoch if epoch is None else epoch})
    return [p["d"] for p in room.relay.to(room.room.clients["p1" if cid != "p1" else "p2"])]


def test_only_the_hosting_simulation_game_decides_and_only_for_this_run(health):
    room, GOOD = Room(), GOOD_HEALTH if health else globals()["GOOD"]
    assert passed(room, "sim", GOOD) == [GOOD]
    assert passed(room, "p2", GOOD) == [] and passed(room, "p1", GOOD) == []
    old = room.room.input_epoch
    room.relay.start_run(room.room)
    assert passed(room, "sim", GOOD, epoch=old) == []
    assert passed(room, "sim", GOOD) == [GOOD]
    relay.send_from(room.relay, room.room, "sim", {"t": "resign"})
    assert passed(room, "sim", GOOD) == []


@pytest.mark.parametrize("bad", [{"p": {}}, {"p": {"5": [1, 1]}}, {"p": {"1": [1]}}, {"p": {"1": [-1, 0]}},
                                 {"p": {"1": [256, 0]}}, {"p": {"1": [True, 0]}}, {"p": None}, {"p": []},
                                 {"to": []}, {"to": [5]}, {"to": None}, {"f": 0}, {"f": 1.5}, {"s": True},
                                 {"money": 1}])
def test_the_relay_refuses_a_malformed_decision(bad):
    room = Room(healthv=0)
    assert passed(room, "sim", dict(GOOD, **bad)) == []


def test_supplies_are_negotiated_for_every_participant():
    room = Room(supplyv=0)
    assert "supplyv" not in room.start
    assert passed(room, "sim", GOOD) == []
    room.act((1, 5), 50, THROW)
    room.play(130)
    assert room.bombs() == (3, 4, 3) and room.decisions == 0, "the door puts it right, as before"
    assert '"b":' not in room.games[1].eval("NetJson.encode({b = module.sampleSupplies()})")


# ------------------------------------------------------------------ with rollback


def rollback_rt(tmp_path, flag):
    """The one-machine rollback harness: the real gate and the real rollback, with these
    decisions added to its chunk and bombs in the saved world."""
    rt = net.e2e(tmp_path, 0, flag)
    rt.execute(net.extract(SRC, "local function pastCutoff(gone)")
               + net.extract(SRC, "local function inRoster(netSlot)")
               + net.JUDGE + SECTION
               + net.between(SRC, "local CORE_SETTABLE", "-- ------------------------------------------------- phase 3"))
    rt.execute("""
        module.supply = { samples = {}, made = {}, judged = 0 }
        MASK = {} -- nothing but spelunkers to compare
        Network.serverSupplies = true
        Network.hostSlot = function() return 5 end
        module.sendChecksum = function() module.sampleSupplies() end
        for i = 1, 2 do world[i].uid, world[i].health, world[i].bombs, world[i].ropes = i * 10, 4, 4, 4 end
        function get_player(i)
            local e = world[i]
            return setmetatable({ inventory = setmetatable({}, { __index = e,
                __newindex = function(_, k, v) e[k] = v end }) }, { __index = e })
        end
        local plainStep = step
        function step()
            plainStep()
            if st.time_level % 50 == 0 and world[1].bombs > 0 then world[1].bombs = world[1].bombs - 1 end
            if st.time_level % 70 == 0 then world[1].bombs = world[1].bombs + 1 end
        end
    """)
    return rt


def test_a_replay_across_the_frame_it_was_applied_on_applies_it_again(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    drilled, plain = rollback_rt(tmp_path / "a", "drill=1\ncorrect=1"), rollback_rt(tmp_path / "b", None)
    for rt in (drilled, plain):
        net.run_to(rt, 135)
        had = rt.eval("module.supply.samples[120][1][1]")
        rt.execute(f"module.onSupplies({{ s = seq, f = 120, to = {{ 1 }}, r = 77, p = {{ ['1'] = {{ {had + 3}, 2 }} }} }}, 5)")
        net.run_to(rt, 600)
        assert rt.eval("#module.supply.made") == 1
        assert rt.eval("module.supply.made[1].at") == 135
        assert rt.eval("#errors") == 0
    assert drilled.eval("Rollback.stats.replays") >= 2
    assert drilled.eval("Rollback.stats.failed") == 0
    for field in ("bombs", "ropes"):
        assert drilled.eval(f"world[1].{field}") == plain.eval(f"world[1].{field}")
    assert plain.eval("world[1].ropes") == 2


def test_a_replay_that_starts_before_it_keeps_the_correction_once(tmp_path):
    rt = rollback_rt(tmp_path, "correct=1")
    net.run_to(rt, 135)
    had = rt.eval("module.supply.samples[120][1][1]")
    rt.execute(f"module.onSupplies({{ s = seq, f = 120, to = {{ 1 }}, r = 77, p = {{ ['1'] = {{ {had + 3}, 4 }} }} }}, 5)")
    net.run_to(rt, 145)
    now = rt.eval("world[1].bombs")
    rt.execute("Rollback.request({ kind = 'predict', seq = seq, at = 125, failed = function(w) error(w) end })")
    net.run_to(rt, 146)
    assert rt.eval("Rollback.stats.replays") == 1
    assert rt.eval("world[1].bombs") == now
    # the server's own kit goes in at 120: the difference belongs to the world it replaced
    rt.execute(f"""Rollback.request({{ kind = 'correct', seq = seq, fixAt = 120, failed = function(w) error(w) end,
        fix = function() module.applyCore({{ ['1'] = {{ n = 1, b = {had + 3}, r = 4 }} }}) end }})""")
    net.run_to(rt, 147)
    assert rt.eval("Rollback.stats.replays") == 2
    assert rt.eval("world[1].bombs") == now
    assert rt.eval("#module.supply.made") == 0
