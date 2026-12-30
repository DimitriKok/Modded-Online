"""What the pack's own JSON writer puts on the wire has to be JSON, whatever a game has in it.

A reliable event that the relay cannot read is said again for ever, and nothing after it in that game's channel
gets through any more. A hello that it cannot read is a player who cannot connect at all. Two things did that: a
number that is none (`nan`, `inf`), and text that is not whole UTF-8, such as a name cut off in the middle of a
letter or the name of a mod's folder in a Windows code page.

Run:  python -m pytest tests/test_json.py -q
"""

from __future__ import annotations

import json
import math
import pathlib
import random

import lupa
import pytest

PACK = pathlib.Path(__file__).resolve().parent.parent
SOURCE = (PACK / "src" / "json.lua").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def lua():
    # bytes, as the game has them: this is about text that is not whole
    rt = lupa.LuaRuntime(unpack_returned_tuples=True, encoding=None)
    rt.execute(SOURCE.encode())
    return rt


def encode(rt, value) -> bytes:
    return rt.eval(b"NetJson.encode")(value)


def strict(data: bytes):
    """Read it as strictly as the relay does: `NaN` and `Infinity` are no JSON either."""
    def none(text):
        raise ValueError(text)
    return json.loads(data, parse_constant=none)


# ------------------------------------------------------------------ numbers


@pytest.mark.parametrize("what", ["0/0", "-(0/0)", "1/0", "-1/0", "math.huge", "math.huge - math.huge"])
def test_a_number_that_is_none_is_null(lua, what):
    data = lua.eval(b"NetJson.encode({ x = " + what.encode() + b", y = 2 })")
    assert strict(data) == {"x": None, "y": 2}


def test_in_a_list_it_keeps_its_place(lua):
    assert strict(lua.eval(b"NetJson.encode({ 1, 0/0, 3, 1/0 })")) == [1, None, 3, None]


@pytest.mark.parametrize("value", [0, 1, -1, 2 ** 53, -(2 ** 62), 0.5, -0.25, 1e300, -1e300, 5e-324, 1.5e10, 1e15])
def test_every_real_number_is_a_number(lua, value):
    got = strict(encode(lua, value))
    assert isinstance(got, (int, float)) and math.isclose(got, value, rel_tol=1e-9, abs_tol=1e-300)


# --------------------------------------------------------------------- text


@pytest.mark.parametrize("text", ["", "plain", "Zo\u00eb", "\u0416\u0443\u043a", "\u96ea", "\U0001f40d", "a\u00e9\u96ea\U0001f40dz",
                                  "\u07ff\u0800\uffff\U00010000\U0010ffff", 'quote " and \\ and \n and \t and \x00 and \x1f'])
def test_whole_text_goes_as_it_is(lua, text):
    data = encode(lua, text.encode())
    assert strict(data) == text
    if text.isprintable():
        assert text.replace("\\", "\\\\").replace('"', '\\"').encode() in data, "written otherwise than before"


CUT = [
    (b"Jo\xc3", "Jo\u00c3"),                                     # the first half of a letter
    (b"\xd0\x96\xd0", "\u0416\u00d0"),
    (b"a\xe9\x9b", "a\u00e9\u009b"),
    (b"\xf0\x9f\x90", "\u00f0\u009f\u0090"),
    (b"Zo\xeb's mod", "Zo\u00eb's mod"),                         # a folder name in a Windows code page
    (b"\x80\xff", "\u0080\u00ff"),
    (b"\xc0\xaf\xe0\x80\xaf", "\u00c0\u00af\u00e0\u0080\u00af"),  # written longer than it may be
    (b"\xed\xa0\x80", "\u00ed\u00a0\u0080"),                     # half of a pair
    (b"\xf4\x90\x80\x80", "\u00f4\u0090\u0080\u0080"),           # past the last letter there is
    (b"\xf8\x88\x80\x80\x80", "\u00f8\u0088\u0080\u0080\u0080"),
]


@pytest.mark.parametrize("text,seen", CUT)
def test_text_that_is_not_whole_can_still_be_read(lua, text, seen):
    assert strict(encode(lua, text)) == seen
    assert strict(encode(lua, lua.table_from({text: text}))) == {seen: seen}, "as a key too"


def test_the_same_bytes_are_the_same_text_for_everybody(lua):
    """A list of mods is compared letter by letter with everybody else's: two folders whose names differ must
    not look alike because both hold something that is no UTF-8."""
    assert strict(encode(lua, b"caf\xe9")) == strict(encode(lua, b"caf\xe9")) != strict(encode(lua, b"caf\xe8"))


def test_any_bytes_at_all(lua):
    rng = random.Random(5)
    for _ in range(3000):
        text = bytes(rng.choice(b"a\"\\\x00\x1f\x7f\x80\x9f\xa0\xbf\xc2\xc3\xe0\xe2\xed\xef\xf0\xf4\xf5\xff")
                     for _ in range(rng.randrange(12)))
        got = strict(encode(lua, text))
        try:
            assert got == text.decode("utf-8")
        except UnicodeDecodeError:
            assert isinstance(got, str)


def test_it_reads_its_own_writing(lua):
    lua.execute(b"""
        back = NetJson.decode(NetJson.encode({ a = { 1, 2.5, "x" }, b = { c = true, d = "Zo\\195\\171" }, e = {} }))
    """)
    assert lua.eval(b"back.a[2]") == 2.5 and lua.eval(b"back.b.c") is True
    assert lua.eval(b"back.b.d") == "Zo\u00eb".encode()


def test_a_null_keeps_its_place_in_a_list(lua):
    """x, y and layer of something whose y is none: the layer is not its y."""
    lua.execute(b"list = NetJson.decode('[12.5,null,1]')")
    assert [lua.eval(b"list[%d]" % i) for i in (1, 2, 3)] == [12.5, None, 1]
