# Server mode — a simulation server

**dev139, relay 1.0.40.** The Python relay owns the room's accepted inputs
and the choice of world host. Since dev129 a room also works without a simulation server, and since
dev130 it needs one for nothing that is described here during a run: the relay says which player's
game is right, and the players' games put each other right ([The referee](#the-referee-refv)). Since dev131
the room carries on whoever leaves, and players come into a run at a door ([A room that carries on](#a-room-that-carries-on-dev131)). Since
dev132 the relay can stand open to everybody ([A relay for everybody](#a-relay-for-everybody-dev132)), and since dev133
the game talks to it by itself ([From the game to the relay](#from-the-game-to-the-relay-dev133)). How to run a relay is in
[HOSTING.md](HOSTING.md).
The simulation server is an unattended copy of
the game with the same mods, no player of its own and no speculative inputs.
It checks players, puts their spelunkers right during a level and
decides what carries through normal level exits.
Every client still runs the
full simulation.

## What the server decides

This is how it is while a simulation server is the run's world host. Where none is, slot 0, the relay, says the same things
in the same messages as far as the table under [The referee](#the-referee-refv) goes.

- At ordinary level exits the simulation game chooses the destination
  world, level and theme, the adventure seed before loading, and the
  transferred health, bombs, ropes and time of death of each active
  player, and of whoever leaves at that very door: the next floor is still
  built with them. Since dev139 the run's time as well (`tt`): see
  [The run's time](#the-runs-time-at-a-door-dev139). The engine still advances the seed and handles revivals.
  The existing money and post-load checks continue independently.
- Each game advertises `floorv=1`. The relay enables it in `run_start`
  only when a simulation game hosts or the relay decides (`refv=2`), the run has an ID and all participants
  support it. Each player sends `tready` for this run and transition screen.
  The simulation game sends `floor_go` once it and all players are ready,
  immediately before it loads. The relay verifies the current host, both
  IDs, the data and every active player's readiness. It ignores duplicate
  decisions, stale runs, departed slots and players waiting to join.
- When all participants also support `gearv=1`, the same decision carries
  each player's held item and mount with their metadata, poison timer,
  curse, elixir, Kapala blood and all 30 power-up positions. Empty positions
  clear stale equipment. Each game checks the type IDs against its own
  `ENT_TYPE` table. If a player's gear record is incomplete or unsupported,
  that player still gets the basic supplies. The game rebuilds its own
  entities from the inventory.
- The clients apply only differences as they leave that transition.
  A synchronized warp takes precedence. A non-level exit or unavailable
  destination uses a release without edits. A handoff ends server decisions
  for that run. The existing 20-second escape from a stuck transition
  still works, and a server whose game has died is replaced after 5 seconds
  (below). There are no extra gameplay frames to save or stream.
- During a level the simulation game decides each living spelunker's
  **bombs and ropes** (`supplyv=1`, dev115). Players put their counts (`b`) in
  the position check they already send every 120 frames. When a player's
  checksum matches and its counts do not, the server sends
  `sup` with the screen, frame, recipients and its own counts there. The relay
  checks the host, run ID and values. The player compares them with what it had
  **at that frame** and adds the difference to what it has now, so later throws
  and pickups survive. The next check repeats a lost answer. Older answers and
  duplicates are dropped. An answer is also dropped after a screen change or a
  handoff, and skips a spelunker that died or was replaced. Two players who
  agree with each other and had no differing drill outvote the server, and since
  dev118 it takes their count: its own is what the door gives everyone.
  See `module.judgeSupplies` and `module.settleSupplies` in `src/inputSync.lua`.
- **Health** goes the same way (`healthv=1`, dev118) as a third number, when it is all
  that differs. The server puts the player's health into its own position hash to
  tell (`module.levelHealth`). It takes a difference in the same direction at two checks
  in a row. In `sup`, health 0 means nothing is said about it. A correction neither
  kills nor revives, and the server no longer leaves a run over health alone.
  Tests: `tests/test_server_health.py`.
- **Where a spelunker is** (dev119), in ordinary play. `chk` and `fix` carry `w`: place,
  speed, state, what it is on, layer, and whether it can be moved, for each living
  spelunker, and in `fix` only for those off at two checks in a row. `ag` names
  the players to put them right. A player adds the distance at the judged frame to where the
  spelunker is now (`module.placeFrom`, `module.settlePlaces`), if the answer is less
  than one check old, both games moved it alike, and nothing solid is in the way. When
  every player agrees and the server does not, the server does the same with theirs
  (`module.takePlaces`). The relay passes both fields on as they are, so this needs no
  newer relay, only the same mod on every game. An empty `mo_noplace.on` in the server's
  pack folder switches it off for the room.
  Tests: `tests/test_server_places.py`.
- **A whole spelunker, on an exact frame** (`takev=1`, dev121). What no difference puts right:
  dead on one game only, a curse, poison, power-ups, a held item, another way of moving,
  another layer. `chk` carries a short form of it as `c`. The server names the wrong players in
  `take`. Such a player picks a frame just ahead and sends `want` with it. The server
  writes its spelunkers down on that frame and sends them in `have`. The player waits at that
  frame in the gate, makes its own the same and plays on (`module.takeHolds`,
  `module.settleTakes`). When the server is wrong it asks the lowest player that is not
  (`want`), who first answers with the frame and then with the spelunkers. The frame is always
  the player's to pick, because the server cannot be past a frame whose inputs no player has
  sent. Only where the relay decided the input of a late player (dev127) it can: then it says `late`, and
  the player picks another. `out` says that everyone is dead on a player's game, which does not wait for a check.
  Lost questions are asked again every 100 ms. A try that gets no answer costs 2.5 seconds at most. The verdict
  is `module.judgeTakes`: alive or dead goes by most games and alive where they are even, the
  rest by the server unless two players or more all agree. After three tries that did not
  hold, the older ways take over: a `fix`, Auto Resync Floor, or the server stepping out. The
  relay checks each message and passes it only to those it concerns (`takes_between`).
  Since dev122 `have` also carries the bags with bombs and ropes that the dead leave (`b`), and
  the wrong game makes its own the same (`take.bags`, `take.putBags`). After a life was changed
  it looks once more (`take.lookAfter`), because the engine may make such a bag later. The
  games offer this as `takev=2`, so a dev121 game or relay 1.0.26 keeps the room out of it all. An
  empty `mo_notake.on` in any one pack folder keeps the whole room out.
  Tests: `tests/test_server_takes.py`.
- **The dice** (`dicev=1`, dev120) are nobody's decision: every game works them out alike.
  At each simulated frame of a level the gate sets the engine's ten random streams from
  the run ID, the run's seed, the screen and the frame (`module.rollDice`), before anything in that
  frame rolls. It needs every game in the run to offer it, and no simulation server. An
  empty `mo_nodice.on` in any one pack folder keeps the whole room out.
  Tests: `tests/test_shared_dice.py`.
- **Everything else in the world** (dev120) is compared. Each game counts
  and hashes one kind every 20 frames (`module.sampleWorld`) and sends the five results in `chk`
  as `g`. For a kind that differs the server sends that player `ask`, with 32 sums over its
  own, and gets back `ans`, with the player's entities in the sums that differ (28 in one
  message, five messages at most). It never goes by uid. The relay passes both on to the one game
  they are for. A kind that takes 4 ms three times is looked at every fourth time only, on the
  same frames everywhere. One that takes 14 ms three times then is not looked at any more.
  Tests: `tests/test_server_world.py`.
- **...and put right** (`worldv=1`, dev123), where every game in the run and the relay can. The
  games offer it as `worldv=2` since dev124, whose orders say more. The server asks for a kind while there may be something to do (`module.asksOn`), waits for every
  player whose hash differs (`module.onRound`), and compares the round with the one before
  (`look.decide`, `look.plan`). Only what is exactly the same difference in both is acted on.
  For what moves, the same distance in both will do, or being well apart in both. Two or
  more players who have it the same way outvote the server. Where each has it another way the
  server is right. While somebody has not looked this time but will soon, and none of the others has
  what the server has, nothing is decided (`look.open`, dev130). Orders go out as `mend`: put, remove, add, kill, break, build, or walk like
  the other's. The wrong game finds what is meant in its own sample of that frame, looks whether
  that is still so (`look.act`), does it in the gate (`module.settleMends`) with the frame's
  random streams kept, and writes it down for a replay. A server that is wrong asks the lowest
  player with `lend` for what only that player can describe, and gets a `mend` back. What it has
  to remove waits for that answer. What may be touched is a list of engine types (`look.may`). An
  empty `mo_noworld.on` in any one pack folder keeps the whole room out. The relay checks the
  shape and passes each message only to the one it is for (`mends_to`).
  Tests: `tests/test_server_mends.py`.
- **How it looks** (dev124). An order to make a thing or a block says which texture and which
  picture of it, and for a block the edges it and the four next to it show (`look.edges`) and the
  poles that hang on it (`look.pole`, `look.hang`).
  Textures of mods are numbered otherwise on each game, so what goes over the wire is made of the
  end of the file's path and its measures (`src/skins.lua`). One that comes out in its type's usual
  look is dressed (`look.dress`). One that a hosted hook made another sort of is taken away and
  tried again twice, then dressed. Tests: `tests/test_skins.py`.
- **Gold** (`goldv=1`, dev124). `m` in `chk` has five numbers: what each of the four has, this
  floor's and the floors' before, and what the shops took and gave. The server judges them like
  health (`module.judgeGold`): two checks in a row, its own word unless two or more players all
  agree otherwise. `gold` goes to the one game that is wrong, with only what is wrong there, and
  the difference at the judged frame is applied in the gate (`module.settleGold`). A server that is
  outvoted does the same to itself. Tests: `tests/test_server_gold.py`.
- The lobby host can start a run. While the simulation server hosts the
  world, only that server can publish floor seeds, floor warps, money,
  deferred joins and returning players' hosted state. The relay checks the
  sender against the current world host. On handoff those duties move to
  the promoted player. Only the simulation server can issue corrections
  and progress beacons. Players still report checksums and request recovery.
- Only the relay can announce starts, run endings, pending joins,
  departures and server handoffs, and only it speaks as slot 0. Rejected reliable messages consume their
  sender's sequence so later valid messages can still pass.
- For each player, screen and frame, the first accepted input is final.
  The same value goes into live packets, departure tails and repairs.
  A late resend cannot shorten the tail. Either a player or the server
  can request missing frames after 200 ms and retry every 300 ms. The
  relay returns only contiguous recorded inputs. It never invents a press.
- Games advertise `inputv=1`. When every participant and the observer
  support it, the reliable run_start sequence becomes the input `epoch`.
  Inputs, repairs, world packets and host decisions belong to that run.
  Even a restart with identical seeds gets a fresh epoch. The relay still
  supports legacy rooms. Dev112 requires a run ID matching the start event
  number. The bundled test player supports this too.

## Input delay

The two slowest participating players determine the estimated one-way
path through the relay, using half the sum of their round trips. The
observer and players waiting to join contribute no input. All games
receive the same buffer once at run start. Who comes in later plays with it, too.

With at least two players, each needs three distinct usable measurements
in the last 2.5 seconds with at most one frame of variation. The stable
policy uses each player's highest recent RTT, rounds the estimated path up
to frames, adds one frame and keeps a three-frame minimum. Otherwise the
standard policy uses latest RTTs, three extra frames and a four-frame
minimum. Both cap at 20. The relay log identifies the policy. Delay stays
fixed until the next run_start, even if the link changes mid-floor.

## A late player (dev127, `coverv=1`)

A frame is played once everybody's input for it is there. So one player whose packets stopped used to stop
everyone. Now the relay decides that player's frames in a level. It takes every game in the run, and no
simulation server.

**One rule keeps the worlds together:** the first input the relay accepts for a slot, screen and frame is the
only one, and that goes for one it made up itself. Every game plays it, the late player's own too.

**When it decides.** Every input packet says in `l` where its game is: its number, the frame it is on, up to
which frame it knows what its own input is, whether it plays only those frames (*careful*), its shortest and
longest round trip of the last second, and whom it waits for. The relay decides frames for a player when

- nothing came from them for `LATE_S` (0.15 s) while the one who needs the frame was heard all along, and they
  did not say that they are loading, or
- their game is careful already, or
- they have moved on to a later screen, and what is missing was lost for good.

It repeats their last input for `LATE_REPEAT` (30) frames, then nothing is pressed. It decides no further
than the others need by the time it reaches them, and at most `LATE_MAX` (600) frames past where the late
game was last. The packets carry `by=1` and go to all.

**The late game** (`module.cover` in `src/inputSync.lua`) gets an answer `own` to each of its packets: what
its own input is, up to which frame it is settled, which frame the others will need next, and which they are on.

- As long as the answers come it plays its own frames ahead of them, as ever. If one is 60 ms later than
  usual, it holds a frame that is not confirmed. After 110 ms it is careful.
- A careful game records what is pressed for the frame that the others will need when it gets
  there, or a little later if it keeps coming too late (`module.coverLead`). The frames before that are filled up.
- It catches up at the end of a frame (`module.catchUp`): up to 6 more frames or 20 ms per picture, by the
  engine's `update_state` (`Rollback.forward`). Every one has its timers and callbacks once, as an ordinary frame
  has. Nothing is loaded and nothing is played again. In ordinary play this never runs.
- With `ok` from the relay it plays ahead again: no frame was decided for a second, it is within two
  frames of the others, and nobody has left the floor.

**A line that has become slower than the shared delay** makes the others wait for a frame here and a frame there, and everybody
plays slower. So the game with the longest way of all is told to be careful before a packet has been late (`go`), once the others have waited for it
for `LATE_WAITED_S` (0.2 s) in `LATE_WINDOW_S`. What they waited is the time that has passed less the frames that they have played in it. Until relay
1.0.38 it was the time between two packets. But a game that stands goes on sending, so that came to nothing: with a line that became
slower bit by bit everybody played 48 to 53 frames a second for good, or the one with the good line was told to be careful (dev136).

**A line that shakes** has some packets that come in time and some that do not. Its shortest round trip fits in the delay, so the rule above does not see it. It is told as well once somebody has waited for six of its frames in a second
(`LATE_SHAKES_FRAMES`), in six of the last ten seconds, if its longest round trip in them does not fit. That is for the line that shakes the most, which need not be the longest one. It goes back after ten seconds without such a trip. If it was still careful at the end of a
level, one such trip in the first ten seconds of the next one is enough. If its game does not catch up while it is careful, it goes back at once and is left alone on that level: then the others wait for that machine whatever its line does. **Being careful has its
price for that player**: what they press is there after 0.2 to 0.3 seconds on such a line, and not after 0.1 to 0.2. So nothing is done about a line that costs everybody three to five frames a second.

**One that does not get nearer** (not by a quarter in `LATE_STUCK_S`, 3 s) has no speed to spare. The relay
stops deciding for it, so the others wait for it once, until it is with them. A careful game is behind by the length of its line and
never gets nearer than that. That counts as with them. (Until relay 1.0.38 everybody waited 0.2 seconds for it, every four seconds, where that is longer than the shared delay.)

**What it cannot rule out.** When a connection has just become much slower, the late game may have played a few
frames that the relay then decided otherwise. Its log line says how many. The checks see what came
of it, and the server puts it right.

Not covered: the camp, transitions, a game with `mo_rollback.on`, and a room in which any one game
has `mo_nocover.on` or is older. The log lines begin with `LATE:`, in the relay's log
`slot 2 is late at 5:611, the others play on`. `mo_late.on` makes a bad connection on purpose at frame
600 of every level and every 900 frames after that: nothing gets through for 1 s, nothing goes out for 0.5 s,
the game's network stands still for 0.5 s, nothing gets through for 3 s, and so on.
Tests: `tests/test_late_inputs.py` (relay), `tests/test_late_player.py` (whole games in a room),
`tests/test_catch_up.py` (several frames in one, with a hosted mod).

A game that heard nothing for more than a second says so in its packets (`h`), and is not called stuck
before it was heard for some seconds again. That goes for transitions too.

## The referee (`refv`)

A public server cannot run Spelunky 2 for every room. So the relay judges from what the players' games
report. `server/referee.py` has the rules and nothing else: no
sockets, no clock, no files. `server/server.py` hands it what comes in and does what it answers.

`--referee` when starting the relay says how much of its word counts, and `refv` in `run_start` tells the games. It is
never more than every game in the run knows:

| `--referee` | `refv` | |
| --- | --- | --- |
| `off` | none | The relay does not look. |
| `log` | 1 | It writes down what it would say (dev128). |
| `decide` | 2 | Where no simulation server's game is the world host, the games go by it in what they can put right alone (dev129). |
| `repair` (default) | 3 | ...and players' games put each other right in the rest (dev130). |

**What it compares**

- **Every check** (`chk`, every 120 frames), once every player still in the run has reported that frame. The first
  word of each counts, and a judged frame is never judged again. A frame about which one report was lost is not judged.
  A game that takes long to look at monsters, items or blocks looks at that kind every fourth time only. If the others split evenly
  about it, that is not decided until this one has looked, or has not for 8 checks (`Check.open`). The line says so: `items not alike on slot
  1+2, and slot 3 has not looked at them`. A game that takes another's spelunkers at that moment is not heard, because it speaks of
  before. What the others split evenly about waits for the next check as well (`... and slot 3 is being put right`), but not a life.
- **Every door.** A player's `tready` has the game's own view as `v`: where it leads, the seed, the run's time (`tt`), what everybody
  carries, and with `o` the floor it comes from. Where it leads to no level, `n` is the screen. The game takes it on the first frame on which
  it wants to leave, the same one on every game, before the hold overwrites where it leads. The relay
  takes `v` out before it passes the event on.
- **Every new floor**, by its fingerprint (`worldchk`).
- **The server's game** sends its own `chk` too, for the relay alone. It has no vote.

**Which game is right**

1. The largest group of games that say the same.
2. Where the largest groups are even, as with two players: alive beats dead. Then a game loses that had a
   dropout or a repair within the last 20 seconds. Then the room host's game wins: who has been in the room longest,
   or the lowest slot if they are not in the run.
3. A game marked as suspect (a rollback drill came back different) has no say if there is another.
4. Who is alive comes first, for all four. A game that is wrong about it is another world by then: the bag of somebody who
   died lies there alone. So it has no say about that one's gold, and it loses every other even split for 20 seconds.
   A game that has just taken another's spelunkers, one of them dead, says that death with the same words. It counts once.
5. Whoever comes into a run that is under way has it from somebody else's game, and what did not come along they all lack
   alike. For the first 20 seconds after their game is there they have no say beside those who were there, however many they are, the room host too.
   And where only their floor is another one, it is not loaded again for them: they are out of the run, and come in at the next door.
   Only a life counts from them as well: somebody who is alive on half of all games lives. Nobody loads a floor again
   for them either: whose floor is another one on the screen they come in on, or on the next, is out of the run again.

**The lines in `server/relay_log.txt`**

```
room ABCD referee: at 3:240 the games differ: p1 bombs/ropes 4/4 on slot 1, 3/4 on slot 2: 4/4 (even: the room host's)
room ABCD referee: at 3:240 the server's game had p1 bombs/ropes as the referee
room ABCD referee: 1-2: 19 of 20 checks alike | differed: 1 bombs/ropes (1 even splits) | 1 of 1 floors alike |
  1 of 1 doors alike | the server's game had 19 of 20 checks, 1 of 1 floors, 1 of 1 doors like the players, and
  where they differed it was on the referee's side 1 of 1 times (even splits: 1 of 1). It sent 1 sup
room ABCD referee: the whole run: ...
```

`3:240` is screen and frame, as in the games' logs. After the colon stands what the room goes by, in brackets
why. `otherwise` in place of `as the referee` means that the rule would have picked the other side than the
server's game. What that game puts right does not count as a repair in rule 2: the lines are to show what the relay
would say without it. What the relay itself puts right does count. The line then ends with whom it told what,
`| told slot 2 the counts`, and the summaries say `orders given: 2 for counts, 1 for gold`. A floor is called by its name
where a door has named it, and else by the number of its screen. There are at most 40 lines about
differences for each floor, and what comes after them is only counted.

With `--referee log` the players of a run without a server's game send no places and conditions, and no view at a door. There the
relay compares only the hash, health, bombs, ropes and gold where they are sent, and the floors. If only the hash differs, the line
says so: `Who is alive and where is not in these reports`.

**What the games do about it alone (`refv=2`, dev129).** `module.judgeSlot()` in `src/inputSync.lua` says by whom a game goes: the
simulation server's slot while that one is the world host, or 0, the relay. The relay's word comes as slot 0, only from
the relay, only to the game that is wrong, with the run's ID, and once. If it is lost, the next check is off as well.

- **During a level**, after a check. `sup` and `gold` are the messages of the simulation server's game. `put` is new and says where
  a spelunker was at the judged frame. The game compares each with what it had itself at that frame and puts the
  difference on what it has now. Bombs and ropes go at once. Health, gold and a place only when they were off the same way at two checks in a
  row, because a timer can reach one game just before a check and another just after it. A place is not sent
  to a game whose floor is another one.
- **At a door** the relay answers as soon as every player in the run is ready (`floor_go` from slot 0): the floor, its seed, the run's time, and of
  what everybody carries only what the views do not have alike. A game corrects only what it had said otherwise itself
  (`tbar.settle`), counts by the difference, and of the gear only the fields that were wrong, so what the transition did since
  stays. A correction leaves nobody dead who was right to live. `skip` alone lets them go
  as they are. A game alone in its run waits for nobody. If the referee has failed, the door opens with `skip`.
- **A floor that came out differently** cannot be put right piece by piece. The relay asks a game that has the right one, the room host's if
  it is one of them, to send everybody there again (`resync_req` with `regen`, then that game's `floor_warp`, which counts
  this once although it may not be the world host's). If it has not come after 4 seconds, or that player is gone, the next one who has
  that floor is asked (`Referee.ask_another`). Everybody is sent to one floor only: a second warp of the same or a lower number
  is not passed on (`newer_warp`). Once for each floor. After two that were different again
  (`RELOADS_IN_VAIN`) not any more in that run: then a mod keeps something for itself that no floor brings along.
  On a floor that is loaded again everybody holds, rides and wears what they came to it with. Health, bombs, ropes, poison and gold are
  as they were at that moment. If somebody has left and their bag lies on the old floor, it lies on the new one, on every game. If somebody else has taken it already, they have what was in it.
  That goes by the game whose floor it is (`dk` in its `floor_warp`, dev134): each game has played a little more or less of the old floor, so one had dropped the bag there and another had not.
- **A simulation server** that steps out or leaves hands over to the relay at once (`takes_over`): a door at which everybody waits opens,
  and a floor it had not put right yet is judged once more. When it is back, it decides again. While it is
  on trial it goes through doors by the relay's word like the players.

**Two games that part at an exit.** The last inputs of a player before a door can get lost with a bad line. The others are through, and
that one stands on the old floor. The relay decides the missing inputs of those who are off that screen already, as for a late
player ([A late player](#a-late-player-dev127-coverv1)). A game that has not moved for 1.5 seconds (`COVER.STANDS_MS`) no longer says `h`,
so the others may ask for the floor again if that was not enough. If somebody goes before that, what they had left open on a screen before their last one, or in
a gap, is settled when a game asks for it (`stands_still`, dev133): they stand still there, the same on every game. The relay writes `slot 2 is out of the run, and what they pressed from 1:86 on never came`.
How much of that a game may have made up in a second is limited (`Client.still_frames`), and it is enough for three who are gone.

In play the log lines are `SUPPLIES from the relay`, `GOLD from the relay`, `PLACED by the relay` and, at every door,
`floor_go epoch=3 screen=2 1-2 theme=1 from the relay, changes=0`. With another number than 0 the line says what was
changed on that game. The relay writes `floor_go ... decided here`.

**What one player's game gets from another's (`refv=3`, dev130).** The relay has no world to describe anything from. So it
says who is wrong and who is right, and the two settle it with the messages that the simulation server's game uses for the same
thing. Between players they carry `to`. The relay looks at the shape of each, passes it to that one game only,
and only if it follows from what it said itself (`between_players`, `Referee.between`).

- **Spelunkers** (`Referee.repair`). `take` names the game that is wrong and, as `from`, the one that has them right. That game picks a
  frame just ahead, asks (`want`), stands still there until it has them (`have`), and makes its own the same. When:
  - *a life*, dead on one game only: at once;
  - *curse, poison, the held thing, power-ups*: at two checks in a row;
  - *a place* that no distance leads to (another layer, on something, moved differently): at two in a row, and at three where one was
    tried. That goes for what only the hash has, such as the mount, as well.
- **Whose are right.** A game with nothing wrong at that check, rather one that was in the run before than somebody who has just come
  in (rule 5), then the room host's, then the lowest slot. If every other game has something wrong itself, `who` names the
  spelunkers to take, and the rest stays. They bring their bombs, health and all else along, so a game that has any of that wrong
  is asked for a life only (and for the rest later, from another). A game never gives while it takes, or two would wait for each other.
- **Everybody dead on one game** cannot wait for a check, because the engine ends the run there within three seconds.
  Such a game says so (`out`). When the others are half a second past that frame and have not said it, it is told to
  take theirs (`Referee.wiped`), all four, so rather from a game that had nothing wrong at the last check. If most games say it,
  it is the others that are wrong. Said by all, it is the end of the run. If that game's connection or the right one's fails for
  longer than those three seconds just then, the run ends there alone.
- **Monsters, items, blocks** (`Referee.things`). For each kind that differs the relay names one game that goes for the room (`apart`: `of`, who has it
  otherwise, and `as`, who has it like that game). That game then does what the simulation server's does: it asks (`ask`, `ans`),
  compares two rounds in a row, and tells the other what to do (`mend`). If all the others have the same thing otherwise
  than it has, it puts itself right, with `lend` for what it cannot describe. Whoever has just come into the run (`x`) does not go for
  the room, and is not among those others: they are two at least without that one.
- **Nobody waits for one who is not there.** A game whose packets have stopped is named by nobody, and whoever stands still for it
  plays on after 0.2 seconds (`TAKE_DEAF_MS`). A question that may not be asked is answered at once, for the one it was for.
- **What does not stay right** is taken three times for the same reason, then left until the next floor. With **AUTO RESYNC FLOOR** on
  every game the floor is started again instead, once.
- `mo_notake.on` or `mo_noworld.on` on any one game turns the one or the other off for the room, as with a simulation server.

The log lines are `TAKEN from slot 1`, `MENDED ..., the items as slot 1 has them`, on the game that goes for the room `WORLD` and `MEND`, and in
the relay's log `told slot 2 to take slot 1's spelunkers`, `slot 2 takes the spelunkers of slot 1`, `slot 1 has 2 of the items put right on slot 2`.

Whatever goes wrong in the referee is written to the log (`the referee failed at`), and the run goes on. Another one takes its
place, which knows only who is in the run. After three in one run there is none for the rest of it
(`REFEREES_PER_RUN`). Tests: `tests/test_referee.py` and `tests/test_referee_orders.py` (the rules),
`tests/test_referee_relay.py` and `tests/test_relay_decides.py` (the relay), `tests/test_referee_rooms.py` (whole games, and that every game
is sent the same with it and without where a simulation server plays), `tests/test_players_alone.py` and
`tests/test_floor_again.py` (whole games without one), `tests/test_whose_word.py` (whose word a game takes). For what goes between
players: `tests/test_referee_repairs.py`, `tests/test_relay_repairs.py` and `tests/test_players_repair.py`.

## A room that carries on (dev131)

**Whoever leaves, the others play on**: the room's host and the run's world host too, with a simulation server in the room and
without. A room closes when nobody is left in it. Until relay 1.0.35 a private one closed with its host. Everybody gets the last inputs of the one who
left (`player_left`), and on every game their spelunker stands still from the frame after those. The first frames of the next screen need nobody's input, so a game
may play those before it has heard. There the spelunker is gone from the frame after them, everywhere (`pastCutoff`). Dev134 has the same for whoever leaves as everybody is told to load a floor
again and has not been on it yet. A slow machine heard of it before its first frame there, and the others after it. So one game counted a player less as it built what comes next. Until that
frame the spelunker is not hidden either (`hideGoneOnNewLevel`), or it stands higher there than where it falls to on the others, and so does what it leaves behind.

- **Who a game is.** It keeps an id in `mo_player_id.txt`, as the server's game does in `mo_server_id.txt`, with a mark of the computer. A pack
  folder that was passed on to somebody else gets a new one, and so does a second game out of the same folder. For two minutes
  after a game went silent (`PLACE_KEPT_S`) that player's place is kept: the slot, the spelunker, and being the room's host. They get it back
  with the room's code, and in a public room with matchmaking, too. Whoever has the file is that player to the relay, so it is not for passing on.
- **Which connection of it.** Each has a number of its own (`h`, `<launch>-<number>`). A game says it with everything but its inputs and what it sends of the
  world, and the relay with its answers (`joined`, `error`, `event_ack`, `gone`). Events and lobbies carry the room's code (`room`). What is from
  another connection or room is left alone: it was still on its way as they left.
- **A line that was gone.** The relay fills in for a player it does not hear, and puts them out of the run after 8 seconds. Once it hears them
  again it says so (`gone`), and their game asks for its place in the room by itself, for up to a minute. After a restart of
  the relay there is no such room any more, and everybody is told so.
- **If no player of a room is heard at all**, the relay's own line is gone, or one that they share. Then nobody is put out for 95 seconds
  (`EVERYBODY_SILENT_S`): a game gives up after 30, and looks for its room for another 60. If it took less than 30, they play on where they were. From
  the first one who is heard again the others have their 8 seconds. Matchmaking sends nobody into such a room.
- **A floor that takes long to load.** A game says so (`loading`), the last time right before the engine stops running any Lua (`b`). It has 60
  seconds then (`LOADING_GRACE_S`). A machine that is slow and a game that has closed look alike from here, so while another player stands
  still for it, it has as long as is likely for that machine (`patience`): three times its longest load in this room (`LOADING_LONGER`), 20 seconds at least
  (`LOADING_ALONE_S`), counted from 2 seconds after it fell silent. For its first load it is the 60 all the same. An input from behind that point ends this. One
  that was sent before it and arrives after it does not (`LOADING_OVERTAKEN`). Whoever has died there and waits to hear if the run is over stands still for it as well. Whoever has
  ended their adventure does not: a game that has closed and is alone in the run then has its 60 seconds, and the next run begins after that.
- **The camp, or any other screen that is no floor of the run** (dev133, `loadv` in its hello). A game says of that too that it loads it, with the screen (`o`), if the relay is 1.0.37 or newer. Each notice has the
  clock of that game (`at`), and so do its pings and `endrun`. Whatever comes with a later clock is from after the load, and ends this (`is_back`). It says so of the camp in a run as well: they leave the run for
  it, or a run has begun in the moment in which they went there from the death screen. For the camp it has three times the longest that the
  camp has ever taken it, 20 seconds at least, and 30 if nothing is known yet (`LOADING_OUTSIDE_S`). Whoever needs longer is out of the room for a moment, and back by themselves. Until dev132 no game said that,
  so 15 seconds was the limit there (`CLIENT_TIMEOUT_S`), and 8 in a run that had begun meanwhile. The silence of a game from before dev133 counts from the start of the run for that.
- **A run begins without whoever is gone** (`gone_quiet`): their game has not been heard for more than 8 seconds and has not said that it loads something. Or it did not come into the last run in time, and has not
  been heard since. The time in which nobody was heard is no reason for that (`unheard`): it was the relay's own line, or the only other one's machine was loading something. So 3 of the 8 seconds have to be from while
  somebody else was heard. Until 1.0.36 they were in that run, and everybody stood on its first floor for 20 seconds to a minute.
- **They stay in the room and come in at a door.** Their game hears of the start as soon as it hears anything (`run_start` without its slot), and keeps its number (`Network.otherRun`), because a restart that it asks
  for later is for the run after that one. In the camp it says again that it is ready, for the lobby that follows every start says that it is not. On the death screen it goes to the camp by itself. It says that a run is
  on, two seconds later, once (`pollRunWithoutUs`). So does every game that has no part in the run and never had: one that is back in the room, or new in it. Not if it is on its way into that run by then.
- **Whom the relay has given up on at a door** is out of the run, and has its 60 seconds for that load all the same. Put out of the room sooner it was back with a new connection, had its tries anew, and the others
  stood at a door for it each time. Only for whoever has the room it is as long as for any other load outside a run: the others wait for their word.
- **A game that is heard and hears nothing** (`hears_nothing`): it has acknowledged nothing for 15 seconds of what was said to it, and another player's game has. It is out of the room as if it had
  gone silent. It hears so as soon as something gets through (`gone`), and is back by itself. If nobody hears anything it is the relay's own line, and nobody has to go. A game from before dev133 has its
  time as before.
- **The end of a run.** A game on which everybody has died asks if that is so for all (`endrun` with the screen and the frame, `ended`): `over`,
  `on` (another player's game is half a second past that frame, with somebody alive), or `wait`, and then it asks again. A restart
  pressed there waits for the answer. Until 1.0.35 it was one datagram, and whoever had not heard of a new lobby within three
  seconds left the room. A restart pressed just before, or while the death screen comes, is a vote and holds nothing up. If the vote
  passes, the next run begins from the death screen. If not, somebody presses it there.
- **Who may restart** a run that is on: any player in it. Their games have counted the votes. Whoever is out of it is told so when they
  press Instant Restart (the relay answers `not_host`), and their game goes to the camp if it was on the death screen, to come in at the
  next door. In a public room that takes a door of the camp, but not for whoever comes from the death screen (dev133).
- **A run always has somebody in it** (dev134). Whoever asks for one plays in it, although they came while the last one was on and have not been through a door of the camp since
  (`late_pending`). If a start has to wait for the simulation server and nobody is left who would play, the relay drops it (`dropped a run start, nobody is there who would play it`).
- **The next room begins anew** (dev134, `EventSync.newRoom`). Whatever a game had said or done in the camp of the room before (the character select, being ready, the door it was ready at) counts only there. The
  end of a run forgets that as well, but a room can be over without one: they have left it from the camp, the relay was started again, or their line was gone for too long. So it is with a restart that has no answer
  yet, and with the question whether the run is over that they have died in. Without a room both are given up, but a relay on the same PC answers before the next frame, and the game never sees itself without one.
- **Whom each player plays as** is said with `ready`, and in the lobby the relay says whom it has for each of them (`char`, dev134). If that is somebody else, or they are not ready there and should be, the game says it again
  once a second (`pollReadyHeal`). It is one datagram, and in a public room no other one says it before they go through a door.
- **The relay on a player's own machine** (Server IP `127.0.0.1`) goes on when that player leaves and somebody else is in the room. It ends by
  itself with its last room. One started with `--dedicated` never does.

**Coming into a run that is on (`joinv=1`).** Somebody new, somebody whose game crashed, and whoever has left the run wait in the camp, and
come in at the next door the others go through. `src/joins.lua` has the games' half, `let_in`, `take_run_part` and `joins_upkeep`
in `server/server.py` the relay's.

1. **At the door**, before it says where that leads, the relay tells every game who comes (`coming`: the screen `s`, the slots in the order of
   their spelunkers `o`, and for each new one name, character, tries left and whether that slot's spelunker was theirs in this run `j`). Every
   game puts the same spelunkers into the next floor and goes on. One that is sent past that door lets them in at its next load. With a
   simulation server the server's game opens the door. It asks for `coming` first (`wj`) if somebody waits. A player who is alone in the
   run asks nobody at a door, but for this (`w`).
2. **With what.** Empty hands, no curse, no bombs and ropes. Whoever was in this run before has their health and their gold back. Somebody new has
   4 health and no gold, in the slot of somebody who left, too (`run_people`).
3. **Nobody waits for them.** The relay decides their input from the first frame, as for any late player, for up to 50 seconds
   (`JOIN_MAX_FRAMES`). If the others are through that floor before, they wait 5 seconds at most (`JOIN_DOOR_S`). Nor do the checks wait for
   what their game says, in the relay (`Referee.coming`) and on the simulation server's game (`Joins.unheard`), until it has said something.
4. **The run** goes from the world host's own load of that floor to them alone (`runpart`, in parts of 1,000 characters): what a server that comes back
   gets as well ([Coming back into a run](#coming-back-into-a-run-dev125)). Their game loads the floor, plays what the others
   have played by then, and is one of them.
5. **When it does not work out**: the run has not come after 10 seconds, the one whose run it was to be is gone, their game is not there in time,
   their floor or a mod's run is not that of the others, or everybody loads that floor again. Then they are out of the run (`player_left` with
   `why`), everybody can read the reason, and they are let in once more at the next door (`JOIN_TRIES`). After that they are in the next run.
   A floor that everybody loads again is not counted, nor is it if the one who was to hand over the run has left. A coming that has worked out is none of
   those tries: whoever was there and leaves the run by themselves has both of them again (dev134). If everybody is dead on their game alone, only after 20 seconds
   (`JOIN_STAYS_S`) or a door.
6. **What they have no say in**, and for how long: rule 5 under [The referee](#the-referee-refv).

It takes `inputv`, `floorv`, `coverv` and `joinv` on every game, and somebody who decides the doors: with `--referee off` or `log` and without a
simulation server whoever is out of a run waits for the next. An empty `mo_nojoin.on` in any one pack folder turns it off for the room.

**What a floor is built from besides the seed (`house`).** The pet of a level is the one from the options of each player's own game, and some mods go by
how far a player's save has got (`savegame.shortcuts`, `savegame.characters`). So every game in a run builds with the room host's, or if that one
is not in the run, those of the lowest slot. Each game says its own three numbers when it is ready, at the start and at every door
(`tready`). The relay puts the ones that count into `run_start` and `floor_go`, or passes them to the simulation server's game, which does.
Whoever comes into the run gets them with it. `src/house.lua` puts them into the game's own save only for the length of a load, and
gives the player's own back when the run is over. The log line is `HOUSE: floors are built with pet, shortcuts and characters 2 7 99 (our own: 1 4 19)`.

**Whose progress everybody plays on** (`src/saveShare.lua`, dev133). A mod builds its floors from what it has kept of a player's progress, and from the values of `savegame`
that it goes by. So both are one player's on every game in a room, the room host's. The others have them in memory only and never in a file. The values are in force
only from the camp to a transition, because the game writes its save as the death screen begins. All of it goes out in one (`savedata`, base64, part `i` of `n`), as
one of two things:

- **What the next run is played on.** The room's host says it right before every run. Whichever game is about to ask the relay for one, at the camp's door or with an Instant Restart,
  asks the host first (`saveask` with `s`), and waits until all of it has come back from the relay (`SaveShare.mayStart`), because then it is ahead of the start on every game. Only what was
  said for a start is the answer (it has the `s` as well), because one that was on its way already may be older than what the host is on. If the host is not heard just then, it
  waits until they are, or until they are out of the room and the next one has it. A game takes it as that run begins, with the camp in between or without it. While no run is on it is also said to
  whoever is new, when it has changed and when somebody asks for it (`saveask`), and taken at once. If the host has nothing that they could share, they say that instead
  (`saveown`), and everybody plays on their own.
- **What the run that is on is played on** (`r` is 1). Its world host says it to whoever is out of it: when somebody is new, when it has changed, and in that case right before the run
  itself (`runpart`) goes to somebody who comes in at a door.

Nobody who is in a run takes anything. The relay passes these on from the two only, and nothing that was said before the run that is on: each one says the last run that its sender had
heard of (`e`). So what has come through whole last is the same for every game, and that is what the next run is played on. The relay says in `run_start` whether everybody in that run has all
of it (`word`). If not, it counts for nobody. Then the run is played on what the last one was, and whoever was not in that one goes back to it too. That can be only if a game has waited
for 35 seconds in which nothing came (`START_MS`), and whoever has the room was in it all that time. One way to that is known: their machine needs more than 12 seconds for the camp, and their game is closed
as it loads that. The relay waits for it for longer than 35 seconds then.

In a lobby `n` is the how manieth to come in each one was, so that the same slot or the same player with another connection is somebody new, and `awaits` whether somebody who had the room
before may be back in a moment. The host's word says that number too (`w`), because a lobby message can be lost. It also says up to whom the host had heard of the others as it began (`u`). Whoever
asks for a run waits for one that covers everybody there. If one has come that does not, it asks again, once for each and once a second at most (`askFor`): in a run the host says nothing by themselves, not
even when they hear of somebody new. `start` and `restart` say which lobby message that game has heard last (`ln`). If somebody has come or left since, the relay begins
nothing. It sends the game the lobby, and is asked again after 1 to 1.5 seconds (`knows_who_is_there`). So it is if somebody comes while a start waits for the server's game
(`release_held_start`). In a run the question says which run it is (`saveask` with `e`), so that somebody in the camp who asks at the same time does not cut the answer short.

- **The host's game crashes.** Everybody else stays on that player's progress for the two minutes in which their place is kept, the next host too. (Somebody who is left alone and in no run
  is on their own at once.) What the next host says for a run then is not their own progress, so they go by it themselves as that run begins, whatever they are on by then. Once they are back, whenever that is, they have the room again and say theirs. Into a run that is on they come with their own, and on their last try with what
  the others are on.
- **The first time in the camp** (dev137). The game keeps how far that is in `savegame.tutorial_state`, up to 4, and the last two steps are the camp's main exit being unlocked and somebody going
  through it. In a room nobody does, so a run that begins through that door ends it (`prologueEnds`): in what has been said for the run, on every game that hears of the start, and in the own save of
  everybody who is in that run. That is the one thing that somebody takes home from a run on the host's progress, because they have seen it themselves. `start` in `run_start` tells the door, and
  there is none for the main exit. The relay keeps it for restarts and for whoever comes in later. Any other door changes nothing, because nobody can say what a mod has behind it.
  For whoever comes in at a door it may still not work out: their floor comes out different, their game is closed in that load, or the others begin another run without them. So theirs is over only once they are really in the
  run (`areIn`), and is as it was until then: after another door, or after 20 seconds on that floor, which is what the relay goes by as well (`JOIN_STAYS_S`). If what they play on there is their own (nobody has
  anything to share, or the room is theirs and they are back in it), it is over at once, because they would build another floor than the others else.
  The log line is `save share: the run began through the camp's main exit, so the game's prologue is over (it was at 2 of 4 in what the run is played on, and at 1 in our own save)`, and
  `camp doors hooked: ... | prologue at 4 of 4` has it for each camp in a room.
- **The host leaves.** From the next run on the progress of the one who has the room then counts, also if it begins with an Instant Restart, and also for somebody
  who is alone there.
- **Two games on two different ones** can be only until the next run, because everybody takes the host's anew then: something was reached or bought on one game alone, or a message was lost.
  And who comes in at a door may have an older one of more than 60 kB (`LARGE`).
- **The host reaches something while their word is on its way.** Everybody plays on until the start is there. So a vote for a restart can pass as the last one goes through a door, or the host buys something in the
  camp, and the others begin the run without that. Right before its own warp into it the host's game compares what it has with what it has said for it (`reachedSince`). If it has something new, the run
  **begins once more**: it asks the relay for that as soon as everybody is on the first floor (`SaveShare.onceMore`, `pollOnceMore`), about a second after the first start, or two with a save of 150 kB. That floor comes out
  differently on the others' games for that very reason. So the host's says nothing of it (`beginsAgain`). Else the relay would have it loaded again first. Whatever a mod has saved by itself counts. If it says something else only because it is asked, and nothing but
  numbers, that does not, since it may be how long somebody has played. A mod that says something else after the second start again is no reason for a third, nor for a second one later (`restless`).
  With a larger save it takes longer, because all of it goes out again: 6 s with 200 kB, 17 s with 500 kB. If the host comes to something new once more in that time, that run is played on two different ones.
- **A start comes to the games as they go through a door.** A screen that is loading comes to its end before the warp into the run, and the mods come to something with that: on the games that are in that load, and not on those that
  heard of the start before that door, or after it. So the others look right before their own warp as well (`atOurWarp`). A mod that has come to more than it had as the start was heard gets once more what has been said
  for the run (`backTo`). The simulation server's game is the likeliest of all to be in that load, because it plays a little behind the players.
- **How long a start waits**: 0.3 s with a save of 24 kB, 0.9 s with 100 kB, 3 to 10 s with 400 kB, up to 35 s with 1.1 MB (measured in simulated rooms of three with a ping of 67 ms). It is longest
  right after a run has begun. What one player's messages may take of the others' lines is the limit (`server/intake.py`). If the host's game was closed just before, it takes as long as
  the relay waits for them: 8 s in a run, 15 s after one or in the camp, and what their machine is likely to need if it was loading the camp. If their game hears nothing, it is 15 s too. After 1.5 s the player reads why.
- If no mod that runs keeps anything, nobody says anything, and each one goes by their own unlocks. (The three of `house` are one player's all the same.)

The log lines about it begin with `save share:`. `our progress goes out to the room, for the next run, number 3 in 12 part(s)` on one game, `now on the progress that slot 1 has said` on the
others, and `your own progress again` as they leave. `now on the progress that we have said` is on the next host's as long as it is somebody else's. If a run begins twice, the host's has
`X has come to something since we have said it for this run. So the run begins once more` with the mod's folder, or `savegame.sav` for an unlock in the game itself. The relay's log has a second `restarted the run` then, about a second
after the start. `X says something else each time. No run begins once more for that` is a mod that does so without anybody having reached anything.

Those about somebody who comes in begin with `JOIN:`. The relay writes `slot 3 (NAME) comes in on screen 5, with the run from slot 1 (try 1)`, `slot 3 is there after 0.5 s`,
`slot 3 is in step again after 1.7 s: 17 frames were decided for them`, or `slot 3 could not come in:` and why. Tests: `tests/test_joins.py` (whole games),
`tests/test_relay_joins.py`, `tests/test_room_carries_on.py`, `tests/test_player_comes_back.py`, `tests/test_restart_at_a_door.py`,
`tests/test_house.py`, `tests/test_save_share.py`, `tests/test_whose_progress.py`, `tests/test_start_waits.py`.

## A relay for everybody (dev132)

A relay on the internet gets whatever anybody sends to its port. `server/intake.py` has the rules for that and nothing else, as `referee.py`
has its own. `server/server.py` hands it every datagram before it does anything with it.

**What comes in.** `MESSAGES` lists every kind of message, and of each field its type and range. Anything else is dropped without an answer. Fields that it
does not know are left out at the top of a message. Further in they go on to the other games within limits (`plain`), and so does an event of a
kind that it does not know. So a newer game can tell the others something new without another relay. `PAYLOADS` lists the events that the other games do
something with that has to be of a certain shape, the shared save above all. A game says an event again until it is acknowledged, so a refused one is
acknowledged first.

**How much.** All of it is in `Limits`.

| | |
| --- | --- |
| An address with somebody in a room | 800 packets and 800 kB a second for each of them. A game in a run sends about 110 with 22 kB |
| An address where nobody is in a room | 50 packets and 50 kB a second, and all of those together 60 times that |
| Rooms | 100 (`--max-rooms N`), 8 opened from one address, 16 players in rooms from there |
| Codes of rooms that do not exist | 20 from one address, then one every 10 seconds |
| Hellos from one address | 60, then 2 a second |
| Passed on to the others for one player | 400 packets and 60 kB a second, with 10 seconds' worth at once |
| Desync logs | 8 arriving at once, 24 an hour from one address, 6 an hour from one player |
| Events not taken by somebody | 5000 or 4 MB, then they are out of the room |

What counts per address does not count for this machine itself, nor for one that is given with `--trust ADDRESS`. With IPv6 an address is one
household, the first half of it (`/64`).

**Too much to do.** The relay looks at one datagram after the other, and the system keeps 0.2 MB of them waiting and throws the rest away. Its own clock is
on time all the while, so that says nothing. It sends a word to its own port at every tick, and measures how long that waits or whether it is
lost (`feel_own_port`). From 0.1 seconds on, averaged over five, nobody can open a new room. Do **not** make the system's queue longer
(`net.core.rmem_max`). With 8 MB and twice as many rooms as the machine could take every packet waited half a second, and the games stood still 54
seconds of each minute. With the short one a sixth was lost, and they stood still for half a second, because every packet has the last 26 frames in it.

**How many rooms.** On the machine where the relay is to run:

```
cd server
python3 load_test.py --rooms 20 --players 4 --seconds 60
```

It starts a relay of its own on a free port, fills it, and says how it went. It is ready when all rooms are in a run, went through their doors, nothing was
lost and nothing stood still. If it writes `THAT IS MORE THAN IT CAN DO` it also says how many to try. It takes more of a processor than
the relay does. When it could not keep up itself it says that too, and then the numbers mean nothing. `python3 load_test.py 203.0.113.5` tries the
relay on another machine, over the real line. From one address that is 8 rooms of two at most, unless that relay was started with `--trust` and
the address that this machine has on the internet. Measured where this was built, on one core: 20 rooms of four 71 %, 20 rooms of two 41 %,
40 rooms of four too many.

**What is written down.** `server/relay_log.txt` has the players' names, the rooms and what happened there, and no addresses: `<3fa2c1>:52113` is the same
machine wherever it is in one log, and nobody can tell which. `--log-addresses` writes them. With `--dedicated` 14 old files of 2 MB are kept,
`--log-folder FOLDER` puts them elsewhere. Lines that anybody can cause as often as they like come five times in half a minute, then only
how many more there were. Every ten minutes there is one like this, and nothing at all if nothing came:

```
in the last 10 minutes: 812345 datagrams in (171.2 MB), 1650210 out (402.0 MB), 3 refused: 3 x no message, 0 faults, 21 % of a core. What comes waits 1 ms. Now: 6 rooms with 17 players
```

`refused a datagram from <3fa2c1>:52113: state: d` is the kind of message and the field that was wrong with it. If the machine belongs to
somebody who plays, that is a fault of ours. **`faults` must be 0.**

**Versions.** A relay says its version when a game joins. The game refuses one before `Network.OLDEST_RELAY` ("This server is too old"), and says once
per session that a relay is older than the one it came with. That it is newer is only in the log, because the official one is updated on its
own. The other way round, `OLDEST_PROTOCOL` in `server.py` is the oldest `pv` that a relay serves. A game below that reads "This server needs a newer Modded
Online". All versions so far say 1.

Not covered: somebody who makes up addresses can fill the rooms, or the line itself. Tests: `tests/test_intake.py`, `tests/test_public_relay.py`,
`tests/test_load.py`, `tests/test_which_relay.py`, `tests/test_json.py`, `tests/test_save_share.py`.

## From the game to the relay (dev133)

**One socket that sends and hears.** Overlunky has had `UdpServer` for scripts since Playlunky 0.18.0. What a game sends out of it opens its router for the
answers, so nobody has to forward a port, and nothing but the game runs. Until dev132 scripts could only send, each time out of a new port. So
a Python program on every player's PC (`server/client_bridge.py`) kept the one port and passed everything on. All of this is under "transport" in
`src/netCore.lua`.

- **Every connection has a new socket** (`openSocket`), so what is still on its way to the one before ends there. It reads once in every frame until nothing is
  left (`pump`), and only what comes from the relay's address counts.
- **While a level loads nobody reads.** What comes in waits in the system, and what does not fit is lost. Everything that matters is said again.
- **A name is looked up once**, as the player hosts or joins, and not again when a lost line comes back. This socket looks for IPv4 addresses only.
- **The port** can stand behind the address (`typed`). Without one it is `serverPort`.
- **The old way is still there** (`routeTo`): for Playlunky before 0.18.0, for a relay that has an IPv6 address only, and with `"useBridge": true` in `config.json`,
  should the new one ever fail somewhere. It needs Python, as before. (Until dev132 that key was `relayMode`, and one in an old file means nothing any more.)
- `modded_online_connect.log` in the game's folder has one line for each connection: `to 129.213.14.228:26000 by a socket of our own, 0.0.0.0:50001 ->
  129.213.14.228:26000`. When nothing comes back, the player reads why, if the system says why (`SOCKET_FAULTS`).
- **Python is needed** only for a relay on this PC (HOST with `127.0.0.1`), for TEST PLAYERS, and for the old way.

The relay cannot tell the two ways apart, so games of all versions play together on it. Tests: `tests/test_own_socket.py`, with a stand-in for `UdpServer`
that does what Overlunky's source says, and whole games on it in `tests/whole_game.py`. The real one inside the game, real routers and Windows' firewall
are the owner's to try (TESTING.md test 5).

**The relay as a service.** `server/modded-online.service` starts it with the machine, and again whenever it ends. The relay tells systemd that it listens, who is playing, and every
2 seconds that it is alive (`tell_systemd`). If that stops for a minute it is started again. When it is told to stop it says so in the log, and to nobody
else: games notice that by themselves. `server/install.sh` puts it there, tries every new version on another port first, and goes back to the one before if
it does not start. Tests: `tests/test_hosting.py`. The installer has been played through on Ubuntu 20.04, 22.04 and 24.04.

## Running a simulation server

1. Run the relay on the machine, always on, or use one that runs somewhere already ([HOSTING.md](HOSTING.md)):

   ```
   py server/server.py --dedicated --port 26000
   ```

2. In that machine's Modded Online pack folder, create **`mo_server.on`**. Leave
   it empty for any room code, or put a four-letter code on its first line (e.g.
   `SPEL`) so the room keeps one code across restarts.
3. Point `config.json` at that server (`serverHost`, `serverPort`; the defaults
   `127.0.0.1` / `26000` are right when they share a machine).
4. Start the game. Within a few seconds of the main menu it connects, creates
   the room, writes the code to **`mo_server_room.txt`**, and warps itself to the
   camp. It retries every 5 s until the server is reachable, and again whenever it
   loses the room.
5. Players **JOIN** that code as they would a friend's room. The first player is
   the lobby host: they ready up and start, and restart, as in any private room.

For server-controlled doors use **relay 1.0.40** and **2.0.0-dev139** on every game, the server's
game included. The server's game must have exactly the players' mods, or the room
refuses them.

Stop any older Python relay first. Replacing files on disk leaves a
running process on its previous version. Check the latest startup entry in
`server/relay_log.txt` for `relay 1.0.40` and the run header for
`serverfloors=on`, `servergear=on`, `serversupplies=on`, `serverhealth=on`, `servergold=on`,
`shareddice=on`, `servertakes=on`, `serverworld=on`, `lateinput=on`, `referee=3` and `joins=on`.
The games since dev132 refuse any relay before 1.0.35. What the older ones lack:
Relay 1.0.39 names no number for the mods' count of frames, so each game goes by its own. Nor does it take the run's time at a door, so a game that was through one before the others keeps another one.
With relay 1.0.38 everybody plays slower if one player's line becomes slow.
With relay 1.0.37 a run can begin with nobody in it, if somebody new asks for one in the camp of a public room and the others have left. It never ends then. And whoever has left a run twice by End Adventure waits for the next one.
Relay 1.0.36 cannot be installed as a service. Nor does it say whether everybody has the host's progress as a run begins, it begins one for a game that has not heard who has come,
whoever opened the room has it back after a crash within two minutes only, and a game that is closed on the death screen, or that hears nothing, holds the others up for 20 seconds to a minute.
It puts a machine out of the room that needs more than 15 seconds for the camp.
Relay 1.0.35 believes whatever comes to its port. It is for friends, not for the internet.
Relay 1.0.34 closes a room with its host and lets nobody of dev131 into a run that is on.
Relay 1.0.32 decides nothing where no simulation server plays, and compares only games of dev128.
Relay 1.0.31 compares nothing by itself.
Relay 1.0.30 lets everybody wait for a player whose connection fails.
Relay 1.0.29 leaves a server that is out of a run out until the next one.
Relay 1.0.28 does not carry the gold, and leaves the rest of the world as it is since dev124.
Relay 1.0.27 leaves differences in the rest of the world as they are.
Relay 1.0.25 cannot carry one game's spelunkers to another.
Relay 1.0.24 leaves every game its own dice.
Relay 1.0.23 does not carry health during a level. Relay 1.0.22 keeps
players at the door for up to 20 seconds if the server's game dies there.
Relay 1.0.21 has
no supply decisions during a level. Relay 1.0.20 handles basic supplies
without the extra gear. Relay 1.0.19 supports run IDs but keeps the older
transition behavior. A connection to 1.0.18 stops
before the game publishes a room code. See `modded_online_connect.log`
in the game directory if the simulation server stays at the menu.

**Start each test session with all three games freshly launched.** If they show
different starting floors, try Instant Restart together once and keep both
attempts in the logs. Relaunch if the warning persists. Spelunky 2.5 keeps
some level hooks from earlier play, and a game that has played different floors
builds different levels from the same seed (room EVVR: 32 hooks on the server
against 48 on both players' games). When every player's hosted mods agree with each
other and not with the server's, the server steps out of that run (below).

## Auto Resync Floor

For ordinary play, leave `mo_rollback.on` out. Each player can enable **SETTINGS
→ AUTO RESYNC FLOOR** before joining. The server needs only `mo_server.on`.
A recovery restarts the current floor for the party and loses its progress.
It never fires from a failed rollback drill alone.

The simulation server checks all active players every 120 frames. If the same
one differs for three consecutive checks, all the others match the server,
everyone opted in at all three checks, and no player has a suspect replay,
the server offers a restart to the player who differs. Since dev119 that player's
game takes it only if it cannot put the spelunker right in place, and since dev121 the server
first has it take the right spelunkers whole, up to three times. At least two players
are required. That player uses the offer only if rollback corrections are off.
The host checks the slot, run, sequence and frame again. The offer expires at
the next check. A regenerated floor cannot automatically restart again this way.

## Coming back into a run (dev125)

A server is out of a run when it stepped out, when its game closed, or when it was not on the
players' screen at the start. It comes back at a later floor. `src/serverReturn.lua` has the
games' half, `sim_ask`, `accept_sim_run` and `sim_returns` in `server/server.py` the relay's.

1. **The same room.** The server's `cid` is kept in `mo_server_id.txt`, and `h` in its hello says which
   connection this is. A game started again takes its old place (`sim_again`). Two games with one
   id, from a copied pack folder, do not take it from each other (`sim_in_use`): after four
   refusals the second makes an id of its own.
2. **The question.** With the server in the camp and every game offering `backv=1`, the relay asks the
   run for it (`sim_ask`). The world host, a player, answers at its next load into a level.
3. **The run** (`simrun`), sent at the start of that floor's generation: what the engine carries from
   floor to floor, once before and once after the engine's own work on it, its ten random streams, the
   hosted mods' run as far as this pack can read it, the seed, the screen count and whose things
   already lie somewhere. Since dev126 what it cannot read of a mod's run only stays behind, and the
   log names it (`ModHost.captureRunState(true)`). Before that one missing variable kept all of it
   back (room FTXT). A player who comes back still gets all or none. The relay adds the `run_start` and who has left, and passes it to the
   server alone.
4. **The way in.** The server's game takes that `run_start` as if it were new, warps from the camp to the
   floor and puts what it was given in, before the hosted mods' load callbacks, after them, and
   before generation. The flag that resets a run is taken down first. Nobody else warps.
5. **On trial.** It is not the world host yet. Nothing it says about the run reaches the players, and
   nobody waits for it. Its floor must be the host's, and at two checks in a row half of
   the players or more must have their spelunkers where it has them. It must be less than 480 frames
   behind. It says how that goes with where it is (`at`: `b`, `ok`, `why`).
6. **Back** (`sim_in`): the world host again, on every game in the same place of the event order.
   If it did not fit it goes back to the camp and the next floor is tried, until three tries have failed. Out
   again within a minute counts as failed. So does being two screens behind. If the run of some hosted
   mod did not come across and the floor was different, the next one would be too, so the server
   stays in the camp for the rest of that run (`module.useless`, dev126).

What a room does (`floorv`, `gearv`, `goldv` and so on) is settled at the start of the run and stays,
so a server that is less able than the run needs is not asked in. For the rest of that run one player
alone is enough to outvote it over a floor, because what it knows of the run came from the players.

The log lines begin with `BACK:`. An empty `mo_noback.on` in any one pack folder turns it off for the
room. `mo_back.on` in the server's makes it step out on purpose at frame 600 of floors 1, 4, 7...
Tests: `tests/test_server_return.py` (relay), `tests/test_server_comes_back.py` (whole games in a room,
on the bench in `tests/whole_game.py`).

**The display of health and items.** `src/hudWatch.lua` (dev126) says once a floor in every game's log how
it is drawn (`HUD at 3:120: drawn, ...`), and again when that changes for more than two seconds.
`NOT drawn by the game` with `hidden as in a transition` or `hidden as in the camp` is the engine's own
flag, `a mod stops the game from it` a hosted hook. `row 1 OFF`, `EMPTY` or `faded out` is that player's
line alone. It only reads. Tests: `tests/test_hud_watch.py`.

## What the server does with it (`server/server.py`)

- `{"t":"create","sim":1,"code":"SPEL"?}` opens a room owned by a simulation
  server. A taken code is refused (`code_taken`). A simulation server can't
  join or matchmake into another room (`sim_needs_own_room`): it would be a
  member that never sends an input.
- It holds **`SIM_SLOT` (5)**, outside the four player slots. It is not in the
  lobby's `players` list, the ready check, the run roster (`slots`/`chars`) or
  the room's player count. The lobby carries it separately as `sim`.
- `host()` is the **player** who has been in the room longest, first in the lobby's `players`. One whose game crashed is
  that again if they are back while their place is kept (`PLACE_KEPT_S`). Until relay 1.0.35 it was the lowest slot,
  so whoever got the first place later was the host at once. `run_host_slot` is the simulation server, for
  every run and whoever else leaves, and in a room without one the room's host. `run_start` always carries **`host`**.
- A restart is accepted from any player in the run. When no run is on, from the room's host, and from anybody on the
  death screen or in a public room.
- When the last player leaves, the room stays open as a lobby and the simulation
  server gets **`run_over`** at once. When everyone ends their adventure (a party
  wipe), it gets 4 s (`SIM_FINISH_S`) to finish the run in its own world first, and
  `run_over` only if it hasn't by then (dev89, below).
- **A fresh run names the players' screen** (`run_start.from`: `camp` for the door,
  `death` or `level` for a restart, from the request's `from`), and starts with the
  server only when the server's own report (`{"t":"at","w":...}`) says the same
  screen. It waits up to 5 s (`SIM_WAIT_S`, the lobby's `hold`) for a server on its
  way there; otherwise the server sits the run out: `host` is the room's host and
  `simout` is set.
- While the server is out of the run in progress, its run messages
  (`SIM_RUN_EVENTS`, `SIM_RUN_WORLD`: floor seeds and fingerprints, warps, the
  barrier, beacons) are not relayed. Its lobby messages are.
- **If the simulation server goes**, the room stays open for it until the last player has left
  (dev125). The run carries on, with the run host promoted to the lowest
  player (`player_left` for slot 5), and since dev129 the relay decides. That fallback is possible
  because the players' games simulate everything anyway.
- **A server hosting a run that is not heard from for 5 seconds** (`SIM_SILENCE_S`,
  dev116), while every player in it is, is put out of the run (`sim_silence`), with
  or without a loading notice: `sim_out`, as if it had resigned. Time in which a
  player's game is silent too does not count, so neither does a floor that is slow
  to build for everybody. It is dropped from the room only later, after 15 seconds,
  or 60 from its last loading notice. If its game comes back before that it is told,
  ends that run and hosts the next. In room FVSF the server's game died in the load
  leaving 1-3, and both players waited at the door until they quit.
- **Nor does a run keep a host that is no longer in it.** If the server's game says that it has ended the run, and the players go on with it for
  5 seconds, it is put out of it in the same way (dev133). As a rule it steps out by itself after three.
- **What a player pressed can be lost for good** if their line was gone as they went through a door: a game sends again only what belongs
  to the floor it is on. Where others play the relay had decided it for them all (`cover`). If there are none, only the server's game still wants
  it. Once it has asked for the same frame for 3 seconds (`SIM_LACKS_S`) and the player is past it, it is put out of the run
  as well, and comes back at a later door.
- It keeps the last six screens of inputs per player, cleared at every run
  start. A `fill` request carries the slot, epoch, screen and first missing
  frame. Replies stop at the first gap or 120 frames.
- `{"t":"resign","why"}` from the simulation server, mid-run, steps it out of the
  run: it stays in its room, the run host passes to the lowest player, and everyone
  gets **`sim_out`** `{slot, name, why, host}`. It comes back at a later floor (below), or with
  the next fresh run.

## What the game does with it

| Where | What |
|---|---|
| `src/netCore.lua` | Reads `mo_server.on` once at load. `Network.isServer()`. `Network.serveRoom()` creates the room and is retried from the idle tick. The room code goes to `mo_server_room.txt`. |
| `src/eventSync.lua` | `onRunStart` takes `payload.host` as `Network.runHostSlot`. `pollPlayFlow` warps a simulation server to the camp instead of opening character select, except from the death screen its party's wipe left it on, while the lobby host is still on theirs (`serverStaysOnDeath`). `pollServerWhere` reports where it is. `serverSitsOut` keeps it out of a run that leaves it out or starts from another screen. `run_over` ends its run. |
| `src/inputSync.lua` | `beginSession` makes a simulation server outside the roster an **observer**: it records and sends no input, `Network.myCoopIndex` is nil, and its camera uses player 1. `preUpdate` skips the record-and-send step for an observer and still waits on every player's input. `pastCutoff` stands a departed player still only past their last frame. |
| `src/campPuppets.lua` | A simulation server sends no camp puppet. |
| `src/modHost.lua` | `module.keepsSounds`: a simulation server keeps hosted `set_vanilla_sound_callback` callbacks from the engine (dev117). Overlunky copies them on the audio thread without the Lua lock, which can end the game. The mod gets the same ids. `mo_soundhooks.on` hands them over again. |

## Events, loads and parked entities

**Events go in order.** Everything but inputs and what is said of the world is an event: the next one is taken only after the one before it, on both sides. So one that never
arrives would hold back all after it, and nobody would see that, because the inputs go on and the game plays. So both sides say an event again every 250 ms until it is
acknowledged and never give up while the other one is there, 64 of them at a time. The relay acknowledges none that it cannot take yet.

**A game that loads is silent.** None of its Lua runs while a level is generated, and on a heavy floor one frame can take tens of seconds. That
looks like a crash from outside. So it says `{"t":"loading"}` before (from the GUI tick while a screen change is pending, and once more at `PRE_LOAD_SCREEN`), and the
relay gives it more time than the 8 seconds of a run (`RUN_TIMEOUT_S`), until an input shows that it plays again. How much, is under
[A room that carries on](#a-room-that-carries-on-dev131). Without that a player who walks into an exit on a slow machine would be out of the run. `RUN_TIMEOUT_S` has to
stay well above an ordinary hitch, and the game's own word that it is there (`HEARTBEAT_MS`) well below it.

**A run that begins in the middle of a load.** A game hears of it at any moment, and its own way there (`moWarp`) waits until the load that is on is over. So that floor still comes, and it is none of the
new run's. The gate stays closed for it until our own warp has been made and has got through (`module.onOurWay`, `module.hasGotThere`). An order to load a floor again waits as a whole instead (`applyPendingWarp`). Two updates of the
engine can follow each other without a frame drawn between them, and what is drawn is where our warps are made. So the gate may not count on them coming first.

**Parked entities.** Some mods get rid of an entity by moving it far outside the level and destroying it at its next update, which out there never comes (Spelunky 2.5:
`Helpers2.sweepUnderTheRug`, to -1000,-1000). They pile up: thousands in a long fight, until the game is slow, and in the end it dies in its own update. Once more than
1,000 are parked, all that have been there for 300 simulated frames are destroyed on a fixed frame in the order of their uids, so every game destroys the same ones. Fewer
are left alone, as when playing without us: destroying the few hundred that a summit floor of 2.5 begins with was the last thing that we did
differently before a crash (dev79). Players, mounts, active floors and the engine's own furniture are never touched. The log says for each floor what was parked, and
`leaksweep=` in its header whether this is on. `mo_nosweep.on` turns it off.

## A mod's own screens (dev136)

A mod can hold the world for a screen of its own. It puts the loading pause (`state.pause & 2`) up while nothing loads. No frame is played then, so there is nothing to keep in step, and
everybody waits for whoever still has one open. There are two kinds. It is a book if the mod has opened the journal, with its pause or some frames before or after it (`module.modPause` and `module.modsBook` in
`src/inputSync.lua`, `ModHost.modsJournal`). Otherwise it is a menu.

**A menu that is for all**, such as the level-up screen of a role-playing mod. It reads the buttons of the first spelunker, and what is picked changes the world, so every game has to pick the same. So
nobody's own pad is in those buttons while it stands open (`menuSyncTick`):

- A game says each button that goes down (the event `menu`, `b`). The relay puts what all say into one order, and every game does it in that order, whoever has pressed it, its own presses too: down for 8
  updates, up for 6, and the first one after the menu has been there for 90 updates and 90 pictures, because a mod takes none at first. (Or for 2.5 seconds without a picture, where nothing is drawn.)
- **Which menu it is for** is in the event: the run (`e`), the screen (`s`), how many of a mod's menus that game has had on it (`n`), and at which frames they were opened (`o`). What comes for one that is not open here
  yet is kept until it is. That can take seconds on a slow machine. So is what comes for a run that this game has not got yet (`module.menuAhead`): whoever comes in gets it in parts. What comes for one that is closed is dropped.
  Two menus are two as soon as the world has moved after a press, even if it was by one frame only.
  If the lists of two games do not fit, a mod has shown a menu on one of them only, and the last frame counts.
- MENU and JOURNAL are not passed on: they open screens of the game itself.
- **A menu that does nothing with all that** is given back to the player's own pad after 20 seconds. The signs are 100 presses in vain, or three of MENU or JOURNAL, one button that is held for 3 seconds, no word from the relay of
  what was pressed, or a pad that nothing has ever come from. From the second such menu on, that game has all of them to itself. What is picked can differ then, and the log says `ABANDONED`. Time alone is no sign: until dev135
  whoever looked at a menu for 20 seconds picked on their own for the rest of the session.

**A book in the journal**, such as a story that a tutorial tells at the start of a floor. The mod opens the journal with its pause. Each player turns the pages with their own pad and closes it when they like, as when they play alone.
Nothing is passed on. On a transition any other journal is closed at once, because it is left over from the death screen (`journalShouldBeHidden` in `src/eventSync.lua`).

**The simulation server's game** has nobody who could close anything. It does what the players have pressed in a menu, a few seconds later if it is behind. It closes a book as soon as that stands still, as the journal's own button
does. If something stays open for 5 seconds after all players play on, it steps out of the run, before they are at the door (`module.pollOwnBook`). At a later floor it comes in again.

**A mod's own pages in the journal** (`journal` in `src/modHost.lua`). This has nothing to do with rooms: until dev135 it closed the game for somebody who plays alone as well. The game builds a chapter of the journal with a
number of pages of its own, the story with 8. A mod can return a list of its own for a chapter (`ON.POST_LOAD_JOURNAL_CHAPTER`), and Overlunky makes the pages. With a list that was longer than the game's, a hosted mod closed the
game every time, whatever was on the pages. So the game never gets more pages than it has built:

- It gets a window onto the mod's list, with the page that is being opened in it. The mod does not notice, because its `show_journal` and its `game_manager` count in its own numbers.
- When the reader comes to an end of the window and there is more of the list, the pages in the journal get the numbers of the next ones. That happens only while the journal stands still, and only with pages that
  Overlunky has made for the mod. A list with some of the game's own pages in it keeps the window that it was opened with.
- What a mod's list came to is in the log, and in a test build in `mo_journal.txt` as well: `journal chapter 8: ... has 20 pages for it, and the game has built 8. It gets 7 to 14 of them, opened at page 10, which is 4 for the game`.

Tests: `tests/test_menu_of_a_mod.py`, `tests/test_book_of_a_mod.py`, `tests/test_custom_journal.py`.

## A restart, and what the mods hear of it (dev136)

Many mods begin their run anew when the game says that it does (`ON.RESET`). Overlunky tells the scripts at the end of an update if the game's flag for that (`state.quest_flags & 1`) has gone up in it, and looks at the flag again
before each callback.

- **An Instant Restart that the others do not go along with** is taken back before a hosted mod has heard of it. The game makes one in the middle of an update. We look for it right after that update, before the mods' own callbacks for
  `ON.POST_UPDATE`, and once more before those for `ON.RESET` and `ON.LOADING` (`module.hidePress` in `src/eventSync.lua`). If there is nothing left to tell, those are not run (`TAKEN_BACK` in `src/determinism.lua`). Until dev135 it was
  taken back before the next update. By then the mods of whoever had pressed it had begun their run anew, the others' had not, and from then on that game could build other floors. A mod can press it as well, with a button of its own. If it does so
  right before an update (`ON.PRE_UPDATE`), that is taken back before that very update (`module.noteBeforeAnUpdate`). The world stands still in a fade, and that of this game would be a frame behind the others' from then on.
- **What was going on before a press that is taken back goes on.** The game makes one by a fade to 1-1, and that writes over whatever fade there was. It also holds the world by a pause (`state.pause & 2`) from the start of a load on, and takes that
  down by itself only as the screen has faded in. So we note where the game is on its way to, how far its fade is and whether the world is held (`module.noteGoing`), before each update and after each turn of the hosted mods
  (one that closes its book lets the floor fade in there), and `module.unpress` puts that back. Until dev135 every fade was cut off for half a second. If it was that of a floor which had just been loaded, that game stood there for good. The options, chosen from the pause menu in the
  middle of a run, are called off in the same way.
- **A run that does begin again** is told to the mods of every game, the simulation server's too, once and at the same point. Our warp raises the flag, and the game is held for one update, at the end of which the scripts are told
  (`module.holdForTheMods`, three at most). Then the flag goes down and the floor is loaded. Overlunky's `warp` sets no time for the fade. So nobody can count on another update before the load, which takes the flag down as well. The log
  says for each run how it was: `run start: the floor is loaded in update 2 after our warp (1 held), and the hosted mods have heard that a run begins`.
- They roll the same dice as they hear of it, from the run's seed, as at the other events of a run's first load.
- **Where the run goes.** Out of the camp it goes where a mod sends it, as alone. A run that begins again goes where the room has it: 1-1, or where the door of the camp led that it began at. Some mods have a place for a restart that is no
  floor of a run. But another floor stands that a mod has rolled for as it heard of the load (`ON.LOADING`, or `ON.PRE_LOAD_SCREEN`), as it did until dev135.
- **The scripts are told of a load twice**: as the screen begins to fade out (`state.loading` 1), and right before the load (2), when a script can still change where it leads. Alone the flag is up both times. A mod with an order of levels of
  its own, such as HDmod, takes a load without it for the way out of the level that it is on, and sends it to the next one. So the flag is up for the second time as well, but for the mods' own callbacks only: between our head and our tail in the
  ordered pass, where the engine does not get to look at it.
- **Any other warp of ours** begins no run, so the flag stays down: a floor that is loaded again, the floor on which a game comes into a run, the way to the camp. That one leads where the room has it, whatever the mods make of it.
  Where the load leads is noted before their callbacks for `ON.RESET`, `ON.LOADING` and `ON.PRE_LOAD_SCREEN` (`module.headingFor`), and what they have changed of it is put back after them (`module.afterTheMods`). No more than that, because the
  player has a say as well: whoever ends their adventure in that fade gets to the camp, and whoever leaves for the main menu gets there. Out of a run nobody can say who is told first. Then it is put right as the load begins (`module.warpGoesOn`; a mod that says it at that very
  event can still come after us there, with very many mods), and with it an Instant Restart that was pressed in
  that fade is over: with the line gone nothing else would take its flag down, and a run would begin by itself as soon as that is back.
- **Our own warp goes on if a script calls it off** (`module.carryOn`). HDmod writes `state.loading = FADE.IN` as the player closes its journal, over the fade of whatever warp of ours is on its way. An order to load a floor again waits for the book. The start of a
  run cannot: in a menu that all have in common nobody can press anything once their run is over. So until the load of our warp is here (`module.isThrough`: the first of `ON.PRE_LOAD_SCREEN`, `ON.PRE_LEVEL_GENERATION` and the new screen), and as long as that way is
  still wanted (`module.warpIsUnderWay`), the fade is put back before and after each update and after each picture. A mod hears of each step of the load once all the same (`own.told`). Nothing of this goes by the time, because a game can stand still for seconds there.
- **Whatever begins to fade within half a second after a press that is taken back** and leads to 1-1 or to the place where the run began, counts as the restart's own and is called off as well. Any other way is the party's (`module.isThePartysWay`): through a door,
  to the end of the game, or wherever a mod takes them. The death screen is, if everybody is dead (`module.toTheEnd`).
- **A flag that a warp of ours has raised is no press.** Overlunky's `warp` raises it on every way out of the camp, the one back to the camp too. Whoever is not in the run any more as it fades out stays in the camp, and asks for nothing. Until dev135
  that was taken for an Instant Restart: they read twice that they are in the next one, asked the room for a run that nobody wanted, and did not get to the camp.
- On the death screen one press is enough for everybody, so it is not taken back there. The mods of whoever has pressed it hear of it at once, and again with the run.

Tests: `tests/test_restart_and_mods.py`, `tests/test_ordered_passes.py`.

## The mods' count of frames (dev139)

Many mods do something every so-and-so-many frames: `if get_frame() % 35 == 0`. The game's own `get_frame()` goes on from its start, in menus and while it waits for somebody too, so it is another number on each PC. A hosted mod gets a count of ours instead, which goes by the time of the run
(`module.newClock` in `src/determinism.lua`). That time begins at 0 with every run, and a mod's count must not go back, or whatever it waits for is minutes away. So it goes on from where it was. Until dev138 where it was was each
game's own affair: 4401 on one that had been played on before the room was opened, and 79 on the other. With one player on a line that is 90 ms slower they came apart by one more frame at every restart from the second on, because a restart comes later there. As a floor was loaded again it was as many frames
as one had played more of the old one. And whoever came into a run under way went by their own as well.

**In a room it is the same number on every game of the run, from the warp into it on.** The one exception is the way out of a floor that one game's party has left some frames before the others' ([below](#the-runs-time-at-a-door-dev139)). It goes back in two cases only: by those frames at the next door, on a game
that was the last one there, and on the simulation server's game as it comes back into a run.

- **A game says how far its own is** (`clk`): in its hello, and with each ping, twice a second. If no mod is hosted it says nothing. All hosted mods of one game have the same count.
- **The relay names one number for all** (`name_clock` in `server/server.py`) whenever all of them load a floor at the same time: with every start of a run (`run_start`), and as a floor is loaded again (`floor_warp`). It is 600 more than
  the highest that any game in the room can be at by now, in the run or in the camp, and than the one that was named before. A game goes on until it is on its way, and what it has said is up to half a second old. If no game
  says one, the relay names none.
- **Each game goes there with its own warp**, just before it (`pollMoWarp` in `src/eventSync.lua`, `module.clockTo`), and stands at that number until the floor is about to be built (`ON.PRE_LEVEL_GENERATION`). So the mods hear the same one in every callback of that
  load, however many frames each game still plays on the way, and whatever becomes of the run's time there: the start of a run puts it to 0, and a floor that is loaded again to where it was. From then on it goes on with that time, which is the same everywhere.
- **It goes there even if its own was higher**, because to be the same comes first. The log says `SO IT GOES BACK` then. The number is chosen so that this does not happen.
- **Whoever comes into a run under way** gets where it is there along with the rest of the run (`clk` in `st`), as it was at that step of the load on the game that sent it. If theirs is further than that of the others, or less than those 600 frames behind, all of them go to a number past
  both, at that door (`clk` in `coming`). The simulation server's game does the same as it comes back. Only there no number is named, so its own count can go back to that of the run.
- **`get_ms()` is not the same everywhere, and that is on purpose.** Mods measure with it how long something has lasted. HDmod does so for its music. If it went on by ten seconds as a run begins, all of that would be over at once. So it goes on evenly on
  each game, from where it was there. What has passed between two moments is the same everywhere, but not across a floor that is loaded again (each game has played another number of frames of the old one) or a door behind which the run's time is put right.
- The count moves as an update ends (right before the mods' callbacks for `ON.POST_UPDATE`), at the start of our turn for a frame and for each step of a load, with a warp of ours, and at a door where the run's time is put right. It never moves because a mod asks. What a mod is told in the middle of an update is the number of the frame before, whether it has asked since or not.
  Until dev138 that went by whether it had.
- With a relay before 1.0.40 nobody names a number. Then each game's count goes on from its own, as before, and that of whoever comes in as well.

The log of each game has a line for every such number, `the mods' count of frames, a run begins: 4946 on every game. Here it was at 4321`, and `clk=` in its `gen[...]` lines for every floor, which has to be the same in both logs. The relay's has
`the mods' count of frames goes to 4946 on every game, a run begins. The furthest was at 4346`.

**What comes every so often.** A hosted mod's `set_global_interval` counted from when the mod had set it, and that was at another moment on each game: as it was loaded, in the camp, or some floors ago. So on a floor of a run it goes by that count (`module.timersGoBy` in `src/modHost.lua`,
as the floor begins): one of 35 frames comes whenever `get_frame()` is a multiple of 35.

- With a relay that names no number it goes by the run's time instead. That is the same everywhere too, but it begins at 0 with every run. So one that takes longer than the runs of that party, such as every five minutes, does not come at all there.
- What the mod sets on that very floor counts from there, as it would by itself. If only one of the games does that, such as that of somebody who has just come in, it is apart from the others' to the end of that floor.
- On the screen between two floors it goes on, as by itself, and the count does not. So the first time on the next floor is early or late by up to as many frames as that screen took. In a boss's scene the count stands as well, and for the rest of that floor it does not come at the multiples any more. Either is so on
  every game alike.
- Two for as many frames each, which the mod has set some frames apart, come together from the next floor on.
- A `set_global_timeout` is left alone. It comes once, that many frames after it was set, and nobody can say where the others' is.

### The run's time at a door (dev139)

The run's time (`state.time_total`) goes on by one with every frame of a floor and stands between two floors. It is the same on every game as long as all of them are through each door on the same frame. If a floor differs a little on one of them, or a spelunker stands elsewhere, its party can be through some
frames earlier or later. Until dev138 nobody put that right, and it stayed so for the rest of the run. What goes by it are the mods' count and intervals from above, and the seeds of all that a hosted mod rolls. So each later floor was another one on that game if a mod builds something by chance.

- **Whoever decides the next door says it** (`tt` in `floor_go`). Of the simulation server's game it is its own, and the others take that as it is. The relay goes by what most of the games have in their views, and with an even split by the rule for all else there. A game that has it otherwise adds the difference.
  So behind that door it is the same everywhere, before the next floor is built.
- The count of the mods goes along (`module.timeIs`), and `get_ms()` does not jump.
- On the way to that door it is not the same yet. So what a mod rolls at `ON.LOADING` and at `ON.PRE_LOAD_SCREEN`, and as a transition is there, goes by the number of the screen in this run (`rollsAnew` in `src/determinism.lua`). A floor that is there goes by the time, which is right by then. Whoever comes into the
  run on that one has had other screens.
- A relay before 1.0.40 refuses a door with something in it that it does not know, and everybody would stand there for 20 seconds. So it is told nothing of it (`Network.takesRunTime`).
- Not put right: the rest of the floor on which it came apart, the way from there to the next door, a way to another floor without a transition in between, and a door where each goes on by itself in the end. The next door does it then.

A game whose time was another one has a line in its log, `the run's time is 1057 in this room, and was 1037 here: put right`. The relay's says `the door to 1-3 (screen 4): run's time 1057 on slot 1, 1037 on slot 2: 1057 (even: the room host's)`.

Tests: `tests/test_mod_clock.py` (whole rooms), `tests/test_relay_clock.py`, `tests/test_determinism.py`, `tests/test_hosted_timers.py`, `tests/test_server_floors.py`, `tests/test_mod_dice.py`.

## One player's own pause menu (dev139)

In a run of a room the world goes on while one player has the pause menu open or has left the game's window. Their spelunker stands still, and the gate takes the flag for it (`state.pause & 1`) down as each update begins. But the menu raises that flag by itself, and nobody knows whether it does so before an update or in
one, and for how long. If it is up as an update ends, the engine has no `ON.GAMEFRAME` for that one. Until dev138 that game alone was without everything that goes by it then:

- what hosted mods do there, and their count of frames,
- what we do in every frame ourselves, without a hosted mod too: `EventSync.gameframeTick` (the trip through a layer door, the lights there, the money) and `InputSync.gameframeTick` (camera, HUD rows, whoever has come back).

A mod that asks at `ON.POST_UPDATE`, or in a timer of a level, if `state.pause` is 0 did nothing there either, and `Rollback.forward` did not begin, so a late player did not catch up for as long as the menu was open.

- **The flag is down from the start of `ON.POST_UPDATE` until our last turn at `ON.GAMEFRAME`, and then up again** (`module.ownMenu` in `src/inputSync.lua`), because the game may draw the menu by it. In the update in which a screen has faded in there is no `ON.GAMEFRAME` on any game. After that one it goes up as the scripts draw.
- A mod's timers of a level (`set_interval`, `set_timeout`) have their turn behind all callbacks. It is down once more for those (`dispatchLevelTimers` in `src/modHost.lua`).
- Only if it is the only one that is up. Another one (a fade, the ankh, a boss's scene, a mod's own menu) is up on every game, so none of them has an `ON.GAMEFRAME` then. The menu's flag stays, and a mod that asks for it in there finds it on that game alone.
- It is forgotten as the next update begins, because the player may have closed the menu since.
- In the camp, on the death screen and without a room it stands for the menu as ever.

The log says once for each floor `the pause menu here (or a window that has lost the focus) was up as the update at 3:512 ended`. If somebody has had it open on a floor and there is no such line, the real menu raises its flag before the update only, and nothing of the above has ever happened. Tests: `tests/test_own_pause_menu.py`.

## Keeping the server in step (dev88)

Room EVVR, the first three-machine test, found that the server's game (with 2.5)
ran at 55-58 fps against the players' 60. Nothing waited for it, so it fell 2-5 s
further behind on every floor. Once the players were two screens ahead, their
packets deleted the input history of the screen it was still simulating, and it
stalled for good on 1-3 while staying the run's world host. Nothing checked the
players' floors from then on. What dev88 does about it:

- **No input is pruned under the server.** Screens behind our own are dropped when a
  new one engages, never because a packet from further on arrived.
- **The server says where it is**, every 6 simulated frames (`k = "sv"` on the world
  channel).
- **Players wait for it at the door.** The barrier shows WAITING FOR THE SERVER
  while the simulation game catches up. With server-controlled doors its
  verified floor decision replaces the old ready message.
- **Players hold when it is far behind.** At more than 180 frames (3 s) behind on the
  same screen, they hold until it is back within 150, never more than 8 s at a time.
- **During movement** players stop waiting if the server's beacon has
  gone quiet (1.5 s) or stopped moving (2.5 s). At a server-controlled door
  a quiet beacon alone cannot let one player leave early.
- **It asks the relay for frames it lost** (`fill`), after 200 ms on a missing frame.
- **It steps out of the run (`resign`)** instead of holding the world host's role,
  when:
  - every player's floor fingerprint agrees and its own does not (it then doesn't
    publish its own, so nobody is told their floor is wrong);
  - every player's position checksum agrees and its own doesn't, 3 samples in a row
    (since dev121 only after it tried to take the players' spelunkers),
    and it could not put its own spelunker where theirs is (dev119, above). It waits
    for up to 6 if the spelunker was only moving differently at that moment, and it
    leaves after three such corrections without a check in agreement in between.
    Since dev116 the checksum has a dead spelunker in it as dead, whatever became of
    the body: in room FVSF the server left over a body in a pool, with every living
    spelunker the same. The log says it once a floor (`BODY at s:f`);
  - every player finds its hosted mods in a different state from the server's;
  - its own party died while the players' did not;
  - it has been stuck for 20 s on inputs nobody will send.

  One player against the server is no majority, and players who disagree among
  themselves don't move it. It keeps its room, waits in the camp and comes back at a later floor
  (below). Players see "The server stepped out of this run — playing on without it".
- Players don't compare their positions with the server's any more: with three
  machines each compared against whichever checksum landed first, so a drifted
  server could raise the desync alarm on players who agree.
- The server connects only once its game is past the title screen (EVVR's left its
  own room twice on the way to the menu), and it never asks for a restart.

## Coming into a run the way the players do (dev89)

Room MQWI, the second three-machine test. Run 1 matched on every floor from 1-1 to
2-1. The party wiped there and the players Quick-Restarted from the death screen.
The server's party died on the same frame, but its game then went on from its death
screen to the camp, so it came into run 2 from the camp while the players came in
from the death screen. 1-1 matched. 1-2 did not: the players' games spawned a vault
and the server's didn't, from the same seed and the same inputs. What Spelunky 2.5
does with a floor also depends on where the game has been. The server saw every
player's floor disagree with its own and stepped out; the players saw it go. The
camp load was also why it ran a second behind after the restart.

So a run has to start from the same screen on every machine, the server's included:

- **Between runs the server stays on its death screen** while the party's lobby host
  is on theirs, and follows the host to the camp once they are there (ready, in the
  reopened room). With nobody left, or after sitting a run out, it goes to the camp.
- **It says where it is**, as `camp`, `death`, `level` (in a run, or on a floor out of
  one) or `other`, every second and on every change. What comes in the first 3 seconds of a run (`SIM_HEARS_S`,
  dev133) may be from before it has heard of that run, so it does not end it there. Until then it did: with a ping of 60 ms that was one start in
  seventeen. Nothing of what the server's game decided was passed on any more, and the players stood at every door for 20 seconds. The relay takes it to be
  in the run from the start on, because the next one can be asked for before it has said so, and would begin without it.
- **A restart says where it was pressed**, and a door start is from the camp.
  `run_start.from` carries it.
- **The relay waits for the server**, up to 5 s, when it is on its way: still finishing
  the run that ended (for a restart from the death screen), or going to the camp (for
  a start from the camp). Players see "Waiting a moment for the server to get
  here...". When it can't get there (it is in the camp and the party restarts from
  the death screen, or a restart mid-run finds it out of the run), the run starts
  without it, the players are told, and the next run from the camp brings it back.
- **The server checks again before it warps**, and steps out of a run that starts
  from another screen than its own.
- **It finishes the run that ended.** Every player's game ends the run at its own
  party's death; the server's may be a few frames behind. It used to be told the run
  was over the moment the last player ended it, and then it never died and never
  reached the death screen. The relay now waits for the server's own game to end the
  run (its `endrun`, or `at` off a floor), for up to 4 s.
- **Nothing from its world reaches a run it is not in**, and floor seeds carry the
  run they belong to (`r`), so a late seed from the last run is never used for this
  run's floor of the same number.
- **A player who left is stood still only past their last frame**, on a server
  screens behind. Before, it stood them still from the moment their `player_left`
  arrived, even on a screen they had played in full.

## What to check first, in a real game

1. **Does `warp(1, 1, THEME.BASE_CAMP)` work from the main menu?** The server never
   goes through character select. If the warp doesn't land in the camp from the
   menu, the fallback is driving character select with injected presses.
2. **Does the server keep up?** Room EVVR's didn't (see above). With dev88 the
   players wait for it, so a slow server now shows up as "WAITING FOR THE SERVER"
   at doors and the odd short hold. Its `PROFILE frames=` lines say how fast it
   renders: about 600 per 10 s is full speed. A lower resolution, or windowed mode,
   on the server box helps.
3. **Does the server's camp spelunker stay out of the run?** The roster
   (`enforceRoster`) gives the run only the players, so player 1 in the server's
   game is the first *player*. Check the server's game shows that spelunker
   being driven by player 1's inputs.
4. **Headless.** Nothing in Lua turns rendering off. For a box with no screen: Xvfb
   under Proton on Linux, or a VM. Muting audio and skipping the frame present need
   a native hook (not done yet).
5. Compare desync rates for the same party and mods: a player host vs. a
   simulation server.
6. **After a wipe, does the server stay on its death screen and come into the
   restarted run with the players** (TESTING.md 6a2), and follow the host to the
   camp otherwise (6a3)? Its log says `server: at the death` / `at the camp`.
7. **A restart vote mid-run while the server is a moment behind.** It warps from an
   earlier frame of the same floor than the players do. Players have always warped
   a few frames apart; the server can be up to 3 s behind, and nobody knows yet
   whether 2.5 builds the next 1-1 and 1-2 the same after that. If it doesn't, the
   server steps out (the floor fingerprints say so) and the run goes on.

## Not in this phase

- State correction mid-floor (phase 2) and prediction (phase 3) are `PHASE2_3.md`
  (dev90): off unless `mo_rollback.on` is there and its solo self-test has passed.
  Lockstep is still what keeps the machines together.
- Things that hang on others, shops, traps with parts, and what a monster is up to beyond its place, speed and
  walking are not put right (since dev123 the rest of the world is).
- No launcher: whoever runs the box starts the relay and the game.
- A simulation server is only ever the host of the room it created. A player's
  room can't add one.
