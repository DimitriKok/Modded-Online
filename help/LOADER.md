# Modded Online: how other mods run inside this one

**The whole brief for hosting mods.** Version 2 was forked from the first Modded Online
(1.0.22 / determinism shim v28) to build one change: *stop injecting code into other
people's mods.* This was written while it was built, and says why it is as it is.

Only one copy of Modded Online may be enabled in `Mods/Packs/load_order.txt`. Two would
both register every callback, and `util.PackDir()` would resolve to whichever the load
order hit first.

---

## The problem being solved

Modded Online makes Spelunky 2 content mods playable in networked co-op by running a
full lockstep simulation: the world is generated locally on every machine from a
shared adventure seed, and only inputs travel. That only works if every machine's Lua
behaves identically, and content mods are full of things that do not — `math.random`
drift, wall-clock timers, `pairs()` iteration order, per-run state that leaks across
runs.

The fix at the time of this fork was `src/shimInjector.lua`: **8,758 lines** (9,636
by the end) that prepend a ~870-line
payload into each content mod's `main.lua` on disk, with 27 archived payload versions
kept verbatim so an old block can be stripped by exact text on upgrade.

It works. It is also the thing to remove. Editing someone else's mod on disk is the
design flaw, and it drags along a marker/archive/strip protocol, a version treadmill,
and an entire class of bug that comes from being a guest inside another chunk — v25
shipped a callback registered above its own `local function`, which handed Playlunky a
`nil` and produced a boot-time Lua error plus a silently disabled fix.

## The approach

**Stop being a mod that patches other mods. Become the thing that runs them.**

Modded Online reads a content mod's Lua off disk and executes it inside *its own* Lua
state, against an `_ENV` it constructs — deterministic `math.random`, ordered `pairs`,
a simulation-derived clock. The mod never sees the real primitives, and no file on
disk is ever modified. This is the Forge/Fabric + Mixin arrangement: transform at
load, never touch the artifact.

The determinism logic survives — it is still needed, and the shim's version of it is
correct and field-proven. What dies is the *injection*.

## Verified facts this rests on

Each was checked against this install, not assumed:

1. **Playlunky gives every pack its own Lua state, with no channel between them.** No
   `package` table at all. Proven by a probe shipped in shim v23, which printed
   `package=false loaded=nil modules=0 keys=[] Sp25GameClass=true GameLib=true`.
   Non-`unsafe` mods have no `io` either, and `user_data` belongs to the script that
   wrote it. This is *why* injection was the only way in.
2. **Modded Online is `unsafe = true`** (`main.lua`), so it has real `io` and can read
   another pack's source.
3. **Asset-only packs work.** Five *enabled* packs — `Ralsei`, `HDGrass`, `Mooch`,
   `Better Neko Arc`, `fyi.awful-olmectm` — have no `main.lua` at all, just `Data/`.
4. **Playlunky mounts assets only for enabled packs.** `spelunky.log` shows mounts for
   exactly the nine enabled entries and none of the commented-out ones. This is the
   one real blocker: disabling a mod to stop its Lua also unmounts its assets.
5. **Spelunky 2.5 splits cleanly along that line:**
   - assets — `Data/`, `res/`, `soundbank/`, `shaders_mod.hlsl`
   - code — `main.lua`, `sp25debug1.lua`, `src/`
   - state — `save.dat`
6. **Playlunky does not serve a pack's PNGs to the game.** It converts them to `.DDS`
   into `Mods/Packs/.db/Mods/<pack>/` and mounts that *alongside* the pack — `.db\Mods\X`
   first, then `Mods/Packs\X`. For 2.5 that processed tree is **170 MB of `Data` and
   2.1 GB of `res`**, and `Data/Textures/border_main.png` reaches the game only as
   `.db/.../Data/Textures/border_main.DDS`.

   This is why Spike 2's first run changed world generation but no textures: `.lvl`
   files need no conversion and worked immediately, while the raw PNGs we junctioned in
   were catalogued (a 45 KB `mod.db` appeared for us) but never converted — and 2.5's
   own `.db`, where every converted texture already sits, is not mounted while 2.5 is
   disabled. **A hosted mod needs both trees linked, source and converted.**
7. **2.5 imports through `SafeImport({ path = "src.game" })`** (defined in
   `src/helpers.lua`), including root-level modules like `"sp25debug1"`. Emulating
   that one function is most of the module loader.
8. **The engine's `require` gives `true` for a file that returns nothing**, and nil only for one that is not there
   (Overlunky's `lua_require.cpp`, and Lua's own rule). Ours gave nil for both until dev134, and a mod that looks stopped at the
   first of its own files. It looks for a file next to the one that asks, then in the mod's folder, then for an unsafe script in the
   game's, each time as `name.lua` and `name/init.lua`.
9. **A picture can be anywhere in a pack.** For a script's `texture_path` the game gets
   `Mods/Packs/.db/Mods/<pack of the script>/<the same path>.DDS`, and Playlunky converts every picture of a pack that is on, in any folder.
   Only the pack is ours. See "Files from anywhere" below.

## Plan

Strangler pattern. `src/shimInjector.lua` stayed until the loader could carry a real
run; it was deleted at the end, not the start. **Done** -- see CHANGELOG 2.0.0-dev42.

**Spike 1 — does the module graph even load?** *(in progress)*
Load 2.5's `main.lua` and every module it imports into a sandbox, with all
registration APIs stubbed so nothing reaches the engine. Report: modules loaded,
callbacks it wanted, globals it read that we did not provide, first error and where.
This flushes out the loader-emulation gap in one sitting. `src/modHost.lua` is this.

**Spike 2 — assets without the mod's Lua.** *(PASSED)*
`tools/spike2.py`. The brief originally called for a separate assets-only twin pack.
Reading the API definitions 2.5 bundles says that is the wrong shape:

    spel2-part1.lua:685   "List files in directory relative to the script root"
    spel2-part1.lua:1472  "Loads a sound from disk relative to this script"

and 2.5 loads its atlases by relative path — `textureDef.texture_path =
"res/ATLASES/textures1.png"` (`src/theming/textures.lua:45,100`). If Overlunky resolves
those against **the calling script's** root, a mod hosted inside Modded Online resolves
them against *our* root, not its own. So the assets belong **inside the loader pack**,
not beside it — one pack, which also gets them mounted for free.

Two consequences worth carrying:

* That rule is documented for `list_dir` and `create_sound`. Whether `define_texture`
  follows it is an inference; booting the game is what settles it, and it is the single
  most load-bearing unknown left in this design.
* If it holds, **one hosted content mod at a time.** Two mods' asset trees would
  collide inside our single pack root (both may ship `res/ATLASES/textures1.png`), and
  namespacing them means rewriting the paths in their code — which is the thing this
  whole build exists to stop doing.

Junctions rather than copies: `res/` alone is 277 MB, `mklink /J` needs no elevation
(verified), and a junction tracks the real folder so a 2.5 update is picked up instead
of going stale. `shaders_mod.hlsl` is a single file, so it is copied and will go stale.

(What came of the two, by dev135: `define_texture` does follow it, and only one mod can have `Data`, `res` and `soundbank` here. Pictures from any
other folder do have a place for each mod, and no path in a mod's code is changed for that: the loader says the other one to the game. Each file has a
hard link of its own now. The top of `src/packSetup.lua` says why no junctions.)

*Result, from two boots with 2.5 disabled and the loader pack enabled:* the first
linked only the source assets and changed **world generation but no art**; the second
also linked the converted `.db` tree and 2.5's textures appeared on the main menu. Both
halves of a hosted mod's assets now serve from our pack with the mod itself disabled,
which is what Spike 2 set out to prove.

Custom entities do not spawn, correctly — they are defined and placed by 2.5's Lua.
What is on screen is 2.5's art plus its 35 vanilla-named `.lvl` replacements, which
need no code; its 52 `sp25-*.lvl` custom-world files stay dormant because only its Lua
selects them. That line — assets yes, behaviour no — is exactly the boundary this spike
was drawn to find.

**Spike 3 — reach 1-1.** *(PASSED)*
Registrations live, gated on the `mo_host.on` flag file. From the log of the boot
that worked:

```
Playlunky :: Mod fyi.spelunky-25-2 registered as a script mod ...   (0 occurrences)
[fyi.modded-online-loader]: [ModdedOnline] mod host: LOADED
    | 633 modules, 633 chunks, 214 registrations, 8 unknown globals
```

Playlunky never loaded 2.5. Modded Online did, inside its own Lua state, and the game
came up with 2.5's worlds, art and **custom entities**. 633 modules rather than the
headless spike's 56, because in the real game `game:init()` runs `Hooks.runHooks`,
which pulls in every per-world hook module.

That also settles Spike 2's open question: the custom entities arrived with their
sprites, so `texture_path = "res/ATLASES/..."` did resolve against *our* pack root.
The assets-inside-the-loader-pack shape is correct, and the one-mod-at-a-time
constraint that follows from it is real.

Three globals surfaced that the headless run had not, and all three are the same
read-then-default idiom as the original five — `newItems.lua:105` is literally
`if Sp25FireproofManager ~= nil then`. Nothing missing.

**The mechanism is proven. What is not yet built is everything that made the shim
worth having** — see below.

## Where this actually stands

The loader runs a total conversion with nothing injected. It does **not** yet make it
deterministic: the sandbox currently hands the mod the raw `math.random`, the raw
`pairs` and the engine's own `get_frame`/`get_ms`. A networked run today would desync
exactly as it did before any shim existed.

In order:

1. **Port the determinism guarantees into `newSandbox`.** *(core done — `src/determinism.lua`)*
   Universal parts apply to **every** hosted mod: ordered `pairs`, a private
   generator, the simulated clock and the per-hook PRNG anchor.
   Per-mod behaviour is now an **adapter** that feature-detects rather than an inline
   `if` for a mod somebody happened to have tested — a mod matching no adapter still
   gets the whole core.

   Two things changed shape in the move. The mod gets its **own** generator
   (splitmix64 since dev138) rather than Lua's: hosting puts it in our state, where `math.randomseed`
   would reach the generator `netCore.lua:183` seeds from the wall clock. And ordered
   `pairs` is now **on by default** — the payload enabled it only for mods it had
   already watched desync, which is no help to a mod nobody has tested.

   **Still to port, both mod-specific and both behind real desyncs:**
   - the **2.5 adapter** — `resetGame` as a new-run equaliser and the world-state
     capture. These fixed the last two desyncs before this fork, so a networked run
     without them regresses to those.

     The **world mailbox** is no longer the shape of the answer. It smuggled four
     bytes through `state.arena.player_lives` because Playlunky gives two packs no
     channel between them — and hosting removed that barrier entirely: the mod's
     world counter is a value in its own module table, in our state, readable
     directly. The loader-side half was removed in dev44 rather than left looking
     like a working feature; it could not fire, because the only thing that ever
     wrote the PUB tag was the injected block.
   - the **liquid snapshot**, which the payload gated to run-plan/HD mods.
2. **A two-machine run.** Same seed, identical floors, no desync. Until that passes
   the loader is unproven for the only purpose it has.
3. ~~**`save.dat`.** `ON.SAVE`/`ON.LOAD` fire for our script now, so a hosted mod's
   progress writes into our pack and its existing save is orphaned. Route it back.~~ **Done**: `src/saveShare.lua`,
   since dev133 with a text for each mod.
4. ~~**Only then delete `shimInjector.lua`.**~~ **Done** (2.0.0-dev42), along with
   `optionSync.lua` and the world mailbox in dev44: both were halves of mechanisms
   whose other half lived in the injected block. They stopped being loaded then, but
   the two files and their tests stayed in this repository until 2.0.0-dev67.
5. **Packaging.** Today this needs hand-run junctions, a `load_order.txt` edit and a
   flag file. For anyone but us it has to become something the mod does from its own
   menu — and the two-states-only rule (`tools/spike2.py`) has to be enforced there
   too, because mixing them mounts every asset twice and crashes the game on boot.

## Files from anywhere

Since dev135 a mod can keep its files wherever it likes. Until then a hosted mod had only what is in its folders `Data`, `res` and `soundbank`.

- **Pictures** are linked into our pack one by one, to `mo_pictures/<mod>/<their path in the mod>` (`src/packSetup.lua`, "pictures from anywhere, and updates of a mod").
  `define_texture`, `get_texture` and `reload_texture` say that path to the game and leave the mod's definition as it was (`src/modHost.lua`). A picture that Playlunky has not
  converted is refused, because the game closes without a word if it is asked for one.
- **Everything else that a script opens**, a sound, a bank, an image, `io.open_mod` and `list_dir`, is found in the mod's own folder: `../<mod>/path` for what only the
  engine can open (`src/modHost.lua`, "the mod's own files"). `io.open_data` has a folder for each mod, as if it ran by itself.
- **`load`, `loadfile` and `dofile`** run among the mod's own globals.
- **An update of a mod** is noticed at the next start. A hard link goes on to be the old file when a new one takes its place, so until dev134 the new scripts met the old levels
  and pictures. `mo_files.txt` has the size and the time of each file that has come here. If one has changed, it comes again and the game asks for one more restart.
- Playlunky's list of what it has converted (`mod.db` in our folder of `.db`) has to go whenever some of its pictures are taken away: it does not look if they are still there.

## The start of the game, which a hosted mod has missed

A mod that Playlunky runs by itself is there from the start of the game and hears of every screen: the logo, the intro, the prologue, the title, the menu. Ours is marked as unsafe, and Playlunky has such a one off at
every start until the player ticks it, in the main menu. So a hosted mod's callback for `ON.LOGO` was never run until dev136, in a room or alone. All that a mod can do there is to set itself up, because there is nothing on that screen
but the picture. HDmod keeps Olmec in his first phase there, once for as long as the game runs.

Since dev137 each of them is run once as we start (`src/modHost.lua`, "the start of the game that a hosted mod has missed"): after the callbacks for `ON.LOAD` and before those for the menu, in the order in which they were registered.

- What is said there about where the game goes next does not count. A mod that skips the intro would take the player out of the main menu.
- `ON.INTRO`, `ON.PROLOGUE` and `ON.TITLE` are not done. Those are scenes, and what a mod does to one is gone with it. The log names the mods that have something for them: `That is not done: a mod: 2 for ON.INTRO`.
- If the engine gets to run one of them by itself, because the logo is still there or comes again, it is not run a second time by us.
- It is run on the player's own progress. In a room every mod is given what the room's host has, and its callback for `ON.LOAD` runs again for that, but not the one for `ON.LOGO`. So a mod that builds its levels by what somebody has reached has to look
  that up as it builds them, or in its callback for `ON.LOAD`, and not only at the logo. HDmod looks up the unlocked characters at the logo and for each level.

## What a mod may go by in a room

Every game in a room simulates the whole world. So whatever a mod does to the world has to come out the same on all of them. Hosting sees to `pairs`, `math.random`, the game's
dice, `get_frame`, `get_ms` and the order of the callbacks. Much of what else a script can ask is about that one player's PC. It may decide about pictures and sounds, and
never about where somebody is, what is there or what somebody gets:

- **The camera and the screen.** Each player's game has its camera on its own spelunker (`cameraTick` in `src/inputSync.lua`). `state.camera.focused_entity_uid`, `state.camera_layer`,
  `get_camera_position` and `get_zoom_level` say something else on each. The first player is `players[1]`, or whoever `state.items.leader` names. Whether anybody
  looks at a thing has to go by where all the players are.
- **Keyboard, mouse and controllers** (`get_io`, `mouse_position`). What a player presses in the game is in `player.input`, and that is the same everywhere.
- **Settings and options** (`get_setting`, the mod's own options). Where an option changes the world, all players have to choose the same.
- **The PC's own clock** (`os.time`, `os.clock`, `os.date`). Not as a seed either: after `math.randomseed(os.time())` two games can roll something else until the next frame. `math.randomseed()` without a number is all right.
- **What `get_ms` says at one moment.** Only the difference between two moments of a run is the same everywhere, and not across a floor that was loaded again or a door behind which the run's time was put right: each game goes on from its own, so that nothing a mod measures with it (how long a song has played) is over all at once as a run
  begins. **`get_frame` is the same number on every game** (dev139), from the warp into a run on. So `get_frame() % 35 == 0` is true at the same moments everywhere, and `get_ms() % 500 < 250` is not. `get_frame` goes on by some ten seconds
  or more as a run begins, as a floor is loaded again, and at some of the doors at which somebody comes in. It can go back by a few frames at a door, on a game whose party was the last one through it.
  Both go by the run's time, so they stand wherever that does: between two floors, and in a boss's scene (`state.pause & 4`). The game's own would go on there.
- **What comes every so often** (`set_global_interval`) comes at the same frames of a floor everywhere (dev139): one of 35 frames whenever `get_frame()` is a multiple of 35. What the mod sets on that floor counts from there. It goes on between two floors, so the first time behind that can be
  early or late by as long as that took.
  These three are each game's own: `get_global_frame()` and `state.time_startup`, which count from the start of the game, a count of the mod's own that it does not set back as a run begins, and what is left of a `set_global_timeout` that was set before a door,
  because what is between two floors takes as long as it takes on each PC.
- **The pause menu of one player** (`state.pause & 1`). The others play on, and so does that player's world. At `ON.PRE_UPDATE`, `ON.POST_UPDATE`, `ON.FRAME`, `ON.GAMEFRAME` and in its timers a mod does not find that flag in a run (dev139), so `if state.pause == 0` says the same there on every game. As a picture is drawn it is there, for that player's screen.
  While another pause is up, as in a boss's scene or in a menu of the mod's own, it can be there in all of them. So ask for that one flag as a picture is drawn, and nowhere else.
- **What a mod sets up at `ON.START`**, for whoever comes into a run under way (dev131). The game has that on the first floor of a run only, so they never have it, and all of it is missing on their game until the next run begins. HDmod says there when its ghost comes. What has to be there for a
  whole run is better set up as the mod is loaded, or at `ON.LEVEL`. Nor has everybody been in the camp (`ON.CAMP`): a game that was started just as a run begins goes there straight from the main menu.
- **What a mod has decided on the way to a floor** (`ON.LOADING`, `ON.PRE_LOAD_SCREEN`), for whoever comes into the run at that door: they come from the camp and have not been on that way, so the mod rolls something else there. What it
  decides as the floor is built, or on it, is the same.
- **What the game has counted for a player** (`savegame.deaths`, `plays`, points and times, and the journal). What is unlocked and won in `savegame` is the room host's on every game (`SAVEGAME_FIELDS` in `src/saveShare.lua`). These are
  each player's own. A coffin that gets likelier with every death, for one, would be on one game and not on the other.

Nothing of ours notices such a mod. It shows as `PLACED`, `TAKEN` or `CORRECTION` on the same floors again and again. A level that goes round in a circle is the
usual case: it moves whoever comes to one end to the other, and it has to go by the same player in every game. The camera of each game goes along if the player it follows was moved. The
test is to play twice with the same seed and the same buttons, once with the camera on player 1 and once on player 2, and to compare where everybody is.

## What must not regress

The shipping mod took a long time to get right and every mechanism in it has a desync
in the logs behind it. Carry these into the sandbox, do not reinvent them:

- `math.random` seeded per floor from the run seed, and re-anchored at each step of a load (dev138) and every simulated
  frame — a draw taken off the simulated path (a render callback, a frame during a
  lockstep stall) shifts that machine's stream for the rest of the floor.
- **No roll says anything about another one** (dev138). All of those seeds are the run's one
  number with a few bits turned, so the generator has to make something entirely different
  of so small a difference. Until dev137 it did not: what `math.random(4)` came to as a run began settled
  what it came to at every later moment of that run. And whoever rolls at the same moment
  needs a seed of its own: each mod (by the name of its folder), and each callback (by its line and
  its event). Nothing may go into a seed that is not the same for somebody who has come into
  the run later. `tests/test_mod_dice.py`.
- **Ordered `pairs`.** Not cosmetic: iteration order changes how many times the shared
  PRNG is drawn, which changes the world. This is what desynced Randomizer 2.0.
- `get_frame` / `get_ms` derived from `state.time_total`, carrying elapsed time forward
  across a restart. Both failure directions have been seen: the HD
  mod's music faded for minutes one way and overlapped the other. That goes by `get_ms`, so `get_ms` never jumps.
- **`get_frame` is the same number on every game of a run** (dev139). The run's time is, but what it goes on from was
  each game's own. So the relay names one number that no game has reached, and every game's count goes there with its own warp into the run,
  stands until that floor is built, and goes on with the run's time (`module.clockTo` in `src/determinism.lua`, SERVER_MODE.md "The mods' count of frames").
  One clock does for all hosted mods. It moves as an update ends, at each step of a load and with a warp of ours, and never because a mod asks, or what it is told would go by when it last did. `tests/test_mod_clock.py`.
- **One player's pause menu keeps nothing from the mods on that game** (dev139, `module.ownMenu` in `src/inputSync.lua`). The engine has no `ON.GAMEFRAME` for an update at whose end the menu has its flag up. `tests/test_own_pause_menu.py`.
- **On a floor a global interval goes by that count** (dev139, `module.timersGoBy` in `src/modHost.lua`), and not by when it was set. Nor by the run's time, if there is a number: that begins at 0 with every run, so what takes longer than one would never come. `tests/test_mod_clock.py`, `tests/test_hosted_timers.py`.
- **All of this goes by the run's time, so that has to be the same** (dev139). A game whose party was through a door before the others' has another one, and gets the
  room's at the next door. On the way there nothing may go by it: the steps of a load go by the number of the screen (`rollsAnew`). `tests/test_mod_dice.py`, and SERVER_MODE.md "The run's time at a door".
- The per-hook PRNG save / anchor / restore around generation callbacks, and since
  dev75 around ON.LEVEL too.
- dev75 to dev76 hid `FX_WATER_SURFACE` effects from a hosted mod's ON.LEVEL in a room.
  dev76 measured the water on both machines and found it identical, so dev77 shows
  them again: what moved 2.5's streams on BGNY's 2-1 was the callback order below,
  not the water (HANDOFF section 17).
- A hosted mod's PRE_UPDATE, POST_UPDATE, GAMEFRAME and ON.FRAME are skipped on frames the lockstep gate held, and its global timers
  count only frames the world moved (dev78). The engine's frame counter moves on a
  held frame, so anything a mod counts in those counts the network. The gate decides
  each update before any of the mod's PRE_UPDATE code runs (`InputSync.gateFirst`).
- **ON.FRAME is for floors only** (dev138). The engine runs it at the end of an update that has
  moved the level's time, on a floor and on no other screen, and as a floor begins as well (with ON.LEVEL,
  the time at 1, or 0 on one that opens with a scene). ON.GAMEFRAME is for the camp, a transition, the death screen and the arena
  too, and comes only once the floor has faded in. Until dev137 the first ran as the second, and HDmod's idol
  trap went off between two floors, because the idol's uid was something else's there. `tests/test_frame_on_floors.py`.
- **What comes at the end of an update is one pass** (dev138). Nobody sends ON.START, SCREEN, LEVEL, FRAME, GAMEFRAME, LOADING
  and those of the other screens. The engine goes once through all callbacks of a script and runs each whose event has come
  (`LuaBackend::update`), so a mod hears of them in the order in which it registered its callbacks. In a room we do the same in one go, on whichever of them
  the engine comes to first: ours that go first, all of the mods' in that order, ours that go last. Then a restart (RESET), and after it the way out of a screen (LOADING at 1 and 2). Until dev137
  each event had a pass of its own, and a mod heard of a run's first floor before it heard that the run had begun. `tests/test_end_of_an_update.py`
  runs mods made up by chance once by themselves and once hosted, and compares what they hear.
- Callback ordering. In the shim this was fragile because the payload was a guest.
  Hosting does NOT make it ours, though this file used to say so: Overlunky keeps a
  script's callbacks in a `std::unordered_map` keyed by id and fires them in hash
  order, and the ids differ between machines. Registering first does not mean
  running first, for our callbacks or the mod's. In a room we run a hosted mod's callbacks
  in the order in which it registered them ourselves: those for ON.LEVEL since dev77 (HANDOFF section 17), those
  for the other events around a load and an update since dev86. dev78 makes the lockstep gate's decision come
  first for a hosted PRE_UPDATE whatever the order (HANDOFF section 19).

## Open questions

- ~~**`save.dat`.** `ON.SAVE`/`ON.LOAD` fire per script, so a hosted mod's save handler
  writes into *our* pack.~~ Answered in dev133: each hosted mod loads and saves a text of its own through
  `SaveShare.context` and never through the engine. A `savegame.sav` that a mod brings is another matter. The engine
  knows it by that name only, so our folder has one place for it: of several ticked mods with one, the mod with files of
  its own has it, and the others run without theirs.
- **`meta.unsafe`.** 2.5 declares itself safe; hosted inside us it inherits our unsafe
  privileges. A real security downgrade — say so plainly in the UI.
- **The old way to be called.** A script can have global functions named `on_level`, `on_start`, `on_screen`, `on_frame`, `on_camp`, `on_transition`,
  `on_death`, `on_win` and `on_guiframe` in place of callbacks. Overlunky calls them deprecated, and looks for them among the script's own globals. A hosted
  mod's are in its sandbox, so nobody calls them. HDmod's public copy has none. Not built, because nobody has asked for it.
- **Options UI.** `register_option_*` is per-script; a hosted mod's settings would
  appear under Modded Online's entry.
- **Error attribution.** Use `load(src, "@fyi.spelunky-25-2/src/game.lua")` so
  tracebacks name the mod's file. Better than today, but only if it is done.
- **Which Playlunky per-pack APIs are we not emulating?** Spike 1 answers this. Every
  gap found is also the precise thing worth requesting upstream.

## The alternative that is still better, if it is available

The single highest-leverage fix is not in this repo: **patch Playlunky itself** to give
every script state a deterministic environment behind a `deterministic_mode=1` ini
flag. Same logic as the shim, ~200 lines of C++ at `sol::state` creation, and it fixes
this for every mod and every user, forever. Factorio and Roblox both put determinism
in the loader for exactly this reason. This build is what you do if that PR is not an
option — it needs nobody's permission.

## Working here

Same toolchain as the parent:

```bash
py -m pytest tests/ -q
```

`luaparser` for the Lua, `lupa` to execute it against stubs. The house rule is that
every mechanism has a test that would have caught the bug it exists for.
