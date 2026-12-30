-- Modded Online — online co-op for Spelunky 2 with script mods.
--
-- It runs the Lua of other mods inside THIS state, against an environment that it builds
-- (src/modHost.lua), and never changes their files. LOADER.md is the brief for that: the
-- facts it rests on, and what must not regress. AGENTS.md is where to start for all the rest.
--
-- Only one copy may be enabled. Two would do everything twice, and PackDir() would resolve
-- to whichever the load order reached first.

meta = {
    name = "Modded Online",
    version = "2.0.0-dev139",
    description = "Online co-op with your script mods",
    author = "EatYoCake + DoctorPuppy",
    online_safe = false, -- not for the *official* online — that's the point
    unsafe = true,       -- the network, and files for the settings and logs
}

-- ------------------------------------------------------------- screen messages
--
-- Every print() lands at the top left of the screen. Ours are diagnostics (setup
-- reports, hosting summaries, error traces), and a hosted mod's own debug prints
-- arrive the same way: it runs in this Lua state, so its `print` is ours. They show
-- only with SETTINGS > ENABLE DEBUG MESSAGES on (`Network.config.debugMessages`), or
-- with a global MO_DEBUG in this state (the game's console has one of its own). The
-- diagnostics still reach the desync log and the boot log either way.
--
-- Installed FIRST, before anything can print. The setting is not known until
-- netCore has loaded config.json, so lines printed before then are held, and
-- FlushHeldMessages (end of this file) shows or drops them.
--
-- `alwaysPrint` is the engine's own print, for the one message that must show
-- regardless: a second copy of Modded Online enabled, which nothing else survives.
local alwaysPrint = print
do
    local held = {}
    local HELD_MAX = 64

    --- true: show, false: hide, nil: not known yet
    local function shown()
        if rawget(_G, "MO_DEBUG") == true then
            return true
        end
        local net = rawget(_G, "Network")
        if type(net) ~= "table" or type(net.config) ~= "table" then
            return nil
        end
        return net.config.debugMessages == true
    end

    local function release(show)
        local early = held
        held = {}
        if show then
            for _, entry in ipairs(early) do
                pcall(entry.fn, table.unpack(entry.args, 1, entry.args.n))
            end
        end
    end

    local function gate(real)
        return function(...)
            local show = shown()
            if show == nil then
                if #held < HELD_MAX then
                    held[#held + 1] = { fn = real, args = table.pack(...) }
                end
                return
            end
            if #held > 0 then
                release(show)
            end
            if show then
                return real(...)
            end
        end
    end

    -- message is "the same as print"; printf, prinspect and messpect print too
    for _, name in ipairs({ "print", "message", "printf", "prinspect", "messpect" }) do
        local real = rawget(_G, name)
        if type(real) == "function" then
            _G[name] = gate(real)
        end
    end

    --- Show or drop what was printed before the setting was known. If netCore never
    --- loaded, something is badly broken and the lines are shown.
    function FlushHeldMessages()
        local show = shown()
        if show == nil then
            show = true
        end
        release(show)
    end
end

-- ------------------------------------------------------------------ boot trace
--
-- A breadcrumb file, written and FLUSHED at every step of loading, for the failure
-- mode that leaves nothing else behind: the game dying during boot with no Lua error
-- and nothing in spelunky.log. A player on the far end of that cannot tell whether
-- the crash was in our code, in a hosted mod, or in Playlunky before either ran.
--
-- It lives in the GAME ROOT rather than in the pack, on purpose: it has to be
-- openable before `src.util`, which is where PackDir lives, so it cannot ask which
-- pack it belongs to. Being easy to find and send is a second reason.
--
-- Everything here is pcall'd and degrades to a no-op. `io` is absent unless
-- Playlunky granted unsafe mode, and a diagnostic that breaks the boot in order to
-- report a boot problem would be worse than no diagnostic.
local BOOT_LOG = "modded_online_boot.log"
local bootStep

--- The last line the previous boot managed to write, if it never reached READY.
--- Handed to modHost below so a native crash can be stepped around rather than
--- merely described: a call that did not return last time is not made again.
local unfinished = nil

do
    -- what last time managed before it stopped, read BEFORE this run truncates it
    pcall(function()
        local previous = io.open(BOOT_LOG, "r")
        if previous == nil then
            return
        end
        local body = previous:read("*a") or ""
        previous:close()
        local last = nil
        for line in body:gmatch("[^\r\n]+") do
            last = line
        end
        if last ~= nil and last:find("READY", 1, true) == nil then
            unfinished = last
        end
    end)

    local handle = nil
    pcall(function()
        handle = io.open(BOOT_LOG, "w")
    end)

    bootStep = function(step)
        if handle == nil then
            return
        end
        pcall(function()
            handle:write(step .. "\n")
            handle:flush() -- every step: a crash would take a buffer with it
        end)
    end

    bootStep("Modded Online " .. tostring(meta.version) .. " boot")
    if unfinished ~= nil then
        -- say it where the player will see it, not only in a file they must be told
        -- to look for
        pcall(print, "[ModdedOnline] THE PREVIOUS BOOT DID NOT FINISH. It stopped"
            .. " after: " .. unfinished .. "  --  see " .. BOOT_LOG
            .. " in your Spelunky 2 folder.")
        bootStep("previous boot stopped after: " .. unfinished)
    end
end

bootStep("require src.util")
require("src.util")
-- where every path of ours points: the first thing to check when settings do not
-- stick or a helper does not start (dev83)
pcall(function()
    bootStep("pack folder: " .. PackRootPath())
end)

local MODULES = {
    -- FIRST, and it has to stay first: it replaces the global `set_callback` so that
    -- every registration the modules below make is recorded and can be revived. A
    -- hosted mod shares our callback id space and can destroy ours by accident.
    "src.callbacks",
    -- The determinism guarantees a hosted mod runs under. Before every module that
    -- registers one of its callbacks as a head or a tail of the ordered passes
    -- (eventSync: its load-screen and generation work comes before the hosted mod's,
    -- in every pass), and before modHost, which installs them into every sandbox.
    "src.determinism",
    -- What textures look like, for games that number them otherwise. Before modHost, which
    -- hands the global it replaces to the hosted mods.
    "src.skins",
    "src.json",
    "src.netCore",
    "src.desyncLog",
    -- The pet and the save that a run's floors are built from. Before saveShare, which has it
    -- give the player's own back first.
    "src.house",
    -- Before packSetup, which seeds through it, and before modHost, whose
    -- requestedPacks() the SYNC SAVE DATA button reads.
    "src.saveShare",
    "src.inputSync",
    "src.eventSync",
    -- The simulation server's way back into a run at a later floor (dev125). After
    -- eventSync: its load and generation work goes after that module's.
    "src.serverReturn",
    -- A player comes into a run at a door (dev131). After serverReturn, whose hand-over of a
    -- run it uses.
    "src.joins",
    -- Says in the log how the game draws the health and items (dev126). Reads only.
    "src.hudWatch",
    -- The snapshot experiment (mo_snapshot.on, SNAPSHOT_EXPERIMENT.md). Inert without
    -- the flag. After inputSync, whose gate hands it the update first and whose
    -- ordered tail it registers on.
    "src.snapshotProbe",
    -- The entity hooks of every script here, set right across a load (dev102). Inert
    -- until rollback installs it; before rollback, which does.
    "src.entityHooks",
    -- A hosted mod's own Lua state, kept by every save and put back by every load
    -- (dev103). Inert until rollback captures; before rollback, which does.
    "src.hostedState",
    -- Rollback (mo_rollback.on, PHASE2_3.md): checkpoints, replays, the self-test.
    -- Inert without the flag. After inputSync and eventSync, whose state it keeps,
    -- and after snapshotProbe, whose world capture the self-test compares with.
    "src.rollback",
    -- desync logs to the server's Discord, for players who opted in
    "src.logShip",
    -- The menu probe (mo_menuprobe.on), first of the menu modules so its PRE_UPDATE
    -- sees the menu input before menuInput's swallows it.
    "src.menuProbe",
    -- The game's own menu input, and MODDED ONLINE as the main menu's ONLINE row.
    -- After inputSync and eventSync, so their PRE_UPDATEs run first; before menuUI,
    -- which they open and ask about.
    "src.menuInput",
    "src.mainMenuHook",
    -- The game's own font and menu sprites. Before menuUI and chat, which register
    -- what they draw with it.
    "src.vanillaUI",
    "src.menuUI",
    "src.chat",
    -- The other players in the camp lobby, as puppets (after vanillaUI, which draws
    -- their name tags).
    "src.campPuppets",
    -- Choosing which mods to host, and arranging the disk so they can be. Loaded
    -- before modHost because modHost reads the flag file this maintains.
    "src.packSetup",
    "src.setupUI",
    -- The replacement for the one above. Hosting still does not happen at load: it
    -- happens below, and only when mo_host.on exists.
    "src.modHost",
}

for _, path in ipairs(MODULES) do
    bootStep("require " .. path)
    SafeCall("main/require " .. path, require, path)
end
bootStep("all modules loaded")
-- netCore has read config.json by now: show or drop what was printed before it
FlushHeldMessages()

-- Two enabled copies of Modded Online is a configuration nothing downstream can
-- survive: both register every callback, and PackDir() resolves to whichever the load
-- order reached first. It is an easy state to end up in -- install a new version
-- without disabling the one already there -- and it looks from the outside like the
-- new build simply crashing on boot.
bootStep("checking for a second Modded Online")
if Network ~= nil and Network.enabledScriptPacks ~= nil then
    for _, name in ipairs(Network.enabledScriptPacks()) do
        if name:lower():find("modded", 1, true) ~= nil
            and name:lower():find("online", 1, true) ~= nil then
            pcall(alwaysPrint, "[ModdedOnline] '" .. name .. "' is ALSO enabled. Two copies"
                .. " of Modded Online cannot run together -- everything would happen"
                .. " twice. Disable one in Modlunky.")
            bootStep("WARNING: a second Modded Online is enabled: " .. name)
        end
    end
end

-- Crash-trace: mark the start of the ENGINE's simulation update. Registered HERE,
-- after every module, meant as the LAST ON.PRE_UPDATE callback to run — the first
-- attempt marked this inside inputSync's PRE_UPDATE and chat's PRE_UPDATE (which
-- registers later) promptly overwrote it, so every crash still read
-- `OUT preUpdate:chat` and the marker taught us nothing. From here until
-- ON.POST_UPDATE the engine + every content mod's per-entity update runs, so a
-- crash showing `IN engineUpdate` is provably NOT in Modded Online's own code.
-- Registering last does not guarantee running last, though: Overlunky fires a
-- script's callbacks in the hash order of their ids (determinism.lua, "the order of
-- ON.LEVEL"), so a hosted PRE_UPDATE can still mark after this one.
set_callback(function()
    if DesyncLog ~= nil then
        DesyncLog.frameMark("engineUpdate")
    end
end, ON.PRE_UPDATE)

-- The mod picker: a checkbox per installed script pack in Playlunky's options
-- panel. Runs BEFORE autoHost so that a selection made last session, but never
-- applied because the player quit straight from the options panel, is arranged now
-- rather than lost.
-- `SetupUI.install` rather than SetupUI.install: if that module failed to load,
-- indexing nil here would take the boot down while REPORTING a boot problem, and the
-- trace would stop on a line blaming the picker for someone else's fault.
bootStep("setupUI: registering the mod picker")
if SetupUI ~= nil then
    SafeCall("setupUI:install", SetupUI.install)
else
    bootStep("setupUI: MODULE MISSING, skipped")
end

-- Run each selected content mod's Lua inside THIS state, with its registrations
-- reaching the engine, instead of prepending a determinism payload into its
-- main.lua. Does nothing unless mo_host.on names a pack -- see src/modHost.lua for
-- why that is a file and not a setting.
-- Named one at a time: hosting a mod runs someone else's code, and if that is what
-- takes the game down, the last line of the trace should say whose.
if ModHost == nil then
    bootStep("modHost: MODULE MISSING, nothing can be hosted")
else
    ModHost.lastFatalStep = unfinished
    -- read straight from the option rather than through SetupUI, so it still works
    -- if the picker itself failed to load
    if rawget(_G, "options") ~= nil and options.mo_skip_textures == true then
        ModHost.skipTextures = true
        bootStep("skipping hosted textures (option is on)")
    end
    -- say it in the trace, so a log answers "was the switch actually on?" without
    -- anyone having to ask
    bootStep("hosted textures: "
        .. (ModHost.texturesDisabled() and "DISABLED (mo_notextures.on)" or "on"))
    for _, packDir in ipairs(ModHost.requestedPacks()) do
        bootStep("hosting " .. packDir)
        -- name each of the mod's own files as it runs. 2.5 is 56 modules and hdmod
        -- 199; if one of them takes the process down natively, this is the only
        -- thing that will have recorded which.
        ModHost.onProgress = function(_, path)
            bootStep("  " .. packDir .. ": " .. tostring(path))
        end
        local report = SafeCall("modHost:hostOne", ModHost.hostOne, packDir)
        ModHost.onProgress = nil
        if SaveShare ~= nil and SaveShare.noteHosted ~= nil then
            SafeCall("saveShare:noteHosted", SaveShare.noteHosted, packDir, report)
        end
        local fault = ModHost.faults[packDir]
        bootStep((fault ~= nil and "NOT HOSTED, it stopped with an error: " .. packDir .. ": " .. fault)
            or (report ~= nil and "hosted " or "NOT hosted in this start: ") .. packDir)
    end
end

-- The window in which a fresh run's QUEST_FLAG.RESET is shown to the hosted mods
-- (see EventSync.showRunReset), and the end of the load with which a game comes into a
-- run that is on (see serverReturn.lua). Both must run AFTER the hosted mods' own
-- PRE_LOAD_SCREEN / PRE_LEVEL_GENERATION callbacks and before the engine's load.
-- Overlunky fires callbacks in id-hash order, not registration order (HANDOFF section
-- 17), so since dev86 these are tails of the ordered passes (determinism.lua, "the
-- order hosted callbacks run in"), which holds however the engine orders them.
if EventSync ~= nil and EventSync.installRunResetWindow ~= nil then
    bootStep("eventSync: run start window for the hosted mods")
    SafeCall("main/installRunResetWindow", EventSync.installRunResetWindow)
end
if ServerReturn ~= nil and ServerReturn.installTail ~= nil then
    bootStep("serverReturn: the end of the load screen's callbacks")
    SafeCall("main/serverReturnTail", ServerReturn.installTail)
end

-- A probe over the journal-chapter load, armed by mo_trace.on, mo_journalprobe.on
-- or mo_nojournalpages.on. Registered AFTER hosting, because it reads the hosted
-- mods' own globals out of their sandboxes -- which do not exist until they have run.
if ModHost ~= nil and ModHost.installJournalProbe ~= nil then
    bootStep("modHost: journal probe (mo_trace.on / mo_journalprobe.on"
        .. " / mo_nojournalpages.on)")
    SafeCall("main/installJournalProbe", ModHost.installJournalProbe)
end

-- The ticks may have changed since the last start, and with them whose savegame.sav the game should have.
-- After hosting, which shows which mods keep progress, and before the first update, in which they load it.
if SaveShare ~= nil and SaveShare.settle ~= nil then
    bootStep("saveShare: the progress of the mods that are ticked")
    SafeCall("main/settleProgress", SaveShare.settle)
end

-- The game has gone through its first screens without us, and the ticked mods with it. What they do at the very first of them is done
-- now (see "the start of the game that a hosted mod has missed" in src/modHost.lua).
if ModHost ~= nil and ModHost.missedStart ~= nil then
    bootStep("modHost: what the ticked mods do at the game's first screen")
    SafeCall("main/missedStart", ModHost.missedStart)
end

bootStep("READY")
dbg("Modded Online " .. meta.version .. " loaded — open the main menu to host or join")
