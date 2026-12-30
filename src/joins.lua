--- Modded Online — a player comes into a run at a door (dev131).
---
--- Who was not there when the run began, who left it, or whose connection was lost waits in the
--- camp, and comes in at the next door the others go through:
---
---   1. The relay says so to everybody in the run, ahead of where that door leads (`coming`). From
---      there on they are one of the party. Every game puts the same spelunker into the next floor
---      (module.letIn) and goes on. Nobody waits: until their game is there the relay decides
---      their input, as it does for any late player (InputSync, module.cover).
---   2. The world host takes the run from its own load of that floor, the way it does for the
---      simulation server (src/serverReturn.lua), and sends it in parts. The relay hands them
---      to whoever comes in and to nobody else.
---   3. Their game goes there, puts it in where the world host took it, plays what the others have
---      played by then, and is one of them.
---   4. It may not work out: the run does not come, their game is not there in time, or their floor is
---      another one. Then they are out of the run again (`player_left` with `why`), and the
---      others play on without having noticed much. They try once more at the next door. After
---      that they wait for the next run.
---
--- Whoever is said to be coming at a door is let in at that load by every game, whatever is heard
--- of them afterwards. Else one game would have a spelunker more than another.
---
--- `mo_nojoin.on` in any one game's pack folder turns it off for the room: then who is out of a
--- run waits for the next, as before dev131 with most mods. Nothing here knows a mod's name: what a
--- hosted mod keeps of a run is the business of ModHost.

local module = {}

module.PART_CHARS = 1000 -- of base64 in one part, the relay's JOIN_PART_CHARS
-- What this game sees itself where it does not work out. The relay has words of its own for each
-- (JOIN_FAULTS), and takes nothing else: no player writes on anybody's screen this way.
module.FAULTS = {
    run = "the run that came was not whole",
    camp = "this game was not in the camp any more",
    mod = "a mod's run was not the others'",
    floor = "the floor came out different",
    behind = "this game did not catch up with the others",
}
module.NEW_SCREENS = 2   -- who came in on one floor is still new on the next (Referee.is_new)

-- The doors at which somebody comes in, by the number of the floor behind them. A game that is
-- behind the others may hear of the next one before it is through the last.
module.doors = {}
-- Who was let in and has not said yet how they are doing on that floor: slot -> its screen. Their
-- machine may need a minute to load it, and the simulation server judges the others meanwhile.
module.unheard = {}
module.sendAt = nil   -- the world host: somebody comes in on that screen, and needs the run
module.epoch = nil    -- the run that this game is on its way into
module.left = nil     -- ...and how many more tries it has in it
module.parts = nil    -- ...as far as it has come
module.arriveAt = nil -- this game came into its run on that screen
module.over = nil     -- { why, more, fault }: it did not work out, see module.poll

local function log(fmt, ...)
    if DesyncLog ~= nil and DesyncLog.event ~= nil then
        DesyncLog.event(fmt, ...)
    end
end

--- A run begins, or this game comes into one.
function module.reset()
    module.doors, module.unheard = {}, {}
    module.sendAt, module.epoch, module.left, module.parts, module.arriveAt, module.over = nil, nil, nil, nil, nil, nil
end

--- A table by slot, as the relay's JSON has it.
--- @param t any
--- @return table<integer, any>
local function bySlot(t)
    local out = {}
    for key, value in pairs(type(t) == "table" and t or {}) do
        local slot = math.tointeger(tonumber(key))
        if slot ~= nil then
            out[slot] = value
        end
    end
    return out
end

-- ------------------------------------------------------------------- the party

--- Does somebody wait in the camp for the next door of this run? The relay says so with the
--- lobby. For a game that needs nobody's word at a door: a player who is alone in the run, and
--- the simulation server.
--- @return boolean
function module.somebodyWaits()
    return Network.joins == true and type(Network.roomJoins) == "table" and #Network.roomJoins > 0
end

--- The relay: who comes in at the door of transition `s`, and which number everybody has.
--- @param p { e: integer, s: integer, o: integer[], j: table<string, table>, clk: integer? } # j: name, looks, tries left,
---   1 if that slot's spelunker was theirs in this run. clk: where the hosted mods' count of frames goes on every
---   game at that load, because it is further on theirs, or may be by then
--- @param origin integer
function module.onComing(p, origin)
    if origin ~= 0 or type(p) ~= "table" or math.type(p.s) ~= "integer" or type(p.o) ~= "table" then
        return
    end
    local who = bySlot(p.j)
    if not Network.isInRun() then
        if who[Network.slot] ~= nil and not Network.isServer() then
            module.reset()
            module.epoch, module.left = p.e, who[Network.slot][3]
            Network.ending = nil -- (nobody is to be told once more that we are out of it)
            toast("Coming into the run...")
        end
        return
    end
    if p.e ~= Network.inputEpoch then
        return
    end
    local door = { s = p.s + 1, order = p.o, who = who, left = {}, clk = p.clk }
    module.doors[door.s] = door
    for slot, player in pairs(who) do
        InputSync.hear(slot) -- what the relay decides for them may be here before we are there
        toast(string.format("%s comes in at this door", tostring(type(player) == "table" and player[1] or "A player")))
    end
end

--- Has the relay said who comes in at the door of transition `s`?
--- @param s integer
--- @return boolean
function module.said(s)
    return module.doors[s + 1] ~= nil
end

--- What somebody comes with, the same on every game: alive and with empty hands. Who was in
--- this run before has their health and their gold back. The relay knows if it was them: a
--- stranger can have the slot of somebody who left.
--- @param coopIndex integer
--- @param was boolean
local function outfit(coopIndex, was)
    local inv = get_local_state().items.player_inventory[coopIndex]
    local function put(name, v)
        pcall(function() inv[name] = v end)
    end
    local health = was and math.tointeger(inv.health) or 0
    put("health", health > 0 and health or 4)
    put("time_of_death", 0) -- nobody a coffin could bring back
    for _, name in ipairs({ "bombs", "ropes", "kapala_blood_amount", "held_item", "held_item_metadata", "mount_type",
        "mount_metadata", "companion_count" }) do
        put(name, 0)
    end
    put("poison_tick_timer", -1)
    put("cursed", false)
    put("elixir_buff", false)
    if not was then
        for _, name in ipairs({ "money", "collected_money_total", "saved_pets_count", "kills_total" }) do
            put(name, 0)
        end
    end
    for _, spec in ipairs(ServerReturn.INVENTORY_LISTS) do
        pcall(function()
            local list = inv[spec[1]]
            for i = 1, spec[2] do
                if type(list[i]) == "boolean" then -- (`and false or 0` would be 0, which is true in Lua)
                    list[i] = false
                else
                    list[i] = 0
                end
            end
        end)
    end
end

--- The head of PRE_LOAD_SCREEN for a level, before the party is put together (EventSync's
--- onPreLoadScreen). A game can be sent past a door: it was cut off, and hears in one go who comes
--- in there and that everybody loads another floor. Those come in at this load then, or it
--- would have a spelunker less than the others for the rest of the run.
function module.letIn()
    local s = InputSync.position() + 1
    if module.sendAt ~= s then
        module.sendAt = nil -- (else this load is begun a second time)
    end
    local numbers = {}
    for number in pairs(module.doors) do
        numbers[#numbers + 1] = number <= s and number or nil
    end
    table.sort(numbers)
    for _, number in ipairs(numbers) do
        local door = module.doors[number]
        module.doors[number] = nil
        if next(door.who) ~= nil then
            module.letInAt(door, s)
            module.sendAt = number == s and s or module.sendAt
        end
        if number == s and door.clk ~= nil and Determinism ~= nil and Determinism.clockTo ~= nil then
            -- (past that door it is the number that came with the floor that all of us load again)
            SafeCall("determinism:clockTo", Determinism.clockTo, door.clk, "somebody comes in")
        end
    end
end

--- @param door table # one of module.doors
--- @param s integer # the screen that is about to load: that door's, or a later one
function module.letInAt(door, s)
    for coopIndex, slot in ipairs(door.order) do
        local player = door.who[slot]
        if player ~= nil then
            local was = player[4] == 1
            InputSync.letIn(slot, coopIndex)
            EventSync.addPlayer(slot, coopIndex, player[1], player[2])
            outfit(coopIndex, was)
            module.unheard[slot] = s
            log("JOIN: slot %d comes in on screen %d as p%d, %s", slot, s, coopIndex, was and "back again" or "new")
            if door.left[slot] ~= nil then
                InputSync.markGone(slot, door.left[slot].last, door.left[slot].again)
            end
        end
    end
end

--- Somebody is out of the run again before this game has let them in: it still does (see above),
--- and they are gone from where everybody has them gone.
--- @param slot integer
--- @param last table?
--- @return boolean # were they on their way?
function module.leftAgain(slot, last)
    local found = false
    for _, door in pairs(module.doors) do
        if door.who[slot] ~= nil and door.left[slot] == nil then
            door.left[slot] = { last = last, again = InputSync.again }
            found = true
        end
    end
    return found
end

--- The lowest slot of the run: with who comes in, for a world host is promoted by that on every
--- game and by the relay.
--- @param lowest integer?
--- @return integer?
function module.lowest(lowest)
    for _, door in pairs(module.doors) do
        for slot in pairs(door.who) do
            if door.left[slot] == nil and (lowest == nil or slot < lowest) then
                lowest = slot
            end
        end
    end
    return lowest
end

-- ----------------------------------------------------------------- the world host

--- Is this machine to send the run it is loading into to who comes in there?
--- @return boolean
function module.sends()
    return module.sendAt ~= nil and module.sendAt == InputSync.position() + 1 and Network.isWorldHost()
end

--- The start of generation (ServerReturn.sendAtGeneration): the engine builds the floor next, and
--- no Lua runs until it has. So all of it goes out now, and once more in case some of it is
--- lost. The relay takes every part once, and what comes after a gap only then.
--- @param run table
function module.send(run)
    module.sendAt = nil
    local data = LogShip.base64(NetJson.encode(run))
    local n = math.ceil(#data / module.PART_CHARS)
    for i = 1, n do
        Network.sendEvent("runpart", { s = run.s, i = i, n = n,
            d = data:sub((i - 1) * module.PART_CHARS + 1, i * module.PART_CHARS) })
    end
    Network.flushEvents()
    Network.flushEvents(nil, true)
    log("JOIN: sent the run to %d-%d, floor %d (screen %d), in %d parts", run.w, run.l, run.ord, run.s, n)
end

-- ------------------------------------------------------------------- who comes in

--- A part of the run, in their order. The others hear that there was one, and nothing more.
--- @param p { s: integer, i: integer, n: integer, d: string }
--- @param origin integer
function module.onPart(p, origin)
    if origin ~= 0 or type(p) ~= "table" or type(p.d) ~= "string" or math.type(p.s) ~= "integer"
        or math.type(p.i) ~= "integer" or math.type(p.n) ~= "integer" or module.epoch == nil or module.over ~= nil then
        return
    end
    if p.i == 1 then
        module.parts = {}
    end
    local parts = module.parts
    if parts == nil or p.i ~= #parts + 1 then
        return
    end
    parts[p.i] = p.d
    if p.i < p.n then
        return
    end
    module.parts = nil
    local ok, back = pcall(function()
        return NetJson.decode(LogShip.unbase64(table.concat(parts)))
    end)
    if not ok or type(back) ~= "table" or type(back.run) ~= "table" or type(back.st) ~= "table"
        or type(back.gen) ~= "table" or type(back.run.slots) ~= "table" or back.run.epoch ~= module.epoch
        or back.run.slots[tostring(Network.slot)] == nil then
        module.cannot("run", ok and "something is missing" or back)
        return
    end
    module.comeIn(back)
end

--- The run is here. It is taken like a run start (EventSync.takeRun), and what the engine and the
--- hosted mods have of it is put in during the load (ServerReturn.enterAtLoad).
--- @param back table
function module.comeIn(back)
    if EventSync.screenClass(true) ~= "camp" then
        module.cannot("camp", EventSync.screenClass(true))
        return
    end
    ServerReturn.entry = { ep = back.run.epoch, ord = back.ord, st = back.st, gen = back.gen,
        joins = true, mod = type(back.mod) == "table" and back.mod or nil }
    local left = module.left
    EventSync.takeRun(back) -- (a run begins: module.reset)
    module.arriveAt, module.left = back.s, left
    log("JOIN: into the run on screen %d, %d-%d, floor %d, seed %08X-%08X", back.s, back.w, back.l, back.ord,
        back.a & 0xFFFFFFFF, back.b & 0xFFFFFFFF)
end

--- Is this the screen on which this game comes into the run? Its own input is not its own there
--- until it knows what was decided for it (InputSync.coverScreen).
--- @param s integer
--- @return boolean
function module.arrives(s)
    return module.arriveAt == s
end

--- New in the run: on the floor it came in on, and on the next. What is wrong there is this game's
--- fault, and nobody else is sent anywhere for it.
--- @return boolean
function module.isNew()
    return module.arriveAt ~= nil and InputSync.position() <= module.arriveAt + module.NEW_SCREENS
end

--- Our floor against the world host's (InputSync.checkFloorDigest). Whose floor is another one when
--- they have just come in has a run that did not all come across: another load would not mend it.
--- @param s integer
--- @param problem string? # nil: the same. "floor", or "run": the floor is, and the hosted mods' run is not
function module.onFloor(s, problem)
    if module.arriveAt == nil or problem == nil then
        if module.arriveAt == s then
            log("JOIN: the floor of screen %d came out like the others'", s)
        end
        return
    end
    if module.isNew() and (problem == "run" or not Network.refereed) then -- (else the relay sees it too)
        module.cannot(problem == "run" and "mod" or "floor", s)
    end
end

--- It did not work out, and this game knows it first.
--- @param fault string # one of module.FAULTS
--- @param more any # for our own log: the screen, or what went wrong
function module.cannot(fault, more)
    if module.over == nil then
        module.over = { why = module.FAULTS[fault], fault = fault, more = module.left ~= 0 }
        log("JOIN: %s (%s)", module.FAULTS[fault], tostring(more))
    end
end

--- Out of the run again, on the relay's word. Not if we have said so ourselves.
--- @param why any
--- @param more boolean? # is there another try?
function module.out(why, more)
    if Network.isInRun() or module.epoch ~= nil then
        module.over = { why = why, more = more }
    end
end

--- Every GUI frame. The run ends here and not where we learn of it, which can be inside the
--- lockstep gate's update.
function module.poll()
    local over, was = module.over, Network.isInRun()
    if over == nil then
        return
    end
    if over.fault ~= nil then
        Network.endMyRun(nil, nil, module.epoch or Network.inputEpoch, over.fault)
    end
    module.reset()
    ServerReturn.entry = nil
    log("JOIN: out of the run again: %s", tostring(over.why))
    toast(string.format("Could not come into the run (%s). %s", tostring(over.why),
        over.more == false and "You're in the next one" or "Trying again at the next door"))
    EventSync.outOfRun("could not come into the run", was)
end

-- ------------------------------------------------------------------- registration

Network.onEvent("coming", module.onComing)
Network.onEvent("runpart", module.onPart)
set_callback(function()
    SafeCall("joins:poll", module.poll)
end, ON.GUIFRAME)

Joins = module
return module
