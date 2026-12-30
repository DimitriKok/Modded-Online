# Modded Online • handoff to Claude Opus

**Current build** — `2.0.0-dev139`, Python relay `1.0.40`, rollback revision
`26`. The game talks to the relay by itself, so players need no Python. The relay is a service of the Ubuntu machine with an
installer. The table under "Recent changes" has the builds before it in one line each.

**What has been played.** On 23 December 2026 the owner played dev117 to dev119 and called all
three good, dev120 from 1-1 to 7-2 without a fault (room SDKY), dev121 with `mo_part.on` (room
GJYD: bringing a spelunker back in mid-level with `spawn_player` works in the real game) and
**dev123 with `mo_part.on` and `mo_world.on`** (room RAJY, below): bombs and ropes "perfect", the
world right but for gold, the look of a block, and fish that stayed away. Dev124 fixed those three,
and the owner called it good the same day. Dev125 did not get the server back (room FTXT, below), and
the owner called **dev126 good** the same day. **Dev127 "worked really well"** (room UNUJ, below), so the five stages of
the plan before this one are all played. On 28 December 2026 they played dev137 with HDmod (room PVLM, below), and 2.5 as well. Of what dev128 to
dev136 brought they have said nothing yet, but for what is said below about HDmod, so **the tests of those are still to be played**. TESTING.md has one for each, and at its head the order to play them in. On 27 December 2026 the owner started dev134 with another mod of theirs, and that mod did not run at all (item 26, dev135).

**HDmod.** On 27 December 2026 the owner reported that the game closes as HDmod's tutorial opens its own journal, "even if it's in single player". Dev136 is the answer (item 27). On 28 December
they wrote that they had played that tutorial through in multiplayer, and real runs as far as Olmec. So the journal seems to work in the real game. They did not say so, nor on which build it was, and sent no log. They
had found two more faults: the camp went on to begin with the first time, and Olmec was in his second phase and there twice. Dev137 is the answer to both (items 30 and 31).

**PVLM.** The same day two players had an evening with dev137: "in terms of hdmod, it seemed to work as intended". There was a red Lua error on the screen after 4-2, out of HDmod's idol, and that was ours (item 32). And with 2.5 "you get a random boss
normally. since the update, we have only gotten olmec". That can be ours or luck (item 33). Dev138 is the answer to both. They sent a picture and no logs (the line numbers in it are those of dev137), and nobody here has 2.5's source. They have not said yet if they have tried it.
On 29 December 2026 they asked for the common count of frames, which had come up on the way. That is dev139 (item 34), with three more of that kind that were found as it was made (items 34 and 35). Nobody has reported a fault that comes from any of the four.

**The goal** (the owner, 24 December 2026): the last big piece before a public release. The server runs as a console
program, without Spelunky 2, because nobody can run a whole game for each room on a public server. The players' games
keep simulating the world. The relay becomes a **referee** that compares what they report. Six phases, each a playable build
with one focused in-game test. The owner asked for all of them in one sitting. All six are built, and what is left is playing them:

1. **Judging along** (dev128, built, not played). The relay reaches its own verdicts and only logs them, next to what
   the server's game decided: how often the two agree, and how often the rules for two players would have picked the same side.
2. **Playing without the third game** (dev129, built, not played). The relay decides doors, bombs, ropes, health, gold and
   positions in rooms without a server's game, and compares floor fingerprints. A floor that came out differently is loaded again.
3. **Repairs between players** (dev130, built, not played): one dead on one game only, curse, poison, held items, power-ups,
   items, monsters, blocks. The relay says who is right, and that player's game does what the server's game does today.
4. **Leaving and joining** (dev131, built, not played). The room carries on whoever drops out, with 2 to 4 players, the one whose
   game was the reference included. After that the server's game is not needed any more.
5. **Ready for the public** (dev132, built, not played). Many rooms, limits on rate, room count and size, checking of all input, privacy
   of logs and addresses, version check, load tests with simulated players.
6. **Hosting and release** (dev133, built, not played). The relay as a service on the Ubuntu machine, a connection of the game's own that needs
   no Python, documents for players and for whoever runs a relay, a tool for the archive, and no test switches in a released build.

**The owner's answers** (24 December 2026):

- **Ties:** with three or more players the majority decides. An even split: alive beats dead, then a game that just had a dropout or a
  repair loses, then the room host's game wins.
- **Hosting:** not Cloudflare. An Oracle Cloud machine with Ubuntu ran the Python relay in older versions and is still port
  forwarded. "Our ideal method would just be getting the server files to run on that Ubuntu machine." So UDP and Python as today.
- **The release build has everything on.** One option of the relay goes back to judging only, or to decisions without repairs.
- UNUJ's log of player 1 ends at 7:6125 because the owner closed the game. It is no crash.

An open question for the owner: whether players' games should be able
to go without hosted sound callbacks too. No rollback drill is needed.
Read the evidence and workflow below before editing. `HANDOFF.md` covers dev55–86 and is historical.

## Owner's standing instructions

- Work only in `DimitriKok/Modded-Online-Simulated-Server-Test`. Never push
  to the public `DimitriKok/Modded-Online`. Keep `main` and
  `claude/gallant-hamilton-ei0j58` at the same tested commit. Fetch both
  before working and before publishing. Merge incoming work and retest.
  Never force-push. Moving anything to the public repository is the owner's decision alone.
- Support **any scriptable hosted mod**. Spelunky 2.5 is the usual live
  workload. Never detect a particular pack, inspect which entities it hooks,
  or branch on its functions, files, entities or data. Leave legacy adapters
  alone. Prefer engine fields, protocol capabilities and generic tests.
- **Keep the vote** (decided 23 December 2026). The server is right against one player. Two or more
  players who all agree outvote it, and it puts itself right. Otherwise a fault of that one
  machine would be done to everybody. Do not make the server win always. The relay's referee has no world of its
  own: it goes by the majority, and breaks even splits by the owner's rule above.
- Reproduce bugs with a failing test before fixing them. Prove new behavior
  with tests that fail on the previous build. Run the full suite before
  pushing. Keep the owner's local work intact.
- Keep routine diagnostics cheap. Avoid expensive checkpoints in normal play.
  Ask the owner only for things requiring their game, files or judgment.
  Explain live observations, simulated results and remaining uncertainty
  separately. Never commit raw room logs or player connection details.

## Latest session • UNUJ, December 2026

The logs of dev127 on relay 1.0.31, two players and the server's game, Spelunky 2.5, `mo_late.on` on slot 1, 1-1 to 1-4.

- **13 dropouts on purpose, 0 frames played otherwise.** Caught up 1.4 to 2.1 s after the short ones and 4.4 to 6.0 s after those of
  3 s. No correction line of any kind, every `WORLD` look the same, every door `changes=0`.
- With SDKY that is the evidence that a referee without a world may be enough: the server's game corrected nothing in either.

## An earlier session • FTXT, 23 December 2026

Three `desync_log.txt` and the relay's log, dev125 on relay 1.0.30 with Spelunky 2.5 and `mo_back.on` on the
server, and the owner's report: the server stepped in and out on every floor and never got back, and
"for a floor, we couldn't see our health and items in the top left".

- **The way back failed on 1-2 and 1-3**, `its floor ... generated differently from every player's`. The
  world host's log says why: `without the hosted mods' run (... qilinQuest.lua:rapidQilinStates was not
  found)`. This 2.5 (1191 files) has no rapid-fire Qilin, and the legacy adapter handed over all or nothing.
  Its game object, run state and item lists were found, and `questRockWasHeld` too. Whether the locals
  after it in `SP25_LOCALS` are still there, the log did not say. Now it names every missing one. The change is in the legacy adapter
  itself, which now depends less on 2.5's names. It adds no name.
- **2.5's reset rolls the starting area.** Read in the public Beta.2, not in the owner's version. A
  server that comes from the camp resets its mod, so it needs `globalState` and `sp25World`.
- **The players' floors were the same all the time**, and each transition hold took 30 to 83 ms.
- **The missing display has no known cause.** Read for it: all of the dev125 diff, `hideGoneHud` (the only
  code of ours that writes to the HUD, and only to rows of slots that left), the drawing in `menuUI` and
  `vanillaUI`, Overlunky, and Beta.2. The engine hides it by `level_flags` 21 (a door was entered) and 22
  (camp). It is not known whose screen it was. Dev126 has `HUD at` lines in every game's log.

**RAJY (dev123, the same day)**, one log of player 2, `mo_world.on`:

- **Moving, removing (`destroy`), breaking (`kill(true, nil)`) and rebuilding (`spawn_grid_entity`)
  in mid-level work in the real game**, 250 frames after the fault, no pause noticed.
- **1:1200, a gold bar too many on that game.** Player 1 took it there: +500 on that game for good
  (`MENDED ... nothing | not: ITEM_GOLDBAR is gone already`). On the server's game likewise.
  eventSync's money sync compares `inventory.money` at a floor's start, which is 0 then: the engine
  has moved it to `collected_money_total`.
- **1:1800, FLOORSTYLED_MINEWOOD broken and back at 1:2050, slightly wrong to look at.** Overlunky's
  `fix_decorations(true, false)` returns at once for styled blocks, so its neighbours kept their
  broken edges. Mine wood and pagodas also have poles (Overlunky's `PoleDeco`: `deco_up`,
  `deco_down`), which go with the block. Which of the two the owner saw is not known.
- **1:2400 and 1:3600, two MONS_FISH gone for good**, "does not look the same" six times. The
  numbers of the textures were not logged. Either the level gave them another texture later than a
  spawn hook would, or a mod's texture has another number on each game. Dev124 handles both.

**GJYD (dev121, the same day).** Player 1 dead on the server alone was brought back in 67 ms, and
a curse went. The bag a dead one drops had doubled bombs and ropes, which dev122 fixed. Fish 0.02
to 0.04 tiles apart and `ACTIVEFLOOR_BUBBLE_PLATFORM` differ on every pair of games and must not be
chased.

## An earlier session • SDKY, 23 and 24 December 2026

The owner supplied three `desync_log.txt` files. Players in slots 1 and 2 and the
simulation game in slot 5 ran dev120 on relay 1.0.25 with Spelunky 2.5.

- **One run, 1-1 to 7-2, 19 levels**, the longest clean run so far. Every floor digest was
  equal. All 18 door decisions had `gear=2 changes=0`. The server never stepped out. There
  was no SUPPLIES, PLACED, BODY, CORRECTION or CHECKSUM line. Both players died on 7-2.
- **Inside a frame only c2, c7, c8 and c9 ever differed**, as before. It had no effect that a
  check saw.
- **`WORLD` named one floor**, 4-1 (screen 19) from 19:1740 on: the server had three
  ITEM_GOLDBAR near 8,104 where both players had one ITEM_GOLDBARS at 6.00,106.72. Cause
  unknown. That very case is a test since dev123.
- **A look at the world took 1 to 5 ms**, and up to 11 ms on the server on 7-1 and 7-2,
  where every game stopped looking. Slot 2 also stopped on screens 23 and 27. Since dev123 a
  slow kind is looked at every fourth time instead.
- **`refused a request to clear callback 772`** (774 on the server), once a session on every
  game on leaving 1-1, also in FVSF's logs. It was our own guard. The engine ignores such a
  clear too. Most likely a second clear of the same one. Dev121 says it in the log only,
  with the mod's file and line, and says nothing of a second clear.
- Hosted Lua state sizes still differ slightly between the games.

**From FVSF (dev115, 22 December 2026), still open.** The server's game died in the load
leaving 1-3: `c0000409`, data `7`, in `ucrtbase.dll`, an `abort()`. The last line was
`OUT load:PRE_LAYER_DESTRUCTION 0`. Likeliest cause, not proven: Overlunky's
`EventInstanceCallback` (`sound_manager.cpp`) copies and drops a sound callback's Lua
reference on the audio thread without `global_lua_lock`, and sol2's `copy_ref` is
`noexcept`. A reduced program crashed in 14 of 14 runs and was clean in 6 of 6 with the
lock or without a sound callback. NQQR (dev97), UVLQ (dev78) and BSKU fit. On the same day
two living players parted from each other between 1:2760 and 1:2880, cause unknown.

## How the game works today

Modded Online is an unsafe-mode Playlunky/Overlunky Lua pack for Spelunky 2
online co-op. All games need the same pack version, hosted mods and load
order. The mod hosts selected content packs in its Lua sandbox. Players use
MODDED ONLINE in the main menu to host or join private rooms or matchmake.

1. **The Python relay** (`server/server.py`) owns room membership, run IDs,
   host selection, the shared input delay and the accepted input history.
   The first accepted input for a slot, screen and frame wins. Live packets,
   missing-frame repairs and departure tails must agree. The reliable
   `run_start` sequence is the input epoch, including on same-seed restarts.
2. **The simulation server** is a separate, unattended copy of the game with
   the same mods. Slot 5 has no player and never predicts. It hosts the world
   while participating. The player lobby host can start and restart runs.
   If the simulation game steps out, a player can take over. Preserve player
   rooms, handoff, departing players and pending joiners. **A room does not need it** since dev129:
   then the room host's game is the world host as the run starts, and the relay decides (item 16). If it goes, the lowest slot is.
3. **Each client still simulates the whole world.** `src/inputSync.lua`
   gates deterministic lockstep. The server's game, or without one the relay, judges checksums every 120
   frames. `module.judgeSlot()` says whom a game goes by. The hash covers rounded absolute position, health, overlay type
   and layer of each living spelunker, and of a dead one only that it is dead
   (dev116). `module.noteBodies` logs a body that lies elsewhere. A richer `coreRecord()` also captures velocity, held type,
   bombs, ropes and other player fields. A recorded field does not
   automatically participate in the hash or trigger a correction.
4. **Normal exits** use the barrier in `src/eventSync.lua`. Players send
   `tready`. The relay checks the active simulation host, epoch, screen,
   readiness and payload before accepting one `floor_go`. Without a server's game the relay sends that itself.
   With `floorv=1` the server chooses destination, pre-load seed, HP, bombs, ropes and death
   time, and the run's time (`tt`, dev139, item 34). With `gearv=1` it also supplies item and mount types and metadata,
   poison, curse, elixir, Kapala blood and all 30 power-up slots. Apply
   differences once to transfer inventory before loading. Preserve engine
   seed advancement, revivals, synchronized warps and separate money sync.
5. **Bombs, ropes and health during a level** (`supplyv=1`, dev115). Players send
   their counts as `b` in the 120-frame `chk`. `module.judgeSupplies` runs
   when positions agree and sends `sup`. `module.settleSupplies` adds the
   difference at the judged frame to the present count, in the gate and before
   that frame's sample. `suppliesAt` stops overlapping answers from counting
   twice. `supply.made` lets a replay repeat a correction. Keep the rule that
   an answer about an old frame is applied as a difference, never as a value.
   Players who all agree outvote the server, and it takes their count (dev118).
   With `healthv=1` (dev118) health is the third number, when it is **all** that
   differs: `module.levelHealth` puts the player's health in the server's own hash to
   tell. It needs the same direction at two checks in a row, because a timer can reach
   one game just before a check and another just after. It never kills or revives.
   Tests: `tests/test_server_supplies.py`, `tests/test_server_health.py`.
6. **Where a spelunker is, without rollback** (dev119). `chk` and `fix` carry `w`
   (`module.sampleWhere`). For a spelunker off at two checks in a row, `ag` in the `fix`
   names the players to put it right: `module.placeFrom`, then `module.settlePlaces` in
   the gate adds the distance at the judged frame to where it is now. Players who all
   agree outvote the server, which then does the same with theirs (`module.takePlaces`)
   and leaves only if it can't. Never while the two games move it differently, into
   something solid, across layers, for the dead, or for one that holds on to something.
   `mo_noplace.on` on the server turns it off. Tests: `tests/test_server_places.py`.
7. **The same dice** (`dicev=1`, dev120). At every simulated level frame `module.rollDice`
   sets the engine's ten streams from run, screen and frame, before anything rolls. It
   takes every game in the run and no simulation server. Never add a roll of ours before
   it in the gate. `mo_nodice.on` on any one game turns it off for the room. Tests:
   `tests/test_shared_dice.py`.
8. **Taking spelunkers whole** (`takev=2`, dev121 and dev122). For what no difference puts right. `c` in
   `chk` has each one's life, curse, poison, held type and power-ups. `module.judgeTakes` says
   whose are wrong: life by most games and alive where even, at the first check. The rest by
   the server unless two players or more all agree, at two in a row. The wrong game picks a
   frame ahead (`want`), waits there in the gate (`module.takeHolds`), gets the spelunkers of
   that frame (`have`) and makes its own the same (`take.putAll`). The player always picks the
   frame, since the server cannot be past inputs nobody sent. (It can since dev127, where the relay decided them:
   it answers `late` then, and the player picks another.) `out` is everyone dead on one
   game. A wrong server takes from a player before it would leave. Three tries per reason, then
   the older ways. `take.made` lets a replay do it again. A game that is right is never written
   to. The bags of the dead come along as `b` (`take.putBags`), and after a life was changed
   the game looks once more (`take.lookAfter`), because the engine may make one later.
   `mo_notake.on` on any one game turns it off for the room. Tests:
   `tests/test_server_takes.py`, whose fake engine drops the bag too.
9. **The whole world** (dev120, put right since dev123). One kind every 20 frames, `g` in `chk`,
   then `ask` and `ans` for a kind that differs. Log lines `WORLD`. By type and exact place, never
   by uid. With `worldv=1` the server compares two rounds of answers in a row (`look.decide`,
   `look.plan`) and acts only on what is the same difference in both. It sends `mend` to the wrong
   player, or puts its own world right if two players or more all have it the same other way, with
   `lend` for what only a player can describe. The wrong game finds the thing in its own sample of
   that frame and leaves it if it is not so any more (`look.act`). No waiting, no save. What may be
   touched is a list of engine types in `look.may`. Never add a type that has parts, belongs to
   somebody or ends a level. Never branch on hosted hooks there. A slow game looks at a kind every fourth time only: who has not
   looked has not agreed, and nothing is decided against that one (`look.open`, dev130). `mo_noworld.on` on any one game
   turns it off for the room. Tests: `tests/test_server_world.py`, `tests/test_server_mends.py`.
   What is made gets the other game's look (dev124, `look.dress`, `look.edges`, `look.hang`). Textures go by
   `src/skins.lua`, never by number, and never ask Overlunky about a number this pack did not define:
   it makes an empty one up and the game dies. The games offer this as `worldv=2`.
10. **Gold** (`goldv=1`, dev124). `m` in `chk`: `money + collected_money_total` of each of the four
   and `money_shop_total`, which is what the screen adds up. `module.judgeGold` is health's rule per
   number, `gold` goes to the wrong game alone, `module.settleGold` applies the difference at the
   judged frame. Tests: `tests/test_server_gold.py`.
11. **The server's way back** (`backv=1`, dev125). In the camp and out of the run it is let in at a later
   floor: `sim_ask` to the world host, `simrun` from that game's next load to the server alone, `sim_in`
   once its floor and two checks in a row fit. `src/serverReturn.lua` has it, and SERVER_MODE.md
   "Coming back into a run" every step. Only the server warps. On trial (`ServerReturn.onTrial`) it is
   nobody's reference and says nothing to players. **Whatever is new and carried from floor to
   floor belongs in the lists at the head of that file.** What is settled at a floor's start or with
   `worldv` in the run may be asked of a game that never sampled anything: an error in the gate
   freezes that game on the frame. `mo_back.on` on the server makes the case, `mo_noback.on` on any one
   game turns it off for the room. Since dev126 it takes what is known of a hosted mod's run
   (`ModHost.captureRunState(true)`), names the rest, and does not try again in that run where a mod's run was
   missing and the floor differed (`module.useless`). A player who comes in gets the same table (item 18). Tests:
   `tests/test_server_return.py`, `tests/test_server_comes_back.py`, `tests/test_run_state.py`.
12. **Who left, and from which frame** (`pastCutoff`, dev125). On the screen after theirs the first
   `INPUT_DELAY` frames need nobody's input, so a game may play them without having heard. A transition
   ends on another frame on each game. Use `pastCutoff`, never `goneSlots` alone, for anything
   that changes the world. It is the same on a floor that everybody is told to load again: `rebase` gives it a number, and the one before that was nobody's. So who left after that was
   said has to be told from who left before (`module.again`, dev134). All games hear the two in the relay's one order.
13. **Recovery** has distinct paths. A targeted `fix` can use qualified
   rollback. Where neither that nor dev119 nor dev121 puts it right, optional Auto Resync
   Floor can restart the floor after three consecutive checks single out the same
   player and the room opts in. Progress on that floor is lost. Do not treat every
   mismatch as permission to overwrite live state.
14. **A server that goes silent** (`sim_silence` in the relay, dev116). While
   every player in the run is heard from, a hosting server has 5 seconds. Then
   the relay sends `sim_out` as if it had resigned, a loading notice or not. A
   game that comes back learns it from `onSimOut`. Nor may it wait for an input that was lost for good: it alone still wants
   it once its player is past it (`never_comes`, `SIM_LACKS_S`, dev131). What it says of where it is just as a run begins can be from
   before it heard of that (`SIM_HEARS_S`, dev133). Until then the relay takes it to be in that run (`start_run`), or one that begins a second later goes without it.
   And a run whose host has ended it gets another one after 5 seconds as well. Tests:
   `tests/test_silent_server.py`, `tests/test_dead_bodies.py`, `tests/test_sim_restart_path.py`.
15. **A late player** (`coverv=1`, dev127). In a level the relay decides the input of a player it has not heard
   from for 0.15 s, by repeating the last one, and that is the canonical input for every game, the late one's
   too. `Late` and "a late player" in `server/server.py`, `module.cover` in `src/inputSync.lua`,
   `Rollback.forward`. SERVER_MODE.md "A late player" has every step. The rules not to break:
   - One value per slot, screen and frame: the first the relay accepted. The relay decides nothing for a player
     whom it hears, unless their game has said that it is *careful*, which means that it plays only what is
     confirmed. A game that plays its own frames ahead must hear an answer (`own`) for each packet.
   - `Rollback.resimulating` with `Rollback.forwarding` is not a replay: those frames are new. Ask for both.
   - Our own input is never sent as 0 because it is gone: `c.pruned` keeps what is not confirmed.
   - `module.unsentFrame` for a frame that nobody can be past, never `offset + INPUT_DELAY`.
   - A screen behind is not stuck when it heard nothing (`h`, `module.backMs`). But one that stands for `STANDS_MS` is, and
     the relay fills in for those who have left the screen that a late one is still on. Without both, two games waited for each
     other for ever at an exit (dev127 and dev128, found by random runs).
   - Who has waited for whom goes by the frames that were played and never by the packets: a game that stands goes on sending (dev136). Whoever has the slow line waits as well, because what the others send
     comes late to them. So only the one with the longest way of all is told to be careful (`go`), and being behind by the length of the line is as near as that one gets (`near`).
   - A line that shakes has a short way as well. It is told by how much is waited for it for some seconds (`Late.shakes`), and that is for the one that shakes the most. **Do not make that rule quicker or stricter without a look at the price**: a careful player
     waits for what they press for 0.2 to 0.3 seconds on such a line, and not for 0.1 (measured in simulated rooms). A machine that does not catch up is let go at once (`in_vain`), or everybody would stand still every few seconds.
   `mo_nocover.on` on any one game turns it off for the room. Tests: `tests/test_late_inputs.py`,
   `tests/test_late_player.py`, `tests/test_catch_up.py`.
16. **The referee** (`refv`, dev128 to dev130). `server/referee.py`: rules only, no socket, clock or file. `server/server.py` hands
   it every `chk`, `worldchk`, view of a door (`v` in `tready`, taken by `tbar.look` before the hold) and dropout, and writes down
   what it says. `refv` in `run_start` is how much of its word counts: 1 nothing, 2 the games go by it where no server's game is the
   world host (`relay_judges`, `module.judgeSlot() == 0`), 3 the players' games put each other right there as well (`module.refereed`,
   `module.mate`). SERVER_MODE.md "The referee" has the rules, the messages and how to read the lines. What not to break:
   - Where a server's game is the world host it only reads, whatever `refv` is. A message must go to the others exactly as
     before, and `v` goes to nobody. `tests/test_referee_rooms.py` plays every story with it and without and compares every datagram.
   - Its orders are the messages the server's game would send (`sup`, `gold`, `floor_go`), from slot 0 with the run's epoch, to the wrong
     game only. New is `put` for a place. A client that sends one of them as the relay's is ignored.
   - A door must open even if the referee has failed: `try_door` answers `skip` then. Whatever makes a player leave the run, or the
     server's game step out, must call `try_door`, because the others may already wait.
   - The difference is applied, never the value, as with the server's game. `tests/test_relay_decides.py` plays that with two to four.
   - A floor that came out differently is loaded again once, by a player's own `floor_warp`. After `RELOADS_IN_VAIN` in a run no more.
     Whoever is asked may be gone or not send it: `ask_another`. One warp number belongs to one floor: `newer_warp`.
   - Who is alive is judged before all else (`judge`). A game that is wrong about it has no say about that one's gold and is in trouble.
   - Whoever has come into a run under way has no say for 20 seconds beside those who were there (`Rules.there`), but for a life.
     What did not come across they all lack alike, so two of them would be a majority for it.
   - Everything that makes the server's game stop being the world host must call `takes_over`: what it had not put right is ours then.
   - What a game does for whom is in `tests/test_whose_word.py`. Give every new word of the relay a line there: only from the
     judge of this moment, for this screen, for this game.
   - **Between players (dev130)** items 8 and 9 above run as they are, with a player's game in the server's place. The relay names
     both sides (`take` with `from`, `apart` with `of` and `as`), and `Referee.between` lets through only what follows from that. Every
     message between players has `to`. A word that nobody answers is said again at the next check, never kept.
   - A game that is told to take never gives at the same time, or two wait for each other. Nobody is sent to a game whose
     packets have stopped (`absent`), and whoever stands still for one goes on after `TAKE_DEAF_MS`.
   - The frame to take at is the wrong game's to pick, and has to be one that it has sent no input for. Whoever is asked and is past it
     already answers with a frame of its own. `tests/test_players_repair.py` compares every fault with a room that never had it.
   - Everything in it goes through `ask_referee`, which puts another one in its place if it fails, twice in a run. The relay
     swallows exceptions in `datagram_received`, so without that one fault would stop `chk` for the whole room and no test
     would notice.
   - Frames are its only time. `Rules.time` counts them through all screens, so that a dropout counts across a door.
   - Who has not looked at a kind of thing has not agreed, nor has a game that takes spelunkers this moment. An even split among the
     others waits for that one (`Check.open`), but not a life.
   - What the server's game puts right is no repair for the rule. Else the referee would follow that game for 20 seconds after each
     correction, and the count of how often they agree would say nothing.
   - Whatever it reads is a stranger's word. `Report.read` leaves out what has not the shape the games write.
   - Lua's JSON writes an empty map as `[]`.
17. **Instant Restart is pressed at any moment** and overwrites where the game was going. `module.noteGoing` keeps that every frame,
   `module.unpress` puts it back, wherever that was (a door, the death screen, the camp, a mod's own way to another floor), and
   `module.warpIsOurs` tells our own warp's reset flag from a press by what has happened since, never by time alone (dev129).
   `tests/test_restart_at_a_door.py`. What a floor loaded again gives everybody is what the engine
   noted as they came to it (`captureStateSync`): held, ridden and worn things from there, the counts live.
   Each game has played another number of frames of the old floor. So whatever those have changed that stays for the run comes from the one whose floor it is as well, as whose things
   have been dropped does (`dk`, `InputSync.droppedSlots`, dev134).
   Where everybody is dead the way to the death screen goes on whatever is pressed (`module.toTheEnd`), and a death from before a floor
   that is booked already ends nothing (`onDeath`), because a vote can pass as that screen comes (dev131). `tests/test_restart_at_the_end.py`.
   A second press as the new run begins must not throw that one away (`module.onOurWay`, dev133), nor may somebody in the camp restart a run that they are not in.
   A run can also begin in the middle of another load. Our warp waits for the end of that, and the gate stays closed until it has got through (`module.onOurWay`, `module.hasGotThere`): a single frame played
   on that floor put the game a screen ahead for good. Two updates can come without a GUIFRAME between them, so nothing in the gate may count on one.
   **Any script can call off the fade of our own warp** (dev136): HDmod does as the player closes its book. So it goes on until its load is here (`module.carryOn`, `module.isThrough`). Whatever asks if a warp of ours is on its way asks
   `module.warpIsUnderWay`, and never the clock alone: a book can stand before it, or the game hangs. After a press that is taken back, a fade is the restart's own only if it leads to where a run begins (`module.isThePartysWay`).
   **What the hosted mods hear of it** (dev136, SERVER_MODE.md "A restart, and what the mods hear of it"): of a press that is taken back, nothing. Overlunky tells the scripts at the end of the very update in which the game made it,
   so `module.hidePress` looks for it before that. Of a run that begins again, all of them, once and with the same dice, by the game's own event: `pollMoWarp` raises the flag, and the gate holds the game for the one update that
   it takes (`module.holdForTheMods`), because the floor may be loaded in the next one. What a mod does with the destination there does not count (`module.warpGoesOn`), but for a floor that it rolls for at ON.LOADING and for a run out of
   the camp. The scripts hear of each load twice, the second time right before it (`state.loading` 2), and alone the flag is up both times. A mod with an order of levels of its own (HDmod) goes to its next level where it is not. So it is up
   for that one too, but only between a head and a tail of ours in an ordered pass (`Determinism.inPass`): else mods hear a second ON.RESET. Every other warp of ours leads where the room has it, whatever the mods make of it:
   what they change is put back (`module.afterTheMods`). **Never put the whole destination back instead**: the player may have ended their adventure or left for the main menu in that fade, and has to get there.
   Every warp out of the camp raises the flag, so a flag alone is no press (`own.raised`, the guard on ON.PRE_UPDATE). `tests/test_restart_and_mods.py`, `tests/test_who_is_waited_for.py`.
   **What is called off leaves what was going on before** (dev136). The game holds the world by `state.pause & 2` from the start of a load on, and takes that down only as the screen has faded in. Cut that fade off, and the floor stands for good.
   So whatever calls off a load (a lone press, the options in a run) goes through `module.unpress`, and never just sets `state.loading` to 0. That goes by a note from right before the press. It is made in the gate, and once more
   after each turn of the hosted mods, before an update, after it and for the picture (`module.noteAfterTheMods`): one that closes its book there lets the floor fade in. The update that ends a fade most likely moves the world as well. So if the press came in that very one, the fade is over
   and is not put back (`goes.time`, dev138). Else it ends twice, and that game is a frame ahead of the others for the whole floor. Nobody has seen in the real game whether that is so: `FADE_STANDS` in `tests/whole_game.py` is the other way.
   `tests/test_fades.py`, `test_instant_restart_around_a_book` in `tests/test_book_of_a_mod.py`.
18. **Leaving and joining** (`joinv=1`, dev131). SERVER_MODE.md "A room that carries on" has every step. `src/joins.lua` is the games' half,
   `let_in`, `take_run_part` and `joins_upkeep` in `server/server.py` the relay's. What not to break:
   - **Three different hosts.** The room's (`Room.host()`) is whoever has been in it the longest (`Client.nth`). Whoever crashes has their slot again within two
     minutes (`Room.places`), and that rank whenever they are back (`Room.ranks`), so the room is theirs again. `Client.came` counts the comings: with
     another connection it is another number. The world host (`run_host_slot`, `Network.runHostSlot`) stays who it is until it goes, then it is the lowest slot, those
     on their way in included, on every game and in the relay alike. The referee's for an even split (`whose_game`) is the first in the
     room of those in the run.
   - Whoever is said to be coming at a door (`coming`) is let in at that load by every game, whatever is heard of them afterwards.
     Else one game has a spelunker more. `coming` always goes out before that door's `floor_go`.
   - The number of a spelunker is not that of the slot (`Network.coopSlots`, `order`). Who comes in later is behind.
   - Nobody waits for whoever comes in. Their input is decided like a late player's, and it is canonical. Their own game takes nothing of its
     own for granted on that screen (`Joins.arrives`). No check waits for their word either (`Referee.coming`, `Joins.unheard`).
   - **How long a game that loads is waited for goes by that machine** (`patience`). A fixed limit put a slow machine out of every run.
     `loading_from` is where its load began, and an input from behind that ends it. Whoever comes in has sent none for that floor yet.
     Whoever has died and is told to `wait` until it is known if the run is over waits for the others as much as who plays (dev133).
   - **A game says of every screen that it loads it** (`loadv`, dev133), with its own clock (`at`), and with the screen (`o`) if that is no floor of the run. `outside` tells the two apart. Only an input ends the load
     of a floor. What is no floor ends with whatever has a later clock (`is_back`), so each kind of message that can be the first one after such a load has to have `at`. A limit without that clock was tried: it put out healthy
     machines in the camp, or kept a closed game for a minute. How long the camp takes says nothing about a floor (`longest_camp`). For older games silence counts from the start of a run instead.
   - **A run begins without who is gone** (`gone_quiet`), and who is heard and hears nothing is out of the room (`hears_nothing`). Both only if somebody else is heard, or hears: else it is the relay's line. The first one who
     gets through again after such a time is only the first (`heard_since`, `hears_since`). They come in at a door, or have their place again. `tests/test_who_is_waited_for.py`.
   - **Whoever is left out has to come in without doing anything.** Three things are needed for that, and each was missing once: the lobby that follows every `run_start` (their game says `ready` again because of it, and a lobby
     from before the start is told by its number), the number of the run that they are not in (`Network.otherRun`, else the relay ignores every restart that they ask for later), and the way from the death screen to the
     camp (`pollRunWithoutUs`). `Network.inputEpoch` stays the run that this game is in, or was in last.
   - **A run always has somebody in it** (dev134). Whoever asks for one is in it, whether they have been through a door of the camp or not, and `start_run` drops a start that nobody is there for. With nobody
     in it a run has no end, and everybody in the camp waits for its next door. `check()` in the test rooms looks at that, and the random evenings do all the time.
   - One of the two tries (`JOIN_TRIES`) is a coming that went wrong, and nothing else (dev134). End Adventure is how somebody who has died comes back at the next door. After the second time they had to wait for the next run,
     and the others could go on for an hour.
   - What belongs to a connection goes with it: `Network.connect` forgets the run that we were on our way into. And what belongs to a visit to the camp goes with that one. A camp that is reached without a line is seen to
     as soon as we are back in the room (`sentReady`), or its door leads into a run of our own.
   - **A room can be over without a run**, and then nothing of what the end of a run forgets is forgotten. Whatever belongs to one room goes into `EventSync.newRoom` too (dev134). Else the next HOST has no character
     select, and three seconds later that player is out of the room. It must not count on a frame without a room in between: a relay on the same PC answers before the next one, and a restart that was still open
     began a run in the next room. Nothing in the camp may be done again on every frame while it is open if the run is over (`decideLeaveAtMs`): the doors were, and a held button
     counted each time.
   - The one who hosts the run sends it from its own load, just before the floor is made. Whatever is new and carried from floor to floor
     belongs in the lists at the head of `src/serverReturn.lua`, for the server's game and for players.
   - **One player's pet and save build every floor** (`house`, `src/house.lua`). Whatever else of a player's own game a floor can be built from
     has to go the same way. The save is never written: held for the load of a level or a transition and for no other, given back after
     it. The end of a run is where the game is likely to write its file. `tests/player_rooms.py` gives each game its own, so a floor built from
     anybody's own values shows.
   - A run is over when the relay says so (`endrun`, `ended`), and a restart waits for that. Never decide it from one game's death screen, nor
     from no answer. Only who is in the run ends it (`reset`).
   - Whoever is in the camp by their own doing is out of the run. That goes by our own warp having got through (`module.hasGotThere`) and not by the run's first frame, which comes only once the floor has faded in (dev133).
   - Whoever is out of the run may have left something open on a screen that others still play: their game had left it alone, or it was lost. `stands_still` in the relay settles it when a game asks (dev133). Whatever
     else a game waits for from a player needs an answer for when that one is gone. What a game may have made up like that has an allowance of its own (`still_frames`), or whoever is left alone with
     three who are gone plays slower and slower.
   - If nobody in a room is heard, nobody is gone (`EVERYBODY_SILENT_S`): it is the relay's line. Whatever counts somebody's silence has to ask that first.
   - The next floor is still built with whoever leaves on a transition (`InputSync.isBuiltWith`), so what a door decides covers them.
   - A game that was cut off can hear everything in one go: who comes in at a door, that they are gone again, and that all load another floor.
     `Joins.letIn` walks through all doors up to there. `tests/test_joins.py` has "sent past the door".
   - `h` at the top of a message is the connection's id, `room` in an event and a lobby the room's code. Never use them for anything else there.
     What is for another connection or room is dropped first of all (`handleMessage`, `find_client`): it was still on its way.
     A heartbeat without `h` is from a game that is still saying hello, and no sign of life of the one that has crashed (dev133). It gets its answer all the same, to where it came from.
   - `on_matchmake` finds out where somebody goes before it clears away what is left of them somewhere (`take_over`). A search that finds
     nothing changes nothing, and their own place in a room (`Room.places`, or a connection that is over) is free for them alone.
   - What a player reads on their screen about somebody else is never that one's text: reasons go by name (`JOIN_FAULTS`).
   `mo_nojoin.on` on any one game turns it off for the room. Tests: `tests/test_joins.py`, `tests/test_relay_joins.py`,
   `tests/test_room_carries_on.py`, `tests/test_player_comes_back.py`, `tests/test_who_is_waited_for.py`, `tests/test_house.py`, `tests/test_save_share.py`.
19. **What comes from outside** (`server/intake.py`, dev132). Rules only, as in `referee.py`. SERVER_MODE.md "A relay for everybody" has the limits
   and how to read the log. What not to break:
   - **A new kind of message, or a new field that the relay reads, goes into `MESSAGES`** (and `NEEDED`). Else the relay never sees it. The benches
     (`tests/whole_game.py`, `tests/player_rooms.py`) raise if it refuses anything that a game sends.
   - A kind of event that is not in `PAYLOADS` goes on to the others as it is, so that a newer game can say something new. List one there if
     the others' games would do harm with a wrong shape. Then every version that was ever given out has to get through.
   - An event is acknowledged first and refused after that. The other way round everything that this game says after it waits for ever.
   - **Never write to a file, or run or show anything, under a name that came over the line.** Until dev131 the host of a room could write any file on the others' machines that
     way (`src/saveShare.lua`). Since dev133 nothing that a host sends is written to a file at all, and it has to stay so.
   - What comes from outside gets into the log through `shown`, an address through `who`, and a line that anybody can cause as often as they like through
     `Quiet`. Whoever is refused gets no answer, but for the hello of a game (`refuse`).
   - What goes out more than once is a `Packet`, written as JSON one time. Do not change one after that.
   - The ticks of the relay stay on time when it is overloaded, because asyncio takes one datagram per round and the system throws the rest away. Only the
     word to its own port shows it (`feel_own_port`). **Do not make the socket's queue longer**: tried, and all games stood still.
   - Who has said nothing since the answer to their hello may be made up (`Client.answered`). They do not keep a room alive.
   - Raise `Network.OLDEST_RELAY` when the games need something that an older relay does not do, `OLDEST_PROTOCOL` when the relay stops understanding a game that was
     given out. Before a release, play the older packs on the new relay.
   - After a change to what the relay does with each packet, run `server/load_test.py` before and after. A room of four is about 330 packets in and 1,200 out in a second.
   Tests: `tests/test_intake.py`, `tests/test_public_relay.py`, `tests/test_load.py`, `tests/test_which_relay.py`, `tests/test_json.py`.
20. **The line to the relay** (dev133, "transport" in `src/netCore.lua`). SERVER_MODE.md "From the game to the relay" has how it works. What not to break:
   - One socket for each connection, for both ways: Overlunky's `UdpServer`, which scripts can make since Playlunky 0.18.0. The one before is closed
     when the next one opens and not earlier, so that what `leave` says gets out.
   - It raises no error for a port that it did not get: ask `is_open()`. `read` below 0 with 10035 means that nothing is there. Any other error is about one datagram and
     no reason to stop (`pump`). Only what comes from the relay's address counts (`hear`).
   - A name is looked up once for the session (`routeTo`), because on the way back into a room there may be nobody to ask.
   - The old way through `client_bridge.py` stays for an older Playlunky, for a relay with an IPv6 address only and for `"useBridge": true` in config.json. Python is needed for
     that, for a relay on the player's own PC and for the test players, and for nothing else.
   - The stand-in for that socket is in `tests/whole_game.py`. It has to do what Overlunky's does, and no more than that.
   Tests: `tests/test_own_socket.py`.
21. **A released build** has a plain version such as `2.0.0` (`IsRelease` in `src/util.lua`), and `python tools/release.py 2.0.0` makes one out of the committed files. What not to break:
   - No file that is for a test does anything in it, and there is no TEST PLAYERS row. **A new switch file goes into TESTING.md's tables** at its end, and into `SWITCHES` as well if it can
     harm nobody else in the room. Every file of ours is found through `PackPath`, which is where the others end.
   - **A new file that players need goes into `FILES` of `tools/release.py`**, one that the relay needs into `FILES` of `server/install.sh` as well.
   Tests: `tests/test_release.py`, `tests/test_release_archive.py`.
22. **The relay as a service** (dev133): `server/install.sh`, `server/modded-online.service`, `tell_systemd` and `stop` in `server/server.py`. HOSTING.md is the page for whoever runs one. What not to break:
   - A new version has to run and answer on another port before it takes the place of the one that is there. If it then does not start, the one from before does.
   - The installer stops, changes and deletes nothing that is not its own (`ours`, `versions`), and leaves the firewall alone. It says what to do. There may be an older relay
     by the same name or in the same folder. It names a service to be stopped only if that ends the relay (`ends_with`): cron has to stay. Otherwise it says what has
     started that process (`started_by`), or somebody kills it again and again.
   - The files may come from Windows, with other ends of lines. What reads a line out of one has to take both.
   - The system's journal gets how the relay starts, and after that only warnings, because it keeps things for longer than our log does. That one has the players' names.
   - systemd hears every 2 seconds that the relay is alive and who is playing, and starts it again after 60 without a word. The installer goes by `nobody is playing` too.
   - It was played through on Ubuntu 20.04, 22.04 and 24.04 with real systemd, also where there was a relay before. `tests/test_hosting.py` has only what can be tested
     without one, so do that again after a change to it.
23. **What a player is told about their mods** (dev133). `SetupUI.note` is for the menu's bottom line, `describeModMismatch` in `src/netCore.lua` for a room with other mods. What not to break:
   - A mod is played by a tick under Modded Online. Never tell anybody to switch one on in `load_order.txt` or Modlunky: then it runs by itself, and that room takes nobody either.
   - `note` runs whenever the menu opens and starts no program. What needs one (`PackSetup.assetDirs`) is remembered from the start (`leftOut`).
   - A folder's name can have spaces and commas. Take spaces away at its ends only. A line of `mo_host.on` is one name.
   Tests: `tests/test_mod_choice.py`, which plays several starts of the game, `tests/test_mod_signature.py`, `tests/test_vanilla_ui.py`.
24. **What a player has reached is never lost** (dev133, `src/saveShare.lua`, with the whole design in its comments). What not to break:
   - Each hosted mod has a text of its own, `save.dat.<mod>.mo_kept`. It loads and saves through `SaveShare.context` (`src/modHost.lua`), and never gets the engine's `save.dat`.
   - `savegame.sav` has one place in our folder. The engine reads it by that name before any script, and writes over the player's own if there is none. So in the main menu it is there for
     the next start, and everywhere else for the game that runs ("the place"). `mo_of` says whose it is. That is why a player is asked to close the game from the main menu.
   - A mod goes on from here or from its own folder, and never from one file of each ("whose is newer"). `mo_synced` is what both had last, `mo_played` says that something was played here
     since. If its own counts and the game has read ours already, one more start is asked for. After an update of the mod nobody can tell whether its own is the player's or came with it,
     so ours goes on.
   - The room host's texts are in memory only, and their values of `savegame` are in there from the camp to a transition only. The game writes its save as the death screen begins. When else it
     does nobody knows yet, so `mo_fields` says at every load what the player's own were, and the next start compares (`rightOnes`).
   - **Never put a value back only because it is written down.** The player may have played without us since. Until dev132 weeks of characters, shortcuts and wins went that way. In one
     save nothing ever gets less, so something that is less is the proof that the file is not the player's. If the game has counted anything since that evening, only that comes back. A counter
     that is less means another save: the player has begun anew, and it is left alone.
   - Nothing is written over that is not kept elsewhere (`aside`), and a file that cannot be read is not one that is not there. If one of those by which it is decided whose is newer
     cannot be read, nobody knows yet (`unread`): nothing is taken or written, and it is looked at again (`owed`). Test with a file in use, a full disk and a kill in the middle.
   - An evening as a guest is not "played here", though the game counts it in the save (`mo_guest`). After a lost line the player stands in the camp by themselves until they are back in the
     room. That is still the same evening (`ended`).
   - **`ON.SCRIPT_DISABLE` comes when our own tick is taken away, and also whenever the game is closed.** In the first case the game goes on without us, so everything has to be the player's own
     and the place the running game's. In the second the place has to stay for the next start. Only a click a moment before tells the two apart (`module.off`).
   - A mod's loader may take an empty text for no news. So before somebody's progress comes or goes, every mod saves once (`everyModSaves`).
   - A note belongs to one file, and is found by its name. Whoever gives a file another name has to see to what is noted under that one (`runs`).
   - The note at the end of the game can have counted a run more than the file. Then the file is older than the note, and not newer (`sameSave` in `rightOnes`).
   - A new name for a file of the player's goes into `.gitignore`, `tools/spike2.py` (`personal`) and the tests of the archive.
   Tests: `tests/test_progress.py` and `tests/test_save_share.py`, on the PCs of `tests/save_pc.py`, which start with the real end of main.lua. Both have random stories. After a change run a few
   thousand more of them than the suite does (`live(seed)`, `live(seed, kind=InRooms)` and `test_random_evenings(seed, steps=15)`): they found what no test that somebody had thought of did, one of
   them after 1,800 without a fault.
25. **Whose progress everybody in a room plays on** (dev133, "in a room" in `src/saveShare.lua`, SERVER_MODE.md "Whose progress everybody plays on"). What not to break:
   - Two words, and one player for each. What the NEXT run is played on comes from the room's host. What the run that IS ON is played on comes from its world host, and goes to who is out of it only.
     The relay passes on nobody else's, and none that a run has overtaken (`may_say_it`: `e` in it is the last run that whoever says it had heard of).
   - **What has come through whole last counts, and it is the same for every game** (`room.forNext`). The relay says with the start whether everybody in that run has it (`note_word`, `word` in
     `run_start`). If not, nobody goes by it, and the run is played on what the last one was. (Since every start waits for the host, that is for faults of ours only.) No game works that out for itself, because none can know what another one has missed. Each rule by
     which they did had a hole.
   - All of it is in the relay's one order, and so is the start of a run. **Whoever takes it takes it at its place in that order** (`beforeRun` is the first thing that `onRunStart` does, also for a
     run that this game is not in), and nobody who is in a run takes anything. Whoever has said it hears it as it comes back, like all the others. If it is not their own progress, they go
     by it as the run begins, like all the others too (`goAlong`, `together`): they may have bought something since, or have heard what the run before was on.
   - **Whatever asks the relay for a run asks `module.everybodyHasIt` before**, every frame until it says yes (`src/eventSync.lua`). There are three ways: the camp's door, a public room that is ready, a restart.
     It must never say no for ever (`START_MS`). But it must not give up as long as whoever has the room may only be silent: the relay puts them out after 15 seconds, or when they have loaded something for longer than is
     likely for that machine, and the next one says theirs. An answer from before somebody came is no answer. In a run the host says nothing more by themselves, so it is asked for again, once for each (`askFor`).
     Until just before its release dev133 went on after 5 seconds without them. Then somebody who had come since the last run played on their own, on other floors than everybody else.
     The ten seconds for an answer to the request begin after that (`pollRestartResend`, `module.pollStartResend`).
   - **Every run gets the host's anew, whoever asks for it**, and nobody works out if that is needed. It was tried (say it when it has changed, note who has none), and each rule for that had a hole:
     130 of 300 random parties were on two different ones in some run. A run can follow a run without the camp in between, again and again. Only what was said for a start (`s`) answers that
     question: what was on its way already may be older than what the host is on. And only if whoever said it knew of everybody who is there (`u`), because who came since has the end of it only.
   - A question from outside the run that is on does not cut the answer to one from within it short (`room.starts` is the run of whoever asks). Whether a game is alone goes by the start itself
     (`whoIsIn`), because a lobby message can be lost.
   - The relay begins nothing for a game that has not heard who has come or left (`knows_who_is_there`, `ln`), nor a start that it held for the server's game if somebody has come meanwhile
     (`release_held_start`). A new way to ask for a run has to say `ln` too.
   - **Everybody plays on until the start is there**, so the host can have reached something since their word: the last one goes through a door as the vote passes, or they buy something in the camp. Only their own game can
     know that. It compares right before its own warp into the run (`module.atOurWarp`, `reachedSince`) and lets that run begin once more (`onceMore`, `module.pollOnceMore`), never twice in a row for the same mod (`restless`). Every mod has to save
     before it compares, or what one has in its memory only is missed. And the relay takes a restart that names the run that is on (`e`) whenever it comes, `RESTART_DEDUP_S` or not.
     Until just before its release dev133 had this as a limit. In 4 of 400 random parties that run was played on two different ones to its end, and nobody could come into it.
     The first floor of a run that begins once more is different on the others' games, so the host's says nothing of it (`beginsAgain`). Else the relay has it loaded again first, and what a mod comes to with that the host has not said.
   - **A load that is under way comes to its end before the warp into the run**, and for the mods that is a door like any other. So nothing is compared as the start is heard. At our own warp whoever goes by somebody else's goes
     back to what has been said for the run, if a mod has come to more since (`backTo`), the server's game too, though the start does not name it among those in the run (`slots`). `room.goes`, `behind` and `again` belong to that one run and are gone as soon as this game is out of it. Else a host who comes in at a
     later door throws away the run that the others are in.
   - Each word says itself whose it is (`w`): what this game knows of the lobby may be older than the word.
   - What is reached on somebody else's is written down for nobody. That is why the next one who has the room goes on with their own, and never with what they were on.
   - A mod that merges what it is given with what it has, or loads only once, cannot be on somebody else's alone. The log names it (`odd`), and nobody may branch on its name.
   Tests: `tests/test_whose_progress.py`, `tests/test_house.py` (the relay's half), `tests/test_start_waits.py`. `tests/party.py` plays random evenings of up to four people in a room, about ten in a
   second, with a host whose line goes silent in the middle of a word. After a change let it play some thousand other ones: `python -c "import sys; sys.path.insert(0, 'tests'); from party import Party; [Party(seed).play() for seed in range(1000, 1600)]"`.
26. **A hosted mod's own files** (dev135, LOADER.md "Files from anywhere"). `installImports` and "the mod's own files" in `src/modHost.lua`, "pictures from anywhere, and updates of a mod" in
   `src/packSetup.lua`. What not to break:
   - `require` goes by the engine's rules, one by one (Overlunky's `lua_require.cpp`). A file that returns nothing gives `true`, and only one that is not there gives nil. A mod that looked at that stopped
     at the first of its own files.
   - What the game gets for a script's picture is what Playlunky has made of it for the pack that asks, and that is ours. So each picture that a mod keeps outside of `Data`, `res` and `soundbank` is
     linked to `mo_pictures/<mod>/<its path>`, and only the game is told that path. One that Playlunky has not converted is refused: the game closes without a word if it is asked for it.
   - Whatever else a script opens is found in the mod's own folder. What only the engine can open is asked for as `../<mod>/path`.
   - **Link no `.lua` file and no `mod_info.json` from another folder of a mod.** Playlunky would run the one and read the other as ours.
   - Playlunky does not look if what it has converted is still there. Whoever takes some of it away has to take our `mod.db` too.
   - A hard link goes on to be the old file when an update puts a new one in its place. `mo_files.txt` says how each file was as it came here, and that is how an update is noticed. A list of files counts only if its last
     line has come (`that is all`), because what is not in it is taken away.
   - Something new asks for one more restart. A mod that writes pictures of its own would do so at every start, so after three in a row it is played as it is (`MOST_STARTS`).
   - "Restart the game" is no answer to an error in a mod. `ModHost.faults` has what it said, and the menu's bottom line shows it.
   Tests: `tests/test_mod_files.py` on the PCs of `tests/mods_pc.py`, which have Windows' commands and Playlunky's converter in small, and `tests/test_mod_host.py`. After a change to a command run it in Wine as well,
   with `io.popen` as `cmd /c`: that one breaks off in places where a stand-in does not.
27. **A mod's own screens** (dev136). SERVER_MODE.md "A mod's own screens" has every step. What not to break:
   - A mod holds the world with `state.pause & 2` while nothing loads. If a hosted mod has opened the journal (`module.modPause`, `module.modsBook`), it is a book, and each player closes their own. If not, it is a menu that
     everybody operates together.
   - **Every game has to count the menus of a screen alike** (`module.menuHere`). So nothing in it goes by updates, pictures or time, because those are others on each game. A press says for which run, screen and menu it is, and
     waits where that one is not open yet, or where the run is not there yet (`module.menuAhead`). Until dev135 it was lost there, and that game picked something else.
   - Time alone does not show that a menu hangs. The pad gets it back only once something was tried in vain, or somebody who reads for 20 seconds picks on their own from then on.
   - Nobody sits at the server's game: `module.pollOwnBook` closes a book there, or that game steps out before the players stand at the door.
   - A fade in the middle of a floor is one more screen for the game that has it (`engaged = false` in `src/inputSync.lua`). That is all right if every game has it at the same frame, as with a book that each of them closes. If one has it alone, that floor
     is loaded again for everybody.
   - **The game never gets more pages in the journal than it has built** (`journal` in `src/modHost.lua`). Every longer list of a hosted mod has closed it, and none that was not longer. The cause is not proven (CHANGELOG, dev136).
     The mod counts in its own numbers, so whatever else it may come to read or write a page number by has to go through `journal.toMod` and `journal.toGame`.
   - Nobody has seen yet that the game takes other numbers on the pages of a journal that stands still (`journal.move`). It is needed for the 20 pages in HDmod's camp, and not on the floors of its tutorial.
   Tests: `tests/test_menu_of_a_mod.py`, `tests/test_book_of_a_mod.py`, `tests/test_custom_journal.py` on the journal of `tests/journal_engine.py`, which "closes" as the real one did.
28. **In which order our own callbacks run** (dev136, "the order hosted callbacks run in" in `src/determinism.lua`). The engine goes through a script's callbacks by a table of their numbers. As the pack starts those have no gaps, and the order is the one in which
   they were registered. But what we register after the hosted mods can come before all the others: with about 180 callbacks of mods or more, for up to one list of mods in twelve, and for that one always. (Not where a mod has a callback for that event as well and
   we are in a room.) Reckoned from the source of Microsoft's library. Nobody has reported a fault that comes from it.
   - Whatever counts on another callback of ours for the same event goes through `module.ordered(event, name, fn, tail)` in `src/eventSync.lua`, or `Determinism.head` and `tail`. Those run one after the other as registered, with hosted mods or without.
   - `Game.LATE_FIRST` in `tests/whole_game.py` puts those last ones first, as the real game can. On dev134 nobody could come into a run under way then. `BACKWARDS` is the other way round, `MIXED` a number for an order that is neither. The mod in there is always
     hosted as in the real pack. Hosted past that, its callbacks came after our last ones.
   Tests: `tests/test_ordered_passes.py`, `test_whatever_order_the_engine_has_our_callbacks_in` in `tests/test_joins.py`.
29. **What a hosted mod goes by** (LOADER.md "What a mod may go by in a room"). Each game has its camera on its own player, and keyboard, mouse, controllers and options are those of one PC. A mod that moves or gives something by
   them comes apart in a room, and nothing of ours notices why. On 28 December 2026 two simulated games of another mod of the owner's (that of item 26) were compared frame by frame in each of its places, with other clocks, buttons outside of the game, files
   and callback orders. The worlds were the same everywhere but on three floors that go by the camera, up to 56 tiles apart. The owner has a patch for that mod. Nobody has seen it in the real game.
   - Look there first if `PLACED`, `TAKEN` or `CORRECTION` come on the same floors of one mod again and again.
   - Not built, because it is the owner's choice: hosted callbacks could be told the first player's uid in `camera.focused_entity_uid`. Every mod that goes by it for how loud a sound is would play what is around player 1, for everybody.
30. **The first time in the camp** (dev137, `prologueEnds` in `src/saveShare.lua`, SERVER_MODE.md "Whose progress everybody plays on"). What not to break:
   - The game keeps it in `savegame.tutorial_state`, up to 4. It counts the last two steps itself, as somebody unlocks the camp's main exit and goes through it, and in a room nobody does (`hookMainDoor`). So a run that begins through
     that door ends it. `start` in `run_start` is not there then. A mod's own beginning can go by that number, as HDmod's does.
   - It ends in what has been said for the run too (`set.values`, `room.forThis`). Else the host has come to something new with it, and that run begins twice. The adapter `hd-prologue-exit` of dev64 did that. It is still there and finds 4.
   - It ends in the own save of everybody who is in that run, whoever comes in at a door and the server's game included. That is the one exception to "what is reached on somebody else's is written down for nobody": they have seen it
     themselves, and the game writes it down in each one's own journal too.
   - Never end it for another door. Nobody can say what a mod has behind one. From HDmod's tutorial the way leads back to that locked door.
   - For whoever comes in at a door it ends in their own save once they are really in the run (`room.first`, `areIn`): after another door, or after the relay's `JOIN_STAYS_S` there. **Never end it at once and set it back if it does not work out.** That
     was tried before dev137 was given out, and a try has too many ends for it: the relay can put them out on any later floor (then they lost it again), and nobody says a word if their game is closed in that load or the others begin a run
     without them. But where what they play on is their own, it has to end at once, or their floor is another one than the others'.
   - The game may be closed before it has written it. So this one value may be less in the player's own file than in the note, and that is no proof of somebody else's (`late` in `rightOnes`). With all others it is. The note stays then, but
     from there on it says only that (`takeBack`). With the rest of that evening in it, their own save is taken for somebody else's at some later start: the note grows along with what the player reaches alone, or they come to just what that host had.
   - A save that the player has deleted takes its note along (`import`). Else the new one gets the end of the first time from the one before. A mod's text that comes into a folder where there was none does not: it says nothing about whose values the save has.
   Tests: `tests/test_prologue_ends.py`. The players of `tests/party.py` are somewhere in their first time.
31. **The start of the game, which a hosted mod has missed** (dev137, the section of that name in `src/modHost.lua`, LOADER.md too). Playlunky has us off at every start of the game until the player ticks us in the main menu, so the logo is over. What not to break:
   - The mods' callbacks for `ON.LOGO` run once, right after the last of theirs for `ON.LOAD` and before those for the menu. What they say about where the game goes next is taken back (`GOING`).
   - Each runs as the engine would run it: only if it is still registered and its mod has not stopped with an error, with a bare `clear_callback()` that means itself (`logo.clearsItself`), and not again if the engine gets to it.
   - `ON.INTRO`, `ON.PROLOGUE` and `ON.TITLE` are scenes and are left out. The log names who has something for them, if they are over.
   - They run on the player's own progress, and are not run again when a mod is given somebody else's in a room. That is on purpose: one that changes something in the engine, or asks for callbacks, would do so twice, on the guests' games only.
     So what a mod works out there from its save stays the player's own. HDmod does that with the unlocked characters, and does it again for each floor (`unlocks_load`, public copies of June and December 2023). If floors differ between the host and the others
     with a mod that is named in the log's line about ON.LOGO, look there.
   Tests: `tests/test_late_start.py`.

32. **What a hosted mod hears at the end of an update** (dev138, "THE END OF AN UPDATE" in `src/determinism.lua`). Nobody sends ON.START, SCREEN, LEVEL, those of the other screens, FRAME, GAMEFRAME, LOADING and RESET. At the end of each update the engine goes once
   through all callbacks of a script and runs each whose event has come since it did so last (`LuaBackend::update` in Overlunky's `lua_backend.cpp`). What not to break:
   - **Whatever a hosted mod hears otherwise than it would by itself is a fault of ours.** `tests/update_engine.py` goes about it word for word as the engine does, and mods made up by chance run in it once by themselves and once hosted. A new kind of callback belongs in there.
   - In a room whichever callback the engine comes to first begins the whole pass (`runTogether`): our heads, those of the mods for all of these events in the order in which they were registered, and our tails. Then ON.RESET, and ON.LOADING on the way out, which have
     passes of their own as before (`hidePress` and `afterTheMods` in `src/eventSync.lua`). Alone each of them runs when the engine comes to it.
   - What has come we work out ourselves (`COMES`), for each callback anew at its turn, because the one before it can hold the world or go somewhere else. If the engine comes with something that we have not seen come, that has a pass of its own, and the log has a line with `ORDER:`.
   - That goes by the game as the engine left it after the last such pass (`look`). It has to be noted before anything of ours or of a mod's changes it, and our own warp is done as a picture is drawn. So every callback for GUIFRAME and PRE_UPDATE asks for it first
     (`AROUND`, `Callbacks.first`). A callback that goes past `src/callbacks.lua` and changes something there would come too early.
   - A load of ours that some script has called off looks like a screen that is there (`state.loading` 3). It goes on before anything of that update is worked out (`Determinism.beforeLoaded`, `carryOn`). Else `hidePress` is asked twice for the
     same load, and the second time it says that the mods have heard of it already.
   - **Every update ends in the same way, also one that a replay plays, or a late game as it catches up** (`gameframePass` in `src/rollback.lua`, `replayPass` and `replayed` here). The engine's own calls at the end of such an update go unheard, because they come before the replay has run
     what has its turn before them. Make no other way for a special case, such as the last frame, one in which nothing moves, or the one that a drill comes back to: each of those that there were had a callback or a timer too many or too few.
   - What the engine compares with is in its saves, its count of frames too. So what we have noted of it is kept with each checkpoint (`notedCapture`, `notedRestore`). Whatever else is kept there as the number of a frame has to be right after a load as well, and a checkpoint can be made in the
     middle of a replay, where that count stands still (`timersCapture` in `src/modHost.lua`).
   - ON.GAMEFRAME comes once for each frame that the engine has counted, and it counts none as long as a screen fades or in the ankh's scene. That goes by the pause as an update begins. So the one in which the world goes on again has none, and that has to be so in one that a replay or a
     late game plays too, where the engine counts nothing at all (`isCounted`). An update that somebody holds, our gate or a mod, has no ON.POST_UPDATE: the engine has BLOCKED_UPDATE then.
   - What runs first in that pass can call off the very restart or load that the engine has come with (`hidePress`). Then nobody is told of it, not even the one that it came to first (`runTogether` gives back false).
   - ON.FRAME is for floors only. Until dev137 it ran as ON.GAMEFRAME, in the camp and between two floors too, and HDmod's trap went off there.
   Tests: `tests/test_end_of_an_update.py`, `tests/test_frame_on_floors.py`, and for replays `tests/test_rollback_timers.py` and `tests/test_catch_up.py`. The last one has mods made up by chance in a game that catches up, has a drill, is corrected or has guessed wrong. Each of
   them has to hear what it hears in a game that this never happens to. A few thousand more after a change to any of it have found what no other test did. In `tests/whole_game.py` a line `ORDER:` is an error of that game, and `leads` puts the callbacks
   for one event before all others, as the real one's order can have it.
33. **A hosted mod's dice** (dev138, `module.newGenerator` and `placed` in `src/determinism.lua`, LOADER.md "What must not regress"). What not to break:
   - **No roll says anything about another one.** In a room all seeds are the run's number with a few bits turned, so the generator has to make something entirely different of that. Until dev137 `math.random(4)` as a run began settled what it came to at every
     later moment of that run. Each choice by itself was even, so no count of single rolls shows it. Look at two at a time.
   - Each step of a load has a seed of its own (`rollsAnew`): the way out, right before the next screen is loaded, and once that is there. The run's time, by which the frames of a floor go, stands all the while, and between two floors too. Only the two on the way to a run's
     first floor are the same (`beginFreshLoad`), because a game can miss one of the two as a run begins. If something new gets a seed by the time, look at what else has one at that same time.
   - On the way to a floor that time need not be the same on every game yet (item 34). So the steps of a load go by the number of the screen that the gate counts, and only a floor that is there goes by the time (dev139). Not by that number there: whoever comes into the run on it has had other screens.
     And what a mod rolls on the way there comes to something else on the game of whoever comes in: they come from the camp.
   - All callbacks for the moment in which a floor is there share the mod's generator. Only the game's own dice begin anew for each of them (`placed`). So a mod that rolls at ON.SCREEN and once more at ON.LEVEL comes to something else there on a game that has no ON.SCREEN: as a run begins anew while one game is on
     the transition already and another still on the floor. Found by the review of dev139, and not corrected.
   - That time is not the same on every game as a later floor is loaded again, because each leaves it at another frame. So that way goes by the seed that comes along with the floor (`EventSync.loadAgainSeed`).
   - Whoever rolls at the same moment has a seed of its own: each mod (`own`, by its folder's name) and each callback (`placed`, by its file, its line and its event). Never go by its turn or by how many there are, because those are others on a game that came into the run later,
     and never by where the game is on that PC (`placeOf`).
   - `math.randomseed()` without a number goes on from where the generator is. A fixed one would give every run the same rolls after it, and one by chance would be another on each game.
   - How 2.5 picks the boss of the Olmec area is not known. 50 made-up mods that pick one of four came to different ones on dev137 too, but in one run the area told the boss. If it is still Olmec every time, ask for the `main.lua` and the `src` of their 2.5, and how many bosses it has.
   Tests: `tests/test_mod_dice.py`.

34. **What hosted mods time by frames** (dev139, `module.newClock` and `module.clockTo` in `src/determinism.lua`, `name_clock` in `server/server.py`, SERVER_MODE.md "The mods' count of frames"). `get_frame()` is the same number on every game of a run. What not to break:
   - To be the same comes before all else, so a game goes to the number that is named even if its own was higher. That this does not happen is up to the relay: it goes by every game in the room, those in the camp too, by how far each can be by now, and by what it has
     named before.
   - **Whatever has all games load a floor at the same time has to bring a number** (`clk` in `run_start` and `floor_warp`, and in `coming` if somebody comes in who is further, or may be by then). Every warp of ours goes through `pollMoWarp`, which takes it. If there is none, each game goes on from its own.
     An ordinary door needs none: the count goes on with the run's time, and that is put right there.
   - It stands from that warp until the floor is about to be built. Each game plays another number of frames in between, and the run's time becomes another one at another step of the load on each.
   - `get_ms()` must not jump, so it cannot be the same everywhere. HDmod's music waits by it. A count of its own for what is drawn, and another one for the world, is no way out: a mod compares what it has read in the one with what it reads in the other.
   - It moves as an update ends (`determinism:clock`, the first of our heads for ON.POST_UPDATE, so that a mod is told the number of that very frame there, as by itself), at the head of each pass and with our own warp. If it moved as a mod asks, what it says would go by when that was. At ON.GAMEFRAME alone
     it stood wherever the engine has none.
   - A checkpoint has all of its fields (`state`, `setState`), or a replay reads other numbers than the frames had the first time.
   - Whoever comes in later gets where it is by then, from the game that sends the run (`module.clockOfTheRun`, nothing if no number has been named). The number of the start is not for them (`run_payload` has none).
   - `floor_warp` comes from a player's game. The relay takes a `clk` out of it and puts in its own.
   - **All of it goes by the run's time (`state.time_total`), so nothing works where that is another one.** It is, on a game whose party was through a door some frames before the others' or after them. Whoever decides the next door says it (`tt`, `tbar.timeIs` in `src/eventSync.lua`): the server's game as a value, the relay
     by its rule and as a difference, like every count there. Up to that door nothing may go by it (item 33). Where nobody decides (another way to a floor, a door that gave up) it stays apart until the next one.
   - A relay before 1.0.40 refuses a door that has it (`Network.takesRunTime`). So whatever else is to be new in `tready` or `floor_go` has to ask which relay it is, or everybody stands there for 20 seconds.
   - A global interval comes at the multiples of that count on a floor (`module.timersGoBy` in `src/modHost.lua`, called in `onGateEngaged`). By the run's time only if the relay names no number: that begins at 0 with every run, so one that is longer than a run would never come. One that was set since that floor was about to
     be built counts from there. A global timeout is left alone. On the transition they go on. Do not hold them there, because a mod may move something by them. Nor leave out the first one behind it if one has come there: whether one has is not the same on each game.
   - What a mod counts or keeps for itself from the camp or the run before is each game's own, and so is `get_global_frame()`. If something of a mod comes apart by some frames and all of the above is the same in both logs, look there.
   - **The simulated engine builds a floor from all that it carries along**, the run's time, the money and the history of its streams too, so that nothing is forgotten where a whole run is handed over. The real one goes by the seed alone. A test in which the games are to differ in one of these has to take
     that out (`by_the_seed_alone` in `tests/test_mod_clock.py`).
   Tests: `tests/test_mod_clock.py`, `tests/test_relay_clock.py`, `tests/test_determinism.py`, `tests/test_hosted_timers.py`, `tests/test_server_floors.py`.
35. **One player's own pause menu** (dev139, `module.ownMenu` in `src/inputSync.lua`, SERVER_MODE.md "One player's own pause menu"). The engine has no ON.GAMEFRAME for an update at whose end `state.pause` is not 0, and that menu raises flag 1 by itself, on one game. What not to break:
   - The flag is down from the head of ON.POST_UPDATE to the tail of ON.GAMEFRAME, and then up again. Whatever has to come on every game at the end of an update belongs in between. The mods' level timers cannot: the engine has them behind all callbacks. So it is down once more for their turn (`dispatchLevelTimers`).
   - Only flag 1, only if no other one is up, and only where the gate takes it down as well: in a run, on a floor or a transition. Everywhere else the menu stops that player's game as ever. With another one up (a boss's scene, in which the world goes on, or a mod's own menu) a mod can still find it on that game alone. If the log
     ever says that the real menu raises it in an update, that is the next thing to do here.
   - What was taken down is forgotten at each ON.PRE_UPDATE that the gate lets through. Else it goes up again after the player has closed the menu, and stands for good in a game that is out of the run by then.
   - It is not in `preUpdate` itself, because many tests cut that function out and run it alone.
   - Nobody has seen how the real menu does it. The tests have it both ways, in the update and before it, and the log says it (below).
   Tests: `tests/test_own_pause_menu.py`, for replays with the made-up mods of `tests/test_catch_up.py`.

### Recent changes worth reading

| Build | Commit | Why it matters |
| --- | --- | --- |
| dev139 | this build | A hosted mod's `get_frame()` is the same number on every game of a run. The relay names it. What comes every so often comes at the same frames, and the run's time is put right at doors. One player's pause menu keeps nothing from the mods and from us on that game. |
| dev138 | `eaeefd7` | A hosted mod's callbacks for ON.FRAME run when the game would run them. In a room a mod hears what comes at the end of an update in the order in which it registered its callbacks. No roll of a hosted mod says what another one is. |
| dev137 | `d206795` | The first time in the camp is over for everybody in a run that begins through its main exit. What a hosted mod does at the game's first screen is done. |
| dev136 | `5bd1b20` | A hosted mod's own journal no longer closes the game. A mod's menus pick the same on every game, and the server's game is not held by its books. The mods of every game hear of a restart, or none do. One slow line no longer makes everybody slow. |
| dev135 | `15c4a9d` | A hosted mod can keep its pictures and sounds in any folder, its `require` is the engine's, and an update of it is noticed. |
| dev134 | `f446143` | A run always has somebody in it. Whoever leaves one can come back as often as they like. Who leaves as a floor is loaded again is gone from the same frame everywhere. A new room begins anew. |
| dev133 | `547ebf1` | The game's own connection without Python, the relay as a service, a tool for the archive, and no test switches in a released build. What a player has reached stays. |
| dev132 | `9299c15` | The relay checks and limits what comes in, and notices when it has too much to do. The shared save writes its two files only. |
| dev131 | `9145feb` | A room carries on whoever leaves, and players come into a run at a door. |
| dev130 | `5594752` | Players' games put each other right: lives, conditions, things. The relay says whose is right. |
| dev129 | `f990b08` | Without a server's game the relay decides doors, counts, gold and places, and has a floor loaded again. |
| dev128 | `28ece8e` | The relay compares the players' games and writes down which is right. |
| dev127 | `fe102c9` | The relay decides a late player's input, and their game catches up. |
| dev126 | `afb3c9a` | The way back works with a mod's run that is not wholly known. The log watches the HUD. |
| dev125 | `7d36078` | The server comes back into a run at a later floor. |
| dev124 | `5185df0` | Gold during a level. What is put back looks as it did, and stays. |
| dev123 | `67b5515` | What differs in the rest of the world is put right, on the server too. |
| dev122 | `1a708ef` | The bag of a dead spelunker comes along, so counts stay right after a revival. |
| dev121 | `c8c8051` | A wrong game takes the right spelunkers on an exact frame, a dead one included. |
| dev120 | `0a390d2` | Shared dice in every level frame. The server's log names what differs in the world. |
| dev119 | `40292cd` | A spelunker in the wrong place is put right in ordinary play, both ways. |
| dev118 | `1be147a` | Health joins bombs and ropes. A server that is outvoted takes the players' counts. |
| dev117 | `3cf1c9e` | A server keeps hosted sound callbacks from the engine. |
| dev116 | `a7270a8` | A body decides nothing. A silent server is replaced in 5 seconds. |
| dev115 | `cedac53` | First server decision applied during a level: bomb and rope counts. |
| dev114 | `06b5877` | Added negotiated gear transfer to the existing decision. |
| dev113 | `74fcd43` | Moved the server's floor decision ahead of generation. |
| dev112 | `e711616` | Requires a fresh run ID after stale inputs crossed a restart in QVVL. |
| dev111 | `9641b8c` | Added stable-link delay, canonical inputs, host checks and on-demand prediction limits. |
| dev110 | `6ea9f7a` | Added opt-in floor recovery without replay. |
| dev109 | `74f2166` | Seeded earlier hosted passes on fresh loads and preserved hooks on cancelled restarts. |

## Suggested next change

**Nothing has to be built** before dev128 to dev139 have been played in the real game, in the order at the head of TESTING.md. Then the release: `tools/release.py` makes the archive. **It goes to the public
repository only when the owner says so.** The relay on the Ubuntu machine has to be updated before the players, because dev132 and later refuse one before 1.0.35. Known and not built, because it is the owner's choice: what a hosted mod is told of the camera (item 29).

Two older faults with hosted mods are known and not corrected. The review of dev139 has found them:

- **Whoever comes into a run under way has no ON.START** (since dev131). What a mod sets up there is missing on that game until the next run. The public copy of HDmod of December 2023 has five of those. Four put back what is so anyway in a game that was just opened, or what the run brings along (the quest flags). The fifth
  is `GHOST_TIME = 9000` in `lib/entities/ghost.lua`: on that game the ghost comes after three minutes, on the others after two and a half. To run them all there is no way out, because a mod may give everybody something at that moment, and the world would be another one on that game then.
- The restart while one game is on the transition (item 33).

From a `desync_log.txt` of dev139 or later, a mod that does something every so-and-so-many frames:

- **`the mods' count of frames, a run begins: 4946 on every game. Here it was at 4321`**: the first number has to be the same in all logs, for each run. So has `clk=` in the `gen[pre]` lines of each floor (`-` there: no mod is hosted).
- **`SO IT GOES BACK`** behind it: that game was further than the relay had heard of. Did its pings get there? What the mod was waiting for by its count is late there. (On the server's game, as it comes back into a run, it can be right.)
- **`the relay names none`**: a relay before 1.0.40, or one that was not started again after the update.
- **`clk=` differs, and the lines before it do not**: the run's time was another one as that floor was built. Compare what `applyFreshRunReset` and `applyStateSync` have done on both.
- **`the run's time is 1057 in this room, and was 1037 here: put right`**: that game's party was through the door before this one 20 frames earlier than the others'. So the floor before was not quite the same there. Its `FLOOR` lines, or a `PLACED` or `TAKEN` on it, may say why. At every door, by a few frames each time: then
  the time does not stand between two floors in the real game, as is taken for granted here (read in Overlunky: "Total frames of current run, equal to the final game time on win"). It does no harm, but say so here.
- **`the pause menu here (or a window that has lost the focus) was up as the update at 3:512 ended`**: that is how the real game does it, so item 35 was needed, and faults of the builds before may have come from it (somebody in the wrong layer on one game, after a layer door). If somebody says that they had the menu open on a floor and there is no such line, it was not needed.

From dev138, with a red Lua error on the screen:

- **It names a file of a hosted mod**: in which callback is it (the number behind the file is the line), and for which event was that registered? Would the game run it on this screen (`lua_backend.cpp`)? Would what it asks for be there without us? If one of the two is no, it is ours.

From a `desync_log.txt` of dev138 or later:

- **`ORDER: the engine has ON.X, and we have not seen it come (screen=12>12 last=11 loading=0>0 time=40>40 pause=0)`**, or `... after the others`: somebody has changed the game between our turn and the next picture, or the engine asks for that event in another way than
  `COMES` in `src/determinism.lua` does. The numbers are those that we had noted and those of now. The mods heard of it, but perhaps in another order than on the other games. Is a script on that is not hosted? If not, compare with `lua_backend.cpp` of the Overlunky in that Playlunky.
- **`ORDER: ON.X has run, and the engine has not asked for it`**: the other way round. The mods heard of something that the game does not have.
- **`ORDER: *** the end of an update has failed`**: a fault of ours in there, with its text.

From the logs of dev137 or later, HDmod or any other mod:

- **`camp doors hooked: ... | prologue at 4 of 4`** for each camp in a room. With less than 4 there after a run through the main exit, that run did not end it: is there a `save share: the run began through the camp's main exit` at its start (for whoever
  came in later: at their next door, or after 20 seconds)? With 4 there
  and a camp that still begins with the first time, that mod goes by something else. Which of its files decides that?
- **`save share: the game had not written yet that its prologue is at 4`** is right after a run without a death: the game was closed before it wrote its save. If it comes at every start although somebody has died in between, the game does not write
  its save there.
- **`mod host: we start when the game's first screen is over. What the mods do there (ON.LOGO) is done now: HDmod: 3`** comes once for each start of the game. Not there: none of the ticked mods has a callback for it. `...and the game stays where it is,
  though one of them has said otherwise (screen_next)` is right for a mod that skips the intro.
- **`these have something for screens that are over as well. That is not done: NAME: 2 for ON.INTRO`**: if something is missing from the start on in that mod only, look there first.
- **HDmod's Olmec still opens, or is there twice**: is the line with `ON.LOGO` there, with HDmod in it? The game has him go into his second phase below a height of 100 (Overlunky, `set_olmec_phase_y_level` in `game_patches.cpp`), and HDmod
  puts him at 99.5. For the opening scene the game has a second figure of him beside the real one (`LogicOlmecCutscene.fx_olmecpart_large`). So ask for a picture, and if it was in that scene or in the fight.

From the logs of dev136 or later, a mod with screens of its own:

- **The game closes with a mod's journal again**: ask for `mo_journal.txt` from the pack's folder, which has each line at once. `journal chapter 8: ... has 20 pages for it, and the game has built 8` as the last one: it is still
  about the list. `it is open, at page 10` after it: the list was taken, and it is something else. `it has 5 to 12 of the mod's pages now` as the last one: the pages that got other numbers (`journal.move`).
- **`the N pages in the journal are not the M that it got`**: another script changes them as well, or the game keeps them in another way than `tests/journal_engine.py` does. The journal stays at its window then.
- **`mod UI menu sync ended: menu 2 of screen 5, at 140, applied=3`** has to be the same on all games for one menu, up to `applied`. If not, they have picked different things, and the lines of the presses are in between.
- **`mod UI menu sync ABANDONED`**: that menu went back to the player's own pad, with the reason. Once or never in ordinary play.
- **`a mod's own screen stands open there, and nobody is there to close it`** from the server's game: a screen that is neither the journal nor closed by what the players press. What does the mod wait for?
- **`run start: the floor is loaded in update N after our warp (M held)`**: nobody knew before how long the real game fades out after a warp. `N` minus `M` is that. `NOT heard` behind it: this Overlunky does not tell the scripts at the
  end of a held update, and the mods have begun no new run.

From `modded_online_boot.log` of dev135 or later:

- **`hosted NAME`** for each ticked mod is right. `NOT HOSTED, it stopped with an error: NAME: ...` has the file and the line in the mod. Is it something that the engine has and we do not hand on? Then it is ours.
- **`NOT hosted in this start: NAME`**: some of its files have come in this start, and it runs from the next one on. At every start: what does the log of `packSetup` say has changed? It has `NAME: 454 of its files have
  come here, 0 old ones are gone` for that.

From the logs of dev133 or later:

- **In `modded_online_connect.log`**: `to 129.213.14.228:26000 by a socket of our own, 0.0.0.0:51234 -> 129.213.14.228:26000` for each connection. `starting the
  bridge` there instead means that this Playlunky has no such socket, that the relay has an IPv6 address only, or that `useBridge` is on. After `no IPv4 address for
  ...` it is a name that nobody knows, most likely mistyped, on a PC with Python.
- **`nothing from ... in N s, error of the socket: none`**: the game sent, and no answer came. Does the relay's log have a line of it at that time? If not, it is the line or a firewall,
  and HOSTING.md "Nobody can connect" has the steps. With a number, `SOCKET_FAULTS` in `src/netCore.lua` has the ones known.
- **`"useBridge": true`** in that player's config.json is the way back to how dev132 did it. If a game connects with it and not without, the fault is in the new socket.
- **On the Ubuntu machine**: `systemctl status modded-online` and `journalctl -u modded-online`. `Watchdog timeout` there means that the relay hung for a minute.
- **`save share: the save has the unlocks of somebody in a room. Yours are back`** in a `desync_log.txt`, after a session that dev133 had played: then the game does write its save at a moment
  that we do not know of. The date of `savegame.sav` says which. Whatever that is should call `lend(false)` first.
- **`save share: the game has read the savegame.sav of X. It should have that of Y`**: the game was not closed from the main menu after a change of the ticks, or the mod was played without
  us. If neither is so, the place was not ready in time.
- **`save share: what the room's host has does not come. The run starts without it`**: nothing came for 35 seconds, and all that time whoever has the room was in it. With relay 1.0.37 one way to that is known: a machine
  that needs more than 12 seconds for the camp, and its game was closed as it loaded that. (The relay's log has `timed out after ... in a load of the camp` for it then.) Else it is a fault of ours. Is there a `save share: our
  progress goes out to the room, for the next run` on the host's at that time? Whoever was not in the run before may be on their own progress in this one. With relay 1.0.36 it is a game that was closed on the death screen.
- **`nothing from NAME (slot 2) for 12 s: the run begins without them`** in the relay's log: that game was closed, or its line is gone. If neither is so, what does its own log say of that time? A few seconds after they are
  back there should be `NAME waits to come into the run`, and `slot 2 (NAME) comes in on screen N` at the next door.
- **`NAME (slot 2) is heard and hears nothing of what is said to it`** in the relay's log: that game's packets come, and ours do not get there. A firewall or a router of theirs. Often, and with several players: the relay's machine.
- **`save share: a run begins, and we are on our own progress`** on a game that has not the room: right only if the host has nothing to share (`has nothing for the others` before it, or `too large to share` on the host's).
- **`save share: X has come to something since we have said it for this run. So the run begins once more`**: right if the host has gone through a door or bought something in the moment before the start. Often, and with the
  same mod: that one saves something else at every change of the screen. After the second time it says `X says something else each time`, and no more run begins twice for it.
- **`save share: X says something else than the text that it was given`**: that mod adds what it is given to what it has, or loads only once. If floors differ with it, that is why.

From a `relay_log.txt` of dev132 or later:

- **`refused a datagram from <3fa2c1>:52113: state: d`** while only friends play is a fault of ours: `state` is the kind of message, `d` the field that the relay
  did not like. Find out what that game sent, and make the rule in `server/intake.py` wider.
- **`error handling 'state' from ...`** with a traceback, or `faults` above 0 in the line that comes every ten minutes: likewise.
- **`no new room for ...: 12 rooms are open, and what comes waits 130 ms`**: more than that machine can do. `server/load_test.py` says how many it takes.
- `event 57 (chat) still not taken by slot 2 after 40 times`: that game hears nothing, or has a gap that never closes.

From the logs of dev131, somebody leaving or coming in (TESTING.md test 5):

- **In the relay's**: `slot 1 (NAME) comes in on screen 5, with the run from slot 2 (try 1)`, `slot 1 is there after 2.3 s`, `slot 1 is in step again
  after 3.1 s: 90 frames were decided for them`. The first time is what that machine takes to load a floor.
- **`slot 1 could not come in: their floor came out different`** is the line to look for. The new player's `desync_log.txt` has `JOIN: the
  floor came out different`, and the `FLOOR` lines of that screen in both logs name the first digest that differs. If the seed is
  the same, it is something a mod or the engine keeps that did not come along. `hosted run state:` says what of a mod's run was not found.
- **`a mod's run was not the others'`**: the floor is the same, and what the mod keeps of the run is not.
- **`NAME (...) says hello with the id of a game that is there`** in the relay's: right with two games from one pack folder, or from copies
  of it. If there is only one, it had crashed and something was still taken for its word, as the first heartbeat of its next start was until
  dev133. In a room of four that player reads that it is full.
- **`HOUSE: floors are built with pet, shortcuts and characters ...`** must have the same three numbers in both logs.
- **`their game was not there in time`**: that machine took more than 50 seconds to load the floor, or the others stood at its end for 5.
- **`their game did not catch up with the others`**: it is too slow to play faster than they do.
- **`NAME (slot 2) timed out after 23 s, in a load. The longest before took it 4 s`**: that game closed while it loaded a floor. If it is a slow machine and
  no crash, `LOADING_LONGER` is too small. `in a load of the camp` is the same for the camp (dev133), and for the first one there `LOADING_OUTSIDE_S`.

From the logs of dev130 without a server's game (`mo_part.on` and `mo_world.on` make the faults, TESTING.md test 5):

- **`told slot 2 to take slot 1's spelunkers`**, then `slot 2 takes the spelunkers of slot 1`, then `TAKEN from slot 1` on slot 2 with `held N
  ms`. The first line again at each check and never the second: that game did not hear it, or does not do it (`TAKE:` in its log says why).
- **`told slot 1 to see to the items on slot 2`**, then `WORLD` and `MEND` on slot 1 and `MENDED` on slot 2, two to four seconds later. After
  `| not:` is what was not done and why, as with the server's game (below).
- **`the spelunkers on slot N do not stay right`**: taken three times for the same reason and wrong again. Look at what that game does
  with them by itself.
- **`everybody is dead on slot N only`** in ordinary play is the most expensive difference there is. The lines before it
  say what differed first.

From a `relay_log.txt` of dev129 or later without a server's game:

- **`floor_go ... decided here`** once for each door, `kit=0 gear=0` if the games were alike.
- **`the games differ ... | told slot 2 the counts`**: what was wrong and whom the relay told. The same line at the next check
  as well means that the game did not do it. Its own log has `SUPPLIES`, `GOLD`, `PLACED` or `not placed` with the reason.
- **`screen N is loaded again on every game`** in ordinary play is the most interesting line of all: two games built different
  floors. The `FLOOR` lines of both logs for that screen name the first digest that differs.

From a `relay_log.txt` with a server's game, read the lines with `referee:`:

- **`the whole run`** has the counts. With `mo_part.on` or `mo_world.on` on player 2 the referee and the server's game should
  agree nearly every time. With them on player 1, the room host, the rule for two picks the wrong side but for a life.
- **`not judged, a report was missing`**: a lost `chk`. Many of them on a good line mean a game that holds its reports back.
- **`the door to ...: ... on slot N`** without a test file is a real difference at a door, the first ever seen. The players' views are
  from the first frame of the exit, the server's from its last. `the server's game decided otherwise on p1's kit` with all players
  alike would mean that the transition changes something in between, such as a pet's kiss.
- **`the hashes of the places differ, and all that is compared one by one is alike`**: a mount or something else that only the hash has.
  With `Who is alive and where is not in these reports` the run had no server's game, and the players' games did not say more.

If `LATE:` lines look odd (`mo_late.on` makes them):

- **On the late one**: `LATE: we were, from 1:605 (no answer) for 2067 ms: 52 frame(s) of our input decided by the
  relay, 0 of them played otherwise here before, 52 frame(s) caught up`. The second number should be 0 or a
  few. Many mean that it played ahead without answers: look at `ACK_MS` and `usual`.
- **"for N ms" much longer than the gap** plus a second or two: it could not catch up. Then either every
  frame costs that machine nearly 16 ms anyway (the relay's log says `not catching up: the others wait for
  them`), or `update_state()` in a real level is dearer than here. `crash_frame.txt` names `rollback:forward`.
- **Something of a hosted mod is wrong after the fast part** (a timer, a sound, a menu): `Rollback.forward`
  runs GAMEFRAME and the timers itself. Not run in it: GUIFRAME, GAMEFRAME of packs that are not hosted,
  what waits on real time.
- **`GOLD`, `TAKE`, `CORRECTION` or `WORLD` right after a `LATE`**: exposed frames, or something that
  frames played at once do otherwise. Compare the frames.
- **"slot N is late" in ordinary play** without the file is a real gap. Often, on a good connection: is that
  machine loading or saving in mid-level for over 0.15 s without `loading`?
- **Everybody plays in slow motion, and nobody is called late**: up to relay 1.0.38 that was a line that had become slower than the run's delay, or one that shakes. With 1.0.39 the game with the longest way holds back
  instead, or the one whose line shakes the most (`too slow for this run's delay` in its `LATE: we were`), and only that player's buttons answer later. If that player finds it worse than before, `LATE_SHAKES_FRAMES` in `server/server.py`
  is the number to raise.
- **If a game closes in it**, ask for `mo_nocover.on` on the server and `crash_frame.txt`.
- Not built: catching up for the server's own game after it hung, and the same at transitions.

From a test of the way back (`mo_back.on`, and closing the server's game for real), look at the
`BACK:` lines of the server's log and of player 1's, and `the simulation server` in the relay's:

- **"the hosted mods' run goes without"** on player 1's side names what 2.5 no longer has. The five
  `rapidQilin` ones are expected. Any other is worth a look in that version of the mod. The server's side
  says `hosted run state: ... world N, ... of its own (5 more were not found)`.
- **"its floor came out different"** is the open question with 2.5: whatever a mod or the engine
  keeps that a game coming from the camp does not have. Compare the `FLOOR` digests of that screen. The
  seed must be the same, then the entity counts show what kind differs. "the hosted mods' run ... is not
  the host's" names the hand-over of the mod's own state.
- "without the hosted mods' run" on the player's side: this pack has no way to read that mod's run.
  After one floor that differed the server then waits for the next run.
- **`HUD at`** where the display was missing: `NOT drawn by the game, hidden as in a transition` is the
  engine's flag that a door sets, `a mod stops the game from it` a hosted hook. One line on every floor
  is normal. If it says `drawn` with rows `on`, it was drawn, and something lies over it.
- "its spelunkers went another way" after a floor that fitted: something carried over by a
  spelunker, or a stream.
- "frames behind the players": it loads much slower than they do. It waits for the next door.
- No `sim_ask` at all: one game without `backv`, a `mo_noback.on`, or a server not in the camp.
- Players must see no warp and no wait but the usual one at a door.

If a `mo_world.on` test shows something again:

- **Gold:** `GOLD differs at` on the server, then `GOLD from` on the wrong game, two to four seconds
  after somebody took the bar. If the screen does not change with it, the game adds up something
  else than Overlunky's `get_current_money` says.
- **`(in another look)`** after `MENDED`: this game has no texture like it, as far as this pack
  knows. `does not look the same` twice and then `is here too` is a hosted hook that chooses by dice.
- **A block that still looks wrong:** its edges are `deco_*` of it and its four neighbours, its poles
  `deco_up` and `deco_down`. Not copied: corners, the poles of the blocks above and below, and what
  a mod hung on it. Ask for a screenshot of both games.
- `PART (mo_world.on)` on the machine with the file, `MEND at` on the server, `MENDED` on the wrong
  game. After `| not:` is what was not done, and why. `MEND: left as it is` names a type that is
  not in `look.may`, `MEND: 4 times without success` one that does not hold.
- **"has moved since" for a thing that lay still** would mean that speeds or places do not rest in
  the real game as assumed (`look.still`: 0.001 of a tile, speed under 0.05). The fake engine of
  the tests has no gravity.
- "became something else": a hosted hook changed its type.
- **If a game closes in it**, ask for `mo_noworld.on` on the server and `crash_frame.txt`.
- `WORLD of floor` now says how long each kind took. A slow one is looked at every fourth time.

From the `mo_part.on` test:

- `PART` on the machine with the file, then `TAKE at` on the server (or `TAKE at ... wrong
  here`), then `TAKEN from`. `held N ms` is how long that game stood still. After `| not:` is
  what could not be made the same, and why.
- **If the one brought back is not right** (no camera, no buttons, two of them, the ghost still
  there), it is `take.revive`. Overlunky says that `spawn_player` removes the ghost, that
  `health` above 0 and `time_of_death` 0 are needed, and that a clone can crash.
- **If a game closes in it**, ask for `mo_notake.on` on the server and `crash_frame.txt`. The
  body left behind is hidden, not destroyed, because the engine may hold on to it.
- A `TAKEN` in ordinary play is a real difference. The `TAKE` line gives the check that saw it.
  Find what made the games part before widening anything.

The dev120 lines, per floor in the server's log: `DICE of floor` (drawn from **between** two
frames, harmless now), `STREAMS at s:f` (rolled otherwise **inside** a frame), `WORLD` (what
differs) and `WORLD of floor` (how long a look took). A kind that is apart at every look on
every floor may be an honest difference (a cosmetic item) and belongs in the list of what is
left out, by engine type only.

If a game dies again, get `crash_frame.txt` and the exception code and data.
`c0000409` with `7` is an `abort()`, `c0000374` a corrupted heap, `c0000005` a bad read.
`OUT load:PRE_LAYER_DESTRUCTION 0` means that no hosted callback registered through a
global function began after our mark. Hooks a mod put on an entity itself and sound
callbacks leave **no mark**, so it does not clear them. If the server steps out of
runs more than on dev116, try `mo_soundhooks.on` there first. If a `BODY`, `PLACED` or
`SUPPLIES` line appears, find what made the games part before widening anything: the
line gives the check that first saw it, at most 120 frames after the cause.

Not done in stage 3, if it is ever needed: things that hang on others (a monster with something in
its hands, worn back items, tamed mounts), shops, traps with parts, what a monster is up to beyond
its place, speed and walking. Two alike things are told apart by the nearest place only.

For any of them, start with a failing simulated room. Test delayed, duplicate,
lost and out-of-order messages, same-seed restarts, floor changes, death and
revival, departure and handoff. Prove that a newer legitimate action survives.
Keep agreeing clients free of writes. Add no recurring saves, extra waits or
dependency on a rollback PASS. Keep prediction and input latency work separate.

## Running and diagnosing a room

- **The official relay** — HOSTING.md. On the Ubuntu machine `sudo bash server/install.sh`
  updates it, and `py server\server_version.py` on any PC asks which version it is.
- **Server laptop** — run `py server/server.py --dedicated --port 26000`
  and launch the game with `mo_server.on` in the pack folder. An empty
  file chooses a code. A four-letter first line requests a fixed code.
  Read `mo_server_room.txt`. Stop the old Python process after updating
  the relay. Verify its latest startup line in `server/relay_log.txt`.
- **Players** — leave `mo_server.on` off and join by code. For routine
  play leave `mo_rollback.on` off everywhere. Empty `mo_trace.on` enables
  optional light tracing. Full tracing can slow simulation. See
  `SERVER_MODE.md` and `TESTING.md` test 5.
- **If something fails**, identify machines by slot and world host. Select
  the right room and run, then align `[wallclock seq:offset]` by epoch,
  screen and frame. Wall clocks differ and screen numbers repeat. Compare
  the first differing floor digest, player records, door decisions and
  relay events. For a crash, use `crash_frame.txt`, `crash_notes.txt`,
  the next launch's log and Windows Reliability Monitor. Request rollback
  reports and verdicts only for relevant experiments.

## Rollback and earlier issues

`PHASE2_3.md` documents the replay design and remaining limits. Replay
corrections and prediction are experimental. Players need a current PASS
for the hosted mod list and rollback revision, from a solo self-test or six
identical room drills. See `TESTING.md` tests 11 and 12. Drills use
`drill=10` on players only. Try `predict=4` separately after qualifying.
The server stays out of both. On-demand prediction can decline a costly
save or replay. Its 6 ms capture and 16 ms replay budgets are soft limits.

- SWTL drill 35 differed on LEVEL_DECO alone despite matching floors.
  Earlier differences included PARTICLES and AI/EXTRA_SPAWNS. Preserve
  strict comparisons and find the first differing draw.
- BSKU slot 1 had Windows heap corruption (`0xc0000374`). All games lost
  the body at 25:809, 90 frames after the last identical drill. The cause
  remains unknown. Look for `pN gone at S:F` if it recurs.
- XWKS, XPUI and MHFA had unexplained simulation-game stops near loads.
  MHFA also had hosted state size differences and a missing parachute
  after resync. FVSF's died in the teardown itself. A good ordinary run does
  not resolve those incidents.

## Code map and traps

| Area | Start here |
| --- | --- |
| Entry, menu and setup | `main.lua` controls module order. See `src/mainMenuHook.lua`, `src/menuUI.lua`, `src/packSetup.lua`, `LOADER.md`. |
| Protocol and routing | `src/netCore.lua`, `server/server.py`, `server/fake_player.py`. `server/client_bridge.py` is the way before dev133. |
| Which game is right | `server/referee.py`. The relay is three files: `server.py`, `referee.py` and `intake.py` must all reach the server machine. |
| The Ubuntu machine | HOSTING.md, `server/install.sh`, `server/modded-online.service`. |
| What players get | `tools/release.py`. README.md is for them up to "For developers". |
| What may come in, and how much | `server/intake.py`. `server/load_test.py` fills a relay with simulated players. |
| Rooms without a server's game | `tests/player_rooms.py`, on top of `tests/whole_game.py`. `mo_count.on`, `mo_door.on`, `mo_part.on` and `mo_world.on` make the faults in a real game. |
| Looks of textures | `src/skins.lua`, before `src/modHost.lua` in the order. A module here must set its own global. |
| Whole games in a room | `tests/whole_game.py`: every module of a run unabridged, each game in a Lua state of its own on a small made-up engine, with the real relay. Use it for whatever takes more than one game. It has found faults that no test of single functions did. |
| When a script hears of what | `tests/update_engine.py`: one update, word for word as Overlunky goes about it. A mod runs in it by itself and hosted, and has to hear the same. |
| Random evenings | `python3 tests/evenings.py 1 1000 600`: people in such a room who press, leave, crash and come back at any moment, and who have to end up in one run on one floor. `show N FROM TO` tells one of them. Everything in it goes through the engine, as with a real player. It, and what it was made from, found the last faults that left everybody standing for good. `slow` as the first word: the same with machines that are too slow for the game, and with lines that are gone for up to 45 seconds. `comings`, `restarts`, `troubles` or `server` after that: more of one kind of thing (dev134). Play some hundred of each with new numbers after a change to how a run begins, ends or goes on. |
| Is the HUD drawn? | `src/hudWatch.lua`, measurement only. |
| The way back into a run | `src/serverReturn.lua`, after `src/eventSync.lua` in the order. |
| Players who come in | `src/joins.lua` after it, `src/house.lua` (pet and save values). |
| What a player has reached, and whose of it counts in a room | `src/saveShare.lua`. `tests/save_pc.py` is a PC with mods, a disk and many starts of the game, `tests/party.py` an evening of several such players. |
| Input and world events | `src/inputSync.lua`, `src/eventSync.lua`, `tests/test_restart_inputs.py`, `tests/test_sim_server.py`, `tests/test_world_host_handoff.py`. |
| Hosted execution | `src/modHost.lua`, `src/determinism.lua`, `src/callbacks.lua`. |
| A hosted mod's own journal and menus | `journal` in `src/modHost.lua`, `module.menuHere` and `module.book` in `src/inputSync.lua`. |
| A hosted mod's files, and what the tick does | `src/packSetup.lua`, `src/setupUI.lua`. `tests/mods_pc.py` is a PC with mods and Playlunky's converter. |
| Replays and diagnostics | `src/rollback.lua`, `src/hostedState.lua`, `src/entityHooks.lua`, `src/snapshotProbe.lua`, `src/desyncLog.lua`. |

- Engine saves restore the game heap. Lua state, hosted timers, callback
  registrations, entity hooks and per-script entity `user_data` need replay
  participants. Engine `state.user_data` is copied. Coroutine stacks and
  native state outside the save remain limitations.
- Replay runs inside POST_UPDATE. Rebuild lists being traversed, as in
  `orderedRestore`. Preserve registration order, callback ownership and
  the stack-boundary handling of bare `clear_callback()`. Read engine
  globals through normal lookup. Playlunky can supply `state` and `prng`
  via `__index`.
- Hosted state restores tables in place. Respect weak references and the
  global stop set. For tests use `tests/test_rollback_timers.py` and
  `tests/entity_engine.py`. Load sandbox code as
  `load(src, "@Mods/Packs/fake.mod/main.lua", "t", env)` and keep mod
  tables in the sandbox. Lua chunks have a 200-local limit. Check syntax
  and local declaration order.

## Verification and publishing

Run from the repository root. Use an existing virtual environment or install
`pytest` and `lupa` with `python -m pip install pytest lupa`. This cloud
workspace may have `/workspace/.modded-venv/bin/activate`. The game uses Lua 5.4.
Here the default Lupa runtime uses 5.5. Run these sequentially.

```bash
python -m pytest tests -q -rs --tb=short
python -c 'import sys, pytest, lupa.lua54 as lua; sys.modules["lupa"] = lua; sys.exit(pytest.main(["tests", "-q", "-rs", "--tb=short"]))'
(cd server && python test_server.py && python test_fake_player.py)
```

Dev139 baseline on each Lua runtime is 10,480 passing tests and two skipped: the
optional HDmod integration, and IPv6 where the machine has none. (Side by side, one
more is skipped where the other run has its port.) The relay and fake player scripts passed 179 and
30 checks respectively. These tests simulate the engine. Spelunky 2 itself
runs on the owner's machines.

1. Fetch with `git fetch origin main claude/gallant-hamilton-ei0j58`.
   Check the remote URL, local status and both tips. Preserve unrelated work.
2. For a gameplay build, increment `meta.version` in `main.lua` and match
   the first version heading in `CHANGELOG.md`. Record evidence, changes,
   limits and rollback revision. Register new Lua modules in `MODULES`.
   For relay changes bump `SERVER_VERSION` and `EXPECTED_SERVER_VERSION`
   together. Update `TESTING.md`, `SERVER_MODE.md`, `PHASE2_3.md` and this
   handoff as relevant. Documentation alone needs no build bump.
3. If `vouched_code()` in `tests/test_rollback.py` changes its digest,
   increment `module.REVISION` in `src/rollback.lua` and append the new
   SHA-256 to `VOUCHED`. Never rewrite a published hash. Tell players their
   old verdicts no longer qualify. Dev139 is
   revision 26.
4. Run the full checks above and `git diff --check`. Review the diff.
   Commit with a short plain title, evidence first in the body, then what
   changed and why. Follow the recent commit trailers. Fetch both tips again
   and integrate any movement before pushing.
5. Push the tested commit to both branches and verify both remote hashes.

```bash
git push origin HEAD:refs/heads/claude/gallant-hamilton-ei0j58
git push origin HEAD:refs/heads/main
git ls-remote origin refs/heads/main refs/heads/claude/gallant-hamilton-ei0j58
```

For a new build, give the owner the version, deployment steps, what was
verified and one focused in-game check. A clean session needs no log upload.
