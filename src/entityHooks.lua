-- Entity hooks across a load (dev102).
--
-- Overlunky keeps the hooks a script puts on one entity -- `ent:set_pre_kill(fn)`,
-- `ent:set_post_update_state_machine(fn)`, `ent:set_pre_virtual(index, fn)` and every
-- other set_pre_/set_post_ method of an entity class -- in maps keyed by the
-- entity's address, outside the game's heap (hookable_vtable.inl, vtable_hook.hpp),
-- and erases an entity's when it is destroyed. A save and a load copy the heap and
-- the state's own user_data, nothing of those maps (nor of what a script puts in an
-- entity's `user_data`: see "user_data across a load", below). So after rollback loads
-- a save:
--   * an entity spawned after the save and alive at the load left its hooks at its
--     address, and the replay spawns it there again: the spawn played again adds a
--     second set, and both run;
--   * an entity destroyed after the save comes back with none, and runs as though no
--     mod had touched it;
--   * clearing a stale hook is no remedy: Overlunky carries a clear out at its next
--     update, through the entity's uid, and an entity not yet spawned again then has
--     no address to clear it at -- the clear is dropped, and the hook runs again once
--     the entity is back.
-- What every mod hosted here, and we, hook, is watched instead, whatever the mod: the
-- entity classes' metatables (the instances' `__index`) hand out our own versions of
-- every set_pre_/set_post_ method and of clear_virtual, and Overlunky's deprecated
-- per-entity globals are replaced to go through them. Each hook reaches Overlunky as
-- a proxy that calls the mod's function only while its ledger entry is on, so turning
-- a hook off is a flag here, which no load can lose. At every save the hooks that are
-- on go with it; at every load the ones the loaded moment did not have are turned off,
-- and the ones it had are turned back on -- and registered again with Overlunky where
-- their entity was destroyed since, taking its hooks with it. Only a destructor drops
-- them: an entity that a load has merely not brought back yet keeps its hooks at its
-- address, and has them again when it spawns there, so each hooked entity carries a
-- destructor watch of ours (dtor hooks run before Overlunky's cleanup), and absence is
-- never taken for death. Nothing of any mod is named here. Off with `hooks=0` in
-- mo_rollback.on: watching costs a Lua call on every read of an entity's field, which
-- `measure` reports.

local module = {}

module.installed = false
module.metatables = 0
module.why = nil
module.stats = { registered = 0, off = 0, on = 0, again = 0, cleared = 0 }

local entries = {}   -- every hook watched on this screen, in the order registered
local byUid = {}     -- uid -> { [the id the mod was given] = entry }
local entriesOf = {} -- uid -> its entries
local deathWatch = {} -- uid -> true while our destructor watch is at its address
local screen = 0     -- which screen they belong to (a load never crosses one)
local running = nil  -- the entry whose hook is running now (see clearRunning)
local order = 0
local watchedIndex = setmetatable({}, { __mode = "k" }) -- metatable -> its own __index
local watchedNewIndex = setmetatable({}, { __mode = "k" }) -- metatable -> its own __newindex
local replacedGlobals = {} -- name -> the engine's own, while ours stands in for it

-- ------------------------------------------------------------------ user_data across a load
--
-- An entity's `user_data` is not in a save either (dev106).
--
-- Overlunky keeps what a script puts in `ent.user_data` in a map of the script's own,
-- by the entity's uid (LuaBackend::user_datas), and erases an entity's when it is
-- destroyed. A save and a load copy the heap and the STATE's user_data
-- (`state.user_data`, LuaBackend::copy_locals), and nothing of that map. dev102 took
-- the one for the other ("each script's user_data"). So after rollback loads a save:
--   * an entity alive through the stretch keeps its table as the stretch left it: the
--     replay starts every counter, flag and timer a mod keeps there from the END of
--     the stretch, and going home leaves them where the replay took them, a second
--     stretch on from where the server's are;
--   * an entity destroyed in the stretch comes back with none: to the mod it is no
--     longer the thing it made it;
--   * one spawned in the stretch still has its entry while it is not there, and has
--     the stretch's when the replay spawns it again.
-- It is where a mod keeps what it makes of an entity (Overlunky's docs: "for custom
-- entities or player stats"). Rooms JOSE, ZMAQ and XPUI: each drill that came back
-- different had a monster die in the replay and not in the first play, or the other
-- way round, and the server parted from both players some hundreds of frames after
-- drills that had come back identical.
--
-- So the classes' `__newindex` is watched as their `__index` is: what each entity was
-- last given is kept here, by uid. At every save the map goes with it (and the tables
-- in it are roots of hostedState's walk, which keeps and puts back their fields in
-- place). At every load each entity of the save has the value it had then, set again
-- where Overlunky's differs or is gone; one the save did not have is cleared, or, with
-- its entity not there yet, cleared the moment anything reads it. What the engine sets
-- itself at a level's start (a player's, carried over from the last level) never comes
-- through `__newindex`: every entity is read once a screen, at its first save.
-- Nothing of any mod is named here. Off with `userdata=0` in mo_rollback.on.
local USER_DATA = "user_data"
local userData = {}   -- uid -> what this script last gave the entity
local staleData = {}  -- uid -> true: Overlunky still has one for an entity a load took away
local dataScanned = false -- this screen's entities have been read once
module.dataEnabled = true
module.dataStats = { set = 0, putBack = 0, cleared = 0, stale = 0, staleCleared = 0,
    scanned = 0, scanMs = 0, kept = 0 }
-- a load is putting user_data back: no change of the mod's making (modHost keeps a
-- hosted ON.USER_DATA callback from running for it)
module.dataRestoring = false

--- A new screen: what was watched belongs to entities that are gone (and uids start
--- over on a new level).
function module.newScreen()
    -- A rollback can leave a proxy in the engine's address map even if
    -- the entity was absent at teardown. Never call into the old mod state
    -- through that address if another floor reuses it.
    for _, e in ipairs(entries) do
        e.active = false
    end
    entries, byUid, entriesOf, deathWatch = {}, {}, {}, {}
    userData, staleData, dataScanned = {}, {}, false
    screen = screen + 1
    running = nil
end

--- An entity's own method `key`, as its class has it (not ours).
--- @return function?
local function classMethod(self, key)
    local dbg = rawget(_G, "debug")
    local ok, fn = pcall(function()
        local orig = watchedIndex[dbg.getmetatable(self)]
        return orig ~= nil and orig(self, key) or nil
    end)
    return ok and type(fn) == "function" and fn or nil
end

--- The entity at `uid` is being destroyed: Overlunky drops every hook at its address
--- right after the dtor hooks, ours among them.
--- @param uid integer
local function destroyed(uid)
    deathWatch[uid] = nil
    for _, e in ipairs(entriesOf[uid] or {}) do
        e.attached, e.dead = false, true
    end
end

--- Our destructor watch on a hooked entity, unless one is at its address already.
--- @param self any # the entity
--- @param uid integer
local function watchDeath(self, uid)
    if deathWatch[uid] then
        return
    end
    local set = classMethod(self, "set_pre_dtor")
    if set == nil then
        return
    end
    local installedOn = screen
    local ok, id = pcall(set, self, function()
        if installedOn == screen then
            destroyed(uid)
        end
    end)
    if ok and id ~= nil then
        deathWatch[uid] = true
    end
end

-- ------------------------------------------------------------------ the hooks

local function leave(prev, ok, ...)
    running = prev
    if not ok then
        error((...), 0)
    end
    return ...
end

--- What Overlunky is handed for the mod's function: it runs only while the entry is on.
--- @param e table
--- @return function
local function proxyFor(e)
    return function(...)
        if not e.active then
            return nil
        end
        local prev = running
        running = e
        return leave(prev, pcall(e.fn, ...))
    end
end

--- @param e table
local function track(e)
    order = order + 1
    e.order = order
    entries[#entries + 1] = e
    local ids = byUid[e.uid]
    if ids == nil then
        ids = {}
        byUid[e.uid] = ids
    end
    ids[e.modId] = e
    local list = entriesOf[e.uid]
    if list == nil then
        list = {}
        entriesOf[e.uid] = list
    end
    list[#list + 1] = e
end

--- A hook put on an entity, through the entity's own method `set` (index: a virtual's).
--- @return any # the id, as the engine gave it
local function register(self, key, index, fn, set)
    if type(fn) ~= "function" then
        -- the engine's own answer, as without us
        if index ~= nil then
            return set(self, index, fn)
        end
        return set(self, fn)
    end
    local e = { key = key, index = index, fn = fn, set = set, active = true, attached = false }
    e.proxy = proxyFor(e)
    local id
    if index ~= nil then
        id = set(self, index, e.proxy)
    else
        id = set(self, e.proxy)
    end
    if id == nil then
        return nil -- no such virtual
    end
    e.uid, e.modId, e.curId, e.attached, e.dead = self.uid, id, id, true, false
    track(e)
    watchDeath(self, e.uid)
    module.stats.registered = module.stats.registered + 1
    return id
end

--- The entry the mod means by `id` on `uid`: the one that stands in for it now, if a
--- load swapped it for another (see pairUp).
--- @param uid integer
--- @param id any
--- @return table?
local function find(uid, id)
    local ids = byUid[uid]
    local e = ids ~= nil and ids[id] or nil
    local steps = 0
    while e ~= nil and not e.active and e.alias ~= nil and steps < 8 do
        e, steps = e.alias, steps + 1
    end
    return e
end

--- The mod clears one of its hooks: the one it means, by the id the engine has now.
--- @param e table
--- @param clear function # the engine's, taking the engine's id
--- @return any
local function clearEntry(e, clear)
    e.active = false
    module.stats.cleared = module.stats.cleared + 1
    if e.attached then
        e.attached = false
        return clear(e.curId)
    end
    return nil
end

--- Was this bare clear made by the hook's own function, rather than by an engine
--- callback it set off (a spawn's, a kill's)? Up the stack from here, the hook's proxy
--- comes before any C function but pcall: the engine calls back from C.
--- @param e table
--- @return boolean
local function clearIsHooks(e)
    local dbg = rawget(_G, "debug")
    if type(dbg) ~= "table" or type(dbg.getinfo) ~= "function" then
        return false
    end
    for depth = 2, 200 do
        local info = dbg.getinfo(depth, "fS")
        if type(info) ~= "table" then
            return false
        end
        if info.func == e.proxy then
            return true
        end
        if info.what == "C" and info.func ~= pcall and info.func ~= xpcall then
            return false
        end
    end
    return false
end

--- Inside a hook, a bare clear_callback() clears that hook (Overlunky's current
--- callback): modHost's sandbox reports it here, and lets it through.
--- @return boolean # it was the running hook's own
function module.clearRunning()
    local e = running
    if e == nil or not clearIsHooks(e) then
        return false
    end
    e.active, e.attached = false, false
    module.stats.cleared = module.stats.cleared + 1
    return true
end

--- Is one of the watched hooks running right now?
--- @return boolean
function module.hookRunning()
    return running ~= nil
end

-- ------------------------------------------------------------------ the classes

--- @param key any
--- @return string? # "set", "virtual", "clear" or nil
local function hookKind(key)
    if type(key) ~= "string" then
        return nil
    end
    if key == "clear_virtual" then
        return "clear"
    end
    if key == "set_pre_virtual" or key == "set_post_virtual" then
        return "virtual"
    end
    if key:sub(1, 8) == "set_pre_" or key:sub(1, 9) == "set_post_" then
        return "set"
    end
    return nil
end

--- An entity class's `__index`, watching: its hook methods are ours, every other key
--- is the class's own, as before.
--- @param orig function
--- @return function
local function watchIndex(orig)
    local cache = {} -- key -> our method, or false: the class's own
    return function(self, key)
        if key == USER_DATA and next(staleData) ~= nil then
            return module.readData(self, orig)
        end
        local w = cache[key]
        if w == false then
            return orig(self, key)
        end
        if w ~= nil then
            return w
        end
        local v = orig(self, key)
        local kind = hookKind(key)
        if kind == nil or type(v) ~= "function" then
            if key ~= nil and key == key then
                cache[key] = false
            end
            return v
        end
        if kind == "clear" then
            w = function(s, id)
                local e = find(s.uid, id)
                if e == nil then
                    return v(s, id)
                end
                return clearEntry(e, function(cur)
                    return v(s, cur)
                end)
            end
        elseif kind == "virtual" then
            w = function(s, index, fn)
                return register(s, key, index, fn, v)
            end
        else
            w = function(s, fn)
                return register(s, key, nil, fn, v)
            end
        end
        cache[key] = w
        return w
    end
end

--- The class's own `__newindex` of an entity (not ours).
--- @return function?
local function classNewIndex(self)
    local dbg = rawget(_G, "debug")
    local ok, fn = pcall(function()
        return watchedNewIndex[dbg.getmetatable(self)]
    end)
    return ok and type(fn) == "function" and fn or nil
end

--- Give an entity a user_data past our watch: the class's own `__newindex`.
--- @param ent any
--- @param value any
--- @return boolean
local function setDataRaw(ent, value)
    local set = classNewIndex(ent)
    local was = module.dataRestoring
    module.dataRestoring = true
    local ok
    if set ~= nil then
        ok = pcall(set, ent, USER_DATA, value)
    else
        ok = pcall(function() ent.user_data = value end)
    end
    module.dataRestoring = was
    return ok
end

--- A read of `user_data` while a load has left some behind (staleData): one that
--- belongs to an entity the load took away, and the replay has now spawned again, is
--- the stretch's, not this entity's. It is cleared, and the read finds nothing.
--- @param self any
--- @param orig function # the class's own __index
--- @return any
function module.readData(self, orig)
    local uid = orig(self, "uid")
    if type(uid) == "number" and staleData[uid] then
        staleData[uid] = nil
        userData[uid] = nil
        setDataRaw(self, nil)
        module.dataStats.staleCleared = module.dataStats.staleCleared + 1
        return nil
    end
    return orig(self, USER_DATA)
end

--- An entity class's `__newindex`, watching: what is put in `user_data` is noted, and
--- every write is the class's own, as before.
--- @param origNew function
--- @param origIndex function
--- @return function
local function watchNewIndex(origNew, origIndex)
    return function(self, key, value)
        if key ~= USER_DATA or not module.dataEnabled then
            return origNew(self, key, value)
        end
        origNew(self, key, value) -- an error is the class's own, and nothing is noted
        local ok, uid = pcall(origIndex, self, "uid")
        if ok and type(uid) == "number" then
            userData[uid] = value
            staleData[uid] = nil
            module.dataStats.set = module.dataStats.set + 1
        end
    end
end

--- Every entity read once: what the engine gave an entity itself, past our watch (a
--- player's, its mount's and what it carries, from the level before).
local function scanData()
    dataScanned = true
    local t0 = get_ms()
    local n = 0
    pcall(function()
        local uids = get_entities_by(0, 0, LAYER.BOTH)
        for i = 1, #uids do
            local uid = uids[i]
            if userData[uid] == nil then
                local ent = get_entity(uid)
                if ent ~= nil then
                    local orig = watchedIndex[rawget(_G, "debug").getmetatable(ent)]
                    local v
                    if orig ~= nil then
                        v = orig(ent, USER_DATA)
                    else
                        v = ent.user_data
                    end
                    if v ~= nil then
                        userData[uid] = v
                        n = n + 1
                    end
                end
            end
        end
    end)
    module.dataStats.scanned = n
    module.dataStats.scanMs = get_ms() - t0
end

--- At a save: every entity's user_data, by uid (its entity gone: forgotten, as
--- Overlunky has).
--- @return table?
function module.dataCapture()
    if not module.installed or not module.dataEnabled then
        return nil
    end
    if not dataScanned then
        scanData()
    end
    local map, n = {}, 0
    for uid, v in next, userData do
        if staleData[uid] then
            -- its entity is not there yet: not this moment's
        elseif get_entity(uid) ~= nil then
            map[uid] = v
            n = n + 1
        else
            userData[uid] = nil -- clearing a field as we walk is allowed
        end
    end
    module.dataStats.kept = n
    return { screen = screen, map = map }
end

--- After a load, in the world loaded: every entity with the user_data it had at the
--- save, and no other with one.
--- @param data table? # dataCapture's, at the save
function module.dataRestore(data)
    if type(data) ~= "table" or data.screen ~= screen or type(data.map) ~= "table"
        or not module.installed or not module.dataEnabled then
        return
    end
    local stats = module.dataStats
    local dbg = rawget(_G, "debug")
    local function actual(ent)
        local orig = watchedIndex[dbg.getmetatable(ent)]
        if orig ~= nil then
            return orig(ent, USER_DATA)
        end
        return ent.user_data
    end
    local map = data.map
    -- what an entity was given since the save: off, now or when it is back
    local since = {}
    for uid in next, userData do
        if map[uid] == nil then
            since[#since + 1] = uid
        end
    end
    for i = 1, #since do
        local uid = since[i]
        userData[uid] = nil
        local ent = get_entity(uid)
        if ent ~= nil then
            staleData[uid] = nil
            local ok, v = pcall(actual, ent)
            if ok and v ~= nil and setDataRaw(ent, nil) then
                stats.cleared = stats.cleared + 1
            end
        elseif not staleData[uid] then
            staleData[uid] = true
            stats.stale = stats.stale + 1
        end
    end
    -- what each had at the save: there again, where Overlunky's differs or is gone (its
    -- entity destroyed since, and back with the load)
    for uid, v in next, map do
        local ent = get_entity(uid)
        if ent ~= nil then
            local ok, now = pcall(actual, ent)
            if ok and not rawequal(now, v) and setDataRaw(ent, v) then
                stats.putBack = stats.putBack + 1
            end
            userData[uid] = v
            staleData[uid] = nil
        end
    end
end

--- The tables (and functions) entities hold as user_data: where hostedState.lua reaches
--- what a mod keeps in them from, to put their fields back in place.
--- @return any[]
function module.dataValues()
    local out = {}
    if not module.dataEnabled then
        return out
    end
    for _, v in next, userData do
        local tv = type(v)
        if tv == "table" or tv == "function" then
            out[#out + 1] = v
        end
    end
    return out
end

--- The counters, for a drill to say what its loads did.
--- @return table
function module.dataCounts()
    local s = module.dataStats
    return { set = s.set, putBack = s.putBack, cleared = s.cleared, stale = s.stale,
        staleCleared = s.staleCleared, scanned = s.scanned, scanMs = s.scanMs, kept = s.kept }
end

-- Overlunky's deprecated per-entity globals: each one an entity method, called on
-- the class's own table, which no instance's `__index` sees.
local DEPRECATED = {
    { name = "set_pre_statemachine", class = "Entity", method = "set_pre_update_state_machine" },
    { name = "set_post_statemachine", class = "Entity", method = "set_post_update_state_machine" },
    { name = "set_on_destroy", class = "Entity", method = "set_pre_destroy" },
    { name = "set_on_kill", class = "Entity", method = "set_pre_kill" },
    { name = "set_on_damage", class = "Movable", method = "set_pre_damage", movable = true },
    { name = "set_pre_collision1", class = "Entity", method = "set_pre_on_collision1" },
    { name = "set_pre_collision2", class = "Entity", method = "set_pre_on_collision2" },
    { name = "set_on_open", class = "Entity", method = "set_pre_trigger_action", open = true },
}

local function replaceDeprecated()
    for _, d in ipairs(DEPRECATED) do
        local real = rawget(_G, d.name)
        local class = rawget(_G, d.class)
        local set = nil
        pcall(function()
            set = class[d.method]
        end)
        if type(real) == "function" and type(set) == "function" then
            replacedGlobals[d.name] = real
            rawset(_G, d.name, function(uid, fn)
                local ent = get_entity(uid)
                if ent == nil or (d.movable and ent.movey == nil) then
                    return nil -- as the engine answers a uid it cannot take
                end
                local hook = fn
                if d.open and type(fn) == "function" then
                    -- only when the opener presses up, as the engine's own does
                    hook = function(usee, user)
                        if user ~= nil and type(user.movey) == "number" and user.movey > 0 then
                            fn(usee, user)
                        end
                    end
                end
                return register(ent, d.method, nil, hook, set)
            end)
        end
    end
    local realClear = rawget(_G, "clear_entity_callback")
    if type(realClear) == "function" then
        replacedGlobals.clear_entity_callback = realClear
        rawset(_G, "clear_entity_callback", function(uid, id)
            local e = find(uid, id)
            if e == nil then
                return realClear(uid, id)
            end
            return clearEntry(e, function(cur)
                return realClear(uid, cur)
            end)
        end)
    end
end

--- Watch every entity class there is: in the registry, the metatables of Overlunky's
--- types (sol2's, with a `__type`) whose `__index` finds set_pre_kill.
--- @return boolean
function module.install()
    if module.installed then
        return true
    end
    local dbg = rawget(_G, "debug")
    if type(dbg) ~= "table" or type(dbg.getregistry) ~= "function" then
        module.why = "the debug library is not there"
        return false
    end
    local ok, registry = pcall(dbg.getregistry)
    if not ok or type(registry) ~= "table" then
        module.why = "the registry could not be read"
        return false
    end
    local found = {}
    for key, mt in next, registry do
        if type(key) == "string" and key:sub(1, 4) == "sol." and type(mt) == "table"
            and watchedIndex[mt] == nil and type(rawget(mt, "__type")) == "table" then
            local idx = rawget(mt, "__index")
            if type(idx) == "function" then
                local okProbe, probe = pcall(idx, nil, "set_pre_kill")
                if okProbe and type(probe) == "function" then
                    found[#found + 1] = { mt = mt, idx = idx }
                end
            end
        end
    end
    if #found == 0 then
        module.why = "no entity class with hooks was found"
        return false
    end
    for _, f in ipairs(found) do
        watchedIndex[f.mt] = f.idx
        rawset(f.mt, "__index", watchIndex(f.idx))
        -- ...and what is written to `user_data` (see "user_data across a load")
        local newIdx = rawget(f.mt, "__newindex")
        if type(newIdx) == "function" then
            watchedNewIndex[f.mt] = newIdx
            rawset(f.mt, "__newindex", watchNewIndex(newIdx, f.idx))
        end
    end
    pcall(replaceDeprecated)
    module.installed, module.metatables = true, #found
    return true
end

--- Everything as the engine had it: the classes' own `__index` and the deprecated
--- globals. The hooks put on through us stay on, as they are.
function module.uninstall()
    for mt, idx in pairs(watchedIndex) do
        rawset(mt, "__index", idx)
        watchedIndex[mt] = nil
    end
    for mt, newIdx in pairs(watchedNewIndex) do
        rawset(mt, "__newindex", newIdx)
        watchedNewIndex[mt] = nil
    end
    for name, real in pairs(replacedGlobals) do
        rawset(_G, name, real)
    end
    replacedGlobals = {}
    module.installed = false
end

--- Once there is an entity: does reading it through the watch read what its class
--- reads, and do its hook methods come back as ours? nil while there is none.
--- @return table? # { ok, why }
function module.verify()
    local out = nil
    local ok, err = pcall(function()
        local uids = get_entities_by(0, 0, LAYER.BOTH)
        local uid = uids[1]
        local ent = uid ~= nil and get_entity(uid) or nil
        if ent == nil then
            return
        end
        local mt = rawget(_G, "debug").getmetatable(ent)
        local orig = watchedIndex[mt]
        if orig == nil then
            out = { ok = false, why = "the class of entity " .. tostring(uid) .. " is not watched" }
        elseif ent.uid ~= uid or orig(ent, "uid") ~= uid then
            out = { ok = false, why = "an entity's uid reads otherwise through the watch" }
        elseif type(ent.set_pre_kill) ~= "function" or ent.set_pre_kill == orig(ent, "set_pre_kill") then
            out = { ok = false, why = "an entity's hook methods are not ours" }
        else
            out = { ok = true }
        end
    end)
    if not ok then
        return { ok = false, why = "checking it failed: " .. tostring(err) }
    end
    return out
end

-- ------------------------------------------------------------------ saves and loads

--- At a save: the hooks that are on now (an entity destroyed has none).
--- @return table
function module.capture()
    local on = {}
    for _, e in ipairs(entries) do
        if e.active and not e.dead then
            on[#on + 1] = e
        end
    end
    return { screen = screen, on = on }
end

--- @param e table
--- @return string
local function kindOf(e)
    return tostring(e.uid) .. "|" .. tostring(e.key) .. "|" .. tostring(e.index)
end

--- A hook turned off for another of the same kind on the same entity turned on: the
--- mod's id for the one is the other's now.
local function pairUp(went, came)
    if #went == 0 or #came == 0 then
        return
    end
    local byKind = {}
    for _, e in ipairs(came) do
        local k = kindOf(e)
        byKind[k] = byKind[k] or {}
        local list = byKind[k]
        list[#list + 1] = e
    end
    for _, e in ipairs(went) do
        local list = byKind[kindOf(e)]
        if list ~= nil and #list > 0 then
            e.alias = table.remove(list, 1)
        end
    end
end

--- After a load, in the world loaded: the hooks of the save on, every other off.
--- @param data table? # capture's, at the save
function module.restore(data)
    if type(data) ~= "table" or data.screen ~= screen or type(data.on) ~= "table" then
        return
    end
    local want = {}
    for _, e in ipairs(data.on) do
        want[e] = true
    end
    local went, came = {}, {}
    for _, e in ipairs(entries) do
        local should = want[e] == true
        if e.active ~= should then
            e.active = should
            if should then
                came[#came + 1] = e
                module.stats.on = module.stats.on + 1
            else
                went[#went + 1] = e
                module.stats.off = module.stats.off + 1
            end
        end
    end
    for _, e in ipairs(data.on) do
        if not e.attached then
            -- its entity was destroyed since, and its hooks with it: back now, hooked again
            local ent = get_entity(e.uid)
            if ent ~= nil then
                local ok, id
                if e.index ~= nil then
                    ok, id = pcall(e.set, ent, e.index, e.proxy)
                else
                    ok, id = pcall(e.set, ent, e.proxy)
                end
                if ok and id ~= nil then
                    e.curId, e.attached, e.dead = id, true, false
                    watchDeath(ent, e.uid)
                    module.stats.again = module.stats.again + 1
                end
            end
        end
    end
    table.sort(went, function(a, b) return a.order < b.order end)
    table.sort(came, function(a, b) return a.order < b.order end)
    pairUp(went, came)
end

--- The counters, for a drill to say what its loads did.
--- @return table
function module.counts()
    local s = module.stats
    return { registered = s.registered, off = s.off, on = s.on, again = s.again, cleared = s.cleared }
end

--- The function behind every hook watched on this screen: where hostedState.lua reaches
--- a hosted mod's Lua state from (it keeps only the hosted mods' own).
--- @return function[]
function module.functions()
    local out = {}
    for _, e in ipairs(entries) do
        if type(e.fn) == "function" then
            out[#out + 1] = e.fn
        end
    end
    return out
end

--- How many hooks are watched on this screen, and how many of them are on.
--- @return integer all, integer on
function module.size()
    local on = 0
    for _, e in ipairs(entries) do
        if e.active then
            on = on + 1
        end
    end
    return #entries, on
end

--- What a read of an entity's field costs, watched and not, in ns (once, for the
--- report), on any entity there is; nil without one.
--- @return table?
function module.measure()
    local out = nil
    pcall(function()
        local uids = get_entities_by(0, 0, LAYER.BOTH)
        local ent = uids[1] ~= nil and get_entity(uids[1]) or nil
        if ent == nil then
            return
        end
        local mt = rawget(_G, "debug").getmetatable(ent)
        local watched, orig = rawget(mt, "__index"), watchedIndex[mt]
        if type(watched) ~= "function" or type(orig) ~= "function" then
            return
        end
        local n = 50000
        local t0 = get_ms()
        for _ = 1, n do
            local _ = watched(ent, "uid")
        end
        local t1 = get_ms()
        for _ = 1, n do
            local _ = orig(ent, "uid")
        end
        local t2 = get_ms()
        out = { watched = (t1 - t0) * 1e6 / n, plain = (t2 - t1) * 1e6 / n }
    end)
    return out
end

EntityHooks = module
return module
