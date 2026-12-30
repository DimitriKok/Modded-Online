--- Modded Online — is the health, bombs and ropes display on the screen? (dev126)
---
--- Measurement only. In room FTXT the players had no health and no items in the top left for
--- a whole floor, and no log said a word about it. This says once a floor how the game draws
--- it, and again when that changes and stays so: whether it is drawn at all, what stops it,
--- where it is, and whether anybody's row is switched off or empty. Nothing is written to the
--- game, and it looks twice a second only.

local module = {}

module.EVERY = 30 -- GUI frames between two looks
module.SETTLED = 4 -- looks in a row that must be alike before it is said: it slides and fades
module.LINES = 6 -- a floor at most

-- state.level_flags, by Overlunky's names (1 is the lowest bit)
local HIDDEN_BY = { { 21, "hidden as in a transition" }, { 22, "hidden as in the camp" } }

local frames = 0
local began, ended = 0, 0 -- since the last look: the game set about drawing it, and did
local place = nil -- where and how strongly it was to be drawn: { y, opacity }
local floor = nil -- { key, said = lines so far, last = what was said, now, looks }

--- What there is to say about it now, without what changes with the play: it is brighter for
--- a moment after a hit, say.
--- @param state any
--- @return string
local function describe(state)
    local out = {}
    if began == 0 then
        out[1] = "NOT drawn by the game"
    elseif ended == 0 then
        out[1] = "NOT drawn: a mod stops the game from it"
    else
        out[1] = "drawn"
    end
    for _, flag in ipairs(HIDDEN_BY) do
        if state.level_flags & (1 << (flag[1] - 1)) ~= 0 then
            out[#out + 1] = flag[2]
        end
    end
    if place ~= nil then
        out[#out + 1] = string.format("height %.1f", place[1])
        if place[2] < 0.05 then
            out[#out + 1] = "faded out"
        end
    end
    pcall(function()
        local data = get_hud()
        for coopIndex = 1, 4 do
            local player = get_player(coopIndex, false)
            if player ~= nil then
                local row, more = data.inventory[coopIndex], data.players[coopIndex]
                local text = string.format("row %d %s", coopIndex, row.enabled and "on" or "OFF")
                if row.health == 0 and player.health > 0 then
                    text = text .. " EMPTY"
                end
                out[#out + 1] = text .. (more.opacity < 0.05 and " faded out" or "")
            end
        end
    end)
    return table.concat(out, ", ")
end

--- Twice a second on a floor of a run.
function module.look()
    local state = get_local_state()
    if not Network.isInRun() or not InputSync.onLevel() or state.screen ~= SCREEN.LEVEL then
        floor = nil
    elseif state.pause == 0 and state.loading == 0 then
        local s, f = InputSync.position()
        local key = tostring(Network.inputEpoch) .. ":" .. tostring(s)
        if floor == nil or floor.key ~= key then
            floor = { key = key, said = 0, looks = 0 }
        end
        local now = describe(state)
        floor.looks = now == floor.now and floor.looks + 1 or 1
        floor.now = now
        if floor.looks >= module.SETTLED and now ~= floor.last and floor.said < module.LINES then
            floor.last, floor.said = now, floor.said + 1
            DesyncLog.event("HUD at %d:%d: %s", s, f, now)
        end
    end
    began, ended, place = 0, 0, nil
end

if ON.RENDER_PRE_HUD ~= nil and ON.RENDER_POST_HUD ~= nil then
    set_callback(function(_, hud)
        began = began + 1
        if place == nil and hud ~= nil then
            place = { hud.y, hud.opacity }
        end
    end, ON.RENDER_PRE_HUD)
    set_callback(function()
        ended = ended + 1
    end, ON.RENDER_POST_HUD)
    set_callback(function()
        frames = frames + 1
        if frames % module.EVERY == 0 then
            SafeCall("hudWatch:look", module.look)
        end
    end, ON.GUIFRAME)
end

HudWatch = module
return module
