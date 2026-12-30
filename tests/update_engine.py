"""A small game that tells a script what has come exactly as Spelunky 2 with Overlunky does.

One update of the real one (`StateUpdate` in Overlunky's state.cpp, `LuaBackend::update` in lua_backend.cpp): ON.PRE_UPDATE, the game's own update with any load
inside it, ON.POST_UPDATE (or ON.BLOCKED_UPDATE if somebody holds it), and then every script goes once through ALL of its callbacks and runs each whose event has come
since the last time it did. Nobody sends ON.LEVEL, ON.START, ON.FRAME and the like. After that a picture is drawn (ON.GUIFRAME).

A mod runs in here by itself (as a pack of its own), or hosted by Modded Online, alone or in a room. By itself its callbacks run in the order in which it registered
them. For our own script the engine can keep them in any order, which is what its hash map comes to (`order`).

Not a test itself. tests/test_frame_on_floors.py and tests/test_end_of_an_update.py use it.
"""

from __future__ import annotations

import pathlib
import random

import lupa

PACK = pathlib.Path(__file__).resolve().parent.parent
CALLBACKS = (PACK / "src" / "callbacks.lua").read_text(encoding="utf-8")
DETERMINISM = (PACK / "src" / "determinism.lua").read_text(encoding="utf-8")

ENGINE = r"""
SCREEN = { LOGO = 0, INTRO = 1, PROLOGUE = 2, TITLE = 3, MENU = 4, OPTIONS = 5, CAMP = 11, LEVEL = 12, TRANSITION = 13, DEATH = 14, SPACESHIP = 15, WIN = 16,
    CREDITS = 17, SCORES = 18, CONSTELLATION = 19, RECAP = 20, ARENA_MATCH = 26 }
ON = { GUIFRAME = 100, FRAME = 101, SCREEN = 102, START = 103, LOADING = 104, RESET = 105, GAMEFRAME = 108, PRE_LEVEL_GENERATION = 110, POST_LEVEL_GENERATION = 112,
    PRE_LOAD_LEVEL_FILES = 113, PRE_LOAD_SCREEN = 134, POST_LOAD_SCREEN = 135, PRE_UPDATE = 145, POST_UPDATE = 146, BLOCKED_UPDATE = 173 }
for name, number in pairs(SCREEN) do ON[name] = ON[name] or number end
local SCREEN = SCREEN -- (a test can take the names away from the scripts)
FADE = { NONE = 0, OUT = 1, LOAD = 2, IN = 3 }
ENT_TYPE, MASK = {}, {}
state = { screen = SCREEN.MENU, screen_last = 3, loading = 0, pause = 0, time_level = 0, time_total = 0, level_count = 0, quest_flags = 0, world = 1, level = 1, theme = 17 }
function get_local_state() return state end
frameNo, isHeld, errors = 100, false, {}
function get_frame() return frameNo end
function get_ms() return frameNo * 16 end
function PackPath(rest) return "nowhere/" .. rest end
function get_adventure_seed() return 11, 12 end
-- the engine's streams: whoever draws moves them on
streams = 1
function seed_prng(seed) streams = seed end
prng = { get_pair = function() return streams, streams end, set_pair = function(_, _, a) streams = a end,
    random = function() streams = (streams * 6364136223846793005 + 1442695040888963407); return (streams >> 33) % 1000 end }

local callbacks, cleared, nextId, current = {}, {}, 0, nil
order = function(ids) return ids end -- in which order the engine goes through them
misses = false                       -- one that is registered while it does is not reached any more
function set_callback(fn, event)
    nextId = nextId + 1
    callbacks[nextId] = { fn = fn, event = event }
    return nextId
end
function clear_callback(id) cleared[id or current] = true end
--- One that the engine has kept, and lets run again. (The gate in src/modHost.lua, while a rollback may still go back to when it was there.)
function keep_after_all(id) cleared[id] = nil end

--- Has this event come? Word for word LuaBackend::update.
local was = { screen = -1, loading = 0, time_level = 0, frame = 0, reset = 0 }
silentOn = nil -- (an event that this engine keeps to itself)
local function due(event)
    if event == silentOn then return false end
    local new = state.loading ~= was.loading and state.loading == 3 and state.screen_last ~= SCREEN.OPTIONS
    if event == state.screen and state.screen ~= was.screen and state.screen_last ~= SCREEN.OPTIONS then return true
    elseif event == ON.LEVEL then return state.screen == SCREEN.LEVEL and new and state.time_level <= 1
    elseif event == ON.CAMP then return state.screen == SCREEN.CAMP and new and state.time_level == 1
    elseif event == ON.FRAME then return state.time_level ~= was.time_level and state.screen == SCREEN.LEVEL
    elseif event == ON.GAMEFRAME then
        return state.pause == 0 and frameNo ~= was.frame
            and (state.screen >= SCREEN.CAMP and state.screen <= SCREEN.DEATH or state.screen == SCREEN.ARENA_MATCH)
    elseif event == ON.SCREEN then return state.screen ~= was.screen
    elseif event == ON.START then return state.screen == SCREEN.LEVEL and state.level_count == 0 and new and state.time_level <= 1
    elseif event == ON.LOADING then return state.loading > 0 and state.loading ~= was.loading
    elseif event == ON.RESET then return state.quest_flags & 1 > 0 and state.quest_flags & 1 ~= was.reset
    end
    return false
end

local function run(id)
    local outer = current
    current = id
    local ok, ret = pcall(callbacks[id].fn)
    current = outer
    if not ok then errors[#errors + 1] = tostring(ret) end
    return ok and ret == true
end
--- Once through all of them, and through what is put there meanwhile.
local function through(isDue)
    local ids, last, any = {}, nextId, false
    for id = 1, last do if callbacks[id] ~= nil then ids[#ids + 1] = id end end
    for _, id in ipairs(order(ids)) do
        if callbacks[id] ~= nil and not cleared[id] and isDue(callbacks[id].event) then any = run(id) or any end
    end
    if misses then return any end
    local id = last + 1
    while id <= nextId do
        if not cleared[id] and isDue(callbacks[id].event) then any = run(id) or any end
        id = id + 1
    end
    return any
end
function tell(event) return through(function(e) return e == event end) end

--- The end of an update.
local function scripts()
    for id in pairs(cleared) do callbacks[id] = nil end
    cleared = {}
    through(due)
    was = { screen = state.screen, loading = state.loading, time_level = state.time_level, frame = frameNo, reset = state.quest_flags & 1 }
    if anotherScript ~= nil then anotherScript() end -- (each script has its turn, and its own `was`)
end

--- One update. `inside`: what the game does in it, if it isn't a frame like any other. `held`: our gate holds it.
local function one(inside, held)
    isHeld, updateNo = held == true, (updateNo or 0) + 1
    if tell(ON.PRE_UPDATE) or isHeld then
        tell(ON.BLOCKED_UPDATE)
    else
        if inside ~= nil then
            inside()
        elseif state.pause == 0 then
            state.time_level, state.time_total = state.time_level + 1, state.time_total + 1
        end
        tell(ON.POST_UPDATE)
        if afterOurs ~= nil then afterOurs() end -- (another script's ON.POST_UPDATE)
    end
    scripts()
end
--- What is in a save of the game: its own state, and what each script compares with.
function save_state()
    local kept = {}
    for k, v in pairs(state) do kept[k] = v end
    return { kept, was, frameNo }
end
function load_state(kept)
    for k, v in pairs(kept[1]) do state[k] = v end
    was, frameNo = kept[2], kept[3]
end
function update(inside, held)
    if state.pause & 0x22 == 0 then frameNo = frameNo + 1 end -- (the engine's own count stands still in a fade, PAUSE.FADE, and in the ankh's scene)
    one(inside, held)
    if pictures ~= false then tell(ON.GUIFRAME) end
end
--- The one that a script can call: in the middle of another, and in the same frame of the engine.
function update_state()
    local outer = isHeld
    one(nested)
    isHeld = outer
end
function updates(n)
    for i = 1, n do
        update()
        if inARoom and i % 2 == 0 then update(nil, true) end -- the gate holds the game for the others' input
    end
end
--- A load as the game goes about it: it holds the world while the screen fades out, loads in the middle of an update, and lets the world go once the new one has faded in.
--- `count`: how many floors there were before this one. `at`: 0 on a floor that opens with a scene. `moves`: the update that lets go moves the time on as well.
function go(screen, count, at, moves)
    update(function() state.loading, state.pause = 1, 2 end)
    update(function() end)
    update(function() state.loading = 2 end)
    update(function()
        tell(ON.PRE_LOAD_SCREEN)
        state.screen_last, state.screen = state.screen, screen
        if screen ~= SCREEN.OPTIONS and state.screen_last ~= SCREEN.OPTIONS then
            state.time_level = at or 1
            if screen == SCREEN.LEVEL then
                state.level_count = count or 1
                tell(ON.PRE_LOAD_LEVEL_FILES); tell(ON.PRE_LEVEL_GENERATION); tell(ON.POST_LEVEL_GENERATION)
            end
        end
        tell(ON.POST_LOAD_SCREEN)
        state.quest_flags = state.quest_flags & ~1
        state.loading = 3
    end)
    for _ = 1, 3 do update(function() end) end
    update(function()
        state.loading, state.pause = 0, screen == SCREEN.OPTIONS and 1 or 0
        if moves and state.pause == 0 then state.time_level, state.time_total = state.time_level + 1, state.time_total + 1 end
    end)
end
function restart(count)
    update(function() state.quest_flags, state.loading, state.pause = state.quest_flags | 1, 1, 2 end)
    go(SCREEN.LEVEL, count or 0)
end
function pauses(n)
    update(function() state.pause = 1 end)
    for _ = 2, n do update() end
    update(function() state.pause = 0; state.time_level, state.time_total = state.time_level + 1, state.time_total + 1 end)
end
--- Everywhere that a run can lead, and some places where it can't.
function aTour(moves)
    for run = 1, 2 do
        go(SCREEN.CAMP); updates(3)
        go(SCREEN.LEVEL, 0, 1, moves); updates(5); pauses(3); updates(2)
        go(SCREEN.TRANSITION); updates(3)
        go(SCREEN.LEVEL, 1, 0, moves); updates(3); go(SCREEN.OPTIONS); updates(2); go(SCREEN.LEVEL); updates(4)
        go(SCREEN.LEVEL, 2, 1, moves); updates(4) -- (straight from one floor to another)
        go(SCREEN.DEATH); updates(3)
        restart(); updates(4)
        go(SCREEN.LEVEL, 1, state.time_level); updates(2) -- (this one begins at the time at which the last one ended)
        go(SCREEN.WIN); updates(2); go(SCREEN.CREDITS); updates(1); go(SCREEN.SCORES); updates(2)
        go(SCREEN.SPACESHIP); updates(1); go(SCREEN.CONSTELLATION); updates(1); go(SCREEN.RECAP); updates(1)
        go(SCREEN.CAMP); updates(2); go(SCREEN.ARENA_MATCH); updates(4)
    end
end

--- Somebody's script sends the game elsewhere. Not as in `go`, in the middle of an update: in the first picture after one, or as the next begins (`booked`). By itself there
--- is nobody who would, so it is just done.
function doBooked()
    local restarts = booked
    booked = nil
    if restarts == nil then return end
    state.loading, state.pause = 1, 2
    if restarts then state.quest_flags = state.quest_flags | 1 end
end
function leaves(restarts)
    if inARoom ~= nil and pictures ~= false then booked = restarts == true end
    update()
    if inARoom == nil then booked = restarts == true; doBooked() elseif pictures == false then booked = restarts == true end
end
--- ...and that everywhere in a run.
function aTourOfWarps()
    go(SCREEN.CAMP); updates(2)
    for run = 1, 2 do
        leaves(true); go(SCREEN.LEVEL, 0); updates(3)
        leaves(); go(SCREEN.TRANSITION); updates(2); go(SCREEN.LEVEL, 1); updates(2)
        leaves(true); go(SCREEN.LEVEL, 0, 0); updates(2)
        leaves(); go(SCREEN.CAMP); updates(2)
    end
end

--- What the mod has heard, as { update, what, event, screen, time, loading }.
heard = {}
--- What a mod is loaded with. `how`: "by itself", or hosted: "alone" or "in a room".
function sandbox(how)
    if how ~= "by itself" then inARoom = how == "in a room" end
    env = setmetatable({}, { __index = _G })
    local hosts = Callbacks
    local set, clear = function(...) return set_callback(...) end, function(...) return clear_callback(...) end
    if hosts ~= nil then -- as modHost has it: not as one of ours
        set, clear = function(fn, event) return hosts.rawSetCallback(hosts.hosted(fn, "ON " .. event), event) end, hosts.rawClearCallback
    end
    env.set_callback = function(fn, event) return set(fn, event) end
    env.clear_callback = function(id) if id == nil then return clear() end return clear(id) end
    if how ~= "by itself" then
        control = Determinism.install(env, { packDir = "some.mod", active = function() return inARoom end, heldFrame = function() return isHeld end })
    end
    env.hears = function(what, event)
        heard[#heard + 1] = string.format("%d|%s|%s|%d|%d|%d", updateNo or 0, what, event or "", state.screen, state.time_level, state.loading)
    end
end
function load_mod(source, name)
    assert(load(source, "@C:/Games/Spelunky 2/Mods/Packs/some.mod/" .. (name or "main.lua"), "t", env))()
end
"""

HOW = ["alone", "in a room"]

#: The orders in which the engine's map can come to go through a script's callbacks.
ORDERS = {
    "as registered": "",
    "backwards": "order = function(ids) local new = {}; for i = #ids, 1, -1 do new[#new + 1] = ids[i] end; return new end",
    "the late ones first": """order = function(ids)
        local new = {}
        for i = #ids // 2 + 1, #ids do new[#new + 1] = ids[i] end
        for i = 1, #ids // 2 do new[#new + 1] = ids[i] end
        return new
    end""",
    "mixed": """order = function(ids)
        local new = { table.unpack(ids) }
        table.sort(new, function(a, b) return (a * 2654435761) % 4294967296 < (b * 2654435761) % 4294967296 end)
        return new
    end; misses = true""",
}


#: The log. In ordinary play there is nothing in it about what the game did otherwise than we thought.
LOGS = "lines = {}; DesyncLog = { event = function(text, ...) lines[#lines + 1] = string.format(text, ...) end };"


def said(rt):
    return [str(line) for line in rt.globals().lines.values() if str(line).startswith("ORDER: ")]


def game(how, mod, order="as registered", ours="", registry=True):
    """`ours`: callbacks of our own that are registered before the mod is loaded. `registry`: with what all of ours run in, src/callbacks.lua."""
    rt = lupa.LuaRuntime(unpack_returned_tuples=True)
    rt.execute(ENGINE)
    if how != "by itself":
        rt.execute(ORDERS[order])
        if registry:
            rt.execute(CALLBACKS)
        rt.execute(DETERMINISM)
        rt.execute(ours)
    rt.execute(LOGS)
    rt.eval("sandbox")(how)
    rt.eval("load_mod")(mod)
    rt.execute("for _ = 1, 2 do update(function() end) end; heard, lines = {}, {}") # (the main menu, where nobody is in a room yet)
    return rt


def heard(rt):
    return [tuple(int(v) if v.lstrip("-").isdigit() else v for v in str(line).split("|")) for line in rt.globals().heard.values()]


def errors(rt):
    return [str(e) for e in rt.globals().errors.values()]


def tour(how, mod, order="as registered", moves=False, ours="", registry=True):
    rt = game(how, mod, order, ours, registry)
    rt.execute(f"aTour({str(moves).lower()})")
    assert errors(rt) == [] and said(rt) == []
    return heard(rt)


#: Who begins a load outside of an update: one of ours or of the mod's own, for a picture or for an update.
WARPS = {
    "ours, for a picture": 'set_callback(doBooked, ON.GUIFRAME)',
    "ours, for an update": 'set_callback(doBooked, ON.PRE_UPDATE); pictures = false',
    "our gate": 'Determinism.head(ON.PRE_UPDATE, "gate", doBooked); pictures = false',
    "the mod, for a picture": "",
    "the mod, for an update": "pictures = false",
}


def tour_of_warps(how, mod, who="our gate", order="as registered"):
    if who.startswith("the mod"):
        mod += "\nset_callback(doBooked, ON.%s)" % ("GUIFRAME" if who.endswith("picture") else "PRE_UPDATE")
    rt = game(how, mod, order, WARPS[who])
    rt.execute("aTourOfWarps()")
    assert errors(rt) == [] and said(rt) == []
    return heard(rt)


def by_update(lines):
    """What was heard, without the number of the update it was heard in: a room has some more of them, which the gate holds. One list for each update."""
    updates = {}
    for number, *rest in lines:
        updates.setdefault(number, []).append(tuple(rest))
    return list(updates.values())


def way_out_last(lines):
    """In a room a restart, and the way out of a screen, come after everything else that comes in that update, in this order. (Neither is so by itself.)"""
    def last(line):
        _, event, _, _, loading = line
        return 1 if event == "RESET" else 2 if event == "LOADING" and loading in (1, 2) else 0
    return [sorted(update, key=last) for update in by_update(lines)]


#: A callback for one event that says that it has run, as `hears` keeps it.
def says(what, event, more=""):
    return f'set_callback(function() hears("{what}", "{event}"); {more} end, ON.{event})\n'


ANY = """
local ids, plan, made = {}, ..., 0
local function add(n)
    if made == 40 then return end -- (or one that puts itself there would never end)
    made = made + 1
    local calls, one = 0, plan[n]
    ids[n] = set_callback(function()
        hears(n, one.event)
        -- (what it does while somebody restarts or leaves decides who hears of that, and there a room has another order)
        if state.loading == 1 or state.loading == 2 or state.quest_flags & 1 == 1 then return end
        calls = calls + 1
        local act = one[calls]
        if act == "clears itself" then clear_callback()
        elseif act == "clears itself by its number" then clear_callback(ids[n])
        elseif act == "holds the world" then state.pause = state.pause | 4
        elseif act == "lets it go" then state.pause = 0
        elseif act == "breaks" then broke = (broke or 0) + 1; error("of its own")
        elseif act ~= nil and act > 0 then add(act)
        elseif act ~= nil and ids[-act] ~= nil then clear_callback(ids[-act]) end
    end, ON[one.event])
end
for n = 1, plan.first do add(n) end
"""

EVENTS = ["FRAME", "FRAME", "GAMEFRAME", "LEVEL", "LEVEL", "START", "SCREEN", "LOADING", "RESET", "CAMP", "TRANSITION", "DEATH", "WIN", "SCORES", "PRE_UPDATE",
          "POST_UPDATE", "POST_LEVEL_GENERATION"]


def any_mod(seed, events=None, acts=True, holds=False):
    """Some callbacks, and what each of them does the n-th time it is called: go, take another one away, or put one there. With `holds`: stop the world, or let it go."""
    dice = random.Random(seed)
    many = dice.randint(2, 10)
    rows = []
    for _ in range(many):
        what = ["'clears itself'", "'clears itself by its number'", str(-dice.randint(1, many)), str(dice.randint(1, many))]
        if holds:
            what += ["'holds the world'", "'lets it go'", "'lets it go'"]
        does = {dice.randint(1, 30): dice.choice(what) for _ in range(dice.randint(0, 3 if acts else 0))}
        rows.append("{ event = '%s'%s }" % (dice.choice(events or EVENTS), "".join(f", [{k}] = {v}" for k, v in does.items())))
    return ANY.replace("...", "{ first = %d, %s }" % (dice.randint(1, many), ", ".join(rows)))
