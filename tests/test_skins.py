"""What a texture is called on another game (src/skins.lua, dev124).

An entity's texture is a number of the game it is in, and a mod's textures are numbered as
they come. Two games may have the same picture under two numbers, or two under one. And a
number Overlunky does not know ends the game, if it is asked about or drawn.

Run:  python -m pytest tests/test_skins.py -q
"""
import pytest

import test_rollback_net as net

SRC = (net.PACK / "src" / "skins.lua").read_text(encoding="utf-8")
ENGINE = """
defs, asked, crashed, nextId = {}, 0, false, FIRST
function get_texture_definition(id)
    asked = asked + 1
    if defs[id] == nil then crashed = true end
    return defs[id]
end
if FIRST > 0 then
    define_texture = function(def)
        if def == nil then return -1 end
        nextId = nextId + 1
        defs[nextId] = def
        return nextId
    end
end
function def(path, more)
    local d = { texture_path = path, width = 128, height = 256, tile_width = 64, tile_height = 64,
        sub_image_offset_x = 0, sub_image_offset_y = 0 }
    for k, v in pairs(more or {}) do d[k] = v end
    return d
end
"""


def game(first=403):
    rt = net.lua()
    rt.execute(f"FIRST = {first}\n" + ENGINE + "(function()\n" + SRC + "\nend)()")
    return rt


def test_the_engines_own_are_the_same_everywhere():
    rt = game()
    assert [rt.eval(f"Skins.code({n})") for n in (0, 7, 401)] == [1, 8, 402]
    assert [rt.eval(f"Skins.find({n})") for n in (1, 8, 402)] == [0, 7, 401]
    assert rt.eval("asked") == 0


@pytest.mark.parametrize("path", [r"C:\Steam\Mods\Packs\Some.Mod\res\Red.png", "/home/x/res/red.png", "res/red.png"])
def test_a_mods_texture_is_told_by_what_it_is_and_not_by_its_number(path):
    here, there = game(403), game(410)
    for n in range(3):
        there.execute(f"define_texture(def('res/other{n}.png'))")
    assert here.execute("mine = define_texture(def('D:/y/res/red.png'))") is None
    there.globals().path = path
    there.execute("mine = define_texture(def(path))")
    assert here.eval("mine") != there.eval("mine")
    code = here.eval("Skins.code(mine)")
    assert code == there.eval("Skins.code(mine)") > 402 and code <= 0x7FFFFFFF
    assert there.eval(f"Skins.find({code})") == there.eval("mine")


@pytest.mark.parametrize("other", ["def('res/blue.png')", "def('more/red.png')", "def('res/red.png', { width = 64 })",
                                   "def('res/red.png', { tile_height = 32 })", "def('res/red.png', { sub_image_offset_y = 128 })"])
def test_another_picture_is_another(other):
    rt = game()
    rt.execute(f"a, b = define_texture(def('res/red.png')), define_texture({other})")
    assert rt.eval("Skins.code(a) ~= Skins.code(b)") is True
    assert rt.eval("Skins.find(Skins.code(a)) == a and Skins.find(Skins.code(b)) == b") is True


@pytest.mark.parametrize("id", ["500", "-1", "nil", "'x'", "1.5", "{}"])
def test_nothing_else_is_asked_about(id):
    rt = game()
    rt.execute("define_texture(def('res/red.png'))")
    assert rt.eval(f"Skins.code({id})") == 0 and rt.eval("asked") == 0 and not rt.eval("crashed")
    assert rt.eval("Skins.find(0)") is None and rt.eval("Skins.find(0x40000005)") is None and not rt.eval("crashed")


def test_each_is_asked_about_once_until_it_is_defined_anew():
    rt = game()
    rt.execute("a = define_texture(def('res/red.png')); for _ = 1, 50 do Skins.code(a) end")
    assert rt.eval("asked") == 1
    rt.execute("old = Skins.code(a); nextId = nextId - 1; define_texture(def('res/blue.png'))")
    assert rt.eval("Skins.code(a) ~= old") is True


def test_a_texture_that_was_not_made_is_not_known():
    rt = game()
    assert rt.eval("define_texture(nil)") == -1
    assert rt.eval("next(Skins.known)") is None


def test_an_entity_without_one_or_without_that_function():
    rt = game()
    assert rt.eval("Skins.of({ get_texture = function() return -1 end })") == 0
    assert rt.eval("Skins.of({})") == 0 and rt.eval("Skins.of(nil)") == 0
    assert rt.eval("Skins.of({ get_texture = function() return 7 end })") == 8


def test_an_engine_without_define_texture_is_left_without():
    rt = game(0)
    assert rt.eval("define_texture") is None and rt.eval("Skins.code(5)") == 6


def test_it_is_loaded_before_what_hands_the_global_to_hosted_mods():
    main = (net.PACK / "main.lua").read_text(encoding="utf-8")
    assert 0 < main.index('"src.skins"') < main.index('"src.modHost"')
