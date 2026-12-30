-- What a thing looks like, in a number two games can compare (dev124).
--
-- An entity's texture is a number of the game it is in. Those below 402 are the engine's own and
-- mean the same everywhere. The ones a mod defines are numbered as they come, after whatever
-- that game had defined before, so the same picture may have another number on another game.
-- What is compared is therefore what the texture was defined as: the end of its path, and its
-- measures.
--
-- Only textures that were defined through this pack are asked about or handed out. For a number
-- it does not know Overlunky makes an empty one up, and the game dies drawing it, or on being
-- asked what it is (get_texture in Overlunky's src/game_api/texture.cpp).
local module = {}

module.OWN = 402 -- as many the engine has
module.known = {} -- the numbers define_texture gave out here
module.codes = {} -- number -> what it is

--- @param id any
--- @return integer # 0: none, or not to be told
function module.code(id)
    id = math.tointeger(id)
    if id == nil or id < 0 then
        return 0
    elseif id < module.OWN then
        return id + 1
    elseif not module.known[id] then
        return 0 -- somebody else's
    end
    local code = module.codes[id]
    if code == nil then
        code = 0
        pcall(function()
            local def = get_texture_definition(id)
            local path = tostring(def.texture_path):gsub("\\", "/"):lower()
            local text = path:match("[^/]*/[^/]*$") or path
            for _, name in ipairs({ "width", "height", "tile_width", "tile_height", "sub_image_offset_x",
                "sub_image_offset_y" }) do
                text = text .. " " .. math.floor(def[name])
            end
            local h = 2166136261
            for i = 1, #text do
                h = ((h ~ text:byte(i)) * 16777619) & 0xFFFFFFFF
            end
            code = 0x40000000 | (h & 0x3FFFFFFF)
        end)
        module.codes[id] = code
    end
    return code
end

--- @param e any # an entity
--- @return integer
function module.of(e)
    local ok, id = pcall(function() return e:get_texture() end)
    return ok and module.code(id) or 0
end

--- The number of a look on this game. nil: it has none such, that we know of.
--- @param code integer
--- @return integer?
function module.find(code)
    if code <= 0 then
        return nil
    elseif code <= module.OWN then
        return code - 1
    end
    for id in pairs(module.known) do
        if module.code(id) == code then
            return id
        end
    end
    return nil
end

-- Every texture that is defined goes through here, a hosted mod's too: what hosts it takes
-- this global (modHost.lua).
local define = rawget(_G, "define_texture")
if type(define) == "function" then
    _G.define_texture = function(...)
        local id = define(...)
        if math.tointeger(id) ~= nil and id >= 0 then
            module.known[math.tointeger(id)] = true
            module.codes[math.tointeger(id)] = nil
        end
        return id
    end
end

Skins = module
return module
