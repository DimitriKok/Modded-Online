"""Whatever else is wrong in a world, put right during the level (dev123).

In room SDKY the server had three gold bars on 4-1 where both players had one stack, for
the rest of the floor: it was seen, written down and left. Now the server says what to do
about it (`mend`), and asks a player for what it has not got itself (`lend`).

What has to hold: only what two looks in a row show is touched, the server is right unless
all the players have it otherwise, what happened since is never undone, a game that is right
is never written to, nobody waits, and lost, late or doubled messages do no harm.

Three games run the shipped gate and the real Python relay (tests/test_server_takes.py). The
engine here is a table of things with a type, a place and flags. It has no gravity.

Run:  python -m pytest tests/test_server_mends.py -q
"""
import json

import pytest

import test_rollback_net as net
import test_server_takes as takes
import test_server_supplies as three
import test_sim_server as relay

SKINS = (net.PACK / "src" / "skins.lua").read_text(encoding="utf-8")
CHUNK = takes.CHUNK + "\nmendG = look\n"

ENGINE = """
ENT_FLAG.FACING_LEFT = 17
MASK = { ANY = 0, PLAYER = 1, MOUNT = 2, MONSTER = 4, ITEM = 8, ACTIVEFLOOR = 128, FLOOR = 256, DECORATION = 512 }
for name, id in pairs({ MOUNT_TURKEY = 890, MONS_SNAKE = 220, MONS_BAT = 223, MONS_SHOPKEEPER = 246, ITEM_CRATE = 436,
    ITEM_ROCK = 420, ITEM_BLOOD = 370, ITEM_RUBBLE = 371, ITEM_GOLDBAR = 495, ITEM_GOLDBARS = 496, ITEM_JETPACK = 580,
    ITEM_PASTEBOMB = 440, ITEM_PICKUP_BOMBBAG = 513, FLOOR_GENERIC = 4, FLOOR_SPIKES = 38, FLOOR_DOOR_EXIT = 23,
    FLOORSTYLED_MINEWOOD = 103, ACTIVEFLOOR_PUSHBLOCK = 184, ACTIVEFLOOR_ELEVATOR = 186,
    DECORATION_MINEWOOD_POLE = 129 }) do ENT_TYPE[name] = id end
local KIND = { MONS = 4, ITEM = 8, FLOOR = 256, FLOORSTYLED = 256, ACTIVEFLOOR = 128, MOUNT = 2, CHAR = 1, DECORATION = 512 }
types = {}
for name, id in pairs(ENT_TYPE) do
    types[id] = { id = id, search_flags = KIND[name:match("^[A-Z]+")], texture = 100 + id % 200 }
end
-- Textures as the engine has them: 402 of its own, and those a mod defined. It dies over an id it does not know.
textures, crashed = {}, false
for id = 0, 401 do textures[id] = { texture_path = "Data/Textures/own" .. id .. ".DDS", width = 64, height = 64,
    tile_width = 64, tile_height = 64, sub_image_offset_x = 0, sub_image_offset_y = 0 } end
function get_texture_definition(id)
    if textures[id] == nil then crashed = true end
    return textures[id]
end
function define_texture(def)
    local id = 403 + (texturesBefore or 0)
    while textures[id] ~= nil do id = id + 1 end
    textures[id] = def
    return id
end
function get_type(id) return types[id] end
world[1].type, world[2].type = types[ENT_TYPE.CHAR_ANA], types[ENT_TYPE.CHAR_ANA]
local function f32(x) return (string.unpack("<f", string.pack("<f", x))) end
things, nextUid, ours = {}, 1000, {} -- `ours`: what our code did to the world, not the engine
local function did(what, v) if not playing then ours[#ours + 1] = what .. " " .. DesyncLog.entName(v.type.id) end end
local solid = { [128] = true, [256] = true }
local acting = {
    get_absolute_position = function(v)
        if v.overlay ~= nil then return { x = v.overlay.x + v.x, y = v.overlay.y + v.y } end
        return { x = v.x, y = v.y }
    end,
    set_position = function(v, x, y)
        did("move", v)
        local was = playing; playing = true
        v.x, v.y = f32(x), f32(y)
        playing = was
    end,
    kill = function(v, corpse, by)
        did("kill", v)
        assert(by == nil)
        local was = playing; playing = true
        if v.type.search_flags == MASK.FLOOR then
            for uid, other in pairs(things) do if other.overlay == v then things[uid] = nil end end
            things[v.uid] = nil
            edges(v, v.add_decoration)
        else v.health = 0 end
        playing = was
        if onKill then onKill(v) end
    end,
    destroy = function(v)
        did("destroy", v)
        for uid, other in pairs(things) do if other.overlay == v then things[uid] = nil end end
        things[v.uid] = nil
    end,
    get_texture = function(v) return v.texture end,
    set_texture = function(v, id)
        if textures[id] == nil then crashed = true end
        v.texture = id
        return true
    end,
    add_decoration = function(v, side)
        local name = EDGE[side]
        if v[name] == -1 then v[name] = 7000 + side end
    end,
    remove_decoration = function(v, side) v[EDGE[side]] = -1 end,
}
FLOOR_SIDE = { TOP = 0, BOTTOM = 1, LEFT = 2, RIGHT = 3 }
EDGE = { [0] = "deco_top", "deco_bottom", "deco_left", "deco_right" }
-- what breaks shows on those next to it
function edges(v, make)
    for side, at in pairs({ [0] = { 0, 1 }, { 0, -1 }, { -1, 0 }, { 1, 0 } }) do
        local uid = get_grid_entity_at(v.x + at[1], v.y + at[2], v.layer)
        if uid >= 0 then make(things[uid], side ~ 1) end
    end
end
function thing(name, x, y, more)
    local kind = type(name) == "string" and ENT_TYPE[name] or name
    local v = { x = f32(x), y = f32(y), layer = 0, health = 1, uid = nextUid, velocityx = 0, velocityy = 0, texture = types[kind].texture,
        type = types[kind], flags = 0, inside = types[kind].search_flags == MASK.ITEM and 0 or nil }
    if v.type.search_flags == MASK.MONSTER then v.walk_pause_timer = 0 end
    if solid[v.type.search_flags] then v.flags = 1 << (ENT_FLAG.SOLID - 1) end
    v.animation_frame = 0
    if v.type.search_flags == MASK.FLOOR then for _, name in pairs(EDGE) do v[name] = -1 end end
    if kind == ENT_TYPE.FLOORSTYLED_MINEWOOD then v.deco_up, v.deco_down = -1, -1 end
    for k, n in pairs(acting) do v[k] = n end
    for k, n in pairs(more or {}) do v[k] = n end
    nextUid = nextUid + 1
    things[v.uid] = setmetatable({}, { __index = v, __newindex = function(_, k, n)
        if not playing and v[k] ~= n then did("write " .. k, v) end
        v[k] = n
    end })
    return things[v.uid]
end
function spawn_entity_nonreplaceable(kind, x, y, layer, vx, vy, over)
    local v = thing(kind, x, y, { layer = layer, velocityx = vx, velocityy = vy, overlay = over })
    did("spawn", v)
    local was = playing; playing = true
    if onSpawn then onSpawn(v) end -- a hosted mod's hook
    playing = was
    return v.uid
end
function spawn_entity(kind, ...) -- a hosted mod may have it replaced
    return spawn_entity_nonreplaceable(onPre and onPre(kind) or kind, ...)
end
function spawn_entity_over(kind, over, x, y)
    return spawn_entity_nonreplaceable(kind, x, y, things[over].layer, 0, 0, things[over])
end
function pole(block, deco, y, frame, more)
    more = more or {}
    more.overlay, more.animation_frame = block, frame
    local v = thing("DECORATION_MINEWOOD_POLE", 0, y, more)
    v.texture = more.texture or v.texture
    block[deco] = v.uid
end
function spawn_grid_entity(kind, x, y, layer) return spawn_entity(kind, math.floor(x + 0.5), math.floor(y + 0.5), layer, 0, 0) end
function get_grid_entity_at(x, y, layer)
    for uid, v in pairs(things) do
        if v.type.search_flags == MASK.FLOOR and v.layer == layer and math.abs(v.x - x) < 0.5 and math.abs(v.y - y) < 0.5 then
            return uid
        end
    end
    return -1
end
liquids = 0
function update_liquid_collision_at(x, y, add, layer) assert(add == true); liquids = liquids + 1 end
setmetatable(entities, { __index = things }) -- what a dead spelunker leaves (tests/test_server_takes.py)
local personOf = get_entity
function get_entity(uid) return things[uid] or personOf(uid) end
function get_position(uid)
    local v = get_entity(uid)
    local at = v:get_absolute_position()
    return at.x, at.y, v.layer
end
function get_entities_by(kind, mask, layer)
    local out = {}
    for uid, v in pairs(things) do
        if (kind == 0 or v.type.id == kind) and (mask == 0 or v.type.search_flags & mask ~= 0)
            and (layer == LAYER.BOTH or v.layer == layer) then out[#out + 1] = uid end
    end
    table.sort(out)
    return out
end
function entity_get_items_by(uid, kind, mask)
    local out = {}
    for other, v in pairs(things) do
        if v.overlay ~= nil and v.overlay.uid == uid and v.type.search_flags & mask ~= 0 then out[#out + 1] = other end
    end
    for _, p in pairs(world) do
        if p.overlay ~= nil and p.overlay.uid == uid and mask & MASK.PLAYER ~= 0 then out[#out + 1] = p.uid end
    end
    return out
end
function get_hitbox(uid, extrude, dx, dy)
    local at = get_entity(uid):get_absolute_position()
    local r = 0.3 + (extrude or 0)
    return { left = at.x + dx - r, right = at.x + dx + r, top = at.y + dy + r, bottom = at.y + dy - r }
end
function get_entities_overlapping_hitbox(kind, mask, box, layer)
    local out = {}
    local function add(uid, v)
        local at = v:get_absolute_position()
        local r = solid[v.type.search_flags] and 0.5 or 0.3
        if v.type.search_flags & mask ~= 0 and v.layer == layer and at.x + r > box.left and at.x - r < box.right
            and at.y + r > box.bottom and at.y - r < box.top then out[#out + 1] = uid end
    end
    for uid, v in pairs(things) do add(uid, v) end
    for _, p in pairs(world) do add(p.uid, p) end
    table.sort(out)
    return out
end
snakes, rocks, floors = {}, {}, {}
for i = 1, 6 do snakes[i] = thing("MONS_SNAKE", 5 * i, 105) end
crate = thing("ITEM_CRATE", 12, 90, { inside = 580 })
for i = 1, 8 do rocks[i] = thing("ITEM_ROCK", 3 * i, 95) end
turkey = thing("MOUNT_TURKEY", 30, 90)
pushblock = thing("ACTIVEFLOOR_PUSHBLOCK", 14, 88)
for i = 1, 60 do
    floors[i] = thing("FLOOR_GENERIC", i, 80)
    -- as the level was made: an edge above and below, and a look that differs from one to the next
    floors[i].deco_top, floors[i].deco_bottom, floors[i].animation_frame = 7000, 7001, i % 5
end
behind = thing("FLOORSTYLED_MINEWOOD", 9, 80, { layer = 1 })
local packs = {}
for uid, v in pairs(things) do packs[uid] = mendG.pack(v.type.id, v.x, v.y, v.layer) end
module.keepBlocks(packs)
ours = {}
local plainFrame = frame
function frame()
    plainFrame()
    playing = true
    for _, v in pairs(things) do -- what lives and has a speed walks on
        if v.type.search_flags == MASK.MONSTER and v.health > 0 and v.velocityx ~= 0 then
            v.x, v.walk_pause_timer = f32(v.x + v.velocityx), v.walk_pause_timer + 1
        end
    end
    if each then each() end
    playing = false
end
function whole()
    local out = {}
    for _, v in pairs(things) do
        local at = v:get_absolute_position()
        out[#out + 1] = string.format("%s %.17g %.17g L%d hp%d inside%s on%s", DesyncLog.entName(v.type.id), at.x, at.y,
            v.layer, v.health, tostring(v.inside), v.overlay and v.overlay.type.id or 0)
            .. (looks == false and "" or string.format(" look%s/%d", textures[v.texture].texture_path:match("[^/]*$"),
                v.type.search_flags == MASK.MONSTER and 0 or v.animation_frame))
            .. (v.deco_top and looks ~= false and string.format(" edges%s%s%s%s", v.deco_top >= 0 and "T" or "-",
                v.deco_bottom >= 0 and "B" or "-", v.deco_left >= 0 and "L" or "-", v.deco_right >= 0 and "R" or "-")
                or "")
            .. (v.type.search_flags & (MASK.FLOOR | MASK.DECORATION) ~= 0 and looks ~= false
                and test_flag(v.flags, ENT_FLAG.FACING_LEFT) and " turned" or "")
            .. (v.bombs and " bombs" .. v.bombs .. " ropes" .. v.ropes or "")
            .. (v.walk_pause_timer and v.health > 0 and string.format(" %.17g f%d p%d", v.velocityx,
                test_flag(v.flags, ENT_FLAG.FACING_LEFT) and 1 or 0, v.walk_pause_timer) or "")
    end
    table.sort(out)
    return table.concat(out, "\\n")
end
"""


class Room(takes.Room):
    def __init__(self, worldv=(2, 2, 2), **more):
        was, takes.CHUNK, hello = takes.CHUNK, CHUNK, relay.hello
        try:
            relay.hello = lambda t, cid, *a, **k: hello(t, cid, *a, **dict(
                k, worldv=worldv[{"p1": 0, "p2": 1, "sim": 2}[cid]]))
            super().__init__(**more)
        finally:
            takes.CHUNK, relay.hello = was, hello
        self.packets = []
        for rt in self.games.values():
            rt.execute(ENGINE)
            rt.execute("(function()\n" + SKINS + "\nend)()")
            rt.globals().Network.serverWorld = self.start.get("worldv") == 1

    def deliver(self, slot, packet):
        self.packets.append((slot, packet))
        super().deliver(slot, packet)

    def wholes(self):
        assert len({rt.eval("offset") for rt in self.games.values()}) == 1
        return [str(rt.eval("whole()")) for rt in self.games.values()]

    def alike(self):
        return len(set(self.wholes())) == 1

    def ours(self, slot):
        return list(self.games[slot].eval("ours").values())

    def mended(self, slot):
        return self.lines(slot, "MENDED")

    def bad(self):
        return [l for n in self.games for l in self.lines(n, "failed")]

    def check(self, *wrong):
        """All alike, and only the games that were wrong were touched."""
        assert self.alike(), "\n---\n".join(
            "\n".join(sorted(set(w.split("\n")) - set.intersection(*[set(v.split("\n")) for v in self.wholes()])))
            for w in self.wholes()) + "\n" + "\n".join(self.lines(5, "MEND"))
        for n in self.games:
            assert bool(self.ours(n)) == (n in wrong), (n, self.ours(n))
        assert self.bad() == [] and self.held() == (0, 0, 0)
        assert not any(rt.eval("crashed") for rt in self.games.values()), "asked for a texture that is not there"
        self.quiet()


def plain(ours):
    """...without the edges, which Room.check compares."""
    return [did for did in ours if not did.startswith("write deco_")]


ROCK = "thing('ITEM_ROCK', 7.3, 95.25)"
# what is done on the one game that is wrong
WRONGS = {
    "gone": "things[rocks[3].uid] = nil",
    "one too many": ROCK,
    "somewhere else": "rocks[4]:set_position(12.7, 95.5)",
    "crate gone": "things[crate.uid] = nil",
    "two others for one": "things[rocks[3].uid] = nil; thing('ITEM_GOLDBAR', 8, 104); thing('ITEM_GOLDBAR', 8.4, 104)",
    "other layer": "rocks[2].layer = 1",
    "healthier": "crate.health = 4",
    "pushblock": "pushblock:set_position(17.5, 88)",
    "pushblock gone": "things[pushblock.uid] = nil",
    "block gone": "floors[20]:kill(true, nil)",
    "block gone behind": "behind:kill(true, nil)",
    "block too many": "thing('FLOOR_GENERIC', 33, 84)",
    "spikes too many": "thing('FLOOR_SPIKES', 33, 81)",
    "monster dead": "snakes[2].health = 0",
    "monster alive": "things[snakes[1].uid] = nil; thing('MONS_SNAKE', 5, 105, { health = 3 })",
    "monster gone": "things[snakes[2].uid] = nil",
    "monster too many": "thing('MONS_BAT', 44, 106)",
    "monster elsewhere": "snakes[3]:set_position(16.5, 105)",
    "turkey elsewhere": "turkey:set_position(33, 90)",
    "turkey alive": "", "block still there": "", "block not built": "",
}
# ...and on the others, where the wrong one is the one it did not happen to
OTHERS = {
    "turkey alive": "turkey.health = 0",
    "block still there": "floors[20]:kill(true, nil)",
    "block not built": "thing('FLOOR_GENERIC', 33, 84)",
}


@pytest.mark.parametrize("lag,trip", [(0, 0), (12, 4), (60, 9)])
@pytest.mark.parametrize("what", WRONGS)
@pytest.mark.parametrize("wrong", [2, 5])
def test_what_one_game_alone_has_wrong_is_put_right_there(wrong, what, lag, trip):
    """The server's own world too, where both players have it otherwise."""
    room = Room(lag=lag, trip=trip)
    if what in OTHERS:
        room.act(tuple({1, 2, 5} - {wrong}), 50, OTHERS[what])
    room.act((wrong,), 50, WRONGS[what])
    room.play(119)
    room.settle(120)
    assert not room.alike(), "this test is about nothing"
    room.play(500)
    room.settle(900)
    room.check(wrong)
    assert len(room.mended(wrong)) == 1, room.mended(wrong)
    assert "MEND at 3:" in room.lines(5, "MEND at")[0]


def test_the_gold_of_room_SDKY():
    """4-1: three bars on the server, where both players had one stack."""
    room = Room()
    room.act((5,), 50, "for i = 0, 2 do thing('ITEM_GOLDBAR', 8 + i * 0.25, 104) end")
    room.act((1, 2), 50, "thing('ITEM_GOLDBARS', 6.0, 106.72)")
    room.play(119)
    assert not room.alike()
    room.play(300)
    room.check(5)
    assert sorted(room.ours(5)) == ["destroy ITEM_GOLDBAR"] * 3 + ["spawn ITEM_GOLDBARS"]
    said = room.lines(5, "MEND at")
    assert len(said) == 1 and "on this server, as every player has them" in said[0]


@pytest.mark.parametrize("wrong", [2, 5])
def test_what_is_made_has_the_health_and_the_contents_of_the_other_one(wrong):
    room = Room()
    room.act((1, 2, 5), 10, "crate.health, snakes[2].health = 3, 6")
    room.act((wrong,), 50, WRONGS["crate gone"] + ";" + WRONGS["monster gone"])
    room.play(500)
    room.check(wrong)
    assert "ITEM_CRATE 12 90 L0 hp3 inside580" in room.wholes()[0] and "105 L0 hp6" in room.wholes()[0]


def test_nothing_is_done_after_one_look():
    room = Room()
    room.act((2,), 50, WRONGS["gone"])
    room.act((2,), 150, "thing('ITEM_ROCK', 9, 95)")
    room.play(900)
    assert room.alike() and all(room.ours(n) == [] for n in room.games)
    assert not room.count("mend") and room.count("ask") == 1


@pytest.mark.parametrize("wrong", [2, 5])
@pytest.mark.parametrize("what", WRONGS)
def test_it_takes_two_looks_and_no_more(wrong, what):
    room = Room()
    if what in OTHERS:
        room.act(tuple({1, 2, 5} - {wrong}), 125, OTHERS[what])
    room.act((wrong,), 125, WRONGS[what])
    orders = lambda: len(room.lines(5, "MEND at"))
    room.play(355)
    assert orders() == 0 and all(room.ours(n) == [] for n in room.games)
    room.play(380)
    assert orders() == 1
    room.check(wrong)


def test_games_that_agree_are_neither_asked_nor_touched():
    room = Room(lag=20, trip=5)
    room.act((1, 2, 5), 50, "; ".join(WRONGS[w] for w in ("gone", "block gone", "monster dead", "pushblock")))
    room.act((1, 2, 5), 3, "snakes[4].velocityx = 0.03")
    room.play(900)
    room.settle(960)
    room.check()
    assert {k for k, _ in room.kinds} <= {"chk", "sv"}, set(room.kinds)


def test_one_players_other_world_does_not_keep_the_next_from_being_put_right():
    room = Room()
    room.act((1,), 50, "for i = 1, 70 do thing('ITEM_ROCK', 0.7 * i, 99); thing('ITEM_CRATE', 0.7 * i, 98) end")
    room.act((2,), 50, WRONGS["gone"])
    room.play(500)
    assert room.ours(2) == ["spawn ITEM_ROCK"] and room.ours(1) == room.ours(5) == []


def test_what_goes_wrong_late_on_a_floor_where_something_never_rests_is_still_put_right():
    room = Room()
    room.every("""each = function() rocks[1].x = 3 + 0.04 * ((offset // 20 * me) % 5) end""")
    room.act((2,), 1500, WRONGS["crate gone"])
    room.play(2900)
    assert room.ours(2).count("spawn ITEM_CRATE") == 1 and "ITEM_CRATE" not in "".join(room.lines(5, "MEND: "))
    late = [p for _, p in room.packets if p["d"]["k"] == "ask" and 1000 < p["d"]["f"] < 1500]
    assert len(late) <= 2 * 2


@pytest.mark.parametrize("lost,by", [(1, 380), (7, 1100), (8, 1340)])
def test_two_looks_in_a_row_may_have_a_lost_one_between_them_but_not_many(lost, by):
    """Eight checks at most: a slow game looks every fourth time, and one of those may be lost."""
    room = Room()
    room.act((2,), 50, WRONGS["gone"])
    room.lose = lambda s, p: p["d"]["k"] == "ans" and 60 < p["d"]["f"] <= 60 + 120 * lost
    room.play(by - 20)
    assert room.count("mend") == 0
    room.play(by)
    assert room.count("mend") == 1


def test_an_answer_about_an_earlier_look_does_not_count_for_the_next_one():
    """Late on a floor, when not every look is asked about any more."""
    room = Room()
    room.act((2,), 50, WRONGS["gone"])
    late, deliver = [], room.deliver
    room.deliver = lambda s, p: late.append((s, p)) if p["d"]["k"] == "ans" else deliver(s, p)
    room.play(479)
    room.games[5].execute("mendG.mends().asks[3] = 8")
    del late[:]
    room.play(730)
    assert [p["d"]["f"] for _, p in late] == [540] and room.games[5].eval("mendG.mends().rounds[3].f") == 660
    three.Room.deliver(room, *late[0])
    assert room.games[5].eval("mendG.mends().asks[3]") == 8 and room.games[5].eval("mendG.mends().rounds[3].f") == 660


def test_a_server_that_does_not_host_any_more_orders_nothing():
    room = Room()
    room.act((2,), 50, WRONGS["gone"])
    room.play(200)
    kept, deliver = [], room.deliver
    room.deliver = lambda s, p: kept.append((s, p)) if p["d"]["k"] == "ans" else deliver(s, p)
    room.play(250)
    assert kept
    room.games[5].execute("host = 1")
    for s, p in kept:
        three.Room.deliver(room, s, p)
    assert room.games[5].eval("#out") == 0 and room.lines(5, "MEND at") == []


def test_a_thing_that_lies_about_is_another_one_that_does_and_not_one_somebody_carries():
    room = Room()
    room.act((2,), 50, "things[rocks[3].uid] = nil; thing('ITEM_ROCK', 13.5, 95)"
             "; thing('ITEM_ROCK', 9.1 - 5, 95 - 105, { overlay = snakes[1] })")
    room.play(500)
    assert room.ours(2) == ["move ITEM_ROCK"] and "13.50,95.00 to 9.00,95.00" in room.mended(2)[0]


def test_two_games_that_are_wrong_each_in_their_own_way():
    room = Room()
    room.act((1,), 50, WRONGS["gone"] + ";" + WRONGS["block gone"])
    room.act((2,), 50, WRONGS["somewhere else"] + ";" + WRONGS["monster too many"])
    room.play(600)
    room.check(1, 2)


def test_all_three_have_something_wrong():
    """What both players have otherwise is the server's to mend, what one has its own."""
    room = Room()
    room.act((5,), 50, WRONGS["gone"] + ";" + WRONGS["pushblock gone"])
    room.act((1,), 50, WRONGS["somewhere else"])
    room.act((2,), 50, WRONGS["one too many"] + ";" + WRONGS["monster dead"])
    room.play(900)
    room.check(1, 2, 5)


@pytest.mark.parametrize("what", ["rocks[4]:set_position(%s, 95)", "turkey:set_position(%s, 90)", "snakes[4]:set_position(%s, 105)",
                                  "rocks[4].layer, rocks[4].x = 1, %s"])
def test_where_no_two_games_have_it_alike_the_server_is_right(what):
    """Both players have it otherwise, but not the same: nothing may vanish everywhere."""
    room = Room()
    before = str(room.games[5].eval("whole()"))
    room.act((1,), 50, what % 13.5)
    room.act((2,), 50, what % 16.5)
    room.play(900)
    room.check(1, 2)
    assert room.wholes()[2] == before


def test_a_block_that_was_broken_and_built_again_is_as_it_was():
    room = Room()
    room.act((5,), 50, WRONGS["block gone"])
    room.act((1, 2, 5), 500, "things[floors[40].uid] = nil")
    room.act((2,), 700, WRONGS["block too many"])
    room.play(1200)
    room.check(2, 5)
    assert len(room.lines(5, "MEND at")) == 2 and all("20.00,80.00" not in l for l in room.lines(5, "MEND at")[1:])


def test_blocks_are_told_apart_by_their_place_alone():
    room = Room()
    room.act((5,), 50, WRONGS["block gone"])
    room.act((2,), 50, WRONGS["block too many"])
    room.play(400)
    room.check(2, 5)


def test_three_players_do_not_outvote_a_server_one_of_them_agrees_with():
    room = Room()
    rt = room.games[5]
    room.play(70)
    rt.execute("""orders = {}
        mendG.party = function(m, group, f, who, right, wrong) orders[who] = #right .. ":" .. #wrong end
        coopSlots[3] = 3
        local gone = { which = 0xFFFFFFFF, rows = {} }
        local sample = mendG.sample(3, 60)
        for _, row in ipairs(mendG.rows(sample, 0xFFFFFFFF)) do
            if row[1] ~= 436 then gone.rows[#gone.rows + 1] = row end
        end
        local function decide(same)
            orders = {}
            mendG.decide(mendG.mends(), 3, { f = 60, same = same and { true } or {}, suspect = {}, mute = {},
                need = { not same or nil, true, true }, got = { not same and gone or nil, gone, gone } })
            return orders[0] .. " " .. (orders[1] or "-") .. " " .. orders[2] .. " " .. orders[3]
        end
        one, none = decide(true), decide(false)""")
    assert rt.eval("one") == "0:0 - 1:0 1:0", "two of three have no crate, and the server and the third have"
    assert rt.eval("none") == "0:1 0:0 0:0 0:0", "none of them has"


def test_with_one_player_in_the_run_the_server_is_right():
    room = Room()
    room.every("goneSlots[2] = { seq = 3, upto = 0 }")
    room.act((1,), 50, WRONGS["gone"])
    room.play(500)
    assert room.ours(1) == ["spawn ITEM_ROCK"] and room.ours(5) == []


# -- what happened since is never undone ------------------------------------------------------

def meanwhile(room, kind, slot, code):
    """This happens on one game while the first message of a kind is on its way."""
    deliver, done = room.deliver, []

    def then(to, packet):
        if packet["d"]["k"] == kind and not done:
            done.append(1)
            room.games[slot].execute(f"playing = true; {code}; playing = false")
        deliver(to, packet)
    room.deliver = then
    return done


@pytest.mark.parametrize("since,left", [
    ("rocks[4].overlay = world[2]; rocks[4].x, rocks[4].y = 0, 0", "somebody has it"),
    ("rocks[4]:set_position(40, 95)", "has moved since"),
    ("rocks[4].velocityx = 0.2", "has moved since"),
    ("things[rocks[4].uid] = nil", "is gone already"),
    ("rocks[4].flags = 1 << (ENT_FLAG.SHOP_ITEM - 1)", "belongs to a shop"),
    ("thing('ITEM_ROCK', 0, 0, { overlay = rocks[4] })", "has something on it"),
])
@pytest.mark.parametrize("what", ["one too many", "somewhere else"])
def test_a_thing_somebody_took_or_threw_in_the_meantime_is_left_to_them(what, since, left):
    room = Room(trip=6)
    if what == "one too many":
        since = since.replace("rocks[4]", "extra")
        room.act((2,), 50, "extra = " + ROCK)
    else:
        room.act((2,), 50, WRONGS[what])
    done = meanwhile(room, "mend", 2, since)
    room.play(290)
    assert done and len(room.mended(2)) == 1
    if left == "has something on it" and what == "somewhere else":
        assert room.ours(2) == ["move ITEM_ROCK"], "that goes along"
    else:
        assert room.ours(2) == [] and left in room.mended(2)[0], room.mended(2)


@pytest.mark.parametrize("what,since,why", [
    ("somewhere else", "rocks[4]:set_position(41, 95)", "has moved since"),
    ("somewhere else", "things[rocks[4].uid] = nil", "has moved since"),
    ("somewhere else", "rocks[4].overlay = world[1]", "has moved since"),
    ("gone", "rocks[3]:set_position(41, 95)", "has moved since"),
    ("gone", "things[rocks[3].uid] = nil", "is gone"),
    ("gone", "rocks[3].flags = 1 << (ENT_FLAG.SHOP_ITEM - 1)", "belongs to a shop"),
    ("gone", "rocks[3].overlay = world[1]", "is gone"),
    ("monster gone", "snakes[2].health = 0", "is dead by now"),
    ("block gone", "floors[20]:kill(true, nil)", "is not so any more"),
    ("block too many", "thing('FLOOR_GENERIC', 33, 84)", "is not so any more"),
])
def test_the_server_does_not_order_what_is_not_so_here_any_more(what, since, why):
    room = Room(trip=6)
    room.act((2,), 50, WRONGS[what])
    done, late = [], 120 if what == "monster gone" else 0  # its first look after 50 is a check later

    def then(to, packet, deliver=room.deliver):
        if packet["d"]["k"] == "ans" and packet["d"]["f"] > 125 + late and not done:
            done.append(1)
            room.games[5].execute(f"playing = true; {since}; playing = false")
        deliver(to, packet)
    room.deliver = then
    room.play(290 + late)
    assert done and why in " ".join(room.lines(5, "MEND: not told")), room.lines(5, "MEND")
    assert room.ours(2) == [] and room.count("mend") == 0


def test_one_more_of_a_kind_that_came_meanwhile_is_not_made_twice():
    room = Room(trip=6)
    room.act((2,), 50, WRONGS["gone"])
    done = meanwhile(room, "mend", 2, "thing('ITEM_ROCK', 9, 95)")
    room.play(400)
    room.settle(700)
    assert done and room.alike() and room.ours(2) == []
    assert "may have come by itself" in room.mended(2)[0]


@pytest.mark.parametrize("moves", [False, True])
def test_what_was_hit_on_every_game_meanwhile_stays_hit(moves):
    """Health is the difference at the look, put on what is there by now."""
    room = Room(trip=6)
    room.act((1, 2, 5), 10, "snakes[2].health = 6" + ("; snakes[2].velocityx = 0.0625" if moves else ""))
    room.act((2,), 50, "snakes[2].health = 9" + ("; snakes[2]:set_position(snakes[2].x + 1, 105)" if moves else ""))
    room.act((1, 2, 5), 370, "snakes[2].health = snakes[2].health - 2")
    room.play(369)
    assert room.ours(2) == []
    room.play(400)
    assert len(room.mended(2)) == 1
    room.settle(500)
    room.check(2)
    assert room.games[2].eval("snakes[2].health") == 4


# -- what is not touched ------------------------------------------------------------------------

@pytest.mark.parametrize("change", [
    "thing('MONS_SHOPKEEPER', 44, 106)", "thing('FLOOR_DOOR_EXIT', 44, 106)", "thing('ACTIVEFLOOR_ELEVATOR', 44, 106)",
    "thing('ITEM_PASTEBOMB', 44, 106)", "thing('ITEM_ROCK', 44, 106, { flags = 1 << (ENT_FLAG.SHOP_ITEM - 1) })",
    "rocks[1].overlay = snakes[1]", "local t = thing('ITEM_ROCK', 0, 0); t.overlay = turkey",
    "local t = thing('MONS_BAT', 44, 106); thing('ITEM_ROCK', 0, 0, { overlay = t })",
    "for i = 1, 40 do thing('ITEM_ROCK', 1.5 * i, 99) end; for i = 1, 40 do thing('ITEM_CRATE', 1.5 * i, 98) end",
])
@pytest.mark.parametrize("wrong", [2, 5])
def test_what_is_not_ours_to_touch_is_left_and_said_a_few_times_at_most(wrong, change):
    room = Room()
    room.act((wrong,), 50, change)
    room.play(2900)
    assert all(room.ours(n) == [] for n in room.games)
    lines = room.lines(5, "MEND") + room.lines(wrong, "MENDED")
    assert 0 <= len(lines) <= 20, lines
    late = [p for _, p in room.packets if p["d"]["k"] == "ask" and p["d"]["f"] > 1900]
    assert "MONS_BAT" in change or len(late) <= 4, "less often after a while"
    assert room.bad() == []
    if "overlay" in change and "BAT" not in change:
        assert room.count("mend") == room.count("lend") == 0 and room.mended(5) == [], "not even tried"
    room.quiet()


@pytest.mark.parametrize("wrong", [2, 5])
@pytest.mark.parametrize("others", ["rocks[1].overlay = snakes[1]", "snakes[1].health = 0"])
def test_what_is_missing_but_carried_by_another_or_a_dead_body_is_not_made(wrong, others):
    room = Room()
    name = others.split(".")[0]
    room.act((wrong,), 50, f"things[{name}.uid] = nil")
    room.act(tuple({1, 2, 5} - {wrong}), 50, others)
    room.play(900)
    assert all(room.ours(n) == [] for n in room.games) and room.lines(5, "MEND") == []
    assert room.count("mend") == room.count("lend") == 0


def test_what_never_rests_is_left_alone():
    room = Room()
    room.every("""local n = 0
        fish = {}
        for i = 1, 5 do fish[i] = thing("ITEM_GOLDBAR", 10 * i, 110) end
        each = function() n = n + 1; for i, v in ipairs(fish) do
            v.x = 10 * i + ((n * (i * 7 + me * 3)) % 97) / 90 end end""")
    room.play(2900)
    assert all(room.ours(n) == [] for n in room.games) and room.count("mend") == 0
    room.quiet()


@pytest.mark.parametrize("wrong,ours", [
    ("for i = 1, 2 do thing('ITEM_ROCK', 7.3, 95.25) end", ["destroy ITEM_ROCK"] * 2),
    ("thing('ITEM_CRATE', 12, 90, { health = 4, inside = 580 })", ["destroy ITEM_CRATE"]),
    ("thing('ITEM_ROCK', 7.3 - 5, 95.25 - 105, { overlay = snakes[1] }); thing('ITEM_ROCK', 7.3, 95.25)", ["destroy ITEM_ROCK"]),
    ("thing('ITEM_ROCK', 9, 95, { layer = 1 })", ["destroy ITEM_ROCK"]),
])
def test_of_two_at_the_same_place_the_one_that_is_meant_goes(wrong, ours):
    room = Room()
    room.act((2,), 50, wrong)
    room.play(500)
    assert room.ours(2) == ours and room.count("mend") == 1 and "| not" not in room.mended(2)[0]
    if "overlay" not in wrong:
        room.check(2)


def test_another_block_at_the_place_goes_first():
    room = Room()
    room.act((2,), 50, "floors[20]:kill(true, nil); thing('FLOOR_SPIKES', 20, 80)")
    room.play(400)
    room.check(2)
    assert room.count("mend") == 1 and plain(room.ours(2)) == ["kill FLOOR_SPIKES", "spawn FLOOR_GENERIC"]


def test_a_block_is_not_put_where_something_is_that_stays():
    room = Room()
    room.act((2,), 50, "floors[20]:kill(true, nil); thing('FLOOR_DOOR_EXIT', 20, 80)")
    room.play(400)
    assert room.ours(2) == [] and "something else is there" in room.mended(2)[0]


def test_one_that_died_here_too_meanwhile_is_not_killed_again():
    room = Room(trip=6)
    room.act((1, 5), 50, "snakes[2].health = 0")
    done = meanwhile(room, "mend", 2, "snakes[2].health = 0")
    room.play(500)
    assert done and room.ours(2) == [] and "is dead already" in room.mended(2)[0]


def test_somebody_is_where_it_would_go():
    room = Room()
    room.act((2,), 50, "pushblock:set_position(17.5, 88)")
    room.every("world[2].x, world[2].y = 14.2, 88.4")
    room.play(300)
    assert room.ours(2) == [] and "somebody is there" in room.mended(2)[0]
    room.every("world[2].x = 24")
    room.play(600)
    room.check(2)


def test_a_block_is_not_put_on_anybody_and_comes_once_they_are_gone():
    room = Room()
    room.every("world[1].x, world[1].y = 20.3, 80.2")
    room.act((2,), 50, WRONGS["block gone"])
    room.play(300)
    assert room.ours(2) == [] and "somebody is there" in room.mended(2)[0]
    room.every("world[1].x = 24; world[1].y = 90")
    room.play(600)
    room.check(2)
    assert room.games[2].eval("liquids") == 1


def test_a_thing_is_not_put_into_a_wall_only_this_game_has():
    room = Room()
    room.act((2,), 50, WRONGS["somewhere else"] + "; thing('ACTIVEFLOOR_ELEVATOR', 12, 95)")
    room.play(2900)
    assert room.ours(2) == []
    assert len(room.mended(2)) == 4 and all("something solid is there" in l for l in room.mended(2))
    assert len(room.lines(5, "MEND: 4 times without success")) == 1


def test_what_is_missing_is_not_put_into_a_wall_only_this_game_has():
    room = Room()
    room.act((2,), 50, WRONGS["gone"] + "; thing('ACTIVEFLOOR_ELEVATOR', 9, 95)")
    room.play(2900)
    assert room.ours(2) == ["spawn ITEM_ROCK", "destroy ITEM_ROCK"] * 4, "looked at where it stands, and taken away"
    assert all("something solid is there" in l for l in room.mended(2))
    assert room.games[2].eval("#get_entities_by(420, MASK.ITEM, LAYER.BOTH)") == 7


def test_a_push_block_does_not_come_on_top_of_anybody():
    room = Room()
    room.act((2,), 50, WRONGS["pushblock gone"])
    room.every("world[2].x, world[2].y = 14.2, 88.4")
    room.play(300)
    assert room.ours(2) == [] and "somebody is there" in room.mended(2)[0]
    room.every("world[2].x = 24")
    room.play(600)
    room.check(2)


def test_who_stands_on_a_block_is_not_moved_with_it():
    room = Room()
    room.every("world[1].overlay = pushblock; world[1].x, world[1].y = 0, 1")
    room.act((2,), 50, WRONGS["pushblock"])
    room.play(300)
    assert room.ours(2) == [] and "has something on it" in room.mended(2)[0]


# -- what walks about ---------------------------------------------------------------------------

@pytest.mark.parametrize("wrong", [2, 5])
def test_one_that_walks_alike_somewhere_else_is_moved_by_the_distance(wrong):
    room = Room(lag=10, trip=3)
    room.act((1, 2, 5), 3, "snakes[3].velocityx = 0.0625")
    room.act((wrong,), 50, "snakes[3]:set_position(snakes[3].x + 1.5, 105)")
    room.play(500)
    room.settle(560)
    room.check(wrong)
    assert room.ours(wrong).count("move MONS_SNAKE") == 1 and "to where it is there" in room.lines(5, "MEND at")[0]


@pytest.mark.parametrize("lag,trip", [(0, 0), (40, 6)])
@pytest.mark.parametrize("walks,there", [("snakes[3].velocityx = 0.0625", True), ("snakes[3].velocityx = 0.0625", False),
                                         ("snakes[3].velocityx = -0.03125; snakes[3].flags = 1 << 16", True)])
@pytest.mark.parametrize("wrong", [2, 5])
def test_one_that_walks_where_the_other_stands_is_made_to_walk_like_it(wrong, walks, there, lag, trip):
    """No distance puts that right: it gets its way of walking too, and then the distance is one."""
    room = Room(lag=lag, trip=trip)
    room.act(tuple({1, 2, 5} - {wrong}) if there else (wrong,), 50, walks)
    room.play(900)
    room.settle(960)
    room.check(wrong)
    assert "to walk like the one there" in room.lines(5, "MEND at")[0]
    assert room.ours(wrong).count("write velocityx MONS_SNAKE") == 1


def test_one_that_is_only_a_little_apart_and_restless_is_left_alone():
    """Fish in room GJYD: a few hundredths of a tile, another few at each look, and then none."""
    room = Room()
    room.every("""each = function() snakes[3].x = 15 + 0.04 * ((offset // 20 * me) % 5) end""")
    room.play(900)
    assert room.count("ask") > 3 and all(room.ours(n) == [] for n in room.games)


def test_what_never_rests_is_written_down_once():
    room = Room()
    room.every("each = function() snakes[1].x = 5 + 0.002 * ((offset // 20 * me) % 7 + me) end")
    room.play(2000)
    assert room.count("ans") > 6 and len(room.lines(5, "  WORLD 3:")) <= 6
    room = Room()
    for n in range(8):
        room.act((2,), 5 + 240 * n, "snakes[2].x = snakes[2].x + 1")
        room.act((2,), 125 + 240 * n, "snakes[2].x = snakes[2].x - 1")
    room.play(2000)
    assert len(room.lines(5, "are not the server's")) == len(room.lines(5, "  WORLD 3:")) == 3


def test_one_of_a_type_that_moves_about_is_not_tried_for_ever():
    """Each time at another place, so it is counted by its type."""
    room = Room()
    room.every("onSpawn = function(e) things[e.uid] = nil end")
    room.act((1, 2, 5), 3, "snakes[3].velocityx = 0.01")
    room.act((2,), 50, "things[snakes[3].uid] = nil")
    room.play(2900)
    assert room.count("mend") == 6 and len(room.lines(5, "MEND: 6 times without success on slot 2")) == 1


@pytest.mark.parametrize("wrong", [2, 5])
def test_one_that_walks_on_one_game_and_is_dead_on_the_other(wrong):
    room = Room()
    room.act((1, 2, 5), 3, "snakes[3].velocityx = 0.0625")
    room.act((wrong,), 50, "snakes[3].health, snakes[3].velocityx = 0, 0")
    room.play(900)
    assert room.games[wrong].eval("get_entities_by(220, 0, LAYER.BOTH)[7]") is None
    room.act((1, 2, 5), 903, "snakes[4].velocityx = 0.0625")
    room.act(tuple({1, 2, 5} - {wrong}), 951, "snakes[4].health, snakes[4].velocityx = 0, 0")
    room.play(1300)
    assert "kill MONS_SNAKE" in room.ours(wrong)
    alive = {rt.eval("(function() local n = 0; for _, v in pairs(things) do if v.type.id == 220 and v.health > 0 then "
                     "n = n + 1 end end; return n end)()") for rt in room.games.values()}
    assert alive == {5}
    room.quiet()


# -- hosted mods ----------------------------------------------------------------------------------

def test_a_hosted_hook_runs_for_what_is_made_and_may_change_it():
    room = Room()
    room.every("onSpawn = function(e) hooked = (hooked or 0) + 1; e.velocityy = 0 end")
    room.act((2,), 50, WRONGS["gone"])
    room.play(400)
    room.check(2)
    assert room.games[2].eval("hooked") == 1


@pytest.mark.parametrize("old", [False, True])
def test_what_a_hosted_mod_replaced_is_not_replaced_once_more(old):
    """It is of the type the other game has: the replacing is done already."""
    room = Room()
    room.every("onPre = function(kind) return kind == 420 and 436 or nil end")
    room.act((2,), 50, WRONGS["gone"])
    if old:
        room.every("spawn_entity_nonreplaceable, plain = nil, spawn_entity_nonreplaceable; spawn_entity = plain")
    room.play(400)
    room.check(2)


@pytest.mark.parametrize("hook,why", [
    ("e.type = types[436]", "became something else"),
    ("things[e.uid] = nil", "became something else"),
])
def test_what_a_hosted_hook_makes_something_else_of_goes_again(hook, why):
    room = Room()
    before = room.games[2].eval("whole()")
    room.act((2,), 50, WRONGS["gone"])
    room.every(f"onSpawn = function(e) {hook} end")
    room.play(2900)
    assert all(why in l for l in room.mended(2)) and len(room.mended(2)) == 4
    assert room.games[2].eval("whole()") == "\n".join(l for l in before.split("\n") if not l.startswith("ITEM_ROCK 9 "))
    room.quiet()


# -- how it looks ----------------------------------------------------------------------------------
@pytest.mark.parametrize("wrong", [2, 5])
@pytest.mark.parametrize("block", ["floors[20]", "wood[2]"])
def test_a_block_that_comes_back_looks_as_it_did_and_so_do_those_next_to_it(wrong, block):
    """Room RAJY: a piece of mine wood came back, and looked slightly wrong."""
    room = Room()
    room.act((1, 2, 5), 3, """wood = {}
        for i = 1, 3 do
            wood[i] = thing('FLOORSTYLED_MINEWOOD', 40 + i, 92) -- as the level made them: no edges
            wood[i].animation_frame, wood[i].flags = 10 + i, 1 << (ENT_FLAG.FACING_LEFT - 1)
        end
        pole(wood[2], "deco_up", 0.75, 5) -- and the poles that hang on some of it
        pole(wood[2], "deco_down", -1, 6, { flags = 1 << (ENT_FLAG.FACING_LEFT - 1), texture = wood[2].texture })""")
    # ...and some have an edge towards a block that has none towards them
    room.act((1, 2, 5), 4, "floors[21].deco_left, floors[19].deco_right, wood[1].deco_right = 7002, 7003, 7003")
    room.act((wrong,), 130, f"{block}:kill(true, nil)")
    room.play(129)
    before = room.wholes()
    assert " turned" in before[0] and before[0].count("DECORATION_MINEWOOD_POLE") == 2
    room.play(500)
    room.check(wrong)
    assert room.wholes() == before


def poles(room, slot):
    """What the poles of the block that came back are, by the block's own fields."""
    rt = room.games[slot]
    return rt.eval("""(function()
        local block = things[get_grid_entity_at(42, 92, 0)]
        local function what(uid) return uid < 0 and 'none' or DesyncLog.entName(things[uid].type.id) end
        return what(block.deco_up) .. ' ' .. what(block.deco_down)
    end)()""")


def test_the_block_knows_its_poles_and_one_without_gets_none():
    room = Room()
    room.act((1, 2, 5), 3, "wood = thing('FLOORSTYLED_MINEWOOD', 42, 92); pole(wood, 'deco_down', -1, 6)")
    room.act((2,), 130, "wood:kill(true, nil)")
    room.play(500)
    room.check(2)
    assert poles(room, 2) == "none DECORATION_MINEWOOD_POLE"
    assert plain(room.ours(2)) == ["spawn FLOORSTYLED_MINEWOOD", "spawn DECORATION_MINEWOOD_POLE",
                                   "write animation_frame DECORATION_MINEWOOD_POLE"]


@pytest.mark.parametrize("spoil,what", [
    ("things[wood.deco_up] = nil", "a pole that is gone by now"),
    ("things[wood.deco_up].overlay = things[floors[7].uid]", "one that hangs on another block"),
    ("wood.deco_up = rocks[7].uid; rocks[7].overlay = wood", "something else"),
])
def test_only_what_is_a_pole_of_that_block_is_told(spoil, what):
    room = Room()
    room.act((1, 2, 5), 3, "wood = thing('FLOORSTYLED_MINEWOOD', 42, 92); pole(wood, 'deco_up', 0.75, 6)")
    room.act((1, 5), 4, spoil)
    room.act((2,), 130, "wood:kill(true, nil)")
    room.play(500)
    assert room.ours(2)[:1] == ["spawn FLOORSTYLED_MINEWOOD"] and poles(room, 2) == "none none", what
    assert room.bad() == []


def test_a_block_that_comes_with_its_poles_gets_no_second_ones():
    room = Room()
    room.act((1, 2, 5), 3, "wood = thing('FLOORSTYLED_MINEWOOD', 42, 92); pole(wood, 'deco_up', 0.75, 6)")
    room.act((2,), 130, "wood:kill(true, nil)")
    room.every("onSpawn = function(e) if e.type.id == 103 then pole(e, 'deco_up', 0.75, 6) end end")
    room.play(500)
    room.check(2)


def test_a_block_in_a_mods_own_texture_comes_back_in_it():
    room = Room()
    dressed(room, (1, 2, 5), more="; floors[20].texture = red")
    room.act((2,), 50, "floors[20]:kill(true, nil)")
    room.every("onSpawn = function(e) e.texture = 300 end") # and is not tried again for its look
    room.play(500)
    room.check(2)
    assert plain(room.ours(2)) == ["spawn FLOOR_GENERIC", "write texture FLOOR_GENERIC"]


def dressed(room, slots, path="Mods/Packs/some/res/red.png", more=""):
    """A mod's own texture, whose number is another one on each game."""
    for n, rt in room.games.items():
        rt.execute(f"texturesBefore = {n}; red = define_texture({{ texture_path = 'C:/Users/p{n}/{path}', width = 128,"
                   " height = 128, tile_width = 128, tile_height = 128, sub_image_offset_x = 0, sub_image_offset_y = 0 })")
    room.act(slots, 3, "snakes[2].texture, crate.texture, crate.animation_frame = red, red, 7;"
                       "snakes[2].animation_frame = 3" + more)


@pytest.mark.parametrize("wrong", [2, 5])
@pytest.mark.parametrize("what", ["crate gone", "monster gone"])
def test_what_was_given_another_look_later_comes_with_that_look(wrong, what):
    """Room RAJY: a fish that was gone on one game never came back. What the level made had
    another texture than what we made, and so it was taken away again, six times."""
    room = Room()
    dressed(room, (1, 2, 5))
    room.act((wrong,), 50, WRONGS[what])
    room.play(500)
    room.check(wrong)
    assert "red.png" in room.wholes()[0]
    assert "write animation_frame MONS_SNAKE" not in room.ours(wrong), "that one moves"


def test_a_look_nobody_defined_here_is_no_reason_to_do_without():
    room = Room()
    for n in (1, 5):
        room.games[n].execute("there = define_texture({ texture_path = 'only/there.png', width = 1, height = 1, tile_width = 1,"
                              " tile_height = 1, sub_image_offset_x = 0, sub_image_offset_y = 0 })")
        room.act((n,), 3, "snakes[2].texture = there")
    room.act((2,), 50, WRONGS["monster gone"])
    room.play(500)
    assert room.ours(2) == ["spawn MONS_SNAKE"] and "in another look" in room.mended(2)[0]
    assert not room.games[2].eval("crashed")
    room.quiet()


def test_a_look_from_outside_this_pack_is_not_asked_about():
    """Another script pack's, or an overlay's: asking Overlunky about it can end the game."""
    room = Room()
    for n in (1, 5):
        room.act((n,), 3, "snakes[2].texture = 777") # not in `textures`: crashed, if anyone asks
        room.games[n].execute("looks = false")
    room.act((2,), 50, WRONGS["monster gone"])
    room.play(500)
    assert room.ours(2) == ["spawn MONS_SNAKE"] and not any(rt.eval("crashed") for rt in room.games.values())
    assert room.mended(2)[0].endswith("is here too")
    room.quiet()


def test_one_that_comes_with_a_look_from_outside_this_pack_stays():
    room = Room()
    dressed(room, (1, 2, 5))
    room.act((2,), 50, WRONGS["monster gone"])
    room.every("onSpawn = function(e) e.texture = 777 end")
    room.games[2].execute("looks = false")
    room.play(500)
    assert room.ours(2) == ["spawn MONS_SNAKE"] and not room.games[2].eval("crashed")


def test_what_a_hosted_hook_makes_a_kind_of_its_own_of_is_tried_with_other_dice_first():
    """Twice. Then it is dressed as the other one: better than none."""
    room = Room()
    dressed(room, (2,))
    room.act((1, 2, 5), 4, "snakes[2].texture, crate.texture, crate.animation_frame = types[220].texture, types[436].texture, 0")
    room.act((2,), 50, WRONGS["gone"])
    room.every("onSpawn = function(e) e.texture = red or e.texture end")
    room.play(2900)
    room.check(2)
    assert room.ours(2) == ["spawn ITEM_ROCK", "destroy ITEM_ROCK"] * 2 + ["spawn ITEM_ROCK", "write texture ITEM_ROCK"]
    assert ["does not look the same" in l for l in room.mended(2)] == [True, True, False]


def test_only_the_odd_ones_count_as_tries():
    room = Room()
    dressed(room, (2,))
    room.act((1, 2, 5), 4, "snakes[2].texture, crate.texture, crate.animation_frame = types[220].texture, types[436].texture, 0")
    for i, at in ((3, 50), (4, 600), (5, 1200)):
        room.act((2,), at, f"things[rocks[{i}].uid] = nil")
    room.act((2,), 1100, "onSpawn = function(e) e.texture = red end")
    room.play(1600)
    assert room.ours(2)[:4] == ["spawn ITEM_ROCK"] * 3 + ["destroy ITEM_ROCK"]


def test_what_a_hosted_hook_throws_is_no_end_of_the_others():
    room = Room()
    room.every("onSpawn = function(e) if e.type.id == 420 then error('mod fault') end end")
    room.act((2,), 50, WRONGS["gone"] + ";" + WRONGS["crate gone"])
    room.play(400)
    assert room.ours(2).count("spawn ITEM_CRATE") == 1 and "mod fault" in room.mended(2)[0]


def test_the_dice_of_the_frame_stay_as_they_were():
    room = Room()
    room.every("""pairsOf = {}
        for i = 0, 9 do pairsOf[i] = { i, i } end
        prng = { get_pair = function(_, c) return pairsOf[c][1], pairsOf[c][2] end,
            set_pair = function(_, c, a, b) pairsOf[c] = { a, b } end, seed = function() end }
        onSpawn = function() pairsOf[3] = { 99, 99 } end
        mendDice = nil
        local settle = mendG.settle
        mendG.settle = function(...)
            local before = pairsOf[3][1]
            local a, b = settle(...)
            mendDice = pairsOf[3][1] == before
            return a, b
        end""")
    room.act((2,), 50, WRONGS["gone"])
    room.play(400)
    assert room.games[2].eval("mendDice") is True and room.ours(2) == ["spawn ITEM_ROCK"]


# -- the wire ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("wrong", [2, 5])
@pytest.mark.parametrize("kind", ["ask", "ans", "mend", "lend"])
def test_a_lost_message_costs_time_and_nothing_else(kind, wrong):
    room = Room()
    left = [2]

    def lose(slot, packet):
        if packet["d"]["k"] == kind and left[0]:
            left[0] -= 1
            return True
        return False
    room.lose = lose
    room.act((wrong,), 50, WRONGS["crate gone"] + ";" + WRONGS["one too many"])
    room.play(1700)
    room.check(wrong)
    assert left == [0 if kind != "lend" or wrong == 5 else 2]


@pytest.mark.parametrize("wrong", [2, 5])
def test_every_message_twice_and_late_and_in_any_order(wrong):
    room = Room(trip=3)
    deliver = room.deliver
    turn = [0]

    def twice(slot, packet):
        deliver(slot, packet)
        if packet["d"]["k"] in ("ask", "ans", "mend", "lend"):
            turn[0] += 1
            room.wire.insert(0, (room.now + 1 + turn[0] % 5, slot, packet))
            room.wire.append((room.now + 130 + turn[0] % 90, slot, packet))
    room.deliver = twice
    room.act((wrong,), 50, "; ".join(WRONGS[w] for w in ("crate gone", "one too many", "block gone", "monster too many")))
    room.play(1200)
    room.settle(1300)
    assert room.alike()
    assert sorted(plain(room.ours(wrong))) == ["destroy ITEM_ROCK", "destroy MONS_BAT", "spawn FLOOR_GENERIC", "spawn ITEM_CRATE",
                                         "write inside ITEM_CRATE"]


def test_an_old_order_after_all_is_well_does_nothing():
    room = Room()
    room.act((2,), 50, WRONGS["one too many"] + ";" + WRONGS["gone"])
    room.play(400)
    room.check(2)
    orders = [(s, p) for s, p in room.packets if p["d"]["k"] == "mend"]
    did = room.ours(2)
    for s, p in orders:
        for n in (0, 50):  # the same one, and one that says to be another
            again = json.loads(json.dumps(p))
            again["d"]["n"] += n
            three.Room.deliver(room, s, again)
    room.play(520)
    assert room.ours(2) == did


@pytest.mark.parametrize("change", ["seq = 4; levelScreen = SCREEN.LEVEL",
                                    "EventSync.sameRun = function(r) return r == 78 end", "Network.serverWorld = false"])
def test_an_order_of_another_floor_run_or_room_is_not_for_us(change):
    room = Room()
    kept, deliver = [], room.deliver
    room.deliver = lambda s, p: kept.append((s, p)) if p["d"]["k"] == "mend" else deliver(s, p)
    room.act((2,), 50, WRONGS["gone"])
    room.play(250)
    assert kept
    rt = room.games[2]
    rt.execute(change)
    for s, p in kept:
        three.Room.deliver(room, s, p)
    rt.execute("local m = mendG.mends(); todo = m and #m.todo or 0")
    assert rt.eval("todo") == 0


@pytest.mark.parametrize("change", [
    {"o": None}, {"o": []}, {"o": [[3, 420]]}, {"o": [[2, 420, 0, 900, 9500, 1]]}, {"o": [[2, 420, 0, 900, 9500, 1, 0.5]]},
    {"o": [[3, 420, 7] + [0x42000000] * 2 + [0] * 11]}, {"o": [[9, 420, 0, 1, 1]]}, {"o": [[2, 246, 0, 4400, 10600, 1, 0]]},
    {"o": [[2, 420, 7, 900, 9500, 1, 0]]}, {"o": [[5, 23, 0, 900, 9500]]}, {"o": [[2, 420, 0, 900, "x", 1, 0]]},
    {"o": [[2, 420, 0, 900, 9500, 1, 0]] * 13}, {"n": None}, {"n": "x"}, {"g": 9}, {"g": None}, {"f": None}, {"to": 1},
    {"o": [[3, 420, 0, 0x7F800000] + [0] * 12]},
    {"o": [[7, 420] + [0] * 12]}, {"o": [[7, 220] + [0] * 11]}, {"o": [[7, 220, 0, 5, 5, 1, 1, 0, 0, 1, 0x7F800000, 0, 0, 0]]}, {"o": [[2, 420, 0, 900, 9500, 1.5, 0]]},
    {"o": "abc"}, {"s": 4},
    {"o": [[6, 4, 0, 5000, 9000, 0, 0, 0]]}, {"o": [[6, 4, 0, 5000, 9000, 0, 0, 0] + [420, 0, 0, 1] + [0] * 4]},
    {"o": [[6, 4, 0, 5000, 9000, 0, 0, 0] + [0] * 4 + [129, 0, 0x7F800000, 1]]},
    {"o": [[6, 4, 0, 5000, 9000, 0, 0, 0] + [99999, 0, 0, 1] + [0] * 4]},
    {"o": [[6, 4, 0, 5000, 9000, 0, 0, 0] + [0] * 4 + [420, 0, 0, 1]]},
])
def test_an_order_that_is_none_does_nothing(change):
    room = Room()
    room.play(130)
    d = {"k": "mend", "s": 3, "f": 60, "g": 3, "n": 7, "to": 2, "r": 77, "o": [[2, 420, 0, 900, 9500, 1, 0]]}
    three.Room.deliver(room, 2, {"slot": 5, "d": dict(d, **change)})
    room.play(140)
    assert room.ours(2) == [], change
    for sender in (1, 3):
        three.Room.deliver(room, 2, {"slot": sender, "d": d})
    room.play(150)
    assert room.ours(2) == [], "only the server says so"
    three.Room.deliver(room, 2, {"slot": 5, "d": dict(d, n=8)})
    room.play(160)
    assert room.ours(2) == ["destroy ITEM_ROCK"], "and this is what one looks like"
    assert room.bad() == [] and not any(rt.eval("#errors") for rt in room.games.values())


def test_the_server_takes_orders_only_for_what_it_asked_for():
    room = Room()
    room.play(130)
    d = {"k": "mend", "s": 3, "f": 60, "g": 3, "n": 1, "r": 77, "o": [[3, 420, 0] + [0x42000000] * 2 + [0] * 11]}
    three.Room.deliver(room, 5, {"slot": 2, "d": d})
    rt = room.games[5]
    asked = "mendG.mends().lent[1] = { from = 2, g = 3, o = {} }"
    for slot, wrong in ((1, {}), (2, {"g": 4, "f": 80}), (2, {"n": 2}), (2, {"o": [[2, 420, 0, 900, 9500, 1, 0]]})):
        rt.execute(asked)
        three.Room.deliver(room, 5, {"slot": slot, "d": dict(d, **wrong)})
        assert rt.eval("#mendG.mends().todo") == 0, wrong
    room.play(140)
    assert room.ours(5) == []
    rt.execute(asked)
    for _ in range(2):
        three.Room.deliver(room, 5, {"slot": 2, "d": d})
    room.play(150)
    assert room.ours(5) == ["spawn ITEM_ROCK"], "and this is one it asked for, once"


def test_a_player_lends_only_to_the_server_and_what_it_was_asked_for():
    room = Room()
    room.play(130)
    d = {"k": "lend", "s": 3, "f": 60, "g": 3, "n": 1, "to": 2, "r": 77, "o": [[420, 0, 900, 9500, 1]]}
    out = lambda n: [json.loads(t) for t in room.games[n].eval("out").values()]
    for slot, to, wrong in ((1, 2, {}), (5, 1, {}), (5, 2, {"o": [[420, 0, 901, 9500, 1]]}), (5, 2, {"o": [1]}),
                            (5, 2, {"f": 80}), (5, 2, {"s": 2}), (5, 5, {"to": 5})):
        three.Room.deliver(room, to, {"slot": slot, "d": dict(d, **wrong)})
        assert out(to) == [], (slot, to, wrong)
    three.Room.deliver(room, 2, {"slot": 5, "d": d})
    assert [(m["k"], m["n"], m["o"][0][:3]) for m in out(2)] == [("mend", 1, [3, 420, 0])]
    assert not any(rt.eval("#errors") for rt in room.games.values())


def test_a_player_does_not_do_to_a_shopkeeper_what_it_is_told():
    """What may be touched is looked at on both ends."""
    room = Room()
    room.act((1, 2, 5), 5, "thing('MONS_SHOPKEEPER', 44, 106)")
    room.play(130)
    for what in (2, 4):
        three.Room.deliver(room, 2, {"slot": 5, "d": {"k": "mend", "s": 3, "f": 20, "g": 1, "n": what, "to": 2, "r": 77,
                                                      "o": [[what, 246, 0, 4400, 10600, 1, 0]]}})
    room.play(140)
    assert room.ours(2) == [] and room.mended(2) == []


@pytest.mark.parametrize("off", [(None, 2, 2), (2, None, 2), (2, 2, None), (2, 1, 2)])
def test_one_game_without_it_keeps_the_room_out(off):
    room = Room(worldv=off)
    assert "worldv" not in room.start
    room.act((2,), 50, WRONGS["gone"] + ";" + WRONGS["block gone"])
    room.play(900)
    assert all(room.ours(n) == [] for n in room.games) and room.count("mend") == 0
    assert len(room.lines(5, "  WORLD")) == 2, "but it is still written down"
    room.quiet()


RID = [2, 420, 0, 900, 9500, 1, 0]
SIMS = {"k": "mend", "f": 60, "g": 3, "n": 1, "to": 2, "o": [RID]}
LEND = {"k": "lend", "f": 60, "g": 3, "n": 1, "to": 1, "o": [[420, 0, 900, 9500, 1]]}
OURS = {"k": "mend", "f": 60, "g": 3, "n": 1, "o": [RID]}


@pytest.mark.parametrize("cid,d,to", [
    ("sim", SIMS, [2]), ("sim", LEND, [1]), ("p1", OURS, [5]), ("p2", OURS, [5]), ("sim", dict(SIMS, o=[RID] * 12), [2]),
    ("sim", dict(SIMS, r="abc"), [2]), ("sim", dict(SIMS, o=[[3, 420, 0, 0xFFFFFFFF] + [0] * 11]), [2]),
])
def test_the_relay_carries_an_order_to_the_one_it_is_for(cid, d, to):
    room = Room()
    assert takes.relayed(room, cid, d) == to
    room.room.server_world = False
    assert takes.relayed(room, cid, d) == []
    room.room.server_world, room.room.sim_in_run = True, False
    assert takes.relayed(room, cid, d) == []
    room.room.sim_in_run, room.room.run_host_slot = True, 1
    assert takes.relayed(room, cid, d) == [], "a player hosts the world"


@pytest.mark.parametrize("cid,d", [
    ("p1", dict(LEND, to=2)), ("p1", LEND), ("p1", SIMS), ("sim", OURS), ("sim", dict(SIMS, to=5)), ("sim", dict(SIMS, to=4)),
    ("sim", dict(SIMS, to=[2])), ("sim", dict(SIMS, to=0)), ("sim", dict(SIMS, x=1)), ("sim", dict(SIMS, r={})),
    ("sim", dict(SIMS, n=True)), ("sim", dict(SIMS, n=0)), ("sim", dict(SIMS, f=1 << 40)), ("sim", dict(SIMS, g=1.5)),
    ("sim", dict(SIMS, o=[])), ("sim", dict(SIMS, o=[RID] * 13)), ("sim", dict(SIMS, o=RID)), ("sim", dict(SIMS, o=[RID, 1])),
    ("sim", dict(SIMS, o=[[2, 420, 0, 900]])), ("sim", dict(SIMS, o=[[2] * 17])), ("sim", dict(SIMS, o=[[2, 420, 0, 900, "1"]])),
    ("sim", dict(SIMS, o=[[2, 420, 0, 900, 1 << 33]])), ("sim", dict(SIMS, o=[[2, 420, 0, 900, 9.5]])),
    ("sim", {k: v for k, v in SIMS.items() if k != "g"}),
])
def test_the_relay_drops_an_order_that_is_none(cid, d):
    assert takes.relayed(Room(), cid, d) == []


def test_the_relay_takes_no_order_from_one_that_has_left_the_run():
    room = Room()
    room.room.clients["p1"].left_run = True
    assert takes.relayed(room, "p1", OURS) == [] and takes.relayed(room, "sim", dict(SIMS, to=1)) == []


def test_a_floor_that_started_differently_is_not_patched_up():
    room = Room()
    room.games[2].execute("floorMismatchSeq = 3")
    room.act((2,), 50, WRONGS["gone"])
    room.play(900)
    assert room.ours(2) == [] and len(room.lines(2, "this floor was generated differently")) == 1


def test_no_more_than_a_datagram_and_the_rest_the_next_time():
    room = Room()
    room.act((2,), 50, "for i = 1, 8 do things[rocks[i].uid] = nil end; "
             "for i = 1, 22 do thing('ITEM_GOLDBAR', 0.123 + i * 2.3, 98.7654321 + i) end")
    room.act((5, 1), 50, "for i = 1, 22 do thing('ITEM_CRATE', 0.123 + i * 1.3, 96.54321, { inside = 580 }) end")
    room.play(1500)
    room.check(2)
    sizes = [(p["d"]["k"], len(json.dumps(p, separators=(",", ":")))) for _, p in room.packets]
    assert max(n for _, n in sizes) < 1300, max(sizes, key=lambda v: v[1])
    assert room.count("mend") == 6


@pytest.mark.parametrize("wrong", [2, 5])
def test_many_blocks_with_their_poles_in_a_mods_texture(wrong):
    """What takes the most room in a message."""
    room = Room()
    dressed(room, (1, 2, 5), more="""; many = {}
        for i = 1, 22 do
            local b = thing('FLOORSTYLED_MINEWOOD', 2 * i + 10, 100 + i % 3)
            b.texture, b.animation_frame, many[i] = red, 200 + i, b
            pole(b, 'deco_up', 0.7123, 201, { texture = red })
            pole(b, 'deco_down', -1.0321, 202, { texture = red })
        end""")
    room.act((wrong,), 130, "for i = 1, 22 do many[i]:kill(true, nil) end")
    room.play(900)
    room.check(wrong)
    sizes = [(p["d"]["k"], len(json.dumps(p, separators=(",", ":")))) for _, p in room.packets]
    assert 900 < max(n for _, n in sizes) < 1300, max(sizes, key=lambda v: v[1])


def test_of_what_did_not_fit_into_an_answer_nothing_is_taken_for_missing():
    room = Room()
    room.act((1, 2, 5), 5, "for i = 1, 160 do thing('ITEM_ROCK', i * 0.31, 70 + i % 5) end")
    room.act((2,), 50, "for i = 1, 40 do thing('ITEM_ROCK', i * 0.37, 60 + i % 5) end")
    room.play(900)
    answers = [p["d"] for _, p in room.packets if p["d"]["k"] == "ans" and p["d"]["f"] == 60]
    assert answers[0]["n"] > 140 and len({d["o"] for d in answers}) == 5
    assert room.count("mend") == 0 and room.ours(2) == []


def test_what_the_server_has_too_many_of_goes_once_though_the_answer_has_several_parts():
    room = Room()
    room.act((1, 2), 50, "for i = 1, 30 do thing('ITEM_CRATE', 0.123 + i * 1.3, 96.54321) end")
    room.act((5,), 50, "for i = 1, 5 do thing('ITEM_GOLDBAR', 2 * i, 104) end")
    room.play(400)
    room.check(5)
    assert room.count("lend") == 3 and len(room.mended(5)) == 3 and not any("| not" in l for l in room.mended(5))
    assert all("ITEM_GOLDBAR" in l for l in room.mended(5)[:1]) and "GOLDBAR" not in "".join(room.mended(5)[1:])


def test_an_order_from_a_look_before_the_last_one_was_done_is_not_put_on_top_of_it():
    """A line three seconds long. The distance is put on once."""
    room = Room(trip=6)
    room.act((1, 2, 5), 3, "snakes[3].velocityx = 0.0625")
    room.act((2,), 50, "snakes[3]:set_position(snakes[3].x + 1.5, 105)")
    kept, deliver = [], three.Room.deliver
    room.lose = lambda s, p: p["d"]["k"] == "mend" and (kept.append((s, p)) or True)
    room.play(700)
    assert len(kept) >= 2, "it was said again, because nothing had come of it"
    first, second = kept[:2]
    deliver(room, *first)
    room.lose = lambda s, p: False
    room.play(702)
    deliver(room, *second)
    room.play(704)
    assert room.ours(2).count("move MONS_SNAKE") == 1
    room.settle(1200)
    assert room.alike()


def test_a_replay_across_the_frame_does_it_again():
    room = Room()
    room.act((2,), 50, WRONGS["crate gone"] + ";" + WRONGS["one too many"])
    room.play(400)
    room.check(2)
    rt = room.games[2]
    assert rt.eval("#mendG.mends().made") == 1
    # the engine is back at the frame before it, with the same uids
    rt.execute("""local a = mendG.mends().made[1]
        for uid, v in pairs(things) do if v.type.id == 436 then things[uid] = nil end end
        for _, act in ipairs(a.acts) do
            if act.uid then nextUid = act.uid; thing('ITEM_ROCK', 7.3, 95.25) end
        end
        ours = {}
        module.world.skip = { [1] = true }
        local was = offset
        offset = a.at - 1
        module.settleMends(true)
        assert(#ours == 0)
        offset = a.at
        module.settleMends(true)
        offset = was
        assert(next(module.world.skip) == nil, 'uids may mean something else now')""")
    assert room.alike()
    assert sorted(room.ours(2)) == ["destroy ITEM_ROCK", "spawn ITEM_CRATE", "write inside ITEM_CRATE"]


def waiting(room):
    """Game 2 has an order it has not come to yet."""
    room.act((2,), 50, WRONGS["crate gone"])
    lua = room.games[2]
    take, put = room.deliver, []
    room.deliver = lambda to, p: put.append(p) if p["d"]["k"] == "mend" else take(to, p)
    room.play(300)
    three.Room.deliver(room, 2, put[0])
    assert lua.eval("#mendG.mends().todo") == 1 and room.ours(2) == []
    return lua


def test_a_replay_does_nothing_new():
    room = Room()
    lua = waiting(room)
    lua.execute("module.settleMends(true)")
    assert lua.eval("#mendG.mends().todo") == 1 and room.ours(2) == [], "not at a frame that is long gone"
    lua.execute("module.settleMends(false)")
    assert lua.eval("#mendG.mends().todo") == 0 and "spawn ITEM_CRATE" in room.ours(2)


@pytest.mark.parametrize("busy,free", [("fading = 1", "fading = 0"), ("menuSyncOn = true", "menuSyncOn = false"),
                                       ("awaitLoadBoundary = true", "awaitLoadBoundary = false")])
def test_an_order_waits_for_a_load_a_menu_or_a_warp(busy, free):
    room = Room()
    lua = waiting(room)
    lua.execute("""local was = get_local_state
        function get_local_state()
            local st = was()
            st.loading = fading or st.loading
            return st
        end""")
    lua.execute(busy + "; module.settleMends(false)")
    assert lua.eval("#mendG.mends().todo") == 1 and room.ours(2) == []
    lua.execute(free + "; module.settleMends(false)")
    assert lua.eval("#mendG.mends().todo") == 0 and "spawn ITEM_CRATE" in room.ours(2)


def test_a_player_who_left_is_not_waited_for():
    room = Room()
    room.act((1,), 50, WRONGS["one too many"])
    room.act((2,), 50, WRONGS["gone"])
    room.lose = lambda s, p: p["d"]["k"] == "ans" and p["slot"] == 1
    room.play(700)
    assert room.count("mend") == 0, "both may have it the same way"
    room.games[5].execute("goneSlots[1] = { seq = 3, upto = 0 }")
    room.play(1300)
    assert room.ours(2) == ["spawn ITEM_ROCK"] and room.ours(1) == room.ours(5) == []


def test_what_both_players_had_is_no_vote_any_more_once_one_has_left():
    room = Room()
    room.act((1, 2), 50, WRONGS["gone"])
    room.games[5].execute("goneSlots[1] = { seq = 3, upto = 0 }")
    room.play(500)
    assert room.ours(5) == [] and room.ours(2) == ["spawn ITEM_ROCK"]


def test_who_is_under_suspicion_does_not_outvote_the_server():
    """A drill came back different on both (module.noteRound's `suspect`)."""
    room = Room()
    room.act((1, 2), 50, WRONGS["gone"])
    room.games[5].execute("""local plain = module.judgeWorld
        module.judgeWorld = function(s, f, at) at.sus = { true, true }; return plain(s, f, at) end""")
    room.play(500)
    room.check(1, 2)


@pytest.mark.parametrize("wrong", [2, 5])
def test_a_spelunker_and_the_world_wrong_at_once(wrong):
    """The one brought back whole (dev121), its bag with it (dev122), and the rest by this."""
    room = Room(lag=12, trip=4)
    room.act((wrong,), 50, "w[1]:kill(false, nil); " + WRONGS["crate gone"] + ";" + WRONGS["monster too many"])
    room.play(900)
    room.settle(960)
    assert room.alike() and room.same()
    for n in {1, 2, 5} - {wrong}:
        assert room.ours(n) == []


def test_a_bag_missing_on_one_game_comes_with_what_is_in_it():
    room = Room()
    room.act((1, 5), 50, "local b = thing('ITEM_PICKUP_PLAYERBAG', 33, 91); b.bombs, b.ropes = 13, 2")
    room.play(500)
    room.check(2)
    assert "bombs13 ropes2" in room.wholes()[1]


# -- the owner's test ----------------------------------------------------------------------------------

@pytest.mark.parametrize("slot", [2, 5])
def test_the_file_that_breaks_the_world_on_one_game(slot, tmp_path):
    room = Room(tmp_path=tmp_path)
    for n in (1, 2, 5):
        room.games[n].execute("for f = 3001, 5000 do inputBuf[1][3][f], inputBuf[2][3][f] = 0, 0 end")
        room.games[n].execute(f"PackPath = function(name) return '{tmp_path}/' .. ({n} == {slot} and '' or 'none') .. name end")
    room.every("world[1].x, world[1].y = 12.6, 91")
    (tmp_path / "mo_world.on").write_text("")
    room.play(4600)
    parts = room.lines(slot, "PART (mo_world.on)")
    assert len(parts) == 6, parts
    assert "ITEM_CRATE at 12.00,90.00 is gone" in parts[0] and "ITEM_GOLDBAR at" in parts[1]
    assert "FLOOR_GENERIC at" in parts[2] and "is broken" in parts[2] and "MONS_SNAKE" in parts[3] and "is dead" in parts[3]
    assert "to the side" in parts[4] and "MONS_SNAKE" in parts[5] and "is gone" in parts[5]
    assert room.alike(), room.lines(5, "MEND")
    assert len(room.mended(slot)) == 6, room.mended(slot)
    # each within five seconds
    at = lambda l: int(l.split(" at 3:")[1].split(",")[0].split(":")[0])
    for part, mended in zip(parts, room.mended(slot)):
        assert 0 < at(mended) - at(part) <= 300, (part, mended)
    for n in {1, 2, 5} - {slot}:
        assert room.ours(n) == []
