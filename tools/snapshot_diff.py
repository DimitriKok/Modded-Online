"""Compare two snapshots the snapshot experiment dumped (see SNAPSHOT_EXPERIMENT.md).

Two machines in a networked run each dump `mo_snapshot_s<seq>_f<offset>_slot<n>.json`
at the same lockstep frame. In sync, what differs between the two is what a state
correction could NOT carry as-is (it is local to a machine). Then how big the
snapshot is, raw and compressed, says what a correction costs to send.

    py tools/snapshot_diff.py A.json B.json        compare two
    py tools/snapshot_diff.py --size A.json        just the sizes
    py tools/snapshot_diff.py --pairs FOLDER       every seq/offset two slots both dumped

The round trip's dumps (mo_snapshot_trip<n>_*.json) compare the same way:
`_played` against `_replayed`, `_saved` against `_loaded`.
"""

from __future__ import annotations

import argparse
import collections
import json
import pathlib
import re
import sys
import zlib

# One UDP datagram the game reads (netCore reads 32 KB at most).
DATAGRAM = 32 * 1024


def load(path: pathlib.Path) -> tuple[dict, dict, bytes]:
    raw = path.read_bytes()
    doc = json.loads(raw.decode("utf-8"))
    return doc.get("meta", {}), doc["snapshot"], raw


def same(a, b) -> bool:
    if a == b:
        return True
    return isinstance(a, float) and isinstance(b, float) and a != a and b != b


def diff(a: dict, b: dict) -> dict:
    """What differs, by field and by entity type."""
    out = {
        "state": sorted(k for k in set(a["state"]) | set(b["state"])
                        if not same(a["state"].get(k), b["state"].get(k))),
        "prng": a.get("prng") != b.get("prng"),
        "seed": a.get("seed") != b.get("seed"),
        "run": a.get("run") != b.get("run"),
        "missing": [], "extra": [],
        "fields": collections.Counter(),
        "by_type": collections.defaultdict(collections.Counter),
        "entities": 0,
        "examples": [],
    }
    ea, eb = a.get("entities", {}), b.get("entities", {})
    for uid in sorted(ea, key=int):
        if uid not in eb:
            out["missing"].append((uid, ea[uid].get("type")))
            continue
        differs = False
        for name in sorted(set(ea[uid]) | set(eb[uid])):
            va, vb = ea[uid].get(name), eb[uid].get(name)
            if not same(va, vb):
                differs = True
                out["fields"][name] += 1
                out["by_type"][ea[uid].get("type")][name] += 1
                if len(out["examples"]) < 15:
                    out["examples"].append(f"uid {uid} type {ea[uid].get('type')} {name}: {va!r} vs {vb!r}")
        out["entities"] += differs
    out["extra"] = [(uid, eb[uid].get("type")) for uid in sorted(eb, key=int) if uid not in ea]
    return out


def identical(d: dict) -> bool:
    return not (d["state"] or d["prng"] or d["seed"] or d["missing"] or d["extra"] or d["fields"])


def sizes(raw: bytes, snap: dict) -> str:
    packed = len(zlib.compress(raw, 9))
    fits = "fits" if packed <= DATAGRAM else f"needs {-(-packed // DATAGRAM)}"
    return (f"{snap.get('count', len(snap.get('entities', {})))} entities, "
            f"{len(raw):,} bytes raw, {packed:,} compressed ({fits} 32 KB datagram(s)); "
            f"once a second = {packed * 8 / 1000:,.0f} kbit/s per player")


def report(path_a: pathlib.Path, path_b: pathlib.Path) -> bool:
    meta_a, a, raw_a = load(path_a)
    meta_b, b, raw_b = load(path_b)
    print(f"A: {path_a.name}  {meta_a}")
    print(f"   {sizes(raw_a, a)}")
    print(f"B: {path_b.name}  {meta_b}")
    print(f"   {sizes(raw_b, b)}")
    d = diff(a, b)
    if identical(d):
        print("IDENTICAL" + ("  (hosted mod state digest differs)" if d["run"] else ""))
        return True
    print(f"DIFFERENT: {d['entities']} entities differ, {len(d['missing'])} only in A, "
          f"{len(d['extra'])} only in B")
    print(f"  state fields: {', '.join(d['state']) or 'none'}")
    print(f"  prng {'DIFFERS' if d['prng'] else 'same'}, seed {'DIFFERS' if d['seed'] else 'same'}, "
          f"hosted mod state {'DIFFERS' if d['run'] else 'same'}")
    if d["fields"]:
        print("  fields that differ (entities):")
        for name, n in d["fields"].most_common():
            print(f"    {name:18} {n}")
        print("  by entity type:")
        for etype, counter in sorted(d["by_type"].items(), key=lambda kv: -sum(kv[1].values()))[:15]:
            print(f"    type {etype}: " + ", ".join(f"{k} x{v}" for k, v in counter.most_common()))
    for uid, etype in (d["missing"][:5]):
        print(f"  only in A: uid {uid} type {etype}")
    for uid, etype in (d["extra"][:5]):
        print(f"  only in B: uid {uid} type {etype}")
    for line in d["examples"]:
        print(f"  e.g. {line}")
    return False


NETWORKED = re.compile(r"mo_snapshot_s(\d+)_f(\d+)_slot(\d+)\.json$")


def pairs(folder: pathlib.Path) -> bool:
    groups = collections.defaultdict(list)
    for path in sorted(folder.iterdir()):
        m = NETWORKED.search(path.name)
        if m:
            groups[(int(m[1]), int(m[2]))].append(path)
    ok = True
    found = False
    for key in sorted(groups):
        dumps = groups[key]
        for other in dumps[1:]:
            found = True
            print(f"--- seq {key[0]} offset {key[1]}")
            ok = report(dumps[0], other) and ok
            print()
    if not found:
        print("no seq/offset dumped by two slots in this folder")
    return ok


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="*", type=pathlib.Path)
    parser.add_argument("--size", action="store_true", help="only print the sizes of each file")
    parser.add_argument("--pairs", type=pathlib.Path, help="compare every pair in a folder")
    args = parser.parse_args(argv)
    if args.pairs is not None:
        return 0 if pairs(args.pairs) else 1
    if args.size:
        for path in args.files:
            _, snap, raw = load(path)
            print(f"{path.name}: {sizes(raw, snap)}")
        return 0
    if len(args.files) != 2:
        parser.error("give two snapshots to compare (or --size / --pairs)")
    return 0 if report(*args.files) else 1


if __name__ == "__main__":
    sys.exit(main())
