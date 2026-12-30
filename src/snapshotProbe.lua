--- Modded Online — the snapshot experiment (`mo_snapshot.on`). See SNAPSHOT_EXPERIMENT.md.
---
--- Phase 2 of the server plan corrects the players' worlds from the simulation
--- server's mid-floor, and phase 3 rolls a client back to the server's state. Both
--- rest on questions nobody has measured:
---
---   1. ROUND TRIP (solo only). Does the engine's own save state restore everything,
---      and does the world replay to the same place from the same inputs after a
---      load? Save at a frame, record the pad for N frames and capture, load, replay
---      the same N inputs, capture again. Also: how much of a hosted mod's state does
---      a save state NOT restore (it lives in Lua, outside the engine's memory)?
---   2. ACROSS MACHINES (in a networked run, passive). What does a Lua-readable
---      snapshot of the world look like on two machines at the same lockstep frame,
---      which fields agree, and how big is it? Each machine dumps one at fixed
---      offsets of every floor; tools/snapshot_diff.py compares them.
---
--- What it cannot answer: whether the save state's raw memory can be MOVED between
--- machines. Lua cannot read those bytes; that needs a native helper. This measures
--- what has to be true before it is worth writing one (question 1), and the
--- alternative a serializer of our own would be built on (question 2).
---
--- Everything is off unless the flag exists, and the round trip never runs inside a
--- room: loading a state there would put this machine on a different timeline from
--- everyone else's.

local module = {}

local FLAG = PackPath("mo_snapshot.on")
local REPORT = PackPath("mo_snapshot_report.txt")

--- @class SnapshotOptions
--- @field frames integer   # frames recorded, then replayed
--- @field after integer    # frames into a level before the save
--- @field runs integer     # round trips per session
--- @field slot integer     # save-state slot (1..4; the game uses them online only)
--- @field at integer[]     # lockstep offsets dumped in a networked run
module.defaults = { frames = 300, after = 180, runs = 3, slot = 1, at = { 60, 600 } }

--- `key=value` lines; anything else is ignored. Empty file = the defaults.
--- @param text string
--- @return SnapshotOptions
function module.parseOptions(text)
    local o = {}
    for k, v in pairs(module.defaults) do
        o[k] = v
    end
    for line in (text or ""):gmatch("[^\r\n]+") do
        local key, value = line:match("^%s*(%a+)%s*=%s*(.-)%s*$")
        if key == "at" then
            local at = {}
            for n in value:gmatch("%d+") do
                at[#at + 1] = math.tointeger(tonumber(n))
            end
            if #at > 0 then
                o.at = at
            end
        elseif key ~= nil and module.defaults[key] ~= nil then
            local n = math.tointeger(tonumber(value))
            if n ~= nil and n > 0 then
                o[key] = n
            end
        end
    end
    o.slot = math.max(1, math.min(4, o.slot))
    return o
end

local options = nil
pcall(function()
    local f = io.open(FLAG, "r")
    if f ~= nil then
        options = module.parseOptions(f:read("*a") or "")
        f:close()
    end
end)

--- @return boolean
function module.enabled()
    return options ~= nil
end

-- ------------------------------------------------------------------ the report

local reportLines = 0

--- Appended and closed every line: a load_state that takes the game down must
--- still leave the line saying it was about to run.
local function report(fmt, ...)
    if reportLines >= 2000 then
        return
    end
    reportLines = reportLines + 1
    local ok, text = pcall(string.format, fmt, ...)
    pcall(function()
        local f = io.open(REPORT, reportLines == 1 and "w" or "a")
        if f ~= nil then
            f:write("[" .. os.date("%H:%M:%S") .. "] " .. (ok and text or tostring(fmt)) .. "\n")
            f:close()
        end
    end)
end
module.report = report

-- ------------------------------------------------------------------ a snapshot

-- What is read off every entity. Each is read in its own pcall: a field an entity
-- type does not have is simply absent from it.
local ENTITY_FIELDS = {
    "x", "y", "layer", "flags", "more_flags", "velocityx", "velocityy", "health",
    "state", "last_state", "move_state", "stun_timer", "owner_uid", "holding_uid",
    "idle_counter", "animation_frame", "angle", "price", "timer", "falling_timer",
}

-- The run's own counters, on the engine's state. The same rule.
local STATE_FIELDS = {
    "screen", "world", "level", "theme", "time_level", "time_total", "level_count",
    "money_shop_total", "kali_favor", "kali_status", "shoppie_aggro",
    "shoppie_aggro_next", "quest_flags", "presence_flags", "special_visibility_flags",
}

local function readField(obj, name)
    local ok, v = pcall(function()
        return obj[name]
    end)
    if not ok then
        return nil
    end
    local kind = type(v)
    if kind == "number" or kind == "boolean" or kind == "string" then
        return v
    end
    if kind == "userdata" or kind == "table" then
        -- an entity-valued field (overlay): its uid
        local okUid, uid = pcall(function()
            return v.uid
        end)
        if okUid and math.type(uid) == "integer" then
            return uid
        end
    end
    return nil
end

--- Everything Lua can see of the world right now.
--- @return table
function module.capture()
    local snap = { state = {}, prng = {}, seed = {}, entities = {}, count = 0 }
    local st = get_local_state()
    for _, name in ipairs(STATE_FIELDS) do
        snap.state[name] = readField(st, name)
    end
    pcall(function()
        for class = 0, 9 do
            local a, b = prng:get_pair(class)
            snap.prng[#snap.prng + 1] = { a, b }
        end
    end)
    pcall(function()
        local a, b = get_adventure_seed()
        snap.seed = { a, b }
    end)
    pcall(function()
        if ModHost ~= nil and ModHost.runStateDigest ~= nil then
            snap.run = ModHost.runStateDigest()
        end
    end)
    local uids = {}
    pcall(function()
        uids = get_entities_by(0, MASK.ANY or 0, LAYER.BOTH)
    end)
    for _, uid in ipairs(uids) do
        local e = get_entity(uid)
        if e ~= nil then
            local rec = {}
            pcall(function()
                rec.type = e.type.id
            end)
            for _, name in ipairs(ENTITY_FIELDS) do
                rec[name] = readField(e, name)
            end
            rec.overlay = readField(e, "overlay")
            snap.entities[math.tointeger(uid)] = rec
            snap.count = snap.count + 1
        end
    end
    return snap
end

-- ------------------------------------------------------------------ comparing

--- The engine's name for an entity type, for a line a person reads: "419 ITEM_LAMPFLAME".
--- Room REGR's drill said `uid 4358 type 869`, which had to be looked up
--- (LOGICAL_STATICLAVA_SOUND_SOURCE).
local typeNames = nil
--- @param id any
--- @return string
local function typeLabel(id)
    if typeNames == nil then
        typeNames = {}
        local t = rawget(_G, "ENT_TYPE")
        if type(t) == "table" then
            for name, value in pairs(t) do
                if type(value) == "number" and (typeNames[value] == nil or name < typeNames[value]) then
                    typeNames[value] = name
                end
            end
        end
    end
    local name = id ~= nil and typeNames[id] or nil
    return name ~= nil and (tostring(id) .. " " .. name) or tostring(id)
end
module.typeLabel = typeLabel

--- A diff's missing or extra entities by type, most first: "912 LIQUID_LAVA x8, ...".
--- @param counts table? # type -> how many
--- @param max integer?
--- @return string
function module.typeCounts(counts, max)
    max = max or 6
    local rows = {}
    for t, n in pairs(counts or {}) do
        rows[#rows + 1] = { t = t, n = n }
    end
    table.sort(rows, function(x, y)
        if x.n ~= y.n then
            return x.n > y.n
        end
        return x.t < y.t
    end)
    local parts = {}
    for i = 1, math.min(#rows, max) do
        parts[#parts + 1] = string.format("%s x%d", typeLabel(rows[i].t), rows[i].n)
    end
    if #rows > max then
        parts[#parts + 1] = string.format("(+%d more types)", #rows - max)
    end
    return #parts > 0 and table.concat(parts, ", ") or "none"
end

local function same(a, b)
    if a == b then
        return true
    end
    -- nan
    return type(a) == "number" and type(b) == "number" and a ~= a and b ~= b
end

-- How many of the entities that differ get a line of their own in entityLines.
local ENTITY_LINES = 8

--- A field's name, sorted as text (a record's keys are its fields' names).
local function byText(x, y)
    return tostring(x) < tostring(y)
end

--- What differs between two snapshots, by field: { fields = { name = n },
--- state = { name }, missing = n, extra = n, entities = n, prng = bool, run = bool,
--- missingTypes = { type = n }, extraTypes = { type = n }, entityLines = { line } }.
--- entityLines has one line for each of the first entities that differ (by uid),
--- every field that differs on it, by name: room XWKS's drill showed four fields of
--- one tadpole and nothing of the eight other entities that had moved.
--- @param a table
--- @param b table
--- @return table
function module.diff(a, b)
    local d = { fields = {}, state = {}, missing = 0, extra = 0, entities = 0,
        prng = false, seed = false, run = not same(a.run, b.run), examples = {},
        missingTypes = {}, extraTypes = {}, entityLines = {} }
    for _, name in ipairs(STATE_FIELDS) do
        if not same(a.state[name], b.state[name]) then
            d.state[#d.state + 1] = name
        end
    end
    for i = 1, math.max(#a.prng, #b.prng) do
        local pa, pb = a.prng[i] or {}, b.prng[i] or {}
        if not same(pa[1], pb[1]) or not same(pa[2], pb[2]) then
            d.prng = true
        end
    end
    d.seed = not same(a.seed[1], b.seed[1]) or not same(a.seed[2], b.seed[2])
    local uids = {}
    for uid in pairs(a.entities) do
        uids[#uids + 1] = uid
    end
    table.sort(uids)
    for _, uid in ipairs(uids) do
        local ea, eb = a.entities[uid], b.entities[uid]
        if eb == nil then
            d.missing = d.missing + 1
            if ea.type ~= nil then
                d.missingTypes[ea.type] = (d.missingTypes[ea.type] or 0) + 1
            end
        else
            local names = {}
            for name, va in pairs(ea) do
                if not same(va, eb[name]) then
                    d.fields[name] = (d.fields[name] or 0) + 1
                    names[#names + 1] = name
                end
            end
            if #names > 0 then
                d.entities = d.entities + 1
                table.sort(names, byText)
                local parts = {}
                for _, name in ipairs(names) do
                    if #d.examples < 10 then
                        d.examples[#d.examples + 1] = string.format("uid %d type %s %s: %s vs %s",
                            uid, typeLabel(ea.type), name, tostring(ea[name]), tostring(eb[name]))
                    end
                    parts[#parts + 1] = string.format("%s %s vs %s", tostring(name),
                        tostring(ea[name]), tostring(eb[name]))
                end
                if #d.entityLines < ENTITY_LINES then
                    d.entityLines[#d.entityLines + 1] = string.format("uid %d %s: %s", uid,
                        typeLabel(ea.type), table.concat(parts, ", "))
                end
            end
        end
    end
    for uid, eb in pairs(b.entities) do
        if a.entities[uid] == nil then
            d.extra = d.extra + 1
            if eb.type ~= nil then
                d.extraTypes[eb.type] = (d.extraTypes[eb.type] or 0) + 1
            end
        end
    end
    return d
end

--- @param d table
--- @return boolean
function module.identical(d)
    return next(d.fields) == nil and #d.state == 0 and d.missing == 0 and d.extra == 0
        and not d.prng and not d.seed
end

--- @param d table
--- @return string
function module.describe(d)
    if module.identical(d) then
        return "IDENTICAL" .. (d.run and " (hosted mod state differs)" or "")
    end
    local fields = {}
    for name, n in pairs(d.fields) do
        fields[#fields + 1] = string.format("%s x%d", name, n)
    end
    table.sort(fields)
    return string.format("DIFFERENT: %d entities differ (%s), %d missing, %d extra, "
        .. "state [%s], prng %s, seed %s, hosted mod state %s",
        d.entities, table.concat(fields, ", "), d.missing, d.extra,
        table.concat(d.state, " "), d.prng and "DIFFERS" or "same",
        d.seed and "DIFFERS" or "same", d.run and "DIFFERS" or "same")
end

-- ------------------------------------------------------------------ writing one

local ESCAPES = { ['"'] = '\\"', ["\\"] = "\\\\", ["\n"] = "\\n", ["\r"] = "\\r", ["\t"] = "\\t" }

--- A JSON string. Not %q: Lua's escapes (\9, \0) are not JSON's.
local function jsonString(text)
    return '"' .. text:gsub('[%c"\\]', function(c)
        return ESCAPES[c] or string.format("\\u%04x", c:byte())
    end) .. '"'
end

local function encode(v, out)
    local kind = type(v)
    if kind == "table" then
        local keys = {}
        for k in pairs(v) do
            keys[#keys + 1] = k
        end
        -- an array only when the keys are exactly 1..n: the entity table is keyed by
        -- uid, which starts at 0 and has gaps
        local array = #keys > 0 and #keys == #v
        if array then
            out[#out + 1] = "["
            for i = 1, #v do
                if i > 1 then
                    out[#out + 1] = ","
                end
                encode(v[i], out)
            end
            out[#out + 1] = "]"
            return
        end
        table.sort(keys, function(x, y)
            return tostring(x) < tostring(y)
        end)
        out[#out + 1] = "{"
        for i, k in ipairs(keys) do
            if i > 1 then
                out[#out + 1] = ","
            end
            out[#out + 1] = jsonString(tostring(k)) .. ":"
            encode(v[k], out)
        end
        out[#out + 1] = "}"
    elseif kind == "number" then
        if math.type(v) == "integer" then
            out[#out + 1] = string.format("%d", v)
        elseif v ~= v or v == math.huge or v == -math.huge then
            out[#out + 1] = jsonString(tostring(v)) -- not JSON numbers
        else
            out[#out + 1] = string.format("%.17g", v)
        end
    elseif kind == "boolean" then
        out[#out + 1] = v and "true" or "false"
    elseif kind == "string" then
        out[#out + 1] = jsonString(v)
    else
        out[#out + 1] = "null"
    end
end

--- Deterministic JSON: sorted keys, floats at full precision, so two machines in
--- the same state write the same bytes.
--- @param v any
--- @return string
function module.encode(v)
    local out = {}
    encode(v, out)
    return table.concat(out)
end

--- @param snap table
--- @param name string # file name in the pack folder
--- @param meta table? # written alongside, under "meta"
--- @return integer? bytes
function module.dump(snap, name, meta)
    -- uids as string keys: always a JSON object, whatever uids there are
    local out = {}
    for k, v in pairs(snap) do
        out[k] = v
    end
    out.entities = {}
    for uid, rec in pairs(snap.entities) do
        out.entities[tostring(uid)] = rec
    end
    local text = module.encode({ meta = meta or {}, snapshot = out })
    local ok = pcall(function()
        local f = io.open(PackPath(name), "w")
        if f ~= nil then
            f:write(text)
            f:close()
        end
    end)
    return ok and #text or nil
end

-- ------------------------------------------------------------------ the round trip

--- The engine's save-state calls, whichever this build has.
--- @return table?
function module.saveApi(slot)
    if type(rawget(_G, "save_state")) == "function" and type(rawget(_G, "load_state")) == "function" then
        return {
            name = string.format("save_state/load_state slot %d", slot),
            save = function() save_state(slot) end,
            load = function() load_state(slot) end,
        }
    end
    local cls = rawget(_G, "SaveState")
    if cls ~= nil then
        local ok, handle = pcall(function()
            return cls.new()
        end)
        if ok and handle ~= nil then
            return {
                name = "SaveState:new()",
                save = function() handle:save() end,
                load = function() handle:load() end,
            }
        end
    end
    return nil
end

-- idle -> settle -> record -> replay -> idle
local trip = { phase = "idle", runs = 0, levelKey = nil }

local function levelKey(st)
    return string.format("%s-%s-%s/%s", tostring(st.world), tostring(st.level),
        tostring(st.theme), tostring(st.level_count))
end

local function abort(why)
    if trip.phase ~= "idle" then
        report("round trip %d ABORTED during %s: %s", trip.runs, trip.phase, why)
    end
    trip.phase = "idle"
end

local function soloLevel(st)
    local net = rawget(_G, "Network")
    if net ~= nil and net.isActive ~= nil and net.isActive() then
        return false -- never inside a room: see the top of this file
    end
    return st.screen == SCREEN.LEVEL and st.loading == FADE.NONE
end

--- PRE_UPDATE, ahead of everything (inputSync's gate calls it first): stash the
--- pad while recording, and put the recording back while replaying.
function module.preUpdate()
    if options == nil or trip.phase == "idle" then
        return
    end
    local slot = get_local_state().player_inputs.player_slots[1]
    if trip.phase == "record" then
        trip.stash = { slot.buttons_gameplay or 0, slot.buttons or 0 }
    elseif trip.phase == "replay" then
        local input = trip.inputs[trip.replayed + 1]
        if input ~= nil then
            slot.buttons_gameplay = input[1]
            slot.buttons = input[2]
        end
    end
end

--- Did the world move this update? time_level counts simulated frames of the level
--- and stands still on a paused one.
local function ticked(st)
    local now = st.time_level
    local moved = trip.lastTime ~= nil and now ~= trip.lastTime
    trip.lastTime = now
    return moved
end

local function finishTrip(st)
    local b = module.capture()
    local replay = module.diff(trip.a, b)
    trip.phase = "idle"
    report("round trip %d on %s, %d frames:", trip.runs, trip.level, options.frames)
    report("  load restores what was saved: %s", module.describe(trip.restore))
    report("  replay reaches the same world: %s", module.describe(replay))
    for _, line in ipairs(replay.examples) do
        report("    %s", line)
    end
    report("  hosted mod state digest: saved %s, after %d frames %s, after the load %s,"
        .. " after the replay %s", tostring(trip.s0.run), options.frames, tostring(trip.a.run),
        tostring(trip.s0b.run), tostring(b.run))
    report("  entities: %d at the save, %d after the replay", trip.s0.count, b.count)
    local tag = string.format("trip%d", trip.runs)
    module.dump(trip.s0, "mo_snapshot_" .. tag .. "_saved.json", { level = trip.level })
    module.dump(trip.s0b, "mo_snapshot_" .. tag .. "_loaded.json", { level = trip.level })
    module.dump(trip.a, "mo_snapshot_" .. tag .. "_played.json", { level = trip.level })
    module.dump(b, "mo_snapshot_" .. tag .. "_replayed.json", { level = trip.level })
end

--- POST_UPDATE, after everything else: advance the round trip.
function module.postUpdate()
    if options == nil then
        return
    end
    local st = get_local_state()
    if not soloLevel(st) then
        abort("left the level")
        trip.levelKey = nil
        return
    end
    local key = levelKey(st)
    if trip.phase ~= "idle" and key ~= trip.level then
        abort("the level changed")
    end
    local moved = ticked(st)
    if trip.phase == "idle" then
        if trip.levelKey ~= key and trip.runs < options.runs then
            trip.levelKey = key -- one try per level
            trip.phase = "settle"
            trip.level = key
            trip.frames = 0
        end
        return
    end
    if not moved then
        return
    end
    trip.frames = trip.frames + 1
    if trip.phase == "settle" then
        if trip.frames < options.after then
            return
        end
        local api = module.saveApi(options.slot)
        if api == nil then
            report("no save-state API in this build (save_state / SaveState): nothing to test")
            options.runs = 0
            abort("no API")
            return
        end
        trip.runs = trip.runs + 1
        trip.api = api
        report("round trip %d on %s: saving with %s", trip.runs, key, api.name)
        local ok, err = pcall(api.save)
        if not ok then
            report("  save FAILED: %s", tostring(err))
            abort("save failed")
            return
        end
        trip.s0 = module.capture()
        trip.inputs = {}
        trip.frames = 0
        trip.phase = "record"
    elseif trip.phase == "record" then
        trip.inputs[#trip.inputs + 1] = trip.stash or { 0, 0 }
        if #trip.inputs < options.frames then
            return
        end
        trip.a = module.capture()
        report("  recorded %d frames; about to load", #trip.inputs)
        local ok, err = pcall(trip.api.load)
        if not ok then
            report("  load FAILED: %s", tostring(err))
            abort("load failed")
            return
        end
        trip.s0b = module.capture()
        trip.restore = module.diff(trip.s0, trip.s0b)
        -- the load put the level's clock back: count ticks from there
        pcall(function()
            trip.lastTime = get_local_state().time_level
        end)
        trip.replayed = 0
        trip.phase = "replay"
    elseif trip.phase == "replay" then
        trip.replayed = trip.replayed + 1
        if trip.replayed >= #trip.inputs then
            finishTrip(st)
        end
    end
end

-- ------------------------------------------------------------------ across machines

local dumped = {}

--- POST_UPDATE in a networked run: at each `at` offset of every floor, dump. Keyed
--- by the lockstep position, so every machine dumps the same simulated frame.
function module.postUpdateNetworked()
    if options == nil or InputSync == nil or not InputSync.hasStarted() or InputSync.heldFrame() then
        return
    end
    local st = get_local_state()
    if st.screen ~= SCREEN.LEVEL then
        return
    end
    local s, f = InputSync.position()
    for _, at in ipairs(options.at) do
        local key = string.format("%d:%d", s, at)
        if f == at and not dumped[key] then
            dumped[key] = true
            local snap = module.capture()
            local name = string.format("mo_snapshot_s%d_f%d_slot%d.json", s, at, Network.slot or 0)
            local bytes = module.dump(snap, name, {
                seq = s, offset = at, slot = Network.slot, room = Network.room,
                level = levelKey(st), server = Network.isServer ~= nil and Network.isServer(),
            })
            report("networked: %s, %d entities, %s bytes", name, snap.count, tostring(bytes))
        end
    end
end

if options ~= nil then
    report("snapshot experiment on: frames=%d after=%d runs=%d slot=%d at=%s",
        options.frames, options.after, options.runs, options.slot, table.concat(options.at, ","))
    local function tail(fn, name)
        if InputSync ~= nil and InputSync.ordered ~= nil then
            return InputSync.ordered(ON.POST_UPDATE, name, fn, true)
        end
        return set_callback(fn, ON.POST_UPDATE)
    end
    tail(function()
        SafeCall("snapshotProbe:postUpdate", module.postUpdate)
        SafeCall("snapshotProbe:postUpdateNetworked", module.postUpdateNetworked)
    end, "snapshotProbe")
end

SnapshotProbe = module
return module
