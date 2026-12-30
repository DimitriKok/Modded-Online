"""A fake of Overlunky's per-entity hooks, as a load sees them (dev102).

What is faithful to Overlunky (hookable_vtable.inl, vtable_hook.hpp, hook_handler.hpp,
savestate.cpp) and matters to entityHooks.lua:

  * the entities are in the "heap" (`heap`), which a save copies and a load puts back,
    the allocator with them -- an entity spawned again after a load gets the address
    it had;
  * an entity's hooks are kept by its address (`hookLists[ptr]`), outside the heap,
    with ids counted per address; its destructor runs its dtor hooks, then drops them
    all;
  * `clear_virtual` only marks a hook cleared (it stops running at once); the engine
    carries the clear out at its next update (`clearPending`), finding the entity by
    its uid -- an entity not there then keeps the hook, and the clear is forgotten;
  * a bare `clear_callback()` inside a hook clears that hook;
  * sol2's registry: each entity class's metatable, with a `__type` and an `__index`
    function that answers a method without needing the instance; other types' too;
  * an entity's `user_data` (lua_backend.cpp, LuaBackend::user_datas) is in a map of the
    script's own, by uid, outside the heap: a save and a load do not touch it, the
    entity's destructor erases it, every set runs the ON.USER_DATA callbacks, and the
    engine itself sets a carried-over one past the class's `__newindex`
    (`engineSetUserData`).

`hooksOf(uid)` says what the engine would run for an entity; `runEntities()` runs
the update (each entity's pre and post update_state_machine hooks around its move).
"""

ENTITY_ENGINE = r"""
MASK = MASK or {}
MASK.ANY = MASK.ANY or 0
LAYER = LAYER or {}
LAYER.BOTH = LAYER.BOTH or -128
ENGINE_NONE = 4294967295

local function deep(v)
    if type(v) ~= "table" then return v end
    local out = {}
    for k, x in pairs(v) do out[k] = deep(x) end
    return out
end
deepcopy = deep

-- in the save
heap = { ents = {}, nextUid = 1, nextPtr = 100, free = {} }
-- out of it
hookLists = {}           -- ptr -> { counter, pre = { [vfn] = { {id, fn} } }, post = ... }
pendingClears, clearedSet = {}, {}
spawnCallbacks, nextSpawnId = {}, 9000
userDatas = {}           -- uid -> what a script put in the entity's user_data
userDataCallbacks = {}   -- ON.USER_DATA: run on every set
currentHook = nil        -- the hook running now: { id, uid }

function engineCleared(id, uid)
    return clearedSet[tostring(uid) .. "|" .. tostring(id)] == true
end

local function lists(ptr)
    local h = hookLists[ptr]
    if h == nil then
        h = { counter = 0, pre = {}, post = {} }
        hookLists[ptr] = h
    end
    return h
end

local VNAME = { [2] = "update_state_machine", [3] = "kill", [48] = "damage" }

local function binding(when, vfn)
    return function(self, fn)
        if type(fn) ~= "function" then
            error("sol: argument 2 is not a function", 2)
        end
        local e = heap.ents[rawget(self, "_u")]
        local h = lists(e.ptr)
        local id = h.counter
        h.counter = h.counter + 1
        local l = h[when][vfn] or {}
        h[when][vfn] = l
        l[#l + 1] = { id = id, fn = fn }
        return id
    end
end

local function markCleared(id, uid)
    pendingClears[#pendingClears + 1] = { id = id, uid = uid }
    clearedSet[tostring(uid) .. "|" .. tostring(id)] = true
end

local methods = {
    set_pre_update_state_machine = binding("pre", "update_state_machine"),
    set_post_update_state_machine = binding("post", "update_state_machine"),
    set_pre_kill = binding("pre", "kill"),
    set_pre_damage = binding("pre", "damage"),
    set_pre_dtor = binding("pre", "dtor"),
    set_pre_virtual = function(self, index, fn)
        local name = VNAME[index]
        if name == nil then return nil end
        return binding("pre", name)(self, fn)
    end,
    set_post_virtual = function(self, index, fn)
        local name = VNAME[index]
        if name == nil then return nil end
        return binding("post", name)(self, fn)
    end,
    clear_virtual = function(self, id)
        markCleared(id, rawget(self, "_u"))
    end,
}

-- sol2's index function for an entity class: a method needs no instance
local function movableIndex(self, key)
    local m = methods[key]
    if m ~= nil then return m end
    if self == nil then return nil end
    local e = heap.ents[rawget(self, "_u")]
    if e == nil then return nil end
    if key == "movey" then return e.movey or 0 end
    if key == "user_data" then return userDatas[e.uid] end
    return e[key]
end

-- sol2's newindex function for an entity class
local function movableNewIndex(self, key, value)
    local e = heap.ents[rawget(self, "_u")]
    if e == nil then
        error("sol: the entity is gone", 2)
    end
    if key == "user_data" then
        userDatas[e.uid] = value
        for _, cb in ipairs(userDataCallbacks) do cb(self) end
        return
    end
    e[key] = value
end

-- the engine giving an entity a user_data itself (a player's, carried over from the
-- level before): past the class's __newindex
function engineSetUserData(uid, value)
    userDatas[uid] = value
end

registry = debug.getregistry()
movableMeta = { __type = { name = "Movable" }, __index = movableIndex, __newindex = movableNewIndex }
registry["sol.Movable*"] = movableMeta
registry["sol.StateMemory*"] = { __type = { name = "StateMemory" }, __index = function() return nil end }
registry["sol.Vec2"] = { __type = { name = "Vec2" }, __index = {} }
registry["sol.std::vector<int>"] = { __index = function(self, key) error("sol: self is not a vector") end }

-- the class tables, as the deprecated globals reach the methods
Entity = {
    set_pre_update_state_machine = methods.set_pre_update_state_machine,
    set_post_update_state_machine = methods.set_post_update_state_machine,
    set_pre_kill = methods.set_pre_kill,
    set_pre_destroy = binding("pre", "destroy"),
    set_pre_on_collision1 = binding("pre", "collision1"),
    set_pre_on_collision2 = binding("pre", "collision2"),
    set_pre_trigger_action = binding("pre", "trigger_action"),
}
Movable = { set_pre_damage = methods.set_pre_damage }

function get_entity(uid)
    if heap.ents[uid] == nil then return nil end
    return setmetatable({ _u = uid }, movableMeta)
end
function get_entity_type(uid)
    local e = heap.ents[uid]
    return e ~= nil and e.type or ENGINE_NONE
end
function get_entities_by(_, mask, layer)
    local out = {}
    for uid in pairs(heap.ents) do out[#out + 1] = uid end
    table.sort(out)
    return out
end

-- the deprecated globals: the class's method, on the class's table
function set_post_statemachine(uid, fn)
    local ent = get_entity(uid)
    if ent == nil then return nil end
    return Entity.set_post_update_state_machine(ent, fn)
end
function set_pre_statemachine(uid, fn)
    local ent = get_entity(uid)
    if ent == nil then return nil end
    return Entity.set_pre_update_state_machine(ent, fn)
end
function set_on_kill(uid, fn)
    local ent = get_entity(uid)
    if ent == nil then return nil end
    return Entity.set_pre_kill(ent, fn)
end
function clear_entity_callback(uid, id)
    markCleared(id, uid)
end

-- a bare clear inside a hook clears that hook
function engineBareClear()
    if currentHook ~= nil then
        markCleared(currentHook.id, currentHook.uid)
    end
end

function set_post_entity_spawn(cb, flags, mask, ...)
    nextSpawnId = nextSpawnId + 1
    local types = nil
    local first = ...
    if type(first) == "table" then
        types = {}
        for _, ty in ipairs(first) do types[ty] = true end
    elseif first ~= nil then
        types = {}
        for i = 1, select("#", ...) do types[(select(i, ...))] = true end
    end
    spawnCallbacks[#spawnCallbacks + 1] = { id = nextSpawnId, fn = cb, types = types }
    return nextSpawnId
end

function spawn(ty, x, vx)
    local uid = heap.nextUid
    heap.nextUid = uid + 1
    local ptr
    if #heap.free > 0 then
        ptr = table.remove(heap.free, 1)
    else
        ptr = heap.nextPtr
        heap.nextPtr = ptr + 1
    end
    heap.ents[uid] = { uid = uid, ptr = ptr, type = ty, x = x or 0, vx = vx or 0 }
    local obj = get_entity(uid)
    for _, cb in ipairs(spawnCallbacks) do
        if cb.types == nil or cb.types[ty] then
            cb.fn(obj, 0)
        end
    end
    return uid
end

-- the destructor: the entity's dtor hooks run, then its hooks go with it
function destroy(uid)
    local e = heap.ents[uid]
    if e == nil then return end
    local h = hookLists[e.ptr]
    if h ~= nil then
        local obj = get_entity(uid)
        for _, hk in ipairs(h.pre.dtor or {}) do
            if not engineCleared(hk.id, uid) then hk.fn(obj) end
        end
    end
    heap.ents[uid] = nil
    hookLists[e.ptr] = nil
    userDatas[uid] = nil -- Overlunky's own dtor hook erases it
    heap.free[#heap.free + 1] = e.ptr
end

local function runList(l, uid, obj)
    local skip = false
    for _, hk in ipairs(l or {}) do
        if not engineCleared(hk.id, uid) then
            local outer = currentHook
            currentHook = { id = hk.id, uid = uid }
            local r = hk.fn(obj)
            currentHook = outer
            if r == true then skip = true end
        end
    end
    return skip
end

function runEntities()
    local uids = {}
    for uid in pairs(heap.ents) do uids[#uids + 1] = uid end
    table.sort(uids)
    for _, uid in ipairs(uids) do
        local e = heap.ents[uid]
        if e ~= nil then
            local obj = get_entity(uid)
            local h = hookLists[e.ptr]
            local skip = h ~= nil and runList(h.pre.update_state_machine, uid, obj) or false
            if not skip then e.x = e.x + e.vx end
            h = hookLists[e.ptr]
            if h ~= nil then runList(h.post.update_state_machine, uid, obj) end
        end
    end
end

-- the engine's update of the scripts: clears carried out, through the uid
function clearPending()
    for _, c in ipairs(pendingClears) do
        local e = heap.ents[c.uid]
        if e ~= nil then
            local h = hookLists[e.ptr]
            if h ~= nil then
                for _, when in ipairs({ "pre", "post" }) do
                    for _, l in pairs(h[when]) do
                        for i = #l, 1, -1 do
                            if l[i].id == c.id then table.remove(l, i) end
                        end
                    end
                end
            end
        end
    end
    pendingClears, clearedSet = {}, {}
end

-- how many hooks the engine would run for an entity (not cleared)
function hooksOf(uid, when, vfn)
    local e = heap.ents[uid]
    if e == nil then return 0 end
    local h = hookLists[e.ptr]
    local n = 0
    for _, hk in ipairs(h ~= nil and h[when or "post"][vfn or "update_state_machine"] or {}) do
        if not engineCleared(hk.id, uid) then n = n + 1 end
    end
    return n
end
"""
