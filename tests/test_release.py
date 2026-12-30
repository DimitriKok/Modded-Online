"""What is only for tests is not in a build that players get (its version is a plain 2.0.0).

The files `mo_*.on` and `mo_*.off` in the pack's folder make faults on purpose, take a repair away from the whole room, or
have this one game play by other rules than the others. One player with such a file is enough to spoil a room of strangers.
So in a released build only those are looked for that harm nobody: more in the log, or a way out for the player's own screen.

Run:  python -m pytest tests/test_release.py -q
"""
from __future__ import annotations

import pathlib
import re

import lupa
import pytest

import menu_stub
import player_rooms
import whole_game

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCES = [ROOT / "main.lua", *sorted((ROOT / "src").glob("*.lua"))]
UTIL = (ROOT / "src" / "util.lua").read_text(encoding="utf-8")
SWITCH = re.compile(r"\bmo_[a-z_]+\.(?:on|off)\b")
# Whoever adds one here: can it change what the others in the room see, or what this game's world comes to?
FOR_PLAYERS = {"mo_host.on", "mo_server.on", "mo_trace.on", "mo_dump.on", "mo_log.off", "mo_profile.off", "mo_notextures.on",
               "mo_nolights.on", "mo_nojournalpages.on", "mo_nomenuhook.on", "mo_novanillaui.on"}


def code(path):
    """The lines of a source that are not comments."""
    return [line for line in path.read_text(encoding="utf-8").splitlines() if not line.lstrip().startswith("--")]


NAMES = sorted({name for path in SOURCES for line in code(path) for name in SWITCH.findall(line)})


def pack_path(version):
    rt = lupa.LuaRuntime(unpack_returned_tuples=True)
    rt.execute('meta = %s; print = function() end' % ("nil" if version is None else '{ version = "%s" }' % version))
    rt.execute(UTIL)
    return rt.eval("PackPath")


def test_the_sources_know_all_kinds_of_them():
    assert len(NAMES) > 30 and FOR_PLAYERS < set(NAMES)


@pytest.mark.parametrize("version", ["2.0.0-dev133", "2.0.0-test1", "test", "2.0", None])
def test_a_build_for_tests_has_all_of_them(version):
    path = pack_path(version)
    root = path("x")[:-1]
    assert [path(name) for name in NAMES] == [root + name for name in NAMES]


@pytest.mark.parametrize("ending", ["", ".txt"])  # (what Windows makes of a name with its endings hidden)
@pytest.mark.parametrize("version", ["2.0.0", "2.0.1", "12.34.56"])
def test_a_released_build_has_only_what_harms_nobody(version, ending):
    path = pack_path(version)
    root = path("x")[:-1]
    assert {name for name in NAMES if path(name + ending) == root + name + ending} == FOR_PLAYERS
    # the others are looked for where nothing can be: main.lua is a file and no folder
    assert {path(name + ending) for name in NAMES} == {
        root + ("" if name in FOR_PLAYERS else "main.lua/") + name + ending for name in NAMES}


def test_one_that_nobody_has_thought_of_yet_does_nothing_there():
    assert pack_path("2.0.0")("mo_something.on").endswith("/main.lua/mo_something.on")


def test_every_other_file_of_ours_is_where_it_was():
    names = ["config.json", "server/server.py", "mo_rollback_verdict.txt", "mo_server_id.txt", "mo_trace.on", "mo_menuprobe.txt",
             "save.dat", "main.lua", "src/mo_part.on", "mo_player_id.txt", "mo_on.txt"]
    released, tested = pack_path("2.0.0"), pack_path("2.0.0-dev133")
    assert [released(n) for n in names] == [tested(n) for n in names]


def test_nothing_opens_one_by_itself():
    """Every name is given to PackPath, or to a function that gives it on."""
    through = re.compile(r"(?:PackPath|flagPresent|present|declines|readPackFile)\(\"mo_[a-z_]+\.(?:on|off)\"\)")
    known = {  # a name that is kept first, and what becomes of it
        "src/eventSync.lua": 'for _, name in ipairs({ "mo_nolayerdoors.on", "mo_nolayerdors.on", "mo_no_layer_doors.on" }) do',
        "src/mainMenuHook.lua": 'local FLAG = "mo_nomenuhook.on"', "src/menuProbe.lua": 'local FLAG = "mo_menuprobe.on"',
        "src/packSetup.lua": 'local HOST_FLAG = "mo_host.on"', "src/vanillaUI.lua": 'local FLAG_OFF = "mo_novanillaui.on"',
    }
    odd = []
    for path in SOURCES:
        name = path.relative_to(ROOT).as_posix()
        for line in code(path):
            if name == "src/util.lua" and re.match(r"    \[\"mo_[a-z_]+\.(on|off)\"\] = true,", line):
                continue  # the list of those for players
            rest = through.sub("", line.split(" -- ")[0])
            if SWITCH.search(rest) and line != known.get(name) and not re.search(r"\"[^\"]* [^\"]*mo_|\"[^\"]*mo_[^\"]* [^\"]*\"", rest):
                odd.append(f"{name}: {line.strip()}")
    assert not odd, "\n".join(odd)
    for name, line in known.items():
        text = (ROOT / name).read_text(encoding="utf-8")
        assert line in text and not re.search(r"io\.open\((?:HOST_)?FLAG(?:_OFF)?\b", text), name


def test_testing_md_lists_every_one_of_them_and_which_a_released_build_has():
    section = (ROOT / "TESTING.md").read_text(encoding="utf-8").split("\n## Switch files\n")[1].split("\n## ")[0]
    tables = [set(re.findall(r"`(mo_[a-z_]+\.(?:on|off))`", "".join(re.findall(r"^\| (`.*?) \|", part, re.M))))
              for part in section.split("| --- | --- |\n")[1:]]
    misspelt = {"mo_nolayerdors.on", "mo_no_layer_doors.on"}
    assert tables[0] == FOR_PLAYERS
    assert set().union(*tables) == set(NAMES) - misspelt and sum(map(len, tables)) == len(NAMES) - len(misspelt)


# ------------------------------------------------------------------ a whole room


FAULTS = {name: "" for name in NAMES if name not in FOR_PLAYERS}


def story(monkeypatch, version, files, server=False):
    """What two players and a relay say to each other through three floors."""
    monkeypatch.setattr(whole_game.Game, "VERSION", version)
    bench = player_rooms.Bench(monkeypatch, players=2, server=server, player_files=files, server_files=files)
    bench.start()
    bench.play = whole_game.walk
    bench.run(45)
    said = [player_rooms.talk(bench.wire, way, without=("h",)) for way in ("up", "down")]  # (h: chance, one for each launch)
    return said[0] + said[1], bench


@pytest.mark.parametrize("server", [False, True])
def test_with_all_of_them_a_released_game_plays_as_ever(monkeypatch, server):
    plain, bench = story(monkeypatch, "2.0.0", None, server)
    full, other = story(monkeypatch, "2.0.0", FAULTS, server)
    assert len(plain) > 5000 and max(g.at[0] for g in bench.players) >= 5
    assert player_rooms.first_difference(plain, full) is None
    assert not [line for g in other.games.values() for line in g.lines if "PART (" in line]


def test_the_same_files_do_spoil_a_test_build(monkeypatch):
    """...or the test above would prove nothing."""
    plain, _ = story(monkeypatch, "2.0.0-dev133", None)
    full, bench = story(monkeypatch, "2.0.0-dev133", FAULTS)
    assert player_rooms.first_difference(plain, full) is not None
    assert [line for g in bench.games.values() for line in g.lines if "PART (" in line]
