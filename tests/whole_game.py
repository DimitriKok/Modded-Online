"""Whole games on the real relay: the shipped netCore, inputSync, eventSync and serverReturn,
unabridged, each in a Lua state of its own on a small made-up engine.

The engine is only what a run is made of: screens and the loads between them, spelunkers that
walk where the buttons say, an inventory that goes from floor to floor, and floors that come
out of the seed, the random streams and everything the engine carries along. So a game that
lacks any of it builds another floor, as the real one would. As in the real engine, a load that
comes from a transition steps the streams otherwise than one that comes from anywhere else.

Time is the test's own: one clock, 60 frames a second, datagrams that take LATENCY to arrive.
"""

from __future__ import annotations

import heapq
import json
import pathlib
import random
import sys

import lupa

PACK = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PACK / "server"))
import server as srv  # noqa: E402

RELAY = ("127.0.0.1", 26000)

ENGINE = r"""
local files = {}
clock, pad, errors, lines, said = 0, 0, {}, {}, {}
function get_ms() return clock end
print, message = function() end, function() end
function toast(t) said[#said + 1] = tostring(t) end
function dbg() end
function SafePlayer(i, ghost)
    local p = get_player(i, ghost == true)
    if type(p) == "number" then return nil end
    return p
end
function dbgf() end
function errorf(fmt, ...) lines[#lines + 1] = "ERROR " .. string.format(fmt, ...) end
function PackPath(name) return "pack/" .. name end

--- Which of our files count in this build, whether it was given out, and where the journal is, is for the real one to say (src/util.lua).
function useGate(source)
    local own = setmetatable({}, { __index = _G })
    assert(load(source, "=util.lua", "t", own))()
    IsRelease, JournalUI = own.IsRelease, own.JournalUI
    function PackPath(name) return (own.PackPath(name):gsub("^Mods/Packs/[^/]+/", "pack/")) end
end
PackPathWin, PackDir = PackPath, function() return "pack" end
function PackRootPath() return "pack" end
function rgba() return 0 end
function test_flag(v, bit) return v & (1 << (bit - 1)) ~= 0 end
function SafeCall(name, fn, ...)
    local got = table.pack(pcall(fn, ...))
    if not got[1] then
        errors[#errors + 1] = tostring(name) .. ": " .. tostring(got[2])
        return nil
    end
    return table.unpack(got, 2, got.n)
end
io = { open = function(path, mode)
    if mode == nil or mode:find("r") then
        if files[path] == nil then return nil, "no such file", 2 end
        local left = files[path]
        return { read = function(_, how)
            if how == "l" or how == "*l" then
                local line = left:match("^[^\n]*"); left = left:sub(#line + 2)
                return line
            end
            local all = left; left = ""; return all
        end, lines = function() return left:gmatch("[^\n]+") end, close = function() end }
    end
    files[path] = ""
    return { write = function(f, ...) files[path] = files[path] .. table.concat({ ... }); return f end,
        flush = function() end, close = function() end, setvbuf = function() end }
end, popen = function() return nil end }
function putFile(name, text) files["pack/" .. name] = text end
function getFile(name) return files["pack/" .. name] end
os = { time = function() return 1790000000 + clock // 1000 end, clock = function() return clock / 1000 end,
    getenv = function() end, remove = function(path) files[path] = nil; return true end,
    rename = function(from, to)
        if files[from] == nil or files[to] ~= nil then return nil, "not possible", 13 end
        files[from], files[to] = nil, files[from]
        return true
    end }

-- names the pack looks up by the hundred: any name is a number of its own
local function names(first, step)
    local n = first
    return setmetatable({}, { __index = function(t, k)
        n = step(n, k); rawset(t, k, n); return n
    end })
end
-- a number that is the same on every game, in whatever order they come upon the names
ENT_TYPE = names(0, function(_, name)
    local h = 7
    for i = 1, #name do h = (h * 31 + name:byte(i)) % 1000003 end
    return 2000 + h
end)
ENT_TYPE.CHAR_ANA_SPELUNKY, ENT_TYPE.MONS_SNAKE, ENT_TYPE.ITEM_ROCK, ENT_TYPE.FLOOR_GENERIC = 194, 220, 377, 2
MASK = { PLAYER = 1, MOUNT = 2, MONSTER = 4, ITEM = 8, EXPLOSION = 16, ROPE = 32, FX = 64, ACTIVEFLOOR = 128,
    FLOOR = 256, DECORATION = 512, BG = 1024, SHADOW = 2048, LOGICAL = 4096, WATER = 8192, LAVA = 16384,
    LIQUID = 24576, ANY = 0 }
ON = { GUIFRAME = 100, FRAME = 101, SCREEN = 102, START = 103, LOADING = 104, RESET = 105, SAVE = 106, LOAD = 107,
    PRE_LOAD_SCREEN = 134, POST_LOAD_SCREEN = 135, PRE_LEVEL_GENERATION = 110, POST_LEVEL_GENERATION = 112,
    PRE_UPDATE = 145, POST_UPDATE = 146, BLOCKED_UPDATE = 173, GAMEFRAME = 108, LEVEL = 12, TRANSITION = 13,
    CAMP = 11, DEATH = 14, MENU = 4, SPACESHIP = 15, WIN = 16, CREDITS = 17, SCORES = 18, CONSTELLATION = 19, RECAP = 20, RENDER_PRE_HUD = 121,
    RENDER_PRE_JOURNAL_PAGE = 122, POST_LOAD_JOURNAL_CHAPTER = 139, POST_ROOM_GENERATION = 111,
    PRE_LEVEL_DESTRUCTION = 160 }
SCREEN = { LOGO = 0, INTRO = 1, PROLOGUE = 2, TITLE = 3, MENU = 4, OPTIONS = 5, PLAYER_PROFILE = 6,
    LEADERBOARD = 7, SEED_INPUT = 8, CHARACTER_SELECT = 9, TEAM_SELECT = 10, CAMP = 11, LEVEL = 12, TRANSITION = 13,
    DEATH = 14, SPACESHIP = 15, WIN = 16, CREDITS = 17, SCORES = 18, CONSTELLATION = 19, RECAP = 20 }
FADE = { NONE = 0, OUT = 1, LOAD = 2, IN = 3 }
THEME = { DWELLING = 1, JUNGLE = 2, VOLCANA = 3, OLMEC = 4, TIDE_POOL = 5, TEMPLE = 6, BASE_CAMP = 17 }
LAYER = { FRONT = 0, BACK = 1, BOTH = -128, PLAYER = -1 }
GAME_SETTING = { PET_STYLE = 20 }
INPUTS = { NONE = 0, JUMP = 1, WHIP = 2, BOMB = 4, ROPE = 8, RUN = 16, DOOR = 32, LEFT = 256, RIGHT = 512, UP = 1024,
    DOWN = 2048 }
PAUSE = { MENU = 1, FADE = 2, CUTSCENE = 4, ANKH = 32 }
VANILLA_FONT_STYLE, DRAW_LAYER, ALIGNMENT = {}, {}, {}
local settings = { [20] = petStyle or 0 }
function get_setting(k) return settings[k] end
function set_setting(k, v) settings[k] = v; return true end
savegame = { characters = 16 * settings[20], shortcuts = settings[20], places = {}, bestiary = {}, people = {}, items = {}, traps = {} }
Color = { white = function() return {} end, black = function() return {} end }
options = {}

-- callbacks, in the order they were registered. The real engine goes through them as they are in its hash map, and that is the same way for every event. Nobody can
-- count on it: `backwards`, or `mixed` (a number) for a way that is neither. With `late` those that are registered after the hosted mods come first, as they can with many mods
local callbacks, nextId = {}, 0
local registered, fresh = 0, nil -- how often that has changed. Those that are registered while the scripts are told what has come
backwards, mixed, late = false, nil, nil
leads = nil -- an event whose callbacks come before those for all others
local function comesFirst(a, b)
    if leads ~= nil and (a.event == leads) ~= (b.event == leads) then return a.event == leads end
    if late ~= nil then
        local isLate = a.id > late[1] and a.id < late[2]
        if isLate ~= (b.id > late[1] and b.id < late[2]) then return isLate end
    end
    if backwards then a, b = b, a end
    if mixed ~= nil and a.id ~= b.id then return a.id * mixed % 1009 < b.id * mixed % 1009 end -- (1009 is a prime, and there are fewer of them)
    return a.id < b.id
end
function set_callback(fn, event)
    assert(event ~= nil, "an event this engine does not have")
    nextId, registered = nextId + 1, registered + 1
    local cb = { id = nextId, fn = fn, event = event }
    callbacks[event] = callbacks[event] or {}
    table.insert(callbacks[event], cb)
    if fresh ~= nil then fresh[#fresh + 1] = cb end
    return nextId
end
-- What goes by the engine's count of frames, and by the time on a level: { id, fn, frames, ran, once }. Each has its turn at the end of an update, the first ones before the callbacks and the others after them.
local globalTimers, levelTimers = {}, {}
function clear_callback(id)
    for _, list in ipairs({ globalTimers, levelTimers }) do
        for i, t in ipairs(list) do
            if t.id == id then t.cleared = true; table.remove(list, i); return end
        end
    end
    for _, list in pairs(callbacks) do
        for i, cb in ipairs(list) do
            if cb.id == id then cb.cleared, registered = true, registered + 1; table.remove(list, i); return end
        end
    end
end
local function timer(list, fn, frames, ran, once)
    nextId = nextId + 1
    list[#list + 1] = { id = nextId, fn = fn, frames = frames, ran = ran, once = once }
    return nextId
end
function set_global_interval(fn, frames) return timer(globalTimers, fn, frames, -1) end
function set_interval(fn, frames) return timer(levelTimers, fn, frames, state.time_level) end
function set_timeout(fn, frames) return timer(levelTimers, fn, frames, state.time_level, true) end
local function runTimers(list, now)
    for _, t in ipairs(table.move(list, 1, #list, 1, {})) do
        if not t.cleared and now >= t.ran + t.frames then
            local ok, r = pcall(t.fn)
            if not ok then errors[#errors + 1] = "timer: " .. tostring(r) end
            t.ran = now
            if t.once or ok and r == false then clear_callback(t.id) end
        end
    end
end
local function fire(event, ...)
    local result = nil
    local list = callbacks[event]
    if list ~= nil and (backwards or mixed ~= nil or late ~= nil) then
        list = table.move(list, 1, #list, 1, {})
        table.sort(list, comesFirst)
    end
    for i = 1, list ~= nil and #list or 0 do
        local ok, r = true, nil
        if not list[i].cleared then ok, r = pcall(list[i].fn, ...) end
        if not ok then
            errors[#errors + 1] = "callback " .. tostring(event) .. ": " .. tostring(r)
        elseif r == true then
            result = true
            if event == ON.PRE_LOAD_SCREEN then return true end -- (the engine asks nobody else then. At the other events it does)
        end
    end
    return result
end

-- the engine's state, field by field as Overlunky names them
local function zeros(n, v) local t = {}; if v == nil then v = 0 end; for i = 1, n do t[i] = v end; return t end
local function inventory()
    return { money = 0, bombs = 4, ropes = 4, player_slot = 1, poison_tick_timer = -1, cursed = false,
        elixir_buff = false, health = 4, kapala_blood_amount = 0, time_of_death = 0, held_item = 0,
        held_item_metadata = 0, saved_pets_count = 0, mount_type = 0, mount_metadata = 0, kills_level = 0,
        kills_total = 0, collected_money_total = 0, collected_money_count = 0, companion_count = 0,
        acquired_powerups = zeros(30), companions = zeros(8), companion_held_items = zeros(8),
        companion_held_item_metadatas = zeros(8), companion_trust = zeros(8), companion_health = zeros(8),
        companion_poison_tick_timers = zeros(8), is_companion_cursed = zeros(8, false) }
end
state = { screen = SCREEN.MENU, screen_last = 3, screen_next = SCREEN.MENU, loading = FADE.NONE, pause = 0,
    width = 4, height = 4, seed = 0, fade_timer = 0, next_entity_uid = 0,
    kali_favor = 0, kali_status = 0, kali_altars_destroyed = 0, kali_gifts = 0, outposts_spawned = 0,
    money_shop_total = 0, money_last_levels = 0, time_total = 0, time_level = 0, time_last_level = 0,
    time_speedrun = 0, world = 1, level = 1, theme = 17, world_next = 1, level_next = 1, theme_next = 1,
    world_start = 1, level_start = 1, theme_start = 1, win_state = 0, end_spaceship_character = 0,
    shoppie_aggro = 0, shoppie_aggro_next = 0, merchant_aggro = 0, saved_dogs = 0, saved_cats = 0,
    saved_hamsters = 0, kills_npc = 0, level_count = 0, damage_taken = 0, world2_coffin_spawned = false,
    world4_coffin_spawned = false, world6_coffin_spawned = false, coffin_contents = 0, correct_ushabti = 0,
    journal_flags = 0, quest_flags = 0, presence_flags = 0, level_flags = 0, first_damage_cause = 0,
    first_damage_world = 0, first_damage_level = 0, cause_of_death = 0, cause_of_death_entity_type = 0,
    waddler_storage = zeros(99), waddler_metadata = zeros(99),
    quests = { yang_state = 0, jungle_sisters_flags = 0, van_horsing_state = 0, sparrow_state = 0,
        madame_tusk_state = 0, beg_state = 0 },
    items = { player_count = 1, saved_pets_count = 0, leader = 1, saved_pets = zeros(4),
        is_pet_cursed = zeros(4, false), is_pet_poisoned = zeros(4, false),
        player_select = {}, player_inventory = {} },
    camera = { focused_entity_uid = -1, bounds_left = 0, bounds_right = 0, bounds_top = 0, bounds_bottom = 0,
        focus_x = 0, focus_y = 0, adjusted_focus_x = 0, adjusted_focus_y = 0, calculated_focus_x = 0,
        calculated_focus_y = 0, focus_offset_x = 0, focus_offset_y = 0, vertical_pan = 0 },
    player_inputs = { player_slots = {} }, user_data = nil }
for i = 1, 4 do
    state.items.player_select[i] = { activated = i == 1, character = 194, texture = 0 }
    state.items.player_inventory[i] = inventory()
    state.player_inputs.player_slots[i] = { buttons = 0, buttons_gameplay = 0 }
end
function get_local_state() return state end
online = nil
local seedA, seedB = 7, 9
function get_adventure_seed() return seedA, seedB end
function set_adventure_seed(a, b) seedA, seedB = a, b end
local streams = {}
for c = 0, 9 do streams[c] = { c + 1, c * 7 + (oddStreams or 0) } end
prng = {}
function prng:get_pair(c) return streams[c][1], streams[c][2] end
function prng:set_pair(c, a, b) streams[c] = { a, b } end
local function draw(c)
    local s = streams[c]
    s[1], s[2] = s[2], (s[1] * 6364136223846793005 + s[2] + 1442695040888963407)
    return (s[2] >> 20) & 0xFFFFFF
end
function get_type(id) return { id = id, texture = id, search_flags = id == 194 and MASK.PLAYER or 0 } end
function set_camera_layer_control_enabled() end
function screen_position() return 0, 0 end
function draw_text_size() return 0, 0 end
function get_hud() return nil end

-- entities
local all, order = {}, {}
players = {}
local function put(kind, mask, x, y)
    state.next_entity_uid = state.next_entity_uid + 1
    local uid = state.next_entity_uid
    local e = { uid = uid, type = { id = kind, search_flags = mask, texture = 0 }, x = x, y = y, layer = 0, mask = mask,
        velocityx = 0, velocityy = 0, health = 1, flags = 0, more_flags = 0, holding_uid = -1, items = {},
        standing_on_uid = -1, state = 1, last_state = 1, move_state = 0, stun_timer = 0, angle = 0, width = 1,
        height = 1, poison_tick_timer = -1, movex = 0, movey = 0, invincibility_frames_timer = 0,
        animation_frame = 0, last_owner_uid = -1, color = {}, exit_invincibility_timer = 0 }
    function e:is_cursed() return self.cursed == true end
    function e:is_poisoned() return self.poison_tick_timer >= 0 end
    function e:get_powerups() return {} end
    function e:set_texture() end
    function e:set_layer(l) self.layer = l end
    function e:get_texture() return 0 end
    function e:worn_backitem() return -1 end
    function e:drop() self.holding_uid = -1 end
    function e:set_position(x, y) self.x, self.y = x, y end
    function e:kill() self.health = 0 end
    function e:destroy() all[uid] = nil end
    all[uid] = e
    order[#order + 1] = uid
    return e
end
function get_entity(uid) return all[uid] end
ENT_FLAG = { INVISIBLE = 1, SOLID = 3, PASSES_THROUGH_EVERYTHING = 5, IS_PLATFORM = 8, NO_GRAVITY = 10, FACING_LEFT = 17, PICKUPABLE = 18,
    SHOP_ITEM = 23, DEAD = 29 }
ENT_MORE_FLAG = {}
function set_flag(v, bit) return v | (1 << (bit - 1)) end
function clr_flag(v, bit) return v & ~(1 << (bit - 1)) end
made = {}
function spawn_entity(kind, x, y)
    made[#made + 1] = kind
    return put(kind, MASK.ITEM, x, y).uid
end
function get_position(uid) local e = all[uid]; if e then return e.x, e.y, e.layer end end
function get_entities_by(kind, mask, layer)
    local found = {}
    for _, uid in ipairs(order) do
        local e = all[uid]
        if e ~= nil and (mask == 0 or e.mask & mask ~= 0) then found[#found + 1] = uid end
    end
    return found
end
get_entities_by_mask = function(mask) return get_entities_by(0, mask) end
get_entities_by_type = function() return {} end
get_entities_at = function() return {} end
-- for a spelunker to be put where the server's is (dev119): nothing here is solid
CHAR_STATE = { STANDING = 1, STUNNED = 18, ENTERING = 19, LOADING = 20, EXITING = 21, DYING = 22 }
function get_hitbox() return {} end
function get_entities_overlapping_hitbox() return {} end
function entity_get_items_by() return {} end
function get_grid_entity_at() return -1 end
function get_player(i) return players[i] end
--- The player stands at the door of the camp from which a run starts.
function atTheDoor()
    put(ENT_TYPE.FLOOR_DOOR_MAIN_EXIT, MASK.FLOOR, 2, 100)
    players[1] = put(194, MASK.PLAYER, 2, 100)
end
function get_playerghost() return nil end
spawns = {}
function spawn_player(i)
    spawns[#spawns + 1] = i
    local p = put(194, MASK.PLAYER, 2 + i, 100)
    p.inventory, p.health, p.slot = state.items.player_inventory[i], state.items.player_inventory[i].health, i
    players[i] = p
    return p.uid
end

warps, loads, lastLoad, busyMs = {}, 0, nil, 0
warpFade = 8 -- how many updates a script's warp fades out for. Overlunky's sets no time for that, so it may be none (0)
-- After that there is one more, with FADE.LOAD, and the load comes in the next one. So the scripts are told of a load twice before it, and can still change
-- where it goes: Overlunky's own examples do. (true: only once, in case it is not always so)
loadsAtOnce = false
function warp(w, l, t)
    warps[#warps + 1] = { w, l, t, clock }
    state.world_next, state.level_next, state.theme_next = w, l, t
    state.screen_next = t == THEME.BASE_CAMP and SCREEN.CAMP or SCREEN.LEVEL
    if state.theme == THEME.BASE_CAMP and (state.screen == SCREEN.CAMP or t ~= THEME.BASE_CAMP) then -- as Overlunky's own does it, to the camp as well
        state.world_start, state.level_start, state.theme_start = w, l, t
        state.quest_flags = 1
    end
    state.win_state, warped = 0, true
    state.loading, state.fade_timer = FADE.OUT, warpFade
end
function play_adventure() state.screen_next = SCREEN.CAMP; state.loading, state.fade_timer = FADE.OUT, 8 end

-- What a floor is made of: every number the engine carries, some of it through the streams.
local function everything()
    local sum = seedA * 31 + seedB
    local function add(v)
        if v == true then v = 1 elseif v == false or v == nil then v = 0 end
        sum = (sum * 1000003 + v) & 0x7FFFFFFFFFFF
    end
    for _, f in ipairs({ "kali_favor", "kali_status", "kali_altars_destroyed", "kali_gifts", "outposts_spawned",
        "money_shop_total", "time_total", "time_last_level", "world_start", "level_start", "theme_start",
        "shoppie_aggro", "shoppie_aggro_next", "merchant_aggro", "saved_dogs", "level_count", "world2_coffin_spawned",
        "coffin_contents", "quest_flags", "presence_flags", "level_flags", "damage_taken", "world", "level", "theme" }) do
        add(state[f])
    end
    for _, f in ipairs({ "yang_state", "jungle_sisters_flags", "van_horsing_state", "sparrow_state",
        "madame_tusk_state", "beg_state" }) do
        add(state.quests[f])
    end
    for i = 1, 99 do add(state.waddler_storage[i]); add(state.waddler_metadata[i]) end
    for i = 1, state.items.player_count do
        local inv = state.items.player_inventory[i]
        for _, f in ipairs({ "bombs", "ropes", "health", "time_of_death", "held_item", "mount_type", "cursed",
            "poison_tick_timer", "companion_count", "kills_total", "collected_money_total", "money" }) do
            add(inv[f])
        end
        for k = 1, 30 do add(inv.acquired_powerups[k]) end
        for k = 1, 8 do add(inv.companions[k]); add(inv.companion_health[k]) end
    end
    return sum
end

local function theParty()
    for i = 1, state.items.player_count do
        local inv = state.items.player_inventory[i]
        if state.items.player_select[i].activated and inv.health > 0 then
            local p = put(194, MASK.PLAYER, 2 + i, 100)
            p.inventory, p.health, p.slot = inv, inv.health, i
            players[i] = p
        end
    end
end

-- What is the machine's own and not the run's: the pet from its player's options, and what mods make
-- of how far its player's save has got (Mama Tunnel at a transition, whom a coffin sets free).
local function ownThings(tunnel)
    builtFrom = tunnel and { savegame.shortcuts } or { settings[20], savegame.characters }
    if tunnel then
        put(ENT_TYPE.MONS_MARLA_TUNNEL + savegame.shortcuts, MASK.MONSTER, 10, 100)
    else
        put(ENT_TYPE.MONS_PET_DOG + settings[20], MASK.MONSTER, 4, 100)
        put(ENT_TYPE.ITEM_COFFIN + savegame.characters, MASK.ITEM, 5, 100)
    end
end

local function buildFloor()
    all, order, players = {}, {}, {}
    streams[0][1] = streams[0][1] ~ everything()
    local from = (modRun or 0)
    for i = 1, 6 do
        put(ENT_TYPE.FLOOR_GENERIC, MASK.FLOOR, 5 + draw(0) % 20, 90 + draw(1) % 20)
    end
    for i = 1, 4 do
        put(ENT_TYPE.ITEM_ROCK, MASK.ITEM, 3 + (draw(2) + from) % 30, 100)
    end
    ownThings(false)
    theParty()
end

EXIT = 22 -- as soon as every living spelunker stands here with the door held

local function reset()
    for i = 1, 4 do
        local fresh = inventory()
        for k, v in pairs(fresh) do state.items.player_inventory[i][k] = v end
    end
    for _, f in ipairs({ "level_count", "time_total", "time_last_level", "shoppie_aggro", "shoppie_aggro_next",
        "kali_favor", "damage_taken", "money_shop_total" }) do state[f] = 0 end
    state.quests.van_horsing_state = 0
    state.quest_flags = state.quest_flags & ~1
end

local function load()
    if fire(ON.PRE_LOAD_SCREEN) == true then
        state.loading, state.pause = FADE.NONE, state.pause & ~2
        return
    end
    levelTimers = {}
    local from, to = state.screen, state.screen_next
    lastLoad = { from = from, to = to, at = { state.world_next, state.level_next, state.theme_next } }
    loads = loads + 1
    if from == SCREEN.LEVEL then fire(ON.PRE_LEVEL_DESTRUCTION) end
    state.screen_last, state.screen = from, to
    if to ~= SCREEN.LEVEL and to ~= SCREEN.TRANSITION then all, order, players = {}, {}, {} end
    if to == SCREEN.LEVEL then
        busyMs = loadMs or 0
        if state.quest_flags & 1 ~= 0 then reset() end
        if from == SCREEN.TRANSITION and not warped then
            -- a walk through the door
            if state.world_next ~= state.world then draw(3) end
            draw(4)
            state.level_count = state.level_count + 1
            state.time_last_level = state.time_level
            state.shoppie_aggro = state.shoppie_aggro_next
        else
            -- a warp, or from anywhere else: the seed's alone, whatever this game has rolled before
            for c = 0, 9 do streams[c] = { seedA + c, seedB * (c + 1) } end
        end
        warped = false
        seedB = seedB + seedA
        for c = 0, 2 do streams[c][2] = streams[c][2] ~ (seedA * (c + 3) + seedB) end
        state.world, state.level, state.theme = state.world_next, state.level_next, state.theme_next
        state.time_level = 1
        fire(ON.PRE_LEVEL_GENERATION)
        buildFloor()
        fire(ON.POST_LEVEL_GENERATION)
    elseif to == SCREEN.TRANSITION then
        pressed = {}
        local w, l = state.world, state.level
        state.world_next, state.level_next = w, l + 1
        if l == 4 then state.world_next, state.level_next = w + 1, 1 end
        state.theme_next = state.world_next
        for i = 1, 4 do
            local inv = state.items.player_inventory[i]
            inv.collected_money_total = inv.collected_money_total + inv.money
            inv.money = 0
            if players[i] ~= nil then inv.health = math.max(0, players[i].health) end
        end
        all, order, players = {}, {}, {}
        ownThings(true)
        theParty()
    elseif to == SCREEN.CAMP then
        state.world, state.level, state.theme = 1, 1, THEME.BASE_CAMP
        state.time_level = 1
        busyMs = campMs or 0
    end
    fire(ON.POST_LOAD_SCREEN)
    state.loading, state.fade_timer = FADE.IN, 8
end

local function leaveFor(screen)
    state.screen_next, state.loading, state.fade_timer = screen, FADE.OUT, 8
end

-- The real one holds the world by this pause (2) from the start of a load on, and takes it down itself only when the screen has faded in. If that fade is
-- cut off, the world stands for good. The same pause without a load is a mod's own. The update that ends that fade is a frame of the world already. (So the logs of
-- dev9 have it: a floor begins with its time at 1, and it was at 2 as the gate came to its first frame. Nobody has looked at it in the game itself: `fadeStands` is without.)
local function tick()
    if state.loading ~= FADE.NONE then state.pause = state.pause | 2 end
    if state.loading == FADE.OUT then
        state.fade_timer = state.fade_timer - 1
        if state.fade_timer <= 0 then state.loading = FADE.LOAD end
        if state.loading == FADE.LOAD and loadsAtOnce then load() end
        return
    elseif state.loading == FADE.LOAD then
        load()
        return
    elseif state.loading == FADE.IN then
        state.fade_timer = state.fade_timer - 1
        if state.fade_timer > 0 then return end
        state.loading, state.pause = FADE.NONE, state.pause & ~2
        if fadeStands or state.pause & ~4 ~= 0 then return end
    elseif state.pause & ~4 ~= 0 then
        return
    end
    local slots = state.player_inputs.player_slots
    if state.screen == SCREEN.LEVEL then
        state.time_level = state.time_level + 1
        state.time_total = state.time_total + 1
        local alive, there = 0, 0
        for i = 1, 4 do
            local p = players[i]
            if p ~= nil and p.health > 0 then
                local b = slots[i].buttons_gameplay
                p.velocityx = (b & INPUTS.RIGHT ~= 0 and 0.1 or 0) - (b & INPUTS.LEFT ~= 0 and 0.1 or 0)
                -- (rounded, as a check is about steps of 0.1 just like these, and one that was put
                -- in its place may be off in the last digit)
                p.x = math.floor((p.x + p.velocityx) * 1000 + 0.5) / 1000
                if b & INPUTS.BOMB ~= 0 and p.inventory.bombs > 0 and draw(6) % 3 == 0 then
                    p.inventory.bombs = p.inventory.bombs - 1
                end
                if b & INPUTS.DOWN ~= 0 then p.health = 0; p.inventory.health = 0
                    p.inventory.time_of_death = state.time_total end
                if b & INPUTS.WHIP ~= 0 then p.inventory.money = p.inventory.money + 1 + draw(7) % 5 end
                alive = alive + 1
                if p.x >= EXIT and b & INPUTS.DOOR ~= 0 then there = there + 1 end
            end
        end
        lying = alive == 0 and (lying or 0) + 1 or 0
        if lying > (wipeFrames or 0) then -- (the real engine takes a few seconds; a test sets it)
            leaveFor(SCREEN.DEATH)
        elseif there > 0 then
            exits = (exits or 0) + 1
            leaveFor(SCREEN.TRANSITION)
        end
    elseif state.screen == SCREEN.TRANSITION then
        for i = 1, state.items.player_count do
            if slots[i].buttons_gameplay & INPUTS.JUMP ~= 0 then leaveFor(SCREEN.LEVEL); break end
        end
    elseif state.screen == SCREEN.CAMP then
        state.time_level = state.time_level + 1
    end
end

ticks, held, nested = 0, 0, 0
--- The engine's own count of frames, one for each time round its loop. It stands as long as a screen fades (PAUSE.FADE) and in the ankh's scene, and in an update that a
--- script asks for (update_state).
local frameNo = 0
function get_frame() return frameNo end
--- What Overlunky does for a script at the end of every update, a held one too (LuaBackend::update): it goes once through all of its callbacks, and runs each whose event has
--- come since it did so last. Nobody sends ON.LEVEL, ON.FRAME, ON.LOADING and the like. It looks at the state for each of them anew, so what one puts back the next
--- ones do not hear of.
local was = { screen = SCREEN.MENU, loading = FADE.NONE, time_level = 0, frame = 0, reset = 0 }
local function isNew() return state.loading == FADE.IN and was.loading ~= FADE.IN end
local COMES = {
    [ON.LEVEL] = function() return state.screen == SCREEN.LEVEL and isNew() and state.time_level <= 1 end,
    [ON.CAMP] = function() return state.screen == SCREEN.CAMP and isNew() and state.time_level == 1 end,
    [ON.START] = function() return state.screen == SCREEN.LEVEL and isNew() and state.time_level <= 1 and state.level_count == 0 end,
    [ON.FRAME] = function() return state.screen == SCREEN.LEVEL and state.time_level ~= was.time_level end,
    [ON.GAMEFRAME] = function() -- (one for each frame that it has counted, and also in an update that our gate holds)
        return state.pause == 0 and frameNo ~= was.frame and state.screen >= SCREEN.CAMP and state.screen <= SCREEN.DEATH
    end,
    [ON.SCREEN] = function() return state.screen ~= was.screen end,
    [ON.LOADING] = function() return state.loading > 0 and state.loading ~= was.loading end,
    [ON.RESET] = function() return state.quest_flags & 1 > 0 and was.reset == 0 end,
}
for _, name in ipairs({ "MENU", "TRANSITION", "DEATH", "SPACESHIP", "WIN", "CREDITS", "SCORES", "CONSTELLATION", "RECAP" }) do
    COMES[ON[name]] = function() return false end
end
local walk, madeFor = {}, {}
local function scripts()
    runTimers(globalTimers, frameNo)
    if madeFor[1] ~= registered or madeFor[2] ~= backwards or madeFor[3] ~= mixed or madeFor[4] ~= late or madeFor[5] ~= leads then
        walk, madeFor = {}, { registered, backwards, mixed, late, leads }
        for event in pairs(COMES) do
            for _, cb in ipairs(callbacks[event] or {}) do walk[#walk + 1] = cb end
        end
        table.sort(walk, comesFirst)
    end
    local outer = fresh
    fresh = {}
    for _, list in ipairs({ walk, fresh }) do -- (a new one is at the end nearly always. With `mixed` it has come too late)
        local i = 1
        while i <= #list and not (list == fresh and mixed ~= nil) do
            local cb = list[i]
            local comes = not cb.cleared and COMES[cb.event]
            if comes and (comes() or cb.event == state.screen and state.screen ~= was.screen) then
                local ok, r = pcall(cb.fn)
                if not ok then errors[#errors + 1] = "callback " .. cb.event .. ": " .. tostring(r) end
            end
            i = i + 1
        end
    end
    fresh = outer
    runTimers(levelTimers, state.time_level)
    was = { screen = state.screen, loading = state.loading, time_level = state.time_level, frame = frameNo, reset = state.quest_flags & 1 }
end
local function update()
    if fire(ON.PRE_UPDATE) == true then
        held = held + 1
        fire(ON.BLOCKED_UPDATE)
        if not deafWhenHeld then scripts() end -- (Overlunky's does. A test's, in case another one does not)
        return
    end
    ticks = ticks + 1
    clock = clock + (costMs or 0)
    tick()
    if afterTick ~= nil then afterTick() end -- a test's: before anybody's POST_UPDATE
    fire(ON.POST_UPDATE)
    if anotherScript ~= nil then anotherScript() end -- a test's: somebody else's script, whose turn is before ours
    scripts()
end
--- Overlunky's: a whole update, from inside one.
function update_state() nested = nested + 1; update() end
--- One rendered frame. (A display that is faster than the game draws several for each update: `pictures`.)
pictures = 1
local drawn = 0
function frame(ms)
    clock = ms
    if busyMs > 0 then busyMs = busyMs - 17; return end
    drawn = drawn + pictures
    while drawn >= 1 do
        drawn = drawn - 1
        fire(ON.GUIFRAME, setmetatable({}, { __index = function() return function() return 0, 0 end end }))
    end
    local slot = state.player_inputs.player_slots[1]
    slot.buttons, slot.buttons_gameplay = pad, pad
    if state.pause & 0x22 == 0 then frameNo = frameNo + 1 end
    update()
end

-- The wire: sockets as Overlunky's UdpServer makes them. What nobody has read yet waits, 64 KB of it as on
-- Windows, and what comes after that is lost.
WINDOW, lostHere, sockets = 65536, 0, {}
local Socket = {}
Socket.__index = Socket
UdpServer = { new = function(_, host, port)
    assert(host:match("^%d+%.%d+%.%d+%.%d+$"), "Host not found.")
    local s = setmetatable({ host = host, port = port, open = true, fault = 0, first = 1, last = 0, held = 0 }, Socket)
    if host == "0.0.0.0" and port == 0 then
        s.port = newPort()
        sockets[s.port] = s
    end
    return s
end }
function Socket:address() return self.host .. ":" .. self.port end
function Socket:is_open() return self.open end
function Socket:last_error() return self.fault end
function Socket:close()
    self.open = false
    if sockets[self.port] == self then sockets[self.port] = nil end
end
function Socket:send(data, to)
    if not self.open then return -1 end
    sendOut(data, self.port, to)
    return #data
end
function Socket:read(fn)
    local came = self[self.first]
    if came == nil or not self.open then
        self.fault = 10035
        return -1
    end
    self[self.first], self.first, self.held = nil, self.first + 1, self.held - #came.data
    fn(came.data, came.from)
    return #came.data
end
function arrives(data, port, from)
    local s = sockets[port]
    if s == nil then
        if heard ~= nil then heard(data, from) end
    elseif s.held + #data > WINDOW then
        lostHere = lostHere + 1
    else
        s.last, s.held = s.last + 1, s.held + #data
        s[s.last] = { data = data, from = from }
    end
end
-- ...and what there was before them (`old_wire`, and packs before dev133)
heard = nil
function udp_listen(host, port, fn) heard = fn; return { port = port, open = function() return true end } end
function udp_send(host, port, data) sendOut(data, nil, host .. ":" .. port) end

DesyncLog = setmetatable({ event = function(fmt, ...)
    local line = select("#", ...) > 0 and string.format(fmt, ...) or fmt
    lines[#lines + 1] = "[" .. clock .. "] " .. line
    if line:sub(1, 6) == "ORDER:" then errors[#errors + 1] = line end -- (the engine has something else at the end of an update than src/determinism.lua makes out)
end }, { __index = function() return function() end end })
DesyncLog.earlyEvent = DesyncLog.event
MO_LOG = false
meta = { name = "Modded Online", version = "test" }
"""

# A hosted mod whose run is in its own memory: it follows the floors by the door the party
# leaves by, and only its adapter (ModHost's part) can say or set where it is. If there is a file for it, it
# also keeps what is reached in it, and goes by that. It begins its run anew as the game's flag for that goes up (ON.RESET), as real ones do,
# and may have another place in mind for that than 1-1 (`elsewhere`). Its callbacks and its dice go through src/determinism.lua, as src/modHost.lua has
# them. It rolls as its run begins (`rolled`), and for the floor that a run begins on if that is what it is
# for (`shuffles`: at which event). `sawIt`, `loadings`: how often it has seen that flag, and heard of a load. `watches`: an event at which it looks for the flag, to go
# `elsewhere` then. `ownMap`: it has an order of levels of its own, as HDmod has, and takes each load without that flag for the way out of the level. It says
# where that leads at this event. `deafTo` (to be set before it is hosted): it has no callback for that one. `told`: how far each load was as it heard of it
# (`state.loading`), and whether the flag was up. `toldWhere`: where the last one led then. `alsoHas` (to be set before it is hosted): registers more callbacks of it, with the mod's own `set_callback` and the rest of what it has (`env`).
HOSTED = r"""
modRun, resets, elsewhere, rolled, sawIt, loadings, told = 0, {}, nil, {}, 0, 0, {}
KEPT = "save.dat.some.mod.mo_kept"
ModHost = {
    hostedPacks = function() return { "some.mod" } end,
    captureRunState = function() return { ["some.mod"] = "run=" .. modRun } end,
    applyRunState = function(states)
        modRun = tonumber((states["some.mod"] or ""):match("run=(%d+)"))
        return { "some.mod: at " .. modRun }, true
    end,
    runStateDigest = function() return modRun end,
    reloadSaveData = function()
        reached = SaveShare.context("some.mod", ON.LOAD).load()
        return 1
    end,
    saveNow = function() SaveShare.context("some.mod", ON.SAVE).save(nil, reached) end,
}
function hostTheMod()
    local env = setmetatable({ set_callback = set_callback, clear_callback = clear_callback }, { __index = _G })
    Determinism.install(env, { active = function() return Network.isInRun() end })
    local set_callback, dice = env.set_callback, env.math.random
    if deafTo ~= nil then
        local all = set_callback
        set_callback = function(fn, event) if event ~= deafTo then return all(fn, event) end end
    end
    local function rollsForIt(event)
        if shuffles == event and state.screen ~= SCREEN.TRANSITION and state.screen_next == SCREEN.LEVEL then
            state.world_next, state.level_next = dice(2, 6), dice(1, 4)
            state.theme_next = state.world_next
        end
    end
    local function byItsMap(event)
        if ownMap == event and state.quest_flags & 1 == 0 and state.world == 1 and state.level == 1 and state.theme == THEME.DWELLING then
            state.world_next, state.level_next, state.theme_next = 2, 1, THEME.JUNGLE
        end
    end
    if getFile(KEPT) ~= nil then
        SaveShare.noteHosted("some.mod", { callbacks = { { api = "set_callback", event = ON.LOAD } } })
        ModHost.reloadSaveData()
        set_callback(function()
            reached = reached .. "."
            ModHost.saveNow()
        end, ON.TRANSITION)
    end
    set_callback(function()
        resets[#resets + 1], modRun = clock, 1
        rolled[#rolled + 1] = dice(1000000)
        if elsewhere ~= nil then state.world_next, state.level_next, state.theme_next, state.screen_next = table.unpack(elsewhere) end
    end, ON.RESET)
    for _, name in ipairs({ "GUIFRAME", "PRE_UPDATE", "BLOCKED_UPDATE", "GAMEFRAME", "LOADING" }) do
        set_callback(function()
            if watches ~= name or state.quest_flags & 1 == 0 or state.loading ~= FADE.OUT and state.loading ~= FADE.LOAD then return end
            state.world_next, state.level_next, state.theme_next, state.screen_next = table.unpack(elsewhere)
        end, ON[name])
    end
    set_callback(function() if state.quest_flags & 1 ~= 0 then sawIt = sawIt + 1 end end, ON.POST_UPDATE)
    set_callback(function()
        loadings = loadings + 1
        if state.loading == FADE.IN then return end
        told[#told + 1] = state.loading .. ":" .. (state.quest_flags & 1)
        toldWhere = state.world_next .. "-" .. state.level_next
        rollsForIt(ON.LOADING)
        byItsMap(ON.LOADING)
    end, ON.LOADING)
    set_callback(function()
        rollsForIt(ON.PRE_LOAD_SCREEN)
        byItsMap(ON.PRE_LOAD_SCREEN)
        if state.screen_next ~= SCREEN.LEVEL then return end
        if state.quest_flags & 1 ~= 0 then modRun = 1; return end
        modRun = modRun * 3 + (state.screen == SCREEN.TRANSITION and state.level or 100)
    end, ON.PRE_LOAD_SCREEN)
    if alsoHas ~= nil then alsoHas(set_callback, env) end
end
"""

WORLD = """function()
    local out = {}
    for _, uid in ipairs(get_entities_by(0, 0)) do
        local e = get_entity(uid)
        out[#out + 1] = string.format("%d@%.3f,%.3f/%d", e.type.id, e.x, e.y, e.health)
    end
    table.sort(out)
    for i = 1, state.items.player_count do
        local v = state.items.player_inventory[i]
        out[#out + 1] = string.format("p%d %d %d %d %d", i, v.bombs, v.ropes, v.money, v.collected_money_total)
    end
    out[#out + 1] = string.format("%d-%d lc%d tt%d q%d", state.world, state.level, state.level_count,
        state.time_total, state.quest_flags)
    return table.concat(out, " ")
end"""

def whose(port):
    """A game's number, from any port of its own: it takes another one for each connection."""
    return port if port is None or port < 30000 else 20000 + port % 10000


MODULES = ("determinism", "json", "netCore", "house", "saveShare", "inputSync", "eventSync", "serverReturn", "joins", "rollback", "logShip")
FRAME = 1000 / 60
CODES = ("ROOM", "ROOB", "ROOC", "ROOD", "ROOE", "ROOF", "ROOG", "ROOH")


class NotTaken(BaseException):
    """The relay turned away what a game sent, or had a fault of its own. This is no Exception: the relay catches those and
    goes on, and so would the test."""


class Strict:
    """In front of a relay's class: everything that comes to it was sent by a game, and all of it has to get through."""

    def refused(self, why, addr):
        raise NotTaken(f"the relay refused what a game sends: {why}")

    def datagram_received(self, data, addr):
        count = getattr(self, "count", {})  # (not before relay 1.0.36)
        failed = count.get("failed", 0)
        super().datagram_received(data, addr)
        if count.get("failed", 0) != failed:
            raise NotTaken("a fault of the relay's own. It has caught it, and the log has it")


class Relay(Strict, srv.ModdedOnlineServer):
    """The real relay on the room's clock, its socket the room's."""

    def __init__(self, room):
        super().__init__(dedicated=True)
        self.room = room
        self.gate.trusted.clear()  # with the limits of an address on the internet

    def send(self, addr, msg):
        self.room.post(addr, srv.packed(msg).decode("utf-8"))

    def new_room_code(self):
        """The same ones each time, so that two rooms can be compared. The real ones nobody can guess."""
        return next(c for c in CODES if c not in self.rooms)


class Game:
    VERSION = "test"  # of the build. "2.0.0" is one that was given out: the files for tests do nothing in it
    FADE = 8  # `warpFade`
    AT_ONCE = False  # `loadsAtOnce`
    FADE_STANDS = False  # `fadeStands`
    MIXED, BACKWARDS, LATE_FIRST = None, False, False  # `mixed` and `backwards`, from before anybody has registered anything, and `late`

    def __init__(self, room, port, server=False, files=None, hosted=False, pet=0, load_ms=0, odd=0, old_wire=False):
        """`port`: its number, and the port of its first connection. `old_wire`: a Playlunky without UdpServer."""
        self.room, self.port, self.server = room, port, server
        self.at_port, self.sockets = port, 0
        self.rt = rt = lupa.LuaRuntime(unpack_returned_tuples=True)
        g = rt.globals()
        g.petStyle, g.oddStreams = pet, odd
        g.sendOut = self.says
        g.newPort = self.new_port
        rt.execute(ENGINE)
        rt.execute(f'meta.version = "{self.VERSION}"')
        g.useGate((PACK / "src" / "util.lua").read_text(encoding="utf-8"))
        if old_wire:
            g.UdpServer = None
        g.loadMs, g.warpFade, g.loadsAtOnce, g.mixed, g.backwards = load_ms, self.FADE, self.AT_ONCE, self.MIXED, bool(self.BACKWARDS)
        g.fadeStands = bool(self.FADE_STANDS)
        for name, text in (files or {}).items():
            g.putFile(name, text)
        if server:
            g.putFile("mo_server.on", "")
        g.putFile("config.json", json.dumps({"serverHost": RELAY[0], "serverPort": RELAY[1], "listenPort": port,
                                             "playerName": f"port{port}"}))
        rt.execute("Mods = nil")
        if hosted:
            rt.execute(HOSTED)
        for name in MODULES:
            path = PACK / "src" / f"{name}.lua"
            if path.exists():
                rt.execute(path.read_text(encoding="utf-8").replace("\r\n", "\n"))
        if hosted:
            g.hostTheMod()
        rt.execute("""local from = set_callback(function() end, ON.GUIFRAME)
            EventSync.installRunResetWindow()
            if ServerReturn ~= nil then ServerReturn.installTail() end
            lastOnes = { from, set_callback(function() end, ON.GUIFRAME) }""")
        if self.LATE_FIRST:
            rt.execute("late = lastOnes")
        self.asked = {}
        self.tick = g.frame
        self.heard = rt.eval("arrives")
        self.look = rt.eval(WORLD)
        self.set_pad = rt.eval("function(v) pad = v end")
        self.clock = rt.eval("function() return clock end")
        # each game's own clock, since its launch. A player's id comes from it
        self.started = room.ms - 100 * (port % 97)
        g.clock = 100 * (port % 97)
        self.dead, self.port = False, port
        self.frozen_until = 0.0  # nothing runs until then, and its mail waits

    def __getitem__(self, expr):
        ask = self.asked.get(expr)
        if ask is None:
            ask = self.asked[expr] = self.rt.eval(f"function() return {expr} end")
        return ask()

    def new_port(self):
        self.sockets += 1
        self.at_port = self.port + 10000 * ((self.sockets - 1) % 5)
        return self.at_port

    def says(self, data, port=None, to="%s:%d" % RELAY):
        assert to == "%s:%d" % RELAY, to
        self.room.post(RELAY, data if isinstance(data, str) else str(data), port or self.port)

    def hear(self, data, port=None):
        self.heard(data, port or self.at_port, "%s:%d" % RELAY)

    def frame(self):
        now = int(self.room.ms - self.started)
        self.tick(now)
        used = self.clock() - now  # what it took to work out (costMs), and no frame meanwhile
        if used > 17:
            self.frozen_until = self.room.ms + used - 17

    @property
    def lines(self):
        return [str(v) for v in self.rt.globals().lines.values()]

    @property
    def said(self):
        return [str(v) for v in self.rt.globals().said.values()]

    @property
    def errors(self):
        return [str(v) for v in self.rt.globals().errors.values()]

    @property
    def at(self):
        s, f = self["InputSync.position()"]
        return int(s), int(f)

    def world(self):
        """Everything on the floor, and what the engine carries, as one comparable thing."""
        return self.look()


class Room:
    """A relay, a simulation server and its players, on one clock."""

    LATENCY = 20  # ms each way
    SLOWER = {}  # port of a game: so much more to it

    def __init__(self, monkeypatch, players=2, hosted=False, server_files=None, player_files=None, lose=None,
                 server_load_ms=0, seed=1):
        self.ms, self.mail, self.count = 0.0, [], 0
        monkeypatch.setattr(srv, "now", lambda: 1000.0 + self.ms / 1000)
        # the same seeds in the same order, room after room
        monkeypatch.setattr(srv.random, "getrandbits", random.Random(seed).getrandbits)
        self.lose = lose
        self.relay = Relay(self)
        self.hosted, self.server_files = hosted, dict(server_files or {})
        self.server_load_ms = server_load_ms
        self.games: dict[int, Game] = {}
        self.players: list[Game] = []
        self.play = lambda n, game: 0
        self.sim_port = 21000
        self.sim = self.add_server()
        self.until(lambda: self.relay.rooms, 5)
        self.code = next(iter(self.relay.rooms))
        for n in range(1, players + 1):
            self.add_player(n, player_files)
        self.until(lambda: all(p["state.screen"] == 11 for p in [*self.players, self.sim])
                   and self.room.sim.at == "camp", 20)

    @property
    def room(self):
        return self.relay.rooms[self.code]

    def add_server(self, files=None, **more):
        self.sim_port += 1
        g = Game(self, self.sim_port, server=True, files=dict(self.server_files, **(files or {})), hosted=self.hosted,
                 odd=5, **{"load_ms": self.server_load_ms, **more})
        self.games[self.sim_port] = g
        return g

    def add_player(self, n, files=None, **more):
        g = Game(self, 22000 + n, files=files, hosted=self.hosted, pet=n, **more)
        self.games[22000 + n] = g
        self.players.append(g)
        self.run(0.1)
        g.rt.execute(f'Network.config.serverHost, Network.config.serverPort = "{RELAY[0]}", {RELAY[1]}')
        g.rt.execute(f'Network.room = "{self.code}"; Network.connect({{ t = "join", room = "{self.code}" }})')
        self.until(lambda: g["Network.slot"] == n, 5)
        g.rt.execute("warp(1, 1, THEME.BASE_CAMP)")
        return g

    def post(self, addr, data, port=None):
        """`lose` gets the numbers of the games, whichever ports they have now."""
        to = (addr[0], whose(addr[1]))
        if self.lose is not None and self.lose(to, data, whose(port)):
            return
        self.count += 1
        heapq.heappush(self.mail, (self.ms + self.LATENCY + self.SLOWER.get(to[1], 0), self.count, addr, data, port))

    def deliver(self, addr, data):
        """To the game whose port that is. One that it had before is closed."""
        game = self.games.get(whose(addr[1]))
        if game is not None and not game.dead and game.at_port == addr[1]:
            game.hear(data, addr[1])

    def step(self):
        self.ms += FRAME
        while self.mail and self.mail[0][0] <= self.ms:
            _, _, addr, data, port = heapq.heappop(self.mail)
            if addr == RELAY:
                self.relay.datagram_received(data.encode("utf-8"), ("127.0.0.1", port))
            else:
                self.deliver(addr, data)
        if self.count % 3 == 0:
            for room in list(self.relay.rooms.values()):
                self.relay.tick_room(room)
        for n, game in enumerate(self.players, start=1):
            if not game.dead:
                game.set_pad(self.play(n, game))
        for game in list(self.games.values()):
            if not game.dead and self.ms >= game.frozen_until:
                game.frame()

    def run(self, seconds):
        end = self.ms + seconds * 1000
        while self.ms < end:
            self.step()

    def until(self, what, seconds=30):
        end = self.ms + seconds * 1000
        while not what():
            assert self.ms < end, "did not happen: " + self.story()
            self.step()

    def story(self):
        out = [f"t={self.ms / 1000:.1f}"]
        for name, g in [*((f"p{i}", p) for i, p in enumerate(self.players, 1)), ("sim", self.sim)]:
            out.append(f"{name}: at {g.at} screen {g['state.screen']} loading {g['state.loading']} host "
                       f"{g['Network.runHostSlot']} phase {g['Network.phase']} errors {g.errors[-3:]}\n   "
                       + "\n   ".join(g.lines[-STORY:]))
        return "\n".join(out)

    def start(self):
        """The host presses the button at the camp's door."""
        host, play = self.players[0], self.play
        for p in self.players:
            p.rt.execute("Network.setReady(true, 194)")
        self.run(0.2)
        host.rt.execute("atTheDoor()")
        self.play = lambda n, game: 32 if game is host else play(n, game)
        self.until(lambda: self.room.started, 20)
        self.play = play
        self.until(lambda: all(p["state.screen"] == 12 for p in self.players), 20)

    def kill_server(self):
        """Its game is gone, with everything it had in memory. The pack folder is not."""
        self.sim.dead = True
        kept = self.sim.rt.eval("getFile('mo_server_id.txt')")
        if kept is not None:
            self.server_files["mo_server_id.txt"] = kept

    def start_server_again(self, **more):
        self.sim = self.add_server(**more)
        return self.sim

    def check(self):
        for g in [*self.players, self.sim]:
            assert not g.errors, g.errors[:5]
        self.nobody_waits_for_nobody()

    def nobody_waits_for_nobody(self):
        """A run with nobody in it has no end, and everybody in the camp waits for its next door."""
        for room in self.relay.rooms.values():
            assert not room.started or any(not c.sim for c in room.in_run()), "a run is on with nobody in it"


STORY = 14  # lines of each log that a failure shows
SLOW = 300  # frames that everyone waits at the start of a floor: two checks and a bit


def walk(n, game):
    """Go right to the door and through it, on a little way of one's own."""
    screen = game["state.screen"]
    s, f = game.at
    if screen == 13:
        return 1 if f > 80 else 0
    if screen != 12:
        return 0
    if (f // 40 + n + s) % 7 == 0 or f < SLOW:
        return 0
    x = game[f"players[{n}] ~= nil and players[{n}].x or 0"]
    return 512 | (32 if x >= 22 else 0) | (2 if f % 50 == n else 0) | (4 if f % 70 == n * 3 else 0)
