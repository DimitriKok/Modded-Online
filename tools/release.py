"""Make the archive that players get, out of this folder.

    python tools/release.py 2.0.0               # Modded-Online-2.0.0.zip next to this folder
    python tools/release.py 2.0.0 --out FOLDER

Only what is in FILES goes in, so nothing of this machine can: no settings, ids, logs or passwords, no tests and no notes for
developers. Two things are different from here:

- main.lua gets the plain version that is given. That is what makes it a released build: the files that switch something for a test do
  nothing in it any more, and TEST PLAYERS is not offered (`IsRelease` in src/util.lua, tests/test_release.py).
- The README ends before its part for developers, because the files that it names there are not in the archive.

(And git may have given every line another end, on Windows. Here all have the same again.)

It is one folder, `Modded Online`, to be unpacked into Mods/Packs. The server for HOSTING.md is in it as well. In a git checkout it
refuses if one of the files is not as it was last committed: what goes out should be what was tested. It uploads nothing.
"""

from __future__ import annotations

import argparse
import pathlib
import re
import subprocess
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
FOLDER = "Modded Online"
FILES = (
    "main.lua",
    "src/*.lua",
    "README.md",
    "HOSTING.md",
    "SERVER_MODE.md",
    "server/server.py",
    "server/referee.py",
    "server/intake.py",
    "server/client_bridge.py",
    "server/server_version.py",
    "server/load_test.py",
    "server/install.sh",
    "server/modded-online.service",
    "server/DISCORD.md",
    "server/discord_config.example.json",
)
FOR_DEVELOPERS = "\n## For developers\n"


def names(root: pathlib.Path) -> list[str]:
    """What goes in, as it is called in this folder."""
    found = []
    for pattern in FILES:
        here = sorted(path.relative_to(root).as_posix() for path in root.glob(pattern) if path.is_file())
        if not here:
            raise SystemExit(f"{pattern} is missing in {root}")
        found += here
    return found


def contents(root: pathlib.Path, version: str) -> dict[str, bytes]:
    """The archive's files by their names in it."""
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise SystemExit(f"A released build has a plain version such as 2.0.0, and not {version}.")
    files = {name: (root / name).read_bytes().replace(b"\r\n", b"\n") for name in names(root)}
    files["main.lua"], times = re.subn(rb'(?m)^(    version = )"[^"\r\n]*"', rb'\1"' + version.encode() + b'"', files["main.lua"])
    if times != 1:
        raise SystemExit("main.lua does not have its version where it is looked for.")
    readme = files["README.md"].decode("utf-8")
    if readme.count(FOR_DEVELOPERS) != 1:
        raise SystemExit("README.md does not have its part for developers where it is looked for.")
    files["README.md"] = readme.split(FOR_DEVELOPERS)[0].encode("utf-8")
    return files


def changed(root: pathlib.Path) -> list[str]:
    """Which of the files are not as they were last committed. None if this is no git checkout."""
    try:
        told = subprocess.run(["git", "status", "--porcelain", "--", *names(root)], cwd=root, capture_output=True, text=True)
    except OSError:
        return []
    return told.stdout.splitlines() if told.returncode == 0 else []


def build(root: pathlib.Path, version: str, out: pathlib.Path) -> pathlib.Path:
    files = contents(root, version)
    archive = out / f"Modded-Online-{version}.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            entry = zipfile.ZipInfo(f"{FOLDER}/{name}", (2000, 1, 1, 0, 0, 0))  # the same files make the same archive
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.create_system, entry.external_attr = 3, 0o644 << 16
            z.writestr(entry, data)
    return archive


def main() -> int:
    parser = argparse.ArgumentParser(description="Make the archive that players get.")
    parser.add_argument("version", help="a plain one, such as 2.0.0")
    parser.add_argument("--out", type=pathlib.Path, default=ROOT.parent, metavar="FOLDER")
    args = parser.parse_args()
    dirty = changed(ROOT)
    if dirty:
        print("These are not as they were last committed, so this would not be what was tested:", *dirty, sep="\n  ")
        return 1
    archive = build(ROOT, args.version, args.out)
    with zipfile.ZipFile(archive) as z:
        print(f"{archive}: {len(z.namelist())} files, {archive.stat().st_size / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
