"""Tests for the mod-compatibility signature and the mismatch report.

A rejection used to read `Mods don't match the room (host runs: 1 scripts/199
files/19f26e1d)` and that was the whole story: two players with the same mod and
the same 199 files had no way to find out which of the four inputs to that digest
had actually moved. The signature is per-pack and field-wise now, and these lock
down that a rejection names the real difference.

Run:  python -m pytest tests/test_mod_signature.py -q
"""

from __future__ import annotations

import contextlib
import os
import pathlib
import re
import shutil
import tempfile

import lupa
import pytest

PACK = pathlib.Path(__file__).resolve().parent.parent


@contextlib.contextmanager
def sandbox():
    here = os.getcwd()
    path = tempfile.mkdtemp()
    try:
        yield pathlib.Path(path)
    finally:
        os.chdir(here)
        shutil.rmtree(path, ignore_errors=True)


ENV = """
meta = { version = "1.0.5" }
ON = { GUIFRAME = 1 }
function set_callback() end
function dbg() end
function dbgf() end
errors = {}
function errorf(fmt, ...) errors[#errors + 1] = string.format(fmt, ...) end
function SafeCall(_, fn, ...) return fn(...) end
function get_ms() return 0 end
function toast() end
released = false
function IsRelease() return released end
function PackDir() return "fyi.modded-online" end
function PackPath(rest) return "Mods/Packs/fyi.modded-online/" .. rest end
function PackPathWin(rest) return (PackPath(rest):gsub("/", "\\\\")) end
"""


def make_pack(root: pathlib.Path, name: str, files, marker="[ModdedOnline-DeterminismShim-v19]"):
    """A minimal script pack: main.lua carrying a shim marker, plus `files`."""
    packs = root / "Mods" / "Packs"
    (packs / name).mkdir(parents=True, exist_ok=True)
    (packs / name / "main.lua").write_text("-- %s\nlocal x = 1\n" % marker, encoding="utf-8")
    for rel in files:
        path = packs / name / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("return {}\n", encoding="utf-8")


def load_net_core(root: pathlib.Path, enabled, ticked=(), hosted=()):
    """`enabled` is load_order.txt, `ticked` the choice under Modded Online, `hosted` what of it runs."""
    os.chdir(root)
    packs = root / "Mods" / "Packs"
    packs.mkdir(parents=True, exist_ok=True)
    (packs / "load_order.txt").write_text("\n".join(enabled) + "\n", encoding="utf-8")
    lua = lupa.LuaRuntime(unpack_returned_tuples=True)
    lua.execute(ENV)

    def listing(command):
        """`dir /s /b "Mods\\Packs\\<name>\\*.lua"`, which this machine has no shell for."""
        asked = re.match(r'dir /s /b "Mods\\Packs\\([^"\\]+)\\\*\.lua"', command)
        found = sorted((packs / asked[1]).rglob("*.lua")) if asked else []
        return lua.table(*("C:\\Games\\Spelunky 2\\Mods\\Packs\\" + str(p.relative_to(packs)).replace("/", "\\")
                           for p in found))

    lua.eval("""function(listing)
        io.popen = function(command)
            local lines, n = listing(command), 0
            return { lines = function() return function() n = n + 1; return lines[n] end end,
                     read = function() return "" end, close = function() end }
        end
    end""")(listing)
    lua.execute((PACK / "src" / "json.lua").read_text(encoding="utf-8"))
    lua.execute((PACK / "src" / "netCore.lua").read_text(encoding="utf-8"))
    lua.globals().PackSetup = lua.eval("function(t) return { selection = function() return t end } end")(lua.table(*ticked))
    lua.globals().ModHost = lua.eval("function(t) return { hostedPacks = function() return t end } end")(lua.table(*hosted))
    return lua


def signature(lua) -> str:
    return lua.eval("Network.modSignature()")


def describe(lua, theirs):
    """What the menu says, and all of it. The first is what to do first."""
    short, detail = lua.eval("Network.describeModMismatch")(theirs)
    detail = [str(line) for line in detail.values()]
    assert short == detail[0]
    return short, detail


def test_signature_is_per_pack_and_readable():
    with sandbox() as root:
        make_pack(root, "fyi.hdmod", ["lib/a.lua", "lib/b.lua"])
        lua = load_net_core(root, ["fyi.hdmod", "fyi.modded-online"])
        name, files, hashed, how = signature(lua).split(":")
        assert (name, files, len(hashed), how) == ("fyi.hdmod", "3", 8, "v19")
        _, detail = describe(lua, "1.0.5 + other:1:00000000:v19")
        assert len(detail) == 2 and "'fyi.hdmod'" in detail[0] and "'other'" in detail[1]


# ------------------------------------------------------------- what the player is told
#
# Until dev132 all of it was about load_order.txt: "enable it in load_order.txt" for a mod that somebody had
# forgotten to tick. Whoever did that ran the mod by itself, which no room takes either.

MOD = "Some Mod 2.5"
FILES = ["lib/a.lua", "lib/b.lua"]
TICK = "tick it under Modded Online in Playlunky's options and restart the game."


def entry_of(how, name=MOD, files=FILES):
    """What a game says of itself that has this mod `hosted`, or by itself (`none`, or with an old block)."""
    with sandbox() as root:
        make_pack(root, name, files, marker="a mod" if how in ("none", "hosted") else
                  "[ModdedOnline-DeterminismShim-%s]" % how)
        lua = load_net_core(root, ["fyi.modded-online"] if how == "hosted" else [name, "fyi.modded-online"],
                            hosted=[name] if how == "hosted" else [])
        said = signature(lua)
        assert said.endswith(":" + how), said
        return said


def told(room, how, installed=True, ticked=False):
    """The menu's text for a player with the mod `how` ("off": it is there and does not run)."""
    with sandbox() as root:
        if installed:
            make_pack(root, MOD, FILES, marker="a mod" if how in ("off", "none", "hosted") else
                      "[ModdedOnline-DeterminismShim-%s]" % how)
        by_itself = how not in ("off", "hosted")
        lua = load_net_core(root, [MOD] * by_itself + ["fyi.modded-online"], ticked=[MOD] * ticked,
                            hosted=[MOD] * (how == "hosted"))
        short, detail = describe(lua, "1.0.5 + " + room)
        assert len(detail) == 1, detail
        assert "load_order" not in short and len(short) < 200, short
        return short


def test_a_mod_that_somebody_forgot_to_tick():
    assert told(entry_of("hosted"), "off") == "The room plays '%s'. To play along, %s" % (MOD, TICK)


def test_a_mod_that_is_ticked_and_does_not_run_yet():
    assert told(entry_of("hosted"), "off", ticked=True) == (
        "The room plays '%s'. It is ticked here, but does not run yet. Restart the game." % MOD)


def test_a_mod_that_is_not_installed():
    assert told(entry_of("hosted"), "off", installed=False) == (
        "The room plays '%s', which is not in your Mods/Packs. Install it, %s" % (MOD, TICK))


def test_a_mod_that_runs_by_itself_here():
    assert told(entry_of("hosted"), "none") == "'%s' runs by itself here. T%s" % (MOD, TICK[1:])
    assert told(entry_of("hosted"), "none", ticked=True) == (  # switched on again after it was ticked
        "'%s' runs by itself here. Switch it off in Modlunky and restart the game." % MOD)


@pytest.mark.parametrize("room, how", [("none", "hosted"), ("none", "off"), ("v19", "off"), ("v19", "hosted")])
def test_a_mod_that_runs_by_itself_in_the_room(room, how):
    """Then nobody is helped if we do the same."""
    assert told(entry_of(room), how) == (
        "'%s' runs by itself in the room. Its host has to %s" % (MOD, TICK))


@pytest.mark.parametrize("room, how", [("v19", "none"), ("none", "v19"), ("v19+optv1", "v19")])
def test_a_mod_that_the_first_modded_online_changed_somewhere(room, how):
    entry = entry_of("v19").replace(":v19", ":" + room) if "+" in room else entry_of(room)
    assert told(entry, how) == ("'%s' was changed by the first Modded Online, here or in the room. Install it again,"
                                " %s" % (MOD, TICK.replace(" in Playlunky's options", "")))


def test_a_mod_that_the_room_plays_without():
    """The friend may have forgotten it, or we."""
    assert told("no script mods", "hosted") == (
        "The room plays without '%s'. Its host has to tick it too, or you take your tick away. Then restart the"
        " game." % MOD)
    assert told("no script mods", "none") == (
        "The room plays without '%s', and here it runs by itself. Switch it off in Modlunky and restart the"
        " game." % MOD)


def test_another_version_and_other_files():
    assert told(entry_of("hosted", files=FILES + ["lib/c.lua"]), "hosted") == (
        "'%s' is another version than the room's: 3 .lua files here, 4 there. All need the same one." % MOD)
    assert told(entry_of("hosted", files=["lib/a.lua", "lib/z.lua"]), "hosted") == (
        "'%s' has other files than the room's. All of you, install it again from the same download." % MOD)


def test_the_same_mod_in_a_folder_of_another_name():
    assert told(entry_of("hosted", name="fyi.some-mod"), "hosted") == (
        "'%s' is called 'fyi.some-mod' in the room. Give its folder in Mods/Packs that name, tick it again and"
        " restart the game." % MOD)


@pytest.mark.parametrize("name", ["../../secret", "..", "a/b", "C:\\x", "x\ty"])
def test_no_file_is_looked_for_under_a_name_that_is_none(name):
    """The room's list of mods is what somebody else's game said."""
    with sandbox() as root:
        lua = load_net_core(root, ["fyi.modded-online"])
        lua.execute("local open = io.open; asked = {}; io.open = function(p, m) asked[#asked + 1] = p; return open(p, m) end")
        short, _ = describe(lua, "1.0.5 + %s:3:deadbeef:hosted" % name)
        assert "which is not in your Mods/Packs" in short
        assert not [p for p in lua.eval("asked").values() if name in str(p)]


def test_reports_a_differently_named_folder_as_a_rename():
    """Same mod, same files, different folder name — the case that produced the
    'same 199 files, different hash' report."""
    with sandbox() as root:
        make_pack(root, "fyi.hdmod", ["lib/a.lua", "lib/b.lua"])
        lua = load_net_core(root, ["fyi.hdmod", "fyi.modded-online"])
        # the room's entry: same file count and hash, different folder name
        entry = signature(lua)
        name, rest = entry.split(":", 1)
        theirs = "1.0.5 + HDmod-1.3.1:" + rest
        short, detail = describe(lua, theirs)
        assert len(detail) == 1 and "'fyi.hdmod' is called 'HDmod-1.3.1' in the room" in short


def test_reports_a_different_mod_version_by_file_count():
    with sandbox() as root:
        make_pack(root, "fyi.hdmod", ["lib/a.lua", "lib/b.lua"])
        lua = load_net_core(root, ["fyi.hdmod", "fyi.modded-online"])
        short, detail = describe(lua, "1.0.5 + fyi.hdmod:57:deadbeef:v19")
        assert len(detail) == 1 and "another version" in short and "3 .lua files here, 57 there" in short


def test_reports_an_extra_and_a_missing_pack():
    with sandbox() as root:
        make_pack(root, "fyi.hdmod", ["lib/a.lua"])
        lua = load_net_core(root, ["fyi.hdmod", "fyi.modded-online"])
        short, detail = describe(lua, "1.0.5 + fyi.randomizer:9:0badf00d:v19")
        assert len(detail) == 2
        assert "plays without 'fyi.hdmod'" in detail[0] and "'fyi.randomizer' runs by itself in the room" in detail[1]


def test_reports_a_modded_online_version_difference_first():
    with sandbox() as root:
        make_pack(root, "fyi.hdmod", ["lib/a.lua"])
        lua = load_net_core(root, ["fyi.hdmod", "fyi.modded-online"])
        short, detail = describe(lua, "1.0.4 + fyi.hdmod:1:00000000:v19")
        assert detail == ["You have Modded Online 1.0.5, the room has 1.0.4. All need the same one."]


def test_same_files_different_contents_is_not_called_a_rename():
    with sandbox() as root:
        make_pack(root, "fyi.hdmod", ["lib/a.lua", "lib/b.lua"])
        lua = load_net_core(root, ["fyi.hdmod", "fyi.modded-online"])
        mine = signature(lua)
        name, files, _hash, shim = mine.split(":")
        short, detail = describe(lua, "1.0.5 + %s:%s:aaaaaaaa:%s" % (name, files, shim))
        assert len(detail) == 1 and "has other files than the room's" in short


def test_our_own_pack_is_never_in_the_signature():
    with sandbox() as root:
        make_pack(root, "fyi.hdmod", ["lib/a.lua"])
        make_pack(root, "fyi.modded-online", ["src/netCore.lua"])
        lua = load_net_core(root, ["fyi.hdmod", "fyi.modded-online"])
        assert "fyi.modded-online" not in signature(lua)


# ------------------------------------------------------------- what the log says of a mod's progress and settings
#
# `packsave=` and `packopts=` at the head of a desync log. Two of them side by side show whether both players were on the same. Until dev132
# the hosted mods, which are the point of it, were not in there under their own names.


def headers(here=None, own=None, runs="hosted"):
    """...of a game with this mod. `here`: what it has reached under Modded Online. `own`: what is in its own folder."""
    with sandbox() as root:
        make_pack(root, MOD, FILES, marker="a mod")
        if own is not None:
            (root / "Mods" / "Packs" / MOD / "save.dat").write_text(own, encoding="utf-8")
        hosted = runs == "hosted"
        lua = load_net_core(root, ["fyi.modded-online"] if hosted else [MOD, "fyi.modded-online"], hosted=[MOD] if hosted else [])
        lua.globals().SaveShare = lua.eval(
            "function(mod, text) return { textOf = function(name) return name == mod and text or nil end } end")(MOD, here)
        return lua.eval("Network.packSaveHashes()"), lua.eval("Network.packOptionHashes()")


HERE = '{"unlocked":{"b":2,"a":[1,2,3]},"options":{"hard":true,"rooms":4}}'


def test_the_log_has_what_a_hosted_mod_plays_on():
    saves, options = headers(HERE, own='{"unlocked":{},"options":{"hard":false}}')
    assert re.fullmatch(re.escape(MOD) + "=[0-9a-f]{8}", saves)
    assert re.fullmatch(re.escape(MOD) + "=2 opts/[0-9a-f]{8}", options)
    assert (saves, options) == headers(HERE), "it goes by what is in the mod's own folder"


def test_the_same_progress_has_one_hash_in_any_order():
    assert headers('{"options":{"rooms":4,"hard":true},"unlocked":{"a":[1,2,3],"b":2}}') == headers(HERE)


@pytest.mark.parametrize("other, which", [
    ('{"unlocked":{"b":3,"a":[1,2,3]},"options":{"hard":true,"rooms":4}}', (True, False)),        # they have reached something else
    ('{"unlocked":{"b":2,"a":[1,3,2]},"options":{"hard":true,"rooms":4}}', (True, False)),
    ('{"unlocked":{"b":2,"a":[1,2,3]},"options":{"hard":true,"rooms":5}}', (True, True)),         # they have other settings
    ('{"unlocked":{"b":2,"a":[1,2,3]},"options":{"hard":true,"rooms":4,"mo_x":1}}', (True, False)),  # (a tick of ours is no setting of the mod)
])
def test_other_progress_and_other_settings_have_another_one(other, which):
    assert tuple(a != b for a, b in zip(headers(HERE), headers(other))) == which


def test_a_mod_that_keeps_nothing_here_and_one_that_runs_by_itself():
    assert headers() == ("none", "none")
    assert headers(own=HERE, runs="by itself") == headers(own=HERE) == headers(HERE)
    assert headers("no JSON at all") == ("none", "none")


def test_folder_name_is_not_baked_into_the_file_hash():
    """Two installs of one mod under different names must produce the same hash,
    which is what makes the rename detection above possible at all."""
    hashes = []
    for name in ["fyi.hdmod", "HDmod-1.3.1"]:
        with sandbox() as root:
            make_pack(root, name, ["lib/a.lua", "lib/sub/b.lua"])
            lua = load_net_core(root, [name, "fyi.modded-online"])
            hashes.append(signature(lua).split(":")[2])
    assert hashes[0] == hashes[1]
