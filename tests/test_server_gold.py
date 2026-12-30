"""Gold during a level, decided by the simulation server (dev124).

Room RAJY (dev123, 23 December 2026): the owner's test put a gold bar on one game only. Player 1
walked into it before the server had it taken away, and that game showed 500 more than the
other for as long as they played. The same happened with the bar on the server's game.

The only thing that ever compared gold is eventSync's sync at the start of a floor, and it
compares what was collected on that floor, which is nothing at its start.

Three games run the shipped gate, checksum and judge through the real Python relay
(tests/test_server_supplies.py).

Run:  python -m pytest tests/test_server_gold.py -q
"""
import pytest

import test_rollback_net as net
import test_server_supplies as three
import test_sim_server as relay

ENGINE = """
module.gold = { samples = {}, made = {}, judged = 0 } -- every screen begins with one (engage)
goldWrites = 0
local function counted(v)
    return setmetatable({}, { __index = v, __newindex = function(_, k, x)
        if not playing then goldWrites = goldWrites + 1 end
        v[k] = x
    end })
end
purses = {}
for i = 1, 4 do
    purses[i] = counted({ bombs = i < 3 and 4 or 0, ropes = i < 3 and 4 or 0, money = 0, collected_money_total = 0 })
end
for i = 1, 2 do world[i].inventory = purses[i] end
run = counted({ money_shop_total = 0 })
local plain = get_local_state
get_local_state = function()
    local v = plain()
    v.items = { player_inventory = purses }
    return setmetatable({}, { __index = function(_, k)
        if k == "money_shop_total" then return run.money_shop_total end
        return v[k]
    end, __newindex = run })
end
function total() -- what the screen shows (Overlunky's get_current_money)
    local n = run.money_shop_total
    for i = 1, 4 do n = n + purses[i].money + purses[i].collected_money_total end
    return n
end
goldWrites = 0
"""


class Room(three.Room):
    def __init__(self, goldv=(1, 1, 1), players=2):
        self.relay = relay.Recorder()
        hello = lambda t, cid, port, v, **more: relay.hello(
            t, cid, port, inputv=1, supplyv=1, healthv=1, **dict(more, **({"goldv": v} if v else {})))
        self.relay.on_create(hello("create", "sim", 200, goldv[2], sim=1), relay.addr(200))
        self.room = next(iter(self.relay.rooms.values()))
        for n in range(1, players + 1):
            self.relay.on_join(hello("join", f"p{n}", 200 + n, goldv[n - 1], room=self.room.code), relay.addr(200 + n))
        self.relay.start_run(self.room)
        self.start = relay.run_starts(self.relay, self.room.sim)[-1]
        self.cids = {n: f"p{n}" for n in range(1, players + 1)} | {5: "sim"}
        self.games = {n: three.machine(n) for n in self.cids}
        self.late, self.decisions, self.told, self.drop = [], 0, [], None
        for rt in self.games.values():
            rt.execute(ENGINE)
            rt.globals().Network.serverSupplies = self.start.get("supplyv") == 1
            rt.globals().Network.serverHealth = self.start.get("healthv") == 1
            rt.globals().Network.serverGold = self.start.get("goldv") == 1
            if players == 1:
                rt.execute("coopSlots = { [1] = 1 }; world[2] = nil")

    def carry(self, hold=False):
        """`hold`: what the server decides about gold waits (release)."""
        for n, rt in self.games.items():
            for text in list(rt.eval("out").values()):
                self.relay.sent.clear()
                relay.send_from(self.relay, self.room, self.cids[n],
                                {"t": "world", "d": three.json.loads(text), "epoch": self.room.input_epoch})
                for other, cid in self.cids.items():
                    for packet in self.relay.to(self.room.clients[cid]):
                        if packet["d"]["k"] == "gold":
                            self.told.append((other, packet["d"]))
                            if hold:
                                self.late.append((other, packet))
                                continue
                        self.deliver(other, packet)
            rt.execute("out = {}")

    def totals(self):
        return tuple(rt.eval("total()") for rt in self.games.values())

    def purse(self, i, field="money"):
        return tuple(rt.eval(f"purses[{i}].{field}") for rt in self.games.values())

    def wrote(self):
        return tuple(rt.eval("goldWrites") for rt in self.games.values())

    def quiet(self):
        for slot, rt in self.games.items():
            assert rt.eval("steppedOut") is None and rt.eval("desyncReported") is False, slot
            assert rt.eval("#errors") == 0, (slot, rt.eval("errors[1]"))
            assert self.lines(slot, "CORRECTION") == [] and self.lines(slot, "SUPPLIES") == [], slot


def gold(n, who=1):
    return f"purses[{who}].money = purses[{who}].money + {n}"


def shops(n):
    return f"run.money_shop_total = run.money_shop_total + {n}"


@pytest.mark.parametrize("wrong,at", [(1, 0), (2, 1), (5, 2)])
def test_gold_picked_up_on_one_game_only_goes_again(wrong, at):
    """The owner's test: 500 on the one, nothing on the others."""
    room = Room()
    assert room.start.get("goldv") == 1
    room.act((wrong,), 50, gold(500))
    room.play(239)
    assert room.totals()[at] == 500, "one check is not enough"
    room.play(250)
    assert room.totals() == (0, 0, 0)
    assert room.told == ([] if wrong == 5 else [(wrong, {"k": "gold", "s": 3, "f": 240, "to": wrong, "m": {"1": 0}, "r": 77})])
    assert "p1 500 -> 0" in room.lines(wrong, "GOLD from")[0]
    assert ("the players" if wrong == 5 else "the server") in room.lines(wrong, "GOLD from")[0]
    writes = room.wrote()
    assert [bool(n) for n in writes] == [n == wrong for n in room.games]
    room.play(1000)
    assert room.totals() == (0, 0, 0) and room.wrote() == writes and len(room.told) <= 1
    room.quiet()


@pytest.mark.parametrize("missed", [1, 2, 5])
def test_gold_one_game_missed_comes(missed):
    room = Room()
    room.act([n for n in room.games if n != missed], 50, gold(500))
    room.play(250)
    assert room.totals() == (500, 500, 500)
    room.play(600)
    room.quiet()


def test_a_room_in_agreement_sends_and_writes_nothing():
    room = Room()
    for at, change in ((50, gold(500)), (119, gold(100, 2)), (120, shops(-300)), (300, gold(1500))):
        room.act((1, 2, 5), at, change)
    room.play(700)
    assert room.totals() == (1800,) * 3 and room.told == [] and room.wrote() == (0, 0, 0)
    assert all(room.lines(n, "GOLD") == [] for n in room.games)
    room.quiet()


def test_the_same_gold_a_moment_apart_is_no_difference():
    room = Room()
    room.act((1, 5), 100, gold(500))
    room.act((2,), 200, gold(500))
    room.play(700)
    assert room.totals() == (500,) * 3 and room.told == [] and room.wrote() == (0, 0, 0)
    assert "not yet: at one check" in room.lines(5, "GOLD")[0]


def test_a_gap_that_turned_round_waits_again():
    room = Room()
    room.act((2,), 100, gold(500))
    room.act((1, 5), 200, gold(900))
    room.play(300)
    assert room.told == []
    room.play(370)
    assert room.totals() == (900,) * 3


@pytest.mark.parametrize("later,now", [(gold(700), 700), (shops(-200), -200), (gold(100, 2), 100)])
@pytest.mark.parametrize("wrong", [2, 5])
def test_what_was_picked_up_or_spent_since_the_judged_frame_stays(later, now, wrong):
    room = Room()
    room.act((wrong,), 50, gold(500))
    room.act((1, 2, 5), 240, later)  # the frame after the sample
    room.play(300)
    assert room.totals() == (now,) * 3
    room.play(700)
    assert room.totals() == (now,) * 3
    room.quiet()


def test_what_came_while_the_answer_was_on_its_way_stays():
    room = Room()
    room.act((2,), 50, gold(500))
    room.act((1, 2, 5), 260, gold(700))
    room.play(280, hold=True)
    assert room.totals() == (700, 1200, 700)
    room.release()
    room.play(290)
    assert room.totals() == (700,) * 3


@pytest.mark.parametrize("wrong", [2, 5])
def test_what_the_floors_before_left_different_is_put_right_on_the_next(wrong):
    """eventSync's sync says 0 against 0 there: the engine has banked it."""
    room = Room()
    for n, rt in room.games.items():
        rt.execute(f"purses[1].collected_money_total = {1500 if n == wrong else 1000}; goldWrites = 0")
    room.act((1, 2, 5), 60, gold(100))
    room.play(250)
    assert room.totals() == (1100,) * 3
    assert room.purse(1) == (0 if wrong == 1 else 100, 0 if wrong == 2 else 100, 0 if wrong == 5 else 100)
    assert room.purse(1, "collected_money_total") == tuple(1100 if n == wrong else 1000 for n in room.games)


def test_it_comes_out_of_this_floor_before_the_ones_before():
    room = Room()
    for rt in room.games.values():
        rt.execute("purses[1].collected_money_total = 1000; goldWrites = 0")
    room.act((2,), 50, gold(500))
    room.play(250)
    assert room.purse(1) == (0, 0, 0) and room.purse(1, "collected_money_total") == (1000,) * 3
    assert room.wrote() == (0, 1, 0)


@pytest.mark.parametrize("wrong", [2, 5])
def test_a_purchase_or_an_idol_on_one_game_only(wrong):
    room = Room()
    room.act((1, 2, 5), 20, gold(5000))
    room.act((wrong,), 50, shops(-3000))
    room.act((1, 2, 5), 400, shops(2500))
    room.play(300)
    assert room.totals() == (5000,) * 3 and room.lines(wrong, "GOLD from")[0].endswith("shops -3000 -> 0")
    room.play(700)
    assert room.totals() == (7500,) * 3
    room.quiet()


def test_a_mod_that_puts_somebody_in_debt():
    room = Room()
    room.act((1, 5), 50, gold(-300))
    room.play(250)
    assert room.totals() == (-300,) * 3
    assert room.purse(1) == (-300,) * 3 and room.purse(1, "collected_money_total") == (0, 0, 0)


def test_a_game_that_missed_a_purchase_goes_below_nothing_like_the_others():
    room = Room()
    room.act((1, 5), 50, shops(-3000))
    room.play(250)
    assert room.totals() == (-3000,) * 3


@pytest.mark.parametrize("wrong", [2, 5])
def test_the_dead_count_too(wrong):
    room = Room()
    room.act((wrong,), 50, gold(500))
    room.act((1, 2, 5), 60, "w[1].health = 0")
    room.act((1, 2, 5), 90, "w[1] = nil")
    room.play(250)
    assert room.totals() == (0, 0, 0)
    room.quiet()


def test_several_at_once_each_game_gets_only_what_is_wrong_there():
    room = Room()
    room.act((1,), 50, gold(500))
    room.act((2,), 50, gold(300, 2) + ";" + shops(-100))
    room.play(250)
    assert room.totals() == (0, 0, 0)
    assert sorted((n, tuple(sorted(d["m"]))) for n, d in room.told) == [(1, ("1",)), (2, ("2", "5"))]
    room.quiet()


def test_two_who_are_wrong_differently_are_both_put_right():
    room = Room()
    room.act((1,), 50, gold(500))
    room.act((2,), 50, gold(300))
    room.play(250)
    assert room.totals() == (0, 0, 0)


def test_with_one_player_the_server_is_right():
    room = Room(players=1)
    room.act((5,), 50, gold(500))
    room.play(250)
    assert room.totals() == (500, 500) and room.wrote()[1] == 0


def test_a_floor_a_drill_came_back_different_on_is_no_witness():
    room = Room()
    room.act((5,), 50, gold(500))
    for n in (1, 2):
        room.games[n].execute("Rollback = { suspect = function() return true end }")
    room.play(260)
    assert room.totals() == (500, 500, 500)


def test_a_player_whose_positions_differ_waits():
    room = Room()
    room.act((2,), 50, gold(500) + "; w[1].x = 30.5")
    room.play(260)
    assert room.told == [] and room.totals() == (0, 500, 0)


@pytest.mark.parametrize("wrong", [2, 5])
def test_somebody_who_left_is_no_witness_and_their_gold_still_counts(wrong):
    room = Room()
    for rt in room.games.values():
        rt.execute("goneSlots[1] = { seq = 3, upto = 60 }")
    room.act((wrong,), 50, gold(500))
    room.play(260)
    assert room.totals()[1:] == ((0, 0) if wrong == 2 else (500, 500)), "one player alone does not outvote the server"


def test_a_lost_answer_is_given_again_at_the_next_check():
    room = Room()
    room.act((2,), 50, gold(500))
    room.play(300, hold=True)
    room.late = []
    room.play(370)
    assert room.totals() == (0, 0, 0)


def test_an_answer_later_than_the_next_sample_is_not_applied_twice():
    room = Room()
    room.act((2,), 50, gold(500))
    room.play(370, hold=True)  # 240 and 360 both judged
    first, second = [p for _, p in room.late]
    room.deliver(2, first)
    room.play(375)
    assert room.totals() == (0, 0, 0)
    room.deliver(2, second)
    room.play(380)
    assert room.totals() == (0, 0, 0)
    room.play(700)
    assert room.totals() == (0, 0, 0)


@pytest.mark.parametrize("apart", [0, 5])
def test_an_older_answer_after_a_newer_one_is_dropped(apart):
    room = Room()
    room.act((2,), 50, gold(500))
    room.act((2,), 300, gold(300))
    room.play(370, hold=True)
    first, second = [p for _, p in room.late]
    assert (first["d"]["f"], second["d"]["f"]) == (240, 360)
    room.deliver(2, second)
    room.play(370 + apart)
    room.deliver(2, first)
    room.play(380)
    assert room.totals() == (0, 0, 0) and room.wrote()[1] == 1


def test_one_after_the_other():
    """What the first put right is not counted again by the second."""
    room = Room()
    room.act((2,), 50, gold(500))
    room.act((2,), 300, gold(300))
    room.play(490)
    assert room.totals() == (0, 0, 0) and room.wrote()[1] == 2
    assert [l.split(": ", 1)[1] for l in room.lines(2, "GOLD from")] == ["p1 500 -> 0", "p1 300 -> 0"]


def test_an_answer_about_a_frame_nobody_remembers():
    room = Room()
    room.play(1100)
    assert [rt.eval("(function() local n = 0; for _ in pairs(module.gold.samples) do n = n + 1 end return n end)()")
            for rt in room.games.values()] == [4, 4, 4]
    room.deliver(2, {"slot": 5, "d": dict(GOOD, f=120)})
    room.play(1110)
    assert room.wrote() == (0, 0, 0)
    room.quiet()


def test_an_answer_that_says_what_is_so_already_is_nothing_to_write_down():
    room = Room()
    room.play(250)
    room.deliver(2, {"slot": 5, "d": dict(GOOD, m={"1": 0})})
    room.play(260)
    assert room.games[2].eval("#module.gold.made") == 0 and room.lines(2, "GOLD") == []


@pytest.mark.parametrize("bad", [{"1": "x"}, {"1": 1 << 40}, {"1": None}, {"1": 0.5}, "x", None, 5])
def test_a_checksum_with_something_else_in_it(bad):
    room = Room()
    room.play(119)
    carry, spoiled = room.deliver, []

    def deliver(slot, packet):
        if packet["d"]["k"] == "chk" and packet["slot"] == 2:
            spoiled.append(1)
            packet = dict(packet, d=dict(packet["d"], m=bad))
        carry(slot, packet)
    room.deliver = deliver
    room.play(400)
    assert spoiled and room.told == [] and room.wrote() == (0, 0, 0)
    room.quiet()


@pytest.mark.parametrize("order", [lambda late: late + late, lambda late: late[::-1] + late])
def test_duplicates_and_reordering_change_nothing_more(order):
    room = Room()
    room.act((2,), 50, gold(500))
    room.play(370, hold=True)
    late = list(room.late)
    room.release(order)
    room.play(375)
    assert room.totals() == (0, 0, 0)
    room.late = late
    room.release(order)
    room.play(500)
    assert room.totals() == (0, 0, 0) and room.wrote()[1] == 1


@pytest.mark.parametrize("change", [
    "seq = 4", "EventSync.runToken = 5; EventSync.sameRun = function(r) return r == 5 end",
    "host = 1", "Network.serverGold = false", "active = false", "module.gold = nil", "Network.slot = 1"])
def test_an_answer_for_another_screen_run_host_or_game_is_refused(change):
    room = Room()
    room.act((2,), 50, gold(500))
    room.play(250, hold=True)
    assert len(room.late) == 1
    room.games[2].execute(change)
    room.release()
    assert room.games[2].eval("module.gold == nil or module.gold.waiting == nil") is True


@pytest.mark.parametrize("bad", [{"f": 130}, {"f": 0}, {"f": 240.5}, {"m": None}, {"m": "x"}, {"m": {"1": "x"}},
                                 {"m": {"1": 1.5}}, {"m": {"9": 7}}, {"m": {"1": 1 << 40}}])
def test_an_answer_that_is_none_changes_nothing(bad):
    room = Room()
    room.play(250)
    room.deliver(2, {"slot": 5, "d": dict({"k": "gold", "s": 3, "f": 240, "to": 2, "m": {"1": 900}, "r": 77}, **bad)})
    room.play(260)
    assert room.totals() == (0, 0, 0) and room.wrote() == (0, 0, 0)
    room.quiet()


def test_a_warp_or_a_handoff_before_the_next_frame_still_stops_it():
    room = Room()
    room.act((2,), 50, gold(500))
    room.play(250, hold=True)
    room.release()
    room.games[2].execute("awaitLoadBoundary = true; module.settleGold(false)")
    assert room.wrote()[1] == 0 and room.games[2].eval("module.gold.waiting") is not None
    room.games[2].execute("awaitLoadBoundary = false; host = 1; module.settleGold(false)")
    assert room.wrote()[1] == 0 and room.games[2].eval("module.gold.waiting") is None


def test_an_answer_can_arrive_before_a_slower_player_reaches_the_frame():
    room = Room()
    room.games[2].execute("purses[1].money = 500; goldWrites = 0")
    room.play(118)
    room.deliver(2, {"slot": 5, "d": {"k": "gold", "s": 3, "f": 120, "to": 2, "m": {"1": 0}, "r": 77}})
    room.play(120)
    assert room.wrote() == (0, 0, 0)
    room.play(123)
    assert room.totals() == (0, 0, 0)


@pytest.mark.parametrize("wrong", [2, 5])
def test_one_that_cannot_be_read_is_not_nothing(wrong):
    room = Room()
    room.act((1, 2, 5), 50, gold(500) + ";" + gold(100, 2))
    room.games[wrong].execute("local v = {}; purses[1] = v; world[1].inventory = setmetatable({}, { __index = function(_, k)"
                              " if k == 'money' then error('no') end return 4 end })")
    room.act((1, 2, 5), 50, gold(100, 2))
    room.play(400)
    assert room.told == [] and room.purse(2) == (100, 100, 100)
    assert not any(rt.eval("#errors") for rt in room.games.values())


@pytest.mark.parametrize("wrong", [2, 5])
def test_an_engine_that_does_not_say_what_the_shops_took(wrong):
    room = Room()
    room.games[wrong].execute("run = {}")
    room.act([n for n in room.games if n != wrong], 50, shops(500))
    room.play(400)
    assert room.told == [] and room.lines(5, "GOLD") == []


def test_every_screen_begins_without_the_last_ones():
    lines = three.SRC.split("\n")
    supply = [i for i, l in enumerate(lines) if l.strip().startswith("module.supply = {")]
    assert len(supply) == 2 and all("module.gold = {" in lines[i + 1] for i in supply)


def test_not_in_the_camp_and_not_on_a_transition():
    room = Room()
    for screen in ("CAMP", "TRANSITION"):
        assert room.games[2].eval(f"(function() engagedScreen = SCREEN.{screen}; return module.sampleGold() end)()") is None
    assert room.games[2].eval("(function() engagedScreen = SCREEN.LEVEL; return module.sampleGold()['1'] end)()") == 0


# ------------------------------------------------------------------ the relay

GOOD = {"k": "gold", "s": 3, "f": 240, "to": 2, "m": {"1": 500, "5": -2000}, "r": 77}


def passed(room, cid, d, epoch=None):
    room.relay.sent.clear()
    relay.send_from(room.relay, room.room, cid,
                    {"t": "world", "d": d, "epoch": room.room.input_epoch if epoch is None else epoch})
    return [n for n, c in room.cids.items() for _ in room.relay.to(room.room.clients[c])]


def test_the_relay_takes_it_only_from_the_hosting_simulation_game_and_gives_it_to_the_one_it_names():
    room = Room()
    assert passed(room, "sim", GOOD) == [2] and passed(room, "sim", dict(GOOD, to=1)) == [1]
    assert passed(room, "p1", GOOD) == [] and passed(room, "p2", dict(GOOD, to=1)) == []
    old = room.room.input_epoch
    room.relay.start_run(room.room)
    assert passed(room, "sim", GOOD, epoch=old) == [] and passed(room, "sim", GOOD) == [2]
    relay.send_from(room.relay, room.room, "sim", {"t": "resign"})
    assert passed(room, "sim", GOOD) == []


@pytest.mark.parametrize("bad", [{"m": {}}, {"m": {"6": 1}}, {"m": {"1": True}}, {"m": {"1": 1.5}}, {"m": {"1": 1 << 31}},
                                 {"m": {"1": -(1 << 31)}}, {"m": None}, {"m": [1]}, {"to": 5}, {"to": 3}, {"to": [2]},
                                 {"to": None}, {"f": 0}, {"f": 1.5}, {"s": True}, {"s": None}, {"r": [1]}, {"b": 1}])
def test_the_relay_refuses_a_malformed_one(bad):
    room = Room()
    assert passed(room, "sim", dict(GOOD, **bad)) == []


@pytest.mark.parametrize("old", [0, 1, 2])
def test_it_takes_every_game(old):
    room = Room(goldv=tuple(None if n == old else 1 for n in range(3)))
    assert "goldv" not in room.start and room.start.get("healthv") == 1
    assert passed(room, "sim", GOOD) == []
    room.act((2,), 50, gold(500))
    room.play(400)
    assert room.told == [] and room.totals() == (0, 500, 0)
    assert room.games[1].eval("module.sampleGold()") is None


def test_it_takes_a_simulation_server():
    server = relay.Recorder()
    server.on_create(relay.hello("create", "p1", 201, inputv=1, goldv=1), relay.addr(201))
    room = next(iter(server.rooms.values()))
    server.on_join(relay.hello("join", "p2", 202, room=room.code, inputv=1, goldv=1), relay.addr(202))
    server.start_run(room)
    start = relay.run_starts(server, room.clients["p1"])[-1]
    assert start.get("epoch") is not None and "goldv" not in start


# ------------------------------------------------------------------ with rollback

GOLD_WORLD = """
    module.gold = { samples = {}, made = {}, judged = 0 }
    Network.serverGold = true
    module.sendChecksum = function() module.sampleGold() end
    for i = 1, 2 do world[i].money, world[i].collected_money_total = 0, 1000 end
    world[1].money = 500
    local plainStep = step
    function step()
        plainStep()
        if st.time_level % 50 == 0 then world[1].money = world[1].money + 10 end
    end
"""


def test_a_replay_that_starts_before_it_keeps_the_correction_once(tmp_path):
    rt = three.rollback_rt(tmp_path, "correct=1")
    rt.execute(GOLD_WORLD)
    net.run_to(rt, 135)
    rt.execute("module.onGold({ s = seq, f = 120, to = 1, r = 77, m = { ['1'] = module.gold.samples[120][1] - 500 } }, 5)")
    net.run_to(rt, 145)
    now = rt.eval("world[1].money")
    assert now < 500
    for n, back in enumerate((125, 140)):  # from before the frame it was applied on, and from after
        rt.execute(f"Rollback.request({{ kind = 'predict', seq = seq, at = {back}, failed = function(w) error(w) end }})")
        net.run_to(rt, 146 + n)
        assert rt.eval("Rollback.stats.replays") == n + 1 and rt.eval("world[1].money") == now
    # a decision that waits is not taken inside a replay
    rt.execute("module.gold.waiting = { f = 140, m = { ['1'] = 0 }, from = 5 }; module.settleGold(true)")
    assert rt.eval("module.gold.waiting") is not None and rt.eval("world[1].money") == now
    assert rt.eval("#errors") == 0


@pytest.mark.parametrize("flag", ["drill=1\ncorrect=1", None])
def test_a_replay_across_the_frame_it_was_applied_on_applies_it_again(tmp_path, flag):
    rt = three.rollback_rt(tmp_path, flag)
    rt.execute(GOLD_WORLD)
    net.run_to(rt, 135)
    had = rt.eval("module.gold.samples[120][1]")
    rt.execute(f"module.onGold({{ s = seq, f = 120, to = 1, r = 77, m = {{ ['1'] = {had - 500} }} }}, 5)")
    net.run_to(rt, 600)
    assert rt.eval("#module.gold.made") == 1 and rt.eval("module.gold.made[1].at") == 135
    assert rt.eval("#errors") == 0
    assert rt.eval("world[1].money") == 10 * (600 // 50) and rt.eval("world[1].collected_money_total") == 1000
    if flag:
        assert rt.eval("Rollback.stats.replays") >= 2 and rt.eval("Rollback.stats.failed") == 0
