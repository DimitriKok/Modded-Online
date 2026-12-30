"""Monsters, items and blocks compared during a level (dev120). It only ever writes logs.

After a floor started nothing but the spelunkers was compared. A crate or a monster only
one game had was found out when somebody walked into it. Now each game counts and hashes
one kind every 20 frames, the server compares, asks for what differs and names it.

What has to hold: games that agree say nothing, what differs is named by the server's log
alone, nothing in any world is written to, and a lost or late message costs a log line.

Three games run the shipped gate and the real Python relay (tests/test_server_places.py).

Run:  python -m pytest tests/test_server_world.py -q
"""
import json

import pytest

import test_server_places as places
import test_sim_server as relay

ENGINE = """
MASK = { PLAYER = 1, MOUNT = 2, MONSTER = 4, ITEM = 8, ACTIVEFLOOR = 128, FLOOR = 256 }
LAYER = { BOTH = -128 }
ENT_TYPE = { CHAR_ANA = 194, MOUNT_TURKEY = 890, MONS_SNAKE = 220, MONS_BAT = 223, ITEM_CRATE = 436, ITEM_ROCK = 420,
    ITEM_BLOOD = 370, ITEM_RUBBLE = 371, ITEM_PASTEBOMB = 440, FLOOR_GENERIC = 4, FLOOR_SPIKES = 38,
    ACTIVEFLOOR_PUSHBLOCK = 184 }
KIND = { MONS = 4, ITEM = 8, FLOOR = 256, ACTIVEFLOOR = 128, MOUNT = 2, CHAR = 1 }
DesyncLog.entName = function(id)
    for name, v in pairs(ENT_TYPE) do if v == id then return name end end
    return "ID_" .. id
end
things, touched, reads, nextUid = {}, 0, 0, 1000
function thing(name, x, y, more)
    local v = { x = x, y = y, layer = 0, health = 1, uid = nextUid,
        type = { id = ENT_TYPE[name], search_flags = KIND[name:match("^[A-Z]+")] } }
    for k, n in pairs(more or {}) do v[k] = n end
    nextUid = nextUid + 1
    -- a write from our code, not from an act of the engine, is a fault
    things[v.uid] = setmetatable({}, { __index = v, __newindex = function(_, k, n)
        if not playing then touched = touched + 1 end
        v[k] = n
    end })
    return things[v.uid]
end
local personOf = get_entity
function get_entity(uid) reads = reads + 1; return things[uid] or personOf(uid) end
function get_entities_by(kind, mask, layer)
    assert(kind == 0 and layer == LAYER.BOTH)
    local out = {}
    for uid, v in pairs(things) do if v.type.search_flags & mask ~= 0 then out[#out + 1] = uid end end
    return out
end
function get_position(uid)
    local v = things[uid]
    if v.overlay ~= nil then return v.overlay.x + v.x, v.overlay.y + v.y, v.layer end
    return v.x, v.y, v.layer
end
snakes = {}
for i = 1, 6 do snakes[i] = thing("MONS_SNAKE", 5 * i, 100) end
crate = thing("ITEM_CRATE", 12, 90)
rocks = {}
for i = 1, 8 do rocks[i] = thing("ITEM_ROCK", 3 * i, 95) end
turkey = thing("MOUNT_TURKEY", 30, 90)
pushblock = thing("ACTIVEFLOOR_PUSHBLOCK", 14, 88)
floors = {}
for i = 1, 60 do floors[i] = thing("FLOOR_GENERIC", i, 80) end
world[1].type = { id = ENT_TYPE.CHAR_ANA, search_flags = MASK.PLAYER }
-- the sweep behind the floor's fingerprint
local packs = {}
for uid, v in pairs(things) do packs[uid] = lookG.pack(v.type.id, v.x, v.y) end
module.keepBlocks(packs)
"""

QUIET = "reads, touched = 0, 0"


class Room(places.Room):
    def __init__(self):
        super().__init__()
        for rt in self.games.values():
            rt.globals().Network.inputEpoch = self.room.input_epoch
            rt.execute(ENGINE)
            rt.execute(QUIET)
        self.kinds = []

    def deliver(self, slot, packet):
        self.kinds.append((packet["d"]["k"], slot))
        super().deliver(slot, packet)

    def said(self, slot=5):
        return self.lines(slot, "WORLD")

    def asked(self):
        return [k for k in self.kinds if k[0] in ("ask", "ans")]

    def quiet(self):
        super().quiet()
        assert all(rt.eval("touched") == 0 for rt in self.games.values()), "it looks and never touches"
        assert self.moves() == (0, 0, 0)


def test_games_that_agree_say_nothing():
    room = Room()
    room.act((1, 2, 5), 30, "snakes[1].x = 9; crate.health = 0; things[floors[3].uid] = nil")
    room.play(1000)
    assert all(room.said(n) == [] for n in room.games) and room.asked() == []
    for rt in room.games.values():
        rt.execute("module.tellFloor(); module.tellFloor()")
    assert len(room.said()) == 1
    assert "slot 1 the same (of 40 looks); slot 2 the same (of 40 looks)" in room.said()[0]
    room.quiet()


@pytest.mark.parametrize("change,kind,named", [
    ("things[snakes[3].uid] = nil", "monsters", "MONS_SNAKE 15.00,100.00 hp1 only here"),
    ("thing('MONS_BAT', 7.5, 99)", "monsters", "MONS_BAT 7.50,99.00 hp1 only there"),
    ("snakes[2].x = 10.4", "monsters", "MONS_SNAKE 10.00,100.00 hp1 here, 10.40,100.00 hp1 there"),
    ("snakes[2].health = 3", "monsters", "MONS_SNAKE 10.00,100.00 hp1 here, 10.00,100.00 hp3 there"),
    ("snakes[2].layer = 1", "monsters", "MONS_SNAKE 10.00,100.00 hp1 here, 10.00,100.00 L1 hp1 there"),
    ("things[crate.uid] = nil", "items", "ITEM_CRATE 12.00,90.00 hp1 only here"),
    ("turkey.x = 31", "mounts", "MOUNT_TURKEY 30.00,90.00 hp1 here, 31.00,90.00 hp1 there"),
    ("pushblock.y = 87", "moving blocks", "ACTIVEFLOOR_PUSHBLOCK 14.00,88.00 hp1 here, 14.00,87.00 hp1 there"),
    ("things[floors[9].uid] = nil", "blocks", "FLOOR_GENERIC 9.00,80.00 gone only there"),
    ("thing('FLOOR_SPIKES', 7, 81)", "blocks", "FLOOR_SPIKES 7.00,81.00 new only there"),
    ("thing('ITEM_ROCK', 7.004, 95)", "items", "ITEM_ROCK 7.00,95.00 hp1 only there"),
    ("rocks[1].overlay = world[1]", "items", "ITEM_ROCK 3.00,95.00 hp1 here, on CHAR_ANA there"),
])
def test_the_servers_log_names_what_only_one_game_has(change, kind, named):
    room = Room()
    room.act((2,), 5, change)
    room.play(1000)
    lines = room.said()
    assert len(lines) == 2, lines
    assert f"the {kind} on slot 2 are not the server's" in lines[0] and "WORLD at 3:" in lines[0]
    assert f"slot 2 {kind}: {named}" in lines[1], lines[1]
    assert sorted(room.asked()) == [("ans", 5), ("ask", 2)], "asked once, and nobody else hears of it"
    room.games[5].execute("module.tellFloor()")
    said = room.said()[-1]
    assert "slot 1 the same" in said and f"slot 2 {kind} apart 8 times" in said
    room.quiet()


def test_it_finds_the_one_among_hundreds_that_come_and_go():
    room = Room()
    room.act((1, 2, 5), 5, "many = {}; for i = 1, 300 do many[i] = thing('ITEM_ROCK', i, 70) end")
    room.act((1, 2, 5), 250, "for i = 100, 300 do things[many[i].uid] = nil end")
    room.act((1, 2, 5), 260, "things[floors[1].uid] = nil; thing('FLOOR_SPIKES', 1, 81)")
    room.act((2,), 630, "many[50].x = 50.5; things[floors[2].uid] = nil")
    answers = []
    deliver = room.deliver

    def keep(slot, packet):
        if packet["d"]["k"] == "ans":
            answers.append(packet["d"]["n"])
        deliver(slot, packet)
    room.deliver = keep
    room.play(1000)
    lines = [l for l in room.said() if "slot 2 " in l and ": " in l and "are not" not in l]
    assert len(lines) == 2, room.said()
    assert lines[0].endswith("items: ITEM_ROCK 50.00,70.00 hp1 here, 50.50,70.00 hp1 there")
    assert lines[1].endswith("blocks: FLOOR_GENERIC 2.00,80.00 gone only there")
    assert max(answers) < 15, "and hears only of a few that agree"


def test_an_answer_that_comes_twice_is_written_once():
    room = Room()
    room.act((2,), 5, "snakes[2].x = 11")
    deliver = room.deliver

    def twice(slot, packet):
        deliver(slot, packet)
        deliver(slot, packet)
    room.deliver = twice
    room.play(130)
    assert len(room.said()) == 2


def test_a_hundredth_of_a_tile_is_called_that():
    room = Room()
    room.act((2,), 5, "snakes[2].x = snakes[2].x + 0.011; snakes[3].y = snakes[3].y - 0.01")
    room.play(130)
    assert room.said()[1].endswith("monsters: only by a hundredth of a tile")


def test_uids_that_have_parted_do_not_matter():
    room = Room()
    room.games[2].execute("nextUid = nextUid + 7")
    room.act((1, 2, 5), 40, "thing('MONS_BAT', 3, 99); thing('FLOOR_SPIKES', 8, 81); thing('ITEM_ROCK', 1, 1)")
    room.play(600)
    assert room.said() == []


def test_blood_and_rubble_are_nobodys_business():
    room = Room()
    room.act((2,), 5, "for i = 1, 9 do thing('ITEM_BLOOD', i, 99); thing('ITEM_RUBBLE', i, 98) end")
    room.play(600)
    assert room.said() == []


def test_one_with_no_health_to_read_silences_nobody():
    room = Room()  # in the engine only what can move has any
    room.act((1, 2, 5), 2, """local v = thing('MONS_BAT', 40, 99); setmetatable(v, { __index = function(_, k)
        if k == 'health' then error('no such field') end
        return ({ uid = 1, x = 40, y = 99, layer = 0, type = { id = 223, search_flags = 4 } })[k] end })""")
    room.act((2,), 5, "things[snakes[3].uid] = nil")
    room.play(600)
    assert len(room.said()) == 2 and "MONS_SNAKE 15.00,100.00 hp1 only here" in room.said()[1], room.said()
    room.quiet()


def test_what_a_spelunker_carries_goes_where_it_goes():
    room = Room()
    room.act((1, 2, 5), 5, "crate.overlay = w[1]; crate.x, crate.y = 0.3, 0.1")
    room.act((2,), 125, places.LEFT)
    room.play(230)
    assert room.said() == [], "the spelunkers' own check says that"


def test_what_is_the_same_again_is_said_when_it_parts_again_three_times():
    room = Room()
    for n in range(8):
        room.act((2,), 5 + 240 * n, "snakes[2].x = snakes[2].x + 1")
        room.act((2,), 125 + 240 * n, "snakes[2].x = snakes[2].x - 1")
    room.play(2000)
    assert len([l for l in room.said() if "are not the server's" in l]) == 3
    room.games[5].execute("module.tellFloor()")
    assert "monsters apart 8 times" in room.said()[-1]


def test_a_world_far_apart_is_summed_up_in_one_datagram():
    room = Room()
    room.act((2,), 5, "for i = 1, 200 do thing('ITEM_ROCK', i * 0.37, 70 + i % 5) end")
    sizes = []
    deliver = room.deliver

    def weigh(slot, packet):
        sizes.append(len(json.dumps(packet, separators=(",", ":"))))
        deliver(slot, packet)
    room.deliver = weigh
    room.play(300)
    assert "too many to tell apart: " in room.said()[1] and "the first 140: ITEM_ROCK x140" in room.said()[1]
    assert max(sizes) < 1300 and len([k for k in room.kinds if k[0] == "ans"]) == 5


def test_an_answer_in_parts_is_whole_in_any_order_and_only_then():
    room = Room()
    room.act((1, 2, 5), 2, "for i = 1, 60 do thing('ITEM_ROCK', i * 0.5, 70) end")
    room.act((2,), 5, "for i = 1, 60 do thing('ITEM_ROCK', i * 0.25, 60) end")
    kept, deliver = [], room.deliver
    room.deliver = lambda slot, packet: kept.append(packet) if packet["d"]["k"] == "ans" else deliver(slot, packet)
    room.play(130)
    assert [p["d"]["o"] for p in kept] == [28 * i for i in range(len(kept))] and len(kept) >= 3
    room.deliver = deliver
    for packet in kept[1:][::-1]:
        room.deliver(5, packet)
        room.deliver(5, packet)
        assert len(room.said()) == 1
    room.deliver(5, kept[0])
    assert "ITEM_ROCK 0.25,60.00 hp1 only there" in room.said()[1] and "and 52 more" in room.said()[1]
    room.quiet()


@pytest.mark.parametrize("lost", ["ask", "ans"])
def test_a_lost_question_or_answer_is_asked_again(lost):
    room = Room()
    room.act((2,), 5, "snakes[2].x = 11")
    deliver, dropped = room.deliver, []

    def lose(slot, packet):
        if packet["d"]["k"] == lost and not dropped:
            dropped.append(packet)
        else:
            deliver(slot, packet)
    room.deliver = lose
    room.play(1000)
    assert len(room.said()) == 2 and "MONS_SNAKE" in room.said()[1]
    room.deliver(2 if lost == "ask" else 5, dropped[0])
    assert len(room.said()) == 2, "late, or twice: nothing"
    room.quiet()


def test_nobody_answers_forever():
    room = Room()
    room.act((2,), 5, "snakes[2].x = 11")
    deliver = room.deliver
    room.deliver = lambda slot, packet: deliver(slot, packet) if packet["d"]["k"] != "ans" else None
    room.play(2000)
    assert [k for k in room.kinds if k[0] == "ask"] == [("ask", 2)] * 3 and len(room.said()) == 1


@pytest.mark.parametrize("change", [{"s": 2}, {"r": 78}, {"f": 21}, {"g": 9}, {"g": 0}, {"g": "x"}, {"d": None},
                                    {"n": None}, {"p": [1, 2]}, {"p": ["a"] * 6}, {"p": None}, {"o": None}, {"o": 28},
                                    {"p": [220, 0, 0, 1, -5, 0]}, {"p": [220, 0, 0, 1, 0x7F800000, 0]}, {"n": 40}, {"n": 12},
                                    {"p": [220, 0, 0, 1, 0, 0] * 29}])
def test_an_answer_that_is_not_one_is_dropped(change):
    room = Room()
    room.act((2,), 5, "snakes[2].x = 11")
    kept = []
    deliver = room.deliver
    room.deliver = lambda slot, packet: kept.append(packet) if packet["d"]["k"] == "ans" else deliver(slot, packet)
    room.play(130)
    room.deliver = deliver
    room.deliver(5, {"slot": 2, "d": {**kept[0]["d"], **change}})
    assert len(room.said()) == 1
    room.quiet()


@pytest.mark.parametrize("change", [{"s": 2}, {"r": 78}, {"f": 21}, {"g": 9}, {"g": None}, {"to": 1}, {"b": 5}])
def test_a_question_that_is_not_for_this_game_is_dropped(change):
    room = Room()
    room.play(130)
    ask = {"k": "ask", "s": 3, "f": 20, "g": 1, "to": 2, "b": [0] * 32, "r": 77}
    rt = room.games[2]
    room.deliver(2, {"slot": 5, "d": ask})
    assert rt.eval("#out") == 1
    room.deliver(2, {"slot": 5, "d": {**ask, **change}})
    room.deliver(2, {"slot": 1, "d": ask})
    assert rt.eval("#out") == 1 and rt.eval("#errors") == 0


def test_the_next_floor_starts_over():
    room = Room()
    room.act((2,), 5, "snakes[2].x = 11")
    room.play(130)
    for rt in room.games.values():
        rt.execute("seq, offset = 4, 0; for s = 1, 2 do inputBuf[s][4] = inputBuf[s][3] end; acts = {}")
    room.games[2].execute("snakes[2].x = 10")
    room.play(400)
    assert not [l for l in room.said() if "4:" in l and "are not" in l and "monsters" in l]
    # nobody kept this floor's blocks (its fingerprint makes them): left out, said once
    assert len([l for l in room.said() if "blocks cannot be compared" in l]) == 1


def slow(rt, ms):
    rt.execute(f"""clock = 0; get_ms = function() return clock end
        local plain = lookG.readGroup
        lookG.readGroup = function(group, ...)
            looks = looks or {{}}; looks[group.name] = looks[group.name] or {{}}
            table.insert(looks[group.name], offset)
            if group.name == "items" then clock = clock + {ms} end
            return plain(group, ...)
        end""")


def test_a_kind_that_is_slow_is_looked_at_less_and_the_others_are_not():
    room = Room()
    slow(room.games[1], 5)
    room.act((1,), 5, "rocks[1].x = 40; snakes[1].x = 6")
    room.play(2000)
    at = {k: list(v.values()) for k, v in room.games[1].eval("looks").items()}
    assert at["items"] == [60, 180, 300, 540, 1020, 1500, 1980] and len(at["monsters"]) == 17
    assert len([l for l in room.said(1) if "the items are compared only every fourth time" in l]) == 1
    assert "slot 1 items: ITEM_ROCK 3.00,95.00 hp1 here, 40.00,95.00 hp1 there" in " ".join(room.said())
    room.games[1].execute("module.tellFloor()")
    said = room.said(1)[-1]
    assert "monsters 0, mounts 0, items 5 (every fourth), moving blocks 0, blocks 0 ms" in said
    room.games[5].execute("module.tellFloor()")
    assert "monsters apart 16 times" in room.said()[-1] and "items apart 6 times" in room.said()[-1]


def test_a_kind_that_is_far_too_slow_is_not_looked_at_any_more():
    room = Room()
    slow(room.games[1], 20)
    room.play(2900)
    at = list(room.games[1].eval("looks").items())
    assert {k: list(v.values()) for k, v in at}["items"] == [60, 180, 300, 540, 1020, 1500]
    assert len([l for l in room.said(1) if "the items are not compared any more on this floor" in l]) == 1
    assert room.said() == [], "and what it does not say is no difference"


def test_a_block_in_the_back_is_another_one_than_in_front():
    room = Room()
    room.act((1, 2, 5), 2, "back = thing('FLOOR_SPIKES', 7, 81, { layer = 1 })")
    room.act((2,), 5, "thing('FLOOR_SPIKES', 9, 81, { layer = 1 })")
    room.play(130)
    assert room.said()[1].endswith("blocks: FLOOR_SPIKES 9.00,81.00 L1 new only there")
    rt = room.games[5]
    assert rt.eval("lookG.pack(4, 7, 81, 1) ~= lookG.pack(4, 7, 81, 0)") is True
    assert rt.eval("lookG.pack(4, -7, 81, 1) >> 56") == 1


def test_bubbles_to_stand_on_are_nobodys_business():
    room = Room()
    room.every("ENT_TYPE.ACTIVEFLOOR_BUBBLE_PLATFORM = 199")
    room.act((2,), 5, "for i = 1, 9 do thing('ACTIVEFLOOR_BUBBLE_PLATFORM', i, 99) end")
    room.play(600)
    assert room.said() == []


def test_a_place_is_sent_as_the_engine_has_it():
    rt = Room().games[2]
    for x in ("0.0", "10.4", "-3.25", "99.123456789", "1e-20"):
        assert rt.eval(f"lookG.float(lookG.bits({x})) == string.unpack('<f', string.pack('<f', {x}))") is True
    for n in ("-1", "1 << 32", "1.5", "'x'", "nil", "lookG.bits(0 / 0)", "lookG.bits(1 / 0)", "lookG.bits(1e9)"):
        assert rt.eval(f"lookG.float({n})") is None, n


def test_without_a_simulation_server_nobody_looks():
    room = Room()
    for rt in room.games.values():
        rt.execute("host = 1")
    room.play(400)
    assert all(rt.eval("reads") == 0 for rt in room.games.values())


def test_a_replay_does_not_look_and_is_not_compared():
    room = Room()
    room.act((2,), 5, "snakes[2].x = 11")  # on a guess that was wrong
    room.play(110)
    room.games[2].execute("acts = {}; playing = true; snakes[2].x = 10; playing = false")
    rt = room.games[2]
    rt.execute("Rollback = { resimulating = true }; offset = 10; " + QUIET)
    rt.execute("for _ = 1, 100 do frame() end")
    rt.execute("Rollback.resimulating = false")
    assert rt.eval("reads") == 0
    room.play(200)
    assert room.said() == [], "where the snake was before the replay is no news"


def test_a_block_is_read_from_the_engine_only_once():
    room = Room()
    room.play(119)
    first = {n: rt.eval("reads") for n, rt in room.games.items()}
    assert max(first.values()) <= 6 + 1 + 9 + 1, first
    room.play(239)
    assert all(rt.eval("reads") == 2 * first[n] for n, rt in room.games.items())


def test_what_is_left_out_is_not_read_from_the_engine_again():
    room = Room()
    room.act((1, 2, 5), 2, "for i = 1, 50 do thing('ITEM_BLOOD', i * 0.3, 92) end; reads = 0")
    room.play(119)
    first = {n: rt.eval("reads") for n, rt in room.games.items()}
    room.play(239)
    assert all(rt.eval("reads") == 2 * first[n] - 50 for n, rt in room.games.items()), first
    room.quiet()


def test_the_relay_carries_it_between_the_two_of_them_and_only_in_this_run():
    room = Room()
    server, lobby = room.relay, room.room

    def sent(cid, d, epoch=None):
        server.sent.clear()
        relay.send_from(server, lobby, cid, {"t": "world", "d": d, "epoch": lobby.input_epoch if epoch is None else epoch})
        return {c for c, client in lobby.clients.items() if server.to(client)}
    ask, ans = {"k": "ask", "to": 2, "s": 3}, {"k": "ans", "s": 3}
    assert sent("sim", ask) == {"p2"} and sent("p2", ans) == {"sim"}
    assert sent("p1", ask) == set() and sent("sim", ans) == set()
    assert sent("sim", ask, epoch=99) == set() and sent("p2", ans, epoch=99) == set()
    assert sent("sim", {**ask, "to": 5}) == set() and sent("sim", {**ask, "to": [2]}) == set()
    lobby.sim_in_run = False
    assert sent("sim", ask) == set() and sent("p2", ans) == set()
