"""The files of a hosted mod: its pictures come into our folder wherever the mod keeps them, it finds everything else in its own, and an
update of it is noticed.

On 27 December 2026 a mod did not run in Modded Online, however often the game was started again (dev134). It has 454 pictures in
`textures`, 340 sounds in `sounds`, and most of its files return nothing.

The PC with its disk, its Playlunky and its game is tests/mods_pc.py.

Run:  python -m pytest tests/test_mod_files.py -q
"""

from __future__ import annotations

import pytest

from mods_pc import MADE, OURS, OWN, PACKS, Pc

#: Defines each of its pictures as it is loaded, as most mods do.
MAIN = """
meta = { name = "%s", version = "1.0" }
pictures = {}
for _, path in ipairs({ %s }) do
    local def = TextureDefinition.new()
    def.texture_path = path
    pictures[path] = define_texture(def)
    assert(def.texture_path == path, "what the mod has written into its definition has changed")
end
"""


def mod(name, *pictures, main="", **files):
    """A mod with these pictures. What is on one is its name and the mod's, and `the first`."""
    out = {"main.lua": MAIN % (name, ", ".join('"%s"' % path for path in pictures)) + main}
    out.update({path: "%s of %s, the first" % (path, name) for path in pictures})
    out.update(files)
    return out


FIRST = {"textures/a.png", "textures/deep/er/b.png", "CakeTextures/c.PNG", "d.png", "src/looks/e.jpg"}


def shows(name, pictures, version="the first"):
    return {path: "DDS of %s of %s, %s" % (path, name, version) for path in pictures}


def ready(mods, *ticked, **how):
    """These are ticked, and the game was started again as often as it asked for that."""
    pc = Pc(mods, **how).start()
    for name in ticked or mods:
        pc.tick(name)
    for _ in range(5):
        pc.start()
        if pc.restarts == 0:
            return pc
    raise AssertionError("it asks for a restart again and again: " + pc.said)


# ------------------------------------------------------------------ pictures from anywhere


@pytest.mark.parametrize("how", [{}, {"powershell": False}, {"hardlinks": False}], ids=["Windows", "Proton", "a drive without links"])
def test_a_mod_has_its_pictures_wherever_it_keeps_them(how):
    pc = Pc({"frozen": mod("frozen", *FIRST)}, **how).start()
    pc.tick("frozen")
    assert pc.restarts == 1
    pc.start()
    assert pc.closed is None and pc.hosted == ["frozen"] and pc.restarts == 0 and pc.note is None
    assert pc.pictures("frozen") == shows("frozen", FIRST)
    for _ in range(3):
        pc.start()
        assert pc.hosted == ["frozen"] and pc.restarts == 0 and pc.converted == [], "nothing is done twice"
        assert pc.pictures("frozen") == shows("frozen", FIRST)


def test_only_pictures_are_linked_and_only_into_a_folder_of_that_mod():
    """Playlunky runs a main.lua out of any folder of a pack, and reads the first mod_info.json that it finds in one."""
    pc = ready({"frozen": mod("frozen", *FIRST, **{
        "tools/main.lua": "error('nobody runs this')", "textures/mod_info.json": "{}", "sounds/s.ogg": "a sound",
        ".git/objects/x.png": "not a picture of the mod", "notes.txt": "x", "Data/Levels/Arena/a.lvl": "a level"})})
    assert pc.hosted == ["frozen"]
    linked = {path for path in pc.ours() if path.startswith("mo_pictures/")}
    assert linked == {"mo_pictures/frozen/" + path for path in FIRST}
    assert not [path for path in pc.ours() if path.endswith((".lua", ".json", ".ogg"))]
    assert "Data/Levels/Arena/a.lvl" in pc.ours()


def test_two_mods_can_have_pictures_by_the_same_names():
    pc = ready({"frozen": mod("frozen", *FIRST), "thawed": mod("thawed", *FIRST)})
    assert pc.hosted == ["frozen", "thawed"]
    assert pc.pictures("frozen") == shows("frozen", FIRST) and pc.pictures("thawed") == shows("thawed", FIRST)
    pc.tick("frozen", False)
    pc.start()
    assert pc.hosted == ["thawed"] and pc.pictures("thawed") == shows("thawed", FIRST)
    assert not [path for path in pc.ours() + pc.made() if "frozen" in path]


@pytest.mark.parametrize("path", ["textures\\\\a.png", "./textures/a.png", "TEXTURES/A.PNG"])
def test_the_ways_to_write_a_path(path):
    pc = ready({"frozen": mod("frozen", path, **{"textures/a.png": "the picture"})})
    assert list(pc.pictures("frozen").values()) == ["DDS of the picture"]


def test_what_a_picture_is_of_goes_by_the_game_as_before():
    """Pictures in Data, res and soundbank are where they always were, and one that is nowhere is refused: the game would close."""
    pc = ready({"frozen": mod("frozen", "Data/Textures/a.png", "res/b.png", main="""
local none = TextureDefinition.new()
none.texture_path = "textures/nowhere.png"
nowhere = define_texture(none)
""")})
    assert pc.closed is None and pc.of("frozen", "nowhere") == -1
    assert pc.pictures("frozen") == shows("frozen", {"Data/Textures/a.png", "res/b.png"})
    assert not [path for path in pc.ours() if path.startswith("mo_pictures")]


# --------------------------------------------------------------------------- and out again


def folder(pc, name):
    return {row.path: (row.file.body, row.file.time) for row in pc.disk.below(PACKS + name)}


@pytest.mark.parametrize("how", [{}, {"powershell": False}, {"hardlinks": False}], ids=["Windows", "Proton", "a drive without links"])
def test_a_mod_that_is_unticked_leaves_nothing_behind(how):
    mods = {"frozen": mod("frozen", *FIRST, **{"Data/Levels/a.lvl": "a level", "Data/Textures/x.png": "x"}), "other": mod("other", "textures/a.png")}
    pc = Pc(mods, "other", **how).start()
    order, before = pc.disk.read(PACKS + "load_order.txt"), folder(pc, "frozen")
    pc.tick("frozen")
    pc.start()
    assert pc.hosted == ["frozen"]
    pc.tick("frozen", False)
    assert pc.ours() == [], "it is all gone at once"
    pc.start()
    assert pc.hosted == [] and pc.ours() == [] and pc.made() == []
    assert folder(pc, "frozen") == before, "the mod's own folder is never written to"
    assert pc.disk.read(PACKS + "load_order.txt") == order


def test_undo_takes_the_pictures_out_as_well():
    pc = ready({"frozen": mod("frozen", *FIRST), "thawed": mod("thawed", *FIRST)})
    before = folder(pc, "frozen"), folder(pc, "thawed")
    pc.undo()
    pc.start()
    assert pc.hosted == [] and pc.ours() == [] and pc.made() == []
    assert (folder(pc, "frozen"), folder(pc, "thawed")) == before


@pytest.mark.parametrize("starts", [0, 1])
def test_a_mod_that_is_ticked_again_has_its_pictures(starts):
    """Playlunky's list says of each picture that it is converted, and it does not look if that is still there."""
    pc = ready({"frozen": mod("frozen", *FIRST)})
    pc.tick("frozen", False)
    for _ in range(starts):
        pc.start()
    pc.tick("frozen")
    pc.start()
    assert pc.closed is None and pc.hosted == ["frozen"] and pc.pictures("frozen") == shows("frozen", FIRST)


def test_a_picture_that_the_game_has_open_is_taken_out_later():
    pc = ready({"frozen": mod("frozen", *FIRST)})
    open_now = (OURS + "mo_pictures/frozen/textures/a.png").lower()
    pc.disk.locked.add(open_now)
    pc.tick("frozen", False)
    assert "COULD NOT be removed" in pc.said
    pc.disk.locked.clear()
    pc.start()
    assert pc.ours() == [] and pc.hosted == [] and pc.closed is None


# ------------------------------------------------------------------------------ an update of the mod


LEVELS = {"Data/Levels/a.lvl": "a level, the first", "Data/Textures/t.png": "t, the first"}


def second(name, *paths):
    return {path: "%s of %s, the second" % (path, name) for path in paths}


@pytest.mark.parametrize("new", [True, False], ids=["unpacked anew", "copied over"])
@pytest.mark.parametrize("how", [{}, {"hardlinks": False}], ids=["links", "copies"])
def test_an_update_of_a_mod_is_noticed(new, how):
    """A hard link goes on to be the file that was there when it was made. Until dev134 the mod's new scripts met its old pictures and
    levels, until somebody took the tick away and set it again."""
    pc = ready({"frozen": mod("frozen", *FIRST, **LEVELS)}, **how)
    changed = ["textures/a.png", "textures/deep/er/b.png"]
    pc.update("frozen", {**second("frozen", *changed), "textures/new.png": "new", "Data/Levels/a.lvl": "a level, the second",
                         "main.lua": MAIN % ("frozen", ", ".join('"%s"' % path for path in sorted(FIRST - {"d.png"}) + ["textures/new.png"]))},
              gone=["d.png"], new=new)
    asked = 0
    for _ in range(3):
        pc.start()
        assert pc.closed is None, "the game closed: " + str(pc.closed)
        if pc.restarts == 0:
            break
        asked += pc.restarts
        assert pc.hosted == [], "its new scripts do not run with half of its files"
    assert asked == 1 and pc.hosted == ["frozen"], "one restart is enough"
    want = shows("frozen", FIRST - {"d.png"})
    want.update(shows("frozen", changed, "the second"), **{"textures/new.png": "DDS of new"})
    assert pc.pictures("frozen") == want
    assert pc.disk.read(OURS + "Data/Levels/a.lvl") == "a level, the second"
    assert not [path for path in pc.ours() + pc.made() if path.endswith(("/d.png", "/d.DDS"))]
    pc.start()
    assert pc.restarts == 0 and pc.converted == []


SINGLE = {"Data/Levels/a.lvl": "a level", "shaders_mod.hlsl": "shaders, the first", "strings00_mod.str": "texts, the first", "strings01_mod.str": "more"}


@pytest.mark.parametrize("new", [True, False], ids=["unpacked anew", "copied over"])
@pytest.mark.parametrize("since", ["this build", "dev134"])
def test_an_update_of_a_mods_shaders_and_texts(new, since):
    """Playlunky puts these two into the game's own as it starts. We have a copy of each, and that stays as it was when it was made."""
    pc = ready({"frozen": mod("frozen", "textures/a.png", **SINGLE)})
    single = [path for path in SINGLE if "/" not in path]
    assert {path: pc.disk.read(OURS + path) for path in single} == {path: SINGLE[path] for path in single}
    if since == "dev134":  # (that one kept no list of them)
        pc.disk.remove(OURS + "mo_files.txt")
    pc.update("frozen", {"shaders_mod.hlsl": "shaders, the second", "strings02_mod.str": "new"}, gone=["strings00_mod.str"], new=new)
    pc.start()
    assert pc.restarts == 1 and pc.hosted == [], "Playlunky has read the old ones by now"
    now = {**SINGLE, "shaders_mod.hlsl": "shaders, the second", "strings02_mod.str": "new"}
    del now["strings00_mod.str"]
    assert {path: pc.disk.read(OURS + path) for path in now} == now
    assert "strings00_mod.str" not in pc.ours()
    pc.start()
    assert pc.restarts == 0 and pc.hosted == ["frozen"]
    pc.tick("frozen", False)
    assert pc.ours() == []


def test_an_update_of_the_scripts_alone_asks_for_nothing():
    pc = ready({"frozen": mod("frozen", *FIRST, **LEVELS)})
    pc.update("frozen", {"main.lua": pc.disk.read(PACKS + "frozen/main.lua") + "\nversion = 2", "src/x.lua": "return 1", "notes.txt": "n"})
    pc.start()
    assert pc.restarts == 0 and pc.hosted == ["frozen"] and pc.of("frozen", "version") == 2


def test_other_pictures_over_the_games_are_set_up_anew():
    """`image_map` says which picture goes over which of the game's, and Playlunky reads that from our folder."""
    def info(picture):
        return '{"name": "frozen", "image_map": {"%s": {"items.png": [0, 0, 1, 1]}}}' % picture
    pc = ready({"frozen": mod("frozen", **{**LEVELS, "mod_info.json": info("t.png")})})
    assert "t.png" in pc.disk.read(OURS + "mod_info.json")
    pc.update("frozen", {"mod_info.json": info("u.png")})
    pc.start()
    assert pc.restarts == 1 and "u.png" in pc.disk.read(OURS + "mod_info.json")
    pc.start()
    assert pc.restarts == 0 and pc.hosted == ["frozen"]


def test_a_mod_that_writes_its_own_pictures_runs_all_the_same():
    """It would ask for a restart for ever, because there is something new before each start."""
    pc = Pc({"frozen": mod("frozen", *FIRST)}).start()
    pc.tick("frozen")
    asked = []
    for n in range(8):
        pc.start()
        asked.append(pc.restarts)
        assert pc.closed is None and (pc.hosted == ["frozen"]) == (pc.restarts == 0)
        pc.update("frozen", {"textures/drawn%d.png" % n: "drawn", "textures/a.png": "drawn %d" % n})
    assert sum(asked) <= 3 and asked[-1] == 0 and pc.hosted == ["frozen"]


# -------------------------------------------------------------------------- when something is wrong


def test_a_list_of_files_that_breaks_off_changes_nothing():
    """`cmd` may stop in the middle of one. What is not in it would count as deleted."""
    pc = ready({"frozen": mod("frozen", *FIRST, **LEVELS)})
    before = pc.ours()
    for so_much in (0, 60, 120, 200):
        pc.disk.breaks_off = so_much
        pc.start()
        assert pc.ours() == before and pc.restarts == 0 and pc.hosted == ["frozen"]
        assert pc.pictures("frozen") == shows("frozen", FIRST)
    pc.disk.breaks_off = None
    pc.start()
    assert pc.ours() == before and pc.restarts == 0 and pc.hosted == ["frozen"]


def test_an_old_picture_that_cannot_go_is_seen_to_at_the_next_start():
    pc = ready({"frozen": mod("frozen", *FIRST)})
    ours = (OURS + "mo_pictures/frozen/textures/a.png").lower()
    pc.disk.locked.add(ours)
    pc.update("frozen", second("frozen", "textures/a.png"))
    pc.start()
    assert "1 of its files COULD NOT be brought here: textures/a.png" in pc.said
    assert pc.closed is None and pc.restarts == 0 and pc.hosted == ["frozen"], "nothing new has come, so a restart would not help"
    pc.disk.locked.clear()
    pc.start()
    assert pc.restarts == 1
    pc.start()
    assert pc.restarts == 0 and pc.pictures("frozen")["textures/a.png"] == "DDS of textures/a.png of frozen, the second"


def test_a_picture_that_playlunky_has_not_converted_is_refused():
    """The game closes without a word if it is asked for one that is not there."""
    pc = ready({"frozen": mod("frozen", *FIRST)})
    pc.disk.remove(MADE + OWN + "/mo_pictures/frozen/textures/a.DDS")
    pc.start()
    assert pc.closed is None and pc.hosted == ["frozen"]
    assert pc.pictures("frozen") == {**shows("frozen", FIRST), "textures/a.png": None}
    assert "textures/a.png (Playlunky has not converted it)" in pc.said


def test_what_playlunky_has_made_for_the_mod_itself_is_as_good():
    pc = Pc({"frozen": mod("frozen", *FIRST)}, "frozen").start() # (it was played by itself before)
    pc.tick("frozen")
    pc.start()
    pc.disk.remove(MADE + OWN + "/mo_pictures/frozen/textures/a.DDS")
    pc.start()
    assert pc.closed is None and pc.pictures("frozen") == shows("frozen", FIRST)
    assert "1 pictures are as Playlunky has made them for the mod itself" in pc.said


def test_a_mod_that_stops_with_an_error_says_so_in_the_menu():
    """Until dev134 the menu asked for a restart, and no restart helps against an error in a mod."""
    pc = Pc({"frozen": mod("frozen", main="error('sounds/x.ogg is missing from the folder of this mod')\n")}).start()
    pc.tick("frozen")
    for _ in range(3):
        pc.start()
        assert pc.hosted == [] and pc.restarts == 0
        assert pc.note.startswith("'frozen' stopped with an error as the game started: ")
        assert "sounds/x.ogg is missing from the folder of this mod" in pc.note and "\n" not in pc.note
        assert "estart" not in pc.note
    pc.update("frozen", {"main.lua": "error(('x'):rep(3000))"})
    pc.start()
    assert len(pc.note) < 300
    pc.update("frozen", {"main.lua": "meta = { name = 'frozen' }"})
    pc.start()
    assert pc.hosted == ["frozen"] and pc.note is None


def test_the_log_says_which_mods_run():
    pc = Pc({"frozen": mod("frozen", *FIRST), "broken": mod("broken", main="error('it is broken')")}).start()
    pc.tick("frozen")
    pc.tick("broken")
    pc.start()
    steps = "\n".join(pc.rt.eval("steps").values())
    assert "hosted frozen" in steps and "NOT HOSTED, it stopped with an error: broken: " in steps and "it is broken" in steps


# ------------------------------------------------------------------------------ the mod's own files


def test_a_mod_opens_its_own_files():
    """The game looks in the folder of the script that asks, which is ours for everything that is hosted. So a mod got OUR main.lua."""
    pc = ready({"frozen": mod("frozen", main="""
mine = io.open_mod("main.lua", "r"):read("*a")
text = io.open_mod("notes/a.txt", "rb"):read("a")
none, why = io.open_mod("nothing.txt")
local file = io.open_mod("notes/new/b.txt", "w")
file:write("written")
file:close()
again = io.open_mod("notes/new/b.txt"):read("a")
gone = os.remove_mod("notes/new/b.txt")
kept = io.open("Mods/Packs/load_order.txt") ~= nil
clock = os.clock ~= nil
""", **{"notes/a.txt": "the notes of the mod"})})
    of = lambda name: pc.of("frozen", name)
    assert of("mine").startswith("\nmeta = { name = ") and of("text") == "the notes of the mod"
    assert of("none") is None and "nothing.txt" in of("why")
    assert of("again") == "written" and of("gone") and of("kept") and of("clock")
    assert not [path for path in pc.ours() if "notes" in path]


def test_what_a_mod_has_written_down_is_its_own():
    """Mods/Data has a folder for each pack. Two hosted mods with a log.txt each wrote into the same one until dev134."""
    main = """
local file = io.open_data("log.txt", "r")
before = file and file:read("a")
if file then file:close() end
file = io.open_data("log.txt", "w")
file:write((before or "") .. meta.name .. " ")
file:close()
"""
    pc = Pc({"frozen": mod("frozen", main=main), "thawed": mod("thawed", main=main)}).start()
    pc.disk.write("Mods/Data/" + OWN + "/log.txt", "from before dev135, ")
    pc.tick("frozen")
    pc.tick("thawed")
    pc.start()
    assert pc.of("frozen", "before") == pc.of("thawed", "before") == "from before dev135, "
    pc.start()
    assert pc.of("frozen", "before") == "from before dev135, frozen " and pc.of("thawed", "before") == "from before dev135, thawed "
    assert pc.disk.read("Mods/Data/frozen/log.txt") == "from before dev135, frozen frozen "


def test_a_mod_hears_its_own_sounds():
    pc = ready({"frozen": mod("frozen", main="""
sound = create_sound("sounds/a.ogg")
found = get_sound("sounds/a.ogg") == sound
beside = create_sound("res/b.ogg")
none = create_sound("sounds/nothing.ogg")
bank = load_bank("banks/x.bank")
image = create_image("looks/a.png")
wide = get_image_size("looks/a.png")
""", **{"sounds/a.ogg": "a", "res/b.ogg": "b", "banks/x.bank": "bank", "looks/a.png": "picture"})})
    of = lambda name: pc.of("frozen", name)
    assert of("sound").body == "a" and of("found") and of("beside").body == "b" and of("none") is None
    assert of("bank").body == "bank" and of("image").body == "picture" and of("wide").body == "picture"
    assert not [path for path in pc.ours() if path.endswith((".ogg", ".bank")) and not path.startswith("res/")]


def test_a_mod_lists_its_own_folders():
    pc = ready({"frozen": mod("frozen", main="""
local function all(list) table.sort(list) return table.concat(list, " ") end
songs, top, none = all(list_dir("songs")), all(list_dir()), list_dir("nothing")
""", **{"songs/a.ogg": "", "songs/b.ogg": "", "songs/more/c.ogg": ""})})
    assert pc.of("frozen", "songs") == "songs/a.ogg songs/b.ogg songs/more/"
    assert pc.of("frozen", "top") == "main.lua songs/" and pc.of("frozen", "none") is None


def test_a_mod_finds_a_picture_that_it_has_defined():
    pc = Pc({"frozen": mod("frozen", "textures/a.png", main="""
local def = TextureDefinition.new()
def.texture_path = "textures/a.png"
by_path, by_definition = get_texture("textures/a.png"), get_texture(def)
unchanged = def.texture_path
reload_texture("textures/a.png")
""")}).start()
    pc.tick("frozen")
    import mods_pc
    more = """
function get_texture(what)
    local path = type(what) == "string" and what or what.texture_path
    for i, one in ipairs(textures) do if one.path == MADE .. OWN .. "/" .. path:gsub("%.[^./]*$", "") .. ".DDS" then return 1000 + i end end
end
function reload_texture(path) assert(get_texture(path), "the game does not know " .. path) end
"""
    kept, mods_pc.START = mods_pc.START, mods_pc.START + more
    try:
        pc.start()
    finally:
        mods_pc.START = kept
    assert pc.hosted == ["frozen"]
    assert pc.of("frozen", "by_path") == pc.of("frozen", "by_definition") == pc.of("frozen", "pictures")["textures/a.png"]
    assert pc.of("frozen", "unchanged") == "textures/a.png"


def test_what_a_mod_loads_as_text_runs_among_its_own_globals():
    pc = ready({"frozen": mod("frozen", main="""
shared = "the mod's"
load("seen = shared; made = 1")()
from_file = loadfile("part.lua")()
done = dofile("part.lua")
none, why = loadfile("nothing.lua")
own = {}
load("x = 5", "chunk", "t", own)()
""", **{"part.lua": "parts = (parts or 0) + 1 return shared"})})
    of = lambda name: pc.of("frozen", name)
    assert of("seen") == of("from_file") == of("done") == "the mod's" and of("made") == 1 and of("parts") == 2
    assert of("none") is None and "nothing.lua" in of("why") and of("own").x == 5
    assert pc.rt.eval("made") is None and pc.rt.eval("parts") is None, "nothing of it is among our globals"
