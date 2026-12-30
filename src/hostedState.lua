-- A hosted mod's own Lua state across a load (dev103).
--
-- A save and a load hold the game's heap, and nothing of Lua. A hosted mod keeps a
-- great deal of what it simulates in Lua: counters, flags, timers of its own, tables
-- of the entities it looks after, the closures it registered. After rollback loads a
-- save, the replay ran the mod from where it had got to at the END of the stretch,
-- not where it was at the save: a counter a frame of the first play moved was past
-- that frame already, a flag set once (a ghost has taken its hired hand over) was set
-- before the replay reached the frame that set it. And a drill going home put the
-- engine back as it was and left the mod as the replay had left it: in another run
-- from every other machine's, which the room's position checks then found (room ZRWX,
-- dev102: drill 13's replay parted two frames in, where the first play's ghost took
-- its hired hand over, and the server stepped out of the run four seconds later).
--
-- So at every save the mod's Lua state goes with it, and every load puts it back, in
-- place. Nothing of any mod is named here: what is kept is whatever a hosted mod can
-- reach -- its sandbox's globals, the modules it required, and every function of its
-- own that anything holds (its callbacks, its timers, its entity hooks, and what the
-- engine holds of it directly) -- through table fields, metatables and the upvalues
-- of its own functions. It stops at what is not the mod's: Lua's libraries, the
-- engine's API tables and ours (every table that is a global of our state), our own
-- functions (the wrappers it is registered through), userdata and threads.
--
-- In place, because identity is the point: the closures the engine runs hold the
-- tables they hold. A table's fields are put back as they were, its metatable too;
-- an upvalue's value is put back through any one function that shares it. A table
-- whose fields did not change is left alone, so it keeps the order `pairs` walks it
-- in; one that did change gets back exactly the keys it had, and keeps its order too
-- unless the stretch grew it past its size (the report counts those). A coroutine's
-- own stack cannot be put back; the report counts the coroutines it met.
--
-- A capture compares each table with what the last capture kept of it and keeps the
-- same record when nothing changed, so a checkpoint costs a walk of the mod's state
-- and a copy of only what moved. Off with `luastate=0` in mo_rollback.on.

local module = {}

--- Table fields and upvalues a capture keeps at most. Past it, the state is not kept
--- (said once) and a load leaves the mod's Lua as it is, as before dev103.
module.LIMIT = 4000000

module.enabled = true

module.stats = {
    captures = 0, captureMs = 0, maxMs = 0, failed = 0, why = nil,
    -- since the last window was taken (module.window): what each drill's line says
    windowN = 0, windowMs = 0, windowMax = 0,
    restores = 0, putTables = 0, putCells = 0, reordered = 0,
    tables = 0, values = 0, cells = 0, functions = 0, changed = 0, threads = 0,
    -- the mod's weak tables, and the entries in them it could let go of
    weakTables = 0, weakEntries = 0,
}

local next, type, rawequal, rawget, rawset = next, type, rawequal, rawget, rawset

--- The same value: rawequal, and NaN the same as NaN (it is not equal to itself, and a
--- field holding one has not changed).
--- @return boolean
local function same(a, b)
    return rawequal(a, b) or (a ~= a and b ~= b)
end

--- The debug library, which a hosted mod's state cannot be reached without: nil if
--- this build has none.
--- @return table?
local function dbg()
    local d = rawget(_G, "debug")
    if type(d) == "table" and type(d.getupvalue) == "function" and type(d.setupvalue) == "function"
        and type(d.upvalueid) == "function" and type(d.getinfo) == "function"
        and type(d.getmetatable) == "function" and type(d.setmetatable) == "function" then
        return d
    end
    return nil
end

--- @return number
local function nowMs()
    local getMs = rawget(_G, "get_ms")
    if type(getMs) == "function" then
        local ok, ms = pcall(getMs)
        if ok and type(ms) == "number" then
            return ms
        end
    end
    return os.clock() * 1000
end

-- ------------------------------------------------------------------ whose a function is

local prefixKey = nil -- the hosted packs the cache below was made for
local fnHosted = setmetatable({}, { __mode = "k" }) -- function -> is it a hosted mod's

--- The chunk names a hosted pack's files are loaded under (modHost: "@" .. path,
--- every path under Mods/Packs/<pack>/), lower case and with forward slashes.
--- @param packs string[]
--- @return string[]
local function prefixesOf(packs)
    local out = {}
    for _, packDir in ipairs(packs) do
        out[#out + 1] = ("@mods/packs/" .. tostring(packDir) .. "/"):lower()
    end
    table.sort(out)
    return out
end

--- Is `fn` a function of a hosted mod's own code? Only its upvalues are the mod's
--- state: ours (the wrappers it is registered through) and C functions are not.
--- @param d table
--- @param fn function
--- @param prefixes string[]
--- @return boolean
local function isHosted(d, fn, prefixes)
    local known = fnHosted[fn]
    if known ~= nil then
        return known
    end
    local hosted = false
    local ok, info = pcall(d.getinfo, fn, "S")
    if ok and type(info) == "table" and info.what ~= "C" and type(info.source) == "string" then
        local src = info.source:gsub("\\", "/"):lower()
        for i = 1, #prefixes do
            local p = prefixes[i]
            if src:sub(1, #p) == p then
                hosted = true
                break
            end
        end
    end
    fnHosted[fn] = hosted
    return hosted
end

-- ------------------------------------------------------------------ what is not the mod's

--- Every table that is a global of our state, Lua's libraries and everything loaded,
--- the registry: none of it is the mod's, and a walk stops there. (The mod's own
--- globals are in its sandbox, never in ours.)
--- @param d table
--- @return table<table, boolean>
local function notTheMods(d)
    local stop = {}
    stop[_G] = true
    for _, v in next, _G do
        if type(v) == "table" then
            stop[v] = true
        end
    end
    local pkg = rawget(_G, "package")
    local loaded = type(pkg) == "table" and rawget(pkg, "loaded") or nil
    if type(loaded) == "table" then
        stop[loaded] = true
        for _, v in next, loaded do
            if type(v) == "table" then
                stop[v] = true
            end
        end
    end
    if type(d.getregistry) == "function" then
        local ok, reg = pcall(d.getregistry)
        if ok and type(reg) == "table" then
            stop[reg] = true
        end
    end
    return stop
end

--- Where the walk starts: each hosted mod's sandbox and modules, the functions of its
--- we hold (ModHost.stateRoots, EntityHooks.functions), what entities hold as
--- user_data (EntityHooks.dataValues, dev106), and those of its the engine holds itself
--- (the registry: what a mod registered without going through us).
--- @param d table
--- @return table[] roots, string[] prefixes
local function rootsOf(d)
    local roots, prefixes = {}, {}
    local mh = rawget(_G, "ModHost")
    if type(mh) ~= "table" or type(mh.stateRoots) ~= "function" then
        return roots, prefixes
    end
    local ok, r = pcall(mh.stateRoots)
    if not ok or type(r) ~= "table" then
        return roots, prefixes
    end
    prefixes = prefixesOf(r.packs or {})
    local key = table.concat(prefixes, "|")
    if key ~= prefixKey then
        prefixKey = key
        fnHosted = setmetatable({}, { __mode = "k" })
    end
    for _, v in ipairs(r.values or {}) do
        roots[#roots + 1] = v
    end
    local eh = rawget(_G, "EntityHooks")
    if type(eh) == "table" and type(eh.functions) == "function" then
        local okE, fns = pcall(eh.functions)
        if okE and type(fns) == "table" then
            for _, fn in ipairs(fns) do
                roots[#roots + 1] = fn
            end
        end
    end
    -- ...and what entities hold as user_data, which a mod may reach from nowhere else
    -- (entityHooks.lua, "user_data across a load")
    if #prefixes > 0 and type(eh) == "table" and type(eh.dataValues) == "function" then
        local okD, values = pcall(eh.dataValues)
        if okD and type(values) == "table" then
            for _, v in ipairs(values) do
                roots[#roots + 1] = v
            end
        end
    end
    if #prefixes > 0 and type(d.getregistry) == "function" then
        local okR, reg = pcall(d.getregistry)
        if okR and type(reg) == "table" then
            for _, v in next, reg do
                if type(v) == "function" and isHosted(d, v, prefixes) then
                    roots[#roots + 1] = v
                end
            end
        end
    end
    return roots, prefixes
end

-- ------------------------------------------------------------------ a capture

-- What the last capture kept of each table, reused by the next one where nothing in
-- it changed. A record is { the table, its metatable or false, k1, v1, k2, v2, ... }
-- in the order `next` walked it, and `kids`: the tables, functions and coroutines among
-- its keys, its values and its metatable, which a walk goes on to (false: none). Never
-- changed once made.
local lastRec = setmetatable({}, { __mode = "k" })
-- each function's upvalues' identities (debug.upvalueid), which stay what they are
local fnCells = setmetatable({}, { __mode = "k" })

-- What a walk goes on to, by type.
local WALKED = { table = true, ["function"] = true, thread = true }
-- ...and what it also marks as reached: a userdata may be the key a weak table keeps
-- something under (see "a mod's weak tables").
local REACHED = { table = true, ["function"] = true, thread = true, userdata = true }
-- What a weak table lets go of: objects, never a number, a boolean or a string.
local COLLECTABLE = { table = true, ["function"] = true, thread = true, userdata = true }

-- ------------------------------------------------------------------ a mod's weak tables
--
-- What a mod holds weakly, a capture holds weakly too (dev108).
--
-- A table with `__mode` keeps its entries only while something else holds what they
-- refer to: a cache of what the mod has made of things, private data kept under the
-- object it belongs to. Until dev108 a record held every field of every table, weak
-- or not, and the last record of each table was kept for the next capture to compare
-- with. So from the first save on, nothing a hosted mod held weakly was ever
-- collected: its caches only grew, its state with them (10,278 tables at 1-1 and
-- 13,622 at 2-3 in room ZMAQ, a capture 41 ms and then 88), and the mod went on
-- finding in them what, on a machine that keeps no saves, was gone -- the simulation
-- server. Room MHFA: the two players' mod states were of one size at every drill up
-- to 2-1 (12,282 tables) and 2,118 tables apart on 2-2, with every line of their logs
-- alike until then. A size that parts while the play does not is what was collected
-- on one machine and not on the other.
--
-- So an entry a weak table could let go of is kept in a table as weak as its own
-- (`rec.weak`), and a walk does not go on to what is held weakly:
--   * weak values: the value is the mod's state only if something else holds it, and
--     the walk reaches it there;
--   * weak keys: the value lives as long as its key does (an ephemeron), so the walk
--     goes on to it once the key has been reached some other way, and not before;
--   * an entry with nothing collectable in it (a number under a string) is an
--     ordinary field.
-- A load puts back the entries still alive. One collected since the save was garbage
-- at the save too, or its holder's record would have kept it.

-- Whether a field changed, where it is hot (a capture's walk, a restore's check):
-- `a ~= b and (a == a or b == b)`. `~=` and not rawequal, which costs a call per field:
-- two tables or userdata that are not the same object are compared by their __eq, if
-- they have one, and two it calls equal are the same value to us (a Vec2 for a Vec2,
-- an entity for its entity). NaN is the same as NaN. Putting a table back (putBack)
-- goes by identity.

-- Prediction alone has a deadline. Abandon this read-only walk before
-- committing a partial snapshot. Check within large tables too, including
-- the second walk when an old record no longer matches.
local function checkDeadline(deadline)
    if nowMs() >= deadline then
        error("prediction checkpoint deadline reached", 0)
    end
end

--- A new record of table `v`: its metatable and fields as they are, and its kids.
--- @return table rec, integer n # n: the record's last index
local function newRecord(v, mt, deadline)
    local rec = { v, mt }
    local kids, nk = nil, 0
    local n = 2
    for k, x in next, v do
        if deadline and n % 2048 == 0 then checkDeadline(deadline) end
        rec[n + 1], rec[n + 2] = k, x
        n = n + 2
        if REACHED[type(k)] then
            nk = nk + 1
            kids = kids or {}
            kids[nk] = k
        end
        if REACHED[type(x)] then
            nk = nk + 1
            kids = kids or {}
            kids[nk] = x
        end
    end
    if mt then
        nk = nk + 1
        kids = kids or {}
        kids[nk] = mt
    end
    rec.kids = kids or false
    return rec, n
end

--- Which of a table's sides are weak, by its metatable's `__mode`.
--- @param mt table|false
--- @return boolean weakKeys, boolean weakValues
local function weakness(mt)
    local mode = mt and rawget(mt, "__mode")
    if type(mode) ~= "string" then
        return false, false
    end
    return mode:find("k", 1, true) ~= nil, mode:find("v", 1, true) ~= nil
end

--- A record of a weak table `v` (see "a mod's weak tables"): its ordinary fields as in
--- any record; the entries it could let go of in `rec.weak`, as weak as its own. Made
--- afresh at every capture: what the last one held may have been collected since.
--- @return table rec, integer fields
--- @return table? eph # k1, x1, k2, x2, ...: values to walk once their key is reached
local function weakRecord(v, mt, weakK, weakV, deadline)
    local rec = { v, mt }
    local weak = setmetatable({}, { __mode = (weakK and "k" or "") .. (weakV and "v" or "") })
    local kids, nk = nil, 0
    local eph, ne = nil, 0
    local n, fields = 2, 0
    for k, x in next, v do
        fields = fields + 1
        if deadline and fields % 1024 == 0 then checkDeadline(deadline) end
        local tk, tx = type(k), type(x)
        local kWeak = weakK and COLLECTABLE[tk]
        local xWeak = weakV and COLLECTABLE[tx]
        if kWeak or xWeak then
            weak[k] = x
            if not kWeak and REACHED[tk] then
                nk = nk + 1
                kids = kids or {}
                kids[nk] = k -- the key of a weak value is held as any key is
            end
            if kWeak and not xWeak and REACHED[tx] then
                eph = eph or {}
                eph[ne + 1], eph[ne + 2] = k, x
                ne = ne + 2
            end
        else
            rec[n + 1], rec[n + 2] = k, x
            n = n + 2
            if REACHED[tk] then
                nk = nk + 1
                kids = kids or {}
                kids[nk] = k
            end
            if REACHED[tx] then
                nk = nk + 1
                kids = kids or {}
                kids[nk] = x
            end
        end
    end
    nk = nk + 1
    kids = kids or {}
    kids[nk] = mt
    rec.kids = kids
    rec.weak = weak
    return rec, fields, eph
end

--- The mod's Lua state now: a record of every table of its, and the value of every
--- upvalue of its functions. nil when nothing is hosted (or it is turned off); a
--- table with `failed` when it could not be kept.
--- @param deadline number? # absolute get_ms time, raises on expiry
--- @return table?
function module.capture(deadline)
    if not module.enabled then
        return nil
    end
    local d = dbg()
    if d == nil then
        return { failed = "this build has no debug library to reach a mod's state with" }
    end
    local t0 = nowMs()
    local roots, prefixes = rootsOf(d)
    if #prefixes == 0 then
        return nil
    end
    local stop = notTheMods(d)
    for i = 1, #roots do
        stop[roots[i]] = nil -- a root is the mod's, wherever else it is held
    end
    local getupvalue, upvalueid, getmetatable = d.getupvalue, d.upvalueid, d.getmetatable
    local limit = module.LIMIT
    local seen, cellSeen = {}, {}
    local recs, nrec = {}, 0
    local cells, ncell = {}, 0
    local stack, top = {}, 0
    local values, changed, threads, fns = 0, 0, 0, 0
    local weakTables, weakEntries = 0, 0
    -- weak keys not reached yet -> the values kept under them, walked once they are
    local pending = {}
    for i = 1, #roots do
        top = top + 1
        stack[top] = roots[i]
    end
    local visited = 0
    while top > 0 do
        if deadline then
            if visited % 128 == 0 then checkDeadline(deadline) end
            visited = visited + 1
        end
        local v = stack[top]
        stack[top] = nil
        top = top - 1
        if not seen[v] then
            seen[v] = true
            local waiting = pending[v]
            if waiting ~= nil then
                -- the key of an ephemeron, reached: what is kept under it is the mod's
                pending[v] = nil
                for j = 1, #waiting do
                    top = top + 1
                    stack[top] = waiting[j]
                end
            end
            local tv = type(v)
            local mt = tv == "table" and not stop[v] and (getmetatable(v) or false)
            local weakK, weakV = false, false
            if mt then
                weakK, weakV = weakness(mt)
            end
            if weakK or weakV then
                local rec, fields, eph = weakRecord(v, mt, weakK, weakV, deadline)
                lastRec[v] = nil -- never the one to compare the next capture's with
                nrec = nrec + 1
                recs[nrec] = rec
                weakTables = weakTables + 1
                weakEntries = weakEntries + fields - (#rec - 2) // 2
                local kids = rec.kids
                for j = 1, #kids do
                    top = top + 1
                    stack[top] = kids[j]
                end
                if eph ~= nil then
                    for j = 1, #eph, 2 do
                        local k, x = eph[j], eph[j + 1]
                        if seen[k] then
                            top = top + 1
                            stack[top] = x
                        else
                            local list = pending[k]
                            if list == nil then
                                list = {}
                                pending[k] = list
                            end
                            list[#list + 1] = x
                        end
                    end
                end
                values = values + fields
                if values > limit then
                    return module.failedCapture(string.format(
                        "more than %d table fields and upvalues", limit))
                end
            elseif tv == "table" then
                if not stop[v] then
                    local prev = lastRec[v]
                    local rec, n = nil, 2
                    if prev ~= nil and rawequal(prev[2], mt) then
                        -- the same as the last capture's? (see "whether a field changed")
                        local last = #prev
                        for k, x in next, v do
                            if deadline and n % 2048 == 0 then checkDeadline(deadline) end
                            local px = prev[n + 2]
                            if prev[n + 1] ~= k or (px ~= x and (px == px or x == x)) then
                                n = -1
                                break
                            end
                            n = n + 2
                        end
                        if n == last then
                            rec = prev
                        end
                    end
                    if rec == nil then
                        rec, n = newRecord(v, mt, deadline)
                        lastRec[v] = rec
                        changed = changed + 1
                    end
                    nrec = nrec + 1
                    recs[nrec] = rec
                    local kids = rec.kids
                    if kids then
                        for j = 1, #kids do
                            top = top + 1
                            stack[top] = kids[j]
                        end
                    end
                    values = values + (n - 2) // 2
                    if values > limit then
                        return module.failedCapture(string.format(
                            "more than %d table fields and upvalues", limit))
                    end
                end
            elseif tv == "function" then
                if isHosted(d, v, prefixes) then
                    fns = fns + 1
                    local ids = fnCells[v]
                    if ids == nil then
                        ids = {}
                        local i = 1
                        while getupvalue(v, i) ~= nil do
                            ids[i] = upvalueid(v, i)
                            i = i + 1
                        end
                        fnCells[v] = ids
                    end
                    for i = 1, #ids do
                        local id = ids[i]
                        if not cellSeen[id] then
                            cellSeen[id] = true
                            local _, x = getupvalue(v, i)
                            cells[ncell + 1], cells[ncell + 2], cells[ncell + 3] = v, i, x
                            ncell = ncell + 3
                            if REACHED[type(x)] then
                                top = top + 1
                                stack[top] = x
                            end
                        end
                    end
                    values = values + #ids
                    if values > limit then
                        return module.failedCapture(string.format(
                            "more than %d table fields and upvalues", limit))
                    end
                end
            elseif tv == "thread" then
                threads = threads + 1
            end
        end
    end
    local ms = nowMs() - t0
    local s = module.stats
    s.captures = s.captures + 1
    s.captureMs = s.captureMs + ms
    if ms > s.maxMs then
        s.maxMs = ms
    end
    s.windowN, s.windowMs = s.windowN + 1, s.windowMs + ms
    if ms > s.windowMax then
        s.windowMax = ms
    end
    s.tables, s.values, s.cells, s.functions = nrec, values, ncell // 3, fns
    s.changed, s.threads = changed, threads
    s.weakTables, s.weakEntries = weakTables, weakEntries
    return { recs = recs, cells = cells, ms = ms }
end

--- How big the hosted mods' Lua state is now, and nothing kept of it: for every
--- machine to say at every floor, the simulation server too, which keeps no saves
--- (dev108). What a mod holds strongly follows from the play, so two machines in step
--- count the same tables and fields; what it holds weakly comes and goes with each
--- machine's collector, and is counted apart. Room MHFA's two players were 2,118
--- tables apart on 2-2 with their logs alike, and nothing but a line in each one's
--- rollback report said so.
--- @return table? # { tables, values, weakTables, weakEntries, ms }; nil: nothing hosted
function module.size()
    local d = dbg()
    if d == nil then
        return nil
    end
    local t0 = nowMs()
    local roots, prefixes = rootsOf(d)
    if #prefixes == 0 then
        return nil
    end
    local stop = notTheMods(d)
    for i = 1, #roots do
        stop[roots[i]] = nil
    end
    local getupvalue, upvalueid, getmetatable = d.getupvalue, d.upvalueid, d.getmetatable
    local seen, cellSeen, pending = {}, {}, {}
    local stack, top = {}, 0
    local tables, values, weakTables, weakEntries = 0, 0, 0, 0
    for i = 1, #roots do
        top = top + 1
        stack[top] = roots[i]
    end
    while top > 0 do
        local v = stack[top]
        stack[top] = nil
        top = top - 1
        if not seen[v] then
            seen[v] = true
            local waiting = pending[v]
            if waiting ~= nil then
                pending[v] = nil
                for j = 1, #waiting do
                    top = top + 1
                    stack[top] = waiting[j]
                end
            end
            local tv = type(v)
            if tv == "table" then
                if not stop[v] then
                    local mt = getmetatable(v) or false
                    local weakK, weakV = false, false
                    if mt then
                        weakK, weakV = weakness(mt)
                        top = top + 1
                        stack[top] = mt
                    end
                    tables = tables + 1
                    if weakK or weakV then
                        weakTables = weakTables + 1
                    end
                    for k, x in next, v do
                        local tk, tx = type(k), type(x)
                        local kWeak = weakK and COLLECTABLE[tk]
                        local xWeak = weakV and COLLECTABLE[tx]
                        if kWeak or xWeak then
                            weakEntries = weakEntries + 1
                            if not kWeak and REACHED[tk] then
                                top = top + 1
                                stack[top] = k
                            end
                            if kWeak and not xWeak and REACHED[tx] then
                                if seen[k] then
                                    top = top + 1
                                    stack[top] = x
                                else
                                    local list = pending[k]
                                    if list == nil then
                                        list = {}
                                        pending[k] = list
                                    end
                                    list[#list + 1] = x
                                end
                            end
                        else
                            values = values + 1
                            if REACHED[tk] then
                                top = top + 1
                                stack[top] = k
                            end
                            if REACHED[tx] then
                                top = top + 1
                                stack[top] = x
                            end
                        end
                    end
                end
            elseif tv == "function" then
                if isHosted(d, v, prefixes) then
                    local i = 1
                    while true do
                        local name, x = getupvalue(v, i)
                        if name == nil then
                            break
                        end
                        local id = upvalueid(v, i)
                        if not cellSeen[id] then
                            cellSeen[id] = true
                            values = values + 1
                            if REACHED[type(x)] then
                                top = top + 1
                                stack[top] = x
                            end
                        end
                        i = i + 1
                    end
                end
            end
        end
    end
    return { tables = tables, values = values, weakTables = weakTables,
        weakEntries = weakEntries, ms = nowMs() - t0 }
end

--- A capture that could not be kept, said once in the stats.
--- @param why string
--- @return table
function module.failedCapture(why)
    local s = module.stats
    s.failed = s.failed + 1
    s.why = why
    return { failed = why }
end

-- ------------------------------------------------------------------ a restore

--- Does `t` hold exactly what `rec` kept, in the same order?
--- @param getmetatable function
--- @param t table
--- @param rec table
--- @return boolean
local function holds(getmetatable, t, rec)
    if not rawequal(getmetatable(t) or false, rec[2]) then
        return false
    end
    local n = 2
    for k, x in next, t do
        local rx = rec[n + 2]
        if rec[n + 1] ~= k or (rx ~= x and (rx == rx or x == x)) then -- (whether a field changed)
            return false
        end
        n = n + 2
    end
    return n == #rec
end

--- Put `t`'s fields back to `rec`'s: the ones it did not have go, the ones it had come
--- back, the changed ones are set. Only what differs is touched.
--- @param d table
--- @param t table
--- @param rec table
local function putBack(d, t, rec)
    local want = {}
    for j = 3, #rec, 2 do
        want[rec[j]] = rec[j + 1]
    end
    for k in next, t do
        if want[k] == nil then
            rawset(t, k, nil) -- clearing a field as we walk is allowed
        end
    end
    for j = 3, #rec, 2 do
        local k, x = rec[j], rec[j + 1]
        if not same(rawget(t, k), x) then
            rawset(t, k, x)
        end
    end
    local mt = rec[2] or nil
    if not rawequal(d.getmetatable(t), mt) then
        d.setmetatable(t, mt)
    end
end

--- Does the weak table `t` hold what `rec` kept of it and is still alive, and nothing
--- else?
--- @return boolean
local function holdsWeak(getmetatable, t, rec)
    if not rawequal(getmetatable(t) or false, rec[2]) then
        return false
    end
    local want = 0
    for j = 3, #rec, 2 do
        if not same(rawget(t, rec[j]), rec[j + 1]) then
            return false
        end
        want = want + 1
    end
    for k, x in next, rec.weak do
        if not same(rawget(t, k), x) then
            return false
        end
        want = want + 1
    end
    local have = 0
    for _ in next, t do
        have = have + 1
    end
    return have == want
end

--- Put a weak table's entries back: its ordinary fields, and of those it could let go
--- of, the ones still alive. What it has taken on since goes.
local function putBackWeak(d, t, rec)
    local want = {}
    for j = 3, #rec, 2 do
        want[rec[j]] = rec[j + 1]
    end
    for k, x in next, rec.weak do
        want[k] = x
    end
    for k in next, t do
        if want[k] == nil then
            rawset(t, k, nil) -- clearing a field as we walk is allowed
        end
    end
    for k, x in next, want do
        if not same(rawget(t, k), x) then
            rawset(t, k, x)
        end
    end
    local mt = rec[2] or nil
    if not rawequal(d.getmetatable(t), mt) then
        d.setmetatable(t, mt)
    end
end

--- After a load: the mod's Lua state as `data` kept it.
--- @param data table?
--- @return table? # what it put back: { tables, cells, reordered }
function module.restore(data)
    if type(data) ~= "table" or data.failed ~= nil or type(data.recs) ~= "table" then
        return nil
    end
    local d = dbg()
    if d == nil then
        return nil
    end
    local getmetatable = d.getmetatable
    local put, reordered = 0, 0
    local recs = data.recs
    for i = 1, #recs do
        local rec = recs[i]
        local t = rec[1]
        if rec.weak ~= nil then
            -- a weak table: its entries still alive, in whatever order it keeps them
            if not holdsWeak(getmetatable, t, rec) then
                putBackWeak(d, t, rec)
                put = put + 1
            end
        elseif not holds(getmetatable, t, rec) then
            putBack(d, t, rec)
            put = put + 1
            if not holds(getmetatable, t, rec) then
                reordered = reordered + 1 -- the same fields, walked in another order
            end
        end
    end
    local cells, putCells = data.cells, 0
    local getupvalue, setupvalue = d.getupvalue, d.setupvalue
    for j = 1, #cells, 3 do
        local fn, i, x = cells[j], cells[j + 1], cells[j + 2]
        local _, now = getupvalue(fn, i)
        if not same(now, x) then
            setupvalue(fn, i, x)
            putCells = putCells + 1
        end
    end
    local s = module.stats
    s.restores = s.restores + 1
    s.putTables = s.putTables + put
    s.putCells = s.putCells + putCells
    s.reordered = s.reordered + reordered
    return { tables = put, cells = putCells, reordered = reordered }
end

--- The counters a drill reports the difference of.
--- @return table
function module.counts()
    local s = module.stats
    return { tables = s.putTables, cells = s.putCells, reordered = s.reordered, failed = s.failed }
end

--- The captures since the last call: how many, and what they took on average and at
--- worst. JOSE's report gave the first capture's cost only (62 and 135 ms, every table
--- new), which is not what a checkpoint every two seconds costs after it.
--- @return integer n, number avgMs, number maxMs
function module.window()
    local s = module.stats
    local n, ms, worst = s.windowN, s.windowMs, s.windowMax
    s.windowN, s.windowMs, s.windowMax = 0, 0, 0
    return n, n > 0 and ms / n or 0, worst
end

--- What the last capture kept, for the report.
--- @return string
function module.describe()
    local s = module.stats
    if s.captures == 0 then
        return s.failed > 0 and ("not kept: " .. tostring(s.why)) or "nothing captured yet"
    end
    return string.format("%d tables, %d fields and upvalues, %d upvalues of %d of its functions;"
        .. " a capture took %.1f ms (%d tables changed since the last)%s", s.tables, s.values,
        s.cells, s.functions, s.captureMs / s.captures, s.changed,
        (s.threads > 0 and string.format("; %d coroutines, whose own stacks are not put back",
            s.threads) or "")
        .. (s.weakTables > 0 and string.format("; %d weak %s, %d of their entries held as"
            .. " weakly as the mod holds them", s.weakTables,
            s.weakTables == 1 and "table" or "tables", s.weakEntries) or ""))
end

HostedState = module
return module
