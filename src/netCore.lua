--- Modded Online — network session core.
--- Talks to the relay (server/server.py) over UDP, through a socket of this game's own (requires
--- meta.unsafe). See "transport" below.
---
--- Sync model: the server is authoritative for the lobby, the adventure seed
--- and the globally ordered event channel; identical mods + identical seed
--- give identical world generation on every client, so only player state and
--- world-affecting interactions travel over the wire.
---
--- All datagrams are JSON. What comes in is read and processed on the GUI frame only, so game
--- state is never touched from outside the main update loop.

local PROTOCOL_VERSION = 1

local PHASE = {
    IDLE = "idle",
    CONNECTING = "connecting",
    LOBBY = "lobby",
    INGAME = "ingame",
    ERROR = "error",
}

-- How often we tell the server we are alive. Kept SHORT relative to the server's
-- in-run drop timer (RUN_TIMEOUT_S) on purpose: input datagrams stop completely
-- while a level generates, and what the server actually measures is the gap since
-- our LAST packet -- so a slow heartbeat spends most of that budget before the
-- freeze even begins. At 2000 ms the remaining margin averaged half the timer and
-- could be nearly zero, which is how a restart's regeneration got players dropped
-- mid-run (see RUN_TIMEOUT_S in server/server.py). Frequent enough that a freeze
-- gets very nearly the whole budget; one tiny datagram, so the cost is nothing.
local HEARTBEAT_MS = 500
local RESEND_MS = 250
-- generous: modded loading screens can stall the whole Lua VM for a while
local TIMEOUT_MS = 30000

--- @class MoNetConfig
--- @field serverHost string
--- @field serverPort integer
--- @field listenPort integer
--- @field playerName string

--- @class MoNetLobbyPlayer
--- @field slot integer
--- @field name string
--- @field ready boolean

local module = {
    PHASE = PHASE,
    --- @type MoNetConfig
    config = {
        serverHost = "127.0.0.1",
        serverPort = 26000,
        -- (only without a socket of our own: the port we are heard on)
        listenPort = 26010,
        playerName = "Spelunker",
        -- true: no socket of our own, but as it was until dev132: through client_bridge.py to a
        -- relay that is not on this PC. That needs Python. A way back, should the new one fail.
        -- (`relayMode` until dev132, when it did not matter. Whoever has that in their file did not ask for this)
        useBridge = false,
        -- the friend's/server's address used by "Join game"
        joinHost = "",
        -- streamer-friendly: mask the room code everywhere it shows (menu field,
        -- camp plaque, in-run status) so viewers can't read it off the stream
        hideRoomCode = false,
        -- TESTING ONLY: how many stand-in players to put in our room (0 = off).
        -- Each is a real client on the real server — see launchTestPlayer.
        testPlayer = 0,
        -- SETTINGS > AUTOMATICALLY SEND LOGS: a run that desynced sends its log to
        -- the Discord channel the room's server posts to (see LogShip). Opt-in:
        -- the log names the players in the room and the mods everyone runs.
        autoSendLogs = false,
        -- SETTINGS > AUTOMATICALLY SYNC DATA: SYNC SAVE DATA, done every time the
        -- game's main menu comes up (see SaveShare.pollAutoSync). Opt-in: it
        -- writes into the hosted mod's own folder.
        autoSyncSave = false,
        -- A floor restart costs the whole party its progress on that floor.
        -- Each player must opt in before a server can suggest one.
        autoFloorResync = false,
        -- the first-run popups (menuUI) have all been answered
        firstRunDone = false,
        -- SETTINGS > ENABLE DEBUG MESSAGES: show the print() lines that land at the
        -- top left of the screen (main.lua gates them). Off for players.
        debugMessages = false,
    },
    phase = PHASE.IDLE,
    lastError = nil,     --- @type string?
    room = nil,          --- @type string?
    slot = 0,            -- our server-assigned network slot (1..4)
    --- @type MoNetLobbyPlayer[]
    lobbyPlayers = {},
    --- slot (as string) -> player name, filled at run start
    playerNames = {},
    pingMs = 0,
    --- server's view of "a run is in progress" from lobby broadcasts; nil
    --- until the first one arrives. Used to notice the run ending elsewhere.
    roomStarted = nil,
    --- the last run that we have heard of, if we have no part in it. (`inputEpoch` is the one that we are in, or were in last.)
    otherRun = nil, --- @type integer?
    --- is this a PUBLIC (matchmaking) room? A guess is set at connect time from
    --- how we joined; the server's lobby broadcast then confirms it. Public
    --- lobbies ready up per-player via the main door and auto-start when all are
    --- ready; private lobbies auto-ready and the host starts via the door.
    roomPublic = nil,
    --- does the server we joined post desync logs to a Discord channel? From its
    --- `joined` reply; false on a server too old to say (see LogShip).
    serverForwardsLogs = false,
    --- the room's simulation server, from the lobby broadcast: { slot, name } or nil
    lobbySim = nil,
    --- somebody who had the room before the host may be back in a moment (SaveShare). nil: the relay does not say it
    awaitsHost = nil,
    --- a run start is waiting for the room's simulation server to get to the
    --- players' screen (the relay's begin_run): a moment, at most SIM_WAIT_S
    simHold = false,
}

local CONFIG_PATH = PackPath("config.json")
-- A copy in the game folder, for when the pack's own is gone. Installing a new build
-- by replacing the pack folder (unpacking a fresh download) takes config.json with
-- it, and with it every setting and the answers to the first-run popups, which then
-- come back on the first launch of every build (dev83).
local SETTINGS_COPY = "modded_online_settings.json"

-- A plain file in the game folder, next to modded_online_boot.log, saying what the
-- connection machinery did: which Python, the exact helper command, how far the
-- bridge got. The desync log opens only once a run starts, and errorf reaches the
-- screen only with ENABLE DEBUG MESSAGES on, so a connection that never came up
-- left a Linux tester nothing to send (dev83). Truncated by the first note of a
-- session; bounded.
local CONNECT_LOG = "modded_online_connect.log"
local connectNotes = 0

--- @param fmt string
local function connectNote(fmt, ...)
    if connectNotes >= 200 then
        return
    end
    connectNotes = connectNotes + 1
    local okText, text = pcall(string.format, fmt, ...)
    pcall(function()
        local f = io.open(CONNECT_LOG, connectNotes == 1 and "w" or "a")
        if f ~= nil then
            f:write("[" .. os.date("%H:%M:%S") .. "] " .. (okText and text or tostring(fmt)) .. "\n")
            f:close()
        end
    end)
end
module.connectNote = connectNote

-- ------------------------------------------------------------ server mode
--
-- A SIMULATION SERVER is this game, unattended, running a room's world with no
-- player of its own (see SERVER_MODE.md). It is switched on by `mo_server.on` in the
-- pack folder, and then, instead of waiting for someone to press HOST:
--   * it connects to the server in config.json (serverHost / serverPort) and
--     creates a room as a simulation server ({t="create", sim=1}), retrying until
--     one is up, and again whenever it loses it;
--   * the room's code goes in `mo_server_room.txt`, for whoever runs it to hand out;
--   * it is the run host of every run (the server says so in run_start's `host`),
--     so every world-host job -- the floor seeds, the floor fingerprints everyone is
--     checked against, the money tally, the mod state a returning player is given --
--     is done by a game nobody is playing, which never pauses, tabs out or quits.
--
-- The flag's first line may hold a four-letter room code to ask for, so an
-- always-on server keeps one code across restarts. Empty means any code.
local SERVER_FLAG = PackPath("mo_server.on")
local SERVER_ROOM_FILE = PackPath("mo_server_room.txt")
-- Who this game is to the relay, kept across launches so that one started again gets its place
-- back: a simulation server its room (dev125), a player their slot in one (dev131). It is all
-- it takes to be that game: not for anybody else's eyes.
local SERVER_ID_FILE = PackPath("mo_server_id.txt")
local PLAYER_ID_FILE = PackPath("mo_player_id.txt")
local SERVER_RETRY_MS = 5000
local serverRetryAtMs = 0

--- Read once, at load: a flag that changes needs a restart, like every other.
--- @return { code: string? }?
local function readServerFlag()
    local found = nil
    pcall(function()
        local f = io.open(SERVER_FLAG, "r")
        if f == nil then
            return
        end
        local line = f:read("*l") or ""
        f:close()
        local code = line:gsub("%s", ""):upper()
        found = { code = (#code == 4 and code:find("^%a+$") ~= nil) and code or nil }
    end)
    return found
end
module.serverMode = readServerFlag()

--- Is this game a simulation server: a world with no player of its own?
--- @return boolean
function module.isServer()
    return module.serverMode ~= nil
end

local LOAD_ORDER_PATH = "Mods/Packs/load_order.txt"
local SERVER_SCRIPT = PackPathWin("server/server.py")
local HELLO_RETRY_MS = 1000   -- resend create/join while connecting
local CONNECT_TIMEOUT_MS = 12000
-- ...and to get back into the room we were in, when the line was gone (see rejoin). The relay
-- keeps a player's place for two minutes, and half a minute of silence is behind us by then.
local REJOIN_TIMEOUT_MS = 60000
-- "Did that run end for everyone?" is asked again this often (endMyRun), and of a relay that
-- never answers (before 1.0.35) only for so long.
local ENDED_RETRY_MS = 500
local ENDED_GIVE_UP_MS = 3000

--- The local player's Steam persona name, read from the engine's online
--- subsystem (`online.local_player.player_name`). This is populated from the
--- signed-in Steam account and is available even when NOT in an official online
--- session, so it works for our self-hosted rooms. Trimmed and capped to 24
--- chars (matching the old name field). Returns nil if the subsystem isn't ready.
--- @return string?
function module.steamName()
    local name = nil
    pcall(function()
        if online ~= nil and online.local_player ~= nil then
            local n = online.local_player.player_name
            if type(n) == "string" then
                n = n:gsub("^%s+", ""):gsub("%s+$", "")
                -- 24 bytes at most, and no half letter at the end: the next byte must begin one
                local cut = math.min(#n, 24)
                while cut > 0 and cut < #n and n:byte(cut + 1) & 0xC0 == 0x80 do
                    cut = cut - 1
                end
                if cut > 0 then
                    name = n:sub(1, cut)
                end
            end
        end
    end)
    return name
end

--- Adopt the Steam name as this player's name. Called while the menu is open
--- and again right before connecting, so the shown name always matches what is
--- sent. If the Steam name isn't available yet, the previous value is kept (a
--- graceful fallback to the persisted/default name).
function module.refreshSteamName()
    local n = module.steamName()
    if n ~= nil then
        module.config.playerName = n
    end
end

-- transport / channel internals
local own = nil                -- { socket, to, fault }: our own socket and the relay's "ip:port" (openSocket)
local udpHandle = nil          -- without one: what udp_listen gave us. It closes when nothing refers to it
local boundPort = nil          -- ...and the port that is on
local rxQueue = {}             -- raw datagram strings, gone through each GUI frame
local cid = nil                -- who we are to the relay (PLAYER_ID_FILE, SERVER_ID_FILE)
local nextCseq = 1             -- next outgoing reliable event seq
local pendingOut = {}          -- cseq -> { msg = table, sentAt = ms }
local appliedSeq = 0           -- highest contiguous server event seq we've applied
local bufferedIn = {}          -- seq -> event table waiting for its predecessors
local gapSinceMs = 0           -- when the inbound channel first stalled on a gap
local gapNoticeMs = 0          -- rate limit for the stalled-channel notice
local lastRxMs = 0
local lastPingMs = 0
local guiFrameSeenMs = 0       -- when a GUI frame last reached us (see the watchdog)
local guiFrameNoticeMs = 0
local rxSeen = {}              -- inbound message type -> count, for the notice below
local lastAppliedSeen = -1     -- appliedSeq when it last moved
local lastAppliedMs = 0
local silentNoticeMs = 0
-- A ping is measured in Lua, so it only means "network round trip" if our frame
-- loop kept running the whole time. During a level load the game runs NO script
-- at all, so a pong that spans one measures the LOAD, not the link -- and a
-- rejoin is a level load. That inflated sample is then reported to the server,
-- which sizes the room's shared lockstep input delay from the two worst pings
-- and only ever does so at run start. One contaminated sample therefore pinned
-- the whole party at MAX_INPUT_DELAY (~333 ms of input lag) for the rest of the
-- run -- felt by EVERYONE, which is exactly the "very laggy after rejoining on
-- both ends" report. Discard any sample whose window contains a stall.
local lastTickMs = 0
local pingStalled = false  -- a stall happened since the last ping went out
local STALL_MS = 250       -- far longer than any real frame; a load is seconds
local serverVersionWarned = false  -- one warning per session, not per reconnect
-- The server build this client needs. Deliberately its OWN constant rather than
-- meta.version: most releases fix client-side Lua only, and comparing against the
-- mod version told everyone to "update the server" every time -- for a server that
-- was already correct. Bump this ONLY when server/server.py actually changes, and
-- keep it equal to SERVER_VERSION there.
local EXPECTED_SERVER_VERSION = "1.0.40"
-- The oldest one it can play on. Raise it when the client needs something that a relay before
-- that does not do. Since 1.0.35 a relay says how a run went on, and answers per connection.
module.OLDEST_RELAY = "1.0.35"
local lastLoadingNoticeMs = 0
-- how often the "I am about to load" warning may repeat while a load is pending
local LOADING_NOTICE_MS = 500
local pendingHello = nil       -- resent while CONNECTING (covers server boot time)
local helloSentMs = 0
local connectStartMs = 0
local eventHandlers = {}       -- kind -> fun(payload, originSlot)
local stateHandler = nil       -- fun(slot, data)
local worldHandler = nil       -- fun(slot, data), the host's world stream
local modSignature = nil       --- @type string?

local function nowMs()
    return get_ms()
end

--- 32 hex digits that no other game has. The clock since launch alone, as until dev130, gave
--- the same ones to every game that got here in the same time.
--- @return string
local function newId()
    module.idsMade = (module.idsMade or 0) + 1
    local where = tonumber(tostring({}):match("0?x?(%x+)$") or "0", 16) or 0
    pcall(math.randomseed, (os ~= nil and os.time ~= nil and os.time() or 0) * 1000 + nowMs() % 1000,
        where + module.idsMade)
    local id = ""
    for _ = 1, 4 do
        id = id .. string.format("%08x", math.random(0, 0xFFFFFFFF))
    end
    return id
end

--- The id that is kept in a file of the pack folder, or a new one, which is kept there then.
--- @param file string
--- @param mark string? # a second line that has to be there, or the id is not ours
--- @param fresh boolean? # not the one that is there
--- @return string
local function keptId(file, mark, fresh)
    local id = nil
    pcall(function()
        local f = io.open(file, "r")
        if f ~= nil then
            id = (f:read("l") or ""):match("^%s*(%x+)%s*$")
            if mark ~= nil and (f:read("l") or ""):match("^%s*(%x+)%s*$") ~= mark then
                id = nil
            end
            f:close()
        end
    end)
    if id ~= nil and #id == 32 and not fresh then
        return id
    end
    id = newId()
    pcall(function()
        local f = io.open(file, "w")
        if f ~= nil then
            f:write(id, "\n", mark ~= nil and mark .. "\n" or "")
            f:close()
        end
    end)
    return id
end

--- Fingerprint of the enabled SCRIPT packs, so the server can refuse
--- mismatched lobbies: same seed only gives the same world when everyone
--- simulates it with the same scripts. Two deliberate exclusions keep the
--- gate from rejecting compatible players:
---   * data-only packs (skins, sprites, sounds — no main.lua) never touch
---     the simulation, so they are free to differ between players;
---   * the order of the packs in load_order.txt is ignored (names are
---     sorted) — Modlunky reorders freely and order differences were locking
---     players with identical mods out of each other's lobbies.
--- @return string
--- Collect a script pack's .lua file paths RELATIVE to Mods/Packs (so the
--- install location doesn't matter), lower-cased. Different VERSIONS of a mod
--- add/remove/rename files, so this set fingerprints the version — and it's
--- immune to our shim (the shim edits main.lua's CONTENTS but never adds/removes
--- files, so the path set is identical whether or not the shim has been applied).
--- @param packName string
--- @param out string[]
local function collectPackLuaPaths(packName, out)
    pcall(function()
        local pipe = io.popen(string.format('dir /s /b "Mods\\Packs\\%s\\*.lua" 2>nul', packName))
        if pipe == nil then
            return
        end
        for f in pipe:lines() do
            local low = f:lower():gsub("/", "\\")
            local idx = low:find("\\packs\\", 1, true)
            if idx ~= nil then -- keep only "packname\...\file.lua" (machine-independent)
                out[#out + 1] = low:sub(idx + 7)
            end
        end
        pipe:close()
    end)
end

--- LEFTOVER Modded Online blocks still sitting in a pack's main.lua
--- ("v19+opt1", or "none" for a clean pack). Nothing writes these any more --
--- injection was replaced by hosting in 2.0.0-dev42 and the injector deleted --
--- but packs installed by older versions still carry them on disk, and such a
--- pack runs an old determinism payload of its own the moment it is enabled.
--- Two machines carrying different leftovers handle the mod's PRNG differently,
--- so folding the marker into the key keeps that pairing out of a room.
--- (modHost refuses to HOST a marked pack outright; this covers the other
--- case, where the pack is enabled in Playlunky and running on its own.)
---
--- This matters because an injected shim only takes effect on the NEXT launch: a
--- player who updates Modded Online and plays WITHOUT restarting runs the PREVIOUS
--- shim while reporting the NEW mod version. The two machines then handle the
--- content mod's PRNG differently, so every floor where that mod draws diverges
--- (observed: a vault-sac reward rolled an elixir on one machine and a jetpack on
--- the other). The file-path fingerprint cannot catch it — the shim rewrites
--- main.lua's CONTENTS without adding or removing files — so fold the live marker
--- in and block the pairing at connect instead of desyncing mid-run.
--- @param packName string
--- @return string
local function packShimVersion(packName)
    local marker = "none"
    pcall(function()
        local f = io.open("Mods/Packs/" .. packName .. "/main.lua", "r")
        if f == nil then
            return
        end
        -- Both blocks are PREPENDED, so they sit at the top of the file -- but the
        -- determinism shim alone is ~25 KB, so the option-sync marker behind it is
        -- far past the 4 KB this used to read. Read enough to cover both.
        local head = f:read(262144) or ""
        f:close()
        local v = head:match("%[ModdedOnline%-DeterminismShim%-(v%d+)%]")
        if v ~= nil then
            marker = v
        end
        local o = head:match("%[ModdedOnline%-OptionSync%-(v%d+)%]")
        if o ~= nil then
            marker = marker .. "+opt" .. o
        end
    end)
    return marker
end

-- Content mods that get the FULL determinism treatment: the engine-prng shim
-- variant AND our engine-internal coffin fixes. Everything else is touched as
-- little as possible — a mod that owns its own LEVEL GENERATION (the HD mod
-- builds levels in Lua and swaps state.theme_info every level via
-- force_custom_theme) desyncs when we hook engine internals underneath it, and
-- ran correctly on Modded Online 0.14.5, which did none of this.
local FULL_TREATMENT_PATTERNS = { "spelunky%-?25", "spelunky%-?2%.5", "spelunky 2%.5" }
local fullTreatment = nil

--- True when Spelunky 2.5 is one of the enabled script packs, i.e. when the
--- engine-internal fixes that only IT needs should be applied. Cached; the load
--- order cannot change while the game is running.
--- @return boolean
function module.fullTreatmentMod()
    if fullTreatment ~= nil then
        return fullTreatment
    end
    fullTreatment = false
    pcall(function()
        for rawLine in io.lines(LOAD_ORDER_PATH) do
            local line = rawLine:gsub("^%s+", ""):gsub("%s+$", "")
            if line ~= "" and line:sub(1, 2) ~= "--" then
                local low = line:lower()
                for _, pattern in ipairs(FULL_TREATMENT_PATTERNS) do
                    if low:find(pattern) ~= nil then
                        fullTreatment = true
                        return
                    end
                end
            end
        end
    end)
    return fullTreatment
end

--- The enabled SCRIPT packs (a pack with a main.lua), excluding our own, in load
--- order. Several places walked load_order.txt with this exact filter inline.
--- @return string[]
function module.enabledScriptPacks()
    local names = {}
    pcall(function()
        local ownPack = PackDir()
        for rawLine in io.lines(LOAD_ORDER_PATH) do
            local line = rawLine:gsub("^%s+", ""):gsub("%s+$", "")
            if line ~= "" and line:sub(1, 2) ~= "--" and line ~= ownPack then
                local script = io.open("Mods/Packs/" .. line .. "/main.lua", "r")
                if script ~= nil then
                    script:close()
                    names[#names + 1] = line
                end
            end
        end
    end)
    return names
end

--- The packs we HOST: content mods running inside our own Lua state rather than
--- loaded by Playlunky. They are disabled in load_order.txt by necessity — that is
--- what stops Playlunky running them a second time — so nothing that walks that file
--- can see them.
--- @return string[]
function module.hostedScriptPacks()
    local names = {}
    pcall(function()
        -- ModHost loads after this module, so this is a runtime lookup, not an upvalue
        local host = rawget(_G, "ModHost")
        if type(host) == "table" and type(host.hostedPacks) == "function" then
            names = host.hostedPacks()
        end
    end)
    return names
end

--- Every content mod in play, however it got there: enabled script packs plus hosted
--- ones. This is the list that matters for compatibility and for options — both are
--- questions about what code is RUNNING, not about what load_order.txt says.
--- @return string[] names, table<string, boolean> hostedByName
function module.syncedScriptPacks()
    local names, seen, isHosted = {}, {}, {}
    for _, name in ipairs(module.enabledScriptPacks()) do
        if not seen[name] then
            seen[name] = true
            names[#names + 1] = name
        end
    end
    for _, name in ipairs(module.hostedScriptPacks()) do
        if not seen[name] then
            seen[name] = true
            names[#names + 1] = name
        end
        isHosted[name] = true
    end
    return names, isHosted
end

--- One script pack's persisted OPTIONS, straight out of its `save.dat`.
--- Playlunky writes `{"options": {...}}` there for every pack that declares
--- script options, and the pack reads them LIVE, so this is the table whose
--- values decide how that mod behaves this run.
---
--- Deliberately only `options`. A pack's save.dat also holds PROGRESS —
--- `journal`, `cameos_interactions_done`, `tutorial_records` in the HD mod's case
--- — and nothing here reads or returns those.
--- @param packName string
--- @return table<string, any>?
function module.packOptions(packName)
    local opts = nil
    pcall(function()
        local f = io.open("Mods/Packs/" .. packName .. "/save.dat", "r")
        if f == nil then
            return
        end
        local data = f:read("*a")
        f:close()
        if data == nil or data == "" then
            return
        end
        local parsed = NetJson.decode(data)
        if type(parsed) == "table" and type(parsed.options) == "table" then
            opts = parsed.options
        end
    end)
    return opts
end

--- Every enabled script pack's persisted OPTIONS, flattened into one key -> value
--- table. Used to sync a joiner's mod settings to the host's (see eventSync's
--- option sync) so people with different settings can still play together.
---
--- Flattening is safe because Playlunky's option names are already globally
--- unique in practice — every pack prefixes them (`hd_`, `pos_`, ...) because
--- they share one settings UI — and the override is applied per-pack anyway.
---
--- Deliberately only `options`. A pack's save.dat also holds PROGRESS —
--- `journal`, `cameos_interactions_done`, `tutorial_records` in the HD mod's case
--- — and nothing here reads or writes those. Combined with never writing save.dat
--- at all (Playlunky owns that file), a player's progress cannot be touched by
--- this feature even in principle.
--- @return table<string, any>
function module.allPackOptions()
    local all = {}
    for _, packName in ipairs(module.syncedScriptPacks()) do
        local opts = module.packOptions(packName)
        if opts ~= nil then
            for k, v in pairs(opts) do
                all[k] = v
            end
        end
    end
    return all
end

--- @param text string
--- @return string # 8 hex digits
local function djb2(text)
    local hash = 5381
    for i = 1, #text do
        hash = ((hash << 5) + hash + text:byte(i)) & 0xFFFFFFFF
    end
    return string.format("%08x", hash)
end

--- Fingerprint the enabled SCRIPT packs so two players who differ — a different
--- mod list, different VERSIONS of the same mods, or a different INJECTED SHIM
--- (see packShimVersion) — can't silently connect and desync every floor.
--- Data-only packs (no main.lua — skins, textures) don't affect the simulation,
--- so they're ignored.
---
--- One `name:files:hash:shim` entry per pack, `|`-separated (neither character is
--- legal in a Windows folder name, so no pack name can forge an entry boundary).
--- It is DELIBERATELY not one opaque digest: a single hash can only ever say "you
--- two differ", and a real report of this was two players with the same mod, the
--- same 199 files, and no way for either of them — or for me — to find out which
--- of the four things had moved. Every field can now be diffed on its own, which
--- is what describeModMismatch turns into a sentence that names the problem.
---
--- The FILE HASH covers each .lua path with the pack's own folder name stripped,
--- so installing the same mod under a different folder name shows up as a NAME
--- difference with a matching hash — a rename, not a different mod, and fixable
--- in ten seconds once it says so.
--- @return string
local function loadOrderSignature()
    if modSignature ~= nil then
        return modSignature
    end
    local entries = {}
    -- OUR OWN pack is deliberately left out. The signature exists to prove the
    -- CONTENT mods match, and our own build is already carried beside it as
    -- meta.version. Folding ourselves in made the FOLDER NAME (and every one of
    -- our own file paths) part of the compatibility key -- so the moment the
    -- pack was published and installed as `fyi.modded-online` instead of
    -- `Modded Online`, two players on an identical build were rejected as
    -- running different mods, with nothing on screen to say why.
    pcall(function()
        -- syncedScriptPacks, NOT the load_order walk this used to do: a hosted mod is
        -- disabled in that file, so walking it left the mod we are actually running
        -- out of the very key that proves we are running the same mods.
        local names, isHosted = module.syncedScriptPacks()
        for _, name in ipairs(names) do
            local script = io.open("Mods/Packs/" .. name .. "/main.lua", "r")
            if script ~= nil then
                script:close()
                local paths = {}
                collectPackLuaPaths(name, paths)
                -- drop the pack folder from the front of every path, so the hash
                -- describes the mod's CONTENTS and not where it lives
                local prefix = name:lower() .. "\\"
                for i = 1, #paths do
                    if paths[i]:sub(1, #prefix) == prefix then
                        paths[i] = paths[i]:sub(#prefix + 1)
                    end
                end
                table.sort(paths)
                -- "hosted" where the shim version would go. A machine RUNNING a mod
                -- inside our state and a machine letting Playlunky run it with an
                -- injected payload are not the same execution model, and should not
                -- be treated as compatible just because the files match.
                local how = isHosted[name] and "hosted" or packShimVersion(name)
                entries[#entries + 1] = string.format("%s:%d:%s:%s",
                    name, #paths, djb2(table.concat(paths, "\0")), how)
            end
        end
    end)
    table.sort(entries)
    -- Options are NOT part of this key, and since the shim was removed nothing
    -- synchronises them either -- so two players whose HOSTED MOD settings differ
    -- generate different worlds from the same seed and desync, with only the
    -- `packopts=` line in the desync log to say why. THIS IS A KNOWN GAP.
    --
    -- It is left open rather than closed carelessly: gating on the raw option set
    -- would keep compatible players out for nothing, because window positions and
    -- debug-overlay toggles are persisted options too, and a hosted mod registers
    -- its options into OUR pack beside the per-pack mod-picker checkboxes -- which
    -- differ the moment two players have different mods installed. Closing it
    -- properly means gating on a FILTERED subset, which is a design decision and
    -- not a tidy-up.
    modSignature = #entries > 0 and table.concat(entries, "|") or "no script mods"
    return modSignature
end

--- Our own mod-compatibility signature — the exact string the server matches a
--- room on. Exposed so the desync log can record it and so a rejection can print
--- both sides side by side.
--- @return string
function module.modSignature()
    return loadOrderSignature()
end

--- Say, in words, what actually differs between our mods and the room's. The
--- server hands back the room's whole `modv` on a rejection, and both sides are
--- structured (see loadOrderSignature), so this is a field-by-field diff rather
--- than a shrug.
---
--- Each is written for the one who reads it: what they have to do now, or the room's host. Mods are ticked under
--- Modded Online. One that is on in load_order.txt runs by itself, and is never the answer.
--- @param theirsFull string # the room's "<version> + <signature>"
--- @return string # what to do first, for the menu
--- @return string[] # one line per difference
function module.describeModMismatch(theirsFull)
    local function split(full)
        local version, sig = tostring(full):match("^(.-) %+ (.*)$")
        local packs, order = {}, {}
        for entry in tostring(sig or ""):gmatch("[^|]+") do
            local name, files, hash, shim = entry:match("^(.*):(%d+):(%x+):(.*)$")
            if name ~= nil then
                packs[name] = { files = tonumber(files), hash = hash, shim = shim }
                order[#order + 1] = name
            end
        end
        return version or "?", packs, order
    end

    local myVersion, mine, myOrder = split(meta.version .. " + " .. loadOrderSignature())
    local theirVersion, theirs, theirOrder = split(theirsFull)
    local detail = {}

    if myVersion ~= theirVersion then
        detail[#detail + 1] = string.format(
            "You have Modded Online %s, the room has %s. All need the same one.", myVersion, theirVersion)
        return detail[1], detail
    end

    -- A pack missing on one side whose CONTENTS match a pack missing on the other
    -- is the same mod in a differently named folder -- by far the easiest of these
    -- to fix, and completely invisible without saying so.
    local function byItself(name)
        return string.format("'%s' runs by itself in the room. Its host has to tick it under Modded Online in"
            .. " Playlunky's options and restart the game.", name)
    end
    --- Is a mod in our Mods/Packs, and is it ticked under Modded Online? The name came from another player.
    local function isHere(name)
        local installed, ticked = false, false
        pcall(function()
            if name:find('[/\\:*?"<>|%c]') ~= nil or name:sub(1, 1) == "." then
                return
            end
            local f = io.open("Mods/Packs/" .. name .. "/main.lua", "r")
            if f ~= nil then
                f:close()
                installed = true
                for _, chosen in ipairs(PackSetup.selection()) do
                    ticked = ticked or chosen == name
                end
            end
        end)
        return installed, ticked
    end

    local renames = {}
    for _, name in ipairs(myOrder) do
        if theirs[name] == nil then
            for _, other in ipairs(theirOrder) do
                if mine[other] == nil and theirs[other].hash == mine[name].hash then
                    renames[name] = other
                end
            end
        end
    end

    for _, name in ipairs(myOrder) do
        local ours, room = mine[name], theirs[name]
        if renames[name] ~= nil then
            detail[#detail + 1] = string.format(
                "'%s' is called '%s' in the room. Give its folder in Mods/Packs that name, tick it again"
                .. " and restart the game.", name, renames[name])
        elseif room == nil and ours.shim == "hosted" then
            detail[#detail + 1] = string.format(
                "The room plays without '%s'. Its host has to tick it too, or you take your tick away. Then"
                .. " restart the game.", name)
        elseif room == nil then
            detail[#detail + 1] = string.format(
                "The room plays without '%s', and here it runs by itself. Switch it off in Modlunky and restart"
                .. " the game.", name)
        elseif ours.files ~= room.files then
            detail[#detail + 1] = string.format(
                "'%s' is another version than the room's: %d .lua files here, %d there. All need the same one.",
                name, ours.files, room.files)
        elseif ours.hash ~= room.hash then
            detail[#detail + 1] = string.format(
                "'%s' has other files than the room's. All of you, install it again from the same download.", name)
        elseif ours.shim == room.shim then
            -- (nothing differs here)
        elseif ours.shim == "hosted" then
            detail[#detail + 1] = byItself(name)
        elseif room.shim == "hosted" then
            local _, ticked = isHere(name) -- (a tick switches it off. This one was switched on again after that)
            detail[#detail + 1] = string.format("'%s' runs by itself here. %s and restart the game.", name,
                ticked and "Switch it off in Modlunky" or "Tick it under Modded Online in Playlunky's options")
        else
            detail[#detail + 1] = string.format(
                "'%s' was changed by the first Modded Online, here or in the room. Install it again, tick it"
                .. " under Modded Online and restart the game.", name)
        end
    end
    for _, name in ipairs(theirOrder) do
        if mine[name] == nil and renames[name] == nil then
            local isRename = false
            for _, to in pairs(renames) do
                isRename = isRename or to == name
            end
            local installed, ticked = false, false
            if not isRename and theirs[name].shim == "hosted" then
                installed, ticked = isHere(name)
            end
            if isRename then
                -- (said above)
            elseif theirs[name].shim ~= "hosted" then
                detail[#detail + 1] = byItself(name)
            elseif ticked then
                local host = rawget(_G, "ModHost")
                local stopped = host ~= nil and host.faults ~= nil and host.faults[name] ~= nil
                detail[#detail + 1] = string.format("The room plays '%s'. It is ticked here, but %s", name, stopped
                    and "stopped with an error as the game started. The bottom line of the menu says which."
                    or "does not run yet. Restart the game.")
            else
                detail[#detail + 1] = string.format(
                    "The room plays '%s'%s tick it under Modded Online in Playlunky's options and restart the game.",
                    name, installed and ". To play along," or ", which is not in your Mods/Packs. Install it,")
            end
        end
    end

    if #detail == 0 then
        detail[#detail + 1] = string.format("yours: %s", loadOrderSignature())
        detail[#detail + 1] = string.format("room's: %s", theirsFull)
        return "Mods don't match the room", detail
    end
    return detail[1]:gsub("%s+$", ""), detail
end

--- The live injected shim versions ("pack=v7, other=none"), for the desync log
--- header — a shim mismatch between two machines is otherwise invisible.
--- @return string
function module.shimVersions()
    local out = {}
    pcall(function()
        local names, isHosted = module.syncedScriptPacks()
        for _, name in ipairs(names) do
            local script = io.open("Mods/Packs/" .. name .. "/main.lua", "r")
            if script ~= nil then
                script:close()
                out[#out + 1] = name .. "="
                    .. (isHosted[name] and "hosted" or packShimVersion(name))
            end
        end
    end)
    table.sort(out)
    return #out > 0 and table.concat(out, ", ") or "none"
end

--- What a pack has in its `save.dat` now. A hosted one has it here (src/saveShare.lua), and in a room it is the host's.
--- @param packName string
--- @return string?
local function packSave(packName)
    local share = rawget(_G, "SaveShare")
    local text = type(share) == "table" and type(share.textOf) == "function" and share.textOf(packName) or nil
    if text == nil then
        local f = io.open("Mods/Packs/" .. packName .. "/save.dat", "r")
        if f ~= nil then
            text = f:read("*a")
            f:close()
        end
    end
    return text
end

--- `name=hash, ...` of every pack in play that has one, for the log's header.
--- @param hashOf fun(packName: string): string # "none": it has none
--- @return string
local function hashesOf(hashOf)
    local out = {}
    pcall(function()
        for _, name in ipairs((module.syncedScriptPacks())) do
            local hash = hashOf(name)
            if hash ~= "none" then
                out[#out + 1] = name .. "=" .. hash
            end
        end
    end)
    table.sort(out)
    return #out > 0 and table.concat(out, ", ") or "none"
end

--- Canonical hash of a pack's ENTIRE persisted save (`packSave`).
---
--- Mods keep PROGRESS there — unlocks, achievements, tutorial flags — and a mod
--- that branches on its own progress builds a different world on each machine.
--- That is precisely how the HD mod's unlock system diverged, and it is invisible
--- from our side, so the desync log records it: two machines showing different
--- hashes for the same pack have different mod progress.
---
--- Keys are sorted RECURSIVELY before hashing, so identical state hashes
--- identically no matter what order the mod happened to serialise its JSON in
--- (raw file bytes would false-alarm on ordering alone).
--- @param packName string
--- @return string
function module.packSaveHash(packName)
    local out = "none"
    pcall(function()
        local parsed = NetJson.decode(packSave(packName) or "")
        if type(parsed) ~= "table" then
            return
        end
        local parts = {}
        local function canon(value, depth)
            if depth > 12 or type(value) ~= "table" then
                parts[#parts + 1] = tostring(value)
                return
            end
            local keys = {}
            for k in pairs(value) do
                keys[#keys + 1] = k
            end
            table.sort(keys, function(a, b) return tostring(a) < tostring(b) end)
            parts[#parts + 1] = "{"
            for _, k in ipairs(keys) do
                parts[#parts + 1] = tostring(k) .. "="
                canon(value[k], depth + 1)
                parts[#parts + 1] = ","
            end
            parts[#parts + 1] = "}"
        end
        canon(parsed, 0)
        local joined = table.concat(parts)
        local hash = 5381
        for i = 1, #joined do
            hash = ((hash << 5) + hash + joined:byte(i)) & 0xFFFFFFFF
        end
        out = string.format("%08x", hash)
    end)
    return out
end

--- Every script pack's save hash (see packSaveHash), for the log header. The hosted ones are the point of it. Until dev132
--- they had one file for all of them, which stood there under our own pack's name.
--- @return string
function module.packSaveHashes()
    return hashesOf(module.packSaveHash)
end

--- Each script pack's persisted-OPTIONS hash (see packOptionsHash), for
--- the desync log header. Two machines showing DIFFERENT hashes for the same pack
--- have different mod settings — and a mod whose generator reads its own options
--- will then build different worlds from the same seed.
--- @return string
function module.packOptionHashes()
    return hashesOf(module.packOptionsHash)
end

-- -------------------------------------------------------------- config

function module.loadConfig()
    local ok, content = pcall(function()
        local f = io.open(CONFIG_PATH, "r") or io.open(SETTINGS_COPY, "r")
        if f == nil then
            return nil
        end
        local data = f:read("*a")
        f:close()
        return data
    end)
    if not ok or content == nil then
        return
    end
    local parsed = NetJson.decode(content)
    if type(parsed) == "table" then
        for key, value in pairs(module.config) do
            if parsed[key] ~= nil and type(parsed[key]) == type(value) then
                module.config[key] = parsed[key]
            end
        end
        -- testPlayer used to be a boolean and is now a COUNT, so the type check
        -- above skips an older config's value. Carry it over rather than silently
        -- switching the option off for anyone who had it on.
        if type(parsed.testPlayer) == "boolean" then
            module.config.testPlayer = parsed.testPlayer and 1 or 0
        end
        dbg("config loaded")
    end
end

local configSaveSaid = false

function module.saveConfig()
    local ok, err = pcall(function()
        local f, openErr = io.open(CONFIG_PATH, "w")
        if f == nil then
            error(tostring(openErr), 0)
        end
        local body = NetJson.encode(module.config)
        f:write(body)
        f:close()
        pcall(function()
            local copy = io.open(SETTINGS_COPY, "w")
            if copy ~= nil then
                copy:write(body)
                copy:close()
            end
        end)
    end)
    if not ok then
        dbg("could not persist config")
        -- Out loud, once: a config that cannot be written brings the first-run
        -- popups back on every launch and loses every setting, and until dev82 the
        -- only trace of it was a debug line.
        if not configSaveSaid then
            configSaveSaid = true
            connectNote("could not save settings to %s: %s", CONFIG_PATH, tostring(err))
            pcall(toast, "Modded Online could not save its settings — see modded_online_connect.log")
            errorf("could not save Modded Online's settings to %s (%s) -- they, and the"
                .. " answers to the first-run popups, will be gone next launch",
                CONFIG_PATH, tostring(err))
        end
    end
end

--- A hash of a pack's PERSISTED OPTIONS (most packs keep their script
--- options in their `save.dat`, e.g. `{"options":{...}}`). Mod options can feed
--- LEVEL GENERATION — the HD mod's own Lua generator reads
--- `hd_debug_scripted_levelgen_disable`, `hd_og_cursepot_enable` and others to pick
--- ROOM POOLS — so two players with different settings build different worlds from
--- the same seed. Logged in the desync-log header so an options mismatch is
--- visible instead of showing up as an unexplained generation desync.
--- @param packName string
--- @return string
function module.packOptionsHash(packName)
    local out = "none"
    pcall(function()
        local parsed = NetJson.decode(packSave(packName) or "")
        if type(parsed) ~= "table" or type(parsed.options) ~= "table" then
            return
        end
        -- hash the option KEYS AND VALUES in sorted order, so the digest is stable
        -- regardless of the order the mod happened to serialise them in.
        -- Modded Online's OWN options (`mo_`: the mod picker, the texture escape
        -- hatch, and dev65's desync-log option, which a save.dat can still carry)
        -- are this player's choices and feed nothing a world is built from. A hosted mod's options live in our pack next to
        -- them, so hashing them too made two machines' digests differ whenever two
        -- players simply chose differently -- a false lead in every comparison.
        local keys = {}
        for k in pairs(parsed.options) do
            local key = tostring(k)
            if key:sub(1, 3) ~= "mo_" then
                keys[#keys + 1] = key
            end
        end
        table.sort(keys)
        local joined = ""
        for _, k in ipairs(keys) do
            joined = joined .. k .. "=" .. tostring(parsed.options[k]) .. "\0"
        end
        local hash = 5381
        for i = 1, #joined do
            hash = ((hash << 5) + hash + joined:byte(i)) & 0xFFFFFFFF
        end
        out = string.format("%d opts/%08x", #keys, hash)
    end)
    return out
end

-- -------------------------------------------------------------- transport
--
-- One socket of our own that sends and hears: Overlunky's `UdpServer`, for scripts since Playlunky
-- 0.18.0. A router takes that for a connection from the inside and lets the relay's answers in.
--
-- Until dev132 there was only `udp_send`, which takes a new socket for each datagram, and
-- `udp_listen`, a thread on a port. To get past a router that needed a program with a socket of its
-- own (client_bridge.py), and that needed Python. It is still here for a Playlunky that is
-- older, for a relay with an IPv6 address only, and for `useBridge`.
--
-- While a level loads nobody reads. What comes in waits in the system, 64 KB of it on Windows,
-- and the rest is lost. Everything that matters is said again: events by the relay, inputs when we
-- ask for them (requestFill).

local WOULD_BLOCK = 10035      -- Winsock's: nothing there. Any other error is about one datagram
local READS_A_FRAME = 4096
local FAULTS_A_FRAME = 100

-- What a connection that never came up can say, by the socket's last error.
local SOCKET_FAULTS = {
    [10013] = "a firewall does not let the game out",
    [10051] = "no way to it from this PC. Are you online?",
    [10054] = "no server runs there",
    [10065] = "no way to it from this PC. Are you online?",
}

-- the local client_bridge.py listens here and relays to the real server
local BRIDGE_PORT = 26011
local BRIDGE_SCRIPT = PackPathWin("server/client_bridge.py")
local TEST_PLAYER_SCRIPT = PackPathWin("server/fake_player.py")

-- The official relay: MATCHMAKING, and OFFICIAL under HOST and JOIN. HOSTING.md says how one is set up.
local PUBLIC_HOST = "129.213.14.228"
local PUBLIC_PORT = 26000

--- Which way this session's datagrams go (routeTo). `at`: "ip:port" of the relay, by our own socket.
--- Without it `udp_send` to host and port, which is the bridge for a relay elsewhere. `helloPort`: where
--- we are heard, for the hello. 0: the relay answers to where it came from.
--- @type { host: string, port: integer, helloPort: integer, at: string? }?
local route = nil

--- The relay itself, which is not where `route` points when the bridge is in between. The test
--- players go there straight: each is a program with a socket of its own.
--- @type { host: string, port: integer }?
local serverEndpoint = nil

--- A test's bad connection (mo_late.on: InputSync, latePart), for `ms`. "both": nothing gets
--- through. "up": nothing goes out. "wait": nothing goes out either, and what comes in waits,
--- as in a game that hangs.
--- @param ms integer
--- @param way "both"|"up"|"wait"
function module.cutWire(ms, way)
    module.cut = { til = nowMs() + ms, way = way }
end

--- @param way string
--- @return boolean
function module.isCut(way)
    local cut = module.cut
    if cut ~= nil and nowMs() >= cut.til then
        module.cut, cut = nil, nil
    end
    return cut ~= nil and (way == "out" or way == cut.way)
end

--- @param msg table
local function sendToServer(msg)
    if route == nil or module.isCut("out") then
        return
    end
    msg.room = module.room
    msg.cid = cid
    -- Which connection says it: what is still under way from the one before is nothing then. Not with
    -- the inputs and checks, of which there are many. They have the run's number, and who has a new
    -- connection is out of that run. A ping has a rule of its own (see where it is sent).
    if msg.t ~= "state" and msg.t ~= "world" and msg.t ~= "ping" then
        msg.h = module.connectionId
    end
    local data = NetJson.encode(msg)
    if own == nil then
        udp_send(route.host, route.port, data)
        return
    end
    local ok, sent = pcall(function() return own.socket:send(data, own.to) end)
    if not ok or sent < 0 then
        own.fault = ok and own.socket:last_error() or sent
    end
end

--- One datagram of our own socket. Only the relay's: anybody can send something to a port.
--- @param data string
--- @param from string # "ip:port"
local function hear(data, from)
    if own ~= nil and from == own.to then
        rxQueue[#rxQueue + 1] = data
    end
end

--- What has come in since the last frame.
local function pump()
    local faults = 0
    for _ = 1, own ~= nil and READS_A_FRAME or 0 do
        if own.socket:read(hear) < 0 then
            local fault = own.socket:last_error()
            if fault == WOULD_BLOCK then
                return
            end
            own.fault, faults = fault, faults + 1
            if faults >= FAULTS_A_FRAME then
                return
            end
        end
    end
end

--- Has this Playlunky got sockets for us? (0.17 knows the name `UdpServer` and cannot make one.)
--- @return boolean
function module.hasOwnSockets()
    if module.ownSockets == nil then
        module.ownSockets = pcall(function() UdpServer:new("127.0.0.1", 0):close() end)
    end
    return module.ownSockets
end

--- For the connection that begins now, a new one each time: what is still on its way to the one before
--- goes with that. (It stays open until then, so that what `leave` says gets out.)
--- @return boolean
local function openSocket()
    if own ~= nil then
        pcall(function() own.socket:close() end)
        own = nil
    end
    if route.at ~= nil then
        local ok, socket = pcall(function() return UdpServer:new("0.0.0.0", 0) end)
        if not ok or not socket:is_open() then
            module.lastError = "Could not open a UDP port"
            errorf("no UDP port for this game: %s", tostring(ok and socket:last_error() or socket))
            return false
        end
        own = { socket = socket, to = route.at }
        connectNote("to %s:%d by a socket of our own, %s -> %s", route.host, route.port, socket:address(), own.to)
        return true
    end
    if udpHandle ~= nil then
        return true
    end
    -- Bind our configured listen port; if it's taken (another game instance on
    -- this PC, or a stale socket) fall back to the next few ports so two clients
    -- on one machine don't fight over one port. We declare the port we ACTUALLY
    -- bound to the server (see connect), so its pushes reach the right instance.
    local base = module.config.listenPort
    for offset = 0, 8 do
        local port = base + offset
        local ok, handleOrErr = pcall(udp_listen, "0.0.0.0", port, function(data)
            -- may be invoked outside the game update loop: only queue, never touch game state
            if own == nil then
                rxQueue[#rxQueue + 1] = data
            end
        end)
        if ok then
            udpHandle = handleOrErr
            boundPort = port
            if offset > 0 then
                dbgf("listen port %d busy — bound %d instead (another instance on this PC?)", base, port)
            end
            return true
        end
    end
    module.lastError = "Could not open a UDP port near " .. tostring(base)
    errorf("udp_listen failed on ports %d..%d", base, base + 8)
    return false
end

local function resetChannel()
    nextCseq = 1
    pendingOut = {}
    appliedSeq = 0
    bufferedIn = {}
    rxQueue = {}
end

-- -------------------------------------------------------------- public api

--- True while connected to a lobby or in a networked run.
--- @return boolean
function module.isActive()
    return module.phase == PHASE.LOBBY or module.phase == PHASE.INGAME
end

--- @return boolean
function module.isInRun()
    return module.phase == PHASE.INGAME
end

--- Register a handler for a reliable event kind. Handlers receive
--- (payload, originSlot); originSlot 0 means the server itself.
--- @param kind string
--- @param handler fun(payload: any, originSlot: integer)
function module.onEvent(kind, handler)
    eventHandlers[kind] = handler
end

--- Register the unreliable player-state handler (one consumer: playerSync).
--- @param handler fun(slot: integer, data: any)
function module.onState(handler)
    stateHandler = handler
end

--- Register the unreliable world-stream handler (one consumer: worldSync).
--- @param handler fun(slot: integer, data: any)
function module.onWorld(handler)
    worldHandler = handler
end

--- Handlers for one kind (`d.k`) of world datagram each, taken ahead of the general
--- handler above. The server relays world datagrams to the room in any phase, the
--- lobby included, which is what the camp's puppets ride on (campPuppets, k = "pp").
local worldKindHandlers = {}

--- @param kind string
--- @param handler fun(slot: integer, data: table)
function module.onWorldKind(kind, handler)
    worldKindHandlers[kind] = handler
end

--- A rollback is replaying frames already played (src/rollback.lua): whatever they
--- had to say went out the first time round. Nothing is sent from inside a replay. A game
--- that catches up (Rollback.forward) plays its frames for the first time.
--- @return boolean
local function replaying()
    local rb = rawget(_G, "Rollback")
    return rb ~= nil and rb.resimulating == true and rb.forwarding ~= true
end

--- Send an unreliable authoritative-world datagram (host's game only).
--- @param data table
function module.sendWorld(data)
    if not module.isActive() or replaying() then
        return
    end
    sendToServer({ t = "world", d = data, epoch = module.inputEpoch })
end

--- The network slot whose game is the authoritative world simulation.
--- Fixed at run start; 0 when no run is active.
--- @return integer
function module.hostSlot()
    return module.runHostSlot or 0
end

--- Is this client the authoritative world simulation?
--- @return boolean
function module.isWorldHost()
    return module.isInRun() and module.slot == module.hostSlot()
end

--- Send a world-affecting interaction through the server's ordered reliable
--- channel. It comes back to every client (including this one) in `event`
--- handlers, stamped with our slot.
--- @param kind string
--- @param payload any
function module.sendEvent(kind, payload)
    if not module.isActive() or replaying() then
        return
    end
    -- Stamp at creation. A resend after a restart still belongs to the old run.
    pendingOut[nextCseq] = { msg = { t = "event", cseq = nextCseq, k = kind, p = payload,
        epoch = module.inputEpoch }, sentAt = 0 }
    nextCseq = nextCseq + 1
end

--- Put every reliable event that is due on the wire now: the ones never sent, and
--- the ones whose last send is RESEND_MS old. The GUI-frame tick does this; a caller
--- about to block on a screen load does it too, for an event that must not wait out
--- the load (Joins.send).
---
--- ASCENDING cseq, never pairs(): the server takes our reliable events in strict
--- order and will not apply one that leaves a gap, so sending them in Lua's hash
--- order routinely put the later one on the wire first and made the server wait (and
--- us re-send) for no reason. `next` first: in the steady state nothing is pending.
---
--- At most EVENTS_AHEAD at a time (dev132). Those behind one that got lost are dropped by the
--- server and all sent again, and a large save is hundreds of them.
--- @param now number? # ms, as nowMs() gives it
--- @param again boolean? # those sent a moment ago, too: before a load nothing can be sent again
module.EVENTS_AHEAD = 64
function module.flushEvents(now, again)
    if next(pendingOut) == nil then
        return
    end
    now = now or nowMs()
    local waiting = {}
    for cseq in pairs(pendingOut) do
        waiting[#waiting + 1] = cseq
    end
    table.sort(waiting)
    for i = 1, math.min(#waiting, module.EVENTS_AHEAD) do
        local pending = pendingOut[waiting[i]]
        if pending ~= nil and (again or now - pending.sentAt >= RESEND_MS) then
            pending.sentAt = now
            sendToServer(pending.msg)
        end
    end
end

--- Warn the server that we are about to block on a screen load.
---
--- While the game builds a level our Lua callbacks do not run at all, so we send
--- nothing however healthy we are — and silence is the only liveness signal the
--- server has. On a heavy floor a single blocked frame can last tens of seconds,
--- which the in-run drop timer read as a dead client: walking into an exit door
--- on a laggy level got the player evicted mid-run, and because they were the
--- host that closed the room. Saying so BEFORE we block is the only fix that
--- works, because during the block we cannot say anything at all.
---
--- Cheap and idempotent (one small datagram, throttled), and the grace it buys
--- ends the moment we send an input again.
---
--- Out of a run as well, since dev133: a machine that needs long for the camp was put out of the room, or of a run
--- that had begun meanwhile. No input ends that grace, but our next heartbeat does, or whatever else says by our clock (`at`)
--- that it is from after the load. An older relay does not know that, and would wait for us as for one that loads a floor. The camp is no
--- floor of a run either: we leave for it, or a run has begun while we were on our way there.
--- @param last boolean? # the last word before the engine blocks: an input that was sent before it and
---   arrives after it does not end that grace (dev131). Twice, for there is no other
function module.sendLoadingNotice(last)
    local msg = { t = "loading", at = nowMs(), b = last and 1 or nil }
    local screen, inRun = get_local_state().screen_next, module.isInRun()
    if not inRun or screen == SCREEN.CAMP then
        if last and not module.isServer() and module.isActive()
            and (module.versionNumber(module.serverVersion) or 0) >= 1000037 then
            msg.o = screen
        elseif not inRun then
            return
        end
    end
    for _ = 1, last and 2 or 1 do
        sendToServer(msg)
    end
end

--- Send unreliable, latest-wins player state (position etc).
--- @param data table
function module.sendState(data)
    if not module.isActive() or replaying() then
        return
    end
    sendToServer({ t = "state", d = data })
end

--- A message for the SERVER itself, not the room: it is answered by the server
--- and never relayed to the other players. The desync-log upload (LogShip) is
--- the one user; its replies arrive through module.onServerMessage.
--- @param msg table # must carry `t`; room and cid are filled in here
function module.sendServer(msg)
    if not module.isActive() then
        return
    end
    sendToServer(msg)
end

--- Who handles a server message type this file does not handle itself.
--- @type table<string, function>
local serverHandlers = {}

--- @param kind string # the message's `t`
--- @param fn fun(msg: table)
function module.onServerMessage(kind, fn)
    serverHandlers[kind] = fn
end

--- @param host string
--- @return boolean
local function isLocalAddress(host)
    return host == "127.0.0.1" or host == "localhost" or host == "::1"
end

-- ------------------------------------------------------------------ python
--
-- The server, the client bridge and the test players are Python scripts. Without
-- Python installed, `start ... py script.py` produced a bare Windows "not
-- recognised" box from a console nobody asked for, and the game just sat there
-- failing to connect — a player with no reason to know this mod needs Python at
-- all has no way to work that out.
local PYTHON_DOWNLOAD_URL = "https://www.python.org/downloads/"
-- `py` (the official launcher) first: it ships with python.org installs and is
-- what every doc here assumes. The others cover installs that omit it.
local PYTHON_CANDIDATES = { "py", "python", "python3" }
local pythonCmd = nil
local pythonChecked = false
local pythonNoticeShown = false

--- Is the game running under Wine: Proton, on Linux or a Steam Deck? Wine puts
--- WINECONFIGDIR and its siblings in every Windows process's environment, and
--- Windows never does.
--- @return boolean
local function underWine()
    local found = false
    pcall(function()
        for _, name in ipairs({ "WINECONFIGDIR", "WINEHOMEDIR", "WINEDATADIR", "WINELOADER" }) do
            local value = os.getenv(name)
            if value ~= nil and value ~= "" then
                found = true
                return
            end
        end
    end)
    return found
end
module.underWine = underWine

-- Where a Windows Python install puts its interpreter, for when `where` finds none.
--
-- Under Proton `where` finds nothing at all up to Proton 9: Wine's is a stub that
-- prints nothing until Wine 10. So a Python installed inside the game's prefix,
-- exactly as HOSTING.md says for Linux, was still "not installed". A
-- Windows install with "Add python.exe to PATH" left unticked is an install too.
-- Each place is checked with io.open: nothing is run.
local PYTHON_MINORS = { 15, 14, 13, 12, 11, 10, 9, 8 }

--- @param all boolean? # every one found, in order, rather than the first
--- @return string|string[]|nil # the full path of an interpreter or of the `py` launcher
local function pythonOnDisk(all)
    local places = {}
    local function add(dir, file)
        if type(dir) == "string" and dir ~= "" then
            places[#places + 1] = dir .. "\\" .. file
        end
    end
    local localAppData = os.getenv("LOCALAPPDATA")
    -- the launcher, installed for everyone (into Windows) or for this user only
    add(os.getenv("WINDIR") or os.getenv("SystemRoot") or "C:\\Windows", "py.exe")
    add(localAppData, "Programs\\Python\\Launcher\\py.exe")
    for _, minor in ipairs(PYTHON_MINORS) do
        local version = "Python3" .. minor
        add(localAppData, "Programs\\Python\\" .. version .. "\\python.exe")
        add(localAppData, "Programs\\Python\\" .. version .. "-32\\python.exe")
        add(os.getenv("ProgramFiles") or "C:\\Program Files", version .. "\\python.exe")
        add(os.getenv("ProgramFiles(x86)"), version .. "-32\\python.exe")
        add("C:", version .. "\\python.exe")
        -- the Python install manager's own runtimes (3.14 on)
        add(localAppData, "Python\\pythoncore-3." .. minor .. "-64\\python.exe")
    end
    local found = {}
    for _, path in ipairs(places) do
        local handle = io.open(path, "rb")
        if handle ~= nil then
            handle:close()
            if not all then
                return path
            end
            found[#found + 1] = path
        end
    end
    if all then
        return found
    end
    return nil
end

-- Under Wine, an interpreter that is THERE is not yet one that RUNS.
--
-- dev82's Linux report: Python found, the bridge script found, and still "the bridge
-- did not start" -- no bridge log at all, so Python never got as far as the script.
-- A launcher or an install that cannot start under Wine looks exactly like that, and
-- whatever it printed died with its window. So under Wine each candidate is asked
-- for its version first (`-V`), and the first that answers is used; what the others
-- said is kept for the message. Not on Windows: there `python.exe` can be the
-- Microsoft Store placeholder, and running that opens the Store (see detectPython).
local pythonRejected = {}

--- @param cmd string # a bare name, or a quoted path
--- @return boolean ok, string said
local function pythonAnswers(cmd)
    local said = nil
    local ok = pcall(function()
        -- the extra pair of quotes is for cmd /c, which strips the outermost two
        local pipe = io.popen(string.format('"%s -V 2>&1"', cmd))
        if pipe == nil then
            return
        end
        for line in pipe:lines() do
            local text = line:gsub("^%s+", ""):gsub("%s+$", "")
            if text ~= "" and said == nil then
                said = text
            end
        end
        pipe:close()
    end)
    if ok and said ~= nil and said:find("^Python %d") ~= nil then
        return true, said
    end
    return false, said or "(nothing)"
end

--- Detect a usable interpreter ONCE, and remember it.
---
--- Uses `where`, NOT `<cmd> --version`. On Windows a machine with no Python still
--- has `python.exe` on PATH as an App Execution Alias, and RUNNING it opens the
--- Microsoft Store — a wildly surprising thing for a silent capability check to
--- do. `where` only resolves the name. Those same stubs live under WindowsApps,
--- so a hit there is ignored: it is the Store placeholder, not an interpreter.
--- @return string? # the command to launch with, or nil if there is no Python
local function detectPython()
    if pythonChecked then
        return pythonCmd
    end
    pythonChecked = true
    local wine = underWine()
    local named = {}
    for _, cmd in ipairs(PYTHON_CANDIDATES) do
        pcall(function()
            local pipe = io.popen(string.format("where %s 2>nul", cmd))
            if pipe == nil then
                return
            end
            for line in pipe:lines() do
                local path = line:gsub("^%s+", ""):gsub("%s+$", "")
                if path ~= "" and path:lower():find("windowsapps", 1, true) == nil then
                    if wine then
                        named[#named + 1] = cmd
                    else
                        pythonCmd = cmd
                    end
                    break
                end
            end
            pipe:close()
        end)
        if pythonCmd ~= nil then
            break
        end
    end
    local how = "by where"
    if wine then
        -- every candidate, by name and then by place, until one answers
        local candidates = {}
        for _, cmd in ipairs(named) do
            candidates[#candidates + 1] = { cmd = cmd, how = "by where" }
        end
        local paths = {}
        pcall(function()
            paths = pythonOnDisk(true)
        end)
        for _, path in ipairs(paths) do
            candidates[#candidates + 1] = { cmd = '"' .. path .. '"',
                how = "where it was installed" }
        end
        for _, c in ipairs(candidates) do
            local answers, said = pythonAnswers(c.cmd)
            if answers then
                pythonCmd, how = c.cmd, c.how .. ", " .. said
                break
            end
            pythonRejected[#pythonRejected + 1] = string.format("%s said %s", c.cmd, said)
        end
    elseif pythonCmd == nil then
        local path = nil
        pcall(function()
            path = pythonOnDisk()
        end)
        if path ~= nil then
            -- quoted: the folders have spaces in them ("Program Files")
            pythonCmd = '"' .. path .. '"'
            how = "where it was installed; where found none"
        end
    end
    if pythonCmd ~= nil then
        dbgf("using '%s' to run the helper scripts", pythonCmd)
    end
    connectNote("python: %s%s%s", pythonCmd ~= nil
        and string.format("%s (found %s)", pythonCmd, how) or "none found",
        wine and " | under Wine (Proton)" or "",
        #pythonRejected > 0 and (" | did not run: " .. table.concat(pythonRejected, "; ")) or "")
    -- In the log too, held until a run opens it: a Linux capture has to say which
    -- Python the helpers ran on, or that there was none.
    local log = rawget(_G, "DesyncLog")
    if log ~= nil and type(log.earlyEvent) == "function" then
        pcall(log.earlyEvent, "python: %s%s%s", pythonCmd ~= nil
            and string.format("%s (found %s)", pythonCmd, how) or "none found",
            wine and " | under Wine (Proton)" or "",
            #pythonRejected > 0 and (" | did not run: " .. table.concat(pythonRejected, "; ")) or "")
    end
    return pythonCmd
end

--- The interpreter to launch helper scripts with, or nil — in which case the
--- player has already been told what to do and the caller must NOT launch.
--- Says it once per session, in the game, and opens the download page, because
--- a silent failure here looks exactly like the mod being broken.
--- @param what string # what needed Python, for the message
--- @return string?
function module.requirePython(what)
    local cmd = detectPython()
    if cmd ~= nil then
        return cmd
    end
    local wine = underWine()
    if wine then
        module.lastError = "That needs Python for Windows inside Proton — see HOSTING.md"
    else
        module.lastError = "That needs Python — see the page that just opened"
    end
    if not pythonNoticeShown then
        pythonNoticeShown = true
        if wine and #pythonRejected > 0 then
            -- There, and broken: the message is what it said, not "install it".
            module.lastError = "Python is in the Proton prefix but does not run — see the log"
            errorf("Python for Windows is in Spelunky 2's Proton prefix, but it does not run,"
                .. " so %s cannot start: %s. Reinstall it into the prefix (HOSTING.md,"
                .. " \"On your own PC\"), or unpack the embeddable package to"
                .. " drive_c/Python313.", what, table.concat(pythonRejected, "; "))
            pcall(toast, "Python is in the Proton prefix but does not run — see the log")
        elseif wine then
            -- The game is a Windows program here, and it looks for a Windows Python
            -- in its own Proton prefix: the Linux one is out of its sight.
            errorf("Python for Windows is not installed in Spelunky 2's Proton prefix, so "
                .. "%s cannot start. The game runs as a Windows program under Proton and "
                .. "cannot use Linux's python3. Install the Windows Python from %s into the "
                .. "prefix, e.g. protontricks-launch --appid 418530 python-3.13.x-amd64.exe, "
                .. "then restart Spelunky 2. HOSTING.md, \"On your own PC\", has the steps, and an easier way.",
                what, PYTHON_DOWNLOAD_URL)
            pcall(toast, "Python for Windows is needed inside Proton for that — see HOSTING.md")
        else
            errorf("Python is not installed, so %s cannot start. It is a Python script. Install Python "
                .. "from %s (tick \"Add python.exe to PATH\"), then restart Spelunky 2. Matchmaking, "
                .. "joining, and hosting on the official server work without it.", what, PYTHON_DOWNLOAD_URL)
            pcall(toast, "Python is needed for that — opening the download page")
        end
        pcall(function()
            os.execute(string.format('start "" "%s"', PYTHON_DOWNLOAD_URL))
        end)
    end
    return nil
end

local launchedServer = false
local launchedBridge = false

-- The bridge's own log, written next to it (server/client_bridge.py): how far it
-- got, in stages -- "bridge up", "the game reached the bridge", "the server
-- answered". Until dev81 a connection through the bridge that never came up said
-- only "Could not reach the server", which is all a Linux tester in a Proton
-- prefix had to go on -- and under Wine a bridge with no console window used to
-- die at its first print, a moment after it started.
local BRIDGE_LOG = PackPath("server/client_bridge.log")
-- ...and, under Wine, everything it printed, Python's own complaints included
-- (helperCommand): what is left to read when the log never appeared.
local BRIDGE_OUT = PackPath("server/client_bridge.out")

--- The last non-blank line of a file, or nil.
--- @param path string
--- @return string?
local function lastLineOf(path)
    local last = nil
    pcall(function()
        for raw in io.lines(path) do
            local line = raw:gsub("^%s+", ""):gsub("%s+$", "")
            if line ~= "" then
                last = line
            end
        end
    end)
    return last
end

--- Why a connection through the bridge never came up, as far as its log can say.
--- @return string short # for the menu
--- @return string detail # for the log
local function bridgeReport()
    local up, heard, answered, unreachable, last = false, false, false, nil, nil
    local readOk = pcall(function()
        for raw in io.lines(BRIDGE_LOG) do
            local line = raw:gsub("^%s+", ""):gsub("%s+$", "")
            if line ~= "" then
                last = line
                if line:find("^bridge up") then
                    up = true
                elseif line:find("^the game reached the bridge") then
                    heard = true
                elseif line:find("^the server answered") then
                    answered = true
                elseif line:find("^cannot reach") then
                    unreachable = line
                end
            end
        end
    end)
    if not readOk or last == nil then
        local printed = lastLineOf(BRIDGE_OUT)
        if printed ~= nil then
            return "the bridge did not start (" .. printed:sub(1, 60) .. ")",
                "there is no server/client_bridge.log; Python said: " .. printed
        end
        return "the bridge did not start",
            "there is no server/client_bridge.log, so Python never ran the bridge"
    end
    local detail = "its log ends: " .. last
    if unreachable ~= nil and not answered then
        return "the bridge cannot send to the server", unreachable
    end
    -- a traceback's last line names the error the bridge died of
    if last:find("Error") ~= nil and last:find("^the ") == nil then
        return "the bridge stopped (" .. last:sub(1, 48) .. ")", detail
    end
    if answered then
        return "the server's reply never reached the game", detail
    elseif heard then
        return "the server did not answer", detail
    elseif up then
        return "the game's messages never reached the bridge", detail
    end
    return "the bridge did not start", detail
end
module.bridgeReport = bridgeReport
-- the room our test players were started for, or nil when none are running: the
-- `joined` reply can repeat (resends, reconnects) and must not stack up windows
local testPlayerRoom = nil
local testPlayerCount = 0
-- A room holds 4 players (MAX_PLAYERS_PER_ROOM on the server) and one of them is
-- us, so three stand-ins is a full house.
local MAX_TEST_PLAYERS = 3
module.MAX_TEST_PLAYERS = MAX_TEST_PLAYERS
-- one character each, so they are distinguishable in the lobby and the co-op HUD
-- (194 is the usual host pick, so the stand-ins start above it)
local TEST_PLAYER_CHARS = { 195, 196, 197 }

--- The `start` command for a helper. On Windows it is what it always was. Under
--- Wine the helper runs inside `cmd /c` with its output sent to a file next to the
--- script (`server/<name>.out`): whatever Python or its launcher says before the
--- script's own log exists -- a missing runtime, a script it cannot open -- used to
--- die with a window, if there was a window at all. The doubled quotes are for the
--- inner cmd /c, which strips the outermost pair; checked under Wine 9 with a game
--- folder holding a space and a pack name in a different case from the folder's.
--- @param title string
--- @param py string # a bare name, or a quoted path
--- @param script string # PackPathWin form
--- @param args string # already quoted as needed
--- @param outRel string # e.g. "server/client_bridge.out"
--- @return string
local function helperCommand(title, py, script, args, outRel)
    if not underWine() then
        return string.format('start "%s" /min %s "%s" %s', title, py, script, args)
    end
    local quoted = py:sub(1, 1) == '"' and py or ('"' .. py .. '"')
    return string.format('start "%s" /min cmd /c "%s "%s" %s > "%s" 2>&1"',
        title, quoted, script, args, PackPathWin(outRel))
end

--- Is one of our helper scripts where we are about to tell Python it is?
---
--- `start` succeeds whether or not the script exists, and Python's complaint dies
--- with its window, so a wrong path used to look exactly like a network problem.
--- @param rel string # e.g. "server/client_bridge.py"
--- @param what string # for the message
--- @return boolean
local function helperPresent(rel, what)
    local path = PackPath(rel)
    local handle = io.open(path, "r")
    if handle ~= nil then
        handle:close()
        return true
    end
    module.lastError = "The " .. what .. " script is missing: " .. path
    connectNote("cannot start the %s: %s is not there (pack folder %s)", what, path, PackRootPath())
    errorf("cannot start %s: %s is not there. Modded Online's files are expected in %s"
        .. " -- is the pack unpacked into Mods/Packs as one folder?", what, path, PackRootPath())
    return false
end

--- Launch the bundled server in a background window. Safe to call when a
--- server is already running (the second instance notices and exits).
--- @param port integer? # none: the one under SERVER PORT
function module.launchLocalServer(port)
    local py = module.requirePython("the game server")
    if py == nil then
        return false
    end
    if not helperPresent("server/server.py", "game server") then
        return false
    end
    local ok, err = pcall(function()
        -- REPLACE any server still running, don't just start alongside it. A
        -- second instance politely exits when the port is taken, which means a
        -- server left over from an earlier session keeps serving -- running
        -- whatever code it was launched with. Every server-side fix then appears
        -- not to work until the machine is rebooted, and the symptom is always
        -- "I updated and nothing changed" (a pinned seed that a restart re-rolled
        -- was exactly this). Killing it first makes the running server always the
        -- shipped one. Matches by our own window title, so a `--dedicated` server
        -- someone started by hand in their own console is untouched.
        -- Not the one that others still play on, though (dev131): we started it a while ago, and
        -- left their room.
        if not module.leftServerOn then
            os.execute('taskkill /F /FI "WINDOWTITLE eq Modded Online Server*" >nul 2>&1')
            pcall(os.remove, PackPath("server/server.out"))
        end
        local command = helperCommand("Modded Online Server", py, SERVER_SCRIPT,
            string.format("--verbose --port %d", port or module.config.serverPort), "server/server.out")
        connectNote("starting the server: %s", command)
        os.execute(command)
    end)
    if ok then
        launchedServer = true
        dbg("starting the local server...")
    else
        errorf("could not launch the local server: %s", tostring(err))
    end
    return ok
end

--- Launch the client bridge towards a friend's server, replacing any bridge
--- left over from an earlier session (which might target a stale address).
--- @param host string
--- @param port integer
function module.launchBridge(host, port)
    local py = module.requirePython("the connection bridge")
    if py == nil then
        return false
    end
    if not helperPresent("server/client_bridge.py", "connection bridge") then
        return false
    end
    local ok, err = pcall(function()
        -- the last session's log goes first: no log at all must mean this bridge
        -- never got as far as writing one (see bridgeReport)
        pcall(os.remove, BRIDGE_LOG)
        os.execute('taskkill /F /FI "WINDOWTITLE eq Modded Online Bridge*" >nul 2>&1')
        pcall(os.remove, BRIDGE_OUT)
        local command = helperCommand("Modded Online Bridge", py, BRIDGE_SCRIPT,
            string.format('"%s" %d', host, port), "server/client_bridge.out")
        connectNote("starting the bridge: %s", command)
        os.execute(command)
    end)
    if ok then
        launchedBridge = true
        dbgf("starting the bridge to %s...", host)
    else
        errorf("could not launch the bridge: %s", tostring(err))
    end
    return ok
end

--- How many stand-ins SETTINGS > TEST PLAYERS asks for. None in a released build, which has no such row: the setting is
--- kept, so whoever had it on in a test build would bring strangers into every room.
--- @return integer
function module.testPlayers()
    return IsRelease() and 0 or math.floor(tonumber(module.config.testPlayer) or 0)
end

--- TESTING AID: put stand-in players in this room so the mod's multiplayer paths
--- can be exercised without other people. Each is a REAL client — its own
--- process, its own socket, a real slot on the real server — so the roster, the
--- lockstep, the co-op HUD and every "is there anyone else here" branch behave
--- exactly as they do with humans. They stand still and simulate nothing, so they
--- cannot tell you whether two machines AGREE (that still takes two machines).
---
--- They dial the real server directly rather than following our route: they
--- declare relay mode, so they work from behind the same NAT with no port forward,
--- and they must NOT share our listen port — two clients on one port cross the
--- server's pushes over and scramble slot assignment (see inputSync's roster
--- guard). Each gets its own ephemeral port for the same reason.
function module.launchTestPlayer()
    local count = module.testPlayers()
    if count > MAX_TEST_PLAYERS then
        count = MAX_TEST_PLAYERS
    end
    if count <= 0 then
        return
    end
    -- re-launch when the COUNT changes too, not just the room
    if testPlayerRoom == module.room and testPlayerCount == count then
        return
    end
    local endpoint = serverEndpoint
    if endpoint == nil or module.room == nil then
        return
    end
    local py = module.requirePython("the test players")
    if py == nil then
        return
    end
    local ok, err = pcall(function()
        -- the wildcard covers every numbered window, so this clears any previous
        -- set before starting the new one
        os.execute('taskkill /F /FI "WINDOWTITLE eq Modded Online Test Player*" >nul 2>&1')
        for i = 1, count do
            -- Distinct name and character per bot so they are told apart at a
            -- glance in the lobby and the co-op HUD. Names are deliberately
            -- single-token: they are passed through `start`, which already treats
            -- the first quoted argument as the window title.
            os.execute(string.format(
                'start "Modded Online Test Player %d" /min %s "%s" "%s" %d "%s" --name Dummy%d --char %d',
                i, py, TEST_PLAYER_SCRIPT, endpoint.host, endpoint.port, module.room,
                i, TEST_PLAYER_CHARS[i] or 195))
        end
    end)
    if ok then
        testPlayerRoom = module.room
        testPlayerCount = count
        dbgf("%d test player(s) joining room %s...", count, tostring(module.room))
        -- Never silent: this puts extra bodies in the lobby, and the setting is
        -- persisted, so someone who left it on and then joined a friend's room
        -- needs to be told why there are strangers in it.
        pcall(toast, string.format("%d test player%s joining (turn TEST PLAYERS off in the menu)",
            count, count == 1 and "" or "s"))
    else
        errorf("could not launch the test player: %s", tostring(err))
    end
end

--- Send every stand-in player home. Safe to call when none are running; also the
--- path the menu takes when the count is turned back to OFF mid-session, so they
--- leave the lobby immediately instead of at the next room change.
function module.stopTestPlayers()
    if testPlayerRoom == nil then
        return
    end
    testPlayerRoom = nil
    testPlayerCount = 0
    pcall(function()
        os.execute('taskkill /F /FI "WINDOWTITLE eq Modded Online Test Player*" >nul 2>&1')
    end)
    dbg("test players stopped")
end

--- Close background helpers this session started (server/bridge windows).
--- @param others boolean # somebody is still in the room that we leave, and plays on (dev131). Our
---   server is theirs then. It ends by itself with its last room.
local function stopLaunchedProcesses(others)
    module.stopTestPlayers()
    if launchedServer then
        launchedServer = false
        if others then
            module.leftServerOn = true
            pcall(toast, "The others play on. Their server runs on this PC")
        end
        if module.leftServerOn then
            dbg("local server left running for the others")
        else
            pcall(function()
                os.execute('taskkill /F /FI "WINDOWTITLE eq Modded Online Server*" >nul 2>&1')
            end)
            dbg("local server stopped")
        end
    end
    if launchedBridge then
        launchedBridge = false
        pcall(function()
            os.execute('taskkill /F /FI "WINDOWTITLE eq Modded Online Bridge*" >nul 2>&1')
        end)
    end
end

--- An address as somebody typed it, with its port or without. Nothing is this PC. A full stop does for the
--- colon, which many keyboards have on a key that the menu reads as one: no address and no name ends in digits like that.
--- @param host string?
--- @return string, integer
local function typed(host)
    local bare = (host or ""):gsub("%s", "")
    local name, port = bare:match("^([^:]+):(%d+)$") -- (an IPv6 address has more than one colon)
    if bare:find("^%d+%.%d+%.%d+%.%d+%.%d+$") or bare:find("^[^:]*%a[^:]*%.%d+$") then
        name, port = bare:match("^(.+)%.(%d+)$")
    end
    port = math.tointeger(tonumber(port))
    bare = name or bare
    return bare ~= "" and bare or "127.0.0.1",
        port ~= nil and port > 0 and port < 65536 and port or module.config.serverPort
end

local NOBODY_THERE = "Found no server called %s. Are you online?"

--- Find the way to the relay at `host`: by a socket of our own, or how it was before (see "transport").
--- A name is looked up here, once for the whole session. On the way back into a room after the line
--- was down there may be nobody to ask.
--- @param host string
--- @param port integer
--- @return boolean # false: there is none, and lastError says why
local function routeTo(host, port)
    route, serverEndpoint = nil, { host = host, port = port }
    if not module.config.useBridge and not host:find(":", 1, true) and module.hasOwnSockets() then
        local found, at = pcall(function() return UdpServer:new(host, 0):address() end)
        local ip = found and tostring(at):match("^(%d+%.%d+%.%d+%.%d+):%d+$") or nil
        if ip ~= nil then
            route = { host = host, port = port, helloPort = 0, at = string.format("%s:%d", ip, port) }
            return true
        end
        connectNote("no IPv4 address for %s: %s", host, tostring(at))
        if module.isServer() or detectPython() == nil then
            module.lastError = NOBODY_THERE:format(host)
            return false
        end -- (else it may have one for IPv6, and the bridge goes there too)
    end
    if isLocalAddress(host) or module.isServer() then
        route = { host = host, port = port, helloPort = module.config.listenPort }
        return true
    end
    if not module.hasOwnSockets() and detectPython() == nil then
        module.lastError = "This Playlunky is too old to play online. Get 0.18.0 or newer"
        errorf("%s (or Python, and it works as in older versions of Modded Online)", module.lastError)
        return false
    end
    if not module.launchBridge(host, port) then
        return false -- (requirePython or helperPresent has said why)
    end
    route = { host = "127.0.0.1", port = BRIDGE_PORT, helloPort = 0, bridged = true }
    return true
end

--- Host a new room on the server that is typed in. If that is this PC (127.0.0.1, or nothing), its
--- server is started first, and the hello is said again until it is up. Anywhere else somebody has to
--- run server.py.
function module.hostGame()
    local target, port = typed(module.config.serverHost)
    if isLocalAddress(target) and not module.launchLocalServer(port) then
        return -- no Python: requirePython has already explained why
    end
    if routeTo(target, port) then
        module.connect({ t = "create" })
    end
end

--- Join a friend's room: their server's address (none: the one under HOST) plus the room code.
--- @param roomCode string
function module.joinGame(roomCode)
    local theirs = (module.config.joinHost or ""):find("%S") ~= nil
    if routeTo(typed(theirs and module.config.joinHost or module.config.serverHost)) then
        module.room = roomCode:upper():gsub("%s", "")
        module.connect({ t = "join" })
    end
end

--- Matchmaking: connect to the public server and ask for an open room with our
--- exact mod list — it drops us into a waiting one or opens a fresh public room
--- if there are none. The match is on our mod fingerprint (modv), so we don't
--- name a mod. No room code needed: the `joined` reply carries it, so from
--- there the flow is identical to a normal join.
--- @param mode string? # nil/"new" = find OR open an unstarted lobby (Start New
---   Game); "find" = find an unstarted lobby but do NOT open one — errors
---   `no_unstarted_game` if none (the Start Queue probe); "started" = drop into a
---   game already in progress (late-join).
function module.matchmake(mode)
    if not routeTo(PUBLIC_HOST, PUBLIC_PORT) then
        return
    end
    module.room = nil -- the server assigns/creates the room and returns its code
    local hello = { t = "matchmake" }
    if mode == "started" then
        hello.started = 1
    elseif mode == "find" then
        hello.find = 1
    end
    module.connect(hello)
end

--- Host a room on the public server — no need to run your own. The room is
--- PRIVATE (code-only) just like dedicated hosting: matchmaking never hands it
--- out. Share the code with friends, who join it under JOIN -> OFFICIAL SERVER.
function module.hostOfficial()
    if not routeTo(PUBLIC_HOST, PUBLIC_PORT) then
        return
    end
    module.room = nil
    module.connect({ t = "create" })
end

--- Server mode: is the game far enough into its boot to open a room? Not on the logo,
--- intro or title screens: reaching the title inside a session is how a player says
--- they are leaving (onScreenChange), and room EVVR's server, connected on the title,
--- left its own room twice on the way to the main menu.
--- @return boolean
function module.serverScreenReady()
    local ready = false
    pcall(function()
        local st = get_local_state()
        ready = st ~= nil and st.screen ~= nil and st.screen >= SCREEN.MENU
    end)
    return ready
end

--- Is the player at the main menu or the title, with no load under way?
--- @return boolean
function module.atTheMenu()
    local there = false
    pcall(function()
        local st = get_local_state()
        there = st.loading == FADE.NONE and (st.screen == SCREEN.MENU or st.screen == SCREEN.TITLE)
    end)
    return there
end

--- Two games with one id (a copied pack folder): the relay says the room is in use as long
--- as the other one is there. The one it says so to so many times in a row is a new server.
module.serverIdRefused = 0
module.SERVER_ID_TRIES = 4

--- The simulation server's id: this launch's, else the pack folder's, else a new one.
--- @param now string? # the id in use
--- @return string
function module.serverId(now)
    if module.serverIdRefused < module.SERVER_ID_TRIES then
        return now or keptId(SERVER_ID_FILE)
    end
    module.serverIdRefused = 0
    return keptId(SERVER_ID_FILE, nil, true)
end

--- A player's id: this launch's, else the pack folder's, else a new one. The second line of the
--- file is a mark of this computer. In a pack folder that somebody passed on, the id is still
--- theirs, and the relay would take the two of them for one player.
--- @param now string? # the id in use
--- @return string
function module.playerId(now)
    local computer = ""
    pcall(function()
        computer = (os.getenv("COMPUTERNAME") or "") .. "/" .. (os.getenv("USERNAME") or os.getenv("USER") or "")
    end)
    return now or keptId(PLAYER_ID_FILE, djb2(computer))
end

--- Server mode: open this game's room on the server in config.json. Never launches
--- a server or a bridge: an unattended machine runs its server itself
--- (`py server.py --dedicated`), and a simulation server has no router to get past.
function module.serveRoom()
    if not routeTo(typed(module.config.serverHost)) then
        return
    end
    module.room = nil
    cid = module.serverId(cid)
    local code = module.serverMode ~= nil and module.serverMode.code or nil
    module.connect({ t = "create", sim = 1, code = code })
end

--- Join a friend's room on the public server by code alone — the server
--- address is known (the official one), so no IP to type. Works for a room
--- your friend opened via HOST -> Official server (public) as well as any
--- matchmaking room whose code they shared.
--- @param roomCode string
function module.joinOfficial(roomCode)
    if not routeTo(PUBLIC_HOST, PUBLIC_PORT) then
        return
    end
    module.room = roomCode:upper():gsub("%s", "")
    module.connect({ t = "join" })
end

--- A file in this game's pack folder that keeps the whole room from something every game has
--- to offer. Read whenever a room is made or joined. `mo_nodice.on`: each game keeps its own
--- random streams, as before dev120. `mo_notake.on`: no game takes another's spelunkers, as
--- before dev121. `mo_noworld.on`: what differs in the rest of the world is only written down,
--- as before dev123. `mo_noback.on`: a server that is out of a run waits for the next, as before
--- dev125.
--- @param name string
--- @return boolean
function module.declines(name)
    local ok, f = pcall(io.open, PackPath(name), "r")
    if ok and f ~= nil then
        f:close()
        return true
    end
    return false
end

--- The port the relay is to answer to. 0: to where our datagrams come from. Straight to a relay on this
--- PC without a socket of our own it is the port we ACTUALLY bound, which may differ from config if
--- another instance took the default.
--- @return integer
local function replyPort()
    return (route.helloPort == 0) and 0 or (boundPort or module.config.listenPort)
end

--- How far the hosted mods' count of frames is here (src/determinism.lua), or nil if none is hosted. The relay
--- names one for every game by the highest, as a run begins.
--- @return integer?
local function modsClock()
    local n = Determinism ~= nil and Determinism.clockNow ~= nil and Determinism.clockNow() or nil
    return n ~= nil and math.min(n, 0x7FFFFFFF) or nil -- (the relay takes no more than that)
end

--- Which connection this is, `<launch of this game>-<number>`: the same one's hello sent again, or
--- a new one, which ends the one before it (dev131, a simulation server's since dev125).
--- @return string
local function newConnection()
    module.launchId = module.launchId or newId():sub(1, 12)
    module.connections = (module.connections or 0) + 1
    module.connectionId = module.launchId .. "-" .. module.connections
    return module.connectionId
end

--- @param helloMsg table
--- @param again { inRun: boolean, atMenu: boolean }? # back into the room we were in (see rejoin)
function module.connect(helloMsg, again)
    if route == nil and not routeTo(typed(module.config.serverHost)) or not openSocket() then
        module.phase = PHASE.ERROR
        return
    end
    cid = cid or module.playerId()
    resetChannel()
    module.lastError = nil
    module.lastErrorCode = nil
    module.rejoining, module.backFromRun, module.ending, module.lobbyN = again, nil, nil, nil
    module.runHostSlot = 0 -- of a run in another room, or of one that is over for us
    if again == nil then
        -- initial guess (the server's lobby broadcast confirms it): only matchmaking
        -- opens/joins a public room; hosting and joining-by-code are private.
        module.roomPublic = (helloMsg.t == "matchmake")
        if EventSync ~= nil then
            EventSync.newRoom()
        end
    end
    module.phase = PHASE.CONNECTING
    module.refreshSteamName() -- use the current Steam persona name for this run
    helloMsg.name = module.config.playerName
    helloMsg.port = replyPort()
    helloMsg.mod = meta.name
    helloMsg.modv = meta.version .. " + " .. loadOrderSignature()
    helloMsg.pv = PROTOCOL_VERSION
    helloMsg.inputv = 1 -- understands run-scoped input packets and a three-frame buffer
    helloMsg.floorv = 1 -- can hold a transition for the simulation game's next floor
    helloMsg.gearv = 1 -- supports transferred equipment and conditions at that door
    helloMsg.supplyv = 1 -- takes the simulation game's count of bombs and ropes in a level
    helloMsg.healthv = 1 -- and of health, where health is all that differs
    helloMsg.goldv = 1 -- and of everyone's gold
    -- can take another game's spelunkers on an exact frame, and give its own
    helloMsg.takev = not module.declines("mo_notake.on") and 2 or nil
    helloMsg.worldv = not module.declines("mo_noworld.on") and 2 or nil -- puts the rest of the world right too
    helloMsg.dicev = not module.declines("mo_nodice.on") and 1 or nil -- sets the engine's random streams each frame
    -- lets the simulation server back into a run at a later floor (src/serverReturn.lua)
    helloMsg.backv = not module.declines("mo_noback.on") and 1 or nil
    -- knows that the relay may decide a late player's input, its own too (InputSync, module.cover)
    helloMsg.coverv = not module.declines("mo_nocover.on") and 1 or nil
    -- lets players come into a run at a door, and can come into one (src/joins.lua): it gets there
    -- after the others, and has to catch up
    helloMsg.joinv = not module.declines("mo_nojoin.on") and InputSync ~= nil and InputSync.coverable()
        and 1 or nil
    -- How far this game goes along with the relay's referee (server/referee.py): 1, it says what
    -- that needs to compare the games of a run, its own view of the next floor at every door. 2, it
    -- goes by what comes of it where no simulation server's game decides. 3, it also puts another
    -- player's game right, or takes from it, when that says so.
    helloMsg.refv = 3
    helloMsg.loadv = 1 -- says of every screen that it loads it, not only in a run (sendLoadingNotice)
    helloMsg.clk = modsClock()
    helloMsg.h = newConnection()
    module.inputEpoch, module.otherRun, module.pingSample, module.serverVersion = nil, nil, nil, nil
    if Joins ~= nil then
        Joins.reset() -- (nor are we on our way into the run that the connection before was let into)
    end
    lastRxMs = nowMs()
    -- the hello is resent while CONNECTING: it covers a lost datagram AND
    -- the boot time of an auto-launched local server
    pendingHello = helloMsg
    helloSentMs = nowMs()
    connectStartMs = nowMs()
    sendToServer(helloMsg)
    module.saveConfig()
end

--- This connection is over, and nobody left: the relay was started again, or it heard nothing of
--- us for too long, or we of it. Until dev130 we stood still for half a minute and the session was
--- gone. Now into the same room again, with the same id, for as long as our place there is kept.
--- Who was in the run waits in the camp (eventSync's pollSessionAlive), and comes in at a door.
--- @param why string
local function rejoin(why)
    connectNote("%s: joining room %s again", why, tostring(module.room))
    if DesyncLog ~= nil and DesyncLog.event ~= nil then
        DesyncLog.event("connection lost (%s): joining room %s again", why, tostring(module.room))
    end
    if module.isServer() or module.room == nil then
        module.leave() -- (a simulation server opens its room again by itself, see tick)
        return
    end
    module.connect({ t = "join" }, { inRun = module.isInRun(), atMenu = module.atTheMenu() })
end

--- ...and that did not work out.
--- @param why string
local function rejoinFailed(why)
    toast("Could not get back into the room: " .. why)
    errorf("could not get back into the room: %s", why)
    module.leave()
    module.lastError = why
end

--- @param ready boolean
--- @param char integer? # chosen character (ENT_TYPE), shown to everyone at run start
--- Announce readiness. `dest` is the camp door being stood at as {world, level,
--- theme} (nil = the main door / a normal 1-1 start); the server stores it, the
--- lobby list shows it, and everyone must agree on it before a public run starts.
--- @param ready boolean
--- @param char integer?
--- @param dest integer[]?
function module.setReady(ready, char, dest)
    sendToServer({ t = "ready", ready = ready, char = char, dest = dest,
        house = House ~= nil and House.own() or nil })
end

--- Host only: ask the server to start the run for everyone.
--- Ask the server to start the run. `dest` is the camp door it starts from as
--- {world, level, theme} (nil = main door / 1-1); the server remembers it on the
--- room so an instant restart returns to the same shortcut.
--- @param dest integer[]?
--- "129.213.14.228:26000 (v1.0.63)" — which server this session is actually on
--- and what it is running. In the desync-log header because a capture that does
--- not say WHICH server it used cannot be read: the same client symptom means
--- different things against an updated server and a stale one.
--- @return string
function module.serverDescribe()
    local ep = serverEndpoint
    local where = ep ~= nil and (ep.host .. ":" .. tostring(ep.port)) or "(not connected)"
    return where .. " (v" .. tostring(module.serverVersion or "unknown") .. ")"
end



function module.requestStart(dest)
    module.lastErrorCode = nil -- what comes back now is the answer to this
    sendToServer({ t = "start", dest = dest, house = House ~= nil and House.own() or nil, ln = module.lobbyN or 0 })
end

--- Host only: instant restart — the server re-rolls a seed and broadcasts a
--- fresh run_start to the whole party. The nonce deduplicates resends (the
--- caller repeats the request until run_start arrives, in case UDP eats one).
--- `from` is the screen it was pressed on ("death", "level" or "camp", see
--- EventSync.screenClass): a room's simulation server only takes a run it starts
--- from the same one (dev89).
--- `e`, the run it was asked for in or after, keeps one that is late from ending the next (dev131).
--- `ln`, the last lobby that we have heard (here and in `start`): the relay starts nothing if somebody has come into the room since (dev133).
--- @param nonce string?
--- @param from string?
function module.requestRestart(nonce, from)
    sendToServer({ t = "restart", n = nonce, from = from, e = module.otherRun or module.inputEpoch, ln = module.lobbyN or 0 })
end

--- Simulation server only: say where our game is -- "camp", "death", "level" (in a
--- run) or "other" (see EventSync.screenClass). The relay starts a run with us only
--- when we are on the players' screen, and waits a moment while we get there.
---
--- On its way back into a run (src/serverReturn.lua) also which try this is, and how it went:
--- `ok` 1 for good, 0 for given up, nil for not known yet.
--- @param where string
--- @param try integer?
--- @param ok integer?
--- @param why string?
function module.reportWhere(where, try, ok, why)
    sendToServer({ t = "at", w = where, b = try, ok = ok, why = why })
end

--- Ask the relay for frames of one slot's input that never
--- arrived (it keeps every input it relays). See InputSync's requestFill.
--- @param slot integer
--- @param s integer # the screen's lockstep sequence
--- @param f integer # the first frame offset wanted
function module.requestFill(slot, s, f)
    sendToServer({ t = "fill", slot = slot, s = s, f = f, epoch = module.inputEpoch })
end

--- Simulation server only: step out of the run in progress (it fell out of step).
--- The relay hands the world host's role to a player and tells everyone (`sim_out`);
--- the server comes back for the next run. Resent by EventSync until that arrives.
--- @param why string
function module.resign(why)
    sendToServer({ t = "resign", why = why })
end

--- Out of the room. It stays for whoever is in it, and so does their run (dev131): until then a
--- private room closed with its host, except for one who had ended their adventure (`ho`, which
--- a relay before 1.0.35 still goes by). Said three times, because nobody answers.
function module.leave()
    -- (not when it has stopped answering us: then it is of no use to anybody)
    local others = module.rejoining == nil and #module.lobbyPlayers > (module.isServer() and 0 or 1)
    if module.phase ~= PHASE.IDLE then
        for _ = 1, 3 do
            pcall(sendToServer, { t = "leave", ho = 1 })
        end
    end
    -- ...and the player's own save data, if they were borrowing the host's.
    -- Here rather than on a timer: leaving is the moment the loan ends, and a
    -- borrowed save left in place would be written to on the next launch.
    if SaveShare ~= nil and SaveShare.restoreOwn ~= nil then
        SafeCall("netCore:restoreOwnSave", SaveShare.restoreOwn)
    end
    module.phase = PHASE.IDLE
    module.room = nil
    module.slot = 0
    pendingHello = nil
    module.rejoining, module.backFromRun, module.ending, module.lobbyN = nil, nil, nil, nil
    module.lobbyPlayers = {}
    module.lobbySim = nil
    module.simHold, module.awaitsHost = false, nil
    module.playerNames = {}
    module.roomStarted = nil
    module.roomPublic = nil
    module.serverForwardsLogs = false
    resetChannel()
    stopLaunchedProcesses(others)
    route = nil
    serverEndpoint = nil
end

--- The run ended but the party stays together: reopen the room on the
--- server and drop back into the same lobby to ready up for another run.
function module.backToLobby()
    if not module.isInRun() then
        return
    end
    sendToServer({ t = "reset", e = module.inputEpoch })
    module.phase = PHASE.LOBBY
    module.playerNames = {}
end

--- End MY adventure: I leave the run back to the lobby, but the OTHERS keep
--- playing (the server stands my slot still for them). The run is over for
--- everyone only once all players have ended. Unlike backToLobby this never
--- reopens the room out from under the players still in the run.
---
--- Asked again until the relay has said how the run went on (`ended`, dev131): one lost datagram
--- and the others waited for our input until we were timed out.
--- @param s integer? # everybody died on this game: the screen and
--- @param f integer? # the frame, for the relay to tell if the others' games got past it
--- @param e integer? # a run that this game was let into, and may not be in yet (src/joins.lua)
--- @param why string? # ...and why that did not work out (Joins.FAULTS)
function module.endMyRun(s, f, e, why)
    if not module.isInRun() and e == nil then
        return
    end
    local msg = { t = "endrun", e = e or module.inputEpoch, s = s, f = f, why = why, at = nowMs() }
    if not module.isServer() then
        module.ending = { msg = msg, e = msg.e, sinceMs = nowMs(), sentMs = nowMs() }
    end
    sendToServer(msg)
    if module.isInRun() then
        module.phase = PHASE.LOBBY
        module.playerNames = {}
    end
end

--- The run we ended: "over" for everyone, "on" without us, or "wait": nobody else's game has got to
--- where ours ended. nil: no answer yet (a relay before 1.0.35 never gives one).
--- @return string?
function module.endAnswer()
    return module.ending ~= nil and module.ending.st or nil
end

--- "1.0.36" as a number, to tell which of two relays is older. nil: that is no version.
--- @param version any
--- @return integer?
function module.versionNumber(version)
    local major, minor, patch = tostring(version):match("^(%d+)%.(%d+)%.(%d+)$")
    return major ~= nil and tonumber(major) * 1000000 + tonumber(minor) * 1000 + tonumber(patch) or nil
end

--- Does this relay give one? From 1.0.35 on, always: no answer means that it does not hear us.
--- @return boolean
function module.answersEnds()
    return (module.versionNumber(module.serverVersion) or 0) >= 1000035
end

--- Does it take the run's time with a door (`tt` in `floor_go`, and in `v` of `tready`)? One before 1.0.40 refuses a door that
--- has something in it that it does not know, and everybody would stand there until they give up.
--- @return boolean
function module.takesRunTime()
    return (module.versionNumber(module.serverVersion) or 0) >= 1000040
end

--- Are we the lobby host? That is the first of the lobby's list: who has been in the room longest.
--- @return boolean
function module.isHost()
    for _, player in ipairs(module.lobbyPlayers) do
        return player.slot == module.slot
    end
    return module.slot == 1
end

--- Is this a PUBLIC (matchmaking) room? Public lobbies ready up via the main
--- door and auto-start; private lobbies auto-ready and the host starts.
--- @return boolean
function module.isPublicRoom()
    return module.roomPublic == true
end

-- -------------------------------------------------------------- inbound

-- QVVL ran dev111 on relay 1.0.18. Six frames into the new 1-1 the
-- server and slot 2 already had slot 1's previous inputs through 234.
-- Both screens were sequence 1. Keeping the first arrival is safe only
-- if all games and the relay agree which run the packet belongs to.
--- @param reason string # one line of the menu
--- @param code string? # for the menu's own logic
local function rejectUnscopedRun(reason, code)
    connectNote("refused unsafe run in room %s on relay %s: %s",
        tostring(module.room), tostring(module.serverVersion), reason)
    pendingHello = nil
    module.leave()
    module.inputEpoch = nil
    module.lastErrorCode = code or "input_epoch_required"
    module.lastError = reason
    module.phase = PHASE.ERROR
    -- An unattended simulation server retries every five seconds.
    if not module.isServer() or not serverVersionWarned then
        serverVersionWarned = true
        errorf("%s", reason)
        toast(reason)
    end
end

local function applyReadyEvents()
    while bufferedIn[appliedSeq + 1] ~= nil do
        local event = bufferedIn[appliedSeq + 1]
        bufferedIn[appliedSeq + 1] = nil
        appliedSeq = appliedSeq + 1
        -- Check the actual negotiation too. A current relay can still
        -- send a legacy start if one participant lacks inputv. The ID is
        -- the reliable event number, even on same-seed restarts and joins.
        if event.k == "run_start" and (event.slot ~= 0 or type(event.p) ~= "table"
            or event.p.epoch ~= appliedSeq) then
            rejectUnscopedRun("Invalid run ID. Update the relay and all games, including test players.")
            return
        end
        local handler = eventHandlers[event.k]
        if handler ~= nil then
            SafeCall("netCore:event." .. tostring(event.k), handler, event.p, event.slot or 0)
        else
            dbgf("no handler for event kind %s", tostring(event.k))
        end
    end
    -- A GAP HERE STOPS THE WHOLE CHANNEL. Events are applied strictly in order, so
    -- one we never received holds back every later one indefinitely, and nothing
    -- about that is visible from the game: the unreliable state channel keeps
    -- flowing, so play continues perfectly while every world event is silently
    -- ignored (this is what made instant restart do nothing -- the vote came back
    -- and landed in this buffer). The server re-sends until we ack, so this
    -- resolves itself; say so anyway, because a gap that does NOT resolve is
    -- otherwise indistinguishable from nothing having been sent at all.
    if next(bufferedIn) ~= nil and DesyncLog ~= nil then
        if gapSinceMs == 0 then
            gapSinceMs = nowMs()
        elseif nowMs() - gapSinceMs >= 2000 and nowMs() >= gapNoticeMs then
            gapNoticeMs = nowMs() + 5000
            local held, lowest = 0, nil
            for seq in pairs(bufferedIn) do
                held = held + 1
                if lowest == nil or seq < lowest then lowest = seq end
            end
            DesyncLog.event(
                "inbound events STALLED %.1fs: waiting on event %d, %d later one(s) held back"
                .. " (every world event is on hold until it arrives)",
                (nowMs() - gapSinceMs) / 1000, appliedSeq + 1, held)
        end
    else
        gapSinceMs = 0
    end
    sendToServer({ t = "ack", seq = appliedSeq })
end

--- @param msg table
local function handleMessage(msg)
    lastRxMs = nowMs()
    local msgType = msg.t
    rxSeen[tostring(msgType)] = (rxSeen[tostring(msgType)] or 0) + 1
    -- What was still under way as this game left a room is not for the one it is in now. The numbers
    -- begin anew in each: a stray lobby would count as the latest for good, a stray event as theirs.
    -- (No room yet: the relay says both again.)
    if (msg.h or module.connectionId) ~= module.connectionId
        or (msgType == "event" or msgType == "lobby") and (msg.room or module.room) ~= module.room then
        return
    end
    if msgType == "event" then
        local seq = math.floor(tonumber(msg.seq) or 0)
        if seq <= appliedSeq then
            sendToServer({ t = "ack", seq = appliedSeq }) -- our previous ack was lost
        else
            bufferedIn[seq] = msg
            -- UDP can deliver a start before our slot and the late-join
            -- baseline. Wait for the join reply before applying any events.
            if module.phase ~= PHASE.CONNECTING then
                applyReadyEvents()
            end
        end
    elseif msgType == "state" then
        if stateHandler ~= nil and msg.slot ~= module.slot then
            SafeCall("netCore:stateHandler", stateHandler, msg.slot, msg.d)
        end
    elseif msgType == "world" then
        if msg.slot ~= module.slot then
            local kindHandler = type(msg.d) == "table" and worldKindHandlers[msg.d.k] or nil
            if kindHandler ~= nil then
                SafeCall("netCore:worldKindHandler", kindHandler, msg.slot, msg.d)
            elseif worldHandler ~= nil and msg.epoch == module.inputEpoch then
                SafeCall("netCore:worldHandler", worldHandler, msg.slot, msg.d)
            end
        end
    elseif msgType == "event_ack" then
        pendingOut[math.floor(tonumber(msg.cseq) or 0)] = nil
    elseif msgType == "joined" then
        if module.phase ~= PHASE.CONNECTING then
            return -- a duplicate hello reply cannot change a live session
        end
        -- The code goes into the command line of the test players and into a file. Letters and digits,
        -- or it is no answer of a relay.
        if type(msg.room) ~= "string" or #msg.room > 8 or not msg.room:match("^%w+$") then
            return
        end
        module.room = msg.room
        module.slot = math.floor(tonumber(msg.slot) or 0)
        pendingHello = nil
        module.serverVersion = type(msg.srv) == "string" and msg.srv or nil
        -- Catch old deployments before publishing a room code or launching local helpers. One that
        -- is newer is updated on its own, and says itself when it is too new for us (`old_game`).
        local number = module.versionNumber(module.serverVersion)
        if number == nil or number < module.versionNumber(module.OLDEST_RELAY) then
            rejectUnscopedRun(string.format("This server is too old (%s). It has to be updated to %s.",
                module.serverVersion or "no version", EXPECTED_SERVER_VERSION), "old_server")
            return
        end
        module.phase = PHASE.LOBBY
        module.serverIdRefused = 0
        if module.rejoining ~= nil then
            module.backFromRun = module.rejoining.inRun or nil
            module.rejoining = nil
            toast("Back in the room")
        end
        -- late-join baseline: when dropping into a game already in progress the
        -- server starts our reliable channel at `base` so we don't replay the
        -- whole run's event backlog. Adopt it (once, on the initial join) and
        -- drain anything that arrived ahead of this reply.
        local base = math.floor(tonumber(msg.base) or 0)
        if base > appliedSeq then
            appliedSeq = base
            for n in pairs(bufferedIn) do
                if n <= base then bufferedIn[n] = nil end
            end
        end
        if base > 0 or next(bufferedIn) ~= nil then
            applyReadyEvents()
            if not module.isActive() then return end
        end
        if module.isServer() then
            SafeCall("netCore:serverRoomOpened", function()
                local f = io.open(SERVER_ROOM_FILE, "w")
                if f ~= nil then
                    f:write(tostring(module.room), "\n")
                    f:close()
                end
                connectNote("simulation server: running room %s as slot %d",
                    tostring(module.room), module.slot)
                toast(string.format("SIMULATION SERVER -- room %s", tostring(module.room)))
            end)
        end
        -- WHICH SERVER ARE WE ACTUALLY TALKING TO? Half of this mod runs in a
        -- separate process, and hosting on a REMOTE server (the official one, or
        -- a friend's) means that half is whatever is deployed there — not what
        -- you just updated. Every server-side fix is then simply missing, and it
        -- surfaces as a client-side mystery. Say so plainly instead: a stale
        -- server is otherwise indistinguishable from a bug in the game. A newer one is not
        -- the player's business (dev132): the official server is updated on its own.
        module.serverForwardsLogs = msg.logs == true
        if number > module.versionNumber(EXPECTED_SERVER_VERSION) then
            connectNote("the server runs %s, this mod was tested with %s", module.serverVersion,
                EXPECTED_SERVER_VERSION)
        elseif number < module.versionNumber(EXPECTED_SERVER_VERSION) and not serverVersionWarned then
            serverVersionWarned = true
            local shown = module.serverVersion
            errorf("server is running %s, this mod was tested with %s",
                shown, EXPECTED_SERVER_VERSION)
            toast(string.format("Server is v%s, tested with v%s",
                shown, EXPECTED_SERVER_VERSION))
            if DesyncLog ~= nil then
                DesyncLog.event("SERVER VERSION MISMATCH: server %s vs expected %s",
                    shown, EXPECTED_SERVER_VERSION)
            end
        end
        -- testing on your own: now that the room code exists, put a second
        -- player in it (no-op unless the option is on; idempotent per room)
        -- explicit > 0: this is a COUNT now, and 0 is truthy in Lua
        if module.testPlayers() > 0 then
            module.launchTestPlayer()
        end
    elseif msgType == "lobby" then
        -- numbered since relay 1.0.35: one that was overtaken on the way tells what is no longer so
        local n = math.tointeger(tonumber(msg.n))
        if n ~= nil and module.lobbyN ~= nil and n < module.lobbyN then
            return
        end
        module.lobbyN = n
        module.lobbyPlayers = msg.players or {}
        module.lobbySim = type(msg.sim) == "table" and msg.sim or nil
        module.simHold = msg.hold == true
        module.awaitsHost = msg.awaits
        if msg.started ~= nil then
            module.roomStarted = msg.started and true or false
        end
        -- who comes into the run that is on at its next door. nil: nobody can
        module.roomJoins = type(msg.joins) == "table" and msg.joins or nil
        if msg.public ~= nil then -- authoritative: overrides the connect-time guess
            module.roomPublic = msg.public and true or false
        end
    elseif msgType == "pong" then
        local sentAt = tonumber(msg.at)
        if sentAt ~= nil then
            local rtt = math.floor(nowMs() - sentAt)
            -- Keep the previous value rather than believe a stalled measurement:
            -- reporting nothing new is far better than telling the server this
            -- link is a second slow when it is not.
            if pingStalled or rtt > STALL_MS then
                module.pingStale = true
            else
                module.pingMs = rtt
                module.pingSample = math.floor(sentAt)
                module.pingStale = false
            end
        end
    elseif msgType == "ended" then
        if module.ending ~= nil and msg.e == module.ending.e then
            module.ending.st = msg.st
        end
    elseif msgType == "gone" then
        -- the relay does not know this connection of ours (any more)
        if module.isActive() and msg.h == module.connectionId then
            rejoin("the server does not know this game any more")
        end
    elseif msgType == "error" and msg.err == "id_in_use" and module.phase == PHASE.CONNECTING
        and pendingHello ~= nil then
        -- Another game of this computer has our id and is in a room: two of them run from one pack
        -- folder, or from copies of it. This one takes another, for this launch. The connection is a new
        -- one with it: this answer can come twice, and we would take one id after the other, and be in
        -- the room under one that we do not use any more.
        connectNote("another running game has our id: taking a new one for this launch")
        cid = newId()
        pendingHello.h = newConnection()
        helloSentMs = nowMs()
        sendToServer(pendingHello)
    elseif msgType == "error" then
        pendingHello = nil
        module.lastErrorCode = tostring(msg.err) -- raw code, for the menu's flow logic
        module.lastError = tostring(msg.err)
        if msg.err == "mod_mismatch" then
            -- Say WHAT differs, not just THAT something does. Both signatures are
            -- structured per pack, so this is a real diff (see describeModMismatch);
            -- the full lines go to the log because the menu only shows one.
            local short, detail = "Mods don't match the room", nil
            pcall(function()
                short, detail = module.describeModMismatch(tostring(msg.modv))
            end)
            module.lastError = short
            errorf("MODS DON'T MATCH THE ROOM:")
            if detail ~= nil then
                for _, line in ipairs(detail) do
                    errorf("  %s", line)
                end
            end
            errorf("  (yours: %s + %s)", meta.version, loadOrderSignature())
        elseif msg.err == "no_such_room" then
            module.lastError = "No room with that code on this server"
        elseif msg.err == "room_full" then
            module.lastError = "That room is full"
        elseif msg.err == "no_started_game" then
            module.lastError = "No games in progress to join right now"
        elseif msg.err == "code_taken" then
            module.lastError = "That room code is already in use on this server"
        elseif msg.err == "sim_in_use" then
            module.serverIdRefused = module.serverIdRefused + 1
            module.lastError = "Another game runs this server's room; trying again"
        elseif msg.err == "sim_needs_own_room" then
            module.lastError = "A simulation server can only run a room of its own"
        elseif msg.err == "server_full" then
            module.lastError = "This server is full right now. Try again later."
        elseif msg.err == "too_many_here" then
            module.lastError = "Too many rooms or players from your network on this server"
        elseif msg.err == "slow_down" then
            module.lastError = "Too many wrong room codes. Wait a minute and try again."
        elseif msg.err == "old_game" then
            module.lastError = "This server needs a newer Modded Online. Update the mod."
        end
        if module.rejoining ~= nil then
            rejoinFailed(msg.err == "no_such_room" and "the server has no such room any more" or module.lastError)
            return
        end
        if module.phase == PHASE.CONNECTING then
            module.phase = PHASE.IDLE
        end
        errorf("server error: %s", module.lastError)
    else
        local handler = serverHandlers[tostring(msgType)]
        if handler ~= nil then
            SafeCall("netCore:" .. tostring(msgType), handler, msg)
        end
    end
end

-- -------------------------------------------------------------- tick

--- Runs every GUI frame (menus included): drains the receive queue, resends
--- unacknowledged events, heartbeats, and detects a dead server.
--- What has arrived from the wire, by message type, since the session began.
---
--- Exposed so the input stall can report it. A stall says "the other player's input
--- for this frame is missing"; only this says whether ANY packet is still arriving,
--- which is the difference between a transport that has stopped and a packet that is
--- arriving and being discarded.
--- @return table<string, integer>
function module.rxCounts()
    local out = {}
    for kind, count in pairs(rxSeen) do
        out[tostring(kind)] = count
    end
    return out
end

--- Is the reliable channel delivering anything at all?
---
--- This lives HERE, in the per-frame tick, and that placement is the entire point.
--- It was first written inside applyReadyEvents, which handleMessage only calls when
--- an event ARRIVES -- so a channel delivering nothing never reached the check meant
--- to notice that. The gap notice in applyReadyEvents has the same shape of blind
--- spot: it keys off a non-empty buffer, so it sees an event arriving out of order
--- and stays quiet when none arrive.
---
--- The message-type tally is the useful half. It says whether `event` messages reach
--- this client at all, which separates a server that is not relaying from a client
--- that is not dispatching -- one line instead of another whole session.
local function reportChannelSilence()
    if appliedSeq ~= lastAppliedSeen then
        lastAppliedSeen = appliedSeq
        lastAppliedMs = nowMs()
        return
    end
    if lastAppliedMs == 0 then
        lastAppliedMs = nowMs()
        return
    end
    -- 4s, not 10s: the last capture ended six seconds into a freeze, before the
    -- notice could fire. A diagnostic that needs more patience than the person
    -- watching the frozen screen is not a diagnostic.
    if not module.isInRun() or nowMs() - lastAppliedMs < 4000 then
        return
    end
    if nowMs() < silentNoticeMs or DesyncLog == nil or DesyncLog.event == nil then
        return
    end
    silentNoticeMs = nowMs() + 10000
    local types = {}
    for kind, count in pairs(rxSeen) do
        types[#types + 1] = string.format("%s=%d", tostring(kind), count)
    end
    table.sort(types)
    local held = 0
    for _ in pairs(bufferedIn) do
        held = held + 1
    end
    DesyncLog.event(
        "inbound events SILENT %.0fs: applied to %d, %d buffered, next cseq out %d."
        .. " Received: %s",
        (nowMs() - lastAppliedMs) / 1000, appliedSeq, held, nextCseq,
        #types > 0 and table.concat(types, " ") or "NOTHING AT ALL")
end

local function tick()
    pump()
    if module.phase == PHASE.IDLE or module.phase == PHASE.ERROR then
        if #rxQueue > 0 then
            rxQueue = {}
        end
        if module.isServer() and nowMs() >= serverRetryAtMs and module.serverScreenReady() then
            serverRetryAtMs = nowMs() + SERVER_RETRY_MS
            SafeCall("netCore:serverConnect", module.serveRoom)
        end
        return
    end
    if module.isCut("wait") then
        return
    elseif module.isCut("both") then
        rxQueue = {}
    end
    -- swap the queue first so that a udp callback can keep appending while we work
    local batch = rxQueue
    rxQueue = {}
    for _, raw in ipairs(batch) do
        local msg = NetJson.decode(raw)
        if type(msg) == "table" then
            SafeCall("netCore:handleMessage", handleMessage, msg)
            -- leave() clears the queue, but this batch was already detached.
            if module.phase == PHASE.IDLE or module.phase == PHASE.ERROR then
                return
            end
        end
    end

    local now = nowMs()
    reportChannelSilence()
    -- Gap since the previous tick. The frame loop runs every ~16 ms, so anything
    -- past STALL_MS means we were not running: a level load, an alt-tab, a hitch.
    if lastTickMs > 0 and now - lastTickMs > STALL_MS then
        pingStalled = true
    end
    lastTickMs = now
    if module.rejoining ~= nil and now - connectStartMs > REJOIN_TIMEOUT_MS then
        rejoinFailed("Connection to server lost")
        module.phase = PHASE.ERROR
        return
    elseif module.rejoining ~= nil and not module.rejoining.atMenu and module.atTheMenu() then
        module.leave() -- they have had enough of it
        return
    end
    if module.phase == PHASE.CONNECTING and pendingHello ~= nil then
        if module.rejoining == nil and now - connectStartMs > CONNECT_TIMEOUT_MS then
            pendingHello = nil
            module.lastError = "Could not reach the server"
            if own ~= nil then
                local why = SOCKET_FAULTS[own.fault]
                module.lastError = module.lastError .. (why ~= nil and ": " .. why or "")
                connectNote("nothing from %s in %d s, error of the socket: %s", own.to, CONNECT_TIMEOUT_MS // 1000,
                    tostring(own.fault or "none"))
            elseif route ~= nil and route.bridged then
                local short, detail = bridgeReport()
                module.lastError = "Could not reach the server: " .. short
                connectNote("could not reach the server: %s -- %s", short, detail)
                errorf("could not reach the server through the bridge: %s -- %s",
                    short, detail)
            end
            module.phase = PHASE.IDLE
        elseif now - helloSentMs >= HELLO_RETRY_MS then
            helloSentMs = now
            sendToServer(pendingHello)
            -- (its log only where we go through it now, and only what it says about this name: the last one's is still there when
            -- we host on this PC, and also where Windows does not let us delete it, because that one still runs)
            local said = route ~= nil and route.bridged and lastLineOf(BRIDGE_LOG) or ""
            local nobody = "no address for " .. serverEndpoint.host .. ": "
            if said:sub(1, #nobody) == nobody then
                pendingHello, module.phase = nil, PHASE.IDLE
                module.lastError = NOBODY_THERE:format(serverEndpoint.host)
                connectNote("the bridge: %s", said)
            end
        end
    end
    -- ASCENDING cseq, never pairs(): the server takes our reliable events in
    -- strict order and will not apply one that leaves a gap, so sending them in
    -- Lua's hash order routinely put the later one on the wire first and made the
    -- server wait (and us re-send) for no reason. Sorted, the common case needs
    -- no recovery at all -- and if the wire reorders them anyway, the server now
    -- declines to ack the gapped one so it is re-sent rather than lost.
    -- `next` first: in the steady state nothing is pending, and this used to
    -- allocate a table and run a sort every GUI frame -- i.e. at display rate -- to
    -- find that out. The ascending-cseq order inside is untouched; the server
    -- stalls if resends arrive in hash order.
    -- No notice about the reliable stream's depth here. This queue drains normally
    -- even when the channel is broken -- it only proves the SERVER acknowledged us,
    -- which it does. The half that stalls is inbound, and it is watched below.
    module.flushEvents(now)
    if now - lastPingMs >= HEARTBEAT_MS then
        lastPingMs = now
        -- report our latest measured round-trip so the server can size the
        -- run's lockstep input delay to the lobby's worst connection
        -- One distinct, usable pong per sample. A missed pong or a load
        -- spanning the measurement must never qualify a link as stable.
        -- `h` and `port`: if the relay does not know us any more, it can say so (`gone`). Not
        -- while we are still saying hello: this may be there first.
        -- `ln`: the lobby as we know it (0: none has come yet), so that one that was lost comes again.
        sendToServer({ t = "ping", at = now, ping = module.pingMs,
            sample = not pingStalled and not module.pingStale and module.pingSample or nil,
            h = module.isActive() and module.connectionId or nil, port = replyPort(), ln = module.lobbyN or 0,
            clk = modsClock() })
        module.pingSample = nil
        pingStalled = false -- fresh window for the next reply
    end
    local ending = module.ending
    if ending ~= nil and module.roomStarted ~= false and now - ending.sentMs >= ENDED_RETRY_MS
        and (ending.st == "wait"
            or ending.st == nil and (now - ending.sinceMs < ENDED_GIVE_UP_MS or module.answersEnds())) then
        ending.sentMs = now
        sendToServer(ending.msg)
    end
    -- A screen change is pending or a fade is in flight: the heavy, callback-free
    -- part is about to start, so warn the server now — afterwards we cannot.
    -- Throttled, and sent from here (a GUI-frame tick) so it goes out on the last
    -- frame that still runs rather than from inside the stall.
    if module.isInRun() and now - lastLoadingNoticeMs >= LOADING_NOTICE_MS then
        local pending = false
        pcall(function()
            local st = get_local_state()
            pending = st.loading ~= FADE.NONE or st.screen_next ~= st.screen
        end)
        if pending then
            lastLoadingNoticeMs = now
            module.sendLoadingNotice()
        end
    end
    if module.isActive() and now - lastRxMs > TIMEOUT_MS then
        rejoin(string.format("nothing from the server for %d s", TIMEOUT_MS // 1000))
    end
end

-- Global infrastructure callback: registered once for the whole game session,
-- never cleared on level transitions.
set_callback(function()
    if DesyncLog ~= nil then
        DesyncLog.frameMark("guiframe:netCore")
    end
    SafeCall("netCore:tick", tick)
    guiFrameSeenMs = nowMs()
    if DesyncLog ~= nil then
        DesyncLog.frameDone("guiframe:netCore")
    end
end, ON.GUIFRAME)

-- ...and again on PRE_UPDATE, because GUI frames are not guaranteed to keep coming.
--
-- Hosting a content mod puts its callbacks and ours in ONE Playlunky script, and the
-- mod tears its own hooks down on every floor. Something in that teardown takes our
-- GUIFRAME callbacks with it, and when it does, this tick stops -- so nothing drains
-- the receive queue. A capture shows exactly that: both machines frozen at the same
-- frame with every rx counter, `pong` included, unchanged for 54 seconds, on a host
-- whose server is on 127.0.0.1 where a packet cannot be lost. The `.. alive`
-- heartbeat (GUIFRAME) stops at the same instant the STALL lines (PRE_UPDATE) keep
-- printing, which is what named the difference.
--
-- Rather than depend on winning that fight, pump the network from both. PRE_UPDATE
-- survives, and `tick` is safe to call twice in a frame: the queue drain is
-- idempotent and every send inside it is already gated on elapsed time.
--
-- This does not repair the callback loss -- see the watchdog below, which says when
-- it happens -- it stops the loss from taking the connection down with it.
set_callback(function()
    -- Only when the GUI frame tick is NOT keeping up.
    --
    -- This exists because a hosted mod's teardown can take our GUIFRAME callback
    -- away, and then nothing drains the receive queue. That is worth guarding, but
    -- it does not mean doing the work twice on every frame of a healthy session --
    -- and a healthy session is nearly all of them.
    if nowMs() - guiFrameSeenMs < 100 then
        return
    end
    SafeCall("netCore:tick", tick)
end, ON.PRE_UPDATE)

--- Report when THIS module's GUI callback stops running.
---
--- The first version of this said "GUI FRAMES STOPPED", which the next capture
--- disproved: inputSync's own GUIFRAME callback kept firing its heartbeat throughout,
--- so GUI frames were arriving fine. What had been destroyed was a SUBSET of our
--- callbacks -- this one, the lockstep gate and the floor digest -- by a hosted mod's
--- bare `clear_callback()`. See src/callbacks.lua, which now refuses those and
--- revives anything that slips past. This stays as the report that it happened.
set_callback(function()
    if guiFrameSeenMs == 0 then
        guiFrameSeenMs = nowMs()
        return
    end
    local gap = nowMs() - guiFrameSeenMs
    if gap < 2000 or nowMs() < guiFrameNoticeMs then
        return
    end
    guiFrameNoticeMs = nowMs() + 5000
    if DesyncLog ~= nil and DesyncLog.event ~= nil then
        DesyncLog.event(
            "netCore's GUI callback has not run for %.0fs while the sim is still"
            .. " running -- a hosted mod's teardown cleared it. Callbacks revives it"
            .. " within %ds and the network is pumped from PRE_UPDATE meanwhile.",
            gap / 1000, 5)
    end
end, ON.PRE_UPDATE)

module.loadConfig()
-- the paths everything above depends on, said once at load
pcall(function()
    local here = io.open(CONFIG_PATH, "r")
    local state = here ~= nil and "present" or "not there yet"
    if here ~= nil then
        here:close()
    end
    connectNote("Modded Online %s | pack folder %s | settings %s (%s) | first-run popups %s",
        tostring(meta and meta.version), PackRootPath(), CONFIG_PATH, state,
        module.config.firstRunDone == true and "answered" or "still to come")
end)

Network = module
return module
