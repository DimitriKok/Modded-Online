# The snapshot experiment

**Status: written and tested against a fake engine; not yet run in the real game.**

Phase 2 sends corrections from the simulation server's world to the players.
Phase 3 rolls a player's game back to the server's state. Both depend on how the
game's state can be **saved, restored and moved**, and nobody has measured that.
This experiment does: `src/snapshotProbe.lua` in the game, and
`tools/snapshot_diff.py` to read the results.

## What it answers

| Question | How | Why it matters |
|---|---|---|
| **1. Does a load restore everything?** | Solo: save, keep playing, load, then compare what Lua can see with what it saw at the save. | If the engine's own save state misses things, it isn't a usable snapshot for anything. |
| **2. Does the world replay identically?** | Solo: record the pad for N frames and capture; load; replay *the recorded inputs* (the pad is ignored) and capture again. | This is what rollback (phase 3) is: same state plus same inputs must give the same world. |
| **3. How much does a hosted mod keep outside the save?** | The hosted mods' run fingerprint (`ModHost.runStateDigest`) at every step. | 2.5's state lives in Lua, not in the engine's memory, so a save state can't restore it. This shows how much that matters. |
| **4. What do two machines' worlds look like at the same frame?** | Online: every machine dumps a snapshot at fixed lockstep offsets on every floor, then you diff the dumps. | Shows which fields a correction can carry as-is, and how big a correction is, raw and compressed. |

**What it can't answer:** whether the save state's *raw memory* can be copied to
another machine. Lua can't read those bytes; that needs a native helper. Questions
1–3 say whether that helper is worth writing. Question 4 covers the alternative:
a serializer of our own, built from fields Lua can read.

## Running it

Create **`mo_snapshot.on`** in the pack folder (empty = the defaults), and restart
the game. Optional `key=value` lines:

| Key | Default | Meaning |
|---|---|---|
| `after` | 180 | simulated frames into a level before the save |
| `frames` | 300 | frames recorded, then replayed (5 s) |
| `runs` | 3 | round trips per session, one per level at most |
| `slot` | 1 | the game's save-state slot (1–4; the game only uses them online) |
| `at` | 60,600 | lockstep offsets dumped on each floor of a networked run |

### Questions 1–3: solo

Start an ordinary run (**not** in a Modded Online room) and play normally. Keep
moving, jumping and using items: the more that happens in the recorded frames, the
more the test proves. On each level it saves, records, loads (the game jumps back
about 5 s), replays your recorded inputs, and writes the verdict to
**`mo_snapshot_report.txt`**:

```
round trip 1 on 1-2-1/2, 300 frames:
  load restores what was saved: IDENTICAL
  replay reaches the same world: IDENTICAL (hosted mod state differs)
  hosted mod state digest: saved 812, after 300 frames 845, after the load 845, after the replay 878
```

It also writes four dumps per trip: `mo_snapshot_trip<n>_{saved,loaded,played,replayed}.json`.
To see exactly what differs:

```
py tools/snapshot_diff.py mo_snapshot_trip1_played.json mo_snapshot_trip1_replayed.json
```

Pausing doesn't count as frames. Leaving the level mid-trip aborts that trip, and
the report says so. **Run it twice:** once with no content mods, then with 2.5
hosted, so the engine and the mod can be told apart.

### Question 4: two machines

Put the flag on both machines and play a normal Modded Online run together. Nothing
is saved or loaded in a room; each machine dumps
`mo_snapshot_s<seq>_f<offset>_slot<n>.json` at the same simulated frame. Put both
machines' files in one folder and run:

```
py tools/snapshot_diff.py --pairs FOLDER
```

For each floor that prints IDENTICAL or the fields that differ. It also prints the
size: entities, bytes raw and compressed, whether one 32 KB datagram holds it, and
the bandwidth if sent once a second.

## Reading the results

- **1 and 2 IDENTICAL, without mods:** the engine's save state is a complete
  snapshot, and rollback works within one machine. A native helper to move it
  between machines is worth trying next.
- **1 IDENTICAL, 2 DIFFERENT:** the load restores what Lua can see, but something
  outside it (an internal timer, the audio, a cache) changes the future. Rollback
  on save states is out until that's found. The `examples` lines show the first
  entity and field to differ.
- **1 DIFFERENT:** the save state doesn't restore some fields. The report names
  them. Those are fields a serializer of our own would have to carry.
- **The hosted mod digest moves through the load** (expected): 2.5's state isn't
  in the save. Rollback with 2.5 also needs the mod's own run state captured
  (`Determinism.captureRunFor`, which the rejoin handover already uses).
- **Question 4 IDENTICAL on every floor:** the fields Lua reads are the same on
  every machine in sync, so a correction built from them can be applied anywhere.
  A field that differs while the machines are in sync is local to one machine, and
  a correction must leave it out.

## What happens in the code

- `src/snapshotProbe.lua` reads the flag once at load and is inert without it. It
  registers one POST_UPDATE tail. Its PRE_UPDATE half is called from the head of
  inputSync's gate, the first thing in every update, so the replayed input is in
  the pad slot before anything else, a hosted mod included, reads it.
- A snapshot covers every entity (type, position, layer, flags, velocity, health,
  state, timers, owner, held item, overlay), the run's counters on the engine
  state, the ten PRNG pairs, the adventure seed and the hosted mod digest. It's
  written as JSON with sorted keys and full-precision floats, so two machines in
  the same state write the same bytes.
- Every report line is flushed as it's written. If `load_state` crashes the game,
  the last line is "about to load".
- The tests (`tests/test_snapshot_probe.py`) use a fake engine with save states:
  a faithful one round-trips IDENTICAL, one whose load misses a field is reported
  naming it, the replay is driven by the recording and not the pad, and nothing
  round-trips inside a room.
