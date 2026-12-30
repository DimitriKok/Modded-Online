--- Modded Online -- rollback: back to a lockstep frame, and forward again. Phases 2
--- and 3 of the simulation-server plan; see PHASE2_3.md.
---
--- Lockstep stays: every machine still simulates every frame from the same inputs.
--- What this adds is going BACK. At known frames (checkpoints) a machine keeps the
--- engine's own save state of the level, with the Lua state of the parts of the mod
--- that change from frame to frame (participants), and it can load one later and play
--- forward again with update_state(), many frames inside one rendered frame. Two
--- things use it:
---
---   * server reconciliation (phase 2). The simulation server tells a player whose
---     spelunkers moved differently from its own what they were at a checkpoint
---     frame (inputSync's `fix`). The player loads its checkpoint for that frame,
---     takes the server's values and plays forward to where it was: one hitch, where
---     there used to be a floor resync, and the floor's progress is kept.
---   * prediction (phase 3). A player missing a peer's input for the next frame plays
---     on with a guess (the peer's last input) for a few frames instead of waiting,
---     and when the real input comes and differs, goes back to before it and plays
---     forward with it.
---
--- Nothing here runs without mo_rollback.on. And nothing is used in a room until the
--- solo self-test has shown, on this machine and with these mods, that a load and a
--- replay reach the same world the first time through did (mo_rollback_verdict.txt).
--- The engine's save state restores the engine and not Lua, and a hosted mod (2.5)
--- keeps state of its own; whether that matters is exactly what the test measures.
---
--- What the engine gives (Overlunky's API): save_state/load_state on the four slots
--- the game preallocates for its own online rollback, SaveState:new() for more (32
--- MiB each), and update_state(), one logic frame, which fires the update callbacks
--- again (nested) and "can even be called thousands of times". Save and load belong
--- outside an update, in POST_UPDATE or GUIFRAME: this runs in the POST_UPDATE tail.

local module = {}

local FLAG = PackPath("mo_rollback.on")
local REPORT = PackPath("mo_rollback_report.txt")
local VERDICT = PackPath("mo_rollback_verdict.txt")

--- @class RollbackOptions
--- @field test integer      # solo self-test trips (0: none)
--- @field frames integer    # frames played, then replayed, in one trip
--- @field after integer     # frames into a level before a trip starts
--- @field roomlike integer  # 1: a trip runs the hosted mods as in a room (the determinism shim on)
--- @field correct integer   # 1: in a room, take the simulation server's corrections (phase 2)
--- @field predict integer   # frames a missing peer input may be guessed ahead (phase 3; 0: never)
--- @field every integer     # 0: save on demand, positive: periodic prediction ring
--- @field force integer     # 1: use rollback in a room without a passing self-test (testing only)
--- @field budget integer    # ms a replay may take; one that would take longer is refused
--- @field maxreplay integer # frames one replay may cover
--- @field drill integer     # in a room: a rollback that should change nothing, every this many seconds (0: none)
--- @field hooks integer     # 1: entity hooks are watched and set right across every load (entityHooks.lua)
--- @field luastate integer  # 1: a hosted mod's registrations and Lua state go back with every load (hostedState.lua)
--- @field userdata integer  # 1: every entity's user_data goes back with every load (entityHooks.lua; needs hooks=1)
module.defaults = {
    test = 3, frames = 120, after = 120, roomlike = 1,
    correct = 1, predict = 0, every = 0, force = 0,
    budget = 1200, maxreplay = 300, drill = 0, hooks = 1, luastate = 1, userdata = 1,
}
module.PREDICT_MAX = 6
module.PREDICT_REPLAY_MS = 16
module.PREDICT_SAVE_MS = 6 -- soft limit for an on-demand save, within one 60 Hz frame

--- `key=value` lines; anything else is ignored. Empty file = the defaults.
--- @param text string
--- @return RollbackOptions
function module.parseOptions(text)
    local o = {}
    for k, v in pairs(module.defaults) do
        o[k] = v
    end
    local explicitCorrect = false
    for line in (text or ""):gmatch("[^\r\n]+") do
        local key, value = line:match("^%s*(%a+)%s*=%s*(.-)%s*$")
        if key ~= nil and module.defaults[key] ~= nil then
            local n = math.tointeger(tonumber(value))
            if n ~= nil and n >= 0 then
                o[key] = n
                if key == "correct" then explicitCorrect = true end
            end
        end
    end
    o.hooks = o.hooks ~= 0 and 1 or 0
    o.luastate = o.luastate ~= 0 and 1 or 0
    o.userdata = o.userdata ~= 0 and 1 or 0
    o.predict = math.max(0, math.min(module.PREDICT_MAX, o.predict))
    o.every = math.max(0, math.min(o.predict > 0 and o.predict or 1, o.every))
    -- Asking just for on-demand prediction must not quietly turn on a
    -- full correction checkpoint every two seconds, even after backing
    -- out of prediction on a heavy mod. Explicit correct=1 still does.
    if o.predict > 0 and o.every == 0 and not explicitCorrect and o.drill == 0 then
        o.correct = 0
    end
    o.frames = math.max(1, o.frames)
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

--- @param name string
--- @return integer?
function module.option(name)
    return options ~= nil and options[name] or nil
end

--- For the tests: run with these options (nil: off).
--- @param o RollbackOptions?
function module.setOptions(o)
    options = o
end

-- ------------------------------------------------------------------ the report

local reportLines = 0

--- Appended and closed every line: a load_state that takes the game down must still
--- leave the line saying it was about to load.
local function report(fmt, ...)
    if reportLines >= 3000 then
        return
    end
    reportLines = reportLines + 1
    local ok, text = pcall(string.format, fmt, ...)
    text = ok and text or tostring(fmt)
    pcall(function()
        local f = io.open(REPORT, "a")
        if f ~= nil then
            f:write(text, "\n")
            f:close()
        end
    end)
    if DesyncLog ~= nil and DesyncLog.earlyEvent ~= nil then
        pcall(DesyncLog.earlyEvent, "rollback: %s", text)
    end
end
module.report = report

-- Breadcrumbs for a crash (with mo_trace.on): a mark in crash_frame.txt around every
-- save and load and the replay between, and a line in crash_notes.txt for every load
-- and how its replay ended. Room NQQR's host crashed tearing down a transition after
-- nine drills on that run, and nothing said whether any load had come near it.
--- @param name string
local function markIn(name)
    local log = rawget(_G, "DesyncLog")
    if log ~= nil and type(log.frameMark) == "function" then
        pcall(log.frameMark, name)
    end
end

--- @param name string
local function markOut(name)
    local log = rawget(_G, "DesyncLog")
    if log ~= nil and type(log.frameDone) == "function" then
        pcall(log.frameDone, name)
    end
end

local function crashNote(fmt, ...)
    local log = rawget(_G, "DesyncLog")
    if log ~= nil and type(log.traceNote) == "function" then
        pcall(log.traceNote, "rollback: " .. fmt, ...)
    end
end

-- ------------------------------------------------------------------ the verdict

--- The string a room is matched on: the verdict holds only for the mods it was
--- measured with.
--- @return string
local function modSignature()
    local sig = "?"
    pcall(function()
        sig = tostring(Network.modSignature())
    end)
    return sig
end

--- The build a verdict was measured on, for the record (the verdict holds for the
--- rollback revision below, not for the build).
--- @return string
local function buildVersion()
    return tostring(meta ~= nil and meta.version or "?")
end

--- The revision of the code a verdict vouches for: this file; the host the hosted mods
--- run in (modHost, determinism, callbacks); the world capture the self-test compares
--- (snapshotProbe); the entity hooks a load sets right (entityHooks, since revision 7);
--- a hosted mod's Lua state a load puts back (hostedState, since revision 8);
--- a floor a drill came back different on, which the server judges (since revision 9);
--- how a hosted callback is marked in the crash trace (callbacks, determinism: revision 10);
--- every entity's user_data, which a load puts back (entityHooks, since revision 11);
--- how a hosted mod reads the engine's `state` and `prng` (modHost, revision 12);
--- what a mod holds weakly, and a checkpoint kept again with its correction (revision 13);
--- the hosted mods' rolls while a fresh run loads (revision 14);
--- which checkpoints a drill needs before earning a verdict (revision 15);
--- bounded prediction checkpoints at the start of a gap (revision 16);
--- a hosted mod's sound callbacks, kept from the engine on a server (modHost, revision 17);
--- a hosted mod clearing a callback of its own a second time (modHost, revision 18);
--- a hosted mod's run handed over as far as it is known (determinism, modHost, revision 19);
--- a game that is behind plays on through several frames at once (module.forward, revision 20);
--- a hosted mod whose folder has a comma in its name, and a text of its own for each mod's progress (modHost, revision 21);
--- a hosted mod's `require` as the engine has it, and its files wherever it keeps them (modHost, revision 22);
--- the pages that a hosted mod gives the journal, fitted into what the game has built, and a restart that is taken back before a mod
--- hears of it (modHost, determinism, revision 23);
--- what a hosted mod does at the game's first screen, done as we start (modHost, revision 24);
--- a hosted mod's rolls, and in which order it hears of what comes at the end of an update, ON.FRAME included (determinism, callbacks,
--- revision 25); their count of frames, and what comes every so many of them (determinism, modHost, revision 26);
--- and what of the gate and of eventSync a load puts back or a replay runs. A verdict measured on another revision says nothing about this one, and a
--- build that changes none of that keeps its verdict -- until dev95 every build threw
--- every verdict away, and two test sessions in a row ran with rollback off.
--- tests/test_rollback.py keeps a hash of that code for this number: change the code
--- without bumping it and the test fails.
module.REVISION = 26

local verdict = nil -- { pass, mods, rollback, version, line, msPerFrame }

--- @return table?
function module.readVerdict()
    local text = nil
    pcall(function()
        local f = io.open(VERDICT, "r")
        if f ~= nil then
            text = f:read("*a")
            f:close()
        end
    end)
    if text == nil then
        verdict = nil
        return nil
    end
    local first = text:match("^([^\r\n]*)") or ""
    verdict = {
        pass = first == "PASS",
        mods = text:match("\nmods=([^\r\n]*)") or "",
        rollback = math.tointeger(tonumber(text:match("\nrollback=(%d+)"))),
        version = text:match("\nversion=([^\r\n]*)") or "",
        line = first,
        checkpointMaxMs = tonumber(text:match("checkpoint max ms=([%d%.]+)")),
        -- what one replayed frame cost when it was measured: the estimate a replay
        -- is held to until this game has made one of its own
        msPerFrame = tonumber(text:match("replay ms/frame=([%d%.]+)")),
    }
    return verdict
end
module.readVerdict()

--- Is there a passing verdict for the mods this game runs now, on this revision?
--- @return boolean
local function passedHere()
    return verdict ~= nil and verdict.pass and verdict.mods == modSignature()
        and verdict.rollback == module.REVISION
end

--- Did the self-test pass here, with the mods this game runs now?
--- @return boolean, string
function module.verdictOk()
    if options ~= nil and options.force == 1 then
        return true, "forced (force=1)"
    end
    if verdict == nil then
        return false, "the self-test has not been run (see PHASE2_3.md)"
    end
    if verdict.mods ~= modSignature() then
        return false, "the self-test was run with other mods"
    end
    if verdict.rollback ~= module.REVISION then
        if verdict.rollback == nil then
            return false, string.format("the self-test was run on an older build (%s): run it again",
                verdict.version)
        end
        return false, string.format("the self-test was run on rollback revision %d, and this build's"
            .. " is %d: run it again", verdict.rollback, module.REVISION)
    end
    if not verdict.pass then
        return false, "the self-test did not pass: " .. verdict.line
    end
    return true, "the self-test passed"
end

--- @param pass boolean
--- @param lines string[]
local function writeVerdict(pass, lines)
    pcall(function()
        local f = io.open(VERDICT, "w")
        if f ~= nil then
            f:write(pass and "PASS" or ("FAIL: " .. tostring(lines[1] or "?")), "\n")
            f:write("mods=", modSignature(), "\n")
            f:write("rollback=", tostring(module.REVISION), "\n")
            f:write("version=", buildVersion(), "\n")
            for i = pass and 1 or 2, #lines do
                f:write(lines[i], "\n")
            end
            f:close()
        end
    end)
    module.readVerdict()
end

-- ------------------------------------------------------------------ save handles

--- One of the engine's four preallocated save slots.
--- @param slot integer
--- @return table?
function module.slotHandle(slot)
    if type(rawget(_G, "save_state")) ~= "function" or type(rawget(_G, "load_state")) ~= "function" then
        return nil
    end
    return {
        name = "slot " .. tostring(slot),
        save = function() save_state(slot) end,
        load = function() load_state(slot) end,
    }
end

--- A save state of our own (SaveState:new, 32 MiB), or nil on a build without one.
--- @return table?
function module.newHandle()
    local cls = rawget(_G, "SaveState")
    if cls == nil or type(cls.new) ~= "function" then
        return nil
    end
    local ok, h = pcall(cls.new)
    if not ok or h == nil then
        return nil
    end
    return {
        name = "SaveState",
        save = function() h:save() end,
        load = function() h:load() end,
    }
end

-- ------------------------------------------------------------------ participants

--- @class RollbackParticipant
--- @field capture fun(): any        # this frame's state, as plain data (a copy)
--- @field restore fun(data: any)    # put it back
--- @field veto (fun(): string?)?    # why this frame cannot be a checkpoint, or nil

local participants = {}

--- Register (or replace) a part of the mod whose state a load must put back.
--- @param name string
--- @param part RollbackParticipant
function module.participate(name, part)
    for _, p in ipairs(participants) do
        if p.name == name then
            p.part = part
            return
        end
    end
    participants[#participants + 1] = { name = name, part = part }
end

--- @return string?
local function vetoed()
    for _, p in ipairs(participants) do
        if p.part.veto ~= nil then
            local ok, why = pcall(p.part.veto)
            if not ok then
                return p.name .. " failed: " .. tostring(why)
            end
            if why ~= nil and why ~= false then
                return p.name .. ": " .. tostring(why)
            end
        end
    end
    return nil
end

--- A save no load will go back to now (a checkpoint written over or forgotten, a drill's
--- home once it is back): a participant that holds something for as long as a load may
--- want it (modHost's shut registrations) can let it go.
--- @param lua table?
local function releaseAll(lua)
    if type(lua) ~= "table" then
        return
    end
    for _, p in ipairs(participants) do
        if p.part.release ~= nil and lua[p.name] ~= nil then
            pcall(p.part.release, lua[p.name])
        end
    end
end
module.releaseAll = releaseAll

--- @return table?, string?
local function captureAll(deadline)
    local out = {}
    for _, p in ipairs(participants) do
        local ok, data = pcall(p.part.capture, deadline)
        if not ok then
            releaseAll(out)
            return nil, p.name .. ": " .. tostring(data)
        end
        out[p.name] = data
        if deadline and get_ms() >= deadline then
            releaseAll(out)
            return nil, "prediction checkpoint deadline reached during " .. p.name
        end
    end
    return out
end

--- @param lua table
--- @return boolean, string?
local function restoreAll(lua)
    for _, p in ipairs(participants) do
        local ok, err = pcall(p.part.restore, lua[p.name])
        if not ok then
            return false, p.name .. ": " .. tostring(err)
        end
    end
    return true
end

-- ------------------------------------------------------------------ checkpoints

--- @class Checkpoint
--- @field seq integer
--- @field offset integer
--- @field token any      # the run's (EventSync.runToken): never another run's
--- @field lua table      # every participant's state
--- @field handle table
--- @field index integer

local stats = {
    saves = 0, saveMs = 0, loads = 0, loadMs = 0,
    checkpointMaxMs = 0, predictionSaves = 0,
    replays = 0, frames = 0, replayMs = 0, refused = 0, failed = 0,
}
module.stats = stats

--- @param name string
--- @param handles table[]
--- @return table
function module.newRing(name, handles)
    return { name = name, handles = handles or {}, entries = {}, next = 1 }
end

--- The newest checkpoint of `ring` on screen `seq` at or before `offset`.
--- @return Checkpoint?
function module.latest(ring, seq, offset, token)
    local best = nil
    for _, cp in pairs(ring.entries) do
        if cp.seq == seq and cp.offset <= offset and cp.token == token
            and (best == nil or cp.offset > best.offset) then
            best = cp
        end
    end
    return best
end

--- The checkpoint of `ring` at exactly (seq, offset).
--- @return Checkpoint?
function module.find(ring, seq, offset, token)
    for _, cp in pairs(ring.entries) do
        if cp.seq == seq and cp.offset == offset and cp.token == token then
            return cp
        end
    end
    return nil
end

--- Forget every checkpoint: a new screen, or the run is over. The engine's save
--- states do not outlive their level anyway.
function module.forget(ring)
    for _, cp in pairs(ring.entries) do
        releaseAll(cp.lua)
    end
    ring.entries = {}
end

--- Keep this frame as a checkpoint: over the one already kept for the same frame, or
--- else over the ring's oldest.
--- @param deadline number? # soft time limit for an on-demand checkpoint
--- @return Checkpoint?, string?
function module.checkpoint(ring, seq, offset, token, deadline)
    if ring == nil or #ring.handles == 0 then
        return nil, "no save state to keep it in"
    end
    local why = vetoed()
    if why ~= nil then
        return nil, why
    end
    local started = get_ms()
    local lua, err = captureAll(deadline)
    if lua == nil then
        return nil, err
    end
    local same = module.find(ring, seq, offset, token)
    local i = same ~= nil and same.index or ring.next
    local handle = ring.handles[i]
    local old = ring.entries[i]
    ring.entries[i] = nil -- not valid while it is being written
    if old ~= nil then
        releaseAll(old.lua)
    end
    local t0 = get_ms()
    markIn("rollback:save")
    local ok, e = pcall(handle.save)
    markOut("rollback:save")
    if not ok then
        releaseAll(lua) -- kept for a checkpoint that is not there
        return nil, "the save failed: " .. tostring(e)
    end
    stats.saves = stats.saves + 1
    stats.saveMs = stats.saveMs + (get_ms() - t0)
    stats.checkpointMaxMs = math.max(stats.checkpointMaxMs, get_ms() - started)
    if same == nil then
        ring.next = i % #ring.handles + 1
    end
    local cp = { seq = seq, offset = offset, token = token, lua = lua, handle = handle, index = i }
    ring.entries[i] = cp
    return cp
end

-- ------------------------------------------------------------------ replay

module.resimulating = false
module.forwarding = false -- ...with frames nobody has played here yet (module.forward)
local replayFixes = nil -- offset -> fn: a correction, applied when the replay reaches it
local replayApplied = {}
-- A drill's trace (see "a drill's trace", below), here for the replay to use:
-- points: "P:offset" / "G:offset" -> what was read there; last: the latest frame read;
-- start: { seq, offset, types = { uid -> type } }, every entity at the first frame of
-- the stretch the coming drill plays again (see "the stretch's entities")
local trace = { seq = nil, last = nil, points = {}, start = nil }
local traceCheckNow = nil -- while a drill's replay runs: { from, to, parted, events }
local traceSpentMs = 0    -- reading inside a replay: not what a replayed frame costs

--- A correction due at this offset, applied once, ahead of the checkpoints the replay
--- takes on its way (the tail, below), so they hold the corrected world.
--- @param at integer
local function applyFix(at)
    local fix = replayFixes ~= nil and replayFixes[at] or nil
    if fix ~= nil and not replayApplied[at] then
        replayApplied[at] = true
        local ok, err = pcall(fix)
        if not ok then
            report("a correction failed to apply at offset %d: %s", at, tostring(err))
        end
    end
end

--- @return integer, integer
local function position()
    if InputSync ~= nil and InputSync.position ~= nil then
        return InputSync.position()
    end
    return -1, -1
end

--- Keep a checkpoint again, as the world is now: the frame it is of, with a correction
--- for that frame in it (dev108).
---
--- A correction is made by going back to the checkpoint of the frame it is for,
--- putting the server's values in and playing forward. The checkpoints the replay
--- passes are kept again in its tail, corrected. The one it started from was not: it
--- stayed the world before the correction. Room MHFA's first corrections: one for
--- 11:3000 was made at 3009, the drill at 3119 went back to the checkpoint of 3000
--- and played the stretch again without the correction, came back to "another world",
--- and wrote a FAIL verdict over a replay that was right. A second correction for the
--- same frame would have undone the first the same way.
--- @param cp Checkpoint
--- @return boolean
local function keepAgain(cp)
    local lua, err = captureAll()
    local ok = lua ~= nil
    if ok then
        markIn("rollback:save")
        ok, err = pcall(cp.handle.save)
        markOut("rollback:save")
        if not ok then
            releaseAll(lua)
        end
    end
    if not ok then
        -- no corrected world to keep: better none of that frame than the one before
        -- the correction
        report("the checkpoint of offset %d could not be kept again with its correction: %s"
            .. " -- it is dropped", cp.offset, tostring(err))
        for _, ring in pairs(module.rings) do
            if ring.entries[cp.index] == cp then
                ring.entries[cp.index] = nil
            end
        end
        releaseAll(cp.lua)
        return false
    end
    releaseAll(cp.lua)
    cp.lua = lua
    stats.saves = stats.saves + 1
    return true
end

-- ------------------------------------------------------------------ a replayed frame
--
-- What the engine runs in a frame and not inside update_state(), which a replay runs
-- itself. The dev90 self-test measured, per update_state(): PRE_UPDATE 1.00,
-- POST_UPDATE 0.00, GAMEFRAME 0.01. Overlunky's update_state() is the engine's update
-- with its PRE_UPDATE and POST_UPDATE, then every script's update -- but:
--   * POST_UPDATE's ordered callbacks (ours, and a hosted mod's: determinism.lua) are
--     reached inside the POST_UPDATE pass the replay itself runs from, which is
--     batching, so they ran nothing;
--   * a script's update runs GAMEFRAME only when the engine's frame count has moved
--     on, and inside one rendered frame it moves once: the first replayed frame had a
--     GAMEFRAME, and no other did -- nor, after it, the frame the game was on.
-- A hosted mod's clock moves on at GAMEFRAME, so it read one frame for the whole
-- replay; and whatever the mod or we do there (layer-door travel, a mod's own use of
-- the game's random generator) was not done again. Now the engine's own firings of
-- those are let go, and the replay runs one pass of each per frame: a checkpoint is
-- kept in POST_UPDATE, so the frame it is of still has its GAMEFRAME to come, and then
-- every frame is update_state(), its POST_UPDATE, its GAMEFRAME.
--
-- Since dev99 the rest of a frame is in order too. Our own per-frame polls (the layer
-- doors' travel among them) were callbacks of their own, which the engine ran wherever
-- its hash map put them -- most likely ahead of the hosted mod's GAMEFRAME callbacks,
-- registered long after them -- and a replay ran after them: on the other side of
-- 2.5's frame hooks (until dev137 its ON.FRAME ones ran at GAMEFRAME too). Room OAJZ's drill 23, the
-- first with a layer-door travel inside its stretch, came back to another world. They
-- are heads of the pass now, the same place both times. And the hosted mods' timers
-- are ours (modHost, "hosted timers"): the global ones run before GAMEFRAME and the
-- level ones after it, as the engine runs them, frame by frame.

--- The ordered POST_UPDATE callbacks of a replayed frame (see above).
local function postPass()
    local det = rawget(_G, "Determinism")
    if det ~= nil and type(det.replayPass) == "function" then
        local ok, err = pcall(det.replayPass, "POST_UPDATE")
        if not ok then
            report("a replayed POST_UPDATE failed: %s", tostring(err))
        end
    end
end

--- One of the hosted mods' timer calls (modHost, "hosted timers"), by name.
--- @param name string
local function hostTimers(name, ...)
    local host = rawget(_G, "ModHost")
    local fn = host ~= nil and host[name] or nil
    if type(fn) == "function" then
        local ok, err = pcall(fn, ...)
        if not ok then
            report("the hosted mods' timers (%s) failed: %s", name, tostring(err))
        end
    end
end

--- ...and the rest of it, what the engine's script update runs after POST_UPDATE: the
--- hosted mods' global timers, ON.FRAME and GAMEFRAME -- one ordered pass, our own per-frame
--- polls in it as its heads (eventSync, inputSync) -- and then their level timers.
local function gameframePass()
    hostTimers("replayGlobalTimers")
    local det = rawget(_G, "Determinism")
    if det ~= nil and type(det.replayPass) == "function" then
        local ok, err = pcall(det.replayPass, "GAMEFRAME")
        if not ok then
            report("a replayed GAMEFRAME failed: %s", tostring(err))
        end
    end
    for _, m in ipairs({ EventSync or false, InputSync or false }) do
        -- ...where they are not in that pass: without Determinism, a callback of their own
        if m and type(m.gameframeTick) == "function" and m.gameframeOrdered ~= true then
            pcall(m.gameframeTick)
        end
    end
    hostTimers("replayLevelTimers")
    if det ~= nil and type(det.replayed) == "function" then
        det.replayed()
    end
end

--- What one replayed frame has cost, on average, so far: measured here, or else what
--- the verdict measured -- a verdict for these mods on this revision only. Room OAJZ's
--- player 1 held every drill to the 59.4 ms a revision-2 verdict had recorded (when a
--- one-frame drill's load was still counted in it), and refused every one of them.
--- @return number?
function module.msPerFrame()
    if stats.frames == 0 then
        if verdict ~= nil and verdict.mods == modSignature() and verdict.rollback == module.REVISION then
            return verdict.msPerFrame
        end
        return nil
    end
    return stats.replayMs / stats.frames
end

--- Go back to checkpoint `cp` and play forward until the lockstep offset is `target`
--- again: frames cp.offset .. target-1 are simulated a second time, with whatever
--- inputs the buffers hold for them now. `fixes` (offset -> fn) are corrections,
--- applied when the replay reaches their frame. Runs in the POST_UPDATE tail; each
--- update_state() fires PRE_UPDATE (the gate puts that frame's inputs in) and
--- POST_UPDATE again, nested.
--- `reached`, if given, is called once the game is back on `target`, before that
--- frame's GAMEFRAME: where the first play stood when the tail that asked for the
--- replay ran (a drill compares the world there). It returns true when it has put the
--- game back on the world that stood there the first time (a drill does, from a save
--- of its own): the rest of that frame is then the engine's to run, as it was.
--- @param cp Checkpoint
--- @param target integer
--- @param fixes table?
--- @param reached function?
--- @return boolean ok, string? why
function module.replay(cp, target, fixes, reached)
    if module.resimulating then
        return false, "a replay is already running"
    end
    if type(rawget(_G, "update_state")) ~= "function" then
        return false, "this build has no update_state"
    end
    local s0 = position()
    if cp.seq ~= s0 then
        return false, "the checkpoint is from another screen"
    end
    local frames = target - cp.offset
    if frames < 0 then
        return false, "the checkpoint is past the frame to reach"
    end
    if options ~= nil and frames > options.maxreplay then
        stats.refused = stats.refused + 1
        return false, string.format("%d frames is longer than a replay may be (%d)", frames,
            options.maxreplay)
    end
    local per = module.msPerFrame()
    if options ~= nil and per ~= nil and per * frames > options.budget then
        stats.refused = stats.refused + 1
        return false, string.format("%d frames at %.1f ms each is over the %d ms budget",
            frames, per, options.budget)
    end
    -- what cannot be played through again: a mod's own menu open now (its pause holds
    -- the simulation, and its answers are this game's own input, gone), a warp coming
    for _, p in ipairs(participants) do
        if p.part.replayVeto ~= nil then
            local okV, why = pcall(p.part.replayVeto)
            if okV and why ~= nil and why ~= false then
                stats.refused = stats.refused + 1
                return false, p.name .. ": " .. tostring(why)
            end
        end
    end
    local t0 = get_ms()
    crashNote("back to %d:%d (%s), to play forward to %d", cp.seq, cp.offset,
        tostring(cp.handle.name), target)
    markIn("rollback:load")
    local okLoad, errLoad = pcall(cp.handle.load)
    markOut("rollback:load")
    stats.loads = stats.loads + 1
    stats.loadMs = stats.loadMs + (get_ms() - t0)
    if not okLoad then
        stats.failed = stats.failed + 1
        crashNote("  the load failed: %s", tostring(errLoad))
        return false, "the load failed: " .. tostring(errLoad)
    end
    local okRestore, errRestore = restoreAll(cp.lua)
    if not okRestore then
        stats.failed = stats.failed + 1
        return false, "putting the mod's state back failed: " .. tostring(errRestore)
    end
    replayFixes, replayApplied = fixes, {}
    applyFix(cp.offset)
    if replayApplied[cp.offset] then
        -- a correction for the checkpoint's own frame: the checkpoint is of the
        -- corrected world from here on (keepAgain)
        keepAgain(cp)
    end
    module.resimulating = true
    hostTimers("beginReplayTimers")
    -- what a replayed frame costs is timed from here: the load is timed on its own, and
    -- a drill's comparison of the world (`reached`) is no part of a replay
    local t1 = get_ms()
    local reachedMs = 0
    traceSpentMs = 0
    if traceCheckNow ~= nil then
        traceCheckNow.from, traceCheckNow.to = cp.offset, target
    end
    markIn("rollback:replay")
    gameframePass() -- the checkpoint's frame's, still to come when it was kept
    local guard = frames * 4 + 30
    local steps, reason, ended = 0, nil, false
    local frameDue = false -- the last replayed frame's GAMEFRAME, not run yet
    while true do
        local s, f = position()
        if s ~= cp.seq then
            reason = "the screen changed during the replay"
            break
        end
        if f >= target then
            break
        end
        if steps >= guard then
            reason = string.format("the simulation stopped at offset %d of %d", f, target)
            break
        end
        local st = get_local_state()
        if st.loading ~= FADE.NONE or st.screen ~= SCREEN.LEVEL then
            -- The level ends inside the replay: with these inputs it ends HERE. Stop,
            -- and let the load go on -- unless a guess at someone's input stands behind
            -- it, which is not this world's to decide (the caller goes back further).
            local guessed = InputSync ~= nil and InputSync.guessing ~= nil and InputSync.guessing()
            if guessed then
                reason = "a screen load began on a guess during the replay"
            else
                ended = true
            end
            break
        end
        if frameDue then
            frameDue = false
            gameframePass()
        end
        hostTimers("replayFrameTimers")
        local okStep, errStep = pcall(update_state)
        steps = steps + 1
        if not okStep then
            reason = "update_state failed: " .. tostring(errStep)
            break
        end
        postPass()
        frameDue = true
    end
    local putBack = false -- the game is on the first play's world again (`reached`)
    if reason == nil and not ended and type(reached) == "function" then
        local r0 = get_ms()
        local okReached, back = pcall(reached)
        reachedMs = get_ms() - r0
        if not okReached then
            report("after a replay: %s", tostring(back))
        elseif back == true then
            putBack = true
            frameDue = false -- its rest is the engine's, after this tail, as the first time
        end
    end
    local ranLast = frameDue
    if frameDue then
        -- the frame the game was on: the engine's own GAMEFRAME for it went to the
        -- first replayed frame (see "a replayed frame")
        gameframePass()
    end
    hostTimers("endReplayTimers", not putBack, ranLast)
    markOut("rollback:replay")
    module.resimulating = false
    replayFixes = nil
    local ms = get_ms() - t0 - reachedMs
    stats.replays = stats.replays + 1
    stats.frames = stats.frames + math.max(0, steps)
    stats.replayMs = stats.replayMs + (get_ms() - t1 - reachedMs - traceSpentMs)
    crashNote("  %s after %d frames", reason ~= nil and ("stopped: " .. reason)
        or (ended and "the level ended" or "back on the frame"), steps)
    if reason ~= nil then
        stats.failed = stats.failed + 1
        return false, reason
    end
    if ended then
        local _, f = position()
        return true, string.format("%d of %d frames in %d ms, then the level ended there, as it"
            .. " does with these inputs", f - cp.offset, frames, ms)
    end
    return true, string.format("%d frames in %d ms", frames, ms)
end

--- Play on, inside this one rendered frame: up to `most` more frames of the level, for a
--- game that is behind the others with everyone's input for them here (InputSync.catchUp,
--- dev127). Nothing is loaded and nothing played again: these frames are as live as any
--- other, so what they send is sent. But they run nested, as a replay's do, and so each
--- gets its timers, POST_UPDATE and GAMEFRAME from here in the same way (see "a replayed
--- frame"). Takes no options and no flag.
--- @param most integer
--- @param budgetMs integer # no further frame once this much time is gone
--- @param more fun(): boolean # is there another frame to play?
--- @return integer # how many were played
function module.forward(most, budgetMs, more)
    if module.resimulating or type(rawget(_G, "update_state")) ~= "function" then
        return 0
    end
    --- Only in a level that runs: never into a load, nor while anything pauses it (a mod's
    --- own menu, a cutscene, the ankh).
    local function clear(s0)
        local st = get_local_state()
        return position() == s0 and st.screen == SCREEN.LEVEL and st.loading == FADE.NONE
            and st.pause == 0 and more() == true
    end
    local s0 = position()
    if most < 1 or not clear(s0) then
        return 0
    end
    local t0, steps = get_ms(), 0
    module.resimulating, module.forwarding = true, true
    hostTimers("beginReplayTimers")
    markIn("rollback:forward")
    local ok, err = pcall(function()
        local moved
        repeat
            local _, from = position()
            gameframePass() -- of the frame just played, which the engine has not run yet
            moved = false
            hostTimers("replayFrameTimers")
            local okStep, errStep = pcall(update_state)
            if not okStep then
                report("update_state failed on the way forward: %s", tostring(errStep))
                break
            end
            postPass()
            local s, now = position()
            moved = s ~= s0 or now ~= from
            if moved then
                steps = steps + 1
            end
        until not moved or steps >= most or get_ms() - t0 >= budgetMs or not clear(s0)
        gameframePass()
    end)
    hostTimers("endReplayTimers", true, true)
    markOut("rollback:forward")
    module.resimulating, module.forwarding = false, false
    if not ok then
        report("the way forward failed: %s", tostring(err))
    end
    return steps
end

-- ------------------------------------------------------------------ requests

-- Replays asked for since the last frame: a correction (kind "correct": `fixAt` is
-- the frame its values are for, `fix` puts them in) or a guess that was wrong (kind
-- "predict": `at` is the first frame simulated with it). `failed(why)` is told when
-- it cannot be done.
local pending = {}

--- @param req table
function module.request(req)
    pending[#pending + 1] = req
end

--- @return integer
function module.pendingCount()
    return #pending
end

-- The rings, made when a room's run needs them (see ensureRings).
module.rings = { correct = nil, predict = nil }
local lastKey = {} -- ring name -> "seq:offset" of the last checkpoint taken

--- One checkpoint less, because the game goes back to before it. Its frame is played
--- again, and so it is kept again there. (Until dev137 it was not, and a correction for
--- that frame had nothing to go back to.)
--- @param name string # of the ring
--- @param i integer # its place in there
local function drop(name, i)
    local entries = module.rings[name].entries
    local cp = entries[i]
    releaseAll(cp.lua)
    entries[i] = nil
    if lastKey[name] == cp.seq .. ":" .. cp.offset then
        lastKey[name] = nil
    end
end

--- Where in the ring a request has to start from.
--- @return Checkpoint?, string?
local function checkpointFor(req, seq, token)
    if req.kind == "correct" then
        local ring = module.rings.correct
        local cp = ring ~= nil and module.find(ring, seq, req.fixAt, token) or nil
        if cp == nil then
            return nil, string.format("no checkpoint was kept for offset %d", req.fixAt)
        end
        return cp
    end
    local best = nil
    for _, ring in pairs(module.rings) do
        local cp = module.latest(ring, seq, req.at, token)
        if cp ~= nil and (best == nil or cp.offset > best.offset) then
            best = cp
        end
    end
    if best == nil then
        return nil, string.format("no checkpoint at or before offset %d", req.at)
    end
    return best
end

-- A PASS only checks fidelity. SWTL took 139-160 ms just
-- for the Lua walk. Keep that measurement across launches, and stop
-- trying on this machine if a live save turns out to be expensive too.
local predictionOff = nil
local function stopPrediction(reason)
    if not predictionOff then
        predictionOff = reason
        report("on-demand prediction off: %s. Waiting for real inputs", reason)
    end
end

--- Is a checkpoint kept, on screen `seq`, at or before `offset`? (Prediction only
--- plays a frame on a guess when it can come back to before it.)
--- @param seq integer
--- @param offset integer
--- @param now integer? # the frame the gate is deciding on
--- @return boolean
function module.canGoBackTo(seq, offset, now)
    local token = EventSync ~= nil and EventSync.runToken or nil
    if options and options.every == 0 and options.predict > 0 then
        if vetoed() then return false end
        -- Never fall back to a two-second-old correction checkpoint here.
        -- A sliding burst may need to start at the previous save. Keep
        -- its replay short too, including the update that takes the reply.
        local ring = module.rings.predict
        local cp = ring and module.latest(ring, seq, offset, token)
        if not cp then return false end
        local frames = (now or offset) - cp.offset + 1
        local per = module.msPerFrame()
        return frames <= 2 * options.predict and frames + 1 <= options.maxreplay
            and (not per or (frames + 1) * per <= math.min(options.budget, module.PREDICT_REPLAY_MS))
    end
    for _, ring in pairs(module.rings) do
        if module.latest(ring, seq, offset, token) ~= nil then
            return true
        end
    end
    return false
end

--- Do what was asked: one replay, from the earliest checkpoint any request needs, to
--- the frame the game is on now (or, for a request with a `target`, only that far).
function module.runPending()
    if #pending == 0 or module.resimulating then
        return
    end
    local reqs = pending
    pending = {}
    local seq, now = position()
    local token = EventSync ~= nil and EventSync.runToken or nil
    -- how far forward: to now, or only back to the earliest `target` asked for
    local target = now
    for _, req in ipairs(reqs) do
        if math.type(req.target) == "integer" and req.target < target then
            target = req.target
        end
    end
    local from, fixes, taken, failedTo = nil, {}, {}, {}
    for _, req in ipairs(reqs) do
        if req.seq ~= nil and req.seq ~= seq then
            failedTo[#failedTo + 1] = { req, "it was for another screen" }
        elseif req.kind == "correct" and req.fixAt > target then
            -- the game goes back to before the frame it is for: that stretch is played
            -- again, and the next frame the server judges says again if need be
            if DesyncLog ~= nil and DesyncLog.event ~= nil then
                DesyncLog.event("rollback: a correction for offset %d is dropped: the game goes"
                    .. " back to %d first", req.fixAt, target)
            end
        else
            local cp, why = checkpointFor(req, seq, token)
            if cp == nil then
                failedTo[#failedTo + 1] = { req, why }
            else
                taken[#taken + 1] = req
                if from == nil or cp.offset < from.offset then
                    from = cp
                end
                if req.kind == "correct" then
                    fixes[req.fixAt] = req.fix
                end
            end
        end
    end
    if from ~= nil and from.offset > target then
        for _, req in ipairs(taken) do
            failedTo[#failedTo + 1] = { req, "no checkpoint at or before the frame to go back to" }
        end
        from, taken = nil, {}
    end
    if from ~= nil then
        -- a request's `reached` (a drill's comparison) only when it is the one replayed:
        -- with a correction or another's guess in the same replay, the world is meant
        -- to come out otherwise
        local reached = (#taken == 1 and type(taken[1].reached) == "function") and taken[1].reached
            or nil
        local loneDrill = #taken == 1 and taken[1].kind == "drill"
        if not loneDrill then
            traceCheckNow = nil -- a drill's trace reads only a replay that is that drill's
        end
        -- A later on-demand save still contains the wrong guess. Unlike
        -- periodic checkpoints it won't be rebuilt inside the replay.
        local ring = module.rings.predict
        if not loneDrill and ring and options and options.every == 0 then
            for i, cp in pairs(ring.entries) do
                if cp.offset > from.offset or (cp ~= from and cp.offset == from.offset) then
                    drop("predict", i)
                    ring.next = i
                end
            end
        end
        local started = get_ms()
        local ok, why = module.replay(from, target, fixes, reached)
        -- Finish a correction already owed. A slow restore is grounds to
        -- stop making new guesses, never to strand the game mid-replay.
        if ring and options and options.every == 0 and taken[1].kind == "predict" then
            local elapsed = get_ms() - started
            if elapsed > module.PREDICT_REPLAY_MS then
                stopPrediction(string.format("replay took %.1f ms", elapsed))
            end
        end
        if not loneDrill then
            trace.points = {} -- the frames it played again are not the ones read
            trace.start = nil
        end
        -- ...and every request taken into it, once it is over, whichever way it went: a
        -- drill that did not come back to its frame goes back to the world it left
        for _, req in ipairs(taken) do
            if type(req.after) == "function" then
                local okAfter, errAfter = pcall(req.after, ok, why, #taken == 1)
                if not okAfter then
                    report("after a replay: %s", tostring(errAfter))
                end
            end
        end
        if ok and target < now then
            -- back to an earlier frame than the game was on: the frames after it belong
            -- to a stretch that will be played again
            if InputSync ~= nil and InputSync.forgetGuessesFrom ~= nil then
                InputSync.forgetGuessesFrom(target)
            end
            for name, ring in pairs(module.rings) do
                for i, cp in pairs(ring.entries) do
                    if cp.seq == seq and cp.offset > target then
                        drop(name, i)
                    end
                end
            end
        end
        if DesyncLog ~= nil and DesyncLog.event ~= nil then
            DesyncLog.event("rollback: replayed offsets %d..%d for %d request(s): %s%s",
                from.offset, target, #taken, ok and "ok, " or "FAILED, ", tostring(why))
        end
        if not ok and why == "a screen load began on a guess during the replay" then
            -- The replay ran into the end of the level on frames still standing on a
            -- guess: back to before the first guess, as rewindLoadOnGuess does -- and
            -- NOW, inside this same tail: the next update's gate would see the fade,
            -- let go of the screen and start a new sequence on the same level.
            module.rewindLoadOnGuess(true)
            module.runPending()
        elseif not ok then
            for _, req in ipairs(taken) do
                failedTo[#failedTo + 1] = { req, why }
            end
        end
    end
    for _, entry in ipairs(failedTo) do
        local req, why = entry[1], entry[2]
        if type(req.failed) == "function" then
            pcall(req.failed, tostring(why))
        end
    end
end

-- ------------------------------------------------------------------ in a room

--- Is this a player's game in a room's run (never the simulation server: it is the
--- reference, and is never corrected or guessing)?
--- @return boolean
local function playerInRun()
    if Network == nil or not Network.isInRun() then
        return false
    end
    if Network.isServer ~= nil and Network.isServer() then
        return false
    end
    return InputSync ~= nil and InputSync.hasStarted ~= nil and InputSync.hasStarted()
end

--- Phase 2: take the simulation server's corrections here?
--- @return boolean, string
function module.correctionEnabled()
    if options == nil then
        return false, "mo_rollback.on is not there"
    end
    if options.correct ~= 1 then
        return false, "correct=0"
    end
    if not playerInRun() then
        return false, "not a player in a run"
    end
    return module.verdictOk()
end

--- Drills here (drill=N): a player in a room's run. They need no verdict -- they are the
--- test, in the room itself, and earn one (see drillsEarnVerdict) -- but not against a
--- verdict that says these mods on this revision fail: that answer is in.
--- @return boolean
function module.drillsWanted()
    if options == nil or options.drill <= 0 or module.drillsStopped or not playerInRun() then
        return false
    end
    local failedHere = verdict ~= nil and not verdict.pass and verdict.mods == modSignature()
        and verdict.rollback == module.REVISION
    return not failedHere
end

--- Phase 3: how many frames a missing peer input may be guessed ahead here (0: none).
--- @return integer
function module.predictionFrames()
    if options == nil or options.predict <= 0 or not playerInRun() then
        return 0
    end
    if not module.verdictOk() then
        return 0
    end
    if predictionOff then
        return 0
    end
    if module.rings.predict == nil or #module.rings.predict.handles == 0 then
        return 0 -- no save states to go back to
    end
    return options.predict
end

local lastSeq, lastToken = nil, nil
local announcedFor = false -- the run (its token) the rollback state was last said for

--- The rings for a room's run, made the first time one needs them: the correction
--- ring on the preallocated slots (a checkpoint every CHECK_EVERY frames, the frames
--- the server judges). On-demand prediction uses spare slots. Only periodic
--- prediction allocates extra save states.
local function ensureRings()
    if module.rings.correct == nil and (options.correct == 1 or options.drill > 0) then
        -- With drills, the last slot holds the world a drill comes back to (see "a drill
        -- changes nothing"), and the checkpoints keep the other three: 360 frames back,
        -- where a correction is for a frame the server judged a moment ago.
        local reserve = options.drill > 0 or (options.predict > 0 and options.every == 0)
        local slots = reserve and 3 or 4
        local handles = {}
        for slot = 1, slots do
            local h = module.slotHandle(slot)
            if h ~= nil then
                handles[#handles + 1] = h
            end
        end
        module.rings.correct = module.newRing("correct", handles)
        if options.drill > 0 then
            module.homeHandle = module.slotHandle(4)
        end
    end
    if module.rings.predict == nil and options.predict > 0 and module.verdictOk() then
        if options.every == 0 then
            -- Use only preallocated slots. Without corrections slot 3 is
            -- free too, so a sliding burst can keep its original anchor.
            local handles = { module.slotHandle(4) }
            if options.correct ~= 1 then
                handles[2] = module.slotHandle(3)
            end
            local per = module.msPerFrame()
            local peak = math.max(stats.checkpointMaxMs, passedHere() and verdict.checkpointMaxMs or 0)
            if options.drill > 0 then
                stopPrediction("finish qualifying and remove drill before predicting")
            elseif not handles[1] or type(rawget(_G, "update_state")) ~= "function" then
                stopPrediction("save or replay support is unavailable")
            elseif per and per * (options.predict + 1) > math.min(options.budget, module.PREDICT_REPLAY_MS) then
                stopPrediction(string.format("replay estimate %.2f ms/frame", per))
            elseif peak >= module.PREDICT_SAVE_MS then
                stopPrediction(string.format("checkpoint peak %.1f ms exceeds the %d ms allowance",
                    peak, module.PREDICT_SAVE_MS))
            end
            module.rings.predict = module.newRing("predict", handles)
            return
        end
        -- (only then: each one is 32 MiB.) Enough to reach back from the newest frame
        -- to a checkpoint at or before the first guess: `predict` frames, and up to
        -- `every` before that.
        local handles = {}
        local want = math.ceil(options.predict / options.every) + 2
        for _ = 1, want do
            local h = module.newHandle()
            if h == nil then
                break
            end
            handles[#handles + 1] = h
        end
        module.rings.predict = module.newRing("predict", handles)
        if #handles < want then
            report("prediction is off: this build has no SaveState:new() for its checkpoints")
        end
    end
end

--- Say, once a run, whether rollback is in use in it, and if not, why: in the report,
--- and on screen. A room whose self-test was never run here looks like any other, and
--- two sessions went by that way with corrections and drills asked for and off.
--- @param token any # the run's token (EventSync.runToken)
local function announce(token)
    if announcedFor == token then
        return
    end
    announcedFor = token
    -- Reports append across rooms and restarts. BSKU's first attempt and the
    -- restart both began at 1:0, after another session's failed drill 16.
    report("room %s, slot %s, run %s, revision %d (%s)", tostring(Network.room),
        tostring(Network.slot), tostring(token), module.REVISION, buildVersion())
    local ok, why = module.verdictOk()
    local predicting = ok and module.predictionFrames() > 0
    local drilling = module.drillsWanted()
    report("in a room: corrections %s, prediction %s%s (%s%s)",
        (options.correct == 1 and ok) and "ON" or "off",
        predicting and string.format("ON, up to %d frames", options.predict) or "off",
        drilling and string.format(", a drill every %d s", options.drill) or "", why,
        (drilling and not ok) and string.format("; %d identical drills will do instead",
            module.DRILL_PROOF) or "")
    local show = rawget(_G, "toast")
    if type(show) ~= "function" or (options.correct ~= 1 and options.predict <= 0 and options.drill <= 0) then
        return
    end
    if not ok then
        if drilling then
            pcall(show, string.format("Rollback drills on, every %d s: corrections start after %d"
                .. " identical ones", options.drill, module.DRILL_PROOF))
        else
            pcall(show, "Rollback off: " .. tostring(why))
        end
        return
    end
    if predictionOff and options.correct ~= 1 and not drilling then
        pcall(show, "Prediction off: " .. predictionOff)
        return
    end
    local parts = {}
    if options.correct == 1 then
        parts[#parts + 1] = "corrections"
    end
    if predicting then
        parts[#parts + 1] = string.format("prediction up to %d frames", options.predict)
    end
    if drilling then
        parts[#parts + 1] = string.format("a drill every %d s", options.drill)
    end
    pcall(show, "Rollback on: " .. (#parts > 0 and table.concat(parts, ", ") or "nothing asked for"))
end

local nextDrill = nil -- { seq, at }: the frame of this screen the next drill is due on

--- Is `offset` in a stretch the next drill may play again: one that ends on a frame it
--- may fire on (the frame before a checkpoint, at or after the one it is due)?
--- @param seq integer
--- @param offset integer
--- @return boolean
local function inDrillStretch(seq, offset)
    if nextDrill == nil or nextDrill.seq ~= seq then
        return false
    end
    local every = InputSync.CHECK_EVERY or 120
    local ends = offset + ((every - 1 - offset % every) % every)
    return nextDrill.at <= ends
end

-- A steadily late peer can confirm one guess each update. Keep the
-- checkpoint covering the oldest outstanding guess, and after one window
-- keep a second for the next stretch. Never overwrite the one we still need.
local function needPredictionSave(seq, offset, token)
    local window = module.predictionFrames()
    if window == 0 then return false end
    if options.every > 0 then return offset % options.every == 0 end
    if module.resimulating or not InputSync.predictionNeeded() or vetoed() then return false end
    local ring = module.rings.predict
    local latest = module.latest(ring, seq, offset, token)
    if latest and offset - latest.offset < window then return false end
    local first = InputSync.firstGuessedFrame()
    if first then
        local anchor = module.latest(ring, seq, first, token)
        if not anchor or first == anchor.offset or anchor.index == ring.next then
            return false
        end
    end
    return true
end

--- The frames a room's run keeps as checkpoints.
local function takeCheckpoints()
    if not playerInRun() or InputSync.heldFrame() then
        return
    end
    local st = get_local_state()
    if st.screen ~= SCREEN.LEVEL or st.loading ~= FADE.NONE then
        return
    end
    ensureRings()
    local seq, offset = position()
    local token = EventSync ~= nil and EventSync.runToken or nil
    local run = Network.inputEpoch or token
    announce(run)
    if seq ~= lastSeq or run ~= lastToken then
        lastSeq, lastToken = seq, run
        for _, ring in pairs(module.rings) do
            module.forget(ring)
        end
        lastKey = {}
    end
    local key = seq .. ":" .. offset
    local every = InputSync.CHECK_EVERY or 120
    local wants = {
        -- SWTL: 139-160 ms just to capture hosted state near drill 35.
        -- Until a correction can actually use them, skip the four intervening
        -- saves between ten-second drills. Keep every judged frame once live.
        correct = offset > 0 and offset % every == 0 and (module.correctionEnabled()
            or (module.drillsWanted() and inDrillStretch(seq, offset))),
        predict = needPredictionSave(seq, offset, token),
    }
    for name, want in pairs(wants) do
        local ring = module.rings[name]
        if want and ring ~= nil and (module.resimulating or lastKey[name] ~= key) then
            lastKey[name] = key
            local demand = name == "predict" and options.every == 0
            local deadline = demand and get_ms() + module.PREDICT_SAVE_MS or nil
            local cp, why = module.checkpoint(ring, seq, offset, token, deadline)
            if demand then
                if cp == nil then
                    stopPrediction(why)
                else
                    stats.predictionSaves = stats.predictionSaves + 1
                    if get_ms() >= deadline then
                        stopPrediction("engine save took the checkpoint over budget")
                    end
                end
            end
            if cp == nil and DesyncLog ~= nil and DesyncLog.event ~= nil then
                DesyncLog.event("rollback: no %s checkpoint at %s: %s", name, key, tostring(why))
            end
        end
    end
end

-- ------------------------------------------------------------------ the self-test
--
-- Solo, never in a room: loading a state there would put this machine on another
-- timeline than everyone else's. On each of the first `test` levels: after `after`
-- frames, a checkpoint; `frames` frames of ordinary play, recording the pad; a
-- capture of the world; then, inside one POST_UPDATE, the load and update_state()
-- for as many frames, with the recorded pad put back each frame; a second capture.
-- The two captures should be the same world. While a trip runs, the hosted mods run
-- as they would in a room (roomlike=1: the determinism shim on), because a room is
-- where the answer is used.

-- The random streams' probe. While a trip records, the game's ten random streams
-- (PRNG_CLASS) are read at fixed points of every frame -- our gate's PRE_UPDATE, our
-- POST_UPDATE tail, after every GAMEFRAME callback, our GUIFRAME and FRAME -- and
-- before and after every one of a hosted mod's callbacks (callbacks.lua). A stream
-- that moved between two readings was drawn from in between: the report lists each
-- such stretch, the streams and on how many frames. A replay redoes the update and its
-- POST_UPDATE and GAMEFRAME; a draw anywhere else (drawing the screen, reading input)
-- is one a replay leaves out, and one two machines in a room need not agree on.
local probe = nil -- { last = readings, lastAt = where, seen = { stretch -> { stream -> n } }, keys }
local PROBE_STRETCHES = 200

--- @return string[]
local function readStreams()
    local out = {}
    pcall(function()
        for class = 0, 9 do
            local a, b = prng:get_pair(class)
            out[class + 1] = tostring(a) .. ":" .. tostring(b)
        end
    end)
    return out
end

--- Is the probe reading now? (callbacks.lua asks, around each of a mod's callbacks.)
--- @return boolean
function module.probing()
    return probe ~= nil
end

--- A reading, at `at`: any stream that moved since the last one, by the stretch.
--- @param at string
function module.probeAt(at)
    if probe == nil then
        return
    end
    local now = readStreams()
    local last = probe.last
    for i = 1, #now do
        if last[i] ~= nil and now[i] ~= last[i] then
            local key = probe.lastAt .. "  ->  " .. at
            local e = probe.seen[key]
            if e == nil and probe.keys < PROBE_STRETCHES then
                probe.keys = probe.keys + 1
                e = {}
                probe.seen[key] = e
            end
            if e ~= nil then
                e[i - 1] = (e[i - 1] or 0) + 1
            end
        end
    end
    probe.last, probe.lastAt = now, at
end

--- The game's names for its random streams: class -> every name it has, sorted
--- ("AI/EXTRA_SPAWNS"). Two names share a class, and which one a table lookup gave
--- went by the order the table happened to list them: room XWKS's two players named
--- the same stream 5 differently.
--- @return table<integer, string>
local function streamNames()
    local lists = {}
    local classes = rawget(_G, "PRNG_CLASS")
    if type(classes) == "table" then
        for name, value in pairs(classes) do
            if type(value) == "number" then
                local list = lists[value] or {}
                list[#list + 1] = tostring(name)
                lists[value] = list
            end
        end
    end
    local out = {}
    for value, list in pairs(lists) do
        table.sort(list)
        out[value] = table.concat(list, "/")
    end
    return out
end

--- What the probe saw, for the report: one line a stretch, the streams by name.
--- @return string[]
local function probeLines()
    if probe == nil then
        return {}
    end
    local byValue = streamNames()
    local keys = {}
    for key in pairs(probe.seen) do
        keys[#keys + 1] = key
    end
    table.sort(keys)
    local out = {}
    for _, key in ipairs(keys) do
        local parts = {}
        for class = 0, 9 do
            local n = probe.seen[key][class]
            if n ~= nil then
                parts[#parts + 1] = string.format("%s x%d", tostring(byValue[class] or class), n)
            end
        end
        out[#out + 1] = key .. ": " .. table.concat(parts, ", ")
    end
    if probe.keys >= PROBE_STRETCHES then
        out[#out + 1] = string.format("(only the first %d stretches are listed)", PROBE_STRETCHES)
    end
    return out
end

module.roomLike = false
local trip = { phase = "idle", runs = 0, passed = 0, results = {} }
local counts = { pre = 0, post = 0, game = 0 }

--- @param st table
--- @return string
local function levelKey(st)
    return string.format("%s-%s-%s/%s", tostring(st.world), tostring(st.level),
        tostring(st.theme), tostring(st.level_count))
end

--- @return boolean
local function soloLevel(st)
    if Network ~= nil and Network.isActive ~= nil and Network.isActive() then
        return false -- never inside a room: see above
    end
    return st.screen == SCREEN.LEVEL and st.loading == FADE.NONE
end

--- @return table
local function captureWorld()
    local snap = nil
    if SnapshotProbe ~= nil and SnapshotProbe.capture ~= nil then
        local ok, s = pcall(SnapshotProbe.capture)
        snap = ok and s or nil
    end
    local digest = nil
    if ModHost ~= nil and ModHost.runStateDigest ~= nil then
        pcall(function() digest = ModHost.runStateDigest() end)
    end
    local st = get_local_state()
    return { snap = snap, run = digest, time = st.time_level }
end

--- Which of the game's random streams (PRNG_CLASS) two captures differ in, by name.
--- @param a table[] # SnapshotProbe's prng: { a, b } per class, from class 0
--- @param b table[]
--- @return string
local function prngStreams(a, b)
    local byValue = streamNames()
    local names = {}
    for i = 1, math.max(#(a or {}), #(b or {})) do
        local pa, pb = (a or {})[i] or {}, (b or {})[i] or {}
        if pa[1] ~= pb[1] or pa[2] ~= pb[2] then
            names[#names + 1] = string.format("%s (%d)", tostring(byValue[i - 1] or "?"), i - 1)
        end
    end
    return #names > 0 and table.concat(names, ", ") or "?"
end

-- The game's random streams a replay is not held to. FX (Overlunky's PRNG_CLASS 9):
-- the dev92 and dev93 probes found it drawn after every one of the frame's callbacks,
-- by the engine's own per-loop code, outside the update a replay redoes (on 14 frames
-- of 120 on one trip, 8 on another). What is drawn there follows
-- each machine's own game loop, so in a room it differs between machines in plain
-- lockstep too; and the replayed world, every entity and the level, came out the same
-- while FX was out of step, so nothing simulated read from it. Its difference is said,
-- not counted. Every other stream still is.
local UNCOMPARED_STREAMS = { [9] = "FX" }

--- Do two captures' streams differ only in streams a replay is not held to?
--- @param a table[] # SnapshotProbe's prng: { a, b } per class, from class 0
--- @param b table[]
--- @return boolean
local function onlyUncomparedDiffer(a, b)
    for i = 1, math.max(#(a or {}), #(b or {})) do
        local pa, pb = (a or {})[i] or {}, (b or {})[i] or {}
        if (pa[1] ~= pb[1] or pa[2] ~= pb[2]) and UNCOMPARED_STREAMS[i - 1] == nil then
            return false
        end
    end
    return true
end

--- @return string[] differences # empty when nothing that counts differs
--- @return string[] notes # what differs and does not count
local function compareWorlds(a, b)
    local out, notes = {}, {}
    if a.time ~= b.time then
        out[#out + 1] = string.format("the level clock: %s, then %s", tostring(a.time), tostring(b.time))
    end
    if a.snap ~= nil and b.snap ~= nil and SnapshotProbe.diff ~= nil then
        local d = SnapshotProbe.diff(a.snap, b.snap)
        if d.prng and onlyUncomparedDiffer(a.snap.prng, b.snap.prng) then
            d.prng = false
            notes[#notes + 1] = "the random generator's " .. prngStreams(a.snap.prng, b.snap.prng)
                .. " stream differs: drawn outside the simulation, so not compared (PHASE2_3.md)"
        end
        if not SnapshotProbe.identical(d) then
            -- SWTL: the two clients failed the same drill on stream 8 alone.
            -- Keep the failure. A future draw can affect gameplay even when
            -- all entities match now. Put the stream in the verdict itself.
            local onlyStreams = false
            if d.prng and not d.run and a.run == b.run and a.time == b.time then
                d.prng = false
                onlyStreams = SnapshotProbe.identical(d)
                d.prng = true
            end
            out[#out + 1] = onlyStreams
                and ("random streams only: " .. prngStreams(a.snap.prng, b.snap.prng))
                or ("the world: " .. SnapshotProbe.describe(d))
            if d.prng then
                out[#out + 1] = "  the random generator's streams that differ: "
                    .. prngStreams(a.snap.prng, b.snap.prng)
            end
            -- which ones are missing and extra, by type (dev100): REGR's drill said only
            -- "10 missing, 38 extra"
            if ((d.missing or 0) > 0 or (d.extra or 0) > 0)
                and type(SnapshotProbe.typeCounts) == "function" then
                out[#out + 1] = string.format("  missing: %s; extra: %s",
                    SnapshotProbe.typeCounts(d.missingTypes), SnapshotProbe.typeCounts(d.extraTypes))
            end
            -- one line per entity that differs (dev101), where the probe gives them
            local lines, most = d.examples or {}, 4
            if type(d.entityLines) == "table" and #d.entityLines > 0 then
                lines, most = d.entityLines, 6
            end
            for i, line in ipairs(lines) do
                if i > most then
                    break
                end
                out[#out + 1] = "  " .. line
            end
        end
    end
    if a.run ~= b.run then
        out[#out + 1] = string.format("the hosted mods' run state: %s, then %s",
            tostring(a.run), tostring(b.run))
    end
    return out, notes
end

local function endTrip(phaseWas, why)
    probe = nil
    if trip.phase ~= "idle" and why ~= nil then
        if phaseWas == "record" then
            -- cut short before it was replayed: says nothing either way, so it is not
            -- counted, and the next level tries again
            report("trip %d stopped during %s: %s (not counted: the next level tries again)",
                trip.runs, phaseWas, why)
            trip.runs = trip.runs - 1
        else
            report("trip %d stopped during %s: %s", trip.runs, phaseWas, why)
        end
    end
    trip.phase = "idle"
    module.roomLike = false
end

--- PRE_UPDATE, first of all (inputSync's gate calls it before anything): the pad is
--- stashed while a trip records, and put back each frame while it replays.
function module.preUpdate()
    if options == nil then
        return
    end
    if probe ~= nil then
        module.probeAt("PRE_UPDATE (our gate, first of the update)")
    end
    if trip.phase == "replay" then
        counts.pre = counts.pre + 1
    end
    if trip.phase ~= "record" and trip.phase ~= "replay" then
        return
    end
    local slot = get_local_state().player_inputs.player_slots[1]
    if trip.phase == "record" then
        trip.stash = { slot.buttons_gameplay or 0, slot.buttons or 0 }
    else
        local input = trip.inputs[trip.replayed + 1]
        if input ~= nil then
            slot.buttons_gameplay = input[1]
            slot.buttons = input[2]
        end
    end
end

--- @return boolean # the level's clock moved since the last call
local function ticked(st)
    local now = st.time_level
    local moved = trip.lastTime ~= nil and now ~= trip.lastTime
    trip.lastTime = now
    return moved
end

local function finishTests()
    local lines = {}
    local pass = trip.passed == trip.runs and trip.runs > 0
    if not pass then
        lines[1] = string.format("%d of %d trips replayed to a different world",
            trip.runs - trip.passed, trip.runs)
    end
    lines[#lines + 1] = string.format("trips=%d frames=%d roomlike=%d", trip.runs, options.frames,
        options.roomlike)
    lines[#lines + 1] = string.format("save ms=%.1f load ms=%.1f replay ms/frame=%s",
        stats.saves > 0 and stats.saveMs / stats.saves or 0,
        stats.loads > 0 and stats.loadMs / stats.loads or 0,
        module.msPerFrame() ~= nil and string.format("%.2f", module.msPerFrame()) or "?")
    lines[#lines + 1] = string.format("callbacks per update_state: PRE_UPDATE %.2f, POST_UPDATE"
        .. " %.2f, GAMEFRAME %.2f (the engine's own: %.2f)", trip.perPre or 0, trip.perPost or 0,
        trip.perPass or 0, trip.perGame or 0)
    for _, r in ipairs(trip.results) do
        lines[#lines + 1] = r
    end
    lines[#lines + 1] = string.format("checkpoint max ms=%.1f", stats.checkpointMaxMs)
    writeVerdict(pass, lines)
    report("VERDICT: %s", pass and "PASS -- rollback can be used in a room with these mods"
        or ("FAIL -- " .. lines[1]))
end

--- The trip's replay, inside this POST_UPDATE: load, then update_state() until as
--- many frames have been simulated again as were recorded.
local function replayTrip(st)
    module.probeAt("POST_UPDATE (our tail: the last frame recorded)")
    local streams = probeLines()
    probe = nil -- the replay's own readings are not the first play's
    local played = captureWorld()
    report("trip %d: recorded %d frames; about to load", trip.runs, #trip.inputs)
    crashNote("self-test trip %d: loading its checkpoint (%s)", trip.runs, tostring(trip.handle.name))
    local t0 = get_ms()
    markIn("rollback:selftest load")
    local ok, err = pcall(trip.handle.load)
    markOut("rollback:selftest load")
    stats.loads = stats.loads + 1
    stats.loadMs = stats.loadMs + (get_ms() - t0)
    if not ok then
        report("  the load FAILED: %s", tostring(err))
        trip.results[#trip.results + 1] = string.format("trip %d: the load failed", trip.runs)
        endTrip("replay", nil)
        return
    end
    local okR, errR = restoreAll(trip.lua)
    if not okR then
        report("  putting the mod's state back failed: %s", tostring(errR))
    end
    local loaded = captureWorld()
    local restoreDiff = compareWorlds(trip.saved, loaded)
    trip.replayed = 0
    trip.phase = "replay"
    trip.lastTime = get_local_state().time_level
    counts.pre, counts.post, counts.game, counts.passes = 0, 0, 0, 0
    module.resimulating = true
    hostTimers("beginReplayTimers")
    local steps, guard = 0, #trip.inputs * 4 + 30
    local t1 = get_ms()
    local why = nil
    gameframePass() -- the checkpoint's frame's, as in the first play (see "a replayed frame")
    local frameDue = false
    while trip.replayed < #trip.inputs do
        if steps >= guard then
            why = "the level stopped simulating"
            break
        end
        local now = get_local_state()
        if now.loading ~= FADE.NONE or now.screen ~= SCREEN.LEVEL then
            why = "a screen load began"
            break
        end
        if frameDue then
            frameDue = false
            counts.passes = counts.passes + 1
            gameframePass()
        end
        hostTimers("replayFrameTimers")
        local okStep, errStep = pcall(update_state)
        steps = steps + 1
        if not okStep then
            why = "update_state failed: " .. tostring(errStep)
            break
        end
        if ticked(get_local_state()) then
            trip.replayed = trip.replayed + 1
        end
        postPass()
        frameDue = true
    end
    local ms = get_ms() - t1
    stats.replays = stats.replays + 1
    stats.frames = stats.frames + steps
    stats.replayMs = stats.replayMs + ms
    trip.perPre = steps > 0 and counts.pre / steps or 0
    trip.perPost = steps > 0 and counts.post / steps or 0
    trip.perGame = steps > 0 and counts.game / steps or 0
    -- the last frame's GAMEFRAME is still to come: the first play's was too, when its
    -- world was captured
    trip.perPass = steps > 0 and (counts.passes + (frameDue and 1 or 0)) / steps or 0
    local replayed = captureWorld()
    if frameDue then
        gameframePass()
    end
    hostTimers("endReplayTimers", true, frameDue)
    module.resimulating = false
    local diff, notes = compareWorlds(played, replayed)
    report("trip %d on %s, %d frames:", trip.runs, trip.level, #trip.inputs)
    report("  the load puts back what was saved: %s", #restoreDiff == 0 and "IDENTICAL"
        or ("DIFFERENT (" .. restoreDiff[1] .. ")"))
    if why ~= nil then
        report("  the replay STOPPED after %d of %d frames: %s", trip.replayed, #trip.inputs, why)
        diff[#diff + 1] = "the replay stopped: " .. why
    end
    report("  the replay reaches the world the first play did: %s", #diff == 0 and "IDENTICAL"
        or "DIFFERENT")
    for _, line in ipairs(diff) do
        report("    %s", line)
    end
    for _, line in ipairs(notes) do
        report("    (%s)", line)
    end
    report("  the random streams while it recorded, %d frames: drawn from between", #trip.inputs)
    if #streams == 0 then
        report("    (none moved, or this build cannot read them)")
    end
    for _, line in ipairs(streams) do
        report("    %s", line)
    end
    report("  %d update_state() calls in %d ms (%.2f ms a frame); per call: PRE_UPDATE %.2f,"
        .. " POST_UPDATE %.2f, GAMEFRAME %.2f (the engine's own: %.2f)", steps, ms,
        steps > 0 and ms / steps or 0, trip.perPre, trip.perPost, trip.perPass, trip.perGame)
    if #diff == 0 then
        trip.passed = trip.passed + 1
        trip.results[#trip.results + 1] = string.format("trip %d on %s: IDENTICAL", trip.runs, trip.level)
    else
        trip.results[#trip.results + 1] = string.format("trip %d on %s: %s", trip.runs, trip.level, diff[1])
    end
    endTrip("replay", nil)
    if trip.runs >= options.test then
        finishTests()
    end
end

--- POST_UPDATE tail, solo: the self-test's state machine.
local function selfTestTick()
    if options == nil or options.test <= 0 or trip.runs >= options.test and trip.phase == "idle" then
        return
    end
    if trip.runs == 0 and trip.phase == "idle" and passedHere() then
        -- once is enough: a solo game need not hitch, nor its verdict be written again
        if not trip.skipped and soloLevel(get_local_state()) then
            trip.skipped = true
            report("the self-test has passed with these mods on this rollback revision: not run"
                .. " again (delete mo_rollback_verdict.txt to run it again)")
        end
        return
    end
    if SnapshotProbe ~= nil and SnapshotProbe.enabled ~= nil and SnapshotProbe.enabled() then
        if not trip.yielded then
            trip.yielded = true
            report("the self-test is not run while mo_snapshot.on is there: both use the save slots")
        end
        return
    end
    local st = get_local_state()
    if not soloLevel(st) then
        if trip.phase ~= "idle" then
            endTrip(trip.phase, "left the level")
        end
        trip.levelKey = nil
        return
    end
    local key = levelKey(st)
    if trip.phase ~= "idle" and key ~= trip.level then
        endTrip(trip.phase, "the level changed")
    end
    local moved = ticked(st)
    if trip.phase == "idle" then
        if trip.levelKey ~= key and trip.runs < options.test then
            trip.levelKey = key -- one trip per level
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
        -- one save state for every trip (32 MiB each, freed only when collected)
        trip.handle = trip.handle or module.newHandle() or module.slotHandle(1)
        local handle = trip.handle
        if handle == nil or type(rawget(_G, "update_state")) ~= "function" then
            report("this build has no save state or no update_state(): rollback cannot work here")
            writeVerdict(false, { "no save state or no update_state() in this build" })
            options.test = 0
            endTrip("settle", nil)
            return
        end
        trip.runs = trip.runs + 1
        module.roomLike = options.roomlike == 1
        report("trip %d on %s: keeping a checkpoint (%s)", trip.runs, key, handle.name)
        local started = get_ms()
        local lua = captureAll()
        local t0 = get_ms()
        local ok, err = pcall(handle.save)
        stats.saves = stats.saves + 1
        stats.saveMs = stats.saveMs + (get_ms() - t0)
        if not ok then
            report("  the save FAILED: %s", tostring(err))
            trip.results[#trip.results + 1] = string.format("trip %d: the save failed", trip.runs)
            endTrip("settle", nil)
            return
        end
        stats.checkpointMaxMs = math.max(stats.checkpointMaxMs, get_ms() - started)
        trip.lua = lua or {}
        trip.saved = captureWorld()
        trip.inputs = {}
        trip.phase = "record"
        probe = { last = readStreams(), lastAt = "POST_UPDATE (our tail: the checkpoint)",
            seen = {}, keys = 0 }
    elseif trip.phase == "record" then
        trip.inputs[#trip.inputs + 1] = trip.stash or { 0, 0 }
        if #trip.inputs >= options.frames then
            replayTrip(st)
        end
    end
end

--- Phase 3: a screen load (the exit door, a party wipe) that began on a frame played
--- on a guess cannot be replayed -- a replay never crosses a screen -- and the guess
--- may be the very thing that ended the level. Go back to before the first guess (the
--- load restores the level's own state, the fade included) and finish this screen in
--- plain lockstep, waiting for the real inputs.
--- @param always boolean? # whether or not a load is in flight now (a replay's was)
function module.rewindLoadOnGuess(always)
    if InputSync == nil or InputSync.guessing == nil or not InputSync.guessing() then
        return
    end
    if not always and get_local_state().loading == FADE.NONE then
        return
    end
    local first = InputSync.firstGuessedFrame()
    InputSync.stopGuessing()
    if first == nil then
        return
    end
    for _, req in ipairs(pending) do
        if req.target == first then
            return -- already on its way
        end
    end
    module.request({
        kind = "predict", at = first, target = first,
        failed = function(why)
            report("a screen load began on a guessed input and could not be undone (%s)", why)
            if EventSync ~= nil and EventSync.requestFloorRegen ~= nil then
                pcall(EventSync.requestFloorRegen)
            end
        end,
    })
end

-- ------------------------------------------------------------------ drills
--
-- A rollback in a room that should change nothing. With drill=N in mo_rollback.on, a
-- player's game goes back to its latest checkpoint every N seconds of a level and
-- plays forward again, with the same inputs, to the frame it was on. Its world has to
-- come out as it was, and the other players' and the server's checksums say whether
-- it did: a CORRECTION from the server, a position mismatch, a desync popup. The solo
-- self-test cannot show this. Alone, the lockstep gate -- whose frame, departed
-- players and layer doors a load puts back too -- is not engaged at all. With a
-- passing verdict only, like everything here.
-- Each drill also compares the whole world, as the self-test does: the world here, in
-- the tail that asks for it, against the world the replay comes back to (Rollback.replay's
-- `reached`). The other machines' checksums see only positions, every two seconds.
module.drills = { made = 0, same = 0, different = 0, notMade = 0 }
module.DRILL_PROOF = 6 -- identical drills that earn a verdict where none was measured
module.drillsStopped = false
module.homeHandle = nil -- the save a drill comes back to (ensureRings: the last slot)
local regenDue = false  -- this floor is owed a resync, asked for outside any replay
local failWatch = nil   -- after a drill came back different: { seq, upTo, seen }

-- A floor a drill came back different on (dev104). Drills fire on the same frame of a
-- level on every player's game, so a drill that comes back different does so on every
-- player alike (rooms ZRWX and JOSE: the same entities, the same values, on both). What
-- the replay did that going home misses, both keep alike too: their position checks go
-- on agreeing with each other, and the watch below, which counts only disagreements
-- among players, never fires. The simulation server drills nothing. In JOSE (2-4) both
-- players disagreed with it 480 frames after drill 14, three checks in a row, and the
-- server took itself for the odd one out and stepped out of the run: its world was the
-- one the drill had not touched. So for the rest of the floor this machine's checksums
-- say so (InputSync.reportChecksum), the server does not count it toward stepping out
-- (judgeServerPositions), and a correction it sends this machine resyncs the floor
-- (InputSync.onFix).
local suspectSeq = nil

--- Did a drill come back different on this floor, with no resync since?
--- @return boolean
function module.suspect()
    if suspectSeq == nil then
        return false
    end
    local s = position()
    if s ~= suspectSeq then
        suspectSeq = nil -- another floor: generated afresh, alike everywhere
        return false
    end
    return true
end

--- This floor is being resynced from the world host's: it is the room's again.
function module.clearSuspect()
    suspectSeq = nil
end

-- What the drills found, as a verdict (dev97). Three test sessions in a row went by
-- with no solo self-test run, and with it everything a room could have tried. So the
-- drills, which compare the whole world in the room itself, stand in for it: DRILL_PROOF
-- identical drills, and none different, write a PASS for these mods on this revision
-- where no verdict for them was measured -- never over one that was. A drill that comes
-- back different writes a FAIL over anything: rollback is not to be used here.
--
-- A drill changes nothing (dev99). It is a measurement: back to the latest checkpoint,
-- the same frames again, and a look at the world they come to. Until dev99 the game
-- went on from that world, the replayed one -- right while the replay is faithful, and
-- when it is not, this machine goes on in a world of its own. Room OAJZ's player 2 did,
-- from drill 23 to the end of the run: its spelunker one hit of health from the other
-- machine's, floor after floor. So the world a drill leaves is kept in a save of its
-- own (the last of the engine's four slots, which the checkpoints then do without),
-- with every participant's state, and the drill comes back to it however the
-- comparison went. Coming back is checked when the drill came back different: a save
-- that misses something misses it twice, and what this machine cannot come back to,
-- the floor's resync puts right.

-- ------------------------------------------------------------------ a drill's trace
--
-- Where a drill's replay first parts from the first play (dev100). Room REGR's drill 19
-- (4-1, a floor of flowing lava) came back with two lava sound sources moved, a lamp
-- flame's flags changed, 10 entities missing and 38 extra, and four random streams
-- apart -- PARTICLES, ENTITY_VARIATION, LIQUID and LEVEL_DECO, none of those the
-- spelunkers and the monsters draw from -- the same on both players' games. (3-1's
-- drill, with 720 liquids, came back identical.) A drill compares the frame
-- it comes back to: it says what differs there, not where it began. So through the
-- stretch a drill is to play again, every frame is read at two points, after its update
-- (our POST_UPDATE tail) and after its GAMEFRAME pass: the random streams and the
-- camera, and after the update the liquids and how many entities there are. The
-- replay reads the same two points, and each thing read -- each random stream, the
-- camera, the liquids, the count -- goes in the report where it first parts, in the
-- order things part: what parts first is where to look, and one that parts for a
-- reason of its own hides nothing behind it. Measurement only: nothing read here is
-- written anywhere but the report. (Its state is declared with the replay's, which
-- uses it.)

--- @param class integer
--- @return string
local function streamName(class)
    return string.format("%s (%d)", streamNames()[class] or "?", class)
end

--- The liquids: how many, and a sum over their places, so the order they are listed in
--- does not count. (get_position, not get_entity: 330 of them on REGR's 4-1, every
--- frame of a stretch.)
--- @return integer n, integer h
local function liquidPrint()
    local n, h = 0, 0
    pcall(function()
        for _, uid in ipairs(get_entities_by(0, MASK.LIQUID, LAYER.BOTH)) do
            local x, y, l = get_position(uid)
            n = n + 1
            h = (h + (math.floor(uid) * 2654435761 + math.floor(x * 100) * 40503
                + math.floor(y * 100) * 92821 + math.floor(l or 0) * 7) % 2147483647) % 2147483647
        end
    end)
    return n, h
end

--- @return integer
local function entityCount()
    local n = 0
    pcall(function()
        n = #get_entities_by(0, MASK.ANY or 0, LAYER.BOTH)
    end)
    return n
end

--- @return string
local function cameraAt()
    local out = "?"
    pcall(function()
        local st = get_local_state()
        local c = st.camera
        out = string.format("%.5f,%.5f layer %s", c.adjusted_focus_x, c.adjusted_focus_y,
            tostring(st.camera_layer))
    end)
    return out
end

--- One reading: the streams and the camera; with `full`, the liquids and the count too.
--- @param full boolean
--- @return table
local function traceRead(full)
    local r = { s = readStreams(), cam = cameraAt() }
    if full then
        r.ln, r.lh = liquidPrint()
        r.n = entityCount()
    end
    return r
end

-- ------------------------------------------------------------------ the stretch's entities
--
-- Which entities came and went in the stretch a drill plays again (dev101). Overlunky
-- keeps the hooks a mod puts on an entity by the entity's address, outside the saved
-- game, and drops them when the entity is destroyed; a load restores the entities
-- and not those hooks. So a replay that goes back over an entity's spawn runs it
-- with the first play's hooks still on and a second set added by the spawn played
-- again, and one that goes back over an entity's death runs it with none. A drill
-- that comes back to its frame leaves the doubled ones in place. Which entity types
-- a hosted mod hooks is not to be seen; what its post-spawn callbacks watch is
-- (ModHost.spawnWatched), and those are marked.

--- Every entity there is, by uid: its type.
--- @return table<integer, integer>
local function aliveTypes()
    local out = {}
    pcall(function()
        for _, uid in ipairs(get_entities_by(0, MASK.ANY or 0, LAYER.BOTH)) do
            out[uid] = get_entity_type(uid) or 0
        end
    end)
    return out
end

--- Does a hosted mod's post-spawn callback watch this type?
--- @param ty integer
--- @return boolean
local function spawnWatched(ty)
    local mh = rawget(_G, "ModHost")
    if type(mh) ~= "table" or type(mh.spawnWatched) ~= "function" then
        return false
    end
    local ok, watched = pcall(mh.spawnWatched, ty)
    return ok and watched == true
end

--- The entities that came and went in the stretch a drill at `offset` plays again:
--- { came = { type -> n }, went = { type -> n } }; nil when its first frame was not read.
--- @param seq integer
--- @param offset integer
--- @return table?
local function stretchChurn(seq, offset)
    local start = trace.start
    local every = InputSync.CHECK_EVERY or 120
    if start == nil or start.seq ~= seq or start.offset ~= offset - (every - 1) then
        return nil
    end
    local now = aliveTypes()
    local came, went = {}, {}
    for uid, ty in pairs(now) do
        if start.types[uid] == nil then
            came[ty] = (came[ty] or 0) + 1
        end
    end
    for uid, ty in pairs(start.types) do
        if now[uid] == nil then
            went[ty] = (went[ty] or 0) + 1
        end
    end
    return { came = came, went = went }
end

--- @param counts table<integer, integer>
--- @return integer all, integer watched
local function churnTotals(counts)
    local all, watched = 0, 0
    for ty, n in pairs(counts) do
        all = all + n
        if spawnWatched(ty) then
            watched = watched + n
        end
    end
    return all, watched
end

--- "419 ITEM_LAMPFLAME x2*, ...": most first; * where a hosted spawn callback watches.
--- @param counts table<integer, integer>
--- @return string
local function churnText(counts)
    local rows = {}
    for ty, n in pairs(counts) do
        rows[#rows + 1] = { ty = ty, n = n }
    end
    table.sort(rows, function(x, y)
        if x.n ~= y.n then
            return x.n > y.n
        end
        return x.ty < y.ty
    end)
    local label = SnapshotProbe ~= nil and SnapshotProbe.typeLabel or nil
    local parts = {}
    for i = 1, math.min(#rows, 8) do
        local r = rows[i]
        parts[#parts + 1] = string.format("%s x%d%s",
            type(label) == "function" and label(r.ty) or tostring(r.ty), r.n,
            spawnWatched(r.ty) and "*" or "")
    end
    if #rows > 8 then
        parts[#parts + 1] = string.format("(+%d more types)", #rows - 8)
    end
    return #parts > 0 and table.concat(parts, ", ") or "none"
end

--- The first play, at `point` of frame `offset` ("P" after the update, "G" after
--- GAMEFRAME). Once a frame: on one the gate held, GAMEFRAME runs as well, and a replay
--- plays no such frame.
--- @param point string
--- @param seq integer
--- @param offset integer
local function traceRecord(point, seq, offset)
    if trace.seq ~= seq or trace.last == nil or offset < trace.last or offset > trace.last + 1 then
        -- another screen, or a stretch after frames not read: what was read before is
        -- no coming drill's (a drill made or not made, a stretch played again)
        trace.seq, trace.points = seq, {}
    end
    trace.last = offset
    local key = point .. ":" .. offset
    if trace.points[key] ~= nil then
        return
    end
    trace.points[key] = traceRead(point == "P")
    -- what is two stretches old is no drill's
    local old = offset - 2 * (InputSync.CHECK_EVERY or 120)
    trace.points["P:" .. old], trace.points["G:" .. old] = nil, nil
end

--- A drill's replay, at `point` of frame `offset`: the same reading, against the first
--- play's. What parts here that had not parted before is kept, with where.
--- @param point string
--- @param offset integer
local function traceCheck(point, offset)
    local c = traceCheckNow
    if c == nil then
        return
    end
    local was = trace.points[point .. ":" .. offset]
    if was == nil then
        return
    end
    local t0 = get_ms()
    local now = traceRead(was.ln ~= nil)
    local what = {}
    local names = {}
    for i = 1, math.max(#was.s, #now.s) do
        if was.s[i] ~= now.s[i] and UNCOMPARED_STREAMS[i - 1] == nil and not c.parted[i] then
            c.parted[i] = true
            local label = streamName(i - 1)
            -- At the first difference the preceding matching reading is
            -- shared. It tells us which side moved since that reading,
            -- without guessing who drew from a stream by its name.
            local prev = c.lastStreams and c.lastStreams[i]
            if prev and was.s[i] and now.s[i] then
                label = label .. (prev == now.s[i] and " (moved in original only)"
                    or prev == was.s[i] and " (moved in replay only)"
                    or " (moved in both)")
            end
            names[#names + 1] = label
        end
    end
    c.lastStreams = was.s
    if #names > 0 then
        what[#what + 1] = (#names == 1 and "the random stream " or "the random streams ")
            .. table.concat(names, ", ")
    end
    if was.cam ~= now.cam and not c.parted.cam then
        c.parted.cam = true
        what[#what + 1] = string.format("the camera (%s, then %s)", was.cam, now.cam)
    end
    if was.ln ~= nil and (was.ln ~= now.ln or was.lh ~= now.lh) and not c.parted.liquids then
        c.parted.liquids = true
        what[#what + 1] = string.format("the liquids (%d of them, then %d)", was.ln, now.ln)
    end
    if was.n ~= nil and was.n ~= now.n and not c.parted.count then
        c.parted.count = true
        what[#what + 1] = string.format("the entities (%d, then %d)", was.n, now.n)
    end
    if #what > 0 then
        c.events[#c.events + 1] = { point = point, offset = offset, what = what }
    end
    traceSpentMs = traceSpentMs + (get_ms() - t0)
end

--- Our POST_UPDATE tail, the first play: read the frame if a drill may play it again.
local function traceTick()
    if not module.drillsWanted() or InputSync.heldFrame() then
        return
    end
    local st = get_local_state()
    if st.screen ~= SCREEN.LEVEL or st.loading ~= FADE.NONE then
        return
    end
    local seq, offset = position()
    if inDrillStretch(seq, offset) then
        traceRecord("P", seq, offset)
        if offset % (InputSync.CHECK_EVERY or 120) == 0 then
            -- the checkpoint's frame: who is there when the drill goes back to it
            trace.start = { seq = seq, offset = offset, types = aliveTypes() }
        end
    end
end

--- Our GAMEFRAME tail: in a drill's replay, check the frame; in the first play, read it.
local function traceFrame()
    if module.resimulating then
        local _, offset = position()
        traceCheck("G", offset)
        return
    end
    if not playerInRun() or not module.drillsWanted() or InputSync.heldFrame() then
        return
    end
    local st = get_local_state()
    if st.screen ~= SCREEN.LEVEL or st.loading ~= FADE.NONE then
        return
    end
    local seq, offset = position()
    if inDrillStretch(seq, offset) then
        traceRecord("G", seq, offset)
    end
end

local TRACE_LINES = 6 -- the points where something parted, in the report

--- The trace's lines for a drill that came back different: where the replay first
--- parted from the first play, then where anything more did.
--- @param seq integer
--- @param offset integer # the frame the drill fired on
--- @return string[]
local function traceLines(seq, offset)
    local c = traceCheckNow
    if c == nil then
        return {}
    end
    if #c.events == 0 then
        return { "every frame read in the replay read as in the first play (the random streams,"
            .. " the camera, the liquids, how many entities)" }
    end
    local from = c.from or (offset - ((InputSync.CHECK_EVERY or 120) - 1))
    local to = c.to or offset
    local function where(e)
        local n = e.offset - from
        return string.format("%d:%d, after its %s (%s)", seq, e.offset,
            e.point == "P" and "update" or "GAMEFRAME", n <= 0 and "the frame it went back to"
            or string.format("frame %d of the %d replayed", n, to - from))
    end
    local out = { string.format("the replay first parted from the first play at %s: %s",
        where(c.events[1]), table.concat(c.events[1].what, "; ")) }
    for i = 2, math.min(#c.events, TRACE_LINES) do
        out[#out + 1] = string.format("then at %s: %s", where(c.events[i]),
            table.concat(c.events[i].what, "; "))
    end
    if #c.events > TRACE_LINES then
        out[#out + 1] = string.format("(and at %d more points, more parted)",
            #c.events - TRACE_LINES)
    end
    return out
end

--- @return string
local function costLine()
    return string.format("save ms=%.1f load ms=%.1f replay ms/frame=%s",
        stats.saves > 0 and stats.saveMs / stats.saves or 0,
        stats.loads > 0 and stats.loadMs / stats.loads or 0,
        module.msPerFrame() ~= nil and string.format("%.2f", module.msPerFrame()) or "?")
end

local function drillsEarnVerdict()
    local d = module.drills
    if d.different > 0 or d.same < module.DRILL_PROOF then
        return
    end
    if verdict ~= nil and verdict.mods == modSignature() and verdict.rollback == module.REVISION then
        return -- measured already, solo or by drills: theirs stands
    end
    writeVerdict(true, {
        string.format("measured by %d drills in a room, every one back to the world it left", d.same),
        costLine(),
        string.format("checkpoint max ms=%.1f", stats.checkpointMaxMs),
    })
    report("VERDICT: PASS -- %d drills in a room came back to the world they left", d.same)
    local show = rawget(_G, "toast")
    if type(show) == "function" then
        pcall(show, string.format("Rollback: %d drills came back identical -- corrections are on", d.same))
    end
end

--- The position checks this machine's world has disagreed in so far (inputSync).
--- @return integer
local function mismatches()
    if InputSync ~= nil and type(InputSync.mismatchCount) == "function" then
        local ok, n = pcall(InputSync.mismatchCount)
        if ok and type(n) == "number" then
            return n
        end
    end
    return 0
end

--- @param what string   # the first thing that differed
--- @param back boolean  # this machine went back to the world the drill left
--- @param still string? # ...and what differs there all the same
local function drillFailed(what, back, still)
    module.drillsStopped = true
    nextDrill = nil
    writeVerdict(false, {
        "a drill in a room came back to another world: " .. tostring(what),
        costLine(),
        string.format("checkpoint max ms=%.1f", stats.checkpointMaxMs),
    })
    local show = rawget(_G, "toast")
    if back and still == nil then
        -- The world this machine goes on from is the room's. What the replay did outside
        -- it (a hosted mod's own Lua state) would show in a position check: watched for
        -- three of them, and a disagreement resyncs the floor.
        report("VERDICT: FAIL -- a drill came back to another world; drills stop. This machine went"
            .. " back to the world it left; a position check that disagrees in the next %d frames"
            .. " resyncs the floor", 3 * (InputSync.CHECK_EVERY or 120))
        local s, f = position()
        failWatch = { seq = s, upTo = f + 3 * (InputSync.CHECK_EVERY or 120), seen = mismatches() }
        suspectSeq = s
        report("  (until the floor ends, this machine's position checks say a drill came back"
            .. " different here: a simulation server that disagrees with them holds, and its"
            .. " correction resyncs the floor)")
        if type(show) == "function" then
            pcall(show, "Rollback: a drill came back different -- rollback is off here")
        end
        return
    end
    report("VERDICT: FAIL -- a drill came back to another world; drills stop, and the floor is"
        .. " resynced: %s", back and ("back on the world it left, it still differs: " .. tostring(still))
        or ("it could not go back to the world it left: " .. tostring(still)))
    if type(show) == "function" then
        pcall(show, "Rollback: a drill came back different -- rollback is off here, resyncing the floor")
    end
    regenDue = true -- asked for after the replay: nothing is sent while one runs
end

--- @param seq integer
--- @param offset integer
--- @param why string
local function drillNotMade(seq, offset, why)
    local d = module.drills
    d.notMade = d.notMade + 1
    if DesyncLog ~= nil and DesyncLog.event ~= nil then
        DesyncLog.event("  the drill was not made: %s", tostring(why))
    end
    -- room OAJZ's player 1 refused every drill of the session, and its report said
    -- nothing of it: the first few, and every tenth after
    if d.notMade <= 3 or d.notMade % 10 == 0 then
        report("drill at %d:%d not made (%d so far): %s", seq, offset, d.notMade, tostring(why))
    end
end

--- Back to the world a drill left: its save, and every participant's state as it was.
--- With `check`, the world is compared once back with what the drill saw before it
--- left: a save that does not hold everything cannot be come back to either.
--- @param home table      # the save handle
--- @param lua table       # every participant's state then
--- @param before table    # the world then (captureWorld)
--- @param check boolean
--- @return boolean back, string? still # the load went through; what differs all the same
local function goHome(home, lua, before, check)
    local t0 = get_ms()
    markIn("rollback:home load")
    local ok, err = pcall(home.load)
    markOut("rollback:home load")
    stats.loads = stats.loads + 1
    stats.loadMs = stats.loadMs + (get_ms() - t0)
    if not ok then
        crashNote("  back to the world the drill left: the load failed: %s", tostring(err))
        return false, "the load failed: " .. tostring(err)
    end
    local okR, errR = restoreAll(lua)
    if not okR then
        return true, "putting the mod's state back failed: " .. tostring(errR)
    end
    if check then
        local diff = compareWorlds(before, captureWorld())
        if #diff > 0 then
            return true, diff[1]
        end
    end
    return true, nil
end

--- What the loads so far have put back of the hosted mods (hostedState.lua, modHost's
--- ledger), for a drill to say the difference of; nil when none of it is kept.
--- @return table?
local function hostedCounts()
    local hs = rawget(_G, "HostedState")
    if hs == nil or not hs.enabled or ModHost == nil or type(ModHost.regStats) ~= "table" then
        return nil
    end
    local c = hs.counts()
    local r = ModHost.regStats
    return { tables = c.tables, cells = c.cells, reordered = c.reordered,
        loadShut = r.loadShut, loadOpened = r.loadOpened }
end

--- One drill's outcome, in the report and the log, and what it earns.
--- @param seq integer
--- @param offset integer
--- @param diff string[]  # what differs (empty: nothing)
--- @param notes string[]
--- @param back boolean
--- @param still string?
--- @param churn table? # stretchChurn's
--- @param hooksAt table? # EntityHooks.counts() before the drill's first load
--- @param stateAt table? # hostedCounts() then
local function drillJudged(seq, offset, diff, notes, back, still, churn, hooksAt, stateAt)
    local d = module.drills
    d.made = d.made + 1
    local verdictText
    if #diff == 0 then
        d.same = d.same + 1
        verdictText = "IDENTICAL"
    else
        d.different = d.different + 1
        verdictText = "DIFFERENT: " .. diff[1]
    end
    report("drill %d at %d:%d: the replay came back to the world it left: %s", d.made,
        seq, offset, verdictText)
    for i = 2, math.min(#diff, 12) do
        report("    %s", diff[i])
    end
    if #diff > 0 then
        for _, line in ipairs(traceLines(seq, offset)) do
            report("    %s", line) -- the report goes in the desync log too
        end
    end
    traceCheckNow = nil
    if churn ~= nil then
        local came, cameWatched = churnTotals(churn.came)
        local went, wentWatched = churnTotals(churn.went)
        report("    (its stretch: %d %s came and %d went, %d and %d of them of types a"
            .. " hosted mod's spawn callbacks watch)", came, came == 1 and "entity" or "entities",
            went, cameWatched, wentWatched)
        if #diff > 0 then
            report("    came: %s", churnText(churn.came))
            report("    went: %s", churnText(churn.went))
            report("    (* a type a hosted mod's spawn callbacks watch)")
        end
    end
    local eh = rawget(_G, "EntityHooks")
    if hooksAt ~= nil and eh ~= nil and eh.installed then
        -- what its loads did to the entity hooks (entityHooks.lua): those its replay and
        -- its way home must not run, and those they must
        local now = eh.counts()
        report("    (entity hooks over its loads: %d turned off, %d turned back on, %d hooked again)",
            now.off - hooksAt.off, now.on - hooksAt.on, now.again - hooksAt.again)
    end
    if hooksAt ~= nil and hooksAt.data ~= nil and eh ~= nil and eh.installed and eh.dataEnabled then
        -- ...and to the entities' user_data: put back where a load found another or none,
        -- cleared where the save had none; one whose entity is not in the world loaded
        -- (not spawned yet, or dead there) can only be cleared once something reads it
        local now, was = eh.dataCounts(), hooksAt.data
        report("    (entity user_data over its loads: %d put back, %d cleared, %d of entities"
            .. " not in the world loaded, %d of those cleared when read again; %d entities have"
            .. " one)",
            now.putBack - was.putBack, now.cleared - was.cleared, now.stale - was.stale,
            now.staleCleared - was.staleCleared, now.kept)
    end
    local nowState = stateAt ~= nil and hostedCounts() or nil
    if nowState ~= nil then
        -- what its loads put back of the hosted mods (hostedState.lua, modHost's ledger)
        local reordered = nowState.reordered - stateAt.reordered
        report("    (hosted mods over its loads: Lua state put back in %d tables and %d upvalues%s;"
            .. " %d of their registrations shut, %d opened again)",
            nowState.tables - stateAt.tables, nowState.cells - stateAt.cells,
            reordered > 0 and string.format(", %d of those tables now walked in another order",
                reordered) or "",
            nowState.loadShut - stateAt.loadShut, nowState.loadOpened - stateAt.loadOpened)
    end
    local hs = rawget(_G, "HostedState")
    if hs ~= nil and hs.enabled and hs.window ~= nil then
        -- what keeping it costs, a checkpoint every two seconds (dev104): a hitch there
        -- is this
        local n, avg, worst = hs.window()
        if n > 0 then
            report("    (hosted mods' Lua state since the last drill: %d %s, %.1f ms on average,"
                .. " %.1f ms at worst; %d tables, %d changed at the last)", n,
                n == 1 and "capture" or "captures", avg, worst, hs.stats.tables, hs.stats.changed)
        end
    end
    for _, line in ipairs(notes) do
        report("    (%s)", line)
    end
    if #diff > 0 then
        report("    back on the world it left: %s", not back and ("NO, " .. tostring(still))
            or (still == nil and "IDENTICAL" or ("still DIFFERENT: " .. still)))
    end
    if DesyncLog ~= nil and DesyncLog.event ~= nil then
        DesyncLog.event("  the replay came back to the world it left: %s", verdictText)
    end
    if #diff == 0 then
        drillsEarnVerdict()
    else
        drillFailed(diff[1], back, still)
    end
end

local function drillTick()
    if not module.drillsWanted() then
        return
    end
    local st = get_local_state()
    if st.screen ~= SCREEN.LEVEL or st.loading ~= FADE.NONE or InputSync.heldFrame() then
        return
    end
    if InputSync.guessing ~= nil and InputSync.guessing() then
        return -- a guessed world is not one to compare: the next frame, then
    end
    local seq, offset = position()
    local every = options.drill * 60
    if nextDrill == nil or nextDrill.seq ~= seq then
        nextDrill = { seq = seq, at = offset + every }
        return
    end
    if offset < nextDrill.at then
        return
    end
    -- ...on the frame before the next checkpoint is kept, so that it plays a whole
    -- stretch again (CHECK_EVERY - 1 frames). Room NQQR's fired one frame after one,
    -- every time, and replayed a single frame.
    local checkEvery = InputSync.CHECK_EVERY or 120
    if offset % checkEvery ~= checkEvery - 1 then
        return
    end
    nextDrill.at = offset + every
    local home = module.homeHandle
    if home == nil then
        drillNotMade(seq, offset, "there is no save to come back to the world it leaves")
        return
    end
    if DesyncLog ~= nil and DesyncLog.event ~= nil then
        DesyncLog.event("rollback drill at %d:%d: back to the latest checkpoint, and forward again"
            .. " with the same inputs", seq, offset)
    end
    local before = captureWorld()
    local churn = stretchChurn(seq, offset) -- before the replay: the first play's
    local stateAt = hostedCounts()
    local eh = rawget(_G, "EntityHooks")
    local hooksAt = nil
    if eh ~= nil and eh.installed then
        hooksAt = eh.counts()
        if eh.dataCounts ~= nil then
            hooksAt.data = eh.dataCounts()
        end
        if not module.hooksMeasured then
            -- once a run: what watching the entity classes costs a read of a field
            module.hooksMeasured = true
            local m = eh.measure()
            if m ~= nil then
                report("entity hooks: a read of an entity's field costs %.0f ns watched, %.0f ns"
                    .. " unwatched", m.watched, m.plain)
            end
        end
    end
    -- the world it leaves, to come back to (see "a drill changes nothing")
    local homeLua, whyNot = captureAll()
    if homeLua == nil then
        drillNotMade(seq, offset, "keeping the mod's state failed: " .. tostring(whyNot))
        return
    end
    local t0 = get_ms()
    markIn("rollback:home save")
    local okSave, errSave = pcall(home.save)
    markOut("rollback:home save")
    if not okSave then
        drillNotMade(seq, offset, "the save failed: " .. tostring(errSave))
        return
    end
    stats.saves = stats.saves + 1
    stats.saveMs = stats.saveMs + (get_ms() - t0)
    local loadsBefore = stats.loads
    local done = false
    -- the replay reads its frames against the first play's
    traceCheckNow = { parted = {}, events = {} }
    -- a drill whose replay did not come back to its frame: back to the world it left,
    -- if the replay loaded another (`diverged`: the replay ended the level, which the
    -- first play did not -- a world that came out otherwise)
    local function settle(why, diverged)
        if done then
            return
        end
        done = true
        if not diverged then
            traceCheckNow = nil
        end
        local back, still = true, nil
        if stats.loads > loadsBefore then
            back, still = goHome(home, homeLua, before, true)
            -- the replay set the timers' dispatchers for the world it left behind
            hostTimers("endReplayTimers", false, false)
        end
        releaseAll(homeLua)
        if diverged then
            drillJudged(seq, offset, { tostring(why) }, {}, back, still, churn, hooksAt, stateAt)
            return
        end
        if not back or still ~= nil then
            regenDue = true
            why = string.format("%s; back on the world it left, %s", tostring(why),
                back and ("it still differs: " .. still) or tostring(still))
        end
        drillNotMade(seq, offset, why)
    end
    module.request({
        kind = "drill", seq = seq, at = offset,
        reached = function()
            done = true
            local okCmp, diff, notes = pcall(function()
                return compareWorlds(before, captureWorld())
            end)
            if not okCmp then
                -- no answer, and still the world it left to go back to
                local back = goHome(home, homeLua, before, false)
                releaseAll(homeLua)
                drillNotMade(seq, offset, "comparing the worlds failed: " .. tostring(diff))
                return back
            end
            local back, still = goHome(home, homeLua, before, #diff > 0)
            releaseAll(homeLua)
            drillJudged(seq, offset, diff, notes, back, still, churn, hooksAt, stateAt)
            return back
        end,
        -- after the replay, whichever way it went (runPending)
        after = function(ok, why, alone)
            if done then
                return
            end
            if not alone then
                -- replayed with a correction: the world it comes to is meant to differ,
                -- and is the one to keep
                done = true
                traceCheckNow = nil
                drillNotMade(seq, offset, "replayed with another request, whose world it is")
                return
            end
            if ok then
                settle("the replay ended the level, which the first play did not", true)
            else
                settle(why, false)
            end
        end,
        failed = function(why)
            settle(why, false)
        end,
    })
end

--- What this floor is owed, asked for here in the tail, outside any replay -- Network
--- sends nothing while one runs, and room OAJZ's resync after its failed drill was
--- dropped that way: a resync for a drill that could not come back to its world, or
--- for a position check that disagrees in the watch after one that did.
local function resyncIfOwed()
    if failWatch ~= nil then
        local s, f = position()
        if s ~= failWatch.seq or f > failWatch.upTo then
            failWatch = nil -- the checks agreed: the world it went back to is the room's
        elseif mismatches() > failWatch.seen then
            failWatch = nil
            report("a position check disagreed after the drill that came back different: the floor"
                .. " is resynced")
            regenDue = true
        end
    end
    if regenDue then
        regenDue = false
        suspectSeq = nil
        if EventSync ~= nil and EventSync.requestFloorRegen ~= nil then
            pcall(EventSync.requestFloorRegen)
        end
    end
end

-- ------------------------------------------------------------------ callbacks

--- Once a run, on the first entity there is: the entity hook watch checked in the game
--- itself, and taken off again if reading through it is not what the classes read.
local function checkHookWatch()
    if module.hooksChecked then
        return
    end
    local eh = rawget(_G, "EntityHooks")
    if eh == nil or not eh.installed then
        module.hooksChecked = true
        return
    end
    local verdict = eh.verify()
    if verdict == nil then
        return -- no entity yet
    end
    module.hooksChecked = true
    if not verdict.ok then
        eh.uninstall()
        report("entity hooks: NOT watched after all, the classes' own reads are back: %s",
            tostring(verdict.why))
    end
end

--- POST_UPDATE (and BLOCKED_UPDATE) tail.
function module.tail()
    if options == nil then
        return
    end
    checkHookWatch()
    if probe ~= nil then
        module.probeAt("POST_UPDATE (our tail)")
    end
    if module.resimulating then
        counts.post = counts.post + 1
        if playerInRun() then
            local _, offset = position()
            applyFix(offset)
            traceCheck("P", offset)
            takeCheckpoints()
        end
        return
    end
    selfTestTick()
    if playerInRun() then
        traceTick() -- first, so a drill this frame finds its own frame read
        module.rewindLoadOnGuess()
        drillTick()
        module.runPending()
        resyncIfOwed()
        takeCheckpoints()
    elseif #pending > 0 then
        pending = {} -- the run is over: nothing to go back to
    end
end

if options ~= nil then
    report("rollback on: test=%d frames=%d after=%d roomlike=%d correct=%d predict=%d every=%d"
        .. " force=%d budget=%d maxreplay=%d drill=%d hooks=%d luastate=%d userdata=%d",
        options.test, options.frames, options.after, options.roomlike, options.correct,
        options.predict, options.every, options.force, options.budget, options.maxreplay,
        options.drill, options.hooks, options.luastate, options.userdata)
    -- a hosted mod's registrations and Lua state, kept by every save (hostedState.lua)
    local hs = rawget(_G, "HostedState")
    if hs ~= nil then
        hs.enabled = options.luastate == 1
    end
    if options.luastate ~= 1 then
        report("hosted mods' Lua state: not kept (luastate=0): a load leaves it, and what they"
            .. " registered, as the stretch left them")
    elseif hs == nil then
        report("hosted mods' Lua state: not kept: hostedState.lua is not loaded")
    else
        report("hosted mods' Lua state: kept by every save, with what they registered; every"
            .. " load puts both back")
    end
    -- entity hooks, watched before any mod hooks an entity (entityHooks.lua)
    local eh = rawget(_G, "EntityHooks")
    if options.hooks ~= 1 then
        report("entity hooks: not watched (hooks=0): a load leaves them as Overlunky has them")
    elseif eh == nil then
        report("entity hooks: not watched: entityHooks.lua is not loaded")
    elseif eh.install() then
        report("entity hooks: watched on %d entity %s; every load sets them as they were at its"
            .. " save", eh.metatables, eh.metatables == 1 and "metatable" or "metatables")
        -- A restart vote can cancel PRE_LOAD_SCREEN. In BSKU player 1
        -- played another 410 frames after pressing it. Keep the old hooks
        -- and user_data until the level is actually gone, including during
        -- its destruction. Older APIs can at least tell us when the next
        -- level is being created.
        local boundary = ON.POST_LEVEL_DESTRUCTION or ON.PRE_LEVEL_CREATION
        if boundary ~= nil then
            set_callback(eh.newScreen, boundary)
        elseif ON.PRE_LOAD_SCREEN ~= nil then
            local det = rawget(_G, "Determinism")
            if det ~= nil and det.tail ~= nil and det.passStopped ~= nil then
                det.tail(ON.PRE_LOAD_SCREEN, "rollback:entityScreen", function()
                    if not det.passStopped(ON.PRE_LOAD_SCREEN) then
                        eh.newScreen()
                    end
                end)
            else
                set_callback(eh.newScreen, ON.PRE_LOAD_SCREEN)
            end
        end
    else
        report("entity hooks: NOT watched: %s", tostring(eh.why))
    end
    -- every entity's user_data, which Overlunky keeps out of the save too (entityHooks.lua,
    -- "user_data across a load"): through the same watch
    if eh ~= nil then
        eh.dataEnabled = options.userdata == 1
    end
    if options.userdata ~= 1 then
        report("entity user_data: not kept (userdata=0): a load leaves every entity's as the"
            .. " stretch left it")
    elseif eh == nil or not eh.installed then
        report("entity user_data: NOT kept: the entity classes are not watched%s",
            options.hooks ~= 1 and " (hooks=0)" or "")
    else
        report("entity user_data: kept by every save; every load puts each entity's back")
    end
    local tailFn = function()
        SafeCall("rollback:tail", module.tail)
    end
    if InputSync ~= nil and InputSync.ordered ~= nil then
        InputSync.ordered(ON.POST_UPDATE, "rollback", tailFn, true)
    else
        set_callback(tailFn, ON.POST_UPDATE)
    end
    if ON.BLOCKED_UPDATE ~= nil then
        set_callback(tailFn, ON.BLOCKED_UPDATE)
    end
    if ON.GAMEFRAME ~= nil then
        set_callback(function()
            if trip.phase == "replay" then
                counts.game = counts.game + 1
            end
        end, ON.GAMEFRAME)
        -- the probe's reading after every GAMEFRAME callback, the mod's included
        local afterFrame = function()
            if probe ~= nil then
                module.probeAt("GAMEFRAME (after all of it)")
            end
            traceFrame()
        end
        if InputSync ~= nil and InputSync.ordered ~= nil then
            InputSync.ordered(ON.GAMEFRAME, "rollback:probe", afterFrame, true)
        else
            set_callback(afterFrame, ON.GAMEFRAME)
        end
    end
    for _, name in ipairs({ "FRAME", "GUIFRAME", "PRE_PROCESS_INPUT", "POST_PROCESS_INPUT" }) do
        local event = ON[name]
        if event ~= nil then
            set_callback(function()
                if probe ~= nil then
                    module.probeAt(name .. " (one of ours)")
                end
            end, event)
        end
    end
end

-- ------------------------------------------------------------------ participants

-- The parts of the mod whose state a load must put back (see each one's own note).
-- Looked up when called: ModHost loads after us.
if InputSync ~= nil and InputSync.rollbackState ~= nil then
    module.participate("inputSync", {
        capture = InputSync.rollbackState,
        restore = InputSync.setRollbackState,
        veto = InputSync.rollbackVeto,
        replayVeto = InputSync.rollbackVeto,
    })
end
if EventSync ~= nil and EventSync.rollbackState ~= nil then
    module.participate("eventSync", {
        capture = EventSync.rollbackState,
        restore = EventSync.setRollbackState,
        veto = EventSync.rollbackVeto,
    })
end
module.participate("hostedMods", {
    capture = function()
        if ModHost ~= nil and ModHost.rollbackCapture ~= nil then
            return ModHost.rollbackCapture()
        end
        return {}
    end,
    restore = function(data)
        if ModHost ~= nil and ModHost.rollbackRestore ~= nil then
            ModHost.rollbackRestore(data)
        end
    end,
})
-- ...the entity hooks of every script here, which Overlunky keeps out of the save
-- (entityHooks.lua): the ones that were on at the save, on again after the load, and
-- every other off...
module.participate("entityHooks", {
    capture = function()
        local eh = rawget(_G, "EntityHooks")
        if eh ~= nil and eh.installed then
            return eh.capture()
        end
        return nil
    end,
    restore = function(data)
        local eh = rawget(_G, "EntityHooks")
        if eh ~= nil and eh.installed and data ~= nil then
            eh.restore(data)
        end
    end,
})
-- ...every entity's user_data, which Overlunky keeps by uid, out of the save as well
-- (entityHooks.lua, "user_data across a load"): before hostedState, whose walk starts
-- from the tables in it...
local saidDataKept = false
module.participate("entityData", {
    capture = function()
        local eh = rawget(_G, "EntityHooks")
        if eh == nil or not eh.installed or eh.dataCapture == nil then
            return nil
        end
        local data = eh.dataCapture()
        if data ~= nil and not saidDataKept then
            saidDataKept = true
            local c = eh.dataCounts()
            report("entity user_data: the first save found one on %d %s (%d of them the engine's"
                .. " own doing, found by reading every entity once: %.1f ms)", c.kept,
                c.kept == 1 and "entity" or "entities", c.scanned, c.scanMs)
        end
        return data
    end,
    restore = function(data)
        local eh = rawget(_G, "EntityHooks")
        if eh ~= nil and eh.installed and data ~= nil and eh.dataRestore ~= nil then
            eh.dataRestore(data)
        end
    end,
})
-- ...and the hosted mods' timers, which are ours and not the engine's (modHost, "hosted
-- timers"): what each is waiting for, which the engine's save does not hold.
module.participate("hostedTimers", {
    capture = function()
        if ModHost ~= nil and ModHost.timersCapture ~= nil then
            return ModHost.timersCapture()
        end
        return {}
    end,
    restore = function(data)
        if ModHost ~= nil and ModHost.timersRestore ~= nil then
            ModHost.timersRestore(data)
        end
    end,
})
-- ...what the hosted mods registered with the engine, which the engine keeps outside
-- the save as it does timers (modHost, "hosted registrations across a load")...
module.participate("hostedCallbacks", {
    capture = function()
        if ModHost ~= nil and ModHost.callbacksCapture ~= nil then
            return ModHost.callbacksCapture()
        end
        return nil
    end,
    restore = function(data)
        if data ~= nil and ModHost ~= nil and ModHost.callbacksRestore ~= nil then
            ModHost.callbacksRestore(data)
        end
    end,
    release = function(data)
        if ModHost ~= nil and ModHost.callbacksRelease ~= nil then
            ModHost.callbacksRelease(data)
        end
    end,
})
-- ...what the engine compared with as it last went through them, by which we tell what comes at
-- the end of an update (determinism.lua): its own note is in its save...
module.participate("noted", {
    capture = function()
        local det = rawget(_G, "Determinism")
        if det ~= nil and type(det.notedCapture) == "function" then
            return det.notedCapture()
        end
        return nil
    end,
    restore = function(data)
        local det = rawget(_G, "Determinism")
        if data ~= nil and det ~= nil and type(det.notedRestore) == "function" then
            det.notedRestore(data)
        end
    end,
})
-- ...and their own Lua state, which no save holds (hostedState.lua)
local saidStateKept, saidStateFailed = false, false
module.participate("hostedState", {
    capture = function(deadline)
        local hs = rawget(_G, "HostedState")
        if hs == nil or ModHost == nil or ModHost.stateKept == nil or not ModHost.stateKept() then
            return nil
        end
        if deadline then
            -- Propagate an abandoned walk to captureAll. It releases earlier
            -- participants and no engine save or guessed frame follows.
            local data = hs.capture(deadline)
            if data and data.failed then error(data.failed, 0) end
            return data
        end
        local ok, data = pcall(hs.capture)
        if not ok then
            data = hs.failedCapture("the capture failed: " .. tostring(data))
        end
        if type(data) == "table" and data.failed ~= nil then
            if not saidStateFailed then
                saidStateFailed = true
                report("hosted mods' Lua state: NOT kept: %s -- a load leaves it as the stretch"
                    .. " left it", tostring(data.failed))
            end
        elseif type(data) == "table" and not saidStateKept then
            saidStateKept = true
            report("hosted mods' Lua state: the first save kept %s", hs.describe())
        end
        return data
    end,
    restore = function(data)
        local hs = rawget(_G, "HostedState")
        if hs ~= nil and data ~= nil then
            hs.restore(data)
        end
    end,
})

-- A game behind the others catches up (module.forward): the last of all tails, once the
-- frame it stands on is done but for its GAMEFRAME.
if InputSync ~= nil and InputSync.catchUp ~= nil and ON.POST_UPDATE ~= nil then
    local catchUp = function()
        if not module.resimulating then
            SafeCall("inputSync:catchUp", InputSync.catchUp)
        end
    end
    if InputSync.ordered ~= nil then
        InputSync.ordered(ON.POST_UPDATE, "inputSync:catchUp", catchUp, true)
    else
        set_callback(catchUp, ON.POST_UPDATE)
    end
end

Rollback = module
return module
