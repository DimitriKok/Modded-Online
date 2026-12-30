"""A player's PC, as far as it goes about what is reached in the mods: its disk, the game that is started and closed on it, and
the mods in it. For tests/test_progress.py and tests/test_save_share.py.

Real are src/packSetup.lua, src/setupUI.lua, src/modHost.lua, src/house.lua, src/saveShare.lua and the end of main.lua. Made up are

- **the disk**, Windows as tests/test_pack_setup.py has it, and as unkind as a real one. A file is empty while it is written.
  Something else can have it open (`lock`), the disk can be full (`room`), and the game can be killed after any one change
  (`stop`). No name that is taken can be renamed to. The end of a line is two characters in a text file.
- **the game**. It reads `savegame.sav` before any script, from our folder if there is one and else the player's own. It writes the
  same way, all that it has in its memory. It does that as the death screen begins. Whoever asks for ON.LOAD is called in
  the next update, and there may be a frame of the scripts before that. Whoever asks for ON.SAVE is called as each change of screen
  begins.
- **Playlunky**. Modded Online is unticked at every start of the game, and the player ticks it in the main menu (`late`). They can take
  that tick away again (`panel`). A script is told so once, and then nothing of it runs. When the game is closed it is told the same.
- **the mods**. Each keeps what is reached in it as a text of its own, and begins a new game if it is given none. A `careless` one takes an
  empty text for no news and keeps what it has. The text of a `restless` one is another one each time, with the same in it.
"""

from __future__ import annotations

import pathlib

from test_pack_setup import OWN, PACK_SETUP, pack, runtime

PACK = pathlib.Path(__file__).resolve().parent.parent


def source(name: str) -> str:
    return (PACK / name).read_text(encoding="utf-8")


MAIN = source("main.lua")
#: What main.lua does once every module is there.
TAIL = MAIN[MAIN.index('bootStep("setupUI: registering the mod picker")'):MAIN.index('bootStep("READY")')]
#: In the order of main.lua's MODULES.
MODULES = (source("src/json.lua"), source("src/house.lua"), source("src/saveShare.lua"), PACK_SETUP, source("src/setupUI.lua"),
           source("src/modHost.lua"))

PLACE = "Mods/Packs/%s/" % OWN

FILES = "hdmod"          # two mods with files of their own (packSetup gives them our folder, one at a time)...
MORE = "spelunky 2.5"
SCRIPT = "randomizer"    # ...and three without
OTHER = "a second script"
COMMA = "one script, and its comma"
SCRIPTS = (SCRIPT, OTHER, COMMA)

DISK = r"""
locked = {}        -- path -> "all": something else has it open for itself. "write": it can be read. "name": it can be read and written
room = nil         -- the bytes that a file can still have on a full disk
changes, stopAt, frozen, trail = 0, nil, nil, {}
unkind = true      -- a file is empty while it is written, so a kill can come in between

local MISSING, DENIED, FULL = 2, 13, 28
local function copy(t) local new = {} for k, v in pairs(t or {}) do new[k] = v end return new end

function change(what, fn)
    if frozen ~= nil then return end
    if stopAt ~= nil and changes >= stopAt then
        frozen = { files = copy(files), dirs = copy(dirs), links = copy(links), options = copy(options) }
        return
    end
    changes = changes + 1
    trail[#trail + 1] = what
    fn()
end
function killed() return frozen ~= nil or stopAt ~= nil and changes >= stopAt end
function thaw()
    if frozen ~= nil then
        files, dirs, links, options = frozen.files, frozen.dirs, frozen.links, frozen.options
    end
    frozen, stopAt, changes, trail = nil, nil, 0, {}
end

local function reader(body)
    local at = 1
    local function line()
        if at > #body then return nil end
        local stop = body:find("\n", at, true)
        local out = body:sub(at, stop and stop - 1)
        at = (stop or #body) + 1
        return out
    end
    return {
        read = function(_, what)
            if what == "*a" or what == "a" then
                local rest = body:sub(at)
                at = #body + 1
                return rest
            end
            return line()
        end,
        lines = function() return line end,
        close = function() return true end,
    }
end

io.open = function(path, mode)
    path = norm(path)
    local text = not (mode or "r"):find("b", 1, true)
    if (mode or "r"):sub(1, 1) == "r" then
        if files[path] == nil then
            return nil, path .. ": No such file or directory", MISSING
        elseif locked[path] == "all" then
            return nil, path .. ": Permission denied", DENIED
        end
        return reader(text and files[path]:gsub("\r\n", "\n") or files[path])
    end
    if locked[path] == "all" or locked[path] == "write" then
        return nil, path .. ": Permission denied", DENIED
    end
    if unkind then
        change("empty " .. path, function() files[path] = "" end)
    end
    local buffer = {}
    return {
        write = function(self, s) buffer[#buffer + 1] = s return self end,
        close = function()
            local all = table.concat(buffer)
            if text then all = all:gsub("\n", "\r\n") end
            if room ~= nil and #all > room then
                change("write a part of " .. path, function() files[path] = all:sub(1, room) end)
                return nil, "No space left on device", FULL
            end
            change("write " .. path, function() files[path] = all end)
            return true
        end,
    }
end
io.lines = function(path) return assert(io.open(path)):lines() end
os.rename = function(from, to)
    from, to = norm(from), norm(to)
    if files[from] == nil then
        return nil, "No such file or directory", MISSING
    elseif files[to] ~= nil then
        return nil, "File exists", 17
    elseif locked[from] ~= nil then
        return nil, "Permission denied", DENIED
    end
    change("rename " .. from .. " to " .. to, function() files[from], files[to] = nil, files[from] end)
    return true
end
os.remove = function(path)
    path = norm(path)
    if files[path] == nil then
        return nil, "No such file or directory", MISSING
    elseif locked[path] ~= nil then
        return nil, "Permission denied", DENIED
    end
    change("remove " .. path, function() files[path] = nil end)
    return true
end
local plain = io.popen
io.popen = function(cmd)
    if cmd:find("^dir ") or cmd:find("^if exist ") then return plain(cmd) end
    -- every file below a folder with its size and time (nobody changes the time of one here)
    local all, out = cmd:match('^%(for /r "([^"]+)" %%i in %(%*%) do @echo %%~zi%*%%~ti%*%%i%) & echo that is all'), {}
    if all ~= nil then
        local base = norm(all):gsub("/+$", "") .. "/"
        for path, body in pairs(files) do
            if path:sub(1, #base) == base then
                out[#out + 1] = #body .. "*12/27/2026 12:00*C:\\Games\\Spelunky 2\\" .. path:gsub("/", "\\") .. "\r\n"
            end
        end
        return reader(table.concat(out) .. "that is all \r\n")
    end
    local result = nil
    change("shell " .. cmd:sub(1, 60), function() result = plain(cmd) end)
    return result or { read = function() return "" end, close = function() end }
end
"""

START = r"""
for _, name in ipairs({ "SaveShare", "House", "PackSetup", "SetupUI", "ModHost" }) do _G[name] = nil end
ON = { GUIFRAME = 100, SAVE = 106, LOAD = 107, PRE_LOAD_SCREEN = 134, PRE_LEVEL_GENERATION = 110, POST_UPDATE = 146, SCRIPT_DISABLE = 116, SCREEN = 102 }
SCREEN = { LOGO = 0, TITLE = 3, MENU = 4, OPTIONS = 5, CHARACTER_SELECT = 9, CAMP = 11, LEVEL = 12, TRANSITION = 13, DEATH = 14,
    SPACESHIP = 15, WIN = 16, CREDITS = 17, SCORES = 18, CONSTELLATION = 19 }
FADE = { NONE = 0, OUT = 1, LOAD = 2, IN = 3 }
options = options or {}   -- Playlunky keeps them
now, restarts, lines, toasts = now or 0, 0, {}, {}
place = { screen = SCREEN.LOGO, screen_next = SCREEN.LOGO, loading = FADE.NONE }
function get_ms() return now end
function get_local_state() return place end
mouse = false             -- is its button down?
function get_io() return { mousedown = { mouse, false, false, false, false } } end
function print(line) lines[#lines + 1] = line end
function toast(text) toasts[#toasts + 1] = text end
function dbg() end
function errorf(fmt, ...) print("ERROR " .. fmt:format(...)) end
function bootStep() end
unfinished = nil
faults = {}               -- a fault of ours is a line in the log and nothing else. Here every one is noticed
function SafeCall(name, fn, ...)
    local got = table.pack(xpcall(fn, debug.traceback, ...))
    if got[1] then return table.unpack(got, 2, got.n) end
    faults[#faults + 1] = name .. ": " .. tostring(got[2])
end
said = {}                 -- the desync log
DesyncLog = { earlyEvent = function(fmt, ...) said[#said + 1] = select("#", ...) > 0 and fmt:format(...) or fmt end }
DesyncLog.event = DesyncLog.earlyEvent
NetMenuUI = { showRestartNotice = function() restarts = restarts + 1 end }

local asked = {}          -- event -> callbacks
local late = nil          -- those for ON.LOAD that were not there at the first update
function set_callback(fn, on)
    asked[on] = asked[on] or {}
    asked[on][#asked[on] + 1] = fn
    if late ~= nil and on == ON.LOAD then late[#late + 1] = fn end
    return #asked[on]
end
function clear_callback() end
function fire(on, ...) for _, fn in ipairs(asked[on] or {}) do fn(...) end end
function register_option_bool(name, _, _, value) if options[name] == nil then options[name] = value end end
function register_option_button(_, _, _, fn) undo = fn end

-- the room, if there is one
inRoom, inRun, sent, takes = false, false, {}, {}
Network = { config = { autoSyncSave = autoSync or false }, lobbyPlayers = {}, slot = 0, awaitsHost = false, isServer = function() return false end }
function Network.isActive() return inRoom end
function Network.isHost() -- (as the real one: by the slot, as long as nothing has come that says who is there)
    if not inRoom then return false end
    return (Network.lobbyPlayers[1] or { slot = 1 }).slot == Network.slot
end
function Network.isInRun() return inRoom and inRun end
function Network.isWorldHost() return Network.isInRun() and worldHost == Network.slot end
roster, gone = {}, {}     -- the slots that are or were in the run, and those of them who have left it
InputSync = { inRoster = function(slot) return roster[slot] == true end, isGone = function(slot) return gone[slot] == true end }
floors, played = 0, 0     -- the how manieth screen of its run this game is on, and the frames that it has played there
function InputSync.position() return floors, played end
--- As the relay's lobby message says it, the room's host first.
function lobby(slot, started, ...)
    inRoom, Network.slot, Network.roomStarted, Network.lobbyPlayers = true, slot, started, {}
    for n, other in ipairs({ ... }) do Network.lobbyPlayers[n] = { slot = other } end
    Network.lobbyN = (Network.lobbyN or 0) + 1
end
--- As src/eventSync.lua takes the relay's word that a run begins, with this game in it or not.
startsAt = nil            -- { world, level, theme } of the camp's door by which it does. nil: the main exit
function begins_a_run(epoch, mine, atDoor, word, ...)
    local slots = {}
    for _, slot in ipairs({ ... }) do slots[tostring(slot)] = "somebody" end
    SaveShare.beforeRun(atDoor == true, epoch, word, slots, startsAt)
    inRun = mine
    if mine then
        Network.inputEpoch = epoch
        if comesToItsEnd ~= nil then comesToItsEnd() end -- (a screen that was loading: tests/test_whose_progress.py)
        SaveShare.atOurWarp()
    end
end
function Network.sendEvent(kind, payload) sent[#sent + 1] = { kind = kind, payload = payload } end
function Network.onEvent(kind, fn) takes[kind] = fn end
function Network.hostedScriptPacks() return ModHost.hostedPacks() end
function Network.enabledScriptPacks()
    local names = {}
    for line in files["Mods/Packs/load_order.txt"]:gmatch("[^\r\n]+") do
        if line:sub(1, 2) ~= "--" and line ~= PackDir() and files["Mods/Packs/" .. line .. "/main.lua"] ~= nil then
            names[#names + 1] = line
        end
    end
    return names
end

-- the game's own save, as text: "<what was reached> | shortcuts=3 characters=12 ..."
local OURS, THEIRS = PackPath("savegame.sav"), "savegame.sav"
local NEW = { shortcuts = 0, characters = 1, wins_normal = 0, deepest_area = 1, seeded_unlocked = false }
-- (These stay as they are, except where a test needs them. `tutorial_state`: 0 the first time in the camp, 1 the journal is taken, 2 the key is there,
-- 3 the main exit is unlocked, 4 somebody has gone through it.)
local RARE = { plays = 0, deaths = 0, score_total = 0, time_total = 0, tutorial_state = 4 }
for name, value in pairs(RARE) do NEW[name] = value end
savegame = {}
local text = files[files[OURS] ~= nil and OURS or THEIRS] or ""
if files[OURS] ~= nil and locked[OURS] == "all" then text = "unreadable" end
journal = text:match("^(.-) | ") or text ~= "" and text or "new"
for name, value in pairs(NEW) do
    local has = text:match(name .. "=(%w+)")
    if type(value) == "boolean" then savegame[name] = has == "true" else savegame[name] = tonumber(has or value) end
end
local names = {}
for name in pairs(NEW) do names[#names + 1] = name end
table.sort(names)
function memory()
    local out = {}
    for _, name in ipairs(names) do
        if savegame[name] ~= RARE[name] then
            out[#out + 1] = name .. "=" .. tostring(savegame[name])
        end
    end
    return journal .. " | " .. table.concat(out, " ")
end
saves = 0                 -- how often the game has written
function gameSaves()
    saves = saves + 1
    local path = files[OURS] ~= nil and OURS or THEIRS
    change("the game writes " .. path, function() files[path] = memory() end)
end

-- what a script gets at ON.LOAD and ON.SAVE from Playlunky: the one `save.dat` of its folder, which is ours
engineTexts = 0
function loadContext() return { load = function() engineTexts = engineTexts + 1 return files[PackPath("save.dat")] or "" end } end
local function saveContext()
    return { save = function(_, text) engineTexts = engineTexts + 1 files[PackPath("save.dat")] = text return true end }
end

function frame(ms)
    now = now + (ms or 16)
    fire(ON.GUIFRAME)
    local these = late
    if these ~= nil then late = {} end
    for _, fn in ipairs(these or {}) do fn(loadContext()) end
end
function save_progress() gameSaves() fire(ON.SAVE, saveContext()) end
function save_script() fire(ON.SAVE, saveContext()) return true end

reached = {}              -- what each mod has loaded or done since
given = {}                -- ...and what it was given last
built = {}                -- with what the floors were built

function firstUpdate()
    fire(ON.LOAD, loadContext())
    late = {}
end

--- What src/eventSync.lua does as a load begins (`first`) and as its floor is about to be built.
function begins(first)
    SaveShare.tend(true)
    if Network.isInRun() then House.hold(first) end
end

--- Another screen. `quick`: without a frame before the load, `silent`: without ON.PRE_LOAD_SCREEN.
function go(to, quick, silent)
    place.loading, place.screen_next = FADE.OUT, to
    fire(ON.SAVE, saveContext())
    for _ = 1, quick and 0 or 3 do frame() end
    place.loading = FADE.LOAD
    if not silent then
        begins(true)
        fire(ON.PRE_LOAD_SCREEN)
    end
    if to == SCREEN.LEVEL or to == SCREEN.CAMP or to == SCREEN.TRANSITION then
        begins()
        fire(ON.PRE_LEVEL_GENERATION)
        built[#built + 1] = savegame.shortcuts .. "/" .. savegame.characters
        floors, played = floors + 1, 0
    elseif to == SCREEN.DEATH then
        gameSaves()
    end
    place.screen, place.loading = to, FADE.IN
    fire(ON.SCREEN)
    for _ = 1, 3 do frame() end
    place.loading = FADE.NONE
    for _ = 1, 3 do frame() end
end
function load_death_screen() gameSaves() go(SCREEN.DEATH, true) end

--- Our tick in Playlunky's panel. It is taken away with a click, so the button was down in the frame before.
local whole = nil
function panel(on)
    if on then
        fire, begins = whole.fire, whole.begins
        return
    end
    mouse = true
    frame()
    fire(ON.SCRIPT_DISABLE)
    mouse, whole = false, { fire = fire, begins = begins }
    fire, begins = function() end, function() end
end
"""

#: A mod that keeps what is reached in it, as hdmod does (lib/save.lua).
KEEPS = r"""
meta = { name = "%(name)s", version = "%(version)s", author = "somebody" }
local NAME = "%(name)s"
set_callback(function(context)
    local text = context:load()
    given[NAME] = text
    reached[NAME] = text ~= "" and text or "a new game"
end, ON.LOAD)
set_callback(function(context)
    if reached[NAME] ~= nil then
        context:save(reached[NAME])
    end
end, ON.SAVE)
"""


#: ...and one that does it as the example in Overlunky's source (examples/save_load.lua).
CARELESS = r"""
meta = { name = "%(name)s", version = "%(version)s", author = "somebody" }
local NAME = "%(name)s"
reached[NAME] = "a new game"
set_callback(function(context) context:save(reached[NAME]) end, ON.SAVE)
set_callback(function(context)
    local text = context:load()
    given[NAME] = text
    if text ~= "" then
        reached[NAME] = text
    end
end, ON.LOAD)
"""


#: ...and one whose text has another order each time. A Lua table has none.
RESTLESS = r"""
meta = { name = "%(name)s", version = "%(version)s", author = "somebody" }
local NAME = "%(name)s"
set_callback(function(context)
    local text = context:load()
    given[NAME] = text
    reached[NAME] = text ~= "" and text:gsub(" in order %%d+$", "") or "a new game"
end, ON.LOAD)
set_callback(function(context)
    if reached[NAME] ~= nil then
        orders = (orders or 0) + 1
        context:save(reached[NAME] .. " in order " .. orders)
    end
end, ON.SAVE)
"""


def mod_text(name, keeps=True, version="1.0", way=KEEPS):
    if not keeps:
        return '-- a mod\nmeta = { version = "%s" }\n' % version
    return way % {"name": name, "version": version}


def game(who, **values):
    """The text of a `savegame.sav`."""
    fields = {"characters": 1, "deepest_area": 1, "seeded_unlocked": False, "shortcuts": 0, "wins_normal": 0, **values}
    return who + " | " + " ".join("%s=%s" % (key, str(value).lower() if isinstance(value, bool) else value)
                                  for key, value in sorted(fields.items()))


class Pc:
    """`keeps`: the mods that keep what is reached in them. `careless`: which of them take an empty text for no news. `restless`: whose text is
    never the same. `ways`: mod -> its script, for others. `on`: those that Playlunky runs by itself."""

    def __init__(self, *on, installed=(FILES, MORE, SCRIPT, OTHER), keeps=(FILES, MORE, SCRIPT), careless=(), restless=(), ways=None,
                 started=True):
        tree = {}
        self.ways = {**dict.fromkeys(careless, CARELESS), **dict.fromkeys(restless, RESTLESS), **(ways or {})}
        for name in installed:
            files = name not in SCRIPTS
            tree.update(pack(name, assets=files, converted=files))
            tree["Mods/Packs/%s/main.lua" % name] = mod_text(name, name in keeps, way=self.ways.get(name, KEEPS))
            if files:
                tree["Mods/Packs/%s/res/art.png" % name] = "a picture of " + name
        self.installed, self.keeps, self.runs = installed, keeps, False
        self.rt = runtime(load_order="".join(name + "\n" for name in on) + OWN + "\n", tree=tree)
        self.rt.execute(DISK)
        if started:
            self.start()

    # ------------------------------------------------------------ the game

    def start(self, stop=None, killed=False, late=None):
        """The game is closed wherever it is, or `killed`, and started again. `stop`: it is killed after so many changes of the disk.
        `late`: Modded Online is ticked in the main menu, and this is what the game has counted by then."""
        if self.runs and not killed and not self.killed:
            self.rt.execute("fire(ON.SCRIPT_DISABLE)")
        self.rt.execute("thaw()")
        if stop is not None:
            self.stop(stop)
        self.runs = True
        self.rt.execute(START)
        if late is not None:
            self.rt.execute("place.screen, place.screen_next = SCREEN.MENU, SCREEN.MENU")
            self.gets(**late)
        for text in MODULES:
            self.rt.execute(text)
        self.rt.execute(TAIL)
        self.rt.execute("firstUpdate()")
        self.frames(20)
        if late is None:
            self.go("TITLE")
        self.fine()

    def panel(self, on):
        """Modded Online is ticked or unticked in Playlunky's panel, while the game runs."""
        self.rt.eval("panel")(on)
        self.fine()

    def frames(self, count=40, ms=16):
        self.rt.eval("function(count, ms) for _ = 1, count do frame(ms) end end")(count, ms)
        self.fine()

    def go(self, screen, quick=False, silent=False):
        self.rt.eval("function(name, ...) go(SCREEN[name], ...) end")(screen, quick, silent)
        self.fine()

    def menu(self):
        """Into the main menu, and there for longer than the game may still be writing."""
        self.go("MENU")
        self.frames(20, 100)

    def fine(self):
        faults = list(self.rt.eval("faults").values())
        assert not faults, faults[0]
        assert self.rt.eval("engineTexts") == 0, "a mod was given our folder's one save.dat"

    def close(self):
        """As the notice asks for it: from the main menu."""
        self.menu()
        self.start()

    # ----------------------------------------------------------- the ticks

    def tick(self, name, on=True):
        self.rt.eval("function(name, on) options[PackSetup.optionKey(name)] = on end")(name, on)
        self.frames(40)

    def undo(self):
        self.rt.execute("undo()")
        self.frames(40)

    def ticks(self, *names):
        """These and no others, and the game is closed from the main menu and started again."""
        for name in self.installed:
            if name not in names:
                self.tick(name, False)
        for name in names:
            self.tick(name)
        self.close()

    # ------------------------------------------------------------ the mods

    def reach(self, name, what):
        """Something is reached in the mod, in a level, and it saves with the next change of the screen."""
        if self.rt.eval("place.screen ~= SCREEN.LEVEL"):
            self.go("LEVEL")
        self.rt.eval("function(name, what) assert(reached[name], name .. ' does not run'); reached[name] = what end")(name, what)
        self.go("TRANSITION")

    def reached(self, name):
        return self.rt.eval("function(name) return reached[name] end")(name)

    def given(self, name):
        return self.rt.eval("function(name) return given[name] end")(name)

    def plays(self, what, **values):
        """What the game itself keeps: something is reached, and somebody dies."""
        if self.rt.eval("place.screen ~= SCREEN.LEVEL"):
            self.go("LEVEL")
        self.gets(what, **values)
        self.go("DEATH")

    def gets(self, what=None, **values):
        if what is not None:
            self.rt.globals()["journal"] = what
        for name, value in values.items():
            self.rt.globals()["savegame"][name] = value

    @property
    def memory(self):
        return self.rt.eval("memory()")

    def value(self, name):
        return self.rt.globals()["savegame"][name]

    # ------------------------------------------------------------ the disk

    def file(self, path):
        return self.rt.eval("function(path) return files[path] end")(path)

    def put(self, path, what):
        self.rt.eval("function(path, what) files[path] = what end")(path, what)

    def ours(self, name):
        """A file of our folder."""
        return self.file(PLACE + name)

    def own(self, name, what=None, file="save.dat"):
        """The mod's own file, which it has when it is played without Modded Online."""
        path = "Mods/Packs/%s/%s" % (name, file)
        if what is not None:
            self.put(path, what)
        return self.file(path)

    def install(self, name, version, **files):
        """Another version of the mod comes in place of the one that is there, with these files besides its script."""
        base = "Mods/Packs/%s/" % name
        for path in [str(p) for p in self.rt.eval("files").keys()]:
            if path.startswith(base) and "/res/" not in path:
                self.put(path, None)
        self.put(base + "main.lua", mod_text(name, name in self.keeps, version, self.ways.get(name, KEEPS)))
        for file, what in files.items():
            self.put(base + file.replace("_", "."), what)

    def lock(self, path, how="all"):
        self.rt.eval("function(path, how) locked[path] = how end")(path, how)

    def unlock(self):
        self.rt.execute("locked, room = {}, nil")

    def full(self, bytes_left=0):
        self.rt.globals()["room"] = bytes_left

    def stop(self, after):
        """The game is killed after so many changes of the disk from now on."""
        self.rt.eval("function(n) changes, stopAt, trail = 0, n, {} end")(after)

    @property
    def killed(self):
        return bool(self.rt.eval("killed()"))

    @property
    def trail(self):
        return [str(v) for v in self.rt.eval("trail").values()]

    @property
    def disk(self):
        """Every file that has to do with what was reached: path -> text, with ~ for our folder."""
        out = {}
        for path in self.rt.eval("files").keys():
            path = str(path)
            if "save" in path.split("/")[-1] or "mo_own" in path:
                out[path.replace(PLACE, "~/")] = self.file(path)
        return dict(sorted(out.items()))

    @property
    def here(self):
        """The names of those in our folder."""
        return [path[2:] for path in self.disk if path.startswith("~/")]

    # ------------------------------------------------------- what the game says

    @property
    def restarts(self):
        return self.rt.eval("restarts")

    @property
    def hosted(self):
        return [str(v) for v in self.rt.eval("ModHost.hostedPacks()").values()]

    @property
    def said(self):
        return [str(v) for v in self.rt.eval("said").values()]

    @property
    def status(self):
        return self.rt.eval("SaveShare.status()")

    def sync(self):
        return self.rt.eval("SaveShare.syncToMod()")

    @property
    def borrowing(self):
        return bool(self.rt.eval("SaveShare.borrowing()"))


# ------------------------------------------------------------------- a room


class Room:
    """Several PCs in a room, and a relay that tells everybody everything in one order, the one who has said it as well. The first one has
    opened the room. A run is one in name: `run` begins and ends it, and what happens in it the test does itself."""

    def __init__(self, *pcs):
        self.pcs, self.running = [], []
        self.line = []      # what the relay has got and not passed on yet: (kind, payload, slot)
        self.deaf = set()   # whose line is cut off for now
        self.awaits = False # may somebody be back who had the room before?
        self.old = False    # a relay before 1.0.37. It does not say that, nor does it look closely at who says what
        self.world = None   # the slot of the run's world host
        self.began = set()  # the slots that are or were in the run
        self.arrivals, self.epoch = 0, 0    # epoch: which run it is, for the games that are in it
        self.whole, self.comes = None, {}   # what is said for the next run: who has the last word whole, and what of the next one has come
        for pc in pcs:
            pc.rt.execute("sent, inRun = {}, false")
            self.come(pc, talk=False)
        self.talk()

    def come(self, pc, slot=None, talk=True):
        """They are the last in the room, or as `back` has it."""
        taken = [other.slot for other in self.pcs]
        pc.slot = slot or next(n for n in range(1, 5) if n not in taken)
        self.arrives(pc)
        self.pcs.append(pc)
        self.lobby()
        if talk:
            self.talk()

    def back(self, pc, awaits=False):
        """...before everybody else: whoever has opened the room is back after a crash. Or the next one, and the first may still be (`awaits`)."""
        taken = [other.slot for other in self.pcs]
        pc.slot = next(n for n in range(1, 5) if n not in taken)
        self.arrives(pc)
        self.pcs.insert(0, pc)
        self.awaits = awaits
        self.lobby()
        self.talk()

    def arrives(self, pc):
        self.arrivals += 1
        pc.came, pc.base = self.arrivals, self.epoch

    def lobby(self):
        for pc in self.pcs:
            pc.rt.eval("lobby")(pc.slot, bool(self.running), *[other.slot for other in self.pcs])
            pc.rt.eval("function(...) for i, n in ipairs({ ... }) do Network.lobbyPlayers[i].n = n end end")(*[other.came for other in self.pcs])
            pc.rt.globals()["Network"]["awaitsHost"] = None if self.old else self.awaits

    @property
    def host(self):
        return self.pcs[0]

    def there(self):
        """Whose line is there."""
        return self.pcs

    def may_say(self, pc, kind, payload):
        """The relay passes on what the mods are on for the next run from whoever has the room, and for this one from its world host. And
        not if a run has begun since they have said it."""
        if kind not in ("savedata", "saveown") or self.old:
            return True
        if self.epoch > max(payload.get("e") or 0, pc.base):
            return False
        return bool(self.running) and pc.slot == self.world if payload.get("r") else pc is self.host

    def hears(self):
        """What the games have to say gets to the relay."""
        for pc in self.there():
            for n in range(1, int(pc.rt.eval("#sent")) + 1):
                kind, payload = pc.rt.eval("sent[%d].kind" % n), dict(pc.rt.eval("sent[%d].payload" % n))
                if self.may_say(pc, kind, payload):
                    self.notes(pc, kind, payload)
                    self.line.append((kind, payload, pc.slot))
            pc.rt.execute("sent = {}")

    def notes(self, pc, kind, payload):
        """Everybody who is there by the first part has all of it in the end."""
        if kind not in ("savedata", "saveown") or payload.get("r"):
            return
        if kind == "savedata":
            if payload["i"] == 1:
                self.comes[pc] = [payload["g"], self.arrivals, 0]
            comes = self.comes.get(pc, [None, 0, 0])
            if comes[0] != payload["g"] or payload["i"] != comes[2] + 1:
                return
            comes[2] += 1
        if kind == "saveown" or payload["i"] == payload["n"]:
            self.whole = self.arrivals if kind == "saveown" else comes[1]

    def counts(self):
        """A run begins. Does what was said last count for it? `running`: who is in it."""
        whole, self.whole, self.comes = self.whole, None, {}
        return None if self.old else int(whole is not None and all(pc.came <= whole for pc in self.running))

    def tells(self):
        """...and from there to every game."""
        line, self.line = self.line, []
        for kind, payload, slot in line:
            for pc in self.pcs:
                if pc not in self.deaf:
                    pc.rt.eval("function(kind, payload, slot) takes[kind](payload, slot) end")(kind, pc.rt.table_from(payload), slot)

    def talk(self, rounds=12, still=None):
        """Some frames, in which everything that is said comes to everybody. `still`: whose game has none meanwhile, because it loads something."""
        for _ in range(rounds):
            for pc in self.pcs:
                if pc is not still:
                    pc.frames(2)
            self.hears()
            self.tells()
        for pc in self.pcs:
            pc.fine()

    def word(self, asks=None):
        """Somebody is about to ask the relay for a run, the host if nobody else is named. Now they may."""
        for _ in range(400):
            if (asks or self.host).rt.eval("SaveShare.mayStart()"):
                return
            self.talk(1)
        raise AssertionError("the run does not start")

    def run(self, on=True, by=0, waits=True, only=None, asks=None, at=None):
        """A run begins as soon as whoever `asks` for it may start it, the host if nobody else is named, or it is over. Every floor of it is built
        from the save of one player (src/house.lua). Without `waits` it begins at once: what the host has said for it is lost, or comes later.
        `at`: by another door of the camp than the main exit, which leads to (world, level, theme)."""
        if not on:
            self.running = []
            for pc in self.pcs:
                pc.rt.globals()["inRun"] = False
            self.lobby()
            return
        if waits:
            self.word(asks)
        house = list(self.pcs[by].rt.eval("House.own()").values())
        self.running = list(only or self.pcs)
        self.world = self.host.slot if self.host in self.running else None
        self.began = set()
        self.epoch += 1
        self.at = at
        word = self.counts()
        for pc in self.pcs:
            self.by_that_door(pc)
            pc.rt.eval("begins_a_run")(self.epoch, pc in self.running, False, word, *[one.slot for one in self.running])
            if pc in self.running:
                pc.rt.eval("function(values) House.over() House.take(values) end")(pc.rt.table_from(house))
        self.roster()

    def by_that_door(self, pc):
        """The relay says it with the start of a run, and to whoever comes in later as well."""
        pc.rt.globals()["startsAt"] = pc.rt.table_from(self.at) if self.at else None

    def roster(self):
        """The world host is who it is until they are gone. Then it is the lowest slot."""
        slots = [one.slot for one in self.running]
        if self.world not in slots:
            self.world = min(slots)
        self.began.update(slots)
        for pc in self.pcs:
            pc.rt.eval("function(...) roster, gone = {}, {} for _, slot in ipairs({ ... }) do roster[slot], gone[slot] = true, true end end")(*self.began)
            pc.rt.eval("function(...) for _, slot in ipairs({ ... }) do gone[slot] = nil end end")(*slots)
            pc.rt.globals()["worldHost"] = self.world
        self.lobby()

    def door(self, pc, tries=1):
        """The run goes on through a door, and `pc` comes in there. `tries`: how many more they have if it does not work out."""
        first = next(one for one in self.running if one.slot == self.world)
        house = list(self.host.rt.eval("House.own()").values())
        pc.rt.globals()["Joins"] = pc.rt.table_from({"left": tries, "doors": pc.rt.table()})
        first.rt.execute("SaveShare.beforeJoin()")
        self.hears()
        self.tells()
        self.by_that_door(pc)
        pc.rt.eval("begins_a_run")(self.epoch, True, True)
        pc.rt.execute("Joins.arriveAt = floors + 1")    # (the next one that they load is the floor behind that door)
        pc.rt.eval("function(values) House.over() House.take(values) end")(pc.rt.table_from(house))
        self.running.append(pc)
        self.roster()

    def out(self, pc):
        """It did not work out with them: they are in the camp again, and the others play on."""
        self.running.remove(pc)
        pc.rt.globals()["inRun"] = False
        pc.go("CAMP")
        self.roster()

    def leave(self, pc, crash=False):
        """The others stay, and whoever has been there longest has the room. `crash`: they may be back in a moment."""
        self.awaits = crash and pc is self.host
        self.pcs.remove(pc)
        self.running = [one for one in self.running if one is not pc]
        if not crash:
            pc.rt.execute("SaveShare.restoreOwn(); inRoom, inRun, Network.lobbyPlayers = false, false, {}")
            pc.frames(2)
        if self.running:
            self.roster()
        elif self.pcs:
            self.lobby()
