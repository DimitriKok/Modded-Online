"""The archive that players get (tools/release.py): what is in it, what is not, and that the game loads it.

Run:  python -m pytest tests/test_release_archive.py -q
"""
from __future__ import annotations

import importlib.util
import pathlib
import re
import shutil
import subprocess
import zipfile

import lupa
import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
MODULES = re.findall(r'^    "src\.(\w+)",$', (ROOT / "main.lua").read_text(encoding="utf-8"), re.M)

spec = importlib.util.spec_from_file_location("release", ROOT / "tools" / "release.py")
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


def unpacked(root, tmp_path, version="2.0.0"):
    """The archive's files as text, by their names in the pack's folder."""
    with zipfile.ZipFile(release.build(root, version, tmp_path)) as z:
        assert z.testzip() is None
        folders = {name.split("/", 1)[0] for name in z.namelist()}
        assert folders == {"Modded Online"}
        return {name.split("/", 1)[1]: z.read(name).decode("utf-8") for name in z.namelist()}


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    return unpacked(ROOT, tmp_path_factory.mktemp("release"))


def test_everything_that_the_game_and_a_relay_need_is_in_it(files):
    assert len(MODULES) > 25 and {f"src/{name}.lua" for name in [*MODULES, "util"]} <= files.keys()
    installer = re.search(r"^FILES=\((.*)\)$", files["server/install.sh"], re.M).group(1).split()
    assert {f"server/{name}" for name in installer} <= files.keys()
    helpers = {name for name in re.findall(r'PackPathWin\("(server/\w+\.py)"\)', files["src/netCore.lua"])}
    assert helpers - files.keys() == {"server/fake_player.py"}  # (TEST PLAYERS, which a released build does not offer)


def test_nothing_of_this_machine_and_nothing_for_developers_is_in_it(tmp_path):
    here = tmp_path / "pack"
    shutil.copytree(ROOT, here, ignore=shutil.ignore_patterns(".git", "tests", "__pycache__"))
    theirs = ["config.json", "mo_player_id.txt", "mo_server_id.txt", "mo_server.on", "mo_host.on", "desync_log.txt", "crash_frame.txt",
              "save.dat", "save.dat.mo_of", "save.dat.a mod.mo_kept", "server/discord_config.json", "server/relay_log.txt", "server/server.out", "src/mo_part.on", "res/a.png",
              "Data/Levels/a.lvl"]
    for name in theirs:
        (here / name).parent.mkdir(parents=True, exist_ok=True)
        (here / name).write_text("x", encoding="utf-8")
    got = unpacked(here, tmp_path)
    assert not set(theirs) & got.keys()
    assert {name for name in got if not name.startswith(("src/", "server/"))} == {
        "main.lua", "README.md", "HOSTING.md", "SERVER_MODE.md"}
    assert all(re.fullmatch(r"src/\w+\.lua", name) for name in got if name.startswith("src/"))
    assert not [name for name in got if "test" in name and name != "server/load_test.py" or "fake" in name]


def test_it_is_a_released_build_and_differs_in_nothing_else(files):
    rt = lupa.LuaRuntime(unpack_returned_tuples=True)
    rt.execute(re.search(r"^meta = \{.*?^\}", files["main.lua"], re.M | re.S).group(0))
    rt.execute(files["src/util.lua"])
    assert rt.eval("meta.version") == "2.0.0" and rt.eval("IsRelease()") is True
    for name, text in files.items():
        ours = (ROOT / name).read_bytes().decode("utf-8").splitlines()
        theirs = text.splitlines()
        if name == "main.lua":
            odd = [(a, b) for a, b in zip(ours, theirs) if a != b]
            assert len(ours) == len(theirs) and [b for _, b in odd] == ['    version = "2.0.0",']
        elif name == "README.md":
            assert theirs == ours[:len(theirs)] and ours[len(theirs):][:2] == ["", "## For developers"]
        else:
            assert theirs == ours, name


@pytest.mark.parametrize("version", ["2.0.0-dev133", "2.0", "v2.0.0", "2.0.0 ", ""])
def test_only_a_plain_version_is_taken(tmp_path, version):
    with pytest.raises(SystemExit):
        release.build(ROOT, version, tmp_path)
    assert not list(tmp_path.iterdir())


def test_it_says_so_if_something_is_missing(tmp_path):
    here = tmp_path / "pack"
    shutil.copytree(ROOT, here, ignore=shutil.ignore_patterns(".git", "tests", "__pycache__"))
    (here / "server" / "intake.py").unlink()
    with pytest.raises(SystemExit, match="server/intake.py is missing"):
        release.build(here, "2.0.0", tmp_path)


def test_the_same_files_make_the_same_archive(tmp_path):
    (tmp_path / "a").mkdir(), (tmp_path / "b").mkdir()
    assert release.build(ROOT, "2.0.0", tmp_path / "a").read_bytes() == release.build(ROOT, "2.0.0", tmp_path / "b").read_bytes()


def test_a_checkout_on_windows_makes_the_same_archive(tmp_path):
    """git gives every line another end there, unless it is told not to."""
    here = tmp_path / "pack"
    shutil.copytree(ROOT, here, ignore=shutil.ignore_patterns(".git", "tests", "__pycache__"))
    for path in [here / name for name in release.names(here)]:
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    (tmp_path / "a").mkdir()
    assert release.build(here, "2.0.0", tmp_path).read_bytes() == release.build(ROOT, "2.0.0", tmp_path / "a").read_bytes()


def test_what_is_not_committed_is_noticed(tmp_path):
    here = tmp_path / "pack"
    shutil.copytree(ROOT, here, ignore=shutil.ignore_patterns(".git", "tests", "__pycache__"))
    assert release.changed(here) == []  # (no checkout at all: a folder out of a download)

    def git(*args):
        subprocess.run(["git", "-c", "user.name=x", "-c", "user.email=x@x", *args], cwd=here, check=True, capture_output=True)

    git("init", "-q")
    git("add", "."), git("commit", "-q", "-m", "x")
    assert release.changed(here) == []
    (here / "TESTING.md").write_text("changed, but not in the archive", encoding="utf-8")
    assert release.changed(here) == []
    (here / "src" / "chat.lua").write_text("-- changed", encoding="utf-8")
    (here / "src" / "new.lua").write_text("-- new", encoding="utf-8")
    assert [line[3:] for line in release.changed(here)] == ["src/chat.lua", "src/new.lua"]


# ------------------------------------------------------------------ what can be read in it


def anchor(heading):
    """What GitHub makes of a heading."""
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def test_every_link_leads_to_something_in_it(files):
    links = 0
    for name, text in files.items():
        if not name.endswith(".md"):
            continue
        for to in re.findall(r"\]\(([^)\s]+)\)", text):
            if to.startswith(("https://", "http://")):
                continue
            path, _, part = to.partition("#")
            target = (pathlib.PurePosixPath(name).parent / path).as_posix() if path else name
            assert target in files, f"{name}: {to}"
            if part:
                assert part in {anchor(h) for h in re.findall(r"^#+ (.*)$", files[target], re.M)}, f"{name}: {to}"
            links += 1
    assert links > 10


def test_nobodys_address_name_or_folder_is_in_it(files):
    """Comments quote logs of real rooms, which had such things in them."""
    official = re.search(r'local PUBLIC_HOST = "([^"]+)"', files["src/netCore.lua"]).group(1)
    known = re.compile(r"(?:0|10|127|255|192\.168|169\.254|172\.(?:1[6-9]|2\d|3[01])|192\.0\.2|198\.51\.100|203\.0\.113)\.|" + re.escape(official))
    for name, text in files.items():
        numbers = [a for a in re.findall(r"(?<![\w.])\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}(?![\w.]*\d)", text) if not known.match(a)]
        mails = [a for a in re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", text) if not a.startswith("ubuntu@YOUR.")]
        homes = [a for a in re.findall(r"(?:C:\\+Users\\+|/home/)[A-Za-z]\w*", text) if not re.search(r"(?:me|you|name|user|steamuser)$", a, re.I)]
        assert not numbers and not mails and not homes, (name, numbers, mails, homes)


# ------------------------------------------------------------------ the game loads it


ENGINE = r"""
printed, asked = {}, {}
-- something that answers to everything
local function anything(name)
    return setmetatable({}, {
        __index = function(t, key)
            if type(key) == "number" then return nil end
            local v = anything(name .. "." .. tostring(key)); rawset(t, key, v); return v
        end,
        __call = function() return anything(name .. "()") end, __tostring = function() return name end,
        __len = function() return 0 end, __pairs = function() return function() end end,
        __concat = function(a, b) return tostring(a) .. tostring(b) end,
        __bor = function() return 0 end, __band = function() return 0 end, __bnot = function() return 0 end,
    })
end
print = function(...)
    local said = table.pack(...)
    for i = 1, said.n do said[i] = tostring(said[i]) end
    printed[#printed + 1] = table.concat(said, " ")
end
io.popen, os.execute = function() end, function() end
get_ms, get_frame = function() return 0 end, function() return 0 end
local ids = 0
set_callback = function() ids = ids + 1; return ids end
clear_callback = function() end
options = {}
register_option_bool = function(key, _, _, value) options[key] = value end
MO_DEBUG = true -- (or what goes wrong is printed to nobody)
setmetatable(_G, { __index = function(_, name)
    if name:match("^MO_") or name:match("^%u%l+%u%l+$") then return nil end -- (ours: a switch, or a module that is not there yet)
    asked[name] = true
    local v = anything(name); rawset(_G, name, v); return v
end })
package.path = "Mods/Packs/Modded Online/?.lua"
"""


def boot(files, tmp_path, monkeypatch, without=()):
    """main.lua with all its modules, out of the unpacked archive: what it wrote into its log, and what it printed."""
    pack = tmp_path / "Mods" / "Packs" / "Modded Online"
    for name, text in files.items():
        if name not in without:
            (pack / name).parent.mkdir(parents=True, exist_ok=True)
            (pack / name).write_text(text, encoding="utf-8")
    (tmp_path / "Mods" / "Packs" / "load_order.txt").write_text("Modded Online\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    rt = lupa.LuaRuntime(unpack_returned_tuples=True)
    rt.execute(ENGINE)
    rt.eval("function(source) assert(load(source, '@Mods/Packs/Modded Online/main.lua'))() end")(files["main.lua"])
    return (tmp_path / "modded_online_boot.log").read_text(encoding="utf-8").splitlines(), list(rt.eval("printed").values()), rt


def test_the_game_loads_it_to_the_end(files, tmp_path, monkeypatch):
    steps, printed, rt = boot(files, tmp_path, monkeypatch)
    assert steps[0] == "Modded Online 2.0.0 boot" and steps[-1] == "READY"
    assert [s for s in steps if s.startswith("require src.")] == ["require src.util"] + [f"require src.{name}" for name in MODULES]
    assert "pack folder: Mods/Packs/Modded Online" in steps
    assert not [line for line in printed if "error" in line.lower() or "failed" in line or "PREVIOUS BOOT" in line], printed
    assert any("Modded Online 2.0.0 loaded" in line for line in printed)
    assert {"Network", "InputSync", "EventSync", "Joins", "NetMenuUI", "ModHost"} <= {str(k) for k in rt.globals().keys()}


def test_it_would_be_noticed_if_it_did_not(files, tmp_path, monkeypatch):
    _, printed, _ = boot(files, tmp_path, monkeypatch, without=("src/joins.lua",))
    assert any("ERROR] main/require src.joins failed" in line for line in printed), printed
