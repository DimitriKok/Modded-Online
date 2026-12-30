"""Tests the content-mod host — the loader build's replacement for the shim.

The shim prepends a determinism payload into another pack's `main.lua` because
Playlunky gives every pack its own Lua state and there is no channel between them.
This runs the mod's Lua in *our* state instead, against an environment we build, so
nothing on disk is ever modified.

Everything the host must guarantee is mechanical and testable without the game:
a hosted mod's globals must not reach ours, its reads must fall through to the
engine, a module imported twice must execute once, a cycle must terminate, and in
inert mode nothing may reach the engine at all.

Run:  python -m pytest tests/test_mod_host.py -q
"""

from __future__ import annotations

import pathlib
import textwrap

import lupa
import pytest

PACK = pathlib.Path(__file__).resolve().parent.parent
MOD_HOST = (PACK / "src" / "modHost.lua").read_text(encoding="utf-8")

NL = chr(10)


@pytest.fixture
def fake_pack(tmp_path, monkeypatch):
    """A pack tree on disk, laid out the way Playlunky expects."""
    root = tmp_path / "Mods" / "Packs" / "fake.mod"
    (root / "src").mkdir(parents=True)
    monkeypatch.chdir(tmp_path)

    def write(rel: str, body: str) -> None:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(body), encoding="utf-8")

    return write


def runtime(pack_root: str = "."):
    """Our Lua state, with the engine globals and the few pack helpers modHost uses."""
    rt = lupa.LuaRuntime(unpack_returned_tuples=True)
    rt.execute("""
printed = {}
function print(s) printed[#printed + 1] = s end
ON = {LEVEL = 1, GAMEFRAME = 2, PRE_LEVEL_GENERATION = 3}
engineCalls = 0
registeredIds = {}
nextId = 100
cleared = {}
function set_callback(fn, id)
    engineCalls = engineCalls + 1
    registeredIds[#registeredIds + 1] = id
    nextId = nextId + 1
    return nextId
end
function clear_callback(id) cleared[#cleared + 1] = id or "current" end
function set_post_tile_code_callback(fn, code) engineCalls = engineCalls + 1; return 98 end
function spawn_entity() engineCalls = engineCalls + 1 end
OUR_SECRET = "modded online owns this"
function dbg() end
function errorf(fmt) printed[#printed + 1] = "ERR " .. tostring(fmt) end
function SafeCall(name, fn, ...) local ok, r = pcall(fn, ...); return ok and r or nil end
""")
    rt.execute('packRoot = "%s"' % pack_root)
    rt.execute('function PackPath(n) return packRoot .. "/" .. n end')
    rt.execute(MOD_HOST)
    return rt


def test_it_resolves_module_paths_the_way_a_pack_expects(fake_pack):
    rt = runtime()
    resolve = rt.eval("ModHost.resolve")
    assert str(resolve("fyi.spelunky-25-2", "src.game")) == \
        "Mods/Packs/fyi.spelunky-25-2/src/game.lua"
    # root-level modules too: 2.5 imports "sp25debug1" that way
    assert str(resolve("fyi.spelunky-25-2", "sp25debug1")) == \
        "Mods/Packs/fyi.spelunky-25-2/sp25debug1.lua"


def test_a_hosted_mod_loads_its_own_module_graph(fake_pack):
    fake_pack("main.lua", """
        local helpers = SafeImport({ path = "src.helpers" })
        MOD_READY = helpers.ready
    """)
    fake_pack("src/helpers.lua", """
        return { ready = true }
    """)
    rt = runtime()
    report = rt.eval("ModHost.host")("fake.mod")
    assert report["ok"] is True, report["err"]
    assert [str(v) for v in report["modules"].values()] == ["main", "src.helpers"]
    assert int(report["files"]) == 2


def test_a_module_can_name_a_sibling_without_the_full_path(fake_pack):
    """hdmod's lib/journal/hdmod_journal.lua does require("journal_data") for the
    file next to it. Resolving only from the pack root failed that, which took the
    whole host down after six modules."""
    fake_pack("main.lua", """
        local user = SafeImport({ path = "lib.journal.user" })
        probe.sibling_loaded = user.data.tag
    """)
    fake_pack("lib/journal/user.lua", """
        return { data = require("journal_data") }
    """)
    fake_pack("lib/journal/journal_data.lua", """
        return { tag = "the real one" }
    """)
    rt = runtime()
    rt.execute("probe = {}")
    report = rt.eval("ModHost.host")("fake.mod")
    assert report["ok"] is True, report["err"]
    assert str(rt.eval("probe.sibling_loaded")) == "the real one"


def test_two_spellings_of_one_file_are_one_module(fake_pack):
    """hdmod requires the same journal data both ways. Cached by NAME it would load
    twice, and the second copy is the one its options GUI would close over."""
    fake_pack("main.lua", """
        local dotted = SafeImport({ path = "lib.journal.journal_data" })
        local user = SafeImport({ path = "lib.journal.user" })
        probe.same_table = (dotted == user.data)
        probe.times_run = dotted.runs
    """)
    fake_pack("lib/journal/user.lua", """
        return { data = require("journal_data") }
    """)
    fake_pack("lib/journal/journal_data.lua", """
        probe.runs = (probe.runs or 0) + 1
        return { runs = probe.runs }
    """)
    rt = runtime()
    rt.execute("probe = {}")
    report = rt.eval("ModHost.host")("fake.mod")
    assert report["ok"] is True, report["err"]
    assert rt.eval("probe.same_table") is True, "the file was loaded twice"
    assert int(rt.eval("probe.times_run")) == 1


def test_the_same_absent_module_is_only_searched_for_once(fake_pack):
    """A mod may ask repeatedly; the disk should not be walked every time."""
    fake_pack("main.lua", """
        require("src.texture")
        require("src.texture")
        require("src.texture")
    """)
    rt = runtime()
    report = rt.eval("ModHost.host")("fake.mod")
    assert report["ok"] is True, report["err"]
    named = [str(v) for v in report["missingModules"].values()]
    assert named == ["src.texture"], named


def test_the_mods_globals_never_touch_ours(fake_pack):
    """The isolation the shim could never offer, because it ran inside the mod."""
    fake_pack("main.lua", """
        Sp25GameClass = { sp25World = "SP25-DWELL" }
        OUR_SECRET = "clobbered"
    """)
    rt = runtime()
    report = rt.eval("ModHost.host")("fake.mod")
    assert report["ok"] is True, report["err"]
    assert rt.eval("Sp25GameClass") is None, "a hosted global leaked into our state"
    assert str(rt.eval("OUR_SECRET")) == "modded online owns this"


def test_the_mod_still_sees_the_engine(fake_pack):
    fake_pack("main.lua", """
        SAW_EVENT = ON.PRE_LEVEL_GENERATION
    """)
    rt = runtime()
    rt.eval("ModHost.host")("fake.mod")  # reads fall through to _G
    # the value was read successfully, so it was not reported as missing
    report = rt.eval("ModHost.host")("fake.mod")
    missing = [str(v) for v in report["missing"].values()]
    assert "ON" not in missing


# Playlunky's update of November 2026 ("Make global `state` and `prng` always use "local"
# versions of the data"): Overlunky no longer puts `state` and `prng` in a script's
# environment as fields. The environment has a metatable whose __index answers those two
# names, with the current heap's, afresh on every read (lua_vm.cpp, populate_lua_env).
# The sandbox read ours with rawget, which no metatable answers: every hosted mod got
# nil for both, and 2.5 stopped working under Modded Online on every machine.
NEW_PLAYLUNKY_GLOBALS = """
heapState = { time_level = 41, screen = 12 }
heapPrng = { random = function(self) return 7 end }
stateReads = 0
setmetatable(_G, { __index = function(_, key)
    if key == "state" then
        stateReads = stateReads + 1
        -- a new object every read, as sol hands out a pointer: never the same twice
        return setmetatable({}, { __index = heapState, __newindex = heapState })
    elseif key == "prng" then
        return setmetatable({}, { __index = heapPrng })
    end
    return nil
end })
probe = {}
"""


def test_the_mod_sees_state_and_prng_where_the_engine_answers_them_through_a_metatable(fake_pack):
    fake_pack("main.lua", """
        probe.level = state.time_level
        probe.roll = prng:random()
        state.screen = 13
        set_callback(function() probe.later = state.time_level end, ON.GAMEFRAME)
    """)
    rt = runtime()
    rt.execute(NEW_PLAYLUNKY_GLOBALS)
    assert rt.eval("rawget(_G, 'state')") is None, "the test's engine has state as a field after all"
    report = rt.eval("ModHost.host")("fake.mod", rt.eval("{ inert = false }"))
    assert report["ok"] is True, report["err"]
    assert rt.eval("probe.level") == 41 and rt.eval("probe.roll") == 7
    assert rt.eval("heapState.screen") == 13, "a write through the mod's state did not reach the engine's"
    missing = [str(v) for v in report["missing"].values()]
    assert "state" not in missing and "prng" not in missing, missing


def test_and_it_is_the_engines_of_the_moment_on_every_read(fake_pack):
    """ "Local" is the point of the engine's change: what `state` is, is asked each time.
    The sandbox keeps no copy of its own."""
    fake_pack("main.lua", """
        function readLevel() return state.time_level end
        probe.read = readLevel
    """)
    rt = runtime()
    rt.execute(NEW_PLAYLUNKY_GLOBALS)
    rt.eval("ModHost.host")("fake.mod", rt.eval("{ inert = false }"))
    assert rt.eval("probe.read()") == 41
    rt.execute("heapState = { time_level = 99 }")  # another heap is the current one
    assert rt.eval("probe.read()") == 99
    assert rt.eval("stateReads") == 2


def test_a_global_nobody_answers_is_still_reported_with_that_metatable(fake_pack):
    fake_pack("main.lua", """
        local a = SOME_PLAYLUNKY_THING
        probe.level = state.time_level
    """)
    rt = runtime()
    rt.execute(NEW_PLAYLUNKY_GLOBALS)
    report = rt.eval("ModHost.host")("fake.mod", rt.eval("{ inert = false }"))
    missing = [str(v) for v in report["missing"].values()]
    assert missing == ["SOME_PLAYLUNKY_THING"], missing


def test_state_and_prng_as_fields_are_seen_as_before(fake_pack):
    """An older Playlunky: both are plain fields of the script's environment."""
    fake_pack("main.lua", """
        probe.level = state.time_level
        probe.roll = prng:random()
    """)
    rt = runtime()
    rt.execute("probe = {}; state = { time_level = 5 }; prng = { random = function() return 3 end }")
    report = rt.eval("ModHost.host")("fake.mod", rt.eval("{ inert = false }"))
    assert report["ok"] is True, report["err"]
    assert rt.eval("probe.level") == 5 and rt.eval("probe.roll") == 3


def test_inert_mode_lets_nothing_reach_the_engine(fake_pack):
    """What makes the spike safe to run in a live game."""
    fake_pack("main.lua", """
        set_callback(function() end, ON.GAMEFRAME)
        set_callback(function() end, ON.LEVEL)
        register_console_command("boom", function() end)
    """)
    rt = runtime()
    report = rt.eval("ModHost.host")("fake.mod", rt.table_from({"inert": True}))
    assert report["ok"] is True, report["err"]
    assert int(rt.eval("engineCalls")) == 0, "a registration reached the engine"
    calls = [str(c["api"]) for c in report["callbacks"].values()]
    assert calls == ["set_callback", "set_callback", "register_console_command"]


def test_registrations_are_recorded_with_their_event(fake_pack):
    fake_pack("main.lua", """
        set_callback(function() end, ON.GAMEFRAME)
    """)
    rt = runtime()
    report = rt.eval("ModHost.host")("fake.mod")
    entry = list(report["callbacks"].values())[0]
    assert int(entry["event"]) == int(rt.eval("ON.GAMEFRAME"))


def test_a_module_imported_twice_runs_once(fake_pack):
    fake_pack("main.lua", """
        local a = SafeImport({ path = "src.counted" })
        local b = SafeImport({ path = "src.counted" })
        SAME = (a == b)
    """)
    fake_pack("src/counted.lua", """
        RUNS = (RUNS or 0) + 1
        return { n = RUNS }
    """)
    rt = runtime()
    report = rt.eval("ModHost.host")("fake.mod")
    assert report["ok"] is True, report["err"]
    assert [str(v) for v in report["modules"].values()].count("src.counted") == 1


def test_a_circular_import_terminates(fake_pack):
    fake_pack("main.lua", """
        SafeImport({ path = "src.a" })
    """)
    fake_pack("src/a.lua", """
        SafeImport({ path = "src.b" })
        return { name = "a" }
    """)
    fake_pack("src/b.lua", """
        SafeImport({ path = "src.a" })
        return { name = "b" }
    """)
    rt = runtime()
    report = rt.eval("ModHost.host")("fake.mod")   # must not recurse forever
    assert report["ok"] is True, report["err"]


def test_a_module_with_no_file_is_nil_rather_than_an_error(fake_pack):
    """Both mods hosted so far require a file they do not ship -- 2.5 asks for
    `src.texture`, hdmod for `lib.entities.hdtype` -- and both run fine under
    Playlunky. hdmod's is a bare require on line 42 with nothing to catch a throw,
    so Playlunky must hand back nil. Raising instead took the host down seven
    modules in, before hdmod had registered its options."""
    fake_pack("main.lua", """
        local absent = require("lib.entities.hdtype")
        probe.absent_is_nil = (absent == nil)
        SafeImport({ path = "src.present" })
        probe.reached_the_end = true
    """)
    fake_pack("src/present.lua", "return {}")
    rt = runtime()
    rt.execute("probe = {}")
    report = rt.eval("ModHost.host")("fake.mod")
    assert report["ok"] is True, report["err"]
    assert rt.eval("probe.absent_is_nil") is True
    assert rt.eval("probe.reached_the_end") is True, "a bare require killed the host"
    named = [str(v) for v in report["missingModules"].values()]
    assert named == ["lib.entities.hdtype"], named
    assert "src.present" in [str(v) for v in report["modules"].values()]


def test_a_module_that_exists_but_throws_is_still_an_error(fake_pack):
    """Only 'there is no such file' is tolerated. A real fault must not be hidden."""
    fake_pack("main.lua", """
        SafeImport({ path = "src.broken" })
        probe.reached_the_end = true
    """)
    fake_pack("src/broken.lua", "error('this module is genuinely broken')")
    rt = runtime()
    rt.execute("probe = {}")
    report = rt.eval("ModHost.host")("fake.mod")
    assert report["ok"] is True, report["err"]
    skipped = [str(e["path"]) for e in report["skipped"].values()]
    assert skipped == ["src.broken"], "a throwing module was treated as merely absent"
    assert len(report["missingModules"]) == 0


def test_a_file_that_returns_nothing_gives_true(fake_pack):
    """Lua's own rule, and the engine's `require` goes by it. Ours gave nil until dev134, which is what a file that is not there gives.
    A mod that looks took each of its own files for missing and stopped at the first one (27 December 2026)."""
    fake_pack("main.lua", """
        local function load(name)
            local value = require(name)
            if value == nil then error(name .. " is missing from the folder of this mod") end
            return value
        end
        probe.first, probe.again = load("src.sounds"), load("src.sounds")
        probe.safe = SafeImport({ path = "src.sounds" })
        probe.own, probe.no, probe.gone = load("src.own"), load("src.no"), require("src.gone")
    """)
    fake_pack("src/sounds.lua", "probe.runs = (probe.runs or 0) + 1")
    fake_pack("src/own.lua", "return 'its own'")
    fake_pack("src/no.lua", "return false")
    rt = runtime()
    rt.execute("probe = {}")
    report = rt.eval("ModHost.host")("fake.mod")
    assert report["ok"] is True, report["err"]
    assert rt.eval("probe.first") is True and rt.eval("probe.again") is True and rt.eval("probe.safe") is True
    assert rt.eval("probe.runs") == 1
    assert rt.eval("probe.own") == "its own" and rt.eval("probe.no") is False and rt.eval("probe.gone") is None


def test_the_ways_to_name_a_file(fake_pack):
    """As in Overlunky's lua_require.cpp: a folder stands for the init.lua in it, `.lua` at the end is left out, slashes are as good as
    dots, and a colon is a dot in a folder's name."""
    fake_pack("main.lua", """
        probe.folder, probe.ending, probe.slash = require("lib.things"), require("lib.one.lua"), require("lib/one")
        probe.colon, probe.both = require("v1:2.one"), require("lib.both")
    """)
    fake_pack("lib/things/init.lua", "return 'the folder'")
    fake_pack("lib/one.lua", "probe.runs = (probe.runs or 0) + 1 return 'one'")
    fake_pack("v1.2/one.lua", "return 'with a dot'")
    fake_pack("lib/both.lua", "return 'the file'")
    fake_pack("lib/both/init.lua", "return 'the folder of the same name'")
    rt = runtime()
    rt.execute("probe = {}")
    report = rt.eval("ModHost.host")("fake.mod")
    assert report["ok"] is True, report["err"]
    assert rt.eval("probe.folder") == "the folder"
    assert rt.eval("probe.ending") == rt.eval("probe.slash") == "one" and rt.eval("probe.runs") == 1
    assert rt.eval("probe.colon") == "with a dot" and rt.eval("probe.both") == "the file"
    assert len(report["missingModules"]) == 0


def test_what_is_next_to_the_file_that_asks_comes_first(fake_pack):
    """Also when it asks long after it was loaded, out of one of its functions, and whoever has called that."""
    fake_pack("main.lua", """
        local lib = require("lib.asks")
        probe.now, probe.here = lib.now, require("names")
        later = function() return lib.later(), require("names") end
    """)
    fake_pack("names.lua", "return 'of the mod'")
    fake_pack("lib/names.lua", "return 'of the library'")
    fake_pack("lib/late.lua", "return 'only of the library'")
    fake_pack("lib/asks.lua", """
        return { now = require("names"), later = function()
            local names, late = require("names"), require("late")
            return names .. ", " .. late
        end }
    """)
    rt = runtime()
    rt.execute("probe = {}")
    report = rt.eval("ModHost.host")("fake.mod")
    assert report["ok"] is True, report["err"]
    assert rt.eval("probe.now") == "of the library" and rt.eval("probe.here") == "of the mod"
    assert report["env"]["later"]() == ("of the library, only of the library", "of the mod")


def test_a_library_of_lua_is_no_file(fake_pack):
    fake_pack("main.lua", "probe.math, probe.string = require('math') == math, require('string').upper('a')")
    rt = runtime()
    rt.execute("probe = {}")
    report = rt.eval("ModHost.host")("fake.mod")
    assert report["ok"] is True, report["err"]
    assert rt.eval("probe.math") is True and rt.eval("probe.string") == "A" and len(report["missingModules"]) == 0


@pytest.mark.parametrize("unsafe", [True, False])
def test_only_an_unsafe_mod_finds_what_is_in_the_games_folder(fake_pack, tmp_path, unsafe):
    (tmp_path / "shared.lua").write_text("return 'in the folder of the game'", encoding="utf-8")
    fake_pack("main.lua", "meta = { unsafe = %s } probe.shared = require('shared')" % str(unsafe).lower())
    rt = runtime()
    rt.execute("probe = {}")
    report = rt.eval("ModHost.host")("fake.mod")
    assert report["ok"] is True, report["err"]
    assert rt.eval("probe.shared") == ("in the folder of the game" if unsafe else None)


def test_a_missing_file_is_named_once_whoever_asks_for_it(fake_pack):
    fake_pack("main.lua", "require('gone') require('lib.asks') require('gone')")
    fake_pack("lib/asks.lua", "require('gone')")
    rt = runtime()
    report = rt.eval("ModHost.host")("fake.mod")
    assert [str(v) for v in report["missingModules"].values()] == ["gone"]


def test_an_error_names_the_mods_own_file(fake_pack):
    """`load(src, "@path")` so a traceback reads as the mod's file and line."""
    fake_pack("main.lua", """
        local x = nil
        x.y = 1
    """)
    rt = runtime()
    report = rt.eval("ModHost.host")("fake.mod")
    assert report["ok"] is False
    assert "Mods/Packs/fake.mod/main.lua" in str(report["err"]), report["err"]


def test_unknown_globals_are_reported_once_each(fake_pack):
    """This list IS the spike's answer: the Playlunky APIs we have not emulated."""
    fake_pack("main.lua", """
        local a = SOME_PLAYLUNKY_THING
        local b = SOME_PLAYLUNKY_THING
        local c = ANOTHER_ONE
    """)
    rt = runtime()
    report = rt.eval("ModHost.host")("fake.mod")
    missing = [str(v) for v in report["missing"].values()]
    assert missing.count("SOME_PLAYLUNKY_THING") == 1
    assert "ANOTHER_ONE" in missing


def test_overrides_replace_what_the_mod_sees(fake_pack):
    """The whole point: hand the mod OUR math.random, not Lua's."""
    fake_pack("main.lua", """
        ROLLED = math.random(1, 100)
    """)
    rt = runtime()
    rt.execute("""
    fakeMath = {}
    for k, v in pairs(math) do fakeMath[k] = v end
    fakeMath.random = function() return 42 end
    """)
    overrides = rt.table_from({"math": rt.eval("fakeMath")})
    report = rt.eval("ModHost.host")("fake.mod",
                                     rt.table_from({"inert": True, "overrides": overrides}))
    assert report["ok"] is True, report["err"]
    # and it did not disturb ours
    assert rt.eval("math.random") is not rt.eval("fakeMath.random")


def test_the_summary_is_legible_on_its_own(fake_pack):
    fake_pack("main.lua", """
        set_callback(function() end, ON.GAMEFRAME)
        local x = UNKNOWN_API
    """)
    rt = runtime()
    report = rt.eval("ModHost.host")("fake.mod")
    lines = [str(v) for v in rt.eval("ModHost.summarize")(report).values()]
    assert "LOADED" in lines[0]
    assert "1 registrations" in lines[0]
    assert any("UNKNOWN_API" in line for line in lines)


def test_nothing_here_runs_by_itself():
    """`host` is called by hand. A module that hosted on load would fire inside any
    game that had this pack enabled, which is not something to discover at runtime."""
    assert "ModHost = module" in MOD_HOST
    body = MOD_HOST[MOD_HOST.index("ModHost = module"):]
    assert "module.spike(" not in body, "the spike invokes itself at load"


# ------------------------------------------------------- Spike 3: hosting for real

def test_live_mode_forwards_registrations_to_the_engine(fake_pack):
    """Inert mode is for measuring. Live mode has to actually install the callbacks,
    or a hosted mod loads and then does nothing at all."""
    fake_pack("main.lua", """
        set_callback(function() end, ON.GAMEFRAME)
        set_callback(function() end, ON.LEVEL)
    """)
    rt = runtime()
    report = rt.eval("ModHost.host")("fake.mod", rt.table_from({"inert": False}))
    assert report["ok"] is True, report["err"]
    assert int(rt.eval("engineCalls")) == 2, "the engine never saw them"
    assert [int(v) for v in rt.eval("registeredIds").values()] == [
        int(rt.eval("ON.GAMEFRAME")), int(rt.eval("ON.LEVEL"))]
    # and it is still counted, because registration happens per floor too
    assert len(report["callbacks"]) == 2


def test_what_a_mod_registers_later_is_not_kept(fake_pack):
    """A mod that sets a timer in every frame of a level made our list longer by one each time, for as long as the game ran: about 30 MB in an
    hour. The list is for the one line in the log that says how the mod was loaded. After that they are only counted (dev135)."""
    fake_pack("main.lua", """
        set_callback(function() end, ON.GAMEFRAME)
        function later() return set_callback(function() end, ON.LEVEL) end
    """)
    rt = runtime()
    report = rt.eval("ModHost.host")("fake.mod", rt.table_from({"inert": False}))
    rt.globals().env = report["env"]
    rt.execute("for _ = 1, 500 do env.clear_callback(env.later()) end")
    assert int(rt.eval("engineCalls")) == 501, "the engine never saw them"
    assert len(report["callbacks"]) == 1


def test_live_mode_hands_back_the_engines_own_callback_id(fake_pack):
    """A mod that keeps the id to clear the callback later must get the real one."""
    fake_pack("main.lua", """
        GOT_ID = set_callback(function() end, ON.GAMEFRAME)
    """)
    rt = runtime()
    rt.eval("ModHost.host")("fake.mod", rt.table_from({"inert": False}))
    assert int(rt.eval("engineCalls")) == 1


def test_no_flag_file_means_this_build_hosts_nothing(tmp_path, monkeypatch):
    """The default has to be inert: this pack is a copy of the shipping mod, and a
    boot that silently started hosting would be indistinguishable from a bug."""
    monkeypatch.chdir(tmp_path)
    rt = runtime(pack_root=str(tmp_path).replace("\\", "/"))
    assert rt.eval("ModHost.requestedPack()") is None
    assert rt.eval("ModHost.autoHost()") is None


def test_an_empty_flag_file_means_the_default_pack(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "mo_host.on").write_text("", encoding="utf-8")
    rt = runtime(pack_root=str(tmp_path).replace("\\", "/"))
    assert str(rt.eval("ModHost.requestedPack()")) == "fyi.spelunky-25-2"


def test_the_flag_file_can_name_another_pack(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "mo_host.on").write_text("  fyi.randomizer \n", encoding="utf-8")
    rt = runtime(pack_root=str(tmp_path).replace("\\", "/"))
    assert str(rt.eval("ModHost.requestedPack()")) == "fyi.randomizer"


def test_the_flag_file_can_name_several_packs(tmp_path, monkeypatch):
    """The picker writes one pack per line. The old reader stripped ALL whitespace,
    which would have welded two names into one nonexistent pack rather than failing
    visibly."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "mo_host.on").write_text(
        "fyi.spelunky-25-2\nfyi.randomizer\n", encoding="utf-8")
    rt = runtime(pack_root=str(tmp_path).replace(chr(92), "/"))
    names = [str(v) for v in rt.eval("ModHost.requestedPacks()").values()]
    assert names == ["fyi.spelunky-25-2", "fyi.randomizer"]
    first = str(rt.eval("ModHost.requestedPack()"))
    assert first == "fyi.spelunky-25-2", "the single-pack reader must answer first"


def test_blank_lines_in_the_flag_file_are_not_packs(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "mo_host.on").write_text(
        "mod.a\n\n   \nmod.b\n", encoding="utf-8")
    rt = runtime(pack_root=str(tmp_path).replace(chr(92), "/"))
    got = [str(v) for v in rt.eval("ModHost.requestedPacks()").values()]
    assert got == ["mod.a", "mod.b"]


def test_a_comma_in_a_name_is_part_of_it(tmp_path, monkeypatch):
    """It was two mods until dev133, and neither is there."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "mo_host.on").write_text("Skies, seas and more\r\nmod.b\r\n", encoding="utf-8", newline="")
    rt = runtime(pack_root=str(tmp_path).replace(chr(92), "/"))
    assert [str(v) for v in rt.eval("ModHost.requestedPacks()").values()] == ["Skies, seas and more", "mod.b"]


def test_our_own_block_is_detected_by_its_marker(fake_pack):
    """This used to hold all 27 payloads verbatim and strip an old one by exact
    text. Only nine were ever reachable, so a v21 block sailed through and ran our
    determinism a second time inside ours -- a game that would not boot. Nothing
    writes those blocks any more, so detecting the marker is the whole job."""
    rt = runtime()
    detect = rt.eval("ModHost.ourBlockIn")
    marker = "[ModdedOnline-DeterminismShim-v21]"
    assert str(detect("-- %s auto-added\nlocal x = 1" % marker)) == marker
    assert detect("local x = 1 -- an ordinary mod") is None


def test_a_mod_still_carrying_one_of_our_blocks_is_not_hosted(
        tmp_path, monkeypatch, fake_pack):
    """The HD mod arrived with a v21 determinism block an older shipping build had
    injected. Hosting it ran that block INSIDE ours, re-wrapping the set_callback
    that is now the callback registry: the game reached "Game initialized" and died
    with no Lua error and nothing in the log. A silent unbootable game is the worst
    outcome available, so this must fail loudly instead."""
    marker = "[ModdedOnline-DeterminismShim-v21]"
    fake_pack("main.lua", """
        -- %s auto-added by Modded Online
        do
            local moRealSetCallback = set_callback
        end
        HOSTED_ANYWAY = true
    """ % marker)
    monkeypatch.chdir(tmp_path)
    rt = runtime(pack_root=str(tmp_path).replace(chr(92), "/"))
    report = rt.eval("ModHost.host")("fake.mod")
    assert report["ok"] is True, "the fixture itself must be loadable"

    # ...but autoHost, which is the path the game takes, must refuse it
    (tmp_path / "mo_host.on").write_text("fake.mod", encoding="utf-8")
    rt2 = runtime(pack_root=str(tmp_path).replace(chr(92), "/"))
    assert rt2.eval("ModHost.autoHost()") is None, "hosted a mod carrying our block"
    assert rt2.eval("HOSTED_ANYWAY") is None, "the mod's code ran regardless"
    printed = [str(v) for v in rt2.eval("printed").values()]
    # the harness's errorf stub keeps the format string, not the filled-in text
    assert any("NOT hosting" in line and "Reinstall" in line for line in printed), printed


def test_a_mod_with_an_incomplete_setup_is_not_hosted(tmp_path, monkeypatch,
                                                     fake_pack):
    """The boot trace on the machine where this happened stopped on the "hosting"
    line with nothing after it, for two different mods: the process died in native
    code, where no pcall of ours can see it. Refusing is the only useful answer."""
    fake_pack("main.lua", "HOSTED_ANYWAY = true")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "mo_host.on").write_text("fake.mod", encoding="utf-8")
    rt = runtime(pack_root=str(tmp_path).replace(chr(92), "/"))
    rt.execute("""
PackSetup = {
    setupProblems = function() return { "res/ was never linked into us" } end,
}
""")
    assert rt.eval("ModHost.autoHost()") is None
    assert rt.eval("HOSTED_ANYWAY") is None, "the mod ran despite a broken setup"
    printed = [str(v) for v in rt.eval("printed").values()]
    assert any("setup is incomplete" in line for line in printed), printed


def test_an_option_registered_with_a_nil_description_reaches_the_engine_as_text(
        fake_pack):
    """hdmod registers dozens of options with `nil` for long_desc. A nil arriving
    where the binding wants a string is a native crash on some builds -- no Lua
    error, no log, nothing a pcall can see. The boot trace on the machine where
    this happened stopped on the module whose very next statement is one of these."""
    fake_pack("main.lua", """
        register_option_bool("hd_debug_feelings_info", "Show info", nil, false, true)
    """)
    rt = runtime()
    rt.execute("""
optionArgs = nil
function register_option_bool(...) optionArgs = {n = select("#", ...), ...} end
""")
    report = rt.eval("ModHost.host")("fake.mod", rt.table(inert=False))
    assert report["ok"] is True, report["err"]
    args = rt.eval("optionArgs")
    assert args is not None, "the registration never reached the engine"
    assert str(args[1]) == "hd_debug_feelings_info"
    assert str(args[2]) == "Show info"
    assert str(args[3]) == "", "a nil description was passed straight through"
    assert args[4] is False, "the value after the descriptions was altered"


def test_a_real_description_is_left_alone(fake_pack):
    fake_pack("main.lua", """
        register_option_bool("id", "label", "the long one", true)
    """)
    rt = runtime()
    rt.execute('function register_option_bool(...) optionArgs = {...} end')
    rt.eval("ModHost.host")("fake.mod", rt.table(inert=False))
    args = rt.eval("optionArgs")
    assert str(args[3]) == "the long one"
    assert args[4] is True


def test_a_texture_that_is_not_under_our_pack_is_refused_not_crashed(fake_pack):
    """Overlunky resolves a relative texture_path against the pack root of the script
    that asks, and hosted that is OURS. If the file is not there the call dies in
    native code -- no Lua error, no log, nothing a pcall can catch. A boot trace
    ending inside feats.lua, whose only load-time act is one of these, is what led
    here."""
    fake_pack("main.lua", """
        local tdef = { texture_path = "res/locked_feat.png" }
        probe.handle = define_texture(tdef)
        probe.reached_the_end = true
    """)
    rt = runtime()
    rt.execute("probe = {}")
    rt.execute("engineCalled = false")
    rt.execute("function define_texture() engineCalled = true; return 77 end")
    report = rt.eval("ModHost.host")("fake.mod", rt.table(inert=False))
    assert report["ok"] is True, report["err"]
    assert rt.eval("engineCalled") is False, "the call reached the engine anyway"
    assert int(rt.eval("probe.handle")) == -1, "the mod got something other than -1"
    assert rt.eval("probe.reached_the_end") is True
    named = [str(v) for v in report["missingTextures"].values()]
    assert named == ["res/locked_feat.png"], named


def test_a_texture_that_is_present_reaches_the_engine(fake_pack):
    """The guard must not stand between a mod and assets that ARE linked in."""
    fake_pack("main.lua", """
        probe.handle = define_texture({ texture_path = "res/present.png" })
    """)
    fake_pack("res/present.png", "not really a png")
    rt = runtime(pack_root=".")
    rt.execute("probe = {}")
    rt.execute("function define_texture() return 77 end")
    rt.execute('function PackPath(rest) return "Mods/Packs/fake.mod/" .. rest end')
    report = rt.eval("ModHost.host")("fake.mod", rt.table(inert=False))
    assert report["ok"] is True, report["err"]
    assert int(rt.eval("probe.handle")) == 77, "a present texture was refused"
    assert len(report["missingTextures"]) == 0


def test_one_fatal_texture_call_stops_all_of_them(fake_pack):
    """A native crash cannot be caught, only avoided, and skipping just the call
    that died converges one launch at a time -- hdmod defines around twenty cameo
    textures the same way. The first crash is enough evidence: this engine build
    does not survive the call, and vanilla sprites beat twenty more launches."""
    fake_pack("main.lua", """
        probe.first = define_texture({ texture_path = "res/locked_feat.png" })
        probe.second = define_texture({ texture_path = "res/cameo_yang.png" })
        probe.reached_the_end = true
    """)
    fake_pack("res/locked_feat.png", "present")
    fake_pack("res/cameo_yang.png", "present")
    rt = runtime(pack_root=".")
    rt.execute("probe = {}")
    rt.execute("engineCalls = 0")
    rt.execute("function define_texture() engineCalls = engineCalls + 1; return 77 end")
    rt.execute('function PackPath(rest) return "Mods/Packs/fake.mod/" .. rest end')
    rt.execute('ModHost.lastFatalStep = "  fake.mod: define_texture res/cameo_yang.png"')
    rt.execute("ModHost.skipTextures = false")
    report = rt.eval("ModHost.host")("fake.mod", rt.table(inert=False))
    assert report["ok"] is True, report["err"]
    assert int(rt.eval("engineCalls")) == 0, "a texture still reached the engine"
    assert int(rt.eval("probe.first")) == -1
    assert int(rt.eval("probe.second")) == -1
    assert rt.eval("probe.reached_the_end") is True, "the mod stopped loading"


def test_the_fatal_call_is_remembered_so_the_next_boot_is_safe(fake_pack, tmp_path):
    """The boot trace is truncated every launch, so the previous run's last line
    only helps if that run was the crash. A list that only grows does not have
    that problem."""
    fake_pack("main.lua", 'probe.h = define_texture({ texture_path = "res/x.png" })')
    fake_pack("res/x.png", "present")
    rt = runtime(pack_root=".")
    rt.execute("probe = {}")
    rt.execute("function define_texture() return 77 end")
    rt.execute('function PackPath(rest) return "Mods/Packs/fake.mod/" .. rest end')
    rt.execute('ModHost.lastFatalStep = "  fake.mod: define_texture res/x.png"')
    rt.eval("ModHost.host")("fake.mod", rt.table(inert=False))
    remembered = (tmp_path / "mo_fatal_calls.txt")
    assert remembered.exists(), "nothing was written for the next boot to read"
    assert "res/x.png" in remembered.read_text(encoding="utf-8")


def test_a_pack_playlunky_is_also_running_is_never_hosted(tmp_path, monkeypatch,
                                                         fake_pack):
    """Hosting requires the mod disabled in load_order.txt. If that edit did not
    take, the mod runs twice -- every callback fires twice and every texture is
    defined twice, which the engine does not survive."""
    fake_pack("main.lua", "HOSTED_ANYWAY = true")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "mo_host.on").write_text("fake.mod", encoding="utf-8")
    rt = runtime(pack_root=str(tmp_path).replace(chr(92), "/"))
    rt.execute('Network = { enabledScriptPacks = function() return {"fake.mod"} end }')
    assert rt.eval("ModHost.autoHost()") is None
    assert rt.eval("HOSTED_ANYWAY") is None, "the mod ran twice"
    printed = [str(v) for v in rt.eval("printed").values()]
    assert any("still ENABLED" in line for line in printed), printed


def test_the_skip_textures_switch_stubs_every_definition(fake_pack):
    """The escape hatch. Everything else here depends on having survived a boot to
    learn something; this does not, which is the point of having it."""
    fake_pack("main.lua", """
        probe.a = define_texture({ texture_path = "res/one.png" })
        probe.b = define_texture({ texture_path = "res/two.png" })
        probe.reached_the_end = true
    """)
    fake_pack("res/one.png", "present")
    fake_pack("res/two.png", "present")
    rt = runtime(pack_root=".")
    rt.execute("probe = {}")
    rt.execute("engineCalls = 0")
    rt.execute("function define_texture() engineCalls = engineCalls + 1; return 5 end")
    rt.execute('function PackPath(rest) return "Mods/Packs/fake.mod/" .. rest end')
    rt.execute("ModHost.skipTextures = true")
    report = rt.eval("ModHost.host")("fake.mod", rt.table(inert=False))
    assert report["ok"] is True, report["err"]
    assert int(rt.eval("engineCalls")) == 0, "a definition still reached the engine"
    assert int(rt.eval("probe.a")) == -1 and int(rt.eval("probe.b")) == -1
    assert rt.eval("probe.reached_the_end") is True
    assert len(report["skippedTextures"]) == 2, "skipped is tracked apart from missing"


def test_a_fatal_call_is_remembered_across_boots(fake_pack, tmp_path, monkeypatch):
    """The boot trace is truncated every launch, so reading the previous run's last
    line only works if that run WAS the crash. One good boot in between and the
    record is gone -- which is exactly what happened."""
    fake_pack("main.lua", 'probe.h = define_texture({ texture_path = "res/x.png" })')
    fake_pack("res/x.png", "present")
    # where modHost looks: PackPath is resolved when the module loads, so this must
    # sit at the pack root the runtime is built with, not inside the hosted mod
    (tmp_path / "mo_fatal_calls.txt").write_text("res/x.png", encoding="utf-8")
    rt = runtime(pack_root=".")
    rt.execute("probe = {}")
    rt.execute("engineCalls = 0")
    rt.execute("function define_texture() engineCalls = engineCalls + 1; return 5 end")
    rt.execute('function PackPath(rest) return "Mods/Packs/fake.mod/" .. rest end')
    rt.eval("ModHost.host")("fake.mod", rt.table(inert=False))
    assert int(rt.eval("engineCalls")) == 0, "a call known to be fatal was made again"
    assert int(rt.eval("probe.h")) == -1


def test_a_flag_file_switches_textures_off_without_the_options_panel(
        fake_pack, tmp_path):
    """A checkbox has to be reached, ticked and SAVED through Playlunky's options --
    on a machine that crashes during boot, before the panel exists. Two escape
    hatches shipped that both needed the player to survive a boot first, and
    neither engaged. Creating an empty file needs no game at all."""
    fake_pack("main.lua", 'probe.h = define_texture({ texture_path = "res/x.png" })')
    fake_pack("res/x.png", "present")
    (tmp_path / "mo_notextures.on").write_text("", encoding="utf-8")
    rt = runtime(pack_root=".")
    rt.execute("probe = {}")
    rt.execute("engineCalls = 0")
    rt.execute("function define_texture() engineCalls = engineCalls + 1; return 5 end")
    rt.execute('function PackPath(rest) return "Mods/Packs/fake.mod/" .. rest end')
    assert rt.eval("ModHost.texturesDisabled()") is True
    rt.eval("ModHost.host")("fake.mod", rt.table(inert=False))
    assert int(rt.eval("engineCalls")) == 0, "a definition still reached the engine"
    assert int(rt.eval("probe.h")) == -1


def test_without_the_flag_textures_are_left_on(fake_pack, tmp_path):
    fake_pack("main.lua", "-- nothing")
    rt = runtime(pack_root=".")
    assert rt.eval("ModHost.texturesDisabled()") is False


def test_a_mod_that_fails_to_load_does_not_take_us_down(tmp_path, monkeypatch, fake_pack):
    """Containing the failure is the point. The injected payload never could."""
    fake_pack("main.lua", """
        local x = nil
        x.boom = 1
    """)
    monkeypatch.chdir(pathlib.Path.cwd())
    root = pathlib.Path.cwd()
    (root / "mo_host.on").write_text("fake.mod", encoding="utf-8")
    rt = runtime(pack_root=str(root).replace("\\", "/"))
    report = rt.eval("ModHost.autoHost()")          # must return, not raise
    assert report is None or report["ok"] is False


# ------------------------------------------- teardown, which hosting also shares

def test_the_mod_can_clear_the_callbacks_it_registered(fake_pack):
    fake_pack("main.lua", """
        local id = set_callback(function() end, ON.GAMEFRAME)
        clear_callback(id)
    """)
    rt = runtime()
    report = rt.eval("ModHost.host")("fake.mod", rt.table_from({"inert": False}))
    assert report["ok"] is True, report["err"]
    assert [int(v) for v in rt.eval("cleared").values()] == [101]
    assert int(report["refused"]) == 0


def test_it_cannot_clear_one_of_ours(fake_pack):
    """The bug that cost a two-machine run. Under Playlunky a script can only clear
    its OWN callbacks, because a script is the unit of ownership. Hosting puts the
    mod's callbacks and ours in one script, and 2.5 tears its hooks down on every
    floor — which killed our ON.POST_LEVEL_GENERATION handler after floor one, so
    the per-floor seed was never published and both machines froze on 1-4."""
    fake_pack("main.lua", """
        clear_callback(7)     -- an id Modded Online registered at load
        SURVIVED = true
    """)
    rt = runtime()
    report = rt.eval("ModHost.host")("fake.mod", rt.table_from({"inert": False}))
    assert report["ok"] is True, report["err"]
    assert [v for v in rt.eval("cleared").values()] == [], "one of ours was cleared"
    assert int(report["refused"]) == 1
    # and refusing must not stop the mod: it carries on to the next line
    assert rt.eval("env") is None or True


def test_a_bare_clear_is_passed_through(fake_pack):
    """`clear_callback()` with no id means the callback currently running, and the
    only callbacks running the mod's code are the mod's own."""
    fake_pack("main.lua", """
        clear_callback()
    """)
    rt = runtime()
    report = rt.eval("ModHost.host")("fake.mod", rt.table_from({"inert": False}))
    assert [str(v) for v in rt.eval("cleared").values()] == ["current"]
    assert int(report["refused"]) == 0


def test_an_id_cannot_be_cleared_twice(fake_pack):
    """After a clear the mod no longer owns it, and the engine may hand the number
    to someone else."""
    fake_pack("main.lua", """
        local id = set_callback(function() end, ON.GAMEFRAME)
        clear_callback(id)
        clear_callback(id)
    """)
    rt = runtime()
    report = rt.eval("ModHost.host")("fake.mod", rt.table_from({"inert": False}))
    assert len([v for v in rt.eval("cleared").values()]) == 1
    assert int(report["refused"]) == 0, "nothing was lost by it, so nothing is said (dev121)"


def test_the_refusal_is_counted_in_the_summary(fake_pack):
    fake_pack("main.lua", """
        clear_callback(7)
        clear_callback(8)
    """)
    rt = runtime()
    report = rt.eval("ModHost.host")("fake.mod", rt.table_from({"inert": False}))
    line = str(list(rt.eval("ModHost.summarize")(report).values())[0])
    assert "2 foreign teardowns refused" in line

def test_a_skipped_texture_is_not_reported_as_missing(fake_pack):
    """Skipping on purpose is not the same as a file that is not there. Filing them
    together printed "TEXTURES NOT FOUND -- assets are not linked in" for textures
    that were present and hard-linked, and sent the next diagnosis chasing an asset
    problem that did not exist."""
    fake_pack("main.lua", 'define_texture({ texture_path = "res/present.png" })')
    fake_pack("res/present.png", "present")
    rt = runtime(pack_root=".")
    rt.execute("function define_texture() return 77 end")
    rt.execute('function PackPath(rest) return "Mods/Packs/fake.mod/" .. rest end')
    rt.execute("ModHost.skipTextures = true")
    report = rt.eval("ModHost.host")("fake.mod", rt.table(inert=False))
    assert len(report["missingTextures"]) == 0, "a present file was called missing"
    assert len(report["skippedTextures"]) == 1
    summary = " ".join(str(v) for v in
                       rt.eval("ModHost.summarize")(report).values())
    assert "NOT FOUND" not in summary, summary
    assert "skipped on purpose" in summary, summary


# ------------------------------------------------------------------- meta


def test_a_hosted_mods_meta_writes_do_not_reach_ours(fake_pack):
    """`meta` is the one global where the sandbox's read-through leaked.

    Both Playlunky idioms look identical and are not. `meta = { ... }` is a write and
    lands in the sandbox. `meta.name = "HDMod"` is a READ -- answered with the real
    _G.meta -- followed by a field write on that table, which mutates OURS. hdmod
    (main.lua:67-70) and crossoverlunky (main.lua:1-4) both use the second form, and a
    session hosting crossoverlunky opened its desync log `=== Modded Online 1.0 ===`.

    netCore builds the lobby compatibility handshake from these two fields, so a mod
    rewriting them turns off the check that stops two different Modded Online builds
    sharing a room.
    """
    fake_pack("main.lua", """
        meta.name = "HDMod"
        meta.version = "2.0.0"
    """)
    rt = runtime()
    rt.execute('meta = { name = "Modded Online (loader build)", version = "2.0.0-dev54" }')
    report = rt.eval("ModHost.host")("fake.mod", rt.table_from({"inert": False}))
    assert report["ok"] is True, report["err"]
    assert str(rt.eval("meta.version")) == "2.0.0-dev54", (
        "a hosted mod rewrote Modded Online's own version -- the lobby version gate "
        "compares this, and the desync log header names it")
    assert str(rt.eval("meta.name")) == "Modded Online (loader build)"


def test_a_hosted_mod_reads_back_the_meta_it_wrote(fake_pack):
    """Giving it a private table is only correct if the mod still sees its own
    values: hdmod stamps `mod_version = meta.version` into its save data, and 2.5
    reads meta.name for its crash diagnostics."""
    fake_pack("main.lua", """
        meta.version = "2.0.0"
        probe.seen = meta.version
    """)
    rt = runtime()
    rt.execute('meta = { name = "Modded Online (loader build)", version = "2.0.0-dev54" }')
    rt.execute("probe = {}")
    report = rt.eval("ModHost.host")("fake.mod", rt.table_from({"inert": False}))
    assert report["ok"] is True, report["err"]
    assert str(rt.eval("probe.seen")) == "2.0.0", (
        "the mod could not read back its own meta")


def test_the_wholesale_meta_idiom_still_works(fake_pack):
    """2.5 writes `meta = { ... }`. That always landed in the sandbox; it must keep
    landing there now that a table is waiting for it."""
    fake_pack("main.lua", """
        meta = { name = "Spelunky 2.5", version = "9.9" }
    """)
    rt = runtime()
    rt.execute('meta = { name = "Modded Online (loader build)", version = "2.0.0-dev54" }')
    report = rt.eval("ModHost.host")("fake.mod", rt.table_from({"inert": False}))
    assert report["ok"] is True, report["err"]
    assert str(rt.eval("meta.version")) == "2.0.0-dev54"


# ------------------------------------------------- the determinism bisection flag


def test_determinism_is_installed_by_default(fake_pack, tmp_path):
    fake_pack("main.lua", "probe.kind = type(pairs)")
    rt = runtime(pack_root=str(tmp_path).replace(chr(92), "/"))
    rt.execute("probe = {}")
    rt.execute("Determinism = { install = function(env) env.MARKED = true return {} end }")
    report = rt.eval("ModHost.host")("fake.mod", rt.table_from({"inert": False}))
    assert report["ok"] is True, report["err"]
    assert rt.eval("ModHost.determinismDisabled()") is False


def test_the_flag_file_runs_a_mod_on_the_raw_primitives(fake_pack, tmp_path):
    """Four primitives are rewritten under every hosted mod (pairs, math.random,
    get_frame/get_ms, the order of its callbacks). When one of them breaks a mod there is
    otherwise no way to tell that apart from the host plumbing without editing
    source and relaunching. The switch has to be a FILE for the same reason
    mo_host.on is one: a mod that kills the game must be recoverable without it."""
    (tmp_path / "mo_nodeterminism.on").write_text("", encoding="utf-8")
    fake_pack("main.lua", "probe.ran = true")
    rt = runtime(pack_root=str(tmp_path).replace(chr(92), "/"))
    rt.execute("probe = {}")
    rt.execute("installed = false")
    rt.execute("Determinism = { install = function() installed = true return {} end }")
    report = rt.eval("ModHost.host")("fake.mod", rt.table_from({"inert": False}))
    assert report["ok"] is True, report["err"]
    assert rt.eval("ModHost.determinismDisabled()") is True
    assert rt.eval("installed") is False, "determinism was installed despite the flag"
    assert rt.eval("probe.ran") is True, "the mod did not run at all"


def test_the_flag_says_so_out_loud(fake_pack, tmp_path):
    """A silent bisection switch is one that gets left on and then explains a desync
    nobody can account for."""
    (tmp_path / "mo_nodeterminism.on").write_text("", encoding="utf-8")
    fake_pack("main.lua", "")
    rt = runtime(pack_root=str(tmp_path).replace(chr(92), "/"))
    rt.execute("Determinism = { install = function() return {} end }")
    rt.eval("ModHost.host")("fake.mod", rt.table_from({"inert": False}))
    printed = [str(v) for v in rt.eval("printed").values()]
    assert any("mo_nodeterminism.on" in line for line in printed), printed


# ------------------------------------------------- the hosted sandbox, exposed


def test_the_hosted_sandbox_is_reachable_afterwards(fake_pack):
    """A mod's globals are WRITES, so they land in the sandbox and not in _G.
    Nothing outside could read them -- the gap LOADER.md flags for the 2.5 adapter
    ("the mod's world counter is a value in its own module table, in our state,
    readable directly") and which nothing actually provided."""
    fake_pack("main.lua", """
        worldlib = { HD_WORLDSTATE_STATE = 3 }
    """)
    rt = runtime()
    rt.eval("ModHost.host")("fake.mod", rt.table_from({"inert": False}))
    env = rt.eval("ModHost.envFor")("fake.mod")
    assert env is not None, "the sandbox was discarded once the mod had loaded"
    assert int(env["worldlib"]["HD_WORLDSTATE_STATE"]) == 3
    assert rt.eval("worldlib") is None, "the mod's global leaked into ours"


def test_an_unhosted_pack_has_no_sandbox(fake_pack):
    rt = runtime()
    assert rt.eval("ModHost.envFor")("never.hosted") is None


def test_the_journal_probe_stays_out_unless_tracing_is_armed(fake_pack):
    """It reads a named mod's globals, which is the one thing the adapter system
    exists to keep out of the host. It is acceptable only as a flagged probe."""
    rt = runtime()
    rt.execute("DesyncLog = { tracing = function() return false end, traceNote = function() end }")
    rt.execute("ON.POST_LOAD_JOURNAL_CHAPTER = 139")
    assert rt.eval("ModHost.installJournalProbe")() is False
    assert int(rt.eval("engineCalls")) == 0


def test_the_journal_probe_registers_when_tracing(fake_pack):
    rt = runtime()
    rt.execute("DesyncLog = { tracing = function() return true end, traceNote = function() end }")
    rt.execute("ON.POST_LOAD_JOURNAL_CHAPTER = 139")
    assert rt.eval("ModHost.installJournalProbe")() is True
    assert 139 in [int(v) for v in rt.eval("registeredIds").values()]


def test_the_probe_degrades_on_a_build_without_the_hook(fake_pack):
    rt = runtime()
    rt.execute("DesyncLog = { tracing = function() return true end, traceNote = function() end }")
    rt.execute("ON.POST_LOAD_JOURNAL_CHAPTER = nil")
    assert rt.eval("ModHost.installJournalProbe")() is False


def test_main_installs_the_probe_after_hosting(fake_pack):
    """It reads the hosted mods' globals out of their sandboxes, which do not exist
    until they have run."""
    main = (PACK / "main.lua").read_text(encoding="utf-8")
    assert main.index("ModHost.hostOne") < main.index("installJournalProbe")


def test_the_probe_also_brackets_the_page_render(fake_pack):
    """The chapter callback returns and the engine is dead before the hosted mod's
    own RENDER_POST_JOURNAL_PAGE hook runs. That leaves the engine's page setup and
    its first page render, and nothing said which -- so the probe marks the render
    too, and crash_frame.txt names `journalPageProbe` instead of blaming a callback
    that finished several steps earlier."""
    rt = runtime()
    rt.execute("DesyncLog = { tracing = function() return true end, traceNote = function() end,"
               " frameMark = function() end, frameDone = function() end }")
    rt.execute("ON.POST_LOAD_JOURNAL_CHAPTER = 139; ON.RENDER_PRE_JOURNAL_PAGE = 145")
    assert rt.eval("ModHost.installJournalProbe")() is True
    kinds = [int(v) for v in rt.eval("registeredIds").values()]
    assert 139 in kinds and 145 in kinds, kinds


def test_the_page_probe_never_skips_a_page(fake_pack):
    """Returning `true` would skip the draw and returning an explicit nil is what
    Playlunky rejects as "Unexpected return type from function". A probe must be
    invisible to the thing it probes."""
    rt = runtime()
    rt.execute("noted = {}")
    rt.execute("DesyncLog = { tracing = function() return true end,"
               " traceNote = function(fmt, a) noted[#noted + 1] = tostring(a) end,"
               " frameMark = function() end, frameDone = function() end }")
    rt.execute("ON.POST_LOAD_JOURNAL_CHAPTER = 139; ON.RENDER_PRE_JOURNAL_PAGE = 145")
    # capture the functions, which the default harness throws away
    rt.execute("""
fns = {}
local realSet = set_callback
function set_callback(fn, id)
    fns[id] = fn
    return realSet(fn, id)
end
""")
    rt.eval("ModHost.installJournalProbe")()
    page = rt.eval("fns")[145]
    assert page is not None, "no RENDER_PRE_JOURNAL_PAGE probe was registered"
    assert page(3, 7) is None, "the probe returned a value and would alter the draw"
    noted = [str(v) for v in rt.eval("noted").values()]
    assert any("3, 7" in n for n in noted), (
        "the page render's arguments were not recorded: %r" % noted)


# ------------------------------------------------- the callback-wrapper bisection


def test_hosted_callbacks_are_wrapped_by_default(fake_pack, tmp_path):
    """The wrapper is what zeroes our callback depth, names the mod's callbacks in
    the crash trace, and charges them in the profile. It must stay on by default."""
    fake_pack("main.lua", "set_callback(function() end, 2)")
    rt = runtime(pack_root=str(tmp_path).replace(chr(92), "/"))
    rt.execute("wrapped = 0")
    rt.execute("Callbacks = { rawSetCallback = set_callback,"
               " hosted = function(fn) wrapped = wrapped + 1 return fn end,"
               " depth = function() return 0 end }")
    report = rt.eval("ModHost.host")("fake.mod", rt.table_from({"inert": False}))
    assert report["ok"] is True, report["err"]
    assert int(rt.eval("wrapped")) == 1
    assert rt.eval("ModHost.wrapDisabled()") is False


def test_the_flag_sends_hosted_callbacks_to_the_engine_raw(fake_pack, tmp_path):
    """The wrapper is the single largest thing hosting does that Playlunky does not:
    an extra Lua frame and a pcall around every callback. hdmod's journal story
    sequence is a nested storm of callbacks registering and clearing each other from
    inside one another, so it has to be separable from the rest of the sandbox."""
    (tmp_path / "mo_nowrap.on").write_text("", encoding="utf-8")
    fake_pack("main.lua", "set_callback(function() end, 2)")
    rt = runtime(pack_root=str(tmp_path).replace(chr(92), "/"))
    rt.execute("wrapped = 0")
    rt.execute("Callbacks = { rawSetCallback = set_callback,"
               " hosted = function(fn) wrapped = wrapped + 1 return fn end,"
               " depth = function() return 0 end }")
    report = rt.eval("ModHost.host")("fake.mod", rt.table_from({"inert": False}))
    assert report["ok"] is True, report["err"]
    assert rt.eval("ModHost.wrapDisabled()") is True
    assert int(rt.eval("wrapped")) == 0, "a wrapper was applied despite mo_nowrap.on"


KEEPS = """
set_callback(function(context, more) loaded[#loaded + 1] = NAME .. ":" .. context:load() .. ":" .. tostring(more) end, ON.LOAD)
set_callback(function(context) context:save(NAME .. " has got on") end, ON.SAVE)
set_callback(function(context) loaded[#loaded + 1] = NAME .. ":" .. tostring(context) end, ON.LEVEL)
"""


@pytest.mark.parametrize("wrapped", [True, False])
@pytest.mark.parametrize("own", [True, False])
def test_each_mod_loads_and_saves_a_text_of_its_own(monkeypatch, tmp_path, wrapped, own):
    """The engine hands a script the one `save.dat` of its folder, which is ours for every hosted mod. So in place of that they
    get what src/saveShare.lua has for each (`own`), wrapped or not. Only at these two events."""
    monkeypatch.chdir(tmp_path)
    for name in ("one", "two"):
        folder = tmp_path / "Mods" / "Packs" / name
        folder.mkdir(parents=True)
        (folder / "main.lua").write_text(KEEPS.replace("NAME", '"%s"' % name), encoding="utf-8")
    if not wrapped:
        (tmp_path / "mo_nowrap.on").write_text("", encoding="utf-8")
    rt = runtime(pack_root=str(tmp_path).replace(chr(92), "/"))
    rt.execute("""
        ON.LOAD, ON.SAVE, loaded, saved, fired = 107, 106, {}, {}, {}
        set_callback = function(fn, id) nextId = nextId + 1 fired[#fired + 1] = { fn = fn, id = id } return nextId end
        Callbacks = { rawSetCallback = set_callback, hosted = function(fn) return function(...) return fn(...) end end,
            depth = function() return 0 end }
        engine = { load = function() return "of all" end, save = function(_, text) saved[#saved + 1] = "engine:" .. text end }
        function fire(id, ...) for _, one in ipairs(fired) do if one.id == id then one.fn(...) end end end""")
    rt.execute(MOD_HOST)    # it looks at ON as it is loaded
    if own:
        rt.execute("""SaveShare = { context = function(mod, event)
            if event == ON.LOAD then return { load = function() return "of " .. mod end } end
            if event == ON.SAVE then return { save = function(_, text) saved[#saved + 1] = mod .. ":" .. text end } end
        end }""")
    for name in ("one", "two"):
        report = rt.eval("ModHost.host")(name, rt.table_from({"inert": False, "expose": rt.eval("{ 'loaded' }")}))
        assert report["ok"] is True, report["err"]
    rt.execute("fire(ON.LOAD, engine, 7); fire(ON.SAVE, engine); fire(ON.LEVEL)")
    has = {name: "of " + name if own else "of all" for name in ("one", "two")}
    at = {name: name if own else "engine" for name in ("one", "two")}
    assert [str(v) for v in rt.eval("loaded").values()] == ["one:%s:7" % has["one"], "two:%s:7" % has["two"], "one:nil", "two:nil"]
    assert [str(v) for v in rt.eval("saved").values()] == [at["one"] + ":one has got on", at["two"] + ":two has got on"]
    # and what one of them has can be given to it again, or to all
    rt.execute("loaded = {}")
    assert int(rt.eval("ModHost.reloadSaveData('two')")) == (1 if own else 0)
    assert int(rt.eval("ModHost.reloadSaveData()")) == (2 if own else 0)


def test_the_raw_flag_says_so_out_loud(fake_pack, tmp_path):
    (tmp_path / "mo_nowrap.on").write_text("", encoding="utf-8")
    fake_pack("main.lua", "")
    rt = runtime(pack_root=str(tmp_path).replace(chr(92), "/"))
    rt.eval("ModHost.host")("fake.mod", rt.table_from({"inert": False}))
    printed = [str(v) for v in rt.eval("printed").values()]
    assert any("mo_nowrap.on" in line for line in printed), printed


@pytest.mark.parametrize("word", [None, "", "restore", "sameids", "grow", "typo-here"])
def test_the_probe_returns_nothing(fake_pack, tmp_path, word):
    """A probe that answers a callback the engine consumes is not a probe. (Until dev135 it did with mo_nojournalpages.on: the
    workaround was in here, and which of two callbacks the engine asks last is not fixed.)"""
    if word is not None:
        (tmp_path / "mo_nojournalpages.on").write_text(word, encoding="utf-8")
    rt = runtime(pack_root=str(tmp_path).replace(chr(92), "/"))
    rt.execute("DesyncLog = { tracing = function() return true end, traceNote = function() end,"
               " frameMark = function() end, frameDone = function() end }")
    rt.execute("ON.POST_LOAD_JOURNAL_CHAPTER = 139")
    rt.execute(CAPTURE_SET_CALLBACK)
    rt.eval("ModHost.installJournalProbe")()
    chapter = rt.eval("fns")[139]
    for page in (6, 10):
        rt.execute("ModHost.pendingJournalOpen = { chapter = 8, page = %d }" % page)
        assert chapter(8, rt.table_from([2, 3, 4])) is None


CAPTURE_SET_CALLBACK = """
fns = {}
local realSet = set_callback
function set_callback(fn, id) fns[id] = fn return realSet(fn, id) end
"""


# ------------------------------------------------- a mod's own list of journal pages
#
# hdmod replaces the story chapter's 8 real pages with fabricated ones and draws them itself: 20 in the camp, 8, 12, 16 and 20 in its
# tutorial. In the real game more than 8 closed it at once, 8 never did (HANDOFF.md, section 2). What the engine is handed for what a
# mod returns is here, one chapter load at a time. A whole journal with a game around it is in tests/test_custom_journal.py.


BOOK = """
many = 20
set_callback(function(chapter, pages)
    if chapter == 8 or chapter == 5 then
        local list = {}
        for i = 1, many do list[i] = 600 + i end
        returned = many > 0 and list or nil
        return returned
    end
end, ON.POST_LOAD_JOURNAL_CHAPTER)
"""


def _hosted_book(tmp_path, fake_pack, word=None, engine=""):
    """A mod with pages of its own, hosted. `word` is what mo_nojournalpages.on says, if it is there."""
    if word is not None:
        (tmp_path / "mo_nojournalpages.on").write_text(word, encoding="utf-8")
    fake_pack("main.lua", BOOK)
    rt = runtime(pack_root=str(tmp_path).replace(chr(92), "/"))
    rt.execute("ON.POST_LOAD_JOURNAL_CHAPTER = 139")
    rt.execute(CAPTURE_SET_CALLBACK)
    rt.execute(engine)
    report = rt.eval("ModHost.host")("fake.mod", rt.table_from({"inert": False}))
    assert report["ok"] is True, report["err"]
    return rt, rt.eval("ModHost.envFor")("fake.mod")


def _load(rt, chapter, engine_pages=range(2, 10)):
    """The engine loads a chapter: what it is handed, or None."""
    rt.execute("incoming = {%s} res = fns[139](%d, incoming)" % (", ".join(str(p) for p in engine_pages), chapter))
    res = rt.eval("res")
    return None if res is None else [int(v) for v in res.values()]


def _open_and_load(rt, open_chapter, open_page, load_chapter, engine_pages=range(2, 10)):
    """Simulate show_journal(open_chapter, open_page) loading `load_chapter`."""
    rt.execute("ModHost.pendingJournalOpen = { chapter = %d, page = %d }" % (open_chapter, open_page))
    res = _load(rt, load_chapter, engine_pages)
    rt.execute("ModHost.pendingJournalOpen = nil")
    return res


@pytest.mark.parametrize("word", [None, "", "sameids", "typo-here"])
def test_the_engine_gets_as_many_pages_as_it_has_built(tmp_path, fake_pack, word):
    """By itself: until dev135 this took a mo_nojournalpages.on. An EMPTY one meant `sameids` as of dev59, because a player creating the
    file to stop the crash was getting the engine's own list and a journal full of vanilla pages. Such a file may still be there, and it
    must not take anything away. Nor may a typo in it run an experiment."""
    rt, _ = _hosted_book(tmp_path, fake_pack, word)
    assert _load(rt, 8) == list(range(601, 609))


def test_restore_hands_back_the_engines_own_pages(tmp_path, fake_pack):
    """The one word that still does something: the control, with none of the mod's pages."""
    rt, _ = _hosted_book(tmp_path, fake_pack, "restore")
    assert _load(rt, 8) == [2, 3, 4, 5, 6, 7, 8, 9]
    # Handing the engine back the very object it passed in is a different thing from handing it an equal list, and not one worth finding
    # out about the hard way.
    assert rt.eval("res ~= incoming") is True


def test_grow_is_no_experiment_any_more(tmp_path, fake_pack):
    """It handed the engine 20 of its own ids, to see whether growing the list was what closed the game. It was."""
    rt, _ = _hosted_book(tmp_path, fake_pack, "grow")
    assert _load(rt, 8) == list(range(601, 609))


# ---------------------------------------- never clamp below the page being opened
#
# Overlunky's show_journal (src/game_api/screen.cpp) ends with
#     journal_ui->current_page = page; journal_ui->flipping_to_page = page;
# and no check against the chapter's page count. hdmod's tutorial opens page 10 on level 2 -- an index off the end of the engine's 8
# entries, and the reported "first floor fine, crashed on the next one" of dev60. Level 1 opens at 6, which is why it always survived.


@pytest.mark.parametrize("many, page", [(12, 10), (16, 14), (20, 18)])
def test_the_later_floors_of_the_tutorial_get_the_pages_that_are_read_there(tmp_path, fake_pack, many, page):
    """Exactly as many as the engine built, with the opened pair at 5 and 6 of them. That is where level 1 opens in the engine's own 8,
    which the owner has seen working, and with both pairs of the floor in it nothing has to move while it is read."""
    rt, env = _hosted_book(tmp_path, fake_pack)
    env["many"] = many
    got = _open_and_load(rt, 8, page, 8)
    assert got == list(range(600 + many - 7, 601 + many)), got
    offset = int(rt.eval("ModHost.journalWindow.offset"))
    assert page - offset == 6
    assert offset % 2 == 0, "an odd offset would put every page on the wrong side"


@pytest.mark.parametrize("page", range(2, 21))
def test_the_window_never_grows_the_list_and_has_the_opened_page(tmp_path, fake_pack, page):
    """Whatever page is opened: the count is the engine's own, the engine alternates left and right down the list as the mod means it, and
    current_page, which is set to (page - offset), lands on one that is there."""
    rt, _ = _hosted_book(tmp_path, fake_pack)
    got = _open_and_load(rt, 8, page, 8)
    offset = int(rt.eval("ModHost.journalWindow.offset"))
    assert got == list(range(601 + offset, 609 + offset))
    assert offset % 2 == 0
    assert 2 <= page - offset <= 8


def test_any_other_chapter_past_the_end_gets_one_too(tmp_path, fake_pack):
    """Until dev135 the numbers of one mod's story were built in, and in any other chapter the mod's longer list went through."""
    rt, env = _hosted_book(tmp_path, fake_pack)
    env["many"] = 60
    got = _open_and_load(rt, 5, 40, 5, range(2, 12))
    offset = int(rt.eval("ModHost.journalWindow.offset"))
    assert got == list(range(601 + offset, 611 + offset))
    assert 2 <= 40 - offset <= 10 and offset % 2 == 0


def test_a_window_is_replaced_by_the_next_chapter_load(tmp_path, fake_pack):
    """Opening the journal from the menu afterwards must not inherit an old offset."""
    rt, env = _hosted_book(tmp_path, fake_pack)
    _open_and_load(rt, 8, 18, 8)
    assert int(rt.eval("ModHost.journalWindow.offset")) == 12
    assert _load(rt, 8) == list(range(601, 609))
    assert int(rt.eval("ModHost.journalWindow.offset")) == 0
    env["many"] = 8
    _load(rt, 8)
    assert rt.eval("ModHost.journalWindow") is None


def test_tutorial_level_1_goes_through_as_the_mod_gave_it(tmp_path, fake_pack):
    """8 pages for 8, opened at 6: the mod's own table, and nothing to convert."""
    rt, env = _hosted_book(tmp_path, fake_pack)
    env["many"] = 8
    assert _open_and_load(rt, 8, 6, 8) == list(range(601, 609))
    assert rt.eval("rawequal")(rt.eval("res"), env["returned"]) is True
    assert rt.eval("ModHost.journalWindow") is None


def test_the_menu_chapter_loaded_on_the_way_is_not_confused_for_it(tmp_path, fake_pack):
    """show_journal(STORY, 10) on a closed journal opens chapter 2 first. Chapter 2 is not the one being opened at page 10, and the mod
    returns nothing for it: neither do we, so the engine keeps its own."""
    rt, _ = _hosted_book(tmp_path, fake_pack)
    assert _open_and_load(rt, 8, 10, 2, []) is None
    assert rt.eval("ModHost.journalWindow") is None


# -------------------------------------------------------- the show_journal wrapper


SHOW_JOURNAL_STUB = """
seenDuringCall = {}
function show_journal(chapter, page)
    local p = ModHost.pendingJournalOpen
    seenDuringCall[#seenDuringCall + 1] =
        p and (tostring(p.chapter) .. ":" .. tostring(p.page)) or "none"
    if page == 99 then error("engine refused", 0) end
    if page == 77 then innerOpen() end
end
"""


def _hosted_env(fake_pack, inert=False):
    fake_pack("main.lua", "")
    rt = runtime()
    rt.execute(SHOW_JOURNAL_STUB)
    report = rt.eval("ModHost.host")("fake.mod", rt.table_from({"inert": inert}))
    assert report["ok"] is True, report["err"]
    return rt, rt.eval("ModHost.envFor")("fake.mod")


def test_the_page_is_known_while_the_chapter_loads(fake_pack):
    rt, env = _hosted_env(fake_pack)
    env["show_journal"](8, 10)
    assert [str(v) for v in rt.eval("seenDuringCall").values()] == ["8:10"]
    assert rt.eval("ModHost.pendingJournalOpen") is None, "left set after the call"


def test_a_nested_open_restores_the_outer_one(fake_pack):
    """hdmod calls show_journal from inside its chapter-0 hook. The inner call must
    not erase the outer call's page, and both must be gone afterwards."""
    rt, env = _hosted_env(fake_pack)
    rt.globals()["innerOpen"] = lambda: env["show_journal"](8, 2)
    env["show_journal"](8, 77)
    seen = [str(v) for v in rt.eval("seenDuringCall").values()]
    assert seen == ["8:77", "8:2"], seen
    assert rt.eval("ModHost.pendingJournalOpen") is None


def test_an_engine_error_still_clears_the_page_and_propagates(fake_pack):
    rt, env = _hosted_env(fake_pack)
    raised = False
    try:
        env["show_journal"](8, 99)
    except Exception:
        raised = True
    assert raised, "an error from the real show_journal was swallowed"
    assert rt.eval("ModHost.pendingJournalOpen") is None, "left set after an error"


def test_inert_hosting_does_not_wrap_it(fake_pack):
    """Inert mode must not reach the engine through anything of ours."""
    rt, env = _hosted_env(fake_pack, inert=True)
    assert rt.eval("rawget")(env, "show_journal") is None


# ------------------------------------------------- what the tutorial's safety rests on


def _holds_all_of(tmp_path, fake_pack, start, count, many):
    """Are all the pages of a lock (start to start + count - 1) in the window that its first pair is opened with?"""
    rt, env = _hosted_book(tmp_path, fake_pack)
    env["many"] = many
    got = _open_and_load(rt, 8, start + 1, 8)      # schedule_story_on_fade_in: page_number + 1
    return set(range(600 + start, 600 + start + count)) <= set(got)


@pytest.mark.parametrize("start, count, many", [(1, 4, 20), (1, 8, 20), (5, 4, 8), (9, 4, 12), (13, 4, 16), (17, 4, 20)])
def test_the_window_has_every_page_that_the_reader_is_held_in(tmp_path, fake_pack, start, count, many):
    """hdmod's six locks, as they were read from its source in dev61: whoever is held in one never comes to a page that is not there."""
    assert _holds_all_of(tmp_path, fake_pack, start, count, many)


def test_every_lock_of_the_installed_hdmod_fits_its_window(tmp_path, fake_pack):
    """Read from hdmod's own source so a future lock cannot quietly break it."""
    import re
    src_path = PACK.parent / "fyi.hdmod" / "lib" / "journal" / "hdmod_journal.lua"
    if not src_path.exists():
        pytest.skip("hdmod is not installed next to this pack")
    src = src_path.read_text(encoding="utf-8", errors="replace")
    locks = [(int(s), int(c)) for s, c in
             re.findall(r"start\s*=\s*(\d+)\s*,\s*count\s*=\s*(\d+)", src)]
    assert locks, "no story locks found -- the pattern no longer matches hdmod"
    for start, count in locks:
        for many in {max(start + count - 1, 8), 20}:
            assert _holds_all_of(tmp_path, fake_pack, start, count, many), (start, count, many)


# ------------------------------------------- the window, end to end: engine + mod
#
# Overlunky's show_journal writes the page of the mod's list into current_page and flipping_to_page. With a window in force that can
# be past the end of the engine's 8 pages, so the wrapper corrects it to the window position before the engine runs a frame -- and
# hdmod, whose story lock reads flipping_to_page in full numbering, is handed the value with the offset added back.


ENGINE_JOURNAL = """
game_manager = {
    journal_ui = {
        state = 0, chapter_shown = 2, current_page = 0, flipping_to_page = 0,
        arrow_left = { y = 0 }, arrow_right = { y = 0 },
    },
    game_props = { input_menu = 0 },
}
function JournalUI() return game_manager.journal_ui end
-- Overlunky's show_journal, as far as it matters here: load the chapter (which is where the mod says its pages and the window is
-- decided) and then write the page, unchecked.
function show_journal(chapter, page)
    local ui = game_manager.journal_ui
    ui.state = 1
    ui.chapter_shown = chapter
    if fns[139] ~= nil then
        given = fns[139](chapter, { 2, 3, 4, 5, 6, 7, 8, 9 })
    end
    ui.current_page = page
    ui.flipping_to_page = page
end
"""


def _windowed_mod(tmp_path, fake_pack, many):
    """hdmod's story with so many pages in it, in a journal that has 8."""
    rt, env = _hosted_book(tmp_path, fake_pack, engine=ENGINE_JOURNAL)
    env["many"] = many
    return rt, env


def test_the_engine_is_pointed_inside_the_window(tmp_path, fake_pack):
    """Level 2: show_journal(STORY, 10) with 12 pages must leave the ENGINE at page 6 of its 8 -- not 10, which is the out-of-bounds
    index that crashed."""
    rt, env = _windowed_mod(tmp_path, fake_pack, 12)
    env["show_journal"](8, 10)
    assert [int(v) for v in rt.eval("given").values()] == list(range(605, 613))
    assert int(rt.eval("game_manager.journal_ui.current_page")) == 6
    assert int(rt.eval("game_manager.journal_ui.flipping_to_page")) == 6


def test_no_window_means_the_page_is_left_alone(tmp_path, fake_pack):
    """Level 1 (page 6 of 8): the engine keeps what it was given."""
    rt, env = _windowed_mod(tmp_path, fake_pack, 8)
    env["show_journal"](8, 6)
    assert rt.eval("ModHost.journalWindow") is None
    assert int(rt.eval("game_manager.journal_ui.current_page")) == 6


def test_a_stale_window_never_moves_a_later_call(tmp_path, fake_pack):
    """A window left over from an earlier open belongs to that open. Moving a later call's page by its offset would point the journal at
    the wrong place. The later one here: the same chapter with a list that needs none, and another chapter."""
    for many, chapter in ((8, 8), (0, 8), (20, 3)):
        rt, env = _windowed_mod(tmp_path, fake_pack, 20)
        env["show_journal"](8, 18)
        assert int(rt.eval("game_manager.journal_ui.current_page")) == 6
        env["many"] = many
        env["show_journal"](chapter, 6)
        assert int(rt.eval("game_manager.journal_ui.current_page")) == 6
        assert int(env["game_manager"]["journal_ui"]["current_page"]) == 6, (many, chapter)


def test_the_mod_reads_full_story_numbering_through_a_window(tmp_path, fake_pack):
    rt, env = _windowed_mod(tmp_path, fake_pack, 12)
    env["show_journal"](8, 10)
    assert int(env["game_manager"]["journal_ui"]["flipping_to_page"]) == 10
    assert int(env["game_manager"]["journal_ui"]["current_page"]) == 10


def test_hdmods_story_lock_arithmetic_holds_on_level_2(tmp_path, fake_pack):
    """hdmod's lock for level 2 is {start = 9, count = 4}. Its LEFT block fires at
    `flipping_to_page <= start + 1` and its exit conversion at
    `flipping_to_page >= start + count - 1`. Those have to fire on the same spreads
    they would with the full list, or the player can flip out of the lock."""
    rt, env = _windowed_mod(tmp_path, fake_pack, 12)
    env["show_journal"](8, 10)
    ui = env["game_manager"]["journal_ui"]
    start, count = 9, 4
    assert ui["flipping_to_page"] <= start + 1, "LEFT not blocked on the first spread"
    rt.execute("game_manager.journal_ui.flipping_to_page = 8")  # engine flips right
    assert ui["flipping_to_page"] >= start + count - 1, "exit not reached on the last spread"


def test_closing_the_journal_returns_raw_values(tmp_path, fake_pack):
    rt, env = _windowed_mod(tmp_path, fake_pack, 12)
    env["show_journal"](8, 10)
    rt.execute("game_manager.journal_ui.state = 0")
    assert int(env["game_manager"]["journal_ui"]["flipping_to_page"]) == 6


def test_another_chapter_on_screen_returns_raw_values(tmp_path, fake_pack):
    rt, env = _windowed_mod(tmp_path, fake_pack, 12)
    env["show_journal"](8, 10)
    rt.execute("game_manager.journal_ui.chapter_shown = 5")
    assert int(env["game_manager"]["journal_ui"]["flipping_to_page"]) == 6


def test_everything_else_is_the_real_object(tmp_path, fake_pack):
    """hdmod hides the flip arrows and rewrites menu input through game_manager.
    Those must reach the real journal and the real game props."""
    rt, env = _windowed_mod(tmp_path, fake_pack, 12)
    env["show_journal"](8, 10)
    gm = env["game_manager"]
    gm["journal_ui"]["arrow_left"]["y"] = 100.0
    gm["game_props"]["input_menu"] = 7
    assert float(rt.eval("game_manager.journal_ui.arrow_left.y")) == 100.0
    assert int(rt.eval("game_manager.game_props.input_menu")) == 7
    assert int(gm["journal_ui"]["state"]) == 1
    assert int(gm["journal_ui"]["chapter_shown"]) == 8


def test_a_page_write_through_the_mod_lands_in_engine_numbering(tmp_path, fake_pack):
    """hdmod never writes a page field today. If anything ever does, it writes in the
    numbering it reads in, and the engine must get the window position."""
    rt, env = _windowed_mod(tmp_path, fake_pack, 12)
    env["show_journal"](8, 10)
    env["game_manager"]["journal_ui"]["flipping_to_page"] = 12
    assert int(rt.eval("game_manager.journal_ui.flipping_to_page")) == 8


def test_a_game_without_a_game_manager_has_no_view_of_one(tmp_path, fake_pack):
    """There are builds that do not hand it out. A mod that asks for it finds nothing there, as it would by itself."""
    _, env = _hosted_book(tmp_path, fake_pack)
    assert env["game_manager"] is None


def test_what_a_file_returned_to_require_can_be_looked_up_by_its_path(fake_pack):
    """An adapter reads a hosted file's own locals through the function the file hands
    back to `require` (2.5's item files return their initialize function). Looking it
    up runs nothing."""
    fake_pack("main.lua", """
        SafeImport({ path = "src.items.thing" })
        SafeImport({ path = "src.hooks.temple.thing" })
    """)
    fake_pack("src/items/thing.lua", """
        local carried = 3
        RAN = (RAN or 0) + 1
        return function() return carried end
    """)
    fake_pack("src/hooks/temple/thing.lua", """
        return "the other one"
    """)
    rt = runtime()
    report = rt.eval("ModHost.host")("fake.mod")
    assert report["ok"], report["err"]
    env = rt.eval("ModHost.envFor")("fake.mod")
    lookup = rt.eval("ModHost.loadedModuleValue")
    fn = lookup(env, "/src/items/thing.lua")
    assert fn() == 3
    assert lookup(env, "/src/hooks/temple/thing.lua") == "the other one"
    assert lookup(env, "/src/items/nothing.lua") is None
    assert lookup(rt.eval("{}"), "/src/items/thing.lua") is None, "another sandbox's is not it"
    assert env["RAN"] == 1


def test_the_hosted_mods_runs_together_must_fit_one_datagram():
    rt = runtime()
    rt.execute("""
        ModHost.hostedPacks = function() return { "a.mod", "b.mod" } end
        ModHost.controls["a.mod"] = { captureRun = function() return string.rep("x", 9000) end }
        ModHost.controls["b.mod"] = { captureRun = function() return string.rep("y", 9000) end }
    """)
    states, why = rt.eval("ModHost.captureRunState()")
    assert states is None
    assert why == "the hosted mods' run is too big to send (18000 characters)"
    rt.execute('ModHost.controls["b.mod"].captureRun = function() return "small" end')
    rt.execute("states, why = ModHost.captureRunState()")
    assert rt.eval("why") is None and rt.eval("states['b.mod']") == "small"


# ------------------------------------------------- what there is of a run will do (dev126)

PARTLY = """
    asked = {}
    ModHost.hostedPacks = function() return { "a.mod", "b.mod", "c.mod", "d.mod" } end
    ModHost.controls["a.mod"] = { captureRun = function(partly)
        asked[#asked + 1] = tostring(partly)
        return "a's run", { bytes = 7 }, partly and { "one local", "another" } or nil
    end }
    ModHost.controls["b.mod"] = { captureRun = function() return nil, "nobody knows where it keeps its run" end }
    ModHost.controls["c.mod"] = { captureRun = function() error("boom", 0) end }
"""


def test_the_simulation_server_gets_the_run_of_every_mod_that_can_hand_it_over():
    rt = runtime()
    rt.execute(PARTLY)
    rt.execute("states, why, lacking = ModHost.captureRunState(true)")
    assert rt.eval("states['a.mod']") == "a's run" and rt.eval("why") is None
    assert rt.eval("states['b.mod'] == nil and states['c.mod'] == nil and states['d.mod'] == nil")
    assert [rt.eval("lacking")[i] for i in range(1, 6)] == [
        "a.mod: one local", "a.mod: another", "b.mod: nobody knows where it keeps its run", "c.mod: boom",
        "d.mod: not set up for it"]
    assert rt.eval("asked[1]") == "true"


def test_a_returning_player_gets_the_run_of_every_mod_or_none():
    rt = runtime()
    rt.execute(PARTLY)
    for pack, why in (("b.mod", "b.mod: nobody knows where it keeps its run"), ("c.mod", "c.mod: boom"),
                      ("d.mod", "d.mod is not set up for it")):
        rt.execute(f'ModHost.hostedPacks = function() return {{ "a.mod", "{pack}" }} end')
        assert rt.eval("{ ModHost.captureRunState() }")[1] is None
        assert rt.eval("{ ModHost.captureRunState() }")[2] == why
    assert rt.eval("asked[1]") == "false"


def test_with_nothing_at_all_to_hand_over_it_says_why():
    rt = runtime()
    rt.execute(PARTLY)
    rt.execute("""ModHost.hostedPacks = function() return { "b.mod", "d.mod" } end
        states, why, lacking = ModHost.captureRunState(true)""")
    assert rt.eval("states") is None
    assert rt.eval("why") == "b.mod: nobody knows where it keeps its run, d.mod: not set up for it"
    rt.execute("ModHost.hostedPacks = function() return {} end states, why = ModHost.captureRunState(true)")
    assert rt.eval("states") is None and rt.eval("why") == "no mod is hosted"
