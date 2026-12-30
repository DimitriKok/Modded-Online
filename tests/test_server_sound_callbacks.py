"""A simulation server keeps hosted vanilla sound callbacks from the engine (dev117).

Room FVSF's server game ended itself while the engine took 1-3 apart: Windows recorded
0xc0000409 with data 7 in ucrtbase.dll, an abort(). Overlunky copies a sound callback,
with its reference into the Lua state, on the audio thread and without the Lua lock
(EventInstanceCallback in sound_manager.cpp), and the main thread drops the references
of destroyed entities without it as well. A program with that locking and nothing else
aborts, or corrupts its heap, within seconds; without a sound callback it never does.
Nobody hears the server's game, so there the mod registers its sound callbacks with us:
the same ids, the same answers, and none of them on another thread.

Run:  python -m pytest tests/test_server_sound_callbacks.py -q
"""

from __future__ import annotations

import lupa
import pytest

import test_engine_called_callbacks as engine

SOUND = "set_vanilla_sound_callback"


def host(tmp_path, monkeypatch, who, flags=()):
    """A hosted sandbox on a simulation server, on a player's game, or with no network."""
    (tmp_path / "Mods" / "Packs" / "fake.mod").mkdir(parents=True, exist_ok=True)
    for flag in flags:
        (tmp_path / flag).write_text("", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    rt = lupa.LuaRuntime(unpack_returned_tuples=True)
    rt.execute(engine.ENGINE)
    if who != "solo":
        rt.execute(f"Network = {{ isServer = function() return {str(who == 'server').lower()} end }}")
    rt.execute(engine.CALLBACKS)
    rt.execute(engine.LOG_STUB)
    rt.execute(engine.MOD_HOST)
    rt.execute(engine.REPORT)
    rt.execute(engine.SANDBOX)
    return rt


# What a mod can see of its registrations: the ids it is given, in order, and what
# clearing answers, with other callbacks in between.
SESSION = """
    seen = {}
    local function see(v) seen[#seen + 1] = tostring(v) end
    local a = env.set_vanilla_sound_callback('Player/Ouch', 3, function() end); see(a)
    local b = env.set_vanilla_sound_callback('Traps/Boulder', 1, function() end); see(b)
    see(env.set_callback(function() end, ON.LEVEL))
    see(env.clear_vanilla_sound_callback(a))
    see(env.clear_vanilla_sound_callback(a))
    see(env.clear_vanilla_sound_callback(9999))
    see(env.clear_vanilla_sound_callback(-1))
    see(env.set_vanilla_sound_callback('Player/Ouch', 3, function() end))
    see(report.refused)
    see(#report.callbacks)
"""


def test_the_engine_never_gets_a_sound_callback_on_the_server(tmp_path, monkeypatch):
    rt = host(tmp_path, monkeypatch, "server")
    rt.execute("id = env.set_vanilla_sound_callback('Player/Ouch', 3, function() end)")
    assert rt.eval("sound") is None, "the audio thread can still reach the mod's Lua"
    assert int(rt.eval("id")) > 0
    rt.execute("env.clear_vanilla_sound_callback(id)")
    assert len(list(rt.eval("soundCleared").values())) == 0, "the engine was asked to clear an id it never gave"


def test_the_mod_sees_what_it_sees_on_a_players_game(tmp_path, monkeypatch):
    """Its Lua state is compared with the players': ids it keeps must be the same."""
    seen = {}
    for who in ("server", "player"):
        rt = host(tmp_path, monkeypatch, who)
        rt.execute(SESSION)
        seen[who] = [str(v) for v in rt.eval("seen").values()]
    assert seen["server"] == seen["player"]


@pytest.mark.parametrize("who", ["player", "solo"])
def test_a_players_game_hears_its_mods_as_before(tmp_path, monkeypatch, who):
    rt = host(tmp_path, monkeypatch, who)
    rt.execute("heard = nil; id = env.set_vanilla_sound_callback('Player/Ouch', 3, function(s) heard = s end)"
               "; sound.cb('a playing sound'); env.clear_vanilla_sound_callback(id)")
    assert rt.eval("heard") == "a playing sound"
    assert [int(v) for v in rt.eval("soundCleared").values()] == [int(rt.eval("id"))]


def test_every_other_callback_still_goes_to_the_engine_on_the_server(tmp_path, monkeypatch):
    rt = host(tmp_path, monkeypatch, "server")
    rt.execute("""
        id = env.set_callback(function() ran = true end, ON.LEVEL)
        handed[id]()
        env.set_on_player_instagib(5, function() end)
        env.clear_callback(id)
    """)
    assert rt.eval("ran") is True
    assert int(rt.eval("instagib.uid")) == 5
    assert [int(v) for v in rt.eval("cleared").values()] == [int(rt.eval("id"))]


def test_two_mods_on_the_server_get_ids_of_their_own(tmp_path, monkeypatch):
    rt = host(tmp_path, monkeypatch, "server")
    rt.execute("first = env")
    rt.execute(engine.SANDBOX)
    rt.execute("""
        a = first.set_vanilla_sound_callback('Player/Ouch', 3, function() end)
        b = env.set_vanilla_sound_callback('Player/Ouch', 3, function() end)
        env.clear_vanilla_sound_callback(a)
    """)
    assert rt.eval("a ~= b") is True
    assert int(rt.eval("report.refused")) == 1, "one mod cleared the other's"


def test_what_the_engine_cannot_call_is_still_its_to_refuse(tmp_path, monkeypatch):
    rt = host(tmp_path, monkeypatch, "server")
    rt.execute("env.set_vanilla_sound_callback('Player/Ouch', 3, 7)")
    assert len(engine.complaints(rt)) == 1
    assert rt.eval("sound.cb") == 7


def test_a_file_hands_them_to_the_engine_again(tmp_path, monkeypatch):
    rt = host(tmp_path, monkeypatch, "server", flags=["mo_soundhooks.on"])
    rt.execute("id = env.set_vanilla_sound_callback('Player/Ouch', 3, function() end)"
               "; env.clear_vanilla_sound_callback(id)")
    assert rt.eval("type(sound.cb)") == "function"
    assert [int(v) for v in rt.eval("soundCleared").values()] == [int(rt.eval("id"))]


@pytest.mark.parametrize("who,line", [
    ("server", "set_vanilla_sound_callback +2 (kept from the engine)"),
    ("player", "set_vanilla_sound_callback +2"),
])
def test_the_floor_block_says_so(tmp_path, monkeypatch, who, line):
    rt = host(tmp_path, monkeypatch, who)
    rt.execute("for _ = 1, 2 do env.set_vanilla_sound_callback('Player/Ouch', 3, function() end) end")
    assert str(rt.eval("ModHost.registrationsSinceLastFloor()")) == line
    assert rt.eval("ModHost.registrationsSinceLastFloor()") is None
