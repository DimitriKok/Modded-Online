--- Modded Online — lockstep input synchronization.
---
--- Every machine runs the SAME local co-op simulation (all players exist as
--- real co-op players) and only controller inputs travel over the network.
--- Each simulated frame is gated: it only runs once every player's input for
--- that frame has arrived, and every machine feeds identical inputs into the
--- identical simulation.
---
--- Frames are keyed per level: when a level starts, the gate engages with a
--- new sequence number and counts offsets from zero. This self-rebases every
--- level, so nothing about engine clocks, pauses, loading hitches or how
--- long each player lingers on the transition screen can skew the mapping.
--- Transition screens run free (press Z whenever you like); the next level
--- waits for everyone at offset zero.

local module = {}

-- Frames of local input delay = the latency budget before the lockstep gate
-- has to stall (and stall = the whole sim runs in slow motion for EVERYONE).
-- This is negotiated per run: the server sizes it to the lobby's worst ping
-- and hands every client the SAME value in the run_start payload, because the
-- delay is baked into the recorded input stream (which future frame each press
-- lands on, and how many neutral frames prefill every level) — it MUST match
-- on all machines or the worlds diverge. Falls back to DEFAULT when the server
-- sends nothing (older server / local play). Clamped so a bad ping reading
-- can't produce an absurd value.
local DEFAULT_INPUT_DELAY = 5   -- ~83 ms budget, fine for LAN / low ping
local MIN_INPUT_DELAY = 3
local MAX_INPUT_DELAY = 20      -- ~333 ms; beyond this the game is unplayable anyway
local INPUT_DELAY = DEFAULT_INPUT_DELAY
-- how many recent frames each input packet carries. Must comfortably exceed
-- how far ahead any machine can get (bounded by ~2*INPUT_DELAY under lockstep),
-- or a lost frame can slide out of every resend window before it's recovered —
-- a permanent stall. Also the window the disconnect handler relies on to
-- back-fill a departed player's inputs, so it scales WITH the delay.
local REDUNDANCY = INPUT_DELAY * 2 + 4
local CHECK_EVERY = 120    -- desync checksum cadence (frames within a level)
module.CHECK_EVERY = CHECK_EVERY -- the frames the simulation server judges (and rollback keeps)
-- inputs are held neutral for the first second of every transition screen:
-- it prevents racing to the next level before everyone's simulation has
-- engaged, and gives both players a beat to see the tally. These are
-- SIMULATION frames (always 60/s) — display framerate does not affect it
local TRANSITION_HOLD = 60
-- cutscene pause flag: engine keeps running, timers pause; skip prompts live
local PAUSE_CUTSCENE = 4
-- minimum real time between redundant input resends. Resends used to fire
-- once per RENDERED frame, which at uncapped framerates meant hundreds of
-- throwaway UDP sockets per second — a crash risk, not a sync improvement
local RESEND_INTERVAL_MS = 40
-- pause flags that stop the engine (menu=1, loading=2, unknown=8/16, ankh=32).
-- cutscene (4) keeps the engine running, so it stays gated and synced.
local ENGINE_PAUSE_MASK = 1 | 2 | 8 | 16 | 32

-- ------------------------------------------------- a transition's menu input
--
-- Mama Tunnel's dialogue on a TRANSITION -- and hdmod's shortcut donations, which
-- ride on it -- is driven by the engine's MENU input, `game_props.input_menu`,
-- which the engine reads from this machine's own devices. The gate feeds the player
-- slots and never touched it. So her dialogue advanced on the machine whose player
-- pressed, and only there: hdmod's donation takes the bombs from player 1 first, so
-- one machine took the host's bombs and the other never did -- a bomb count that
-- never agreed again -- and the party stood frozen in her dialogue on one machine
-- while it walked on the other (the POSITION DESYNC on that transition).
--
-- So on a transition the menu input travels with the gameplay input: recorded into
-- the same per-frame value, above the INPUTS bits (buttons_gameplay is 16 bits, so
-- nothing there ever reaches bit 16), and on every simulated transition frame the
-- engine and hdmod read the PARTY's menu input -- everyone's presses together --
-- instead of this machine's. It is written in our PRE_UPDATE, which runs before
-- hdmod's (registration order; see the late input guard) and before the engine's
-- update consumes it. The device's own value goes back at POST_UPDATE: the journal
-- and the pause menu read it after the update (hdmod's own journal lock writes the
-- leader's buttons at POST_UPDATE for exactly that reason), so they keep answering
-- this player's own presses.
local MENU_SHIFT = 16
-- SELECT | BACK | LEFT | RIGHT | UP | DOWN: what her dialogue answers to. JOURNAL
-- is left out -- opening a journal is this player's own business -- and so are
-- DELETE and RANDOM, which only the seed and character screens read.
local MENU_SYNC_MASK = 1 | 2 | 32 | 64 | 128 | 256
-- In a record's menu field: the recorder's pause menu was open. hdmod handles a
-- donation press only while `pause_ui.visibility == 0`, read on each machine, so a
-- press reaching a machine whose pause menu is up would run vanilla's dialogue
-- there and hdmod's everywhere else. A frame carrying this gets no menu input on
-- ANY machine.
local MENU_UI_OPEN = 1 << 9
local GAMEPLAY_MASK = 0xFFFF
local menuAgreedPrev = 0       -- the agreed menu input of the last simulated transition frame
local menuLatch = 0            -- presses since the last frame we recorded (a tap during a stall)
local menuDevicePrev = 0       -- the device's menu input last frame, for the latch's edges
local menuRestorePending = false
local menuRestoreNow = 0       -- the device's synced bits, put back at POST_UPDATE
local menuRestorePrev = 0
-- A build that refuses either write switches this off for the session rather than
-- override half of the pair (see writeMenuFields).
local menuSyncBroken = false

-- was a CONTENT MOD freezing the game for its own UI last frame? Only used to
-- log the transition, so a desync around such a menu can be lined up between two
-- machines (see DesyncLog).
local modUiPauseWas = false

-- --------------------------------------------------- shared mod-UI menu cursor
-- A content mod that freezes the game for its OWN menu reads
-- player_slots[1].buttons directly, and the simulation is stopped while it is
-- up — so the lockstep gate never runs and each machine's menu would be driven
-- by its own pad. For the Darkside / Pit of 100 Trials level-up screen that is
-- not survivable: the mod keeps ONE stat block and applies every pick to
-- players[1] (rpg.lua:344-349), so two different picks cannot both exist. A real
-- capture had one machine's player 1 on 3 health and the other's on 2, and the
-- LUCK pick is worse — it widens a generation-time PRNG range (main.lua:717,
-- ON.POST_ROOM_GENERATION), which eventually spawns a different world. So while
-- such a menu is up, nobody's pad drives their own menu directly: every
-- machine's button EDGES are published on the server's ordered reliable channel
-- and replayed, in that one global order, into slot 1 on EVERY machine. Both
-- cursors land on the same item and confirm the same upgrade. Latency does not
-- affect correctness here — nothing is simulating, so only the ORDER of the
-- applied edges matters, and the channel makes that order identical.
-- MENU (64) and JOURNAL (128) are deliberately excluded: those open engine
-- screens, and replaying one onto a peer would change screens behind their back.
local MENU_EDGE_MASK = 1 | 2 | 4 | 8 | 16 | 32 | 256 | 512 | 1024 | 2048
-- The injection goes in from PRE_UPDATE like every other input write here: the
-- engine refills `buttons` from the device just BEFORE that callback and does
-- not touch it again for the rest of the frame, so a value written there is
-- what the mod's render callbacks read (v0.41.0 drove this very menu that way).
-- PRE_UPDATE keeps firing while the mod holds the pause — that is how the flag-1
-- clear above survives an alt-tab.
local MENU_PRESS_FRAMES = 8 -- hold a replayed press this many update frames...
local MENU_GAP_FRAMES = 6   -- ...then force a release, so the mod's own
                            -- press/release latch registers exactly one edge
-- Arming has to be counted in RENDER frames: the mod ignores input for its first
-- 60 of those (rpg.lua:241 decrements the cooldown once per render) and render
-- rate differs per machine, so an edge landing inside that window would be eaten
-- on one machine and taken on the other. Every machine QUEUES every edge and
-- only starts draining once ITS OWN count is past the cooldown — same clock as
-- the mod's countdown, so the margin over 60 holds at any framerate. Nothing is
-- lost, a slower machine just applies the same edge a moment later, and because
-- this is a purely local gate there is nothing to wait on a peer for. (v0.44.0
-- announced arming to the party and held every edge until all players had
-- announced; if any part of that handshake failed the queue stayed empty
-- forever, which meant we sat writing a neutral pad into a menu nobody could
-- then interact with. A gate that can deadlock is not worth its precision.)
-- As many updates have to be over too, for a mod that counts those. A machine that
-- draws 144 pictures in a second has only 37 of them in that time.
local MENU_ARM_FRAMES = 90
-- ...with a backstop for a game that draws nothing at all: this long since the last
-- picture. (Until dev135 it was this long since the menu opened. A game that had stood
-- still meanwhile, or drew slowly, took a press that its mod still did without.)
local MENU_ARM_MS = 2500
-- A menu that never closes is the hard freeze this whole path exists to prevent,
-- so it always loses to one that is merely wrong. Two escape hatches, both
-- ending in the same place: stop driving, hand the pad straight back, and let
-- the menu behave as it did before the shared cursor existed (each player
-- picking their own, and diverging — wrong, but playable and visible in the
-- log). The first fires when we have published presses and NONE of them ever
-- came back to be applied, which is the loop being broken rather than the
-- player thinking. A line can be gone for some seconds, and then they still come back.
-- The second is for a pad that we cannot read at all, and for a menu that does nothing
-- with what we write: somebody presses again and again, holds a button down, or presses
-- one that is not passed on. That menu alone is given back, and all of them from the
-- second one on. Until dev135 it was all of them at once, the first came after 4 s, and
-- the second went by the time alone. So whoever looked at a level-up screen for 20 s
-- picked on their own from then on, for the whole session.
local MENU_DEAD_MS = 20000
local MENU_STUCK_MS = 20000
module.MENU_IN_VAIN = 100      -- presses of ours in one menu that is still open after that time...
module.MENU_HELD_MS = 3000     -- ...or a button held for this long then
-- the mod re-raises its pause from a RENDER callback, so an update frame can
-- land in between and briefly see it clear; require a real run of clear frames
-- before tearing the shared cursor down, or a flicker would wipe the queue.
-- They are frames of the world. Counted in updates, two menus that follow each other
-- closely would be one on this game and two on another that had to wait in between.
local MENU_OFF_FRAMES = 8
local menuSyncOn = false
local menuSyncAbandoned = false
local menuOpenedMs = 0     -- (by menuNow, as every time in here)
local menuFrames = 0       -- render frames since this menu opened (arming)
module.menuUpdates = 0     -- and updates
module.menuDrawnMs = 0     -- when the last picture was drawn
module.menuMs, module.menuClockMs = 0, 0
local menuEdgesApplied = 0 -- replayed edges, logged so two logs can be compared
local menuEdgesSent = 0    -- edges WE published, logged next to the above
local menuFirstSentMs = 0  -- when the first of them went out (dead-loop timer)
local menuPadChanges = 0   -- times the pad read changed (proves reads are live)
local menuPrevRaw = 0      -- local pad last frame, for edge detection
local menuQueue = {}       -- agreed edges awaiting replay, in server order
local menuPress = 0        -- the edge currently being held down
local menuHold = 0         -- frames left holding it
local menuGap = 0          -- frames left in the forced release after it
local menuLastWrite = nil  -- what we wrote into slot 1 last frame

local active = false       -- session running (from run start until leave)
local engaged = false      -- gate currently engaged (inside a gated screen)
local engagedScreen = nil  -- which screen the current sequence belongs to
local seq = 0              -- level sequence number, increments per engagement
local offset = 0           -- next frame offset to simulate within this level
local coopSlots = {}       -- coopIndex -> network slot
local myCoopIndex = 1
-- This machine runs the world but has no spelunker in it: a simulation server
-- (Network.isServer, see SERVER_MODE.md). It records and sends no input, and every
-- frame waits only on the players' inputs, so nobody ever waits on it. Its camera
-- and its frame-1 sentinel test use co-op player 1, as a stand-in.
local observer = false
-- What the simulation server and its players keep about each other (dev88). One
-- table, constants included: this chunk is close to Lua's limit of 200 locals.
--
-- Room EVVR (dev87): the server's game ran at 55-58 fps with Spelunky 2.5 against the
-- players' 60, so it fell further behind on every floor -- nothing waits on it -- and
-- once the players were two screens ahead the input history it was still simulating
-- from had been pruned (see onRemoteInputs). It waited on those frames for good, still
-- the run's world host, so nothing checked the players' floors for the rest of the run.
-- Now the server says where it is (a beacon), the players wait for it at the door and
-- when it is far behind, it asks the relay for any frame it is missing, and it steps out
-- of a run (EventSync.serverStepOut) when it cannot keep it.
local serverLink = {
    -- the server, about itself
    fillAskedMs = {},  -- netSlot -> when we last asked the relay for that slot's frames
    beaconMs = 0,      -- when we last said where our simulation is
    digests = {},      -- seq -> netSlot -> a player's floor fingerprint (entities)
    chk = {},          -- "seq:offset" -> netSlot -> a player's position checksum
    chkStreak = 0,     -- samples in a row where every player agreed and we did not
    -- a player, about the server
    server = {},       -- its last beacon: s, f, rxMs, movedMs
    waitMs = nil,      -- since when we have been holding for it (nil: we are not)
    gaveUpSeq = nil,   -- a screen on which we stopped waiting for it
    -- the server says where it is every BEACON_FRAMES simulated frames, and at least
    -- every BEACON_IDLE_MS while it is not moving (so it still reads as alive)
    BEACON_FRAMES = 6,
    BEACON_IDLE_MS = 500,
    FRESH_MS = 1500,   -- a beacon older than this: silent (loading, or gone): nobody waits
    MOVING_MS = 2500,  -- no progress for this long: stuck, and nobody waits on it either
    LAG_HOLD = 180,    -- the players hold once it is this many frames behind (3 s)...
    LAG_RESUME = 150,  -- ...and play on once it is back within this
    WAIT_MAX_MS = 8000, -- and never hold one screen for it longer than this
    FILL_AFTER_MS = 200, -- the server asks the relay for a frame missing this long...
    FILL_RETRY_MS = 300, -- ...and again this often while it stays missing
    STUCK_MS = 20000,  -- stalled this long, the server steps out of the run
    MINORITY_STREAK = 3, -- position samples in a row where the server alone differs
}
local goneSlots = {}       -- network slot -> true (left mid-run; feed neutral input)
-- Phase 3 (src/rollback.lua): guesses at peers' inputs that are not here yet, for
-- this screen: netSlot -> offset -> packed input. A guess goes when the real input
-- for its frame arrives (onRemoteInputs), and with the screen.
local predictBuf = {}
-- Checksums of frames simulated after a guess, held until every guess before them is
-- confirmed (or replayed): "seq:offset" -> { s, f, hash, players }. A checksum of a
-- guessed world is not one to show anybody.
local deferredChecks = {}
-- Phase 2: our own spelunkers' exact state at the frames the server judges (offset
-- -> record, this screen), to say what a correction from it changes.
local myCore = {}
-- Slots whose spelunker WE made invisible/weightless/non-colliding, and HUD rows
-- WE blanked. Both are undo lists: a departure used to be a one-way door, because
-- every hide path bails on `next(goneSlots) == nil`, so the moment a slot stopped
-- being gone nothing ran to put it back. The entity flags outlived the departure
-- and the returning player was invisible, fell through the floor and could not be
-- seen by anyone -- the reported "they get glitched out on rejoin". Only ever
-- clear a flag we set ourselves: another mod (or an item) may legitimately want a
-- player invisible or weightless, and blanket-clearing would fight it.
local hiddenSlots = {}     -- network slot -> true (we applied the hide flags)
local hudBlanked = {}      -- coop index -> true (we blanked this HUD row)
local droppedKit = {}      -- netSlot -> true (their bombs/ropes/powerups already dropped, once), or the uid of the bag if that was on this screen
local inputBuf = {}        -- netSlot -> { [seq] = { [offset] = INPUTS } }
local remoteLastSeq = {}   -- netSlot -> seq carried by their latest input packet
local remoteLastRxMs = {}  -- netSlot -> when that packet arrived (get_ms)
-- netSlot -> when their latest packet said their sim was HELD (a load, a fade, or
-- a content mod's own pause such as hdmod's story journal) rather than running.
-- A held machine cannot advance its sequence, so the seq it carries is not
-- evidence of a divergent timeline; stallDesyncRole skips it. See sendRecentInputs.
local remoteHeldMs = {}
local HELD_GRACE_MS = 3000
-- This machine's sim is held by the engine or a mod, not by the lockstep gate.
-- Set every PRE_UPDATE by the gate and put on the wire with our inputs.
local localHeld = false
-- The opposite case: THIS frame is one the gate itself held (it returned true from
-- PRE_UPDATE, so the engine does not tick). Set on every PRE_UPDATE, held or not;
-- read by module.heldFrame.
local heldNow = false
local myRecorded = -1      -- highest offset recorded locally in current seq
local playersSpawned = false
local stallStartMs = nil
local stallReportedMs = nil    -- rate limit for the stall line (see reportStall)
local sendNoticeMs = 0         -- rate limit for the send-while-stalled line
local sendSilentNoticeMs = 0
local STALL_REPORT_MS = 3000
-- a session reset/rebase is always followed by a warp: hold the simulation
-- until that warp's load boundary actually arrives, so the gate can't
-- re-engage on the abandoned screen for a machine-dependent extra sequence
local awaitLoadBoundary = false
-- mod-menu input suppression (e.g. noita-perks' book zeroes buttons_gameplay
-- while open, locally): the late guard folds a mod's changes to OUR slot
-- into the shared stream and reverts its changes to other slots. Injections
-- carry an unused sentinel bit so a mod overwrite is detectable even when it
-- writes the same value the stream already carries (a plain value compare
-- oscillates once the synced stream itself becomes the suppressed value).
-- buttons_gameplay is a 16-bit field (INPUTS uses bits 0-11): the sentinel
-- must be bit 15 — a wider bit gets truncated on write, which made the
-- guard treat every frame as mod-suppressed and froze all input. A runtime
-- self-test verifies the bit survives; if not, the guard degrades to value
-- comparison instead of ever risking that freeze again.
local SENTINEL = 1 << 15
local sentinelSupported = false
local lateGuardRegistered = false
local lastInjected = nil   -- coopIndex -> value written at the last injection
local myModValue = nil     -- mod-modified value of our slot, recorded instead of the device
local checksums = {}       -- "seq:offset" -> { mine = h?, theirs = h? }
local desyncReported = false
-- how many checksum comparisons in a row must disagree before we alarm. A SINGLE
-- transient mismatch is expected and harmless when a player leaves or ends their
-- adventure (their party dies locally for an instant before the departure /
-- run-end resolves) — only a PERSISTENT mismatch means a mod is misbehaving.
local DESYNC_STREAK_ALARM = 3
local desyncStreak = 0
local mismatchLines = 0 -- CHECKSUM MISMATCH lines this floor (see MISMATCH_LINES)
local mismatchTotal = 0 -- every disagreement so far, never reset (module.mismatchCount)
-- Per-FLOOR world verification. The lockstep sim keeps players in sync, but the
-- WORLD is generated locally on every machine from the shared seed — and a content
-- mod that draws a machine-dependent number of PRNG values during generation (or a
-- seed that arrived late on a laggy link) makes a floor generate differently while
-- the players still line up, so the position checksum never notices. Each floor we
-- fingerprint the generated world (the evolved adventure seed + an order-independent
-- hash of the gen-placed floor/enemy/item entities), keyed by the lockstep sequence,
-- and the world host's fingerprint is authoritative: a non-host whose floor differs
-- asks to be resynced onto the host's floor (see EventSync.requestFloorRegen).
local myFloorDigest = nil        -- { seq, seed, ent } for the floor we're on
local hostFloorDigests = {}      -- seq -> { seed, ent } from the world host
local floorMismatchSeq = nil     -- seq we've already logged (once per floor)
local runMismatchSeq = nil       -- ...and the same for the hosted mods' run state
local floorDesyncUntil = 0       -- show the small "resyncing world" notice until (get_ms)
-- Whether the hosted mods were in the same state on every machine, judged once a
-- run, on the first floor this machine and the world host both reported
-- (judgeModState); and whether it has been said here, also once a run.
local modStateJudged = false
local modStateWarned = false

-- -------------------------------------------------------------- session

--- Called at run start with the slot->name table from the server.
--- Coop player indices are assigned by ascending network slot on every
--- machine identically: lowest slot is co-op player 1, and so on. Whoever came into the run
--- at a door has the next free one (dev131), and `order` says so to who comes after them.
--- @param slots table<string, string>
--- @param delay integer? # server-negotiated input delay (frames); identical on every client
--- @param order integer[]? # the slots by co-op index, where that is not the order of the slots
function module.beginSession(slots, delay, order)
    -- Adopt the run's agreed input delay. Everyone gets the same number from
    -- the server, so this stays deterministic; clamp defends against a junk
    -- value. Redundancy scales with it so lost frames and departed-player
    -- back-fill always stay inside the resend window.
    if type(delay) == "number" and delay >= MIN_INPUT_DELAY then
        INPUT_DELAY = math.min(MAX_INPUT_DELAY, math.floor(delay))
    else
        INPUT_DELAY = DEFAULT_INPUT_DELAY
    end
    -- Keep the old minimum resend window, plus room for a peer six
    -- predicted frames ahead of the normal lockstep bound.
    REDUNDANCY = math.max(12, INPUT_DELAY * 2 + 4) + 6
    coopSlots = {}
    inputBuf = {}
    local netSlots = {}
    for slotStr in pairs(slots) do
        netSlots[#netSlots + 1] = math.floor(tonumber(slotStr) or 0)
    end
    table.sort(netSlots)
    if type(order) == "table" and #order == #netSlots then
        local known = {}
        for _, netSlot in ipairs(order) do
            known[netSlot] = true
        end
        local all = true
        for _, netSlot in ipairs(netSlots) do
            all = all and known[netSlot] == true
        end
        netSlots = all and order or netSlots
    end
    local inRoster = false
    for coopIndex, netSlot in ipairs(netSlots) do
        coopSlots[coopIndex] = netSlot
        if netSlot == Network.slot then
            myCoopIndex = coopIndex
            inRoster = true
        end
        inputBuf[netSlot] = {}
    end
    -- Only a simulation server watches. A PLAYER missing from the roster is a
    -- botched join, and the gate holds it (see the record step in preUpdate).
    observer = not inRoster and Network.isServer ~= nil and Network.isServer()
    if observer then
        myCoopIndex = 1
    end
    stallStartMs, stallReportedMs = nil, nil
    serverLink.fillAskedMs = {}
    serverLink.beaconMs = 0
    serverLink.digests = {}
    serverLink.chk = {}
    serverLink.chkStreak = 0
    serverLink.server = {}
    serverLink.waitMs = nil
    serverLink.gaveUpSeq = nil
    serverLink.modDiffers = {}
    serverLink.fixSeen = {}
    serverLink.fixes = 0
    serverLink.guessBlocked = false
    predictBuf, deferredChecks, myCore = {}, {}, {}
    module.supply = { samples = {}, made = {}, judged = 0 } -- of this screen alone
    module.gold = { samples = {}, made = {}, judged = 0 }
    module.place = { samples = {}, made = {}, times = 0, last = 0, said = {} }
    module.cover, module.lateSaid = nil, nil
    serverLink.awaitSlot = nil
    goneSlots = {}
    module.again = -1 -- nothing was loaded again yet (loadsAgain)
    hiddenSlots = {}
    hudBlanked = {}
    droppedKit = {}
    remoteLastSeq = {}
    remoteLastRxMs = {}
    remoteHeldMs = {}
    localHeld = false
    menuAgreedPrev = 0
    menuLatch = 0
    menuDevicePrev = 0
    menuRestorePending = false
    checksums = {}
    desyncReported = false
    desyncStreak = 0
    mismatchLines = 0
    menuSyncOn = false
    menuSyncAbandoned = false
    module.menuEarly, module.menuHere, module.menusLeft = {}, nil, 0
    menuQueue = {}
    menuPress, menuHold, menuGap = 0, 0, 0
    menuPrevRaw = 0
    menuLastWrite = nil
    lastInjected = nil
    myModValue = nil
    myFloorDigest = nil
    hostFloorDigests = {}
    floorMismatchSeq = nil
    runMismatchSeq = nil
    module.modSizeMismatchSeq = nil
    floorDesyncUntil = 0
    modStateJudged = false
    modStateWarned = false
    engaged = false
    seq = 0
    offset = 0
    myRecorded = -1
    playersSpawned = false
    awaitLoadBoundary = true -- run_start's warp is coming; don't engage before it
    active = true
    local ahead = module.menuAhead
    module.menuAhead = {}
    for _, payload in ipairs(ahead) do
        if payload.e == Network.inputEpoch then
            module.onMenuEvent(payload)
        end
    end
    -- the engine forces the CAMERA layer to the leader player's layer (that's
    -- co-op player 1 = the host, on every machine!) whenever someone uses a
    -- back-layer door — which is why nobody could travel alone: their own
    -- screen kept showing the host's layer. Take camera-layer control for the
    -- session; cameraTick follows OUR OWN spelunker's layer instead.
    pcall(set_camera_layer_control_enabled, false)
    -- nil for a simulation server: it has no spelunker of its own to act for
    Network.myCoopIndex = not observer and myCoopIndex or nil
    Network.coopSlots = coopSlots
    if DesyncLog ~= nil then
        SafeCall("inputSync:desyncLogInit", DesyncLog.init)
    end
    if observer then
        dbgf("lockstep session: %d players, I am the simulation server, input delay %d frames",
            #netSlots, INPUT_DELAY)
    else
        dbgf("lockstep session: %d players, I am co-op player %d, input delay %d frames",
            #netSlots, myCoopIndex, INPUT_DELAY)
    end
end

--- Is this machine running the world without a spelunker of its own (a
--- simulation server)? It sends no input and nobody waits on it.
--- @return boolean
function module.isObserver()
    return active and observer
end

--- Is this network slot one of the run's players (rather than a simulation server)?
--- @param netSlot any
--- @return boolean
local function inRoster(netSlot)
    for _, s in pairs(coopSlots) do
        if s == netSlot then
            return true
        end
    end
    return false
end
module.inRoster = inRoster

--- The run's world host when it is a simulation server (it has no spelunker, so it is
--- not in the roster), else nil. Asked by a player.
--- @return integer?
local function serverSlot()
    if observer or not active then
        return nil
    end
    local host = Network.hostSlot ~= nil and Network.hostSlot() or nil
    if host == nil or host == 0 or inRoster(host) then
        return nil
    end
    return host
end

--- Whose word this game goes by where the games differ, asked by a player: the slot of the
--- simulation server's game while it is the world host; 0 for the relay, which goes by the
--- players' games themselves (server/referee.py) in a run it decides (`refv` 2); else nil.
--- @return integer?
function module.judgeSlot()
    local server = serverSlot()
    if server == nil and not observer and active and (Network.refLevel or 0) >= 2 then
        return 0
    end
    return server
end

--- That one, in a line of the log.
--- @param slot integer?
--- @return string
function module.judgeName(slot)
    return slot == 0 and "the relay" or "the server"
end

--- Do the players' games put each other right in this run? The relay says which of them has
--- it right (server/referee.py, `refv` 3), and that one gives what the simulation server's
--- game gives where there is one. Never while there is one: two games would answer for the
--- same thing.
--- @return boolean
function module.refereed()
    return (Network.refLevel or 0) >= 3 and module.judgeSlot() == 0
end

--- ...and is this another player's game that is still in the run?
--- @param slot any
--- @return boolean
function module.mate(slot)
    return module.refereed() and slot ~= Network.slot and inRoster(slot) and goneSlots[slot] == nil
end

--- A player: is the simulation server alive and moving, i.e. worth waiting for? A
--- server that has gone quiet (a long load, a crash) or stopped advancing (stuck)
--- is not: waiting on it could only freeze the party.
--- @param freshMs integer?
--- @param movingMs integer?
--- @return boolean
function module.serverWaitable(freshMs, movingMs)
    if serverSlot() == nil then
        return false
    end
    local sv = serverLink.server
    if sv.rxMs == nil then
        return false
    end
    local now = get_ms()
    return now - sv.rxMs <= (freshMs or serverLink.FRESH_MS)
        and now - (sv.movedMs or 0) <= (movingMs or serverLink.MOVING_MS)
end

--- A player: how many frames the simulation server is behind us on this screen, or
--- nil when there is nothing to wait for (no server, not worth waiting on, or on
--- another screen -- the door, EventSync's transition barrier, settles that).
--- @return integer?
function module.serverLag()
    if not module.serverWaitable() then
        return nil
    end
    local sv = serverLink.server
    if sv.s ~= seq then
        return nil
    end
    return offset - sv.f
end

--- A player: holding the world for the simulation server right now (for menuUI).
--- @return boolean
function module.isWaitingForServer()
    return active and serverLink.waitMs ~= nil and get_ms() - serverLink.waitMs > 400
end

function module.endSession()
    if active and DesyncLog ~= nil then
        SafeCall("inputSync:desyncLogClose", DesyncLog.close)
    end
    active = false
    observer = false
    engaged = false
    awaitLoadBoundary = false
    menuSyncOn = false
    menuQueue = {}
    menuPress, menuHold, menuGap = 0, 0, 0
    menuLastWrite = nil
    coopSlots = {}
    inputBuf = {}
    goneSlots = {}
    hiddenSlots = {}
    hudBlanked = {}
    pcall(set_camera_layer_control_enabled, true) -- back to vanilla camera rules
    -- Restore a clean SINGLE-player roster. The run inflates player_count to the
    -- co-op size (see engage); if that leaks past the run, the next character
    -- select still thinks it's a multi-player game and renders a phantom, empty
    -- player preview — the leftover-world "book" on CHOOSE ADVENTURER. run_start
    -- re-applies the real co-op roster via enforceRoster, so this only affects
    -- the solo lobby / menu / character select in between.
    pcall(function()
        local items = get_local_state().items
        items.player_count = 1
        for i = 1, 4 do
            local sel = items.player_select[i]
            if sel ~= nil then
                sel.activated = (i == 1)
            end
        end
    end)
end

--- True once the first level's gate has engaged (the run properly began).
--- @return boolean
function module.hasStarted()
    return active and seq > 0
end

--- Live traffic, relay repairs and the reliable departure tail all settle
--- guesses the same way. Only live traffic is evidence of peer progress.
function module.acceptInputs(netSlot, s, base, frames)
    local perSlot = inputBuf[netSlot]
    perSlot[s] = perSlot[s] or {}
    local buf = perSlot[s]
    local guesses = s == seq and predictBuf[netSlot] or nil
    local filled, wrongAt = 0, nil
    for k, buttons in ipairs(frames) do
        local f = base + k - 1
        if buf[f] == nil then
            buf[f] = math.floor(tonumber(buttons) or 0)
            filled = filled + 1
        end
        if guesses and guesses[f] ~= nil then
            if guesses[f] ~= buf[f] and wrongAt == nil then
                wrongAt = f
            end
            guesses[f] = nil
        end
    end
    if wrongAt ~= nil then
        module.guessWasWrong(wrongAt)
    end
    return filled
end

--- A player left mid-run (quit, or timed out after a lag spike — far more
--- likely on a flaky high-ping connection). Making every surviving machine
--- feed the SAME inputs for this slot is the whole game here: UDP loss is
--- independent per client, so at the moment of departure each machine has
--- received a different amount of the leaver's input. If each simply zeroed
--- the frames it happens to be missing, the machines would feed different
--- inputs for the same frames and the worlds would diverge.
---
--- The server relays every input datagram, so its furthest one from the
--- leaver is an upper bound on what any client received. It hands us that tail
--- (`lastInput`) here. We back-fill it — recovering any frames we personally
--- lost — and record a shared cutoff (its final frame). From the gate: every
--- machine now holds identical real inputs for this slot up to the cutoff, and
--- everyone stands the leaver still (neutral) beyond it. Same everywhere.
--- @param netSlot integer
--- @param lastInput { s: integer, f: integer, i: integer[] }? # leaver's last relayed input tail
--- @param again integer? # `module.again` as they left, if that is not now
function module.markGone(netSlot, lastInput, again)
    local cutoffSeq, cutoffUpto = 0, -1 -- default: nothing agreed (leaver never sent input)
    if type(lastInput) == "table" and type(lastInput.i) == "table" and #lastInput.i > 0 then
        cutoffSeq = math.floor(tonumber(lastInput.s) or 0)
        local base = math.floor(tonumber(lastInput.f) or 0)
        local perSlot = inputBuf[netSlot]
        if perSlot ~= nil then
            module.acceptInputs(netSlot, cutoffSeq, base, lastInput.i)
            cutoffUpto = base + #lastInput.i - 1
        end
    end
    goneSlots[netSlot] = { seq = cutoffSeq, upto = cutoffUpto, again = again or module.again }
    -- Even a correct guess of neutral missed the kit drop and hiding
    -- on the first frame past the cutoff. Replay that frame as a departure.
    local first = nil
    for f in pairs(predictBuf[netSlot] or {}) do
        if seq > cutoffSeq or (seq == cutoffSeq and f > cutoffUpto) then
            predictBuf[netSlot][f] = nil
            first = math.min(first or f, f)
        end
    end
    if first then
        module.guessWasWrong(first)
    end
end

--- Is a departed player stood still at our position, i.e. past the shared cutoff?
---
--- An EARLIER screen is one the leaver played in full: their spelunker still moves on
--- it, and a frame we lack there the relay still has (a fill, dev88; kept for a player
--- who left the room too, dev89). A simulation server can be screens behind, and a
--- player a few frames, which may be the end of a screen (dev125; before, only the
--- server went by this). Without fills nobody would ever send that frame, so there any
--- other screen counts as past the cutoff.
---
--- The screen AFTER theirs begins with INPUT_DELAY frames that need nobody's input. Who
--- walked on into it on the leaver's last inputs plays those with or without having heard
--- of it, and the first frame they all wait at is the one after. So where that can be,
--- that is the frame from which they are gone (dev125). On a floor that everybody was told to
--- load again it can be if they left after that was said (module.loadsAgain): the number before
--- it was nobody's, so nobody has waited for them there (dev134).
--- @param gone { seq: integer, upto: integer, again: integer? }?
--- @return boolean
local function pastCutoff(gone)
    if gone == nil then
        return false
    end
    if seq < gone.seq then
        return not observer and Network.inputEpoch == nil
    end
    if seq == gone.seq then
        return offset > gone.upto
    end
    local last = module.lastScreen
    return last == nil or last.seq ~= gone.seq and last.seq ~= gone.again or gone.upto + 1 < last.n or offset >= INPUT_DELAY
end

--- Everybody in the run is told to load a floor again (`floor_warp`). All hear that and who left in the same order.
--- @param number integer # the one that they are given for it: the floor's is the next
function module.loadsAgain(number)
    module.again = number
end

-- ------------------------------------------------- phase 2: a spelunker, exactly
--
-- The simulation server judges every player's position checksum against its own
-- world at the same frame (judgeServerPositions). A player whose checksum differs gets
-- the server's spelunkers as they were at that frame (`fix`), exactly, and puts them
-- into its own checkpoint of that frame before playing forward again (rollback.lua).
-- A checksum is a hash of rounded positions; this is what it was a hash of.

--- A number for the wire, exactly: the JSON encoder keeps ten significant digits of a
--- float, and a spelunker a ten-billionth of a tile off is a different world.
--- @param n any
--- @return any
local function exact(n)
    if math.type(n) == "float" then
        return string.format("%.17g", n)
    end
    return n
end

--- Every roster spelunker still in the run, by co-op index, as plain data.
--- @return table
local function coreRecord()
    local rec = {}
    for coopIndex = 1, 4 do
        local netSlot = coopSlots[coopIndex]
        if netSlot ~= nil and not pastCutoff(goneSlots[netSlot]) then
            local e = { n = netSlot }
            local player = get_player(coopIndex, false)
            if player == nil then
                e.none = 1
            else
                pcall(function()
                    e.x, e.y = exact(player.x), exact(player.y)
                    e.vx, e.vy = exact(player.velocityx), exact(player.velocityy)
                    e.hp = math.floor(tonumber(player.health) or 0)
                    e.l = math.floor(tonumber(player.layer) or 0)
                    e.st = math.floor(tonumber(player.state) or 0)
                    e.ms = math.floor(tonumber(player.move_state) or 0)
                    e.ov = player.overlay ~= nil and math.floor(player.overlay.type.id) or 0
                    local held = (player.holding_uid ~= nil and player.holding_uid >= 0)
                        and get_entity(player.holding_uid) or nil
                    e.ho = held ~= nil and math.floor(held.type.id) or 0
                    e.b = math.floor(tonumber(player.inventory.bombs) or 0)
                    e.r = math.floor(tonumber(player.inventory.ropes) or 0)
                end)
            end
            rec[tostring(coopIndex)] = e
        end
    end
    return rec
end
module.coreRecord = coreRecord

-- ------------------------------------------------- the server decides bombs and ropes
--
-- The position checksum is a hash of where each spelunker is, its health, its layer
-- and what it rides. Two worlds could agree on all of that while a spelunker had
-- another number of bombs or ropes in one of them, and nothing said so until the door
-- (floor_go, dev113) or until someone threw a bomb that one machine did not have.
--
-- With `supplyv=1` in run_start, each player's checksum says what every spelunker had
-- left at that frame. The simulation server judges it with the checksum
-- (module.judgeSupplies), and tells a player whose counts alone differ what they were
-- there (`sup`).
--
-- That answer is about a frame the player has long played past. A bomb thrown or
-- picked up since is real, and writing the server's count over it would take it back.
-- So what is applied is the DIFFERENCE at the judged frame, on top of what the
-- spelunker has now. No save, no replay and no wait: a player in agreement writes
-- nothing. It puts the count right, not the world: a pickup only one machine has is
-- still there, and a bomb only one machine threw was still thrown.
--
-- With `healthv=1` as well (dev118) the same goes for health, the third number. Health
-- is in the position checksum, so a heart too many used to be a world of its own: a
-- position correction, a floor restarted, or the server out of the run. Where health
-- is ALL that differs the positions agree (module.levelHealth) and it is settled here.
-- Two rules are its own. It neither kills nor revives: a spelunker dead on one machine
-- only is a different world, and stays the positions' business. And it takes the same
-- difference at two checks in a row: a poison tick or a mod's timer that reaches one
-- machine a moment before another looks like a difference at one check, and answering
-- that would take a heart from a spelunker about to lose the same one by itself.

--- What each living spelunker of the run has now: coopIndex -> { bombs, ropes, health,
--- uid }. The uid never leaves this machine. It says the spelunker is the same one: one
--- that died and came back has a kit of its own, which an older difference is not about.
--- @return table
function module.suppliesNow()
    local now = {}
    for coopIndex = 1, 4 do
        local netSlot = coopSlots[coopIndex]
        if netSlot ~= nil and not pastCutoff(goneSlots[netSlot]) then
            pcall(function()
                local player = get_player(coopIndex, false)
                if player == nil or player.health <= 0 then
                    return
                end
                local v = { math.tointeger(player.inventory.bombs), math.tointeger(player.inventory.ropes),
                    math.tointeger(player.health), uid = player.uid }
                if module.validSupplies(v) then
                    now[coopIndex] = v
                end
            end)
        end
    end
    return now
end

--- @param v any
--- @param word boolean? # the server's word, where no health (0) says nothing about it
--- @return boolean
function module.validSupplies(v, word)
    return type(v) == "table" and math.type(v[1]) == "integer" and math.type(v[2]) == "integer"
        and v[1] >= 0 and v[1] <= 255 and v[2] >= 0 and v[2] <= 255
        and (not Network.serverHealth or (math.type(v[3]) == "integer"
            and v[3] >= (word and 0 or 1) and v[3] <= 255))
end

--- On a frame the server judges: keep what each spelunker has, and return it as it
--- goes on the wire (nil: this run has no such decisions, or this is not a level).
--- @return table?
function module.sampleSupplies()
    local st = module.supply
    if not Network.serverSupplies or st == nil or engagedScreen ~= SCREEN.LEVEL then
        return nil
    end
    local now, wire = module.suppliesNow(), {}
    st.samples[offset] = now
    st.samples[offset - CHECK_EVERY * 4] = nil
    for coopIndex, v in pairs(now) do
        wire[tostring(coopIndex)] = { v[1], v[2], Network.serverHealth and v[3] or nil }
    end
    return wire
end

--- Does another machine's position hash differ from ours in nothing but health? Its
--- health goes into what our own hash was made of, and that says so exactly.
--- @param parts table[]? # what ours was made of (module.positionHash)
--- @param b any # what it said each spelunker had (module.sampleSupplies)
--- @param hash integer
--- @return boolean
function module.onlyHealthDiffers(parts, b, hash)
    if not Network.serverHealth or parts == nil or type(b) ~= "table" then
        return false
    end
    local health = {}
    for coopIndex = 1, 4 do
        local v = b[tostring(coopIndex)]
        health[coopIndex] = module.validSupplies(v) and v[3] or nil
    end
    return module.positionHash(parts, health) == hash
end

--- The simulation server, once every player's checksum for a frame is in: one whose
--- world differs from ours in health alone agrees with us about the positions.
--- @param at table # serverChkAt's
function module.levelHealth(at)
    if at.detail == nil or type(at.supplies) ~= "table" or not Network.isWorldHost() then
        return
    end
    for _, netSlot in pairs(coopSlots) do
        if goneSlots[netSlot] == nil and at[netSlot] ~= at.mine and at.detail[netSlot] ~= nil
            and module.onlyHealthDiffers(at.parts, at.detail[netSlot].b, at[netSlot]) then
            at[netSlot] = at.mine
        end
    end
end

--- What the room goes by, of the numbers `from` to `to`: the server's own, unless two
--- players or more all agree on something else.
--- @param ours table
--- @param witnesses table[] # what each player who may vote reported
--- @param from integer
--- @param to integer
--- @return table, boolean # whose numbers, and whether that is the players
function module.roomSupplies(ours, witnesses, from, to)
    local first, other = witnesses[1], false
    if #witnesses < 2 then
        return ours, false
    end
    for i = from, to do
        for _, v in ipairs(witnesses) do
            if v[i] ~= first[i] then
                return ours, false
            end
        end
        other = other or first[i] ~= ours[i]
    end
    return other and first or ours, other
end

--- The simulation server: every player's checksum for (s, f) is in. A player whose
--- spelunkers are where ours are, with other supplies, is told ours. One whose
--- positions differ too is the position correction's to deal with. Two players who
--- agree with each other and not with us outvote us here as they do there, unless a
--- drill came back different on them (dev104): then we take theirs (dev118), as our
--- count is the one the door gives everybody (floor_go).
--- @param s integer
--- @param f integer
--- @param at table # serverChkAt's
function module.judgeSupplies(s, f, at)
    if not Network.serverSupplies or type(at.supplies) ~= "table" or not Network.isWorldHost() then
        return
    end
    local before = serverLink.chk[s] ~= nil and serverLink.chk[s][f - CHECK_EVERY] or nil
    before = before ~= nil and before.healthGaps or {}
    at.healthGaps = {}
    local told, tell, take, said = {}, {}, nil, {}
    for coopIndex = 1, 4 do
        local key = tostring(coopIndex)
        local ours = at.supplies[key]
        if ours ~= nil then
            local reports, witnesses = {}, {}
            for _, netSlot in pairs(coopSlots) do
                local detail = at.detail ~= nil and at.detail[netSlot] or nil
                local v = detail ~= nil and type(detail.b) == "table" and detail.b[key] or nil
                if goneSlots[netSlot] == nil and at[netSlot] == at.mine and module.validSupplies(v) then
                    reports[netSlot] = v
                    if not (at.sus ~= nil and at.sus[netSlot]) then
                        witnesses[#witnesses + 1] = v
                    end
                end
            end
            local kit, outvoted = module.roomSupplies(ours, witnesses, 1, 2)
            local word, settled, note = { kit[1], kit[2] }, true, ""
            if Network.serverHealth then
                local health, over = module.roomSupplies(ours, witnesses, 3, 3)
                -- how far each game is from it, now and at the check before
                local gaps, was = { [Network.slot] = ours[3] - health[3] }, before[key] or {}
                for netSlot, v in pairs(reports) do
                    gaps[netSlot] = v[3] - health[3]
                end
                for netSlot, by in pairs(gaps) do
                    if by ~= 0 and (was[netSlot] or 0) * by <= 0 then
                        settled = false
                    end
                end
                at.healthGaps[key] = gaps
                word[3] = settled and health[3] or 0
                outvoted = outvoted or over
                note = string.format(" %d health%s", ours[3], settled and "" or " (not yet: at one check)")
            end
            local function off(v)
                return v[1] ~= word[1] or v[2] ~= word[2] or ((word[3] or 0) > 0 and v[3] ~= word[3])
            end
            local differs = off(ours) or not settled
            if off(ours) then
                take = take or {}
                take[key] = word
            end
            for netSlot, v in pairs(reports) do
                if off(v) then
                    told[key], tell[netSlot], differs = word, true, true
                end
            end
            if differs then
                said[#said + 1] = string.format("p%d %d bombs %d ropes%s here%s", coopIndex, ours[1], ours[2],
                    note, outvoted and " (every player agrees on another count: taken)" or "")
            end
        end
    end
    local to = {}
    for netSlot in pairs(tell) do
        to[#to + 1] = netSlot
    end
    table.sort(to)
    if #to > 0 then
        Network.sendWorld({ k = "sup", s = s, f = f, to = to, p = told,
            r = EventSync ~= nil and EventSync.runToken or nil })
    end
    if take ~= nil then
        module.holdSupplies(f, take, Network.slot)
    end
    module.supply.lines = (module.supply.lines or 0) + (#said > 0 and 1 or 0)
    if #said > 0 and module.supply.lines <= 12 and DesyncLog ~= nil and DesyncLog.event ~= nil then
        DesyncLog.event("SUPPLIES differ at %d:%d: %s | told slot(s) %s", s, f,
            table.concat(said, "; "), #to > 0 and table.concat(to, ",") or "none")
    end
end

--- Keep a decision until the gate lets a frame go ahead (module.settleSupplies), so it
--- is applied at a known frame of the simulation.
--- @param f integer
--- @param p table
--- @param from integer # whose word it is
function module.holdSupplies(f, p, from)
    local st = module.supply
    -- a duplicate, or one an answer about a later frame has overtaken
    if f > st.judged and (st.waiting == nil or f > st.waiting.f) then
        st.waiting = { f = f, p = p, from = from }
    end
end

--- A player: the decision of whoever judges this run (module.judgeSlot).
--- @param d table
--- @param originSlot integer
function module.onSupplies(d, originSlot)
    if not Network.serverSupplies or module.supply == nil or observer or not active
        or module.judgeSlot() == nil or originSlot ~= module.judgeSlot() then
        return
    end
    if d.s ~= seq or math.type(d.f) ~= "integer" or d.f <= 0 or d.f % CHECK_EVERY ~= 0
        or type(d.p) ~= "table" or type(d.to) ~= "table" then
        return
    end
    if EventSync ~= nil and EventSync.sameRun ~= nil and not EventSync.sameRun(d.r) then
        return
    end
    for _, slot in ipairs(d.to) do
        if slot == Network.slot then
            module.holdSupplies(d.f, d.p, originSlot)
            return
        end
    end
end

--- What spelunker `coopIndex` had at frame `f`, with every difference applied since
--- counted in: the answer about one frame often arrives after the next was sampled,
--- and that sample must not have the same difference applied to it twice.
--- @param f integer
--- @param coopIndex integer
--- @return table?
local function suppliesAt(f, coopIndex)
    local v = module.supply.samples[f] ~= nil and module.supply.samples[f][coopIndex] or nil
    if v == nil then
        return nil
    end
    for _, c in ipairs(module.supply.made) do
        local w = c.who[coopIndex]
        if w ~= nil and w.uid == v.uid and c.f <= f and f < c.at then
            v = module.addSupplies(v, w)
        end
    end
    return v
end

--- What a spelunker has, with a decision's differences on it: never below none (for
--- health, one: this does not kill), and never raised past what the game lets one
--- spelunker have, or what the server says it has.
--- @param v table
--- @param w table # the differences, and `max`
--- @return table
function module.addSupplies(v, w)
    local sum = { v[1], v[2], v[3], uid = v.uid }
    for i = 1, 3 do
        if w[i] > 0 then
            sum[i] = math.max(v[i], math.min(v[i] + w[i], w.max[i]))
        elseif w[i] < 0 then
            sum[i] = math.max(i == 3 and 1 or 0, v[i] + w[i])
        end
    end
    return sum
end

--- Put a decision's differences on what the spelunkers have now.
--- @param c table
--- @return string[] # what changed, in words
local function giveSupplies(c)
    local lines, now = {}, module.suppliesNow()
    for coopIndex = 1, 4 do
        local w, v = c.who[coopIndex], now[coopIndex]
        if w ~= nil and v ~= nil and v.uid == w.uid then
            local sum = module.addSupplies(v, w)
            pcall(function()
                local player = get_player(coopIndex, false)
                if sum[1] ~= v[1] then
                    player.inventory.bombs = sum[1]
                end
                if sum[2] ~= v[2] then
                    player.inventory.ropes = sum[2]
                end
                if sum[3] ~= v[3] then
                    player.health = sum[3]
                end
            end)
            lines[#lines + 1] = string.format("p%d bombs %d -> %d ropes %d -> %d", coopIndex,
                v[1], sum[1], v[2], sum[2])
                .. (Network.serverHealth and string.format(" health %d -> %d", v[3], sum[3]) or "")
        end
    end
    return lines
end

--- The gate, on every frame that goes ahead, before the frame's own sample. A game that
--- went back (rollback.lua) to before a frame a difference was applied on finds the
--- counts as they were, and applies it again when it gets to that same frame.
--- @param replaying boolean
function module.settleSupplies(replaying)
    local st = module.supply
    if st == nil then
        return
    end
    for _, c in ipairs(st.made) do
        if c.at == offset then
            giveSupplies(c)
        end
    end
    if replaying then
        return
    end
    local w = st.waiting
    if w == nil or w.f >= offset or module.rollbackVeto() ~= nil then
        return -- nothing to do, a frame we have not sampled yet, or not a moment for it
    end
    st.waiting = nil
    local ours = observer and w.from == Network.slot and Network.isWorldHost()
    if not ours and w.from ~= module.judgeSlot() then
        return -- somebody else judges this run by now
    end
    st.judged = w.f
    local c, any = { f = w.f, at = offset, who = {} }, false
    for coopIndex = 1, 4 do
        local v, had = w.p[tostring(coopIndex)], suppliesAt(w.f, coopIndex)
        if had ~= nil and module.validSupplies(v, true) then
            local by = { uid = had.uid, max = {} }
            for i = 1, 3 do
                local n = v[i]
                if i == 3 and (not Network.serverHealth or n == 0) then
                    n = had[3] -- no word on health
                end
                by[i] = n ~= nil and n - had[i] or 0
                by.max[i] = math.max(99, n or 0, had[i] or 0)
            end
            if by[1] ~= 0 or by[2] ~= 0 or by[3] ~= 0 then
                c.who[coopIndex] = by
                any = true
            end
        end
    end
    if not any then
        return
    end
    local lines = giveSupplies(c)
    if #lines == 0 then
        return -- none of them is the spelunker it was
    end
    st.made[#st.made + 1] = c
    if DesyncLog ~= nil and DesyncLog.event ~= nil then
        DesyncLog.event("SUPPLIES from %s for %d:%d (we are at %d): %s",
            ours and "the players" or module.judgeName(w.from), seq, w.f, offset,
            table.concat(lines, "; "))
    end
end

-- ------------------------------------------------- the server decides the gold (dev124)
--
-- Room RAJY: a gold bar lay on one game only, somebody took it there, and that game showed
-- 500 more for the rest of the run. Nothing compared gold but the start of a floor
-- (eventSync's money sync), and that looks at what was collected on the floor alone, which
-- is nothing at its start: what a floor left different stayed different.
--
-- With `goldv=1` in run_start every checksum says what each of the four has, this floor's and
-- the floors' before together, and what the shops made of it. Those five numbers make up what
-- the screen shows. The server judges them as it does health: its own word, unless two
-- players or more all agree on another, and only for the same direction at two checks in a
-- row, as one game may take the same gold a moment before the other. What goes to a game that
-- is wrong (`gold`) is what the number was at the judged frame, and what is applied is the
-- difference, so what was picked up or spent since stays.
--
-- The dead count too: what they had is still in the total.
module.GOLD_SHOP = 5

--- Where the gold of one of the four is.
--- @param coopIndex integer
--- @return any?
function module.purse(coopIndex)
    local player = get_player(coopIndex, false)
    return player ~= nil and player.inventory or get_local_state().items.player_inventory[coopIndex]
end

--- @param n any
--- @return boolean
function module.validGold(n)
    return math.type(n) == "integer" and math.abs(n) <= 0x7FFFFFFF
end

--- What there is now: for each of the four, and at GOLD_SHOP what the shops took and gave.
--- One that cannot be read is left out.
--- @return table<integer, integer>
function module.goldNow()
    local now = {}
    for i = 1, module.GOLD_SHOP do
        pcall(function()
            local n
            if i == module.GOLD_SHOP then
                n = math.tointeger(get_local_state().money_shop_total)
            else
                local purse = module.purse(i)
                n = math.tointeger(purse.money) + math.tointeger(purse.collected_money_total)
            end
            now[i] = module.validGold(n) and n or nil
        end)
    end
    return now
end

--- On a frame the server judges: keep it, and return it as it goes on the wire.
--- @return table?
function module.sampleGold()
    local st = module.gold
    if not Network.serverGold or st == nil or engagedScreen ~= SCREEN.LEVEL then
        return nil
    end
    local now, wire = module.goldNow(), {}
    st.samples[offset] = now
    st.samples[offset - CHECK_EVERY * 4] = nil
    for i, n in pairs(now) do
        wire[tostring(i)] = n
    end
    return wire
end

--- The simulation server: every player's checksum for (s, f) is in.
--- @param s integer
--- @param f integer
--- @param at table # serverChkAt's
function module.judgeGold(s, f, at)
    if not Network.serverGold or type(at.gold) ~= "table" or not Network.isWorldHost() then
        return
    end
    local before = serverLink.chk[s] ~= nil and serverLink.chk[s][f - CHECK_EVERY] or nil
    before = before ~= nil and before.goldGaps or {}
    at.goldGaps = {}
    local tell, said = {}, {} -- netSlot -> what it should have had
    for i = 1, module.GOLD_SHOP do
        local key = tostring(i)
        local ours = at.gold[key]
        local reports, witnesses = { [Network.slot] = ours }, {}
        for _, netSlot in pairs(coopSlots) do
            local detail = at.detail ~= nil and at.detail[netSlot] or nil
            local n = detail ~= nil and type(detail.m) == "table" and detail.m[key] or nil
            if goneSlots[netSlot] == nil and at[netSlot] == at.mine and module.validGold(n) then
                reports[netSlot] = n
                if not (at.sus ~= nil and at.sus[netSlot]) then
                    witnesses[#witnesses + 1] = { n }
                end
            end
        end
        if ours ~= nil then
            local right, outvoted = module.roomSupplies({ ours }, witnesses, 1, 1)
            local gaps, was = {}, before[key] or {}
            for netSlot = 1, Network.slot do
                local n = reports[netSlot]
                local gap = n ~= nil and n - right[1] or 0
                gaps[netSlot] = gap
                if gap ~= 0 then
                    local again = (was[netSlot] or 0) * gap > 0
                    if again then
                        tell[netSlot] = tell[netSlot] or {}
                        tell[netSlot][key] = right[1]
                    end
                    said[#said + 1] = string.format("%s %d on %s, %d %s%s",
                        i == module.GOLD_SHOP and "shops" or "p" .. i, n,
                        netSlot == Network.slot and "this server" or "slot " .. netSlot, right[1],
                        outvoted and "on every player's" or "here", again and "" or " (not yet: at one check)")
                end
            end
            at.goldGaps[key] = gaps
        end
    end
    for netSlot, gold in pairs(tell) do
        if netSlot == Network.slot then
            module.holdGold(f, gold, netSlot)
        else
            Network.sendWorld({ k = "gold", s = s, f = f, to = netSlot, m = gold,
                r = EventSync ~= nil and EventSync.runToken or nil })
        end
    end
    local st = module.gold
    if #said > 0 and (st.lines or 0) < 12 and DesyncLog ~= nil and DesyncLog.event ~= nil then
        st.lines = (st.lines or 0) + 1
        DesyncLog.event("GOLD differs at %d:%d: %s", s, f, table.concat(said, "; "))
    end
end

--- Keep a decision until the gate lets a frame go ahead (module.settleGold).
--- @param f integer
--- @param gold table
--- @param from integer # whose word it is
function module.holdGold(f, gold, from)
    local st = module.gold
    -- a duplicate, or one an answer about a later frame has overtaken
    if f > st.judged and (st.waiting == nil or f > st.waiting.f) then
        st.waiting = { f = f, m = gold, from = from }
    end
end

--- A player: the decision of whoever judges this run (module.judgeSlot).
--- @param d table
--- @param originSlot integer
function module.onGold(d, originSlot)
    if not Network.serverGold or module.gold == nil or observer or not active
        or module.judgeSlot() == nil or originSlot ~= module.judgeSlot() then
        return
    end
    if d.s ~= seq or math.type(d.f) ~= "integer" or d.f <= 0 or d.f % CHECK_EVERY ~= 0
        or type(d.m) ~= "table" or d.to ~= Network.slot then
        return
    end
    if EventSync ~= nil and EventSync.sameRun ~= nil and not EventSync.sameRun(d.r) then
        return
    end
    module.holdGold(d.f, d.m, originSlot)
end

--- Put a decision's differences on what there is now: on what this floor gave, and only
--- where that is not enough on what the floors before did.
--- @param c table
--- @return string[] # what changed, in words
function module.giveGold(c)
    local lines, now = {}, module.goldNow()
    for i = 1, module.GOLD_SHOP do
        local by, n = c.by[i], now[i]
        if by ~= nil and n ~= nil then
            local ok, sum = pcall(function()
                if i == module.GOLD_SHOP then
                    get_local_state().money_shop_total = n + by
                    return n + by
                end
                local purse = module.purse(i)
                local sum, old = n + by, math.tointeger(purse.collected_money_total)
                local rest = math.min(old, math.max(0, sum))
                if rest ~= old then
                    purse.collected_money_total = rest
                end
                purse.money = sum - rest
                return sum
            end)
            if ok then
                lines[#lines + 1] = string.format("%s %d -> %d", i == module.GOLD_SHOP and "shops" or "p" .. i, n, sum)
            end
        end
    end
    return lines
end

--- The gate, on every frame that goes ahead, before the frame's own sample, and again by a
--- replay when it gets to that same frame (as module.settleSupplies).
--- @param replaying boolean
function module.settleGold(replaying)
    local st = module.gold
    if st == nil then
        return
    end
    for _, c in ipairs(st.made) do
        if c.at == offset then
            module.giveGold(c)
        end
    end
    if replaying then
        return
    end
    local w = st.waiting
    if w == nil or w.f >= offset or module.rollbackVeto() ~= nil then
        return -- nothing to do, a frame we have not sampled yet, or not a moment for it
    end
    st.waiting = nil
    local ours = observer and w.from == Network.slot and Network.isWorldHost()
    if not ours and w.from ~= module.judgeSlot() then
        return -- somebody else judges this run by now
    end
    st.judged = w.f
    local c = { f = w.f, at = offset, by = {} }
    for i = 1, module.GOLD_SHOP do
        local n, had = w.m[tostring(i)], (st.samples[w.f] or {})[i]
        if module.validGold(n) and had ~= nil then
            for _, was in ipairs(st.made) do
                -- the answer about one frame often comes after the next was sampled
                if was.f <= w.f and w.f < was.at then
                    had = had + (was.by[i] or 0)
                end
            end
            c.by[i] = n ~= had and n - had or nil
        end
    end
    if next(c.by) == nil then
        return
    end
    local lines = module.giveGold(c)
    st.made[#st.made + 1] = c
    if DesyncLog ~= nil and DesyncLog.event ~= nil then
        DesyncLog.event("GOLD from %s for %d:%d (we are at %d): %s", ours and "the players" or module.judgeName(w.from),
            seq, w.f, offset, table.concat(lines, "; "))
    end
end

-- ------------------------------------------------- the server decides where spelunkers stand
--
-- Until dev119 a game with a spelunker somewhere else was told so (`fix`) and, without
-- rollback, could only write it down; and a server that alone had one somewhere else
-- left the run after three checks. This puts it right in ordinary play, both ways: a
-- player's game goes by the server, and a server every player agrees against goes by
-- them.
--
-- The answer is about a frame long played past, so here too what is applied is the
-- DISTANCE at that frame, on top of where the spelunker is now: the steps taken since
-- are kept. That is only right while both games move it alike, so it waits for a check
-- at which they do (same state, speed, layer and mount), and like health it takes the
-- same spelunker being off at two checks in a row. Then what moves it, itself or the
-- mount it rides, is put there with Overlunky's set_position: no load, no replay and no
-- wait. Speed, state, layer and health are not touched.
--
-- It is not done, and said in the log, where a distance is not what is wrong: dead on
-- one side, on the other layer, holding on to a ledge, rope or another entity, on its
-- way through a door, or with something solid where it would go. That last one is a
-- floor that is not the server's any more (room MHFA lost a spelunker to it).
-- Whatever made the worlds part is still there, so it can happen again.

module.MAX_PLACES = 3 -- in a row that did not hold: a player rests, and a server leaves
module.PLACE_NEAR = 1e-7 -- closer than two neighbouring floats are, or the wire rounds
module.PLACE_ALIKE = 0.001 -- of speed, in tiles a frame

--- What moves a spelunker about: itself, or the mount it rides. Not what it hangs on to
--- or is held by: set_position leaves an entity with an overlay where it is.
--- @param player any
--- @return any # nil: nothing we can move
local function carrier(player)
    local on = player.overlay
    if on == nil then
        return player
    end
    if on.overlay == nil and (on.type.search_flags & MASK.MOUNT) ~= 0 then
        return on
    end
    return nil
end

--- Where a spelunker is: x, y, speed x, speed y, state, what it is on, layer, and
--- whether we can move it (1 or 0).
--- @param v any
--- @return boolean
function module.validPlace(v)
    if type(v) ~= "table" then
        return false
    end
    for i = 1, 8 do
        local kind = math.type(v[i])
        if kind == nil or (i > 4 and kind ~= "integer") or not (math.abs(v[i]) < 1000000) then
            return false
        end
    end
    return true
end

--- Where each living spelunker of the run is now, by co-op index. The uids stay here.
--- @return table
function module.placesNow()
    local now = {}
    for coopIndex = 1, 4 do
        local netSlot = coopSlots[coopIndex]
        if netSlot ~= nil and not pastCutoff(goneSlots[netSlot]) then
            pcall(function()
                local player = get_player(coopIndex, false)
                if player == nil or player.health <= 0 then
                    return
                end
                local mover = carrier(player)
                local at, by = mover or player:get_absolute_position(), mover or player
                local v = { at.x, at.y, by.velocityx, by.velocityy, math.tointeger(player.state),
                    player.overlay ~= nil and math.tointeger(player.overlay.type.id) or 0,
                    math.tointeger(player.layer), mover ~= nil and 1 or 0,
                    uid = player.uid, mover = mover ~= nil and mover.uid or nil }
                if module.validPlace(v) then
                    now[coopIndex] = v
                end
            end)
        end
    end
    return now
end

--- On a frame that is judged: keep where everyone is, and return it as it goes on
--- the wire. nil: nobody judges this run, this is no level, or the server's owner
--- switched it off (`mo_noplace.on` in its pack folder, which is enough for the room).
--- @return table?
function module.sampleWhere()
    local st = module.place
    if st == nil or engagedScreen ~= SCREEN.LEVEL then
        return nil
    end
    if observer then
        if st.off == nil then
            local handle = io.open(PackPath("mo_noplace.on"), "r")
            st.off = handle ~= nil
            if handle ~= nil then
                handle:close()
                if DesyncLog ~= nil and DesyncLog.event ~= nil then
                    DesyncLog.event("mo_noplace.on: no spelunker is put right on floor %d", seq)
                end
            end
        end
        if st.off or not Network.isWorldHost() then
            return nil
        end
    elseif module.judgeSlot() == nil then
        return nil
    end
    local now, wire = module.placesNow(), {}
    st.samples[offset] = now
    st.samples[offset - CHECK_EVERY * 4] = nil
    for coopIndex, v in pairs(now) do
        wire[tostring(coopIndex)] = { table.unpack(v, 1, 8) }
    end
    return wire
end

--- The simulation server, once every player's checksum for (s, f) is in: which
--- spelunkers each game has somewhere else than we do (`apart`), and which of those it
--- already had at the check before (`again`).
--- @param s integer
--- @param f integer
--- @param at table # serverChkAt's
function module.judgePlaces(s, f, at)
    if type(at.where) ~= "table" or at.detail == nil or not Network.isWorldHost() then
        return
    end
    local before = serverLink.chk[s] ~= nil and serverLink.chk[s][f - CHECK_EVERY] or nil
    at.apart, at.again = {}, {}
    for netSlot, detail in pairs(at.detail) do
        local apart, again = {}, {}
        for coopIndex = 1, 4 do
            local key = tostring(coopIndex)
            local a, b = at.where[key], type(detail.w) == "table" and detail.w[key] or nil
            if a ~= nil and module.validPlace(b) and (math.abs(a[1] - b[1]) > module.PLACE_NEAR
                or math.abs(a[2] - b[2]) > module.PLACE_NEAR) then
                apart[key] = true
                if before ~= nil and before.apart ~= nil and before.apart[netSlot] ~= nil then
                    again[key] = before.apart[netSlot][key]
                end
            end
        end
        at.apart[netSlot] = apart
        at.again[netSlot] = next(again) ~= nil and again or nil
    end
end

--- What a `fix` says about places: the players to put spelunkers where ours are, and
--- where that is, for those that were off at both checks.
--- @param at table # serverChkAt's
--- @param to integer[] # whom the `fix` goes to
--- @return integer[]?, table?
function module.placesFor(at, to)
    local who, where = {}, {}
    for _, netSlot in ipairs(to) do
        local again = at.again ~= nil and at.again[netSlot] or nil
        if again ~= nil then
            who[#who + 1] = netSlot
            for key in pairs(again) do
                where[key] = at.where[key]
            end
        end
    end
    if #who == 0 then
        return nil, nil
    end
    return who, where
end

--- How far each spelunker here was from where another game had it, at frame `f`, for
--- those a distance puts right.
--- @param f integer
--- @param w any # that game's sampleWhere
--- @return table, string[], boolean # coopIndex -> the distance; why not, for the others; whether only for how they moved
function module.placesFrom(f, w)
    local who, whyNot, waits = {}, {}, true
    local mine = module.place.samples[f] or {}
    for coopIndex = 1, 4 do
        local v, had = type(w) == "table" and w[tostring(coopIndex)] or nil, mine[coopIndex]
        if had ~= nil and module.validPlace(v) then
            local dx, dy, why = v[1] - had[1], v[2] - had[2], nil
            if v[8] ~= 1 or had[8] ~= 1 then
                why = "is holding on to something"
            elseif v[7] ~= had[7] then
                why = "is on another layer"
            elseif v[6] ~= had[6] then
                why = "rides something else"
            elseif v[5] ~= had[5] or math.abs(v[3] - had[3]) > module.PLACE_ALIKE
                or math.abs(v[4] - had[4]) > module.PLACE_ALIKE then
                why = "was moving differently"
            elseif math.abs(dx) > module.PLACE_NEAR or math.abs(dy) > module.PLACE_NEAR then
                who[coopIndex] = { dx, dy, uid = had.uid, mover = had.mover, layer = had[7] }
            end
            if why ~= nil then
                whyNot[#whyNot + 1] = string.format("p%d %s", coopIndex, why)
                waits = waits and why == "was moving differently"
            end
        end
    end
    return who, whyNot, waits and #whyNot > 0
end

--- Is there room for this entity that far from where it is? What it stands on only
--- touches it, and a platform or a ladder is not solid.
--- @param ent any
--- @param layer integer
--- @param dx number
--- @param dy number
--- @return boolean
function module.roomFor(ent, layer, dx, dy)
    local ok, clear = pcall(function()
        local box = get_hitbox(ent.uid, -0.05, dx, dy)
        for _, uid in ipairs(get_entities_overlapping_hitbox(0, MASK.FLOOR | MASK.ACTIVEFLOOR, box, layer)) do
            local there = uid ~= ent.uid and get_entity(uid) or nil
            if there ~= nil and test_flag(there.flags, ENT_FLAG.SOLID) then
                return false
            end
        end
        return true
    end)
    return ok and clear
end

--- Move one spelunker by a decision's distance, if it is still the one it was about.
--- @param coopIndex integer
--- @param by table # placesFrom's
--- @param try boolean? # only say whether it could be done
--- @return string?, string? # what was done, or why it was not
local function moveBy(coopIndex, by, try)
    local done, why
    local ok = pcall(function()
        local player = get_player(coopIndex, false)
        if player == nil or player.uid ~= by.uid or player.health <= 0 then
            why = "is not the one it was"
            return
        end
        local mover = carrier(player)
        if mover == nil or mover.uid ~= by.mover or player.layer ~= by.layer then
            why = "holds on to something else since"
            return
        end
        local state = player.state
        if state == CHAR_STATE.ENTERING or state == CHAR_STATE.LOADING
            or state == CHAR_STATE.EXITING or state == CHAR_STATE.DYING then
            why = "is on its way out"
            return
        end
        if not module.roomFor(mover, by.layer, by[1], by[2])
            or (mover.uid ~= player.uid and not module.roomFor(player, by.layer, by[1], by[2])) then
            why = "would stand in something solid"
            return
        end
        local x, y = mover.x, mover.y
        if not try and not module.putAt(mover, x + by[1], y + by[2]) then
            return
        end
        done = string.format("p%d %.2f,%.2f -> %.2f,%.2f", coopIndex, x, y, x + by[1], y + by[2])
    end)
    if not ok or done == nil then
        return nil, string.format("p%d %s", coopIndex, why or "could not be moved")
    end
    return done, nil
end

--- Of a decision, what can be done as things stand.
--- @param who table # placesFrom's
--- @param whyNot string[] # added to
--- @return table? # nil: none of it
local function placeable(who, whyNot)
    local can = {}
    for coopIndex = 1, 4 do
        if who[coopIndex] ~= nil then
            local done, why = moveBy(coopIndex, who[coopIndex], true)
            if done ~= nil then
                can[coopIndex] = who[coopIndex]
            else
                whyNot[#whyNot + 1] = why
            end
        end
    end
    return next(can) ~= nil and can or nil
end

--- Keep a decision until the gate lets a frame go ahead (module.settlePlaces). There is
--- one for a frame (onFix takes one `fix`, the server judges once), and an older one is
--- too old by the time there is a newer.
--- @param f integer
--- @param who table # placesFrom's
--- @param from integer # whose word it is
function module.holdPlaces(f, who, from)
    module.place.waiting = { f = f, who = who, from = from }
end

--- A player: the server's `fix` or the relay's `put` says where our spelunkers should have
--- been, too.
--- @param d table
--- @param f integer
--- @return boolean, string? # whether that will put it right; if not, why
function module.placeFrom(d, f)
    local st, told = module.place, false
    if st == nil then
        return false
    end
    if f - st.last > CHECK_EVERY then
        st.times = 0 -- a check went by in between: what was put right held
    end
    st.last = f
    if type(d.ag) ~= "table" then
        return false -- the first check to say so, or nothing a distance is about
    end
    for _, slot in ipairs(d.ag) do
        told = told or slot == Network.slot
    end
    if not told then
        return false
    end
    if floorMismatchSeq == seq and module.judgeSlot() ~= 0 then -- the relay has compared them all
        return false, "this floor generated differently"
    end
    if f > offset or offset - f >= CHECK_EVERY then
        return false, "the answer is more than a check old"
    end
    if st.times >= module.MAX_PLACES * 2 then
        st.times = 0
    end
    if st.times >= module.MAX_PLACES then
        st.times = st.times + 1 -- rest for as many checks, then try again
        return false, string.format("%d in a row did not hold", module.MAX_PLACES)
    end
    local who, whyNot = module.placesFrom(f, d.w)
    local can = placeable(who, whyNot)
    if can == nil then
        return false, #whyNot > 0 and table.concat(whyNot, "; ") or "nothing to go by"
    end
    module.holdPlaces(f, can, module.judgeSlot())
    return true
end

--- A player: the relay says where spelunkers of ours should have been at a frame that every
--- game has reported, at two checks in a row (server/referee.py). One that stands on the same
--- floor and is put there; anything else about them the relay settles by other means.
--- @param d table
--- @param originSlot integer
function module.onPut(d, originSlot)
    if originSlot ~= 0 or module.judgeSlot() ~= 0 or d.to ~= Network.slot or d.s ~= seq
        or math.type(d.f) ~= "integer" or d.f <= 0 or d.f % CHECK_EVERY ~= 0 or type(d.w) ~= "table" then
        return
    end
    if module.place ~= nil and d.f <= module.place.last then
        return -- this one again, or an older one: the distance is no more to go twice
    end
    local placed, whyNot = module.placeFrom({ ag = { Network.slot }, w = d.w }, d.f)
    if not placed and DesyncLog ~= nil and DesyncLog.event ~= nil then
        DesyncLog.event("not placed by the relay for %d:%d (we are at %d): %s", seq, d.f, offset, tostring(whyNot))
    end
end

--- The simulation server: every player agrees, and we do not, for the second check
--- running or more. Put ours where theirs are, if that is all that is wrong.
--- @param s integer
--- @param f integer
--- @param at table # serverChkAt's
--- @return string? # "held": to be done on the next frame; "moving": it may be possible at a later check
function module.takePlaces(s, f, at)
    local st, slot = module.place, nil
    if st == nil or at.again == nil or st.times >= module.MAX_PLACES or offset - f >= CHECK_EVERY then
        return nil
    end
    for _, netSlot in pairs(coopSlots) do
        if goneSlots[netSlot] == nil and at.again[netSlot] ~= nil and (slot == nil or netSlot < slot) then
            slot = netSlot
        end
    end
    if slot == nil then
        return nil
    end
    local theirs = {}
    for key in pairs(at.again[slot]) do
        theirs[key] = at.detail[slot].w[key]
    end
    local who, whyNot, waits = module.placesFrom(f, theirs)
    local can = placeable(who, whyNot)
    if can ~= nil then
        st.times = st.times + 1
        module.holdPlaces(f, can, Network.slot)
        return "held"
    end
    if DesyncLog ~= nil and DesyncLog.event ~= nil then
        DesyncLog.event("  not placed at %d:%d: %s", s, f, table.concat(whyNot, "; "))
    end
    return waits and "moving" or nil
end

--- A test of all this in the game (TESTING.md test 5): with `mo_nudge.on` in its pack
--- folder, this machine moves one spelunker a tile or two, ten seconds into each floor
--- and on this game alone. Its own; on the server, which has none, the first.
function module.nudge()
    local st = module.place
    if st.nudged or offset < 600 or not (module.judgeSlot() ~= nil or (observer and Network.isWorldHost())) then
        return
    end
    if st.nudge == nil then
        local handle = io.open(PackPath("mo_nudge.on"), "r")
        st.nudge = handle ~= nil
        if handle ~= nil then
            handle:close()
        end
    end
    st.nudged = not st.nudge
    if st.nudged then
        return
    end
    local now = module.placesNow()
    for coopIndex = 1, 4 do
        local v = now[coopIndex]
        if v ~= nil and v.mover ~= nil and (observer or coopSlots[coopIndex] == Network.slot) then
            for _, dx in ipairs({ 1, -1, 2, -2 }) do
                local who = { [coopIndex] = { dx, 0, uid = v.uid, mover = v.mover, layer = v[7] } }
                local done = moveBy(coopIndex, who[coopIndex])
                if done ~= nil then
                    st.nudged = true
                    st.made[#st.made + 1] = { f = offset, at = offset, who = who }
                    if DesyncLog ~= nil and DesyncLog.event ~= nil then
                        DesyncLog.event("NUDGE (mo_nudge.on) at %d:%d, on this game alone: %s", seq, offset, done)
                    end
                    return
                end
            end
            return -- no room for it: at the next frame
        end
    end
end

--- The same for what is counted: with `mo_count.on` its own spelunker's bombs, ropes, health
--- and gold are others, ten seconds into each floor and on this game alone. More of them on
--- one floor, and fewer on the next.
function module.miscount()
    local st = module.supply
    if st == nil or st.miscounted or offset < 600 or not Network.serverSupplies
        or not (module.judgeSlot() ~= nil or (observer and Network.isWorldHost())) then
        return
    end
    st.miscounted = true
    local handle = io.open(PackPath("mo_count.on"), "r")
    if handle == nil then
        return
    end
    handle:close()
    for coopIndex, v in pairs(module.suppliesNow()) do
        if coopSlots[coopIndex] == Network.slot or observer then
            module.miscounts = (module.miscounts or 0) + 1
            local by = module.miscounts % 2 == 1 and { 3, 2, 2 } or { -1, -1, -1 }
            by.uid, by.max = v.uid, { 255, 255, 255 }
            local c = { f = offset, at = offset, who = { [coopIndex] = by } }
            local lines = giveSupplies(c)
            st.made[#st.made + 1] = c
            if Network.serverGold and module.gold ~= nil then
                local gold = { f = offset, at = offset, by = { [coopIndex] = 500 } }
                lines[#lines + 1] = "gold " .. table.concat(module.giveGold(gold), "; ")
                module.gold.made[#module.gold.made + 1] = gold
            end
            if DesyncLog ~= nil and DesyncLog.event ~= nil then
                DesyncLog.event("PART (mo_count.on) at %d:%d, on this game alone: %s", seq, offset,
                    table.concat(lines, "; "))
            end
            return
        end
    end
end

--- The gate, on every frame that goes ahead, before the frame's own sample. A game that
--- went back (rollback.lua) to before the frame someone was moved on moves them again
--- when it gets to that same frame.
--- @param replaying boolean
function module.settlePlaces(replaying)
    local st = module.place
    if st == nil then
        return
    end
    local function move(who)
        local lines, whyNot = {}, {}
        for coopIndex = 1, 4 do
            if who[coopIndex] ~= nil then
                local done, why = moveBy(coopIndex, who[coopIndex])
                lines[#lines + 1], whyNot[#whyNot + 1] = done, why
            end
        end
        return lines, whyNot
    end
    for _, c in ipairs(st.made) do
        if c.at == offset then
            move(c.who)
        end
    end
    if replaying or module.rollbackVeto() ~= nil or get_local_state().loading ~= FADE.NONE then
        return -- not a moment for it
    end
    module.nudge()
    module.miscount()
    local w = st.waiting
    if w == nil or w.f >= offset then
        return
    end
    st.waiting = nil
    local ours = observer and w.from == Network.slot and Network.isWorldHost()
    if (not ours and w.from ~= module.judgeSlot()) or offset - w.f >= CHECK_EVERY then
        return -- somebody else judges this run by now, or it took too long
    end
    local lines, whyNot = move(w.who)
    if #lines > 0 then
        st.made[#st.made + 1] = { f = w.f, at = offset, who = w.who }
        if not ours then
            st.times = st.times + 1
        end
    end
    if DesyncLog ~= nil and DesyncLog.event ~= nil then
        DesyncLog.event("%s by %s for %d:%d (we are at %d): %s", #lines > 0 and "PLACED" or "not placed",
            ours and "the players" or module.judgeName(w.from), seq, w.f, offset,
            table.concat(#lines > 0 and lines or whyNot, "; "))
    end
end

--- The simulation server: a player's game has every spelunker where we do, and has
--- drawn other random numbers. Nothing is wrong yet that anyone could see, and what
--- goes wrong next comes from here, so the log keeps the first check of each stream.
--- @param s integer
--- @param f integer
--- @param at table # serverChkAt's
function module.noteStreams(s, f, at)
    local st, ours = module.place, at.mineDetail ~= nil and at.mineDetail.r or nil
    if st == nil or type(ours) ~= "table" or at.detail == nil then
        return
    end
    local said = {}
    for netSlot = 1, 4 do
        local detail = at.detail[netSlot]
        local theirs = detail ~= nil and at[netSlot] == at.mine and type(detail.r) == "table" and detail.r or {}
        local new = {}
        for class = 0, 9 do
            local a, b, key = ours[class + 1], theirs[class + 1], netSlot .. ":" .. class
            if a ~= nil and b ~= nil and a ~= b and not st.said[key] then
                st.said[key] = true
                new[#new + 1] = "c" .. class
            end
        end
        if #new > 0 then
            said[#said + 1] = string.format("slot %d %s", netSlot, table.concat(new, " "))
        end
    end
    if #said > 0 and DesyncLog ~= nil and DesyncLog.event ~= nil then
        DesyncLog.event(Network.sharedDice
                and "STREAMS at %d:%d: every spelunker matches, and since the last check these prng streams"
                    .. " were drawn from differently: %s"
            or "STREAMS at %d:%d: every spelunker matches, and these prng streams do not any more: %s",
            s, f, table.concat(said, "; "))
    end
end

-- ------------------------------------------------- the same dice on every game (dev120)
--
-- The engine rolls from ten random streams (PRNG_CLASS 0..9) and nothing had touched them
-- during a level: a draw one game made and another did not moved that stream for good, and
-- whatever was rolled from it differed from then on. Room FVSF had parted in five of the
-- ten on 1-1 with every living spelunker still the same. With `dicev=1` in run_start the
-- gate sets all ten at every simulated frame of a level, from the run, the floor and the
-- frame alone. So a roll too many, or one made while drawing the screen, is gone by the
-- next frame. A game with a monster too many still rolls otherwise within each frame:
-- that takes the worlds themselves to agree (below).
--
-- Not on transitions or while a floor loads: the engine seeds what builds the next floor.

--- splitmix64's last step: every bit of the answer depends on every bit of `z`.
--- @param z integer
--- @return integer
local function mix(z)
    z = (z ~ (z >> 30)) * 0xBF58476D1CE4E5B9
    z = (z ~ (z >> 27)) * 0x94D049BB133111EB
    return z ~ (z >> 31)
end

--- The gate, once a frame is sure to be played and before anything in it rolls.
--- @param replaying boolean
function module.rollDice(replaying)
    if not Network.sharedDice or engagedScreen ~= SCREEN.LEVEL or prng == nil then
        return
    end
    local st = module.dice
    if st == nil or st.seq ~= seq or st.epoch ~= Network.inputEpoch then
        st = { seq = seq, epoch = Network.inputEpoch, frames = 0, acc = {}, after = {}, between = {} }
        st.base = mix(seq ~ mix(st.epoch ~ mix(EventSync ~= nil and EventSync.runToken or 0)))
        module.dice = st
    end
    if st.closed and not replaying then
        -- measurement: what was drawn since the update, by the screen being drawn say
        pcall(function()
            for class = 0, 9 do
                local a, b = prng:get_pair(class)
                if a ~= st.after[2 * class + 1] or b ~= st.after[2 * class + 2] then
                    st.between[class] = (st.between[class] or 0) + 1
                end
            end
        end)
    end
    local ok, why = pcall(function()
        local z = mix(st.base ~ offset)
        for class = 0, 9 do
            prng:set_pair(class, mix(z + (2 * class + 1) * 0x9E3779B97F4A7C15),
                mix(z + (2 * class + 2) * 0x9E3779B97F4A7C15))
        end
    end)
    if not ok and not st.failed then
        st.failed = true
        if DesyncLog ~= nil and DesyncLog.event ~= nil then
            DesyncLog.event("the shared random streams could not be set: %s", tostring(why))
        end
    end
    st.closed, st.open = false, not replaying
    st.spoiled = st.spoiled or replaying
end

--- After the update and every POST_UPDATE callback: what this frame drew, for the checks.
function module.noteDraws()
    local st = module.dice
    if st == nil or not st.open then
        return
    end
    st.open, st.frames = false, st.frames + 1
    st.closed = pcall(function()
        for class = 0, 9 do
            local a, b = prng:get_pair(class)
            st.after[2 * class + 1], st.after[2 * class + 2] = a, b
            st.acc[class + 1] = mix((st.acc[class + 1] or 0) ~ a) + b
        end
    end)
end

--- What the frames since the last check drew from each stream, folded. nil: the room does
--- not share them, and the streams themselves are compared. Empty: a replay ran in between.
--- @return integer[]?
function module.draws()
    local st = module.dice
    if not Network.sharedDice or engagedScreen ~= SCREEN.LEVEL or st == nil or st.seq ~= seq then
        return nil
    end
    local out = {}
    if Rollback ~= nil and Rollback.resimulating == true and Rollback.forwarding ~= true then
        return out
    end
    if not st.spoiled then
        for i = 1, #st.acc do
            out[i] = st.acc[i] & 0xFFFFFFFF
        end
    end
    st.acc, st.spoiled = {}, false
    return out
end

-- ------------------------------------------------- the server compares the whole world (dev120)
--
-- This part only looks and writes logs. What is done about it since dev123 is further down
-- ("the server puts the world right").
--
-- After a floor starts, nothing but the spelunkers was ever compared. So a monster, crate
-- or block only one game has went unnoticed until somebody walked into it. Now each game
-- counts and hashes monsters, mounts, items, moving blocks and blocks, one kind every 20
-- frames, and says so with its next checksum (`g`). Where a player's differ from the
-- server's, the server asks for that kind (`ask`: 32 sums of its own, by hash) and the
-- player answers with the ones in the sums that differ (`ans`), so the server's log can
-- name them. Never by uid: those part with the first entity one game spawns alone.
--
-- What rides on a spelunker or a mount goes in as what it is and what carries it, because
-- where that is, is the spelunkers' own check. Blood, rubble and leaves are left out, and so
-- are the bubbles one can stand on: in room GJYD no two games ever had the same ones.
local look = {} -- the helpers, under one name

--- The kinds, in the order they take their turns. One this API has no mask for is left
--- out, and so it is on every game.
--- @return table[]
function look.kinds()
    local kinds = {}
    for _, kind in ipairs({ { "monsters", "MONSTER" }, { "mounts", "MOUNT" }, { "items", "ITEM" },
        { "moving blocks", "ACTIVEFLOOR" }, { "blocks", "FLOOR" } }) do
        local mask = MASK[kind[2]]
        if mask ~= nil then
            kinds[#kinds + 1] = { name = kind[1], mask = mask }
        end
    end
    return kinds
end
module.WORLD_STEP = 20 -- frames between two kinds
module.WORLD_ROWS = 28 -- in one part of an answer: a datagram
module.WORLD_PARTS = 5 -- of one answer
module.WORLD_SLOW_MS = 4 -- a kind that takes this long three times is looked at every fourth time only
module.WORLD_AGAIN = 8 -- checks: ...and so somebody who has not looked this time will before that
module.WORLD_STOP_MS = 14 -- ...and one that takes this long three times then, not at all

--- This floor's record, or a fresh one.
--- @return table
function look.state()
    local st = module.world
    if st == nil or st.seq ~= seq or st.epoch ~= Network.inputEpoch then
        st = { seq = seq, epoch = Network.inputEpoch, ring = {}, cost = {}, taken = 0,
            checks = {}, times = {}, apart = {}, bits = {}, mortal = {}, skip = {} }
        for _, name in ipairs({ "ITEM_BLOOD", "ITEM_RUBBLE", "ITEM_LEAF", "ACTIVEFLOOR_BUBBLE_PLATFORM" }) do
            local id = ENT_TYPE ~= nil and ENT_TYPE[name] or nil
            if id ~= nil then
                st.bits[id] = true
            end
        end
        module.world = st
    end
    return st
end

--- @return integer
function look.hash(kind, carrier, layer, x, y, hp)
    return mix(mix((kind << 32) ~ (carrier << 8) ~ layer)
        ~ ((hp & 0xFFFF) << 48 | (x & 0xFFFFFF) << 24 | (y & 0xFFFFFF)))
end

--- A block, in one number: it never moves.
--- @param layer integer? # 0 where there is none to tell
function look.pack(kind, x, y, layer)
    return ((layer or 0) & 0x7F) << 56 | (kind << 40) | ((math.floor(x * 10) & 0xFFFFF) << 20)
        | (math.floor(y * 10) & 0xFFFFF)
end

--- A place as the engine keeps it, in 32 bits: what is sent is exact.
--- @param x number
--- @return integer
function look.bits(x)
    return (string.unpack("<I4", string.pack("<f", x)))
end

--- @param n any
--- @return number? # nil: not one, or none a level has
function look.float(n)
    n = math.tointeger(n)
    if n == nil or n < 0 or n > 0xFFFFFFFF then
        return nil
    end
    local x = string.unpack("<f", string.pack("<I4", n))
    return math.abs(x) < 100000 and x or nil
end

--- The blocks this floor started with, off the sweep the floor's fingerprint makes anyway.
--- @param packs table<integer, integer> # uid -> look.pack
function module.keepBlocks(packs)
    module.blocks = nil
    if serverSlot() == nil and not (Network.serverWorld and module.refereed()) and not (observer and Network.isWorldHost())
        and not (module.serverComing ~= nil and module.serverComing()) then
        return
    end
    local kept = {}
    for _, uid in ipairs(get_entities_by(0, MASK.FLOOR, LAYER.BOTH)) do
        kept[uid] = packs[uid]
    end
    module.blocks = { seq = seq, epoch = Network.inputEpoch, packs = kept }
end

--- Blocks: only which are gone and which are new, against how the floor started.
function look.readBlocks(sample, st)
    local start = module.blocks
    if start == nil or start.seq ~= seq or start.epoch ~= Network.inputEpoch then
        error("the floor's blocks were not kept", 0)
    end
    local n, h, uids = 0, 0, get_entities_by(0, MASK.FLOOR, LAYER.BOTH)
    local new = {}
    for _, uid in ipairs(uids) do
        local pack = start.packs[uid]
        if pack == nil then
            local e = get_entity(uid)
            if e ~= nil then
                pack = look.pack(math.floor(e.type.id), e.x, e.y, math.floor(e.layer))
                new[#new + 1] = pack
            end
        end
        if pack ~= nil then
            n, h = n + 1, h + mix(pack)
        end
    end
    sample.n, sample.h = n, h & 0xFFFFFFFF
    local last = st.lastBlocks
    if last == nil or last.n ~= sample.n or last.h ~= sample.h then
        local rows, there, back = {}, {}, {}
        local function row(pack, carrier)
            local at = #rows
            rows[at + 1], rows[at + 2], rows[at + 3] = (pack >> 40) & 0xFFFF, carrier, pack >> 56
            rows[at + 4] = (((pack >> 20) & 0xFFFFF ~ 0x80000) - 0x80000) * 10
            rows[at + 5], rows[at + 6] = ((pack & 0xFFFFF ~ 0x80000) - 0x80000) * 10, 0
        end
        for _, uid in ipairs(uids) do
            there[uid] = true
        end
        for _, pack in ipairs(new) do
            back[pack] = (back[pack] or 0) + 1
        end
        for uid, pack in pairs(start.packs) do
            if not there[uid] then
                if (back[pack] or 0) > 0 then
                    back[pack] = back[pack] - 1 -- another one of the same is there: as it was
                else
                    row(pack, -1)
                end
            end
        end
        for _, pack in ipairs(new) do
            if back[pack] > 0 then
                back[pack] = back[pack] - 1
                row(pack, -2)
            end
        end
        last = { n = sample.n, h = sample.h, rows = rows }
        st.lastBlocks = last
    end
    sample.rows, sample.last = last.rows, #last.rows -- shared, and never written to
end

--- Every one of a kind: { type, what carries it (or 0), layer, x * 100, y * 100, health }.
function look.readGroup(group, sample, st)
    if group.mask == MASK.FLOOR then
        return look.readBlocks(sample, st)
    end
    local rows, at, n, h = sample.rows, 0, 0, 0
    local uids, xs, ys, skip = sample.uids, sample.xs, sample.ys, st.skip
    local party = MASK.PLAYER | MASK.MOUNT
    local gaitOf = Network.serverWorld and (group.mask == MASK.MONSTER or group.mask == MASK.MOUNT) and look.pause or nil
    local gaits = gaitOf ~= nil and {} or nil
    sample.gaits = gaits
    for _, uid in ipairs(get_entities_by(0, group.mask, LAYER.BOTH)) do
        local e = nil
        if not skip[uid] then -- what is left out costs nothing after the first time
            e = get_entity(uid)
        end
        local kind = e ~= nil and math.floor(e.type.id) or nil
        if kind ~= nil and st.bits[kind] then
            skip[uid] = true
        elseif kind ~= nil then
            local x, y, layer = get_position(uid)
            local carrier, over = 0, e.overlay
            if over ~= nil then
                carrier = math.floor(over.type.id)
                if over.type.search_flags & party ~= 0 then
                    x, y, layer = 0, 0, 0
                end
            end
            uids[n + 1], xs[n + 1], ys[n + 1] = uid, x, y
            if gaits ~= nil then
                gaits[n + 1] = gaitOf(e)
            end
            x, y, layer = math.floor(x * 100 + 0.5), math.floor(y * 100 + 0.5), math.floor(layer)
            if st.mortal[kind] == nil then -- not every type has any to read
                local ok, hp = pcall(function() return e.health end)
                st.mortal[kind] = ok and type(hp) == "number"
            end
            local hp = st.mortal[kind] and math.floor(e.health) or 0
            rows[at + 1], rows[at + 2], rows[at + 3] = kind, carrier, layer
            rows[at + 4], rows[at + 5], rows[at + 6] = x, y, hp
            at, n, h = at + 6, n + 1, h + look.hash(kind, carrier, layer, x, y, hp)
        end
    end
    sample.n, sample.h, sample.last = n, h & 0xFFFFFFFF, at
end

--- The gate, every frame: is it a kind's turn?
--- @param replaying boolean
function module.sampleWorld(replaying)
    if offset % module.WORLD_STEP ~= 0 or engagedScreen ~= SCREEN.LEVEL or (observer
            and not Network.isWorldHost()) or (not observer and serverSlot() == nil
            and not (Network.serverWorld and module.refereed())) then
        return
    end
    look.groups = look.groups or look.kinds()
    local group = look.groups[offset % CHECK_EVERY // module.WORLD_STEP]
    if group == nil then
        return
    end
    local st = look.state()
    local cost = st.cost[group.name]
    if cost == nil then
        cost = { slow = 0, stop = 0, worst = 0 }
        st.cost[group.name] = cost
    end
    if cost.stop >= 3 or (cost.slow >= 3 and offset // CHECK_EVERY % 4 ~= 0) then
        return -- the times that are left are the same ones on every game
    end
    local ring = st.ring[group.name] or {}
    st.ring[group.name] = ring
    local at = offset // CHECK_EVERY % 4 + 1
    local sample = ring[at]
    if sample == nil then
        sample = { rows = {}, uids = {}, xs = {}, ys = {} }
        ring[at] = sample
    end
    sample.f = nil
    if replaying then
        return -- not compared: a replay has no time to spare
    end
    local began = get_ms()
    local ok, why = pcall(look.readGroup, group, sample, st)
    local took = get_ms() - began
    st.taken, cost.worst = st.taken + 1, math.max(cost.worst, took)
    if ok then
        sample.f = offset
    elseif not st.failed then
        st.failed = true
        if DesyncLog ~= nil and DesyncLog.event ~= nil then
            DesyncLog.event("WORLD: the %s cannot be compared: %s", group.name, tostring(why))
        end
    end
    local said = nil
    if took >= module.WORLD_STOP_MS and cost.slow >= 3 then
        cost.stop = cost.stop + 1
        said = cost.stop == 3 and "not compared any more on this floor"
    elseif took >= module.WORLD_SLOW_MS then
        cost.slow = cost.slow + 1
        said = cost.slow == 3 and "compared only every fourth time from now on"
    end
    if said and DesyncLog ~= nil and DesyncLog.event ~= nil then
        DesyncLog.event("WORLD: the %s are %s, a look at them takes up to %d ms here", group.name, said, cost.worst)
    end
end

--- The kept sample of one kind at one frame.
--- @return table?
function look.sample(group, f)
    local st = module.world
    if st == nil or st.seq ~= seq or st.epoch ~= Network.inputEpoch or look.groups[group] == nil then
        return nil
    end
    local ring = st.ring[look.groups[group].name]
    local sample = ring ~= nil and ring[f // CHECK_EVERY % 4 + 1] or nil
    return sample ~= nil and sample.f == f and sample or nil
end

--- What goes with the checksum of frame `f`: { count, hash } of each kind since the one
--- before, -1 for one not taken. nil: none was.
--- @param f integer
--- @return integer[]?
function module.worldAt(f)
    if module.world == nil or look.groups == nil then
        return nil -- nobody looks in this room, or not before its server is there (dev125)
    end
    local out, any = {}, false
    for group = 1, #look.groups do
        local sample = look.sample(group, f - CHECK_EVERY + group * module.WORLD_STEP)
        out[2 * group - 1], out[2 * group] = sample ~= nil and sample.n or -1, sample ~= nil and sample.h or 0
        any = any or sample ~= nil
    end
    return any and out or nil
end

--- 32 sums over a sample's rows, by hash: two samples differ only in the sums whose rows do.
--- @param sample table
--- @return integer[]
function look.sums(sample)
    local sums, rows = {}, sample.rows
    for i = 1, 32 do
        sums[i] = 0
    end
    for at = 1, sample.last, 6 do
        local h = look.hash(rows[at], rows[at + 1], rows[at + 2], rows[at + 3], rows[at + 4], rows[at + 5])
        local i = (h & 31) + 1
        sums[i] = (sums[i] + (h >> 8)) & 0xFFFFFF
    end
    return sums
end

--- The rows of a sample in the sums `which` names (a bit each).
--- @return table[] # { kind, carrier, layer, x, y, hp }, and which of the sample's it is as `i`
function look.rows(sample, which)
    local out, rows = {}, sample.rows
    for at = 1, sample.last, 6 do
        local row = table.move(rows, at, at + 5, 1, {})
        if which & (1 << (look.hash(table.unpack(row)) & 31)) ~= 0 then
            row.i = at // 6 + 1
            out[#out + 1] = row
        end
    end
    return out
end

--- Is it still open whose world is right? None of those who have looked at this kind has what we
--- have, and somebody has not looked this time, but will soon: a slow game does every fourth time
--- only. With that one it may be all of them against us, or one alone.
--- @param st table
--- @param group integer
--- @param f integer
--- @param at table # serverChkAt's
--- @return boolean
function look.open(st, group, f, at)
    st.looked = st.looked or {}
    local waits, same = false, false
    for netSlot = 1, 4 do
        if at[netSlot] ~= nil and at.detail[netSlot] ~= nil then
            local theirs = at.detail[netSlot].g -- (nil: it has not looked at anything)
            theirs = type(theirs) == "table" and theirs or {}
            local n, key = math.tointeger(theirs[2 * group - 1]) or -1, netSlot .. ":" .. group
            if n >= 0 then
                st.looked[key] = f
                same = same or n == at.world[2 * group - 1] and math.tointeger(theirs[2 * group]) == at.world[2 * group]
            elseif st.looked[key] ~= nil and f - st.looked[key] < module.WORLD_AGAIN * CHECK_EVERY then
                waits = true
            end
        end
    end
    return waits and not same
end

--- The server, once a checksum is judged: each player's world against ours.
--- @param s integer
--- @param f integer
--- @param at table # serverChkAt's
function module.judgeWorld(s, f, at)
    if s ~= seq or type(at.world) ~= "table" or at.detail == nil then
        return
    end
    local st, open = look.state(), {}
    for group = 1, #look.groups do
        open[group] = at.world[2 * group - 1] >= 0 and look.open(st, group, f, at)
    end
    for netSlot = 1, 4 do
        local theirs = at[netSlot] ~= nil and at.detail[netSlot] ~= nil and at.detail[netSlot].g or nil
        for group = 1, type(theirs) == "table" and #look.groups or 0 do
            local n, h = math.tointeger(theirs[2 * group - 1]), math.tointeger(theirs[2 * group])
            local ours, key = at.world[2 * group - 1], netSlot .. ":" .. group
            if n ~= nil and n >= 0 and h ~= nil and ours >= 0 and not open[group] then
                st.checks[netSlot] = (st.checks[netSlot] or 0) + 1
                local same = n == ours and h == at.world[2 * group]
                if module.noteRound ~= nil then
                    module.noteRound(st, group, f - CHECK_EVERY + group * module.WORLD_STEP, netSlot, same,
                        at.sus ~= nil and at.sus[netSlot] == true)
                end
                if same then
                    st.apart[key] = nil
                else
                    module.worldApart(st, netSlot, group, f, ours, n)
                end
            end
        end
    end
end

--- ...and one kind of one player's is not the same. Said when it starts, and asked about
--- until it is answered: three times at most, and three times a floor. Where the server also
--- puts it right it goes on asking (module.asksOn).
function module.worldApart(st, netSlot, group, f, ours, theirs)
    local key, when = netSlot .. ":" .. group, f - CHECK_EVERY + group * module.WORLD_STEP
    st.times[key] = (st.times[key] or 0) + 1
    local apart = st.apart[key]
    if apart == nil then
        st.starts = st.starts or {}
        st.starts[key] = (st.starts[key] or 0) + 1
        apart = { tries = st.starts[key] > 3 and 3 or 0, told = st.starts[key] > 3 }
        st.apart[key] = apart
        if apart.tries == 0 and DesyncLog ~= nil and DesyncLog.event ~= nil then
            DesyncLog.event("WORLD at %d:%d: the %s on slot %d are not %s: %d here%s", seq, when, look.groups[group].name,
                netSlot, observer and "the server's" or "ours", ours, theirs ~= nil and ", " .. theirs .. " there" or "")
        end
    end
    local sample, asks = look.sample(group, when), nil
    if module.asksOn ~= nil then
        asks = module.asksOn(group, when)
    end
    if asks == nil then
        asks = apart.tries < 3
    end
    if sample ~= nil and asks then
        apart.tries, apart.f = apart.tries + 1, when
        Network.sendWorld({ k = "ask", s = seq, f = when, g = group, to = netSlot, b = look.sums(sample),
            r = EventSync ~= nil and EventSync.runToken or nil })
    end
end

--- A player: the relay has compared a kind of thing on every player's game. Ours goes for the
--- room, `of` have it otherwise, and `as` have the same. So this game does for that kind what a
--- simulation server's game does: it asks those that differ, and tells them what to do about it
--- once two looks in a row say the same. Who has the same is named, because where all the others
--- have a thing of it otherwise than we do, it is ours that is put right.
--- @param d { s: integer, f: integer, g: integer, to: integer, of: integer[], as: integer[], x: integer[]? }
--- @param originSlot integer
function module.onApart(d, originSlot)
    local m = look.mends()
    if originSlot ~= 0 or not module.refereed() or m == nil or math.tointeger(d.to) ~= Network.slot
        or not look.current(d) or type(d.of) ~= "table" or type(d["as"]) ~= "table" or look.groups == nil then
        return
    end
    local sample, st = look.sample(d.g, d.f), look.state()
    if sample == nil or d.f <= (m.heard[d.g] or 0) then
        return -- not looked at here then, or too long ago. Or the same word a second time
    end
    m.heard[d.g] = d.f
    local mute = {}
    for _, slot in ipairs(type(d.x) == "table" and d.x or {}) do
        mute[slot] = true
    end
    for _, slot in ipairs(d["as"]) do
        if module.mate(slot) then
            st.apart[slot .. ":" .. d.g] = nil
            module.noteRound(st, d.g, d.f, slot, true, false, mute[slot])
        end
    end
    local differ = {}
    for _, slot in ipairs(d.of) do
        if module.mate(slot) then
            module.noteRound(st, d.g, d.f, slot, false, false, mute[slot])
            differ[#differ + 1] = slot
        end
    end
    local at = d.f + CHECK_EVERY - d.g * module.WORLD_STEP -- the check it was seen at
    for _, slot in ipairs(differ) do
        local apart = st.apart[slot .. ":" .. d.g]
        if apart ~= nil and (apart.seen or 0) < d.f - CHECK_EVERY then
            st.apart[slot .. ":" .. d.g] = nil -- it was the same in between
        end
        module.worldApart(st, slot, d.g, at, sample.n, nil)
        st.apart[slot .. ":" .. d.g].seen = d.f
    end
end

--- Is this for the floor and the run we are on?
function look.current(d)
    return math.tointeger(d.s) == seq and math.tointeger(d.f) ~= nil and math.tointeger(d.g) ~= nil
        and not (EventSync ~= nil and EventSync.sameRun ~= nil and not EventSync.sameRun(d.r))
end

--- A player: the server, or the player whose game is right, asks which of a kind we had at a
--- frame, where its sums differ.
--- @param d table
--- @param originSlot integer
function module.onWorldAsk(d, originSlot)
    if observer or not active or (originSlot ~= serverSlot() and not module.mate(originSlot))
        or math.tointeger(d.to) ~= Network.slot or not look.current(d) or type(d.b) ~= "table" then
        return
    end
    local sample = look.sample(d.g, d.f)
    if sample == nil then
        return -- too long ago
    end
    local which = 0
    for i, sum in ipairs(look.sums(sample)) do
        if sum ~= math.tointeger(d.b[i]) then
            which = which | (1 << (i - 1))
        end
    end
    local rows = look.rows(sample, which)
    local blocks = look.groups[d.g].mask == MASK.FLOOR
    for from = 0, math.min(math.max(#rows - 1, 0), module.WORLD_ROWS * module.WORLD_PARTS - 1), module.WORLD_ROWS do
        local flat = {}
        for i = from + 1, math.min(#rows, from + module.WORLD_ROWS) do
            local row, at = rows[i], #flat
            flat[at + 1], flat[at + 2], flat[at + 3], flat[at + 4] = row[1], row[2], row[3], row[6]
            flat[at + 5] = blocks and row[4] or look.bits(sample.xs[row.i])
            flat[at + 6] = blocks and row[5] or look.bits(sample.ys[row.i])
        end
        Network.sendWorld({ k = "ans", s = seq, f = d.f, g = d.g, d = which, n = #rows, o = from, p = flat,
            to = module.mate(originSlot) and originSlot or nil, r = EventSync ~= nil and EventSync.runToken or nil })
    end
end

--- @param id integer
--- @return string
function look.name(id)
    return DesyncLog.entName ~= nil and DesyncLog.entName(id) or "type " .. id
end

--- One row, for the log.
function look.text(row)
    local carrier = row[2]
    if carrier > 0 and row[4] == 0 and row[5] == 0 then
        return "on " .. look.name(carrier)
    end
    return string.format("%.2f,%.2f", row[4] / 100, row[5] / 100)
        .. (row[3] ~= 0 and " L" .. row[3] or "") .. (row[6] ~= 0 and " hp" .. row[6] or "")
        .. (carrier > 0 and " on " .. look.name(carrier) or carrier == -1 and " gone"
            or carrier == -2 and " new" or "")
end

--- "TYPE x3, ..." of a list of rows, the most first.
function look.tally(rows)
    local counts, names = {}, {}
    for _, row in ipairs(rows) do
        local name = look.name(row[1])
        if counts[name] == nil then
            names[#names + 1] = name
        end
        counts[name] = (counts[name] or 0) + 1
    end
    table.sort(names, function(a, b)
        if counts[a] ~= counts[b] then
            return counts[a] > counts[b]
        end
        return a < b
    end)
    for i, name in ipairs(names) do
        names[i] = name .. " x" .. counts[name]
    end
    return #names > 0 and table.concat(names, ", ", 1, math.min(#names, 12)) or "none"
end

--- A row in one word: the same for the same thing on two games.
--- @return string
function look.key(row)
    return table.concat(row, ",", 1, 6)
end

--- What is left of `mine` and `theirs` once every row both have is taken out.
function look.left(mine, theirs)
    local count, a, b = {}, {}, {}
    local text = look.key
    for _, row in ipairs(theirs) do
        count[text(row)] = (count[text(row)] or 0) + 1
    end
    for _, row in ipairs(mine) do
        local k = text(row)
        if (count[k] or 0) > 0 then
            count[k] = count[k] - 1
        else
            a[#a + 1] = row
        end
    end
    for _, row in ipairs(theirs) do
        local k = text(row)
        if count[k] > 0 then
            count[k] = count[k] - 1
            b[#b + 1] = row
        end
    end
    return a, b
end

--- What differs, in words: the nearest of the same type is taken for the same thing.
--- @return string[] lines, boolean rounding # nothing but the last digit differs
function look.differ(mine, theirs)
    local said, rounding = {}, true
    for _, row in ipairs(mine) do
        local best, far = nil, nil
        for i, other in ipairs(theirs) do
            if other[1] == row[1] then
                local d = (row[4] - other[4]) ^ 2 + (row[5] - other[5]) ^ 2
                if far == nil or d < far then
                    best, far = i, d
                end
            end
        end
        local other = best ~= nil and table.remove(theirs, best) or nil
        if other == nil then
            said[#said + 1] = string.format("%s %s only here", look.name(row[1]), look.text(row))
            rounding = false
        else
            said[#said + 1] = string.format("%s %s here, %s there", look.name(row[1]), look.text(row), look.text(other))
            rounding = rounding and far <= 2 and row[2] == other[2] and row[3] == other[3] and row[6] == other[6]
        end
    end
    for _, row in ipairs(theirs) do
        said[#said + 1] = string.format("%s %s only there", look.name(row[1]), look.text(row))
        rounding = false
    end
    return said, rounding and #said > 0
end

--- One part of an answer, as rows again.
--- @param p table
--- @param blocks boolean
--- @return table[]? # like look.rows's, with the exact place as `x` and `y`. nil: none of ours
function look.unpack(p, blocks)
    local rows = {}
    if #p % 6 ~= 0 or #p > module.WORLD_ROWS * 6 then
        return nil
    end
    for at = 1, #p, 6 do
        local v = {}
        for i = 1, 6 do
            v[i] = math.tointeger(p[at + i - 1])
            if v[i] == nil then
                return nil
            end
        end
        local row = { v[1], v[2], v[3], v[5], v[6], v[4] }
        if not blocks then
            row.x, row.y = look.float(v[5]), look.float(v[6])
            if row.x == nil or row.y == nil then
                return nil
            end
            row[4], row[5] = math.floor(row.x * 100 + 0.5), math.floor(row.y * 100 + 0.5)
        end
        rows[#rows + 1] = row
    end
    return rows
end

--- The server, or the player who asked: a player's answer. It is written down once, and
--- decided on (module.onRound) where the room lets the world be put right.
--- @param d table
--- @param originSlot integer
function module.onWorldAnswer(d, originSlot)
    if not (observer or module.mate(originSlot)) or not inRoster(originSlot) or not look.current(d) or type(d.p) ~= "table"
        or math.tointeger(d.d) == nil or math.tointeger(d.n) == nil or math.tointeger(d.o) == nil
        or DesyncLog == nil then
        return
    end
    local st, sample = module.world, look.sample(d.g, d.f)
    local apart = st ~= nil and st.apart[originSlot .. ":" .. d.g] or nil
    if apart == nil or apart.f ~= d.f or sample == nil then
        return -- not one we are waiting for
    end
    local rows = look.unpack(d.p, look.groups[d.g].mask == MASK.FLOOR)
    if rows == nil then
        return
    end
    local whole = apart.whole
    if whole == nil or whole.f ~= d.f then
        whole = { f = d.f, parts = {}, rows = {} }
        apart.whole = whole
    end
    whole.parts[d.o] = rows
    local theirs, most = {}, math.min(d.n, module.WORLD_ROWS * module.WORLD_PARTS)
    for from = 0, math.max(most - 1, 0), module.WORLD_ROWS do
        local part = whole.parts[from]
        if part == nil or #part ~= math.min(module.WORLD_ROWS, most - from) then
            return -- not all of it yet
        end
        table.move(part, 1, #part, #theirs + 1, theirs)
    end
    apart.tries, apart.f, apart.whole = 3, nil, nil -- answered
    if module.onRound ~= nil then
        SafeCall("inputSync:onRound", module.onRound, st, d.g, d.f, originSlot, d.d, d.n <= #theirs and theirs or nil)
    end
    if apart.told then
        return
    end
    apart.told = true
    local text
    local mine = look.rows(sample, d.d)
    if d.n > #theirs then
        text = string.format("too many to tell apart: %d here (%s), %d there (the first %d: %s)",
            #mine, look.tally(mine), d.n, #theirs, look.tally(theirs))
    else
        local said, rounding = look.differ(look.left(mine, theirs))
        text = #said == 0 and "the same changes on both, so the floor did not start the same"
            or rounding and "only by a hundredth of a tile"
            or table.concat(said, "; ", 1, math.min(#said, 8))
                .. (#said > 8 and string.format("; and %d more", #said - 8) or "")
    end
    DesyncLog.event("  WORLD %d:%d slot %d %s: %s", seq, d.f, originSlot, look.groups[d.g].name, text)
end

--- A floor is left: one line on its dice and one on its world. Once.
function module.tellFloor()
    if DesyncLog == nil or DesyncLog.event == nil then
        return
    end
    local dice, st = module.dice, module.world
    if dice ~= nil and not dice.told and dice.frames > 0 then
        dice.told = true
        local said = {}
        for class = 0, 9 do
            if dice.between[class] ~= nil then
                said[#said + 1] = string.format("c%d on %d", class, dice.between[class])
            end
        end
        DesyncLog.event("DICE of floor %d: shared on %d frames%s", dice.seq, dice.frames,
            #said > 0 and ", and drawn from between two frames as well: " .. table.concat(said, ", ") or "")
    end
    if st == nil or st.told or st.taken == 0 then
        return
    end
    st.told = true
    local said = {}
    for netSlot = 1, 4 do
        if st.checks[netSlot] ~= nil then
            local apart = {}
            for group = 1, #look.groups do
                local times = st.times[netSlot .. ":" .. group]
                if times ~= nil then
                    apart[#apart + 1] = string.format("%s apart %d times", look.groups[group].name, times)
                end
            end
            said[#said + 1] = string.format("slot %d %s (of %d looks)", netSlot,
                #apart > 0 and table.concat(apart, ", ") or "the same", st.checks[netSlot])
        end
    end
    local cost = {}
    for _, group in ipairs(look.groups) do
        local c = st.cost[group.name]
        cost[#cost + 1] = c ~= nil and string.format("%s %d%s", group.name, c.worst,
            c.stop >= 3 and " (stopped)" or c.slow >= 3 and " (every fourth)" or "") or nil
    end
    DesyncLog.event("WORLD of floor %d: looked %d times, up to %s ms%s", st.seq, st.taken, table.concat(cost, ", "),
        #said > 0 and " | " .. table.concat(said, "; ") or "")
end

-- ------------------------------------------------- what happened to each spelunker
--
-- MEASUREMENT ONLY: nothing here changes what any machine does.
--
-- Room ZMAQ (dev104, 2-3): at 15:1800 the simulation server had spelunker 1 dead at
-- (8.96, 92.49) and both players had it alive with one health at (12.22, 94.35), riding
-- something. The check before, at 15:1680, had agreed, and no drill ran between them.
-- Three logs, and not a line in any of them about what happened to that spelunker in
-- those 120 frames, or on which frame. So every machine says, on the frame it happens,
-- when a spelunker's health, layer, mount or held thing changes, when it appears and
-- when it is gone: lined up by seq:offset, two machines' logs show the first frame
-- they part and what it was. Not during a rollback replay, which plays frames already
-- said. A floor's first sight of each is remembered and not said.
local journal = { seq = nil, last = {}, lines = 0 }
module.JOURNAL_LINES = 120 -- a floor
-- what a spelunker is attached to without riding it: floors (dev106)
local JOURNAL_NOT_RIDDEN = 0
pcall(function()
    JOURNAL_NOT_RIDDEN = (MASK.FLOOR or 0) | (MASK.ACTIVEFLOOR or 0)
end)

--- @param id integer
--- @return string
local function journalType(id)
    if id == 0 then
        return "nothing"
    end
    if DesyncLog ~= nil and DesyncLog.entName ~= nil then
        local ok, name = pcall(DesyncLog.entName, id)
        if ok and type(name) == "string" then
            return name
        end
    end
    return tostring(id)
end

function module.spelunkerJournal()
    if DesyncLog == nil or DesyncLog.event == nil then
        return
    end
    if Rollback ~= nil and Rollback.resimulating == true and Rollback.forwarding ~= true then
        return
    end
    -- A restart on 1-1 keeps the sequence number but gets a new roster table.
    if journal.seq ~= seq or journal.roster ~= coopSlots then
        journal.roster = coopSlots
        journal.seq, journal.last, journal.lines = seq, {}, 0
    end
    for coopIndex = 1, 4 do
        local netSlot = coopSlots[coopIndex]
        if netSlot ~= nil and not pastCutoff(goneSlots[netSlot]) then
            local now = { none = true }
            local player = get_player(coopIndex, false)
            if player ~= nil then
                pcall(function()
                    now.hp = math.floor(tonumber(player.health) or 0)
                    now.l = math.floor(tonumber(player.layer) or 0)
                    local ov = player.overlay
                    now.ov = ov ~= nil and math.floor(ov.type.id) or 0
                    if ov ~= nil and (ov.type.search_flags & JOURNAL_NOT_RIDDEN) ~= 0 then
                        -- a ledge it hangs from, a vine or a ladder it climbs: room XPUI's
                        -- server said `riding nothing -> FLOOR_GENERIC` 150 times in nine
                        -- floors, against 21 lines about health, layers and held things
                        now.ov = 0
                    end
                    local held = (player.holding_uid ~= nil and player.holding_uid >= 0)
                        and get_entity(player.holding_uid) or nil
                    now.ho = held ~= nil and math.floor(held.type.id) or 0
                    now.x, now.y = tonumber(player.x) or 0, tonumber(player.y) or 0
                    if ov ~= nil then
                        -- x and y are from what it is attached to while it is
                        local abs = player:get_absolute_position()
                        now.x, now.y = abs.x, abs.y
                    end
                    now.none = false
                end)
            end
            local was = journal.last[coopIndex]
            journal.last[coopIndex] = now
            if was ~= nil then
                local parts = {}
                if was.none ~= now.none then
                    if now.none and DesyncLog.traceDisappearance ~= nil then
                        DesyncLog.traceDisappearance(coopIndex, seq, offset)
                    end
                    parts[#parts + 1] = now.none and "gone (no entity)" or "here again"
                end
                if not now.none and not was.none then
                    if was.hp ~= now.hp then
                        parts[#parts + 1] = string.format("health %d -> %d", was.hp, now.hp)
                    end
                    if was.l ~= now.l then
                        parts[#parts + 1] = string.format("layer %d -> %d", was.l, now.l)
                    end
                    if was.ov ~= now.ov then
                        parts[#parts + 1] = string.format("riding %s -> %s", journalType(was.ov),
                            journalType(now.ov))
                    end
                    if was.ho ~= now.ho then
                        parts[#parts + 1] = string.format("holding %s -> %s", journalType(was.ho),
                            journalType(now.ho))
                    end
                end
                if #parts > 0 then
                    journal.lines = journal.lines + 1
                    if journal.lines <= module.JOURNAL_LINES then
                        local at = now.none and was or now
                        DesyncLog.event("SPELUNKER p%d at %d:%d: %s | at %.2f,%.2f%s", coopIndex,
                            seq, offset, table.concat(parts, ", "), at.x or 0, at.y or 0,
                            journal.lines == module.JOURNAL_LINES
                                and " (the last said on this floor)" or "")
                    end
                end
            end
        end
    end
end

-- What a correction can put right in place, and what it cannot: a spelunker that is
-- dead on one side, on the other layer, riding or holding something else, is a
-- different world in ways no field write makes good (the floor is resynced instead).
local CORE_SETTABLE = { "x", "y", "vx", "vy", "hp", "st", "ms", "b", "r" }
local CORE_STRUCTURAL = { "none", "l", "ov", "ho" }

--- A spelunker's record (coreRecord) with nobody alive in it: dead, or not there.
--- @param e table
--- @return boolean
function module.isBody(e)
    return e.none ~= nil or (tonumber(e.hp) or 1) <= 0
end

--- What differs between our record and the server's, in words, and the first thing
--- that cannot be put right in place (nil: all of it can). A body on both sides is
--- described like the rest, but no floor is restarted for the sake of one.
--- @param mine table?
--- @param theirs table
--- @return string[], string?
function module.describeCore(mine, theirs)
    local lines, structural = {}, nil
    for coopIndex = 1, 4 do
        local key = tostring(coopIndex)
        local a, b = mine ~= nil and mine[key] or nil, theirs[key]
        if b ~= nil then
            if a == nil then
                lines[#lines + 1] = string.format("p%d: not in our record", coopIndex)
                structural = structural or string.format("p%d is not in our record", coopIndex)
            else
                local bodies = module.isBody(a) and module.isBody(b)
                for _, f in ipairs(CORE_STRUCTURAL) do
                    if tostring(a[f]) ~= tostring(b[f]) then
                        lines[#lines + 1] = string.format("p%d %s: %s here, %s on the server",
                            coopIndex, f, tostring(a[f]), tostring(b[f]))
                        if not bodies then
                            structural = structural or string.format("p%d %s differs", coopIndex, f)
                        end
                    end
                end
                for _, f in ipairs(CORE_SETTABLE) do
                    if tostring(a[f]) ~= tostring(b[f]) then
                        lines[#lines + 1] = string.format("p%d %s: %s here, %s on the server",
                            coopIndex, f, tostring(a[f]), tostring(b[f]))
                    end
                end
            end
        end
    end
    return lines, structural
end

--- Put an entity somewhere, with what it carries and how it is drawn. Overlunky's
--- set_position means to take the camera along when it follows that entity, and sets it
--- TO the distance moved, which is the corner of the map (entity.cpp). So for the
--- length of the call the camera follows nobody; after it, it goes there by itself.
--- @param ent any
--- @param x number
--- @param y number
--- @return boolean
function module.putAt(ent, x, y)
    local camera, focus
    pcall(function()
        local follows = get_local_state().camera
        if follows.focused_entity_uid == ent.uid then
            camera, focus = follows, ent.uid
            camera.focused_entity_uid = -1
        end
    end)
    local ok = pcall(function() ent:set_position(x, y) end)
    if camera ~= nil then
        pcall(function() camera.focused_entity_uid = focus end)
    end
    return ok
end

--- Put the server's spelunkers in: position, speed, health, state and kit, for every
--- one it sent. Called on the frame the record is for, inside a replay. A spelunker
--- riding or held by something keeps its position: its x/y are relative to that
--- (coreRecord reads them as they are), and Overlunky's set_position leaves an entity
--- with an overlay alone -- the overlay, which no correction moves, is where it is.
--- @param theirs table
function module.applyCore(theirs)
    -- the kit below is the server's own at this frame: a difference applied from here on
    -- was measured on the world this replaces, and is not to be applied to it again
    for _, st in pairs({ module.supply, module.place }) do
        local made = {}
        for _, c in ipairs(st.made) do
            if c.at < offset then
                made[#made + 1] = c
            end
        end
        st.made = made
    end
    for coopIndex = 1, 4 do
        local e = theirs[tostring(coopIndex)]
        local player = (type(e) == "table" and e.none == nil) and get_player(coopIndex, false) or nil
        if player ~= nil then
            local x, y = tonumber(e.x), tonumber(e.y)
            if x ~= nil and y ~= nil then
                if not module.putAt(player, x, y) then
                    player.x, player.y = x, y
                end
            end
            pcall(function()
                player.velocityx = tonumber(e.vx) or player.velocityx
                player.velocityy = tonumber(e.vy) or player.velocityy
            end)
            pcall(function()
                if math.type(e.hp) == "integer" then
                    player.health = e.hp
                end
                if math.type(e.st) == "integer" then
                    player.state = e.st
                end
                if math.type(e.ms) == "integer" then
                    player.move_state = e.ms
                end
            end)
            pcall(function()
                if math.type(e.b) == "integer" then
                    player.inventory.bombs = e.b
                end
                if math.type(e.r) == "integer" then
                    player.inventory.ropes = e.r
                end
            end)
        end
    end
end

-- ------------------------------------------------- phase 3: guessing a peer's input

--- The input a peer last sent for this screen before `at`: the guess for frames not
--- here yet (they mostly hold what they were holding).
--- @param netSlot integer
--- @param at integer
--- @return integer
local function lastKnownInput(netSlot, at)
    local perSeq = inputBuf[netSlot] ~= nil and inputBuf[netSlot][seq] or nil
    if perSeq ~= nil then
        for f = at - 1, math.max(0, at - 240), -1 do
            local v = perSeq[f]
            if v ~= nil then
                return v
            end
        end
    end
    return 0
end

--- The first frame of this screen played on a guess for `netSlot` (nil: none).
--- @param netSlot integer
--- @return integer?
local function firstGuess(netSlot)
    local first = nil
    for f in pairs(predictBuf[netSlot] or {}) do
        if first == nil or f < first then
            first = f
        end
    end
    return first
end

--- Was any frame before `at` played on a guess not yet confirmed?
--- @param at integer
--- @return boolean
local function anyGuessBefore(at)
    if Rollback and Rollback.pendingCount and Rollback.pendingCount() > 0 then
        return true
    end
    for _, guesses in pairs(predictBuf) do
        for f in pairs(guesses) do
            if f < at then
                return true
            end
        end
    end
    return false
end

--- The first frame of this screen any guess stands on (nil: none).
--- @return integer?
function module.firstGuessedFrame()
    local first = nil
    for netSlot in pairs(predictBuf) do
        local f = firstGuess(netSlot)
        if f ~= nil and (first == nil or f < first) then
            first = f
        end
    end
    return first
end

--- At the end of a real update, offset names the NEXT frame. If we
--- already have its inputs a prediction checkpoint would be wasted.
function module.predictionNeeded()
    if observer or serverLink.guessBlocked or module.rollbackVeto() then
        return false
    end
    for _, slot in pairs(coopSlots) do
        if slot ~= Network.slot and not goneSlots[slot] then
            local buf = inputBuf[slot][seq]
            if buf == nil or buf[offset] == nil then
                return true
            end
        end
    end
    return false
end

--- May this frame be played on a guess for `netSlot` rather than waiting for it?
--- Only a player (the simulation server is the reference and never guesses), only
--- on a level (a transition is everyone's to finish together), never under a mod's
--- own menu, never for someone leaving, never further ahead than prediction allows,
--- and only when a checkpoint from before the first guess is kept to go back to.
--- @param netSlot integer
--- @return boolean
local function canGuess(netSlot)
    if observer or netSlot == Network.slot or serverLink.guessBlocked then
        return false
    end
    if Rollback == nil or Rollback.predictionFrames == nil then
        return false
    end
    local n = Rollback.predictionFrames()
    if n <= 0 or engagedScreen ~= SCREEN.LEVEL or menuSyncOn or modUiPauseWas then
        return false
    end
    if goneSlots[netSlot] ~= nil then
        return false
    end
    local from = module.firstGuessedFrame() or offset
    if offset - from + 1 > n then
        return false
    end
    return Rollback.canGoBackTo ~= nil and Rollback.canGoBackTo(seq, from, offset)
end

--- Play this frame on a guess for `netSlot` (a replay re-guesses from what it has
--- now: the input that arrived meanwhile is the better guess).
--- @param netSlot integer
local function guessInput(netSlot)
    predictBuf[netSlot] = predictBuf[netSlot] or {}
    predictBuf[netSlot][offset] = lastKnownInput(netSlot, offset)
end

--- This frame's input for `netSlot`: theirs, or else the guess it is played on.
--- @param netSlot integer
--- @return integer
local function inputAt(netSlot)
    local perSeq = inputBuf[netSlot][seq]
    local v = perSeq ~= nil and perSeq[offset] or nil
    if v ~= nil then
        return v
    end
    local guesses = predictBuf[netSlot]
    return guesses ~= nil and guesses[offset] or 0
end

--- Is any frame of this screen standing on a guess right now?
--- @return boolean
function module.guessing()
    return next(predictBuf) ~= nil and module.firstGuessedFrame() ~= nil
end

--- No more guesses on this screen: a screen change began on one (rollback.lua went
--- back to before it), and this screen is to be finished in plain lockstep.
function module.stopGuessing()
    serverLink.guessBlocked = true
end

--- Rollback went back to `from`: the guesses for frames from there on are for frames
--- that will be played again, waiting for the real inputs this time.
--- @param from integer
function module.forgetGuessesFrom(from)
    for _, guesses in pairs(predictBuf) do
        for f in pairs(guesses) do
            if f >= from then
                guesses[f] = nil
            end
        end
    end
    for key, d in pairs(deferredChecks) do
        if d.s == seq and d.f >= from then
            deferredChecks[key] = nil
        end
    end
end

--- The lockstep input delay this run negotiated, in 60 Hz sim frames. Recorded in
--- the desync-log header: it is sized once at run start from the room's two worst
--- pings, so a single bad sample is felt by everyone for the whole run, and it
--- appeared in no capture until now.
--- @return integer
function module.inputDelay()
    return INPUT_DELAY
end

function module.playerCount()
    local count = 0
    for _ in pairs(coopSlots) do
        count = count + 1
    end
    return count
end

--- The lowest network slot still IN the run (not departed), or nil if nobody is.
--- The authoritative world host is chosen by this: it is fixed at run start, and
--- when the player holding it leaves it has to move, or every remaining machine
--- keeps pointing at a slot that is no longer playing.
--- @return integer? # lowest surviving slot
function module.lowestActiveSlot()
    local lowest = nil
    for _, netSlot in pairs(coopSlots) do
        if goneSlots[netSlot] == nil and (lowest == nil or netSlot < lowest) then
            lowest = netSlot
        end
    end
    return lowest
end

--- Has this player left the run (player_left)? They will never say anything again
--- this run: nobody waits on them.
--- @param netSlot integer
--- @return boolean
function module.isGone(netSlot)
    return goneSlots[netSlot] ~= nil
end

--- Is the next floor built with this player? With one who has left since this screen began it is,
--- and what they had is dropped there.
--- @param netSlot integer
--- @return boolean
function module.isBuiltWith(netSlot)
    local gone = goneSlots[netSlot]
    return gone == nil or gone.seq >= seq
end

--- Players still present (not departed) — the denominator for a unanimous
--- restart vote, so a player who has left isn't waited on.
--- @return integer
function module.activePlayers()
    local count = 0
    for _, netSlot in pairs(coopSlots) do
        if goneSlots[netSlot] == nil then
            count = count + 1
        end
    end
    return count
end

--- Current level sequence and frame offset (diagnostics/tests).
--- @return integer, integer
function module.position()
    return seq, offset
end

--- The shared lockstep clock as "seq:offset" — identical on every peer, so it
--- anchors the desync log lines that align two machines' logs.
--- @return string
function module.simClock()
    return string.format("%d:%d", seq, offset)
end

--- Is this frame one the lockstep gate HELD? It returned true from PRE_UPDATE, so
--- the engine does not tick. Hosted update callbacks the engine still reaches
--- would run once per rendered frame. Determinism skips those on
--- such a frame (see simulatedOnly in determinism.lua): for the mod's logic it does
--- not exist, and how many of them a machine sees depends on its network.
--- @return boolean
function module.heldFrame()
    return heldNow
end

--- The immutable recorded local input for a frame offset (diagnostics/tests).
--- @param frameOffset integer
--- @return integer?
function module.recordedInput(frameOffset)
    local mine = (inputBuf[Network.slot] or {})[seq]
    return mine and mine[frameOffset] or nil
end

--- Hard-realign the lockstep sequence for a floor resync. Machines that have
--- drifted onto different screens (one entered the exit door in ITS world,
--- the other never saw that) hold different sequence numbers and deadlock
--- waiting for each other; the resync warp hands every machine the SAME
--- number (picked above everyone's current one), so the regenerated floor
--- engages as one agreed sequence everywhere. Old input history is dropped —
--- it belongs to abandoned, divergent timelines.
--- @param newSeq integer
--- @param played integer? # frames of screen `newSeq`, a level just left (ServerReturn)
function module.rebase(newSeq, played)
    if not active then
        return
    end
    seq = math.floor(newSeq)
    engaged = false
    awaitLoadBoundary = true -- the resync warp is coming; don't engage before it
    offset = 0
    if played ~= nil then
        offset, engagedScreen = played, SCREEN.LEVEL -- what pastCutoff asks of the screen behind
    end
    myRecorded = -1
    stallStartMs = nil
    checksums = {}
    desyncReported = false
    desyncStreak = 0
    mismatchLines = 0
    lastInjected = nil
    myModValue = nil
    module.menuHere = nil -- (menuEarly can have what others have pressed on the new floor already)
    -- the floor we're resyncing away from is abandoned; its digests are stale
    myFloorDigest = nil
    hostFloorDigests = {}
    floorMismatchSeq = nil
    runMismatchSeq = nil
    module.modSizeMismatchSeq = nil
    floorDesyncUntil = 0
    for netSlot in pairs(inputBuf) do
        inputBuf[netSlot] = {}
    end
    -- Drop every peer's last-known sequence: it belongs to the abandoned,
    -- divergent timeline we're warping away from. Left stale, stallDesyncRole
    -- would read those old numbers against the fresh rebased seq the instant
    -- the next stall timer trips and fire a SECOND resync on top of this one
    -- (or misclassify ahead/behind), turning one recovery into a warp loop.
    remoteLastSeq = {}
    remoteLastRxMs = {}
    remoteHeldMs = {}
    dbgf("lockstep rebased to sequence %d", seq)
end

--- What comes of this player's input from here on is kept: they come in at the next door, and
--- the relay decides it until they are there (src/joins.lua).
--- @param netSlot integer
function module.hear(netSlot)
    if active and netSlot ~= Network.slot then
        inputBuf[netSlot] = inputBuf[netSlot] or {}
    end
end

--- The floor about to load has this player in it, as this spelunker: new in the run, or back.
--- @param netSlot integer
--- @param coopIndex integer
function module.letIn(netSlot, coopIndex)
    module.hear(netSlot)
    coopSlots[coopIndex] = netSlot
    goneSlots[netSlot], droppedKit[netSlot] = nil, nil
    playersSpawned = false -- (the engine builds the party anew at every load; this looks after it)
end

--- Classify a long stall. nil = ordinary latency. "behind" = a live peer is
--- running on a HIGHER sequence (they advanced through a door we never saw).
--- "ahead" = live peers are stuck below ours (WE advanced; we know where the
--- stuck floor's exit leads). A peer that is merely loading is silent, and a
--- peer on our own sequence is just lag — neither classifies. Nor does a peer
--- whose packets say its sim is HELD: it is still on its old sequence because a
--- load, a fade or a content mod's own pause is holding it, not because it went
--- somewhere else. hdmod's tutorial opens a story journal on every floor and
--- freezes the game until that player closes it; whoever closes first waits on
--- the other, and that wait used to read as "stuck below us" after 4 s -- a resync
--- warp nobody needed, which then landed inside the other player's open journal.
--- And with a late player's input decided by the relay (dev127) the others may well be a
--- screen ahead when a connection comes back: that game has everybody's input and only has
--- to play on. So for a game that heard nothing the time counts from when it hears again.
--- @return "ahead"|"behind"|nil
function module.stallDesyncRole()
    if stallStartMs == nil or get_ms() - stallStartMs < 4000
        or (Network.lateInputs and get_ms() - (module.backMs or 0) < 4000) then
        return nil
    end
    local anyAhead, anyBehind = false, false
    for _, netSlot in pairs(coopSlots) do
        if netSlot ~= Network.slot and goneSlots[netSlot] == nil then
            local theirSeq = remoteLastSeq[netSlot]
            local lastRx = remoteLastRxMs[netSlot]
            local heldAt = remoteHeldMs[netSlot]
            local held = heldAt ~= nil and get_ms() - heldAt < HELD_GRACE_MS
            if theirSeq ~= nil and theirSeq ~= seq and not held
                and lastRx ~= nil and get_ms() - lastRx < 2000 then
                if theirSeq > seq then
                    anyBehind = true -- someone is past us
                else
                    anyAhead = true -- someone is stuck below us
                end
            end
        end
    end
    if anyBehind then
        return "behind"
    end
    if anyAhead then
        return "ahead"
    end
    return nil
end

-- ------------------------------------------------- a game that is wrong takes the right spelunkers (dev121)
--
-- A correction used to be an answer about a frame long played past. What could be put
-- right was a difference: so many bombs, so many tiles. A spelunker dead on one game
-- alone is no difference to add, nor is a curse, poison that ticks, a held thing, or one
-- that hangs on to something; those stayed wrong until the door, or longer.
--
-- With `takev=1` in run_start the wrong game looks at a frame that has not come yet. It
-- picks one just ahead (`want`), the right game writes down its spelunkers ON that frame,
-- and the wrong one waits there until it has them (`have`), makes its own the same and
-- plays on. Both then play that frame from the same spelunkers, so nothing old is ever put
-- on top of something newer. The wait is as long as the server is behind plus the trip
-- there and back, once for each repair. Nobody else does anything but wait with it, as for
-- any late input, and a game that is right is only read.
--
-- Who is wrong is the simulation server's to say, at its checks (module.judgeTakes):
--   life   alive on one game and dead on another: what more of the games have, the server
--          one of them, and alive where they are even. At the first check.
--   kit    a curse, poison, power-ups or the held thing: the server's, unless two players
--          or more all agree on something else. At two checks in a row.
--   place  where it is, how it moves or what it rides, at two checks in a row where a
--          distance (dev119) is not what is wrong, and at three where it was tried.
-- A player that is wrong is told (`take`) and takes from the server. A server that is wrong
-- takes from a player that is not, instead of leaving the run. Everyone dead on one game
-- does not wait for a check: the engine is about to end the run there (`out`).
--
-- Between two players the relay says who is wrong and whose are right (dev130, module.mate,
-- Referee.repair in server/referee.py), and `out` ends there. The rest is the same.
--
-- The frame is always the player's to pick, and between two players the wrong one's. A frame
-- it has sent no input for yet is ahead of every other game, because they live on that input.
-- One thing breaks that since dev127: the relay decides the input of a player whose packets
-- stopped, so the others may be past it. A server says so (`late`), and is asked for another.
-- A player names a frame of its own then, by the same rule the other way round.
--
-- While a player's game waits for spelunkers, everybody waits a few frames later. So it does
-- not wait for a game that is not heard from (TAKE_DEAF_MS): that is what dev127 was for.
--
-- It makes spelunkers the same, not the world around them. A held thing is dropped, or
-- picked up where one lies about; none is made. What cannot be done is said in the log.
-- One thing around them goes along since dev122: who dies in co-op leaves a bag with its
-- bombs and ropes, and a death one game alone had left one there alone. In room GJYD the
-- one brought back stood on it and went from 2 and 2 to 4 and 4; anybody passing by would
-- have. So the bags of that frame come with the spelunkers (`b`), and are made the same.
-- After three in a row that did not hold, nothing more is taken for that reason until a
-- check finds it right again, and what was done before dev121 is done instead.

module.TAKE_TRIES = 3
module.TAKE_TELLS = 6 -- times a player is told without its asking for anything
module.TAKE_WAIT_MS = 2500 -- held at the frame for an answer
module.TAKE_LIFE_MS = 6000 -- ...and all told
module.TAKE_ASK_MS = 100 -- between two times of asking
module.TAKE_DEAF_MS = 200 -- held at the frame while no packet of the player asked comes
module.TAKE_AFTER = 150 -- frames after a life was changed in which something may still come of it
module.TAKE_AFTER_DEATH = 40 -- and when to ask what the one that had to die here left there
module.TAKE_BAGS = 8 -- in one answer
module.WIPE_OUT = 15 -- frames after the last one died that a player says so
module.WIPE_JUDGE = 10 -- ...that the server waits for the other players to say the same
module.WIPE_OURS = 36 -- ...after which a server on which everyone died looks at the others

local take = {}

--- This floor's record, or a fresh one. nil: this run has no such thing, or no level is on.
--- @return table?
function take.state()
    if not Network.serverTakes or not active or not engaged or engagedScreen ~= SCREEN.LEVEL then
        return nil
    end
    local st = module.take
    if st == nil or st.seq ~= seq or st.epoch ~= Network.inputEpoch then
        -- at: the frame spelunkers were last taken on; nothing about one before it counts
        st = { seq = seq, epoch = Network.inputEpoch, at = 0, n = 0, give = {}, made = {},
            asked = {}, tries = {}, told = {}, outs = {} }
        module.take = st
    end
    return st
end

function take.say(fmt, ...)
    if DesyncLog ~= nil and DesyncLog.event ~= nil then
        DesyncLog.event(fmt, ...)
    end
end

--- @param id integer
--- @return string
function take.name(id)
    if id == 0 then
        return "nothing"
    end
    local ok, name = pcall(DesyncLog.entName, id)
    return ok and type(name) == "string" and name or tostring(id)
end

--- The power-ups there are, as set of types: what else the engine keeps with them is left.
--- @return table
function take.kinds()
    if take.powers == nil then
        take.powers = {}
        for name, id in pairs(ENT_TYPE) do
            if type(name) == "string" and name:find("^ITEM_POWERUP_") and math.type(id) == "integer" then
                take.powers[id] = true
            end
        end
    end
    return take.powers
end

--- @param player any
--- @return integer[] # sorted
function take.powersOf(player)
    local out = {}
    for _, id in pairs(player:get_powerups()) do
        id = math.tointeger(id)
        if take.kinds()[id] then
            out[#out + 1] = id
        end
    end
    table.sort(out)
    return out
end

--- @param player any
--- @return integer # the type of what it holds, 0 for nothing
function take.heldBy(player)
    local uid = player.holding_uid
    local held = uid ~= nil and uid >= 0 and get_entity(uid) or nil
    return held ~= nil and math.tointeger(held.type.id) or 0
end

--- One spelunker, whole. Dead: { 0, time of death }. Alive: { health, layer, x, y, speed x,
--- speed y, state, what it is on, whether that moves it (1, 0), bombs, ropes, cursed (1, 0),
--- poison, held type, power-ups... }. x and y are the mount's when it rides one.
--- @param coopIndex integer
--- @return table
function take.read(coopIndex)
    local player = get_player(coopIndex, false)
    if player == nil or player.health <= 0 then
        return { 0, math.tointeger(get_local_state().items.player_inventory[coopIndex].time_of_death) or 0 }
    end
    local on, mover = player.overlay, carrier(player)
    local at, by = mover or player:get_absolute_position(), mover or player
    local row = { math.tointeger(player.health), math.tointeger(player.layer), exact(at.x), exact(at.y),
        exact(by.velocityx), exact(by.velocityy), math.tointeger(player.state),
        on ~= nil and math.tointeger(on.type.id) or 0, mover ~= nil and 1 or 0,
        math.tointeger(player.inventory.bombs), math.tointeger(player.inventory.ropes),
        player:is_cursed() and 1 or 0, math.tointeger(player.poison_tick_timer), take.heldBy(player) }
    for _, id in ipairs(take.powersOf(player)) do
        row[#row + 1] = id
    end
    return row
end

--- Is this one spelunker as take.read writes it?
--- @param w any
--- @return boolean
function take.valid(w)
    if type(w) ~= "table" or #w > 48 or math.type(w[1]) ~= "integer" or w[1] < 0 or w[1] > 255 then
        return false
    end
    if w[1] == 0 then
        return #w == 2 and math.type(w[2]) == "integer" and w[2] >= 0
    end
    if #w < 14 or (w[2] ~= 0 and w[2] ~= 1) then
        return false
    end
    for i = 3, #w do
        local n = w[i]
        if i <= 6 then
            n = tonumber(n)
        elseif math.type(n) ~= "integer" then
            return false
        end
        if n == nil or not (math.abs(n) < 1000000) then
            return false
        end
    end
    for i = 15, #w do
        if not take.kinds()[w[i]] then
            return false
        end
    end
    return w[10] >= 0 and w[10] <= 255 and w[11] >= 0 and w[11] <= 255
end

--- Every roster spelunker still in the run, by co-op index: one that cannot be read is left out.
--- @return table
function take.record()
    local rec = {}
    for coopIndex = 1, 4 do
        local netSlot = coopSlots[coopIndex]
        if netSlot ~= nil and not pastCutoff(goneSlots[netSlot]) then
            local ok, row = pcall(take.read, coopIndex)
            if ok and take.valid(row) then
                rec[tostring(coopIndex)] = row
            end
        end
    end
    return rec
end

--- On a frame that is judged, and with the checksum: { 0 } for each dead spelunker,
--- { 1, cursed, poison, held type, power-ups folded } for each living one.
--- @return table?
function module.sampleConditions()
    local judge = module.judgeSlot() -- nil on a server's own game
    if engagedScreen ~= SCREEN.LEVEL or (judge ~= 0 and take.state() == nil)
        or (observer and not Network.isWorldHost()) or (not observer and judge == nil) then
        return nil
    end
    local out = {}
    for key, w in pairs(take.record()) do
        if w[1] == 0 then
            out[key] = { 0 }
        else
            local fold = 0
            for i = 15, #w do
                fold = (fold * 31 + w[i]) % 2147483647
            end
            out[key] = { 1, w[12], w[13], w[14], fold }
        end
    end
    return out
end

--- @param v any
--- @return boolean
function take.validCondition(v)
    if type(v) ~= "table" or (v[1] ~= 0 and v[1] ~= 1) then
        return false
    end
    for i = 2, v[1] == 1 and 5 or 1 do
        if math.type(v[i]) ~= "integer" then
            return false
        end
    end
    return true
end

--- Something solid where a spelunker would stand?
--- @return boolean
function take.clear(x, y, layer)
    local ok, clear = pcall(function()
        local box = AABB:new(x - 0.15, y + 0.2, x + 0.15, y - 0.3)
        for _, uid in ipairs(get_entities_overlapping_hitbox(0, MASK.FLOOR | MASK.ACTIVEFLOOR, box, layer)) do
            local there = get_entity(uid)
            if there ~= nil and test_flag(there.flags, ENT_FLAG.SOLID) then
                return false
            end
        end
        return true
    end)
    return ok and clear
end

--- Where to bring one back: where the other game has it, beside someone alive here, or
--- the nearest place that is free.
--- @return number, number, integer
function take.spot(coopIndex, w)
    local x, y, layer = tonumber(w[3]) + 0.0, tonumber(w[4]) + 0.0, w[2]
    if take.clear(x, y, layer) then
        return x, y, layer
    end
    for other = 1, 4 do
        local mate = other ~= coopIndex and coopSlots[other] ~= nil and get_player(other, false) or nil
        if mate ~= nil and mate.health > 0 then
            local at = mate:get_absolute_position()
            return at.x, at.y, mate.layer
        end
    end
    for away = 1, 3 do
        for _, by in ipairs({ { 0, 1 }, { -1, 0 }, { 1, 0 }, { 0, -1 } }) do
            if take.clear(x + by[1] * away, y + by[2] * away, layer) then
                return x + by[1] * away, y + by[2] * away, layer
            end
        end
    end
    return x, y, layer
end

--- Bring a dead one back, as a coffin does: the engine's own call, from the inventory. What
--- the inventory says it carried is what the floor began with, so that is emptied first.
--- The ghost it may have left is the engine's to remove (Overlunky: "automatically").
--- @return any, string? # the living one, or why there is none
function take.revive(coopIndex, w)
    local inv = get_local_state().items.player_inventory[coopIndex]
    local body = get_player(coopIndex, false)
    local x, y, layer = take.spot(coopIndex, w)
    inv.health, inv.time_of_death = w[1], 0
    inv.bombs, inv.ropes = w[10], w[11]
    inv.held_item, inv.mount_type = 0, 0
    pcall(function()
        inv.cursed, inv.poison_tick_timer = false, -1
        for i = 1, 30 do
            inv.acquired_powerups[i] = 0
        end
    end)
    spawn_player(coopIndex, x, y, layer)
    local player = get_player(coopIndex, false)
    if player == nil or player.health <= 0 or (body ~= nil and body.uid == player.uid) then
        return nil, "could not be brought back"
    end
    if body ~= nil then
        -- no game it did not die on has a body there. Not destroyed: the engine may hold on
        -- to a player's entity (see hidePlayerEntity)
        pcall(function()
            body.flags = set_flag(set_flag(set_flag(body.flags, ENT_FLAG.INVISIBLE),
                ENT_FLAG.PASSES_THROUGH_EVERYTHING), ENT_FLAG.NO_GRAVITY)
            body.velocityx, body.velocityy = 0, 0
        end)
    end
    pcall(function() -- its owner's character, as engage() paints it
        local char = EventSync.characterFor(coopSlots[coopIndex])
        if char ~= nil then
            player:set_texture(get_type(char).texture)
        end
    end)
    return player
end

--- The nearest thing of a type that lies about, to be picked up.
--- @return any
function take.loose(kind, player)
    local best, near = nil, nil
    local here = player:get_absolute_position()
    for _, uid in ipairs(get_entities_by(kind, MASK.ITEM, player.layer)) do
        local e = get_entity(uid)
        if e ~= nil and e.overlay == nil and (e.type.search_flags & MASK.ITEM) ~= 0
            and test_flag(e.flags, ENT_FLAG.PICKUPABLE) and not test_flag(e.flags, ENT_FLAG.SHOP_ITEM) then
            local away = (e.x - here.x) ^ 2 + (e.y - here.y) ^ 2
            if near == nil or away < near then
                best, near = e, away
            end
        end
    end
    return best
end

--- The bags with a dead spelunker's bombs and ropes that lie on this floor, and their uids:
--- { layer, x, y, speed x, speed y, bombs, ropes } each.
--- @return table[], integer[]
function take.bags()
    local rows, uids = {}, {}
    local kind = ENT_TYPE.ITEM_PICKUP_PLAYERBAG
    for _, uid in ipairs(kind ~= nil and get_entities_by(kind, MASK.ANY, LAYER.BOTH) or {}) do
        local bag = get_entity(uid)
        -- (a count is one signed byte there: more than 127 reads as less than none)
        if bag ~= nil and bag.overlay == nil and #rows < module.TAKE_BAGS and bag.bombs >= 0 and bag.ropes >= 0
            and math.abs(bag.x) < 100000 and math.abs(bag.y) < 100000 then
            rows[#rows + 1] = { math.tointeger(bag.layer), exact(bag.x), exact(bag.y), exact(bag.velocityx),
                exact(bag.velocityy), math.tointeger(bag.bombs), math.tointeger(bag.ropes) }
            uids[#rows] = uid
        end
    end
    return rows, uids
end

--- @param b any # what another game says its bags are (nil: it has none)
--- @return boolean
function take.validBags(b)
    if b == nil then
        return true
    end
    if type(b) ~= "table" or #b > module.TAKE_BAGS then
        return false
    end
    for _, w in ipairs(b) do
        if type(w) ~= "table" or #w ~= 7 or (w[1] ~= 0 and w[1] ~= 1) then
            return false
        end
        for i = 2, 7 do
            local n = w[i]
            if i <= 5 then
                n = tonumber(n)
            elseif math.type(n) ~= "integer" or n < 0 then
                return false
            end
            if n == nil or not (math.abs(n) < 1000000) then
                return false
            end
        end
    end
    return true
end

--- Make the bags what the other game has: one it has not goes, one it has comes.
--- @param there table[] # take.bags's
--- @param lines string[] # what was done
--- @param whyNot string[] # what was not
--- @param some boolean # they come with some of the spelunkers only: none is made here
function take.putBags(there, lines, whyNot, some)
    local here, uids = take.bags()
    if #here >= module.TAKE_BAGS or #there >= module.TAKE_BAGS then
        return -- maybe not all of them
    end
    local function text(w)
        return string.format("a bag of %d bombs and %d ropes at %.2f,%.2f", w[6], w[7], tonumber(w[2]), tonumber(w[3]))
    end
    local missing = {}
    for _, w in ipairs(there) do
        -- the nearest with the same in it is the same one
        local best, near = nil, nil
        for i, h in pairs(here) do
            local away = (tonumber(h[2]) - tonumber(w[2])) ^ 2 + (tonumber(h[3]) - tonumber(w[3])) ^ 2
            if h[1] == w[1] and h[6] == w[6] and h[7] == w[7] and away < 1 and (near == nil or away < near) then
                best, near = i, away
            end
        end
        if best == nil then
            missing[#missing + 1] = w
        else
            here[best] = nil
        end
    end
    for i, h in pairs(here) do
        get_entity(uids[i]):destroy()
        lines[#lines + 1] = text(h) .. " is gone"
    end
    for _, w in ipairs(some and {} or missing) do
        local uid = spawn_entity(ENT_TYPE.ITEM_PICKUP_PLAYERBAG, tonumber(w[2]), tonumber(w[3]), w[1],
            tonumber(w[4]), tonumber(w[5]))
        local bag = get_entity(uid)
        if bag ~= nil and bag.type.id == ENT_TYPE.ITEM_PICKUP_PLAYERBAG then
            bag.bombs, bag.ropes = w[6], w[7]
            lines[#lines + 1] = text(w) .. " is here too"
        else
            whyNot[#whyNot + 1] = text(w) .. " could not be made"
        end
    end
end

--- The parts of a living spelunker, each made the same on its own: one the engine refuses
--- does not keep the others from it. Each writes only what differs, and returns what it
--- did, or nil and why not (nil, nil: nothing to do).
take.parts = {
    function(player, w) -- health, bombs and ropes
        local inv, out = player.inventory, {}
        for _, v in ipairs({ { player, "health", w[1] }, { inv, "bombs", w[10] }, { inv, "ropes", w[11] } }) do
            local was = v[1][v[2]]
            if was ~= v[3] then
                v[1][v[2]] = v[3]
                out[#out + 1] = string.format("%s %s -> %s", v[2], tostring(was), tostring(v[3]))
            end
        end
        return #out > 0 and table.concat(out, ", ") or nil
    end,
    function(player, w) -- a curse
        local on = w[12] == 1
        if player:is_cursed() ~= on then
            player:set_cursed(on, true)
            return on and "cursed" or "not cursed any more"
        end
    end,
    function(player, w) -- poison. Overlunky's poison() sets it for everything in the game
        local was = player.poison_tick_timer
        if was ~= w[13] then
            player.poison_tick_timer = w[13]
            return string.format("poison %d -> %d", was, w[13])
        end
    end,
    function(player, w) -- power-ups
        local has, want, out = {}, {}, {}
        for i = 15, #w do
            want[w[i]] = true
        end
        for _, id in ipairs(take.powersOf(player)) do
            has[id] = true
            if not want[id] then
                player:remove_powerup(id)
                out[#out + 1] = "loses " .. take.name(id)
            end
        end
        for i = 15, #w do
            if not has[w[i]] then
                player:give_powerup(w[i])
                out[#out + 1] = "has " .. take.name(w[i])
            end
        end
        return #out > 0 and table.concat(out, ", ") or nil
    end,
    function(player, w) -- what it holds
        local has = take.heldBy(player)
        if has == w[14] then
            return nil
        end
        local item = nil
        if w[14] ~= 0 then
            item = take.loose(w[14], player)
            if item == nil then
                return nil, string.format("holds %s there, and there is none to pick up here", take.name(w[14]))
            end
        end
        if has ~= 0 then
            player:drop()
        end
        if item ~= nil then
            player:pick_up(item)
        end
        return string.format("holds %s, not %s", take.name(w[14]), take.name(has))
    end,
    function(player, w) -- where it is, and how it moves
        local on = player.overlay ~= nil and math.tointeger(player.overlay.type.id) or 0
        if on ~= w[8] then
            return nil, string.format("rides %s here and %s there", take.name(on), take.name(w[8]))
        end
        local mover = carrier(player)
        if mover == nil or w[9] ~= 1 then
            return nil, "holds on to something"
        end
        local out = {}
        if player.layer ~= w[2] then
            if on ~= 0 then
                return nil, "rides on another layer" -- eventSync's rule: never a rider
            end
            player:set_layer(w[2])
            out[#out + 1] = "on layer " .. w[2]
        end
        local x, y, vx, vy = tonumber(w[3]), tonumber(w[4]), tonumber(w[5]), tonumber(w[6])
        local wasX, wasY = mover.x, mover.y
        if wasX ~= x or wasY ~= y then
            if not module.roomFor(mover, w[2], x - wasX, y - wasY)
                or (on ~= 0 and not module.roomFor(player, w[2], x - wasX, y - wasY)) then
                return #out > 0 and out[1] or nil, "would stand in something solid"
            end
            module.putAt(mover, x, y)
            if math.abs(x - wasX) > module.PLACE_NEAR or math.abs(y - wasY) > module.PLACE_NEAR then
                out[#out + 1] = string.format("%.2f,%.2f -> %.2f,%.2f", wasX, wasY, x, y)
            end
        end
        if mover.velocityx ~= vx or mover.velocityy ~= vy then
            mover.velocityx, mover.velocityy = vx, vy
        end
        return #out > 0 and table.concat(out, ", ") or nil
    end,
}

--- Make one spelunker what the other game has.
--- @param coopIndex integer
--- @param w table # take.read's
--- @param lines string[] # what was done
--- @param whyNot string[] # what was not
function take.put(coopIndex, w, lines, whyNot)
    local who = "p" .. coopIndex .. " "
    local player = get_player(coopIndex, false)
    local alive = player ~= nil and player.health > 0
    if alive and (player.state == CHAR_STATE.ENTERING or player.state == CHAR_STATE.LOADING
        or player.state == CHAR_STATE.EXITING) then
        whyNot[#whyNot + 1] = who .. "is on its way out"
        return
    end
    if w[1] == 0 then
        if alive then
            -- not to come straight back: dead there is dead for good
            pcall(function()
                for _, id in ipairs(take.powersOf(player)) do
                    if id == ENT_TYPE.ITEM_POWERUP_ANKH then
                        player:remove_powerup(id)
                    end
                end
            end)
            -- what it left there comes with the bags; the engine would make another one here
            player.inventory.bombs, player.inventory.ropes = 0, 0
            player.health = 0
            player:kill(false, nil) -- not destroy(): see where the gate finishes a wipe
            lines[#lines + 1] = who .. "dies here too"
        end
        -- who comes out of the next coffin
        local inv = get_local_state().items.player_inventory[coopIndex]
        if w[2] > 0 and inv.time_of_death ~= w[2] then
            inv.time_of_death = w[2]
        end
        return
    end
    if not alive then
        local why
        player, why = take.revive(coopIndex, w)
        if player == nil then
            whyNot[#whyNot + 1] = who .. why
            return
        end
        local at = player:get_absolute_position()
        lines[#lines + 1] = string.format("%sbrought back at %.2f,%.2f", who, at.x, at.y)
    end
    for i, part in ipairs(take.parts) do
        local ok, did, why = pcall(part, player, w)
        if not ok then
            did, why = nil, string.format("part %d failed: %s", i, tostring(did))
        end
        if did ~= nil then
            lines[#lines + 1] = who .. did
        end
        if why ~= nil then
            whyNot[#whyNot + 1] = who .. why
        end
    end
end

--- All of them. Bringing one back rolls dice, on this game alone: every stream is put
--- back as this frame's roll left it.
--- @param p table # take.record's
--- @param b table? # take.bags's, of the same frame
--- @param who table<integer, boolean>? # these alone, where the other game has the rest wrong
--- itself. A bag it has and we have not may then be of one of those
--- @return string[], string[]
function take.putAll(p, b, who)
    local lines, whyNot, dice = {}, {}, {}
    pcall(function()
        for class = 0, 9 do
            dice[class] = { prng:get_pair(class) }
        end
    end)
    for coopIndex = 1, 4 do
        local w, netSlot = p[tostring(coopIndex)], coopSlots[coopIndex]
        if w ~= nil and netSlot ~= nil and not pastCutoff(goneSlots[netSlot]) and (who == nil or who[coopIndex]) then
            local ok, err = pcall(take.put, coopIndex, w, lines, whyNot)
            if not ok then
                whyNot[#whyNot + 1] = string.format("p%d failed: %s", coopIndex, tostring(err))
            end
        end
    end
    local ok, err = pcall(take.putBags, b or {}, lines, whyNot, who ~= nil)
    if not ok then
        whyNot[#whyNot + 1] = "the bags failed: " .. tostring(err)
    end
    pcall(function()
        for class = 0, 9 do
            prng:set_pair(class, dice[class][1], dice[class][2])
        end
    end)
    return lines, whyNot
end

--- @param d table
function take.send(d)
    d.s, d.r = d.s or seq, EventSync ~= nil and EventSync.runToken or nil
    Network.sendWorld(d)
end

--- Ask (again) for the spelunkers of our frame. The simulation server leaves the frame to
--- the player it asks.
function take.ask(now)
    now.sentMs = get_ms()
    take.send({ k = "want", n = now.n, f = not observer and now.f or nil,
        to = (observer or module.mate(now.from)) and now.from or nil })
end

--- @param st table
--- @param why string
function take.drop(st, why)
    take.say("nothing taken from %s at %d:%d: %s", take.whose(st.now.from), seq, offset, why)
    st.now = nil
end

--- @param slot integer
--- @return string
function take.whose(slot)
    return (observer or inRoster(slot)) and "slot " .. slot or "the server"
end

--- A frame just ahead that we have sent no input for. So nobody is past it, unless the relay
--- has decided our input meanwhile (dev127): whoever is asked says so then. A game
--- that catches up has sent more of it than INPUT_DELAY frames, and may know of more.
--- @return integer
function module.unsentFrame()
    local cover = module.cover
    return math.max(offset + INPUT_DELAY, myRecorded, cover ~= nil and cover.on and cover.decided or 0) + 2
end

--- Take the spelunkers of another game.
--- @param from integer
--- @param why string
--- @param who table<integer, boolean>? # these alone
function take.start(st, from, why, who)
    local late = st.now ~= nil and st.now.late or 0 -- times it was past the frame we picked
    st.n = st.n + 1
    st.now = { from = from, n = st.n, why = why, who = who, beganMs = get_ms(), late = late, after = st.now ~= nil and st.now.after,
        f = not observer and module.unsentFrame() + late * 10 or nil }
    take.ask(st.now)
end

--- Is the game we asked still the one to ask?
function take.stillThere(from)
    if observer then
        return Network.isWorldHost() and inRoster(from) and goneSlots[from] == nil
    end
    return serverSlot() == from or module.mate(from)
end

--- The gate, before a frame that has everyone's input: must it wait for spelunkers?
--- @return boolean
function module.takeHolds()
    local st = take.state()
    local now = st ~= nil and st.now or nil
    if now == nil then
        return false
    end
    local ms = get_ms()
    if not take.stillThere(now.from) then
        take.drop(st, "it is not to be asked any more, or has left the run")
        return false
    end
    if now.got ~= nil then
        return false
    end
    if ms - now.beganMs > module.TAKE_LIFE_MS then
        take.drop(st, "no answer")
        return false
    end
    if ms - now.sentMs >= module.TAKE_ASK_MS then
        take.ask(now)
    end
    if now.f == nil or offset < now.f then
        return false
    end
    now.heldMs = now.heldMs or ms
    if ms - now.heldMs > module.TAKE_WAIT_MS then
        take.drop(st, "no answer")
        return false
    end
    if module.mate(now.from) and ms - (remoteLastRxMs[now.from] or 0) > module.TAKE_DEAF_MS then
        take.drop(st, "nothing is heard of them") -- (what the relay decides for them does not count)
        return false
    end
    return true
end

--- Give what another game asked for, once nothing before that frame is a guess any more.
--- @param g table
--- @param slot integer
function take.answer(g, slot)
    if g.p ~= nil and not anyGuessBefore(g.f)
        and not (Rollback ~= nil and Rollback.resimulating == true and Rollback.forwarding ~= true) then
        g.sent = true
        take.send({ k = "have", n = g.n, f = g.f, to = (observer or module.mate(slot)) and slot or nil, p = g.p, b = g.b })
    elseif not observer then -- on which frame it will be
        take.send({ k = "have", n = g.n, f = g.f, to = module.mate(slot) and slot or nil })
    end
end

--- Another game wants our spelunkers.
--- @param d table
--- @param slot integer
function module.onWant(d, slot)
    if not Network.serverTakes or not active or math.type(d.n) ~= "integer" or math.type(d.s) ~= "integer"
        or (EventSync ~= nil and EventSync.sameRun ~= nil and not EventSync.sameRun(d.r)) then
        return
    end
    if observer then
        if not Network.isWorldHost() or not inRoster(slot) or goneSlots[slot] ~= nil then
            return
        end
    elseif (slot ~= serverSlot() and not module.mate(slot)) or d.to ~= Network.slot then
        return
    end
    local st, between = take.state(), module.mate(slot)
    if st == nil or d.s ~= seq then
        if not observer and d.s <= seq then -- we have left that floor
            take.send({ k = "have", s = d.s, n = d.n, gone = 1, to = between and slot or nil })
        end
        return
    end
    local g = st.give[slot]
    if g ~= nil and d.n <= g.n then
        if d.n == g.n and (g.p ~= nil or not observer) then
            take.answer(g, slot)
        end
        return
    end
    g = { n = d.n, f = (observer or between) and d.f or module.unsentFrame() }
    if math.type(g.f) ~= "integer" or g.f <= 0 then
        return
    end
    if between and g.f < offset then
        g.f = module.unsentFrame() -- past theirs already: one of ours
    end
    st.asked[slot] = math.max(st.asked[slot] or 0, g.f)
    local told = st.told[slot]
    if told ~= nil then
        take.count(st, slot, told.why) -- it heard us, so that was one of its tries
        st.told[slot] = nil
    end
    if g.f < offset then
        take.send({ k = "have", n = g.n, to = slot, late = 1 })
        return
    end
    st.give[slot] = g
    if not observer then
        take.answer(g, slot)
    end
end

--- What we wanted, or the frame it will be of.
--- @param d table
--- @param slot integer
function module.onHave(d, slot)
    local st = take.state()
    local now = st ~= nil and st.now or nil
    if now == nil or now.got ~= nil or slot ~= now.from or d.n ~= now.n or d.s ~= seq
        or (not observer and d.to ~= Network.slot)
        or (EventSync ~= nil and EventSync.sameRun ~= nil and not EventSync.sameRun(d.r)) then
        return
    end
    local theirs = observer or module.mate(slot) -- the frame is, or may be, theirs to say
    if d.gone == 1 and theirs then
        take.drop(st, "they have left this floor, or are not to be asked now")
        return
    end
    if d.late == 1 or (theirs and math.type(d.f) == "integer" and d.f < offset) then
        -- past that frame already: another
        now.late = now.late + 1
        if now.late > 3 then
            take.drop(st, "never in time")
        else
            take.start(st, now.from, now.why, now.who)
        end
        return
    end
    if math.type(d.f) ~= "integer" or (not theirs and d.f ~= now.f) then
        return
    end
    if type(d.p) ~= "table" then
        if theirs then
            now.f = d.f
        end
        return
    end
    for key, w in pairs(d.p) do
        if not (key == "1" or key == "2" or key == "3" or key == "4") or not take.valid(w) then
            return
        end
    end
    if not take.validBags(d.b) then
        return
    end
    now.f, now.got, now.bags = d.f, d.p, d.b
end

--- Ours are wrong: the simulation server says so, or the relay, which names the player to take
--- them `from`, and `who` where that one has not all of them right itself.
--- @param d table
--- @param slot integer
function module.onTake(d, slot)
    local st, from, who = take.state(), slot, nil
    if slot == 0 then
        from = module.mate(d.from) and math.tointeger(d.from) or nil
        for _, coopIndex in ipairs(type(d.who) == "table" and d.who or {}) do
            who = who or {}
            who[coopIndex] = true
        end
    elseif slot ~= serverSlot() then
        from = nil
    end
    if st == nil or observer or from == nil or d.s ~= seq or math.type(d.f) ~= "integer"
        or d.f < st.at or d.f > offset or type(d.to) ~= "table" or st.now ~= nil
        or (EventSync ~= nil and EventSync.sameRun ~= nil and not EventSync.sameRun(d.r)) then
        return
    end
    for _, to in ipairs(d.to) do
        if to == Network.slot then
            if floorMismatchSeq == seq and slot ~= 0 then
                take.say("nothing taken at %d:%d: this floor generated differently from the server's", seq, offset)
                return
            end
            take.start(st, from, string.format(slot == 0 and "the relay on %d:%d" or "what it said of %d:%d", seq, d.f), who)
            return
        end
    end
end

--- A player: everyone is dead on its game since frame `f`.
--- @param d table
--- @param slot integer
function module.onOut(d, slot)
    local st = take.state()
    if st == nil or not observer or not Network.isWorldHost() or not inRoster(slot) or goneSlots[slot] ~= nil
        or d.s ~= seq or math.type(d.f) ~= "integer" or d.f < (st.asked[slot] or 0)
        or (EventSync ~= nil and EventSync.sameRun ~= nil and not EventSync.sameRun(d.r)) then
        return
    end
    if st.outs[slot] == nil then
        st.outs[slot] = { f = d.f, at = offset }
    end
end

--- One try for these reasons.
--- @param st table
--- @param game integer # a slot, or 0 for the simulation server
--- @param reasons table # reason -> true
function take.count(st, game, reasons)
    local tries = st.tries[game] or {}
    st.tries[game] = tries
    for reason in pairs(reasons) do
        tries[reason] = (tries[reason] or 0) + 1
    end
end

--- Once more for one of these reasons?
--- @param st table
--- @param game integer # a slot, or 0 for the simulation server
--- @param reasons table # reason -> true
--- @return string? # the reasons
function take.due(st, game, reasons)
    local tries, out = st.tries[game] or {}, {}
    for _, reason in ipairs({ "life", "kit", "place" }) do
        if reasons[reason] and (tries[reason] or 0) < module.TAKE_TRIES then
            out[#out + 1] = reason
        end
    end
    if #out == 0 then
        return nil
    end
    if game == 0 then
        take.count(st, game, reasons) -- we ask until there is an answer
    else
        -- a player's counts once it asks (module.onWant): what we send it can be lost
        local told = st.told[game] or { n = 0 }
        if told.n >= module.TAKE_TELLS then
            return nil
        end
        st.told[game] = { n = told.n + 1, why = reasons }
    end
    return table.concat(out, "+")
end

--- @param st table
--- @param f integer
--- @param wrong table # slot -> reason -> true
--- @return table? # the slots told
function take.tell(st, f, wrong)
    local to, why, told = {}, {}, {}
    for netSlot = 1, 4 do
        local due = wrong[netSlot] ~= nil and take.due(st, netSlot, wrong[netSlot]) or nil
        if due ~= nil then
            to[#to + 1], told[netSlot] = netSlot, true
            why[#why + 1] = string.format("slot %d (%s)", netSlot, due)
        end
    end
    if #to == 0 then
        return nil
    end
    take.send({ k = "take", f = f, to = to })
    take.say("TAKE at %d:%d, spelunkers wrong on: %s", seq, f, table.concat(why, ", "))
    return told
end

--- Does a player's game have a spelunker somewhere else than ours in a way that no distance
--- is the answer to (module.placesFrom)?
--- @param at table # serverChkAt's
--- @param slot integer
--- @return boolean
function take.beyond(at, slot)
    local w = at.detail[slot] ~= nil and at.detail[slot].w or nil
    for coopIndex = 1, 4 do
        local key = tostring(coopIndex)
        local a, b = type(at.where) == "table" and at.where[key] or nil, type(w) == "table" and w[key] or nil
        if a ~= nil and module.validPlace(b) then
            local apart = math.abs(a[1] - b[1]) > module.PLACE_NEAR or math.abs(a[2] - b[2]) > module.PLACE_NEAR
            if a[6] ~= b[6] or a[7] ~= b[7] or (apart and (a[8] ~= 1 or b[8] ~= 1 or a[5] ~= b[5]
                or math.abs(a[3] - b[3]) > module.PLACE_ALIKE or math.abs(a[4] - b[4]) > module.PLACE_ALIKE)) then
                return true
            end
        end
    end
    return false
end

--- The simulation server, once every player's checksum for (s, f) is in: whose spelunkers
--- are wrong in what no difference puts right?
--- @param s integer
--- @param f integer
--- @param at table # serverChkAt's
--- @param odd boolean # every player agrees on where they are, and not with us
--- @return string|table|nil # "us": we take, or have. Else the slots that are seen to
function module.judgeTakes(s, f, at, odd)
    local st = take.state()
    if st == nil or not observer or not Network.isWorldHost() or type(at.conditions) ~= "table"
        or at.detail == nil or s ~= seq then
        return nil
    end
    if st.now ~= nil or f < st.at then
        return "us"
    end
    -- the check judged before this one: the one in between can have been lost
    local before = st.last ~= nil and st.last.f < f and st.last.at or {}
    if st.last == nil or st.last.f < f then
        st.last = { f = f, at = at }
    end
    local games, has, seen, wrong = { 0 }, { [0] = at.conditions }, {}, {}
    for netSlot = 1, 4 do
        if inRoster(netSlot) and goneSlots[netSlot] == nil and at.detail[netSlot] ~= nil then
            if (st.asked[netSlot] or 0) > f then
                seen[netSlot] = true -- it takes ours on a frame after this one
            else
                games[#games + 1] = netSlot
                has[netSlot] = type(at.detail[netSlot].c) == "table" and at.detail[netSlot].c or {}
            end
        end
    end
    local function is(game, reason)
        wrong[game] = wrong[game] or {}
        wrong[game][reason] = true
    end
    local function witness(game)
        return not (at.sus ~= nil and at.sus[game])
    end
    -- what each game has of one spelunker, and what the room goes by
    at.off, at.rows = {}, {}
    local right, fits = {}, {}
    for coopIndex = 1, 4 do
        local key = tostring(coopIndex)
        local alive, dead, votes = 0, 0, {}
        for _, game in ipairs(games) do
            local v = has[game][key]
            if take.validCondition(v) then
                votes[game] = v
                if witness(game) then
                    alive, dead = alive + v[1], dead + 1 - v[1]
                end
            end
        end
        local life = alive >= dead and 1 or 0
        for game, v in pairs(votes) do
            if v[1] ~= life then
                is(game, "life")
            end
        end
        if life == 1 and votes[0] ~= nil and votes[0][1] == 1 then
            local ours, word, agree, n = table.concat(votes[0], " "), nil, true, 0
            for _, game in ipairs(games) do
                local v = votes[game]
                if game ~= 0 and v ~= nil and v[1] == 1 and witness(game) then
                    local theirs = table.concat(v, " ")
                    agree, word, n = agree and (word == nil or word == theirs), theirs, n + 1
                end
            end
            if not agree or n < 2 then
                word = ours
            end
            for game, v in pairs(votes) do
                if v[1] == 1 and table.concat(v, " ") ~= word then
                    at.off[game] = at.off[game] or {}
                    at.off[game][key] = true
                    if before.off ~= nil and before.off[game] ~= nil and before.off[game][key] then
                        is(game, "kit")
                    end
                end
            end
        end
        right[key] = life
        for game, v in pairs(votes) do
            fits[game] = fits[game] ~= false and v[1] == life
        end
    end
    for _, game in ipairs(games) do
        local differs = game ~= 0 and at[game] ~= at.mine or game == 0 and odd
        if differs then
            local rows = 1 + (before.rows ~= nil and before.rows[game] or 0)
            at.rows[game] = rows
            if (game == 0 or not odd) and (wrong[game] == nil or not wrong[game].life)
                and (rows >= 3 or (rows == 2 and take.beyond(at, game ~= 0 and game or games[2]))) then
                is(game, "place")
            end
        end
        -- what is right again may go wrong again
        local tries = st.tries[game]
        if tries ~= nil then
            tries.life = wrong[game] ~= nil and wrong[game].life and tries.life or nil
            tries.kit = at.off[game] ~= nil and tries.kit or nil
            tries.place = differs and tries.place or nil
        end
        if wrong[game] == nil and at.off[game] == nil and not differs then
            st.told[game] = nil
        end
    end
    if wrong[0] ~= nil then
        local from = nil
        for _, game in ipairs(games) do
            if game ~= 0 and witness(game) and fits[game] and (from == nil or (wrong[from] and not wrong[game])) then
                from = game
            end
        end
        local why = from ~= nil and take.due(st, 0, wrong[0]) or nil
        if why ~= nil then
            take.say("TAKE at %d:%d, spelunkers wrong here: %s", s, f, why)
            take.start(st, from, why)
            return "us"
        end
        return next(seen) ~= nil and seen or nil
    end
    for netSlot in pairs(take.tell(st, f, wrong) or {}) do
        seen[netSlot] = true
    end
    return next(seen) ~= nil and seen or nil
end

--- Is every spelunker still in the run dead here?
--- @return boolean
function take.wiped()
    local any = false
    for coopIndex = 1, 4 do
        local netSlot = coopSlots[coopIndex]
        if netSlot ~= nil and not pastCutoff(goneSlots[netSlot]) then
            local player = get_player(coopIndex, false)
            if player ~= nil and player.health > 0 then
                return false
            end
            any = true
        end
    end
    return any
end

--- @return boolean
function module.wiped()
    local ok, wiped = pcall(take.wiped)
    return ok and wiped
end

--- Everyone dead on one game only: the engine ends the run there within a few seconds, and
--- the next check may be later than that. A player says so, and the server, which knows
--- what the others said and what it has itself, decides as it does at a check.
--- @param st table
function take.watch(st)
    local ok, wiped = pcall(take.wiped)
    if not ok or not wiped then
        st.since, st.settled = nil, nil
    else
        st.since = st.since or offset
    end
    local since = st.since
    if st.now ~= nil then
        return
    end
    if not observer then
        if since ~= nil and offset - since >= module.WIPE_OUT and offset - since < 180
            and (offset - since - module.WIPE_OUT) % 6 == 0 and (serverSlot() ~= nil or module.refereed()) then
            take.send({ k = "out", f = since })
        end
        return
    end
    if not Network.isWorldHost() then
        return
    end
    local out, alive, first = {}, {}, nil
    for netSlot = 1, 4 do
        if inRoster(netSlot) and goneSlots[netSlot] == nil then
            local o = st.outs[netSlot]
            if o ~= nil then
                out[#out + 1] = netSlot
                first = math.max(first or 0, o.f, o.at)
            else
                alive[#alive + 1] = netSlot
            end
        end
    end
    local here = since == nil and 1 or 0
    if since ~= nil then
        if st.settled or offset - since < module.WIPE_OURS then
            return
        end
        st.settled = true -- once for each time everyone dies
    elseif first == nil or offset - first < module.WIPE_JUDGE then
        return
    end
    st.outs = {}
    if here == 0 and #alive == 0 then
        return -- so it is everywhere
    end
    local lives = #alive + here >= #out + 1 - here
    local wrong = {}
    for _, netSlot in ipairs(lives and out or alive) do
        wrong[netSlot] = { life = true }
    end
    if lives ~= (here == 1) then
        local from, why = lives and alive[1] or out[1], take.due(st, 0, { life = true })
        if why ~= nil then
            take.say("TAKE at %d:%d: everyone is dead %s", seq, offset, lives and "here alone" or "on the players' games")
            take.start(st, from, why)
        end
        return
    end
    take.tell(st, since or first, wrong)
end

--- A test of all this in the game (TESTING.md test 5): with `mo_part.on` in its pack folder
--- something goes wrong with one spelunker ten seconds into each floor, on this game alone:
--- dead on the first floor, cursed on the second, poisoned on the third, and so on. Its own;
--- on the server, which has none, the first.
--- @param st table
function take.part(st)
    if st.parted or offset < 600 or not (serverSlot() ~= nil or module.refereed() or (observer and Network.isWorldHost())) then
        return
    end
    st.parted = true
    local handle = io.open(PackPath("mo_part.on"), "r")
    if handle == nil then
        return
    end
    handle:close()
    for coopIndex = 1, 4 do
        local player = coopSlots[coopIndex] ~= nil and get_player(coopIndex, false) or nil
        if player ~= nil and player.health > 0 and (observer or coopSlots[coopIndex] == Network.slot) then
            take.parted = (take.parted or 0) % 3 + 1
            local what = ({ "dead", "cursed", "poisoned" })[take.parted]
            take.say("PART (mo_part.on) at %d:%d, on this game alone: p%d %s", seq, offset, coopIndex, what)
            if what == "dead" then
                player.health = 0
                player:kill(false, nil)
            elseif what == "cursed" then
                player:set_cursed(not player:is_cursed(), true)
            else
                player.poison_tick_timer = player.poison_tick_timer < 0 and 1200 or -1
            end
            return
        end
    end
end

--- Who is alive here, in one word.
--- @return string
function take.lives()
    local out = {}
    for coopIndex = 1, 4 do
        local player = coopSlots[coopIndex] ~= nil and get_player(coopIndex, false) or nil
        out[coopIndex] = player ~= nil and player.health > 0 and "1" or "0"
    end
    return table.concat(out)
end

--- What the bags and counts are just after a life was changed.
--- @param from integer # the game that knows better
--- @param who table<integer, boolean>? # these alone were taken
--- @return table
function take.seen(from, who)
    local seen = { from = from, who = who, at = offset, bags = {}, has = module.suppliesNow() }
    for _, uid in ipairs(select(2, take.bags())) do
        seen.bags[uid] = true
    end
    return seen
end

--- What the engine makes of a death, or of one brought back, may take it a few frames. A
--- bag that came since, or anyone with more than then, can be that, and as well be something
--- every game has: so the same game is asked once more, and it is exact again. Nobody waits
--- where there is no such sign. What comes late on the other game shows no sign here, so
--- after a death it is asked in any case.
--- @param st table
function take.lookAfter(st)
    local seen = st.after
    if seen == nil or st.now ~= nil or (offset - seen.at) % 10 ~= 0 then
        return
    end
    local now, why = take.seen(seen.from, seen.who), nil
    if seen.died and offset >= seen.at + module.TAKE_AFTER_DEATH then
        why = "what the dead one left"
    end
    for uid in pairs(now.bags) do
        why = why or (not seen.bags[uid] and "a bag came after that") or nil
    end
    for coopIndex, v in pairs(now.has) do
        local had = (seen.who == nil or seen.who[coopIndex]) and seen.has[coopIndex] or nil
        for i = 1, had ~= nil and had.uid == v.uid and 3 or 0 do
            why = why or (v[i] > had[i] and "p" .. coopIndex .. " has more after that") or nil
        end
    end
    if why ~= nil or offset >= seen.at + module.TAKE_AFTER then
        st.after = nil
    end
    if why ~= nil and take.stillThere(seen.from) then
        take.start(st, seen.from, why, seen.who)
        st.now.after = true
    end
end

--- The gate, on every frame that goes ahead, after the differences and before the frame's
--- own sample: here one game writes its spelunkers down, and here the other takes them. A
--- game that went back (rollback.lua) to before that frame takes them again when it gets
--- there.
--- @param replaying boolean
function module.settleTakes(replaying)
    local st = take.state()
    if st == nil then
        return
    end
    for _, c in ipairs(st.made) do
        if c.at == offset then
            take.putAll(c.p, c.b, c.who)
        end
    end
    local now = st.now
    if not replaying and now ~= nil and now.got ~= nil and offset >= now.f then
        st.now = nil
        if offset == now.f and module.rollbackVeto() == nil then
            local lives = take.lives()
            local lines, whyNot = take.putAll(now.got, now.bags, now.who)
            st.made[#st.made + 1] = { at = offset, p = now.got, b = now.bags, who = now.who }
            st.at = offset
            st.after = nil
            if not now.after and take.lives() ~= lives then
                local ok, seen = pcall(take.seen, now.from, now.who)
                st.after = ok and seen or nil
                for i = 1, ok and 4 or 0 do
                    seen.died = seen.died or (lives:sub(i, i) == "1" and take.lives():sub(i, i) == "0")
                end
            end
            -- nothing measured on what was here before is about what is here now
            for _, other in pairs({ module.supply, module.place }) do
                other.samples, other.waiting = {}, nil
            end
            serverLink.chkStreak = 0
            if #lines == 0 and #whyNot > 0 then
                take.say("nothing taken from %s at %d:%d: %s", take.whose(now.from), seq, offset,
                    table.concat(whyNot, "; "))
            else
                take.say("TAKEN from %s at %d:%d (%s; held %d ms): %s%s", take.whose(now.from), seq, offset, now.why,
                    now.heldMs ~= nil and get_ms() - now.heldMs or 0,
                    #lines > 0 and table.concat(lines, "; ") or "nothing differs any more",
                    #whyNot > 0 and " | not: " .. table.concat(whyNot, "; ") or "")
            end
        else
            take.say("nothing taken at %d:%d: not a moment for it", seq, offset)
        end
    end
    for slot, g in pairs(st.give) do
        if g.f == offset then
            g.p, g.sent = take.record(), false
            local ok, bags = pcall(take.bags)
            g.b = ok and #bags > 0 and bags or nil
        end
        if g.p ~= nil and not g.sent and not replaying and not anyGuessBefore(g.f) then
            take.answer(g, slot)
        end
    end
    if not replaying and get_local_state().loading == FADE.NONE and module.rollbackVeto() == nil then
        SafeCall("inputSync:takeAfter", take.lookAfter, st)
        SafeCall("inputSync:takePart", take.part, st)
        SafeCall("inputSync:takeWatch", take.watch, st)
    end
end

--- The simulation server: is frame `f` from before the spelunkers it has now?
--- @param f integer
--- @return boolean
function module.takenSince(f)
    local st = take.state()
    return st ~= nil and f < st.at
end

-- ------------------------------------------------- the server puts the world right (dev123)
--
-- What the comparison above finds is not only written down any more. In room SDKY the
-- server had three gold bars on 4-1 where both players had one stack somewhere else, for
-- the rest of the floor. With `worldv=1` in run_start (every game and the relay can):
--
--   * The server asks for what differs at every look, and acts only on what is exactly the
--     same difference at TWO looks in a row, two seconds apart. So a thing has lain still
--     that long on both games, and what flies, swims or bubbles is left alone.
--   * The server is right, unless there are two players or more and all of them have it
--     otherwise. Then the server puts its own right.
--   * It tells the wrong game what to do (`mend`): this one of yours lies there, goes, has
--     died, or there is one you have not got; this block is broken, or is not. Nobody waits.
--     The wrong game finds the one that is meant by what it had at that very look, and does
--     nothing if it has moved since or somebody holds it: something newer is never undone.
--   * What a server that is wrong has not got, it asks a player for (`lend`), who answers
--     with a `mend` of its own.
--   * Where no server's game is in the run, the relay compares each kind and names the player
--     whose game goes for the room (`apart`, module.onApart, dev130). For that kind it does
--     all of this in the server's place. A lent answer says that it is one (`l`), since a
--     player may get both.
--
-- Only what the engine makes and removes on its own in play is touched (look.may), by engine
-- type. The hooks a hosted mod has on such a type run as for any other; one that then does
-- not look like the other game's is taken away again. After a few tries at the same thing
-- it is left. `mo_noworld.on` in any one pack folder keeps the room out.
module.MEND_OPS = 10 -- in one message: a datagram
module.MEND_SENDS = 6 -- messages at once
module.MEND_TRIES = 4 -- at the same thing: an order may have been lost
module.MEND_LIVING = 6 -- at any one of a type that moves about
module.MEND_ROWS = 60 -- more differences of a kind than this are another world, not a mistake

-- what an order says to do
local PUT, RID, ADD, KILL, BREAK, BUILD, LIKE = 1, 2, 3, 4, 5, 6, 7

--- What may be done to what, by engine type: whatever comes and goes in play by itself and
--- hangs on nothing else. Shopkeepers, bosses, doors, altars, traps with parts and what
--- they are made of are not in it.
--- @return table<integer, table<integer, boolean>>
function look.may()
    if look.mays ~= nil then
        return look.mays
    end
    local may = { [PUT] = {}, [RID] = {}, [ADD] = {}, [KILL] = {}, [BREAK] = {}, [BUILD] = {},
        [LIKE] = {} }
    local function allow(names, prefix, ...)
        for name in names:gmatch("%S+") do
            local id = math.tointeger(ENT_TYPE[prefix .. name])
            for _, what in ipairs(id ~= nil and { ... } or {}) do
                may[what][id] = true
            end
        end
    end
    allow([[GOLDBAR GOLDBARS DIAMOND EMERALD SAPPHIRE RUBY NUGGET GOLDCOIN EMERALD_SMALL SAPPHIRE_SMALL RUBY_SMALL
        NUGGET_SMALL ROCK SKULL POT CURSEDPOT WOODEN_ARROW BROKEN_ARROW METAL_ARROW LIGHT_ARROW CHEST VAULTCHEST CRATE
        DMCRATE PRESENT GHIST_PRESENT KEY LOCKEDCHEST_KEY BROKEN_MATTOCK POTOFGOLD EGGPLANT WEBGUN SHOTGUN FREEZERAY
        CROSSBOW CAMERA TELEPORTER MATTOCK BOOMERANG MACHETE EXCALIBUR BROKENEXCALIBUR PLASMACANNON SCEPTER CLONEGUN
        HOUYIBOW WOODEN_SHIELD METAL_SHIELD CAPE VLADS_CAPE JETPACK TELEPORTER_BACKPACK HOVERPACK POWERPACK]],
        "ITEM_", PUT, RID, ADD)
    allow("PUSHBLOCK POWDERKEG", "ACTIVEFLOOR_", PUT, RID, ADD)
    allow("TURKEY ROCKDOG AXOLOTL QILIN", "MOUNT_", PUT, KILL, LIKE)
    allow([[SNAKE SPIDER BAT CAVEMAN SKELETON REDSKELETON SCORPION HORNEDLIZARD MOLE TIKIMAN MOSQUITO MONKEY
        FIREBUG_UNCHAINED VAMPIRE CROCMAN COBRA MUMMY SORCERESS CATMUMMY NECROMANCER JIANGSHI FEMALE_JIANGSHI FISH
        OCTOPUS YETI OLMITE_HELMET OLMITE_BODYARMORED OLMITE_NAKED BEE FROG FIREFROG GRUB TADPOLE JUMPDOG ALIEN]],
        "MONS_", PUT, RID, ADD, KILL, LIKE)
    -- those that come with something of their own are not made anew
    allow("GIANTSPIDER HANGSPIDER MANTRAP WITCHDOCTOR ROBOT IMP HERMITCRAB UFO GIANTFROG GIANTFLY", "MONS_", PUT, RID,
        KILL, LIKE)
    for name, id in pairs(ENT_TYPE) do
        id = type(name) == "string" and math.tointeger(id) or nil
        if id == nil then
            -- not a type
        elseif name:find("^ITEM_PICKUP_") then
            may[PUT][id], may[RID][id], may[ADD][id] = true, true, true
        elseif name == "FLOOR_GENERIC" or name:find("^FLOORSTYLED_") then
            may[BREAK][id], may[BUILD][id] = true, true
        elseif name:find("^FLOOR_") and not name:find("DOOR") and not name:find("BORDER") and not name:find("ALTAR")
            and not name:find("TELEPORT") then
            may[BREAK][id] = true
        end
    end
    look.mays = may
    return may
end

--- This floor's record of it. nil: this room does without.
--- @return table?
function look.mends()
    if not Network.serverWorld or not active or not engaged or engagedScreen ~= SCREEN.LEVEL then
        return nil
    end
    local st = look.state()
    if st.mend == nil then
        st.mend = { rounds = {}, asks = {}, before = {}, tries = {}, said = {}, todo = {}, made = {},
            done = {}, lent = {}, counts = {}, last = {}, odd = {}, heard = {}, n = 0 }
    end
    return st.mend
end

--- Say something once a floor, and not too much.
function look.once(m, what, fmt, ...)
    if not m.said[what] and (m.told or 0) < 12 then
        m.said[what] = true
        m.told = (m.told or 0) + 1
        if DesyncLog ~= nil and DesyncLog.event ~= nil then
            DesyncLog.event(fmt, ...)
        end
    end
end

-- -- the server: what is wrong, and where

--- The server, at a judged check: is one kind of a player's the same as ours at frame `f`?
--- @param same boolean
--- @param suspect boolean # its word counts for nothing, and nobody's against ours (judgeServerPositions)
--- @param mute boolean? # it has no say, and the others have theirs (module.onApart)
function module.noteRound(st, group, f, netSlot, same, suspect, mute)
    local m = look.mends()
    if m == nil then
        return
    end
    local round = m.rounds[group]
    if round == nil or round.f ~= f then
        round = { f = f, same = {}, need = {}, got = {}, suspect = {}, mute = {} }
        m.rounds[group] = round
    end
    (same and round.same or round.need)[netSlot] = true
    round.suspect[netSlot] = suspect or nil
    round.mute[netSlot] = mute or nil
end

--- The server: ask about this kind again, though it was answered? Each time while there may
--- be something to do, and every fourth time once enough answers led to nothing. The same for
--- every player.
--- @return boolean? # nil: not for this to say
function module.asksOn(group, f)
    local m = look.mends()
    if m == nil then
        return nil
    end
    return (m.asks[group] or 0) < 8 or f // CHECK_EVERY % 4 == 0
end

--- The server: one player's answer is whole.
--- @param which integer # the sums that differ
--- @param rows table[]? # nil: too many to tell
function module.onRound(st, group, f, netSlot, which, rows)
    local m = look.mends()
    local round = m ~= nil and m.rounds[group] or nil
    if round == nil or round.f ~= f or not round.need[netSlot] or not (Network.isWorldHost() or module.refereed()) then
        return
    end
    round.got[netSlot] = rows ~= nil and { which = which, rows = rows } or false
    for other in pairs(round.need) do
        if round.got[other] == nil and inRoster(other) and goneSlots[other] == nil then
            return -- somebody's is still on its way
        end
    end
    m.rounds[group] = nil
    m.asks[group] = (m.asks[group] or 0) + 1
    look.decide(m, group, round)
end

--- What every one of these lists has.
--- @param lists table[][]
--- @return table[] # the first one's rows
function look.common(lists)
    local common = lists[1]
    for i = 2, #lists do
        local only = look.left(common, lists[i])
        common = look.left(common, only)
    end
    return common
end

--- @param torn table<integer, boolean> # types to leave out
function look.untorn(rows, torn)
    local out = {}
    for _, row in ipairs(rows) do
        out[#out + 1] = not torn[row[1]] and row or nil
    end
    return out
end

--- The server: everyone's answer about one kind at one frame is here.
function look.decide(m, group, round)
    local sample = look.sample(group, round.f)
    if sample == nil then
        return -- too long ago
    end
    local ours, theirs, slots, all = {}, {}, {}, true
    local say = { slots = {}, ours = {}, theirs = {} } -- the same, of those that have one
    for netSlot = 1, 4 do
        if (round.same[netSlot] or round.need[netSlot]) and inRoster(netSlot) and goneSlots[netSlot] == nil then
            local got = round.got[netSlot]
            if got then
                local we, they = look.left(look.rows(sample, got.which), got.rows)
                slots[#slots + 1], ours[#ours + 1], theirs[#theirs + 1] = netSlot, we, they
                if not round.mute[netSlot] then
                    local n = #say.slots + 1
                    say.slots[n], say.ours[n], say.theirs[n] = netSlot, we, they
                end
            end
            all = all and (round.mute[netSlot] or got and not round.suspect[netSlot])
        end
    end
    -- what all the players have otherwise, two at least, is ours to put right
    local right, wrong = {}, {}
    if all and #say.slots >= 2 then
        right, wrong = look.common(say.theirs), look.common(say.ours)
        if look.groups[group].mask ~= MASK.FLOOR then
            -- ...the same way. Where each has a thing of a type somewhere else, ours is right
            local torn = {}
            for _, they in ipairs(say.theirs) do
                for _, row in ipairs((look.left(they, right))) do
                    torn[row[1]] = true
                end
            end
            right, wrong = look.untorn(right, torn), look.untorn(wrong, torn)
        end
    end
    local before = m.before[group]
    -- (a game that looks every fourth time may miss one of them)
    if before ~= nil and (round.f <= before.f or round.f - before.f > module.WORLD_AGAIN * CHECK_EVERY) then
        before = nil
    end
    local now = { f = round.f }
    m.before[group] = now
    now[0] = look.party(m, group, round.f, 0, right, wrong, before, say.slots[1])
    for i, netSlot in ipairs(slots) do
        local should, instead = look.left(ours[i], wrong), look.left(theirs[i], right)
        now[netSlot] = look.party(m, group, round.f, netSlot, should, instead, before, nil)
    end
end

--- One game that is wrong, or may be.
--- @param who integer # its slot, 0 for this server
--- @param right table[] # what it should have, and has not
--- @param wrong table[] # what it has instead
--- @param from integer? # for this server: the player to take it from
--- @return table? # what to compare the next look with
function look.party(m, group, f, who, right, wrong, before, from)
    if #right + #wrong == 0 then
        return nil
    end
    local name = look.groups[group].name
    local whose = who ~= 0 and "slot " .. who or observer and "this server" or "this game"
    if #right + #wrong > module.MEND_ROWS then
        look.once(m, "many" .. group .. ":" .. who, "MEND: %d of the %s differ on %s, too many to put right",
            #right + #wrong, name, whose)
        return nil
    end
    local ops, now = look.plan(group, right, wrong, before ~= nil and before[who] or nil)
    local orders, lend, said = {}, {}, {}
    for _, op in ipairs(ops) do
        local text = op.text
        local loose = op.any or op.moving
        local key = group .. ":" .. who .. ":" .. (loose and op.what .. " " .. op.row[1] or text)
        local tries = m.tries[key] or 0
        if not look.may()[op.what][op.row[1]] then
            look.once(m, key, "MEND: left as it is on %s: %s", whose, text)
        elseif tries >= (loose and module.MEND_LIVING or module.MEND_TRIES) then
            look.once(m, key, "MEND: %d times without success on %s: %s", tries, whose, text)
        elseif #orders + #lend < module.MEND_OPS * module.MEND_SENDS then
            if who == 0 and (op.what == ADD or op.what == BUILD or op.what == LIKE or op.moving) then
                -- for one to walk like theirs: which of ours it is about comes along
                local r, w = op.to or op.row, op.to ~= nil and op.row or nil
                lend[#lend + 1] = w == nil and { r[1], r[3], r[4], r[5], r[6] }
                    or { r[1], r[3], r[4], r[5], r[6], w[3], w[4], w[5], w[6], op.what }
            else
                local order, why = look.order(op, who ~= 0, group, f)
                if order ~= nil then
                    orders[#orders + 1] = order
                else
                    text = nil
                    look.once(m, key .. why, "MEND: not told %s: %s: it %s here", "slot " .. who, op.text, why)
                end
            end
            if text ~= nil then
                m.tries[key] = tries + 1
                said[#said + 1] = text
            end
        end
    end
    if #orders + #lend == 0 then
        return now
    end
    m.asks[group] = 4 -- some more, to see what came of it
    if DesyncLog ~= nil and DesyncLog.event ~= nil then
        DesyncLog.event("MEND at %d:%d, the %s on %s: %s", seq, f, name,
            who == 0 and whose .. ", as every " .. (observer and "" or "other ") .. "player has them" or whose, look.list(said))
    end
    for first = 1, who ~= 0 and #orders or #lend, module.MEND_OPS do
        local part = table.move(who ~= 0 and orders or lend, first, first + module.MEND_OPS - 1, 1, {})
        m.n = m.n + 1
        if who == 0 then -- what goes here goes when what comes for it is here
            m.lent[m.n] = { from = from, g = group, o = first == 1 and orders or {} }
        end
        look.send({ k = who == 0 and "lend" or "mend", f = f, g = group, to = who == 0 and from or who, n = m.n, o = part })
    end
    if who == 0 and #lend == 0 then
        m.todo[#m.todo + 1] = { f = f, g = group, o = orders }
    end
    return nil
end

--- Lines for the log, and no more than it can bear.
--- @param lines string[]
function look.list(lines)
    return table.concat(lines, "; ", 1, math.min(#lines, 12))
        .. (#lines > 12 and string.format("; and %d more", #lines - 12) or "")
end

--- @param d table
function look.send(d)
    d.s, d.r = seq, EventSync ~= nil and EventSync.runToken or nil
    Network.sendWorld(d)
end

--- Which of a game's rows is which of the other's, and what is to be done about it. The
--- nearest of the same type is the same one.
--- @param was table? # what this returned at the look before, if that was the last one
--- @return table[] ops, table now # { what, row, to, text, moving, any }
function look.plan(group, right, wrong, was)
    was = was or { right = {}, wrong = {}, off = {}, more = {}, less = {} }
    local ops, now = {}, { right = {}, wrong = {}, off = {}, more = {}, less = {} }
    for _, r in ipairs(right) do
        now.right[look.key(r)] = true
    end
    for _, w in ipairs(wrong) do
        now.wrong[look.key(w)] = true
    end
    local function add(what, row, fmt, to, more)
        local o = { what = what, row = row, to = to,
            text = string.format(fmt, look.name(row[1]), look.text(row), to ~= nil and look.text(to) or nil) }
        for k, v in pairs(more or {}) do
            o[k] = v
        end
        ops[#ops + 1] = o
    end
    local mask = look.groups[group].mask
    if mask == MASK.FLOOR then
        for _, r in ipairs(right) do
            if was.right[look.key(r)] then
                add(r[2] == -1 and BREAK or BUILD, r, "%s %s")
            end
        end
        for _, w in ipairs(wrong) do
            if was.wrong[look.key(w)] then
                add(w[2] == -1 and BUILD or BREAK, w, "%s %s, and not there")
            end
        end
        local sorted = {} -- what is in the way goes first
        for _, what in ipairs({ BREAK, BUILD }) do
            for _, o in ipairs(ops) do
                sorted[#sorted + 1] = o.what == what and o or nil
            end
        end
        return sorted, now
    end
    local living = mask == MASK.MONSTER or mask == MASK.MOUNT
    local near = {}
    for i, r in ipairs(right) do
        for j, w in ipairs(wrong) do
            if r[1] == w[1] then
                -- one that lies about is rather another one that does, and on the same layer
                near[#near + 1] = { i, j, (r[4] - w[4]) ^ 2 + (r[5] - w[5]) ^ 2
                    + ((r[2] == 0) ~= (w[2] == 0) and 1e13 or 0) + (r[3] ~= w[3] and 1e12 or 0) }
            end
        end
    end
    table.sort(near, function(a, b)
        if a[3] ~= b[3] then
            return a[3] < b[3]
        elseif a[1] ~= b[1] then
            return a[1] < b[1]
        end
        return a[2] < b[2]
    end)
    local paired, taken = {}, {}
    for _, pair in ipairs(near) do
        local r, w = right[pair[1]], wrong[pair[2]]
        if not paired[r] and not taken[w] then
            paired[r], taken[w] = true, true
            local stillR, stillW = was.right[look.key(r)], was.wrong[look.key(w)]
            if r[2] ~= 0 or w[2] ~= 0 then
                -- somebody has it, or it hangs on something: not for us to move
            elseif living and r[6] <= 0 and w[6] > 0 then
                if stillR then
                    add(KILL, w, "%s %s dies, as it did there", nil, { any = true })
                end
            elseif living and r[6] > 0 and w[6] <= 0 then
                if stillW and mask == MASK.MONSTER then
                    add(RID, w, "%s %s, dead here only, goes")
                    add(ADD, r, "%s %s is missing", nil, { any = true })
                end
            elseif r[3] ~= w[3] then
                if stillR and stillW then
                    add(RID, w, "%s %s goes")
                    add(ADD, r, "%s %s is missing")
                end
            elseif stillR and stillW then
                add(PUT, w, "%s %s to %s", r)
            elseif living then
                -- two that walk alike, that far from each other at two looks. Or the one walks
                -- where the other does not, and both looks had them well apart
                local dx, dy = r[4] - w[4], r[5] - w[5]
                local alike, apart = false, false
                for _, off in ipairs(was.off[r[1]] or {}) do
                    alike = alike or (math.abs(off[1] - dx) <= 1 and math.abs(off[2] - dy) <= 1)
                    apart = apart or (off[1] ^ 2 + off[2] ^ 2 > 900 and dx ^ 2 + dy ^ 2 > 900)
                end
                if alike then
                    add(PUT, w, "%s %s to where it is there, %s", r, { moving = true })
                elseif apart then
                    add(LIKE, w, "%s %s to walk like the one there, %s", r, { any = true })
                end
                now.off[r[1]] = now.off[r[1]] or {}
                table.insert(now.off[r[1]], { dx, dy })
            end
        end
    end
    for _, r in ipairs(right) do
        if not paired[r] and r[2] == 0 then
            if living and r[6] > 0 then
                if was.more[r[1]] then
                    add(ADD, r, "%s %s is missing", nil, { any = true })
                end
                now.more[r[1]] = true
            elseif was.right[look.key(r)] and not living then
                add(ADD, r, "%s %s is missing")
            end
        end
    end
    for _, w in ipairs(wrong) do
        if not taken[w] and w[2] == 0 then
            if living and w[6] > 0 then
                if was.less[w[1]] then
                    add(RID, w, "%s %s, not there at all, goes", nil, { any = true })
                end
                now.less[w[1]] = true
            elseif was.wrong[look.key(w)] then
                add(RID, w, "%s %s goes")
            end
        end
    end
    return ops, now
end

--- What a monster counts until it stops walking, or goes on. 0: it has no such thing.
--- @return integer
function look.pause(e)
    local ok, n = pcall(function() return e.walk_pause_timer end)
    return ok and math.tointeger(n) or 0
end

--- Which way one of ours looks, and what it counts.
function look.walkLike(e, facing, pause)
    e.flags = facing == 1 and set_flag(e.flags, ENT_FLAG.FACING_LEFT) or clr_flag(e.flags, ENT_FLAG.FACING_LEFT)
    if look.pause(e) ~= pause then
        pcall(function() e.walk_pause_timer = pause end)
    end
end

--- One thing to do, as it is sent: whole numbers only.
--- @param op table # look.plan's
--- @param mine boolean # it is as we have it: so look whether we still do
--- @return integer[]?, string? # or why not
function look.order(op, mine, group, f)
    local w = op.row
    if op.what == ADD then
        return look.describe(group, f, w, op.any)
    elseif op.what == LIKE then
        local o, why = look.describe(group, f, op.to, true)
        if o == nil then
            return nil, why
        end
        return { LIKE, w[1], w[3], w[4], w[5], w[6], 1, o[4], o[5], op.to[6], o[6], o[7], o[14], o[15] }
    end
    if op.what == BREAK or op.what == BUILD then
        local ok, there = pcall(look.block, w[1], w[4] / 100, w[5] / 100, w[3])
        if mine and ok and (there ~= nil) ~= (op.what == BUILD) then
            return nil, "is not so any more"
        end
        local out = { op.what, w[1], w[3], w[4], w[5] }
        if op.what == BUILD then
            out[6], out[7], out[8] = look.skin(there), look.frame(there), look.edges(there, w[4] / 100, w[5] / 100, w[3])
                | (test_flag(there.flags, ENT_FLAG.FACING_LEFT) and 256 or 0)
            table.move(look.pole(there, "deco_up"), 1, 4, 9, out)
            table.move(look.pole(there, "deco_down"), 1, 4, 13, out)
        end
        return out
    end
    local out = { op.what, w[1], w[3], w[4], w[5], w[6], op.any and 1 or 0 }
    if op.what == PUT then
        local x, y, pause = op.to.x, op.to.y, 0
        if mine then
            local sample = look.sample(group, f)
            x, y = sample.xs[op.to.i], sample.ys[op.to.i]
            local e = get_entity(sample.uids[op.to.i])
            if e == nil or (not op.moving and not look.still(e, x, y)) then
                return nil, "has moved since"
            end
            pause = op.moving and sample.gaits ~= nil and sample.gaits[op.to.i] or 0
        end
        out[7], out[8], out[9], out[10], out[11] = op.moving and 1 or 0, look.bits(x), look.bits(y), op.to[6], pause
    end
    return out
end

--- The block of this type that is there.
--- @return any?, any? # and whatever else is
function look.block(kind, x, y, layer)
    local uid = get_grid_entity_at(x, y, layer)
    local there = uid ~= nil and uid >= 0 and get_entity(uid) or nil
    if there ~= nil and math.floor(there.type.id) == kind then
        return there, nil
    end
    return nil, there
end

--- Which texture it has, in a number that means the same on every game (src/skins.lua).
--- @return integer # 0: not to be told
function look.skin(e)
    return Skins ~= nil and Skins.of(e) or 0
end

--- Which picture of that texture, plus one. 0: not to be told.
--- @return integer
function look.frame(e)
    local ok, n = pcall(function() return math.tointeger(e.animation_frame) end)
    return ok and n ~= nil and n >= 0 and n + 1 or 0
end

--- The edges a block shows, four bits: above, below, left, right. And four more for those
--- the blocks next to it show towards it. A block that breaks leaves such edges behind, and
--- Overlunky's fix_decorations gives them to blocks a level was made without (in room RAJY a
--- piece of mine wood looked slightly wrong).
--- @param want integer? # make them so
--- @return integer
function look.edges(block, x, y, layer, want)
    local bits = 0
    local function side(e, deco, name, bit)
        local ok, uid = pcall(function() return math.tointeger(e[deco]) end)
        if not ok or uid == nil then
            return -- not one with edges
        elseif want ~= nil and (uid >= 0) ~= (want & bit ~= 0) then
            pcall(function()
                if uid < 0 then
                    e:add_decoration(FLOOR_SIDE[name])
                else
                    e:remove_decoration(FLOOR_SIDE[name])
                end
            end)
        end
        bits = bits | (uid >= 0 and bit or 0)
    end
    for i, at in ipairs({ { "deco_top", "TOP", 0, 1, "deco_bottom", "BOTTOM" },
        { "deco_bottom", "BOTTOM", 0, -1, "deco_top", "TOP" }, { "deco_left", "LEFT", -1, 0, "deco_right", "RIGHT" },
        { "deco_right", "RIGHT", 1, 0, "deco_left", "LEFT" } }) do
        side(block, at[1], at[2], 1 << (i - 1))
        local uid = get_grid_entity_at(x + at[3], y + at[4], layer)
        local other = uid ~= nil and uid >= 0 and get_entity(uid) or nil
        if other ~= nil then
            side(other, at[5], at[6], 8 << i)
        end
    end
    return bits
end

--- A pole that hangs on a block (mine wood and pagodas have them, Overlunky's PoleDeco): its
--- type, where it is on the block, and which picture, with a bit for the way it faces and one
--- for having the block's own texture. It goes when the block breaks. All 0: there is none.
--- @param deco string # deco_up or deco_down
--- @return integer[]
function look.pole(block, deco)
    local ok, out = pcall(function()
        local e = get_entity(math.tointeger(block[deco]))
        local id = math.floor(e.type.id)
        return e.overlay.uid == block.uid and look.hangs(id) and { id, look.bits(e.x), look.bits(e.y),
            look.frame(e) & 0xFFFF | (test_flag(e.flags, ENT_FLAG.FACING_LEFT) and 0x10000 or 0)
            | (e:get_texture() == block:get_texture() and 0x20000 or 0) } or nil
    end)
    return ok and out or { 0, 0, 0, 0 }
end

--- Is this a type that only hangs there to be looked at?
--- @return boolean
function look.hangs(id)
    local ok, is = pcall(function() return get_type(id).search_flags & MASK.DECORATION ~= 0 end)
    return ok and is
end

--- Hang one on a block we made.
--- @param o integer[] # the order; the pole's four numbers begin at `i`
function look.hang(block, deco, o, i)
    pcall(function()
        if o[i] == 0 or math.tointeger(block[deco]) ~= -1 then
            return -- none, or a block that has none, or one that came with it
        end
        local uid = spawn_entity_over(o[i], block.uid, look.float(o[i + 1]), look.float(o[i + 2]))
        local e, frame = get_entity(uid), o[i + 3] & 0xFFFF
        if frame > 0 then
            e.animation_frame = frame - 1
        end
        if o[i + 3] & 0x10000 ~= 0 then
            e.flags = set_flag(e.flags, ENT_FLAG.FACING_LEFT)
        end
        if o[i + 3] & 0x20000 ~= 0 and e:get_texture() ~= block:get_texture() then
            e:set_texture(block:get_texture())
        end
        block[deco] = uid
    end)
end

--- One we made has to look like the other game's. What a level or a mod gives another texture
--- later has the one of its type at first, and gets it here (room RAJY's fish). One that comes
--- with another already is of a sort a hosted mod chose by dice, most likely: other dice may choose
--- the right one, so it is tried again twice.
--- @param a table # look.make's
--- @param code integer # look.skin there
--- @return string? why # it can't stay
--- @return string? note
function look.dress(e, a, code)
    local have = look.skin(e)
    if code == 0 or have == 0 or have == code then
        return nil, ""
    end
    if have ~= Skins.code(e.type.texture) and (a.odd or 0) < 2 then
        a.refused = true
        return " does not look the same", nil
    end
    local id = Skins.find(code)
    local ok, done = pcall(function() return id ~= nil and e:set_texture(id) end)
    return nil, ok and done and "" or " (in another look)"
end

--- Does it still lie where it did? The pull of the ground may show in its speed.
--- @return boolean
function look.still(e, x, y)
    return e.overlay == nil and math.abs(e.x - x) < 0.001 and math.abs(e.y - y) < 0.001
        and math.abs(e.velocityx) < 0.05 and math.abs(e.velocityy) < 0.05
end

--- One of ours that another game has not got, with everything it takes to make it.
--- @param row table # as it was at frame `f`; `i`: which of the sample's
--- @param any boolean? # it may have moved since
--- @return integer[]?, string?
function look.describe(group, f, row, any)
    local sample = look.sample(group, f)
    local e = sample ~= nil and get_entity(sample.uids[row.i]) or nil
    if e == nil or math.floor(e.type.id) ~= row[1] or e.overlay ~= nil then
        return nil, "is gone"
    elseif not any and not look.still(e, sample.xs[row.i], sample.ys[row.i]) then
        return nil, "has moved since"
    elseif any and e.health <= 0 then
        return nil, "is dead by now"
    elseif test_flag(e.flags, ENT_FLAG.SHOP_ITEM) then
        return nil, "belongs to a shop"
    end
    local function field(name)
        local ok, n = pcall(function() return e[name] end)
        n = ok and math.tointeger(n) or nil
        return n ~= nil and n > 0 and n or 0
    end
    local bag = row[1] == ENT_TYPE.ITEM_PICKUP_PLAYERBAG
    return { ADD, row[1], row[3], look.bits(e.x), look.bits(e.y), look.bits(e.velocityx), look.bits(e.velocityy),
        math.max(row[6], 0), any and 1 or 0, look.skin(e), field("inside"),
        bag and field("bombs") or 0, bag and field("ropes") or 0,
        test_flag(e.flags, ENT_FLAG.FACING_LEFT) and 1 or 0, look.pause(e), any and 0 or look.frame(e) }
end

-- -- the wrong game: doing it

--- An order that can be one.
--- @return boolean
function look.validOrder(o)
    local long = { [PUT] = 11, [RID] = 7, [ADD] = 16, [KILL] = 7, [BREAK] = 5, [BUILD] = 16, [LIKE] = 14 }
    if type(o) ~= "table" or long[o[1]] == nil or #o ~= long[o[1]] then
        return false
    end
    for _, n in ipairs(o) do
        if math.type(n) ~= "integer" then
            return false
        end
    end
    local places = { [PUT] = { 8, 9 }, [ADD] = { 4, 5, 6, 7 }, [LIKE] = { 8, 9, 11, 12 },
        [BUILD] = { 10, 11, 14, 15 } }
    for _, i in ipairs(places[o[1]] or {}) do
        if look.float(o[i]) == nil then
            return false
        end
    end
    if o[1] == BUILD and not ((o[9] == 0 or look.hangs(o[9])) and (o[13] == 0 or look.hangs(o[13]))) then
        return false
    end
    return (o[3] == 0 or o[3] == 1) and look.may()[o[1]][o[2]] == true
end

--- Is this for the floor and the run we are on, and one of our kinds?
--- @return boolean
function look.forUs(d)
    return look.current(d) and look.groups ~= nil and look.groups[d.g] ~= nil and math.type(d.n) == "integer"
        and type(d.o) == "table" and #d.o > 0 and #d.o <= module.MEND_OPS
end

--- Another game knows what is wrong here: the server, or the player whose game goes for the
--- room. Or it is what we have asked for ourselves (`lend`).
--- @param d table
--- @param slot integer
function module.onMend(d, slot)
    local m = look.mends()
    if m == nil or not look.forUs(d) then
        return
    end
    -- every game counts its orders from 1 on each floor
    local orders, key = {}, slot .. ":" .. d.n
    local lender = observer or (d.l == 1 and module.mate(slot) and math.tointeger(d.to) == Network.slot)
    if lender then
        local lent = m.lent[d.n]
        if lent == nil or lent.from ~= slot or lent.g ~= d.g then
            return
        end
        m.lent[d.n] = nil
        orders = table.move(lent.o, 1, #lent.o, 1, orders)
    elseif d.l ~= nil or (slot ~= serverSlot() and not module.mate(slot)) or math.tointeger(d.to) ~= Network.slot
        or m.done[key] then
        return
    else
        m.done[key] = true
    end
    for _, o in ipairs(d.o) do
        if not look.validOrder(o) or (lender and o[1] ~= ADD and o[1] ~= LIKE and o[1] ~= PUT and o[1] ~= BUILD) then
            return
        end
        orders[#orders + 1] = o
    end
    m.todo[#m.todo + 1] = { f = d.f, g = d.g, o = orders, from = not lender and slot or nil }
end

--- A player: the server, or the player whose game goes for the room, has not got these of ours.
--- @param d table
--- @param slot integer
function module.onLend(d, slot)
    local m = look.mends()
    if m == nil or observer or (slot ~= serverSlot() and not module.mate(slot))
        or math.tointeger(d.to) ~= Network.slot or not look.forUs(d) then
        return
    end
    local sample, orders, taken = look.sample(d.g, d.f), {}, {}
    for _, r in ipairs(sample ~= nil and d.o or {}) do
        if type(r) == "table" and look.groups[d.g].mask == MASK.FLOOR then
            -- a block that has been here all along is in nobody's sample: look whether it is there
            local ok, order = pcall(look.order, { what = BUILD, row = { r[1], -2, r[2], r[3], r[4], 0 } }, true, d.g, d.f)
            orders[#orders + 1] = ok and order or nil
        end
        local i = type(r) == "table" and look.find(sample, r[1], r[2], r[3], r[4], r[5], taken) or nil
        if i ~= nil then
            local living = look.groups[d.g].mask == MASK.MONSTER or look.groups[d.g].mask == MASK.MOUNT
            local row = { r[1], 0, r[2], r[3], r[4], r[5], i = i }
            if #r == 10 then
                orders[#orders + 1] = look.order({ what = r[10] == PUT and PUT or LIKE, moving = true, to = row,
                    row = { r[1], 0, r[6], r[7], r[8], r[9] } }, true, d.g, d.f)
            else
                orders[#orders + 1] = look.describe(d.g, d.f, row, living)
            end
        end
    end
    if #orders > 0 then
        local between = module.mate(slot)
        look.send({ k = "mend", f = d.f, g = d.g, n = d.n, o = orders, to = between and slot or nil, l = between and 1 or nil })
    end
end

--- Which of a sample's lies about just like this?
--- @param taken table # those that are meant already
--- @return integer?
function look.find(sample, kind, layer, x, y, hp, taken)
    local rows = sample.rows
    for at = 1, sample.last, 6 do
        local i = at // 6 + 1
        if rows[at] == kind and rows[at + 1] == 0 and rows[at + 2] == layer and rows[at + 3] == x and rows[at + 4] == y
            and rows[at + 5] == hp and not taken[i] then
            taken[i] = true
            return i
        end
    end
    return nil
end

--- Nobody is there: a block would crush them.
--- @return boolean
function look.nobody(x, y, layer)
    local box = AABB:new(x - 0.5, y + 0.5, x + 0.5, y - 0.5)
    return #get_entities_overlapping_hitbox(0, MASK.PLAYER | MASK.MOUNT | MASK.MONSTER, box, layer) == 0
end

--- Is somebody on it, or something? They would go where it goes.
--- @return boolean
function look.loaded(uid)
    return #entity_get_items_by(uid, 0, MASK.PLAYER | MASK.MOUNT | MASK.MONSTER | MASK.ITEM) > 0
end

--- Do one thing. `a` says what and to which of ours.
--- @param a table # look.settle's
--- @return string? done, string? why # or why not
function look.act(a)
    local o = a.o
    local what, kind, layer = o[1], o[2], o[3]
    if what == BREAK or what == BUILD then
        local x, y = o[4] / 100, o[5] / 100
        local block, other = look.block(kind, x, y, layer)
        local text = string.format("%s %.0f,%.0f%s", look.name(kind), x, y, layer ~= 0 and " L1" or "")
        if what == BREAK then
            if block == nil then
                return nil, text .. " is not there"
            end
            block:kill(true, nil) -- as a bomb does it
            return text .. " is broken"
        end
        if block ~= nil then
            return nil, text .. " is there already"
        elseif other ~= nil then
            return nil, text .. ": something else is there"
        elseif not look.nobody(x, y, layer) then
            return nil, text .. ": somebody is there"
        end
        local new = get_entity(spawn_grid_entity(kind, x, y, layer))
        if new == nil or math.floor(new.type.id) ~= kind then
            return nil, text .. " could not be made"
        end
        pcall(function() update_liquid_collision_at(x, y, true, layer) end)
        look.dress(new, { odd = 2 }, o[6])
        if o[7] > 0 then
            new.animation_frame = o[7] - 1
        end
        new.flags = o[8] & 256 ~= 0 and set_flag(new.flags, ENT_FLAG.FACING_LEFT) or clr_flag(new.flags, ENT_FLAG.FACING_LEFT)
        look.edges(new, x, y, layer, o[8])
        look.hang(new, "deco_up", o, 9)
        look.hang(new, "deco_down", o, 13)
        return text .. " is back"
    end
    if what == ADD then
        return look.make(o, kind, layer, a)
    end
    local e = a.uid ~= nil and get_entity(a.uid) or nil
    local text = string.format("%s %.2f,%.2f", look.name(kind), a.x, a.y)
    if e == nil or math.floor(e.type.id) ~= kind then
        return nil, text .. " is gone already"
    elseif e.overlay ~= nil then
        return nil, text .. ": somebody has it"
    elseif test_flag(e.flags, ENT_FLAG.SHOP_ITEM) then
        return nil, text .. " belongs to a shop"
    elseif o[7] ~= 1 and not look.still(e, a.x, a.y) then
        return nil, text .. " has moved since"
    elseif (what == RID or e.type.search_flags & (MASK.MOUNT | MASK.ACTIVEFLOOR) ~= 0) and look.loaded(a.uid) then
        return nil, text .. " has something on it"
    end
    if what == KILL then
        if e.health <= 0 then
            return nil, text .. " is dead already"
        end
        e:kill(false, nil)
        return text .. " dies"
    elseif what == RID then
        e:destroy()
        return text .. " is gone"
    end
    local x, y = look.float(o[8]), look.float(o[9])
    local to = string.format(" to %.2f,%.2f", x, y)
    if what == PUT and o[7] == 1 then
        x, y = e.x + (x - a.x), e.y + (y - a.y) -- that far, from where it is by now
    end
    if x ~= e.x or y ~= e.y then
        if not module.roomFor(e, layer, x - e.x, y - e.y) then
            return nil, text .. to .. ": something solid is there"
        elseif e.type.search_flags & MASK.ACTIVEFLOOR ~= 0 and not look.nobody(x, y, layer) then
            return nil, text .. to .. ": somebody is there"
        end
        e:set_position(x, y)
        if o[7] ~= 1 then
            e.velocityx, e.velocityy = 0, 0
        end
    end
    if what == PUT and o[7] == 1 and o[11] ~= a.pause then
        pcall(function() e.walk_pause_timer = e.walk_pause_timer + o[11] - a.pause end)
    elseif what == LIKE then
        e.velocityx, e.velocityy = look.float(o[11]), look.float(o[12])
        look.walkLike(e, o[13], o[14])
    end
    -- the difference at that look, on what it has by now
    local hp = o[10] > 0 and o[6] > 0 and e.health > 0 and math.max(1, e.health + o[10] - o[6]) or e.health
    if hp ~= e.health then
        to = to .. string.format(" health %d -> %d", e.health, hp)
        e.health = hp
    end
    return text .. to
end

--- How many of a type there are, wherever they are.
--- @param sample table? # there and then, and not here and now
--- @return integer
function look.many(kind, sample)
    if sample == nil then
        return #get_entities_by(kind, MASK.ANY, LAYER.BOTH)
    end
    local n = 0
    for at = 1, sample.last, 6 do
        n = n + (sample.rows[at] == kind and 1 or 0)
    end
    return n
end

--- Are there more of a type by now than at that look, not counting what we did about it?
--- @return boolean
function look.grown(m, kind, sample)
    if sample == nil then
        return true -- nobody knows
    end
    local n = look.many(kind) - look.many(kind, sample)
    for _, c in ipairs(m.counts) do
        if c.kind == kind and c.at > sample.f then
            n = n - c.by
        end
    end
    return n > 0
end

--- Make one that is missing here.
--- @param a table # `grown`: there are more of them by now than when it was found missing.
--- `odd`: how often such a one came out as another sort. `refused`: this one did
--- @return string?, string?
function look.make(o, kind, layer, a)
    local x, y, vx, vy = look.float(o[4]), look.float(o[5]), look.float(o[6]), look.float(o[7])
    local text = string.format("%s %.2f,%.2f", look.name(kind), x, y)
    if a.grown then
        return nil, text .. " may have come by itself"
    end
    local block = get_type(kind).search_flags & MASK.ACTIVEFLOOR ~= 0
    if block and not look.nobody(x, y, layer) then
        return nil, text .. ": somebody is there"
    end
    -- what a hosted mod would have it replaced by, it is already
    local uid = (spawn_entity_nonreplaceable or spawn_entity)(kind, x, y, layer, vx, vy)
    local e = uid ~= nil and uid >= 0 and get_entity(uid) or nil
    local why, note = nil, nil
    if e == nil or math.floor(e.type.id) ~= kind then
        why = " became something else"
    elseif not module.roomFor(e, layer, 0, 0) then
        why = ": something solid is there"
    else
        why, note = look.dress(e, a, o[10])
    end
    if why ~= nil then
        if e ~= nil then
            e:destroy()
        end
        return nil, text .. why
    end
    if o[8] > 0 and e.health ~= o[8] then
        e.health = o[8]
    end
    if o[11] > 0 then
        pcall(function() e.inside = o[11] end)
    end
    if kind == ENT_TYPE.ITEM_PICKUP_PLAYERBAG then
        e.bombs, e.ropes = o[12], o[13]
    end
    if o[9] == 1 then
        look.walkLike(e, o[14], o[15])
    end
    if o[16] > 0 then
        e.animation_frame = o[16] - 1
    end
    return text .. " is here too" .. note
end

--- Do all of an order, and leave this frame's dice as they were.
--- @param acts table[]
--- @return string[] done, string[] whyNot
function look.settle(acts)
    local dice, done, whyNot = {}, {}, {}
    pcall(function()
        for class = 0, 9 do
            dice[class] = { prng:get_pair(class) }
        end
    end)
    for _, a in ipairs(acts) do
        local ok, did, why = pcall(look.act, a)
        if not ok then
            whyNot[#whyNot + 1] = look.name(a.o[2]) .. " failed: " .. tostring(did)
        elseif did ~= nil then
            done[#done + 1], a.done = did, true
        else
            whyNot[#whyNot + 1] = why
        end
    end
    pcall(function()
        for class = 0, 9 do
            prng:set_pair(class, dice[class][1], dice[class][2])
        end
    end)
    return done, whyNot
end

--- The gate, on every frame that goes ahead, before the frame's own look at the world.
--- @param replaying boolean
function module.settleMends(replaying)
    if replaying and module.world ~= nil then
        module.world.skip = {} -- the same uid may be another thing after a replay
    end
    local m = look.mends()
    if m == nil then
        return
    end
    for _, made in ipairs(m.made) do
        if made.at == offset then
            look.settle(made.acts)
        end
    end
    if replaying then
        return
    end
    if get_local_state().loading ~= FADE.NONE or module.rollbackVeto() ~= nil then
        return
    end
    SafeCall("inputSync:mendPart", look.part, m)
    if #m.todo == 0 then
        return
    end
    local todo = m.todo
    m.todo = {}
    if floorMismatchSeq == seq and not module.refereed() then
        look.once(m, "floor", "MEND: nothing is put right here, this floor was generated differently")
        return
    end
    for _, job in ipairs(todo) do
        local sample, acts, taken, lost = look.sample(job.g, job.f), {}, {}, {}
        local last = m.last[job.g]
        if last ~= nil and last.f ~= job.f and last.at > job.f then
            -- it was on a slow way: what it is about has been put right since that look
            lost[1], job.o = "all of it is from before the last one", {}
        end
        for _, o in ipairs(job.o) do
            local a = { o = o, grown = o[1] == ADD and look.grown(m, o[2], sample), odd = m.odd[o[2]] }
            if o[1] == PUT or o[1] == RID or o[1] == KILL or o[1] == LIKE then
                local i = sample ~= nil and look.find(sample, o[2], o[3], o[4], o[5], o[6], taken) or nil
                if i ~= nil then
                    a.uid, a.x, a.y = sample.uids[i], sample.xs[i], sample.ys[i]
                    a.pause = sample.gaits ~= nil and sample.gaits[i] or 0
                else
                    a = nil
                    lost[#lost + 1] = look.name(o[2]) .. " was not here then"
                end
            end
            acts[#acts + 1] = a
        end
        local done, whyNot = look.settle(acts)
        table.move(whyNot, 1, #whyNot, #lost + 1, lost)
        for _, a in ipairs(acts) do
            m.odd[a.o[2]] = (m.odd[a.o[2]] or 0) + (a.refused and 1 or 0)
        end
        if #done > 0 then
            m.made[#m.made + 1] = { at = offset, acts = acts }
            m.last[job.g] = { at = offset, f = job.f }
            for _, a in ipairs(acts) do
                if a.done and (a.o[1] == ADD or a.o[1] == RID) then
                    m.counts[#m.counts + 1] = { at = offset, kind = a.o[2], by = a.o[1] == ADD and 1 or -1 }
                end
            end
        end
        if DesyncLog ~= nil and DesyncLog.event ~= nil then
            DesyncLog.event("MENDED at %d:%d, the %s as %s them: %s%s", seq, offset, look.groups[job.g].name,
                observer and "every player has" or job.from == nil and "every other player has"
                or inRoster(job.from) and "slot " .. job.from .. " has" or "the server has",
                #done > 0 and look.list(done) or "nothing", #lost > 0 and " | not: " .. look.list(lost) or "")
        end
    end
end

--- What of a kind is nearest to anybody alive here, among what `fits` takes.
--- @return any, number? # and how far it is
function look.nearest(mask, fits)
    local best, near = nil, nil
    for _, uid in ipairs(get_entities_by(0, mask, LAYER.BOTH)) do
        local e = get_entity(uid)
        if e ~= nil and e.overlay == nil and not test_flag(e.flags, ENT_FLAG.SHOP_ITEM) and fits(e) then
            for coopIndex = 1, 4 do
                local player = coopSlots[coopIndex] ~= nil and get_player(coopIndex, false) or nil
                if player ~= nil and player.health > 0 and player.layer == e.layer then
                    local at = player:get_absolute_position()
                    local away = math.sqrt((at.x - e.x) ^ 2 + (at.y - e.y) ^ 2)
                    if near == nil or away < near then
                        best, near = e, away
                    end
                end
            end
        end
    end
    return best, near
end

--- A test of all this in the game (TESTING.md test 5): with `mo_world.on` in its pack folder
--- something is wrong with the world every ten seconds, on this game alone, near a player.
function look.part(m)
    if offset == 0 or offset % 600 ~= 0 or offset > 3600
        or not (serverSlot() ~= nil or module.refereed() or (observer and Network.isWorldHost())) then
        return
    end
    local handle = io.open(PackPath("mo_world.on"), "r")
    if handle == nil then
        return
    end
    handle:close()
    local may, step, did = look.may(), offset // 600, nil
    local function named(e)
        return string.format("%s at %.2f,%.2f", look.name(math.floor(e.type.id)), e.x, e.y)
    end
    local function lies(what)
        return look.nearest(MASK.ITEM, function(e)
            return may[what][math.floor(e.type.id)] and look.still(e, e.x, e.y)
        end)
    end
    local function lives(what)
        return look.nearest(MASK.MONSTER, function(e)
            return may[what][math.floor(e.type.id)] and e.health > 0
        end)
    end
    if step == 1 or step == 5 then
        local e = lies(PUT)
        if e ~= nil and step == 1 then
            did = named(e) .. " is gone"
            e:destroy()
        elseif e ~= nil then
            for _, dx in ipairs({ 1.5, -1.5, 1, -1 }) do
                if did == nil and module.roomFor(e, e.layer, dx, 0.5) then
                    did = named(e) .. string.format(" is %.1f to the side", dx)
                    e:set_position(e.x + dx, e.y + 0.5)
                end
            end
        end
    elseif step == 2 then
        for coopIndex = 1, 4 do
            local player = coopSlots[coopIndex] ~= nil and get_player(coopIndex, false) or nil
            for _, dx in ipairs(player ~= nil and player.health > 0 and { 2, -2, 3, -3 } or {}) do
                local at = player:get_absolute_position()
                if did == nil and take.clear(at.x + dx, at.y, player.layer) then
                    local e = get_entity(spawn_entity(ENT_TYPE.ITEM_GOLDBAR, at.x + dx, at.y, player.layer, 0, 0))
                    did = e ~= nil and named(e) .. " is one too many" or nil
                end
            end
        end
    elseif step == 3 then
        local e = look.nearest(MASK.FLOOR, function(e)
            local id = math.floor(e.type.id)
            if not may[BUILD][id] then
                return false
            end
            for coopIndex = 1, 4 do -- not from under anybody
                local player = coopSlots[coopIndex] ~= nil and get_player(coopIndex, false) or nil
                local at = player ~= nil and player:get_absolute_position() or nil
                if at ~= nil and math.abs(at.x - e.x) < 2.5 and math.abs(at.y - e.y) < 2.5 then
                    return false
                end
            end
            return true
        end)
        if e ~= nil then
            did = named(e) .. " is broken"
            e:kill(true, nil)
        end
    else
        local e = lives(step == 4 and KILL or RID)
        if e ~= nil then
            did = named(e) .. (step == 4 and " is dead" or " is gone")
            if step == 4 then
                e:kill(false, nil)
            else
                e:destroy()
            end
        end
    end
    if DesyncLog ~= nil and DesyncLog.event ~= nil then
        DesyncLog.event("PART (mo_world.on) at %d:%d, on this game alone: %s", seq, offset,
            did or "nothing near for the turn of " .. ({ "a thing that goes", "one too many", "a broken block",
                "a dead monster", "a thing moved", "a monster that goes" })[step])
    end
end

-- -------------------------------------------------------------- input wire

-- One bad connection no longer holds everyone (coverv=1, dev127). A frame is played once
-- everyone's input for it is here, so one player whose packets stopped for half a second
-- stopped the game for all. Now the relay decides that player's frames, repeating their last
-- input (server.py, "a late player"). What it decides IS their input: on every game, and on
-- their own, or its world would not be the others'.
--
-- So our own frames are no longer ours alone to say, and there are two ways to play them.
-- Ahead, as ever: as recorded, before the relay can have answered. It decides nothing while
-- it hears from us, so this lasts as long as its answers come (`own`, one to every packet).
-- Or careful: only frames it has confirmed. That is where a game is that heard nothing for a
-- moment, or was told that something was decided for it, until the relay says that it is in
-- step again. A careful game may be behind by as much as it missed. Then what is pressed is
-- recorded for the frame the others will need next, not for one long decided, and the frames
-- between are played several at a time (module.catchUp, Rollback.forward).
--
-- Levels only. At a door everybody waits for everybody, as before.
module.COVER = {
    ACK_MS = 60,      -- an answer this much later than usual: our next frame may not be ours
    CAREFUL_MS = 110, -- ...and this much: play only what is confirmed
    BLIND_MS = 500,   -- nothing heard for so long: whoever plays here sees a still picture
    AHEAD = 100,      -- never record further than this past what is settled
    LEAD = 2,         -- careful: our input is to be there this many frames early...
    LEAD_MOST = 30,   -- ...or more, up to this, as long as it still comes too late
    SEND = 120,       -- no more frames of our input than this in one packet
    FILL_MS = 100,    -- ask the relay this often for a frame that did not come
    TRIP_MS = 1000,   -- round trips count for this long
    STANDS_MS = 1500, -- held up for this long: whatever it is, it is not catching up
    CUSHION = 3,      -- catching up, leave so many frames of everyone's input, for a smooth end
    STEPS = 6,        -- ...and take so many more frames in one, at most
    STEPS_MS = 20,    -- ...and none after this much time
}

--- Can this game play several frames at once, to catch up with the others? With rollback on it
--- plays our own frames again, and must find them as they were.
--- @return boolean
function module.coverable()
    return Rollback ~= nil and Rollback.forward ~= nil and type(rawget(_G, "update_state")) == "function"
        and not (Rollback.enabled ~= nil and Rollback.enabled())
end

--- A screen begins: what is known of our own input on it.
function module.coverScreen()
    local old = module.cover or {}
    local now = get_ms()
    if old.on then
        module.coverSay()
    end
    module.cover = {
        on = Network.lateInputs == true and not observer and engagedScreen == SCREEN.LEVEL
            and module.coverable(),
        known = INPUT_DELAY - 1, -- our input is settled, and here, up to this frame
        decided = -1,            -- the last frame of it that we know the relay decided
        careful = false,
        asking = nil,            -- the first packet that said we are not careful any more
        tails = {}, far = {}, askedMs = {}, -- the others' input: without a gap up to, seen up to
        wanted = nil, wantedMs = 0,         -- the frame the others need about now...
        front = nil,                        -- ...and the one they are on
        lead = module.COVER.LEAD, leadMs = 0, -- how early our input is sent, and since when
        pruned = 0, -- our own input before this frame is gone
        num = old.num or 0, sent = old.sent or {}, answered = old.num or 0, answeredMs = now,
        heardMs = now, trips = old.trips or {}, low = old.low or 0, high = old.high or 0,
        usual = old.usual or tonumber(Network.pingMs) or 0,
        waitsFor = 0, waits = false, seq = seq,
        began = nil, taken = 0, other = 0, steps = 0,
        partAt = 600, -- the next turn of a test (module.latePart)
    }
    if module.cover.on and Joins ~= nil and Joins.arrives(seq) then
        module.coverCareful("coming into the run") -- the others have played some of it already
    end
end

--- Is anybody left whose game could need our input?
--- @return boolean
function module.coverAlone()
    for _, netSlot in pairs(coopSlots) do
        if netSlot ~= Network.slot and goneSlots[netSlot] == nil then
            return false
        end
    end
    return true
end

--- What goes along with every packet of ours: see server.py, hear_input.
--- @return integer[]
function module.coverPlace()
    local c = module.cover
    c.num = c.num + 1
    c.sent[c.num] = get_ms()
    c.sent[c.num - 600] = nil
    -- whom we wait for, or have waited for since the last packet: a short wait can begin and end between two
    local whom = c.waitsFor
    if not c.waits then
        c.waitsFor = 0
    end
    return { c.num, offset, c.known, c.careful and 1 or 0, c.low, c.high, whom }
end

--- A round trip, as the frames of this game let us see it.
--- @param ms integer
function module.coverTrip(ms)
    local c, now = module.cover, get_ms()
    ms = math.floor(math.max(0, math.min(ms, 5000)))
    c.trips[#c.trips + 1] = { now, ms }
    while #c.trips > 1 and (now - c.trips[1][1] > module.COVER.TRIP_MS or #c.trips > 80) do
        table.remove(c.trips, 1)
    end
    c.low, c.high = ms, ms
    for _, trip in ipairs(c.trips) do
        c.low, c.high = math.min(c.low, trip[2]), math.max(c.high, trip[2])
    end
    -- what is usual follows slowly, or one bad second would pass for it
    c.usual = c.usual <= 0 and ms or c.usual + (ms - c.usual) / 32
end

--- Play only what is confirmed, from here on.
--- @param why string
function module.coverCareful(why)
    local c = module.cover
    c.asking = nil
    if c.careful then
        return
    end
    c.careful = true
    c.lead, c.leadMs = module.COVER.LEAD, get_ms()
    if c.began == nil then
        c.began, c.taken, c.other, c.steps = get_ms(), 0, 0, 0
        c.at, c.why = offset, why
    end
end

--- What came of it, for the log.
function module.coverSay()
    local c = module.cover
    if c.began ~= nil and DesyncLog ~= nil and DesyncLog.event ~= nil and (c.taken > 0 or c.steps > 0) then
        DesyncLog.event("LATE: we were, from %d:%d (%s) for %d ms: %d frame(s) of our input decided by the relay,"
            .. " %d of them played otherwise here before, %d frame(s) caught up", c.seq, c.at, c.why,
            get_ms() - c.began, c.taken, c.other, c.steps)
    end
    c.began = nil
end

--- ...or no longer.
function module.coverFree()
    module.cover.asking = nil
    module.coverSay()
end

--- Our packets arrive, and is what they say of the frames the others need next too late or
--- in time? The way there takes longer than the shortest one when a machine has its hands
--- full, or the connection is uneven. Then nothing we press would ever count.
--- @param tooLate boolean
function module.coverLead(tooLate)
    local c, now = module.cover, get_ms()
    if tooLate and now - c.leadMs > c.low + 50 then -- the last change has had its effect
        c.lead, c.leadMs = math.min(c.lead + 3, module.COVER.LEAD_MOST), now
    elseif not tooLate and now - c.leadMs > 2000 then
        c.lead, c.leadMs = math.max(c.lead - 1, module.COVER.LEAD), now
    end
end

--- The relay's answer: what our own input is.
--- @param msg table
function module.onOwn(msg)
    local c = module.cover
    if c == nil or not c.on or not active or not engaged or msg.epoch ~= Network.inputEpoch or msg.s ~= seq then
        return
    end
    local p, n, d = math.tointeger(msg.p), math.tointeger(msg.n), math.tointeger(msg.d)
    local mine = inputBuf[Network.slot] ~= nil and inputBuf[Network.slot][seq] or nil
    if p == nil or n == nil or d == nil or mine == nil then
        return
    end
    local now = get_ms()
    c.heardMs = now
    local fresh = p > c.answered
    if fresh then
        c.answered = p
        local at = c.sent[p]
        if at ~= nil then
            c.answeredMs = math.max(c.answeredMs, at)
            module.coverTrip(now - at)
        end
    end
    local news = d > c.known
    c.decided = math.max(c.decided, d)
    if news then
        module.coverCareful("decided by the relay")
    end
    if fresh and c.careful then
        module.coverLead(news and mine[d] ~= nil) -- we had an input for that one
    end
    if not news then
        -- nothing after the last frame we know was decided: up to there it is as we sent it
        c.known = math.max(c.known, math.min(n, myRecorded))
    elseif type(msg.i) == "table" and math.type(msg.f) == "integer" and msg.f <= c.known + 1 then
        for j, value in ipairs(msg.i) do
            local f = msg.f + j - 1
            value = math.tointeger(tonumber(value)) or 0
            if f > c.known then
                if mine[f] ~= value then
                    c.taken = c.taken + 1
                    if f < offset then
                        c.other = c.other + 1 -- played already, on what we had recorded
                    end
                    mine[f] = value
                end
                c.known = f
            end
        end
        myRecorded = math.max(myRecorded, c.known)
    end
    if p >= c.answered then
        c.wanted, c.front, c.wantedMs = math.tointeger(msg.w), math.tointeger(msg.a), now
    end
    if news then
        return
    elseif fresh and msg.go == 1 then
        module.coverCareful("too slow for this run's delay")
    elseif fresh and c.careful and msg.ok == 1 then
        c.careful, c.asking = false, c.num + 1 -- still only what is confirmed, until it knows
    elseif fresh and c.asking ~= nil and p >= c.asking and msg.u ~= 1 then
        module.coverFree()
    end
end

--- A test of all this in the game (TESTING.md test 5): with `mo_late.on` in its pack folder
--- this game's connection fails ten seconds into each level and every fifteen after that.
function module.latePart()
    local c = module.cover
    c.partAt = offset + 900
    local handle = io.open(PackPath("mo_late.on"), "r")
    if handle == nil then
        return
    end
    handle:close()
    module.lateParts = (module.lateParts or 0) % 4 + 1
    local ms, way, said = table.unpack(({ { 1000, "both", "nothing gets through" },
        { 500, "up", "nothing of ours gets out" }, { 500, "wait", "everything stands still" },
        { 3000, "both", "nothing gets through" } })[module.lateParts])
    Network.cutWire(ms, way)
    if DesyncLog ~= nil and DesyncLog.event ~= nil then
        DesyncLog.event("PART (mo_late.on) at %d:%d, on this game alone: %s for %.1f s", seq, offset, said, ms / 1000)
    end
end

--- The gate, on every rendered frame: have the relay's answers stopped?
function module.coverWatch()
    local c = module.cover
    if c == nil or not c.on then
        return
    end
    if offset >= c.partAt then
        module.latePart()
    end
    if not c.careful and get_ms() - c.answeredMs > c.usual + module.COVER.CAREFUL_MS and not module.coverAlone() then
        module.coverCareful("no answer")
    end
    -- a frame that others sent and we never got: not after a stall, as ever, but at once
    for _, netSlot in pairs(coopSlots) do
        if netSlot ~= Network.slot then
            local tail, gone = module.coverTail(netSlot), goneSlots[netSlot]
            if tail < offset + 60 and (tail < (c.far[netSlot] or -1) or tail < c.known)
                and get_ms() - (c.askedMs[netSlot] or 0) >= module.COVER.FILL_MS and Network.requestFill ~= nil
                and (gone == nil or (gone.seq == seq and tail < gone.upto) or gone.seq > seq) then
                c.askedMs[netSlot] = get_ms()
                Network.requestFill(netSlot, seq, tail + 1)
            end
        end
    end
end

--- Up to which frame is another player's input here, without a gap?
--- @param netSlot integer
--- @return integer
function module.coverTail(netSlot)
    local c = module.cover
    local buf = inputBuf[netSlot] ~= nil and inputBuf[netSlot][seq] or {}
    local tail = math.max(c.tails[netSlot] or -1, offset - 1)
    while buf[tail + 1] ~= nil do
        tail = tail + 1
    end
    c.tails[netSlot] = tail
    return tail
end

--- The frame to record what is pressed now for: `target`, or if the others are further
--- than that already, the one they will need when it gets to them.
--- @param target integer # INPUT_DELAY from here
--- @return integer
function module.coverTarget(target)
    local c = module.cover
    if (c.careful or c.asking ~= nil) and c.wanted ~= nil then
        local there = c.wanted + math.ceil((get_ms() - c.wantedMs + c.low) * 60 / 1000) + c.lead
        target = math.max(target, math.min(there, math.max(c.known, c.decided) + module.COVER.AHEAD))
    end
    return target
end

--- Is our own input for the next frame what it will be everywhere?
--- @return boolean
function module.coverSettled()
    local c = module.cover
    if c == nil or not c.on or offset <= c.known then
        return true
    end
    if c.careful or c.asking ~= nil then
        return false
    end
    return get_ms() - c.answeredMs <= c.usual + module.COVER.ACK_MS or module.coverAlone()
end

--- How many frames from here on could be played at once?
--- @return integer
function module.coverReady()
    local c = module.cover
    local upto = c.known
    for _, netSlot in pairs(coopSlots) do
        if netSlot ~= Network.slot then
            local tail, gone = module.coverTail(netSlot), goneSlots[netSlot]
            if gone == nil or (gone.seq == seq and tail < gone.upto) or gone.seq > seq then
                upto = math.min(upto, tail)
            end
        end
    end
    return upto - offset + 1
end

--- How many frames are the others ahead of this game?
--- @return number
function module.coverBehind()
    local c = module.cover
    if c.front == nil or get_ms() - c.wantedMs > module.COVER.BLIND_MS then
        return module.coverReady() - INPUT_DELAY -- in step there are never more to play
    end
    return c.front + (get_ms() - c.wantedMs + c.low / 2) * 60 / 1000 - offset
end

--- The end of a frame (the last tail of POST_UPDATE): behind the others, and their input
--- and ours is here? Play on through some of it at once.
function module.catchUp()
    local c = module.cover
    if c == nil or not c.on or not (c.careful or c.asking ~= nil) or not active or not engaged or heldNow
        or not Network.isInRun() then
        return
    end
    local function further()
        local taking = module.take ~= nil and module.take.now ~= nil
        return engaged and not taking and stallStartMs == nil and module.coverReady() > module.COVER.CUSHION
            and module.coverBehind() >= 1
    end
    if module.coverBehind() >= 2 and further() then
        -- What else ends this frame, and the engine may only get to after us. Both do it once.
        module.noteDraws()
        if EventSync ~= nil and EventSync.sweepTick ~= nil then
            SafeCall("eventSync:pollSweepParked", EventSync.sweepTick)
        end
        c.steps = c.steps + Rollback.forward(module.COVER.STEPS, module.COVER.STEPS_MS, further)
    end
end

local function sendRecentInputs()
    local mine = (inputBuf[Network.slot] or {})[seq]
    if mine == nil or myRecorded < 0 then
        -- Worth saying while stalled: if we are not sending, the other machine can
        -- never be unblocked, and the two starve each other by construction.
        if stallStartMs ~= nil and DesyncLog ~= nil and DesyncLog.event ~= nil
            and get_ms() >= sendSilentNoticeMs then
            sendSilentNoticeMs = get_ms() + 3000
            DesyncLog.event("SEND SKIPPED while stalled: seq %d has %s buffer, myRecorded %d",
                seq, mine == nil and "no" or "a", myRecorded)
        end
        return
    end
    local base, upto = math.max(0, myRecorded - REDUNDANCY + 1), myRecorded
    local cover = module.cover
    if cover == nil or not cover.on then
        cover = nil
    else
        -- everything that is not settled yet, or the relay would have a hole
        base = math.min(base, math.max(cover.known, cover.decided) + 1)
        upto = math.min(upto, base + module.COVER.SEND - 1) -- the rest once this has arrived
    end
    local list = {}
    for f = base, upto do
        list[#list + 1] = mine[f] or 0
    end
    -- `h`: our sim is held (see localHeld), so the peer must not read the seq we
    -- are stuck on as a desync. Absent rather than 0 when running, so a packet
    -- from a build without it means exactly what it always did.
    -- Nor one that is catching up, or that heard nothing until a moment ago: with everybody's
    -- input at hand it only has to play on. Unless it stands still. A game is careful until it
    -- hears that it is in step, and once the others have gone through a door that it never saw,
    -- there is nobody to be in step with. From dev127 to dev128 it said `h` for ever then, and
    -- both sides waited for each other for good.
    local stands = stallStartMs ~= nil and get_ms() - stallStartMs > module.COVER.STANDS_MS
    local held = localHeld or (cover ~= nil and not stands and (cover.careful or cover.asking ~= nil))
        or (Network.lateInputs and (get_ms() - (module.rxMs or 0) > 1000 or get_ms() - (module.backMs or 0) < 1000))
    Network.sendState({ s = seq, f = base, i = list, h = held and 1 or nil, epoch = Network.inputEpoch,
        l = cover ~= nil and module.coverPlace() or nil })
    -- While stalled, prove we are still putting the frames the peer is waiting on
    -- back on the wire. If this says we resend offsets covering theirs and their rx
    -- counter never moves, the packets are not crossing and it is not lockstep.
    if stallStartMs ~= nil and DesyncLog ~= nil and DesyncLog.event ~= nil
        and get_ms() >= sendNoticeMs then
        sendNoticeMs = get_ms() + 3000
        DesyncLog.event("SEND while stalled: seq %d offsets %d..%d (%d frames)",
            seq, base, myRecorded, #list)
    end
end

--- rx diagnostics, visible from the console (MO_DEBUG etc)
module.rxCount = 0
module.lastRx = ""

--- @param netSlot integer
--- @param data { s: integer, f: integer, i: integer[] }
local function onRemoteInputs(netSlot, data)
    if type(data) ~= "table" or type(data.i) ~= "table" then
        return
    end
    if Network.inputEpoch ~= data.epoch then
        return
    end
    local perSlot = inputBuf[netSlot]
    if perSlot == nil then
        return
    end
    module.rxCount = module.rxCount + 1
    module.lastRx = string.format("slot%s s%s f%s n%d",
        tostring(netSlot), tostring(data.s), tostring(data.f), #data.i)
    local theirSeq = math.floor(tonumber(data.s) or 0)
    if data.by ~= nil then
        -- decided by the relay, because they are late: it says nothing of where they are
        module.noteDecided(netSlot, theirSeq, math.floor(tonumber(data.f) or 0) + #data.i - 1)
    else
        -- latest-wins record of which sequence (= which screen) the peer is on,
        -- and that they are alive: the stall-desync detector reads these
        remoteLastSeq[netSlot] = theirSeq
        remoteLastRxMs[netSlot] = get_ms()
        if get_ms() - (module.rxMs or 0) > 1000 then
            module.backMs = get_ms() -- after a silence: see stallDesyncRole
        end
        module.rxMs = get_ms()
        if tonumber(data.h) == 1 then
            remoteHeldMs[netSlot] = get_ms()
        end
    end
    module.acceptInputs(netSlot, theirSeq, math.floor(tonumber(data.f) or 0), data.i)
    if module.cover ~= nil and theirSeq == seq then
        module.cover.far[netSlot] = math.max(module.cover.far[netSlot] or -1,
            math.floor(tonumber(data.f) or 0) + #data.i - 1)
    end
    -- Nothing is pruned here any more. This used to drop the sender's screen before
    -- last (`theirSeq - 2`), which was safe only while nobody could be two screens
    -- behind the sender. A simulation server can be: room EVVR's was still on 1-3 when
    -- the players' first packets from 1-4 arrived, and those packets deleted the 1-3
    -- inputs it was simulating from. Screens behind our own are dropped in engage().
end

--- The relay decided a late player's input: say so in the log, once each time.
--- @param netSlot integer
--- @param s integer
--- @param f integer
function module.noteDecided(netSlot, s, f)
    module.lateSaid = module.lateSaid or {}
    local now, last = get_ms(), module.lateSaid[netSlot]
    module.lateSaid[netSlot] = now
    if (last == nil or now - last > 1500) and DesyncLog ~= nil and DesyncLog.event ~= nil then
        DesyncLog.event("LATE: slot %d is, at %d:%d. The relay repeats their last input and we play on", netSlot, s, f)
    end
end

--- A frame was played on a guess at a peer's input that turned out wrong: from that
--- frame on, our world is not the one theirs is. Go back to before it and play forward
--- with what they really pressed (rollback.lua, at the end of this update). If that
--- cannot be done, the floor is resynced, and nothing more is guessed this screen.
--- @param at integer
function module.guessWasWrong(at)
    if Rollback == nil or Rollback.request == nil then
        return
    end
    Rollback.request({
        kind = "predict", seq = seq, at = at,
        failed = function(why)
            serverLink.guessBlocked = true
            errorf("a wrong guess at a peer's input (offset %d) could not be undone: %s --"
                .. " resyncing the floor", at, tostring(why))
            if EventSync ~= nil and EventSync.requestFloorRegen ~= nil then
                SafeCall("inputSync:guessRegen", EventSync.requestFloorRegen)
            end
        end,
    })
end

--- The relay's answer to a stalled game's `fill` (dev88): frames of one slot's
--- input it relayed and we never got. Filled only where we have nothing -- a frame's
--- input never changes once recorded -- and NOT taken as news of where that player
--- is: they are older frames, and stallDesyncRole reads remoteLastSeq.
--- @param msg { slot: integer, s: integer, f: integer, i: integer[] }
local function onFill(msg)
    if type(msg) ~= "table" or type(msg.i) ~= "table" then
        return
    end
    local netSlot = math.tointeger(tonumber(msg.slot))
    local perSlot = netSlot ~= nil and inputBuf[netSlot] or nil
    local s = math.tointeger(tonumber(msg.s))
    local base = math.tointeger(tonumber(msg.f))
    if perSlot == nil or s == nil or base == nil or base < 0 then
        return
    end
    if msg.epoch ~= Network.inputEpoch or s ~= seq or netSlot == Network.slot then
        return
    end
    local filled = module.acceptInputs(netSlot, s, base, msg.i)
    if filled > 0 and DesyncLog ~= nil and DesyncLog.event ~= nil then
        DesyncLog.event("fill: %d frame(s) of slot %d for seq %d from offset %d, from the relay",
            filled, netSlot, s, base)
    end
end
module.onFill = onFill

--- A game stalled on a frame no player may send again: ask the relay,
--- which keeps every input it relayed. Not at once (a frame a moment late is normal
--- when we are caught up) and not every frame. But whoever is gone sends nothing more, so
--- there is nothing to wait for.
--- @param netSlot integer
local function requestFill(netSlot)
    local now = get_ms()
    local after = goneSlots[netSlot] == nil and serverLink.FILL_AFTER_MS or 0
    if stallStartMs == nil or now - stallStartMs < after then
        return
    end
    local asked = serverLink.fillAskedMs[netSlot]
    if asked ~= nil and now - asked < serverLink.FILL_RETRY_MS then
        return
    end
    serverLink.fillAskedMs[netSlot] = now
    if Network.requestFill ~= nil then
        local missing = predictBuf[netSlot] and firstGuess(netSlot)
        Network.requestFill(netSlot, seq, missing or offset)
    end
end

--- The simulation server: tell the players where our simulation is, so they can wait
--- for us at the door and when we fall far behind (module.serverLag).
local function sendServerBeacon()
    serverLink.beaconMs = get_ms()
    Network.sendWorld({ k = "sv", s = seq, f = offset })
end

--- A player: the simulation server's beacon.
--- @param slot integer
--- @param d { s: integer, f: integer }
local function onServerBeacon(slot, d)
    if slot ~= serverSlot() then
        return
    end
    local s = math.tointeger(tonumber(d.s))
    local f = math.tointeger(tonumber(d.f))
    if s == nil or f == nil then
        return
    end
    local sv = serverLink.server
    local now = get_ms()
    if sv.s ~= s or sv.f ~= f then
        sv.movedMs = now
    end
    sv.s, sv.f, sv.rxMs = s, f, now
end
module.onServerBeacon = onServerBeacon

-- -------------------------------------------------------------- the gate

--- Runs after every mod's frame callbacks (registered at run time, so it is
--- last in every hook's order). If a mod rewrote the input the simulation is
--- about to consume — mod menus like noita-perks' perk book zero it while
--- open — fold the rewrite of OUR slot into the recorded stream (everyone
--- freezes with us) and undo rewrites of other slots (mods assume
--- single-player and wrongly poke slot 1 on every machine).
local function lateInputGuard()
    if not active or not engaged or not Network.isInRun() or lastInjected == nil then
        return
    end
    -- Not on a frame the gate held. ON.GAMEFRAME fires on those too (dev78: room
    -- VOYY's profile counted ~40 more GAMEFRAMEs than POST_UPDATEs per ten seconds on
    -- the machine that stalled), and nothing is injected on them. The guard read the
    -- agreed value it had itself put back on the last real frame, found no sentinel
    -- on it and took it for a mod's write to our slot. The pad only writes slot 1, so
    -- on a machine whose player is in another slot the first input recorded after
    -- every stall was an older one of ours instead of the pad's: a press already let
    -- go could come back for a frame.
    if heldNow then
        return
    end
    -- Walked as a raw chain (state.player_inputs.player_slots) until now. Every
    -- link is engine memory, and a null one there is a native access violation,
    -- which SafeCall's pcall CANNOT catch -- it takes the process down with no Lua
    -- error and no traceback. Cheap to check, and it costs one frame of guarding at
    -- most when it does trip.
    local st = get_local_state()
    local inputs = st ~= nil and st.player_inputs or nil
    local slots = inputs ~= nil and inputs.player_slots or nil
    if slots == nil then
        return
    end
    local mine = nil
    for coopIndex in pairs(coopSlots) do
        local agreed = lastInjected[coopIndex]
        local observed = slots[coopIndex].buttons_gameplay
        if agreed ~= nil then
            local modWrote
            if sentinelSupported then
                modWrote = (observed & SENTINEL) == 0
            else
                modWrote = observed ~= agreed -- degraded mode
            end
            if modWrote and coopIndex == myCoopIndex and not observer then
                mine = observed & ~SENTINEL -- a mod overwrote our input: sync its value
            end
            -- strip the sentinel / undo mod writes: the stream is the only
            -- authority over what the simulation consumes
            slots[coopIndex].buttons_gameplay = agreed
        end
    end
    myModValue = mine
end

--- First gated frame of a level: bump the sequence, prefill the input-delay
--- window with neutral input, and make sure the co-op roster is intact.
--- Every machine executes this at the identical simulation state.
local function engage()
    if not lateGuardRegistered then
        -- After the mods' own GAMEFRAME callbacks on every frame: a tail of the
        -- ordered pass in a room hosting one (see module.ordered). Registering it
        -- here, at run time, after the mods' load-time registrations, was meant to
        -- do that and could not: the engine does not keep registration order, and
        -- the hooks a mod registers each floor come after it anyway.
        lateGuardRegistered = true
        module.ordered(ON.GAMEFRAME, "inputSync:lateInputGuard", function()
            -- Bracketed like every other per-frame callback of ours. It was the ONE
            -- that was not, and because ON.GAMEFRAME runs between our PRE_UPDATE and
            -- POST_UPDATE marks, a crash in here left crash_frame.txt reading
            -- `IN engineUpdate` -- indistinguishable from a crash in the engine or a
            -- content mod. It writes into engine memory every frame, so it is
            -- exactly the callback that most needs to be tellable apart.
            if DesyncLog ~= nil then
                DesyncLog.frameMark("gameframe:lateInputGuard")
            end
            SafeCall("inputSync:lateInputGuard", lateInputGuard)
            if DesyncLog ~= nil then
                DesyncLog.frameDone("gameframe:lateInputGuard")
            end
        end, true)
        -- verify the sentinel bit survives a real write to the input field
        pcall(function()
            local slot = get_local_state().player_inputs.player_slots[myCoopIndex]
            local original = slot.buttons_gameplay
            slot.buttons_gameplay = SENTINEL
            sentinelSupported = (slot.buttons_gameplay & SENTINEL) ~= 0
            slot.buttons_gameplay = original
        end)
        if not sentinelSupported then
            errorf("input sentinel unsupported on this build; mod-menu sync degraded to value comparison")
        end
    end
    engaged = true
    myModValue = nil -- last screen's mod-menu suppression doesn't carry over
    local behind = engagedScreen
    engagedScreen = get_local_state().screen
    -- Desync is now recovered per floor (the world host reseeds the next level),
    -- so report it per floor too: clear the latch and stale checksums when a new
    -- LEVEL engages. A floor that resynced won't keep re-alarming.
    if engagedScreen == SCREEN.LEVEL then
        desyncReported = false
        desyncStreak = 0
        mismatchLines = 0
        checksums = {}
    end
    -- How long the screen behind us was, for pastCutoff: of a level every game plays the
    -- same frames. In a transition each stops where the others' word reached it, so there
    -- nobody can tell from the frames who had to hear of a leaver: 0.
    module.lastScreen = { seq = seq, n = behind == SCREEN.LEVEL and offset or 0 }
    seq = seq + 1
    offset = 0
    myRecorded = INPUT_DELAY - 1
    module.coverScreen()
    for netSlot in pairs(droppedKit) do
        droppedKit[netSlot] = true -- (the bag lies on the screen behind us)
    end
    -- guesses, held checksums and corrections belong to the screen they were made on
    predictBuf, deferredChecks, myCore = {}, {}, {}
    module.supply = { samples = {}, made = {}, judged = 0 } -- of this screen alone
    module.gold = { samples = {}, made = {}, judged = 0 }
    module.place = { samples = {}, made = {}, times = 0, last = 0, said = {} }
    serverLink.fixSeen = {}
    serverLink.fixes = 0
    serverLink.guessBlocked = false
    serverLink.waitCount, serverLink.waitTotal, serverLink.guessedFrames = 0, 0, 0
    menuAgreedPrev = 0
    menuLatch = 0
    -- Screens behind this one are never simulated again: their inputs go here, and
    -- not as packets arrive (see onRemoteInputs) -- a packet from a player screens
    -- ahead of us says nothing about what WE still need.
    for _, perSlot in pairs(inputBuf) do
        for s in pairs(perSlot) do
            if s < seq - 1 then
                perSlot[s] = nil
            end
        end
    end
    for s in pairs(serverLink.digests) do
        if s < seq - 3 then
            serverLink.digests[s] = nil
        end
    end
    for s in pairs(serverLink.chk) do
        if s < seq then
            serverLink.chk[s] = nil
        end
    end
    serverLink.waitMs = nil
    for _, netSlot in pairs(coopSlots) do
        inputBuf[netSlot][seq] = inputBuf[netSlot][seq] or {}
        for f = 0, INPUT_DELAY - 1 do
            if inputBuf[netSlot][seq][f] == nil then
                inputBuf[netSlot][seq][f] = 0
            end
        end
    end

    -- The engine rebuilds the party from this roster at every level load; keep it
    -- authoritative so nobody's character reverts or disappears. Departed players
    -- are cut from the TAIL of the roster so the engine stops treating them as
    -- party members at all — no re-spawn/ghost next floor, no off-screen cursor,
    -- no transition-screen panel. (The party is contiguous from slot 1, so a
    -- departed player in the MIDDLE of a 3-4 player party can't be cut; it stays
    -- in the roster but is kept hidden.) Deterministic: the gate stalls at a
    -- leaver's cutoff until player_left arrives, so by any later level/transition
    -- every machine shares goneSlots and rebuilds the exact same roster. On the screen
    -- they left on they still count, however early this machine heard of it (dev125): it
    -- was built with them, and a server that is behind hears of it before it gets there.
    local levelState = get_local_state()
    local count = 0
    for coopIndex = 1, 4 do
        local netSlot = coopSlots[coopIndex]
        if netSlot ~= nil and not pastCutoff(goneSlots[netSlot]) then
            count = coopIndex -- highest still-present co-op slot
        end
    end
    if count == 0 then
        count = module.playerCount() -- safety: never empty the party
    end
    levelState.items.player_count = count
    for coopIndex = 1, 4 do
        local select = levelState.items.player_select[coopIndex]
        if select ~= nil then
            select.activated = coopIndex <= count
        end
    end
    if not playersSpawned then
        playersSpawned = true
        -- FIXED iteration order: spawn order assigns entity uids, and pairs()
        -- order is not guaranteed identical across machines — spawning in a
        -- different order would fork the worlds on the very first frame. Skip
        -- slots past the roster count (a departed trailing player) so our backup
        -- spawn never re-creates one the engine correctly left out.
        for coopIndex = 1, 4 do
            -- NEVER back-spawn a slot that is DEAD in the synced roster: the engine
            -- revives dead players ITSELF at the next AREA boundary (e.g. Dwelling
            -- -> Jungle 2-1). spawn_player on a slot the engine is about to revive
            -- CLONES the player into a second live body (per the API: "if player of
            -- that slot already exist it will spawn clone"). That race is why a live
            -- player sometimes got a duplicate right after the first area — the
            -- backup re-arms when somebody comes into the run, and that floor may be
            -- an area boundary, exactly where the engine is reviving the dead. The
            -- engine owns dead-player revival; our backup only fills a genuinely
            -- MISSING *alive* slot (fresh 1-1 co-op players, a fresh joiner).
            -- player_inventory[].health is synced sim state read at engage before
            -- any gameplay tick, so this skip is identical on every machine.
            local inv = get_local_state().items.player_inventory[coopIndex]
            local aliveInRoster = inv == nil or inv.health == nil or inv.health > 0
            if coopSlots[coopIndex] ~= nil and coopIndex <= count
                and aliveInRoster
                and get_player(coopIndex, false) == nil then
                local ok, err = pcall(spawn_player, coopIndex)
                if not ok then
                    errorf("spawn_player(%d) failed: %s", coopIndex, tostring(err))
                end
            end
        end
    end
    -- Fingerprint the generated world every FLOOR (not just the first): the
    -- players staying in sync does not prove the LEVELS did, and per-floor drift
    -- is otherwise invisible. Runs at LEVEL engage, when the freshly generated
    -- world is settled and no gameplay frame has ticked yet, so it reads the same
    -- state on every machine.
    if engagedScreen == SCREEN.LEVEL then
        module.sendWorldDigest()
    end
    -- paint every spelunker with its owner's chosen character skin. The
    -- select-screen roster covers players the engine spawns fresh, but the
    -- live entities themselves need the texture applied (the off-screen
    -- cursor reads the roster; the sprite reads the entity's texture).
    if engagedScreen == SCREEN.LEVEL and EventSync ~= nil and EventSync.characterFor ~= nil then
        for coopIndex = 1, 4 do
            local netSlot = coopSlots[coopIndex]
            local char = netSlot ~= nil and EventSync.characterFor(netSlot) or nil
            local player = char ~= nil and get_player(coopIndex, false) or nil
            if player ~= nil then
                pcall(function()
                    player:set_texture(get_type(char).texture)
                end)
            end
        end
    end
    if EventSync ~= nil and EventSync.onGateEngaged ~= nil then
        SafeCall("inputSync:onGateEngaged", EventSync.onGateEngaged, engagedScreen)
    end
    dbgf("lockstep engaged (level %d)", seq)
end

-- Powerup -> the pickup that grants it, so a departed player's powerups drop for
-- the others to grab. Built defensively via ENT_TYPE[name] so a name missing in
-- some Overlunky build is simply skipped (never a nil-key error at load).
local POWERUP_TO_PICKUP = {}
do
    local map = {
        { "ITEM_POWERUP_CLIMBING_GLOVES", "ITEM_PICKUP_CLIMBINGGLOVES" },
        { "ITEM_POWERUP_SPIKE_SHOES", "ITEM_PICKUP_SPIKESHOES" },
        { "ITEM_POWERUP_SPRING_SHOES", "ITEM_PICKUP_SPRINGSHOES" },
        { "ITEM_POWERUP_SPECTACLES", "ITEM_PICKUP_SPECTACLES" },
        { "ITEM_POWERUP_PITCHERSMITT", "ITEM_PICKUP_PITCHERSMITT" },
        { "ITEM_POWERUP_PASTE", "ITEM_PICKUP_PASTE" },
        { "ITEM_POWERUP_COMPASS", "ITEM_PICKUP_COMPASS" },
        { "ITEM_POWERUP_SPECIALCOMPASS", "ITEM_PICKUP_SPECIALCOMPASS" },
        { "ITEM_POWERUP_PARACHUTE", "ITEM_PICKUP_PARACHUTE" },
        { "ITEM_POWERUP_SKELETON_KEY", "ITEM_PICKUP_SKELETON_KEY" },
        { "ITEM_POWERUP_KAPALA", "ITEM_PICKUP_KAPALA" },
        { "ITEM_POWERUP_HEDJET", "ITEM_PICKUP_HEDJET" },
        { "ITEM_POWERUP_CROWN", "ITEM_PICKUP_CROWN" },
        { "ITEM_POWERUP_TRUECROWN", "ITEM_PICKUP_TRUECROWN" },
        { "ITEM_POWERUP_EGGPLANTCROWN", "ITEM_PICKUP_EGGPLANTCROWN" },
        { "ITEM_POWERUP_UDJATEYE", "ITEM_PICKUP_UDJATEYE" },
        { "ITEM_POWERUP_ANKH", "ITEM_PICKUP_ANKH" },
        { "ITEM_POWERUP_TABLETOFDESTINY", "ITEM_PICKUP_TABLETOFDESTINY" },
    }
    for _, pair in ipairs(map) do
        local powerup = ENT_TYPE[pair[1]]
        local pickup = ENT_TYPE[pair[2]]
        if powerup ~= nil and pickup ~= nil then
            POWERUP_TO_PICKUP[powerup] = pickup
        end
    end
end

--- Drop a departed player's carried resources ONCE, so the others can grab them:
--- a player bag holding their exact bombs + ropes (the game's own co-op death
--- drop), and a pickup for each powerup they had (climbing gloves, spike shoes,
--- spectacles, …). Called only at the shared markGone cutoff frame (see the hide
--- pass), spawning in a fixed, sorted order at deterministic positions — so every
--- machine spawns the same entities with the same uids and it can't desync.
--- @param coopIndex integer
--- @param player Player
--- @return integer? # the bag
local function dropGoneKit(coopIndex, player)
    local state = get_local_state()
    local x, y, layer = player.x, player.y, player.layer
    -- bombs + ropes: a PLAYERBAG carries exactly those counts to whoever grabs it
    local inv = state.items.player_inventory[coopIndex]
    local bombs = inv ~= nil and math.floor(tonumber(inv.bombs) or 0) or 0
    local ropes = inv ~= nil and math.floor(tonumber(inv.ropes) or 0) or 0
    local uid = nil
    if bombs > 0 or ropes > 0 then
        uid = spawn_entity(ENT_TYPE.ITEM_PICKUP_PLAYERBAG, x, y, layer, 0, 0)
        local bag = uid ~= nil and get_entity(uid) or nil
        if bag ~= nil then
            pcall(function()
                bag.bombs = bombs
                bag.ropes = ropes
            end)
        end
    end
    -- powerups: one matching pickup each, sorted for a deterministic spawn order
    -- (identical uids everywhere) and spread out so they don't stack on one spot
    local powerups = nil
    pcall(function() powerups = player:get_powerups() end)
    if type(powerups) == "table" and #powerups > 0 then
        table.sort(powerups)
        local n = #powerups
        for i = 1, n do
            local pickup = POWERUP_TO_PICKUP[powerups[i]]
            if pickup ~= nil then
                local ox = x + (i - (n + 1) / 2) * 0.3
                spawn_entity(pickup, ox, y, layer, 0, 0)
            end
        end
    end
    return uid
end

--- Make a departed player's spelunker invisible, weightless and non-colliding.
--- INVISIBLE is cosmetic; the collision/gravity flags affect physics but are
--- applied on the shared cutoff frame (and before the first tick of a new level,
--- from POST_LEVEL_GENERATION), so every machine matches. Safe to re-run.
--- @param player Player
--- @param netSlot integer? # recorded so the hide can be undone if they return
local function hidePlayerEntity(player, netSlot)
    pcall(function()
        player.flags = set_flag(player.flags, ENT_FLAG.INVISIBLE)
        player.flags = set_flag(player.flags, ENT_FLAG.PASSES_THROUGH_EVERYTHING)
        player.flags = set_flag(player.flags, ENT_FLAG.NO_GRAVITY)
        player.velocityx = 0
        player.velocityy = 0
    end)
    if netSlot ~= nil then
        hiddenSlots[netSlot] = true
    end
end

--- Undo hidePlayerEntity. Clears ONLY the three flags we set, so a player made
--- invisible or weightless by anything else is left alone.
--- @param player Player
local function showPlayerEntity(player)
    pcall(function()
        player.flags = clr_flag(player.flags, ENT_FLAG.INVISIBLE)
        player.flags = clr_flag(player.flags, ENT_FLAG.PASSES_THROUGH_EVERYTHING)
        player.flags = clr_flag(player.flags, ENT_FLAG.NO_GRAVITY)
    end)
end

--- A slot we hid is no longer gone: give the spelunker its body back. Runs every
--- frame and, unlike every other hide path, is NOT gated on `goneSlots` being
--- non-empty -- the whole point is to run once the slot is no longer in it
--- (module.letIn). Driven purely by the synced roster, so every machine restores
--- on the same frame.
local function restoreReturnedPlayers()
    if not active or next(hiddenSlots) == nil then
        return
    end
    for coopIndex = 1, 4 do
        local netSlot = coopSlots[coopIndex]
        if netSlot ~= nil and hiddenSlots[netSlot] ~= nil and goneSlots[netSlot] == nil then
            local player = get_player(coopIndex, false)
            if player ~= nil then
                showPlayerEntity(player)
            end
            -- forget it either way: if the entity is gone the flags went with it
            hiddenSlots[netSlot] = nil
        end
    end
    -- a slot that left the roster entirely can never be restored through it
    for netSlot in pairs(hiddenSlots) do
        local stillRostered = false
        for coopIndex = 1, 4 do
            if coopSlots[coopIndex] == netSlot then
                stillRostered = true
            end
        end
        if not stillRostered and goneSlots[netSlot] == nil then
            hiddenSlots[netSlot] = nil
        end
    end
end

--- Every player STILL in the party (not departed) is dead. The gate keeps a
--- departed player's spelunker alive-but-hidden so the departure can't desync;
--- the side effect is the engine counts it as a living player and never fires its
--- own party wipe (ON.DEATH) when the LAST remaining player dies — so the run
--- hangs on the level forever ("everyone dies but nothing ever resets"). Detect
--- the true wipe so the gate can finish it off. Reads only synced player health,
--- so on a given tick it returns the same answer on every machine.
--- @return boolean
local function allRealPlayersDead()
    if next(goneSlots) == nil then
        return false -- nobody left: the engine handles wipes on its own
    end
    local anyReal = false
    for coopIndex = 1, 4 do
        local netSlot = coopSlots[coopIndex]
        if netSlot ~= nil and goneSlots[netSlot] == nil then
            anyReal = true
            local p = get_player(coopIndex, false)
            if p ~= nil and (p.health == nil or p.health > 0) then
                return false -- someone still in the party is alive
            end
        end
    end
    return anyReal
end

-- Which of a mod's menus a press is for (dev136): the first of this screen, the second... So every game has to count them alike, however far it is behind the
-- others and however fast it draws. A press comes with the frames of the world on which its game has opened them (`o`, the last ones, and how
-- many there were, `n`). They are the same on every game, or nearly, if the mod opens a menu as it draws. If they are not, a mod has shown one on one game
-- only, and then it goes by the frame.
module.menuHere = nil     -- the menus of this screen, and how the last one stands: { s, o, n, f, open, pressed, vain, other, left, counted }
module.menuEarly = {}     -- what others have pressed in one that is not open here yet: { s, o, n, b } each
module.menuAhead = {}     -- ...and in a run that this game has not got yet: as it came. (Whoever comes in gets it in parts, and a part can be late.)
module.menusLeft = 0      -- how many of them were given back to the pad (menuAbandon)
module.menuIsBook = false -- the pause that stands is a book in the journal, and not a menu (modPause)

--- Where the world stands while a mod's menu is up: the screen, and the frame on it.
--- @return integer, integer
function module.menuPlace()
    if engaged then
        return seq, offset
    end
    return seq + 1, -1 -- the screen has not begun here
end

--- Was that pressed in the last menu that was opened here (0), in one before it (below 0) or in one after it (above 0)?
--- @param e { s: integer, o: integer[], n: integer }
--- @param here { s: integer, o: integer[], n: integer }
--- @return integer
function module.menuOf(e, here)
    if e.s ~= here.s then
        return e.s - here.s
    end
    local theirs, ours = e.n - #e.o, here.n - #here.o -- how many of the first ones the lists do without
    for i = math.max(theirs, ours) + 1, math.min(e.n, here.n) do
        if math.abs(e.o[i - theirs] - here.o[i - ours]) > 40 then
            local off = e.o[#e.o] - here.o[#here.o]
            return math.abs(off) > 1 and off or 0
        end
    end
    return e.n - here.n
end

--- Takes what others have pressed in this menu before it was open here, and forgets what is for one before it.
function module.takeEarly()
    local later = {}
    for _, e in ipairs(module.menuEarly) do
        local is = module.menuOf(e, module.menuHere)
        if is == 0 then
            menuQueue[#menuQueue + 1] = e.b
        elseif is > 0 then
            later[#later + 1] = e
        end
    end
    module.menuEarly = later
end

--- Every machine replays the SAME edges, so `applied` matching across a
--- pair of logs is the proof the cursors agreed. The rest is there to
--- name the broken stage if they ever do not: `sent` 0 with `padmoves` 0
--- means we could not read the pad, `sent` 0 with `padmoves` high means
--- nobody pressed anything, and `applied` far below the two machines'
--- combined `sent` means edges are not coming back off the channel.
function module.menuSay()
    if DesyncLog ~= nil then
        local here = module.menuHere or {}
        DesyncLog.event("mod UI menu sync ended: menu %s of screen %s, at %s, applied=%d sent=%d padmoves=%d render frames=%d", tostring(here.n),
            tostring(here.s), tostring(here.o ~= nil and here.o[#here.o]), menuEdgesApplied, menuEdgesSent, menuPadChanges, menuFrames)
    end
end

--- Stop driving a mod's menu and give the local pad straight back. We do not
--- write the slot here: the engine refills `buttons` from the device every
--- frame, so simply not writing it IS the handover.
local function menuSyncStop()
    if menuSyncOn then
        module.menuSay()
    end
    menuSyncOn = false
    menuQueue = {}
    menuPress, menuHold, menuGap = 0, 0, 0
    menuLastWrite = nil
end

--- Give up on the shared cursor for this menu, and the second time for the rest
--- of the session. Only reached when
--- continuing to drive the menu could hang it, which is strictly worse than the
--- divergence the shared cursor prevents: a stuck menu is unrecoverable, a
--- divergent upgrade is at least playable and shows up in the log.
--- @param why string
local function menuAbandon(why)
    module.menuHere.left = true
    module.menusLeft = module.menusLeft + 1
    menuSyncAbandoned = module.menusLeft > 1
    menuSyncStop()
    dbgf("mod menu sync disabled (%s) - upgrades may now differ between players", why)
    if DesyncLog ~= nil then
        DesyncLog.event("mod UI menu sync ABANDONED%s: %s", menuSyncAbandoned and "" or " for this menu", why)
    end
end

--- A mod's pause has begun, or is over. If the mod has opened the journal for it, that is a book which each player reads and closes for
--- themselves with their own pad, as when they play alone. (One that this player has open, or opens this moment, is none of the mod's.)
--- @param stands boolean
function module.modPause(stands)
    modUiPauseWas = stands
    if stands then
        module.menuIsBook = module.modsBook()
        if module.menuHere ~= nil then
            module.menuHere.counted = false -- as one that came with this pause
        end
    end
    if DesyncLog ~= nil then
        DesyncLog.event("mod UI pause %s%s", stands and "OPENED" or "CLOSED", module.menuIsBook and " (a book in the journal)" or "")
    end
end

--- Has a hosted mod opened the journal that is open now? It can have done so some frames before it held the game, or after that.
--- @return boolean
function module.modsBook()
    return ModHost ~= nil and ModHost.modsJournal ~= nil and ModHost.modsJournal() == true
end

--- The game was held before its book was there, so what we took for a menu is none. It does not count as one either: on a game that draws faster it never did.
function module.menuWasBook()
    module.menuIsBook = true
    menuSyncStop()
    local here = module.menuHere
    if here ~= nil and here.counted then
        here.n, here.open, here.counted = here.n - 1, false, false
        here.o[#here.o] = nil
    end
    if DesyncLog ~= nil then
        DesyncLog.event("mod UI pause: it is a book in the journal")
    end
end

--- A mod's pause stands. Is it still the menu of the last update, or has one just opened? If the world has moved since, a press has closed the last one, and
--- the next one is there already. (Without a press it was a flicker, see MENU_OFF_FRAMES.)
--- @return boolean # one has just opened
function module.menuOpens()
    local s, f = module.menuPlace()
    local here = module.menuHere
    if here == nil or here.s ~= s then
        if menuSyncOn then
            menuSyncStop() -- of the screen before
        end
        here = { s = s, o = {}, n = 0, f = f, open = false, other = 0 }
        module.menuHere = here
    end
    if here.open and (f == here.f or not here.pressed) then
        here.f = f
        return false
    end
    if menuSyncOn then
        module.menuSay()
    end
    here.n, here.f, here.open, here.pressed, here.vain, here.left, here.counted = here.n + 1, f, true, false, 0, false, true
    here.o[#here.o + 1] = f
    if #here.o > 20 then
        table.remove(here.o, 1)
    end
    return true
end

--- No pause of a mod stands. Then the last menu is over, but not on the first frame (MENU_OFF_FRAMES).
function module.menuCloses()
    local s, f = module.menuPlace()
    local here = module.menuHere
    if here == nil or here.s ~= s or f - here.f >= MENU_OFF_FRAMES then
        if here ~= nil then
            here.open = false
        end
        menuSyncStop()
    end
end

--- The time that counts for whatever has a limit in a menu: that in which this game runs. If it stands still for some seconds, those are not told by any
--- press, and the mod has not noticed them either.
--- @return number
function module.menuNow()
    local now = get_ms()
    module.menuMs = module.menuMs + math.min(now - module.menuClockMs, 100)
    module.menuClockMs = now
    return module.menuMs
end

--- Drive a content mod's own menu from ONE globally ordered stream of button
--- edges, so every machine's cursor lands on the same item and confirms the
--- same thing. Runs in place of the lockstep gate, which cannot run while the
--- menu is up: the simulation is frozen, so there are no frames to be in step
--- about. See MENU_EDGE_MASK above for why this is necessary at all.
--- @param levelState StateMemory
local function menuSyncTick(levelState)
    if not module.menuIsBook and module.modsBook() then
        module.menuWasBook()
    end
    if module.menuIsBook then
        return
    end
    local slot1 = levelState.player_inputs.player_slots[1]
    local opened = module.menuOpens()
    local now = module.menuNow()
    local here = module.menuHere
    if menuSyncAbandoned or here.left or module.activePlayers() <= 1 and not observer and serverSlot() == nil then
        here.pressed = here.pressed or slot1.buttons ~= 0
        return -- solo: the pad can drive the menu directly, nothing to agree on
    end
    if not menuSyncOn then
        menuSyncOn, opened = true, true
        menuPrevRaw = 0
    end
    if opened then
        menuQueue = {}
        module.takeEarly()
        menuOpenedMs, module.menuTurnMs, module.menuDrawnMs = now, now, now
        menuFrames, module.menuUpdates = 0, 0
        menuEdgesApplied = 0
        menuEdgesSent = 0
        menuFirstSentMs = 0
        menuPadChanges = 0
        menuPress, menuHold, menuGap = 0, 0, 0
    end
    module.menuUpdates = module.menuUpdates + 1
    if menuEdgesSent > 0 and menuEdgesApplied == 0
        and now - menuFirstSentMs > MENU_DEAD_MS then
        menuAbandon("presses published but none came back")
        return
    end
    local observed = math.floor(tonumber(slot1.buttons) or 0)
    -- The field should be a fresh device read here (the engine refills it just
    -- before this callback), but tag every injection with the unused sentinel
    -- bit anyway — no device can set it, so if our own write ever comes back we
    -- know the frame carries no new information about the pad and skip edge
    -- detection rather than mistake the echo for a press. Without the sentinel,
    -- fall back to comparing against our last NON-ZERO write: ambiguous only
    -- when the player happens to hold exactly what we injected, which can miss
    -- an edge but never invent one. Our zero writes are never treated as an
    -- echo, so a release is always seen and the same button can be pressed
    -- twice in a row.
    local tag = sentinelSupported and SENTINEL or 0
    local echo = false
    if menuLastWrite ~= nil then
        if tag ~= 0 then
            echo = (observed & tag) ~= 0
        else
            echo = menuLastWrite ~= 0 and observed == menuLastWrite
        end
    end
    local raw = echo and menuPrevRaw or (observed & MENU_EDGE_MASK)
    if raw ~= menuPrevRaw then
        menuPadChanges = menuPadChanges + 1
        module.menuTurnMs = now
        module.padSeen = true
    end
    -- MENU and JOURNAL are not passed on. Whoever presses them again and again wants something else than what we do here.
    local other = echo and here.other or observed & (64 | 128)
    if other & ~here.other ~= 0 then
        here.vain = here.vain + module.MENU_IN_VAIN // 3
    end
    here.other = other
    -- (The server's game has no pad to give back. It goes by the players' presses, or leaves the run: pollOwnBook.)
    if now - menuOpenedMs > MENU_STUCK_MS and not observer and (not module.padSeen or here.vain >= module.MENU_IN_VAIN - 1
            or raw ~= 0 and now - module.menuTurnMs > module.MENU_HELD_MS) then
        menuAbandon(module.padSeen and "it does nothing with what we press" or "menu open too long, and no pad seen")
        return
    end
    -- Publish every edge immediately; the arming gate below decides when each
    -- machine starts APPLYING them, so nothing has to be held back here.
    -- (Nobody plays on the server's game, so what is touched there is no press.)
    local pressed = raw & ~menuPrevRaw
    if pressed ~= 0 and not observer then
        if menuEdgesSent == 0 then
            menuFirstSentMs = now
        end
        menuEdgesSent = menuEdgesSent + 1
        here.vain = here.vain + 1
        Network.sendEvent("menu", { b = pressed, e = Network.inputEpoch, s = here.s, o = here.o, n = here.n })
    end
    menuPrevRaw = raw
    -- Replay the agreed edges one at a time as a clean press-then-release pulse.
    -- The mod latches on the transition, so it needs to see at least one
    -- rendered frame of each half; the pulse is measured in update frames and is
    -- wide enough to survive any playable render rate.
    local armed = module.menuUpdates >= MENU_ARM_FRAMES
        and (menuFrames >= MENU_ARM_FRAMES or now - module.menuDrawnMs >= MENU_ARM_MS)
    local write = 0
    if menuHold > 0 then
        menuHold = menuHold - 1
        write = menuPress
        if menuHold == 0 then
            menuGap = MENU_GAP_FRAMES
        end
    elseif menuGap > 0 then
        menuGap = menuGap - 1
    elseif armed and menuQueue[1] ~= nil then
        menuPress = table.remove(menuQueue, 1)
        menuEdgesApplied = menuEdgesApplied + 1
        here.pressed = true
        menuHold = MENU_PRESS_FRAMES - 1
        write = menuPress
        if menuHold == 0 then
            menuGap = MENU_GAP_FRAMES
        end
    end
    menuLastWrite = write | tag
    pcall(function() slot1.buttons = menuLastWrite end)
end

--- One button edge to replay, delivered in the server's order on every machine.
--- Theirs can be open already and ours not yet: by some frames between two players, and by seconds on the server's game. Until dev135 such a
--- press was lost on this game alone, and it picked something else than the others.
--- @param payload { b: integer?, e: any, s: integer?, o: integer[]?, n: integer? }?
function module.onMenuEvent(payload)
    if type(payload) ~= "table" then
        return
    elseif not active or payload.e ~= Network.inputEpoch then
        local ahead = module.menuAhead
        ahead[#ahead + 1] = payload
        if #ahead > 200 then
            table.remove(ahead, 1) -- (somebody waits in the camp for long, and hears of all of them)
        end
        return
    elseif menuSyncAbandoned then
        return
    end
    local pressed = (math.tointeger(payload.b) or 0) & MENU_EDGE_MASK
    local e = { s = math.tointeger(payload.s), n = math.tointeger(payload.n), o = {}, b = pressed }
    for i, f in ipairs(type(payload.o) == "table" and payload.o or {}) do
        e.o[i] = math.tointeger(f) or 0
    end
    if pressed == 0 or e.s == nil or e.n == nil or #e.o == 0 or #e.o > e.n then
        return
    end
    local here = module.menuHere
    local is = here == nil and 1 or module.menuOf(e, here)
    if is == 0 and menuSyncOn and here.open then
        menuQueue[#menuQueue + 1] = pressed
    elseif is > 0 and #module.menuEarly < 500 then
        module.menuEarly[#module.menuEarly + 1] = e
    end
end
--- Say WHO the world is waiting on, and for which frame.
---
--- A stall used to be entirely silent: stallStartMs was set, the sim was held, and
--- nothing reached the log. Two machines froze on 1-4 with "waiting for other
--- players" and both logs simply STOPPED at the last floor digest — no way to tell
--- which slot was missing, on which sequence, or whether each was waiting on the
--- other. Rate-limited, since this is reached on every frame of a stall.
--- @param netSlot integer # the slot whose input has not arrived
--- @param seq integer
--- @param offset integer
local function reportStall(netSlot, seq, offset)
    if DesyncLog == nil or DesyncLog.event == nil then
        return
    end
    local now = get_ms()
    if stallReportedMs ~= nil and now - stallReportedMs < STALL_REPORT_MS then
        return
    end
    stallReportedMs = now
    local held = stallStartMs ~= nil and (now - stallStartMs) or 0

    -- What we actually have from that slot for this floor. A stall names one
    -- missing frame; this says whether the frames AROUND it arrived, which is the
    -- difference between "their packets stopped" and "their packets arrive and we
    -- reject this one". The captures so far show inputs present up to exactly the
    -- input delay and nothing past it -- the transition's neutral hold -- so no real
    -- input for the floor ever crossed. That distinction is the whole question.
    local have, lowest, highest = 0, nil, nil
    local perSeq = inputBuf[netSlot] ~= nil and inputBuf[netSlot][seq] or nil
    if perSeq ~= nil then
        for off in pairs(perSeq) do
            have = have + 1
            if lowest == nil or off < lowest then lowest = off end
            if highest == nil or off > highest then highest = off end
        end
    end

    -- and whether anything at all is still arriving from the wire
    local rx = "?"
    pcall(function()
        local counts = Network.rxCounts()
        local parts = {}
        for kind, count in pairs(counts) do
            parts[#parts + 1] = string.format("%s=%d", kind, count)
        end
        table.sort(parts)
        rx = #parts > 0 and table.concat(parts, " ") or "NOTHING"
    end)

    DesyncLog.event(
        "STALL: waiting on slot %d for seq %d offset %d (%d ms; mine recorded to %d)"
        .. " | theirs for this seq: %d frames, offsets %s..%s | rx %s",
        netSlot, seq, offset, math.floor(held), myRecorded,
        have, tostring(lowest), tostring(highest), rx)
end



--- The engine's menu input and whether this player's own menus are up. A named
--- function rather than a closure, so the per-frame pcall allocates nothing.
--- @param gm userdata
--- @return integer, boolean, boolean
local function readMenuFields(gm)
    return math.floor(tonumber(gm.game_props.input_menu) or 0),
        (tonumber(gm.pause_ui.visibility) or 0) ~= 0,
        (tonumber(gm.journal_ui.state) or 0) ~= 0
end

--- This machine's menu input for the frame being recorded, as a record's menu
--- field (see MENU_SHIFT). On a transition only: everywhere else it is 0, so a
--- level's records are exactly what they always were.
---
--- A press made into this player's own pause menu, journal or chat box is not
--- recorded -- it belongs to a screen nobody else can see -- and an open pause menu
--- is flagged instead (see MENU_UI_OPEN). A press that came and went while the gate
--- was stalled is latched into the next frame recorded: the gate records each frame
--- once, so a quick tap during a stall would otherwise never reach anyone.
--- @param typing boolean # this player is typing in the chat box
--- @return integer
local function localMenuField(typing)
    if engagedScreen ~= SCREEN.TRANSITION then
        menuLatch = 0
        return 0
    end
    local gm = GameManager ~= nil and GameManager() or nil
    if gm == nil then
        return 0
    end
    local ok, device, pauseOpen, journalOpen = pcall(readMenuFields, gm)
    if not ok then
        return 0
    end
    device = device & MENU_SYNC_MASK
    local pressed = device & ~menuDevicePrev
    menuDevicePrev = device
    if pauseOpen or journalOpen or typing then
        menuLatch = 0
        return pauseOpen and MENU_UI_OPEN or 0
    end
    menuLatch = menuLatch | pressed
    return device | menuLatch
end

--- One frame's record: the gameplay INPUTS in the low 16 bits, the menu field above.
--- @param gameplay integer
--- @param menuField integer
--- @return integer
local function packRecord(gameplay, menuField)
    return (gameplay & GAMEPLAY_MASK) | (menuField << MENU_SHIFT)
end

--- Write the pair. `previous` FIRST: the engine and hdmod find a press by comparing
--- the two, so the current input overridden without its previous one would read a
--- held press as a new one on every frame -- worse than not syncing at all. If the
--- first write is refused nothing has changed; if the second is, the caller puts the
--- first back.
--- @param props userdata
--- @param now integer
--- @param prev integer
local function writeMenuFields(props, now, prev)
    props.input_menu_previous = prev
    props.input_menu = now
end

--- Hand the engine -- and hdmod, whose PRE_UPDATE runs after this one -- the party's
--- menu input for this simulated transition frame instead of this machine's, and
--- arm the restore of the device's own value at POST_UPDATE.
--- @param field integer # every player's record menu field for this frame, OR-ed
local function applyAgreedMenu(field)
    if menuSyncBroken then
        return
    end
    local menu = field & MENU_SYNC_MASK
    if (field & MENU_UI_OPEN) ~= 0 then
        menu = 0 -- someone's pause menu is up (see MENU_UI_OPEN)
    end
    local gm = GameManager ~= nil and GameManager() or nil
    if gm == nil then
        return
    end
    local props = gm.game_props
    local deviceNow = math.floor(tonumber(props.input_menu) or 0)
    local devicePrev = math.floor(tonumber(props.input_menu_previous) or 0)
    local ok, err = pcall(writeMenuFields, props, (deviceNow & ~MENU_SYNC_MASK) | menu,
        (devicePrev & ~MENU_SYNC_MASK) | menuAgreedPrev)
    if not ok then
        menuSyncBroken = true
        pcall(writeMenuFields, props, deviceNow, devicePrev)
        errorf("transition menu input cannot be written on this build (%s);"
            .. " Mama Tunnel's dialogue is not synced this session", tostring(err))
        if DesyncLog ~= nil then
            DesyncLog.event("transition menu sync DISABLED: %s", tostring(err))
        end
        return
    end
    menuRestoreNow = deviceNow & MENU_SYNC_MASK
    menuRestorePrev = devicePrev & MENU_SYNC_MASK
    menuRestorePending = true
    menuAgreedPrev = menu
end

--- POST_UPDATE: give the menus that read after the update this player's own input
--- back. Only the bits applyAgreedMenu replaced, so anything else that wrote the
--- field in between keeps its write.
local function restoreDeviceMenu()
    if not menuRestorePending then
        return
    end
    menuRestorePending = false
    local gm = GameManager ~= nil and GameManager() or nil
    if gm == nil then
        return
    end
    local props = gm.game_props
    writeMenuFields(props,
        (math.floor(tonumber(props.input_menu) or 0) & ~MENU_SYNC_MASK) | menuRestoreNow,
        (math.floor(tonumber(props.input_menu_previous) or 0) & ~MENU_SYNC_MASK)
            | menuRestorePrev)
end

--- Outside a run, until it has: has anything come from this machine's pad? Then a mod's own menu can be driven by it, however long somebody
--- looks at it (menuSyncTick). (In a run that field has what the gate has written.)
function module.watchPad()
    module.padSeen = (get_local_state().player_inputs.player_slots[1].buttons or 0) ~= 0
end

--- One player's own pause menu (`state.pause & 1`, and also a window that has lost the focus) stops
--- nobody in a run of a room: the gate takes it down as each update begins, and the world goes on. But
--- the menu raises it by itself. Nobody knows whether it does that before an update or in one, and for
--- how long. Still up as one ended, it kept ON.GAMEFRAME from this game alone: from a hosted mod, whose
--- count of frames stood, and from what we do in every frame, a layer door's trip among it. A late
--- player did not catch up either, for as long as they had it open. So it is down from the head of
--- ON.POST_UPDATE until all of that has run, and then up again: the game may draw the menu by it
--- (dev139). The mods' level timers have their turn after all callbacks, and it is down for that too
--- (dispatchLevelTimers in src/modHost.lua).
module.ownMenu = { hidden = false }

--- (Not together with another pause, which every game has: a fade, a boss's scene, a menu of a mod. The flag stays
--- then, and a mod that asks for it in there finds it on this game alone. The log's line below says if the menu does
--- raise it in an update. Only if so is that worth more.)
function module.ownMenu.hide()
    local st = active and Network.isInRun() and get_local_state() or nil
    if st ~= nil and st.pause == 1 and (st.screen == SCREEN.LEVEL or st.screen == SCREEN.TRANSITION) then
        module.ownMenu.hidden = pcall(function() st.pause = 0 end)
        if module.ownMenu.toldOn ~= seq and DesyncLog ~= nil and DesyncLog.event ~= nil then -- (once for a floor)
            module.ownMenu.toldOn = seq
            DesyncLog.event("the pause menu here (or a window that has lost the focus) was up as the update at %d:%d ended. By itself the game would have no ON.GAMEFRAME for it", seq, offset)
        end
    end
end

function module.ownMenu.show()
    if module.ownMenu.hidden then
        module.ownMenu.hidden = false
        local st = get_local_state()
        pcall(function() st.pause = st.pause | 1 end)
    end
end

--- Runs before every simulation tick. Returning true SKIPS the tick — that
--- is the lockstep gate: the world only advances when every player's input
--- for this frame is known, so all machines simulate identical histories.
--- @return boolean? # true to hold the simulation this render frame
local function preUpdate()
    -- A restore still armed here means the last update's POST_UPDATE never came, and
    -- the engine has read the device again since: there is nothing left to put back.
    menuRestorePending = false
    -- The snapshot experiment's replay (mo_snapshot.on; solo only). Here, at the head
    -- of the gate, because the gate is the first thing in every update: the recorded
    -- input is in the pad's slot before anything else, a hosted mod included, reads it.
    if SnapshotProbe ~= nil then
        SafeCall("inputSync:snapshotProbe", SnapshotProbe.preUpdate)
    end
    -- ...and the rollback self-test's (mo_rollback.on; solo only), for the same reason
    if Rollback ~= nil and Rollback.preUpdate ~= nil then
        SafeCall("inputSync:rollback", Rollback.preUpdate)
    end
    if not active or not Network.isInRun() then
        if not module.padSeen then
            SafeCall("inputSync:watchPad", module.watchPad)
        end
        return
    end
    -- A rollback replaying frames already played (src/rollback.lua): every input is
    -- here or guessed, nothing is recorded or sent again, and nothing is waited for.
    -- Not so when a game that is behind catches up (Rollback.forward): those are new.
    local replaying = Rollback ~= nil and Rollback.resimulating == true and Rollback.forwarding ~= true
    local forwarding = not replaying and Rollback ~= nil and Rollback.resimulating == true
    local levelState = get_local_state()
    -- Kill a player-triggered instant restart BEFORE the fade check below can
    -- disengage the gate. This runs in PRE_UPDATE, which fires every frame
    -- DURING the restart's fade (GAMEFRAME does not), so the fade is cancelled
    -- on its first frame — the gate never drops, we keep feeding inputs, and a
    -- lone restart can no longer freeze the party or drag everyone to 1-1. Our
    -- own synchronized warps (run_start / resync) are exempt and proceed.
    if EventSync ~= nil and EventSync.suppressRestartFade ~= nil then
        SafeCall("inputSync:suppressRestartFade", EventSync.suppressRestartFade)
    end
    -- Same trick for a local-only MENU screen (pause -> OPTIONS): refuse the
    -- screen change before the fade check below can disengage the gate, so one
    -- player opening settings can't freeze the party (and can't trip the stall
    -- recovery's floor warp). PRE_UPDATE for the same reason as above: it is the
    -- only callback that fires during the fade.
    if EventSync ~= nil and EventSync.suppressMenuScreens ~= nil then
        SafeCall("inputSync:suppressMenuScreens", EventSync.suppressMenuScreens)
    end
    -- ...and hold this machine on a TRANSITION until every player is finished
    -- with it. Same callback for the same reason: PRE_UPDATE is the only one
    -- that fires during the fade, which is when the engine commits to leaving.
    -- Entering a transition is lockstepped; LEAVING one was not, and a peer that
    -- walked out while the host was still reading Mama Tunnel's dialogue
    -- generated the next floor alone -- then generated it a second time when the
    -- resync warp arrived, which is what made the two worlds differ.
    if EventSync ~= nil and EventSync.holdTransitionExit ~= nil then
        SafeCall("inputSync:holdTransitionExit", EventSync.holdTransitionExit)
    end
    -- transitions are part of the shared simulation (players walk, carry
    -- items, press to continue) and MUST be gated too: un-gated, the local
    -- device would drive player 1 on every machine, silently diverging the
    -- worlds. Each screen gets its own sequence, so the numbering re-bases
    -- at every level/transition boundary.
    if (levelState.screen ~= SCREEN.LEVEL and levelState.screen ~= SCREEN.TRANSITION)
        or levelState.loading ~= FADE.NONE then
        -- while fading/loading between screens the gate is disengaged and the
        -- local device would otherwise write freely into the input slots. The
        -- engine buffers presses made here into the next screen's first
        -- frames — that is exactly how a buffered jump skipped the level
        -- cutscene on one machine only (a guaranteed desync). Hold every
        -- input slot neutral until the gate re-engages and owns the inputs.
        if levelState.loading ~= FADE.NONE then
            local fadeSlots = levelState.player_inputs.player_slots
            for coopIndex = 1, 4 do
                fadeSlots[coopIndex].buttons = 0
                fadeSlots[coopIndex].buttons_gameplay = 0
            end
            -- ...and the menu pause does not stand here either (see the clear
            -- below, which only the gate's own frames reached). A player who is
            -- tabbed out while a level fades in still has flag 1 up on the frame
            -- the fade finishes, and that frame's POST_UPDATE is where a hosted mod
            -- first sees the level as playable: 2.5's Wheel of Fortune decides its
            -- shop there, gated on `pause == 0`, so a tabbed-out machine would
            -- decide it a frame later than everyone else, from a different PRNG state.
            if (levelState.pause & 1) ~= 0 then
                pcall(function() levelState.pause = levelState.pause & ~1 end)
            end
            if modUiPauseWas then
                SafeCall("inputSync:modPause", module.modPause, false)
            end
        end
        -- The awaited boundary is here. Not so if this load was under way already when the run, or the floor that is loaded
        -- again, was announced: our warp waits for its end, and the floor that it brings is none of that run's. A game that
        -- played a single frame on it was a screen ahead of the others from then on, and everybody stood (dev133).
        -- Nor if that is the fade of our warp itself: a script can still call it off (EventSync.carryOn).
        if EventSync == nil or EventSync.onOurWay == nil or not EventSync.onOurWay() then
            awaitLoadBoundary = false
        end
        if engaged and module.tellFloor ~= nil then
            SafeCall("inputSync:tellFloor", module.tellFloor)
        end
        engaged = false -- re-engage with a fresh sequence on the next screen
        -- held only by a load: a run screen outside the gate (death screen,
        -- camp) is not a pause, and must still classify as it always did
        localHeld = levelState.loading ~= FADE.NONE
        -- a run begins, and the hosted mods hear of it before its floor is loaded (dev136)
        if EventSync ~= nil and EventSync.holdForTheMods ~= nil then
            return SafeCall("inputSync:holdForTheMods", EventSync.holdForTheMods)
        end
        return
    end
    -- The menu pause (flag 1) fires when a player opens the pause menu OR the
    -- window loses focus (alt-tab). In lockstep that used to freeze EVERYONE:
    -- the paused player stopped feeding inputs, so every other machine stalled
    -- waiting for them. Clear it so the shared world keeps running — a paused or
    -- tabbed-out player just stops driving their spelunker (it stands still on
    -- neutral input) until they come back. Real engine pauses below (loading,
    -- ankh revive, etc.) are genuine engine states and still gate the sim.
    -- (If the menu raises it again in the update itself: see module.ownMenu.)
    if (levelState.pause & 1) ~= 0 then
        pcall(function() levelState.pause = levelState.pause & ~1 end)
    end
    -- A content mod freezing the game for its OWN UI raises the loading pause (2)
    -- while NO load is in flight — the Darkside / Pit of 100 Trials level-up screen
    -- does exactly this. LET THAT PAUSE STAND. Because the simulation stops:
    --   * the menu opens on every machine (the mod raises it from synced state),
    --   * pressing a button drives the MENU and cannot move anyone's spelunker,
    --   * whoever chooses first resumes, stops receiving the other's inputs and
    --     simply waits on the normal lockstep stall ("WAITING FOR PLAYERS") until
    --     they close their menu too.
    -- The one thing we must NOT do is blank the input slots: the menu reads
    -- player_slots[].buttons directly, and zeroing them left it unable to register
    -- a press — the menu never closed and re-raised the pause every frame, a hard
    -- freeze. Instead menuSyncTick owns slot 1 for the duration and feeds the menu
    -- ONE agreed stream of button edges, so two machines cannot resolve the same
    -- menu differently (see MENU_EDGE_MASK).
    local modUiPause = (levelState.pause & 2) ~= 0 and levelState.loading == FADE.NONE
    if modUiPause ~= modUiPauseWas then
        SafeCall("inputSync:modPause", module.modPause, modUiPause)
    end
    if modUiPause then
        SafeCall("inputSync:menuSyncTick", menuSyncTick, levelState)
    elseif menuSyncOn or module.menuHere ~= nil and module.menuHere.open then
        module.menuCloses()
    end
    if (levelState.pause & ENGINE_PAUSE_MASK) ~= 0 then
        -- Hold inputs neutral for the engine's REAL loading pause only: that is the
        -- buffering window where a press would leak into the next screen. A mod's
        -- own UI pause keeps its inputs (see above).
        if (levelState.pause & 2) ~= 0 and not modUiPause then
            local pauseSlots = levelState.player_inputs.player_slots
            for coopIndex = 1, 4 do
                pauseSlots[coopIndex].buttons = 0
                pauseSlots[coopIndex].buttons_gameplay = 0
            end
        end
        localHeld = true -- a mod's own pause (modUiPause) lands here too
        return -- a real engine pause: the sim won't tick, don't advance anything
    end
    localHeld = false
    if awaitLoadBoundary then
        if EventSync == nil or EventSync.hasGotThere == nil or not EventSync.hasGotThere() then
            return true -- a reset/rebase warp is in flight: hold until it loads
        end
        awaitLoadBoundary = false -- (its floor is here, and nothing has faded in)
    end
    if engaged and levelState.screen ~= engagedScreen then
        engaged = false -- level <-> transition boundary: fresh sequence
    end
    if not engaged then
        engage()
    end

    local slots = levelState.player_inputs.player_slots
    -- A simulation server has no input to record: it only applies the players'. Nor
    -- has a replay: this frame's input was recorded, and sent, the first time round. Nor
    -- the frames a game catches up in: the player pressed nothing in between.
    if not observer and not replaying and not forwarding then
        -- record the local device's input (the hardware always writes into
        -- slot 1) for INPUT_DELAY frames in the future. Record-once: a frame's
        -- input is IMMUTABLE after first write — while the gate stalls we must
        -- never overwrite a value that may already have been sent, or the two
        -- machines would simulate the same frame with different inputs (desync).
        -- When a mod-menu is suppressing our input (late guard), record the
        -- mod's value instead of the device so the suppression syncs to everyone
        local raw = myModValue or slots[1].buttons_gameplay or 0
        -- typing in chat: record neutral so our keystrokes drive the chat box, not
        -- the spelunker. Applied to the synced stream, so every machine sees us idle.
        local typing = Chat ~= nil and Chat.isTyping ~= nil and Chat.isTyping()
        if typing then
            raw = 0
        end
        -- read every frame, stalled or not, so a tap during a stall is latched
        local menuField = localMenuField(typing == true)
        local target = offset + INPUT_DELAY
        -- our own slot must be in this run's roster to record into. If it isn't
        -- (a botched / mismatched join — e.g. two game instances on ONE PC sharing a
        -- listen port so the server's pushes cross over and scramble slots), don't
        -- crash-spam here: hold the sim and let the session recover or the player
        -- back out. engage() only sets up inputBuf[slot][seq] for roster slots.
        local myBuf = inputBuf[Network.slot]
        if myBuf == nil then
            stallStartMs = stallStartMs or get_ms()
            return true
        end
        myBuf[seq] = myBuf[seq] or {}
        local cover = module.cover
        if cover ~= nil and cover.on then
            module.coverWatch()
            target = module.coverTarget(target)
            if cover.careful and get_ms() - cover.heardMs > module.COVER.BLIND_MS then
                raw = 0 -- whoever plays here cannot see what they are doing
            end
            -- ...and the frames up to there that nobody has settled
            for f = math.max(myRecorded, cover.decided) + 1, target - 1 do
                myBuf[seq][f] = myBuf[seq][f] or packRecord(raw, menuField)
            end
        end
        if myBuf[seq][target] == nil then
            myBuf[seq][target] = packRecord(raw, menuField)
            menuLatch = 0 -- delivered
        end
        if target > myRecorded then
            myRecorded = target
            sendRecentInputs()
        elseif cover ~= nil and cover.on and (cover.careful or cover.asking ~= nil) then
            sendRecentInputs() -- every answer counts now
        end
    end

    -- everyone's input for THIS frame must be present, or the world waits
    local toGuess = nil -- Phase 3: whose input this frame is played on a guess at
    for _, netSlot in pairs(coopSlots) do
        local perSeq = inputBuf[netSlot][seq]
        -- A hole can survive even if all the following packets arrived.
        -- Bound the age of the earliest outstanding guess in that case too.
        if not replaying and predictBuf[netSlot] then
            local first = firstGuess(netSlot)
            if first and not canGuess(netSlot) then
                stallStartMs = stallStartMs or get_ms()
                if Network.inputEpoch ~= nil then requestFill(netSlot) end
                return true
            end
        end
        if perSeq == nil or perSeq[offset] == nil then
            local gone = goneSlots[netSlot]
            -- A departed player stands still only PAST the shared cutoff the
            -- server pinned down (a later level, or a frame beyond their last
            -- relayed input). Up to the cutoff we still require their real
            -- inputs — markGone back-filled them, so they're present on every
            -- machine, keeping the substitution identical everywhere.
            if pastCutoff(gone) then
                inputBuf[netSlot][seq] = perSeq or {}
                inputBuf[netSlot][seq][offset] = 0
            elseif replaying or canGuess(netSlot) then
                -- Phase 3: play on with a guess at their input; a wrong one is undone
                -- when the real one comes (onRemoteInputs, rollback.lua). Made below,
                -- once nothing holds this frame back.
                toGuess = toGuess or {}
                toGuess[#toGuess + 1] = netSlot
            else
                stallStartMs = stallStartMs or get_ms()
                reportStall(netSlot, seq, offset)
                if module.cover ~= nil and netSlot ~= Network.slot then
                    module.cover.waitsFor, module.cover.waits = netSlot, true
                end
                if observer then
                    -- nobody waits on a simulation server, so a frame it lost is one
                    -- no player will send again: the relay kept it
                    serverLink.awaitSlot = netSlot
                end
                if observer or Network.inputEpoch ~= nil then
                    requestFill(netSlot)
                end
                return true
            end
        end
    end
    if module.cover ~= nil then
        module.cover.waits = false
    end
    -- ...and our own must be what every game has for us
    if not replaying and module.cover ~= nil and not module.coverSettled() then
        stallStartMs = stallStartMs or get_ms()
        return true
    end
    -- Separate input starvation from server pacing. A replay never
    -- resolves a live wait or earns another entry in the timing sample.
    if not replaying then
        if stallStartMs then
            serverLink.waitCount = (serverLink.waitCount or 0) + 1
            serverLink.waitTotal = (serverLink.waitTotal or 0) + get_ms() - stallStartMs
        end
        stallReportedMs = nil
        stallStartMs = nil
    end

    -- A player in a room with a simulation server: hold while it is far behind. It
    -- simulates from our inputs, so it can only ever fall behind, never get ahead, and
    -- a server slower than the players (room EVVR's ran at 55-58 fps with 2.5) falls
    -- further behind on every floor until it is useless as the run's reference. So
    -- past LAG_HOLD frames the party waits for it, just as it waits for a slow player,
    -- until it is back within LAG_RESUME. Only for a server that is alive and moving
    -- (serverWaitable), and never longer than WAIT_MAX_MS on one screen: a server that
    -- cannot keep up must not freeze the run -- it steps out instead.
    if not observer and not replaying and serverLink.gaveUpSeq ~= seq then
        local lag = module.serverLag()
        local waiting = serverLink.waitMs ~= nil
        if lag ~= nil and (lag > serverLink.LAG_HOLD or (waiting and lag > serverLink.LAG_RESUME)) then
            local now = get_ms()
            if not waiting then
                serverLink.waitMs = now
                if DesyncLog ~= nil and DesyncLog.event ~= nil then
                    DesyncLog.event("holding for the simulation server: it is %d frames behind", lag)
                end
                return true
            elseif now - serverLink.waitMs <= serverLink.WAIT_MAX_MS then
                return true
            end
            serverLink.gaveUpSeq = seq
            if DesyncLog ~= nil and DesyncLog.event ~= nil then
                DesyncLog.event("stopped holding for the simulation server after %d ms on seq %d"
                    .. " (still %d frames behind)", now - serverLink.waitMs, seq, lag)
            end
        elseif waiting and DesyncLog ~= nil and DesyncLog.event ~= nil then
            if lag ~= nil then
                DesyncLog.event("simulation server caught up after %d ms (%d frames behind)",
                    get_ms() - serverLink.waitMs, lag)
            else
                DesyncLog.event("stopped holding for the simulation server after %d ms: it went"
                    .. " quiet or stopped moving", get_ms() - serverLink.waitMs)
            end
        end
        serverLink.waitMs = nil
    end

    -- the frame another game's spelunkers are taken on, and they are not here yet (dev121)
    if not replaying and module.takeHolds ~= nil and SafeCall("inputSync:takeHolds", module.takeHolds) then
        return true
    end

    -- The frame goes ahead: only now are its guesses made. One made for a frame held
    -- back (someone else's input missing, or the server far behind) would be told
    -- wrong when the real input came, for a frame never played on it.
    if toGuess ~= nil then
        if not replaying then
            serverLink.guessedFrames = (serverLink.guessedFrames or 0) + 1
        end
        for _, netSlot in ipairs(toGuess) do
            guessInput(netSlot)
        end
    end

    -- every game rolls this frame from the same random streams (dev120)
    if module.rollDice ~= nil then
        SafeCall("inputSync:rollDice", module.rollDice, replaying)
    end

    -- feed the agreed inputs into the co-op player slots. During the first
    -- second of a transition everyone's input is held neutral — applied to
    -- the agreed values identically on every machine, so it cannot desync.
    -- Transition-continue and cutscene-skip prompts read the raw input path
    -- (buttons), not buttons_gameplay — on those screens/frames BOTH fields
    -- are driven with the agreed values, otherwise a buffered or fast press
    -- acts locally on one machine only and forks the simulations. Levels
    -- leave the raw path alone so local menus (journal) keep working.
    local inTransition = engagedScreen == SCREEN.TRANSITION
    local inCutscene = (levelState.pause & PAUSE_CUTSCENE) ~= 0
    local hold = inTransition and offset < TRANSITION_HOLD
    lastInjected = {}
    local tag = sentinelSupported and SENTINEL or 0
    local agreedMenu = 0
    -- FIXED coopIndex order (1..4), never pairs(coopSlots): pairs() order is not
    -- guaranteed identical across machines, and filterGameplayInput carries
    -- per-player state (door-hold edges, layer-travel bookings) — the same reason
    -- sendChecksum abandoned pairs(). Injecting in a machine-dependent order is a
    -- latent divergence source, so we make it deterministic.
    for coopIndex = 1, 4 do
        local netSlot = coopSlots[coopIndex]
        if netSlot ~= nil then
            local packed = hold and 0 or inputAt(netSlot)
            local value = packed & GAMEPLAY_MASK
            agreedMenu = agreedMenu | (packed >> MENU_SHIFT)
            -- deterministic input filter (e.g. layer-door presses become custom
            -- teleports): a pure function of the synced stream and synced world,
            -- so it transforms the input identically on every machine
            if EventSync ~= nil and EventSync.filterGameplayInput ~= nil then
                value = EventSync.filterGameplayInput(coopIndex, value)
            end
            -- sentinel-tagged: the late guard strips it before the sim consumes
            slots[coopIndex].buttons_gameplay = value | tag
            lastInjected[coopIndex] = value
            if inTransition or inCutscene then
                slots[coopIndex].buttons = value
            end
        end
    end
    -- ...and on a transition the party's menu input, for Mama Tunnel's dialogue
    if inTransition then
        SafeCall("inputSync:applyAgreedMenu", applyAgreedMenu, agreedMenu)
    end

    -- Take a departed player's spelunker out of the world on every remaining
    -- machine, so the others aren't left with an idle body. We must NOT destroy
    -- the entity: the engine keeps hard references to co-op players (the player
    -- array, HUD, camera), so freeing one out from under it is a native access
    -- violation — a hard crash that pcall can't catch. Instead we neutralise it:
    -- drop whatever it was carrying (the others can grab it), then make it
    -- invisible, weightless and non-colliding so it can't be seen, block anyone,
    -- or fall to its death. This fires only once the shared cutoff has passed
    -- (the SAME deterministic condition the neutral-input substitution above
    -- uses), so collision is switched off on the same simulated frame on every
    -- machine and the rest of the party's physics stays identical; the checksum
    -- already drops this slot past the cutoff, so it can't desync. Re-applied
    -- every frame because the engine rebuilds the party (and its flags) at each
    -- level load.
    -- When everyone still in the party is dead but a departed player's spelunker
    -- is being held alive-and-hidden, the engine never registers the wipe and the
    -- run hangs on this level forever. Finish the wipe ourselves: kill the frozen
    -- departed spelunker(s) so the engine sees a full party wipe and runs its
    -- normal game-over -> back-to-lobby flow (via our ON.DEATH handler). Only on a
    -- LEVEL (a party can't die mid-transition) and only inside this gated tick, so
    -- setting health lands on the same simulated frame on every machine.
    local finishWipe = levelState.screen == SCREEN.LEVEL and allRealPlayersDead()
    for coopIndex = 1, 4 do
        local netSlot = coopSlots[coopIndex]
        local gone = netSlot ~= nil and goneSlots[netSlot] or nil
        if pastCutoff(gone) then
            local player = get_player(coopIndex, false)
            if player ~= nil then
                if finishWipe then
                    -- Complete the party wipe so the engine registers all players
                    -- dead and shows its game-over/death screen (which is what our
                    -- ON.DEATH handler needs to fire). Setting health alone is not
                    -- enough: the engine's "all players dead or missing" check
                    -- wants the entity in the DEAD STATE, so we kill() it. kill()
                    -- runs the normal death — NOT destroy(), which access-violates
                    -- on co-op players — and destroy_corpse=false so we never try
                    -- to free the player entity itself.
                    pcall(function() player.health = 0 end)
                    pcall(function() player:kill(false, nil) end)
                end
                -- One-time: drop their bombs, ropes and powerups (climbing gloves,
                -- spike shoes, …) for the others to grab. Fires exactly once, on
                -- the shared cutoff frame — the gate stalls here until player_left
                -- sets goneSlots, so every machine's FIRST past-cutoff frame is
                -- the same (seq, offset), giving identical, deterministic spawns.
                -- Never in a transition: whatever lies there is gone with it, and not
                -- every game need play the frame past the cutoff there (pastCutoff).
                -- What they had waits for the next floor (dev125).
                local there = levelState.screen == SCREEN.LEVEL
                if there and not droppedKit[netSlot] then
                    droppedKit[netSlot] = true
                    local ok, bag = pcall(dropGoneKit, coopIndex, player)
                    droppedKit[netSlot] = ok and bag or true
                end
                -- Drop everything they were carrying so the others can grab it.
                -- Unequip the worn backpack (jetpack/cape/…) first — unequipping
                -- can briefly turn it into the held item, which the held-drop
                -- then puts on the floor. Both self-limit: once detached there is
                -- nothing left, so re-running every frame is a no-op. Separate
                -- pcalls so an unsupported backitem call can't block the held
                -- drop. Detaching existing entities assigns no new uids, and it
                -- happens on the shared cutoff frame, so it stays deterministic.
                pcall(function()
                    if there and player:worn_backitem() >= 0 then
                        player:unequip_backitem()
                    end
                end)
                pcall(function()
                    if there and player.holding_uid ~= nil and player.holding_uid >= 0 then
                        player:drop()
                    end
                end)
                hidePlayerEntity(player, netSlot)
            end
        end
    end

    -- what happened to each spelunker on this frame, for the log (measurement only)
    if module.spelunkerJournal ~= nil then
        SafeCall("inputSync:spelunkerJournal", module.spelunkerJournal)
    end

    -- bombs, ropes and health the simulation server counted otherwise (dev115, dev118)
    if module.settleSupplies ~= nil then
        SafeCall("inputSync:settleSupplies", module.settleSupplies, replaying)
        SafeCall("inputSync:settleGold", module.settleGold, replaying) -- and the gold (dev124)
    end
    -- ...and where it had them (dev119)
    if module.settlePlaces ~= nil then
        SafeCall("inputSync:settlePlaces", module.settlePlaces, replaying)
    end
    -- ...and what neither puts right: the spelunkers of another game, on this very frame (dev121)
    if module.settleTakes ~= nil then
        SafeCall("inputSync:settleTakes", module.settleTakes, replaying)
    end

    -- ...and everything else that was not as the server has it, or the players (dev123)
    if module.settleMends ~= nil then
        SafeCall("inputSync:settleMends", module.settleMends, replaying)
    end

    -- monsters, items and blocks, one kind at a time, for the server to compare (dev120)
    if module.sampleWorld ~= nil then
        SafeCall("inputSync:sampleWorld", module.sampleWorld, replaying)
    end

    -- occasionally cross-check that the simulations agree
    if offset > 0 and offset % CHECK_EVERY == 0 then
        module.sendChecksum()
    end
    -- ...and send the ones held back while a guess stood before them, once none does
    if not replaying and next(deferredChecks) ~= nil then
        SafeCall("inputSync:flushDeferredChecks", module.flushDeferredChecks)
    end

    -- prune history we can never need again -- which, with rollback on, reaches back
    -- to the oldest checkpoint a replay may start from (a correction can come a few
    -- seconds after its frame: the server is behind us)
    local keep = REDUNDANCY * 2
    if Rollback ~= nil and Rollback.enabled ~= nil and Rollback.enabled() then
        keep = math.max(keep, (Rollback.option("maxreplay") or 300) + CHECK_EVERY)
    end
    for _, netSlot in pairs(coopSlots) do
        local perSeq = inputBuf[netSlot][seq]
        if perSeq ~= nil and netSlot == Network.slot and module.cover ~= nil and module.cover.on then
            -- not what the relay may not have yet: the last one left plays on without it
            local c = module.cover
            for f = c.pruned, math.min(offset - keep, c.known) do
                perSeq[f], c.pruned = nil, f + 1
            end
        elseif perSeq ~= nil then
            perSeq[offset - keep] = nil
        end
    end
    offset = offset + 1
    if not replaying and offset % 600 == CHECK_EVERY and DesyncLog and DesyncLog.event then
        local stats = Rollback and Rollback.stats or {}
        DesyncLog.event("input timing %d:%d delay=%d waits=%d wait_ms=%d guessed=%d"
            .. " session_prediction_saves=%d checkpoint_peak_ms=%.1f", seq, offset, INPUT_DELAY,
            serverLink.waitCount or 0, serverLink.waitTotal or 0, serverLink.guessedFrames or 0,
            stats.predictionSaves or 0, stats.checkpointMaxMs or 0)
    end
    if observer and offset % serverLink.BEACON_FRAMES == 0 then
        sendServerBeacon()
    end
end

-- ------------------------------------------------- the server against the players
--
-- A simulation server is one more copy of the world, and it can be the one that is
-- wrong: room EVVR's second run began with Spelunky 2.5 holding 32 level hooks on the
-- server against 48 on both players' games (left over from a first run the server had
-- not played to the end), and its world went its own way at 1-2. As the run's world
-- host its floor was the reference, so it was the players who were told their floor
-- was wrong. When every player agrees with every other and the server alone differs,
-- the server is the odd one out: it steps out of the run (EventSync.serverStepOut)
-- and the players play on in plain lockstep, a player their world host. One player
-- against the server is no majority, and players who disagree among themselves are
-- theirs to sort out: neither moves the server.

--- What every player still in the run reported in `reports` (netSlot -> value):
--- the value they all agree on, or nil while one has not reported yet, or false when
--- they disagree; and how many there are.
--- @param reports table
--- @param s integer? # nobody waits for who is still on their way to that screen (Joins.unheard)
--- @return any, integer
local function playersAgree(reports, s)
    local value, players = nil, 0
    for _, netSlot in pairs(coopSlots) do
        if goneSlots[netSlot] == nil and (s == nil or Joins == nil or Joins.unheard[netSlot] ~= s) then
            local v = reports[netSlot]
            if v == nil then
                return nil, players
            end
            -- Even after the first disagreement we need the remaining
            -- players' records. Otherwise the third player's correction
            -- can never be sent if the first two answered first.
            if value == nil then
                value = v
            elseif value ~= v then
                value = false
            end
            players = players + 1
        end
    end
    return value, players
end

--- @param why string
--- @param why string
--- @param builtApart boolean? # the floor or the hosted mods' run differed from its start
local function stepOut(why, builtApart)
    if EventSync ~= nil and EventSync.serverStepOut ~= nil then
        SafeCall("inputSync:serverStepOut", EventSync.serverStepOut, why, builtApart)
    end
end

-- SWTL: a replay can fail while all live games agree. Recovery in ordinary
-- lockstep uses only position checks. Three consecutive samples must name
-- just one outlier, with the server and every other player in agreement.
-- Each player must opt in at every sample. A loss can delay recovery, but
-- duplicates, gaps and an old run cannot add up to a streak.
local function confirmedOutlier(s, f, slot)
    local every = module.CHECK_EVERY
    if not every or f < 3 * every or f % every ~= 0 then
        return false
    end
    for i = 0, 2 do
        local at = serverLink.chk[s][f - i * every]
        if not at or not at.done or not at.auto then
            return false
        end
        local count = 0
        for _, peer in pairs(coopSlots) do
            local differs = at[peer] ~= at.mine
            if goneSlots[peer] or not at.auto[peer] or (at.sus and at.sus[peer])
                or at[peer] == nil or differs ~= (peer == slot) then
                return false
            end
            count = count + 1
        end
        if count < 2 then
            return false
        end
    end
    return true
end

--- The server: has every player's position checksum for (s, f) come in, alongside
--- ours? Then judge it, once.
--- @param s integer
--- @param f integer
local function judgeServerPositions(s, f)
    local at = serverLink.chk[s] ~= nil and serverLink.chk[s][f] or nil
    if at == nil or at.mine == nil or at.done then
        return
    end
    local value, players = playersAgree(at, s)
    if value == nil then
        return -- not everyone yet
    end
    at.done = true
    if ServerReturn ~= nil and ServerReturn.onTrial() then
        -- coming back into the run (src/serverReturn.lua): this only tells whether we are in
        -- step with it. Nobody is put right, here or there
        local same = 0
        for _, netSlot in pairs(coopSlots) do
            if goneSlots[netSlot] == nil and at[netSlot] == at.mine then
                same = same + 1
            end
        end
        ServerReturn.onCheck(s, f, same, players)
        return
    end
    if module.takenSince ~= nil and module.takenSince(f) then
        return -- about spelunkers we do not have any more (module.settleTakes)
    end
    if module.levelHealth ~= nil then
        SafeCall("inputSync:levelHealth", module.levelHealth, at)
        value, players = playersAgree(at, s)
    end
    if module.judgeSupplies ~= nil then
        SafeCall("inputSync:judgeSupplies", module.judgeSupplies, s, f, at)
        SafeCall("inputSync:judgeGold", module.judgeGold, s, f, at)
    end
    if module.judgePlaces ~= nil then
        SafeCall("inputSync:judgePlaces", module.judgePlaces, s, f, at)
        SafeCall("inputSync:noteStreams", module.noteStreams, s, f, at)
    end
    if module.judgeWorld ~= nil then
        SafeCall("inputSync:judgeWorld", module.judgeWorld, s, f, at)
    end
    if module.noteBodies ~= nil and at.detail ~= nil then
        for netSlot = 1, 4 do
            if at[netSlot] ~= nil and at[netSlot] == at.mine then
                pcall(module.noteBodies, s, f, at.mineDetail, at.detail[netSlot], "slot " .. netSlot)
            end
        end
    end
    local oddOneOut = value ~= false and players >= 2 and value ~= at.mine
    -- dev104: a player a drill came back different on, on this floor (rollback.lua,
    -- "a floor a drill came back different on"), is no witness against the server. Every
    -- player drills on the same frame, so what such a drill leaves behind it leaves
    -- alike on all of them: in room JOSE both players agreed with each other, and not
    -- with the server, and the server stepped out of the run in favour of the two worlds
    -- the drill had touched. It takes two players with no such drill behind them to
    -- outvote the server; otherwise it holds and they are told (`fix`).
    local suspects = 0
    if oddOneOut then
        for _, netSlot in pairs(coopSlots) do
            if goneSlots[netSlot] == nil and at.sus ~= nil and at.sus[netSlot] then
                suspects = suspects + 1
            end
        end
        if players - suspects < 2 then
            oddOneOut = false
        end
    end
    -- dev121: what takes the other game's spelunkers whole. Who does is not told anything else
    local taking = module.judgeTakes ~= nil
        and SafeCall("inputSync:judgeTakes", module.judgeTakes, s, f, at, oddOneOut) or nil
    if value ~= false and value ~= at.mine and module.describeServerSide ~= nil
        and DesyncLog ~= nil and DesyncLog.event ~= nil then
        -- what differed, readable: no player's log says, when the server is the one
        -- told it is wrong (JOSE's step-out left nothing to go on but three hashes)
        serverLink.sideLines = (serverLink.sideLines or 0) + 1
        if serverLink.sideLines <= 12 then
            pcall(function()
                DesyncLog.event("%s", module.describeServerSide(s, f, at))
            end)
        end
    end
    if taking == "us" then
        serverLink.chkStreak = 0
        return
    end
    -- Phase 2: unless the server is the odd one out (every player agrees with every
    -- other and not with it, below), every player whose spelunkers moved differently
    -- from its own is told what they were here, exactly (`fix`, onFix).
    if not oddOneOut then
        local dissent = {}
        for _, netSlot in pairs(coopSlots) do
            if goneSlots[netSlot] == nil and at[netSlot] ~= nil and at[netSlot] ~= at.mine
                and not (taking ~= nil and taking[netSlot]) then
                dissent[#dissent + 1] = netSlot
            end
        end
        if #dissent > 0 then
            table.sort(dissent)
            local recover = #dissent == 1 and confirmedOutlier(s, f, dissent[1])
            if recover then
                at.recoverSlot = dissent[1]
            end
            local again, where = nil, nil
            if module.placesFor ~= nil then
                again, where = module.placesFor(at, dissent)
            end
            module.sendFix(s, f, dissent, at.core, recover, again, where)
        end
    end
    if value == false or players < 2 or value == at.mine then
        serverLink.chkStreak = 0
        if value == at.mine and module.place ~= nil then
            module.place.times = 0 -- what was put right held
        end
        return
    end
    if not oddOneOut then
        serverLink.chkStreak = 0
        if DesyncLog ~= nil and DesyncLog.event ~= nil then
            DesyncLog.event("CHECKSUM at %d:%d: every player agrees (%d) and the server does not"
                .. " (%d), but %d of them had a drill come back different on this floor: the"
                .. " server holds, and they are told", s, f, value, at.mine, suspects)
        end
        return
    end
    serverLink.chkStreak = serverLink.chkStreak + 1
    if DesyncLog ~= nil and DesyncLog.event ~= nil then
        DesyncLog.event("CHECKSUM at %d:%d: every player agrees (%d) and the server does not (%d),"
            .. " %d in a row", s, f, value, at.mine, serverLink.chkStreak)
    end
    local limit = serverLink.MINORITY_STREAK
    if serverLink.chkStreak >= 2 and module.takePlaces ~= nil then
        -- dev119: put ours where every player has it, rather than leave them the run
        local took = SafeCall("inputSync:takePlaces", module.takePlaces, s, f, at)
        if took == "held" then
            serverLink.chkStreak = 0
            return
        elseif took == "moving" then
            limit = limit * 2 -- only not at this moment
        end
    end
    if serverLink.chkStreak >= limit then
        stepOut("its spelunkers moved differently from every player's")
    end
end

--- The reliable answer may arrive after the next check or a warp. Act
--- only on the offer we made to this player for the current sample.
function module.canRecover(slot, s, f)
    if not observer or seq ~= s or type(f) ~= "number" or offset < f
        or offset - f >= module.CHECK_EVERY or module.rollbackVeto() then
        return false
    end
    local at = serverLink.chk[s] and serverLink.chk[s][f]
    return at ~= nil and at.recoverSlot == slot and confirmedOutlier(s, f, slot)
end

--- The simulation server: tell the players in `to` what their spelunkers were at
--- (s, f) in its world, exactly. Unreliable, like the checksums it answers: a lost one
--- is a correction not made, and the next judged frame says so again.
--- @param s integer
--- @param f integer
--- @param to integer[]
--- @param core table?
--- @param recover boolean? # the room also agreed to a floor restart as a fallback
--- @param again integer[]? # which of them to put spelunkers where ours are (module.placesFor)
--- @param where table? # ...and where that is
function module.sendFix(s, f, to, core, recover, again, where)
    if type(core) ~= "table" or not Network.isWorldHost() then
        return
    end
    Network.sendWorld({ k = "fix", s = s, f = f, to = to, p = core, auto = recover and 1 or nil,
        ag = again, w = where,
        r = EventSync ~= nil and EventSync.runToken or nil })
    if DesyncLog ~= nil and DesyncLog.event ~= nil then
        DesyncLog.event("CORRECTION sent for %d:%d to slot(s) %s: their spelunkers moved"
            .. " differently from the server's", s, f, table.concat(to, ","))
    end
end

--- @param s integer
--- @param f integer
--- @return table
local function serverChkAt(s, f)
    serverLink.chk[s] = serverLink.chk[s] or {}
    local at = serverLink.chk[s][f]
    if at == nil then
        at = {}
        serverLink.chk[s][f] = at
    end
    return at
end

--- The server: did every player's floor come out the same, and ours differently?
--- @param s integer
--- @param mine integer? # our entity fingerprint for floor s
--- @return boolean
local function floorMinority(s, mine)
    local reports = serverLink.digests[s]
    if reports == nil or mine == nil then
        return false
    end
    local value, players = playersAgree(reports)
    -- One player alone does not outvote the server. But a server that came back in the
    -- middle of this run (dev125) got what it knows of the run from the players, and where a
    -- later floor differs, that is the likely reason.
    local needed = EventSync ~= nil and type(EventSync.simRun) == "table" and EventSync.simRun.back and 1 or 2
    return value ~= nil and value ~= false and players >= needed and value ~= mine
end

--- Is a server on its way into this run, so that it may be the world host before this floor
--- is over? What is only noted at a floor's start is noted for it as well.
--- @return boolean
function module.serverComing()
    return ServerReturn ~= nil and (ServerReturn.onTrial() or ServerReturn.expected())
end

--- How many frames of this screen the players are ahead of a server.
--- @return integer
function module.behind()
    local furthest = offset
    for netSlot, perSeq in pairs(inputBuf) do
        if goneSlots[netSlot] == nil then
            for f in pairs(perSeq[seq] or {}) do
                furthest = math.max(furthest, f)
            end
        end
    end
    return math.max(0, furthest - offset - INPUT_DELAY)
end

--- Whose things were dropped already, for a game that builds the next floor: it drops nothing of theirs there. `again`: it is the
--- floor that we are on, for everybody (`floor_warp`). What lies here goes with it, so who dropped theirs here does so on the new one, too. But not
--- if somebody has taken the bag: they keep what was in it (captureStateSync has the counts of now). One game has played on
--- a little without them before it heard that, another one had not dropped anything yet. So all go by the one that says it (dev134).
--- @param again boolean?
--- @return integer[]
function module.droppedSlots(again)
    local slots = {}
    for netSlot, bag in pairs(droppedKit) do
        local lies = again and bag ~= true and get_entity(bag) or nil
        if lies == nil or lies.type.id ~= ENT_TYPE.ITEM_PICKUP_PLAYERBAG then
            slots[#slots + 1] = netSlot
        end
    end
    table.sort(slots)
    return slots
end

--- Departed players whose things already lie where they dropped them: a server that comes
--- in later must not drop them again, nor anybody on a floor that is loaded again.
--- @param slots integer[]?
function module.setDropped(slots)
    droppedKit = {}
    for _, netSlot in ipairs(type(slots) == "table" and slots or {}) do
        droppedKit[netSlot] = true
    end
end

--- Is the screen that `position` speaks of a level?
--- @return boolean
function module.onLevel()
    return engagedScreen == SCREEN.LEVEL
end

--- The latest screen any player's input was for.
--- @return integer
function module.furthestScreen()
    local furthest = seq
    for netSlot, s in pairs(remoteLastSeq) do
        if goneSlots[netSlot] == nil and s > furthest then
            furthest = s
        end
    end
    return furthest
end

--- The server hosts the run again, from the middle of a floor. What was counted against it
--- or seen of it before is another time's. It is a moment behind the players, having come
--- in later: they do not hold for that on this floor, the next door lets it catch up.
function module.serverBack()
    serverLink.server = {}
    serverLink.waitMs = nil
    serverLink.gaveUpSeq = seq
    serverLink.chkStreak = 0
end

-- -------------------------------------------------------------- world check

-- MOUNT and PLAYER are included deliberately: without them a divergent MOUNT (they
-- are re-created every floor from the synced inventory) or a DUPLICATED player
-- entity (a coffin clone) was completely invisible to the digest, so "byte-identical
-- entity lists" did not actually rule either out. Both are settled and identical at
-- LEVEL engage on machines that are in sync, and the digest is detection-only, so
-- the worst case for a false hit is one extra log line.
local WORLD_HASH_MASKS = MASK.FLOOR | MASK.ACTIVEFLOOR | MASK.MONSTER | MASK.ITEM
    | MASK.MOUNT | MASK.PLAYER

--- Fingerprint the current floor: the evolved adventure seed (catches a seed that
--- failed to apply — a totally different world) plus an order-INDEPENDENT summed
--- hash of every gen-placed floor/enemy/item entity's type and grid position
--- (catches "same layout, entities/traps slightly off"). Summing makes it immune
--- to entity iteration order, which is not guaranteed identical across machines.
--- Each entity's number is stirred (`mix`) before it goes into the sum. Until dev129 it was not,
--- and two of a floor's things that had changed places, or moved by as much in opposite
--- directions, left the sum as it was.
--- @return integer, integer, table, table # seedHash, entHash, type -> count, uid -> look.pack
local function computeFloorDigest()
    local seedHash = 0
    pcall(function()
        local a, b = get_adventure_seed(false)
        seedHash = ((math.floor(a) & 0x7FFFFFFF) * 31 + (math.floor(b) & 0x7FFFFFFF)) % 2147483647
    end)
    local entHash = 0
    -- The per-type tally comes out of THIS sweep. The floor log used to run a
    -- second full sweep of its own (same masks) purely to count and list entities;
    -- counting here costs one increment per entity and lets that one go.
    local counts, packs = {}, {}
    pcall(function()
        for _, uid in ipairs(get_entities_by(0, WORLD_HASH_MASKS, LAYER.BOTH)) do
            local e = get_entity(uid)
            if e ~= nil then
                local id = math.floor(e.type.id)
                local h = (id * 2654435761
                    + (math.floor(e.x * 10) & 0xFFFF) * 40503
                    + (math.floor(e.y * 10) & 0xFFFF) * 92821) % 2147483647
                entHash = (entHash + (mix(h) & 0x7FFFFFFF)) % 2147483647
                counts[id] = (counts[id] or 0) + 1
                packs[uid] = look.pack(id, e.x, e.y, math.floor(e.layer))
            end
        end
    end)
    return seedHash, entHash, counts, packs
end

--- Non-host only: compare our floor `s` against the world host's authoritative
--- fingerprint. DETECTION ONLY — it surfaces a divergence (a brief top-right
--- notice + a log line) but does NOT auto-warp. Auto-warping every floor
--- double-generated the level (advancing run progress, e.g. wiping shopkeeper
--- aggro) and, when the underlying cause was a content mod's own non-determinism
--- (which a game-state resync can't heal — see the mod-lua run-state note), it
--- churned pointlessly. Genuine gameplay desyncs (players stuck / diverged
--- positions) are still recovered by the position-checksum stall resync, which
--- advances FORWARD rather than regenerating in place.
--- @param s integer
function module.checkFloorDigest(s)
    if Network.isWorldHost() then
        return -- our own world is the reference; nothing to check against
    end
    local mine, host = myFloorDigest, hostFloorDigests[s]
    if mine == nil or mine.seq ~= s or host == nil then
        return -- need both fingerprints for the same floor
    end
    -- Compare ONLY the entity fingerprint. The seed fingerprint (the evolved
    -- adventure seed's second value) drifts BENIGNLY: the world host advances it
    -- one extra time at the first level transition, after which every machine
    -- stays in lockstep. The logs prove the entities are byte-identical while
    -- that value differs, so it does NOT feed level generation — comparing it
    -- raised a false "FLOOR DESYNC" (and the top-right notice) on every single
    -- floor for non-hosts. A differing ENTITY fingerprint is the only real
    -- world divergence, so that alone is what we surface now (detection only).
    -- The hosted mods' run (dev86): what an adapter fingerprints of it, for 2.5 its
    -- run state and which of its worlds the run is in -- plain gameplay data, the
    -- same on every machine in the same run. Measured on every floor and said once a
    -- floor. For one who has just come into the run (Joins.onFloor) a difference counts
    -- even with the entities alike: a mod's run that differs builds a different floor
    -- sooner or later, and no resync can mend it.
    local runDiffers = mine.run ~= nil and host.run ~= nil and mine.run ~= host.run
    if runDiffers and runMismatchSeq ~= s then
        runMismatchSeq = s
        if DesyncLog ~= nil then
            DesyncLog.event("hosted run state on seq %d DIFFERS from the world host's (#%08X here,"
                .. " #%08X there)", s, mine.run, host.run)
        end
    end
    -- how big the hosted mods' Lua state is, here and on the world host (dev108,
    -- measurement only): said once a floor where it differs
    if mine.mod ~= nil and host.mod ~= nil and module.modSizeMismatchSeq ~= s then
        local mt, mv = math.tointeger(tonumber(mine.mod[1])), math.tointeger(tonumber(mine.mod[2]))
        local ht, hv = math.tointeger(tonumber(host.mod[1])), math.tointeger(tonumber(host.mod[2]))
        if mt ~= nil and ht ~= nil and (mt ~= ht or mv ~= hv) then
            module.modSizeMismatchSeq = s
            if DesyncLog ~= nil and DesyncLog.event ~= nil then
                DesyncLog.event("HOSTED LUA STATE on seq %d DIFFERS in size from the world host's:"
                    .. " %d tables and %d fields here, %d and %d there -- the mod is not in the"
                    .. " same state on the two machines", s, mt, mv or -1, ht, hv or -1)
            end
        end
    end
    if mine.ent == host.ent then
        if ServerReturn ~= nil and ServerReturn.onTrial() then
            ServerReturn.onFloor(s, runDiffers and "run" or nil)
        end
        if Joins ~= nil then
            Joins.onFloor(s, runDiffers and "run" or nil)
        end
        return
    end
    if floorMismatchSeq ~= s then
        floorMismatchSeq = s
        errorf("FLOOR DESYNC seq %d: entities DIFFER (seed %s)", s,
            mine.seed ~= host.seed and "differ" or "ok")
        if DesyncLog ~= nil then
            DesyncLog.floorMismatch(s, mine, host)
        end
    end
    if ServerReturn ~= nil and ServerReturn.onTrial() then
        ServerReturn.onFloor(s, "floor")
    end
    if Joins ~= nil then
        Joins.onFloor(s, "floor")
    end
end

--- Non-host only, MEASUREMENT ONLY: compare this floor's water probe with the world
--- host's and log one verdict line (Determinism.waterVerdict), plus a line if the
--- hosted mods' ON.LEVEL callbacks ran in a different order (levelOrderVerdict).
--- Nothing acts on the result. Like checkFloorDigest it needs both reports for the
--- same floor, so it is tried from both ends, and says it once per floor.
--- @param s integer
function module.checkWaterProbe(s)
    if Network.isWorldHost() then
        return
    end
    local mine, host = myFloorDigest, hostFloorDigests[s]
    if mine == nil or mine.seq ~= s or host == nil or mine.water == nil
        or host.water == nil or mine.waterSaid then
        return
    end
    mine.waterSaid = true
    if Determinism == nil or Determinism.waterVerdict == nil or DesyncLog == nil then
        return
    end
    local ok, line = pcall(Determinism.waterVerdict, mine.water, host.water, s)
    if ok and type(line) == "string" then
        DesyncLog.event("%s", line)
    end
    if Determinism.levelOrderVerdict ~= nil then
        local okOrder, orderLine = pcall(Determinism.levelOrderVerdict, mine.water, host.water, s)
        if okOrder and type(orderLine) == "string" then
            DesyncLog.event("%s", orderLine)
        end
    end
    if Determinism.levelOrderJudged ~= nil then
        local okJudged, judged = pcall(Determinism.levelOrderJudged, mine.water, host.water)
        if okJudged and type(judged) == "table" then
            module.judgeModState(s, judged)
        end
    end
end

--- The hosted mods' names for themselves (meta.name), for the warning below.
--- @return string
local function hostedModName()
    local names = {}
    pcall(function()
        for _, pack in ipairs(ModHost.hostedPacks()) do
            local env = ModHost.envs[pack]
            local meta = type(env) == "table" and rawget(env, "meta") or nil
            local name = type(meta) == "table" and rawget(meta, "name") or nil
            if type(name) ~= "string" or name == "" then
                name = tostring(pack)
            elseif #name > 32 then
                -- cut short, and never inside a character: the toast is UTF-8
                name = name:sub(1, 32):gsub("[\192-\255][\128-\191]*$", "")
            end
            names[#names + 1] = name
        end
    end)
    if #names == 0 then
        return "A hosted mod"
    end
    return table.concat(names, " + ")
end
module.hostedModName = hostedModName

--- The hosted mods are not in the same state on every machine: said on screen and
--- in the log, once a run. What differs, from this machine's point of view: the
--- callback counts on the machine that found it (`mineWord`, "here" or "on slot 2")
--- and on the world host (`hostWord`, "on the host" or "here").
--- @param mineWord string
--- @param hostWord string
--- @param s any        # the floor compared
--- @param here any     # its hosted ON.LEVEL callbacks
--- @param there any    # the world host's
--- @param diff table?  # Determinism.levelOrderJudged's places, as they came
--- @param wrongFloor boolean? # the entity fingerprints also disagreed
function module.warnModState(mineWord, hostWord, s, here, there, diff, wrongFloor)
    if modStateWarned then
        return
    end
    modStateWarned = true
    local name = hostedModName()
    local detail = ""
    if Determinism ~= nil and Determinism.levelDiffText ~= nil then
        local ok, text = pcall(Determinism.levelDiffText, diff, mineWord, hostWord)
        if ok and type(text) == "string" and text ~= "" then
            detail = " (" .. text .. ")"
        end
    end
    if wrongFloor then
        errorf("HOSTED MOD STATE DIFFERS at seq %s: %d hosted ON.LEVEL callback(s) %s, %d %s%s."
            .. " The floors differ too. Try Instant Restart together", tostring(s),
            math.floor(tonumber(here) or 0), mineWord, math.floor(tonumber(there) or 0), hostWord, detail)
        toast("Different starting floors — everyone press Instant Restart")
        return
    end
    errorf("HOSTED MOD STATE DIFFERS at seq %s, the first floor compared this run: %d hosted"
        .. " ON.LEVEL callback(s) %s, %d %s%s. %s is not in the same state on every machine --"
        .. " it keeps things from earlier play, or its settings differ -- so this run is likely"
        .. " to desync. Restart Spelunky 2 on every machine, then start a new run together",
        tostring(s), math.floor(tonumber(here) or 0), mineWord, math.floor(tonumber(there) or 0),
        hostWord, detail, name)
    toast(string.format("Desync likely: %s differs between your games — restart Spelunky 2"
        .. " on every machine, then start a new run", name))
end

--- Non-host, once a run: were the hosted mods' ON.LEVEL callbacks on the first floor
--- compared the world host's? They are registered as the mod runs, so on the first
--- floor of a run they can only differ if the mod was already in a different state
--- when the run began. Room PTHP's host had played for longer, and Spelunky 2.5 had
--- kept 32 hooks of one kind (entityContext.lua:1381) from earlier play where the
--- other machine had 6; 1-2 then generated differently from the same seed, and the
--- run desynced. BSKU differed on its very first floor and an instant restart
--- brought it back together. Everyone gets the warning, once per run.
--- @param s integer
--- @param judged { same: boolean, here: integer, host: integer, diff: table? }
function module.judgeModState(s, judged)
    if modStateJudged then
        return
    end
    modStateJudged = true
    if judged.same == true then
        return
    end
    -- In BSKU the disagreement was already a different 1-1. A restart vote
    -- got everyone onto one map without closing the games. Leave the vote to them.
    local wrongFloor = s == 1 and floorMismatchSeq == s
    module.warnModState("here", "on the host", s, judged.here, judged.host, judged.diff, wrongFloor)
    Network.sendEvent("modstate", { s = s, m = judged.here, h = judged.host, d = judged.diff,
        floor = wrongFloor and 1 or nil, rt = EventSync and EventSync.runToken })
end

--- Another player found it: said here too, once a run.
--- @param payload { s: integer?, m: integer?, h: integer?, d: table? }
--- @param originSlot integer
local function onModState(payload, originSlot)
    if originSlot == Network.slot or type(payload) ~= "table" or not Network.isInRun() then
        return -- our own, coming back: already said
    end
    if EventSync ~= nil and EventSync.sameRun ~= nil and not EventSync.sameRun(payload.rt) then
        return
    end
    -- A player found the hosted mods in a different state from the world host's. When
    -- the host is a simulation server and EVERY player says so, with the same count,
    -- the players' games agree and the server's does not: it steps out of the run.
    if observer and inRoster(originSlot) then
        serverLink.modDiffers[originSlot] = math.tointeger(tonumber(payload.m)) or -1
        local value, players = playersAgree(serverLink.modDiffers)
        if value ~= nil and value ~= false and players >= 2 then
            stepOut("its hosted mods are not in the state every player's are in"
                .. " (restart every game, this one too, before the next run)")
        end
    end
    module.warnModState(string.format("on slot %s", tostring(originSlot)),
        Network.isWorldHost() and "here" or "on the host",
        payload.s, payload.m, payload.h, payload.d, payload.floor == 1 and payload.s == 1)
end

--- Broadcast our fingerprint for the floor that just engaged and check it against
--- the host's (if already received). Every machine sends; only non-hosts check.
function module.sendWorldDigest()
    if not active or not Network.isInRun() then
        return
    end
    -- bracketed: computeFloorDigest and the dump below sweep EVERY entity in the
    -- level through get_entity, which is where a stale uid would crash natively
    if DesyncLog ~= nil then
        DesyncLog.enter("floorDigest+dump")
    end
    if EventSync ~= nil and EventSync.oddFloor ~= nil then
        SafeCall("inputSync:oddFloor", EventSync.oddFloor) -- a test's (mo_door.on)
    end
    local seedHash, entHash, counts, packs = computeFloorDigest()
    if module.keepBlocks ~= nil then
        SafeCall("inputSync:keepBlocks", module.keepBlocks, packs)
    end
    -- the water probe's last look and the floor's measurements (dev76, measurement
    -- only): sent with the digest so a non-host can compare, and written into the
    -- floor block on every machine
    local water = nil
    if Determinism ~= nil and Determinism.waterReport ~= nil then
        local ok, report = pcall(Determinism.waterReport)
        if ok and type(report) == "table" then
            water = report
        end
    end
    -- ...and a fingerprint of the hosted mods' own run (dev86): the same on every
    -- machine whose mod is in the same run, which on the floor a player came into the
    -- run on is what says that the mod's run came across (Joins.onFloor)
    local runDigest = nil
    if ModHost ~= nil and ModHost.runStateDigest ~= nil then
        local okRun, d = pcall(ModHost.runStateDigest)
        if okRun and math.type(d) == "integer" then
            runDigest = d
        end
    end
    -- ...and how big the hosted mods' Lua state is (dev108, measurement only): what a
    -- mod holds strongly follows from the play, so machines in step count alike. Room
    -- MHFA's two players were 2,118 tables apart on 2-2 with their logs alike.
    local modSize = nil
    local hs = rawget(_G, "HostedState")
    if hs ~= nil and hs.size ~= nil then
        local okSize, size = pcall(hs.size)
        if okSize and type(size) == "table" then
            modSize = size
        end
    end
    myFloorDigest = { seq = seq, seed = seedHash, ent = entHash,
        water = water ~= nil and water.wire or nil, run = runDigest,
        mod = modSize ~= nil and { modSize.tables, modSize.values } or nil }
    -- A simulation server behind the players has their fingerprints for this floor
    -- already. If they all agree and ours differs, ours is not published: the players
    -- would be told THEIR floor is wrong. The server steps out instead (below).
    local minority = observer and floorMinority(seq, entHash)
    -- Nor do we say anything of a floor that is gone in a moment, because the run begins once more (src/saveShare.lua). The others have built
    -- another one for that very reason, and the relay had it loaded again first.
    local gone = SaveShare ~= nil and SaveShare.beginsAgain ~= nil and SaveShare.beginsAgain()
    if not minority and not (ServerReturn ~= nil and ServerReturn.onTrial()) and not gone then
        local floor = nil
        if (Network.refLevel or 0) >= 2 then -- which one it is, for the relay to name it (EventSync.floorAgain)
            local state = get_local_state()
            floor = { state.world, state.level, state.theme }
        end
        Network.sendEvent("worldchk", { s = seq, sd = seedHash, e = entHash,
            rt = EventSync and EventSync.runToken, w = water ~= nil and water.wire or nil,
            r = runDigest, ms = myFloorDigest.mod, fl = floor })
    end
    local extra = water ~= nil and water.lines or nil
    if modSize ~= nil then
        extra = extra or {}
        extra[#extra + 1] = string.format("hosted mods' Lua state: %d tables, %d fields and"
            .. " upvalues held strongly; %d weak %s with %d entries that come and go with"
            .. " the collector (counted in %.0f ms)", modSize.tables, modSize.values,
            modSize.weakTables, modSize.weakTables == 1 and "table" or "tables",
            modSize.weakEntries, modSize.ms)
    end
    -- what the hosted mods registered since the last floor, by kind (dev77): a timer
    -- counted in engine frames fires at a different moment on each machine
    if ModHost ~= nil and ModHost.registrationsSinceLastFloor ~= nil then
        local okTally, since = pcall(ModHost.registrationsSinceLastFloor)
        if okTally and type(since) == "string" then
            extra = extra or {}
            extra[#extra + 1] = "hosted registrations since the last floor: " .. since
        end
    end
    if DesyncLog ~= nil then
        DesyncLog.floorSnapshot(seq, seedHash, entHash, counts, extra)
        DesyncLog.leave("floorDigest+dump")
    end
    if minority then
        stepOut(string.format("its floor (seq %d) generated differently from every player's", seq), true)
        return
    end
    module.checkFloorDigest(seq)
    module.checkWaterProbe(seq)
end

--- @param payload { s: integer, sd: integer, e: integer, w: table? }
--- @param originSlot integer
local function onWorldChk(payload, originSlot)
    -- The first attempt and the restart both use sequence 1. The last report
    -- from a machine still in the old run must not condemn the new floor.
    if EventSync ~= nil and EventSync.sameRun ~= nil and not EventSync.sameRun(payload.rt) then
        return
    end
    -- A simulation server keeps every player's fingerprint: if they all agree and its
    -- own floor differs, it is the one that is wrong (floorMinority).
    if observer and originSlot ~= Network.slot and inRoster(originSlot) then
        local ps = math.tointeger(tonumber(payload.s))
        local pe = math.tointeger(tonumber(payload.e))
        if ps ~= nil and pe ~= nil then
            serverLink.digests[ps] = serverLink.digests[ps] or {}
            serverLink.digests[ps][originSlot] = pe
            if myFloorDigest ~= nil and myFloorDigest.seq == ps
                and floorMinority(ps, myFloorDigest.ent) then
                stepOut(string.format("its floor (seq %d) generated differently from every player's", ps), true)
            end
        end
        if originSlot ~= Network.hostSlot() or not (ServerReturn ~= nil and ServerReturn.onTrial()) then
            return
        end
    end
    -- only the world host's fingerprint is authoritative
    if originSlot == Network.slot or originSlot ~= Network.hostSlot() then
        return
    end
    local s = math.floor(tonumber(payload.s) or -1)
    if s < 0 then
        return
    end
    hostFloorDigests[s] = {
        seed = math.floor(tonumber(payload.sd) or 0),
        ent = math.floor(tonumber(payload.e) or 0),
        water = type(payload.w) == "table" and payload.w or nil,
        run = math.tointeger(tonumber(payload.r)),
        mod = type(payload.ms) == "table" and payload.ms or nil,
    }
    hostFloorDigests[s - 3] = nil -- floors long past can be dropped
    module.checkFloorDigest(s)
    module.checkWaterProbe(s)
end

-- -------------------------------------------------------------- desync check

-- What a checksum stands for, sent along with it. On a mismatch both machines'
-- values for the SAME simulated frame go into the log, side by side. Until dev78 all
-- a desync left was a pair of hashes, and the player positions printed when the
-- alarm went off -- 240 frames after the first mismatch, at a different frame on
-- each machine (23:3000 on room VOYY's host, 23:3120 on the peer), so they could not
-- be compared at all. Detection-only, like the hash: none of it feeds back.
local MISMATCH_LINES = 3 -- per floor: the first mismatches are the ones that explain

--- The engine's PRNG streams as ten numbers (each pair folded), for the mismatch
--- line: a stream that differs says the simulations had already parted.
--- @return integer[]
local function prngFold()
    local drawn = module.draws ~= nil and module.draws() or nil
    if drawn ~= nil then
        return drawn -- the streams are set every frame (module.rollDice): compare what was rolled
    end
    local out = {}
    pcall(function()
        for class = 0, 9 do
            local a, b = prng:get_pair(class)
            out[#out + 1] = (math.floor(a) ~ math.floor(b or 0)) & 0xFFFFFFFF
        end
    end)
    return out
end

--- @param players table[] # { coopIndex, x*100, y*100, hp, layer, mount }
--- @return { t: integer?, p: table[], r: integer[] }
local function checkDetail(players)
    local t = nil
    pcall(function() t = math.floor(get_local_state().time_level) end)
    return { t = t, p = players, r = prngFold() }
end

--- One side of a mismatch, as text.
--- @param d table?
--- @return string players, table prng
local function detailText(d)
    if type(d) ~= "table" then
        return "(not sent)", {}
    end
    local parts = {}
    if type(d.p) == "table" then
        for _, row in ipairs(d.p) do
            if type(row) == "table" then
                local i, x, y, hp, layer, mount = row[1], row[2], row[3], row[4], row[5], row[6]
                parts[#parts + 1] = string.format("p%s %.2f,%.2f hp%s L%s%s",
                    tostring(i), (tonumber(x) or 0) / 100, (tonumber(y) or 0) / 100,
                    tostring(hp), tostring(layer),
                    (tonumber(mount) or 0) ~= 0 and (" mount" .. tostring(mount)) or "")
            end
        end
    end
    if #parts == 0 then
        parts[1] = "no players"
    end
    return string.format("t=%s %s", tostring(d.t), table.concat(parts, "; ")),
        type(d.r) == "table" and d.r or {}
end

--- Which of the engine's PRNG streams two records differ in, as text.
--- @param mine table # prngFold's
--- @param theirs table
--- @return string
function module.streamsText(mine, theirs)
    if #mine == 0 or #theirs == 0 then
        return "prng not compared"
    end
    local differ = {}
    for class = 0, 9 do
        local a, b = mine[class + 1], theirs[class + 1]
        if a ~= nil and b ~= nil and math.floor(tonumber(a) or 0) ~= math.floor(tonumber(b) or 0) then
            differ[#differ + 1] = "c" .. class
        end
    end
    return #differ == 0 and "prng streams all match"
        or "prng streams differ: " .. table.concat(differ, " ")
end

--- Two games agree on every living spelunker: does a dead one's body lie somewhere
--- else on them, or is it gone from one? Said once a floor. Nobody is corrected or
--- sent out over it (sendChecksum), but it is where two worlds first showed they had
--- parted in room FVSF, so the log keeps it.
--- @param s integer
--- @param f integer
--- @param here table? # checkDetail's, ours
--- @param there table? # ...and the other game's, for the same frame
--- @param who string
function module.noteBodies(s, f, here, there, who)
    local floor = tostring(Network.inputEpoch) .. ":" .. tostring(s)
    if module.bodiesNoted == floor or type(here) ~= "table" or type(there) ~= "table"
        or type(here.p) ~= "table" or type(there.p) ~= "table"
        or DesyncLog == nil or DesyncLog.event == nil then
        return
    end
    local function bodies(rows)
        local out = {}
        for _, row in ipairs(rows) do
            if type(row) == "table" and (tonumber(row[4]) or 0) <= 0 then
                out[tonumber(row[1]) or 0] = row
            end
        end
        return out
    end
    local function place(row)
        return row == nil and "gone" or string.format("%.2f,%.2f L%s", (tonumber(row[2]) or 0) / 100,
            (tonumber(row[3]) or 0) / 100, tostring(row[5]))
    end
    local ours, theirs, said = bodies(here.p), bodies(there.p), {}
    for coopIndex = 1, 4 do
        local a, b = ours[coopIndex], theirs[coopIndex]
        -- a tenth of a tile, as the checksum rounds
        if (a == nil) ~= (b == nil) or (a ~= nil and (a[5] ~= b[5]
            or math.abs((tonumber(a[2]) or 0) - (tonumber(b[2]) or 0)) >= 10
            or math.abs((tonumber(a[3]) or 0) - (tonumber(b[3]) or 0)) >= 10)) then
            said[#said + 1] = string.format("p%d %s here, %s on %s", coopIndex, place(a), place(b), who)
        end
    end
    if #said > 0 then
        module.bodiesNoted = floor
        DesyncLog.event("BODY at %d:%d: %s | %s | every living spelunker matches, so this is not"
            .. " counted as a desync", s, f, table.concat(said, "; "),
            module.streamsText(type(here.r) == "table" and here.r or {},
                type(there.r) == "table" and there.r or {}))
    end
end

--- The mismatch line: both machines at the same frame, and which PRNG streams differ.
--- @param key string
--- @param entry table
--- @return string
local function describeMismatch(key, entry)
    local mine, myStreams = detailText(entry.mineDetail)
    local theirs, theirStreams = detailText(entry.theirsDetail)
    return string.format("CHECKSUM MISMATCH at %s (streak %d): here %s | there %s | %s",
        key, desyncStreak, mine, theirs, module.streamsText(myStreams, theirStreams))
end

--- The server, when every player agrees and it does not: its record against the first
--- player's (each player's readable record comes with its checksum), and who among
--- them had a drill come back different on this floor.
--- @param s integer
--- @param f integer
--- @param at table # serverChkAt's
--- @return string
function module.describeServerSide(s, f, at)
    local slot, sus = nil, {}
    for _, netSlot in pairs(coopSlots) do
        if goneSlots[netSlot] == nil and at[netSlot] ~= nil then
            if slot == nil or netSlot < slot then
                slot = netSlot
            end
            if at.sus ~= nil and at.sus[netSlot] then
                sus[#sus + 1] = tostring(netSlot)
            end
        end
    end
    table.sort(sus)
    local mine, myStreams = detailText(at.mineDetail)
    local theirs, theirStreams = detailText(at.detail ~= nil and slot ~= nil and at.detail[slot] or nil)
    return string.format("  at %d:%d: the server %s | slot %s %s | %s | a drill came back"
        .. " different on this floor at slot(s): %s", s, f, mine, tostring(slot), theirs,
        module.streamsText(myStreams, theirStreams),
        #sus > 0 and table.concat(sus, ",") or "none")
end

--- Compare a checksum pair, whichever side arrived second, and raise the alarm on a
--- persistent disagreement.
--- @param key string
--- @param entry table
local function compareChecksums(key, entry)
    checksums[key] = nil
    if entry.mine == entry.theirs then
        desyncStreak = 0 -- back in agreement
        local s, f = key:match("^(%-?%d+):(%-?%d+)$")
        if s ~= nil then
            pcall(module.noteBodies, math.tointeger(tonumber(s)), math.tointeger(tonumber(f)),
                entry.mineDetail, entry.theirsDetail, "the other player's game")
        end
        return
    end
    -- Count consecutive disagreements. A one-off mismatch is expected and
    -- harmless when a player ends their adventure or leaves (their party
    -- dies locally for a moment before the run-end / departure resolves).
    -- Only a persistent disagreement raises the alarm. A position
    -- difference alone cannot distinguish input drift from a mod issue.
    -- Where health is all that differs and somebody is there to settle it
    -- (module.judgeSupplies), it is written down and is no step towards the alarm.
    if not (Network.serverHealth and module.judgeSlot() ~= nil
            and module.onlyHealthDiffers(entry.mineDetail.parts, entry.theirsDetail.b, entry.theirs)) then
        desyncStreak = desyncStreak + 1
    end
    mismatchTotal = mismatchTotal + 1
    if not desyncReported and mismatchLines < MISMATCH_LINES and DesyncLog ~= nil
        and DesyncLog.event ~= nil then
        mismatchLines = mismatchLines + 1
        pcall(function()
            DesyncLog.event("%s", describeMismatch(key, entry))
        end)
    end
    -- one check more where it may be put right this moment (module.judgeTakes, or by another
    -- player's game, and then the world host's can be the wrong one as well)
    local limit = DESYNC_STREAK_ALARM + (Network.serverTakes and (module.refereed()
        or not Network.isWorldHost() and serverSlot() ~= nil) and 1 or 0)
    if desyncStreak >= limit and not desyncReported then
        desyncReported = true
        errorf("DESYNC detected at %s (local %d vs remote %d, streak %d)",
            key, entry.mine, entry.theirs, desyncStreak)
        toast("Desync detected — the games disagree on player state")
        if DesyncLog ~= nil then
            DesyncLog.positionDesync(key, entry.mine, entry.theirs, desyncStreak, seq)
        end
        -- The log goes to Discord now, at the popup, for a player who switched
        -- AUTOMATICALLY SEND LOGS on -- and the room is asked for theirs (logShip).
        if LogShip ~= nil and LogShip.desyncNow ~= nil then
            pcall(LogShip.desyncNow, "POSITION DESYNC at " .. key, seq)
        end
    end
end

--- How many position checks have disagreed with the room's, all told (rollback.lua
--- watches it after a drill that came back different).
--- @return integer
function module.mismatchCount()
    return mismatchTotal
end

--- The position checksum, of what module.sendChecksum found of each spelunker. The
--- server can ask what it would have been with another health (module.levelHealth).
--- @param parts table[]
--- @param health table? # coopIndex -> health to put in place of a living spelunker's
--- @return integer
function module.positionHash(parts, health)
    local hash = 0
    for _, q in ipairs(parts) do
        if q.hp <= 0 then
            hash = (hash * 31 + 1) % 2147483647
        else
            local hp = health ~= nil and health[q.i] or q.hp
            hash = (hash * 31 + q.at) % 2147483647
            hash = (hash * 31 + hp * 7 + q.mount * 13 + q.layer * 17) % 2147483647
        end
    end
    return hash
end

function module.sendChecksum()
    -- Iterate co-op indices in a FIXED order (1..4), not pairs(): the hash is
    -- an order-dependent polynomial, and pairs() order is not guaranteed
    -- identical across machines — folding in a different order produced a
    -- different hash from identical positions and raised a false "desync".
    local parts = {}
    local players = {}
    for coopIndex = 1, 4 do
        local netSlot = coopSlots[coopIndex]
        if netSlot ~= nil then
            -- Skip a departed player past the shared cutoff: their spelunker is
            -- destroyed on every remaining machine at that same frame, so it is
            -- absent from the hash everywhere. Keying off the deterministic
            -- cutoff (not the wall-clock arrival of player_left) keeps the
            -- exclusion identical across machines — folding it by presence alone
            -- could differ for a frame and raise a false desync.
            local gone = goneSlots[netSlot]
            if not pastCutoff(gone) then
                local player = get_player(coopIndex, false)
                local hp = player ~= nil and math.floor(tonumber(player.health) or 0) or 0
                -- Dead: that it is dead is folded in, where its body lies is not
                -- (nor whether there still is one). Room FVSF: a body lay a tile
                -- away on the simulation server, in and out of a pool, with the
                -- living player the same on all three games, and three checks later
                -- the server had left the run over it. Dead here and alive there
                -- still differs. The body itself goes in the readable record below
                -- (module.noteBodies).
                local part = { i = coopIndex, hp = hp }
                parts[#parts + 1] = part
                if player ~= nil then
                    -- ABSOLUTE position. Entity.x/.y are RELATIVE to the overlay
                    -- whenever a player is attached to something (riding a mount,
                    -- being held), so a mounted player used to hash its ~(0,-0.16)
                    -- offset instead of where it actually is: blind to a mounted
                    -- player's real position, AND a guaranteed false alarm the
                    -- moment one machine has a player mounted and the other does
                    -- not (the whole coordinate space flips).
                    local px, py = player.x, player.y
                    pcall(function()
                        local abs = player:get_absolute_position()
                        px, py = abs.x, abs.y
                    end)
                    if hp > 0 then
                        part.at = math.floor(px * 10) + math.floor(py * 10) * 1000
                    end
                    -- Fold in the player state that could diverge while positions
                    -- still matched — a captured desync had a player DEAD on one
                    -- machine and alive-and-mounted on the other, which a
                    -- position-only hash can only notice by accident. health and
                    -- the ridden mount are synced sim state, so this stays
                    -- deterministic; mounts are re-created each floor from the
                    -- synced inventory, so they can diverge on their own.
                    local mount = 0
                    pcall(function()
                        local ov = player.overlay
                        if ov ~= nil then
                            mount = math.floor(ov.type.id)
                        end
                    end)
                    -- LAYER folded in: this mod does its OWN layer-door travel
                    -- (eventSync), and a travel that fired on one machine only
                    -- leaves a player in the wrong layer — same inputs, different
                    -- collision, so they walk apart. Position-only, that showed up
                    -- ~360 frames late as drifted x; hashing the layer catches it
                    -- on the very next sample. layer is synced sim state (both
                    -- machines set_layer on the same simulated frame), so this
                    -- stays deterministic and adds no false alarms.
                    local layer = 0
                    pcall(function() layer = math.floor(player.layer) end)
                    part.mount, part.layer = mount, layer
                    -- what went into the hash, readable: logged against the other
                    -- machine's on a mismatch (see describeMismatch)
                    players[#players + 1] = { coopIndex, math.floor(px * 100 + 0.5),
                        math.floor(py * 100 + 0.5), hp, layer, mount }
                end
            end
        end
    end
    local hash = module.positionHash(parts)
    if observer then
        -- judged against every player at once (judgeServerPositions); and not sent:
        -- the players compare only among themselves (see onChecksum). Phase 2: kept
        -- with it, exactly, what a player whose checksum differs is told (`fix`).
        local at = serverChkAt(seq, offset)
        at.mine = hash
        at.parts = parts
        at.core = coreRecord()
        at.supplies = module.sampleSupplies ~= nil and module.sampleSupplies() or nil
        at.gold = module.sampleGold ~= nil and module.sampleGold() or nil
        at.where = module.sampleWhere ~= nil and module.sampleWhere() or nil
        at.world = module.worldAt ~= nil and module.worldAt(offset) or nil
        at.conditions = module.sampleConditions ~= nil and module.sampleConditions() or nil
        at.mineDetail = checkDetail(players)
        judgeServerPositions(seq, offset)
        if Network.refereed and not (ServerReturn ~= nil and ServerReturn.onTrial()) then
            -- for the relay's referee alone (server/referee.py), which compares what this game
            -- has with what it makes of the players' reports. No player is sent it.
            Network.sendWorld({ k = "chk", s = seq, f = offset, h = hash,
                rt = EventSync and EventSync.runToken, t = at.mineDetail.t, p = at.mineDetail.p,
                r = at.mineDetail.r, b = at.supplies, m = at.gold, w = at.where, g = at.world,
                c = at.conditions })
        end
        return
    end
    -- Phase 2: what our own spelunkers were, exactly, at the frame the server judges --
    -- to say what its correction changes, and whether it can be made in place
    myCore[offset] = coreRecord()
    myCore[offset - CHECK_EVERY * 4] = nil
    local detail = checkDetail(players)
    detail.b = module.sampleSupplies ~= nil and module.sampleSupplies() or nil
    detail.m = module.sampleGold ~= nil and module.sampleGold() or nil
    detail.w = module.sampleWhere ~= nil and module.sampleWhere() or nil
    detail.g = module.worldAt ~= nil and module.worldAt(offset) or nil
    detail.c = module.sampleConditions ~= nil and module.sampleConditions() or nil
    detail.parts = parts -- not sent
    if (Rollback ~= nil and Rollback.resimulating == true and Rollback.forwarding ~= true)
        or anyGuessBefore(offset) then
        -- Phase 3: this world stands on a guess at someone's input, or is a replay of
        -- frames already reported. Held, and reported once every guess before it has
        -- been confirmed (a replay sets it again first: module.flushDeferredChecks).
        deferredChecks[seq .. ":" .. offset] = { s = seq, f = offset, hash = hash, detail = detail }
        return
    end
    module.reportChecksum(seq, offset, hash, detail)
end

--- Compare our checksum for (s, f) with the other machine's and put it on the wire.
--- @param s integer
--- @param f integer
--- @param hash integer
--- @param detail table # checkDetail's, taken at the frame
function module.reportChecksum(s, f, hash, detail)
    local key = s .. ":" .. f
    local entry = checksums[key] or {}
    entry.mine = hash
    entry.mineDetail = detail
    checksums[key] = entry
    if entry.theirs ~= nil then
        -- theirs came first: this machine is the one behind, by more than the trip
        -- the packet took. Until dev78 it threw theirs away right here and never
        -- compared at all, so of two machines only the one ahead could see a desync.
        compareChecksums(key, entry)
    end
    -- Sent on the UNRELIABLE world channel, NOT the reliable event channel.
    -- Position checksums fire every CHECK_EVERY frames — by far the highest-rate
    -- traffic we produce — and the server refuses a client's events unless they
    -- arrive in strict cseq order (on_event drops any gap and waits for the
    -- resend). So a SINGLE dropped checksum datagram used to stall that client's
    -- ENTIRE reliable stream until it was resent, and the per-floor `levelseed`
    -- the non-host needs to generate the next floor was stuck behind it. When
    -- that seed arrived late the non-host built the floor from its own un-rebased
    -- seed — a guaranteed world divergence (observed: identical floors 1-2, then
    -- a wholesale-different floor 3). Checksums are detection-only and
    -- loss-tolerant: a lost sample just skips one comparison, so they belong on
    -- the unreliable channel where they can never block a critical event.
    -- x: a drill came back different on this floor here (judgeServerPositions)
    local suspect = nil
    if Rollback ~= nil and Rollback.suspect ~= nil and Rollback.suspect() then
        suspect = 1
    end
    local opt = Network.config and Network.config.autoFloorResync == true and not module.rollbackVeto()
    Network.sendWorld({ k = "chk", s = s, f = f, h = hash,
        rt = EventSync and EventSync.runToken, auto = opt and 1 or nil,
        t = detail.t, p = detail.p, r = detail.r, b = detail.b, m = detail.m, w = detail.w, g = detail.g, c = detail.c,
        x = suspect })
end

--- The checksums held back while a guess stood before them (sendChecksum): each one
--- goes once no frame before it is played on a guess any more. One from an earlier
--- screen is dropped.
function module.flushDeferredChecks()
    for key, d in pairs(deferredChecks) do
        if d.s ~= seq then
            deferredChecks[key] = nil
        elseif not anyGuessBefore(d.f) then
            deferredChecks[key] = nil
            module.reportChecksum(d.s, d.f, d.hash, d.detail)
        end
    end
end

--- @param payload { s: integer, f: integer, h: integer }
--- @param originSlot integer
local function onChecksum(payload, originSlot)
    if originSlot == Network.slot then
        return
    end
    if type(payload) ~= "table" then
        return
    end
    if not inRoster(originSlot) then
        -- A simulation server's positions are not a player's to judge: with three
        -- machines each compares against whichever checksum lands first, and a server
        -- that has drifted would raise the desync alarm on players who agree. It
        -- judges itself against all of them instead (judgeServerPositions).
        return
    end
    if EventSync and EventSync.sameRun and not EventSync.sameRun(payload.rt) then
        return
    end
    if observer then
        local s = math.tointeger(tonumber(payload.s))
        local f = math.tointeger(tonumber(payload.f))
        if s ~= nil and f ~= nil then
            if Joins ~= nil then
                Joins.unheard[originSlot] = nil
            end
            local at = serverChkAt(s, f)
            if at.done then
                return -- freeze judged evidence against late duplicate packets
            end
            local hash = math.tointeger(tonumber(payload.h))
            if hash == nil then
                return
            end
            at[originSlot] = hash
            if payload.auto == 1 and payload.rt ~= nil and EventSync and payload.rt == EventSync.runToken then
                at.auto = at.auto or {}
                at.auto[originSlot] = true
            elseif at.auto then
                at.auto[originSlot] = nil
            end
            at.sus = at.sus or {}
            at.sus[originSlot] = payload.x == 1
            at.detail = at.detail or {}
            at.detail[originSlot] = { t = payload.t, p = payload.p, r = payload.r }
            at.detail[originSlot].b = payload.b -- bombs, ropes, health (module.judgeSupplies)
            at.detail[originSlot].m = payload.m -- gold (module.judgeGold)
            at.detail[originSlot].w = payload.w -- where they are, exactly (module.judgePlaces)
            at.detail[originSlot].g = payload.g -- everything else, counted (module.judgeWorld)
            at.detail[originSlot].c = payload.c -- dead, cursed, poisoned, holding (module.judgeTakes)
            judgeServerPositions(s, f)
        end
        return
    end
    local key = math.floor(tonumber(payload.s) or 0) .. ":" .. math.floor(tonumber(payload.f) or 0)
    local entry = checksums[key] or {}
    checksums[key] = entry
    entry.theirs = math.floor(tonumber(payload.h) or 0)
    entry.theirsDetail = { t = payload.t, p = payload.p, r = payload.r, b = payload.b }
    if entry.mine ~= nil then
        compareChecksums(key, entry)
    end
end

-- -------------------------------------------------------------- presentation

--- Every machine's camera follows its OWN spelunker — and when that
--- spelunker is dead, the first living player instead, so nobody stares at
--- their corpse until the next level. Only touched during actual levels:
--- transition and cutscene cameras are the engine's business.
local function cameraTick()
    if not active or not module.hasStarted() or not Network.isInRun() then
        return
    end
    local levelState = get_local_state()
    if levelState.screen ~= SCREEN.LEVEL then
        return
    end
    if levelState.loading ~= FADE.NONE then
        -- the level is ending: hand the engine a front-layer camera for the
        -- transition. Vanilla can never end a level with the camera in the
        -- back layer (its transition drags everyone to the front first), and
        -- leaving it there while the level tears down is asking for trouble.
        pcall(function()
            if levelState.camera_layer ~= LAYER.FRONT then
                levelState.camera_layer = LAYER.FRONT
            end
        end)
        return
    end
    -- SafePlayer: this line threw "attempt to index a number value" when the
    -- engine returned a NUMBER, which passes the `== nil` test below. Only this
    -- site and pollBackLayerLights are wrapped; see the note there.
    local focus = SafePlayer(myCoopIndex, false)
    if focus == nil or (focus.health ~= nil and focus.health <= 0) then
        for coopIndex = 1, 4 do
            local ns = coopSlots[coopIndex]
            -- never fall back onto a departed player: their spelunker is hidden
            -- and weightless, so the camera would drift off to an empty spot
            if ns == nil or goneSlots[ns] == nil then
                local player = get_player(coopIndex, false)
                if player ~= nil and (player.health == nil or player.health > 0) then
                    focus = player
                    break
                end
            end
        end
    end
    if focus ~= nil then
        levelState.camera.focused_entity_uid = focus.uid
        -- render whatever layer our spelunker is in (camera-layer control is
        -- ours for the session), so anyone can take a back-layer door alone
        pcall(function()
            if levelState.camera_layer ~= focus.layer then
                levelState.camera_layer = focus.layer
            end
        end)
    end
end

local lastResendMs = 0

--- True once the lockstep sim has been waiting on a peer's inputs long enough to
--- warrant the on-screen "waiting for players" notice (menuUI draws it in the
--- lobby-plaque style). Matches the 1s threshold the stall's recovery uses.
--- @return boolean
function module.isStalled()
    return active and stallStartMs ~= nil and (get_ms() - stallStartMs) > 1000
end

--- True while a floor that generated differently from the host is being resynced
--- — menuUI draws a small top-right plaque for it (see drawResyncNotice).
--- @return boolean
function module.floorDesyncActive()
    return active and get_ms() < floorDesyncUntil
end

-- Helpers for the two reads the name-tag loop protects, each of which used to be a
-- `pcall(function() ... end)` — an allocation per remote player per display frame.
-- They live HERE, above guiTick, and that placement is the whole point: put below
-- it, as they first were, the names inside guiTick resolve as GLOBALS and come back
-- nil. `measureName` then threw on every frame a remote player was on screen, and
-- `readCameraLayer` failed silently inside its pcall so name tags stopped being
-- filtered by layer. Same shape as the shim bug that registered a callback above
-- its own declaration and handed Playlunky a nil.

--- @return integer
local function readCameraLayer()
    return get_local_state().camera_layer
end

--- Measured text width per name string. draw_text_size is a pure function of the
--- text and the font, and a name is fixed for the run, so this was re-measuring the
--- same string every display frame. Keyed by the string itself, so a rename simply
--- measures once more.
local nameWidth = {}

--- The name tags' text size: the API's documented default (what size 0 drew),
--- stated outright and used for both the measuring and the drawing, so the width
--- measured is the width drawn.
local NAME_SIZE = 18

--- `draw_text_size` is a GLOBAL in the script API (width, then height). This used
--- to call it as a method of the draw context, which has no such method: every call
--- failed, and every tag was drawn starting at the player instead of centred over
--- them. menuUI's measureText had the same bug.
--- @param name string
--- @return number
local function measureName(name)
    local cached = nameWidth[name]
    if cached ~= nil then
        return cached
    end
    local ok, w = pcall(draw_text_size, NAME_SIZE, name)
    if not ok or type(w) ~= "number" then
        return 0 -- no measurement: draw from the raw position
    end
    w = math.abs(w)
    nameWidth[name] = w
    return w
end

-- ------------------------------------------------- a mod's own book on the server's game (dev136)
--
-- A mod can hold the game for a screen of its own, by the loading pause while nothing loads (modUiPause, above). If that is a menu,
-- the players' buttons drive it on every game (menuSyncTick). But a book that each player closes for themselves, such as a story
-- that a tutorial tells in the journal at the start of a floor, stood open on the server's game for good, because nobody sits there.
-- That game was still heard, so it stayed the run's world host without deciding anything, and the players waited for it at every door.
module.book = {
    PAST = 10,      -- frames: every player is further than this, so they have closed theirs
    OUT_MS = 5000,  -- held for this long after that, the server's game steps out of the run
    pastMs = nil,
}

--- The server's game: does every player play that far ahead of the frame on which this game is held?
--- @param frames integer
--- @return boolean
function module.leftBehind(frames)
    local s, f = seq, offset
    if not engaged then
        s, f = seq + 1, 0 -- the floor has not begun here
    end
    local anybody = false
    for _, netSlot in pairs(coopSlots) do
        if goneSlots[netSlot] == nil then
            local at, theirs = remoteLastSeq[netSlot], inputBuf[netSlot] and inputBuf[netSlot][s]
            -- (standing on a frame, a game has sent its input for INPUT_DELAY more)
            if at == nil or at < s or at == s and (theirs == nil or theirs[f + INPUT_DELAY + frames] == nil) then
                return false
            end
            anybody = true
        end
    end
    return anybody
end

--- The server's game, once for each picture: closes a book that a mod has opened in the journal, as the journal's own button does.
--- If it is none, or does not go, and all the players have closed theirs, this game leaves the run to them before they are at the door.
function module.pollOwnBook()
    local st, book = get_local_state(), module.book
    if (st.pause & 2) == 0 or st.loading ~= FADE.NONE then
        book.pastMs = nil
        return
    end
    local ui = JournalUI()
    if ui ~= nil and ui.state == 2 then -- open, and no page of it is turning
        ui.state, ui.fade_timer = 5, 15
    end
    if not module.leftBehind(book.PAST) or menuQueue[1] ~= nil or menuHold > 0 then
        book.pastMs = nil -- (or it is a menu, and what the players have pressed in it is still being done here)
        return
    end
    book.pastMs = book.pastMs or get_ms()
    if get_ms() - book.pastMs > book.OUT_MS then
        book.pastMs = nil
        stepOut("a mod's own screen stands open there, and nobody is there to close it")
    end
end

--- Name tags over the other players, and a stall notice when waiting.
--- @param ctx GuiDrawContext
local function guiTick(ctx)
    if not active or not Network.isInRun() then
        return
    end
    if observer then
        SafeCall("inputSync:pollOwnBook", module.pollOwnBook)
    end
    -- Proof-of-life for crash attribution: a crash whose last log line is a
    -- heartbeat (rather than an unmatched '>>') did NOT happen in our code.
    if DesyncLog ~= nil then
        DesyncLog.heartbeat()
    end
    -- Arming the shared cursor for a mod's own menu is counted in RENDER frames,
    -- because that is the clock the mod's input cooldown counts on and it is the
    -- one that differs between machines (see MENU_ARM_FRAMES).
    if menuSyncOn then
        menuFrames, module.menuDrawnMs = menuFrames + 1, module.menuMs
    end
    -- redundant resend keepalive, throttled in real time (GUI frames run at
    -- display rate, which is uncapped on borderless fullscreen)
    local now = get_ms()
    if now - lastResendMs >= RESEND_INTERVAL_MS then
        lastResendMs = now
        sendRecentInputs()
    end
    if observer and engaged then
        -- still alive while held, stalled or loading-adjacent: say so
        if now - serverLink.beaconMs >= serverLink.BEACON_IDLE_MS then
            sendServerBeacon()
        end
        -- Stuck: stalled this long on a frame no player will send again, because they
        -- have moved on (a later screen) or are well past it here, and the relay did
        -- not have it either. Holding the world host's role forever would leave the
        -- players' floors unchecked for the rest of the run: step out instead.
        if stallStartMs ~= nil and now - stallStartMs > serverLink.STUCK_MS then
            local slot = serverLink.awaitSlot
            local perSeq = slot ~= nil and inputBuf[slot] ~= nil and inputBuf[slot][seq] or nil
            local past = false
            if perSeq ~= nil then
                for f in pairs(perSeq) do
                    if f > offset + REDUNDANCY then
                        past = true
                        break
                    end
                end
            end
            if past or module.stallDesyncRole() == "behind" then
                stepOut(string.format("it was stuck for %d s on inputs that never came",
                    (now - stallStartMs) // 1000))
            end
        end
    end
    if stallStartMs ~= nil and get_ms() - stallStartMs > 1000 then
        -- the on-screen notice is drawn by menuUI (in the lobby plaque style) off
        -- module.isStalled(); here we only handle recovery
        -- a stall against a live peer on a different sequence is a hard
        -- desync (they took a door we never saw): ask for a floor resync
        -- instead of hanging forever on "waiting for all players"
        if module.stallDesyncRole() ~= nil and EventSync ~= nil
            and EventSync.requestFloorResync ~= nil then
            EventSync.requestFloorResync()
        end
    end
    if get_local_state().screen ~= SCREEN.LEVEL then
        return
    end
    -- type-checked, not just nil-checked: this is the only thing guiTick indexes
    -- that comes from off the wire (run_start's slot->name map), and indexing it
    -- when it is not a table is exactly the "attempt to index a number value"
    -- this callback was seen to throw
    local names = Network.playerNames
    if type(names) ~= "table" then
        names = {}
    end
    local shownLayer = nil
    local okLayer, layer = pcall(readCameraLayer)
    if okLayer then
        shownLayer = layer
    end
    for coopIndex, netSlot in pairs(coopSlots) do
        -- skip a departed player: their spelunker is hidden, so a name tag
        -- floating over the empty spot would just be confusing
        if coopIndex ~= myCoopIndex and goneSlots[netSlot] == nil then
            local player = get_player(coopIndex, false)
            if player ~= nil and (shownLayer == nil or player.layer == shownLayer) then
                local name = names[tostring(netSlot)] or ("Player " .. netSlot)
                -- centered over the spelunker's head, hugging it closely
                local sx, sy = screen_position(player.x, player.y + 0.85)
                local width = measureName(name)
                ctx:draw_text(sx - width / 2, sy, NAME_SIZE, name, rgba(255, 255, 255, 200))
            end
        end
    end
end

--- Blank a departed player's row from the co-op HUD. Their entity still exists
--- (we only hid its sprite), so the engine keeps drawing its HUD row; every HUD
--- frame we fade that player's element to zero — `hud.data.players[slot].opacity`
--- is the field the game itself uses for the per-player HUD fade — and disable
--- its inventory slot. We modify the `hud` the render is about to use (passed to
--- the callback). Purely cosmetic and per-machine local — never touches the sim.
--- @param hud Hud
local function hideGoneHud(hud)
    if not active or not Network.isInRun() then
        return
    end
    -- also runs while nothing is gone but a row is still blanked, so a returning
    -- player gets their row back
    if next(goneSlots) == nil and next(hudBlanked) == nil then
        return
    end
    pcall(function()
        if hud == nil then
            hud = get_hud()
        end
        local data = hud ~= nil and hud.data or nil
        if data == nil then
            return
        end
        for coopIndex, netSlot in pairs(coopSlots) do
            if goneSlots[netSlot] ~= nil then
                -- `opacity` alone left FRAGMENTS: the API documents it as
                -- "Background will be drawn if this is not 0.5", i.e. it controls
                -- the row's BACKGROUND, not its contents -- so the departed
                -- player's hearts, bombs and ropes kept drawing over an empty
                -- slot. Zero the counts the row renders as well.
                if data.players ~= nil and data.players[coopIndex] ~= nil then
                    local row = data.players[coopIndex]
                    row.opacity = 0
                    row.health = 0
                    row.bombs = 0
                    row.ropes = 0
                end
                if data.inventory ~= nil and data.inventory[coopIndex] ~= nil then
                    data.inventory[coopIndex].enabled = false
                end
                hudBlanked[coopIndex] = true
            elseif hudBlanked[coopIndex] ~= nil then
                -- back in the room: hand the row back. `enabled` is ours to undo --
                -- the engine does not re-enable a slot we switched off, so without
                -- this a rejoining player had no inventory row at all.
                if data.inventory ~= nil and data.inventory[coopIndex] ~= nil then
                    data.inventory[coopIndex].enabled = true
                end
                hudBlanked[coopIndex] = nil
            end
        end
    end)
end

--- Hide departed players the instant a new floor is generated, BEFORE it fades
--- in. The engine rebuilds the party from the roster each level, so a gone
--- player is re-spawned visible; without this early hide they flash into view
--- for the frames before the sim's per-tick hide re-applies. Deterministic-safe:
--- the flags are re-asserted every sim tick anyway, and this only runs before
--- the first tick, so no machine's physics can diverge. Not for one who left on the
--- screen just behind us, or after the word to load this floor again (dev134), where another
--- machine may not have heard of it yet (pastCutoff): there they stay until the frame from
--- which they are gone everywhere. Else they stand higher here than where they fell meanwhile.
local function hideGoneOnNewLevel()
    if not active or not Network.isInRun() or next(goneSlots) == nil then
        return
    end
    for coopIndex = 1, 4 do
        local netSlot = coopSlots[coopIndex]
        local gone = netSlot ~= nil and goneSlots[netSlot] or nil
        -- the gate engages later: seq and offset are still where that screen ended
        if gone ~= nil and (gone.seq < seq and gone.again ~= seq or gone.seq == seq and engagedScreen == SCREEN.LEVEL
            and gone.upto + 1 < offset) then
            local player = get_player(coopIndex, false)
            if player ~= nil then
                hidePlayerEntity(player, netSlot)
            end
        end
    end
end

-- The white flag the engine flies over the co-op LEADER, the player its camera
-- follows (local co-op; Modded Online plays every machine as one). nil on an API
-- that does not name it.
local LEADER_FLAG = ENT_TYPE.FX_LEADER_FLAG

--- Is this leader flag flying over a departed player? It rides on its holder as an
--- overlay, like the indicators and the powerups the engine files beside it; one
--- that is not attached to anything belongs to whoever it floats over.
--- @param flag Entity
--- @param goneUids table<integer, boolean>
--- @return boolean
local function flagOverGone(flag, goneUids)
    local owner = flag.overlay
    if owner ~= nil then
        -- up the chain, in case it rides on something the player carries
        for _ = 1, 4 do
            if owner == nil then
                return false
            end
            if goneUids[owner.uid] == true then
                return true
            end
            owner = owner.overlay
        end
        return false
    end
    local fx, fy, fl = get_position(flag.uid)
    local nearest, best = nil, nil
    for coopIndex = 1, 4 do
        local player = get_player(coopIndex, false)
        if player ~= nil then
            local px, py, pl = get_position(player.uid)
            if pl == fl then
                local d = (px - fx) * (px - fx) + (py - fy) * (py - fy)
                if best == nil or d < best then
                    nearest, best = player.uid, d
                end
            end
        end
    end
    return nearest ~= nil and goneUids[nearest] == true
end

--- The engine shows an off-screen indicator (a floating character bubble +
--- arrow) for every co-op player who is off the edge of the screen. A departed
--- player that stays in the party (a middle/leading slot the contiguous roster
--- can't cut, e.g. the host leaving while a friend plays on) is hidden and
--- frozen off-screen, so its indicator lingers. Hide the indicator FX attached
--- to any gone player every frame. These are cosmetic, camera-derived, per-
--- machine entities, so hiding them never touches the shared simulation.
---
--- And the leader's white flag (dev85). The engine hands it on only when its holder
--- DIES, and a departed spelunker is kept alive, hidden where it was: so when the
--- leader crashed or left, the flag stayed behind, flying over nothing at the spot
--- they were last -- the "white flag where they crashed" the players reported. It is
--- hidden there, and hidden altogether once one player is left: a party of one is a
--- single-player game, which has no flag.
local function hideGoneIndicators()
    if not active or not Network.isInRun() or next(goneSlots) == nil then
        return
    end
    local goneUids = {}
    local any = false
    for coopIndex = 1, 4 do
        local netSlot = coopSlots[coopIndex]
        if netSlot ~= nil and goneSlots[netSlot] ~= nil then
            local player = get_player(coopIndex, false)
            if player ~= nil then
                goneUids[player.uid] = true
                any = true
            end
        end
    end
    local alone = module.activePlayers() <= 1
    if LEADER_FLAG ~= nil and (any or alone) then
        pcall(function()
            for _, uid in ipairs(get_entities_by_type(LEADER_FLAG)) do
                local flag = get_entity(uid)
                if flag ~= nil then
                    local okOver, over = pcall(flagOverGone, flag, goneUids)
                    if alone or (okOver and over) then
                        flag.flags = set_flag(flag.flags, ENT_FLAG.INVISIBLE)
                    end
                end
            end
        end)
    end
    if not any then
        return
    end
    pcall(function()
        local fx = get_entities_by_type(ENT_TYPE.FX_PLAYERINDICATOR,
            ENT_TYPE.FX_PLAYERINDICATORPORTRAIT)
        for _, uid in ipairs(fx) do
            local ent = get_entity(uid)
            if ent ~= nil then
                -- hide it if it points at a gone player directly, or if it's the
                -- portrait mounted on such an indicator (its overlay/parent)
                local hide = false
                pcall(function()
                    if ent.attached_to ~= nil and goneUids[ent.attached_to] then
                        hide = true
                    end
                end)
                if not hide then
                    pcall(function()
                        local parent = ent.overlay
                        if parent ~= nil and parent.attached_to ~= nil
                            and goneUids[parent.attached_to] then
                            hide = true
                        end
                    end)
                end
                if hide then
                    ent.flags = set_flag(ent.flags, ENT_FLAG.INVISIBLE)
                end
            end
        end
    end)
end

--- The unreliable world channel carries traffic that must never be able to block
--- a reliable event: the position checksum (detection), and a REDUNDANT copy of
--- the host's per-floor seed — the reliable levelseed can head-of-line-stall a
--- client into generating a floor from its own drifted seed, so the host also
--- pushes it here where nothing can stall (see eventSync pollRebroadcastSeed).
--- Dispatch by `k`.
--- @param slot integer
--- @param data any
local function onWorldMsg(slot, data)
    if type(data) ~= "table" then
        return
    end
    if data.k == "chk" then
        onChecksum(data, slot)
    elseif data.k == "fix" then
        SafeCall("inputSync:onFix", module.onFix, data, slot)
    elseif data.k == "sup" then
        SafeCall("inputSync:onSupplies", module.onSupplies, data, slot)
    elseif data.k == "gold" then
        SafeCall("inputSync:onGold", module.onGold, data, slot)
    elseif data.k == "put" then
        SafeCall("inputSync:onPut", module.onPut, data, slot)
    elseif data.k == "apart" then
        SafeCall("inputSync:onApart", module.onApart, data, slot)
    elseif data.k == "ask" then
        SafeCall("inputSync:onWorldAsk", module.onWorldAsk, data, slot)
    elseif data.k == "ans" then
        SafeCall("inputSync:onWorldAnswer", module.onWorldAnswer, data, slot)
    elseif data.k == "mend" then
        SafeCall("inputSync:onMend", module.onMend, data, slot)
    elseif data.k == "lend" then
        SafeCall("inputSync:onLend", module.onLend, data, slot)
    elseif data.k == "take" then
        SafeCall("inputSync:onTake", module.onTake, data, slot)
    elseif data.k == "want" then
        SafeCall("inputSync:onWant", module.onWant, data, slot)
    elseif data.k == "have" then
        SafeCall("inputSync:onHave", module.onHave, data, slot)
    elseif data.k == "out" then
        SafeCall("inputSync:onOut", module.onOut, data, slot)
    elseif data.k == "sv" then
        onServerBeacon(slot, data)
    elseif data.k == "seed" then
        if EventSync ~= nil and EventSync.applyHostSeed ~= nil then
            EventSync.applyHostSeed(data, slot)
        end
    end
end

--- Phase 2, a player: the simulation server says our spelunkers moved differently from
--- its own, and what they were at the frame it judged (module.sendFix). Taken with
--- rollback (mo_rollback.on, and its self-test passed here): back to our checkpoint of
--- that frame, the server's values in, and forward again to where we are. What cannot
--- be put right in place, or a floor that keeps needing it, is resynced instead.
--- Without rollback the spelunkers alone are put where the server has them, where that
--- can be done (module.placeFrom), and the rest is said in the log.
--- @param d table
--- @param originSlot integer
function module.onFix(d, originSlot)
    if observer or not active or originSlot ~= serverSlot() then
        return -- only the simulation server corrects anyone
    end
    local s, f = math.tointeger(tonumber(d.s)), math.tointeger(tonumber(d.f))
    if s == nil or f == nil or s ~= seq or type(d.p) ~= "table" or type(d.to) ~= "table" then
        return -- another screen's, or not one this build wrote
    end
    if EventSync ~= nil and EventSync.sameRun ~= nil and not EventSync.sameRun(d.r) then
        return
    end
    local mine = false
    for _, slot in ipairs(d.to) do
        mine = mine or math.tointeger(tonumber(slot)) == Network.slot
    end
    if not mine or serverLink.fixSeen[f] or (module.takenSince ~= nil and module.takenSince(f)) then
        return
    end
    serverLink.fixSeen[f] = true
    local lines, structural = module.describeCore(myCore[f], d.p)
    if DesyncLog ~= nil and DesyncLog.event ~= nil then
        DesyncLog.event("CORRECTION from the server for %d:%d (we are at %d): %s", s, f, offset,
            #lines > 0 and table.concat(lines, "; ") or "nothing differs in our record")
    end
    if Rollback ~= nil and Rollback.suspect ~= nil and Rollback.suspect() then
        -- dev104: a drill came back different on this floor, and the server, which drills
        -- nothing, says our spelunkers went another way since: the world the drill left
        -- is not the room's after all. The floor comes back from the server's.
        if DesyncLog ~= nil and DesyncLog.event ~= nil then
            DesyncLog.event("  a drill came back different on this floor: resyncing the floor"
                .. " from the server's")
        end
        if Rollback.clearSuspect ~= nil then
            Rollback.clearSuspect()
        end
        if EventSync ~= nil and EventSync.requestFloorRegen ~= nil then
            SafeCall("inputSync:fixRegen", EventSync.requestFloorRegen)
        end
        return
    end
    local enabled, why = false, "rollback is not loaded"
    if Rollback ~= nil and Rollback.correctionEnabled ~= nil then
        enabled, why = Rollback.correctionEnabled()
    end
    if not enabled then
        -- dev119: put where the server has them, without a replay
        if module.placeFrom ~= nil then
            local placed, whyNot = SafeCall("inputSync:placeFrom", module.placeFrom, d, f)
            if placed then
                return
            end
            if whyNot ~= nil and DesyncLog ~= nil and DesyncLog.event ~= nil then
                DesyncLog.event("  not placed: %s", whyNot)
            end
        end
        -- A player without a usable replay can still get the party back
        -- together. Never use an old correction after the next sample, or
        -- send another request on this screen. The host still applies its
        -- normal restart, floor and rate limits.
        if d.auto == 1 and Network.config and Network.config.autoFloorResync == true
            and EventSync and d.r ~= nil and d.r == EventSync.runToken and #d.to == 1
            and myCore[f] and #lines > 0 and f <= offset and offset - f < module.CHECK_EVERY
            and not serverLink.fixSeen.auto and not module.rollbackVeto()
            and EventSync.requestFloorRegen then
            serverLink.fixSeen.auto = true
            if DesyncLog and DesyncLog.event then
                DesyncLog.event("AUTO RESYNC FLOOR at %d:%d: three checks confirmed by the room", s, f)
            end
            SafeCall("inputSync:autoResync", EventSync.requestFloorRegen, s, f)
            return
        end
        if DesyncLog ~= nil and DesyncLog.event ~= nil then
            DesyncLog.event("  not taken: %s", tostring(why))
        end
        return
    end
    local function regen(reason)
        if DesyncLog ~= nil and DesyncLog.event ~= nil then
            DesyncLog.event("  not made in place (%s): resyncing the floor", reason)
        end
        if EventSync ~= nil and EventSync.requestFloorRegen ~= nil then
            SafeCall("inputSync:fixRegen", EventSync.requestFloorRegen)
        end
    end
    -- Room BSKU's first correction would have moved p1 three tiles right
    -- and one up, onto another layout. A position check AND the initial
    -- entity fingerprint disagree: putting coordinates into that world is
    -- unsafe. The fingerprint alone still never asks for a warp.
    if floorMismatchSeq == s then
        regen("this floor generated differently from the server's")
        return
    end
    if structural ~= nil then
        regen(structural)
        return
    end
    serverLink.fixes = serverLink.fixes + 1
    if serverLink.fixes > module.MAX_FIXES then
        regen(string.format("the %d corrections on this floor did not hold", serverLink.fixes - 1))
        return
    end
    local theirs = d.p
    Rollback.request({
        kind = "correct", seq = s, fixAt = f,
        fix = function() module.applyCore(theirs) end,
        failed = regen,
        -- dev108: a spelunker the server has, gone once the correction is made. Room
        -- MHFA's second correction on 2-2 put spelunker 1 five tiles up, where it stood
        -- on the server; ten frames on it was not there at all on this machine, where
        -- something else was in that place. A world that takes a spelunker for being
        -- put where the server has it differs from the server's by more than its
        -- spelunkers, and the next correction can only do the same: the floor comes
        -- back from the server's now. (MHFA got there two seconds later, by way of a
        -- drill that failed and a position check, with rollback switched off.)
        after = function(ok)
            if not ok then
                return -- `failed` has it
            end
            for coopIndex = 1, 4 do
                local e = theirs[tostring(coopIndex)]
                if type(e) == "table" and not module.isBody(e) and get_player(coopIndex, false) == nil then
                    regen(string.format("spelunker %d, which the server has, is gone from this"
                        .. " world once corrected", coopIndex))
                    return
                end
            end
        end,
    })
end
module.MAX_FIXES = 3 -- corrections one floor may take before it is resynced instead

--- What a rollback (src/rollback.lua) keeps of the gate, and puts back at a load: the
--- frame it is on, and what it has done to departed players' spelunkers (their kit
--- dropped, their entity hidden -- engine state the load puts back, so our record of it
--- has to go back too). The rest is fact (the inputs) or set afresh every frame.
--- @return table
function module.rollbackState()
    local dropped, hidden = {}, {}
    for k, v in pairs(droppedKit) do
        dropped[k] = v
    end
    for k, v in pairs(hiddenSlots) do
        hidden[k] = v
    end
    return { seq = seq, offset = offset, dropped = dropped, hidden = hidden }
end

--- @param st table
function module.setRollbackState(st)
    if type(st) ~= "table" or st.seq ~= seq then
        return -- another screen's: rollback.lua never goes back across one
    end
    offset = st.offset
    heldNow = false -- (no save is made of a frame that the gate holds, but a replay can begin in one)
    droppedKit, hiddenSlots = {}, {}
    for k, v in pairs(st.dropped or {}) do
        droppedKit[k] = v
    end
    for k, v in pairs(st.hidden or {}) do
        hiddenSlots[k] = v
    end
end

--- Why this frame cannot be a checkpoint (nil: it can).
--- @return string?
function module.rollbackVeto()
    if not active or not engaged then
        return "the gate is not engaged"
    end
    if engagedScreen ~= SCREEN.LEVEL then
        return "not on a level"
    end
    if menuSyncOn or modUiPauseWas then
        return "a mod's menu is open"
    end
    if awaitLoadBoundary then
        return "a warp is on its way"
    end
    return nil
end

Network.onState(onRemoteInputs)
Network.onWorld(onWorldMsg)
Network.onServerMessage("fill", onFill)
Network.onServerMessage("own", module.onOwn)
Network.onEvent("worldchk", onWorldChk)
Network.onEvent("menu", module.onMenuEvent)
Network.onEvent("modstate", onModState)

-- -------------------------------------------------- one decision per update
--
-- The engine runs a script's PRE_UPDATE callbacks in its own hash order, and a
-- hosted mod's are in that order with the gate. Until dev78 one that came BEFORE the
-- gate read `heldNow` as the last update left it: it ran on the first frame of every
-- stall and skipped the frame the world moved again, and it read the input slots
-- before the gate had put the agreed inputs in them -- this machine's own pad in
-- slot 1. Which of the mod's callbacks come first depends on their ids, and the ids
-- are not the same on two machines: room VOYY's host registered one more callback
-- than the peer while the first floor loaded, and every id after it was shifted.
--
-- So the gate now runs once per update, for whichever caller reaches it first: its
-- own callback, or one of a hosted mod's PRE_UPDATE callbacks (modHost wraps them in
-- module.gateFirst). Everyone in the update then sees the same decision, with the
-- agreed inputs already in the slots -- which is how the mod's PRE_UPDATE code sees
-- them when it runs alone, after the engine has read the pad.
--
-- An update ends at POST_UPDATE, or BLOCKED_UPDATE when the gate held it. Should
-- neither come, a caller that already ran in this update starts the next one: each
-- callback runs once per update, so meeting one again means a new update began.
local gatePass = { n = 0, open = false, hold = false }
local gateToken = {}

--- The gate itself, once: this update's decision. Sets heldNow.
--- @return boolean held
local function runGate()
    if DesyncLog ~= nil then
        DesyncLog.frameMark("preUpdate")
    end
    -- Normalise to EXACTLY `true` or no value at all. This hook takes an
    -- optional boolean (true = skip the sim tick), and forwarding SafeCall's
    -- result raw meant whatever preUpdate happened to return -- or an explicit
    -- nil from SafeCall's failure path -- went straight into that conversion.
    -- Playlunky logged `Mod: fyi.modded-online / Error: Unexpected return type
    -- from function...` with no accompanying Lua error of ours, i.e. it rejected
    -- a value we RETURNED rather than anything that threw. This is the only
    -- callback we forward a return through, so it is the only candidate.
    local hold = SafeCall("inputSync:preUpdate", preUpdate)
    -- every frame, held or not, before anything else can ask (see heldFrame)
    heldNow = hold == true
    if DesyncLog ~= nil then
        DesyncLog.frameDone("preUpdate")
    end
    return heldNow
end

--- This update's gate decision, running the gate if nobody has yet.
--- @param token table # one per caller: { n = the update it last asked in }
--- @return boolean held
local function decidePass(token)
    if not gatePass.open or token.n == gatePass.n then
        gatePass.n = gatePass.n + 1
        gatePass.open = true
        gatePass.hold = false -- should the gate throw, the tick proceeds, as it always has
        gatePass.hold = runGate()
    end
    token.n = gatePass.n
    return gatePass.hold
end

--- Wrap a hosted mod's PRE_UPDATE callback so the gate has decided this update
--- before the mod's code runs (see "one decision per update" above). The callback's
--- own return is forwarded untouched: a mod that blocks the update still does.
--- @param fn function
--- @return function
function module.gateFirst(fn)
    local token = {}
    return function(...)
        decidePass(token)
        return fn(...)
    end
end

local function closeGatePass()
    gatePass.open = false
end

--- One of ours for an event whose hosted callbacks are ordered in a room: a head of
--- the pass, before every one of the mod's (a tail, after them all, with `tail`).
--- See "the order hosted callbacks run in" in determinism.lua. Without Determinism,
--- set_callback.
--- @param event any
--- @param name string
--- @param fn function
--- @param tail boolean?
--- @return any
function module.ordered(event, name, fn, tail)
    local det = rawget(_G, "Determinism")
    if det ~= nil and type(det.head) == "function" and type(det.tail) == "function" then
        if tail then
            return det.tail(event, name, fn)
        end
        return det.head(event, name, fn)
    end
    return set_callback(fn, event)
end

-- Global infrastructure callbacks: no-ops unless a networked run is active.
--
-- The gate is the first head of PRE_UPDATE (module.ordered): in a pass with a hosted
-- mod's PRE_UPDATE callbacks it runs before any of them, wherever the engine keeps
-- it, as gateFirst already made it do when the engine reached one of theirs first.
module.ordered(ON.PRE_UPDATE, "inputSync:gate", function()
    -- The resend keepalive, which normally lives in guiTick (ON.GUIFRAME).
    --
    -- It has to run from here as well. While the lockstep gate is holding, our own
    -- `myRecorded` stops advancing, so the ONLY thing putting our inputs back on the
    -- wire is that keepalive -- and hosting a content mod has been observed to take
    -- our GUIFRAME callbacks out entirely (see the watchdog in netCore). When that
    -- happens neither machine resends, so neither can ever unblock the other, and a
    -- recoverable stall becomes a permanent freeze. Same throttle, so on a healthy
    -- frame this is a no-op that the timer swallows.
    if active and Network.isInRun() then
        local resendNow = get_ms()
        if resendNow - lastResendMs >= RESEND_INTERVAL_MS then
            lastResendMs = resendNow
            SafeCall("inputSync:resendFromPreUpdate", sendRecentInputs)
        end
    end
    -- the gate, unless a hosted PRE_UPDATE callback the engine reached first has
    -- already run it for this update (see "one decision per update")
    if decidePass(gateToken) then
        return true
    end
    -- anything else: return NOTHING (not nil) and let the tick proceed
end)
-- ...and where an update ends: after the sim ticked, or instead of it
if ON.POST_UPDATE ~= nil then
    set_callback(closeGatePass, ON.POST_UPDATE)
end
if ON.BLOCKED_UPDATE ~= nil then
    set_callback(closeGatePass, ON.BLOCKED_UPDATE)
end
--- What ON.GAMEFRAME runs of ours here: a head of the ordered pass (module.ordered),
--- so in a room hosting a mod it runs before the mod's callbacks for it and for
--- ON.FRAME, and a rollback replay (src/rollback.lua) runs it in that
--- same place, once a replayed frame (Determinism.replayPass). As a callback of its own
--- the engine ran it wherever its hash map put it, and a replay after the mod's.
function module.gameframeTick()
    if DesyncLog ~= nil then
        DesyncLog.frameMark("gameframe:camera+hideGone")
    end
    SafeCall("inputSync:cameraTick", cameraTick)
    SafeCall("inputSync:hideGoneIndicators", hideGoneIndicators)
    SafeCall("inputSync:restoreReturnedPlayers", restoreReturnedPlayers)
    if DesyncLog ~= nil then
        DesyncLog.frameDone("gameframe:camera+hideGone")
    end
end
-- in the pass, as module.ordered decides: without Determinism a callback of its own,
-- which a replay runs itself (rollback.lua's gameframePass asks this)
module.gameframeOrdered = rawget(_G, "Determinism") ~= nil and type(Determinism.head) == "function"
    and type(Determinism.tail) == "function"
module.ordered(ON.GAMEFRAME, "inputSync:gameframe", function()
    if not module.gameframeOrdered and Rollback ~= nil and Rollback.resimulating == true then
        return -- the replay runs it, at the replayed frame's turn
    end
    module.gameframeTick()
end)
-- One player's own pause menu: down before anything that a hosted mod or we do at the end of an update,
-- and up again after the last of it.
if ON.POST_UPDATE ~= nil then
    module.ordered(ON.PRE_UPDATE, "inputSync:ownMenu", function() module.ownMenu.hidden = false end)
    module.ordered(ON.POST_UPDATE, "inputSync:ownMenu", module.ownMenu.hide)
    module.ordered(ON.GAMEFRAME, "inputSync:ownMenu", module.ownMenu.show, true)
    set_callback(function() module.ownMenu.show() end, ON.GUIFRAME) -- (should there have been no ON.GAMEFRAME)
end
if ON.POST_UPDATE ~= nil then
    -- a tail: after everything a hosted mod rolls in its own POST_UPDATE callbacks
    module.ordered(ON.POST_UPDATE, "inputSync:dice", function()
        SafeCall("inputSync:noteDraws", module.noteDraws)
    end, true)
end
set_callback(function(ctx)
    if DesyncLog ~= nil then
        DesyncLog.frameMark("guiframe:guiTick")
    end
    SafeCall("inputSync:guiTick", guiTick, ctx)
    if DesyncLog ~= nil then
        DesyncLog.frameDone("guiframe:guiTick")
    end
end, ON.GUIFRAME)
-- The co-op HUD draws every player's inventory row; blank a departed player's
-- right before it renders (the callback hands us the hud to modify). Guarded in
-- case this Overlunky build lacks the hook.
if ON.RENDER_PRE_HUD ~= nil then
    set_callback(function(_, hud)
        if DesyncLog ~= nil then
            DesyncLog.frameMark("renderPreHud:hideGoneHud")
        end
        SafeCall("inputSync:hideGoneHud", hideGoneHud, hud)
        if DesyncLog ~= nil then
            DesyncLog.frameDone("renderPreHud:hideGoneHud")
        end
    end, ON.RENDER_PRE_HUD)
end
-- Re-hide departed players the moment each floor is generated, before it fades
-- in, so they never flash into view at the start of a level.
if ON.POST_UPDATE ~= nil then
    set_callback(function()
        if DesyncLog ~= nil then
            DesyncLog.frameDone("engineUpdate")
        end
        -- after the update consumed the party's menu input, before the journal and
        -- pause menu read theirs (see MENU_SHIFT)
        if menuRestorePending then
            SafeCall("inputSync:restoreDeviceMenu", restoreDeviceMenu)
        end
    end, ON.POST_UPDATE)
end
if ON.POST_LEVEL_GENERATION ~= nil then
    set_callback(function()
        SafeCall("inputSync:hideGoneOnNewLevel", hideGoneOnNewLevel)
    end, ON.POST_LEVEL_GENERATION)
end

InputSync = module
return module
