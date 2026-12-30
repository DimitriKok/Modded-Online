"""What becomes of a player's choice of mods over several starts of the game, and what the menu says about it.

The real src/packSetup.lua and src/setupUI.lua on the fake Windows of tests/test_pack_setup.py. The disk and
the ticks stay from start to start, everything in Lua begins anew.

Run:  python -m pytest tests/test_mod_choice.py -q
"""

from __future__ import annotations

import pathlib

import pytest

from test_pack_setup import OWN, PACK_SETUP, pack, runtime

SETUP_UI = (pathlib.Path(__file__).resolve().parent.parent / "src" / "setupUI.lua").read_text(encoding="utf-8")

START = """
ON = { GUIFRAME = 100 }
options = options or {}   -- Playlunky keeps them
restarts, lines = 0, {}
function set_callback(fn) guiframe = fn return 1 end
function print(line) lines[#lines + 1] = line end
function register_option_bool(name, _, _, value) if options[name] == nil then options[name] = value end end
function register_option_button(_, _, _, fn) undo = fn end
NetMenuUI = { showRestartNotice = function() restarts = restarts + 1 end }
ModHost = { ourBlockIn = function(source) return source:match("(%[ModdedOnline%-[^%]]+%])") end }
hosted = {}
Network = { hostedScriptPacks = function() return hosted end }
function Network.enabledScriptPacks()
    local names = {}
    for line in files["Mods/Packs/load_order.txt"]:gmatch("[^\\r\\n]+") do
        if line:sub(1, 2) ~= "--" and line ~= PackDir() and files["Mods/Packs/" .. line .. "/main.lua"] ~= nil then
            names[#names + 1] = line
        end
    end
    return names
end
-- what modHost's hostOne lets in
function hostChosen()
    local alone = {}
    for _, name in ipairs(Network.enabledScriptPacks()) do alone[name] = true end
    for _, name in ipairs(PackSetup.selection()) do
        if not alone[name] and #PackSetup.setupProblems(name) == 0
            and ModHost.ourBlockIn(files["Mods/Packs/" .. name .. "/main.lua"]) == nil then
            hosted[#hosted + 1] = name
        end
    end
end
"""

FILES = "hdmod"          # two mods with files of their own...
MORE = "spelunky 2.5"
SCRIPT = "randomizer"    # ...and three without
OTHER = "a second script"
COMMA = "one script, and its comma"
SCRIPTS = (SCRIPT, OTHER, COMMA)


class Pc:
    def __init__(self, *on, installed=(FILES, MORE, SCRIPT), broken=None):
        tree = {}
        for name in installed:
            tree.update(pack(name, assets=name not in SCRIPTS, converted=name not in SCRIPTS))
            if name not in SCRIPTS:
                tree["Mods/Packs/%s/res/art.png" % name] = "a picture of " + name
        if broken is not None:
            tree["Mods/Packs/%s/main.lua" % broken] = "-- [ModdedOnline-DeterminismShim-v19]\n"
        self.rt = runtime(load_order="".join(name + "\n" for name in on) + OWN + "\n", tree=tree)
        self.start()

    def start(self):
        """The game starts. How often a restart is asked for from here on is in `restarts`."""
        self.rt.execute(START)
        self.rt.execute(PACK_SETUP)
        self.rt.execute(SETUP_UI)
        self.rt.execute("SetupUI.install(); hostChosen()")
        self.wait()

    def wait(self):
        self.rt.execute("for _ = 1, 40 do guiframe() end")

    def tick(self, name, on=True):
        self.rt.eval("function(name, on) options[PackSetup.optionKey(name)] = on end")(name, on)
        self.wait()

    def order(self, *lines):
        self.rt.eval("function(body) files['Mods/Packs/load_order.txt'] = body end")("\n".join(lines) + "\n")

    @property
    def restarts(self):
        return self.rt.eval("restarts")

    @property
    def hosted(self):
        return [str(v) for v in self.rt.eval("hosted").values()]

    @property
    def note(self):
        before = self.rt.eval("#commands")
        said = self.rt.eval("SetupUI.note()")
        assert self.rt.eval("#commands") == before, "the menu must not start a program each time that it opens"
        return said


@pytest.mark.parametrize("name", ["Spelunky-2.5", "Spelunky 2.5", "a  mod with (many) spaces", "Skies, seas and more"])
def test_a_mod_with_files_is_played_whatever_its_folder_is_called(name):
    """Until dev132 the name was read back without its spaces, so the files in our pack were some other mod's. Each
    start took them out, built them again, asked for a restart, and hosted nothing. One with a comma was two mods."""
    pc = Pc(installed=(name,))
    pc.tick(name)
    assert pc.restarts == 1
    for _ in range(3):
        pc.start()
        assert pc.hosted == [name] and pc.restarts == 0 and pc.note is None
        assert pc.rt.eval("files['Mods/Packs/%s/res/art.png']" % OWN) == "a picture of " + name
    built = [c for c in pc.rt.eval("commands").values() if str(c).startswith("powershell")]
    assert len(built) == len(set(built)), "it was built more than once"


def test_so_is_one_without_files():
    pc = Pc(installed=(OTHER, COMMA))
    pc.tick(OTHER)
    pc.tick(COMMA)
    for _ in range(3):
        pc.start()
        assert sorted(pc.hosted) == [OTHER, COMMA] and pc.restarts == 0 and pc.note is None


def test_two_mods_with_files_ask_for_one_restart_and_say_why_one_is_missing():
    """Only one can have the folders. The other one stays ticked, and until dev132 that was a change at every start."""
    pc = Pc()
    pc.tick(FILES)
    pc.tick(MORE)
    assert pc.restarts == 2
    for _ in range(3):
        pc.start()
        assert pc.hosted == [FILES] and pc.restarts == 0
        assert "Only one mod with files of its own" in pc.note
        assert "'%s'" % FILES in pc.note and "'%s'" % MORE in pc.note
    pc.tick(FILES, False)     # the one that has the place gives it up
    assert pc.restarts == 1
    pc.start()
    assert pc.hosted == [MORE] and pc.restarts == 0 and pc.note is None


def test_the_one_too_many_goes_and_nothing_else_changes():
    pc = Pc()
    pc.tick(FILES)
    pc.tick(MORE)
    pc.start()
    pc.tick(MORE, False)
    assert pc.note is None
    pc.start()
    assert pc.hosted == [FILES] and pc.restarts == 0 and pc.note is None


def test_a_mod_without_files_goes_along_with_one_that_has_some():
    pc = Pc()
    pc.tick(MORE)
    pc.tick(SCRIPT)
    pc.start()
    assert sorted(pc.hosted) == sorted([MORE, SCRIPT]) and pc.restarts == 0 and pc.note is None


def test_undoing_the_setup_takes_the_note_away():
    pc = Pc()
    pc.tick(FILES)
    pc.tick(MORE)
    pc.rt.execute("undo()")
    pc.wait()
    assert pc.note is None
    pc.start()
    assert pc.hosted == [] and pc.restarts == 0 and pc.note is None


def test_nothing_to_say_without_mods():
    assert Pc(installed=()).note is None
    assert Pc().note is None


@pytest.mark.parametrize("name", [FILES, SCRIPT])
def test_a_mod_that_runs_by_itself_is_named(name):
    """Nobody ticked it: it runs, looks right, and is not in step with the other games."""
    pc = Pc(name)
    assert pc.note == ("'%s' runs by itself. Tick it under Modded Online in Playlunky's options, or switch it off in"
                       " Modlunky and restart the game" % name)
    pc.tick(name)     # that takes it out of the load order as well
    assert pc.restarts == 1 and "does not run yet" in pc.note
    pc.start()
    assert pc.hosted == [name] and pc.note is None


def test_a_mod_that_was_switched_on_again_is_named():
    pc = Pc()
    pc.tick(MORE)
    pc.start()
    assert pc.note is None
    pc.order(MORE, OWN)
    pc.start()
    assert pc.hosted == [], "two of it would crash the game"
    assert pc.note == "'%s' runs by itself. Switch it off in Modlunky and restart the game" % MORE
    pc.order("--" + MORE, OWN)
    pc.start()
    assert pc.hosted == [MORE] and pc.note is None


def test_a_second_modded_online_comes_first():
    other = "fyi.modded-online"
    pc = Pc(SCRIPT, other, installed=(SCRIPT, other))
    assert pc.note == "'%s' is a second Modded Online. Switch it off in Modlunky and restart the game" % other


def test_a_mod_that_the_first_modded_online_changed():
    pc = Pc(broken=SCRIPT)
    pc.tick(SCRIPT)
    pc.start()
    assert pc.hosted == []
    assert pc.note == "'%s' was changed by the first Modded Online. Install it again and restart the game" % SCRIPT


def test_a_mod_that_did_not_load():
    pc = Pc()
    pc.tick(SCRIPT)
    pc.start()
    pc.rt.execute("hosted = {}")
    assert pc.note == "'%s' does not run yet. Restart the game. If that does not help, install it again" % SCRIPT


def test_no_note_without_the_modules_it_asks():
    pc = Pc(SCRIPT)
    pc.rt.execute("Network = nil")
    assert pc.note is None
    pc.rt.execute("PackSetup = nil")
    assert pc.note is None
