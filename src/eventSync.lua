--- Modded Online — run lifecycle for lockstep co-op.
---
--- Flow: hosting or joining connects to the room and immediately launches
--- the game's own play flow — each player picks their character in the
--- vanilla character select and lands in their local base camp. Arriving in
--- camp marks the player READY (with their chosen character). The run
--- starts when the HOST walks into the camp's main door; everyone else's
--- door refuses entry. The server then broadcasts the seed and the full
--- character roster, and every machine warps into the same 1-1 where the
--- lockstep gate (src/inputSync.lua) takes over.

local module = {}

local runActive = false
--- @type integer[]? # exact seed to force on every level generation until the
--- run's (or a resync warp's) first level actually ENGAGES — kept alive across
--- overlapping loads so a stray in-flight load can't consume it early
local pendingRunSeed = nil
--- @type table<string, integer>? # slot -> chosen character, fixed at run start
local rosterChars = nil
local launchedPlayFlow = false -- play_adventure() fired for this lobby visit
local sentReady = false        -- ready announced for this camp visit
local announceLobbyReady       -- fwd: defined after onScreenChange, called by it
local startRequested = false   -- host: door start requested once
local doorHookPending = false  -- camp reached, main door not hooked yet
local myReady = false          -- public lobby: our ready state, toggled at the door
local lastReadyToggleMs = 0    -- debounce for the public door ready toggle
local lastAutoStartMs = 0      -- public lobby: throttle the host's auto-start
local mainDoorUid = nil        -- camp main exit entity (inert online; used for ready detection)
-- Every camp door we made inert this visit: uid -> {world, level, theme} for a
-- SHORTCUT door, or false for the main exit (a normal 1-1 start).
local campDoors = {}
-- the door WE are readied at ({w,l,t}), or nil for the main exit
local myReadyDest = nil
local doorReadyHeld = false    -- was the door input held last frame (rising-edge ready press)

-- Per-level seed rebase. The adventure seed evolves deterministically with each
-- level's generation, so a mid-floor desync (a mod drawing RNG differently on
-- one machine) makes the seed — and therefore every following floor — diverge.
-- To bound that: the fixed world host broadcasts its adventure seed after it
-- generates each level, and every other client re-applies that seed just before
-- generating the NEXT level. So a desync only corrupts the floor it happened on;
-- the next floor is regenerated from the host's authoritative seed and everyone
-- snaps back onto the same world. When already in sync the host's seed equals a
-- client's own, so it's a harmless no-op.
--
-- levelOrdinal counts levels the lockstep gate has ENGAGED this run (not raw
-- generations: an instant restart or resync warp can generate a level twice on
-- one machine but only ever engages it once, and engagement happens at the
-- identical simulation state everywhere). It keys which broadcast seed belongs
-- to which upcoming level, guarding against late/stale packets.
local levelOrdinal = 0
local hostSeeds = {}   -- ordinal -> { first, second } captured from the world host

-- Floor resync. When worlds hard-diverge, one machine takes the exit door in
-- ITS world while the others never see that: the machines end up on different
-- input sequences and deadlock on "Waiting for other players". Recovery: the
-- world host broadcasts a floor_warp (destination + the seed that generates it
-- + an agreed fresh sequence number) through the ordered event channel, and
-- every machine — host included — warps into an identical generation of it.
-- The destination is always the floor PAST the stuck one (the ahead machine
-- reports where its exit led): regenerating the stuck floor proved to be a
-- trap, because the player-state divergence that caused the desync survives
-- the regeneration and immediately re-desyncs the same floor, forever.
local currentFloorSeed = nil   -- seed captured just before this floor generated
local currentFloorOrd = 0      -- levelOrdinal at that same moment
local currentFloor = nil       -- { w, l, t } of the floor being played
local nextFloorSeed = nil      -- evolved seed after this floor generated (= next floor's)
local pendingWarp = nil        -- floor_warp payload waiting for loading to end
local pendingStateSync = nil   -- host's run/player snapshot riding that warp
--- last world index we asked the content mod to adopt, so a snapshot applied at
--- both PRE_LOAD_SCREEN and PRE_LEVEL_GENERATION only logs the handoff once
local lastResyncMs = 0         -- rate limit for requesting/broadcasting resyncs
local digestResyncStreak = 0   -- consecutive per-floor-digest resyncs w/o a clean floor
local MAX_DIGEST_RESYNCS = 2   -- after this, stop auto-warping and leave the notice up
local digestResyncTimes = {}   -- get_ms of recent digest resyncs (circuit-breaker window)
local digestGaveUp = false     -- too many resyncs: an unhealable divergence, stop warping
local DIGEST_GIVEUP_WINDOW = 300000 -- 5 min
local DIGEST_GIVEUP_COUNT = 6  -- >this many resyncs in the window = a persistent desync
local moneyBaseline = {}       -- coopIndex -> money at this floor's engage (per-floor money reconcile)
local moneyBaselineSeq = -1    -- lockstep seq the baseline belongs to (ignore stale packets)
local trackedMoney = {}        -- coopIndex -> last live money seen IN a level; survives the
                               -- transition (where the live player is gone and the inventory
                               -- struct is a STALE floor-start value) so a snapshot taken there
                               -- carries the money earned on the floor just finished

-- Instant-restart plumbing. QUEST reset flag bit (QUEST_FLAG.RESET).
local QUEST_RESET = 1

local suppressWarpUntil = 0    -- our own warps also raise the reset flag: ignore them
-- Set ONLY while a camp warp WE issued is in flight. The death-screen restart
-- guard used to ask "is the pending destination the camp?", but the ENGINE's own
-- post-death transition heads for the camp too, so that question answered "yes"
-- for an ordinary death and the guard let the local Quick Restart through -- every
-- machine then reloaded on its own seed and the party split into separate runs.
local campWarpUntil = 0
local awaitingRestartUntil = 0 -- host asked the server to restart; run_start is coming
-- The seed the world host publishes for the NEXT floor, captured at THIS floor's
-- post-generation and tagged with the ordinal it generates. Kept separate from
-- nextFloorSeed (which the join/resync paths reuse and which therefore survives
-- across floors) so it can NEVER be stale: publishing a previous floor's seed
-- would be worse than publishing none.
-- forward declaration: onRunStart is defined ABOVE the implementation but must be
-- able to call it (see the run_start call site for why that call site is required)
local applyFreshRunReset
local floorSeedForOrd = nil    -- { ord = integer, seed = { integer, integer } }
local publishedSeedOrd = nil   -- highest ordinal already broadcast (idempotence)
local restartNonce = nil       -- id of the pending restart request (resent until answered)
local restartResendMs = 0
-- Mid-run instant restart is a VOTE (a lone non-host restart used to crash by
-- redirecting the level load to the camp). Pressing it cancels the local
-- restart and casts a vote; the run only restarts once every present player has
-- voted, via the host's run_start (which reloads all machines together).
local RESTART_VOTE_TTL = 20000 -- an incomplete vote expires after this
local restartVotes = {}        -- netSlot -> true (who has voted this round)
local restartVoted = false     -- have WE voted this round (one cast per round)
local restartVoteDeadline = nil -- get_ms() by which the vote must complete
local unhandledRestartNoticeMs = 0
local restartProbeMs = 0       -- rate-limit for the restart decision probe
local lobbyRestartAttempts = 0 -- bounded retries for a restart pressed outside a run -- rate-limit for the "restart NOT intercepted" notice
-- while this window is open we keep squashing the restart's fade each frame, in
-- case the engine re-drives it for a frame or two after the flag is cleared
local restartSuppressUntil = 0
local restartSeenNoticeMs = 0  -- rate limit for the "restart flag SEEN" probe
local runEndedNoticeMs = nil   -- server says the run ended but we're still playing
local myPickedChar = nil       -- character from the last REAL character select
local menuSinceMs = nil        -- lobby member idling on the main menu since (get_ms)
-- client party wipe: hold the death screen and ask the host for a floor
-- rescue until this deadline; only then declare the run over locally
local deathRecoveryUntil = nil
local deathResendMs = 0
-- After a whole-party death (real wipe OR End Adventure) we soft-leave to the
-- lobby immediately, then wait to see whether the room reopens (everyone died
-- => a real wipe, we stay to restart together) or keeps running for the others
-- (a solo End Adventure => we leave the room entirely). Set to get_ms() when the
-- decision is pending; pollGiveUpLeave resolves it.
local decideLeaveAtMs = nil
local GIVEUP_DECIDE_MS = 3000

-- -------------------------------------------------------------- helpers

local function myChosenChar()
    local select = get_local_state().items.player_select[1]
    local char = select ~= nil and select.character or 0
    if type(char) ~= "number" or char < 194 or char > 216 then
        char = 194 -- Ana, if the pick is unreadable
    end
    return math.floor(char)
end

--- A camp door's destination as a short comparable label ("2-1", "4-1", ...).
--- nil/absent means the MAIN EXIT, which is its own label and not "1-1".
---
--- The main exit used to share the "1-1" label with any door leading there, on the
--- reasoning that both start the run at 1-1 so they are the same choice. They are
--- not: hdmod's tutorial door leads to 1-1 and starts the TUTORIAL. Merging them
--- let one player ready at the tutorial door and another at the main exit while
--- everyoneSameDest said they agreed, and made pressing the main exit while readied
--- at the tutorial door read as un-readying (same label) instead of moving the vote.
--- @param dest integer[]?
--- @return string
local function destLabel(dest)
    if type(dest) ~= "table" or dest[1] == nil then
        return "main"
    end
    return string.format("%d-%d", math.floor(dest[1]), math.floor(dest[2] or 1))
end

--- PUBLIC lobby: everyone has to be readied at the SAME camp door. Without this
--- one player could ready at the main exit and another at a shortcut, and the
--- run would begin in a different world for different people.
--- @return boolean
local function everyoneSameDest()
    local want = nil
    for _, player in ipairs(Network.lobbyPlayers) do
        local label = destLabel(player.dest)
        if want == nil then
            want = label
        elseif want ~= label then
            return false
        end
    end
    return true
end

local function everyoneReady()
    local players = Network.lobbyPlayers
    if #players == 0 then
        return false
    end
    for _, player in ipairs(players) do
        if not player.ready then
            return false
        end
    end
    return true
end

--- Every warp this mod performs goes through here, and is DEFERRED until no
--- load fade is in flight: warp() while another screen load is mid-flight
--- tears the level down around the load — a native crash, and the prime
--- suspect for "crashed right when the run ended elsewhere". warp() also
--- raises the same QUEST reset flag an instant restart does, so the flag
--- suppression happens at execution time, not at booking time.
local pendingMoWarp = nil

--- @param run string? # a run begins with it: "camp" if everybody comes from there, else "again"
--- @param clk any # where the hosted mods' count of frames goes with it, on every game (Determinism.clockTo)
local function moWarp(world, level, theme, run, clk)
    pendingMoWarp = { w = world, l = level, t = theme, run = run, clk = clk }
end

local function pollMoWarp()
    if pendingMoWarp == nil then
        return
    end
    if get_local_state().loading ~= FADE.NONE then
        return -- wait out the in-flight load, then warp
    end
    local dest = pendingMoWarp
    pendingMoWarp = nil
    if SaveShare ~= nil then
        SafeCall("saveShare:atOurWarp", SaveShare.atOurWarp) -- (what the mods are on, after a load that was waited for)
    end
    suppressWarpUntil = get_ms() + 3000
    if dest.t == THEME.BASE_CAMP then
        -- stamp the provenance the death-screen guard needs: THIS camp trip is ours
        campWarpUntil = get_ms() + 3000
    elseif Determinism ~= nil and Determinism.clockTo ~= nil then
        SafeCall("determinism:clockTo", Determinism.clockTo, dest.clk, dest.run and "a run begins" or "into a floor of the run")
    end
    warp(dest.w, dest.l, dest.t)
    local state = get_local_state()
    dest.screen, dest.raised = state.screen_next, state.quest_flags & QUEST_RESET ~= 0
    module.ownWarp = dest
    -- A warp out of the camp raises that flag, and the hosted mods hear by it that a run begins (ON.RESET). One from a floor or the death screen does
    -- not. Until dev135 only the mods of those who had pressed Instant Restart heard of it then, each at their own press. So we raise it until they
    -- have heard it (holdForTheMods), and suppressRestartFade takes it down again.
    if dest.run then
        dest.tells, dest.updates, dest.waits = "not yet", 0, 0
        state.quest_flags = state.quest_flags | QUEST_RESET
    end
end

--- A run begins with a warp of ours, and the hosted mods have not heard of it yet. The scripts are told at the end of an update, and only if the flag is
--- still up then. Overlunky's warp sets no time for the fade, so it may be that the floor is loaded in the very next update, which takes the flag down.
--- So that one is held: the scripts are told at the end of it all the same.
--- @return boolean? # true: the game is to wait for this update (inputSync's gate)
function module.holdForTheMods()
    local own = module.ownWarp
    if own == nil or own.updates == nil or own.through then
        return nil
    end
    own.updates = own.updates + 1
    if own.tells ~= "not yet" or own.waits >= 3 then -- (never for long, should they not be told)
        return nil
    end
    own.waits = own.waits + 1
    return true
end

--- Is our last warp still on its way, and still wanted? One into a run is for as long as this game is in one, and one to the camp for as long as it is in none.
--- @return boolean
function module.warpIsUnderWay()
    local own = module.ownWarp
    return pendingMoWarp == nil and own ~= nil and not own.through and Network.isInRun() == (own.t ~= THEME.BASE_CAMP)
end

--- ...and has some script called it off? HDmod lets the floor fade in (`state.loading = FADE.IN`) as the player closes its book, and that is written over the fade of
--- our warp, on that game alone. So the fade goes on where it was, before the game has seen anything of it if we can. (applyPendingWarp waits until the book is closed. The
--- start of a run can't: in a menu that all have in common nobody can press anything once their run is over.) Until dev135 that game began the new run on the old floor, and
--- whoever was on their way to the camp stayed where they were for good.
--- @param state StateMemory
function module.carryOn(state)
    if not module.warpIsUnderWay() or state.loading == FADE.OUT or state.loading == FADE.LOAD then
        return
    end
    local own = module.ownWarp
    if own.again == nil and DesyncLog ~= nil then
        DesyncLog.event("our own warp to %s-%s was called off by some script (screen=%s loading=%s). It goes on",
            tostring(own.w), tostring(own.l), tostring(state.screen), tostring(state.loading))
    end
    own.again = true
    module.keepOurWay(state)
    state.loading = FADE.OUT
end

--- Whether the reset flag may still be our own warp's: until its screen is loaded and the flag
--- has been seen down. From then on whatever raises it is a press. Until dev129 it was taken for
--- ours for three seconds, and who pressed Instant Restart right after a floor had begun went to
--- 1-1 alone, without a vote. (And how long the way there takes nobody can say: a book can stand before it, or this game hangs.)
--- @param state StateMemory
--- @return boolean
function module.warpIsOurs(state)
    if module.warpIsUnderWay() then
        return true
    elseif get_ms() >= suppressWarpUntil then
        return false
    end
    local own = module.ownWarp
    if own ~= nil and own.through and state.quest_flags & QUEST_RESET == 0
        and (state.loading == FADE.NONE or state.loading == FADE.IN) then
        suppressWarpUntil = 0
        return false
    end
    return true
end

--- Is this game on its way to a floor of the run by a warp of our own, or about to be? A press does not take that back.
--- @return boolean
function module.onOurWay()
    local own = pendingMoWarp or module.ownWarp
    return Network.isInRun() and own ~= nil and not own.through and own.t ~= THEME.BASE_CAMP
end

--- Has this game got to a floor of the run by a warp of our own, and is no other one booked? The run has its first frame here only when that
--- floor has faded in (`InputSync.hasStarted`).
--- @return boolean
function module.hasGotThere()
    local own = module.ownWarp
    return pendingMoWarp == nil and own ~= nil and own.through == true and own.t ~= THEME.BASE_CAMP
end

--- Where the game is on its way to: the screen, world, level and theme.
--- @param state StateMemory
--- @return integer[]
function module.headingFor(state)
    return { state.screen_next, state.world_next, state.level_next, state.theme_next }
end

--- Is the load that is under way, or about to come, that of our last warp? One to a floor of a run that is over for us by now may have been called off by some
--- script, and nobody sees to it that that one goes on.
--- @return boolean
function module.loadIsOurs()
    local own = module.ownWarp
    return own ~= nil and not own.through and (own.run ~= nil or own.t == THEME.BASE_CAMP or Network.isInRun() or get_ms() < suppressWarpUntil)
end

--- The load of our own warp is here. (A warp waits for any other load to be over.)
function module.isThrough()
    local own = module.ownWarp
    if own ~= nil then
        own.through, own.tells = true, nil
    end
end

--- @param state StateMemory
--- @param to integer[] # as headingFor says it
function module.goTo(state, to)
    state.screen_next, state.world_next, state.level_next, state.theme_next = table.unpack(to)
end

--- Is that a way of the player's own, which we leave alone in the fade of a warp of ours? The main menu and the title are, as at any other time. So is the camp if
--- the run is over for them that we were to lead them into. They were led onto its first floor then, in no run, and stayed there.
--- @param screen integer
--- @return boolean
function module.isTheirWay(screen)
    local own = module.ownWarp
    return screen == SCREEN.MENU or screen == SCREEN.TITLE
        or screen == SCREEN.CAMP and own ~= nil and own.run ~= nil and not Network.isInRun()
end

--- A warp of our own goes where it was to go, or to the floor that a mod has rolled for as it heard of the load (afterTheMods).
--- @param state StateMemory
function module.keepOurWay(state)
    local own = module.ownWarp
    if not module.isTheirWay(state.screen_next) then
        module.goTo(state, own.to or { own.screen, own.w, own.l, own.t })
    end
end

--- Something was pressed while the screen was fading out for a warp of our own, or the hosted mods have heard that a run begins again.
--- @param state StateMemory
function module.warpGoesOn(state)
    state.quest_flags = state.quest_flags & ~QUEST_RESET
    module.keepOurWay(state)
end

--- Where this machine is, in the terms a run start names it (dev89): "level" in a
--- run (or on a floor out of one), "death" on the death screen a party wipe leaves,
--- "camp" in the camp, "other" anywhere else. A room's simulation server only takes
--- a run that starts from the screen it is on (run_start's `from`, see
--- module.serverSitsOut and the relay's sim_fit): what Spelunky 2.5 does with a floor
--- also depends on where the game has been. Room MQWI's server went from its death
--- screen to the camp while the players Quick-Restarted from theirs, and built 1-2
--- differently from the same seed and the same inputs.
---
--- `ahead`: during a screen load, the screen being loaded -- where a warp booked now
--- runs from, since moWarp waits the load out. Without it, the screen still showing:
--- a player's Quick Restart on the death screen starts a load to a floor, and we
--- cancel that load.
--- @param ahead boolean?
--- @return "camp"|"death"|"level"|"other"
function module.screenClass(ahead)
    if runActive or Network.isInRun() then
        return "level"
    end
    local state = get_local_state()
    local screen = state.screen
    if ahead and state.loading ~= FADE.NONE then
        screen = state.screen_next
    end
    if screen == SCREEN.CAMP then
        return "camp"
    elseif screen == SCREEN.DEATH then
        return "death"
    elseif screen == SCREEN.LEVEL or screen == SCREEN.TRANSITION then
        return "level"
    end
    return "other"
end

--- What somebody is told who asks for a run while one is on without them.
--- @return string
function module.runIsOn()
    local joins, ready = Network.roomJoins, false
    for _, player in ipairs(Network.lobbyPlayers) do
        ready = ready or player.slot == Network.slot and player.ready == true
    end
    -- (in a private room, and with the run we were in, the camp is enough: announceLobbyReady. And what we have said is heard in a moment)
    local comes = not ready and (myReady or Network.backFromRun == true or not Network.isPublicRoom())
    if type(joins) ~= "table" then -- (nobody comes into this one)
        return (ready or comes) and "A run is on. You're in the next one" or "A run is on. Enter a door to be in the next one"
    end
    for _, slot in ipairs(joins) do
        comes = comes or slot == Network.slot
    end
    return comes and "A run is on. You come in at its next door"
        or ready and "A run is on. You're in the next one"
        or "A run is on. Enter a door to come into it"
end

--- Is a run on that this game has no part in, and never had? (The one that we have died in or left is none of those. On the others' games it
--- may go on for a moment.)
--- @return boolean
function module.runWithoutUs()
    return Network.roomStarted == true and not Network.isInRun() and (Network.otherRun ~= nil or Network.inputEpoch == nil)
end

module.withoutUsMs = nil -- since when it is so where we are (get_ms). 0: we have been told

--- Say so, and go to the camp: that is where one comes in from. Whoever is on the death screen had their part in the run before, and is ready
--- there as after a lost connection.
function module.tellRunIsOn()
    local state = get_local_state()
    -- (whoever has pressed Quick Restart has that load ahead of them, and it is called off)
    local screen = state.loading ~= FADE.NONE and state.screen_next == SCREEN.CAMP and SCREEN.CAMP or state.screen
    if screen == SCREEN.DEATH then
        Network.backFromRun = true
    end
    module.withoutUsMs = 0
    toast(module.runIsOn())
    if screen ~= SCREEN.CAMP then
        moWarp(1, 1, THEME.BASE_CAMP)
    end
end

--- The others are in a run without us: our line was gone as it began (the relay's gone_quiet), or we have come into the room since, or are back
--- in it. We are told once. Not right away: the start may be on its way, with us in it, and so may be what says who can come in. Nor when we
--- are on our way into it already.
function module.pollRunWithoutUs()
    if Network.isServer() or Network.phase ~= Network.PHASE.LOBBY or not module.runWithoutUs() then
        module.withoutUsMs = nil
        return
    end
    local state, since = get_local_state(), module.withoutUsMs
    if since == 0 then
        return
    elseif Joins ~= nil and Joins.epoch ~= nil or state.loading ~= FADE.NONE
        or state.screen ~= SCREEN.DEATH and state.screen ~= SCREEN.CAMP then
        module.withoutUsMs = nil
    elseif since == nil then
        module.withoutUsMs = get_ms()
    elseif get_ms() - since >= 2000 then
        module.tellRunIsOn()
    end
end

--- The character the given network slot picked for this run (ENT_TYPE).
--- @param netSlot integer
--- @return integer?
function module.characterFor(netSlot)
    if rosterChars == nil then
        return nil
    end
    local char = rosterChars[tostring(netSlot)]
    return char ~= nil and math.floor(char) or nil
end

--- Reset all per-run state (shared by every way a run can end).
--- @param reason string? why the run is ending, recorded in the log. `run end`
--- with no reason cost a full debugging round: the log showed the run being torn
--- down immediately before a stray level generation, with nothing to say which of
--- the five teardown paths did it.
local function clearRunState(reason)
    if runActive and DesyncLog ~= nil then
        DesyncLog.event("run ending: %s", tostring(reason or "unspecified"))
    end
    runActive = false
    if module.resetTransition ~= nil then
        module.resetTransition()
    end
    module.doorSeedOrdinal = nil
    Network.serverFloors = false
    Network.serverGear = false
    Network.serverSupplies = false
    if House ~= nil then
        House.over() -- their own pet and save again
    end
    -- ...and forget which camp door this run began at. The adapters that recognised
    -- it re-apply their state on every generation while levelOrdinal is 0, so a hit
    -- left behind here would put the NEXT run into hdmod's tutorial -- this bug
    -- again with the sign flipped.
    if ModHost ~= nil and ModHost.forgetStartDoor ~= nil then
        pcall(ModHost.forgetStartDoor)
    end
    pendingRunSeed = nil
    rosterChars = nil
    hostSeeds = {}
    levelOrdinal = 0
    launchedPlayFlow = false
    sentReady = false
    startRequested = false
    myReady = false
    doorHookPending = false
    mainDoorUid = nil
    campDoors = {}
    myReadyDest = nil
    doorReadyHeld = false
    currentFloorSeed = nil
    currentFloor = nil
    nextFloorSeed = nil
    pendingWarp = nil
    pendingStateSync = nil
    lastResyncMs = 0
    digestResyncStreak = 0
    digestResyncTimes = {}
    digestGaveUp = false
    awaitingRestartUntil = 0
    floorSeedForOrd = nil
    publishedSeedOrd = nil
    restartNonce = nil
    restartVotes = {}
    restartVoteDeadline = nil
    restartVoted = false
    restartSuppressUntil = 0
    runEndedNoticeMs = nil
    menuSinceMs = nil
    deathRecoveryUntil = nil
    pendingMoWarp = nil
    moneyBaseline = {}
    moneyBaselineSeq = -1
    trackedMoney = {}
    if Joins ~= nil then
        Joins.reset() -- who was to come into it, or was on the way into it here
    end
end

-- -------------------------------------------------------------- state sync

--- Host-authoritative snapshot riding a floor_warp: the run counters that
--- shape future floors (level count, shopkeeper aggro, Kali) plus every
--- player's inventory. The engine rebuilds spelunkers at level load from
--- state.items.player_inventory, so syncing THAT (rather than performing
--- surgery on live entities) makes everyone spawn with identical health,
--- bombs, ropes, money, powerups, held item and mount — and, critically,
--- keeps entity uids deterministic (a held shotgun spawning on one machine
--- but not another would fork the uid sequence and re-desync instantly).
--- Every field is pcall-guarded so an API difference degrades that field
--- instead of the whole snapshot; identical degradation on every machine
--- keeps it deterministic regardless.
--- @param withRunFlags boolean? # include quest/presence flags. A floor that is sent
---   again because it came out differently needs them (see broadcastFloorWarp). In the
---   recovery from a stall everybody has them already, so that leaves them out — it was
---   proven without these, and overriding them there risks perturbing it.
local function captureStateSync(withRunFlags)
    local state = get_local_state()
    local snap = { meta = {}, pl = {} }
    pcall(function()
        snap.meta.lc = state.level_count
        snap.meta.tt = state.time_total
        snap.meta.tl = state.time_last_level -- whoever is sent past a door has not got it (dev131)
        snap.meta.sa = state.shoppie_aggro
        snap.meta.sn = state.shoppie_aggro_next
        snap.meta.ma = state.merchant_aggro
        snap.meta.kf = state.kali_favor
        snap.meta.ks = state.kali_status
        snap.meta.ka = state.kali_altars_destroyed
        -- run-progress flags that DRIVE generation (which quest NPCs / special
        -- rooms have appeared, presence of outposts etc.). ONLY where a floor came out
        -- differently, never for a stall (see the note above).
        if withRunFlags then
            snap.meta.qf = state.quest_flags
            snap.meta.pf = state.presence_flags
            snap.meta.sh = state.money_shop_total
        end
    end)
    local coopSlots = Network.coopSlots or {}
    for coopIndex = 1, 4 do
        if coopSlots[coopIndex] ~= nil then
            local entry = {}
            pcall(function()
                local inv = state.items.player_inventory[coopIndex]
                entry.hp = inv.health
                entry.bo = inv.bombs
                entry.ro = inv.ropes
                -- prefer the last live money we tracked over the struct: at a
                -- transition the struct is a stale floor-start value (missing the
                -- floor just finished). The live override below still wins when a
                -- live player is present (in-level resync).
                -- Never in a level: what was tracked of somebody who died on an earlier
                -- floor is in collected_money_total by now, and would count twice (dev129).
                entry.mo = state.screen ~= SCREEN.LEVEL and trackedMoney[coopIndex] or inv.money
                if withRunFlags then
                    entry.ct = inv.collected_money_total -- what they found on the floors before
                end
                entry.po = inv.poison_tick_timer
                -- coffin revival ORDER: unsynced, two machines can revive DIFFERENT
                -- slots from the same coffin (see normalizeCoffinTargets)
                entry.td = inv.time_of_death
                entry.cu = inv.cursed and 1 or 0
                entry.eb = inv.elixir_buff
                entry.kb = inv.kapala_blood_amount
                entry.hi = inv.held_item
                entry.hm = inv.held_item_metadata
                entry.mt = inv.mount_type
                entry.mm = inv.mount_metadata
                local ups = {}
                for k = 1, 30 do
                    ups[k] = math.floor(tonumber(inv.acquired_powerups[k]) or 0)
                end
                entry.up = ups
            end)
            -- the engine only refreshes that snapshot at level boundaries;
            -- the live entity carries what was used or gained since — let it
            -- overrule the stale copy in what is counted. What somebody holds, rides
            -- or wears stays what they came to this floor with: the engine wrote that
            -- itself, and with the live ones a partner in their arms or something on
            -- their back would go in there or be left out (dev129: until then none of
            -- it ever arrived, see elixir_buff in applyStateSync).
            local player = get_player(coopIndex, false)
            if player ~= nil then
                pcall(function() entry.hp = player.health end)
                pcall(function() entry.po = player.poison_tick_timer end)
                pcall(function()
                    entry.bo = player.inventory.bombs
                    entry.ro = player.inventory.ropes
                    entry.mo = player.inventory.money
                end)
            end
            snap.pl[tostring(coopIndex)] = entry
        end
    end
    return snap
end

--- Write the host's snapshot into our run state and player-rebuild data.
--- Runs at PRE_LOAD_SCREEN and PRE_LEVEL_GENERATION (both before players
--- spawn; idempotent) while a resync warp's snapshot is pending.
local function applyStateSync()
    if pendingStateSync == nil then
        return
    end
    local state = get_local_state()
    local meta = pendingStateSync.meta or {}
    pcall(function()
        if meta.lc ~= nil then state.level_count = math.floor(meta.lc) end
        if meta.tt ~= nil then state.time_total = math.floor(meta.tt) end
        if meta.tl ~= nil then state.time_last_level = math.floor(meta.tl) end
        if meta.sa ~= nil then state.shoppie_aggro = math.floor(meta.sa) end
        if meta.sn ~= nil then state.shoppie_aggro_next = math.floor(meta.sn) end
        if meta.ma ~= nil then state.merchant_aggro = math.floor(meta.ma) end
        if meta.kf ~= nil then state.kali_favor = math.floor(meta.kf) end
        if meta.ks ~= nil then state.kali_status = math.floor(meta.ks) end
        if meta.ka ~= nil then state.kali_altars_destroyed = math.floor(meta.ka) end
        -- run-progress flags that drive generation. NEVER carry the RESET bit
        -- (bit 1) — it would trigger a run reset on the next level load.
        if meta.qf ~= nil then state.quest_flags = math.floor(meta.qf) & ~QUEST_RESET end
        if meta.pf ~= nil then state.presence_flags = math.floor(meta.pf) end
        if meta.sh ~= nil then state.money_shop_total = math.floor(meta.sh) end
    end)
    for coopIndex = 1, 4 do
        local entry = (pendingStateSync.pl or {})[tostring(coopIndex)]
        if entry ~= nil then
            pcall(function()
                local inv = state.items.player_inventory[coopIndex]
                if entry.hp ~= nil then
                    -- Sync the host's ACTUAL health, dead included. The host's world
                    -- is authoritative, so a player dead there must be dead here too
                    -- — the old "revive to 4 HP" resurrected legitimately-dead
                    -- players on every resync ("all come back alive"). Aligning to
                    -- the host can't re-desync (both machines end up with the host's
                    -- state); a player who LEFT is handled separately (goneSlots).
                    inv.health = math.floor(entry.hp)
                end
                if entry.bo ~= nil then inv.bombs = math.floor(entry.bo) end
                if entry.ro ~= nil then inv.ropes = math.floor(entry.ro) end
                if entry.mo ~= nil then inv.money = math.floor(entry.mo) end
                if entry.ct ~= nil then inv.collected_money_total = math.floor(entry.ct) end
                if entry.po ~= nil then inv.poison_tick_timer = math.floor(entry.po) end
                if entry.td ~= nil then inv.time_of_death = math.floor(entry.td) end
                if entry.cu ~= nil then inv.cursed = entry.cu == 1 end
                -- true or false. (Until dev129 it was read as a number: that failed, and with it
                -- everything below, so nobody ever got the rest.)
                if entry.eb ~= nil then inv.elixir_buff = entry.eb == true or entry.eb == 1 end
                if entry.kb ~= nil then inv.kapala_blood_amount = math.floor(entry.kb) end
                if entry.hi ~= nil then inv.held_item = math.floor(entry.hi) end
                if entry.hm ~= nil then inv.held_item_metadata = math.floor(entry.hm) end
                if entry.mt ~= nil then inv.mount_type = math.floor(entry.mt) end
                if entry.mm ~= nil then inv.mount_metadata = math.floor(entry.mm) end
                if entry.up ~= nil then
                    for k = 1, 30 do
                        inv.acquired_powerups[k] = math.floor(tonumber(entry.up[k]) or 0)
                    end
                end
            end)
        end
    end
end

--- Keep `player_inventory[].time_of_death` consistent with `.health`.
---
--- The engine picks WHO comes out of a co-op revival coffin from
--- `Inventory.time_of_death` ("set to state.time_total when player dies in coop, to
--- determinate who should be first to re-spawn from coffin"), NOT from health alone
--- — reviving needs health > 0 AND time_of_death == 0 (see the spawn_player docs).
--- Three places here force a slot back to ALIVE by writing `.health` directly:
--- applyStateSync (host snapshot), the fresh-run kit reset and Joins.letIn. None of
--- them cleared time_of_death, so an ALIVE slot stayed a coffin candidate: the next
--- coffin — spawned legitimately for a genuinely dead teammate — got filled with
--- THAT slot's character, and spawn_player on an already-occupied slot "will spawn
--- clone" => a duplicate of a player who is already alive. This is the reported
--- "coffin spawns the alive player" bug, and the wipe-restart makes it certain: the
--- restart sets every slot health=4 and zeroes state.time_total while every slot
--- still carries the DEAD run's time_of_death.
---
--- Only ALIVE slots are touched, so a genuinely dead slot keeps its coffin and is
--- still revived normally. All FOUR slots are covered, not just the roster: an
--- unused slot 3/4 reads health>0 with no entity, so a stale time_of_death there
--- spawns a whole out-of-roster spelunker.
---
--- Deterministic: player_inventory health is synced state the engine does not update
--- mid-level, and this runs at PRE_LEVEL_GENERATION (the point the API documents for
--- editing these fields) before any gameplay tick — so every machine reads the same
--- healths and clears the same slots.
local function normalizeCoffinTargets()
    -- Same scoping as suppressUnlockCoffins: this rewrites engine inventory state
    -- (time_of_death) to steer the engine's coffin-revival choice. Only the mod
    -- that needed the fix gets it; other mods keep the untouched engine behaviour
    -- they were verified working with.
    if not Network.fullTreatmentMod() then
        return
    end
    pcall(function()
        local inv = get_local_state().items.player_inventory
        if inv == nil then
            return
        end
        for coopIndex = 1, 4 do
            local pi = inv[coopIndex]
            if pi ~= nil and pi.health ~= nil and pi.health > 0
                and pi.time_of_death ~= nil and pi.time_of_death ~= 0 then
                pi.time_of_death = 0
            end
        end
    end)
end

-- ------------------------------------------------------ per-floor money sync

-- Money can drift between machines (a mis-synced gold pickup or shop purchase)
-- without ever moving a player's x/y, so the lockstep POSITION checksum never
-- catches it. Each floor we reconcile it: every machine snapshots each player's
-- money at the floor's engage, the world host broadcasts its values, and the
-- others apply the DIFFERENCE to their live money (a delta — so gold grabbed in
-- the first frames of the floor, before the packet arrives, isn't discarded).
-- (moneyBaseline is declared with the other run state up top so clearRunState resets it.)

--- @param coopIndex integer
--- @return integer?
local function readPlayerMoney(coopIndex)
    local money = nil
    pcall(function()
        local player = get_player(coopIndex, false)
        if player ~= nil then
            money = math.floor(player.inventory.money) -- live value
        else
            local inv = get_local_state().items.player_inventory[coopIndex]
            if inv ~= nil then money = math.floor(inv.money) end
        end
    end)
    return money
end

--- Remember each present player's LIVE money every simulated frame while IN a
--- level, so a snapshot taken during a transition (join capture — the live player
--- is gone and the inventory struct is stale) still reflects the floor's earnings.
local function pollTrackMoney()
    if not runActive or not Network.isInRun() then
        return
    end
    if get_local_state().screen ~= SCREEN.LEVEL then
        return -- only a live level has current money; keep the last in-level value
    end
    local coopSlots = Network.coopSlots or {}
    for coopIndex = 1, 4 do
        if coopSlots[coopIndex] ~= nil then
            pcall(function()
                local player = get_player(coopIndex, false)
                if player ~= nil then
                    trackedMoney[coopIndex] = math.floor(player.inventory.money)
                end
            end)
        end
    end
end

--- At every floor's engage: snapshot each player's money (the baseline the host's
--- broadcast is reconciled against) and, if we are the world host, broadcast it.
local function syncFloorMoney()
    if not runActive or not Network.isInRun() then
        return
    end
    local coopSlots = Network.coopSlots or {}
    trackedMoney = {} -- of the floor before. Whoever is dead by now would have it twice (dev129)
    moneyBaseline = {}
    moneyBaselineSeq = InputSync.position() -- this floor's lockstep sequence
    local money = {}
    local any = false
    for coopIndex = 1, 4 do
        if coopSlots[coopIndex] ~= nil then
            local m = readPlayerMoney(coopIndex)
            if m ~= nil then
                moneyBaseline[coopIndex] = m
                money[tostring(coopIndex)] = m
                any = true
            end
        end
    end
    -- (where the relay counts everybody's gold, what most of the games have decides: refv)
    local counted = Network.serverGold and InputSync.judgeSlot ~= nil and InputSync.judgeSlot() == 0
    if any and Network.isWorldHost() and not counted then
        Network.sendEvent("money", { s = moneyBaselineSeq, m = money })
    end
end

--- Non-host: reconcile our money against the world host's floor-start snapshot.
--- @param payload { m: table<string, integer> }
--- @param originSlot integer
local function onMoney(payload, originSlot)
    if originSlot ~= Network.hostSlot() or Network.isWorldHost() then
        return -- only the world host's tally is authoritative; ignore our own echo
    end
    if not runActive or not Network.isInRun() then
        return
    end
    local money = type(payload) == "table" and payload.m or nil
    if type(money) ~= "table" then
        return
    end
    -- only reconcile against OUR current floor's snapshot: a money packet that
    -- arrives after we've left that floor is stale and must be dropped, or its
    -- delta lands on the wrong floor's money
    if math.floor(tonumber(payload.s) or -2) ~= moneyBaselineSeq then
        return
    end
    for coopIndex = 1, 4 do
        local target = money[tostring(coopIndex)]
        local mine = moneyBaseline[coopIndex]
        if target ~= nil and mine ~= nil then
            target = math.floor(tonumber(target) or 0)
            local delta = target - mine
            if delta ~= 0 then
                -- apply the floor-start DIFFERENCE to the live money, so anything
                -- picked up since engage is preserved and both machines converge
                errorf("money desync: player %d floor-start %d vs host %d (%+d) — syncing",
                    coopIndex, mine, target, delta)
                if DesyncLog ~= nil then
                    DesyncLog.event("money reconcile: player %d floor-start %d vs host %d (%+d) — correcting live money",
                        coopIndex, mine, target, delta)
                end
                moneyBaseline[coopIndex] = target
                pcall(function()
                    local player = get_player(coopIndex, false)
                    if player ~= nil then
                        player.inventory.money = math.floor(player.inventory.money) + delta
                    else
                        local inv = get_local_state().items.player_inventory[coopIndex]
                        if inv ~= nil then inv.money = math.floor(inv.money) + delta end
                    end
                end)
            end
        end
    end
end

-- -------------------------------------------------------------- layer doors

-- Vanilla layer travel is a whole-party affair wired to the camera leader
-- (= co-op player 1 = the HOST on every machine): entering a back-layer door
-- runs a transition that drags everyone along. With camera-layer control
-- taken away from the engine (so each machine can render its own player's
-- layer), that transition half-runs into a broken state — the music cut out
-- for the whole lobby and nobody moved. So online, the vanilla enter is
-- swallowed entirely and the entering player (plus mount) is simply moved to
-- the paired door in the other layer. This runs inside the lockstep
-- simulation, so every machine performs the identical move on the identical
-- frame; the other players are not involved at all.

-- door types that travel between layers (the locked quest doors all lead to
-- back-layer rooms too); a missing constant on an older API just drops out
local LAYER_DOOR_TYPES = {}
local LOCKED_LAYER_DOOR = {} -- ENT_TYPE -> true: opens only with a key
local DROP_HELD_DOOR = nil   -- crawl-hole door: entering drops the held item
for _, doorName in ipairs({ "FLOOR_DOOR_LAYER", "FLOOR_DOOR_LAYER_DROP_HELD",
                            "FLOOR_DOOR_LOCKED", "FLOOR_DOOR_LOCKED_PEN" }) do
    pcall(function()
        local entType = ENT_TYPE[doorName]
        if type(entType) == "number" then
            LAYER_DOOR_TYPES[#LAYER_DOOR_TYPES + 1] = entType
            if doorName == "FLOOR_DOOR_LOCKED" or doorName == "FLOOR_DOOR_LOCKED_PEN" then
                LOCKED_LAYER_DOOR[entType] = true
            elseif doorName == "FLOOR_DOOR_LAYER_DROP_HELD" then
                DROP_HELD_DOOR = entType
            end
        end
    end)
end

-- The vanilla enter sequence is driven by the PLAYER's state machine reading
-- the DOOR button — not by the door entity — so no door-side hook can stop
-- it (every hook-based attempt still animated and bounced the traveler
-- back). But this mod owns the input pipeline: the lockstep gate injects
-- every input the simulation consumes. So the DOOR press is simply STRIPPED
-- from the injected input while a player stands at a layer door (the vanilla
-- sequence never begins at all), and the press books our own teleport
-- instead. Both the filter and the teleport are pure functions of synced
-- inputs and synced world state, so every machine does the identical thing
-- on the identical simulated frame.
local INPUT_DOOR = 0x20 -- INPUTS.DOOR
pcall(function()
    if type(INPUTS.DOOR) == "number" then
        INPUT_DOOR = INPUTS.DOOR
    end
end)

-- A layer door can be a SPECIAL transition rather than a plain same-tile layer
-- swap: the Black Market entrance and portals are FLOOR_DOOR_LAYER entities with
-- a co-located LOGICAL marker that makes the vanilla sequence load a whole
-- different area (THEME.BLACK_MARKET is its own level theme). Our interception
-- replaced that with an instant set_layer at the SAME coordinates, which dropped
-- the player into the empty back layer with the HUD still reading 2-2 — the
-- reported "black market took us to a completely empty backlayer". Those doors
-- must run the VANILLA sequence, so they are never intercepted.
-- Deliberately NOT including LOGICAL_DOOR / LOGICAL_DOOR_AMBIENT_SOUND: those sit
-- on ordinary doors too, and excluding them would switch normal layer doors back
-- to the broken-online vanilla transition.
local SPECIAL_DOOR_MARKERS = {}
for _, markerName in ipairs({ "LOGICAL_BLACKMARKET_DOOR", "LOGICAL_PORTAL" }) do
    pcall(function()
        local entType = ENT_TYPE[markerName]
        if type(entType) == "number" then
            SPECIAL_DOOR_MARKERS[#SPECIAL_DOOR_MARKERS + 1] = entType
        end
    end)
end

local layerDoorUids = {}      -- this level's layer doors
local doorHeldLast = {}       -- coopIndex -> DOOR button held on the previous frame
local pendingLayerTravel = {} -- traveler uid -> { at = time_level to flip, drop = leave held item }
local layerPollNoticeAt = 0   -- simulated-frame rate limit for the pending-booking notice
local layerCooldown = {}      -- traveler uid -> no re-travel before (time_level)
local LAYER_COOLDOWN_FRAMES = 30
-- How long a booked travel may wait for a transient fade before we give up on it.
-- Simulated frames, so every machine expires a booking on the same frame.
local LAYER_TRAVEL_STALE_FRAMES = 120

--- What a rollback (src/rollback.lua) keeps of this module and puts back at a load:
--- the layer doors' frame-to-frame state, which the gated input filter books and
--- pollLayerTravel carries out a frame later. Everything else here is kept per floor,
--- or read afresh from the engine every frame.
--- @return table
function module.rollbackState()
    local held, pending, cool = {}, {}, {}
    for k, v in pairs(doorHeldLast) do
        held[k] = v
    end
    for uid, t in pairs(pendingLayerTravel) do
        local copy = {}
        for k, v in pairs(t) do
            copy[k] = v
        end
        pending[uid] = copy
    end
    for uid, v in pairs(layerCooldown) do
        cool[uid] = v
    end
    -- ...and what of this module is declared further down (module.lateRollbackState)
    local late = module.lateRollbackState ~= nil and module.lateRollbackState() or nil
    return { held = held, pending = pending, cool = cool, late = late }
end

--- @param s table
function module.setRollbackState(s)
    -- first, and whatever came back: a load has taken away any engine object made since
    -- the checkpoint, and our references to them go now (module.setLateRollbackState)
    if module.setLateRollbackState ~= nil then
        module.setLateRollbackState(type(s) == "table" and s.late or nil)
    end
    if type(s) ~= "table" then
        return
    end
    doorHeldLast, pendingLayerTravel, layerCooldown = {}, {}, {}
    for k, v in pairs(s.held or {}) do
        doorHeldLast[k] = v
    end
    for uid, t in pairs(s.pending or {}) do
        local copy = {}
        for k, v in pairs(t) do
            copy[k] = v
        end
        pendingLayerTravel[uid] = copy
    end
    for uid, v in pairs(s.cool or {}) do
        layerCooldown[uid] = v
    end
end

--- A layer travel booked and not yet made is a frame not to keep as a checkpoint: it
--- is carried out from GAMEFRAME, and whether a replay's update_state() runs GAMEFRAME
--- is one of the things the rollback self-test measures.
--- @return string?
function module.rollbackVeto()
    if next(pendingLayerTravel) ~= nil then
        return "a layer travel is booked"
    end
    return nil
end
-- OFF-SWITCH for our in-level layer-door travel, by file (the console can't reach
-- our VM). Drop `mo_nolayerdoors.on` in the pack folder to make in-level layer
-- doors INERT — no set_layer, so co-op players can never be SPLIT across the two
-- layers at once. That split (one player in back while the camera on another
-- machine is in front) is the leading suspect for the random one-machine 1-4
-- crash: it is a state vanilla/2.5 never produces, and 2.5's per-entity update
-- runs in the sim tick exactly where the crash lands. This is the decisive test:
-- if the crash stops with this present, our layer doors are the trigger.
-- (Camp/world shortcut doors are unaffected — this is only the in-level layer
-- doors handled by filterGameplayInput.)
local layerDoorsOff = false
-- accept a couple of easy misspellings so a typo can't silently leave the test
-- running with the doors still ON
for _, name in ipairs({ "mo_nolayerdoors.on", "mo_nolayerdors.on", "mo_no_layer_doors.on" }) do
    pcall(function()
        local probe = io.open(PackPath(name), "r")
        if probe ~= nil then
            probe:close()
            layerDoorsOff = true
        end
    end)
end
-- surfaced in the desync-log header (see DesyncLog.init) so a capture always
-- states whether in-level layer doors were disabled for that session
module.layerDoorsDisabled = layerDoorsOff
-- Vanilla grants a brief invincibility window on a back-layer door transition;
-- we travel with Entity:set_layer, which does NOT emulate a door transition, so
-- those i-frames were lost. Re-grant this many frames on ANY layer travel.
-- (uint8 field, so keep well under 255.)
local BACK_LAYER_IFRAMES = 45
-- Local-only cosmetic screen fade over the instant layer swap (mimics vanilla's
-- door transition). Wall-clock ms via get_ms(); a render effect only.
local LAYER_FADE_MS = 740
local LAYER_FADE_MAX_ALPHA = 230
local layerFadeUntil = 0 -- get_ms() until which the local fade overlay draws
-- Suppress the engine's character-UNLOCK coffin during networked runs (see
-- suppressUnlockCoffins). RE-INSTALLED EVERY FLOOR: 2.5 calls force_custom_theme
-- per level, which swaps state.theme_info for a per-world CustomTheme, so a hook
-- memoized per theme id would silently sit on a stale object and stop suppressing.
--
-- THE ID BELONGS TO THE OBJECT, NOT TO THE SCRIPT. `ti:set_pre_coffin` returns a
-- VIRTUAL-HOOK id, counted by the engine's hook registry -- a completely separate
-- namespace from the CallbackIds `set_callback` hands out. Releasing it with
-- `clear_callback(id)` therefore did not touch the coffin hook at all: it looked
-- that number up in the SCRIPT-CALLBACK table and deleted whichever of OUR
-- registered callbacks happened to hold the same number. Silently, with no Lua
-- error, once per floor. The capture reads exactly like that -- `>> preLoadScreen`
-- stops appearing after 1-2, `>> postLevelGeneration` after 1-3, and by 1-4 the
-- ON.GAMEFRAME callback that executes layer travel is gone too, so every layer
-- door logged `layer-travel BOOKED` and nothing ever ran the flip: THE BACK LAYER
-- WAS UNREACHABLE. A virtual hook is released through the object it was installed
-- on (`ThemeInfo:clear_virtual`), so the object is kept alongside the id and
-- clear_callback is never used on one of these again.
local coffinHook = nil            -- { theme = ThemeInfo, id = hook id } while installed
local coffinReleaseWarned = false -- the "cannot release" notice: one line, not one per floor

local function scanLayerDoors()
    layerDoorUids = {}
    if #LAYER_DOOR_TYPES == 0 then
        return
    end
    pcall(function()
        layerDoorUids = get_entities_by(LAYER_DOOR_TYPES, MASK.FLOOR, LAYER.BOTH)
    end)
end

--- The layer door the player is standing at, if any. The range must cover
--- the engine's own door-interaction range with margin: any DOOR press that
--- the engine would accept but this check misses reaches the vanilla layer
--- transition — which is broken online (it half-runs, replays the enter
--- animation and drags the camera) — so err on the wide side.
--- @param player any
--- @return any?
--- Does this door lead somewhere else (black market / portal / an ExitDoor with
--- its own target) rather than simply swapping layers in place? Such a door must
--- keep its vanilla behaviour — see SPECIAL_DOOR_MARKERS.
--- @param door any
--- @return boolean
local function isSpecialTransitionDoor(door)
    -- an ExitDoor carrying an explicit world/level/theme target (`special_door`
    -- is documented as "use provided world/level/theme"). pcall'd because plain
    -- Doors have no such field.
    local special = false
    pcall(function() special = door.special_door == true end)
    if special then
        return true
    end
    if #SPECIAL_DOOR_MARKERS == 0 then
        return false
    end
    -- ...or a logical marker sitting on the same tile that turns entering this
    -- door into an area transition
    local marked = false
    pcall(function()
        local found = get_entities_at(SPECIAL_DOOR_MARKERS, MASK.LOGICAL,
            door.x, door.y, door.layer, 1.0)
        marked = found ~= nil and #found > 0
    end)
    return marked
end

local function overlappingLayerDoor(player)
    for _, uid in ipairs(layerDoorUids) do
        local door = get_entity(uid)
        if door ~= nil and door.layer == player.layer
            and math.abs(door.x - player.x) < 0.9
            and math.abs(door.y - player.y) < 0.8 then
            return door
        end
    end
    return nil
end

--- The door's twin on the given layer: layer doors come in same-tile pairs,
--- one entity per layer (mods often pair a locked front door with a PLAIN
--- layer door as its back side, so lock state must be read off the twin).
--- @param door any
--- @param layer integer
--- @return any?
local function doorTwin(door, layer)
    for _, uid in ipairs(layerDoorUids) do
        local other = get_entity(uid)
        if other ~= nil and other.layer == layer and other.uid ~= door.uid
            and math.abs(other.x - door.x) < 0.5
            and math.abs(other.y - door.y) < 0.5 then
            return other
        end
    end
    return nil
end

--- @param door any? # nil counts as not locked
--- @return boolean
local function doorIsLocked(door)
    if door == nil then
        return false
    end
    local lockedType = false
    pcall(function() lockedType = LOCKED_LAYER_DOOR[door.type.id] == true end)
    if not lockedType then
        return false
    end
    local unlocked = false
    pcall(function() unlocked = door.unlocked == true end)
    return not unlocked
end

local function unlockDoor(door)
    pcall(function() door.unlocked = true end)
    pcall(function() door:unlock(true) end)
end

--- Whether a layer door opens for this player, replicating the vanilla lock
--- rules our input interception bypasses: plain layer doors always open;
--- locked doors need the door already unlocked, a key in hand (consumed,
--- like vanilla) or the skeleton key pickup (kept). The keyhole is on the
--- FRONT: a door pair that is still locked NEVER opens from inside the back
--- layer, keys or not. Pure function of synced state, so every machine
--- decides identically.
--- @param door any
--- @param player any
--- @return boolean
local function layerDoorEnterable(door, player)
    if door.layer == LAYER.BACK then
        -- the lock guarding a pair may live on either entity (mods pair a
        -- locked front door with a plain back-side door): check both
        return not doorIsLocked(door)
            and not doorIsLocked(doorTwin(door, LAYER.FRONT))
    end
    if not doorIsLocked(door) then
        return true
    end
    local unlocked = false
    pcall(function()
        -- has_powerup checks the POWERUP type the pickup grants, not the pickup
        -- entity itself: picking up ITEM_PICKUP_SKELETON_KEY (541) adds the
        -- ITEM_POWERUP_SKELETON_KEY (562) powerup. Checking the pickup id never
        -- matched, so skeleton keys never opened layer doors.
        if player:has_powerup(ENT_TYPE.ITEM_POWERUP_SKELETON_KEY) then
            unlocked = true -- skeleton key opens everything and is kept
        end
    end)
    if not unlocked then
        pcall(function()
            local held = player.holding_uid >= 0
                and get_entity(player.holding_uid) or nil
            if held ~= nil and held.type.id == ENT_TYPE.ITEM_KEY then
                player:drop()
                held:destroy() -- the key is used up, like vanilla
                unlocked = true
            end
        end)
    end
    if unlocked then
        unlockDoor(door)
        -- open the whole pair, so the way back out opens with the front
        local twin = doorTwin(door, LAYER.BACK)
        if twin ~= nil then
            unlockDoor(twin)
        end
    end
    return unlocked
end

--- Are we on a live level rather than mid-fade or on another screen? Named so a
--- caller can protect the read without allocating a closure to do it.
--- @return boolean
local function readOnLevel()
    local st = get_local_state()
    return st.screen == SCREEN.LEVEL and st.loading == FADE.NONE
end

--- Called by the lockstep gate for every input it injects. Returns the
--- (possibly filtered) input; MUST never error and always return a number.
--- @param coopIndex integer
--- @param value integer
--- @return integer
function module.filterGameplayInput(coopIndex, value)
    if not runActive or #layerDoorUids == 0 then
        return value
    end
    -- IN-LEVEL ONLY. `layerDoorUids` is THIS LEVEL's door list and is rescanned
    -- only while a level is running (onGateEngaged, and pollLayerTravel's cadence,
    -- both of which require SCREEN.LEVEL). On a TRANSITION the gate still injects
    -- input and still called this, with the PREVIOUS level's uids -- and uids are
    -- recycled between screens, so `get_entity` on them returns whatever entity
    -- now holds that number.
    --
    -- On a transition the player stands right next to the exit door, so a recycled
    -- uid landing within a tile of them is entirely plausible. When it does, this
    -- STRIPS the DOOR press (believing it is a layer door) and books a travel that
    -- pollLayerTravel then discards for not being on a level -- so the press is
    -- simply eaten and the player cannot take the transition at all. A transition
    -- offering a SHORTCUT has more doors clustered around the players, which is
    -- exactly the case it was reported on.
    --
    -- The screen is part of the lockstep state, so this decision is identical on
    -- every machine and cannot itself desync.
    -- pcall(fn) rather than pcall(closure): this runs once per co-op index on every
    -- simulated frame. Same read, same guard, no allocation. (The larger protected
    -- body below is left exactly as it is -- that one is the input transformation.)
    local okLevel, onLevel = pcall(readOnLevel)
    if not okLevel or not onLevel then
        return value
    end
    local ok, filtered = pcall(function()
        local pressed = (value & INPUT_DOOR) ~= 0
        local wasHeld = doorHeldLast[coopIndex] == true
        doorHeldLast[coopIndex] = pressed
        if not pressed then
            return value
        end
        local player = get_player(coopIndex, false)
        if player == nil then
            return value
        end
        local now = get_local_state().time_level
        local uid = player.uid
        -- freshly traveled: mute DOOR outright for the cooldown window, so a
        -- held-over or re-buffered press can neither instantly re-enter the
        -- paired door nor leak through to the vanilla enter sequence
        if layerCooldown[uid] ~= nil and now < layerCooldown[uid] then
            return value & ~INPUT_DOOR
        end
        local door = overlappingLayerDoor(player)
        if door == nil then
            return value -- exit doors and everything else stay vanilla
        end
        if isSpecialTransitionDoor(door) then
            -- black market / portal / targeted exit door: it loads a different
            -- area, so the vanilla sequence must run untouched. Returning the
            -- input UNCHANGED (not muted) is the point — muting it here is what
            -- turned the black market into an empty back layer.
            if DesyncLog ~= nil and not wasHeld then
                DesyncLog.event("special transition door at %.1f,%.1f -> left to vanilla (not a layer swap)",
                    door.x, door.y)
            end
            return value
        end
        -- from here on the simulation NEVER sees the press: whether the door
        -- opens or refuses is decided here, because the vanilla layer
        -- transition is broken online whichever way it would resolve
        if layerDoorsOff then
            -- test/off mode: the door is INERT — still mute DOOR so the broken
            -- vanilla layer transition never runs, but book no travel, so no
            -- set_layer and no split-layer state (see layerDoorsOff).
            return value & ~INPUT_DOOR
        end
        if layerDoorEnterable(door, player) then
            -- a fresh press books the teleport; held-over presses stay muted
            if not wasHeld then
                layerCooldown[uid] = now + LAYER_COOLDOWN_FRAMES
                pendingLayerTravel[uid] = {
                    at = now + 1,
                    drop = DROP_HELD_DOOR ~= nil and door.type.id == DROP_HELD_DOOR,
                }
                -- Booking must be identical on every machine (synced input +
                -- synced world). If two logs differ HERE, the divergence is the
                -- booking; if they agree here but the layer ends up different, it
                -- is the execution (pollLayerTravel). Layer travel is the leading
                -- suspect for a same-world position desync (see the layer hash in
                -- inputSync.sendChecksum).
                if DesyncLog ~= nil then
                    DesyncLog.event("layer-travel BOOKED coop=%d door=%.1f,%.1f at time_level=%d",
                        coopIndex, door.x, door.y, now + 1)
                end
            end
        elseif not wasHeld and coopIndex == Network.myCoopIndex then
            -- local UI only, no sim effect
            if player.layer == LAYER.BACK then
                toast("It's locked from the other side!")
            else
                toast("It's locked — you need a key!")
            end
        end
        return value & ~INPUT_DOOR
    end)
    if ok and type(filtered) == "number" then
        return filtered
    end
    return value
end

-- The light aura players normally get in the back layer is created by the
-- vanilla layer transition — which our travel bypasses — so back layers were
-- pitch dark. Maintain the aura ourselves: every player standing in the back
-- layer gets a light that we MOVE to follow them each frame.
-- Done identically on every machine (pure function of synced player layers).
--
-- POSITION-BASED, never entity-attached (this is the v1.0.13 crash fix). An
-- entity-attached illumination (create_illumination(color,size,UID)) makes the
-- engine read the entity's position from `entity_uid` every RENDERED frame; that
-- is a native access violation the instant the entity is gone, and the engine
-- only renders a back-layer light when THAT machine's camera is in the back
-- layer — a different player per machine, which is exactly why the 1-4 crash was
-- random about who died. A position light (create_illumination(color,size,x,y),
-- entity_uid = -1) follows no entity: we set light_pos_x/light_pos_y ourselves,
-- so there is nothing for the engine to dangle on.
--
-- Illumination objects are still owned by the LEVEL: touching one after the
-- level starts tearing down is a native crash. So nothing here runs while a
-- load/unload fade is in flight, and every reference is dropped at
-- PRE_LEVEL_DESTRUCTION and level engage.
local playerLights = {} -- coopIndex -> Illumination (valid for current level only)
local LIGHT_SIZE = 15.0
-- default brightness gets washed out by the level's global illumination and
-- reads as pitch black (see Overlunky illumination.lua); 2.0 cut through it
-- but was overbright — 1.0 is plenty against the dark back layer
local LIGHT_BRIGHTNESS = 1.0

-- OFF-SWITCH for the back-layer lights, by file (the console can't reach our VM;
-- see desyncLog). Drop an empty `mo_nolights.on` in the pack folder to disable
-- them entirely. The lights are now position-based (see above) so this should no
-- longer be needed to avoid the crash — it stays as a definitive fallback test.
local backLayerLightsOff = false
pcall(function()
    local probe = io.open(PackPath("mo_nolights.on"), "r")
    if probe ~= nil then
        probe:close()
        backLayerLightsOff = true
    end
end)

--- The player's world position, unwrapping a mount/hold overlay (a rider's
--- x/y are relative to what it stands on).
--- @param player Entity
--- @return number, number
local function playerWorldPos(player)
    local px, py = player.x, player.y
    pcall(function()
        local abs = player:get_absolute_position()
        px, py = abs.x, abs.y
    end)
    return px, py
end

local function pollBackLayerLights()
    if backLayerLightsOff then
        return
    end
    local state = get_local_state()
    if not runActive or not Network.isInRun()
        or state.screen ~= SCREEN.LEVEL or state.loading ~= FADE.NONE then
        -- position lights own no entity, so just drop our refs; they fade out
        playerLights = {}
        return
    end
    local coopSlots = Network.coopSlots or {}
    for coopIndex = 1, 4 do
        -- SafePlayer, not get_player: this exact line threw "attempt to index a
        -- number value" because the engine handed back a NUMBER, which sails
        -- through the `~= nil` test below. Guarded HERE and in cameraTick only --
        -- routing every call site through the wrapper broke layer travel (17
        -- bookings, zero travels), so the blanket change was reverted.
        local player = coopSlots[coopIndex] ~= nil and SafePlayer(coopIndex, false) or nil
        if player ~= nil and player.layer == LAYER.BACK then
            local px, py = playerWorldPos(player)
            if playerLights[coopIndex] == nil then
                pcall(function()
                    local fresh = create_illumination(Color:white(), LIGHT_SIZE, px, py)
                    fresh.brightness = LIGHT_BRIGHTNESS
                    playerLights[coopIndex] = fresh
                end)
            end
            local current = playerLights[coopIndex]
            if current ~= nil then
                pcall(function()
                    -- move the light onto the player ourselves (no entity link)
                    current.light_pos_x = px
                    current.light_pos_y = py
                    current.layer = player.layer
                    current.brightness = LIGHT_BRIGHTNESS -- decays whenever a refresh is missed
                    refresh_illumination(current)
                end)
            end
        else
            playerLights[coopIndex] = nil -- left the back layer: drop, it fades
        end
    end
end

-- ------------------------------------------------- leaked-entity safety net
--
-- Spelunky 2.5 disposes of transient entities (the Dwelling lair boss's claws,
-- replaced pickups, cleared crates) with `Helpers2.sweepUnderTheRug`, which does:
--
--     move_entity(ent.uid, -1000, -1000, 0, 0)
--     ent:set_post_update_state_machine(function(e) clear_callback(); e:destroy() end)
--
-- i.e. park the entity a thousand tiles outside the level, then destroy it on its
-- NEXT state-machine update. An entity that far outside the level never gets one,
-- so the destroy never runs and EVERY swept entity leaks, permanently.
--
-- Standing on a lair boss makes that visible: the claws it throws are swept on
-- every hit, thousands pile up out there, the run degrades from 60 to ~45
-- simulated fps (the "known 2.5 lag"), and eventually the process dies inside the
-- engine's own update. A capture shows exactly that -- `IN engineUpdate` in
-- crash_frame.txt, which by construction means the crash was NOT in Modded
-- Online's code -- after the sim rate had decayed for two minutes.
--
-- We cannot repair 2.5's helper from here, so we finish the job it started.
-- Anything parked out there is already logically dead: 2.5 asked for it to be
-- destroyed and the request was simply never delivered.
--
-- SAFETY, in order of importance:
--   * players and mounts are never touched (destroying a co-op player is a native
--     access violation -- see the notes on the departed-player path);
--   * only entities at the sentinel X are eligible. The level spans x 0..~86, so
--     anything at -900 or beyond is unambiguously parked, not merely off-screen;
--   * an entity must have been parked for GRACE frames before we touch it, so we
--     can never race a destroy that 2.5 is about to perform itself;
--   * it runs on GAMEFRAME on a fixed simulated-frame cadence and destroys in
--     sorted uid order, so every machine destroys the identical set in the
--     identical order on the identical frame. Freed uids are recycled by the
--     engine, so an order that differed between machines would fork later spawns.
local PARKED_X = -900           -- 2.5 parks at -1000; the level starts at 0
-- Simulated frames between sweeps. Was 30 (twice a second), which measured as
-- the single most expensive thing Modded Online does: the scan walks every
-- MONSTER|ITEM|ACTIVEFLOOR|DECORATION|FX|EXPLOSION|ROPE entity on the floor (no
-- ACTIVEFLOOR since dev79),
-- calling get_entity and a pcall for each, and it allocates a uid list plus two
-- tables every time. A capture showed this callback taking 25-34ms in a single
-- frame -- twice a 60fps budget -- while destroying nothing all session.
--
-- 150 costs NO destruction latency. An entity is destroyed at the first sweep
-- where `now - since >= SWEEP_GRACE` (300), and both `since` and `now` are
-- multiples of this interval: first seen at sweep 150, destroyed at sweep 450,
-- exactly 300 frames later, which is what 30 gave too. It only changes how long
-- an entity can sit unnoticed BEFORE its first sighting -- at most 2.5s, against
-- a grace period deliberately set to 5s.
--
-- LOCKSTEP-CRITICAL: every machine must use the same value or they destroy
-- different sets on different frames. It is fixed in the build, and the
-- compatibility signature keeps mismatched builds out of the same room.
local SWEEP_EVERY = 150
-- Parked this long before we touch it. Deliberately generous (5 s): the entity is
-- inert out there, so waiting costs nothing but memory, while destroying one that
-- something still holds a pointer to is a native access violation we cannot catch.
-- A leak that only matters over a minutes-long boss fight drains fine at this rate.
local SWEEP_GRACE = 300
-- What 2.5 actually sweeps: ITEM_CRABMAN_CLAW and crates/pickups (ITEM), boss
-- rubble and DECORATION_GUTS (DECORATION), replaced monsters (MONSTER), plus
-- generic `sweepUnderTheRug(ent)` calls in entityContext/hookContext that can be
-- any of those. PLAYER and MOUNT are deliberately absent — destroying a co-op
-- player is a native access violation, and a mount can be carrying one. LOGICAL,
-- FLOOR and BG are absent too: those are the engine's own furniture, and nothing
-- 2.5 sweeps is one.
--
-- NOT ACTIVEFLOOR, since dev79. A push block or a falling platform can be a GRID
-- entity, and 2.5 parks with `move_entity`, which moves the entity and leaves the
-- level's grid as it was. The engine has a separate path for removing a grid entity
-- (`destroy_grid`, `layer:destroy_grid_entity`); a plain `destroy()` of one the grid
-- still lists can leave the grid pointing at freed memory, and the next thing to walk
-- the grid -- the level's own teardown -- reads it. That is the shape of room UVLQ's
-- crash (below, at SWEEP.LIMIT).
local SWEEP_MASKS = MASK.MONSTER | MASK.ITEM
    | MASK.DECORATION | MASK.FX | MASK.EXPLOSION | MASK.ROPE
-- WHEN to sweep, since dev79: only once the mod's parked entities pile up past
-- LIMIT. Below it they stay where 2.5 put them, which is exactly what 2.5 does in
-- solo -- its own destroy never runs out there -- until the level's teardown takes
-- them with everything else.
--
-- Room UVLQ: on both summit floors (2-1, 2-2) 2.5 parked ~360 entities as the floor
-- began (its `replaceSpawnedEntities`, for one, parks every entity it replaces) and
-- this sweep destroyed them all at frame 450. The host then crashed in 2-2's teardown, the
-- instant one of 2.5's PRE_LEVEL_DESTRUCTION callbacks returned (crash_frame.txt:
-- `OUT mod helpers2.lua:533`, 2.5's preLevelDestruction wrapper). Not proven to be
-- the cause, but it is the one thing hosting did on those floors that solo 2.5
-- never does: 2.5 can still hold what it parked (by uid, which the engine recycles
-- once we free it, or by reference), and its teardown is what would reach it. The
-- pile-up this was built for -- the lair boss's claws, thousands of them -- is far
-- past LIMIT and still swept.
local SWEEP = { LIMIT = 1000, censusLogged = false }
--- An entity's type, read protected for the same reason as its x (readEntityX), and
--- kept in the table rather than as a local: this chunk is at Lua's limit of locals.
--- @param e Entity
--- @return integer
function SWEEP.typeOf(e)
    return e.type.id
end
local parkedSince = {}          -- uid -> time_level it was first seen parked
-- The last simulated frame actually swept. POST_UPDATE fires per RENDERED frame,
-- so while the lockstep gate holds the simulation still, `state.time_level` stops
-- advancing -- and if it stops on a multiple of SWEEP_EVERY the scan below runs
-- again on every rendered frame of the stall. Harmless (the second scan of a
-- frame sees the same entities and a destroyed uid reads back nil) but it is
-- most of the work in the worst frames we have measured, and a stall is exactly
-- when the game can least afford it.
local lastSweptFrame = -1
local sweptTotal = 0            -- this floor, for the log
local sweepNoticeAt = 0
-- OFF-SWITCH by file, matching the other engine-facing behaviours: drop an empty
-- `mo_nosweep.on` in the pack folder to leave 2.5's leak alone.
local sweepOff = false
pcall(function()
    local probe = io.open(PackPath("mo_nosweep.on"), "r")
    if probe ~= nil then
        probe:close()
        sweepOff = true
    end
end)
module.sweepDisabled = sweepOff

--- Read one field through a pcall without allocating a closure to do it. A freed
--- uid can still come back from get_entities_by and touching a dead entity is a
--- native access violation, so the read must be protected -- but it does not have
--- to allocate, and the sweep below does it for every entity on the floor.
--- @param e Entity
--- @return number
local function readEntityX(e)
    return e.x
end

local function pollSweepParked()
    if sweepOff or not runActive or not Network.isInRun() then
        return
    end
    local state = get_local_state()
    if state.screen ~= SCREEN.LEVEL or state.loading ~= FADE.NONE then
        return
    end
    local now = state.time_level
    if now % SWEEP_EVERY ~= 0 or now == lastSweptFrame then
        return
    end
    lastSweptFrame = now
    local parkedNow, victims, kinds = {}, {}, {}
    local parked = 0
    pcall(function()
        for _, uid in ipairs(get_entities_by(0, SWEEP_MASKS, LAYER.BOTH)) do
            local e = get_entity(uid)
            local x = nil
            if e ~= nil then
                local okX, ex = pcall(readEntityX, e)
                if okX then
                    x = ex
                end
            end
            if x ~= nil and x <= PARKED_X then
                parked = parked + 1
                local since = parkedSince[uid] or now
                parkedNow[uid] = since
                if now - since >= SWEEP_GRACE then
                    victims[#victims + 1] = uid
                end
                if not SWEEP.censusLogged then
                    local okT, kind = pcall(SWEEP.typeOf, e)
                    if okT and kind ~= nil then
                        kinds[kind] = (kinds[kind] or 0) + 1
                    end
                end
            end
        end
    end)
    -- forget uids that are no longer parked (2.5 got to them, or the uid was
    -- recycled onto a live entity), so this table cannot grow without bound
    parkedSince = parkedNow
    -- Once a floor, what the mod has parked out there, whether or not any of it is
    -- touched: the next capture says what 2.5 parks, and what it was left with.
    if parked > 0 and not SWEEP.censusLogged and DesyncLog ~= nil then
        SWEEP.censusLogged = true
        local census = "?"
        if DesyncLog.typeCounts ~= nil then
            census = DesyncLog.typeCounts(kinds, 6)
        end
        DesyncLog.event("parked outside the level by the mod: %d at frame %d (%s) -- %s",
            parked, now, census, parked > SWEEP.LIMIT
                and string.format("past %d: swept once parked %d frames", SWEEP.LIMIT, SWEEP_GRACE)
                or string.format("left where the mod put them, as unhosted (swept past %d)", SWEEP.LIMIT))
    end
    if #victims == 0 or parked <= SWEEP.LIMIT then
        return
    end
    table.sort(victims) -- identical destruction order on every machine
    local destroyed, gone = 0, {}
    for _, uid in ipairs(victims) do
        parkedSince[uid] = nil
        local e = get_entity(uid)
        if e ~= nil then
            local okT, kind = pcall(SWEEP.typeOf, e)
            local ok = pcall(function() e:destroy() end)
            if ok then
                destroyed = destroyed + 1
                if okT and kind ~= nil then
                    gone[kind] = (gone[kind] or 0) + 1
                end
            end
        end
    end
    local firstOfFloor = sweptTotal == 0
    sweptTotal = sweptTotal + destroyed
    -- The FIRST sweep of every floor is always reported, then a slow cadence. The
    -- first one is what makes a capture conclusive: it is the difference between
    -- "this never touched anything" and "we have no idea", and a crash report
    -- needs to be able to tell those apart.
    if DesyncLog ~= nil and destroyed > 0 and (firstOfFloor or now >= sweepNoticeAt) then
        sweepNoticeAt = now + 600
        local census = "?"
        if DesyncLog.typeCounts ~= nil then
            census = DesyncLog.typeCounts(gone, 6)
        end
        DesyncLog.event("swept %d leaked entity(s) parked outside the level (%d this floor, at frame %d,"
            .. " %d were parked): %s", destroyed, sweptTotal, now, parked, census)
    end
end

--- What a rollback (src/rollback.lua) keeps of the state declared down here, and puts
--- back at a load (module.rollbackState, above, calls these):
---   * the sweep: the frame it last ran on, and since when each parked entity has been
---     out there. A replay crossing a sweep frame skipped it (`now == lastSweptFrame`)
---     and kept what the first play destroyed -- a world the other machines no longer
---     have. The solo self-test could not see it: the sweep runs only in a room's run;
---   * the back-layer lights are engine objects owned by the level, and a load puts the
---     level back to before any made since. They are dropped, never touched again, and
---     made afresh by pollBackLayerLights: refreshing one the load took away writes into
---     memory that is no longer a light.
--- @return table
function module.lateRollbackState()
    local since = {}
    for uid, t in pairs(parkedSince) do
        since[uid] = t
    end
    return { last = lastSweptFrame, since = since, total = sweptTotal }
end

--- @param s table?
function module.setLateRollbackState(s)
    playerLights = {}
    if type(s) ~= "table" then
        return
    end
    lastSweptFrame = math.tointeger(s.last) or -1
    parkedSince = {}
    for uid, t in pairs(s.since or {}) do
        parkedSince[uid] = t
    end
    sweptTotal = math.tointeger(s.total) or 0
end

--- The aura decays engine-side per RENDERED frame, but pollBackLayerLights
--- only runs on simulated frames — during a lockstep stall the sim holds
--- still while rendering continues, and the light would fade to black.
--- Refresh at render rate too; brightness is cosmetic, so this cannot
--- desync anything.
local function refreshBackLayerLightsRender()
    if backLayerLightsOff or next(playerLights) == nil then
        return
    end
    local state = get_local_state()
    if state.screen ~= SCREEN.LEVEL or state.loading ~= FADE.NONE then
        return
    end
    for _, light in pairs(playerLights) do
        pcall(refresh_illumination, light)
    end
end

--- Performs the scheduled flips. Runs on GAMEFRAME (= once per simulated
--- frame, lockstep-identical everywhere); uids are processed in sorted
--- order so multiple simultaneous travelers flip in the same order on
--- every machine.
local function pollLayerTravel()
    local state = get_local_state()
    -- Reported BEFORE every guard, so the three remaining explanations become
    -- distinguishable instead of all looking like silence:
    --   no line at all  -> this poll is not running (the GAMEFRAME callback is not
    --                      reaching us at all)
    --   line, pending=0 -> the poll runs but the bookings are being wiped between
    --                      the press and this frame
    --   line, pending>0 -> the poll runs and holds the booking; the printed guard
    --                      values then say which test refuses to execute it
    -- Rate-limited on SIMULATED frames (once a second), so it cannot spam and it
    -- costs nothing on machines that never touch a layer door.
    if DesyncLog ~= nil and state.time_level >= layerPollNoticeAt then
        layerPollNoticeAt = state.time_level + 60
        local pending, soonest = 0, nil
        for _, t in pairs(pendingLayerTravel) do
            pending = pending + 1
            if soonest == nil or t.at < soonest then
                soonest = t.at
            end
        end
        if pending > 0 then
            DesyncLog.event(
                "layer-travel POLL pending=%d now=%d soonest_at=%s loading=%s screen=%s inRun=%s doors=%d",
                pending, state.time_level, tostring(soonest),
                tostring(state.loading), tostring(state.screen),
                tostring(Network.isInRun()), #layerDoorUids)
        end
    end
    -- Only a level that is genuinely OVER may discard bookings. The old form also
    -- discarded them whenever state.loading was mid-fade, and it did so SILENTLY --
    -- so a booking made one frame before any fade was destroyed before the next
    -- frame could execute it. That is exactly the "cannot get into the back layer
    -- at all" report: the log fills with BOOKED and never shows one ATTEMPT, with
    -- no error, because every discard path was mute. A transient fade now DEFERS
    -- (see below) instead of cancelling, and every discard says why.
    if not Network.isInRun() or state.screen ~= SCREEN.LEVEL then
        if next(pendingLayerTravel) ~= nil then
            local n = 0
            for _ in pairs(pendingLayerTravel) do
                n = n + 1
            end
            if DesyncLog ~= nil then
                DesyncLog.event("layer-travel DROPPED %d booking(s): level over (inRun=%s screen=%s loading=%s)",
                    n, tostring(Network.isInRun()), tostring(state.screen),
                    tostring(state.loading))
            end
            pendingLayerTravel = {}
        end
        return
    end
    -- mods spawn layer doors mid-level (conditional quest doors): rescan on
    -- a fixed simulated-time cadence, identical on every machine
    if state.time_level % 60 == 0 then
        scanLayerDoors()
    end
    if next(pendingLayerTravel) == nil then
        return
    end
    local now = state.time_level
    if state.loading ~= FADE.NONE then
        return -- transient fade: WAIT for it, do not cancel the traveller
    end
    local uids = {}
    for uid in pairs(pendingLayerTravel) do
        uids[#uids + 1] = uid
    end
    table.sort(uids)
    for _, uid in ipairs(uids) do
        local travel = pendingLayerTravel[uid]
        if now > travel.at + LAYER_TRAVEL_STALE_FRAMES then
            -- waited out a fade far longer than any transition takes: the press no
            -- longer belongs to this moment. Bounded by simulated frames, so every
            -- machine expires it together.
            pendingLayerTravel[uid] = nil
            if DesyncLog ~= nil then
                DesyncLog.event("layer-travel DROPPED: booking for %d went stale (at=%d now=%d)",
                    uid, travel.at, now)
            end
        elseif now >= travel.at then
            pendingLayerTravel[uid] = nil
            local who = get_entity(uid)
            if who == nil and DesyncLog ~= nil then
                DesyncLog.event("layer-travel SKIPPED: traveler entity %d is gone", uid)
            end
            if who ~= nil then
                -- logged BEFORE the flip, so a failure below is visible as an
                -- ATTEMPT with no EXEC rather than silence
                if DesyncLog ~= nil then
                    DesyncLog.event("layer-travel ATTEMPT uid-local at time_level=%d", now)
                end
                -- SafeCall, not a bare pcall: a bare pcall swallowed the error and
                -- produced 13 BOOKED lines with no EXEC and no explanation, which
                -- cost a whole debugging round. SafeCall reports the message AND a
                -- traceback into this same log.
                SafeCall("eventSync:layerTravelExec", function()
                    -- the crawl-hole door forces you to leave held items
                    -- behind, exactly like its vanilla enter does
                    if travel.drop and who.holding_uid >= 0 then
                        who:drop()
                    end
                    local fromLayer = who.layer
                    local target = who.layer == LAYER.FRONT and LAYER.BACK or LAYER.FRONT
                    -- RIDING A MOUNT: move the MOUNT and let the attachment carry
                    -- the rider — never move both. `set_layer` moves an entity
                    -- "with all it's items", and a rider IS attached to the mount
                    -- (the player's `overlay` is the mount), so moving the mount
                    -- already brings the player. Calling set_layer on the rider
                    -- afterwards was a SECOND layer-move on an already-moved,
                    -- ATTACHED entity, which corrupts the rider/mount linkage. That
                    -- corruption OUTLIVES the floor (a mount is re-created on the
                    -- next floor from the synced inventory, `mount_type`), which is
                    -- why the crash landed a floor LATER — on 1-4, with both
                    -- players back in the FRONT layer and riding rockdogs, long
                    -- after the 1-3 travel that actually broke it.
                    local mount = nil
                    pcall(function()
                        local ov = who.overlay
                        if ov ~= nil and (ov.type.search_flags & MASK.MOUNT) ~= 0 then
                            mount = ov
                        end
                    end)
                    -- Move the mount first, best-effort and INDIVIDUALLY guarded:
                    -- if anything about the mount fails it must not abort the whole
                    -- flip and strand the player in the old layer (a bare pcall
                    -- around the entire block did exactly that — 13 bookings, zero
                    -- travels, and no way to enter the back layer at all).
                    if mount ~= nil then
                        pcall(function() mount:set_layer(target) end)
                    end
                    -- Then move the player only if they did NOT already come along
                    -- with the mount: exactly one layer-move per entity, never two
                    -- (moving an already-moved attached rider corrupts the linkage).
                    -- Distinguish "the read said no" from "the read FAILED". The old
                    -- form left `moved` false in BOTH cases, so an unreadable entity
                    -- fell through to the move branch -- calling set_layer on the very
                    -- entity we had just failed to read, which is the riskiest possible
                    -- response to that failure and cannot be caught (a native fault in
                    -- set_layer takes the process down with no Lua error). Skipping
                    -- instead can at worst fork the layers, which shows up as a logged
                    -- desync rather than a crash.
                    local readOk, alreadyThere = pcall(function() return who.layer == target end)
                    if not readOk then
                        if DesyncLog ~= nil then
                            DesyncLog.event("layer-travel SKIPPED exec: player layer unreadable")
                        end
                    elseif not alreadyThere then
                        who:set_layer(target) -- on foot: brings held items along
                    end
                    -- Executed identically on every machine (same simulated
                    -- frame, same from/to). A differing line between two logs
                    -- pinpoints the exact frame the layers forked.
                    if DesyncLog ~= nil then
                        DesyncLog.event("layer-travel EXEC uid-local layer %s->%s at time_level=%d pos=%.1f,%.1f mounted=%s",
                            tostring(fromLayer), tostring(target), now, who.x, who.y,
                            mount ~= nil and "yes" or "no")
                    end
                    -- Restore vanilla's layer-transition i-frames (set_layer skips
                    -- the door transition that normally grants them). Vanilla gives
                    -- them ENTERING AND LEAVING a back layer, so grant on BOTH
                    -- directions (not just target == LAYER.BACK). Runs on GAMEFRAME
                    -- and the timer is a sim field the engine counts down in
                    -- lockstep, so grant + countdown stay deterministic. math.max so
                    -- we never shorten i-frames the traveler already has.
                    who.invincibility_frames_timer =
                        math.max(who.invincibility_frames_timer or 0, BACK_LAYER_IFRAMES)
                    -- Local-only cosmetic screen fade over the instant layer swap,
                    -- to mimic vanilla's door transition. Only for OUR OWN spelunker
                    -- (the camera follows it); purely a render effect, never touches
                    -- the simulation, so it is safe to key off the local machine.
                    if Network.myCoopIndex ~= nil then
                        local mine = get_player(Network.myCoopIndex, false)
                        if mine ~= nil and mine.uid == uid then
                            layerFadeUntil = get_ms() + LAYER_FADE_MS
                        end
                    end
                end)
            end
        end
    end
end

--- Local cosmetic layer-travel fade alpha (0-255) for menuUI to draw a black
--- fullscreen overlay over the instant layer swap. Purely a render effect keyed
--- to wall-clock ms; never affects the simulation.
--- @return integer
function module.layerFadeAlpha()
    local remaining = layerFadeUntil - get_ms()
    if remaining <= 0 then
        return 0
    end
    if remaining > LAYER_FADE_MS then
        remaining = LAYER_FADE_MS
    end
    return math.floor(LAYER_FADE_MAX_ALPHA * remaining / LAYER_FADE_MS)
end

-- -------------------------------------------------------------- run start

-- ------------------------------------- the server coming back into a run (dev125)
--
-- src/serverReturn.lua has the whole of it. These are its ways to what this file keeps.

--- The floor of the run in progress that this load goes to, or nil: not one, or the run's
--- first, or one that a restart is about to replace.
--- @return { ord: integer, seed: integer[]? }?
function module.underWay()
    if not runActive or not Network.isInRun() or levelOrdinal < 1 or pendingRunSeed ~= nil
        or get_ms() < awaitingRestartUntil or get_local_state().screen_next ~= SCREEN.LEVEL then
        return nil
    end
    local at = floorSeedForOrd
    return { ord = levelOrdinal, seed = at ~= nil and at.ord == levelOrdinal and at.seed or nil }
end

--- How many floors of this run have begun.
--- @return integer
function module.floorNumber()
    return levelOrdinal
end

--- What a run start does not do for a floor in the middle of a run (onRunStart has done the
--- rest): count and seed the floors as the players do, take up the screen count where their
--- load leaves it, and have those who left be gone.
--- @param back table # `simrun`
function module.joinUnderWay(back)
    pendingRunSeed = nil
    levelOrdinal = back.ord
    hostSeeds = { [back.ord] = { back.a, back.b } }
    InputSync.rebase(back.s - 1, math.tointeger(tonumber(back.e)))
    for _, left in ipairs(type(back.left) == "table" and back.left or {}) do
        local slot = math.tointeger(tonumber(left.slot))
        if slot ~= nil and InputSync.inRoster(slot) then
            InputSync.markGone(slot, left.last)
        end
    end
    InputSync.setDropped(back.dk)
    toast("Coming into the run in progress...")
    moWarp(back.w, back.l, back.t, nil, type(back.st) == "table" and back.st.clk or nil)
end

--- A new run, for everybody in the room; or one that is under way, for who comes into it.
--- @param payload { seed: integer[], slots: table<string, string>, chars: table<string, integer>, delay: integer?, back: table? }
local function onRunStart(payload)
    -- `back`: this game comes into a run that it is out of (module.takeRun)
    local back = payload.back
    if SaveShare ~= nil then
        -- first of all, and whether we are in it or not: the others may be on another progress from here on. (It asks Joins which
        -- try this is.)
        SafeCall("saveShare:beforeRun", SaveShare.beforeRun, back ~= nil, math.tointeger(tonumber(payload.epoch)), payload.word,
            payload.slots, payload.start)
    end
    -- a simulation server takes a new run only from the screen the players start it from
    if Network.isServer() and back == nil and module.serverSitsOut(payload) then
        return
    end
    -- A run we are not in: it began while we were on our way to the camp, or our line was gone. Until dev130 this
    -- game went off into it all the same, with a party that did not have us in it.
    if not Network.isServer() and type(payload.slots) == "table"
        and payload.slots[tostring(Network.slot)] == nil then
        Network.roomStarted, Network.otherRun, module.withoutUsMs = true, payload.epoch, nil
        restartNonce, awaitingRestartUntil, lobbyRestartAttempts, startRequested = nil, 0, 0, false -- (what we asked for has its answer)
        if DesyncLog ~= nil then
            pcall(DesyncLog.earlyEvent, "run_start without us (slot %s): waiting in the camp", tostring(Network.slot))
        end
        if Network.isInRun() then
            module.outOfRun("a run has begun without us", true) -- (the one that we are in is over by that)
        elseif Joins ~= nil then
            Joins.reset() -- (and so is the one that we were on our way into)
        end
        return
    end
    Network.otherRun, Network.backFromRun = nil, nil
    module.simRun = { out = false }
    Network.ending = nil -- the run before this one: nobody asks how it went on any more
    if Joins ~= nil then
        Joins.reset()
    end
    startRequested = false
    module.runToken = module.runTokenOf(payload.seed)
    Network.inputEpoch = payload.epoch -- new even when the adventure seed repeats
    Network.serverFloors = payload.floorv == 1 and payload.epoch ~= nil
    Network.serverGear = Network.serverFloors and payload.gearv == 1
    Network.serverSupplies = payload.supplyv == 1 and payload.epoch ~= nil
    Network.serverHealth = Network.serverSupplies and payload.healthv == 1
    Network.serverGold = payload.goldv == 1 and payload.epoch ~= nil
    Network.sharedDice = payload.dicev == 1 and payload.epoch ~= nil
    Network.serverTakes = payload.takev == 1 and payload.epoch ~= nil
    Network.serverWorld = payload.worldv == 1 and payload.epoch ~= nil
    Network.lateInputs = payload.coverv == 1 and payload.epoch ~= nil
    Network.joins = payload.joinv == 1 and payload.epoch ~= nil -- at a door (src/joins.lua)
    -- The relay compares the games of this run (server/referee.py). From 2 on they go by what it
    -- makes of them wherever no simulation server's game is the world host (InputSync.judgeSlot).
    Network.refLevel = payload.epoch ~= nil and math.tointeger(tonumber(payload.refv)) or 0
    Network.refereed = Network.refLevel >= 1
    module.warpFrom = nil
    if module.resetTransition ~= nil then
        module.resetTransition()
    end
    module.doorSeedOrdinal = nil
    Network.playerNames = payload.slots or {}
    local hostSlot = nil
    for slotStr in pairs(Network.playerNames) do
        local slot = math.floor(tonumber(slotStr) or 99)
        if hostSlot == nil or slot < hostSlot then
            hostSlot = slot
        end
    end
    -- The relay names the run's world host: the simulation server's game, which has no
    -- spelunker and is not in the roster, or the room's host. Absent (an older relay)
    -- means the lowest slot, as it always did.
    Network.runHostSlot = math.tointeger(tonumber(payload.host)) or hostSlot or 1
    Network.phase = Network.PHASE.INGAME
    Network.roomStarted = true
    if House ~= nil then
        House.over() -- (a run may follow another without an end)
        House.take(payload.house)
    end
    runActive = true
    lobbyRestartAttempts = 0 -- a run started: the bounded retries above are spent
    levelOrdinal = 0
    hostSeeds = {}
    currentFloorSeed = nil
    currentFloor = nil
    nextFloorSeed = nil
    pendingWarp = nil
    pendingStateSync = nil
    lastResyncMs = 0
    digestResyncStreak = 0
    digestResyncTimes = {}
    digestGaveUp = false
    awaitingRestartUntil = 0
    floorSeedForOrd = nil
    publishedSeedOrd = nil
    restartNonce = nil
    restartVotes = {}
    restartVoteDeadline = nil
    restartVoted = false
    restartSuppressUntil = 0
    runEndedNoticeMs = nil
    decideLeaveAtMs = nil
    -- Re-arm per-floor installation for this run; suppressUnlockCoffins re-adds
    -- the hook at each floor's PRE_LEVEL_GENERATION. The reference is DROPPED, not
    -- released: the previous run's ThemeInfo is torn down with its level, and
    -- calling a method on a freed engine object is a native access violation that
    -- no pcall can catch. Leaving a hook behind on an object that may still be
    -- alive is harmless -- its body re-checks isInRun, and in a fresh networked run
    -- suppressing the unlock coffin is what we want anyway.
    coffinHook = nil
    pendingRunSeed = payload.seed
    module.startedAt = payload.start -- for applyFreshRunReset, see startAt below
    rosterChars = payload.chars or {}
    set_adventure_seed(payload.seed[1], payload.seed[2])

    InputSync.beginSession(Network.playerNames, payload.delay, payload.order)
    module.enforceRoster()
    if back ~= nil then
        module.joinUnderWay(back)
        return
    end
    -- GUARANTEED fresh-run reset. The load callbacks it normally runs from
    -- (PRE_LOAD_SCREEN / PRE_LEVEL_GENERATION) DO NOT FIRE on many restarts —
    -- a capture showed the reset running on only ONE of six runs. When it is
    -- skipped, level_count/time_total keep the DEAD run's values and, crucially,
    -- differ between machines (10757 vs 10763). The determinism shim seeds
    -- math.random per simulated frame from time_total, so unequal clocks give
    -- 2.5's generator a different random stream on each machine -> the SAME
    -- adventure seed builds DIFFERENT worlds (observed: identical seed + floor
    -- id, divergent gen[post] prng and a wholly different 1-1). Doing it here,
    -- on the ordered run_start event, is the one point guaranteed to run on
    -- every restart. Idempotent and gated to levelOrdinal == 0, so the later
    -- call sites remain harmless. Whoever comes into a running run never gets
    -- here (joinUnderWay above).
    applyFreshRunReset()
    if payload.simout == true and not Network.isServer() then
        -- not an error: the run is the players' in plain lockstep, as it always
        -- was without a server, and the server is back for a run from the camp
        toast(payload.simback == true
            and "Here we go — the server isn't here yet and comes in at a later floor"
            or "Here we go — the server sits this run out and joins the next one from the camp")
        if DesyncLog ~= nil then
            DesyncLog.event("run_start: the simulation server sits this run out (it was not on"
                .. " the screen the run started from: %s)", tostring(payload.from))
        end
    else
        toast("Here we go — good luck!")
    end
    -- a camp SHORTCUT start rides along on run_start, so every machine warps
    -- to the same world; absent (or the main exit) means the usual 1-1
    local startAt = payload.start
    -- Whoever was ready at another door than the one that this run begins at: the
    -- others restarted theirs, and that one begins at 1-1. NOT worked around by
    -- substituting our own door: only this machine knows it, so the peers would
    -- build a different world. (Until dev133 they read here that the server was
    -- out of date. A relay before 1.0.11 did drop a door whose target is 1-1,
    -- which is hdmod's tutorial door. None of them is taken any more: Network.OLDEST_RELAY.)
    if startAt == nil and type(myReadyDest) == "table" and myReadyDest[1] ~= nil and DesyncLog ~= nil then
        pcall(DesyncLog.earlyEvent, "start door: we were ready at %d-%d, and this run begins at 1-1",
            math.floor(myReadyDest[1]), math.floor(myReadyDest[2] or 1))
    end
    -- ...and tell the hosted mods WHICH door that was, before anything
    -- generates. Online the door is inert, so a mod that keys behaviour off a
    -- player physically entering it never finds out on its own: hdmod's tutorial
    -- door is a plain 1-1 destination and produced an ordinary run instead of
    -- the tutorial. Every machine does this for itself, so the world still
    -- generates identically. See ModHost.runStartedFromDoor.
    if ModHost ~= nil and ModHost.runStartedFromDoor ~= nil then
        if SaveShare ~= nil then
            -- (they go by the game's save as it is in the level. On the death screen it is this player's own)
            SafeCall("saveShare:tend", SaveShare.tend, true, SCREEN.LEVEL)
        end
        SafeCall("eventSync:runStartedFromDoor", ModHost.runStartedFromDoor,
            type(startAt) == "table" and startAt or nil)
    end
    if type(startAt) == "table" and startAt[1] ~= nil then
        moWarp(math.floor(tonumber(startAt[1]) or 1),
            math.floor(tonumber(startAt[2]) or 1),
            math.floor(tonumber(startAt[3]) or THEME.DWELLING), payload.from == "camp" and "camp" or "again", payload.clk)
    else
        moWarp(1, 1, THEME.DWELLING, payload.from == "camp" and "camp" or "again", payload.clk)
    end
end

--- The run a simulation server comes back into: its run_start, as if it were now.
--- @param back table # `simrun`, with the run_start as `run`
function module.takeRun(back)
    local payload = {}
    for k, v in pairs(back.run) do
        payload[k] = v
    end
    payload.back = back
    payload.house = back.house -- what the run began with may not count any more
    onRunStart(payload)
end

--- The relay made the simulation server the world host again (`sim_in`): here it is told.
--- @param host integer? # a player's game: the slot
function module.serverIsBack(host)
    if Network.isServer() then
        module.simRun = { out = false, back = true }
        Network.runHostSlot = Network.slot
        toast("Back in the run as its host")
    else
        Network.runHostSlot = host or Network.runHostSlot
        toast("The server is back in this run")
    end
    InputSync.serverBack()
end

--- Apply the agreed roster: player count, active slots and the characters
--- everyone picked. Identical on every machine. Both the character AND its
--- texture are set: the engine derives UI (off-screen cursors, hearts) from
--- the character field but skins the spawned spelunker from the texture
--- field — setting only one leaves the other showing the wrong character.
function module.enforceRoster()
    if rosterChars == nil then
        return -- pre-run: the local character select owns player_select
    end
    local levelState = get_local_state()
    local count = InputSync.playerCount()
    levelState.items.player_count = count
    local coopSlots = Network.coopSlots or {}
    for coopIndex = 1, 4 do
        local select = levelState.items.player_select[coopIndex]
        if select ~= nil then
            select.activated = coopIndex <= count
            local netSlot = coopSlots[coopIndex]
            local char = netSlot ~= nil and rosterChars[tostring(netSlot)] or nil
            if select.activated and char ~= nil then
                select.character = math.floor(char)
                pcall(function()
                    select.texture = get_type(math.floor(char)).texture
                end)
            end
        end
    end
end

--- Somebody comes into the run at a door (Joins.letIn): what this file keeps of its players.
--- @param slot integer
--- @param coopIndex integer
--- @param name any
--- @param char any # ENT_TYPE
function module.addPlayer(slot, coopIndex, name, char)
    Network.playerNames[tostring(slot)] = tostring(name)
    rosterChars = rosterChars or {}
    rosterChars[tostring(slot)] = math.tointeger(tonumber(char))
end

--- This game could not come into the run it was let into (Joins.poll): back to the camp, and ready
--- for the next door at once, without going through one in a public room.
--- @param reason string
--- @param was boolean # had it begun here?
function module.outOfRun(reason, was)
    if was then
        clearRunState(reason)
        InputSync.endSession()
        Network.phase = Network.PHASE.LOBBY
        Network.playerNames = {}
        moWarp(1, 1, THEME.BASE_CAMP)
    end
    sentReady = false
    Network.backFromRun = true
end

--- Force the adventure seed for the level about to generate. Until the run's
--- (or a resync warp's) first level engages, that's the exact agreed seed
--- (`pendingRunSeed`); after that, non-host clients rebase onto the world
--- host's seed for this level ordinal (the host itself is authoritative and
--- leaves its own seed alone). Missing host seed for this ordinal (packet not
--- here yet) => leave the local seed; the desync self-corrects a floor later.
---
--- The host's seed is the one its floor was GENERATED from, captured at its
--- PRE_LEVEL_GENERATION -- after the engine's step for the floor, which the engine
--- takes during the load, between PRE_LOAD_SCREEN and PRE_LEVEL_GENERATION:
--- second += first. (Overlunky's get_adventure_seed undoes it the same way to find a
--- run's starting seed, and room MGVG's 1-1 -> 1-2 was 9E2D6480 + D29E34C0 =
--- 70CB9940.) So before the load the seed that leads to the host's is one step
--- back, and after it, the host's own. Until dev85 the host's was set as-is at
--- PRE_LOAD_SCREEN whenever it had arrived, and the engine then stepped it once more:
--- MGVG's peer, seven frames behind the host after a transition hold, built 1-2 from
--- a seed one step too far -- every engine stream different at generation, another
--- floor, a POSITION DESYNC. In every capture before it the seed had not arrived in
--- time, the peer used its own, and every floor matched. Now a seed is only SET when
--- ours is out of step with the host's, and before the load as the value the engine's
--- step takes to it.
---
--- Whoever comes into a run (src/joins.lua) can be its world host before their own game has
--- loaded the floor they come in on. That one is the floor of the host before (dev131).
--- @param beforeLoad boolean? # PRE_LOAD_SCREEN: the engine has not stepped yet
local function enforceLevelSeed(beforeLoad)
    if pendingRunSeed ~= nil then
        set_adventure_seed(pendingRunSeed[1], pendingRunSeed[2])
    elseif not Network.isWorldHost() or (Joins ~= nil and Joins.arrives(InputSync.position() + 1)) then
        local seed = hostSeeds[levelOrdinal]
        if seed ~= nil then
            local first, second = seed[1], seed[2]
            if math.type(first) ~= "integer" or math.type(second) ~= "integer" then
                return -- not a whole number: it cannot be stepped back exactly
            end
            local okNow, a, b = pcall(get_adventure_seed, false)
            if not okNow or math.type(a) ~= "integer" or math.type(b) ~= "integer" then
                a, b = nil, nil
            end
            local target = beforeLoad and second - first or second -- wraps as the step does
            if a == first and (b == target or (beforeLoad and b == second)) then
                -- in step: one step before the host's (or already at it, if this load
                -- takes no step), so the engine arrives where the host did
                return
            end
            set_adventure_seed(first, target)
            if DesyncLog ~= nil then
                DesyncLog.event("levelseed ord=%d %s: ours was %s, set to %s so this floor is the host's %s",
                    levelOrdinal, beforeLoad and "before the load" or "at generation",
                    (a ~= nil and b ~= nil) and string.format("%08X-%08X", a & 0xFFFFFFFF, b & 0xFFFFFFFF) or "?",
                    string.format("%08X-%08X", first & 0xFFFFFFFF, target & 0xFFFFFFFF),
                    string.format("%08X-%08X", first & 0xFFFFFFFF, second & 0xFFFFFFFF))
            end
        elseif DesyncLog ~= nil and not (module and module.doorSeedOrdinal == levelOrdinal) then
            -- A server door supplies the value BEFORE the engine takes its step.
            -- Only a later levelseed can tell us the value AFTER it.
            DesyncLog.event("no host seed yet for ordinal %d -> using our own evolved seed", levelOrdinal)
        end
    end
end

--- Broadcast the world host's adventure seed for the floor with `ord`, i.e. the
--- seed every non-host must generate that floor from. Only the world host
--- publishes, and only once per ordinal, so it is safe to call from more than one
--- place.
---
--- It IS called from more than one place, deliberately. Publishing only from
--- post-generation turned out to be unreliable: `onPostLevelGeneration` sits
--- behind a screen check and a restart-pending check, and a real capture had the
--- host bail out of it for THREE WHOLE RUNS in a row (no `gen[post]` line for any
--- floor of runs 2-4 of that session). With nothing published, every non-host
--- generated floor 2 onward from its own un-rebased seed — a byte-different world
--- on every run after the first in a session. `onGateEngaged` is the one per-floor
--- moment guaranteed to run on every machine on every run (it is what advances the
--- lockstep ordinal at all), so it is the belt to post-generation's braces.
--- @param ord integer
local function publishLevelSeed(ord)
    -- Instrumented because the logs could not tell two very different failures
    -- apart: a host that never publishes, and a host that publishes into a
    -- reliable stream the peer never drains. The peer's "no host seed yet for
    -- ordinal N" looks identical either way.
    if not Network.isWorldHost() or type(ord) ~= "number" or ord < 0 then
        return
    end
    if publishedSeedOrd == ord then
        if DesyncLog ~= nil then
            DesyncLog.event("levelseed ord=%s SKIPPED (already published)", tostring(ord))
        end
        return -- already sent for this floor
    end
    local seed = nil
    if floorSeedForOrd ~= nil and floorSeedForOrd.ord == ord then
        seed = floorSeedForOrd.seed
    else
        -- post-generation never captured this floor's seed (its guards bailed).
        -- Read the live seed: at gate-engage the engine still holds the state left
        -- by this floor's generation, which is exactly what generates the next
        -- one. Log it, because a fallback here means post-generation is being
        -- skipped and that is worth knowing.
        local ok, a, b = pcall(get_adventure_seed, false)
        if not ok or a == nil or b == nil then
            return
        end
        seed = { math.floor(a), math.floor(b) }
        if DesyncLog ~= nil then
            DesyncLog.event("levelseed ord=%d published from a LIVE read (post-gen did not capture it)", ord)
        end
    end
    publishedSeedOrd = ord
    -- the FULL evolved seed, not the 31-bit fingerprint the world check uses:
    -- it has to reproduce the host's world exactly when applied
    Network.sendEvent("levelseed", { n = ord, a = seed[1], b = seed[2], r = module.runToken })
    if DesyncLog ~= nil then
        DesyncLog.event("levelseed ord=%d SENT", ord)
    end
end

--- The lockstep gate engaged a fresh screen: the synchronized moment every
--- machine reaches at the identical simulation state. A LEVEL engagement is
--- what "we are now playing floor N" means, so the ordinal counts here (not
--- at generation time, which can run twice on one machine during overlapping
--- loads), and the forced run seed has served its purpose.
--- @param screenKind integer
function module.onGateEngaged(screenKind)
    if not runActive then
        return
    end
    if screenKind == SCREEN.LEVEL then
        if Determinism ~= nil and Determinism.clockGoesOn ~= nil then
            Determinism.clockGoesOn() -- (it does already, unless this load had no PRE_LEVEL_GENERATION)
        end
        if ModHost ~= nil and ModHost.timersGoBy ~= nil then
            -- ...and what the hosted mods do every so many frames goes by that count. By the run's time only where each
            -- game's count is its own: that begins at 0 with every run, so what takes longer than one would never come
            SafeCall("modHost:timersGoBy", ModHost.timersGoBy, Determinism ~= nil and Determinism.clockOfTheRun ~= nil and Determinism.clockOfTheRun()
                or get_local_state().time_total)
        end
        pendingRunSeed = nil
        pendingStateSync = nil -- consumed by this level's player rebuild
        module.doorSeedOrdinal = nil
        levelOrdinal = levelOrdinal + 1
        -- Deliberately does NOT publish a seed. At gate-engage the adventure seed
        -- is still the one that generated the floor just engaged, NOT the next
        -- floor's, so publishing here (as this used to) broadcast a stale value
        -- under the wrong ordinal. Publishing now happens once, at
        -- PRE_LEVEL_GENERATION, where the value is provably correct.
        pendingLayerTravel = {} -- uids recycle between levels
        layerCooldown = {}
        doorHeldLast = {}
        parkedSince = {}        -- same reason: a new level reuses the uid space
        sweptTotal = 0
        SWEEP.censusLogged = false
        -- MUST be reset with them. time_level restarts at 0 every floor but this
        -- did not, so a leftover deadline from a long previous floor silenced the
        -- sweep notice for the whole start of the next one -- and a capture that
        -- says nothing was swept then means nothing at all. That cost a wrong
        -- "the sweep wasn't running" call on a real crash report.
        sweepNoticeAt = 0
        playerLights = {} -- Illumination objects die with the previous level
        scanLayerDoors()
        syncFloorMoney() -- snapshot + (host) broadcast money for per-floor reconcile
    else
        -- Leaving a level (a transition, the death screen): the door list belongs
        -- to the level we just left and nothing rescans it off-level, so drop it
        -- rather than leave stale uids lying around for filterGameplayInput to
        -- resolve against recycled entities. Belt to that function's own screen
        -- guard: with the list empty it short-circuits on its very first line.
        layerDoorUids = {}
        pendingLayerTravel = {}
        doorHeldLast = {}
    end
end

--- The run's FIRST level is starting: scrub every trace of the PREVIOUS run out
--- of the state the engine carries across a warp.
---
--- MUST NOT be hooked to level GENERATION. A capture proved why: on a restart
--- after a whole-party wipe, `ON.PRE_LEVEL_GENERATION` DOES NOT FIRE AT ALL (the
--- breadcrumbs show preLoadScreen, then straight to the floor engaging — no
--- preLevelGeneration, no postLevelGeneration). So this reset never ran, every
--- roster slot kept `health = 0` from the wipe, and the engine spawned NOBODY:
--- three players with `hp=0 pos=(no entity)`, a camera with nothing to follow,
--- and an instant death. It also broke 2.5, whose POST_LOAD_SCREEN hook does
--- `get_position(players[1].uid)` and threw `attempt to index a nil value`
--- because `players[1]` did not exist. The leftover run progress in the same
--- block (level_count=3, time_total=9512, quest_flags=0x10010 on a "fresh" 1-1)
--- is a determinism hazard on top of that.
---
--- So it runs from PRE_LOAD_SCREEN, which always fires and is early enough that
--- health is right BEFORE the engine rebuilds the party. One-shot per run, so
--- calling it from more than one hook is safe.
function applyFreshRunReset()
    -- Gated on levelOrdinal == 0 ONLY: the window between run_start and the first
    -- floor ENGAGING (onGateEngaged increments the ordinal), during which no
    -- gameplay/pickups happen, so re-applying is always safe. It used to be
    -- one-shot (freshResetDone), but a restart fires PRE_LOAD_SCREEN /
    -- PRE_LEVEL_GENERATION more than once and the engine can re-init the spawn
    -- inventory AFTER our single reset ran, leaving players as 0-HP COFFINS that
    -- die instantly (the reported "restart kills everyone; next run is fine").
    -- Now it re-applies at every such callback until the floor engages, so the
    -- LAST write before the spawn is always health=4.
    if levelOrdinal ~= 0 then
        return
    end
    local ok, inv = pcall(function() return get_local_state().items.player_inventory end)
    if DesyncLog ~= nil then
        local hp = "?"
        pcall(function()
            if inv ~= nil then
                hp = string.format("%s/%s/%s/%s",
                    tostring(inv[1] and inv[1].health), tostring(inv[2] and inv[2].health),
                    tostring(inv[3] and inv[3].health), tostring(inv[4] and inv[4].health))
            end
        end)
        DesyncLog.event("applyFreshRunReset count=%d inv_hp_before=%s",
            InputSync.playerCount(), hp)
    end
    if ok and inv ~= nil then
        -- the party's starting kit is 4 bombs + 4 ropes TOTAL, split evenly
        -- across the players (any leftover goes to the earliest slots): e.g.
        -- 2 players -> 2 each, 4 players -> 1 each, 3 players -> 2/1/1.
        local count = InputSync.playerCount()
        if count < 1 then count = 1 end
        local base = math.floor(4 / count)
        local rem = 4 - base * count
        for i = 1, 4 do
            pcall(function()
                local pi = inv[i]
                -- Reset EVERY player in the roster to the clean fresh-run kit,
                -- not just dead ones. A MID-RUN restart leaves the players ALIVE
                -- (health>0), and a health<=0 gate skipped them so they kept an
                -- uneven pre-restart kit (one had all 4 bombs, another none).
                -- Keyed on the roster index i (identical on every machine), so
                -- the even split can't desync.
                if pi ~= nil and i <= count then
                    pi.health = 4 -- fresh run: full HP, not a coffin
                    -- ...and NOT a coffin's occupant either: a stale
                    -- time_of_death makes the next coffin revive this ALIVE
                    -- slot, cloning it (see normalizeCoffinTargets)
                    pi.time_of_death = 0
                    local share = base + ((i <= rem) and 1 or 0)
                    pi.bombs = share
                    pi.ropes = share
                    -- Money is NOT zeroed by our warp-restart (we suppress the
                    -- engine's Quick-Restart on every machine, so its fresh-run
                    -- zeroing never runs). The HUD total is
                    --   Σ(inventory.money + inventory.collected_money_total)
                    --      + state.money_shop_total,
                    -- so the dead run's money survived into the next run. Zero
                    -- all the inventory pieces here (money_shop_total below).
                    pi.money = 0
                    pi.collected_money_total = 0 -- gold banked on previous levels
                    pi.collected_money_count = 0 -- clear the transition gold list
                    pi.poison_tick_timer = -1 -- -1 CURES poison (0 = a tick is due!)
                    pi.cursed = false
                    pi.elixir_buff = false
                    pi.kapala_blood_amount = 0
                    pi.held_item = 0
                    pi.held_item_metadata = 0
                    pi.mount_type = 0
                    pi.mount_metadata = 0
                    pi.companion_count = 0
                    for k = 1, 30 do
                        pi.acquired_powerups[k] = 0
                    end
                end
            end)
        end
    end
    -- Also reset ALL the run-progress state that DRIVES world generation and what
    -- the hosted mods' clock and dice go by (time_total, src/determinism.lua).
    -- An instant restart warps everyone to a fresh 1-1 via moWarp, but warp()
    -- does NOT reset these — it carries them forward. Two ways this desyncs a
    -- restart where somebody waits in the camp for it:
    --   * the continuous players carry their elevated level_count / aggro / kali
    --     and time, so the mods' dice and gen-state differ;
    --   * the one from the camp warps in with CAMP quest/presence
    --     flags while everyone else carries the run's flags — a real per-machine
    --     mismatch. Level 1 still matched off the shared seed, but gen branches on
    --     these flags, forking PRNG consumption, so floor 2's generic enemies
    --     (skeletons/bats) landed differently and desynced.
    -- Every one of these is 0 on a genuinely fresh run, so this is a no-op on a
    -- normal run start and only clears residue on a restart. quest_flags=0 also
    -- CLEARS the QUEST_RESET bit, which is safe (SETTING it triggers a reset; the
    -- restart-suppression logic has already cleared it by floor-1 generation).
    -- Skipped for one who comes into a run (levelOrdinal is that floor's, not 0),
    -- whose flags and level_count are the run's.
    pcall(function()
        local st = get_local_state()
        st.level_count = 0
        st.time_total = 0
        st.time_last_level = 0 -- one game may have loaded a floor more before it heard (dev125)
        st.shoppie_aggro = 0
        st.shoppie_aggro_next = 0
        st.merchant_aggro = 0
        st.kali_favor = 0
        st.kali_status = 0
        st.kali_altars_destroyed = 0
        st.money_shop_total = 0 -- shop-spend/idol-sale tally: also part of the HUD money total
        st.quest_flags = 0
        st.presence_flags = 0
        -- The warp out of the camp sets where the run starts, one from a level leaves it. A game that
        -- was on its way into the last run (Joins) had the floor that it was to come in on there.
        local first = type(module.startedAt) == "table" and module.startedAt[1] ~= nil and module.startedAt or {}
        st.world_start = math.floor(tonumber(first[1]) or 1)
        st.level_start = math.floor(tonumber(first[2]) or 1)
        st.theme_start = math.floor(tonumber(first[3]) or THEME.DWELLING)
    end)
end
-- ------------------------------------------- the run start, for the hosted mods
--
-- In the game a new run reaches its first level with QUEST_FLAG.RESET raised, and a
-- content mod reads that as "a new run starts here". hdmod does its run setup on it,
-- in PRE_LOAD_SCREEN and PRE_LEVEL_GENERATION: it raises quest flags 17, 18 and 19
-- (Udjat eye, black market and drill already spawned) so the game never places its
-- OWN Udjat key and chest, black market or drill on top of the mod's; it settles
-- Yang's turkey pen; it resets its per-run feat counters and character-unlock coffins.
--
-- applyFreshRunReset zeroes quest_flags in both of those callbacks, and ours run
-- before the hosted mod's (registration order), so the mod never saw the flag. The
-- game then placed its own Udjat key and chest as well as hdmod's -- "keys and chests
-- on both floors, sometimes two keys" -- and the floor dumps show exactly that:
-- flag 17 raised by the game itself on the floor it placed them, 18 never at all.
--
-- So on the run's first load the flag is raised again for the hosted mods, AFTER our
-- reset, and taken down again by a callback registered after the hosted mods
-- (installRunResetWindow, from main.lua) -- before the engine acts on the load, so
-- the engine sees exactly what it always did. Every machine raises it at the same
-- point of the same ordered run start, so the mods' setup is identical everywhere.
-- Module fields, not locals: this chunk is at Lua's 200-local limit.
module.runResetShown = false   -- raised by us, and not yet taken down
module.runResetWindow = false  -- the late callbacks that take it down are installed

--- Raise QUEST_RESET for the hosted mods' callbacks, on a fresh run's first load
--- only: the window applyFreshRunReset works in (levelOrdinal 0, before the first
--- floor engages), loading a LEVEL. Never without the late callbacks installed: the
--- flag must not outlive the hosted mods' callbacks, or the engine would act on it.
function module.showRunReset()
    if not module.runResetWindow or levelOrdinal ~= 0 then
        return
    end
    if not runActive or not Network.isInRun() or get_ms() < awaitingRestartUntil then
        return
    end
    local st = get_local_state()
    if st.screen_next ~= SCREEN.LEVEL then
        return
    end
    st.quest_flags = st.quest_flags | QUEST_RESET
    module.runResetShown = true
end

--- Take QUEST_RESET down again, if we are the ones who raised it.
function module.hideRunReset()
    if not module.runResetShown then
        return
    end
    module.runResetShown = false
    local st = get_local_state()
    st.quest_flags = st.quest_flags & ~QUEST_RESET
end

--- Register one of ours for an event whose hosted callbacks are ordered in a room:
--- in a pass of it, a head runs before every one of the hosted mod's callbacks and a
--- tail (`tail` true) after them all (see "the order hosted callbacks run in" in
--- determinism.lua). With no hosted mod, or without Determinism, it is set_callback.
--- @param event any # an ON value
--- @param name string
--- @param fn function
--- @param tail boolean?
--- @return any # the engine's callback id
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

--- Called from main.lua AFTER the hosted mods are loaded. Tails of the ordered
--- passes, so they run after the hosted mods' PRE_LOAD_SCREEN and
--- PRE_LEVEL_GENERATION callbacks, whatever order the engine keeps them in, and before
--- the engine's load. Without a hosted mod they run at the engine's own turn.
function module.installRunResetWindow()
    if module.runResetWindow then
        return
    end
    module.ordered(ON.PRE_LOAD_SCREEN, "eventSync:hideRunReset", function()
        SafeCall("eventSync:hideRunReset", module.hideRunReset)
        local own = module.ownWarp
        if own ~= nil and own.loads ~= nil then
            module.goTo(get_local_state(), own.loads) -- (as in afterTheMods: a mod can also say here where a load goes)
            own.loads = nil
        end
    end, true)
    module.ordered(ON.PRE_LEVEL_GENERATION, "eventSync:hideRunReset", function()
        SafeCall("eventSync:hideRunReset", module.hideRunReset)
    end, true)
    if ON.GUIFRAME ~= nil then -- (this event has no order of ours. What is registered last is called last)
        set_callback(function()
            SafeCall("eventSync:noteAfterTheMods", module.noteAfterTheMods)
        end, ON.GUIFRAME)
    end
    module.runResetWindow = true
end

--- The shared seed while a fresh run is loading. A mod may plan its run before the
--- engine has replaced the previous screen's world, theme and random streams. Use
--- the first value the relay sent, even during a second load before the gate engages.
--- @return integer?
function module.freshLoadSeed()
    if runActive and pendingRunSeed ~= nil and levelOrdinal == 0 then
        return math.tointeger(pendingRunSeed[1])
    end
    return nil
end

--- The seed of a floor that is loaded again (applyPendingWarp), as long as that load goes on. Each
--- game is at another frame as it leaves for it, and one can be a screen behind. So what a mod
--- rolls on the way goes by this and not by the run's time (src/determinism.lua).
--- @return integer?
function module.loadAgainSeed()
    return pendingStateSync ~= nil and pendingRunSeed ~= nil and math.tointeger(pendingRunSeed[1]) or nil
end

--- Enforce the shared seed and roster BEFORE a level starts loading — by
--- generation time the engine may already have derived the layout, and it
--- rebuilds the party from the roster at every level load.
local function onPreLoadScreen()
    if not runActive or not Network.isInRun() then
        return
    end
    -- ABOVE the screen_next check on purpose: a Mama Tunnel encounter is a
    -- SCREEN.TRANSITION, so everything below this line is skipped for exactly
    -- the screen whose contents depend on `savegame.shortcuts`.
    if House ~= nil then
        House.hold(true)
    end
    if get_local_state().screen_next ~= SCREEN.LEVEL then
        return
    end
    -- whoever comes in at this door is one of the party from here on (src/joins.lua)
    if Joins ~= nil then
        Joins.letIn()
    end
    -- BEFORE enforceRoster: the engine rebuilds the party from player_inventory
    -- during this load, so the previous run's health must already be gone or it
    -- spawns coffins — or, when every slot is dead, nobody at all
    applyFreshRunReset()
    module.enforceRoster()
    enforceLevelSeed(true)
    applyStateSync()
    -- AFTER applyStateSync, so a stale time_of_death carried in the host's snapshot
    -- is normalized too (an alive slot must never be a coffin candidate)
    normalizeCoffinTargets()
end

local function onPreLevelGeneration()
    if not runActive or not Network.isInRun() then
        return
    end
    -- BEFORE the level is built: the pet is spawned during generation, and a mod reads the
    -- save there (src/house.lua).
    if House ~= nil then
        House.hold()
    end
    if get_local_state().screen_next ~= SCREEN.LEVEL then
        return
    end
    -- A restart after a whole-party wipe warps everyone to a fresh 1-1, but the
    -- transferred inventory (state.items.player_inventory — health, kit, powerups)
    -- still holds the DEAD run's state. So a non-host restarting via run_start ->
    -- moWarp spawns as a coffin (0 health) and the level instantly re-wipes: a
    -- death -> restart -> death loop. The host escapes it because its own Quick
    -- Restart resets the run. On the run's FIRST level only (levelOrdinal 0 — never
    -- a legit mid-run coffin revive on a later floor), reset EVERY roster player's
    -- transferred inventory to a clean fresh-run start so every machine spawns
    -- identical, LIVING spelunkers with an even kit (the same reset the host's
    -- Quick Restart already applied).
    applyFreshRunReset()
    -- Re-apply whatever a hosted mod's adapter did when it recognised the camp door
    -- this run began at. That recognition happens back at run_start, because it
    -- matches on the camp door and the door is gone once we warp -- but the mod's
    -- own load and reset callbacks run in between, and hdmod's camp setup puts
    -- HD_WORLDSTATE_STATE back to NORMAL. This is the last point before the world is
    -- built, so whatever ran in between loses. Gated the same way applyFreshRunReset
    -- is (levelOrdinal == 0, the window before the first floor engages) and for the
    -- same reason: generation can run more than once in it, so the LAST write before
    -- the level is built has to be ours. A no-op when no adapter recognised a door,
    -- and identical on every machine, so it cannot desync generation.
    if levelOrdinal == 0 and ModHost ~= nil and ModHost.reassertStartDoor ~= nil then
        SafeCall("eventSync:reassertStartDoor", ModHost.reassertStartDoor)
    end
    enforceLevelSeed()
    applyStateSync()
    -- AFTER applyStateSync (see the other call site): an ALIVE slot must never be
    -- left as a coffin candidate, or the next coffin clones it
    normalizeCoffinTargets()
    -- record the generation INPUTS (seed + prng stream state) now that the floor's
    -- seed is applied: if two machines differ HERE the divergence was inherited,
    -- and if they match here but build different worlds it came from the content
    -- mod's own generator (see DesyncLog.genPhase)
    if DesyncLog ~= nil then
        DesyncLog.genPhase("pre")
    end
    -- Publish the seed that ACTUALLY generates this floor, captured HERE.
    --
    -- It used to be captured at POST_LEVEL_GENERATION on the assumption that the
    -- adventure seed had already evolved to the next floor's value. It has not:
    -- the engine evolves it during the NEXT level's load, so the post-gen capture
    -- was the CURRENT floor's seed published under the NEXT floor's ordinal —
    -- always exactly one floor stale. A non-host applied it and generated floor
    -- N with floor N-1's seed, then evolved from there, leaving it permanently
    -- one step behind the host (capture: peer's seq-15 adv_seed was byte-for-byte
    -- the host's seq-5 value, entities diverged from 1-3 on). The rebase meant to
    -- PREVENT drift was the thing creating it.
    --
    -- `levelOrdinal` here is the same value a non-host holds at this floor's
    -- PRE_LOAD_SCREEN (it only increments at gate-engage, after generation), so
    -- this tag matches the lookup in enforceLevelSeed exactly. Both machines
    -- evolve the seed identically, so when this arrives in time it is a no-op,
    -- and when it is late the non-host's own value is already correct — either
    -- way it can no longer force a stale seed.
    pcall(function()
        local a, b = get_adventure_seed(false)
        floorSeedForOrd = { ord = levelOrdinal, seed = { math.floor(a), math.floor(b) } }
    end)
    publishLevelSeed(levelOrdinal)
    -- remember what generates THIS floor: it's the payload a floor resync
    -- rebroadcasts so every machine can regenerate the identical level. Not
    -- captured during an instant-restart limbo (that generation is a local
    -- artifact, not a shared floor).
    if get_ms() >= awaitingRestartUntil then
        local first, second = get_adventure_seed(false)
        currentFloorSeed = { math.floor(first), math.floor(second) }
        currentFloorOrd = levelOrdinal
    end
end

--- Just after a level finishes generating, the adventure seed holds the state
--- that will generate the NEXT level. The world host publishes it (tagged with
--- that upcoming level's ordinal) so every client can rebase the next floor
--- onto it.
local function onPostLevelGeneration()
    if not runActive or not Network.isInRun() then
        return
    end
    local state = get_local_state()
    -- Both bail-outs below are logged: skipping post-generation means no level
    -- seed is captured here, and a capture where the host skipped it for three
    -- consecutive runs is exactly how the "every run after the first desyncs"
    -- bug hid. Naming the guard makes the cause unambiguous next time.
    if state.screen ~= SCREEN.LEVEL then
        -- A TRANSITION generating its own little world is normal and happens at
        -- EVERY floor boundary. Logging that buried the real signal: one capture
        -- had 19 of these, all benign, sitting next to the lines that mattered.
        -- Only a screen that is neither LEVEL nor TRANSITION is worth a line.
        if state.screen ~= SCREEN.TRANSITION and DesyncLog ~= nil then
            DesyncLog.event("post-gen SKIPPED: screen=%s is neither LEVEL nor TRANSITION (no seed captured here)",
                tostring(state.screen))
        end
        return -- transitions/cutscenes don't generate a shared floor
    end
    if get_ms() < awaitingRestartUntil then
        if DesyncLog ~= nil then
            DesyncLog.event("post-gen SKIPPED: restart pending for %d more ms (no seed captured here)",
                math.floor(awaitingRestartUntil - get_ms()))
        end
        return -- host's local reload during an instant restart: not a shared floor
    end
    currentFloor = { w = state.world, l = state.level, t = state.theme }
    -- how much this floor's generation actually consumed: comparing "pre" to
    -- "post" across two machines separates a generator that drew a different
    -- NUMBER of values from inputs that were already different
    if DesyncLog ~= nil then
        DesyncLog.genPhase("post")
    end
    -- the evolved seed is what generates the NEXT floor: the per-floor rebase
    -- broadcasts it, and a floor resync uses it to advance everyone past a
    -- desynced floor (only the world host's copy is ever sent anywhere)
    local first, second = get_adventure_seed(false)
    nextFloorSeed = { math.floor(first), math.floor(second) }
    -- NOTE: deliberately does NOT publish. At this point the adventure seed has
    -- NOT yet evolved to the next floor's value (the engine does that during the
    -- next level's load), so publishing here sent a one-floor-stale seed under a
    -- future ordinal — the desync described at the pre-generation capture above.
    -- nextFloorSeed is still kept: the join / floor-resync paths use it as "the
    -- seed this machine would carry forward", which is a different question.
end

--- Release this floor's coffin hook through the ThemeInfo it was installed on.
--- ONLY safe while that object is still alive, which is why the single caller is
--- POST_LEVEL_GENERATION: the engine is still mid-load and provably holding the
--- theme it just generated from. `add_coffin` is a GENERATION virtual, so the hook
--- has already done its whole job by then and nothing is lost by dropping it here.
--- NEVER clear_callback: that id is not a CallbackId (see the note at coffinHook).
local function releaseCoffinHook()
    local hook = coffinHook
    coffinHook = nil
    if hook == nil or hook.theme == nil or hook.id == nil then
        return
    end
    local released = false
    pcall(function()
        hook.theme:clear_virtual(hook.id)
        released = true
    end)
    if not released and not coffinReleaseWarned then
        -- an Overlunky build without clear_virtual: the hook simply stays on that
        -- ThemeInfo. Bounded (one per floor), inert outside a networked run, and
        -- strictly better than reaching into the wrong registry to remove it.
        coffinReleaseWarned = true
        if DesyncLog ~= nil then
            DesyncLog.event("coffin hook %s could not be released (ThemeInfo:clear_virtual unavailable);"
                .. " left installed -- harmless, but reported once", tostring(hook.id))
        end
    end
end

--- Suppress ONLY the engine's character-UNLOCK coffin (`ThemeInfo:add_coffin`)
--- during networked runs. That coffin's contents come from THIS machine's LOCAL
--- SAVE (the unlocked-characters bitmask), and in our fixed roster OPENING one
--- makes the engine `spawn_player` into a FREE slot (3-4) -> an out-of-roster
--- spelunker we never re-skin (the "duplicate of a live player" + extra HUD row);
--- it is also save-driven, a latent gen divergence. `set_pre_coffin` hooks that
--- ONE virtual and returning true skips it, so the coffin room is never generated.
--- CRUCIALLY it does NOT touch the player-REVIVAL coffin (`add_player_coffin`) or
--- the Dirk coffin (`add_dirk_coffin`) — those are SEPARATE virtuals — so a dead
--- player still gets a revival coffin. (An earlier version destroyed coffins by
--- entity, which wrongly removed revival coffins too — that broke reviving.)
---
--- Must run at PRE_LEVEL_GENERATION, before the engine calls add_coffin. Hooked
--- once per theme id per run (state.theme_info is the current theme's persistent
--- info); the hook body re-checks isInRun so it self-disables outside a networked
--- run (solo keeps its unlock coffins). The hook is released again as soon as
--- generation finishes, by releaseCoffinHook at POST_LEVEL_GENERATION.
local function suppressUnlockCoffins()
    if not Network.isInRun() then
        return
    end
    -- ONLY for the content mod that needs it. This hooks a ThemeInfo virtual and
    -- SKIPS a room the engine adds DURING LEVEL GENERATION. A mod that owns its
    -- own generation and rebuilds state.theme_info every level (force_custom_theme)
    -- has engine internals pulled out from under it, which is exactly what the
    -- known-good 0.14.5 build never did. See Network.fullTreatmentMod.
    if not Network.fullTreatmentMod() then
        return
    end
    local ti = get_local_state().theme_info
    if ti == nil then
        return
    end
    -- A hook still outstanding here means POST_LEVEL_GENERATION did not fire for
    -- the previous floor (it does not, on a post-wipe restart). Its ThemeInfo may
    -- already be freed, so the reference is dropped rather than released -- see the
    -- run-start note. One inert hook is leaked in that rare case; a use-after-free
    -- would take the process down with no Lua error at all.
    coffinHook = nil
    local ok, id = pcall(function()
        return ti:set_pre_coffin(function()
            -- SafeCall for the same reason as doorCanEnter: engine-invoked across
            -- the C++ boundary, so an uncaught error here has no traceback. On the
            -- (currently impossible) error path SafeCall returns nil = falsy = let
            -- the coffin spawn, the safe solo-like default.
            -- exactly `true` (skip the unlock coffin) or NO value (let it spawn)
            local skip = SafeCall("eventSync:preCoffin", function()
                return Network ~= nil and Network.isInRun()
            end)
            if skip == true then
                return true
            end
        end)
    end)
    if ok and id ~= nil then
        coffinHook = { theme = ti, id = id }
    else
        -- never fail silently: if this stops working the character-unlock coffin
        -- comes back and clones a player into a free roster slot
        errorf("suppressUnlockCoffins: set_pre_coffin failed (%s)", tostring(id))
    end
end

--- The world host's seed for an upcoming floor. Only the fixed run host is
--- authoritative; ignore anyone else (and our own echo when we are the host).
--- Storing a seed twice (reliable + the unreliable rebroadcast) is idempotent —
--- the value is the same — so both channels feed this safely.
--- @param payload { n: integer, a: integer, b: integer }
--- @param originSlot integer
local function onLevelSeed(payload, originSlot)
    if type(payload) ~= "table"
        or originSlot ~= Network.hostSlot() or Network.isWorldHost() then
        return
    end
    if not module.sameRun(payload.r) then
        return -- the last run's: its floors are not this run's floors
    end
    local ord = math.floor(tonumber(payload.n) or -1)
    if ord >= 0 then
        hostSeeds[ord] = { math.floor(tonumber(payload.a) or 0),
                           math.floor(tonumber(payload.b) or 0) }
    end
end
-- The UNRELIABLE world channel delivers the same seed too (see the rebroadcast
-- below); inputSync's world-message dispatch routes a {k="seed"} datagram here.
module.applyHostSeed = onLevelSeed

--- A run's identity, the same on every machine: from the seed its run_start carries
--- (a fresh random pair for a new run; who comes into one later gets the same).
--- @param seed any
--- @return integer?
function module.runTokenOf(seed)
    if type(seed) ~= "table" then
        return nil
    end
    local a = math.tointeger(tonumber(seed[1]))
    local b = math.tointeger(tonumber(seed[2]))
    if a == nil or b == nil then
        return nil
    end
    return (a ~ (b << 1)) & 0x7FFFFFFF
end
module.runToken = nil

--- Is a floor seed with run token `r` one of this run's? A seed is stored against a
--- floor's ordinal and used when this machine gets there, which can be long after it
--- arrived. One that set out in the LAST run and arrived after this run's run_start
--- -- the host's rebroadcast is every 300 ms, a simulation server can be a moment
--- behind, and nothing orders the world channel against run_start -- sat waiting
--- for this run's floor of the same number and rebuilt it from the old run's seed:
--- another world. Unmarked (an older sender): taken, as before.
--- @param r any
--- @return boolean
function module.sameRun(r)
    if r == nil or module.runToken == nil then
        return true
    end
    return math.tointeger(tonumber(r)) == module.runToken
end

-- The per-floor levelseed rides the reliable ordered event channel, and a single
-- lost datagram there stalls that ENTIRE channel for one client until it is
-- resent — long enough that the client generates the next floor from its own
-- (drifted) seed, a whole-world divergence (observed: slot 3 built a different
-- 1-3 while the host and slot 2 agreed). Because the seed only has to REPRODUCE
-- the host's value, not be ordered, the host ALSO rebroadcasts the upcoming
-- floor's seed on the UNRELIABLE world channel a few times a second while it is
-- on the current floor. That channel cannot head-of-line-stall, so a non-host
-- that missed the reliable copy still has the seed cached before it gets there.
local SEED_REBROADCAST_MS = 300
local lastSeedRebroadcastMs = 0
local function pollRebroadcastSeed()
    if not runActive or not Network.isInRun() or not Network.isWorldHost() then
        return
    end
    if floorSeedForOrd == nil then
        return
    end
    local now = get_ms()
    if now - lastSeedRebroadcastMs < SEED_REBROADCAST_MS then
        return
    end
    lastSeedRebroadcastMs = now
    Network.sendWorld({
        k = "seed",
        n = floorSeedForOrd.ord,
        a = floorSeedForOrd.seed[1],
        b = floorSeedForOrd.seed[2],
        r = module.runToken,
    })
end

-- -------------------------------------------------------------- floor resync
--- Where the stalled party should advance to, from OUR local vantage. Only
--- meaningful on a machine that already advanced past the stuck floor (it
--- watched the exit door resolve, so it knows the destination even under
--- modded progression). Machines left behind return nil and rely on the
--- ahead machine to report the way.
local function myAdvanceDestination()
    if InputSync.stallDesyncRole() ~= "ahead" then
        return nil
    end
    local state = get_local_state()
    if state.screen == SCREEN.TRANSITION then
        -- between floors: the engine holds where the transition leads
        return { w = state.world_next, l = state.level_next, t = state.theme_next }
    elseif state.screen == SCREEN.LEVEL then
        -- already playing the next floor: this is the destination
        return { w = state.world, l = state.level, t = state.theme }
    end
    -- Transient window (a load fade is in flight, so the screen is momentarily
    -- neither LEVEL nor TRANSITION): fall back to the last floor we finished
    -- generating. Without this, a resync request that happens to fire during
    -- the fade carried NO destination, the host couldn't build a warp, and the
    -- whole party stayed frozen until the next detection cycle (often reading
    -- as "the resync just doesn't work").
    if currentFloor ~= nil then
        return { w = currentFloor.w, l = currentFloor.l, t = currentFloor.t }
    end
    return nil
end

--- Host only: send everyone (host included) to `dest`, generated from the
--- host's authoritative seed, on an agreed fresh input sequence safely above
--- anything any machine has reached. Returns true when actually sent.
--- @param dest { w: integer, l: integer, t: integer }?
--- @param withRunFlags boolean? # also sync quest/presence flags. A STALL resync
---   leaves them out (peers already share them — the proven path). A per-floor
---   DIGEST resync sets it: a client whose flags drifted needs them, or its floor
---   never converges to the host's and it stays lost.
--- @return boolean
local function broadcastFloorWarp(dest, withRunFlags)
    if dest == nil then
        return false
    end
    -- pick the seed that generates the destination in the host's world: the
    -- floor we're already standing on has its own captured generator seed;
    -- a floor past ours is generated by our evolved (post-generation) seed
    local seed, ord
    if currentFloor ~= nil and currentFloorSeed ~= nil
        and dest.w == currentFloor.w and dest.l == currentFloor.l
        and dest.t == currentFloor.t then
        seed, ord = currentFloorSeed, currentFloorOrd
    elseif nextFloorSeed ~= nil then
        seed, ord = nextFloorSeed, currentFloorOrd + 1
    else
        return false
    end
    local mySeq = InputSync.position()
    Network.sendEvent("floor_warp", {
        w = dest.w, l = dest.l, t = dest.t,
        a = seed[1], b = seed[2], ord = ord, q = mySeq + 8,
        st = captureStateSync(withRunFlags),
        dk = InputSync.droppedSlots(ord == currentFloorOrd), -- (whose things lie, or lay, in our world)
        -- whoever is sent past a door has not taken what it said of that (dev131)
        house = House ~= nil and House.counts() or nil,
    })
    return true
end

--- The per-floor world digest agreed with the host: clear the resync loop guard
--- so the next genuine mismatch is allowed to auto-correct again.
function module.onFloorClean()
    digestResyncStreak = 0
end

--- Non-host only: our freshly generated floor's fingerprint differs from the world
--- host's (InputSync.checkFloorDigest). Ask the host to re-broadcast THIS floor on
--- its authoritative seed + state so we regenerate its exact world in place (never
--- an advance — we haven't gone anywhere, the floor is just wrong). Rate-limited
--- like every resync, and bounded by MAX_DIGEST_RESYNCS so a divergence the state
--- snapshot can't heal leaves the on-screen notice up instead of warp-looping.
--- @param autoSeq integer? # only for a confirmed AUTO RESYNC FLOOR offer
--- @param autoFrame integer?
function module.requestFloorRegen(autoSeq, autoFrame)
    -- Every way out says so (dev99): room OAJZ asked for one after a drill came back
    -- different, and neither machine's log told whether it was sent, or why not.
    -- Once per reason a few seconds: some callers ask every frame.
    local function notAsked(why)
        local at = get_ms()
        if DesyncLog ~= nil and DesyncLog.event ~= nil
            and (module.regenNotAskedWhy ~= why or at - (module.regenNotAskedAt or 0) > 5000) then
            module.regenNotAskedWhy, module.regenNotAskedAt = why, at
            DesyncLog.event("resync of this floor NOT asked for: %s", why)
        end
    end
    if not runActive or not Network.isInRun() or not InputSync.hasStarted() then
        return notAsked("not in a run")
    end
    if Network.isWorldHost() then
        -- the host's world is the reference; it never regenerates to itself
        return notAsked("this machine is the world host, whose world is the reference")
    end
    if Joins ~= nil and Joins.isNew() then
        return notAsked("this game has just come into the run, and nobody loads a floor again for that")
    end
    local now = get_ms()
    if now < awaitingRestartUntil or now - lastResyncMs < 8000 then
        return notAsked(now < awaitingRestartUntil and "a restart is on its way"
            or "a resync was asked for less than 8 s ago")
    end
    if digestResyncStreak >= MAX_DIGEST_RESYNCS then
        -- gave up on THIS floor: repeated resyncs didn't converge, don't warp-loop
        return notAsked("this floor's resyncs did not hold")
    end
    if digestGaveUp then
        -- persistent whole-run divergence: stop, notice stays up
        return notAsked("resyncs are given up for this run")
    end
    if currentFloor == nil then
        return notAsked("no floor generated yet")
    end
    -- Circuit breaker: resyncing this OFTEN across a run means something keeps
    -- diverging that a floor resync can't heal (a mod behaving non-deterministically,
    -- or run state kept in mod-lua a game-state snapshot can't touch). Stop warping —
    -- every regen double-generates the floor, which advances run progress (it's what
    -- wiped the "robbed a shopkeeper" aggro) — and tell the players once.
    local recent = {}
    for _, t in ipairs(digestResyncTimes) do
        if now - t < DIGEST_GIVEUP_WINDOW then
            recent[#recent + 1] = t
        end
    end
    digestResyncTimes = recent
    if #digestResyncTimes >= DIGEST_GIVEUP_COUNT then
        digestGaveUp = true
        errorf("persistent world divergence — giving up auto-resync for this run")
        toast("Worlds keep diverging — a mod is non-deterministic here. Restart the run; if it keeps happening, confirm BOTH players run the exact same mod versions.")
        return
    end
    digestResyncTimes[#digestResyncTimes + 1] = now
    digestResyncStreak = digestResyncStreak + 1
    lastResyncMs = now
    if DesyncLog ~= nil and DesyncLog.event ~= nil then
        DesyncLog.event("resync of this floor (%d-%d) asked of the world host", currentFloor.w,
            currentFloor.l)
    end
    Network.sendEvent("resync_req",
        { regen = 1, w = currentFloor.w, l = currentFloor.l, t = currentFloor.t, r = module.runToken,
            auto = autoSeq, frame = autoFrame })
end

--- Called (rate-limited) when the lockstep gate has been stalled against a
--- live peer on a different sequence — the "waiting for all players" freeze.
--- The resync always moves the party FORWARD, never back onto the desynced
--- floor (advancing is the only escape that can't loop).
function module.requestFloorResync()
    if not runActive or not Network.isInRun() or not InputSync.hasStarted()
        or (ServerReturn ~= nil and ServerReturn.onTrial()) then
        return
    end
    -- (behind: with somebody else stuck below us, who is new asks like everybody)
    if Joins ~= nil and Joins.isNew() and InputSync.stallDesyncRole() == "behind" then
        Joins.cannot("behind", InputSync.position())
        return
    end
    local now = get_ms()
    if now < awaitingRestartUntil or now - lastResyncMs < 8000 then
        return
    end
    local dest = myAdvanceDestination()
    if Network.isWorldHost() then
        -- a host left behind doesn't know the way; it waits for the ahead
        -- machine's resync_req (which carries the destination) instead —
        -- don't burn the rate limit on a broadcast we cannot make
        if broadcastFloorWarp(dest) then
            lastResyncMs = now
        end
    else
        lastResyncMs = now
        Network.sendEvent("resync_req", dest or {})
    end
end

--- A non-host machine detected the deadlock; only the world host answers.
--- The request carries the destination when the requester is the machine
--- that advanced; an empty request is just a nudge (useful when the HOST is
--- the one that advanced and its own detector hasn't fired yet).
local function onResyncReq(payload, originSlot)
    if originSlot == 0 then
        module.floorAgain(payload)
        return
    end
    if not Network.isWorldHost() or originSlot == Network.slot then
        return
    end
    if not runActive or not Network.isInRun() then
        return
    end
    local now = get_ms()
    if now < awaitingRestartUntil or now - lastResyncMs < 8000 then
        if type(payload) == "table" and tonumber(payload.regen) == 1 and DesyncLog ~= nil
            and DesyncLog.event ~= nil then
            DesyncLog.event("resync asked by slot %s: not answered, one went out moments ago",
                tostring(originSlot))
        end
        return
    end
    -- A per-floor world-digest mismatch (regen=1): a client's copy of THIS floor
    -- generated differently. Re-broadcast the floor we are standing on, on our
    -- authoritative seed + state, so the client regenerates our exact world in
    -- place. Guarded so a stale request can't warp anyone off their floor: only
    -- when we are still ON a level and it is the exact floor the client named.
    if type(payload) == "table" and tonumber(payload.regen) == 1 then
        if not module.sameRun(payload.r) then
            return -- still 1-1 after an instant restart, but a different run
        end
        -- The automatic fallback costs everyone this floor's progress.
        -- Verify our offer again, and remember the ordinal across a
        -- regeneration, which changes the sequence but keeps the floor.
        local auto = payload.auto ~= nil
        if auto and (payload.r == nil or not Network.isServer()
            or module.simRun.autoFloor == currentFloorOrd
            or not InputSync.canRecover(originSlot, payload.auto, payload.frame)) then
            return
        end
        local answered = currentFloor ~= nil and currentFloorSeed ~= nil
            and math.floor(tonumber(payload.w) or -1) == currentFloor.w
            and math.floor(tonumber(payload.l) or -1) == currentFloor.l
            and get_local_state().screen == SCREEN.LEVEL
            and get_local_state().loading == FADE.NONE
            and broadcastFloorWarp(currentFloor, true) -- WITH run flags: it came out differently
        if answered then
            if auto then
                module.simRun.autoFloor = currentFloorOrd
            end
            lastResyncMs = now
        end
        if DesyncLog ~= nil and DesyncLog.event ~= nil then
            DesyncLog.event("resync of %s-%s asked by slot %s: %s", tostring(payload.w),
                tostring(payload.l), tostring(originSlot), answered and "this floor sent again"
                or "not answered (another floor, a load under way, or no seed of it)")
        end
        return
    end
    local dest = nil
    if type(payload) == "table" and tonumber(payload.w) ~= nil then
        dest = {
            w = math.floor(tonumber(payload.w)),
            l = math.floor(tonumber(payload.l) or 1),
            t = math.floor(tonumber(payload.t) or 1),
        }
    end
    -- ONLY a death plea may fall back to regenerating the CURRENT floor
    -- (the requester's whole party died in ITS diverged world — there is no
    -- forward destination, and a fresh start with the host's authoritative
    -- state beats letting the run collapse). A generic stall nudge must
    -- NEVER take that fallback: it can arrive while this machine is mid
    -- transition — before its own stall detector classifies anything — and
    -- currentFloor still points at the floor everyone just LEFT, so the
    -- fallback would warp the party backwards and undo the advance.
    local deathPlea = type(payload) == "table" and tonumber(payload.death) == 1
    if broadcastFloorWarp(dest or myAdvanceDestination()
        or (deathPlea and currentFloor or nil)) then
        lastResyncMs = now
    end
end

--- The relay: this floor came out differently on some of the games, and `by` has the one the
--- room goes by (server/referee.py). That game sends everybody there once more, with its seed and
--- all it carried there, whether it is the world host or not. The others take it from that one.
--- @param p { w: integer, l: integer, by: integer }
function module.floorAgain(p)
    if type(p) ~= "table" or (Network.refLevel or 0) < 2 or not runActive or not Network.isInRun() then
        return
    end
    module.warpFrom = math.tointeger(tonumber(p.by))
    if module.warpFrom ~= Network.slot then
        return
    end
    local state = get_local_state()
    local sent = get_ms() >= awaitingRestartUntil and currentFloor ~= nil and currentFloorSeed ~= nil
        and p.w == currentFloor.w and p.l == currentFloor.l
        and state.screen == SCREEN.LEVEL and state.loading == FADE.NONE and broadcastFloorWarp(currentFloor, true)
    if sent then
        lastResyncMs = get_ms()
    end
    if DesyncLog ~= nil and DesyncLog.event ~= nil then
        DesyncLog.event("the relay goes by our %s-%s: %s", tostring(p.w), tostring(p.l), sent
            and "sent to everybody" or "not sent (another floor, a load under way, or no seed of it)")
    end
end

--- Every machine (host included, via its own echo) applies the resync warp.
--- Deferred while a load is in flight: warping mid-fade is asking for trouble.
--- @param payload { w:integer, l:integer, t:integer, a:integer, b:integer, ord:integer, q:integer }
--- @param originSlot integer
local function onFloorWarp(payload, originSlot)
    if originSlot ~= Network.hostSlot() and originSlot ~= module.warpFrom then
        return
    end
    if originSlot == module.warpFrom then
        module.warpFrom = nil
    end
    if not runActive or not Network.isInRun() then
        return
    end
    pendingWarp = payload
    InputSync.loadsAgain(math.floor(tonumber(payload.q) or 0))
end

local function applyPendingWarp()
    if pendingWarp == nil then
        return
    end
    if not runActive or not Network.isInRun() then
        pendingWarp = nil
        return
    end
    if get_local_state().loading ~= FADE.NONE then
        return -- wait out the in-flight load, then warp
    end
    -- ...and wait out a content mod's own pause (the fade pause, 2, raised with no
    -- load in flight -- inputSync's modUiPause). hdmod's story journal is one: when
    -- the player closes it, hdmod writes `state.loading = FADE.IN` to resume its
    -- fade, which overwrites the FADE.OUT that warp() just started. The warp is
    -- silently cancelled on this machine only, the gate takes hdmod's fade as the
    -- warp's load boundary and engages the rebased sequence on the OLD floor, while
    -- every other machine regenerates it: a FLOOR DESYNC for the rest of the run.
    -- Holding the payload keeps rebase and warp together; they run once it closes.
    if (get_local_state().pause & 2) ~= 0 then
        return
    end
    local p = pendingWarp
    pendingWarp = nil
    pendingRunSeed = { math.floor(tonumber(p.a) or 0), math.floor(tonumber(p.b) or 0) }
    pendingStateSync = type(p.st) == "table" and p.st or nil
    if House ~= nil and p.house ~= nil then
        House.take(p.house)
    end
    levelOrdinal = math.floor(tonumber(p.ord) or 0)
    hostSeeds = {}
    -- a rebase can move the ordinal BACKWARDS, so forget what we published or the
    -- idempotence guard would suppress a seed the party now needs again
    floorSeedForOrd = nil
    publishedSeedOrd = nil
    runEndedNoticeMs = nil
    InputSync.rebase(math.floor(tonumber(p.q) or 0))
    if type(p.dk) == "table" then
        InputSync.setDropped(p.dk)
    end
    errorf("floor resync: warping to %s-%s on the host's seed",
        tostring(p.w), tostring(p.l))
    if DesyncLog ~= nil then
        DesyncLog.event("RESYNC WARP -> %s-%s (theme %s) on host seed, rebase seq=%s ord=%d",
            tostring(p.w), tostring(p.l), tostring(p.t), tostring(p.q), levelOrdinal)
    end
    -- a party that needed resyncing had desynced: this run's log is one to send
    if LogShip ~= nil and LogShip.noteDesync ~= nil then
        -- a follow-up: after a popup's log, the warp alone does not send the run again
        pcall(LogShip.noteDesync, string.format("RESYNC WARP to %s-%s", tostring(p.w), tostring(p.l)),
            false, true)
    end
    toast(string.format("Players desynced — resyncing to floor %s-%s!",
        tostring(p.w), tostring(p.l)))
    moWarp(math.floor(tonumber(p.w) or 1), math.floor(tonumber(p.l) or 1),
        math.floor(tonumber(p.t) or 1), nil, p.clk)
end

-- -------------------------------------------------------------- instant restart

--- The host asks the server to re-roll a seed and broadcast a fresh run_start
--- to everyone. Resent under one nonce until run_start arrives, so a lost
--- datagram can't strand the request.
local function hostBeginRestart()
    -- A restart is the players' to ask for. Room EVVR's server, passing through its
    -- own menus, asked anyway and drew `not_host` from the relay four times.
    if Network.isServer() then
        if DesyncLog ~= nil then
            DesyncLog.event("hostBeginRestart skipped: a simulation server never restarts the run")
        end
        return
    end
    -- Nor does anybody restart the run that the others are in without them. The relay says so as well (restartRefused), but the
    -- host's game would be asked before that for what the mods are on, in the middle of the run.
    if module.runWithoutUs() or Network.roomStarted and not Network.isInRun() and get_local_state().screen == SCREEN.CAMP then
        lobbyRestartAttempts = 0
        module.tellRunIsOn()
        return
    end
    if DesyncLog ~= nil then
        DesyncLog.event("hostBeginRestart -> requesting run_start")
    end
    awaitingRestartUntil = get_ms() + 10000
    lastResyncMs = get_ms() -- keep the stall detector quiet meanwhile
    restartNonce = string.format("r%d", get_ms())
    restartResendMs = get_ms()
    -- the screen it is pressed on, said again with every resend: a simulation server
    -- only takes a run that starts from the screen its own game is on (dev89)
    module.restartFrom = module.screenClass(false)
    Network.lastErrorCode = nil -- what comes back now is the answer to this
    if module.everybodyHasIt() then
        Network.requestRestart(restartNonce, module.restartFrom)
    else
        restartResendMs = 0 -- (it goes as soon as they do, see pollRestartResend)
    end
end

--- @return integer # how many players have voted this round
local function countRestartVotes()
    local votes = 0
    for _ in pairs(restartVotes) do
        votes = votes + 1
    end
    return votes
end

--- Count votes and, once every present player has voted, restart. Every machine
--- clears its tally in lockstep; one of them asks the server (which dedups the
--- request), and run_start then reloads everyone together. It is the lowest slot still
--- in the run (dev131). Until then it was the lobby host, who may be in the camp and
--- have no vote to count: then nobody asked, and the restart never came.
local function tallyRestartVotes()
    if not runActive or not Network.isInRun() then
        return
    end
    local total = InputSync.activePlayers()
    if total <= 0 then
        return
    end
    local votes = countRestartVotes()
    if votes >= total then
        restartVotes = {}
        restartVoteDeadline = nil
        restartVoted = false
        if DesyncLog ~= nil then
            DesyncLog.event("restart vote PASSED (%d/%d) host=%s", votes, total, tostring(Network.isHost()))
        end
        if InputSync.lowestActiveSlot() == Network.slot then
            hostBeginRestart()
        end
    end
end

--- Broadcast our restart vote (comes back to everyone, including us, stamped
--- with our slot).
local function castRestartVote()
    restartVoteDeadline = get_ms() + RESTART_VOTE_TTL
    if DesyncLog ~= nil then
        DesyncLog.event("restart vote CAST (my slot %s)", tostring(Network.slot))
    end
    Network.sendEvent("restart_vote", {})
end

--- @param payload any
--- @param originSlot integer
local function onRestartVote(payload, originSlot)
    if not runActive or not Network.isInRun() or originSlot == 0 then
        return
    end
    restartVotes[originSlot] = true
    restartVoteDeadline = restartVoteDeadline or (get_ms() + RESTART_VOTE_TTL)
    local votes = countRestartVotes()
    if DesyncLog ~= nil then
        DesyncLog.event("restart vote from slot %d -> %d/%d", originSlot, votes, InputSync.activePlayers())
    end
    toast(string.format("Restart vote: %d/%d — everyone must press instant restart",
        votes, InputSync.activePlayers()))
    tallyRestartVotes()
end

--- Expire an incomplete vote so a single stray press doesn't linger forever.
local function pollRestartVote()
    if restartVoteDeadline ~= nil and get_ms() >= restartVoteDeadline then
        restartVoteDeadline = nil
        restartVoted = false
        if next(restartVotes) ~= nil then
            restartVotes = {}
            toast("Restart vote expired")
        end
    end
end

--- The state, but only when the engine has raised the run-reset flag -- i.e. the
--- probe below, named so it can be protected without allocating a closure.
--- @return StateMemory?
local function readQuestResetState()
    local st = get_local_state()
    if (st.quest_flags & QUEST_RESET) ~= 0 then
        return st
    end
    return nil
end

-- Local-only screens reachable from the in-run pause menu. Opening one starts a
-- REAL screen load, which takes that machine out of the shared simulation.
-- Deliberately NOT MENU/TITLE: quitting to the menu is the leave path, owned by
-- pollQuitLeave.
local MENU_SCREENS = {}
pcall(function()
    MENU_SCREENS[SCREEN.OPTIONS] = true
    MENU_SCREENS[SCREEN.PLAYER_PROFILE] = true
    MENU_SCREENS[SCREEN.LEADERBOARD] = true
end)
local menuScreenNoticeMs = 0

-- Where this game was going, as of its last frame without a press: on which screen that was, how
-- far its fade, to which screen, and which floor comes next.
module.goes = {}

--- @param state StateMemory
function module.noteGoing(state)
    if MENU_SCREENS[state.screen_next] then
        return -- (that is called off as well, see suppressMenuScreens)
    end
    local goes = module.goes
    goes.on, goes.loading, goes.screen = state.screen, state.loading, state.screen_next
    goes.w, goes.l, goes.t = state.world_next, state.level_next, state.theme_next
    goes.left, goes.length, goes.held, goes.time = state.fade_timer, state.fade_length, state.pause & 2 ~= 0, state.time_level
end

--- ...and once more after the hosted mods' own callbacks before an update, after one and for the picture. One that closes its book there lets the floor fade
--- in, and a press right after that took it back for good: that game stood there. (A mod can press it as well, and a way that it takes right after a press is
--- that restart too. suppressRestartFade calls it off, and before the update that is about to come if there is one: the world stands still in a fade, and that of
--- this game would be a frame behind the others' from then on.)
--- @param updates boolean? # an update is about to come
function module.noteAfterTheMods(updates)
    local state = get_local_state()
    module.carryOn(state)
    if state.quest_flags & QUEST_RESET ~= 0 or get_ms() < restartSuppressUntil and (state.loading == FADE.OUT or state.loading == FADE.LOAD) then
        if updates and Network.isInRun() and not module.warpIsOurs(state) then
            module.suppressRestartFade()
        end
    elseif module.goes.on == state.screen then
        module.noteGoing(state)
    end
end

function module.noteBeforeAnUpdate()
    module.noteAfterTheMods(true)
end

--- Everybody is dead, and this game is on its way to the death screen, as every other one in the run
--- is. A press does not take that back (dev131). It did, for half a second, and that game stood on
--- a floor of its own with everybody dead, while the others were through and left the room.
--- @param state StateMemory
--- @return boolean
function module.toTheEnd(state)
    return state.screen == SCREEN.LEVEL and state.loading ~= FADE.NONE and state.screen_next == SCREEN.DEATH
        and InputSync.wiped() and not module.goes.killed
end

--- A restart was pressed and is not to happen: everything goes on as if it had not been pressed.
--- The press writes its own destination over the one there was (the engine 1-1, a mod a place of
--- its own). Until dev129 a transition's door led back to the floor we had come from then, and
--- who pressed it while the party was leaving a floor stayed there alone. Until dev133 that was so
--- on any other way than through a door or to the death screen: a mod's to another floor, and
--- whoever had just ended their adventure. And until dev135 a screen that was fading in stood for good:
--- the game holds the world by a pause (2) from the start of a load on, and takes it down itself only as
--- that fade is over. The others waited. Dev138: the update that ends that fade moves the world as well. If
--- the press came in that very one, the fade is over and is not put back. Else that one would be played
--- twice, and this game would be a frame ahead of the others for the whole floor.
--- @param state StateMemory
--- @return boolean # whether this game was on its way to another screen before the press: that fade goes on
function module.unpress(state)
    local goes, screen = module.goes, state.screen
    local here = goes.on == screen
    local leaving = here and (goes.loading == FADE.OUT or goes.loading == FADE.LOAD)
    state.screen_next = leaving and goes.screen or screen
    if goes.w ~= nil and (here or screen == SCREEN.TRANSITION) then
        state.world_next, state.level_next, state.theme_next = goes.w, goes.l, goes.t
    else
        state.world_next, state.level_next, state.theme_next = state.world, state.level, state.theme
    end
    if leaving then
        return true
    end
    local held = state.pause & 2 ~= 0
    local over = here and goes.loading == FADE.IN and goes.time ~= state.time_level
    if here and goes.loading == FADE.IN and not over or not here and held then -- (or else the load has only just been made)
        state.loading = FADE.IN
        if here then
            pcall(function() state.fade_timer, state.fade_length = goes.left, goes.length end)
        end
    else
        state.loading = FADE.NONE
        if held and here and (over or not goes.held) then
            state.pause = state.pause & ~2 -- (what was called off had gone so far. A mod's own stays)
        end
    end
    return false
end

--- Whether a fade that begins a moment after a press is the party's own way: through a door, to the end of the game, or wherever a mod takes them. A restart
--- goes to where a run begins, which is 1-1 or the place where this one did, and a transition's door may lead there as well. Until dev135 any way but
--- the one through a door was taken for the restart's, and whoever had pressed it just before that stayed behind. (No hosted mod hears
--- of a press that is taken back, so none sends it to a place of its own. Whether the way to the death screen is the party's is toTheEnd's to say.)
--- @param state StateMemory
--- @return boolean
function module.isThePartysWay(state)
    local goes, w, l, t = module.goes, state.world_next, state.level_next, state.theme_next
    if state.screen_next ~= SCREEN.LEVEL then
        return state.screen_next ~= SCREEN.DEATH
    end
    return state.screen == SCREEN.TRANSITION and w == goes.w and l == goes.l and t == goes.t
        or (w ~= 1 or l ~= 1) and (w ~= state.world_start or l ~= state.level_start or t ~= state.theme_start)
end

--- Called from inputSync's PRE_UPDATE every frame. If the player triggered an
--- instant restart mid-run, squash its fade before it can disengage the
--- lockstep gate — otherwise the presser stops feeding inputs (freezing the
--- party) and re-engages on a bumped sequence (dragging everyone to 1-1 via a
--- floor resync). We clear the reset flag AND cancel the pending transition
--- (screen_next / loading) each frame for a short window, keep the gate engaged,
--- and cast one vote. The run only restarts once everyone votes, via run_start.
---
--- Runs in PRE_UPDATE specifically because it fires DURING the restart's fade
--- (GAMEFRAME does not), so the fade is killed on its very first frame. Our own
--- synchronized warps set suppressWarpUntil and are left alone, so real
--- restarts still happen for the whole party together.
function module.suppressRestartFade()
    -- EVERY guard below used to bounce a press in total silence, so "I pressed
    -- restart and nothing happened" left no evidence anywhere -- the only line the
    -- whole path could produce was `restart vote CAST`, which by definition is
    -- absent in exactly the case worth diagnosing. Report the flag WHENEVER it is
    -- set, before anything can decline it, naming the guard that did. Rate-limited
    -- because the flag stays raised for several frames per press.
    -- pcall(fn) rather than pcall(closure): PRE_UPDATE, so once per simulated
    -- frame. The flag read stays INSIDE the protected call, exactly as it was --
    -- pulling it out would turn a silently skipped frame into a logged error.
    local okProbe, probeState = pcall(readQuestResetState)
    local probe = nil
    if okProbe then
        probe = probeState
    end
    if probe ~= nil and DesyncLog ~= nil and get_ms() >= restartSeenNoticeMs then
        restartSeenNoticeMs = get_ms() + 400
        local why = "claimed"
        if not runActive or not Network.isInRun() then
            why = "IGNORED: not in a run (runActive=" .. tostring(runActive)
                .. " inRun=" .. tostring(Network.isInRun()) .. ")"
        elseif module.warpIsUnderWay() then
            why = "IGNORED: our own warp is on its way"
        elseif get_ms() < suppressWarpUntil then
            why = string.format("IGNORED: inside our own warp window (%d ms left)",
                math.floor(suppressWarpUntil - get_ms()))
        elseif probe.screen ~= SCREEN.LEVEL and probe.screen ~= SCREEN.TRANSITION then
            why = "IGNORED: screen is not a level/transition"
        elseif restartVoted then
            why = "already voted this round; waiting on the others"
        end
        DesyncLog.event(
            "restart flag SEEN on %s-%s: %s | screen=%s screen_next=%s loading=%s voted=%s votes=%d/%d",
            tostring(probe.world), tostring(probe.level), why,
            tostring(probe.screen), tostring(probe.screen_next), tostring(probe.loading),
            tostring(restartVoted), countRestartVotes(), InputSync.activePlayers())
    end
    if not runActive or not Network.isInRun() then
        return
    end
    local state = get_local_state()
    if module.warpIsOurs(state) then
        module.goes.on = nil
        -- our own synchronized warp (run_start / resync): let it proceed. If the flag is up and that warp has not raised it, we have raised it for
        -- the mods and they have heard it, or this is a press.
        module.carryOn(state)
        local own = module.ownWarp
        if own ~= nil and not own.through and own.tells ~= "not yet" and state.quest_flags & QUEST_RESET ~= 0
            and (not own.raised or own.tells ~= nil and own.run ~= "camp") then
            module.warpGoesOn(state)
        end
        if own ~= nil and own.tells == "heard" then
            own.tells = nil
        end
        return
    end
    local screen = state.screen
    if screen ~= SCREEN.LEVEL and screen ~= SCREEN.TRANSITION then
        return -- the post-wipe death screen is handled at PRE_LOAD_SCREEN
    end
    local pressed = (state.quest_flags & QUEST_RESET) ~= 0
    if pressed then
        -- the player just pressed instant restart: open/refresh the squash
        -- window and count one vote for this round
        restartSuppressUntil = get_ms() + 500
        -- (it is not known to, but should a press itself kill the party, that is not its end)
        module.goes.killed = not module.goes.wiped and InputSync.wiped()
        if not restartVoted then
            restartVoted = true
            castRestartVote()
        end
    end
    if get_ms() < restartSuppressUntil then
        pcall(function()
            state.quest_flags = state.quest_flags & ~QUEST_RESET
            -- Undo the restart transition if a fade toward it is in flight. This
            -- used to also require screen_next == SCREEN.LEVEL, i.e. it assumed a
            -- quick restart always heads for a LEVEL. Spelunky 2.5 breaks that: it
            -- redirects a restart to its WARP ZONE, so screen_next is something
            -- else, the cancel never ran, and the machine rode the fade into its
            -- own private warp zone while everyone else stayed put — the reported
            -- "restart puts you in your own game". Whatever the destination, a
            -- suppressed restart must go NOWHERE; the fade being in flight is the
            -- only condition that matters.
            -- Except where the party is leaving anyway (dev129): the engine does not begin that
            -- fade a second time, and the others go. And a restart's own fade leads away. One that a
            -- screen comes in with is not touched (dev136).
            if pressed or (state.loading == FADE.OUT or state.loading == FADE.LOAD) and not module.isThePartysWay(state)
                    and not module.toTheEnd(state) then
                module.unpress(state)
            end
        end)
    end
    module.noteGoing(state)
    module.goes.wiped = InputSync.wiped()
end

--- A press that is taken back is heard by no hosted mod (dev136). The game makes one in the middle of an update, and the scripts are told right at the end
--- of that one: ON.RESET, ON.LOADING. suppressRestartFade came after that, before the next update. So the mods of whoever had pressed it began their run
--- anew, and the others' did not. From then on that game's floors were not the others' any more.
---
--- So it is looked for after every update as well, before a mod's callbacks for that. And before those for the two events, in case a script has
--- raised the flag. When a run does begin again, the mods of every game hear of it, once and in the same place (pollMoWarp).
--- @param event integer # ON.POST_UPDATE, ON.RESET or ON.LOADING
--- @return boolean? # false: what this event is about is not so any more (runPass in determinism.lua)
function module.hidePress(event)
    local rb = rawget(_G, "Rollback")
    if rb ~= nil and rb.resimulating == true and rb.forwarding ~= true then
        return nil -- (a replay: it was taken back the first time)
    end
    local own, state = module.ownWarp, get_local_state()
    local ours = event ~= ON.POST_UPDATE and module.loadIsOurs() and Determinism ~= nil and Determinism.inPass(event)
    local goesOn = nil
    module.carryOn(state)
    if ours and event == ON.LOADING then
        own.told = own.told or {}
        if own.told[state.loading] then
            own.before, own.loads = nil, nil
            return false -- (they have heard of that already. It was called off in between)
        end
        own.told[state.loading] = true
    end
    if own ~= nil and own.tells ~= nil then
        if event == ON.RESET then
            own.tells = "heard"
        end
    elseif event == ON.LOADING and ours and own.run ~= nil then
        -- They hear of a load twice: as the screen begins to fade out, and right before it (FADE.LOAD). Alone the flag is up both times, and a mod with
        -- an order of levels of its own knows by it that this is not the way out of a level. So it is up again for these callbacks, and for nobody else.
        if state.quest_flags & QUEST_RESET == 0 and not module.isTheirWay(state.screen_next) then
            module.keepOurWay(state)
            state.quest_flags, own.shown = state.quest_flags | QUEST_RESET, true
        end
    elseif state.quest_flags & QUEST_RESET ~= 0 or get_ms() < restartSuppressUntil then
        local loading = state.loading
        SafeCall("eventSync:suppressRestartFade", module.suppressRestartFade)
        if event == ON.RESET then
            goesOn = state.quest_flags & QUEST_RESET ~= 0
        elseif event == ON.LOADING then
            goesOn = state.loading == loading
        end
    end
    if own ~= nil then
        own.before, own.loads = ours and module.headingFor(state) or nil, nil
    end
    return goesOn
end

--- The hosted mods have heard that a run begins, or of its load, and one of them may have sent it somewhere else. A run out of the camp goes there, as
--- alone. One that begins again goes where the room has it, as it did until dev135, when a mod had no say in that but on the game of who had pressed it: some
--- have a place for that which is no floor of a run. But another floor stands that a mod has rolled for as it heard of the load: all games roll the same.
---
--- No mod has a say in any other warp of ours: to the floor that is loaded again, to that of a run which this game comes into, or to the camp. One with an
--- order of levels of its own takes such a load for the way out of the level that it is on, and goes to the next one. So what they have changed is put
--- back, and no more than that: the player may have ended their adventure in that fade, and goes to the camp.
--- @param event integer # ON.RESET or ON.LOADING
function module.afterTheMods(event)
    local own, state = module.ownWarp, get_local_state()
    if own == nil or own.before == nil then
        return
    end
    local before, now = own.before, module.headingFor(state)
    local changed = table.concat(now, "-") ~= table.concat(before, "-")
    own.before = nil
    if changed and own.run ~= nil and not module.isTheirWay(before[1]) and (own.run == "camp" or event == ON.LOADING and now[1] == SCREEN.LEVEL) then
        -- (out of the camp the game goes there by itself. Whoever has not come from there has to be led after the others: the flag of its own is not up)
        own.to = not (own.run == "camp" and own.raised) and now or nil
    elseif changed then
        module.goTo(state, before)
    end
    if own.shown then
        own.shown = nil
        module.warpGoesOn(state)
    end
end

-- ------------------------------------------------- transition exit barrier
--
-- Two machines enter a transition on the same frame and leave it on different
-- ones. From the two-machine capture: both logged the transition at seq:offset
-- 7:873 -- perfect lockstep -- and then the peer left at 8:259 while the host was
-- still standing there, stalling at 8:265 on inputs that were never coming.
--
-- ENTERING is lockstepped. LEAVING IS NOT: each machine walks out when its own
-- player finishes with Mama Tunnel and takes the door, and a dialogue takes as long
-- as the person reading it. 2.0.0-dev47 synchronised her STATE so both machines get
-- the same encounter, which was necessary and not sufficient -- the same encounter
-- still takes two different amounts of time to dismiss.
--
-- What that cost, in order: the peer generated 2-1 alone on its own evolved seed;
-- the stall detector resync-warped the party to 2-1 on the host's seed; and the peer
-- generated 2-1 A SECOND TIME. The HD mod builds its levels in Lua and advances its
-- own state while doing it, so the peer's second 2-1 was a different world entirely
-- -- `FLOOR DESYNC seq=17` with the seed matching and the entities not (Jungle frogs
-- on one machine, jiangshi and an eggplant altar on the other).
--
-- So nobody leaves a transition until everybody is ready to. Held exactly the way
-- suppressMenuScreens holds the settings screen: refuse the screen change on the
-- frame the engine commits to it. That keeps the gate engaged and keeps this machine
-- recording and sending input, so holding cannot itself cause the stall it prevents
-- -- the party sees a player standing on the transition, which is what they are.
--
-- Every piece of state below lives on ONE table on purpose. eventSync's main chunk
-- is within a handful of locals of Lua's hard limit of 200 per chunk, and the first
-- draft of this block -- eleven separate locals -- did not compile at all.
local tbar = {
    HOLD_MAX_MS = 20000,  -- never hang forever, whatever happens to the other machine
    RESEND_MS = 1000,     -- re-announce while waiting, for a peer that joined late
    ready = {},           -- netSlot -> true, for the transition named by `key`
    key = nil,            -- which transition those readies belong to
    holding = false,      -- are we holding this machine on the transition?
    heldMs = 0,           -- ...and since when. A separate flag rather than
                          -- `heldMs ~= 0`, because get_ms() really is 0 for the
                          -- first millisecond after launch.
    sentMs = nil,         -- nil = never announced. NOT 0, which reads as
                          -- 'announced at time zero' and skips the first send.
    gaveUp = false,
    asks = false,         -- alone in the run, and somebody waits in the camp to come in here
    told = nil,           -- the simulation server's word on this door, sent ahead for the same reason
    house = nil,          -- what the next floors are built from, for that game's word (src/house.lua)
}

--- A server door uses the run ID and lockstep screen. Other rooms keep
--- identifying transitions by level_count, as older relays expect.
--- @param key integer?
local function tbarReset(key)
    tbar.ready = {}
    tbar.key = key
    tbar.epoch = Network.inputEpoch
    tbar.plan, tbar.from = nil, nil
    tbar.released = false
    tbar.holding = false
    tbar.heldMs = 0
    tbar.sentMs = nil
    tbar.gaveUp = false
    tbar.wantNext = nil
    tbar.wantLoading = nil
    tbar.view = nil
    tbar.asks, tbar.told, tbar.house = false, nil, nil
end
module.resetTransition = tbarReset

--- A player the transition waits for: in the run's roster and not departed. A player
--- who has left will never say they are done. `coopSlots` is the run's roster from
--- its start, and keeps a departed player (they are marked gone, not taken out):
--- counted, they held the rest of the party on the transition for HOLD_MAX_MS (room
--- XYSS: player 2's game closed at the exit of 1-1, and player 1 and the server
--- stood on the transition, "waiting for the other players").
--- @param netSlot integer?
--- @return boolean
local function tbarWaitsFor(netSlot)
    if netSlot == nil then
        return false
    end
    return not (InputSync ~= nil and InputSync.isGone ~= nil and InputSync.isGone(netSlot))
end

--- Does the relay say where this door leads and with what (server/referee.py)? It does where
--- no simulation server's game is the world host.
--- @return boolean
function tbar.byRelay()
    return Network.serverFloors == true and (Network.refLevel or 0) >= 2
        and InputSync ~= nil and InputSync.inRoster(Network.hostSlot())
end

--- Everyone still IN THE RUN is someone to wait for. A player who left mid-
--- transition is not.
--- @return boolean
local function tbarEveryoneReady()
    -- Only the current simulation game or the relay can send a plan, and
    -- only after all active players voted for this screen.
    -- A client still loading when a vote arrived need not wait for a
    -- resend that the relay stops forwarding once this door is closed.
    if tbar.plan ~= nil then
        return true
    end
    local players = 0
    for _, netSlot in pairs(Network.coopSlots or {}) do
        if tbarWaitsFor(netSlot) then
            if tbar.ready[math.floor(netSlot)] ~= true then
                return false
            end
            players = players + 1
        end
    end
    if (players > 1 or tbar.asks) and tbar.byRelay() then
        -- the relay's word comes right behind the last of these. Alone nobody needs one, but for
        -- somebody who comes in here (src/joins.lua)
        return false
    end
    -- ...and a simulation server running this run's world, while it is alive and
    -- moving. It is the reference every floor is checked against and it can only ever
    -- be behind, so a door that does not wait for it leaves it further behind on every
    -- floor: room EVVR's was two screens back by 1-4, and stuck. Older rooms
    -- use beacon freshness. For a server door a quiet beacon alone cannot
    -- authorize a different floor. Promotion or HOLD_MAX_MS still frees it.
    local host = Network.hostSlot ~= nil and Network.hostSlot() or nil
    if host ~= nil and host ~= 0 and InputSync ~= nil and InputSync.inRoster ~= nil
        and not InputSync.inRoster(host)
        and tbar.ready[math.floor(host)] ~= true
        and (Network.serverFloors or
            (InputSync.serverWaitable ~= nil and InputSync.serverWaitable(3000, 5000))) then
        return false
    end
    return true
end

--- True while this transition waits on the simulation server alone (every player is
--- done with it), so menuUI can say what it is waiting for.
--- @return boolean
function module.transitionWaitingOnServer()
    if not tbar.holding or tbar.gaveUp or tbar.byRelay() then
        return false
    end
    for _, netSlot in pairs(Network.coopSlots or {}) do
        if tbarWaitsFor(netSlot) and tbar.ready[math.floor(netSlot)] ~= true then
            return false
        end
    end
    return true
end

--- True while we are holding this machine on a transition, so menuUI can say so
--- rather than leave the player looking at a screen that ignores them.
--- @return boolean
function module.transitionHolding()
    return tbar.holding and not tbar.gaveUp
end

--- @param payload { k: integer, e: integer?, s: integer?, house: integer[]? } # house: from the one whose count
--- @param originSlot integer
function module.onTransitionReady(payload, originSlot)
    if type(payload) ~= "table" then
        return
    end
    local key = math.floor(tonumber(payload.k) or -1)
    if key < 0 then
        return
    end
    if Network.serverFloors then
        local screen = InputSync.position()
        if payload.e ~= Network.inputEpoch or math.type(payload.s) ~= "integer"
            or payload.s < screen or payload.s > screen + 1
            or not InputSync.inRoster(originSlot) or not tbarWaitsFor(originSlot)
            or (tbar.holding and tbar.key ~= payload.s) then
            return
        end
        key = payload.s
    end
    if tbar.key ~= key or tbar.epoch ~= Network.inputEpoch then
        tbarReset(key)
    end
    tbar.ready[math.floor(originSlot)] = true
    tbar.house = payload.house or tbar.house
end

-- In QVVL both players reached generation before levelseed on six successive
-- floors. The simulation game knows the route and the unstepped seed while
-- all three are still on the transition. Send them together in place of its
-- ready signal. No save/load or live entity writes are needed.
function tbar.byte(v, low)
    return math.type(v) == "integer" and v >= low and v <= 255
end

function tbar.validTarget(p)
    return tbar.byte(p.w, 1) and tbar.byte(p.l, 1) and tbar.byte(p.t, 0)
        and math.type(p.a) == "integer" and math.type(p.b) == "integer"
        and (p.tt == nil or math.type(p.tt) == "integer" and p.tt >= 0 and p.tt <= 0xFFFFFFFF)
end

function tbar.validKit(v)
    return type(v) == "table" and tbar.byte(v[1], 0) and tbar.byte(v[2], 0)
        and tbar.byte(v[3], 0) and math.type(v[4]) == "integer"
        and v[4] >= 0 and v[4] <= 0xFFFFFFFF
end

-- One record per co-op index. Inventory holds the types the engine will
-- rebuild, never a live entity uid. Keep both metadata words signed, both
-- conditions boolean and all 30 power-up positions (including empty ones).
-- A short read must never be interpreted as "remove the rest".
tbar.gearFields = {
    "held_item", "held_item_metadata", "mount_type", "mount_metadata",
    "poison_tick_timer", "cursed", "elixir_buff", "kapala_blood_amount",
}

function tbar.validGear(v)
    if type(v) ~= "table" or #v ~= 38 or type(v[6]) ~= "boolean"
        or type(v[7]) ~= "boolean" or not tbar.byte(v[8], 0) then
        return false
    end
    for _, i in ipairs({2, 4, 5}) do
        if math.type(v[i]) ~= "integer" or v[i] < -32768 or v[i] > 32767 then
            return false
        end
    end
    -- The relay checks wire bounds. Check against this game's actual
    -- type table too, before writing anything the engine might spawn.
    if not tbar.gearTypes then
        local ids = { [0] = true }
        for _, id in pairs(ENT_TYPE) do
            if math.type(id) == "integer" and id > 0 and id <= 0xFFFFFFFF then
                ids[id] = true
            end
        end
        tbar.gearTypes = ids
    end
    for i = 1, 38 do
        if (i == 1 or i == 3 or i > 8)
            and (math.type(v[i]) ~= "integer" or not tbar.gearTypes[v[i]]) then
            return false
        end
    end
    return true
end

function tbar.readGear(inv)
    local v = {}
    for i, name in ipairs(tbar.gearFields) do
        v[i] = inv[name]
    end
    local ups = inv.acquired_powerups
    for i = 1, 30 do
        v[8 + i] = ups[i]
    end
    if tbar.validGear(v) then
        return v
    end
end

function tbar.applyGear(inv, v, writeDifference)
    -- The binding can differ across installations. Check the complete
    -- local inventory first, even when the remote record is complete.
    if not tbar.validGear(v) or not tbar.readGear(inv) then
        return false
    end
    for i, name in ipairs(tbar.gearFields) do
        writeDifference(inv, name, v[i])
    end
    local ups = inv.acquired_powerups
    for i = 1, 30 do
        writeDifference(ups, i, v[8 + i])
    end
    return true
end

function tbar.capture(state, p)
    if state.screen_next ~= SCREEN.LEVEL then
        return
    end
    p.w, p.l, p.t = state.world_next, state.level_next, state.theme_next
    p.a, p.b = get_adventure_seed(false)
    p.tt = Network.takesRunTime ~= nil and Network.takesRunTime() and math.tointeger(state.time_total) or nil
    for i, slot in pairs(Network.coopSlots) do
        if InputSync.isBuiltWith(slot) then
            pcall(function()
                local inv = state.items.player_inventory[i]
                local v = { inv.health, inv.bombs, inv.ropes, inv.time_of_death }
                if tbar.validKit(v) then
                    p.kit = p.kit or {}
                    p.kit[tostring(i)] = v
                    local gear = Network.serverGear and tbar.readGear(inv)
                    if gear then
                        p.gear = p.gear or {}
                        p.gear[tostring(i)] = gear
                    end
                end
            end)
        end
    end
end

--- What this machine would load, for the relay to compare with the other games' (refv): the
--- floor, its seed and what everybody carries there, as the simulation server decides them
--- (`floor_go`), and with `o` the floor we come from. Taken on the first frame that wants to
--- leave, which is the same one on every game, and kept: the hold overwrites where it leads.
function tbar.look(state)
    local v = { o = { state.world, state.level, state.theme } }
    if state.screen_next ~= SCREEN.LEVEL then
        v.n = state.screen_next -- the end of the game or the camp: nothing more to say
        return v
    end
    if pcall(tbar.capture, state, v) and tbar.validTarget(v) then
        return v
    end
end

--- A test of all this in the game (TESTING.md test 5): with `mo_door.on` in its pack folder this
--- game alone has something else at every door, each time another thing. The last of the six is a
--- rock on the floor behind the door (module.oddFloor), which makes it another floor.
function tbar.spoil(state)
    local handle = not Network.isServer() and state.screen_next == SCREEN.LEVEL and io.open(PackPath("mo_door.on"), "r")
    if not handle then
        return
    end
    handle:close()
    local mine = nil
    for i, slot in pairs(Network.coopSlots) do
        mine = slot == Network.slot and i or mine
    end
    tbar.spoiled = (tbar.spoiled or 0) % 6 + 1
    local what = nil
    pcall(function()
        local inv, turn = state.items.player_inventory[mine], tbar.spoiled
        if turn == 1 then
            inv.bombs, inv.ropes = inv.bombs + 3, inv.ropes + 2
            what = "3 bombs and 2 ropes more"
        elseif turn == 2 then
            inv.health = inv.health + 2
            what = "2 more health"
        elseif turn == 3 then
            for n = 1, 30 do
                if inv.acquired_powerups[n] == 0 then
                    inv.acquired_powerups[n] = ENT_TYPE.ITEM_POWERUP_COMPASS
                    what = "a compass"
                    break
                end
            end
        elseif turn == 5 and state.theme_next == state.theme and state.level_next < 4 then
            state.level_next = state.level_next + 1
            what = string.format("the way to %d-%d", state.world_next, state.level_next)
        elseif turn == 6 then
            tbar.rock = true
            what = "a rock on the next floor"
        else
            local a, b = get_adventure_seed(false)
            set_adventure_seed(a, b ~ 0xFFFF)
            what = "another seed"
        end
    end)
    if what ~= nil and DesyncLog ~= nil and DesyncLog.event ~= nil then
        DesyncLog.event("PART (mo_door.on) at this door, on this game alone: %s", what)
    end
end

--- ...and that rock, before the floor is measured (InputSync.sendWorldDigest).
function module.oddFloor()
    if not tbar.rock then
        return
    end
    tbar.rock = nil
    for i, slot in pairs(Network.coopSlots) do
        local player = slot == Network.slot and get_player(i, false) or nil
        if player ~= nil then
            local x, y, layer = get_position(player.uid)
            spawn_entity(ENT_TYPE.ITEM_ROCK, x, y, layer, 0, 0)
        end
    end
end

function module.onFloorGo(p, originSlot)
    if not Network.serverFloors or tbar.plan ~= nil
        or type(p) ~= "table" or p.e ~= Network.inputEpoch or p.e ~= tbar.epoch
        or p.s ~= tbar.key or (p.skip ~= 1 and not tbar.validTarget(p)) then
        return
    end
    if originSlot == 0 then
        -- The relay's. A simulation server on its way back into the run goes along, and may
        -- still be on the floor before this transition.
        if not tbar.byRelay() or not (tbar.holding or Network.isServer()) then
            return
        end
    elseif Network.isServer() or originSlot ~= Network.hostSlot() or InputSync.inRoster(originSlot)
        or not tbar.holding or p.s ~= InputSync.position() then
        return
    end
    -- A warp or a handoff can still supersede this door before PRE_UPDATE.
    tbar.plan, tbar.from = p, originSlot
end

--- The simulation server's word on this door: where it leads, and with what.
function tbar.word(state, count)
    local p = { e = tbar.epoch, s = tbar.key, k = count, house = tbar.house }
    if pcall(tbar.capture, state, p) and tbar.validTarget(p) then
        return p
    end
    return { e = tbar.epoch, s = tbar.key, k = count, house = tbar.house, skip = 1 }
end

--- The simulation server's game, once everybody is done here. If somebody waits in the camp, it
--- says where the door leads before it goes, and the relay says to all who comes in (`coming`).
--- That has to be known here, too: they are in the next floor on every game, on this one as well.
--- @return boolean # not known yet?
function tbar.whoComes(state, count)
    if Joins == nil or not Network.serverFloors or not Network.isServer() or not Network.isWorldHost() then
        return false
    end
    if tbar.told == nil then
        if not Joins.somebodyWaits() then
            return false
        end
        local held = state.screen_next -- while we hold, it does not say where the door leads
        state.screen_next = tbar.holding and tbar.wantNext or held
        tbar.told = tbar.word(state, count)
        state.screen_next = held
        local p = { wj = 1 }
        for name, value in pairs(tbar.told) do
            p[name] = value
        end
        Network.sendEvent("floor_go", p)
        Network.flushEvents()
    end
    return not Joins.said(tbar.key)
end

--- The run's time (`state.time_total`) as everybody has it from here on (dev139). It stands between two
--- floors, so it is not the same here if our party was through the door of the last one some frames before
--- the others' or after them. Until dev138 it stayed like that for the rest of the run. And everything that
--- hosted mods roll and time goes by it (src/determinism.lua), so each floor from there on was another one
--- on this game.
function tbar.timeIs(state, total)
    if DesyncLog ~= nil and DesyncLog.event ~= nil then
        DesyncLog.event("the run's time is %d in this room, and was %d here: put right", total, state.time_total)
    end
    state.time_total = total
    if Determinism ~= nil and Determinism.timeIs ~= nil then
        Determinism.timeIs(total)
    end
end

function tbar.apply(state, p)
    if state.screen_next ~= SCREEN.LEVEL or p.skip == 1 then
        return 0, 0
    end
    local changes, checked = 0, 0
    local function match(obj, name, value)
        if obj[name] ~= value then
            obj[name] = value
            changes = changes + 1
        end
    end
    match(state, "world_next", p.w)
    match(state, "level_next", p.l)
    match(state, "theme_next", p.t)
    local a, b = get_adventure_seed(false)
    if a ~= p.a or b ~= p.b then
        set_adventure_seed(p.a, p.b)
        changes = changes + 1
    end
    if p.tt ~= nil and p.tt ~= state.time_total then
        tbar.timeIs(state, p.tt)
        changes = changes + 1
    end
    module.doorSeedOrdinal = levelOrdinal
    -- Only the transferred inventory. Money has its own live tally, and
    -- applying a resync snapshot again at generation would undo revivals.
    -- Of somebody who has left here, too: the next floor is still built with them.
    for i in pairs(Network.coopSlots) do
        local v = p.kit and p.kit[tostring(i)]
        if tbar.validKit(v) then
            local inv = state.items.player_inventory[i]
            match(inv, "health", v[1])
            match(inv, "bombs", v[2])
            match(inv, "ropes", v[3])
            match(inv, "time_of_death", v[4])
            if Network.serverGear and type(p.gear) == "table" and p.gear[tostring(i)] then
                local ok, complete = pcall(tbar.applyGear, inv, p.gear[tostring(i)], match)
                if ok and complete then checked = checked + 1 end
            end
        end
    end
    return changes, checked
end

--- What the relay says of this door, where this game had it otherwise. The relay goes by what
--- every game said on the first frame that wanted to leave (tbar.look). So a count is put right
--- by the difference to what we said, and what the transition did to it since stays. What we
--- had like the room is not written to.
--- @return string[] # what was changed, in words
function tbar.settle(state, p)
    local ours, said = tbar.view, {}
    if ours == nil or ours.n ~= nil or p.skip == 1 or state.screen_next ~= SCREEN.LEVEL then
        return said
    end
    module.doorSeedOrdinal = levelOrdinal
    if ours.w ~= p.w or ours.l ~= p.l or ours.t ~= p.t then
        state.world_next, state.level_next, state.theme_next = p.w, p.l, p.t
        said[#said + 1] = string.format("to %d-%d theme %d, not %d-%d theme %d", p.w, p.l, p.t, ours.w, ours.l, ours.t)
    end
    if ours.a ~= p.a or ours.b ~= p.b then
        set_adventure_seed(p.a, p.b)
        said[#said + 1] = "the seed"
    end
    if ours.tt ~= nil and p.tt ~= nil and ours.tt ~= p.tt then
        tbar.timeIs(state, math.max(0, state.time_total + p.tt - ours.tt))
        said[#said + 1] = string.format("the run's time %d -> %d", ours.tt, p.tt)
    end
    for i in pairs(Network.coopSlots) do -- who has left here, too (tbar.apply)
        local key = tostring(i)
        local inv = state.items.player_inventory[i]
        local right, had = p.kit and p.kit[key], ours.kit and ours.kit[key]
        if had ~= nil and tbar.validKit(right) then
            for n, name in ipairs({ "health", "bombs", "ropes" }) do
                if right[n] ~= had[n] then
                    local now = inv[name]
                    local least = n == 1 and right[n] > 0 and 1 or 0
                    inv[name] = right[n] == 0 and 0 or math.max(least, math.min(255, now + right[n] - had[n]))
                    said[#said + 1] = string.format("p%d %s %d -> %d", i, name, now, inv[name])
                end
            end
            if right[4] ~= had[4] then
                inv.time_of_death = right[4]
                said[#said + 1] = string.format("p%d time of death %d", i, right[4])
            end
        end
        local gear, other = p.gear and p.gear[key], false
        had = ours.gear and ours.gear[key]
        for n = 1, had ~= nil and type(gear) == "table" and Network.serverGear and 38 or 0 do
            other = other or gear[n] ~= had[n]
        end
        if other then
            -- what was right stays as the transition has left it since. A thing and what is
            -- said about it (its health, a curse on it) go together: 1 and 2 held, 3 and 4 ridden
            local want, now, fields = {}, tbar.readGear(inv), 0
            for n = 1, now ~= nil and 38 or 0 do
                local pair = n <= 4 and (n % 2 == 1 and n + 1 or n - 1) or n
                want[n] = now[n]
                if gear[n] ~= had[n] or gear[pair] ~= had[pair] then
                    want[n] = gear[n]
                end
            end
            local ok, done = pcall(tbar.applyGear, inv, want, function(obj, name, value)
                if obj[name] ~= value then
                    obj[name] = value
                    fields = fields + 1
                end
            end)
            said[#said + 1] = string.format("p%d %s", i, ok and done and fields .. " thing(s) carried or worn"
                or "gear NOT: " .. tostring(done))
        end
    end
    return said
end

function tbar.release(state, count)
    local p = tbar.plan
    local result
    if p and tbar.from == 0 then
        local ok, said = pcall(tbar.settle, state, p)
        result = "from the relay, " .. (ok and "changes=" .. #said or "failed " .. tostring(said))
        if ok and #said > 0 then
            result = result .. ": " .. table.concat(said, "; ")
        end
    elseif tbar.told ~= nil and Network.isServer() and Network.isWorldHost() then
        -- it is what the players go by, and a moment has passed since
        p = tbar.told
        local ok, changed = pcall(tbar.apply, state, p)
        result = "sent before, " .. (ok and "changes=" .. tostring(changed) or "failed " .. tostring(changed))
    elseif Network.isServer() and Network.isWorldHost() then
        p = tbar.word(state, count)
        Network.sendEvent("floor_go", p)
        Network.flushEvents() -- the server's own load can block the next GUI tick
        result = "sent"
    elseif p and not InputSync.inRoster(Network.hostSlot()) then
        local ok, changed, checked = pcall(tbar.apply, state, p)
        result = ok and ("applied changes=" .. tostring(changed)) or ("failed " .. tostring(changed))
        if ok and Network.serverGear then
            result = result .. " gear=" .. tostring(checked)
        end
    else
        -- a player has taken over, or is alone. Then it is their own floors from here on.
        if House ~= nil and InputSync.activePlayers() == 1 then
            House.take(House.own())
        end
        return
    end
    if House ~= nil then
        House.take(p.house)
    end
    if DesyncLog ~= nil then
        DesyncLog.event("floor_go epoch=%d screen=%d %s %s", p.e, p.s,
            p.skip == 1 and "release only" or string.format("%d-%d theme=%d", p.w, p.l, p.t), result)
    end
end

--- Called from inputSync's PRE_UPDATE, beside suppressMenuScreens and for the same
--- reason: it is the only callback that fires during a fade, which is when the
--- engine commits to leaving a screen.
function module.holdTransitionExit()
    if not runActive or not Network.isInRun() then
        return
    end
    local state = get_local_state()
    if state.screen ~= SCREEN.TRANSITION then
        return
    end
    local count = math.floor(state.level_count or 0)
    local key = Network.serverFloors and InputSync.position() or count
    if Network.serverFloors and tbar.epoch == Network.inputEpoch and (tbar.key or key) > key then
        -- This transition is on the screen, but the gate still counts the floor before it.
        -- Others are done here already and said so: that is not to be forgotten now. A
        -- player who is through the door does not say it again (dev125).
        return
    end
    if tbar.key ~= key or tbar.epoch ~= Network.inputEpoch then
        tbarReset(key)
    end
    if tbar.gaveUp or tbar.released then
        return -- already stopped waiting for this transition; never re-hold it
    end
    -- `and not tbar.holding` is load-bearing. The hold at the bottom sets
    -- screen_next BACK to TRANSITION, so without it this returns here on the very
    -- next frame and the barrier evaluates exactly ONCE: readiness is never
    -- re-checked, the resend never fires and the give-up timer never runs. Two
    -- machines then hold each other forever. Both dev48 logs show exactly that --
    -- the pair announcing the hold on the identical frame (2:75 and 2:75) and
    -- neither ever releasing, with `next cseq out 3` proving the resend never ran.
    if state.screen_next == SCREEN.TRANSITION and not tbar.holding then
        return -- still on it and not trying to leave: nothing to decide yet
    end
    -- Leaving, but not through the door: one of our own synchronized warps (a floor
    -- resync, a run start, the trip back to camp) is taking this machine off the
    -- transition, and every other machine is being warped too, from wherever it
    -- stood. Holding it waits for a "ready" that cannot come. In room VOYY the
    -- stall detector resync-warped the party from 4-2 while the host stood on this
    -- transition and the peer was still on the level: the peer never reached the
    -- transition, the host's warp was held here for the full twenty seconds, and the
    -- peer sat on the warped floor waiting for the host's inputs until they gave up
    -- on the run. So the warp goes. Its own screen change stands, too: putting back
    -- the door's (tbar.wantNext) would cancel it. No "ready" is sent: a machine
    -- still holding here leaves when ITS warp arrives, not through its door ahead of
    -- it, which would build the floor twice.
    if module.warpIsUnderWay() or get_ms() < suppressWarpUntil then
        if tbar.holding then
            tbar.holding = false
            if DesyncLog ~= nil then
                DesyncLog.event("transition hold: released after %d ms -- our own warp"
                    .. " is leaving transition %d", get_ms() - tbar.heldMs, key)
            end
        end
        tbar.gaveUp = true -- this transition is over; never hold it again
        return
    end

    -- We are trying to leave, so we are done with this transition. Say so, and
    -- count ourselves: our own events never come back to us.
    tbar.ready[math.floor(Network.slot or 0)] = true
    if Network.refereed and Network.serverFloors and tbar.view == nil and not tbar.holding
        and (not Network.isServer() or tbar.byRelay()) then
        tbar.spoil(state)
        tbar.view = tbar.look(state)
    end
    local now = get_ms()
    if tbar.plan == nil and (tbar.sentMs == nil or now - tbar.sentMs > tbar.RESEND_MS) then
        tbar.asks = tbar.asks or tbar.sentMs == nil and Joins ~= nil and Joins.somebodyWaits()
            and InputSync.activePlayers() == 1
        tbar.sentMs = now
        if not Network.serverFloors then
            Network.sendEvent("tready", { k = count })
        elseif not Network.isServer() then
            Network.sendEvent("tready", { k = count, e = tbar.epoch, s = key, v = tbar.view, w = tbar.asks and 1 or nil,
                house = House ~= nil and House.own() or nil })
            Network.flushEvents()
        end
    end

    local letGo, why = false, nil
    if tbarEveryoneReady() and not tbar.whoComes(state, count) then
        letGo = true
        why = "released after %d ms -- everyone is done with transition %d"
    elseif tbar.holding and now - tbar.heldMs > tbar.HOLD_MAX_MS then
        -- A player who crashed or alt-F4'd will never signal. The stall detector's
        -- resync is a worse outcome than this hold, and a far better one than a
        -- party frozen on a transition with no way out at all.
        letGo = true
        tbar.gaveUp = true
        why = "gave up after %d ms waiting for the other players (transition %d)"
    end

    if letGo then
        if tbar.holding then
            tbar.holding = false
            -- Put the screen change back EXACTLY as the engine had it when we paused
            -- it. Dropping the override is not enough: we overwrote the engine's own
            -- screen_next and loading, so without this the transition it had already
            -- committed to simply never happens and the player has to walk into the
            -- door a second time to start a new one. That is what the one release in
            -- the dev48 capture was -- 99130 ms, i.e. whenever the player next
            -- happened to poke the door.
            if tbar.wantNext ~= nil then
                pcall(function()
                    state.screen_next = tbar.wantNext
                    state.loading = tbar.wantLoading
                end)
            end
            if DesyncLog ~= nil then
                DesyncLog.event("transition hold: " .. why, now - tbar.heldMs, key)
            end
        end
        if Network.serverFloors and not tbar.gaveUp then
            tbar.released = true
            tbar.release(state, count)
        end
        module.noteGoing(state)
        return
    end

    if not tbar.holding then
        tbar.holding = true
        tbar.heldMs = now
        -- captured ONCE, before the override below overwrites them
        tbar.wantNext = state.screen_next
        tbar.wantLoading = state.loading
        if DesyncLog ~= nil then
            DesyncLog.event("transition hold: finished transition %d, waiting for"
                .. " the other players before leaving", key)
        end
    end
    pcall(function()
        state.screen_next = SCREEN.TRANSITION
        state.loading = FADE.NONE
    end)
end

--- Called from inputSync's PRE_UPDATE right after suppressRestartFade. The pause
--- menu's OPTIONS entry starts a REAL screen load (SCREEN.OPTIONS), and a lone
--- mid-run screen change is the classic party freeze: this machine stops feeding
--- inputs while it sits on the settings screen (every peer stalls on "waiting for
--- players"), and on the way back the level screen RE-loads and the gate
--- re-engages on a bumped sequence — which the stall detector reads as a hard
--- desync and "recovers" by warping the WHOLE PARTY onto a freshly generated
--- floor. That is the reported bug.
---
--- Kill it exactly the way the menu PAUSE is killed in inputSync's gate (pause
--- flag 1, cleared every frame so alt-tab and the pause menu can't stop the shared
--- world): refuse the screen change on its FIRST frame, before the gate reads
--- `loading`. The gate never drops, we keep recording and sending this machine's
--- input, and the party plays on exactly like a tabbed-out player standing still.
--- Settings stay fully available from the main menu, outside a run.
function module.suppressMenuScreens()
    if not runActive or not Network.isInRun() then
        return
    end
    local state = get_local_state()
    local screen = state.screen
    if screen ~= SCREEN.LEVEL and screen ~= SCREEN.TRANSITION or not MENU_SCREENS[state.screen_next] then
        return
    end
    -- What was going on before goes on. Until dev135 somebody who chose the options just as the party
    -- went through the door stayed behind, and so did whoever chose them as a new run began.
    pcall(function()
        if module.loadIsOurs() then
            module.keepOurWay(state)
        else
            module.unpress(state)
        end
    end)
    -- tell the player why, at most once every 5s so a held button can't spam it
    if get_ms() - menuScreenNoticeMs > 5000 then
        menuScreenNoticeMs = get_ms()
        toast("Settings are locked during an online run")
    end
end

--- The post-wipe DEATH screen gets no PRE_UPDATE gate, but its restart still
--- routes through the screen loader: the host starts the next run, everyone else
--- cancels their reload. Also a safety net if a mid-run restart load somehow
--- reaches load time — skip it rather than let one machine reload to 1-1 alone.
--- @return boolean? # true to SKIP the pending restart load
local function interceptInstantRestart()
    local sessionActive = Network.isActive()
    local state = get_local_state()
    local resetFlag = 0
    pcall(function() resetFlag = state.quest_flags & QUEST_RESET end)
    -- This runs at PRE_LOAD_SCREEN, i.e. only when a screen load is actually
    -- starting, so recording the decision inputs here is cheap (a few lines per
    -- load) and it is the ONLY way to see why a restart was not claimed. Both
    -- early returns below were silent, so a restart that reached none of the
    -- branches left no trace at all: after a wipe the log went completely quiet
    -- and the machine started a solo run with nothing to explain it.
    -- NOT gated on sessionActive: that was a blind spot of its own. isActive() is
    -- only LOBBY or INGAME, so the moment the phase left those the probe fell
    -- silent — which is precisely the window a post-wipe restart happens in, and
    -- why the log showed nothing at all after `run end`. Log the PHASE too, so a
    -- silent branch can never again be mistaken for a branch that did not run.
    if get_ms() >= restartProbeMs then
        restartProbeMs = get_ms() + 400
        if DesyncLog ~= nil then
            DesyncLog.event(
                "restart probe: phase=%s inRun=%s reset=%s screen=%s screen_next=%s theme_next=%s loading=%s host=%s",
                tostring(Network.phase), tostring(Network.isInRun()),
                tostring(resetFlag ~= 0),
                tostring(state.screen), tostring(state.screen_next),
                tostring(state.theme_next), tostring(state.loading),
                tostring(Network.isHost()))
        end
    end
    if not sessionActive then
        return
    end
    if resetFlag == 0 then
        return
    end
    local screen = state.screen
    -- The DEATH screen is handled BEFORE the suppressWarpUntil guard below.
    -- After a party wipe we warp everyone back to the camp, and that warp sets
    -- suppressWarpUntil for 3 seconds. A Quick Restart pressed inside that window
    -- used to hit the guard and return early, so the local reload was NEVER
    -- suppressed and every machine restarted on its OWN — the reported "we each
    -- ended up in our own individual run". Our own camp warp raises QUEST_RESET on
    -- this screen too, so the two are told apart by DESTINATION, which is exact:
    -- a camp warp targets THEME.BASE_CAMP, a player's Quick Restart targets 1-1.
    if screen == SCREEN.DEATH then
        -- Tell the two apart by PROVENANCE, not by destination. Destination alone
        -- was ambiguous: the engine's own post-death transition also targets the
        -- camp, so `theme_next == BASE_CAMP` was true for an ordinary death and
        -- this returned early on essentially every Quick Restart pressed from the
        -- death screen -- leaving the local reload unsuppressed, which is exactly
        -- the "we each ended up in our own individual run" report. campWarpUntil is
        -- stamped only by pollMoWarp, so it means OUR warp and nothing else.
        local toCamp = false
        pcall(function() toCamp = state.theme_next == THEME.BASE_CAMP end)
        if toCamp and (get_ms() < campWarpUntil or not Network.isInRun() and module.warpIsUnderWay()) then
            return -- our own post-wipe return to camp: let it through
        end
        -- The run is there already, somebody else was faster or they have pressed it twice. Until dev132 this game asked for
        -- another one and stayed here until that came, some seconds later: the others had to begin anew.
        local onOurWay = module.onOurWay()
        if onOurWay and pendingMoWarp == nil then
            module.warpGoesOn(state)
            return
        end
        -- ANY player's press restarts the party here, with no vote. Voting cannot
        -- work on this screen by construction: a party wipe ends the run, so
        -- onRestartVote and tallyRestartVotes both bail on their
        -- `not runActive or not Network.isInRun()` guard and DISCARD every vote —
        -- while castRestartVote has no such guard and sends anyway. The result was
        -- a press that logged "restart vote CAST", was dropped by every machine
        -- including the sender, and surfaced 20s later as "restart vote expired".
        -- Gating on the host had the same effect for everyone else: their press
        -- vanished silently.
        --
        -- A vote exists to stop one player aborting a run the others are still
        -- playing. After a wipe there is no run left to protect, so consensus is
        -- meaningless and a single press is the behaviour players expect. The
        -- server coalesces simultaneous requests into one run_start.
        if not onOurWay then
            hostBeginRestart() -- ask the server for a synchronized restart
        end
        -- Suppress the LOCAL quick-restart reload on EVERY machine, the host
        -- included, and drive the restart for everyone through the one run_start
        -- path so all machines regenerate 1-1 on the SAME agreed seed. Previously
        -- the host's own reload ran on the game's restart seed while the others
        -- used the run_start seed → different worlds (mismatched level feelings,
        -- desync artefacts). run_start's warp brings the host back in too.
        pcall(function()
            state.quest_flags = state.quest_flags & ~QUEST_RESET
            if state.screen_next == SCREEN.LEVEL then
                state.screen_next = state.screen
            end
        end)
        return true
    end
    if module.warpIsUnderWay() or get_ms() < suppressWarpUntil then
        -- Our own warp raised the flag. Or it did not, and this is a press while the screen was
        -- fading out for it: then the warp still goes where it was to go.
        local own = module.ownWarp
        if own ~= nil and not own.through and not own.raised then
            module.warpGoesOn(state)
        end
        return
    end
    -- Restart pressed while still in the session but NO LONGER in a run. After a
    -- party wipe onDeath ends the run, and from then on NO branch claimed a
    -- restart: the DEATH branch needs SCREEN.DEATH (you are in the camp by then)
    -- and the branch below needs a live run. So the press fell through every case
    -- and the engine started a private run — the reported "it sets us in our own
    -- runs". Ask the server to restart the party instead, and skip the local load
    -- so this machine does not fork off while waiting.
    --
    -- Bounded on purpose: if the server never answers, giving up and letting the
    -- load through is far better than trapping the player on a screen that will
    -- not advance.
    if not Network.isInRun() then
        if get_ms() < awaitingRestartUntil then
            pcall(function()
                state.quest_flags = state.quest_flags & ~QUEST_RESET
            end)
            return true -- a request is already in flight; keep waiting for run_start
        end
        if lobbyRestartAttempts >= 2 then
            toast("Restart did not reach the party — starting a local run")
            return -- let it through rather than strand them
        end
        lobbyRestartAttempts = lobbyRestartAttempts + 1
        hostBeginRestart()
        pcall(function()
            state.quest_flags = state.quest_flags & ~QUEST_RESET
        end)
        return true
    end
    if Network.isInRun() and (screen == SCREEN.LEVEL or screen == SCREEN.TRANSITION) then
        -- Backup only (suppressRestartFade should have caught this already). The
        -- `state.screen_next == SCREEN.LEVEL` requirement was dropped here for the
        -- same reason as in suppressRestartFade: a content mod may point the
        -- restart somewhere that is not a LEVEL (2.5 sends it to a warp zone), and
        -- this backup then declined to fire on the exact restarts that most needed
        -- it. Pressing restart while PLAYING is the trigger; where the game wanted
        -- to send us afterwards is irrelevant, because we are cancelling it.
        local leaving = false
        pcall(function()
            state.quest_flags = state.quest_flags & ~QUEST_RESET
            leaving = module.unpress(state)
        end)
        restartSuppressUntil = get_ms() + 500
        if not restartVoted then
            restartVoted = true
            castRestartVote()
        end
        if leaving then
            return -- the party is leaving this screen, and this load is where it goes
        end
        return true
    end
    -- Reaching here means the player asked for a restart (QUEST_RESET is set) and
    -- NO branch above claimed it, so the local reload is about to run unsuppressed
    -- and this machine will split off into its own run. Every screen we know about
    -- is handled, so this should be unreachable — say so loudly rather than let it
    -- fail silently the way the screen_next assumption above did for months.
    if Network.isInRun() and get_ms() >= unhandledRestartNoticeMs then
        unhandledRestartNoticeMs = get_ms() + 3000
        if DesyncLog ~= nil then
            DesyncLog.event(
                "restart NOT intercepted: screen=%s screen_next=%s theme_next=%s loading=%s host=%s",
                tostring(screen), tostring(state.screen_next),
                tostring(state.theme_next), tostring(state.loading),
                tostring(Network.isHost()))
        end
    end
end

--- The relay restarts nothing for somebody who is out of the run that is on, and in the camp of a private
--- room only for the host. Until dev131 nothing was to be seen of that answer: who stood on the death screen
--- stayed there, and the third press in the camp began a run of that game's own.
--- @return boolean # whether our request came to nothing
local function restartRefused()
    if Network.lastErrorCode ~= "not_host" or Network.isInRun() then
        return false
    end
    restartNonce, awaitingRestartUntil, lobbyRestartAttempts = nil, 0, 0
    if not Network.roomStarted then
        toast("Only the host can start the run!")
        return true
    end
    module.tellRunIsOn()
    return true
end

--- Resend a pending restart request until the server's run_start answers it. The time for an answer begins as soon as there can be one:
--- not before everybody has the progress in the mods, somebody who comes meanwhile too, nor before the run that was is over on the others'
--- games. Until dev132 it had run out by then if a game was closed as the death screen came, and nobody was told.
local function pollRestartResend()
    if restartNonce == nil or restartRefused() then
        return
    elseif not Network.isActive() then
        -- It was for the room that we have left. Or our line is gone, and nobody knows of it: the next press is a new one, as soon as we are back.
        restartNonce, awaitingRestartUntil, lobbyRestartAttempts = nil, 0, 0
        return
    end
    local now = get_ms()
    local asks = now - restartResendMs >= 1500
    local waits = asks and not module.everybodyHasIt()
    if waits or Network.roomStarted ~= false and Network.endAnswer() == "wait" then
        awaitingRestartUntil = now + 10000
    end
    if now >= awaitingRestartUntil then
        restartNonce = nil -- unanswered for 10s: give up
        toast("The server does not answer")
    elseif asks and not waits then
        restartResendMs = now
        if module.restartFrom == "level" and module.screenClass(false) == "death" then
            module.restartFrom = "death" -- a vote that passed as the death screen came: that is where we are now
        end
        Network.requestRestart(restartNonce, module.restartFrom)
    end
end

--- The others have begun this run without something that the room's host, which is us, has reached in the mods while the start was on its way. So it
--- begins once more (src/saveShare.lua), as soon as everybody is on its first floor: we are past the frames that need nobody's input.
function module.pollOnceMore()
    local state = get_local_state()
    if SaveShare == nil or not runActive or not Network.isInRun() or restartNonce ~= nil or state.screen ~= SCREEN.LEVEL
        or state.loading ~= FADE.NONE then
        return
    end
    local _, offset = InputSync.position()
    if offset > InputSync.inputDelay() + 2 and SafeCall("saveShare:onceMore", SaveShare.onceMore) then
        toast("You have just reached something new in the mods. The run begins once more, with it")
        hostBeginRestart()
    end
end

-- -------------------------------------------------------------- camp / door

--- The camp's main door. Online it must NEVER actually open — the run always
--- begins via the synchronized run_start warp, never a lone camp exit. Every
--- attempt to intercept the enter after the fact failed: letting it enter dropped
--- the player into a solo run, cancelling the fade froze on black (the player's
--- own door-enter state kept re-driving it), and skipping the `enter` left the
--- player in the no-collision "entering" state so they fell through the floor.
--- So we make the door simply un-enterable (`can_enter -> false`, exactly like a
--- locked door: no entering state, no fade, no collision loss) and drive readying
--- up ourselves from pollReadyDoor, which watches for the door press.
--- @param door Door
local function hookMainDoor(door)
    pcall(function()
        -- Wrapped in SafeCall: this is invoked by the engine across the C++
        -- boundary, where an uncaught Lua error surfaces with NO traceback (that
        -- is the fingerprint of the rare "attempt to call a number value" seen in
        -- the Playlunky log). Routing it through SafeCall means any future error
        -- here is CAUGHT and reported WITH a traceback + this call-site name,
        -- instead of a bare unlocatable message. Returning nil on the (currently
        -- impossible) error path leaves the door vanilla — the safe default.
        door:set_pre_can_enter(function()
            -- exactly `false` (inert door) or NO value (vanilla) — never a raw
            -- SafeCall passthrough, which can hand the engine an explicit nil
            local block = SafeCall("eventSync:doorCanEnter", function()
                return Network.isActive() and not Network.isInRun()
            end)
            if block == true then
                return false -- online lobby: inert door; ready up via pollReadyDoor
            end
        end)
    end)
end

--- May this game ask the relay for a run? Everybody has to have the progress in the mods that it is played on first (src/saveShare.lua).
--- To be asked every frame until it is so.
--- @return boolean
function module.everybodyHasIt()
    return SaveShare == nil or SafeCall("saveShare:mayStart", SaveShare.mayStart) ~= false
end

--- PUBLIC lobby only: the host starts the run automatically once every player
--- is ready. Retried on a throttle so a dropped start datagram still lands, and
--- harmless once running (the server ignores a start on an already-started room)
--- or if someone un-readies (everyoneReady goes false again).
local function pollAutoStart()
    if not Network.isActive() or Network.isInRun()
        or Network.phase ~= Network.PHASE.LOBBY then
        return
    end
    if not Network.isPublicRoom() or not Network.isHost() then
        return
    end
    if #Network.lobbyPlayers < 2 then
        -- a public match needs at least one other player: readying up alone must
        -- keep you waiting in the lobby, not drop you straight into a solo run
        return
    end
    if not everyoneReady() or not everyoneSameDest() then
        return
    end
    if get_ms() - lastAutoStartMs < 1000 or not module.everybodyHasIt() then
        return
    end
    lastAutoStartMs = get_ms()
    -- everyone agrees on the door by now, so ours is the agreed destination
    Network.requestStart(myReadyDest)
end

local function pollCampDoor()
    if not doorHookPending then
        return
    end
    -- The main exit AND every camp SHORTCUT door (FLOOR_DOOR_STARTING_EXIT — the
    -- Terra doors that start a run deeper in). All of them are made inert online
    -- and drive readying up instead, so a shortcut follows exactly the same rules
    -- as a normal start rather than dropping one player into a solo run.
    --
    -- This camp's doors only. The table was emptied when a run ended and not when a
    -- camp was rebuilt without one -- back to the menu and character select, then
    -- the camp again -- so the uids of the previous camp's doors stayed in it. Uids
    -- are recycled with every level, so one of those could name any entity in the
    -- new camp, and pressing UP beside it would have readied or started the run.
    -- A capture showed exactly that list: `1561=..., 1567=main exit, 1587=...,
    -- 1593=main exit` -- two camps' doors at once.
    campDoors = {}
    mainDoorUid = nil
    local hooked = false
    for _, doorType in ipairs({ ENT_TYPE.FLOOR_DOOR_MAIN_EXIT, ENT_TYPE.FLOOR_DOOR_STARTING_EXIT }) do
        for _, uid in ipairs(get_entities_by(doorType, MASK.FLOOR, LAYER.BOTH)) do
            local door = get_entity(uid)
            if door ~= nil then
                hookMainDoor(door)
                local dest = false -- main exit: the normal 1-1 start
                if doorType == ENT_TYPE.FLOOR_DOOR_STARTING_EXIT then
                    pcall(function()
                        local w, l, t = door:get_target()
                        if w ~= nil and math.floor(w) > 0 then
                            dest = { math.floor(w), math.floor(l or 1), math.floor(t or 0) }
                        end
                    end)
                else
                    mainDoorUid = uid
                end
                campDoors[uid] = dest
                hooked = true
            end
        end
    end
    if hooked then
        doorReadyHeld = false
        doorHookPending = false
        -- What this camp actually offers, once per camp. The other half of the start
        -- door evidence: runStartedFromDoor logs the destination that ARRIVED, and
        -- without this there is no way to tell "the door was never hooked" from "it
        -- was hooked and the destination was lost on the way". A mod's custom door
        -- (hdmod's tutorial door is one) only reaches the party if it is a
        -- FLOOR_DOOR_STARTING_EXIT and its target reads back here.
        if DesyncLog ~= nil then
            local seen = {}
            for uid, dest in pairs(campDoors) do
                seen[#seen + 1] = string.format("%s=%s", tostring(uid),
                    type(dest) == "table"
                        and string.format("%d-%d(theme %d)", dest[1], dest[2], dest[3])
                        or "main exit")
            end
            table.sort(seen)
            -- ...and how far the game's prologue is in the save that is in force here (up to 4, see `prologueEnds` in src/saveShare.lua). It
            -- was reported twice that a camp began with the first time, and no log said by what.
            local prologue = nil
            pcall(function() prologue = savegame.tutorial_state end)
            pcall(DesyncLog.earlyEvent, "camp doors hooked: %s | prologue at %s of 4",
                table.concat(seen, ", "), tostring(prologue))
        end
    end
end

--- Ready up in a networked lobby by pressing UP at the main door. The door is
--- inert online (can_enter -> false), so it never opens; we detect the press
--- here and do what entering used to — toggle ready (public) or ask the host to
--- start (private). Rising-edge on INPUT_DOOR (so a held press acts once) and
--- gated to the local player standing at the door. Purely local: readiness is
--- announced over the reliable channel (setReady), never the world sim.
local function pollReadyDoor()
    if not Network.isActive() or Network.isInRun()
        or Network.phase ~= Network.PHASE.LOBBY then
        doorReadyHeld = false
        return
    end
    local state = get_local_state()
    if state.screen ~= SCREEN.CAMP or next(campDoors) == nil then
        doorReadyHeld = false
        return
    end
    local player = get_player(1, false)
    if player == nil then
        doorReadyHeld = false
        return
    end
    -- which camp door are we standing at, and where does it lead? Sorted so the
    -- answer is stable if two doors ever overlap (purely local UI logic).
    local uids = {}
    for uid in pairs(campDoors) do
        uids[#uids + 1] = uid
    end
    table.sort(uids)
    local atDoor, atDest = false, nil
    for _, uid in ipairs(uids) do
        local door = get_entity(uid)
        if door ~= nil and math.abs(player.x - door.x) <= 1.0
            and math.abs(player.y - door.y) <= 1.5 then
            atDoor = true
            local dest = campDoors[uid]
            atDest = (type(dest) == "table") and dest or nil
            break
        end
    end
    local slots = state.player_inputs and state.player_inputs.player_slots or nil
    local slot = slots and slots[1] or nil
    local pressing = atDoor and slot ~= nil
        and (slot.buttons_gameplay & INPUT_DOOR) ~= 0
    if pressing and not doorReadyHeld then
        module.withoutUsMs = 0 -- (if a run is on without us, they read it here: pollRunWithoutUs)
        if Network.isPublicRoom() then
            -- pressing the door you are already readied at un-readies you;
            -- pressing a DIFFERENT one moves your vote to that door in one press
            if myReady and destLabel(myReadyDest) == destLabel(atDest) then
                myReady = false
                myReadyDest = nil
            else
                myReady = true
                myReadyDest = atDest
            end
            sentReady = true -- (or announceLobbyReady takes it back, once it is known that the run is over)
            Network.setReady(myReady, myPickedChar, myReadyDest)
            toast(not myReady and "Not ready — walk through the door again when you're set"
                or not Network.roomStarted and "Ready! The run starts once everyone is ready"
                or type(Network.roomJoins) == "table" and "Ready! You come in at the run's next door"
                or "Ready! A run is on, and you're in the next one")
        elseif Network.roomStarted then
            -- (the relay starts nothing then, and does not say so)
            toast(module.runIsOn())
        elseif not Network.isHost() then
            toast("Only the host can start the run!")
        elseif not everyoneReady() then
            toast("Waiting for everyone to pick a character...")
        elseif not startRequested then
            startRequested = true
            toast("Starting the run!")
            -- private lobby: the host's door decides where the run begins
            myReadyDest = atDest
            module.startAsked = {}
            module.pollStartResend()
        end
    end
    doorReadyHeld = pressing
end

--- Ask for the start, and again until the run is there (dev131). It was one datagram, and when it
--- was lost the door stayed dead until the host had been out of the camp and back.
module.startAsked = nil -- { sinceMs, sentMs }: of the first request and of the last. Empty until there was one
function module.pollStartResend()
    local asked = module.startAsked
    if asked == nil then
        return
    end
    local now, refused = get_ms(), Network.lastErrorCode
    if Network.phase ~= Network.PHASE.LOBBY then
        startRequested = false -- the run is there. Or our line is gone, and the door is there for another press as soon as we are back
    end
    if not startRequested then
        module.startAsked = nil
    elseif asked.sentMs == nil then
        if module.everybodyHasIt() then
            asked.sinceMs, asked.sentMs = now, now
            Network.requestStart(myReadyDest)
        end
    elseif refused == "not_all_ready" or refused == "not_host" or now - asked.sinceMs > 10000 then
        module.startAsked, startRequested = nil, false -- the door is there for another press
        toast(refused == "not_all_ready" and "Waiting for everyone to pick a character..."
            or refused == "not_host" and "Only the host can start the run!" or "The server does not answer")
    elseif now - asked.sentMs >= 1000 and not Network.simHold then
        if module.everybodyHasIt() then
            asked.sentMs = now
            Network.requestStart(myReadyDest)
        else
            asked.sinceMs = now -- (as in pollRestartResend)
        end
    end
end

--- After connecting, run the game's own play flow (character select, then
--- the camp). Also brings everyone back around after a party wipe.
local playFlowReadyMs = nil -- menu clean and settled since (get_ms)

--- Catch the case a screen change cannot: we are in the camp AND in a lobby, but
--- readiness was never announced because the two became true in the wrong order
--- (see announceLobbyReady). Cheap: three field reads, and it latches on sentReady
--- the moment it succeeds. (Not while it is open whether the run we died in goes on: it cannot
--- succeed then, and the doors were made new on every frame. So a button that was held counted
--- as another press each time, until dev133.)
local function pollLobbyReady()
    if Network.phase ~= Network.PHASE.LOBBY or sentReady or decideLeaveAtMs ~= nil then
        return
    end
    local screen = nil
    pcall(function() screen = get_local_state().screen end)
    if screen ~= SCREEN.CAMP then
        return
    end
    announceLobbyReady()
    doorHookPending = true
end

local function pollPlayFlow()
    if launchedPlayFlow or Network.phase ~= Network.PHASE.LOBBY then
        playFlowReadyMs = nil
        return
    end
    if decideLeaveAtMs ~= nil then
        -- a give-up leave may be about to disconnect us: don't launch character
        -- select underneath it (pollGiveUpLeave decides within a few seconds)
        playFlowReadyMs = nil
        return
    end
    local state = get_local_state()
    if Network.isServer() then
        -- A simulation server has nobody to pick a character or press through a
        -- death screen. Between runs it goes to the camp -- from the main menu at
        -- boot, from a floor it stepped out on -- where every player's game waits
        -- for a run started from the door. Except from the death screen its party's
        -- wipe left it on, along with the players': the lobby host may Quick-Restart
        -- from theirs, and a run has to start from the same screen on every machine
        -- (module.screenClass). Room MQWI's server went on to the camp while the
        -- players restarted, and built 1-2 differently. It stays there until the
        -- host has gone to the camp (module.serverStaysOnDeath).
        if state.loading ~= FADE.NONE or state.screen == SCREEN.CAMP
            or (state.screen == SCREEN.DEATH and module.serverStaysOnDeath()) then
            playFlowReadyMs = nil
            return
        end
        playFlowReadyMs = playFlowReadyMs or get_ms()
        if get_ms() - playFlowReadyMs < 1000 then
            return
        end
        playFlowReadyMs = nil
        launchedPlayFlow = true
        moWarp(1, 1, THEME.BASE_CAMP)
        return
    end
    -- Launch the play flow ONLY from the main menu, never the TITLE screen.
    -- Reaching the title means the player exited (handled in onScreenChange by a
    -- full leave); launching character select there re-used the old session's
    -- torn-down world and wedged a book on the character select.
    if state.screen ~= SCREEN.MENU or state.loading ~= FADE.NONE then
        playFlowReadyMs = nil
        return
    end
    -- coming back from a party wipe via "Exit to Menu", the death-recap book
    -- can still be animating over the menu: starting the play flow underneath
    -- it wedged the journal in an endless page-turn loop on the character
    -- select. Wait for the journal to close, then let the menu settle a beat.
    -- JournalUI(), not get_game_manager(): that API is absent on some Playlunky
    -- builds, and the bare pcall here read the resulting "attempt to call a nil
    -- value" as "no journal is open" -- so this wait, and the wedged page-turn on
    -- CHOOSE ADVENTURER it exists to prevent, never happened at all.
    local journalOpen = false
    pcall(function()
        local j = JournalUI()
        journalOpen = j ~= nil and j.state ~= 0
    end)
    if journalOpen then
        playFlowReadyMs = nil
        return
    end
    playFlowReadyMs = playFlowReadyMs or get_ms()
    if get_ms() - playFlowReadyMs < 1000 then
        return
    end
    playFlowReadyMs = nil
    launchedPlayFlow = true
    -- Start a clean SINGLE-player character select. A co-op player_count left over
    -- from a previous run makes the game render a phantom, empty player preview
    -- (the leftover-world "book" on CHOOSE ADVENTURER). endSession already
    -- restores this on the way out; do it again here so re-entering is always
    -- clean regardless of how we got back to the menu.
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
    toast("Pick your character!")
    play_adventure()
end

--- The death-recap journal — the stats "book" that opens when you die — can get
--- stuck open and render over the character select after: die/End Adventure ->
--- Exit to Title -> re-enter. It's a SEPARATE object from the character-select
--- screen (state.journal_ui vs state.screen_character_select), and is only ever
--- legitimately shown IN a run (LEVEL pause), in the camp lobby, or on the death
--- screen. Anywhere else in a networked session — the character select, the menu
--- during the play flow — it's the stray book and must not show. (On a transition a mod can have opened
--- one of its own, which somebody reads. Until dev135 that was gone at once.)
--- @return boolean
local function journalShouldBeHidden()
    if not Network.isActive() then
        return false -- offline: leave the journal alone
    end
    local screen = get_local_state().screen
    return screen ~= SCREEN.LEVEL
        and screen ~= SCREEN.CAMP
        and screen ~= SCREEN.DEATH
        and not (screen == SCREEN.TRANSITION and InputSync.modsBook())
end

--- Force the stray journal shut (belt: state/opacity) — the render is also
--- skipped in the RENDER_PRE_JOURNAL_PAGE hook below (suspenders), since setting
--- state alone did not stop it from drawing over CHOOSE ADVENTURER.
local function pollCloseStrayJournal()
    if not journalShouldBeHidden() then
        return
    end
    pcall(function()
        local j = JournalUI()
        if j == nil then
            return
        end
        j.state = 0
        j.opacity = 0
        j.fade_timer = 0
    end)
end

--- The journal page-render hook, INSTALLED ONLY WHILE A SESSION IS ACTIVE.
---
--- It exists for one job: skipping the vanilla page render so the stray death-recap
--- book cannot show over a menu or the character select in a networked session.
--- `journalShouldBeHidden` returns false on its first line when `Network.isActive()`
--- is false, so out of a session this hook can never do anything at all.
---
--- Registering it anyway is not free, and it is not harmless. A Lua pre-render hook
--- makes the engine build and hand over a page context for EVERY journal page it
--- draws -- including the fabricated page ids a content mod substitutes for its own
--- journal (hdmod returns 601..620 from ON.POST_LOAD_JOURNAL_CHAPTER, which back no
--- real journal entry). hdmod has no such hook of its own, which is why its tutorial
--- journal works under Playlunky and died the instant it was hosted here: the only
--- difference in that entire code path was this registration.
---
--- So it goes in when a room is joined and comes out when it is left. It is not a
--- per-frame kind, so `Callbacks.sweep` never revives it behind our back.
---
--- Hung on `module` rather than kept in locals for an unglamorous reason: this
--- file's main chunk is AT Lua's hard limit of 200 locals, and three more would not
--- compile. Worth knowing before adding anything else here.
--- @type integer?
module.journalHookId = nil

function module.journalPreRender()
    -- SafeCall: engine-invoked render hook (C++ boundary → no traceback on an
    -- uncaught error). NEVER return the SafeCall result raw: on its error path it
    -- yields an explicit nil, and a raw passthrough is what Playlunky rejects as
    -- "Unexpected return type from function". Normalise to exactly `true` (skip
    -- this page) or NO value at all.
    local hide = SafeCall("eventSync:journalPreRender", journalShouldBeHidden)
    if hide == true then
        return true -- do not draw this journal page
    end
end

--- Put the hook in for the duration of a session and take it out again.
function module.pollJournalHook()
    if ON.RENDER_PRE_JOURNAL_PAGE == nil then
        return -- this Overlunky build has no such hook
    end
    local wanted = Network.isActive()
    if wanted and module.journalHookId == nil then
        module.journalHookId =
            set_callback(module.journalPreRender, ON.RENDER_PRE_JOURNAL_PAGE)
    elseif not wanted and module.journalHookId ~= nil then
        clear_callback(module.journalHookId)
        module.journalHookId = nil
    end
end

-- -------------------------------------------------------------- leaving

--- Out of the run and the room. Both go on for whoever is left in them.
local function leaveRun()
    clearRunState("leaveRun")
    InputSync.endSession()
    Network.leave()
end

--- End MY adventure mid-run: leave the run back to the lobby WITHOUT leaving the
--- session. The others keep playing (the server stands my slot still for them
--- via player_left); the run is over for everyone only once all have ended.
--- clearRunState resets launchedPlayFlow, so the normal play flow (character
--- select -> camp) brings me back to the lobby. No simulation is cancelled here,
--- so this can't desync — it reuses the proven disconnect/markGone path.
--- @param notice string|false|nil # toast to show; false = stay silent (the
---   caller will toast once it knows the outcome — see onDeath/pollGiveUpLeave)
--- @param died boolean? # everybody did, on this game: the relay is told when, to compare
local function endMyAdventure(notice, died)
    local s, f = nil, nil
    if died then
        s, f = InputSync.position()
    end
    clearRunState("endMyAdventure (ON.DEATH / End Adventure)")
    InputSync.endSession()
    Network.endMyRun(s, f)
    if notice ~= false then
        toast(notice or "You ended your adventure — back to the lobby (others play on)")
    end
end

--- @param payload { slot: integer, name: string, last: { s: integer, f: integer, i: integer[] }? }
local function onPlayerLeft(payload)
    local slot = math.floor(tonumber(payload.slot) or 0)
    if payload.why ~= nil and slot == Network.slot then
        -- we were let into a run, and it did not work out: we may not even be in it yet
        Joins.out(payload.why, payload.more)
        return
    end
    if not Network.isInRun() then
        return
    end
    local coming = Joins ~= nil and Joins.leftAgain(slot, payload.last)
    if payload.why ~= nil then
        toast(string.format("%s could not come in this time", tostring(payload.name)))
    elseif InputSync.inRoster ~= nil and not InputSync.inRoster(slot) and not coming then
        -- the simulation server: it has no spelunker, and the run goes on without it
        toast("The server left — playing on without it")
    else
        toast(string.format("%s left — their spelunker is idling", tostring(payload.name)))
    end
    -- payload.last is the server's final relayed input from the leaver: it lets
    -- every surviving machine converge on identical inputs for this slot before
    -- standing them still, so the departure can't fork the simulations. (Who is
    -- only on the way in is marked when this game lets them in: Joins.letIn.)
    if not coming then
        InputSync.markGone(slot, payload.last)
    end
    -- The WORLD HOST left: hand the role to the lowest slot still playing.
    --
    -- runHostSlot is chosen once, at run start, and used to be left there for the
    -- rest of the run. When the player holding it departed, every remaining
    -- machine kept pointing at a slot that was no longer in the game, so
    -- isWorldHost() was false EVERYWHERE. Nothing that only the world host does
    -- got done: the authoritative world/seed stopped being published, and nobody
    -- brought a player back in.
    --
    -- Deterministic on every machine: player_left is an ordered reliable event and
    -- the roster it is computed from is identical everywhere. With who is on the way
    -- in, though not every game has let them in yet: the relay counts them, too.
    if slot == Network.runHostSlot then
        local promoted = Joins.lowest(InputSync.lowestActiveSlot())
        if promoted ~= nil then
            Network.runHostSlot = promoted
            if DesyncLog ~= nil then
                DesyncLog.event("world host slot %d left -> promoted slot %d", slot, promoted)
            end
        end
    end
    -- a departed player can't vote: drop their vote and re-check, so those who
    -- remain can still reach a unanimous restart
    restartVotes[slot] = nil
    tallyRestartVotes()
end

local function endRunToLobby()
    clearRunState("endRunToLobby (death recovery timed out)")
    InputSync.endSession()
    Network.backToLobby()
    toast("Run over — pick your character for the next one!")
end

-- -------------------------------------------------- the server stepping out
--
-- A simulation server that can no longer be the run's reference steps out of the run
-- rather than hold the role (dev88): its world went its own way (every player agrees
-- and it does not -- InputSync's floorMinority, judgeServerPositions and the hosted
-- mods' state), its own party died where nobody else's did, or it is stuck on inputs
-- that never came. Room EVVR's server did neither: stuck on 1-3 it stayed world host
-- while the players played on to 3-4 unchecked, and in the next run, its party dead in
-- a world that was no longer the players', it left its own room (pollGiveUpLeave).
-- Stepping out keeps the room: the relay hands a player the world host's role and
-- tells everyone (`sim_out`), and the server waits in the camp for the next run.
module.simRun = { out = false }

--- Step out now: resign, and stop being the world host at once, so nothing more is
--- published as the run's reference. The run itself ends here on the next GUI frame
--- (pollServerStepOut), not now: this can be reached from inside the lockstep gate's
--- update (a floor fingerprint is judged as the floor engages), and the session is
--- not to be torn down under it.
--- @param why string
--- @param builtApart boolean? # its floor or its hosted mods' run differed from the start
function module.serverStepOut(why, builtApart)
    if not Network.isServer() or module.simRun.out or Network.roomStarted == false then
        return -- not a server, already out, or the run is over anyway
    end
    if ServerReturn ~= nil and ServerReturn.onTrial() then
        -- nobody's reference yet (src/serverReturn.lua): the relay hears it with where we
        -- are, and the players nothing
        ServerReturn.fail(why, builtApart)
        module.simRun = { out = true, why = tostring(why), confirmed = true, endPending = true,
            sentMs = 0, untilMs = 0 }
        Network.runHostSlot = 0
        return
    end
    module.simRun = { out = true, why = tostring(why), confirmed = false, endPending = true,
        sentMs = get_ms(), untilMs = get_ms() + 15000 }
    errorf("simulation server: stepping out of this run -- %s", tostring(why))
    Network.runHostSlot = 0 -- isWorldHost() is false from here; sim_out names the new one
    Network.resign(tostring(why))
end

--- The run ends here a frame after stepping out (see serverStepOut); and the resign is
--- a plain datagram, so it is said again until the relay's sim_out comes back.
function module.pollServerStepOut()
    local out = module.simRun
    if not out.out or not Network.isServer() then
        return
    end
    if out.endPending then
        out.endPending = false
        if runActive or Network.isInRun() then
            clearRunState("stepped out of the run: " .. tostring(out.why))
            InputSync.endSession()
            Network.phase = Network.PHASE.LOBBY
            Network.playerNames = {}
        end
        toast("Stepped out of this run: " .. tostring(out.why))
    end
    if out.confirmed then
        return
    end
    local now = get_ms()
    if now > out.untilMs then
        out.confirmed = true -- unanswered: the room has likely moved on without us
        return
    end
    if now - out.sentMs >= 1000 then
        out.sentMs = now
        Network.resign(out.why)
    end
end

--- Everyone: the simulation server stepped out of the run (the relay's `sim_out`).
--- The world host's role goes to the player the relay named -- the lowest still in
--- the run, which every machine computes alike -- and the run goes on.
--- @param payload { slot: integer, name: string, why: string, host: integer }
function module.onSimOut(payload)
    if type(payload) ~= "table" then
        return
    end
    local slot = math.tointeger(tonumber(payload.slot)) or -1
    if Network.isServer() and slot == Network.slot then
        if not module.simRun.out then
            -- The relay put us out (dev116): this game said nothing for so long, with
            -- every player's running, that a player hosts the run now. It ends here on
            -- the next GUI frame, as when we step out ourselves.
            module.simRun = { out = true, why = tostring(payload.why), endPending = true,
                sentMs = 0, untilMs = 0 }
            errorf("simulation server: put out of this run -- %s", tostring(payload.why))
            Network.runHostSlot = 0
        end
        module.simRun.confirmed = true
        return
    end
    if not Network.isInRun() then
        return
    end
    if slot == Network.runHostSlot then
        local named = math.tointeger(tonumber(payload.host))
        local promoted = named ~= nil and named ~= slot and named
            or Joins.lowest(InputSync.lowestActiveSlot())
        if promoted ~= nil then
            Network.runHostSlot = promoted
        end
        if DesyncLog ~= nil then
            DesyncLog.event("world host: the simulation server (slot %d) stepped out -- %s"
                .. " -> slot %s", slot, tostring(payload.why), tostring(promoted))
        end
    end
    toast("The server stepped out of this run — playing on without it")
end

-- ------------------------------------------------ the server's way into a run (dev89)
--
-- Room MQWI (dev88). The party wiped at 2-1 and the players Quick-Restarted from
-- their death screens. The server's party had died too, on the same frame, and its
-- game went on from its death screen to the camp (the old pollPlayFlow), so it came
-- into the next run from the camp: 1-1 matched, 1-2 did not -- same seed, same
-- inputs, but Spelunky 2.5 decides a floor partly from where the game has been --
-- and it stepped out, which the players saw as the server leaving. The extra camp
-- load was also the "server a second behind" after the restart.
--
-- So between runs the server stays on its death screen while the party may restart
-- from theirs, and follows the lobby host to the camp; it tells the relay where it
-- is (`at`); and a run start names the players' screen (`from`), which the relay
-- waits for the server to reach -- or starts without it.

--- Simulation server, on a fresh run_start: is this run not ours? When the relay
--- names a player as its host it left us out (we were not on the players' screen,
--- or did not get there in time). When it names us, check the screen ourselves
--- before warping anywhere: the relay went by what we last told it.
--- @param payload table
--- @return boolean # true: we stay out of this run
function module.serverSitsOut(payload)
    local host = math.tointeger(tonumber(payload.host))
    if host ~= nil and host ~= Network.slot then
        if runActive or Network.isInRun() then
            -- still in the run the players left (the relay ended it first: run_over)
            clearRunState("sitting the next run out")
            InputSync.endSession()
            Network.phase = Network.PHASE.LOBBY
            Network.playerNames = {}
        end
        module.simRun = { out = true, why = "not on the screen the run started from",
            confirmed = true, endPending = false, sentMs = 0, untilMs = 0 }
        Network.runHostSlot = host
        Network.roomStarted = true
        if DesyncLog ~= nil then
            pcall(DesyncLog.earlyEvent, "run_start without us: the players started it from the %s,"
                .. " and this game is at the %s -- waiting in the camp for the next run",
                tostring(payload.from), module.screenClass(true))
        end
        toast("Sitting this run out: the players started it from another screen")
        return true
    end
    local from = payload.from
    if from == nil then
        return false -- an older relay: nothing to compare
    end
    local mine = module.screenClass(true)
    if mine == from then
        return false
    end
    -- The relay thought we were there and we are not. Taking the run anyway is what
    -- room MQWI did: a world built differently from everyone's. Step out of it before
    -- it begins; the relay hands a player the world host's role.
    Network.roomStarted = true
    module.simRun = { out = false }
    module.serverStepOut(string.format("the run started from the %s, and this game was at the %s",
        tostring(from), mine))
    return true
end

--- Simulation server, on its death screen between runs: stay on it? While the run
--- that ended was the players' too (we neither stepped out of it nor sat it out),
--- and the party's lobby host -- who starts the next run, a Quick Restart from this
--- same screen or the camp door -- has not gone to the camp. A reopened private room
--- has a player ready only once they are in the camp (announceLobbyReady; the relay
--- clears readiness from before the run), so the host being ready says it. With no
--- players left nobody restarts from here: the camp is where the next ones arrive.
--- @return boolean
function module.serverStaysOnDeath()
    if module.simRun.out then
        return false
    end
    local host = (Network.lobbyPlayers or {})[1]
    if type(host) ~= "table" then
        return false
    end
    return not (Network.roomStarted == false and host.ready == true)
end

--- Simulation server: tell the relay where our game is (module.screenClass, a screen
--- load counted as where it goes), when that changes and every second besides -- one
--- datagram can be lost, and a run start may be waiting on it.
module.serverWhere = { at = nil, sentMs = 0 }
function module.pollServerWhere()
    local w = module.serverWhere
    if not Network.isServer() or not Network.isActive() or Network.reportWhere == nil then
        w.at = nil
        return
    end
    local at = module.screenClass(true)
    local now = get_ms()
    local try, ok, why = nil, nil, nil
    if ServerReturn ~= nil then
        try, ok, why = ServerReturn.report()
    end
    if at ~= w.at or ok ~= w.ok or now - w.sentMs >= 1000 then
        if at ~= w.at and DesyncLog ~= nil and DesyncLog.earlyEvent ~= nil then
            pcall(DesyncLog.earlyEvent, "server: at the %s", at) -- between runs, mostly
        end
        w.at, w.ok, w.sentMs = at, ok, now
        Network.reportWhere(at, try, ok, why)
    end
end

--- A player: the relay is holding the run we asked for until the server gets to our
--- screen (a moment at most, see the relay's begin_run). Said once, so the wait does
--- not read as the restart having been ignored.
module.simHoldShown = false
function module.pollSimHold()
    local hold = Network.simHold == true and not Network.isServer() and not Network.isInRun()
    if hold and not module.simHoldShown then
        toast("Waiting a moment for the server to get here...")
    end
    module.simHoldShown = hold
end

--- Simulation server only: every player has gone or ended their adventure, and
--- the server has reopened the lobby. A player's game finds that out for itself; a
--- simulation server has no spelunker to, and would simulate an empty world on.
local function onRunOver()
    if not Network.isServer() or not Network.isInRun() then
        return
    end
    clearRunState("run_over (no players left in the run)")
    InputSync.endSession()
    Network.phase = Network.PHASE.LOBBY
    Network.playerNames = {}
    toast("Run over -- waiting for players")
end

local function onDeath()
    if not Network.isInRun() then
        return
    end
    -- We go on from here at once, to a floor that is booked: the next run's first, or one that is
    -- loaded again for everybody. This death is one of before that (dev131). A vote to restart can
    -- pass as the death screen fades in, and the new run was over then on the games that were
    -- so far, which left the room.
    if pendingWarp ~= nil or pendingMoWarp ~= nil then
        return
    end
    -- A QUICK RESTART kills the party to do its work, so ON.DEATH fires for a
    -- restart just as it does for a real wipe. Tearing the run down here made the
    -- restart unrecoverable: `run end` runs first, runActive goes false, and every
    -- path that could have caught the restart -- suppressRestartFade,
    -- interceptInstantRestart, even the "restart NOT intercepted" notice -- is
    -- gated on still being in a run, so all of them returned at their first line.
    -- The local reload then ran unsuppressed and the player dropped into a SOLO
    -- game while the session stayed in the room. That is exactly the reported
    -- "it put me in my own game, and when I went back to camp I was still in the
    -- room", and it is why not one restart line ever reached the log.
    --
    -- Tell the two apart by the RESET flag, which only a restart raises, plus the
    -- suppression window for the case where we already consumed the flag this
    -- frame. A real wipe has neither and still ends the run below.
    local isRestart = false
    pcall(function()
        isRestart = (get_local_state().quest_flags & QUEST_RESET) ~= 0
    end)
    local goes = module.goes -- (as of the last frame of that floor)
    local own = goes.on == SCREEN.LEVEL and goes.screen == SCREEN.DEATH and goes.loading ~= FADE.NONE
    if (isRestart or get_ms() < restartSuppressUntil) and not own then
        return -- the restart paths own this death; leave the run intact for them
    end
    -- ON.DEATH means OUR whole party is dead. That happens on a real party wipe
    -- AND when a player uses "End Adventure", which gives up by killing the
    -- party on this machine. First soft-leave immediately: the OTHERS keep
    -- playing — the server stands our slot still for them (player_left /
    -- markGone) and their machines despawn our spelunker, exactly like a
    -- disconnect. This never stalls or desyncs them (no sim is cancelled; the
    -- brief local divergence before markGone is a one-shot the checksum alarm
    -- ignores). We do NOT ask the host for a floor rescue anymore — for End
    -- Adventure that rescue relaunched/desynced the run and couldn't be told
    -- apart from a give-up.
    endMyAdventure(false, true) -- stay silent: pollGiveUpLeave toasts once it knows
    -- Now decide what this death meant. A real party wipe fires on EVERY
    -- machine, so all soft-leave and the server reopens the room (we stay in the
    -- lobby to restart together). A solo End Adventure fires only here, so the
    -- room keeps running for the others — in that case we leave it entirely.
    -- pollGiveUpLeave asks the relay which it was.
    decideLeaveAtMs = get_ms()
    module.waitSaid = false
end

--- Waits out a client party wipe: cleared by a rescue warp (the wipe was our
--- diverged world's artifact), by the run ending for real (host died too →
--- pollRunOver), or by the deadline — then the run is over locally as well.
local function pollDeathRecovery()
    if deathRecoveryUntil == nil then
        return
    end
    if not runActive or not Network.isInRun() then
        deathRecoveryUntil = nil
        return
    end
    if pendingWarp ~= nil or pendingMoWarp ~= nil then
        deathRecoveryUntil = nil -- a rescue warp is here; it takes over
        return
    end
    local now = get_ms()
    if now >= deathRecoveryUntil then
        deathRecoveryUntil = nil
        endRunToLobby()
        return
    end
    -- the host may still be inside its own resync rate-limit window when the
    -- first plea lands: repeat it until something answers
    if now >= deathResendMs then
        deathResendMs = now + 2500
        Network.sendEvent("resync_req", { death = 1 })
    end
end

--- "Return to Main Menu" from the lobby/camp never passed through the mid-run
--- leave path, so the session (and with it the bridge/server helpers) lived
--- on as a zombie. A lobby member who has already been through the play flow
--- and is sitting on the main menu has backed out: leave properly. The grace
--- period skips the menu moments the play flow itself passes through.
local function pollMenuExit()
    if Network.phase ~= Network.PHASE.LOBBY or not launchedPlayFlow then
        menuSinceMs = nil
        return
    end
    local screen = get_local_state().screen
    if screen ~= SCREEN.MENU and screen ~= SCREEN.TITLE then
        menuSinceMs = nil
        return
    end
    menuSinceMs = menuSinceMs or get_ms()
    if get_ms() - menuSinceMs < 3000 then
        return
    end
    menuSinceMs = nil
    toast("Left the online session")
    leaveRun()
end

--- The network session died underneath a live run (server gone, host left,
--- timeout): finish the run locally and put the player somewhere sane.
local function pollSessionAlive()
    if not runActive or Network.phase == Network.PHASE.INGAME then
        return
    end
    clearRunState("pollSessionAlive (network session gone)")
    InputSync.endSession()
    toast((Network.rejoining ~= nil or Network.backFromRun)
        and "The connection was lost. Getting back into the room..." or "Session ended — returning to camp")
    -- Also where a load into the run is under way and its first frame has not come yet: a game that stood
    -- still for ten seconds hears that it was let in and that the relay has lost it, in one go. It went
    -- on into that floor and stayed there, in no run and never in the camp (dev131).
    local state = get_local_state()
    local screen = state.loading ~= FADE.NONE and state.screen_next or state.screen
    if screen == SCREEN.LEVEL or screen == SCREEN.TRANSITION then
        moWarp(1, 1, THEME.BASE_CAMP)
    end
end

--- The server reopened the room (someone's whole party died and reset it)
--- while WE are still mid-run: our world diverged from the one that ended.
--- Give the real party-death event a moment to arrive; if we're still playing
--- after that, follow everyone back to the lobby for the next run.
local function pollRunOver()
    if not runActive or Network.phase ~= Network.PHASE.INGAME
        or Network.roomStarted ~= false then
        runEndedNoticeMs = nil
        return
    end
    runEndedNoticeMs = runEndedNoticeMs or get_ms()
    if Network.isServer() then
        -- The relay says when (run_over), once a simulation server has had time to
        -- finish the run in its own world (dev89): it is a moment behind the players,
        -- and its party's death -- and the death screen a Quick Restart starts from
        -- -- may still be coming. This is for a relay that never says, and then not
        -- to the camp: between runs, pollPlayFlow decides where the server goes.
        if get_ms() - runEndedNoticeMs >= 10000 then
            runEndedNoticeMs = nil
            onRunOver()
        end
        return
    end
    if get_ms() - runEndedNoticeMs < 3000 then
        return
    end
    runEndedNoticeMs = nil
    toast("The run ended on another player's screen — back to camp!")
    clearRunState("pollRunOver (room reopened)")
    InputSync.endSession()
    Network.backToLobby()
    moWarp(1, 1, THEME.BASE_CAMP)
end

--- After a whole-party death we soft-left to the lobby (onDeath). Now tell the
--- two cases apart:
---   * Real party wipe — everyone died, so the server reopened the room
---     (roomStarted == false). Stay put: the group restarts together from the
---     lobby, exactly as before.
---   * Solo End Adventure — the room is still running for the others. Leave the
---     room entirely. Their machines already removed our spelunker (markGone +
---     despawn).
---
--- The relay knows which (dev131): it was told the frame we died on, and says "on" once
--- another player's game is past it with somebody alive, and "wait" for as long as none
--- has got there. Until then three seconds decided, and a party that had died together
--- was torn apart by one game that was some seconds behind, or by one lost datagram. They
--- still decide with a relay before 1.0.35. Any other answers as soon as it is heard, and if it is not
--- heard at all, the room is looked for again as after any lost connection.
local function pollGiveUpLeave()
    if decideLeaveAtMs == nil then
        return
    end
    if Network.phase ~= Network.PHASE.LOBBY then
        decideLeaveAtMs = nil -- already left the session, or never reached the lobby
        return
    end
    local answer, waited = Network.endAnswer(), get_ms() - decideLeaveAtMs
    if Network.roomStarted == false or answer == "over" then
        -- the room reopened: everyone's party died, so it's a real wipe. Stay in
        -- the lobby and ready up — the group restarts together.
        decideLeaveAtMs = nil
        toast("Run over — pick your character for the next one!")
        return
    end
    if answer == "wait" then
        if waited >= 2000 and not module.waitSaid then
            module.waitSaid = true
            toast("Waiting for the others' games to get here...")
        end
        return
    end
    if answer == "on" or (waited >= GIVEUP_DECIDE_MS and (Network.isServer() or not Network.answersEnds())) then
        decideLeaveAtMs = nil
        if Network.isServer() then
            -- Only the server's own party died: its world is not the players' any
            -- more. It keeps its room and steps out of this run instead of leaving.
            module.serverStepOut("its party died in its own world, not in the players'")
            return
        end
        leaveRun() -- the others keep playing
        toast("You left the room")
    end
end

--- Quitting to the menu mid-run (pause -> Quit/Exit) starts a fade toward MENU.
--- The moment that fade begins we STOP feeding lockstep inputs, so if we wait for
--- the fade to finish before telling the server we left (onScreenChange fires
--- only once MENU is actually reached), everyone else stalls for the whole fade
--- on "Waiting for other players...". Catch the fade at its FIRST frame (via
--- screen_next) and LEAVE right away, so the others get our player_left and
--- markGone us almost immediately — they keep playing without a freeze.
---
--- We fully leave (not a soft-leave back to the lobby): "Exit Game" means the
--- player wants out, so we disconnect (the others keep playing) and
--- ride the fade out to the main menu, rather than getting re-launched into
--- character select. Once we're leaving, phase is IDLE so nothing pulls us back.
local function pollQuitLeave()
    if not Network.isInRun() then
        return
    end
    local state = get_local_state()
    if (state.screen == SCREEN.LEVEL or state.screen == SCREEN.TRANSITION)
        and (state.screen_next == SCREEN.MENU or state.screen_next == SCREEN.TITLE) then
        leaveRun() -- full leave; the rest of the lobby plays on
    end
end

local function onScreenChange()
    local screen = get_local_state().screen
    module.isThrough() -- (as in PRE_LEVEL_GENERATION)
    -- Reaching the TITLE screen while in a session means the player used "Exit to
    -- Title": they've quit the online game entirely. Fully leave and tear down the
    -- session (network, bridge, run state) so NOTHING leaks into the next game.
    -- This must run before the in-run/lobby handling below — without it a soft-left
    -- player (phase LOBBY after a death / End Adventure) stayed in the session at
    -- the title, and pollPlayFlow would re-launch character select over the old,
    -- torn-down world (the "book on the character select" bug that then
    -- destabilised the mod and eventually crashed it).
    if screen == SCREEN.TITLE and Network.isActive() then
        leaveRun() -- the lobby carries on without us
        return
    end
    if Network.isInRun() then
        -- End Adventure mid-run: leave THIS run back to the lobby, but stay in
        -- the session and let the others keep playing (the server stands our
        -- slot still for them). The run ends for everyone only once all have
        -- ended. Falls through so a quit-to-camp still marks us ready below.
        if screen == SCREEN.MENU or screen == SCREEN.TITLE then
            endMyAdventure()
        elseif screen == SCREEN.CAMP and (InputSync.hasStarted() or module.hasGotThere()) then
            -- (Else the run was heard of on the way to the camp, and our own warp into it comes next. Until dev133 it was only the first of the
            -- two: whoever ended it as its first floor faded in stood in the camp, and in the run, and the others waited for good.)
            endMyAdventure()
        else
            return -- still in the run (normal level change): nothing to do
        end
    end
    if screen ~= SCREEN.CAMP then
        return
    elseif Network.phase == Network.PHASE.LOBBY then
        announceLobbyReady()
        doorHookPending = true
        startRequested = false
    else
        sentReady = false -- (our line is gone: pollLobbyReady sees to this camp as soon as we are back in the room)
    end
end

--- Tell the server we are ready, for a camp visit that has not announced it yet.
---
--- This used to live inline in onScreenChange, which meant it could only ever run
--- ON A SCREEN CHANGE, and only if we were already in a LOBBY at that instant.
--- A player rejoining mid-run satisfies neither: leaveRun drops the phase to IDLE
--- FIRST and the warp back to the camp happens while it is still IDLE, so that
--- screen change is skipped -- and by the time they re-enter the room the phase
--- becomes LOBBY while they are ALREADY STANDING IN THE CAMP, so no further screen
--- change ever comes. The result was a player who never announced readiness at
--- all, so nobody brought them into the run and they sat in the camp indefinitely.
--- That is the "they were never set into the game" report.
---
--- Now driven from a poll as well, so entering the lobby is enough on its own.
function announceLobbyReady()
        -- (not while it is open whether the run we died in goes on: ready is ready to come into it)
        if not sentReady and decideLeaveAtMs == nil then
            sentReady = true
            -- trust player_select[1] only when a REAL character select ran on
            -- the way here (launchedPlayFlow). Otherwise it still holds the
            -- roster's player 1 — the HOST's character, enforced during the
            -- last run — and re-reading it turned everyone into the host on
            -- the next run (the instant-restart-to-camp path skips the
            -- character select entirely).
            if launchedPlayFlow or myPickedChar == nil then
                myPickedChar = myChosenChar()
            end
            -- PUBLIC lobby: NOT ready yet — you ready up by walking through the
            -- main door (send the char now so the roster has it either way).
            -- PRIVATE lobby: ready as soon as you reach the camp, as before.
            -- And so is whoever lost the connection in the run: they want to be back in it.
            myReady = not Network.isPublicRoom() or Network.backFromRun == true
            Network.backFromRun = nil
            myReadyDest = nil -- back in camp: readied at the main exit again
            Network.setReady(myReady, myPickedChar, nil)
            module.readyHealMs = get_ms() -- this IS the send; give it time to land
            if DesyncLog ~= nil then
                DesyncLog.event("lobby ready announced: ready=%s public=%s roomStarted=%s",
                    tostring(myReady), tostring(Network.isPublicRoom()),
                    tostring(Network.roomStarted))
            end
        end
end

--- Into a room by the menu (Network.connect): nothing counts there of the camp that we were in before. The end of a run
--- forgets that too, but a room can be over without a run in it: the relay was started again, or our line was gone. Until
--- dev133 the next room had no character select then. It took us for somebody who had gone back to the menu, and three seconds
--- later we were out of it (pollMenuExit). And who had been ready in a public room was so in the next one, from the main menu.
--- Nor does anything that was still open there: a restart without an answer, or whether the run that we had died in is over. Without a
--- room both are given up, but a relay on the same PC answers before the next frame.
function module.newRoom()
    launchedPlayFlow, sentReady, startRequested, myReady, myReadyDest = false, false, false, false, nil
    restartNonce, awaitingRestartUntil, lobbyRestartAttempts, decideLeaveAtMs = nil, 0, 0, nil
end

--- Put our readiness back when the server's copy of it no longer matches.
---
--- announceLobbyReady sends it ONCE per camp visit, as a single datagram, and the
--- server can lose it two ways: the datagram is dropped, or the lobby reopens on
--- top of it. The second is the ordinary end of a run: every player reaches the
--- camp on the same frame and sends endrun, then ready. The server interleaves the
--- machines, so the first finisher's ready arrives before the last finisher's
--- endrun, and a server before 1.0.12 cleared every ready when that endrun reopened
--- the room. Our sentReady said it was done, so nothing was ever sent again: one
--- player showed as not ready for good and the host's door answered "Waiting for
--- everyone to pick a character..." with both characters picked.
---
--- While a run is on, too (dev131): who waits to come into it waited for ever after one
--- lost datagram. Module-scoped: this file's main chunk is at Lua's 200-local limit.
module.readyHealMs = 0
function module.pollReadyHeal()
    if not sentReady or Network.phase ~= Network.PHASE.LOBBY or Network.isInRun() then
        return
    end
    if type(Network.lobbyPlayers) ~= "table" then
        return
    end
    local mine = nil
    for _, player in ipairs(Network.lobbyPlayers) do
        if type(player) == "table" and player.slot == Network.slot then
            mine = player
        end
    end
    -- (who we play as is in that datagram as well, and nothing else says it until we go through a door. Relays before 1.0.38 do not
    -- say whom they have for us)
    if mine == nil or (mine.ready == true) == myReady and (mine.char == nil or myPickedChar == nil or mine.char == myPickedChar) then
        return
    end
    -- one datagram a second until the lobby push agrees: the first resend crosses
    -- the push that would have confirmed it, and resending the same value is a no-op
    local now = get_ms()
    if now - module.readyHealMs < 1000 then
        return
    end
    module.readyHealMs = now
    Network.setReady(myReady, myPickedChar, myReadyDest)
    if DesyncLog ~= nil then
        DesyncLog.event("lobby ready RESENT: server has ready=%s char=%s, ours is %s %s",
            tostring(mine.ready == true), tostring(mine.char), tostring(myReady), tostring(myPickedChar))
    end
end

Network.onEvent("run_start", onRunStart)
Network.onEvent("player_left", onPlayerLeft)
Network.onEvent("run_over", onRunOver)
Network.onEvent("sim_out", module.onSimOut)
Network.onEvent("levelseed", onLevelSeed)
Network.onEvent("resync_req", onResyncReq)
Network.onEvent("floor_warp", onFloorWarp)
Network.onEvent("restart_vote", onRestartVote)
Network.onEvent("money", onMoney)
Network.onEvent("tready", module.onTransitionReady)
Network.onEvent("floor_go", module.onFloorGo)

-- Global infrastructure callbacks, registered once and never cleared: they all
-- no-op unless a networked session is active.
--
-- The load screen's and the generation's are heads of the ordered passes (see
-- module.ordered): our state sync, seed and reset come before every one of a hosted
-- mod's callbacks for those events on every machine, which until dev86 only held
-- where the engine happened to keep ours first.
module.ordered(ON.PRE_LOAD_SCREEN, "eventSync:preLoadScreen", function()
    -- a mid-run instant-restart vote returns true to SKIP the restart load, so
    -- the presser keeps playing; that also means skipping the seed/roster setup
    local skip = SafeCall("eventSync:interceptInstantRestart", interceptInstantRestart)
    if skip == true then
        return true
    end
    -- Backstop for a local-only menu screen (settings/profile/leaderboard) that
    -- PRE_UPDATE never saw: skip the load rather than let this machine drop out of
    -- the shared simulation on its own (see suppressMenuScreens).
    local menuSkip = false
    pcall(function()
        local st = get_local_state()
        if Network.isInRun() and MENU_SCREENS[st.screen_next] then
            st.screen_next = st.screen
            menuSkip = true
        end
    end)
    if menuSkip then
        return true
    end
    if module.ownWarp ~= nil then
        local state = get_local_state()
        if pendingMoWarp == nil and module.onOurWay() and not InputSync.hasStarted() and state.screen_next == SCREEN.CAMP then
            -- Somebody left the death screen for the camp just as the run began. They stood in the camp then, and in the run, and the
            -- others waited for them for good (dev133).
            module.warpGoesOn(state)
        end
        local own = module.ownWarp
        if module.loadIsOurs() then
            if own.run == nil and not Network.isInRun() then
                -- Out of a run nobody can say whether the mods have heard of it before us or after. And a press in that fade is over with it: if the
                -- flag stayed up with the line gone, a run would begin by itself as soon as that is back.
                module.warpGoesOn(state)
            elseif own.run ~= nil and not (own.run == "camp" and own.raised)
                or own.run == nil and own.screen == SCREEN.LEVEL and state.screen_next == SCREEN.LEVEL then
                -- (whoever goes to the camp or the main menu instead gets there. But which floor is loaded again is not theirs to say, nor a mod's)
                module.keepOurWay(state)
            end
            own.loads = own.run == nil and module.headingFor(state) or nil
        end
        if own.updates ~= nil and not own.through and DesyncLog ~= nil then
            DesyncLog.event("run start: the floor is loaded in update %d after our warp (%d held), and the hosted mods have %s that a run begins",
                own.updates, own.waits, own.tells == "not yet" and "NOT heard" or "heard")
        end
        module.isThrough()
    end
    -- the values of the game's save: the room host's where something is played, else our own. Before House.hold, which keeps
    -- what it finds
    if SaveShare ~= nil and SaveShare.tend ~= nil then
        SafeCall("saveShare:tend", SaveShare.tend, true)
    end
    -- LAST THING BEFORE THE ENGINE BLOCKS. Level generation runs no Lua of ours,
    -- so this is the final chance to tell the server we are alive but about to go
    -- quiet; without it a slow floor gets us dropped mid-run (see
    -- Network.sendLoadingNotice). Sent unconditionally and before the bracketed
    -- work below, so even a crash in that work leaves the warning already on the
    -- wire.
    pcall(Network.sendLoadingNotice, true)
    -- bracketed: enforceRoster rebuilds the party (spawn_player) and
    -- applyStateSync writes inventories -- native calls that can hard-crash
    if DesyncLog ~= nil then
        DesyncLog.enter("preLoadScreen")
    end
    SafeCall("eventSync:onPreLoadScreen", onPreLoadScreen)
    -- last, after our reset: what the hosted mods' own callbacks see next
    SafeCall("eventSync:showRunReset", module.showRunReset)
    if DesyncLog ~= nil then
        DesyncLog.leave("preLoadScreen")
    end
end)

-- Out-of-run restart guard, running EVERY frame for as long as the session is
-- alive. Between a run ending and the next one starting we had no hook that could
-- see a restart at all: inputSync's PRE_UPDATE (which owns suppressRestartFade)
-- returns at `not Network.isInRun()`, and ON.PRE_LOAD_SCREEN simply does not fire
-- for the regeneration a post-wipe restart performs — the log shows
-- `>> preLevelGeneration` with no preceding `>> preLoadScreen` and no probe line.
-- So every branch added to interceptInstantRestart for this case was unreachable,
-- and the press fell straight through into a private run.
--
-- Guarded on ON.PRE_UPDATE existing: some Playlunky builds do not define it, and
-- an unguarded set_callback(fn, nil) aborts the whole chunk (see main.lua).
if ON.PRE_UPDATE ~= nil then
    set_callback(function()
        if Network.isInRun() then
            return
        end
        local st = get_local_state()
        module.carryOn(st)
        if not Network.isActive() then
            module.goes.on = nil
            return
        end
        local reset = 0
        pcall(function() reset = st.quest_flags & QUEST_RESET end)
        if reset == 0 then
            module.noteGoing(st)
            return
        end
        if DesyncLog ~= nil and get_ms() >= restartProbeMs then
            restartProbeMs = get_ms() + 400
            DesyncLog.event(
                "out-of-run restart caught: phase=%s screen=%s screen_next=%s loading=%s",
                tostring(Network.phase), tostring(st.screen),
                tostring(st.screen_next), tostring(st.loading))
        end
        local own = module.ownWarp
        if own ~= nil and not own.through and (own.raised or own.tells ~= nil) then
            -- Nobody has pressed anything: a warp of our own has raised it, as every one out of the camp does. To the camp it goes on. Any other one was
            -- into a run that is over for us by now, and goes nowhere. (Until dev135 it was taken for a press, and we asked for a run that nobody wanted.)
            if own.t == THEME.BASE_CAMP then
                st.quest_flags, own.raised = st.quest_flags & ~QUEST_RESET, false
                return
            end
            module.ownWarp = nil
        elseif get_ms() >= awaitingRestartUntil then
            if lobbyRestartAttempts >= 2 then
                return -- gave up asking; let the local restart run rather than strand them
            end
            lobbyRestartAttempts = lobbyRestartAttempts + 1
            hostBeginRestart()
        end
        -- Cancel the local restart itself, exactly as suppressRestartFade does for
        -- the in-run case: clear the flag, and what was going on before goes on. (Until dev135
        -- any fade was called off, that of our own way back to the camp too.)
        pcall(function()
            st.quest_flags = st.quest_flags & ~QUEST_RESET
            if st.loading ~= FADE.NONE then
                module.unpress(st)
            end
        end)
    end, ON.PRE_UPDATE)
end
module.ordered(ON.PRE_LEVEL_GENERATION, "eventSync:preLevelGeneration", function()
    -- again, because not every load has a PRE_LOAD_SCREEN
    module.isThrough()
    if SaveShare ~= nil and SaveShare.tend ~= nil then
        SafeCall("saveShare:tend", SaveShare.tend, true)
    end
    -- bracketed: set_pre_coffin hooks a ThemeInfo virtual and the seed/roster
    -- enforcement below writes engine state mid-load
    if DesyncLog ~= nil then
        DesyncLog.enter("preLevelGeneration")
    end
    -- install the unlock-coffin suppression BEFORE generation runs add_coffin
    SafeCall("eventSync:suppressUnlockCoffins", suppressUnlockCoffins)
    SafeCall("eventSync:onPreLevelGeneration", onPreLevelGeneration)
    -- last, after our reset: what the hosted mods' own callbacks see next
    SafeCall("eventSync:showRunReset", module.showRunReset)
    if DesyncLog ~= nil then
        DesyncLog.leave("preLevelGeneration")
    end
end)
set_callback(function()
    if DesyncLog ~= nil then
        DesyncLog.enter("postLevelGeneration")
    end
    -- Backstop: the late PRE_LEVEL_GENERATION callback has taken QUEST_RESET down
    -- already. If anything ever stopped it, it still must not reach the level, where
    -- the restart guards would read it as a player's instant restart.
    SafeCall("eventSync:hideRunReset", module.hideRunReset)
    SafeCall("eventSync:onPostLevelGeneration", onPostLevelGeneration)
    -- generation is over, so the unlock-coffin hook has served its purpose; release
    -- it here, the one place the ThemeInfo it sits on is guaranteed still alive
    -- (unconditional: onPostLevelGeneration has early returns, this must not)
    SafeCall("eventSync:releaseCoffinHook", releaseCoffinHook)
    if DesyncLog ~= nil then
        DesyncLog.leave("postLevelGeneration")
    end
end, ON.POST_LEVEL_GENERATION)
-- The journal page-render hook used to be registered HERE, unconditionally, for the
-- whole run of the game. It is now installed only while a session is active -- see
-- pollJournalHook, and the note above it for what that cost.
set_callback(function()
    if DesyncLog ~= nil then
        DesyncLog.frameMark("guiframe:eventSync")
    end
    SafeCall("eventSync:pollLobbyReady", pollLobbyReady)
    SafeCall("eventSync:pollReadyHeal", module.pollReadyHeal)
    SafeCall("eventSync:pollPlayFlow", pollPlayFlow)
    SafeCall("eventSync:pollCloseStrayJournal", pollCloseStrayJournal)
    -- ...and own the journal render hook's lifetime, so it is absent outside a
    -- session rather than installed and inert
    SafeCall("eventSync:pollJournalHook", module.pollJournalHook)
    SafeCall("eventSync:pollCampDoor", pollCampDoor)
    SafeCall("eventSync:pollReadyDoor", pollReadyDoor)
    SafeCall("eventSync:pollAutoStart", pollAutoStart)
    -- death recovery reads pendingWarp, so it must observe it BEFORE
    -- applyPendingWarp consumes it on the same frame
    SafeCall("eventSync:pollDeathRecovery", pollDeathRecovery)
    SafeCall("eventSync:applyPendingWarp", applyPendingWarp)
    SafeCall("eventSync:pollRestartResend", pollRestartResend)
    SafeCall("eventSync:pollOnceMore", module.pollOnceMore)
    SafeCall("eventSync:pollStartResend", module.pollStartResend)
    SafeCall("eventSync:pollRestartVote", pollRestartVote)
    SafeCall("eventSync:pollMenuExit", pollMenuExit)
    SafeCall("eventSync:pollQuitLeave", pollQuitLeave)
    SafeCall("eventSync:pollSessionAlive", pollSessionAlive)
    SafeCall("eventSync:pollRunOver", pollRunOver)
    SafeCall("eventSync:pollGiveUpLeave", pollGiveUpLeave)
    SafeCall("eventSync:pollRunWithoutUs", module.pollRunWithoutUs)
    SafeCall("eventSync:pollServerStepOut", module.pollServerStepOut)
    SafeCall("eventSync:pollServerWhere", module.pollServerWhere)
    SafeCall("eventSync:pollSimHold", module.pollSimHold)
    -- host keeps the next floor's seed flowing on the unreliable channel so a
    -- stalled reliable channel can't starve a non-host of it (see pollRebroadcastSeed)
    SafeCall("eventSync:pollRebroadcastSeed", pollRebroadcastSeed)
    SafeCall("eventSync:refreshBackLayerLights", refreshBackLayerLightsRender)
    -- last: execute any warp booked by the polls above (unless a load fade
    -- is in flight, in which case it waits — never warp mid-fade)
    SafeCall("eventSync:pollMoWarp", pollMoWarp)
    if DesyncLog ~= nil then
        DesyncLog.frameDone("guiframe:eventSync")
    end
end, ON.GUIFRAME)
--- The per-frame polls ON.GAMEFRAME runs: a head of the ordered pass (module.ordered),
--- so in a room hosting a mod they run before the mod's callbacks for it and for
--- ON.FRAME, and a rollback replay (src/rollback.lua) runs them in that
--- same place, once a replayed frame (Determinism.replayPass). As a callback of their
--- own the engine ran them wherever its hash map put them, and a replay after the
--- mod's: a layer-door travel the first play could make before 2.5's frame hooks
--- looked, a replay made after them.
function module.gameframeTick()
    if DesyncLog ~= nil then
        DesyncLog.frameMark("gameframe:eventSync")
    end
    SafeCall("eventSync:pollLayerTravel", pollLayerTravel)
    SafeCall("eventSync:pollBackLayerLights", pollBackLayerLights)
    SafeCall("eventSync:pollTrackMoney", pollTrackMoney)
    if DesyncLog ~= nil then
        DesyncLog.frameDone("gameframe:eventSync")
    end
end
-- in the pass, as module.ordered decides: without Determinism a callback of its own,
-- which a replay runs itself (rollback.lua's gameframePass asks this)
module.gameframeOrdered = rawget(_G, "Determinism") ~= nil and type(Determinism.head) == "function"
    and type(Determinism.tail) == "function"
module.ordered(ON.GAMEFRAME, "eventSync:gameframe", function()
    local rb = rawget(_G, "Rollback")
    if not module.gameframeOrdered and rb ~= nil and rb.resimulating == true then
        return -- the replay runs it, at the replayed frame's turn
    end
    module.gameframeTick()
end)
-- The leaked-entity sweep runs at POST_UPDATE, NOT on GAMEFRAME with the other
-- per-frame polls. GAMEFRAME fires from inside the engine's update — that is why a
-- crash there reads `IN engineUpdate` — so destroying entities from it means
-- freeing them while the engine may still be walking its own entity list. 2.5 does
-- its own destroys from inside `post_update_state_machine`, i.e. a point the
-- engine has finished with; POST_UPDATE is the equivalent for us. It fires once
-- per simulated update, exactly like GAMEFRAME, so the lockstep determinism the
-- sweep depends on is unchanged.
--
-- Bracketed with its own frame mark: this destroys engine objects, so if it ever
-- IS the thing that dies, crash_frame.txt must say so by name instead of leaving
-- it indistinguishable from the engine's own update.
function module.installHidePress() -- (a function: this chunk is at Lua's 200-local limit)
    if Determinism ~= nil and Determinism.beforeLoaded ~= nil then
        Determinism.beforeLoaded(function(state) module.carryOn(state) end) -- (else `hidePress` would do that, and count as asked for this load already)
    end
    for _, name in ipairs({ "POST_UPDATE", "RESET", "LOADING" }) do
        local event = ON[name]
        if event ~= nil then
            module.ordered(event, "eventSync:hidePress", function()
                return module.hidePress(event)
            end)
            if name ~= "POST_UPDATE" then
                module.ordered(event, "eventSync:afterTheMods", function()
                    module.afterTheMods(event)
                end, true)
            end
        end
    end
end
module.installHidePress()
for _, name in ipairs({ "PRE_UPDATE", "POST_UPDATE" }) do
    local note = name == "PRE_UPDATE" and module.noteBeforeAnUpdate or module.noteAfterTheMods
    if ON[name] ~= nil then
        module.ordered(ON[name], "eventSync:noteAfterTheMods", function()
            SafeCall("eventSync:noteAfterTheMods", note)
        end, true)
    end
end
module.sweepTick = pollSweepParked -- once a frame at most, whoever calls it (InputSync.catchUp)
if ON.POST_UPDATE ~= nil then
    set_callback(function()
        if DesyncLog ~= nil then
            DesyncLog.frameMark("postupdate:sweepParked")
        end
        SafeCall("eventSync:pollSweepParked", pollSweepParked)
        if DesyncLog ~= nil then
            DesyncLog.frameDone("postupdate:sweepParked")
        end
    end, ON.POST_UPDATE)
end
-- Illumination objects die with the level: drop every reference the moment
-- the level starts tearing down, so nothing ever touches freed engine memory
-- (that's a native access violation, not a catchable Lua error).
set_callback(function()
    -- SafeCall for consistency (engine-invoked; only assignments, but this keeps
    -- every callback body on the caught+traceable path so an uncaught,
    -- unlocatable error can no longer originate from our registered callbacks).
    SafeCall("eventSync:preLevelDestruction", function()
        -- Position lights follow no entity, so there is nothing to decouple — just
        -- drop our references before the level frees the illuminations.
        playerLights = {}
        pendingLayerTravel = {}
    end)
end, ON.PRE_LEVEL_DESTRUCTION)
-- (before the mods hear of anything that comes at the end of that update, wherever the engine keeps these two)
module.ordered(ON.DEATH, "eventSync:onDeath", function()
    SafeCall("eventSync:onDeath", onDeath)
end)
module.ordered(ON.SCREEN, "eventSync:onScreenChange", function()
    SafeCall("eventSync:onScreenChange", onScreenChange)
end)

EventSync = module
return module
