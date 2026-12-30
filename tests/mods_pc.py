"""A player's PC, as far as it goes about the files of the mods: a Windows disk, Playlunky, and the game that is started on it again and
again. For tests/test_mod_files.py.

Real are src/packSetup.lua, src/setupUI.lua, src/modHost.lua and the end of main.lua. Made up are

- **the disk**. A file can have several names (hard links), and lives as long as one of them does. What a folder lists of a file, its size
  and time, is what it was when it was last written *under that name*: NTFS does it like that. Small and capital letters are the same.
- **`cmd`**, with the few commands that we use. Anything else is a fault of the test, so that nothing goes unnoticed.
- **Playlunky** (its mod_manager.cpp, mod_database.cpp and dds_conversion.cpp). As the game starts, and only then, it converts each new or
  changed picture of each pack that is switched on. It keeps a list of what it has done, and does not look if the result is still there.
- **the game** (Overlunky's texture.cpp, and Playlunky's Spelunky_RegisterGetImagePathFunc). It closes without a word when a script defines
  a picture that Playlunky has not converted. Whatever a script asks for by its path is looked for in the pack of the script that asks,
  which is ours for everything that is hosted.
"""

from __future__ import annotations

import pathlib
import posixpath
import re

import lupa

HERE = pathlib.Path(__file__).resolve().parent.parent


def source(name: str) -> str:
    return (HERE / name).read_text(encoding="utf-8")


MAIN = source("main.lua")
#: What main.lua does once every module is there.
TAIL = MAIN[MAIN.index('bootStep("setupUI: registering the mod picker")'):MAIN.index('bootStep("READY")')]
MODULES = [(name, source(name)) for name in ("src/json.lua", "src/skins.lua", "src/packSetup.lua", "src/setupUI.lua", "src/modHost.lua")]

OWN = "fyi.modded-online"
PACKS = "Mods/Packs/"
OURS = PACKS + OWN + "/"
MADE = PACKS + ".db/Mods/"
ROOT = "C:\\Games\\Spelunky 2\\"
PICTURES = ("bmp", "dib", "jpeg", "jpg", "jpe", "jp2", "png", "webp", "pbm", "pgm", "ppm", "sr", "ras", "tiff", "tif")


class File:
    """What the disk calls a file. Its names are only links to it."""

    def __init__(self, body, time):
        self.body, self.time = body, time


class Name:
    def __init__(self, path, file):
        self.path, self.file = path, file
        self.listed = (len(file.body), file.time)


def clean(path):
    """`a\\b/../c/` -> `a/c`"""
    out = []
    for part in str(path).replace("\\", "/").split("/"):
        if part == ".." and out and out[-1] != "..":
            out.pop()
        elif part not in ("", "."):
            out.append(part)
    return "/".join(out)


class Disk:
    def __init__(self):
        self.names, self.folders, self.clock = {}, {}, 0
        self.commands, self.locked = [], set()
        self.powershell, self.hardlinks = True, True
        self.breaks_off = None  # so much of a long list still arrives
        self.mkdir("Mods/Packs")

    # ------------------------------------------------------------- files

    def mkdir(self, path):
        parts = clean(path).split("/")
        for n in range(1, len(parts) + 1):
            self.folders.setdefault("/".join(parts[:n]).lower(), "/".join(parts[:n]))

    def write(self, path, body, new=False):
        """`new`: a new file under this name, whatever others the old one has. Otherwise all of them have what is written."""
        path = clean(path)
        self.clock += 1
        self.mkdir(path.rpartition("/")[0] or ".")
        known = self.names.get(path.lower())
        if known is None or new:
            self.names[path.lower()] = Name(path, File(body, self.clock))
        else:
            known.file.body, known.file.time = body, self.clock
            known.listed = (len(body), self.clock)

    def read(self, path):
        name = self.names.get(clean(path).lower())
        return None if name is None else name.file.body

    def remove(self, path):
        path = clean(path).lower()
        if path not in self.names or path in self.locked:
            return False
        del self.names[path]
        return True

    def below(self, path):
        """The names of all files below a folder."""
        base = clean(path).lower() + "/"
        return sorted((name for low, name in self.names.items() if low.startswith(base)), key=lambda name: name.path.lower())

    def rmtree(self, path):
        base = clean(path).lower()
        for name in self.below(base):
            self.remove(name.path)
        for low in [low for low in self.folders if low == base or low.startswith(base + "/")]:
            if not self.below(low):
                del self.folders[low]

    # --------------------------------------------------------------- cmd

    def shell(self, line):
        self.commands.append(line)
        assert line.endswith(" 2>&1"), line
        line = line[:-5]
        if line.startswith("powershell "):
            return self.mirror(line) if self.powershell else ""
        if len(line) > 8191:
            return "The command line is too long.\r\n"
        out = "".join(self.one(command) for command in re.split(r' & (?=(?:[^"]*"[^"]*")*[^"]*$)', line))
        return out if self.breaks_off is None or "for /r" not in line else out[:self.breaks_off]

    def one(self, command):
        said = "The system cannot find the file specified.\r\n"
        for pattern, does in self.COMMANDS:
            match = re.fullmatch(pattern, command)
            if match:
                out = does(self, *[clean(part) for part in match.groups()])
                return said if out is False else "".join(row + "\r\n" for row in out or ())
        raise AssertionError("this command is not known here: " + command)

    def folders_in(self, path):
        base = path.lower() + "/"
        return [name.rpartition("/")[2] for low, name in sorted(self.folders.items())
                if low.startswith(base) and "/" not in low[len(base):]]

    def list_folders(self, path):
        return self.folders_in(path) or ["File Not Found"] if path.lower() in self.folders else False

    def list_glob(self, path):
        folder, _, pattern = path.rpartition("/")
        rule = re.escape(pattern.lower()).replace(r"\*", ".*")
        found = [name.path.rpartition("/")[2] for low, name in sorted(self.names.items())
                 if low.rpartition("/")[0] == folder.lower() and re.fullmatch(rule, low.rpartition("/")[2])]
        return found or ["File Not Found"]

    def list_all(self, path):
        return [ROOT + name.path.replace("/", "\\") for name in self.below(path)] or ["File Not Found"]

    def list_stamps(self, path):
        return ["%d*12/27/2026 %02d:%02d*%s" % (name.listed[0], name.listed[1] // 60, name.listed[1] % 60,
                                                 ROOT + name.path.replace("/", "\\")) for name in self.below(path)]

    def is_there(self, path):
        return ["yes"] if path.lower() in self.folders else []

    def list_if_there(self, path, again):
        assert path == again
        return self.list_folders(path) if path.lower() in self.folders else []

    def make(self, path, again=None):
        if again is None and path.lower() in self.folders:
            return ["A subdirectory or file %s already exists." % path]
        self.mkdir(path)

    def link(self, new, old):
        if not self.hardlinks or new.lower() in self.names or old.lower() not in self.names \
                or new.rpartition("/")[0].lower() not in self.folders:
            return False
        self.names[new.lower()] = Name(new, self.names[old.lower()].file)

    def copy(self, old, new):
        if old.lower() not in self.names or new.rpartition("/")[0].lower() not in self.folders or new.lower() in self.locked:
            return False
        file = self.names[old.lower()].file
        self.names[new.lower()] = Name(new, File(file.body, file.time)) # (a copy has the time of what it was made from)

    def remove_empty(self, path):
        if self.below(path) or self.folders_in(path) or path.lower() not in self.folders:
            return ["The directory is not empty."]
        del self.folders[path.lower()]

    def nothing(self, path):
        return ["File Not Found"]

    COMMANDS = [
        (r'dir /b /ad "([^"]+)"', list_folders),
        (r'dir /b "([^"]+)"', list_glob),
        (r'dir /b /s /a-d "([^"]+)"', list_all),
        (r'dir /al "([^"]+)"', nothing),                      # (nobody makes junctions here)
        (r'\(for /r "([^"]+)" %i in \(\*\) do @echo %~zi\*%~ti\*%i\)', list_stamps),
        (r'echo that is all', lambda self: ["that is all "]),
        (r'if exist "([^"]+)\\" \(echo yes\)', is_there),
        (r'if exist "([^"]+)\\" dir /b /ad "([^"]+)"', list_if_there),
        (r'if not exist "([^"]+)\\" \(mkdir "([^"]+)"\)', make),
        (r'mkdir "([^"]+)"', make),
        (r'mklink /H "([^"]+)" "([^"]+)"', link),
        (r'copy /y "([^"]+)" "([^"]+)" >nul', copy),
        (r'rmdir "([^"]+)"', remove_empty),
        (r'rmdir /s /q "([^"]+)"', rmtree),
    ]

    def mirror(self, line):
        old = clean(re.search(r"Resolve-Path -LiteralPath '([^']+)'", line)[1])
        new = clean(re.search(r"\$d='([^']+)'", line)[1])
        self.mkdir(new)
        for name in self.below(old):
            to = new + name.path[len(old):]
            self.mkdir(to.rpartition("/")[0])
            self.link(to, name.path)
        return ""


class Closed(Exception):
    """The game has closed, without a word."""


START = r"""
io.open = function(path, mode)
    mode = mode or "r"
    if mode:sub(1, 1) == "r" then
        local body, at = disk_read(path), 1
        if body == nil then return nil, path .. ": No such file or directory", 2 end
        local function line()
            if at > #body then return nil end
            local stop = body:find("\n", at, true)
            local out = body:sub(at, stop and stop - 1)
            at = (stop or #body) + 1
            return out
        end
        return { read = function(_, what)
            if what == "*a" or what == "a" then
                local rest = body:sub(at)
                at = #body + 1
                return rest
            end
            return line()
        end, lines = function() return line end, close = function() return true end }
    end
    if not disk_may_write(path) then return nil, path .. ": No such file or directory", 2 end
    local out = {}
    return { write = function(self, ...) for _, text in ipairs({ ... }) do out[#out + 1] = text end return self end,
        close = function() disk_write(path, table.concat(out)) return true end }
end
io.lines = function(path) return assert(io.open(path)):lines() end
io.popen = function(line)
    local out = disk_shell(line)
    return { read = function() return out end, close = function() return true end }
end
os.remove = function(path)
    if disk_remove(path) then return true end
    return nil, tostring(path) .. ": No such file or directory", 2
end
-- Overlunky: relative to the pack of the script that asks. That is ours
io.open_mod = function(path, mode)
    if mode ~= nil and mode:sub(1, 1) ~= "r" then disk_folder_of(OURS .. path) end
    return io.open(OURS .. path, mode)
end
io.open_data = function(path, mode)
    if mode ~= nil and mode:sub(1, 1) ~= "r" then disk_folder_of(DATA .. path) end
    return io.open(DATA .. path, mode)
end
os.remove_mod = function(path) return os.remove(OURS .. path) end
os.remove_data = function(path) return os.remove(DATA .. path) end
opened = {}                                 -- what the game was asked to open, as it found it
local function opens(kind)
    return function(path)
        local body = disk_read(OURS .. path)
        opened[#opened + 1] = kind .. ": " .. tostring(body)
        if body ~= nil then return { path = path, body = body } end
    end
end
create_sound, load_bank, create_image, get_image_size, create_fmod_guid_map, create_image_crop =
    opens("sound"), opens("bank"), opens("image"), opens("size"), opens("guids"), opens("crop")
local kept = {}
local make = create_sound
create_sound = function(path) kept[path] = make(path) return kept[path] end
get_sound = function(path) return kept[path] end
get_bank = function(path) return kept[path] end
function list_dir(path) return disk_list(OURS, path or ".") end
function list_data_dir(path) return disk_list(DATA, path or ".") end

TextureDefinition = { new = function() return { texture_path = "", width = 1, height = 1, tile_width = 1, tile_height = 1,
    sub_image_offset_x = 0, sub_image_offset_y = 0 } end }
textures = {}                               -- number - 1000 -> { path, what is on it }
function define_texture(def)
    local path = MADE .. OWN .. "/" .. def.texture_path:gsub("%.[^./]*$", "") .. ".DDS"
    local body = disk_read(path)
    if body == nil then the_game_closes(path) end
    textures[#textures + 1] = { path = path, body = body }
    return 1000 + #textures
end
function get_texture_definition(id) return { texture_path = textures[id - 1000].path } end

ON = { GUIFRAME = 100, SCRIPT_DISABLE = 116 }
SCREEN = { MENU = 4 }
restarts, lines, faults = 0, {}, {}
function print(line) lines[#lines + 1] = tostring(line) end
function dbg() end
function errorf(fmt, ...) print("ERROR " .. fmt:format(...)) end
steps = {}
function bootStep(text) steps[#steps + 1] = text end
unfinished = nil
function SafeCall(name, fn, ...)
    local got = table.pack(xpcall(fn, debug.traceback, ...))
    if got[1] then return table.unpack(got, 2, got.n) end
    faults[#faults + 1] = name .. ": " .. tostring(got[2])
end
function PackDir() return OWN end
function PackPath(rest) return OURS .. rest end
NetMenuUI = { showRestartNotice = function() restarts = restarts + 1 end }
local asked = {}
function set_callback(fn, on) asked[#asked + 1] = { fn, on } return #asked end
function clear_callback() end
function fire(on) for _, one in ipairs(asked) do if one[2] == on then one[1]() end end end
function register_option_bool(name, _, _, value) if options[name] == nil then options[name] = value end end
function register_option_button(_, _, _, fn) undo = fn end
state = { screen = 4 }
Network = { isInRun = function() return in_run end, hostedScriptPacks = function() return ModHost.hostedPacks() end }
function Network.enabledScriptPacks() return switched_on() end
"""


class Pc:
    """`mods`: name -> { path in its folder: what is in the file }. `on`: those that Playlunky runs by itself."""

    def __init__(self, mods, *on, powershell=True, hardlinks=True):
        self.disk, self.options, self.closed = Disk(), {}, None
        self.disk.powershell, self.disk.hardlinks = powershell, hardlinks
        self.disk.write(OURS + "main.lua", "-- Modded Online")
        self.disk.write(OURS + "src/util.lua", "-- a file of ours")
        self.disk.write(PACKS + "load_order.txt", "".join("%s%s\n" % ("" if name in on else "--", name) for name in mods) + OWN + "\n")
        self.converted = []     # by Playlunky, in the last start
        self.asked = 0          # how often a restart was asked for in all
        for name, files in mods.items():
            for path, body in files.items():
                self.disk.write(PACKS + name + "/" + path, body)

    def switched_on(self):
        lines = (self.disk.read(PACKS + "load_order.txt") or "").split("\n")
        return [line.strip() for line in lines if line.strip() and not line.startswith("--")]

    # -------------------------------------------------------- the game starts

    def playlunky(self):
        self.converted = []
        for pack in self.switched_on():
            root, made = PACKS + pack + "/", MADE + pack + "/"
            known = dict(row.split("*", 1)[::-1] for row in (self.disk.read(made + "mod.db") or "").split("\n") if row)
            now, scripts = {}, 0
            for name in self.disk.below(root):
                path = name.path[len(root):]
                now[path] = str(name.file.time)     # (it opens the file to ask, so this is always the present one)
                scripts += path.lower().endswith("main.lua")
                if path.rpartition(".")[2].lower() in PICTURES and known.get(path) != now[path]:
                    self.disk.write(made + path.rpartition(".")[0] + ".DDS", "DDS of " + name.file.body)
                    self.converted.append(pack + ": " + path)
            assert scripts <= 1, "Playlunky would run a second main.lua of " + pack
            for path in set(known) - set(now):
                if path.rpartition(".")[2].lower() in PICTURES:
                    self.disk.remove(made + path.rpartition(".")[0] + ".DDS")
            self.disk.write(made + "mod.db", "".join("%s*%s\n" % (time, path) for path, time in now.items()))

    def start(self, in_run=False, frames=40):
        """The game is closed wherever it is, and started again. What a mod does as it is loaded is in `closed` if that ends the game."""
        self.playlunky()
        self.closed = None
        rt = self.rt = lupa.LuaRuntime(unpack_returned_tuples=True)
        disk, g = self.disk, rt.globals()

        def closes(path):
            self.closed = str(path)
            raise Closed(path)

        def listing(root, path):
            folder = clean(root + path)
            if folder.lower() not in disk.folders:
                return None
            here = [name.path for name in disk.below(folder) if "/" not in name.path[len(folder) + 1:]]
            inner = [folder + "/" + name for name in disk.folders_in(folder)]
            return rt.table(*[posixpath.relpath(one, clean(root)) + ("/" if one in inner else "") for one in here + inner])

        g.disk_read, g.disk_shell, g.disk_remove, g.disk_list = disk.read, disk.shell, disk.remove, listing
        g.disk_write = lambda path, body: disk.write(path, body)
        g.disk_may_write = lambda path: clean(path).rpartition("/")[0].lower() in disk.folders and clean(path).lower() not in disk.locked
        g.disk_folder_of = lambda path: disk.mkdir(clean(path).rpartition("/")[0])
        g.the_game_closes, g.in_run = closes, in_run
        g.switched_on = lambda: rt.table(*[name for name in self.switched_on() if name != OWN and disk.read(PACKS + name + "/main.lua")])
        g.OWN, g.OURS, g.MADE, g.DATA = OWN, OURS, MADE, "Mods/Data/" + OWN + "/"
        g.options = rt.table_from(self.options)
        rt.execute(START)
        for name, text in MODULES:
            rt.eval("function(text, name) assert(load(text, name))() end")(text, "@" + name)
        rt.execute(TAIL)
        self.frames(frames)
        faults = list(rt.eval("faults").values())
        if self.closed is None:
            assert not faults, faults[0]
        self.keep()
        return self

    def keep(self):
        self.options = {str(key): value for key, value in self.rt.eval("options").items()}

    def frames(self, count=40):
        self.rt.eval("function(count) for _ = 1, count do fire(ON.GUIFRAME) end end")(count)

    # ------------------------------------------------------------ the player

    def tick(self, name, on=True):
        self.rt.eval("function(name, on) options[PackSetup.optionKey(name)] = on end")(name, on)
        self.frames()
        self.keep()

    def undo(self):
        self.rt.execute("undo()")
        self.frames()
        self.keep()

    def update(self, name, files, gone=(), new=True):
        """The player gets another version of a mod. `new`: its files take the place of the old ones, as when a folder is unpacked anew.
        Otherwise they are written into them, as when one is copied over the other."""
        for path in gone:
            self.disk.remove(PACKS + name + "/" + path)
        for path, body in files.items():
            self.disk.write(PACKS + name + "/" + path, body, new=new)

    # ----------------------------------------------------------- how it looks

    @property
    def restarts(self):
        """How often this start of the game has asked for another one."""
        return self.rt.eval("restarts")

    @property
    def hosted(self):
        return sorted(str(name) for name in self.rt.eval("ModHost.hostedPacks()").values())

    @property
    def note(self):
        before = len(self.disk.commands)
        said = self.rt.eval("SetupUI.note()")
        assert len(self.disk.commands) == before, "the menu must not start a program each time that it opens"
        return said

    @property
    def said(self):
        return "\n".join(str(line) for line in self.rt.eval("lines").values())

    def of(self, mod, expression):
        """Something among a hosted mod's own globals."""
        return self.rt.eval("function(mod) return ModHost.envs[mod] end")(mod)[expression]

    def pictures(self, mod):
        """The pictures that the mod has defined: its path for each -> what the game shows. None: it was told that there is none."""
        shown = self.rt.eval("function(id) return textures[id - 1000] and textures[id - 1000].body end")
        return {str(path): shown(id) if id >= 0 else None for path, id in self.of(mod, "pictures").items()}

    def ours(self):
        """Every file in our folder that is not ours, by its path in there."""
        return [name.path[len(OURS):] for name in self.disk.below(OURS)
                if name.path[len(OURS):] not in ("main.lua", "src/util.lua")]

    def made(self):
        """What Playlunky has made for our folder."""
        root = MADE + OWN + "/"
        return [name.path[len(root):] for name in self.disk.below(root) if not name.path.endswith("mod.db")]
