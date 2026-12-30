--- Modded Online — the simulation server's way back into a run it is out of (dev125).
---
--- Until dev125 a server that stepped out of a run, or whose game died, came back with the
--- next run from the camp. Until then no floor was checked and nothing was put right. Now it
--- comes back at the next floor the players load:
---
---   1. It stands in the camp. The relay asks the run for it (`sim_ask`).
---   2. The world host, a player by then, takes the run at its next load of a level: what
---      the engine carries from floor to floor, what the hosted mods do
---      (ModHost.captureRunState), the floor and its seed. The relay adds what it knows and
---      hands it to the server alone (`simrun`).
---   3. The server warps there and puts all of it in where the world host took it. It plays
---      the floor from the players' inputs like everyone, but ON TRIAL: it is not the world
---      host, the relay passes on nothing it says, and no player waits for it.
---   4. Its floor has to come out like the host's and its spelunkers have to be where the
---      players' are, twice in a row. Then it says so and the relay makes it the world host
---      again (`sim_in`). If not, it goes back to the camp and the players hear nothing.
---
--- Nothing in the players' games is written, held or warped for it. `mo_noback.on` in any
--- game's pack folder keeps the server out for the whole run, as before. `mo_back.on` in
--- the server's makes it step out on purpose now and then, to watch it come back.
---
--- One field list for both ends, and never a mod's name: what a hosted mod keeps is the
--- business of ModHost and its adapters.

local module = {}

local QUEST_RESET_BIT = 1 -- quest_flags: "reset the run at the next load"

-- What the engine carries from one floor to the next, in Overlunky's names. Not here: what
-- is this machine's own (the seeds, uids, counters since launch), what only a transition
-- shows (the lists of gold and kills), and the journal's pages.
module.STATE = {
    "kali_favor", "kali_status", "kali_altars_destroyed", "kali_gifts", "outposts_spawned",
    "money_shop_total", "money_last_levels", "time_total", "time_level", "time_last_level", "time_speedrun",
    "world_start", "level_start", "theme_start", "win_state", "end_spaceship_character",
    "shoppie_aggro", "shoppie_aggro_next", "merchant_aggro", "saved_dogs", "saved_cats", "saved_hamsters",
    "kills_npc", "level_count", "damage_taken", "world2_coffin_spawned", "world4_coffin_spawned",
    "world6_coffin_spawned", "coffin_contents", "correct_ushabti", "journal_flags", "quest_flags",
    "presence_flags", "level_flags", "first_damage_cause", "first_damage_world", "first_damage_level",
    "cause_of_death", "cause_of_death_entity_type",
}
-- where the run is: only once the engine itself has moved on (PRE_LEVEL_GENERATION). Before
-- the load they still name the screen being left, which is another one here.
module.PLACE = { "world", "level", "theme", "world_next", "level_next", "theme_next" }
module.QUESTS = {
    "yang_state", "jungle_sisters_flags", "van_horsing_state", "sparrow_state", "madame_tusk_state", "beg_state",
}
module.INVENTORY = {
    "money", "bombs", "ropes", "poison_tick_timer", "cursed", "elixir_buff", "health", "kapala_blood_amount",
    "time_of_death", "held_item", "held_item_metadata", "saved_pets_count", "mount_type", "mount_metadata",
    "kills_total", "collected_money_total", "companion_count",
}
module.INVENTORY_LISTS = {
    { "acquired_powerups", 30 }, { "companions", 8 }, { "companion_held_items", 8 },
    { "companion_held_item_metadatas", 8 }, { "companion_trust", 8 }, { "companion_health", 8 },
    { "companion_poison_tick_timers", 8 }, { "is_companion_cursed", 8 },
}
module.PETS = { "saved_pets_count", "leader" }
module.PET_LISTS = { { "saved_pets", 4 }, { "is_pet_cursed", 4 }, { "is_pet_poisoned", 4 } }
module.STORE_LISTS = { { "waddler_storage", 99 }, { "waddler_metadata", 99 } }

-- What stands for a field this build does not have. The other end leaves such a one alone.
local ABSENT = "-"

--- @param from any
--- @param names string[]
--- @return table
local function readFields(from, names)
    local out = {}
    for i, name in ipairs(names) do
        local ok, v = pcall(function() return from[name] end)
        local kind = type(v)
        if not ok or (kind ~= "boolean" and math.type(v) ~= "integer") then
            v = ABSENT
        end
        out[i] = v
    end
    return out
end

--- Lists without their empty end: most of them are nothing but zeros. The number in front
--- of each says that it was read at all.
--- @param from any
--- @param lists table
--- @return table
local function readLists(from, lists)
    local out = {}
    for i, spec in ipairs(lists) do
        local values, last = {}, 0
        local ok = pcall(function()
            local list = from[spec[1]]
            for k = 1, spec[2] do
                local v = list[k]
                if type(v) ~= "boolean" and math.type(v) ~= "integer" then
                    error("not a value")
                end
                values[k] = v
                if v ~= 0 and v ~= false then
                    last = k
                end
            end
        end)
        if ok then
            for k = #values, last + 1, -1 do
                values[k] = nil
            end
            out[i] = { spec[2], values }
        else
            out[i] = ABSENT
        end
    end
    return out
end

-- The engine's ten random streams, as they stand at this point of the load. The seed alone
-- is not enough: a warp steps them otherwise than a walk through the door does, above all
-- from one world into the next (seen by the author of "Resume The Run", polo5021, whose
-- floors came out different after a reload).
local STREAMS = 9

local function readStreams()
    local out = {}
    local ok = pcall(function()
        for class = 0, STREAMS do
            local a, b = prng:get_pair(class)
            if math.type(a) ~= "integer" or math.type(b) ~= "integer" then
                error("not a value")
            end
            out[class + 1] = { a, b }
        end
    end)
    return ok and out or nil
end

local function writeStreams(streams, done)
    if type(streams) ~= "table" or #streams ~= STREAMS + 1 then
        return
    end
    for class = 0, STREAMS do
        local pair = streams[class + 1]
        if type(pair) == "table" and math.type(pair[1]) == "integer" and math.type(pair[2]) == "integer" then
            pcall(function()
                local a, b = prng:get_pair(class)
                if a ~= pair[1] or b ~= pair[2] then
                    prng:set_pair(class, pair[1], pair[2])
                    done.n = done.n + 1
                end
            end)
        end
    end
end

--- What the engine carries to the next floor, as this machine has it now.
--- @param placed boolean? # with where the run is (PRE_LEVEL_GENERATION)
--- @return table
function module.capture(placed)
    local state = get_local_state()
    local rec = { m = readFields(state, module.STATE), v = {}, r = readStreams() }
    if placed then
        rec.at = readFields(state, module.PLACE)
    end
    local _, quests = pcall(function() return state.quests end)
    rec.q = readFields(quests, module.QUESTS)
    local _, items = pcall(function() return state.items end)
    rec.i = readFields(items, module.PETS)
    rec.il = readLists(items, module.PET_LISTS)
    rec.s = readLists(state, module.STORE_LISTS)
    for coopIndex = 1, 4 do
        local ok, inv = pcall(function() return items.player_inventory[coopIndex] end)
        if not ok then
            inv = nil
        end
        rec.v[coopIndex] = { readFields(inv, module.INVENTORY), readLists(inv, module.INVENTORY_LISTS) }
    end
    return rec
end

local function sameKind(a, b)
    return (type(a) == "boolean" and type(b) == "boolean")
        or (math.type(a) == "integer" and math.type(b) == "integer")
end

--- @param to any
--- @param names string[]
--- @param values any
--- @param done table # { n = values that were different here }
local function writeFields(to, names, values, done)
    if type(values) ~= "table" then
        return
    end
    for i, name in ipairs(names) do
        local v = values[i]
        pcall(function()
            local now = to[name]
            if not sameKind(now, v) then
                return
            end
            if name == "quest_flags" then
                v = v & ~QUEST_RESET_BIT
            end
            if now ~= v then
                to[name] = v
                done.n = done.n + 1
            end
        end)
    end
end

--- @param to any
--- @param lists table
--- @param values any
--- @param done table
local function writeLists(to, lists, values, done)
    if type(values) ~= "table" then
        return
    end
    for i, spec in ipairs(lists) do
        local got = values[i]
        if type(got) == "table" and got[1] == spec[2] and type(got[2]) == "table" then
            pcall(function()
                local list = to[spec[1]]
                for k = 1, spec[2] do
                    local now = list[k]
                    local v = got[2][k]
                    if v == nil then
                        v = 0
                        if type(now) == "boolean" then
                            v = false
                        end
                    end
                    if sameKind(now, v) and now ~= v then
                        list[k] = v
                        done.n = done.n + 1
                    end
                end
            end)
        end
    end
end

--- Make what the engine carries to the next floor the same as in `rec`. Never raises the
--- flag that resets the run: the camp's warp may have, so it goes even without a record.
--- @param rec any
--- @return integer # how many values were different here
function module.apply(rec)
    local done = { n = 0 }
    local state = get_local_state()
    pcall(function()
        if state.quest_flags & QUEST_RESET_BIT ~= 0 then
            state.quest_flags = state.quest_flags & ~QUEST_RESET_BIT
            done.n = done.n + 1
        end
    end)
    if type(rec) ~= "table" then
        return done.n
    end
    writeStreams(rec.r, done)
    writeFields(state, module.STATE, rec.m, done)
    writeFields(state, module.PLACE, rec.at, done)
    writeLists(state, module.STORE_LISTS, rec.s, done)
    local _, quests = pcall(function() return state.quests end)
    writeFields(quests, module.QUESTS, rec.q, done)
    local _, items = pcall(function() return state.items end)
    writeFields(items, module.PETS, rec.i, done)
    writeLists(items, module.PET_LISTS, rec.il, done)
    for coopIndex = 1, 4 do
        local both = type(rec.v) == "table" and rec.v[coopIndex] or nil
        local ok, inv = pcall(function() return items.player_inventory[coopIndex] end)
        if ok and type(both) == "table" then
            writeFields(inv, module.INVENTORY, both[1], done)
            writeLists(inv, module.INVENTORY_LISTS, both[2], done)
        end
    end
    return done.n
end

local function log(fmt, ...)
    if DesyncLog ~= nil and DesyncLog.event ~= nil then
        DesyncLog.event(fmt, ...)
    end
end

-- ------------------------------------------------------- the player who hosts the run

module.ask = nil  -- { n, ep }: the relay asked this run for the server, not answered yet
module.coming = nil -- the epoch of the run it was asked for, until it is in
module.held = nil -- what the head of this load took, until generation

--- Everyone keeps the question, so that whoever is world host at the next load answers it.
--- @param p table
--- @param origin integer
function module.onAsk(p, origin)
    if origin ~= 0 or type(p) ~= "table" or math.type(p.n) ~= "integer" or Network.isServer() then
        return
    end
    module.ask = { n = p.n, ep = Network.inputEpoch }
    module.coming = Network.inputEpoch
    log("BACK: the server waits in the camp and comes in at the next floor (try %d)", p.n)
end

--- A player's game: may the server come into this run while this floor is played?
--- @return boolean
function module.expected()
    return module.coming ~= nil and module.coming == Network.inputEpoch
end

--- @return table? # the question, if this machine is the one to answer it now
local function mineToAnswer()
    local ask = module.ask
    if ask == nil or Network.isServer() or not Network.isWorldHost() then
        return nil
    end
    if ask.ep ~= Network.inputEpoch or EventSync.underWay() == nil then
        return nil
    end
    return ask
end

--- Is this machine, the world host, to hand over the run at this load to a player who comes in at
--- this door (src/joins.lua)?
--- @return boolean
local function somebodyComes()
    return Joins ~= nil and Joins.sends() and EventSync.underWay() ~= nil
end

--- The END of our PRE_LOAD_SCREEN, after the hosted mods' own callbacks, since they read the
--- transition being left, which whoever gets this never saw.
function module.takeAtLoad()
    module.held = nil
    local ask = mineToAnswer()
    if ask == nil and not somebodyComes() then
        return
    end
    local mod, why, lacking = nil, "this build can't", nil
    if ModHost ~= nil and type(ModHost.captureRunState) == "function" then
        -- what there is of it: the server's floor is compared before it counts (dev126)
        local ok, got, gotWhy, without = pcall(ModHost.captureRunState, true)
        if ok then
            mod, why, lacking = got, gotWhy, without
        else
            why = tostring(got)
        end
    end
    if type(mod) ~= "table" then
        -- tried without: a mod may keep nothing that matters, and the floor will tell
        log("%s: without the hosted mods' run (%s)", ask ~= nil and "BACK" or "JOIN", tostring(why))
        mod = nil
    elseif type(lacking) == "table" and #lacking > 0 then
        log("%s: the hosted mods' run goes without what this build does not know: %s",
            ask ~= nil and "BACK" or "JOIN", table.concat(lacking, ", "))
    end
    local st = module.capture(false)
    if Determinism ~= nil and Determinism.clockOfTheRun ~= nil then
        st.clk = Determinism.clockOfTheRun() -- where the mods' count of frames is, for theirs (EventSync.joinUnderWay)
    end
    module.held = { n = ask ~= nil and ask.n or nil, ord = EventSync.underWay().ord, st = st, mod = mod }
end

--- The start of generation, after our own work there and before the hosted mods': the
--- engine has stepped the seed and settled what it carries over. All of it goes out now,
--- because the engine builds the floor next and no Lua runs until it has.
function module.sendAtGeneration()
    local held, ask = module.held, mineToAnswer()
    module.held = nil
    if held == nil then
        return
    end
    local back, comes = ask ~= nil and ask.n == held.n, somebodyComes()
    if not back and not comes then
        return
    end
    local floor = EventSync.underWay()
    local seed = floor.seed
    if floor.ord ~= held.ord or seed == nil then
        return -- another load than the one we took it from: the next floor will do
    end
    local state = get_local_state()
    local s, played = InputSync.position()
    local run = {
        s = s + 1, ord = floor.ord,
        e = InputSync.onLevel() and played or nil, -- straight from another floor: how long that was
        w = state.world_next, l = state.level_next, t = state.theme_next, a = seed[1], b = seed[2],
        st = held.st, gen = module.capture(true), mod = held.mod, dk = InputSync.droppedSlots(),
        house = House ~= nil and House.counts() or nil, -- what this floor is built from, for theirs
    }
    if SaveShare ~= nil then
        SaveShare.beforeJoin() -- what the mods have by now goes ahead of it
    end
    if comes then
        Joins.send(run)
    end
    if back then
        module.ask = nil
        run.n = held.n -- (nobody else has this table: Joins.send has written it out)
        Network.sendEvent("simrun", run)
        log("BACK: sent the run to the server for %d-%d, floor %d (try %d)", run.w, run.l, floor.ord, held.n)
        Network.flushEvents()
    end
end

-- ------------------------------------------------------------------------- the server

module.CLEAN_NEEDED = 2 -- position checks in a row that must be right, on a floor that is
module.WRONG_ALLOWED = 1 -- ...and how many in a row may be wrong before we give up
-- How far behind the players it may be when it becomes their world host, in frames: they
-- wait for it at the next door, and no longer than for a slow one (inputSync's WAIT_MAX_MS).
module.BEHIND_MAX = 480
-- ...and how many screens until it is given up: that far behind it only gets further.
module.SCREENS_MAX = 2

module.trial = nil -- { n, ok = nil while undecided, 1 passed, 0 given up, why, floor, clean, wrong }
-- what to put into the engine and the mods: for the load of floor `ord` of run `ep`, and for no
-- other. With `joins`: it is a player's game that comes in at a door (src/joins.lua), and not on
-- trial
module.entry = nil
-- { ep, mods }: in this run a floor came out different and the run of some hosted mod had not
-- come with it, only that of so many others. The next floor would too (dev126, room FTXT).
module.useless = nil

--- How many hosted mods' runs are in what came?
--- @param mod any
--- @return integer
local function modsIn(mod)
    local n = 0
    for _ in pairs(type(mod) == "table" and mod or {}) do
        n = n + 1
    end
    return n
end

--- On trial: in the run, and nobody's reference yet?
--- @return boolean
function module.onTrial()
    local t = module.trial
    return t ~= nil and t.ok ~= 0 and not t.over and Network.isInRun() and not Network.isWorldHost()
end

--- The run has come for us (the others hear only that it went out).
--- @param p table
function module.onRun(p)
    if type(p) ~= "table" then
        return
    end
    if not Network.isServer() then
        module.ask = nil
        return
    end
    if type(p.run) ~= "table" or type(p.st) ~= "table" or type(p.gen) ~= "table" then
        return
    end
    module.trial = { n = p.n, s = p.s, clean = 0, wrong = 0, ep = p.run.epoch, mods = modsIn(p.mod) }
    if EventSync.screenClass(true) ~= "camp" then
        module.fail("it was not in the camp any more")
        return
    end
    local useless = module.useless
    if useless ~= nil and useless.ep == p.run.epoch and modsIn(p.mod) <= useless.mods then
        module.fail("without the hosted mods' run its floor came out different before")
        return
    end
    module.entry = { ep = p.run.epoch, ord = p.ord, st = p.st, gen = p.gen,
        mod = type(p.mod) == "table" and p.mod or nil }
    EventSync.takeRun(p)
    log("BACK: on trial from %d-%d, floor %d, screen %d, seed %08X-%08X (try %d)", p.w, p.l, p.ord, p.s,
        p.a & 0xFFFFFFFF, p.b & 0xFFFFFFFF, p.n)
end

--- @return table? # what this load is to get, if it is the one we came in for. Not the floor with
--- its number in the run after a restart. (Nor the same one loaded again: EventSync.underWay.)
local function entryNow()
    local entry = module.entry
    if entry == nil or not (module.onTrial() or entry.joins and Network.isInRun()) then
        return nil
    end
    local floor = EventSync.underWay()
    if floor == nil then
        return nil
    end
    if floor.ord ~= entry.ord or entry.ep ~= Network.inputEpoch then
        module.entry = nil
        return nil
    end
    return entry
end

--- PRE_LOAD_SCREEN, before the hosted mods' callbacks (what they read should be the run's)
--- and after them (over whatever they made of the camp).
--- @param again boolean
function module.enterAtLoad(again)
    local entry = entryNow()
    if entry == nil then
        return
    end
    local what, trial = entry.joins and "JOIN" or "BACK", entry.joins and {} or module.trial
    local n = module.apply(entry.st)
    log("%s: %d values of the run put in %s the load", what, n, again and "after" or "before")
    local hosted = ModHost ~= nil and type(ModHost.applyRunState) == "function"
    if hosted and entry.mod == nil then
        local ok, packs = pcall(ModHost.hostedPacks)
        trial.whole = ok and #packs == 0
    end
    if entry.mod ~= nil and hosted then
        local ok, lines, all = pcall(ModHost.applyRunState, entry.mod)
        trial.whole = ok and all == true
        for _, line in ipairs(ok and lines or { "FAILED: " .. tostring(lines) }) do
            log("%s: hosted run state%s: %s", what, again and " again" or "", tostring(line))
        end
        if (not ok or all ~= true) and again then
            log("%s: the hosted mods' run did not all come across: the floor will tell", what)
        end
    end
end

--- The start of generation, where the world host took this one too.
function module.enterAtGeneration()
    local entry = entryNow()
    if entry ~= nil then
        log("%s: %d values of the run put in before the floor is built", entry.joins and "JOIN" or "BACK",
            module.apply(entry.gen))
    end
end

--- Given up on this try. The caller ends the run here (EventSync.serverStepOut).
--- @param why string
--- @param builtApart boolean? # its floor, or the hosted mods' run, was not the players' from the start
function module.fail(why, builtApart)
    local t = module.trial
    if t == nil or t.ok == 0 then
        return
    end
    t.ok, t.why = 0, tostring(why)
    module.entry = nil
    if builtApart and t.whole == false then
        module.useless = { ep = t.ep, mods = t.mods }
    end
    log("BACK: not this time (try %d): %s", t.n, t.why)
end

--- @param why string
--- @param builtApart boolean?
local function giveUp(why, builtApart)
    EventSync.serverStepOut(why, builtApart)
end

--- Our floor against the world host's (InputSync.checkFloorDigest).
--- @param s integer
--- @param problem string? # nil: the same
function module.onFloor(s, problem)
    if not module.onTrial() then
        return
    end
    local t = module.trial
    if problem == nil then
        if t.floor == nil then
            log("BACK: the floor of screen %d came out like the host's", s)
        end
        t.floor = s
    elseif problem == "run" then
        giveUp(string.format("the hosted mods' run on screen %d is not the host's", s), true)
    else
        giveUp(string.format("its floor (screen %d) came out different from the host's", s), true)
    end
end

--- Our spelunkers against every player's, at one frame (InputSync's judge).
--- @param s integer
--- @param f integer
--- @param same integer # players whose are where ours are
--- @param of integer
function module.onCheck(s, f, same, of)
    if not module.onTrial() or of < 1 then
        return
    end
    local t = module.trial
    if same * 2 >= of then
        t.wrong = 0
        if t.floor ~= nil and t.floor == s then
            t.clean = t.clean + 1
        end
    else
        t.clean, t.wrong = 0, t.wrong + 1
        log("BACK: at %d:%d %d of %d players have their spelunkers elsewhere", s, f, of - same, of)
        if t.wrong > module.WRONG_ALLOWED then
            giveUp(string.format("its spelunkers went another way (%d:%d)", s, f))
            return
        end
    end
    if t.clean >= module.CLEAN_NEEDED and t.ok == nil then
        local behind = InputSync.behind()
        if behind > module.BEHIND_MAX then
            if t.slow ~= s then
                t.slow = s
                log("BACK: in step at %d:%d, but %d frames behind the players", s, f, behind)
            end
            return
        end
        t.ok = 1
        log("BACK: passed at %d:%d (try %d)", s, f, t.n)
    end
end

--- What the relay is told with where we are (`at`), until it answers.
--- @return integer? n
--- @return integer? ok
--- @return string? why
function module.report()
    local t = module.trial
    if t == nil or t.over then
        return nil
    end
    return t.n, t.ok, t.why
end

--- `sim_in`: the relay made the server the world host again. Everyone.
--- @param p { slot: integer, name: string, n: integer, host: integer }
--- @param origin integer
function module.onIn(p, origin)
    if origin ~= 0 or type(p) ~= "table" then
        return
    end
    module.ask, module.coming = nil, nil
    if Network.isServer() then
        local t = module.trial
        if not module.onTrial() or t.n ~= p.n then
            -- we have left the run since we said so: it has to be somebody else's again
            Network.resign(t ~= nil and t.why or "it is not in this run")
            return
        end
        t.over = true
        EventSync.serverIsBack()
        log("BACK: the world host again (try %d)", t.n)
        return
    end
    if not Network.isInRun() then
        return
    end
    EventSync.serverIsBack(math.tointeger(p.host))
    log("BACK: the server is the world host again (slot %s)", tostring(p.host))
end

-- ------------------------------------------------- stepping out on purpose (mo_back.on)

module.drill = false
pcall(function()
    local probe = io.open(PackPath("mo_back.on"), "r")
    if probe ~= nil then
        probe:close()
        module.drill = true
    end
end)
module.DRILL_FRAME = 600
module.DRILL_FLOORS = 3
module.drilled = nil -- the floor it last did, so that one floor is not done twice

--- Every GUI frame.
function module.poll()
    if module.onTrial() and module.trial.ok == nil then
        local at, there = math.max(module.trial.s, (InputSync.position())), InputSync.furthestScreen()
        if there >= at + module.SCREENS_MAX then
            giveUp(string.format("the players are on screen %d already, and it is on %d", there, at))
            return
        end
    end
    if not module.drill or not Network.isServer() or not Network.isInRun() or not Network.isWorldHost() then
        return
    end
    local floor = EventSync.floorNumber()
    local _, frame = InputSync.position()
    local key = tostring(Network.inputEpoch) .. ":" .. tostring(floor)
    if floor % module.DRILL_FLOORS == 1 and frame >= module.DRILL_FRAME and module.drilled ~= key
        and get_local_state().screen == SCREEN.LEVEL then
        module.drilled = key
        EventSync.serverStepOut("on purpose, to come back (mo_back.on)")
    end
end

-- ------------------------------------------------------------------------ registration

Network.onEvent("sim_ask", module.onAsk)
Network.onEvent("simrun", module.onRun)
Network.onEvent("sim_in", module.onIn)

-- Heads of the ordered passes, after EventSync's own (it is loaded before this).
EventSync.ordered(ON.PRE_LOAD_SCREEN, "serverReturn:load", function()
    SafeCall("serverReturn:enterAtLoad", module.enterAtLoad, false)
end)
EventSync.ordered(ON.PRE_LEVEL_GENERATION, "serverReturn:generation", function()
    SafeCall("serverReturn:enterAtGeneration", module.enterAtGeneration)
    SafeCall("serverReturn:sendAtGeneration", module.sendAtGeneration)
end)
set_callback(function()
    SafeCall("serverReturn:poll", module.poll)
end, ON.GUIFRAME)

--- From main.lua once the hosted mods are loaded, so that it comes after their callbacks.
function module.installTail()
    if module.tailed then
        return
    end
    module.tailed = true
    EventSync.ordered(ON.PRE_LOAD_SCREEN, "serverReturn:loadTail", function()
        SafeCall("serverReturn:enterAtLoadAgain", module.enterAtLoad, true)
        SafeCall("serverReturn:takeAtLoad", module.takeAtLoad)
    end, true)
end

ServerReturn = module
return module
