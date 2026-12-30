"""The zip must carry the mod, and none of this machine's setup.

`--package` and `src/packSetup.lua` used to keep separate lists of the files the setup
creates. They drifted the moment packSetup began carrying `savegame.sav`,
`mod_info.json` and the string mods across: the zip kept excluding the old three and
shipped the new ones. That zip then took one machine's hdmod arrangement to another,
where the `image_map` pointed at a `res` folder that was not there -- Playlunky crashed
slicing sprites out of missing images, at boot, before any Lua ran, so there was
nothing in the log to say why.

The lists are one list now. These tests hold them together.

Run:  python -m pytest tests/test_packaging.py -q
"""

from __future__ import annotations

import importlib.util
import pathlib
import zipfile

import pytest

PACK = pathlib.Path(__file__).resolve().parent.parent
PACK_SETUP = (PACK / "src" / "packSetup.lua").read_text(encoding="utf-8")


def spike2():
    spec = importlib.util.spec_from_file_location("spike2", PACK / "tools" / "spike2.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def artifacts():
    dirs, files, globs = spike2().setup_artifacts()
    return dirs, files, globs


def test_every_directory_the_setup_links_is_excluded(artifacts):
    dirs, _, _ = artifacts
    assert {"Data", "res", "soundbank", "mo_pictures"} <= dirs, dirs


def test_every_file_the_setup_copies_is_excluded(artifacts):
    """savegame.sav is a save file and mod_info.json is a sprite map for a mod the
    other machine may not even have."""
    _, files, _ = artifacts
    assert {"savegame.sav", "mod_info.json", "shaders_mod.hlsl"} <= files, files


def test_the_string_mods_are_excluded_by_pattern(artifacts):
    _, _, globs = artifacts
    assert "*_mod.str" in globs, globs


def test_the_lists_are_read_from_packsetup_not_restated():
    """The whole point: adding a file to packSetup must exclude it from the zip with no
    second edit. Proven by checking the names really do come from that file."""
    for name in ("savegame.sav", "mod_info.json", "*_mod.str"):
        assert name in PACK_SETUP, f"{name} is not declared in packSetup.lua"
    source = (PACK / "tools" / "spike2.py").read_text(encoding="utf-8")
    body = source.split("def package(")[1]
    for name in ("savegame.sav", "mod_info.json", "_mod.str"):
        assert name not in body, \
            f"package() restates {name}; that is how the two lists drifted before"


def test_packaging_refuses_rather_than_guesses(tmp_path, monkeypatch):
    """If packSetup is ever renamed or restructured, shipping a partial exclusion list
    would be worse than not shipping at all."""
    module = spike2()
    monkeypatch.setattr(module, "HERE", tmp_path)
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "packSetup.lua").write_text("-- nothing here", encoding="utf-8")
    with pytest.raises(SystemExit):
        module.setup_artifacts()


def test_nothing_that_is_this_machines_own_goes_into_the_zip(tmp_path, monkeypatch):
    """Who this game is to the relay, the room code of its server, its switches and logs, and the
    Discord bot's password. Each new `mo_` file had to be thought of here until dev131, and the ids and
    the password were not."""
    module = spike2()
    here = tmp_path / "Mods" / "Packs" / "fyi.modded-online-loader"
    (here / "src").mkdir(parents=True)
    (here / "server").mkdir()
    for name in ("src/packSetup.lua", "src/saveShare.lua"):
        (here / name).write_text((PACK / name).read_text(encoding="utf-8"), encoding="utf-8")
    ours = {"main.lua", "README.md", "src/packSetup.lua", "src/saveShare.lua", "server/server.py", "server/referee.py",
            "server/discord_config.example.json"}
    theirs = {"mo_player_id.txt", "mo_server_id.txt", "mo_server_room.txt", "mo_server.on", "mo_late.on.txt",
              "mo_journal.txt", "mo_profile.off", "mo_own_fields.txt", "save.dat", "save.dat.mo_mine", "savegame.sav.mo_absent",
              "save.dat.mo_of", "save.dat.a mod.mo_kept", "savegame.sav.fyi.hdmod.mo_kept", "savegame.sav.mo_of", "savegame.bak",
              "save.dat.a mod.mo_played", "save.dat.a mod.mo_older3", "savegame.sav.a mod (older).mo_kept", "savegame.sav.pl.mo_before",
              "config.json", "desync_log.txt", "crash_notes.txt", "crash_frame.txt", "server/relay_log.txt",
              "server/relay_log.txt.1", "server/discord_config.json", "modded_online_settings.json", "modded_online_boot.log",
              "mo_files.txt", "mo_pictures/a mod/textures/items.png", "Data/Textures/items.png"}
    for name in ours | theirs:
        if not (here / name).exists():
            (here / name).parent.mkdir(parents=True, exist_ok=True)
            (here / name).write_text("x", encoding="utf-8")
    monkeypatch.setattr(module, "HERE", here)
    monkeypatch.setattr(module, "GAME_ROOT", tmp_path)
    assert module.package() == 0
    with zipfile.ZipFile(tmp_path / "fyi.modded-online-loader.zip") as z:
        assert {n.split("/", 1)[1] for n in z.namelist()} == ours


def test_no_file_of_ours_looks_like_one_of_those():
    """...or it would be missing from the zip."""
    assert not [p.name for p in PACK.rglob("mo_*") if p.suffix in (".lua", ".py", ".md")]


def test_clean_undoes_the_setup_from_outside_the_game(tmp_path, monkeypatch):
    """The in-game button needs Modded Online enabled and running. This exists for
    the opposite case: the loader disabled, its mirrored copy of a mod's assets
    still in the pack, and the game refusing to boot because two packs now supply
    the same files. Nothing can run inside a game that will not start."""
    module = spike2()
    packs = tmp_path / "Mods" / "Packs"
    here = packs / "fyi.modded-online-loader"
    (here / "src").mkdir(parents=True)
    (here / "src" / "packSetup.lua").write_text(
        (PACK / "src" / "packSetup.lua").read_text(encoding="utf-8"), encoding="utf-8")
    (here / "src" / "saveShare.lua").write_text(
        (PACK / "src" / "saveShare.lua").read_text(encoding="utf-8"), encoding="utf-8")

    # what a session of hosting leaves behind
    (here / "res").mkdir()
    (here / "res" / "boulder.png").write_text("a hard link", encoding="utf-8")
    (here / "mo_pictures" / "fyi.hdmod" / "looks").mkdir(parents=True)
    (here / "mo_pictures" / "fyi.hdmod" / "looks" / "tree.png").write_text("another", encoding="utf-8")
    (here / "mo_files.txt").write_text("[fyi.hdmod]", encoding="utf-8")
    (here / "mod_info.json").write_text("{}", encoding="utf-8")
    (here / "strings00_mod.str").write_text("text", encoding="utf-8")
    (here / "mo_host.on").write_text("fyi.hdmod", encoding="utf-8")
    (here / "mo_setup_undo.txt").write_text("fyi.hdmod", encoding="utf-8")
    order = packs / "load_order.txt"
    order.write_text(chr(10).join(["--fyi.hdmod", "fyi.modded-online-loader", ""]),
                     encoding="utf-8")

    monkeypatch.setattr(module, "HERE", here)
    monkeypatch.setattr(module, "PACKS", packs)
    monkeypatch.setattr(module, "LOAD_ORDER", order)
    assert module.clean() == 0

    assert not (here / "res").exists(), "the mirrored assets were left behind"
    assert not (here / "mo_pictures").exists() and not (here / "mo_files.txt").exists()
    assert not (here / "mod_info.json").exists(), "the sprite map was left behind"
    assert not (here / "strings00_mod.str").exists()
    assert not (here / "mo_host.on").exists(), "still armed to host"
    restored = order.read_text(encoding="utf-8").splitlines()
    assert restored[0] == "fyi.hdmod", "the mod was not re-enabled"


@pytest.mark.parametrize("borrowed", [False, True])
def test_clean_keeps_what_was_reached_in_the_mods(tmp_path, monkeypatch, borrowed):
    """It is not the setup's. Until dev132 this deleted it. After a session of an older version that ended on a room host's
    save, the next start of the game puts the player's own back, so all of that stays as it is."""
    module = spike2()
    here = tmp_path / "pack"
    (here / "src").mkdir(parents=True)
    for name in ("packSetup.lua", "saveShare.lua"):
        (here / "src" / name).write_text((PACK / "src" / name).read_text(encoding="utf-8"), encoding="utf-8")
    files = {"save.dat": "ten hours", "savegame.sav": "three shortcuts", "savegame.sav.mo_of": "fyi.hdmod",
             "savegame.sav.fyi.hdmod.mo_kept": "two shortcuts", "savegame.sav.fyi.hdmod.mo_older6": "one shortcut",
             "save.dat.randomizer.mo_kept": "an hour", "save.dat.randomizer.mo_played": "", "savegame.sav.mo_before": "the player's"}
    if borrowed:
        files |= {"save.dat.mo_mine": "ten hours", "savegame.sav.mo_absent": "", "mo_own_fields.txt": "shortcuts=1"}
    for name, what in {**files, "mo_host.on": "fyi.hdmod"}.items():
        (here / name).write_text(what, encoding="utf-8")
    monkeypatch.setattr(module, "HERE", here)
    monkeypatch.setattr(module, "PACKS", tmp_path)
    monkeypatch.setattr(module, "LOAD_ORDER", tmp_path / "load_order.txt")
    assert module.clean() == 0
    left = {path.name: path.read_text(encoding="utf-8") for path in here.iterdir() if path.is_file()}
    assert left == (files if borrowed else {
        "save.dat.unknown.mo_kept": "ten hours", "savegame.sav.fyi.hdmod.mo_kept": "three shortcuts",
        "savegame.sav.fyi.hdmod.mo_older7": "two shortcuts", "savegame.sav.fyi.hdmod.mo_older6": "one shortcut",
        "save.dat.randomizer.mo_kept": "an hour", "save.dat.randomizer.mo_played": "", "savegame.sav.mo_before": "the player's"})


def test_clean_never_deletes_through_a_junction(tmp_path, monkeypatch):
    """Deleting a folder of hard links removes those names only. The same recursive
    delete THROUGH a junction destroys the mod it points at."""
    module = spike2()
    here = tmp_path / "pack"
    (here / "src").mkdir(parents=True)
    (here / "src" / "packSetup.lua").write_text(
        (PACK / "src" / "packSetup.lua").read_text(encoding="utf-8"), encoding="utf-8")
    (here / "src" / "saveShare.lua").write_text(
        (PACK / "src" / "saveShare.lua").read_text(encoding="utf-8"), encoding="utf-8")
    (here / "res").mkdir()
    (here / "res" / "keep.png").write_text("the mod's real file", encoding="utf-8")

    monkeypatch.setattr(module, "HERE", here)
    monkeypatch.setattr(module, "PACKS", tmp_path)
    monkeypatch.setattr(module, "LOAD_ORDER", tmp_path / "load_order.txt")
    monkeypatch.setattr(module, "is_reparse_point", lambda p: p.name == "res")

    calls = []
    monkeypatch.setattr(module.shutil, "rmtree",
                        lambda p, **k: calls.append(p))
    monkeypatch.setattr(module.pathlib.Path, "rmdir",
                        lambda self: calls.append(("rmdir", self)))
    module.clean()
    assert calls == [("rmdir", here / "res")], calls
    assert (here / "res" / "keep.png").exists(), "deleted through the junction"
