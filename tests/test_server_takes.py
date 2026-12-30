"""A game that is wrong takes the right spelunkers, on an exact frame (dev121).

A spelunker dead on one game only stayed so until the door: a correction was about a frame
long past, and could neither kill nor bring back. The same went for one that hung on to
something or moved differently, for a curse, for poison and for a held thing.

Now that game picks a frame ahead of it, asks for the spelunkers as they are ON that frame,
waits there for the answer, takes them and goes on. What has to hold: a game that is right
is never written to, whoever is outvoted takes, nothing old is ever applied, and a lost,
late or missing answer costs a moment and never the run.

Three games run the shipped gate and the real Python relay (tests/test_server_places.py).
The engine here can kill, bring a player back, curse, poison, drop and pick up.

Run:  python -m pytest tests/test_server_takes.py -q
"""
import json

import pytest

import test_rollback_net as net
import test_server_places as places
import test_server_supplies as three
import test_shared_dice as dice
import test_sim_server as relay

CHUNK = three.CHUNK + net.between(net.INPUT_SYNC, "-- ------------------------------------------------- a game that is wrong takes",
                                  "-- -------------------------------------------------------------- input wire")
assert CHUNK.count("local take = {}") == 1
CHUNK = CHUNK.replace("local take = {}", "take = {}")  # its small parts are tried on their own too

ENGINE = """
clock = 0
function get_ms() return clock end
MASK = { ANY = 0, FLOOR = 1, ACTIVEFLOOR = 2, MOUNT = 4, PLAYER = 8, ITEM = 16 }
ENT_FLAG = { SOLID = 3, IS_PLATFORM = 8, PASSES_THROUGH_EVERYTHING = 5, NO_GRAVITY = 10, PICKUPABLE = 18, SHOP_ITEM = 23, INVISIBLE = 1 }
ENT_TYPE = { CHAR_ANA = 194, ITEM_ROCK = 420, ITEM_SKULL = 421, MOUNT_TURKEY = 890, ITEM_POWERUP_PASTE = 540, ITEM_POWERUP_ANKH = 541,
    ITEM_PICKUP_PLAYERBAG = 543 }
LAYER = { FRONT = 0, BACK = 1, BOTH = -128 }
DesyncLog.entName = function(id)
    for name, v in pairs(ENT_TYPE) do if v == id then return name end end
    return "ID_" .. id
end
function set_flag(flags, bit) return flags | (1 << (bit - 1)) end
function clr_flag(flags, bit) return flags & ~(1 << (bit - 1)) end
kills, spawns, edits = 0, 0, 0
local function edited() if not playing then edits = edits + 1 end end -- ours, not an act of the engine
items = { player_inventory = {} }
for i = 1, 4 do
    items.player_inventory[i] = { health = 4, bombs = 4, ropes = 4, time_of_death = 0, held_item = 420, mount_type = 890,
        held_item_metadata = 3, mount_metadata = 2, poison_tick_timer = 5, cursed = true, elixir_buff = true,
        acquired_powerups = {} }
end
local plainState = get_local_state
get_local_state = function()
    local st = plainState(); st.items = items; st.time_total = 5000 + offset; return st
end
local uids = 500
function rock(x, y, kind)
    uids = uids + 1
    local v = movable(uids, x, y, { type = { id = kind or ENT_TYPE.ITEM_ROCK, search_flags = MASK.ITEM },
        flags = 1 << (ENT_FLAG.PICKUPABLE - 1) })
    return v
end
-- anything the engine makes, or a script: a bag says what is in it
function spawn_entity(kind, x, y, layer, vx, vy)
    edited()
    local v = rock(x, y, kind)
    v.layer, v.velocityx, v.velocityy = layer, vx, vy
    v.destroy = function(self) edited(); entities[self.uid] = nil end
    if kind == ENT_TYPE.ITEM_PICKUP_PLAYERBAG then v.flags, v.bombs, v.ropes = 0, 0, 0 end
    return v.uid
end
bagLater = 0 -- frames after a death that the engine makes the bag
local due = {}
-- in co-op who dies leaves its bombs and ropes in a bag (room SDKY: 13 and 2, and the
-- other player went from 5 and 4 to 18 and 6), and has none left itself
function leaveBag(slot, x, y, layer)
    local inv = items.player_inventory[slot]
    if inv.bombs > 0 or inv.ropes > 0 then
        local bag = entities[spawn_entity(ENT_TYPE.ITEM_PICKUP_PLAYERBAG, x, y, layer, 0, 0)]
        bag.bombs, bag.ropes = inv.bombs, inv.ropes
    end
    inv.bombs, inv.ropes = 0, 0
end
function bagsOf()
    local out = {}
    for uid, v in pairs(entities) do
        if v.type ~= nil and v.type.id == ENT_TYPE.ITEM_PICKUP_PLAYERBAG then
            out[#out + 1] = string.format("%.17g %.17g L%d b%d r%d", v.x, v.y, v.layer, v.bombs, v.ropes)
        end
    end
    table.sort(out)
    return table.concat(out, "; ")
end
local function touchBags()
    for i = #due, 1, -1 do
        if due[i].at <= offset then
            local d = table.remove(due, i)
            leaveBag(d.slot, d.x, d.y, d.layer)
        end
    end
    local uids = {}
    for uid, v in pairs(entities) do
        if v.type ~= nil and v.type.id == ENT_TYPE.ITEM_PICKUP_PLAYERBAG then uids[#uids + 1] = uid end
    end
    table.sort(uids)
    for _, uid in ipairs(uids) do
        local bag = entities[uid]
        for i = 1, 4 do
            local p = world[i]
            if p ~= nil and p.health > 0 and p.layer == bag.layer then
                local at = p:get_absolute_position()
                if math.abs(at.x - bag.x) < 0.5 and math.abs(at.y - bag.y) < 0.8 then
                    p.inventory.bombs, p.inventory.ropes = p.inventory.bombs + bag.bombs, p.inventory.ropes + bag.ropes
                    bag:destroy()
                    break
                end
            end
        end
    end
end
local more = {
    kill = function(self, corpse, by)
        assert(corpse == false and by == nil)
        if not playing then kills = kills + 1 end -- ours, not an act of the engine
        self.health, self.state = 0, CHAR_STATE.DYING
        self:drop()
        items.player_inventory[self.slot].time_of_death = 5000 + offset
        local at, was = self:get_absolute_position(), playing
        playing = true
        if bagLater > 0 then
            due[#due + 1] = { at = offset + bagLater, slot = self.slot, x = at.x, y = at.y, layer = self.layer }
        else
            leaveBag(self.slot, at.x, at.y, self.layer)
        end
        playing = was
    end,
    drop = function(self)
        local held = entities[self.holding_uid]
        if held ~= nil then held.overlay = nil; held.x, held.y = self.x, self.y end
        self.holding_uid = -1
    end,
    pick_up = function(self, what)
        assert(self.holding_uid == -1, "already holding something: weird stuff will happen")
        what.overlay, what.x, what.y = self, 0, 0
        self.holding_uid = what.uid
    end,
    is_cursed = function(self) return self.curse == true end,
    set_cursed = function(self, on, effect) edited(); self.curse = on end,
    set_layer = function(self, to) edited(); self.layer = to end,
    get_powerups = function(self)
        local out = {}
        for id in pairs(self.powers) do out[#out + 1] = id end
        return out
    end,
    give_powerup = function(self, id) edited(); self.powers[id] = true end,
    remove_powerup = function(self, id) edited(); self.powers[id] = nil end,
    poison = function() error("Overlunky's poison() changes the poison of everything in the game") end,
}
function body(uid, slot, x, y)
    local v = person(uid, x, y)
    v.slot, v.powers, v.poison_tick_timer = slot, {}, -1
    v.inventory = items.player_inventory[slot] -- the one the engine keeps for the slot
    v.type = { id = ENT_TYPE.CHAR_ANA, search_flags = MASK.PLAYER }
    for k, f in pairs(more) do v[k] = f end
    -- a write to a spelunker that is not the engine's own doing is an edit
    local plain = {}
    for k, n in pairs(v) do plain[k] = n end
    local out = setmetatable({}, { __index = plain, __newindex = function(_, k, n)
        if not playing then edits = edits + 1 end
        plain[k] = n
    end })
    entities[uid] = out
    return out
end
world = { body(10, 1, 10.5, 100.0), body(20, 2, 20.5, 100.0) }
function spawn_player(slot, x, y, layer)
    local inv = items.player_inventory[slot]
    assert(inv.health > 0 and inv.time_of_death == 0, "a ghost stays one")
    assert(inv.held_item == 0 and inv.mount_type == 0, "the floor's first kit would come back with it")
    assert(world[slot] == nil or world[slot].health <= 0, "a clone")
    spawns = spawns + 1
    uids = uids + 1
    playing = true
    local v = body(uids, slot, x, y + 0.05)
    v.layer, v.health = layer, inv.health
    world[slot] = v
    playing = false
    return uids
end
function get_entities_by(kind, mask, layer)
    local out = {}
    for uid, v in pairs(entities) do
        if v.type ~= nil and v.type.id == kind and (layer == LAYER.BOTH or v.layer == layer) then out[#out + 1] = uid end
    end
    table.sort(out)
    return out
end
function get_entities_overlapping_hitbox(kind, mask, box, layer)
    local found = {}
    for uid, t in pairs(tiles) do
        local r = box.r or 0.3
        if t.layer == layer and math.abs(t.x - (box.x or (box.left + box.right) / 2)) < 0.5 + r
            and math.abs(t.y - (box.y or (box.top + box.bottom) / 2)) < 0.5 + r then
            found[#found + 1] = uid
        end
    end
    return found
end
function get_hitbox(uid, extrude, dx, dy) -- in the level, for a rider too
    local at = entities[uid]:get_absolute_position()
    return { x = at.x + (dx or 0), y = at.y + (dy or 0), r = 0.3 + (extrude or 0) }
end
AABB = { new = function(_, l, t, r, b) return { left = l, top = t, right = r, bottom = b } end }
-- the players press the same everywhere: who is alive walks
steps = {}
heldFrames = 0
function frame()
    if preUpdateG() == true then
        heldFrames = heldFrames + 1
        return
    end
    playing = true
    local act = acts[offset - 1]
    if act then act(world) end
    for i, vx in pairs(steps) do
        local p = world[i]
        if p ~= nil and p.health > 0 and p.overlay == nil then
            p.velocityx = vx
            p.x = p.x + vx
        end
    end
    touchBags()
    playing = false
end
function state(i)
    local p = world[i]
    if p == nil or p.health <= 0 then return "dead" end
    local held = entities[p.holding_uid]
    local at = p:get_absolute_position()
    local powers = p:get_powerups()
    table.sort(powers)
    return string.format("%.17g %.17g %.17g L%d hp%d b%d r%d %s poison%d holds %s powers %s", at.x, at.y, p.velocityx,
        p.layer, p.health, p.inventory.bombs, p.inventory.ropes, tostring(p:is_cursed()), p.poison_tick_timer,
        held and held.type.id or 0, table.concat(powers, ","))
end
"""


class Room(places.Room):
    """`lag`: how many frames later than it could the simulation server plays each one.
    `trip`: how many frames a packet takes."""

    def __init__(self, tmp_path=None, takev=(2, 2, 2), lag=0, trip=0):
        was, three.CHUNK = three.CHUNK, CHUNK
        hello = relay.hello
        try:
            relay.hello = lambda t, cid, *a, **k: hello(t, cid, *a, **dict(
                k, takev=takev[{"p1": 0, "p2": 1, "sim": 2}[cid]]))
            super().__init__(tmp_path)
        finally:
            three.CHUNK, relay.hello = was, hello
        self.lag, self.trip, self.wire, self.now, self.track = lag, trip, [], 0, {1: [0], 2: [0]}
        self.lose = lambda slot, packet: False
        self.kinds = []
        for rt in self.games.values():
            rt.execute(ENGINE)
            rt.globals().Network.serverTakes = self.start.get("takev") == 1
            rt.globals().Network.inputEpoch = self.room.input_epoch

    def deliver(self, slot, packet):
        self.kinds.append((packet["d"]["k"], slot))
        if not self.lose(slot, packet):
            self.wire.append((self.now + self.trip, slot, packet))

    def held(self):
        return tuple(rt.eval("heldFrames") for rt in self.games.values())

    def play(self, upto, frames=5000):
        """Until player 1 is at `upto`. Nobody plays a frame without everyone's input for it
        (six frames ahead), and the server only what the players have played."""
        for _ in range(frames):
            at = {n: rt.eval("offset") for n, rt in self.games.items()}
            if min(at[1], at[2]) >= upto and at[5] >= upto - self.lag:
                return
            self.now += 1
            for n in (1, 2):
                self.track[n].append(at[n])
            due = [w for w in self.wire if w[0] <= self.now]
            self.wire = [w for w in self.wire if w[0] > self.now]
            for _, slot, packet in due:
                super().deliver(slot, packet)
            for n, rt in self.games.items():
                rt.execute("clock = clock + 16")
                # everyone's input for the frame has come: each is sent six frames before it
                late = self.trip + (self.lag if n == 5 else 0)
                if at[n] < upto and all(at[n] <= self.track[m][max(0, len(self.track[m]) - 1 - late)] + 6
                                        for m in (1, 2) if m != n):
                    rt.execute("frame()")
            self.carry()
        raise AssertionError(f"stuck at {at}")

    def same(self, player=None):
        """Every game at the same frame has them exactly alike."""
        at = {rt.eval("offset") for rt in self.games.values()}
        assert len(at) == 1, at
        return all(len({rt.eval(f"state({p})") for rt in self.games.values()}) == 1
                   for p in ([player] if player else (1, 2))) and (
            player is not None or len({rt.eval("bagsOf()") for rt in self.games.values()}) == 1)

    def edits(self):
        return tuple(rt.eval("edits") + rt.eval("moves") + rt.eval("kills") + rt.eval("spawns")
                     for rt in self.games.values())

    def settle(self, upto):
        """Play on, and let the server come level."""
        lag, self.lag = self.lag, 0
        self.play(upto)
        self.lag = lag

    def count(self, kind):
        return len([1 for k, _ in self.kinds if k == kind])


DIE = "w[%d]:kill(false, nil)"


def dies(room, slots, player, at=50):
    room.act(slots, at, DIE % player)


# -- dead on one game only ----------------------------------------------------------------

@pytest.mark.parametrize("lag,trip", [(0, 0), (0, 4), (12, 3), (40, 8)])
@pytest.mark.parametrize("wrong", [1, 2])
def test_a_spelunker_dead_on_one_players_game_alone_is_brought_back_there(wrong, lag, trip):
    room = Room(lag=lag, trip=trip)
    room.every("steps[1], steps[2] = 0.031, -0.017")
    dies(room, (wrong,), 2)
    room.play(130)
    room.settle(400)
    assert room.same(), [rt.eval("state(2)") for rt in room.games.values()]
    assert room.games[wrong].eval("spawns") == 1
    right = 3 - wrong
    assert room.games[right].eval("spawns + kills + edits + moves") == 0, "it was right: never touched"
    assert room.games[5].eval("spawns + kills + edits + moves") == 0
    assert "p2 brought back" in room.lines(wrong, "TAKEN")[0]
    room.quiet()


def test_the_wait_is_as_long_as_the_server_is_behind_and_only_once():
    room = Room(lag=12, trip=3)
    dies(room, (2,), 2)
    room.play(130)
    room.settle(1200)
    assert room.same() and room.count("want") >= 1
    assert 0 < room.held()[1] <= 12 + 2 * 3 + 4
    room.quiet()


def test_one_alive_on_a_single_game_alone_dies_there_with_the_right_time():
    room = Room()
    dies(room, (1, 5), 2)
    room.play(300)
    assert [rt.eval("state(2)") for rt in room.games.values()] == ["dead"] * 3
    assert room.games[2].eval("kills") == 1 and room.games[2].eval("spawns") == 0
    assert len({rt.eval("items.player_inventory[2].time_of_death") for rt in room.games.values()}) == 1
    assert room.same(1)
    room.quiet()


@pytest.mark.parametrize("lag,trip", [(0, 0), (12, 3), (40, 8)])
def test_a_server_both_players_disagree_with_takes_theirs_and_stays(lag, trip):
    room = Room(lag=lag, trip=trip)
    room.every("steps[1], steps[2] = 0.031, -0.017")
    dies(room, (5,), 1)
    room.play(500)
    room.settle(800)
    assert room.same(), [rt.eval("state(1)") for rt in room.games.values()]
    assert room.games[5].eval("spawns") == 1
    assert room.edits()[:2] == (0, 0)
    room.quiet()


def test_a_server_that_alone_has_one_alive_kills_it():
    room = Room()
    dies(room, (1, 2), 1)
    room.play(500)
    assert [rt.eval("state(1)") for rt in room.games.values()] == ["dead"] * 3
    assert room.games[5].eval("kills") == 1
    room.quiet()


def test_a_death_every_game_has_is_nobodys_business():
    room = Room(lag=20, trip=5)
    dies(room, (1, 2, 5), 2, at=119)
    room.play(700)
    room.settle(900)
    assert room.count("want") == room.count("take") == 0 and room.held() == (0, 0, 0)
    room.quiet()


def test_it_dies_everywhere_while_the_answer_is_on_its_way():
    """The record is of the very frame it is taken on, so nothing old can bring it back."""
    room = Room(lag=12, trip=4)
    dies(room, (2,), 2)
    for n in (1, 5):
        room.act((n,), 131, DIE % 2)
    room.play(300)
    room.settle(600)
    assert [rt.eval("state(2)") for rt in room.games.values()] == ["dead"] * 3
    assert room.games[2].eval("spawns") == 0
    room.quiet()


def test_what_it_had_comes_back_with_it_and_not_what_the_floor_began_with():
    room = Room()
    room.every("""playing = true
        world[2].health, world[2].curse, world[2].poison_tick_timer = 2, true, 300
        world[2].powers = { [ENT_TYPE.ITEM_POWERUP_PASTE] = true }
        world[2].inventory.bombs, world[2].inventory.ropes = 7, 1; world[2].layer = 1
        playing = false""")
    dies(room, (1,), 2)
    room.play(400)
    assert room.same()
    assert "hp2 b7 r1 true poison300" in room.games[1].eval("state(2)") and "powers 540" in room.games[1].eval("state(2)")
    room.quiet()


def test_the_body_left_on_that_game_is_out_of_the_way():
    room = Room()
    room.every("corpse = world[2]", slots=(1,))
    dies(room, (1,), 2)
    room.play(400)
    game = room.games[1]
    assert game.eval("world[2].uid ~= corpse.uid and world[2].flags") == 0
    for flag in ("INVISIBLE", "PASSES_THROUGH_EVERYTHING", "NO_GRAVITY"):
        assert game.eval(f"test_flag(corpse.flags, ENT_FLAG.{flag})") is True


def test_a_wall_only_that_game_has_where_it_stands():
    room = Room()
    room.every("tile(900, 20.5, 100.0)", slots=(1,))
    dies(room, (1,), 2)
    room.play(200)
    assert room.games[1].eval("world[2].x") == 10.5, "beside the one still standing there"
    assert room.games[1].eval("world[2].health") == 4


# -- what the dead leave behind (dev122) --------------------------------------------------
#
# Room GJYD, dev121: player 1 was dead on the server alone, and 11 frames later it was back,
# with 4 bombs and 4 ropes where every other game had 2 and 2. Its own bag lay under it.

@pytest.mark.parametrize("wrong", [1, 2, 5])
def test_the_one_brought_back_does_not_find_its_own_bag(wrong):
    room = Room(lag=6, trip=2)
    room.every("world[2].inventory.bombs, world[2].inventory.ropes = 2, 3")
    dies(room, (wrong,), 2, at=110)
    room.play(180)  # long before the next check
    assert room.games[wrong].eval("spawns") == 1
    assert [rt.eval("world[2].inventory.bombs, world[2].inventory.ropes") for rt in room.games.values()] == [(2, 3)] * 3
    assert [rt.eval("bagsOf()") for rt in room.games.values()] == [""] * 3
    assert "a bag of 2 bombs and 3 ropes at 20.50,100.00 is gone" in room.lines(wrong, "TAKEN")[0]
    room.settle(500)
    assert room.same() and room.count("want") >= 1 and room.count("sup") == 0
    assert len(room.lines(wrong, "TAKEN")) == 1, "and nobody waits a second time"
    assert not room.lines(5, "SUPPLIES")
    room.quiet()


@pytest.mark.parametrize("wrong", [1, 5])
def test_nor_does_anybody_else(wrong):
    room = Room()
    room.every("playing = true; world[1].x = 19.7; playing = false")
    dies(room, (wrong,), 2, at=110)
    room.act((1, 2, 5), 140, "w[1].x = 20.5")
    room.play(200)
    assert room.same() and "b4 r4" in room.games[wrong].eval("state(1)")
    room.quiet()


def test_who_had_picked_it_up_already_has_no_more_than_elsewhere():
    room = Room()
    room.every("playing = true; world[1].x = 20.3; playing = false")
    dies(room, (2,), 2, at=60)
    room.play(118)
    assert room.games[2].eval("world[1].inventory.bombs") == 8
    room.play(180)
    assert room.same() and room.games[2].eval("world[1].inventory.bombs") == 4
    room.quiet()


def test_one_that_dies_there_too_leaves_what_it_left_elsewhere():
    room = Room()
    room.every("world[2].inventory.bombs = 7")
    room.act((2,), 40, "w[2].inventory.bombs = 9; w[2].x = 22")
    dies(room, (1, 5), 2, at=110)
    room.play(180)
    assert room.games[2].eval("bagsOf()") == "20.5 100 L0 b7 r4" and room.same()
    assert room.games[2].eval("kills") == 1
    room.settle(400)
    assert room.same()
    room.quiet()


def test_a_bag_somebody_has_picked_up_there_is_not_made():
    room = Room()
    room.every("playing = true; world[1].x = 20.2; playing = false", slots=(1, 5))
    room.every("playing = true; world[1].x = 20.2; playing = false", slots=(2,))
    dies(room, (1, 5), 2, at=110)
    room.play(180)
    assert room.same() and room.games[2].eval("bagsOf()") == ""
    assert room.games[2].eval("world[1].inventory.bombs") == 8
    room.quiet()


def test_a_bag_every_game_has_stays():
    room = Room()
    room.every("leaveBag(1, 5, 100, 0); leaveBag(1, 40, 90, 1); world[1].inventory.bombs = 4; world[1].inventory.ropes = 4; edits = 0")
    dies(room, (2,), 2, at=110)
    room.play(180)
    assert room.same() and room.games[2].eval("bagsOf()") == "5 100 L0 b4 r4"
    assert room.edits()[0] == room.edits()[2] == 0
    room.quiet()


@pytest.mark.parametrize("wrong", [2, 5])
def test_a_bag_the_engine_makes_only_after_that_is_seen(wrong):
    room = Room(lag=4, trip=2)
    room.every("bagLater = 30; steps[2] = 0.1")
    dies(room, (wrong,), 2, at=115)
    room.play(210)
    room.settle(220)
    assert room.same(), [rt.eval("state(2)") for rt in room.games.values()]
    assert len(room.lines(wrong, "TAKEN")) == 2
    room.settle(500)
    assert room.same() and len(room.lines(wrong, "TAKEN")) == 2
    room.quiet()


def test_a_look_afterwards_is_no_try_and_does_not_lead_to_another():
    room = Room()
    room.every("""local plain = spawn_player
        function spawn_player(...)
            local uid = plain(...)
            due2 = offset + 10
            return uid
        end
        local settle = module.settleTakes
        function module.settleTakes(replaying)
            if due2 and offset >= due2 and offset % 10 == 0 then world[2].inventory.bombs = world[2].inventory.bombs + 1 end
            settle(replaying)
        end""", slots=(2,))
    dies(room, (2,), 2, at=110)
    room.play(230)
    assert len(room.lines(2, "TAKEN")) == 2 and "p2 has more after that" in room.lines(2, "TAKEN")[1]
    assert room.games[5].eval("module.take.tries[2].life") == 1


@pytest.mark.parametrize("wrong", [2, 5])
def test_a_bag_the_other_game_makes_only_after_that_comes_too(wrong):
    room = Room(lag=4, trip=2)
    room.every("bagLater = 30; steps[2] = 0.1")
    room.act((wrong,), 40, "w[2].inventory.bombs = 9")
    dies(room, tuple(n for n in (1, 2, 5) if n != wrong), 2, at=118)
    room.play(210)
    room.settle(220)
    assert room.same() and "b4 r4" in room.games[wrong].eval("bagsOf()")
    assert len(room.lines(wrong, "TAKEN")) == 2
    assert "what the dead one left" in room.lines(wrong, "TAKEN")[1]
    room.settle(500)
    assert room.same() and len(room.lines(wrong, "TAKEN")) == 2
    room.quiet()


def after(rt, code="", at=100):
    """What the game asks for in the frames after a life was changed at `at`."""
    rt.execute(f"offset = {at}; out = {{}}; st = take.state(); st.after = take.seen(1); st.after.at = {at}; {code}")
    said = []
    for f in range(at + 1, at + 200):
        rt.execute(f"offset = {f}; take.lookAfter(st)")
        if rt.eval("st.now ~= nil"):
            said.append((f, rt.eval("st.now.why"), rt.eval("st.now.after")))
            rt.execute("st.now = nil")
    return said


def test_the_look_afterwards_one_by_one():
    fresh = lambda: Room().games[5]
    assert after(fresh()) == []
    assert after(fresh(), "leaveBag(1, 50, 90, 0)") == [(110, "a bag came after that", True)]
    assert after(fresh(), "world[1].inventory.bombs = 9") == [(110, "p1 has more after that", True)]
    assert after(fresh(), "world[1].inventory.ropes = 2") == [], "thrown"
    assert after(fresh(), "st.after.died = true") == [(140, "what the dead one left", True)]
    assert after(fresh(), "st.after.has[1].uid = 99; world[1].inventory.bombs = 9") == [], "another body"
    assert after(fresh(), "goneSlots[1] = { seq = 3, upto = 20 }; world[1].inventory.bombs = 9") == []
    rt = fresh()
    assert after(rt) == [] and rt.eval("st.after") is None, "and not for ever"
    rt = fresh()
    rt.execute("st = take.state(); st.after = take.seen(1); st.after.at = 100; offset = 110; mine = {}; st.now = mine")
    rt.execute("leaveBag(1, 50, 90, 0); take.lookAfter(st)")
    assert rt.eval("st.now == mine and st.after ~= nil") is True, "one thing at a time"


def test_only_a_changed_life_is_looked_after_and_only_once():
    rt, want = asking(Room(), 2)
    say(rt, 5, "Have", n=1, to=2, late=1)
    rt.execute("module.take.now.after = true")
    say(rt, 5, "Have", n=2, to=2, late=1)
    assert rt.eval("module.take.now.after") is True, "another frame, the same question"

    def taken(first, row, looked=None):
        rt, want = asking(Room(), 2)
        rt.execute(f"module.take.now.after = {lua(looked)}; module.take.after = {{ old = true, at = 0 }}; {first}")
        say(rt, 5, "Have", n=1, to=2, f=want["f"], p={"1": row})
        rt.execute(f"offset = {want['f']}; module.settleTakes(false)")
        return rt.eval("module.take.after ~= nil and tostring(module.take.after.died or 'no')")
    dead = "playing = true; world[1].health = 0; playing = false"
    assert taken(dead, ROW) == "no" and taken("", [0, 5100]) == "true"
    assert taken("", changed(12, 1)) is False, "a curse is no life, and what was before is over"
    assert taken(dead, ROW, True) is False


def test_the_bags_come_with_the_spelunkers_in_a_replay_too():
    rt, want = asking(Room(), 2)
    say(rt, 5, "Have", n=1, to=2, f=want["f"], p={"1": ROW}, b=[BAG[:1] + ["44"] + BAG[2:]])
    rt.execute(f"offset = {want['f']}; module.settleTakes(false)")
    assert rt.eval("bagsOf()") == "44 100 L0 b4 r4"
    rt.execute("for uid, v in pairs(entities) do if v.bombs then entities[uid] = nil end end; module.settleTakes(true)")
    assert rt.eval("bagsOf()") == "44 100 L0 b4 r4"


def test_a_look_afterwards_leaves_who_has_left_alone():
    room = Room()
    dies(room, (5,), 2, at=110)
    room.play(135)
    room.games[5].execute("assert(module.take.after.from == 1); goneSlots[1] = { seq = 3, upto = 20 }; module.take.after.bags = {}")
    room.games[5].execute("leaveBag(1, 5, 100, 0); offset = module.take.after.at + 10; module.settleTakes(false)")
    assert room.games[5].eval("module.take.now") is None and room.games[5].eval("module.take.after") is None


def test_bags_are_told_apart_by_what_is_in_them_and_where_they_lie():
    rt = Room().games[2]
    rt.execute("""function bagAt(x, y, l, b, r)
            local v = entities[spawn_entity(ENT_TYPE.ITEM_PICKUP_PLAYERBAG, x, y, l, 0, 0)]; v.bombs, v.ropes = b, r
        end
        bagAt(5, 100, 0, 2, 2); bagAt(5.5, 100, 0, 2, 2); bagAt(9, 100, 0, 3, 1); bagAt(9, 100, 1, 2, 2); bagAt(30, 100, 0, 2, 2)""")
    rt.execute("""did, whyNot = {}, {}
        take.putBags({ { 0, "5.4", "100", "0", "0", 2, 2 }, { 0, "9", "100", "0", "0", 1, 3 }, { 0, "9", "100", "0", "0", 2, 2 },
            { 0, "33", "100", "0.1", "-0.2", 2, 2 } }, did, whyNot)""")
    assert rt.eval("bagsOf()") == "33 100 L0 b2 r2; 5.5 100 L0 b2 r2; 9 100 L0 b1 r3; 9 100 L0 b2 r2"
    assert rt.eval("#did") == 7 and rt.eval("#whyNot") == 0
    rt.execute("for _, v in pairs(entities) do if v.x == 33 then moving = v.velocityx .. ' ' .. v.velocityy end end")
    assert rt.eval("moving") == "0.1 -0.2"


@pytest.mark.parametrize("b,r", [(5, 4), (4, 5)])
def test_a_bag_with_something_else_in_it_is_another_one(b, r):
    rt = Room().games[2]
    rt.execute(f"leaveBag(1, 5, 100, 0); did, whyNot = {{}}, {{}}; take.putBags({{ {{ 0, '5', '100', '0', '0', {b}, {r} }} }}, did, whyNot)")
    assert rt.eval("bagsOf()") == f"5 100 L0 b{b} r{r}"


def test_a_mod_that_makes_something_else_of_it_is_said():
    rt = Room().games[2]
    rt.execute("""local plain = spawn_entity
        function spawn_entity(kind, ...) return plain(ENT_TYPE.ITEM_ROCK, ...) end
        did, whyNot = {}, {}; take.putBags({ { 0, "5", "100", "0", "0", 2, 2 } }, did, whyNot)""")
    assert rt.eval("whyNot[1]") == "a bag of 2 bombs and 2 ropes at 5.00,100.00 could not be made" and rt.eval("#did") == 0


@pytest.mark.parametrize("odd", ["b.bombs = -126", "b.ropes = -1", "b.x = 0 / 0", "b.y = 1 / 0", "b.overlay = world[1]"])
def test_a_bag_that_cannot_be_said_keeps_nobody_dead(odd):
    room = Room()
    room.every("leaveBag(1, 40, 90, 0); for _, v in pairs(entities) do if v.bombs then b = v end end; " + odd
               + "; world[1].inventory.bombs, world[1].inventory.ropes = 4, 4")
    dies(room, (2,), 2, at=110)
    room.play(180)
    assert room.same(1) and room.same(2) and room.games[2].eval("entities[b.uid] == b") is True
    assert room.games[2].eval("#take.bags()") == 0
    room.quiet()


def test_more_bags_than_can_be_said_are_left():
    rt = Room().games[2]
    rt.execute("""for i = 1, 9 do leaveBag(1, i, 100, 0); items.player_inventory[1].bombs = 1 end
        before = bagsOf(); did, whyNot = {}, {}; take.putBags({}, did, whyNot)""")
    assert rt.eval("bagsOf() == before") is True and rt.eval("#take.bags()") == 8
    rt = Room().games[2]
    rt.execute(f"leaveBag(1, 5, 100, 0); did, whyNot = {{}}, {{}}; take.putBags({lua([[0, '9', '9', '0', '0', 1, 1]] * 8)}, did, whyNot)")
    assert rt.eval("bagsOf()") == "5 100 L0 b4 r4" and rt.eval("#did") == 0


BAG = [0, "20.5", "100", "0", "0", 4, 4]


@pytest.mark.parametrize("b,good", [
    (None, True), ([BAG], True), ([BAG] * 8, True), ([BAG] * 9, False), ("x", False), ([1], False), ([BAG[:6]], False),
    ([BAG + [1]], False), ([[2] + BAG[1:]], False), ([BAG[:1] + ["nan"] + BAG[2:]], False), ([BAG[:4] + ["x"] + BAG[5:]], False),
    ([BAG[:5] + [-1, 4]], False), ([BAG[:5] + [4, 1.5]], False), ([BAG[:5] + ["4", 4]], False)])
def test_what_a_bag_must_look_like(b, good):
    assert Room().games[2].eval(f"take.validBags({lua(b)})") is good
    rt, want = asking(Room(), 2)
    say(rt, 5, "Have", n=1, to=2, f=want["f"], p={"1": ROW}, b=b)
    assert (rt.eval("module.take.now.got") is not None) is good


# -- everyone dead on one game only -------------------------------------------------------

def test_a_game_on_which_everyone_died_asks_at_once_and_does_not_wait_for_a_check():
    room = Room(lag=12, trip=3)
    dies(room, (1, 2, 5), 1, at=30)
    dies(room, (2,), 2, at=125)  # the next check is at 240, and its game is over by 275
    room.play(200)
    assert room.games[2].eval("spawns") == 1
    room.settle(400)
    assert room.same()
    room.quiet()


def test_the_server_too():
    room = Room(lag=12, trip=3)
    dies(room, (1, 2, 5), 1, at=30)
    dies(room, (5,), 2, at=125)
    room.play(230)
    assert room.games[5].eval("spawns") == 1
    room.settle(400)
    assert room.same() and room.edits()[:2] == (0, 0)
    room.quiet()


def test_a_real_wipe_holds_nobody_up():
    room = Room(lag=20, trip=5)
    dies(room, (1, 2, 5), 1, at=30)
    dies(room, (1, 2, 5), 2, at=125)
    room.play(400)
    assert room.held() == (0, 0, 0) and all(rt.eval("spawns") == 0 for rt in room.games.values())
    room.quiet()


def test_a_wipe_both_players_have_is_not_undone_by_a_server_that_missed_it():
    room = Room(lag=5, trip=2)
    dies(room, (1, 2, 5), 1, at=30)
    dies(room, (1, 2), 2, at=125)
    room.play(400)
    assert room.games[1].eval("spawns") == room.games[2].eval("spawns") == 0
    assert room.games[5].eval("state(2)") == "dead"


# -- the rest of a spelunker --------------------------------------------------------------

SET = "w[1].%s"


@pytest.mark.parametrize("change", [
    "w[1]:set_cursed(true)", "w[1].poison_tick_timer = 200", "w[1]:give_powerup(541)",
    "w[1]:pick_up(rock(10, 100))",
], ids=["curse", "poison", "powerup", "held"])
@pytest.mark.parametrize("wrong", [2, 5])
def test_a_condition_one_game_alone_has_goes(change, wrong):
    room = Room(lag=8, trip=2)
    room.act((wrong,), 50, change)
    room.play(239)
    assert room.count("want") == 0, "one check is not enough"
    room.settle(700)
    assert room.same(), [rt.eval("state(1)") for rt in room.games.values()]
    others = [n for n in (1, 2, 5) if n != wrong]
    assert all(room.games[n].eval("edits + moves + kills + spawns") == 0 for n in others)
    assert room.lines(wrong, "TAKEN")
    room.quiet()


@pytest.mark.parametrize("change", [
    "w[1]:set_cursed(true)", "w[1].poison_tick_timer = 200", "w[1]:give_powerup(541)",
], ids=["curse", "poison", "powerup"])
def test_a_condition_one_game_alone_missed_comes(change):
    room = Room()
    room.act((1, 5), 50, change)
    room.play(400)
    assert room.same()
    room.quiet()


def test_what_it_holds_elsewhere_is_put_in_its_hands_if_it_lies_about():
    room = Room()
    room.every("playing = true; far = rock(3, 90); near = rock(14, 100); other = rock(10, 100, 421); playing = false")
    room.act((1, 5), 50, "w[1]:pick_up(near)")
    room.play(400)
    assert room.same()
    assert room.games[2].eval("world[1].holding_uid == near.uid") is True
    room.quiet()


def test_what_it_should_hold_is_nowhere_and_it_is_said_three_times_at_most():
    room = Room()
    room.act((1, 5), 50, "w[1]:pick_up(rock(10, 100))")
    room.play(3000)
    assert room.games[2].eval("world[1].holding_uid") == -1
    assert room.games[2].eval("edits + moves + kills + spawns") == 0
    assert len(room.lines(2, "holds ITEM_ROCK there, and there is none to pick up here")) == 3
    assert room.count("take") == 3
    room.quiet()


def test_another_player_is_nothing_to_pick_up():
    room = Room()
    room.act((1, 5), 50, "w[1].holding_uid = w[2].uid")
    room.play(1000)
    assert room.games[2].eval("world[1].holding_uid") == -1
    assert room.games[2].eval("edits + moves + kills + spawns") == 0


# -- where it stands, when a distance is not enough ---------------------------------------

@pytest.mark.parametrize("wrong", [2, 5])
def test_one_that_never_moves_alike_is_put_right_exactly(wrong):
    """Dev119 waited for a check at which both games moved it alike, and the server left."""
    room = Room(lag=6, trip=2)
    room.act((wrong,), 50, "w[1].x = w[1].x - 2.25; w[1].state = 9")
    for f in range(60, 241):
        room.act((wrong,), f, "w[1].velocityx = 0.2")
    room.settle(1100)
    assert room.same(1) and room.lines(wrong, "TAKEN")
    others = [n for n in (1, 2, 5) if n != wrong]
    assert all(room.games[n].eval("edits + moves + kills + spawns") == 0 for n in others)
    room.quiet()


def test_one_on_the_wrong_layer_changes_over():
    room = Room()
    room.act((2,), 50, "w[1].layer = 1")
    room.play(600)
    assert room.same(1)
    room.quiet()


def test_one_that_rides_something_else_is_left_and_said():
    room = Room()
    room.act((2,), 50, """local m = movable(77, 8, 100, { type = { id = 890, search_flags = MASK.MOUNT } })
        w[1].overlay, w[1].x, w[1].y = m, 0, 0.2""")
    room.play(2000)
    assert room.count("take") == 3
    assert "p1 rides MOUNT_TURKEY here and nothing there" in room.lines(2, "nothing taken")[0]


# -- the wire -----------------------------------------------------------------------------

@pytest.mark.parametrize("kind", ["want", "have"])
def test_a_lost_message_is_asked_again(kind):
    room = Room(lag=6, trip=2)
    lost = []

    def lose(slot, packet):
        if packet["d"]["k"] == kind and len(lost) < 3:
            lost.append(slot)
            return True
        return False
    room.lose = lose
    dies(room, (2,), 2)
    room.play(300)
    room.settle(600)
    assert len(lost) == 3 and room.same()
    room.quiet()


def test_no_answer_costs_two_and_a_half_seconds_and_not_the_run():
    room = Room()
    room.lose = lambda slot, packet: packet["d"]["k"] == "have"
    dies(room, (2,), 2)
    room.play(700)
    assert room.games[2].eval("spawns") == 0
    assert 140 <= room.held()[1] <= 3 * 160
    assert room.lines(2, "no answer")


def test_a_server_that_goes_while_it_is_asked():
    room = Room(lag=30, trip=4)
    dies(room, (2,), 2)
    room.lose = lambda slot, packet: packet["d"]["k"] == "have"
    room.play(134)
    for _ in range(300):
        if room.games[2].eval("heldFrames") > 0:
            break
        room.play(room.games[1].eval("offset") + 1)
    before = room.held()[1]
    for n in (1, 2):
        room.games[n].execute("host = 1")
    room.play(room.games[1].eval("offset") + 30)
    assert room.held()[1] <= before + 10
    room.quiet()


def test_answers_of_another_run_screen_or_frame_are_no_answers():
    room = Room()
    dies(room, (2,), 2)
    room.lose = lambda slot, packet: packet["d"]["k"] == "have"
    room.play(120)
    kept = []

    def lose(slot, packet):
        if packet["d"]["k"] == "have":
            kept.append(packet)
            return True
        return False
    room.lose = lose
    for _ in range(40):
        if kept:
            break
        room.now += 1
        for rt in room.games.values():
            rt.execute("clock = clock + 16; if preUpdateG() ~= true then end")
        room.carry()
        due, room.wire = room.wire, []
        for _, slot, packet in due:
            places.Room.deliver(room, slot, packet)
    game = room.games[2]
    good = kept[0]
    for change in ({"s": 4}, {"f": good["d"]["f"] + 1}, {"r": 78}, {"to": 1}, {"p": {"2": [4]}},
                   {"p": {"2": [4, 0, "nan", "1", "0", "0"] + [0] * 12}}, {"p": None}):
        places.Room.deliver(room, 2, dict(good, d=dict(good["d"], **change)))
        assert game.eval("module.take.now.got") is None, change
    places.Room.deliver(room, 2, dict(good, slot=1))
    assert game.eval("module.take.now.got") is None, "only the one that was asked"
    places.Room.deliver(room, 2, good)
    assert game.eval("module.take.now.got ~= nil") is True


def test_the_relay_carries_it_between_the_two_it_concerns():
    room = Room()
    dies(room, (2,), 2)
    room.play(400)
    assert {slot for k, slot in room.kinds if k in ("take", "have")} == {2}
    assert {slot for k, slot in room.kinds if k == "want"} == {5}


@pytest.mark.parametrize("cid,d", [
    ("p1", {"k": "take", "f": 120, "to": [2]}),
    ("p1", {"k": "want", "n": 1, "to": 2}),
    ("p1", {"k": "want"}),
    ("p1", {"k": "have", "n": 1, "to": 2, "p": {"1": [0, 0]}}),
    ("sim", {"k": "out", "f": 120}),
    ("sim", {"k": "take", "f": 120, "to": []}),
    ("sim", {"k": "take", "f": 120, "to": [5]}),
    ("sim", {"k": "take", "f": 120, "to": 2}),
    ("sim", {"k": "take", "to": [2]}),
    ("sim", {"k": "want", "n": 1, "to": 5}),
    ("sim", {"k": "want", "n": 1, "to": 4}),
    ("sim", {"k": "want", "n": 1, "to": 1, "f": 120}),
    ("sim", {"k": "want", "n": 1, "to": 1, "s": True}),
    ("sim", {"k": "want", "n": 0, "to": 1}),
    ("sim", {"k": "have", "n": 1, "f": 120, "p": {"1": [0, 0]}}),
    ("sim", {"k": "have", "n": 1, "to": 2, "p": {"5": [0, 0]}}),
    ("sim", {"k": "have", "n": 1, "to": 2, "p": {"1": [{}, 0]}}),
    ("sim", {"k": "have", "n": 1, "to": 2, "p": {"1": ["x" * 40, 0]}}),
    ("sim", {"k": "have", "n": 1, "to": 2, "p": {"1": [0] * 80}}),
    ("sim", {"k": "have", "n": 1, "to": 2, "p": {"1": [0, 0]}, "extra": 1}),
    ("sim", {"k": "have", "n": 1, "to": 2, "p": {"1": [0, 0]}, "r": {}}),
    ("sim", {"k": "have", "n": 1, "to": 2, "b": [[0, "1", "2", "0", "0", 4, 4]]}),
    ("sim", {"k": "have", "n": 1, "to": 2, "p": {"1": [0, 0]}, "b": []}),
    ("sim", {"k": "have", "n": 1, "to": 2, "p": {"1": [0, 0]}, "b": [[0, "1", "2", "0", "0", 4]]}),
    ("sim", {"k": "have", "n": 1, "to": 2, "p": {"1": [0, 0]}, "b": [[0, "1", "2", "0", "0", 4, 256]]}),
    ("sim", {"k": "have", "n": 1, "to": 2, "p": {"1": [0, 0]}, "b": [[0, "1" * 33, "2", "0", "0", 4, 4]]}),
    ("sim", {"k": "have", "n": 1, "to": 2, "p": {"1": [0, 0]}, "b": [[0, [], "2", "0", "0", 4, 4]]}),
    ("sim", {"k": "have", "n": 1, "to": 2, "p": {"1": [0, 0]}, "b": [[0, "1", "2", "0", "0", 4, 4]] * 9}),
    ("sim", {"k": "want", "n": 1, "to": 1, "b": [[0, "1", "2", "0", "0", 4, 4]]}),
])
def test_the_relay_drops_what_does_not_belong(cid, d):
    assert relayed(Room(), cid, d) == []


@pytest.mark.parametrize("cid,d,to", [
    ("sim", {"k": "take", "f": 120, "to": [2, 1, 1]}, [1, 2]),
    ("sim", {"k": "want", "n": 1, "to": 1}, [1]),
    ("sim", {"k": "have", "n": 1, "f": 120, "to": 2, "p": {"1": [0, 0], "2": [4, 0, "1.5", "2", "0", "0", 7]}}, [2]),
    ("sim", {"k": "have", "n": 1, "to": 2, "late": 1}, [2]),
    ("p1", {"k": "want", "n": 1, "f": 120}, [5]),
    ("p1", {"k": "have", "n": 1, "f": 120, "p": {"1": [0, 0]}}, [5]),
    ("p1", {"k": "have", "n": 1, "f": 120}, [5]),
    ("p1", {"k": "have", "n": 1, "f": 120, "p": {"1": [0, 0]}, "b": [[1, "1.5", -2, "0", "0", 255, 0]] * 8}, [5]),
    ("p1", {"k": "have", "n": 1, "gone": 1}, [5]),
    ("p2", {"k": "out", "f": 120}, [5]),
])
def test_and_carries_what_does_to_those_it_concerns(cid, d, to):
    room = Room()
    assert relayed(room, cid, d) == to
    room.room.server_takes = False
    assert relayed(room, cid, d) == []


def test_not_from_a_server_that_does_not_host_nor_to_one():
    room = Room()
    room.room.sim_in_run = False
    assert relayed(room, "sim", {"k": "want", "n": 1, "to": 1}) == []
    assert relayed(room, "p1", {"k": "want", "n": 1, "f": 120}) == []


def relayed(room, cid, d):
    room.relay.sent.clear()
    relay.send_from(room.relay, room.room, cid, {"t": "world", "d": dict({"s": 3, "r": 77}, **d),
                                                 "epoch": room.room.input_epoch})
    return [c.slot for c in sorted(room.room.clients.values(), key=lambda c: c.slot)
            for p in room.relay.to(c) if p.get("t") == "world"]


def test_one_old_game_keeps_the_room_as_it_was():
    for old in range(3):
        room = Room(takev=tuple({True: None, False: 2}[i == old] for i in range(3)))
        assert "takev" not in room.start and room.start.get("healthv") == 1
        dies(room, (2,), 2)
        room.play(700)
        assert room.count("take") == room.count("want") == 0
        assert room.games[2].eval("spawns + kills") == 0


# -- a room that is fine ------------------------------------------------------------------

def test_a_room_in_agreement_asks_nothing_and_writes_nothing():
    room = Room(lag=15, trip=4)
    room.every("steps[1], steps[2] = 0.02, -0.01")
    room.act((1, 2, 5), 100, "w[1]:set_cursed(true); w[1]:pick_up(rock(10, 100)); w[2]:give_powerup(541); edits = 0")
    room.act((1, 2, 5), 300, "w[1]:drop(); w[2].poison_tick_timer = 100")
    room.play(1500)
    room.settle(1600)
    assert room.same() and room.held() == (0, 0, 0) and room.edits() == (0, 0, 0)
    assert room.count("take") == room.count("want") == 0
    room.quiet()


def test_what_is_wrong_in_two_games_at_once():
    room = Room(lag=5, trip=2)
    dies(room, (1,), 1)
    dies(room, (2,), 2)
    room.play(300)
    room.settle(700)
    assert room.same()
    assert (room.games[1].eval("spawns"), room.games[2].eval("spawns"), room.games[5].eval("spawns")) == (1, 1, 0)
    room.quiet()


def test_it_can_happen_again_on_the_same_floor():
    room = Room(lag=5, trip=2)
    for at in (50, 650, 1250, 1850, 2450):
        dies(room, (2,), 2, at=at)
    room.play(2900)
    room.settle(3000)
    assert room.same() and room.games[2].eval("spawns") == 5
    room.quiet()


# -- one player and the server ------------------------------------------------------------

def alone(room):
    room.every("goneSlots[2] = { seq = 3, upto = 20 }")


def test_a_player_alone_who_died_nowhere_else_is_brought_back():
    room = Room(lag=10, trip=3)
    alone(room)
    dies(room, (1,), 1)
    room.play(110)  # everyone in the run is dead on its game: no waiting for the check
    assert room.games[1].eval("spawns") == 1
    room.settle(400)
    assert room.same(1)
    room.quiet()


def test_a_player_alone_who_died_on_the_server_only_is_brought_back_there():
    room = Room(lag=10, trip=3)
    alone(room)
    dies(room, (5,), 1)
    room.play(300)
    room.settle(400)
    assert room.same(1) and room.games[5].eval("spawns") == 1 and room.edits()[0] == 0
    room.quiet()


def test_who_has_left_neither_votes_nor_is_brought_back():
    room = Room()
    alone(room)
    dies(room, (1, 5), 2, at=60)
    room.play(700)
    assert room.count("take") == room.count("want") == 0
    assert all(rt.eval("spawns") == 0 for rt in room.games.values())


# -- the floor, the run and the host change -----------------------------------------------

@pytest.mark.parametrize("change", ["seq = 4; inputBuf[1][4], inputBuf[2][4] = inputBuf[1][3], inputBuf[2][3]",
                                    "Network.inputEpoch = 99", "Network.serverTakes = false"])
def test_nothing_is_held_for_a_floor_or_a_run_that_is_over(change):
    room = Room(lag=30, trip=4)
    dies(room, (2,), 2)
    while room.games[2].eval("module.take ~= nil and module.take.now ~= nil") is not True:
        room.play(room.games[1].eval("offset") + 1)
    room.games[2].execute(change + "; coopSlots = { [2] = 2 }")
    for _ in range(40):
        room.games[2].execute("frame()")
    assert room.games[2].eval("heldFrames") == 0 and room.games[2].eval("spawns") == 0


def test_a_player_that_left_the_floor_says_so_and_the_server_goes_on():
    room = Room(lag=30, trip=2)
    dies(room, (5,), 1)
    while room.games[5].eval("module.take ~= nil and module.take.now ~= nil") is not True:
        room.play(room.games[1].eval("offset") + 1)
    room.games[1].execute("seq = 4; out = {}")
    server = room.games[5]
    want = json.loads(server.eval("out[#out]") or "null") or {"k": "want", "s": 3, "n": 1, "to": 1, "r": 77}
    places.Room.deliver(room, 1, {"slot": 5, "d": want})
    said = json.loads(room.games[1].eval("out[1]"))
    assert said["k"] == "have" and said["gone"] == 1 and said["s"] == 3
    places.Room.deliver(room, 5, {"slot": 1, "d": said})
    assert server.eval("module.take.now") is None and room.lines(5, "they have left this floor")
    assert server.eval("steppedOut") is None


def test_a_floor_that_came_out_differently_takes_nobody():
    room = Room()
    room.every("floorMismatchSeq = 3", slots=(2,))
    dies(room, (2,), 2)
    room.play(300)
    assert room.games[2].eval("spawns") == 0 and room.lines(2, "generated differently")


@pytest.mark.parametrize("state", ["ENTERING", "LOADING", "EXITING"])
def test_one_on_its_way_out_is_left_alone(state):
    room = Room()
    room.every(f"playing = true; world[1].state = CHAR_STATE.{state}; playing = false")
    room.act((2,), 50, "w[1]:set_cursed(true)")
    room.play(260)
    assert room.games[2].eval("world[1].curse") is True
    assert "p1 is on its way out" in room.lines(2, "nothing taken")[0]


# -- when it cannot be done ---------------------------------------------------------------

def test_one_the_engine_does_not_bring_back_is_asked_for_three_times():
    room = Room()
    room.every("spawn_player = function() return -1 end", slots=(2,))
    dies(room, (2,), 2)
    room.play(2000)
    assert room.count("take") == 3
    assert len(room.lines(2, "p2 could not be brought back")) == 3
    assert room.lines(5, "CORRECTION sent"), "and then what was done before"


def test_a_part_the_engine_refuses_does_not_keep_the_others():
    room = Room()
    room.games[2].execute("local v = world[1]; playing = true; v.set_cursed = function() error('no') end; playing = false")
    room.act((1, 5), 50, "w[1].curse = true; w[1].poison_tick_timer = 90")
    room.play(300)
    assert room.games[2].eval("world[1].poison_tick_timer") == 90
    assert "poison -1 -> 90 | not: p1 part 2 failed" in room.lines(2, "TAKEN")[0]


def test_a_server_that_cannot_be_put_right_still_leaves_the_run():
    room = Room()
    room.act((5,), 50, """local m = movable(77, 8, 100, { type = { id = 890, search_flags = MASK.MOUNT } })
        w[1].overlay, w[1].x, w[1].y = m, 0, 0.2""")
    room.play(700)
    assert room.games[5].eval("steppedOut") is None
    room.play(1000)
    assert room.games[5].eval("steppedOut") == "its spelunkers moved differently from every player's"
    assert room.count("want") <= 3 * 3 and room.edits()[:2] == (0, 0)


def test_the_floor_is_restarted_only_after_taking_did_not_help():
    room = Room()
    room.every("Network.config.autoFloorResync = true; EventSync.requestFloorRegen = function(s, f) regen = f end",
               slots=(1, 2))
    room.act((2,), 50, """local m = movable(77, 8, 100, { type = { id = 890, search_flags = MASK.MOUNT } })
        w[1].overlay, w[1].x, w[1].y = m, 0, 0.2""")
    room.play(590)
    assert room.count("take") == 3 and room.games[2].eval("regen") is None
    room.play(1000)
    assert room.games[2].eval("regen") == 600


def test_the_alarm_waits_one_check_more_and_then_goes_off():
    room = Room()
    room.lose = lambda slot, packet: packet["d"]["k"] in ("take", "fix")
    dies(room, (2,), 2)
    room.play(370)
    assert room.games[2].eval("desyncReported") is False
    room.play(490)
    assert room.games[2].eval("desyncReported") is True


def test_a_drill_that_came_back_different_is_no_witness():
    room = Room()
    dies(room, (5,), 1)
    room.every("Rollback = { suspect = function() return true end }", slots=(1, 2))
    room.play(130)
    assert room.count("want") == 0 or room.games[5].eval("spawns") == 0
    assert "slot 1" in room.lines(5, "TAKE at")[0] and "slot 2" in room.lines(5, "TAKE at")[0]


# -- the frame ----------------------------------------------------------------------------

def test_a_frame_the_server_is_past_is_exchanged_for_another():
    room = Room()
    dies(room, (2,), 2)
    late = []

    def lose(slot, packet):
        if packet["d"]["k"] == "want" and len(late) < 1:
            late.append(packet)
            return True
        return False
    room.lose = lose
    room.play(125)
    game = room.games[2]
    first = game.eval("module.take.now.f")
    room.games[5].execute(f"offset = {first} + 5")
    places.Room.deliver(room, 5, late[0])
    said = [json.loads(x) for x in room.games[5].eval("out").values()]
    assert [d for d in said if d["k"] == "have"][0].get("late") == 1
    for n in range(2, 6):
        before = game.eval("module.take.now.n")
        places.Room.deliver(room, 2, {"slot": 5, "d": {"k": "have", "s": 3, "n": before, "to": 2, "late": 1, "r": 77}})
        if n < 5:
            assert game.eval("module.take.now.n") == n
    assert game.eval("module.take.now") is None and room.lines(2, "never in time")


def test_asking_twice_gives_the_same_answer_and_an_older_question_none():
    room = Room()
    server = room.games[5]
    room.play(100)
    server.execute("out = {}")

    def want(n, f):
        places.Room.deliver(room, 5, {"slot": 2, "d": {"k": "want", "s": 3, "n": n, "f": f, "r": 77}})
    want(2, 105)
    room.lose = lambda slot, packet: False
    room.play(110)
    assert room.count("have") == 1
    room.act((5,), 111, "w[1].x = 50")
    room.play(115)
    want(2, 105)
    want(1, 120)
    room.play(130)
    assert room.count("have") == 2
    assert server.eval("module.take.give[2].p['1'][3]") == "10.5", "as it was on that frame"


@pytest.mark.parametrize("d,slot", [
    ({"n": 1, "f": 105}, 1), ({"n": 1, "f": 0}, 2), ({"n": 1.5, "f": 105}, 2), ({"n": 1, "f": 105, "s": 2}, 2),
    ({"n": 1, "f": 105, "r": 5}, 2), ({"n": 1, "f": 105}, 4)])
def test_a_question_that_is_not_one_gets_nothing(d, slot):
    room = Room()
    room.every("goneSlots[1] = { seq = 3, upto = 20 }", slots=(5,))
    room.play(100)
    places.Room.deliver(room, 5, {"slot": slot, "d": dict({"k": "want", "s": 3, "r": 77}, **d)})
    room.play(120)
    assert room.count("have") == 0


def test_bringing_one_back_leaves_the_frames_dice_alone():
    room = Room()
    room.every(dice.PRNG)
    room.every("""Network.sharedDice = true
        local plain = spawn_player
        function spawn_player(...) for class = 0, 9 do draw(class) end return plain(...) end
        local settle = module.settleTakes
        function module.settleTakes(replaying)
            settle(replaying)
            if spawns == 1 and seen == nil then seen = offset end
            all = all or {}; all[offset] = streamsNow()
        end""")
    dies(room, (2,), 2)
    room.play(300)
    at = room.games[2].eval("seen")
    assert at is not None
    assert room.games[2].eval(f"all[{at}]") == room.games[1].eval(f"all[{at}]")
    room.quiet()


def test_corrections_measured_on_what_was_there_before_are_dropped():
    room = Room()
    dies(room, (2,), 2)
    room.act((2,), 60, "w[1].inventory.bombs = 9")
    room.every("local go = module.settleSupplies; module.settleSupplies = function() end", slots=(2,))
    room.play(300)
    game = room.games[2]
    assert game.eval("spawns") == 1 and game.eval("module.supply.waiting") is None
    assert game.eval("world[1].inventory.bombs") == 4
    assert game.eval("next(module.supply.samples) == nil or module.supply.samples[120] == nil") is True
    # and so is an answer about a frame before it
    before = game.eval("edits + moves")
    places.Room.deliver(room, 2, {"slot": 5, "d": {"k": "fix", "s": 3, "f": 120, "to": [2], "ag": [2], "r": 77,
                                                   "p": {"1": {"hp": 4}}, "w": {"1": [99.5, 100, 0, 0, 1, 0, 0, 1]}}})
    room.play(305)
    assert game.eval("edits + moves") == before and not room.lines(2, "CORRECTION from the server for 3:120")


# -- the test of it in the game -----------------------------------------------------------

@pytest.mark.parametrize("slot", [2, 5])
def test_mo_part_makes_something_go_wrong_and_it_is_put_right(tmp_path, slot):
    (tmp_path / "wrong").mkdir()
    (tmp_path / "wrong" / "mo_part.on").write_text("")
    room = Room(lag=6, trip=2)
    room.every(f"function PackPath(name) return '{tmp_path.as_posix()}/wrong/' .. name end", slots=(slot,))
    who = 2 if slot == 2 else 1
    for floor, what in enumerate(("dead", "cursed", "poisoned", "dead"), start=3):
        room.play(1100)
        room.settle(1200)
        assert room.same(), what
        line, = room.lines(slot, "PART (mo_part.on)")
        assert f"p{who} {what}" in line and f" {floor}:6" in line
        assert room.lines(slot, "TAKEN")
        assert all(not room.lines(n, "PART") for n in (1, 2, 5) if n != slot)
        room.quiet()
        for rt in room.games.values():  # the next floor
            rt.execute("""inputBuf[1][seq + 1], inputBuf[2][seq + 1] = inputBuf[1][seq], inputBuf[2][seq]
                seq, offset, lines, checksums, desyncStreak = seq + 1, 0, {}, {}, 0
                myRecorded = INPUT_DELAY - 1
                module.supply = { samples = {}, made = {}, judged = 0 }
                module.place = { samples = {}, made = {}, times = 0, last = 0, said = {} }""")
        room.wire, room.track = [], {1: [0], 2: [0]}


def test_mo_part_does_nothing_without_a_server(tmp_path):
    (tmp_path / "mo_part.on").write_text("")
    room = Room()
    room.every(f"function PackPath(name) return '{tmp_path.as_posix()}/' .. name end; host = 1")
    room.play(800)
    assert room.edits() == (0, 0, 0) and not room.lines(1, "PART")


# -- how much of it goes over the wire ----------------------------------------------------

def test_four_of_them_fit_in_one_packet():
    room = Room()
    sizes = {}
    for n in (1, 5):
        rt = room.games[n]
        rt.execute(dice.PRNG)
        rt.execute("""
            local uid = 0
            for k = 542, 556 do ENT_TYPE["ITEM_POWERUP_" .. k] = k end
            coopSlots[3], coopSlots[4] = 3, 4
            for i = 1, 4 do
                world[i] = body(i * 10, i, 101.2345678901 + i, 118.9876543210 - i)
                playing = true
                world[i].velocityx, world[i].velocityy = 0.072499997913837433, -0.12345678901234
                for k = 540, 556 do world[i].powers[k] = true end
                world[i].poison_tick_timer, world[i].curse = 1234, true
                playing = false
            end
            offset = 120""")
    room.games[1].execute("out = {}; module.sendChecksum()")
    sizes["chk"] = len(room.games[1].eval("out[#out]"))
    room.games[5].execute("offset = 100; out = {}")
    places.Room.deliver(room, 5, {"slot": 1, "d": {"k": "want", "s": 3, "n": 1, "f": 100, "r": 77}})
    room.games[5].execute("module.settleTakes(false)")
    sizes["have"] = len(room.games[5].eval("out[#out]"))
    assert '"p"' in room.games[5].eval("out[#out]") and '"c"' in room.games[1].eval("out[#out]")
    room.games[5].execute("""offset, out = 100, {}
        for i = 1, 8 do
            leaveBag(1, 101.2345678901 + i, 118.9876543210 - i, i % 2); items.player_inventory[1].bombs = 120
        end""")
    places.Room.deliver(room, 5, {"slot": 2, "d": {"k": "want", "s": 3, "n": 1, "f": 100, "r": 77}})
    room.games[5].execute("module.settleTakes(false)")
    sizes["bags"] = len(room.games[5].eval("out[#out]"))
    assert room.games[5].eval("#take.bags()") == 8
    print(sizes)
    assert max(sizes.values()) < 1350, sizes


# -- agreed by the room -------------------------------------------------------------------

@pytest.mark.parametrize("who", ["sim", "p1", "p2"])
def test_one_game_that_cannot_keeps_the_whole_room_as_it_was(who):
    def start(*without, sim=True):
        server = relay.Recorder()
        has = lambda n: dict({"inputv": 1, "supplyv": 1}, **({} if n in without else {"takev": 2}))
        names = (["sim"] if sim else []) + ["p1", "p2"]
        for i, name in enumerate(names):
            if i == 0:
                server.on_create(relay.hello("create", name, 200, **({"sim": 1} if sim else {}), **has(name)),
                                 relay.addr(200))
                room = next(iter(server.rooms.values()))
            else:
                server.on_join(relay.hello("join", name, 200 + i, room=room.code, **has(name)), relay.addr(200 + i))
        server.start_run(room)
        return relay.run_starts(server, room.clients["p1"])[-1]
    assert start().get("takev") == 1
    assert "takev" not in start(who) and start(who).get("supplyv") == 1
    assert "takev" not in start(sim=False), "it takes a simulation server"


def test_a_game_that_says_nothing_about_bags_is_as_one_that_cannot():
    """Dev121 would leave out that its own has one, and the other would take that for none."""
    room = Room(takev=(2, 1, 2))
    assert "takev" not in room.start


# -- with rollback ------------------------------------------------------------------------

TAKES = CHUNK[len(three.CHUNK):]


def takes_rt(tmp_path, flag):
    rt = places.places_rt(tmp_path, flag)
    rt.execute("".join(net.extract(net.INPUT_SYNC, "local function " + name) for name in (
        "exact(n)", "pastCutoff(gone)", "inRoster(netSlot)", "serverSlot()", "anyGuessBefore(at)",
        "carrier(player)")) + "look = {}\n" + TAKES)
    rt.execute("""
        Network.serverTakes, Network.inputEpoch = true, nil
        ENT_TYPE = {}
        wire = {}
        Network.sendWorld = function(d) wire[#wire + 1] = d end
        local plainPlayer = get_player
        function get_player(i)
            local p = plainPlayer(i)
            local own = getmetatable(p).__index
            getmetatable(p).__index = function(_, k)
                if k == "is_cursed" then return function() return world[i].cursed == true end end
                if k == "set_cursed" then return function(_, on) world[i].cursed = on end end
                if k == "get_powerups" then return function() return {} end end
                if k == "holding_uid" then return -1 end
                return own[k]
            end
            return p
        end
        for i = 1, 2 do world[i].poison_tick_timer = -1 end
        local plainState = get_local_state
        local inv = { [1] = { time_of_death = 0 }, [2] = { time_of_death = 0 } }
        get_local_state = function()
            local s = plainState()
            s.items = s.items or {}
            s.items.player_inventory = inv
            return s
        end
    """)
    return rt


def test_a_replay_across_the_frame_takes_them_again(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    drilled, plain = takes_rt(tmp_path / "a", "drill=1\ncorrect=1"), takes_rt(tmp_path / "b", None)
    for rt in (drilled, plain):
        net.run_to(rt, 125)
        rt.execute("module.onTake({ s = seq, f = 120, to = { 1 }, r = 77 }, 5)")
        assert rt.eval("wire[#wire].k") == "want"
        at = rt.eval("wire[#wire].f")
        rt.execute("""module.onHave({ s = seq, n = wire[#wire].n, f = wire[#wire].f, to = 1, r = 77, p = {
            ['1'] = { 3, 0, "50.25", "100", "0", "0", 1, 0, 1, 40, 7, 1, 300, 0 } } }, 5)""")
        net.run_to(rt, 600)
        assert rt.eval("#module.take.made") == 1 and rt.eval("module.take.made[1].at") == at
        assert rt.eval("#errors") == 0, rt.eval("errors[1]")
    assert drilled.eval("Rollback.stats.replays") >= 2 and drilled.eval("Rollback.stats.failed") == 0
    for field in ("x", "y", "bombs", "ropes", "health", "cursed", "poison_tick_timer"):
        assert drilled.eval(f"world[1].{field}") == plain.eval(f"world[1].{field}"), field
    assert plain.eval("world[1].ropes") == 7 and plain.eval("world[1].cursed") is True


def test_what_a_guess_stands_before_is_not_given_yet(tmp_path):
    rt = takes_rt(tmp_path, "correct=1")
    net.run_to(rt, 100)
    rt.execute("""wire = {}
        module.onWant({ s = seq, n = 1, to = 1, r = 77 }, 5)
        predictBuf[2] = { [101] = 0 }""")
    assert rt.eval("wire[1].k") == "have" and rt.eval("wire[1].p") is None
    at = rt.eval("wire[1].f")
    rt.execute(f"local was = offset; offset = {at}; module.settleTakes(false); offset = {at} + 1; module.settleTakes(false)")
    assert rt.eval("#wire") == 1, "no answer that a replay may still change"
    rt.execute("predictBuf[2] = {}; module.settleTakes(false); module.settleTakes(false)")
    assert rt.eval("#wire") == 2 and rt.eval("wire[2].p['1'][1]") == 4 and rt.eval("wire[2].f") == at


def test_a_told_player_that_never_hears_it_uses_up_no_try():
    room = Room()
    left = [4]

    def lose(slot, packet):
        if packet["d"]["k"] == "take" and left[0] > 0:
            left[0] -= 1
            return True
        return False
    room.lose = lose
    room.act((2,), 50, "w[2]:set_cursed(true)")
    room.play(1000)
    assert left[0] == 0 and room.games[2].eval("world[2].curse") is False
    assert room.count("take") == 5


def test_a_player_that_never_answers_is_not_told_for_ever():
    room = Room()
    room.lose = lambda slot, packet: packet["d"]["k"] == "take"
    dies(room, (2,), 2)
    room.play(1500)
    assert room.count("take") == 6 and room.lines(5, "CORRECTION sent"), "and then what was done before"


@pytest.mark.parametrize("who,act,took", [
    ((2,), "w[2]:set_cursed(true)", 2), ((1, 2), "w[2].layer = 1", 5)])
def test_a_lost_check_in_between_does_not_start_the_count_again(who, act, took):
    room = Room()
    room.lose = lambda slot, packet: packet["d"]["k"] == "chk" and packet["d"]["f"] in (240, 480, 600, 840)
    room.act(who, 50, act)
    room.play(1100)
    assert room.games[5].eval("steppedOut") is None
    assert room.lines(took, "TAKEN") and room.same()


# -- its parts, one by one ----------------------------------------------------------------

ROW = [4, 0, "10.5", "100", "0.03", "0", 1, 0, 1, 4, 4, 0, -1, 0]


def lua(value):
    if isinstance(value, dict):
        return "{" + ",".join(f"[{lua(k)}] = {lua(v)}" for k, v in value.items()) + "}"
    if isinstance(value, (list, tuple)):
        return "{" + ",".join(map(lua, value)) + "}"
    if value is None or isinstance(value, bool):
        return {None: "nil", True: "true", False: "false"}[value]
    return json.dumps(value)


def changed(i, value):
    return ROW[:i - 1] + [value] + ROW[i:]


@pytest.mark.parametrize("w,good", [
    (ROW, True), (ROW + [540, 541], True), ([0, 0], True), ([0, 5100], True),
    ([0], False), ([0, 1, 2], False), ([0, -1], False), ([0, 1.5], False), ([], False), (None, False), ("x", False),
    (ROW[:13], False), (changed(2, 2), False), (changed(2, "0"), False), (changed(1, 256), False),
    (changed(1, -1), False), (changed(3, "nan"), False), (changed(3, "inf"), False), (changed(4, "1e9"), False),
    (changed(5, "a"), False), (changed(7, 1.5), False), (changed(13, 1000000), False), (changed(10, -1), False),
    (changed(10, 256), False), (changed(11, -1), False), (changed(11, 256), False), (ROW + [420], False),
    (ROW + [540] * 34, True), (ROW + [540] * 35, False)])
def test_what_a_spelunker_must_look_like(w, good):
    rt = Room().games[2]
    assert rt.eval(f"take.valid({lua(w)})") is good


@pytest.mark.parametrize("v,good", [
    ([0], True), ([1, 0, -1, 0, 0], True), ([2, 0, -1, 0, 0], False), ([1, 0, -1, 0], False), ([1, 0, -1.5, 0, 0], False),
    (["1", 0, -1, 0, 0], False), ([], False), (None, False)])
def test_and_what_its_condition(v, good):
    assert Room().games[5].eval(f"take.validCondition({lua(v)})") is good


def test_one_that_cannot_be_read_is_not_written_down():
    rt = Room().games[1]
    rt.execute("playing = true; world[1].x = 0 / 0; world[2].get_powerups = nil; playing = false")
    assert rt.eval("next(take.record())") is None


def test_the_order_and_the_kind_of_what_the_engine_lists_do_not_matter():
    room = Room()
    room.every("""playing = true; world[1].powers = { [540] = true, [541] = true }
        world[1].get_powerups = function() return { 540, 541 } end; playing = false""")
    room.every("playing = true; world[1].get_powerups = function() return { 541, 890, 540 } end; playing = false", slots=(2,))
    room.play(500)
    assert room.count("take") == room.count("want") == 0


def test_a_room_a_player_hosts_sends_no_conditions():
    room = Room()
    assert room.games[1].eval("module.sampleConditions()['1'][1]") == 1
    assert room.games[5].eval("module.sampleConditions()['1'][1]") == 1
    room.every("host = 1")
    assert all(rt.eval("module.sampleConditions()") is None for rt in room.games.values())


def put(rt, row, who=1):
    """One taken on its own: what was done, and what not."""
    rt.execute(f"did, whyNot = {{}}, {{}}; take.put({who}, {lua(row)}, did, whyNot)")
    return list(rt.eval("did").values()), list(rt.eval("whyNot").values())


def test_what_is_the_same_is_not_written():
    rt = Room().games[2]
    rt.execute("playing = true; world[1].powers[540] = true; playing = false")
    rt.execute("row = take.read(1); did, whyNot = {}, {}; take.put(1, row, did, whyNot)")
    assert rt.eval("edits + moves + kills + spawns + #did + #whyNot") == 0


@pytest.mark.parametrize("change", [
    "rocks[1].overlay = world[2]", "rocks[1].flags = 0", "rocks[1].layer = 1",
    "rocks[1].flags = rocks[1].flags | (1 << (ENT_FLAG.SHOP_ITEM - 1))"])
def test_the_nearest_that_can_be_picked_up_is(change):
    rt = Room().games[2]
    rt.execute("rocks = { rock(11, 100), rock(13, 100), rock(17, 100), rock(4, 100) }")
    assert rt.eval("take.loose(420, world[1]).uid == rocks[1].uid") is True
    rt.execute(change)
    assert rt.eval("take.loose(420, world[1]).uid == rocks[2].uid") is True


def test_one_on_the_other_layer_picks_up_there():
    rt = Room().games[2]
    rt.execute("r = rock(11, 100); r.layer = 1; playing = true; world[1].layer = 1; playing = false")
    assert rt.eval("take.loose(420, world[1]).uid == r.uid") is True


def ride(rt, layer=0):
    rt.execute(f"""turkey = movable(77, 8, 100, {{ type = {{ id = 890, search_flags = MASK.MOUNT }}, layer = {layer} }})
        playing = true; world[1].overlay, world[1].x, world[1].y, world[1].layer = turkey, 0, 0.6, {layer}
        playing = false""")


def test_a_rider_is_moved_with_its_mount_and_only_where_both_fit():
    rt = Room().games[2]
    ride(rt)
    did, why = put(rt, [4, 0, "12.5", "100", "0", "0", 1, 890, 1, 4, 4, 0, -1, 0])
    assert (rt.eval("turkey.x"), rt.eval("world[1].x"), why) == (12.5, 0, [])
    row = [4, 0, "20.5", "100", "0", "0", 1, 890, 1, 4, 4, 0, -1, 0]
    rt.execute("tile(501, 20.5, 101.2)")  # above the mount, where the rider's head would be
    did, why = put(rt, row)
    assert rt.eval("turkey.x") == 12.5 and why == ["p1 would stand in something solid"]
    did, why = put(rt, changed(8, 890)[:1] + [1] + changed(8, 890)[2:])
    assert why == ["p1 rides on another layer"] and rt.eval("world[1].layer") == 0


def test_where_no_one_is_alive_the_nearest_free_place_will_do():
    rt = Room().games[2]
    rt.execute("""playing = true; world[1].health, world[2].health = 0, 0; playing = false
        tile(501, 10.5, 100); tile(502, 10.5, 101)""")
    did, why = put(rt, ROW)
    assert did[0].startswith("p1 brought back at 9.50,100")


def test_what_it_comes_back_with_is_what_it_had_there():
    room = Room()
    rt = room.games[2]
    rt.execute("""local plain = spawn_player
        for i = 1, 30 do items.player_inventory[1].acquired_powerups[i] = 541 end
        function spawn_player(...)
            local inv = items.player_inventory[1]
            seen = { inv.bombs, inv.ropes, inv.health, inv.cursed, inv.poison_tick_timer }
            for i = 1, 30 do assert(inv.acquired_powerups[i] == 0) end
            return plain(...)
        end
        EventSync.characterFor = function(slot) return 194 + slot end
        function get_type(id) return { texture = "of " .. id } end
        playing = true; world[1].health = 0; playing = false""")
    rt.execute("local b = body; body = function(...) local v = b(...); v.set_texture = function(_, t) painted = t end; return v end")
    did, why = put(rt, changed(10, 7)[:10] + [9] + changed(10, 7)[11:])
    assert not why and list(rt.eval("seen").values()) == [7, 9, 4, False, -1] and rt.eval("painted") == "of 195"


def test_an_ankh_does_not_undo_a_death():
    rt = Room().games[2]
    rt.execute("playing = true; world[1].powers = { [540] = true, [541] = true }; playing = false")
    did, why = put(rt, [0, 5100])
    assert did == ["p1 dies here too"] and rt.eval("world[1].powers[541]") is None
    assert rt.eval("world[1].powers[540]") is True and rt.eval("kills") == 1


def test_who_has_left_is_not_put_right():
    rt = Room().games[2]
    rt.execute(f"goneSlots[1] = {{ seq = 3, upto = 0 }}; offset = 100; take.putAll({{ ['1'] = {lua(changed(12, 1))} }})")
    assert rt.eval("edits") == 0
    rt.execute(f"take.putAll({{ ['2'] = {lua(changed(12, 1))} }})")
    assert rt.eval("world[2].curse") is True


# -- the talk, one by one -----------------------------------------------------------------

def say(rt, slot, kind, **d):
    rt.globals().from_, rt.globals().said_ = slot, None
    rt.execute(f"module.on{kind}({lua(dict({'s': 3, 'r': 77}, **d))}, {slot})")


def told(rt):
    return [json.loads(x) for x in rt.eval("out").values()]


def asking(room, slot):
    """A game that has just been told, or found, that its spelunkers are wrong."""
    rt = room.games[slot]
    rt.execute("offset = 130; out = {}")
    if slot == 5:
        rt.execute("take.start(take.state(), 1, 'life')")
    else:
        say(rt, 5, "Take", f=120, to=[slot])
    want = told(rt)[-1]
    assert want["k"] == "want"
    return rt, want


def test_the_frame_moves_further_away_each_time_it_was_too_near():
    rt, want = asking(Room(), 2)
    frames = [want["f"]]
    for n in (1, 2, 3):
        say(rt, 5, "Have", n=n, to=2, late=1)
        frames.append(told(rt)[-1]["f"])
    assert [b - a for a, b in zip(frames, frames[1:])] == [10, 10, 10]


def test_an_answer_to_an_earlier_question_is_none():
    rt, want = asking(Room(), 2)
    say(rt, 5, "Have", n=1, to=2, late=1)
    f = told(rt)[-1]["f"]
    say(rt, 5, "Have", n=1, to=2, f=f, p={"1": ROW})
    assert rt.eval("module.take.now.got") is None
    say(rt, 5, "Have", n=2, to=1, f=f, p={"1": ROW})
    assert rt.eval("module.take.now.got") is None
    say(rt, 5, "Have", n=2, to=2, f=f, p={"1": ROW})
    assert rt.eval("module.take.now.got") is not None


def test_a_second_word_that_ours_are_wrong_changes_nothing():
    rt, want = asking(Room(), 2)
    say(rt, 5, "Take", f=120, to=[2])
    assert len(told(rt)) == 1 and rt.eval("module.take.now.n") == 1


def test_word_of_a_check_before_the_last_taking_is_old():
    rt = Room().games[2]
    rt.execute("offset = 260; out = {}; take.state().at = 250")
    say(rt, 5, "Take", f=240, to=[2])
    assert told(rt) == [] and rt.eval("module.take.now") is None
    say(rt, 5, "Take", f=250, to=[2])
    assert len(told(rt)) == 1


@pytest.mark.parametrize("slot,d", [(1, {"to": 2}), (5, {"to": 1}), (5, {})])
def test_a_player_gives_only_to_the_server_that_asks_it(slot, d):
    rt = Room().games[2]
    rt.execute("offset = 100; out = {}")
    say(rt, slot, "Want", n=1, **d)
    assert told(rt) == []
    say(rt, 5, "Want", n=1, to=2)
    assert [m["f"] for m in told(rt)] == [100 + rt.eval("INPUT_DELAY") + 2]


@pytest.mark.parametrize("slot,change", [(5, "goneSlots[1] = { seq = 3, upto = 20 }"), (5, "host = 1"), (2, "host = 1")])
def test_a_game_that_can_no_longer_answer_is_not_waited_for(slot, change):
    room = Room()
    rt, want = asking(room, slot)
    rt.execute("module.take.now.f = offset; " + change)
    assert rt.eval("module.takeHolds()") is False and rt.eval("module.take.now") is None


def test_a_player_that_never_says_which_frame_is_given_up_on():
    rt, want = asking(Room(), 5)
    assert "f" not in want and rt.eval("module.takeHolds()") is False
    rt.execute("clock = clock + 5900; module.takeHolds()")
    assert rt.eval("module.take.now") is not None
    rt.execute("clock = clock + 200; module.takeHolds()")
    assert rt.eval("module.take.now") is None


def test_nothing_is_taken_on_another_frame_than_theirs():
    rt, want = asking(Room(), 2)
    say(rt, 5, "Have", n=1, to=2, f=want["f"], p={"1": changed(12, 1)})
    rt.execute(f"offset = {want['f']} + 1; module.settleTakes(false)")
    assert rt.eval("edits") == 0 and rt.eval("module.take.now") is None


# -- the verdict, one by one --------------------------------------------------------------

A, D = [1, 0, -1, 0, 0], [0]
CURSED = [1, 1, -1, 0, 0]
HERE, FAR, FAST = [10, 100, 0, 0, 1, 0, 0, 1], [14, 100, 0, 0, 1, 0, 0, 1], [14, 100, 0.4, 0, 1, 0, 0, 1]


def verdict(rt, f, server, one=None, two=None, odd=False, sus=(), where=None, alike=None):
    """What the server says at one check of p1 (and p2) as each game has them."""
    games = {1: one, 2: two}
    where, alike = where or {}, alike or {}
    detail = ",".join(f"[{n}] = {{ c = {lua({'1': c} if isinstance(c[0], int) else dict(zip('12', c)))}, "
                      f"w = {lua({'1': where.get(n, HERE)})} }}" for n, c in games.items() if c is not None)
    same = lambda n: 7 if alike.get(n, True) else 8
    rt.execute(f"""out = {{}}; offset = math.max(offset, {f} + 5)
        verdictAt = {{ mine = 7, conditions = {lua({'1': server} if isinstance(server[0], int) else dict(zip('12', server)))},
            where = {lua({'1': where.get(5, HERE)})}, detail = {{ {detail} }}, sus = {lua({n: True for n in sus})},
            [1] = {same(1)}, [2] = {same(2)} }}
        said = module.judgeTakes(3, {f}, verdictAt, {lua(odd)})""")
    sent = [m for m in told(rt) if m["k"] in ("take", "want")]
    return sent[0].get("to") if sent else None


@pytest.mark.parametrize("server,one,two,to", [
    (A, A, D, [2]), (D, D, A, [2]), (A, D, D, 1), (D, A, A, 1), (A, A, A, None), (D, D, D, None)])
def test_what_more_games_have_of_a_life(server, one, two, to):
    assert verdict(Room().games[5], 120, server, one, two) == to


def test_alive_where_they_are_even():
    for server, one, to in ((A, D, [1]), (D, A, 1)):
        rt = Room().games[5]
        rt.execute("goneSlots[2] = { seq = 3, upto = 20 }")
        assert verdict(rt, 120, server, one) == to


def test_one_player_against_the_server_takes_the_servers_condition():
    rt = Room().games[5]
    rt.execute("goneSlots[2] = { seq = 3, upto = 20 }")
    assert verdict(rt, 120, A, CURSED) is None and verdict(rt, 240, A, CURSED) == [1]


def test_two_players_who_agree_are_right_about_it_and_two_who_do_not_are_not():
    rt = Room().games[5]
    assert verdict(rt, 120, A, CURSED, CURSED) is None and verdict(rt, 240, A, CURSED, CURSED) == 1
    rt = Room().games[5]
    other = [1, 0, 300, 0, 0]
    assert verdict(rt, 120, A, CURSED, other) is None and verdict(rt, 240, A, CURSED, other) == [1, 2]


def test_a_player_a_drill_came_back_different_on_decides_nothing_and_gives_nothing():
    rt = Room().games[5]
    assert verdict(rt, 120, A, CURSED, CURSED, sus=[1]) is None
    assert verdict(rt, 240, A, CURSED, CURSED, sus=[1]) == [1, 2]
    assert verdict(Room().games[5], 120, D, A, A, sus=[1]) == 2, "the other one gives them"


def test_the_server_takes_from_one_that_is_right_itself():
    # p2 is dead on slot 1 alone, p1 on the server alone
    assert verdict(Room().games[5], 120, [D, A], [A, D], [A, A]) == 2
    # and rather from one that is wrong about nothing else
    rt = Room().games[5]
    assert verdict(rt, 120, [A, A], [A, CURSED], [A, A]) is None
    assert verdict(rt, 240, [D, A], [A, CURSED], [A, A]) == 2


def test_a_distance_gets_its_chance_first_and_what_is_none_does_not():
    off = {"alike": {2: False}}
    rt = Room().games[5]
    says = [verdict(rt, f, A, A, A, where={2: FAR}, **off) for f in (120, 240, 360)]
    assert says == [None, None, [2]]
    for where in (FAST, FAR[:7] + [0], FAR[:4] + [2, 0, 0, 1], HERE[:5] + [1, 0, 1], HERE[:6] + [890, 1]):
        rt = Room().games[5]
        assert [verdict(rt, f, A, A, A, where={2: where}, **off) for f in (120, 240)] == [None, [2]], where


def test_a_server_that_is_elsewhere_takes_and_tells_nobody():
    rt = Room().games[5]
    off = {"odd": True, "alike": {1: False, 2: False}, "where": {1: FAST, 2: FAST}}
    assert verdict(rt, 120, A, A, A, **off) is None and verdict(rt, 240, A, A, A, **off) == 1
    assert rt.eval("said") == "us"


def test_while_the_server_takes_it_judges_nothing():
    rt = Room().games[5]
    assert verdict(rt, 120, D, A, A) == 1
    assert verdict(rt, 240, A, A, D) is None and rt.eval("said") == "us"
    rt.execute("module.take.now = nil; module.take.at = 300")
    assert verdict(rt, 240, A, A, D) is None and rt.eval("said") == "us"
    assert verdict(rt, 360, A, A, D) == [2]


def test_a_player_that_is_taking_is_not_told_for_what_was_before():
    rt = Room().games[5]
    assert verdict(rt, 120, A, A, D) == [2]
    say(rt, 2, "Want", n=1, f=250)
    assert verdict(rt, 240, A, A, D) is None and rt.eval("said[2]") is True
    assert verdict(rt, 360, A, A, D) == [2]


def test_three_tries_for_a_reason_until_it_is_right_again():
    rt = Room().games[5]
    seen = []
    for n, two in enumerate([D] * 5 + [A] + [D] * 2, start=1):
        seen.append(verdict(rt, 120 * n, A, A, two))
        if seen[-1]:
            say(rt, 2, "Want", n=n, f=120 * n + 20)
    assert seen == [[2]] * 3 + [None] * 3 + [[2]] * 2


# -- everyone dead on one game, one by one ------------------------------------------------

def watch(rt, frames, kind):
    """The frames, of the next ones, on which the game said something."""
    said = []
    for _ in range(frames):
        rt.execute("out = {}; offset = offset + 1; module.settleTakes(false)")
        if any(m["k"] == kind for m in told(rt)):
            said.append(rt.eval("offset"))
    return said


BOTH = "playing = true; world[1].health, world[2].health = 0, 0; playing = false"


def test_a_player_says_it_more_than_once_and_not_for_ever():
    rt = Room().games[1]
    rt.execute("offset = 199; " + BOTH)
    said = watch(rt, 400, "out")
    assert said[:3] == [215, 221, 227] and said[-1] < 200 + 180
    rt.execute("playing = true; world[1].health = 4; playing = false")
    assert watch(rt, 60, "out") == []


def test_a_player_that_is_taking_does_not_say_it():
    rt = Room().games[2]
    rt.execute("offset = 130; " + BOTH)
    say(rt, 5, "Take", f=120, to=[2])
    rt.execute("module.take.now.f = 500")
    assert watch(rt, 60, "out") == []


def test_the_server_waits_for_the_others_to_say_the_same():
    room = Room()
    rt = room.games[5]
    rt.execute("offset = 200")
    say(rt, 1, "Out", f=180)
    assert watch(rt, 9, "take") == []
    assert watch(rt, 3, "take") == [210]
    rt = Room().games[5]
    rt.execute("offset = 200")
    say(rt, 1, "Out", f=180)
    watch(rt, 5, "take")
    say(rt, 2, "Out", f=180)
    assert watch(rt, 60, "want") == [215], "on both of theirs, and here nobody is"


def test_a_server_on_which_everyone_died_looks_once_and_not_at_once():
    rt = Room().games[5]
    rt.execute("offset = 199; " + BOTH)
    assert watch(rt, 60, "want") == [236]
    rt.execute("module.take.now = nil")
    assert watch(rt, 200, "want") == [], "once for each time"
    rt.execute("playing = true; world[1].health = 4; playing = false")
    watch(rt, 1, "want")
    rt.execute(BOTH)
    assert len(watch(rt, 60, "want")) == 1


def test_word_of_a_wipe_from_before_it_took_is_old():
    rt = Room().games[5]
    rt.execute("offset = 200")
    say(rt, 1, "Want", n=1, f=210)
    say(rt, 1, "Out", f=205)
    assert watch(rt, 60, "take") == []
    say(rt, 1, "Out", f=211)
    assert len(watch(rt, 60, "take")) == 1


# -- and what the parts above leave open --------------------------------------------------

def test_a_replay_that_starts_before_the_frame_takes_them_again(tmp_path):
    rt = takes_rt(tmp_path, "correct=1")
    net.run_to(rt, 125)
    rt.execute("""times = {}
        local plain = take.putAll
        take.putAll = function(p) times[#times + 1] = offset; return plain(p) end
        module.onTake({ s = seq, f = 120, to = { 1 }, r = 77 }, 5)
        module.onHave({ s = seq, n = wire[#wire].n, f = wire[#wire].f, to = 1, r = 77, p = {
            ['1'] = { 3, 0, "50.25", "100", "0", "0", 1, 0, 1, 40, 7, 1, 300, 0 } } }, 5)""")
    at = rt.eval("wire[#wire].f")
    net.run_to(rt, at + 10)
    now = [rt.eval(f"world[1].{k}") for k in ("x", "bombs", "ropes", "cursed", "poison_tick_timer")]
    rt.execute(f"Rollback.request({{ kind = 'predict', seq = seq, at = {at} - 5, failed = function(w) error(w) end }})")
    net.run_to(rt, at + 11)
    assert rt.eval("Rollback.stats.replays") == 1 and list(rt.eval("times").values()) == [at, at]
    net.run_to(rt, at + 10)
    assert now[2:] == [7, True, 300] and rt.eval("world[1].ropes") == 7 and rt.eval("world[1].cursed") is True


def test_asked_again_what_stands_on_a_guess_is_still_not_given(tmp_path):
    rt = takes_rt(tmp_path, "correct=1")
    net.run_to(rt, 100)
    rt.execute("""wire = {}
        module.onWant({ s = seq, n = 1, to = 1, r = 77 }, 5)
        predictBuf[2] = { [101] = 0 }
        offset = wire[1].f; module.settleTakes(false)
        module.onWant({ s = seq, n = 1, to = 1, r = 77 }, 5)""")
    assert rt.eval("#wire") == 2 and rt.eval("wire[2].f == wire[1].f and wire[2].p == nil") is True


def test_what_the_engine_lists_besides_power_ups_does_not_hide_the_spelunker():
    rt = Room().games[2]
    rt.execute("playing = true; world[1].get_powerups = function() return { 541, 890, 540 } end; playing = false")
    assert list(rt.eval("take.record()['1']").values())[14:] == [540, 541]


def test_a_server_all_disagree_with_does_not_tell_them_they_are_wrong():
    rt = Room().games[5]
    for f in (120, 240):  # not alike yet
        assert verdict(rt, f, A, A, A, alike={1: False, 2: False}) is None
    assert verdict(rt, 360, A, A, A, odd=True, alike={1: False, 2: False}) is None


def test_nobody_gives_what_it_has_wrong_itself():
    rt = Room().games[5]
    rt.execute("goneSlots[2] = { seq = 3, upto = 20 }")
    assert verdict(rt, 120, [D, A], [A, D]) is None, "each has one dead that the other has not"


def test_a_check_from_before_it_took_corrects_nobody():
    room = Room()
    held = []

    def lose(slot, packet):
        late = packet["d"]["k"] == "chk" and packet["d"]["f"] == 240 and packet["slot"] == 1
        held.extend([packet] if late and slot == 5 else [])
        return late
    room.lose = lose
    room.act((5,), 200, "w[1].inventory.bombs = 9")
    room.play(250)
    server = room.games[5]
    assert held and not room.lines(5, "SUPPLIES differ at 3:240")
    server.execute("take.state().at = 245")
    places.Room.deliver(room, 5, held[0])
    assert not room.lines(5, "SUPPLIES differ at 3:240") and room.count("sup") == 0
    room.play(370)
    assert room.lines(5, "SUPPLIES differ at 3:360"), "about the ones it has now"


def test_the_relay_takes_none_of_it_from_one_that_is_not_in_the_run():
    room = Room()
    d = {"k": "want", "s": 3, "n": 1, "f": 200, "r": 77}
    said = lambda: [p for p in room.relay.to(room.room.sim) if p.get("t") == "world"]
    room.relay.sent.clear()
    relay.send_from(room.relay, room.room, "p2", {"t": "world", "d": d, "epoch": room.room.input_epoch})
    assert len(said()) == 1
    room.room.clients["p2"].left_run = True
    room.relay.sent.clear()
    relay.send_from(room.relay, room.room, "p2", {"t": "world", "d": d, "epoch": room.room.input_epoch})
    assert said() == []
