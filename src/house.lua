--- Modded Online — what a floor is built from besides the run's seed (dev131).
---
--- Some of it belongs to the machine and not to the run. The pet of a level is the one from the
--- player's options (GAME_SETTING.PET_STYLE): a dog on one game and a hamster on the other behave
--- differently, and two floors later everything did. And mods go by the player's own save.
--- `savegame.shortcuts` says whether Mama Tunnel stands at a transition: one game had the cutscene and
--- the other walked through, 34 stalls and another 2-1. `savegame.characters` says who is still to be
--- unlocked, and choosing one draws from the level's random numbers.
---
--- So all games in a run build from one player's: the room host's, or if they are not in the run, those
--- of whoever has the lowest slot in it. Every game says its own (`house`) when it is ready, when it
--- starts a run and at every door. Which ones count comes with the run's start and with the word on each
--- door (`floor_go`), so every game changes over at the same load. In between nobody asks what has
--- become of somebody else's save. A player who is alone in the run has their own.
---
--- Until dev131 the host's game sent its own around every two seconds, and the others believed only the
--- run's world host. A run that began sooner than that was built from two players' values. So was
--- one whose host's game had crashed and come back, and every run after the first in a room
--- with the simulation server's game.
---
--- The two kinds are not alike. A setting changed here is temporary and never saved, so the
--- run's pet stays for the whole run. But `savegame` is exactly what the game writes into savegame.sav:
--- whatever is left standing in it can end up in somebody else's file. So the run's values are in it
--- only across the load of a level or a transition, from PRE_LOAD_SCREEN until the screen has settled,
--- and never as a run ends. If the game dies there, its file has not been touched.

local module = {}

local SAVED = { "shortcuts", "characters" } -- of `savegame`, sent behind the pet in this order
local LIMITS = { 255, 255, 0xFFFFFFFF }
local HELD_MAX_MS = 5000 -- far longer than any load, and far shorter than the way to where the game saves

local house = nil  -- what counts in this run: { pet, shortcuts, characters }, -1 for what nobody could read
local pet = nil    -- our own pet, while the run's is set...
local put = nil    -- ...as we have put it there
local own = nil    -- our own values by name, while the run's are in `savegame`
local heldMs = 0

local function petStyle()
    local v = nil
    pcall(function() v = get_setting(GAME_SETTING.PET_STYLE) end)
    return type(v) == "number" and math.floor(v) or nil
end

local function saved(name)
    local v = nil
    pcall(function() v = savegame[name] end)
    return type(v) == "number" and math.floor(v) or nil
end

--- What stands there and is not the run's is this player's own: from before, or chosen in the options
--- in the middle of the run.
local function ownPet()
    local now = petStyle()
    if now ~= nil and now == put then
        return pet
    end
    return now
end

--- This player's own, whatever is in force just now. Of somebody who plays on the save of the room's host it is that one,
--- also on the screens where their own is in force (saveShare.lua).
--- @return integer[]
function module.own()
    local out = { ownPet() or -1 }
    for _, name in ipairs(SAVED) do
        local lent = SaveShare ~= nil and SaveShare.inPlay ~= nil and SaveShare.inPlay(name) or nil
        out[#out + 1] = own ~= nil and own[name] or lent or saved(name) or -1
    end
    return out
end

local function setPet()
    local now = petStyle()
    if house ~= nil and house[1] >= 0 and now ~= nil and now ~= house[1] then
        pet, put = ownPet(), house[1]
        pcall(function() set_setting(GAME_SETTING.PET_STYLE, put) end)
    end
end

--- Our own value of a field that has the run's in it just now, else nil.
--- @param name string
--- @return integer?
function module.parked(name)
    return own ~= nil and own[name] or nil
end

--- What counts now, for a game that comes into the run at this load (ServerReturn.sendAtGeneration).
--- @return integer[]?
function module.counts()
    return house
end

--- What counts from here on.
--- @param values any # as another game or the relay sent them
function module.take(values)
    local new = {}
    for i, limit in ipairs(LIMITS) do
        local v = type(values) == "table" and math.tointeger(values[i]) or nil
        if v == nil or v < -1 or v > limit then
            return
        end
        new[i] = v
    end
    local said, before = table.concat(new, " "), house ~= nil and table.concat(house, " ") or nil
    module.release()
    house = new
    setPet()
    if said ~= before and DesyncLog ~= nil then
        DesyncLog.event("HOUSE: floors are built with pet, shortcuts and characters %s (our own: %s)", said,
            table.concat(module.own(), " "))
    end
end

--- A load begins (`first`), or the floor of one is about to be built. The pet is spawned and a mod reads
--- the save in there. Again, because not every load has a PRE_LOAD_SCREEN (EventSync's onRunStart).
--- What is ours is set aside once per load. A second time it would be the run's. No other screen has to be
--- the same on every game, and the end of a run is where a game is likely to write its file.
--- @param first boolean?
function module.hold(first)
    if first then
        module.release()
    end
    local to = nil
    pcall(function() to = get_local_state().screen_next end)
    if house == nil or (to ~= SCREEN.LEVEL and to ~= SCREEN.TRANSITION) then
        return
    end
    setPet()
    if own ~= nil then
        return
    end
    own, heldMs = {}, get_ms()
    for i, name in ipairs(SAVED) do
        local ours, theirs = saved(name), house[i + 1]
        if ours ~= nil and theirs >= 0 and ours ~= theirs then
            own[name] = ours
            pcall(function() savegame[name] = theirs end)
        end
    end
    -- if the game should write its file in this load after all, the next start knows what was the player's
    if SaveShare ~= nil and SaveShare.park ~= nil then
        SaveShare.park()
    end
end

--- Our own save again, at once. Whoever is about to keep or to put back this player's save calls it
--- first (saveShare.lua). What a mod has changed during the load goes with it. That is the right way
--- round: the gift to Mama Tunnel is made on the settled screen, where the value is the player's own.
function module.release()
    if own == nil then
        return
    end
    for name, value in pairs(own) do
        pcall(function() savegame[name] = value end)
    end
    own = nil
end

--- The run is over for this game. Its player has their own pet and save again.
function module.over()
    module.release()
    if put ~= nil and petStyle() == put then
        pcall(function() set_setting(GAME_SETTING.PET_STYLE, pet) end)
    end
    house, pet, put = nil, nil, nil
end

--- Every GUI frame: has the screen settled? If it never does, five seconds have to do.
function module.poll()
    if own ~= nil then
        local settled = false
        pcall(function() settled = get_local_state().loading == FADE.NONE end)
        if settled or get_ms() - heldMs > HELD_MAX_MS then
            module.release()
        end
    end
    if house ~= nil and not Network.isInRun() then
        module.over()
    end
end

set_callback(function()
    SafeCall("house:poll", module.poll)
end, ON.GUIFRAME)

House = module
return module
