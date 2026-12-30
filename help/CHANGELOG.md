# Changelog

## 2.0.0-dev139

**What a mod does by counting frames comes at the same moments on every game.** Many mods do something every so-and-so-many frames, as HDmod does with its bubbles of acid. In a room each game had a count of its own for that, so it came at other
moments for each player. Now the relay names one number for all as a run begins. What a mod has asked to be called for every so often comes at the same frames as well. If one player's party was through a door some frames before the others', the clock of
that game stayed off for the rest of the run, with all that mods time and roll by it. Now it is put right at the next door. And one player's open pause menu could keep a part of the game's work from that game alone. The relay is **1.0.40** and has to be updated first. With an older one only the second and the last of the
four are there. Every game in a room has to have dev139, because a room takes one version only. It has run in simulated games only.

### Evidence

- It came up while dev138 was made, and stands in the limits of that build. Nobody has reported a fault that comes from it. The owner, on 29 December 2026: "yes, fix the frame counter next".
- A mod asks with `get_frame()` which frame it is. What the game says to that goes on from its start, in menus and while it waits for somebody too, so it is another number on each PC. A hosted mod gets a count of ours instead. That goes by the time of the run, which is the same on every game. But a
  run's time begins at 0, and a mod's count must not go back, so it went on from where it was. And where it was was each game's own affair.
- In simulated rooms on dev138: 4401 on a game that had been played on before the room was opened, and 79 on the other, for the whole evening. With one player on a line that is 90 ms slower they began alike, and after every restart from the second on they were
  one frame further apart. At 170 ms it was three frames each time. After a floor that everybody loads again they were four frames apart if one had heard of it 90 ms later. Whoever came into a run under way was behind by all that had been played of it.
- Read in a public copy of HDmod (December 2023): its acid rolls for new bubbles where `get_frame() % 35 == 0`. So one frame of difference is enough for a bubble to come at another moment, or on one game only, and what is hit by it goes another way.
- One more of that kind: what a mod was told in the middle of an update was the number of that frame or of the one before, by whether it had asked since the last frame. HDmod asks for its music as a picture is drawn, and one PC draws more of them than the other.
- **Called every so often.** What a mod sets with `set_global_interval` had the same fault. Each game counted from when the mod had set it, which is as it is loaded for most, and went on between two floors for as long as that took there. In a simulated room on dev138 one that comes
  every 35 frames was 10 frames apart on two games, on every floor. Spelunky 2.5 has one of that kind, as the logs of its rooms say. What it is for is not known here. The public copies of HDmod have none.
- **A door.** This came up as random evenings were played with the first two. Everything here goes by the time of the run, in frames. If a floor differs a little on one game, or a spelunker stands elsewhere, its party can be through the door some frames before the others' or after them. What was put
  right at that door was where it leads, the seed, and what everybody carries, but not the run's time. So that stayed another one there for the rest of the run, and with it the count, what comes every so often, and all that a hosted mod rolls with `math.random`. In simulated rooms on dev138, with a
  mod that places a few things by chance: every later floor was another one on that game, or the simulation server's game left the run. Without that game everybody had to load the next floor again. Nobody has reported it. But a floor that once came out differently, and nobody knows why, may have been one of these.
- **The pause menu.** This came out of a review of the first three. In a room the world goes on while one player has the pause menu open or has left the game's window: we take the game's flag for that down as each update begins. But the menu raises it by itself, and nobody knows whether it does that before an update
  or in one. If the flag is up as an update ends, the game leaves out ON.GAMEFRAME (read in Overlunky's source). In simulated rooms on dev138, with a menu that raises it in the update, that happened on the game of that player alone: a hosted mod heard of no frame, its count of frames stood, and one that asks at ON.POST_UPDATE
  or in a timer of its own if the game is paused did nothing. What we do in every frame ourselves stood as well, without any mod too, and that is how a spelunker gets through a layer door. After a gap in the line that game did not catch up for as long as the menu was open. Nobody has reported any of it.

### Fixed

- **`get_frame()` says the same number to a hosted mod on every game of a run**, from the way into it on: after a restart, on a floor that is loaded again, for whoever comes in at a door, and on the simulation server's game. It does not go back, but for the two cases under Limits.
- **`get_ms()` stays each game's own, and goes on evenly.** Mods measure with it how long something has lasted, such as HDmod's songs. As a floor was loaded again it had gone on by the whole time of the run at once. It does not any more.
- What a mod is told does not go by when it has asked before.
- All hosted mods of a game have the same count.
- The relay names the number: higher than that of any game in the room, at the start of a run and as a floor is loaded again. If somebody comes in who is further than the others, or less than ten seconds behind them, all of them go past both at that door.
- **What comes every so often comes at the same frames.** On a floor of a run a hosted mod's `set_global_interval` comes whenever `get_frame()` is a multiple of its frames. With an older relay, which names no number for that, it goes by the run's time. One that the mod sets on that floor counts from there, as it would by
  itself.
- **The run's time is the same on every game again behind the next door.** Whoever decides that door says it as well: the simulation server's game, or the relay by the rule that it has for all else there. The count goes along, and `get_ms()` does not jump.
- What a hosted mod rolls on the way to a floor goes by how many screens the run has had, and not by that time any more. So it is the same there, too, before the time has been put right.
- **One player's pause menu keeps nothing any more from the mods on that game, from what we do there in every frame, or from catching up.** The flag is down from the end of the update until all of that has run, the mods' timers among it, and up again before the picture. In the camp and without a room it stands for the menu as
  ever. This needs no relay.
- The mods' count goes on as each update ends, also in one that has no ON.GAMEFRAME. At ON.POST_UPDATE a mod is told the number of that very frame, as by itself. It was that of the frame before if the mod had asked in that update already.
- `desync_log.txt` has a line for each number that the relay names, `clk=` in the `gen[...]` lines of every floor, and `the run's time is 1057 in this room, and was 1037 here: put right` on a game whose time was another one. The relay's log says what it names, and `run's time` where games differ at a door. A line with `the pause menu here` comes once for a floor on which the menu had its flag up as an update ended. That will say how the real game does it.

### Tests

- `tests/test_mod_clock.py` (whole rooms, with a mod that reads both at every callback that it can have, has something come every so often, and rolls at each step of a load), `tests/test_relay_clock.py`, `tests/test_own_pause_menu.py`, and more in the tests of the dice, the timers, the doors and the
  referee. 255 new tests in all. On dev138 220 of them fail.

### Limits

- **What `get_ms()` says at one moment is still another number on each game.** Only differences are the same, and not across a floor that is loaded again or a door behind which the run's time is put right. A mod that does something by `get_ms() % 500` does it at other moments on each.
- As a run begins, as a floor is loaded again, and at some of the doors at which somebody comes in, `get_frame()` goes on by ten seconds or more at once, on every game alike. What a mod had put off by it is due then.
- **It goes back in two cases.** As the simulation server's game comes back into a run, its own count goes to where the others are. And that of a game whose party was the last one through a door goes back by those frames at the next one.
- On the floor on which the run's time came apart it stays so to the end. Nor is it put right by a way to another floor that is no door with a transition behind it, or by a door where nobody answered for 20 seconds. The next door does it then.
- On the screen between two floors what comes every so often goes on, as it would by itself, and the count does not. So the first time on the next floor is early or late by up to as many frames as that screen took. In a simulated room one of 300 frames came once after 90, and once after 389. It is so on every game alike.
- If a mod sets one of those on a floor for one game only, as it may for somebody who has just come in, it is apart from the others' to the end of that floor. And two that it has set for as many frames each, some frames apart, come together from the next floor on.
- While another pause is up as well, as in a boss's scene or in a menu of a mod's own, the flag of one player's pause menu stays where it is. A mod that asks for it there finds it on that game alone.
- What a mod counts by itself and does not set back as a run begins is each game's own. So is `get_global_frame()`, which counts from the start of the game.
- What a mod has set with `set_global_timeout` before a door can come some frames apart behind it, because what is between two floors takes as long as it takes on each PC.
- Whoever comes in at a door has not been on the way there with the others. What a mod rolls on that way for the next floor comes to something else on that game. Found as this was made. It is so since people can come into a run (dev131), and if a floor is another one by it, that player waits for the next door as before.
- Two older faults came up in the review of this build, and are not corrected in it. **Whoever comes into a run under way has no `ON.START`**, because the game has that on the first floor of a run only. So what a mod sets up there is missing on that game until the next run begins. In the public copy of HDmod that is the ghost's
  time, as its source says: it comes after three minutes there, and after two and a half on the others' games. And if a run begins anew while one game is between two floors already and another is not, only the first has `ON.SCREEN` as the new floor is there. A mod that rolls with `math.random` in that, and once more at
  `ON.LEVEL`, comes to something else there. If it builds by it, that floor is loaded again.
- In the camp, in the menus and without a room each game's count is its own.
- Whether the real game's pause menu raises its flag in an update is not known. If it does not, nothing of what is said about it above has ever happened.
- Rollback revision **26**. A PASS from before does not count any more.
- Those of dev134 to dev138, but for this one.

## 2.0.0-dev138

**HDmod's red error between two floors, dice of a mod that hung together, and a run that began after its first floor.** The Lua error that the owner saw with HDmod on the screen after 4-2 was ours. One kind of a hosted mod's callbacks
ran on screens where the game itself never runs it, so HDmod's idol trap went off there. And what a hosted mod chose by chance at one moment of a run said something about what it chose at the next. That may be why Spelunky 2.5 gave them
Olmec every time, but how 2.5 picks its boss is not known here. A third fault came up on the way: in a room a mod heard of the first floor of a run before it heard that the run had begun. All three are corrected for any mod. So are some smaller ones, of games that are late or go back, and of a restart that
somebody presses alone just as a floor has faded in. The relay stays at **1.0.39**. Every game in a room has to have dev138, because a room takes one version only. It has run in simulated games only.

### Evidence

- The owner, on 28 December 2026, after an evening with dev137 (room PVLM, two players): "in terms of hdmod, it seemed to work as intended. as we were playing though to olmec tho, we got a lua error". The picture is of the screen after 4-2:
  `idol.lua:251: sol: cannot set (new_index) into this object: no defined new_index operation on usertype`. And: "When you get to the olmec area, you get a random boss normally. since the update, we have only gotten olmec. could the update be
  related to this, we could have just gotten that lucky". There were no logs. So what follows is from the sources and from simulated games.
- **The error.** Read in Overlunky's source: the game runs a callback for `ON.FRAME` at the end of each update that has moved the level's time, on a floor and on no other screen. With us it ran along with those for `ON.GAMEFRAME`, and the
  game has those in the camp, between two floors, on the death screen and in the arena as well. Read in a public copy of HDmod (December 2023): in such a callback its idol looks if it still lies where it was, and if not, its trap goes off. Between
  two floors the idol's number belongs to something else. So the trap went off there, and what it took for the walls of the temple were none.
- HDmod's own file, hosted in a simulated room of two on dev137, gives the owner's error after a floor of the temple. After one of the jungle it breaks two things that are not its blocks, and after one of the dwelling it sets up a boulder, which nobody would
  notice there. With dev138 it does none of that. The fault is older than this repository (dev86), and it was the same without a room.
- The same step had lost a call. As a floor begins, before it has faded in, the game runs those for `ON.FRAME` once, with the level's time at 1 (or 0, on a floor that opens with a scene). A mod that sets something up at that moment never did it with us.
- **The boss.** 2.5's source could not be had for this. So whatever a mod can choose by was tried with 50 made-up ones that pick one of four: at each event, with `math.random` and with the game's own dice, by another floor to go to and by
  their own memory, with a server's game and without. On dev137 each of them came to different ones from run to run, to the same one on every game, and got to the floor that it had picked. So by none of these ways it is Olmec every time.
- But the choices of one run hung together. In a room a mod's `math.random` gets a new seed at every moment that all games share, and all of those are the run's number with a few bits turned. Our generator (xorshift64*) carried so small a difference
  through as it was. Reckoned over 1,500 runs: what `math.random(2)` or `math.random(4)` came to as a run began said for certain what it would come to at any later moment of that run. For one of 8 or 16 it was right three times out of four, for one
  of 6 more than one time out of three, for one of 10 one time out of four. A mod that picks an area as the run begins, and a boss on the way to a later floor, had one boss to each area in every run.
- Since dev136 this goes for what a mod rolls at `ON.RESET` too, because since then the mods of all games hear of a new run with the same dice. Before that they did not hear of every one, or such a roll came from what was left of the last run. That fits "since the update". It is not
  proven.
- Five more of that kind. What a mod rolled as the first floor of a run was there (at `ON.START`, for one) was the very number that it had rolled at `ON.LOADING` on the way to it. The seeds go by the run's time, and that stands from the way out of one screen until the
  next one has faded in, and between two floors as well. Two hosted mods rolled the same numbers at the same moment. All callbacks of a mod for the same moment of a load began with the same of the game's own dice, in a room and alone: what one of them got with
  a chance of one in ten, all of them got. After `math.randomseed()` without a number, which asks for one by chance, each run had the same rolls. And of `math.randomseed(a, b)` only `a` counted.
- One where the games did not agree: when a later floor is loaded again because it came out differently, each game leaves it at another frame. So what a mod rolled with `math.random` on that way was not the same on all of them.
- **What a mod hears first.** This came up as the first two were checked. The game does not send `ON.START` (a run has begun), `ON.SCREEN`, `ON.LEVEL`, `ON.FRAME` and the like one after the other. At the end of each update it goes once
  through all callbacks of a script, and runs each whose event has come. So a mod hears of a new floor in the order in which it registered its callbacks, and it can count on that: what it sets up as a run begins is there on the first floor.
  In a room each of these events had a turn of its own, so that the order is the same on all games, and `ON.LEVEL` came before `ON.START`. So on the first floor of a run a mod went by what the last run had left, or by what is in its file. That is
  not the same on every game. HDmod has such a case: its ghost comes after 2:30, and it sets that as a run begins. In a simulated room of two it came at 3:00 on the game that had just been started, and at 2:30 on the one that had played
  before. One like it can part two games in any mod.
- Measured with 40 mods made up by chance: in a room on dev137, 14 to 20 of them heard something else, or in another order, than by themselves. How many it is goes by the order in which the game keeps our callbacks, and with up to 9 of the 40 two games of one room differed.
  Without a room it was 10 of 40. With dev138 it is none.
- **After a gap in a line, and after a way back.** The new order has to hold in a game that catches up as well, and in one that goes back to an earlier frame (`mo_rollback.on`). So mods made up by chance were compared there too, a late game with one in step, and one that is
  corrected or has guessed wrong with one that never was. Besides what this build itself had wrong by then, that showed seven small faults of older builds. Only the first two can come without `mo_rollback.on`.
- **A press as a fade ends.** The update in which a floor has faded in is most likely a frame of the world already: a floor begins with its time at 1, and in the logs of dev9 it is at 2 as our gate comes to its first frame. The simulated games did not have
  that, and now they do. Whoever pressed Instant Restart alone in that very update, or chose the options, was a frame ahead of the others then, for the whole floor. That is so in dev136 and dev137, and it takes no mod. Nobody has seen yet how the real game goes about it,
  so both ways are tested.

### Fixed

- **A hosted mod's callbacks for `ON.FRAME` run when the game would run them**: on a floor only, once for each frame that moves its time, and the first one too, as the floor begins.
- **In a room a mod hears all that comes at the end of an update in the order in which it registered its callbacks**, whatever each of them is for. So it is as by itself, and the same on every game. Only a restart (`ON.RESET`) and the way
  out of a screen (`ON.LOADING`) come after the rest there, in this order.
- **What a hosted mod rolls at one moment does not say what it rolls at another**, nor what another mod rolls, or another callback at the same moment. Each step of a load has dice of its own as well. (Where that is still so: see below.) On every game of a room the rolls are the
  same, as before, and now also on the way to a floor that is loaded again.
- `math.randomseed()` gives other rolls each time, the same on every game. `math.randomseed(a, b)` goes by both, and gives back what it went by, as Lua's does.
- `math.random(0)`, very wide ranges, and seeds that no whole number can hold were an error. They work as in Lua, or as a 0.
- A game that catches up after a gap in its line, right at a door, told the mods of the way out before they had heard of the last frame. They hear of both in the usual order. And if a mod or a scene stops the world in one of those frames, they hear of
  that update (`ON.POST_UPDATE`) as on the other games.
- If a game catches up from the very update on in which the world goes on again, after a screen of a mod's own or the ankh's scene, its mods heard of one frame more than those of the others. They hear of as many.
- Instant Restart that one presses alone, or the options, in the very update in which a floor has faded in: that fade is over, and is not put back any more. That game stays in step with the others.
- With `mo_rollback.on`, for hosted mods: after a correction or a wrong guess `ON.POST_UPDATE` came once more for the frame that the game was on. One that came while the game was held left out the callbacks for the frame that it went back to. A timer that the mod had taken away
  again in the frames that were played anew went on running. After a second one, back to a frame that the first had played anew, `set_global_interval` and `set_global_timeout` came a frame late. And a checkpoint that a wrong guess had thrown away was not made anew, so a correction for that
  frame had nothing to go back to.

### Tests

- `tests/test_end_of_an_update.py`, `tests/test_frame_on_floors.py` and `tests/test_mod_dice.py`, 456 new tests in all. On dev137 356 of them fail. The first two have a small engine that goes through a script's callbacks word for word as Overlunky
  does (`tests/update_engine.py`), and some hundred mods made up by chance. Each runs once by itself and once hosted, alone and in a room, with our own callbacks in four different orders, and has to hear the same. The rooms of
  `tests/whole_game.py` go about it in that way now as well, and count their frames as the game does.
- `tests/test_catch_up.py` has the mods made up by chance in a game that catches up, one with a drill, and one that is corrected or has guessed wrong at any moment. In `tests/test_end_of_an_update.py` the game goes through states made up by chance as well, and goes back
  to saves of its own from any of them.
- Whole rooms: a ghost that has to come at the same time for everybody, and a late game where the world goes on again (`tests/test_end_of_an_update.py`), a press in the very update that ends a fade (`tests/test_fades.py`), and a mod that presses by itself where the game comes
  to the way out before anything else (`tests/test_restart_and_mods.py`). In `tests/whole_game.py` the update that ends a fade moves the world.
- An independent reviewer looked at this build twice before it was given out. The third fault above came up there, and so did most of what is said about late games and the press as a fade ends. What this build itself had wrong by then is corrected as well, and each has a
  test: two files of a mod with the same name in different folders had the same dice, and so had one function for two events. In a room `ON.GAMEFRAME` came once too often at the end of each fade. A late game did not tell a mod of the way out of a floor that this mod
  had taken by itself. And a mod could hear of a load that had just been called off.

### Limits

- Nobody has seen either of the two in the real game yet. If 2.5 still gives Olmec every time, it is something else, and then its files are needed.
- It can have been luck. If there are two bosses, all of three runs come to Olmec one time in 8, and if there are four, one time in 64.
- Several callbacks that a mod registers from one and the same line of its code still have the same dice from the game at the same moment. What a mod rolls while it is loaded is the same at every start. Two floors of a run with the same world, level and
  area have the same dice from the game, and so have the two or three times that `ON.LOADING` comes for one floor. With `math.random` only the first two of them are the same, on the way to a run's first floor, because a game can miss one of the two as a run begins. As long as
  the run's time stands, between two floors or because a mod holds it, a mod rolls the same in each of those frames. All of that is as before. Nor does anything of ours see to it that all games have the same of the game's own dice at `ON.PRE_LOAD_SCREEN`.
- Alone, each of a hosted mod's callbacks runs when the game comes to it, as before. That is nearly always the order in which it registered them.
- If another script that is not hosted by us sends the game somewhere, or changes a floor's time, right after ours had its turn, the hosted mods hear of it all the same, once, but not in the order that is said above. The log has a line with `ORDER:` then.
- What a hosted mod gets for `get_frame()` and `get_ms()` is not the same on two games if one of them has played before the room was opened, or some frames more of the last run. A mod that does something at every 35th frame, as HDmod does with its
  bubbles of acid, does it at another moment on each. That is as before too. It takes a new relay, and is not in this build.
- A mod that asks for updates by itself (`update_state`) hears of some things in another order in a room than by itself. That is so in fewer cases than before. And one that presses Instant Restart by itself and holds the world in the same moment has one frame less for some of its
  callbacks, on that game only. No such mod is known.
- Rollback revision **25**. A PASS from before does not count any more.
- Those of dev134 to dev137.

## 2.0.0-dev137

**HDmod's first time in the camp, and its Olmec.** Two faults that the owner saw as they played HDmod together. After its tutorial and after real runs, the camp still began as if everybody played the mod for the first time, with the journal
on the ground. And Olmec was in his second phase from the start, and there twice. Both were faults of ours, and what is done about them goes for any mod. The relay stays at **1.0.39**. Every game in a room has to have dev137, because a room takes
one version only. It has run in simulated games only.

### Evidence

- The owner, on 28 December 2026: "When you go back to the camp, the journal still spawns as if its your first time playing but you still get some save progression, you can see the camp changed and the journal has entries in it." And "olmec in
  hdmod spawned in the second phase, we could also see 2 of them glitched out". There were no logs. So what follows is from the sources and from simulated games.
- **The camp.** The game keeps how far somebody's first time is in their save, in `savegame.tutorial_state`: the journal is taken (1), the key is there (2), the camp's main exit is unlocked (3), somebody has gone through it (4). HDmod's
  own beginning, with the story journal and the locked doors, is on for as long as that is 2 or less. In a room nobody unlocks that door and goes through it. It asks everybody if they are ready, and the run begins on every game at
  once. So the game never came to the end of it.
- There was something for that in HDmod alone since dev64. It did nothing if somebody had left the journal on the ground. And it changed only what the room's host had lent to everybody. Since dev133 each guest has their own save back after
  a run, so for a guest it was lost every time. The entries in the journal are another matter: the game counts those in each player's own save as they play. That is how somebody had both, a journal with entries in it and a first time in
  the camp.
- Dev64's entry below says that a log had `tutorial=2` after a full run. Read again, that number is most likely the one that HDmod has for "this is the tutorial", which is 2 as well. So nobody had seen yet how far it really was. The log says it now.
- In simulated rooms of three on dev136, with a made-up mod that goes by that number as HDmod does: after the tutorial and a real run the camp was a first one again for everybody, wherever between 0 and 2 the number was. (Dev64's
  way knew HDmod only.)
- **Olmec.** Read in two public copies of HDmod (June and December 2023): it tells the game once that Olmec stays in his first phase, in its callback for the game's first screen, the logo. Read in Playlunky's source: a mod that is marked as unsafe, as ours
  is, is off at every start of the game until the player ticks it in the main menu. By then the logo is long over. So nothing that a hosted mod does there was ever done, in a room or alone. And read in Overlunky's: the game has Olmec go
  into his second phase below a height of 100. HDmod has him at 99.5 as the level begins and at 98.5 after the opening scene. So he was in it from the first moment on, open and flying, and HDmod's fight is made for the first one only.
- **That there were two of him** is most likely the same fault. For the opening scene the game has a figure of its own of him, beside the real one (read in Overlunky's source too). With the real one open and flying already, both are there
  to be seen. That is not proven. HDmod's level has one of him only, and nothing of ours makes another or touches that scene.
- HDmod does two more things in its callbacks for the logo: it frees the camera in its camp, and looks up which characters are unlocked already.

### Fixed

- **The first time in the camp is over once a run begins through its main exit**, as in the game itself. That goes for what the run is played on, on every game, and for the own save of everybody who is in that run. For whoever comes in
  at a later door it is over once they are really in it: after another door, or after 20 seconds on that floor. If it does not work out with them before that, theirs is as it was. A run through another door of the camp, such as the
  one to HDmod's tutorial or a shortcut, does not end it. That does not do it in the game either. Whoever is in the camp while the others play keeps theirs as it is.
- **Whoever is in that half state now** is out of it after the next run through the main exit. Nothing has to be deleted.
- **The first real run after the tutorial began twice** where dev64's way worked, because the room's host had come to something new with it. It begins once.
- **What a hosted mod does at the game's first screen is done** as Modded Online starts, once: after the mods have got what they had saved, and before they hear of the main menu, as it would have been. Where such a callback sends the game
  does not count, because a mod that skips the intro would take the player out of the main menu.
- `desync_log.txt` has how far the first time is in every camp of a room (`camp doors hooked: ... | prologue at 4 of 4`), when a run has ended it, and which mods had something to do at the first screen.

### Tests

- `tests/test_prologue_ends.py` and `tests/test_late_start.py`, 204 new tests in all with the one in `tests/test_camp_doors.py`. On dev136 168 of them fail. The random evenings of `tests/party.py` have players who are somewhere in their
  first time, and three doors in the camp.
- An independent reviewer looked for faults in both changes before this build was given out, and found five. Three are corrected: a guest who closed the game after a real run without a death had their own save taken for somebody else's at the next
  start, and SYNC SAVE DATA refused it. A try to come into a run that did not work out ended their first time all the same. And two lines in the log said more than was so. The other two are below: a first real run that
  begins twice, and what a mod looks up at the logo.
- It looked once more at how those three had been corrected, and found four more. Whoever had come in at a door and was out of the run again some floors later had their first time back. After a real run without a death, what a guest reached in an evening alone
  made their own save look like somebody else's again. A try to come in still ended the first time if the game was closed in that load, the room was left, or the others began another run without them. And whoever began anew
  with another save right after such a run had the first time over in that one too. The first three are corrected, and so is the fourth if they delete the old one (see below). Each has tests that fail without that.
- Its third look, at what had been done about those four, found one rare case more. Somebody has closed the game after a real run without a death. Some evening later they reach by themselves just what the host of that one had, and the game is closed
  before it has counted that run. Then they lost it at the next start. That is corrected. It also named a condition in the code that no test needed. There is one now.

### Limits

- Nobody has seen either of the two in the real game yet, and why there were two of Olmec is reckoned only.
- Whoever leaves out the tutorial and begins a real run at once is over their first time too. By themselves they could not, because the door is locked. In a room it was never locked. HDmod's door to its tutorial stays in the camp.
- The camp in a room is the room host's, and what is reached there is the host's alone, as since dev133. A guest has their own camp again once they have left.
- The game writes it into the player's file as it writes everything else, which is on the death screen as far as is known. If the host's game is closed before that, their next run ends it once more. A guest's is noted, and comes back at the
  next start.
- Whoever comes in at a door and plays on their own progress there is over their first time at once, also if it does not work out with them. That is so if nobody has anything to share, or if the room is theirs and they are back after a crash.
- Whoever puts another save in the place of the one here by hand, right after a real run without a death, has the first time over in that one too. If they delete it instead, they have not.
- If what a mod saves by itself goes by how far the first time is, its first real run begins twice, that one time. The others have to be on what the host's mod has come to with it.
- What a mod does during the intro, the prologue and the title is not done. Those are scenes, and what a mod changes there is gone with them. The log names mods that have something for them. A mod that waits for the logo in another way than
  by `ON.LOGO` still hears nothing.
- What a mod does at the logo it does on the player's own progress, and not again as the room host's comes. If it looks up there what is unlocked and builds its levels by that, somebody else's levels are not the host's. HDmod does look that up there,
  and again for each level (the same two copies), so it is right. No mod is known with which it would not be.
- Rollback revision **24**. A PASS from before does not count any more.
- Those of dev134 to dev136.

## 2.0.0-dev136

**A mod's own journal, and a mod's own menus.** HDmod's tutorial opens a journal of its own on every floor, and the game closed as it did, also for somebody who plays alone. Now a hosted mod can put as many
pages into the journal as it likes. Two more things about screens that a mod shows of its own: a menu that everybody operates together picks the same on every game, and the simulation server's game is no longer held by a
book that nobody there can close. Of an Instant Restart either the mods of all games hear, or none. And one player's line that becomes slow no longer makes everybody slow. That last one is in the relay, so this comes with relay **1.0.39** (1.0.35 is still
the oldest that will do). Every game in a room has to have dev136. It has run in simulated games only, like the eight builds before it.

### Evidence

- The owner, on 27 December 2026: HDmod's opening tutorial opens its journal several times, and with Modded Online the game closes then, "even if it's in single player". That was known since dev55 (HANDOFF.md, section 2). There
  was a way around it, a file in the pack's folder by the name of `mo_nojournalpages.on`. Nobody who only plays could know of that, and in the camp it left out 12 of HDmod's 20 pages.
- What was measured in the real game then: the game builds 8 pages for the story, and HDmod returns a list of 20. Hosted, each longer list closed it, those of 12 and those of 20, in the camp and in the
  tutorial. None of 8 did. (HDmod run by Playlunky itself gets away with 20.)
- Read in Overlunky's source: it empties the game's own list of pages and puts the mod's into it, one after the other (`on_open_journal_chapter`). With more of them than before that list has to move in memory. Overlunky does that with an
  allocator that by its own comment crashes in lists which the game itself has made. That fits everything that was measured. It is not proven, and it does not explain why the mod gets away with it when it is not hosted.
- A made-up journal that counts as the real one did, and "closes" if its list has to grow: 144 of 200 random stories of a mod with pages of its own closed it on dev134. None of 4,900 closes it now, and each of them looks
  the same, picture by picture, as in a game that takes a list of any length.
- Found on the way, in simulated rooms. In 7 of 12 random runs with menus that are for all, two games of dev134 picked different things. In none of 400 of this build. A server's game with a mod's book open held the players for 20
  seconds at every door. And one player's Instant Restart that the others did not go along with put a mod on that game into a run of its own: the next floor was not the others' any more.
- Read in a public copy of HDmod (June 2023): it has an order of levels of its own. It sends every load that begins on its 1-4 to 2-1, and in its tutorial each one to the next part of that, unless the game's flag for a restart is up. In a room
  that flag was down by then. On dev134 a made-up mod with such an order went to its next level where the room had begun a run at 1-1, or had a floor loaded again.
- A line that became slower bit by bit, two simulated players, 64 kinds of lines: in 16 of them everybody played fewer than 58 of the 60 frames in a second for good, 52 in the worst. In 12 of those it was the player with the good line who was told to
  hold back. With this relay it is one of them, for about three seconds, and with three players none.
- One whose way there takes now longer and now shorter, in simulated rooms with two players, 72 kinds of lines: on dev135 everybody played fewer than 58 frames a second for good in 17 of them, and 49 in the worst. Now it is in 10, and none below 54.
- Read in Overlunky's source: the game holds the world by a pause from the start of a load on, and takes that down by itself as the screen has faded in. An Instant Restart that comes to nothing was taken back by cutting off every fade for half a
  second, that of a floor which had just been loaded too. In simulated games that go by the source, that player's game stood there for good from then on, and the others waited for it. Every version so far had this. Nobody has reported it.

### Fixed

- **A mod's own pages in the journal.** The game never gets more of them than it has built. It gets a window onto the mod's list, with the page in it that is being opened, and as the reader comes to its end, the pages that are there get
  the numbers of the next ones. The mod counts in its own numbers and notices nothing. That goes for every chapter and every hosted mod, and needs no file: `mo_nojournalpages.on` can be deleted. (With the word `restore` in it the game still
  keeps its own pages, to compare.)
- **A press in a mod's menu could get lost on one game.** A level-up screen and the like is operated by everybody together: each press goes to all games in one order. A game on which that menu was not open yet dropped it, and picked something
  else than the others. That took no more than some frames between two players, and the simulation server's game can be seconds behind. Now a press says for which run, floor and menu it is, and waits until that one is there.
  It waits as well in the game of somebody who is just coming into the run and has not got all of it yet.
- **A press right after such a menu has opened.** Mods do without it for a second or so, and so every game waits for that long. But one that stood still for three seconds just then, or drew 20 pictures in a second or 144, waited for something else than
  the mod did. It took the press too early, and picked something else than the others. Now it goes by the pictures and the updates that it has had since, and not by the clock.
- **Whoever looked at such a menu for 20 seconds** picked on their own from then on, for the rest of the session, and so did whoever pressed something while the line was gone for 4 seconds. Now a menu goes back to a player's own pad only
  if something was tried in vain in it, and that menu alone.
- **The simulation server's game in a mod's book.** At the start of a floor a tutorial opens the journal for each player to read and close. Nobody sits at the server's game, so it stood there for good, and the players waited for 20 seconds at every
  door until it was taken out of the run. Now it closes the book by itself. If something else of a mod stands open there for 5 seconds after all players have gone on, it steps out at once, and comes back at a later floor.
- **A mod's book between two floors.** In a room we closed any journal that was open on a transition, because one can be left over from the death screen. So a mod's own was gone before anybody could read it. Now it stays.
- **A mod's book that is closed as the game is on its way somewhere else.** HDmod lets the floor fade in as the player closes its journal. If the room had just begun the run again, or that player was on their way to the camp, this was written over the way
  there, on that game alone. They began the new run on the old floor, or stood on it for good, in no run. Now that way goes on, whatever a script does to its fade. And a game that stood still for three seconds just then took the flag of our own
  warp for an Instant Restart. How long the way there takes does not matter any more.
- **An Instant Restart that the others do not go along with.** The mods of whoever pressed it had heard of it before it was taken back, and many begin their run anew then. From there on that game could build other floors. Now no mod hears of a
  press that comes to nothing. That goes for one that a mod makes with a button of its own as well.
- **Instant Restart pressed while a screen fades in** no longer stops that game for good. What was going on before a press that comes to nothing goes on: the fade from where it was, the way through a door, a mod's book that somebody closes in that
  moment.
- **Instant Restart pressed just before the party goes somewhere by itself.** For half a second after a press that comes to nothing, every fade was taken for the restart's own and called off, but for the one through a door. So whoever had pressed it just
  before a mod took the party to another floor stayed behind, and that floor was loaded again for everybody, twice. Whoever pressed it just before the party won the game stood on the last floor alone. Now only a way to 1-1 or to the place where the run
  began counts as the restart's.
- **The options, chosen from the pause menu in the middle of a run**, stay shut as before. But whoever chose them just as the party went through a door stayed behind on the old floor, and while a floor faded in their game stood
  still for good. Now they go along.
- **An Instant Restart that they do go along with.** Only the mods of those who had pressed it heard that a run begins, each at their own press, and those of the simulation server's game never did. Now the mods of every game hear of it once, at the
  same point, and roll the same dice there. Where the run begins is still for the room to say.
- **A mod with an order of levels of its own**, such as HDmod. With it an Instant Restart from 1-4 led to 2-1, and one in the tutorial to its next part. So did a floor that the room had loaded again. Now the flag for a restart is up whenever the
  mods hear of the load that a run begins with, as it is alone. Any other load that the room asks for leads where the room has it, unless the player ends their adventure or leaves for the main menu as it begins.
- **One player's line that becomes slow.** A game plays a frame when it has everybody's input for it. If one line has become longer than the delay that the run was begun with, the others wait for a frame here and a frame there. The relay is to notice
  that and to have that game hold back. But it went by the time between two packets, and a game that waits goes on sending. So it noticed nothing, or took the wrong one for it. Now it goes by the frames that were played. And where a line is longer than that
  delay for good, everybody waited for 0.2 seconds every four seconds. That is gone too.
- **One player's line that shakes.** Some of its packets come in time and some do not, so its shortest way fits in that delay and its longest does not. The relay went by the shortest one only. Now that player's game holds back as well, once somebody has
  waited for six of its frames in a second or more, in six of the last ten seconds.
- **Whoever ended their adventure as a run faded out of the camp** was taken to be pressing Instant Restart. They read twice that they are in the next run, asked for one that nobody wanted, and did not get to the camp. Now they do.
- **Instant Restart pressed as a game without a line goes back to the camp** led to a floor of that player's own, and the room had them in the lobby once the line was back. Now they get to the camp, and come in at the next door.
- **Our own callbacks always run in the order that we have registered them in.** The engine goes by a table of numbers. With many mods (from about 180 callbacks on) our last three could come first there, with up to one list of mods in twelve. In simulated
  rooms nobody could come into a run that was under way then. Nobody has reported that. It was found by reading.
- **A book is told from a menu** by who has opened the journal: a hosted mod, with its pause or some frames before or after it. What a player opened by themselves does not count.

### Tests

- `tests/test_custom_journal.py` with a journal of its own (`tests/journal_engine.py`), and `tests/test_menu_of_a_mod.py`, `tests/test_book_of_a_mod.py`, `tests/test_restart_and_mods.py` and `tests/test_fades.py`, which play whole games in a room. More in
  `tests/test_late_inputs.py`, `tests/test_late_player.py`, `tests/test_ordered_passes.py`, `tests/test_joins.py` and `tests/test_who_is_waited_for.py`. 1,720 new tests in all.
- The simulated games hold the world while a screen fades, as the real one does. Until dev135 they did not, so no test could see what a fade that is cut off does.
- The mod in the simulated rooms is hosted as in the real pack now, and `Game.LATE_FIRST`, `BACKWARDS` and `MIXED` give the engine another order of callbacks.

### Limits

- **Nobody has seen yet that the game takes other numbers on the pages of a journal that stands still.** That is needed where somebody reads on past the window, as in HDmod's 20 pages in the camp. The floors of its tutorial do without: that the game
  takes another page number right after the journal opens was confirmed in the real game with dev62. At worst wrong pages are shown.
- A list with some of the game's own pages in it, such as two more in the bestiary, ends where the game's own does when somebody turns the pages. What the mod has added after that is there only if the mod opens it directly. A list with an odd
  number of pages gets an empty one at its end. A mod that looks how many pages the journal has (`#journal_ui.pages`) reads how many the window has.
- A menu that opens in the same picture in which the last one closes counts as one with that. One that only answers to two buttons at once, or to a button held for long, goes back to the player's own pad after 20 seconds. If a mod reads each player's
  own buttons in a menu, only that player can operate it. And if a mod opens its menus as it draws, they come later on a machine that draws 15 pictures in a second. Two thirds of a second later, and they count as other ones than those of the others.
- Whoever presses Quick Restart on the death screen: their mods hear of it at once, and again with the run. A mod that counts its restarts counts one more there. The time that the real game takes from our warp to the load is not known.
  The mods are told in either case.
- Whoever's line shakes and is told to hold back waits for 0.2 to 0.3 seconds until what they press is there, and not for 0.1 to 0.2. So it is done only where that line costs everybody a tenth of their speed. One that costs three to five frames a second is
  left as it is.
- What was seen of HDmod's book in the real game (dev62) fits a fade that stands still behind it, and that is how the simulated games have it. If the fade goes on there, a run that begins again while somebody reads has its first floor loaded once more as they
  close the book. (Tried in simulated games. After that everybody plays on together.)
- Whoever has waited in the camp comes into a run from there, and those who were in the last one come from its floor. A mod that goes by that, and not by the game's flag for a restart, can build another floor for the first. It was so before, and no real mod
  is known to do it.
- Rollback revision **23**. A PASS from before does not count any more.
- Those of dev134 and dev135.

## 2.0.0-dev135

**A mod that did not run, however often the game was started again.** Modded Online took each file of it that hands nothing back for one that is not there, so the mod stopped as it was loaded. It would not have had
its pictures and sounds either, because it keeps them in folders of its own. Both were faults of ours, and any mod can be built like that. The relay stays at **1.0.38**. Every game in a room has to have dev135,
because a room takes one version only.

### Evidence

- The owner's screenshot of dev134. The mod is ticked, and the menu says: "does not run yet. Restart the game. If that does not help, install it again". Neither could ever help.
- In simulated games dev134 stops that mod at the sixth of its files. For a file that returns nothing the engine's `require` gives `true`, by Lua's own rule, and ours gave nil. Nil is what a file gives that is not there, and the mod
  looks at that. Read in Overlunky's source.
- What the game gets for a picture of a script is what Playlunky has made of it for the pack whose script asks, and for a hosted mod that is ours. Only a mod's folders `Data`, `res` and `soundbank` ever came into it. Read in
  Playlunky's source.
- That mod brings tests of its own, which play it in stand-ins for the game. More than 400 of them were run with the mod hosted by this build. What passes without us passes with us, but for one that weighs the memory (see
  Limits). It found the last fault below.
- What the setup does on the disk was also run with Windows' own commands, in Wine: more than 450 pictures and 60 level files in about four seconds, an update of them, one of two mods unticked, and undo.

### Fixed

- **`require` goes by the engine's rules** now, all of them: `true` for a file that returns nothing, a file next to the one that asks before one in the mod's folder, `init.lua` for a folder, a `.lua` at the end of a name, the names
  of Lua's libraries, and the game's folder for a mod that says it is unsafe.
- **Pictures from any folder of a mod.** They are linked into a folder of ours, each mod's apart, and the game is told that path. So the first start after the tick, or after this update, asks for a restart, and the one after that takes
  longer, because Playlunky converts them once. Several mods with pictures can be ticked at a time now, as long as only one of them has a folder `Data`, `res` or `soundbank`.
- **Sounds, banks, images and whatever else a mod opens by its path** come from the mod's own folder. `io.open_mod("main.lua")` was our main.lua until now. What two mods write down with `io.open_data` has a folder for
  each, too. And text that a mod turns into a function (`load`, `loadfile`, `dofile`) runs among the mod's globals and not among ours.
- **An update of a ticked mod.** The new scripts met the pictures, sounds and levels of the version before, until somebody took the tick away and set it again. With other levels than the other player has, two games build
  different floors. Now it is noticed at the next start, and the game asks for one more restart.
- **The menu says what is wrong.** If a mod stops with an error as it is loaded, the bottom line has the error, `modded_online_boot.log` too, and a room that plays this mod says so instead of "Restart the game".
- **A list that never ended.** Each callback and timer that a hosted mod has ever registered stayed in a list of ours. With a mod that sets a timer in every frame that came to about 30 MB an hour.

### Tests

- 43 new ones, most of them on a PC in small with mods, Windows' commands and Playlunky's converter (`tests/mods_pc.py`). On dev134 34 of them fail.

### Limits

- It has not run in the real game yet, and not in a room with two players.
- What a mod reads straight from a PC's keyboard, controllers or mouse (`get_io`, `mouse_position`) happens on that one game only. That is nothing new. In a room what somebody does with it is missing on the others' games.
- An update that changes a file within one minute and leaves its size as it was is not noticed. Take the tick away and set it again.
- A picture whose name has letters from outside of the PC's own alphabet may stay where it is. The setup says so in the log.
- If one of two ticked mods with pictures is unticked, Playlunky converts those of the other one again at the next start.
- A mod that has pictures to put over the game's own (`image_map` in its `mod_info.json`) still needs them in `Data` or `res`.
- Of each callback and timer that a mod registers a number stays, so that the mod can only take back its own. With a timer in every frame that is about 6 MB an hour.

## 2.0.0-dev134

**What simulated people still found in dev133.** Eight repairs. Three of them are in the relay, so this comes with relay **1.0.38** (1.0.35 is still the oldest that will do). Every game in a room has to have
dev134, because a room takes one version only. It has run in simulated rooms only, like the six builds before it.

### Evidence

- Dev133 was played on after it was out, in 11,575 random stories: evenings of up to four people who come, leave, crash and are back, half of them with machines that are too slow and lines that are gone
  for up to 45 seconds, and stories about starts, restarts, progress and saves. Two went wrong. They are the first two faults below.
- 1,143 evenings with more of one thing in them (coming and going, restarts, slow machines and lost lines, the server's game) found the third.
- A review of how rooms and runs begin and end played about 280 evenings of its own, through the menus as people do. It found the last five, and more of the third.
- Each of them is a test that failed before. After that came 1,744 more evenings of all these kinds, 533 of them on the final code, and 36 batches of whole games with much coming and going. None went
  wrong by a fault of the mod.

### Fixed

- **A run with nobody in it.** Somebody came into a public room while the others played, and the others left. Whoever was there now pressed Quick Restart in the camp, without having gone through a door
  there before. The run began without them, so with nobody in it, and it never ended. From then on they read "A run is on. You're in the next one", and so did everybody who came into that room later. Now whoever
  asks for a run plays in it. By its code today's public version (2.0.0-dev86) has this fault too. The same could happen where the start waited for a simulation server's game, and whoever had asked for it left
  meanwhile.
- **Whoever had left a run twice had to wait for the next one.** End Adventure is how somebody who has died comes back at the next door. The relay counted that as one of two tries to come in, although it had worked
  out. After the second time they read "You're in the next one", for as long as the others played on. Since dev131.
- **Somebody leaves just as everybody loads a floor again**, because it came out different. A machine that was slow to load it heard of that before its first frame there, and the others after it. So one game
  counted a player less, their things lay there some frames earlier and a little higher, and the floor after that was another one on that game. It takes all three at once. That was one of the limits of dev133.
  And whoever left a moment before that, or in the transition: one game had dropped their bag on the old floor already, and another one dropped it on the new one. So it was there on some games only, until the relay
  put that right some seconds later. Now it lies on the new floor on every game. If somebody had taken it on the old one, they have what was in it.
- **The next room after one without a run.** Everybody was still in the camp when the relay was started again, or their line was gone for too long. The next HOST, JOIN or START QUEUE had no character select, and three
  seconds later the game said "Left the online session". And whoever had been ready in that public room was ready in the next one, while they were still in the main menu.
- **At the door of the camp just as the others die.** For some seconds nobody knows if the run is over. All that time the game took the door for a new one on every frame, so a button that was held counted
  each time: ready, not ready, ready. If it ended with "not ready", everybody waited for that player.
- **A restart that was still open in the room before.** Somebody asked for a run that had to wait for the server's game, went to the main menu and into another room, and there it began, with nobody else in it. It takes a relay on the
  same PC. That one answers before the next frame, so the game never saw itself without a room, which is when it gives such things up. In the same way somebody who had just died read "Run over" in a room that had no run yet.
- **One lost datagram, and somebody played as Ana.** In a public room only one message says whom somebody new has picked, until they go through a door. If that was lost, and they pressed Quick Restart in the camp first, they
  were the default character, on every game. Now the relay says in the lobby whom it has for each player, and a game that reads something else there says it again.
- **Two messages that were not true.** Where nobody can come in at a door, because one of the games has that switched off, whoever came into a public room read "You're in the next one". They were not, until they went
  through a door of the camp. And whoever was ready at a shortcut as the others restarted read that the server is out of date.

### Tests

- Every test that plays whole games looks at its end whether a run is on that nobody is in, and the random evenings do so all the time.
- 66 new ones.

### Limits

- Those of dev133 but for the one above.
- If a dead player's game says by itself that everybody is dead, less than 20 seconds after it has come in at a door, that one counts as a try. Otherwise a game on which something is wrong could come in for ever.

## 2.0.0-dev133

**Players need nothing but the mod, and the relay lives on the Ubuntu machine.** Last of six steps. The game talks to the relay by itself. Until now a Python program on each
player's PC did that, so everybody had to install Python. The relay is a service with an installer: it starts with the machine, and again if it ever ends. A tool makes
the archive that players get, and in such a build nothing works that is only for tests. What a player has reached is safe now, in the mods and in the game itself: it could be
lost in several ways, in the public version too. This comes with relay **1.0.37** (1.0.35 is the oldest that will do), and every game in a room has to have dev133. The
game's side has run in simulated rooms only. The installer has run on real Ubuntu systems, though not on the owner's.

### Evidence

- Overlunky has a socket for scripts that sends and hears (`UdpServer`) since Playlunky 0.18.0. Read in its source, with what it does when a line is dead, a port is
  taken, or a router is in between. A stand-in that does the same is in the tests, and all simulated rooms run on it now.
- **The installer** has been played through on Ubuntu 20.04, 22.04 and 24.04, each time with 69 checks: the first installation, an older relay that still has the port, an
  update while somebody plays, a new version that does not start, going back, a relay that is killed or hangs, and taking it off again. A restart of the machine was tried
  on its own on all three. 94 more checks (86 on 24.04, which has no cron there) are about a machine where somebody had a relay before: started by cron or by a script, which may
  start it again whenever it ends, from another folder, or as a service of the same name.
- **Linux and the Steam Deck.** Setting up a mod with files of its own had never worked there: Proton has only a stand-in for PowerShell that does nothing. Under Wine 9 all 606
  files of a mod are set up now, as links and not as copies.
- **Lost progress** was found by reading, and each case is a test that failed before. They play on simulated PCs with many starts of the game, a disk that can be full, files that are in use,
  and a kill after any single change of the disk. Many thousand random stories of ticks, starts, evenings in rooms and hours without Modded Online came after that, and some thousand
  evenings of up to four people who come, leave, crash and are back. They found ten more cases that nobody had thought of. In some of these evenings there are machines that are too slow
  for the game, and lines that are gone for up to 45 seconds.
- A room of four in a run makes about 0.9 GB of traffic in an hour at the relay, a room of two 0.25 GB. Measured, headers included.
- The archive for players has 43 files and 0.7 MB. The tests load the whole mod out of it.

### Added

- **A connection of the game's own.** No Python, no second program in the Task Manager, no waiting for one to start. If nothing comes back the player reads why, when the system
  says why: a firewall, no network, no server there. `modded_online_connect.log` has a line for each connection.
- **`server/install.sh` and `server/modded-online.service`.** `sudo bash server/install.sh` on Ubuntu or Debian puts the relay there, updates it, and goes back (`--back`) or takes it off
  (`--remove`). It tries a new version on another port before the old one makes room. `systemctl status modded-online` says how many are playing.
- **[HOSTING.md](HOSTING.md)**: running a relay, from the first copy to "nobody can connect", and on one's own PC.
- **`tools/release.py`** makes the archive for players out of a list of files, with a plain version such as `2.0.0`. It uploads nothing.
- TESTING.md has a list of all switch files at its end, and how to test alone.
- **The menu says what is wrong with somebody's mods**, in its bottom line as it opens: a mod that runs by itself and not under Modded Online, a second Modded Online, two
  mods with files of their own, or one that is ticked and does not run. Until now nothing on the screen did.
- An address can have its port behind it: `relay.example.org:26100`.

### Changed

- **A released build has no test switches.** `mo_part.on` and all the others that make a fault, take a repair from the room or play by other rules do nothing there, and
  TEST PLAYERS is not in its settings. What is left puts more into the log or helps a player's own screen. Test builds like this one have them all.
- **README.md is for players now**, and says what to tick and where. What it had for developers is in SERVER_MODE.md, TESTING.md and HOSTING.md.
- The mod is called *Modded Online* in Playlunky's panel, without the words after it. Nothing is kept under that name.
- The question about sending logs says what is in them: the names of the players in the room and the list of mods. It said that nothing personal is shared.
- Python is still needed for a relay on one's own PC (HOST with `127.0.0.1`), for TEST PLAYERS, and with a Playlunky before 0.18.0, where it goes on as before.
  `"useBridge": true` in `config.json` brings the old way back anywhere.
- **If a room has other mods, the menu says what to do**: tick it, restart, install it, or that the host has to. It told everybody to switch the mod on in
  `load_order.txt`, and then it runs by itself, which no room takes either. A long message goes into several lines now, where it had been made so small that nobody could
  read it.
- **What was reached in a mod without Modded Online counts here now.** The mod goes on from that, if nothing was played here since the last SYNC SAVE DATA and the mod was not
  updated since. Else it goes on from here. Evenings in somebody else's room do not count, because everybody plays on the host's progress there. The game may ask for one more
  start, because it has read the older save already. SYNC SAVE DATA is still what brings progress
  from here into the mod's own folder. What is written over is kept in Modded Online's folder (`.mo_older`).
- The notice about a restart asks to close the game from the main menu, because only there the save of the next mod is ready for the game.
- **Whose progress counts in a room.** Everybody still plays on that of whoever has opened it. It is in the memory of the others' games only, and never in a file on their PCs. Now it
  goes out anew before every run, an Instant Restart included and whoever asks for it. So what the host has reached or bought in between counts for everybody. A run begins a moment later for
  that: a third of a second with a save of 24 kB, one second with 100 kB. If it takes longer than one and a half, whoever asked reads why. If whoever opened the room leaves, the next
  one's own counts from the next run on. After a crash the others stay on it for two minutes, and whoever opened the room has it again as soon as they are back, however long that takes.
- The relay starts no run for a game that has not heard yet who has come or left. It tells it, and the game asks again. So nobody is in a run without the host's progress because they came at
  that very moment.
- The relay writes who was playing when it is told to stop.
- Today's public version (2.0.0-dev86) plays on this relay. It asks its players to update the server whenever that has another number than its own, so it is told the number it
  expects.
- `server_version.py` says what to do if the relay over there is older, and that a newer one is fine. It told everybody to copy the folder and start the relay again.
- `server/probe.py` is gone. It tried the old way, with a fixed port on the player's PC. `server_version.py` asks the relay as the game does now, from a port of its own.

### Fixed

- **What somebody had reached in a mod under Modded Online was deleted** as soon as they ticked another mod or took a tick away, and for a mod without files of its own at
  every start of the game. Two ticked mods wrote over each other's, and SYNC SAVE DATA gave every ticked mod the same files, the ones of another mod too. Now each mod has
  its own in Modded Online's folder, whatever is ticked. Today's public version (2.0.0-dev86) has this fault and the next three as well.
- **After a death in somebody's room a player's own Spelunky save had the unlocks of the room's host.** They were in the game's memory until the player left, and the game writes
  its save as the death screen begins. Now they are in there from the camp to the end of a level only, and go at once if somebody takes away Modded Online's own tick there.
- **Somebody who had never saved in a mod could go home from their first evening in a room with the host's progress in it.** There are mods that take an empty text for no news,
  as the example in Overlunky's own source does. They stayed on the host's when the player left, and wrote that down.
- **Two games in a room could be on two different ones.** The host's progress was sent once, as somebody came. What the host then reached or bought in a mod was missing on the others, and
  a mod that goes by it built other floors there. After a crash of the host's game the room went on with somebody else's. Whatever makes two games differ in this now ends with the next run:
  a purchase in the camp while the others look at the death screen, something reached on one game only, a message that was lost.
- **Characters, shortcuts and wins that somebody reached without Modded Online were set back** at its next start, if the game had been closed in somebody's room before. Now only what
  is less than it was comes back.
- **The save of one mod could go over that of the next, or over the player's own**, if the game wrote it between a change of the ticks and the restart.
- **Quick Restart pressed twice could throw away the run that had just begun**, and so could two players who pressed it half a second apart. Everybody stood still for about four seconds
  then and began once more.
- **A game that was closed on the death screen, or crashed as that came up, kept the others from the next run.** They stood still on its first floor for 20 seconds, or pressed Quick Restart
  for a whole minute, and nothing said why. Now one press is enough. If it was the host's, the run begins once that game is out of the room, 15 seconds after it was closed at most, and a line says what
  it waits for. If it was somebody else's, the run begins at once, and everybody stands still for 8 seconds. After a crash in that load it is 22 seconds. A restart that gets no answer says so as well.
- **So did a game that had closed as it came in at a door**: it was in the next run, and the others stood at the start of that for up to 41 seconds. A run begins now without whoever has not been heard for
  8 seconds and has not said that they load something. They come in at a door when they are back, and need not do anything for it.
- **A game that had crashed and was started again could find its own room full, or be somebody new in it.** Its first hello was lost on the way, or was overtaken by the heartbeat right behind it. The relay took that heartbeat for a word
  from the game that had crashed, so the player's place was not free until that one had timed out, up to a minute later. Since dev131, and in the relay alone.
- **Whoever came into a run at the second try could be out of it again for the floor of the first one**, on which their game had built something else. It took somebody else who left the run while they were on
  that next floor. It was the last of their tries, so they had to wait for the next run. Since dev131, and in the relay alone.
- **Whoever got back into the room on the death screen while the others played** saw nothing of it and stood there until they pressed something. Now they read that a run is on and when they come in, and their
  game goes to the camp for that. Whoever comes into the camp of a room with a run on reads it too.
- **The camp's door could lead somebody into a run of their own although they were in the room.** Their connection had been gone for more than half a minute, they had started something by themselves meanwhile, and were in the
  camp again before the connection was back. If it was the host, the others could not begin until the host had left that camp once more. Since dev131.
- **A message that was overtaken on the way could end a run for everybody.** What says who is in the room, sent right before a start and there right after it, said that no run was on. That game believed it
  three seconds later, and took the others' run with it. Every version so far had this. Nobody has reported it, and it needs two packets that change places.
- **A restart that came through as the next floor was loading could stop everybody.** A game goes to the new run once that load is over. If its player pressed Quick Restart once more as the floor faded in,
  or if the machine plays faster than it draws, it took that floor for the first one of the new run, for a single frame. From then on it was a screen ahead of the others. All stood still until the floor
  was loaded again, and for good if that player left before. Every version so far had this.
- **End Adventure pressed as a run's first floor fades in left the others waiting for good.** That game stood in the camp and was in the run all the same. Every version so far had this too.
- **Quick Restart pressed while a mod takes the party to another floor kept that player's game on the old one.** Somebody can have the pause menu open just then. A floor was loaded again for
  everybody then, the old one if it was the host who had pressed. With the server's game in the room that player stayed there alone until the next door. Through a door that was right already (dev129).
- **Somebody whose game had left a floor alone, and who then left or crashed, kept the others standing on it for good.** What they had pressed there from then on nobody ever sends. Now the relay
  says that they stand still, and everybody plays on. The same goes for what is lost right before somebody is gone.
- **A machine that needs more than 15 seconds for the camp could be put out of the room for it**, and out of a run that had begun meanwhile after 8. Its game said of the floors of a run only that it
  loads them. Now it says so of every screen, and has 30 seconds for the camp the first time, and after that three times as long as it has ever taken, 20 at least.
- Somebody whose game is heard and hears nothing itself stood in everybody's way for half a minute. Now they are out of the room after 15 seconds, and in it again as soon as something gets through to them.
- **With a simulation server's game in the room everybody could stand at every door for 20 seconds, a whole run long.** That game says every second where it is. If it said "on the death screen" or
  "in the camp" just before it heard of a new run, the relay took it for the end of that run there, and passed on nothing more of what it decided. The further away the relay is from that game the more
  often: with a ping of 60 ms at one start in seventeen, on the same PC hardly ever. Since dev89. If the players play on in a run that the server's game has ended, one of them takes over after 5 seconds.
- **On Linux and the Steam Deck no mod with pictures, sounds or levels of its own could be played.**
- On some Windows PCs neither: those that do not allow PowerShell.
- **A mod with such files whose folder has a space in its name was never played.** At every start its files were taken out again and a restart was asked for.
  Nor was any mod with a comma in it.
- With two such mods ticked every start asked for a restart.
- HOST on one's own PC started the server on port 26000, whatever stood under SERVER PORT.
- The relay did not start with Python's embeddable package, which the instructions for Linux and the Steam Deck name as the second way. It is more than one file since
  dev128, and did not find the others.
- In a room from matchmaking whoever went through the camp's door while a run was on read that the run starts once everyone is ready. They come in at its next door.
- A relay that was told to stop while a desync log was on its way to Discord could take a minute and a half for it. A port that it cannot have was always called "already in use".
- `server_version.py` ended in a page of Python's own words for a name that nobody knows, and on Windows if no relay runs there. It takes `address:port` as one word too.
- `load_test.py` gave up a room as refused if the word that one of its players is ready was lost on the way. They say it again now, as a game does.

### Limits

- **Real routers, Windows' firewall, and the socket inside the real game** are the first thing to try. TESTING.md test 5 begins with that.
- A relay that has an IPv6 address only is still reached the old way, with Python on each player's PC.
- Players with other settings of the same mod still build other levels. Nothing notices that before they do.
- **When the game writes its own save, besides at a death, is not known.** What the player had is noted at every load, and the next start puts it right. TESTING.md test 5 has a look
  at the file's date for it.
- What an older version has already put into somebody's save stays there. Nothing says any more what was theirs.
- Older versions had one file for what is reached in all ticked mods. At the update it goes to the one that wrote it last, as far as anybody can tell. If there were two, a copy stays in
  Modded Online's folder as `save.dat.unknown.mo_older`.
- A few mods bring a `savegame.sav`, the game's own save. The game knows one place for it, so of several ticked mods with one only one has it, and the others run without theirs.
  What a mod keeps in `save.dat` has nothing to do with that.
- For Modded Online a mod is its folder. Under another name it is another mod, and goes on from what is in its own folder. An older version of Modded Online does not find what this one keeps
  either. README.md says what to press before.
- **A mod that adds what it is given to what it has, or takes it only once, is not on the host's progress alone in a room.** The log names it. The player reads it if something of the host's stays in such a mod after they
  have left, and a restart puts that right.
- A save of more than 1.2 MB is not shared. Whoever has the room reads that, and everybody plays on their own. One of 400 kB makes every run begin three to ten seconds later, one of 1.1 MB up to 35.
  One of more than 60 kB may be a little older for somebody who comes into a run at a door, until the next run.
- **A run can begin twice, about a second apart.** Everybody plays on while the host's progress is on its way, and the host may reach or buy something just then: the last player goes through a door as
  the vote for a restart passes. The others have begun without that, so the run begins once more, with it, and the host reads why. That moment is a third of a second long with an ordinary save, and up to
  five seconds longer if the start waits for a simulation server's game. With a very large save the second start comes later, 6 seconds after the first with 200 kB and 17 with 500 kB. If the host reaches
  something new in that time too, that run is played on two different ones.
- If nothing is heard of the host just as somebody asks for a run, it waits until they are heard again or out of the room. That takes 15 seconds at most if their game was closed, and 8 in the
  middle of a run. If it was closed while it loaded the camp, it takes 20 seconds, 30 if that was the first time there, and longer on a machine that is slow with the camp.
- If somebody's game closes as a floor loads, the others stand there for 20 seconds, or a minute if it had not loaded one before. Whoever ends the adventure instead of waiting reads in the camp that a run is
  on, for up to a minute: that game is alone in it, and may only be slow.
- If somebody leaves in the very moment in which a floor that is loaded again fades in, what they carried drops some frames earlier on a machine that was still loading. In all tests it lay
  in the same place on every game in the end.
- If no ticked mod keeps anything, each player's own unlocks in the game count, and what they unlock is theirs. Shortcuts and characters are one player's all the same when a floor is built.
- The rollback revision is now **21**, because the code that hosts the mods changed. Older verdicts no longer count. Only `mo_rollback.on` needs them.

## 2.0.0-dev132

**A relay that anybody may use.** Fifth of six steps. Until now it believed whatever came to its port, because only friends knew of it.
Now it takes only what a game sends, and no more of it than games send. It has room for so many rooms and notices when it has more to do
than it can. It writes nobody's address down. A game and a relay that are too far apart in age say so. With it comes a load test, which
fills a relay with simulated players and says how many rooms that machine is good for. The shared save could be misused, and that is
closed (see Fixed). This needs relay **1.0.36** and dev132 on every game. It has run in simulated rooms only.

### Evidence

- **Twenty rooms of four players each**, all in a run, took 71 % of one processor core of the machine that this was built on. No packet was
  lost, 99 of 100 were with the others within 8 ms, and no game stood still. With forty rooms the core was full: one packet in six was
  lost, and the games stood still for half a second in a minute, the worst for one second. Twenty rooms of two took 41 %.
- What a game in a run sends is at most 112 packets with 22 kB in a second. It may send 800 with 800 kB, because a desync log
  sent from the lobby makes that about 500 with 500 kB.
- dev86, dev110, dev120, dev127 and dev130 play on the new relay in simulated rooms, through several floors and with somebody leaving. Nothing that they send
  is refused.
- 89 of the new tests for the game's half fail on dev131.

### Added

- **Everything that arrives is checked** (`server/intake.py`): is it a message that a game sends, with everything in it that the relay reads, in the type and
  size that it counts on? Whatever is not is dropped without an answer, and counted. What only goes on to the other games is not
  looked at so closely, so that a newer game can tell others something new.
- **So much from one address**, and all those together who are in no room share a small part. Nobody can keep the others waiting by sending a lot.
- **100 rooms at the same time**, 8 opened from one address and 16 players in rooms from there. After 20 codes of rooms that do not exist an
  address has to wait before it can try more. `--max-rooms N` changes the first. `--trust ADDRESS` lifts what counts per address for one of your own.
- **It feels when it has too much to do.** It says a word to its own port and measures how long that waits. From a tenth of a
  second on nobody can open a new room ("This server is full right now"), and the rooms that are there play on.
- **`server/load_test.py`.** `python3 load_test.py` in the `server` folder starts a relay of its own, fills it, and says in plain sentences how
  it went. With an address it tries the relay that runs over there. SERVER_MODE.md, "A relay for everybody".
- Every ten minutes a line in the relay's log: how much came and went, what was refused and why, how much of a core it took, and how many are
  playing.
- **Versions.** The game refuses a relay older than 1.0.35 and says what it has to be updated to. A relay that no longer serves an old
  game tells it so. If the relay is newer than the game knows, that is only in the log.

### Changed

- **No addresses in the relay's log.** Each has a mark instead, which is the same for as long as the relay runs, so that lines which
  belong together can still be found. `--log-addresses` writes them as before. Players' names are in it as they were.
- Desync logs that players send to Discord lose IPv6 addresses, the name of a home folder and Steam ids as well. Until now it was IPv4
  addresses and the Windows user name.
- **The relay is three files now**, `server.py`, `referee.py` and `intake.py`. Copy the whole `server` folder.
- With `--dedicated` it keeps 14 old log files of 2 MB, and not two. `--log-folder FOLDER` puts them elsewhere.
- What it says reliably goes out 64 messages at a time, and what is said again is limited. Until now all of it was said again four
  times a second, to somebody who had stopped listening too.
- The input that it keeps of a run takes less than a tenth of the memory.
- The shared save of the room's host may be 1.2 MB per file, many times what they have. If one is larger, everybody keeps their own, and the
  host is told.

### Fixed

- **Whoever had the room could write any file on the other players' computers.** The shared save goes to the others with the name of the file, and their
  games took that name, a way out of the folder too. It needed a changed copy of the mod on the host's side. Now only the two files of a save are written, whatever
  the message says, and the relay lets no others through. **Every version with the shared save has this, dev86 included.**
- **Nobody could connect with some names.** A name is cut after 24 bytes, which can be in the middle of a letter with an accent or a sign from
  another alphabet. The relay could not read that message, and the game said that it could not reach the server. It cuts between two letters now.
  The same with the folder of a mod that Windows had written in another way.
- **A game from before dev131 could stand in the camp for good.** Its player had lost the connection and hosted again, or only the relay's first
  answer to it was lost. If anything had been said in that room before, the relay did not tell it from where on to listen, and the start of the run
  never reached it. dev86, dev120 and dev130 all did that in simulated rooms.
- **A relay on Linux never listened on IPv6.** The port was taken by its own IPv4 half.
- A number that is no number in one of the messages that must arrive stopped all that came after it.
- A relay that got the same broken message again and again wrote the whole fault into its log each time.

### Limits

- Whoever makes up addresses can still fill the rooms, or the line. Against that only the host of the machine can help.
- Nobody but simulated players has been on it. How many rooms the Ubuntu machine takes, the load test has to say there.
- IPv6 could not be tried where this was built. Python 3.8 is the oldest that it runs on.
- The system's short queue for UDP is left as it is on purpose. With a long one every packet waits half a second when there is too much to do, and all games
  stand still.
- The rollback revision stays **20**.

## 2.0.0-dev131

**A room carries on, whoever leaves, and whoever comes in later is let in at the next door.** Fourth of six steps. It makes no
difference any more who it is, the room's host too, or whether there are 2, 3 or 4 of them. Somebody new, somebody whose game
closed, and somebody whose connection was gone wait in the camp and are in the run a door later. The others do not wait for them, and
no floor loads again. With this nothing during a run needs the server's game any more. This needs relay **1.0.35** and
dev131 on every game. It has run in simulated rooms only.

### Evidence

- With dev130 a private room closed when its host left or their game closed, and the run was over for everybody. In simulated rooms of two
  and three without the server's game the others never saw another floor. Now they are on the next one 1.6 seconds after the
  host left on a transition. If the host's game closed there, it is 9.6, because the relay waits 8 seconds for whoever just
  fell silent. In a level nobody waits. If it closed while it loaded the next floor, they wait longer (below).
- Whoever came back into a run was brought in by sending everybody to the next floor, and not at all with a mod whose
  run could not be handed over whole, such as the Spelunky 2.5 of room FTXT.
- In simulated rooms where 1, 2 or 3 play, with the server's game and without, somebody comes in at a door: their game plays 0.2
  seconds after it has loaded the floor, and is level with the others after 0.7 more at most. The others stood still for no
  frame, whether that machine takes no time to load or 4 seconds.
- Afterwards every game has the same floor, spelunkers, health, gold, curses, items and dice, on that floor and the next two. The same
  with half of the messages for it lost, all of them three times, or in another order.
- Random stories in simulated rooms, in which people leave, crash, are cut off, come in, die and restart at any moment, found more faults.
  Those are fixed, and each has its tests.
- A run started within two seconds after somebody had joined the room could be built from two different players' pets and saves. With both in the
  simulated engine, 34 of the 64 tests of coming back and of restarting failed on the old code.

### Added

- **Coming into a run at a door (`joinv=1`).** The relay tells every game who comes, before it says where the door leads. All games put the
  same spelunker into the next floor and go on. One of them hands the run over as it loads that floor, with what the hosted
  mods keep of it, to the new one alone. The relay decides the new player's input until their game is there, as for any late player.
- **With what.** Empty hands. Whoever was in this run before has their health and their gold back. Somebody new has 4 health and no gold, in
  the place of somebody who left, too.
- **If it does not work out**, everybody can read why, the one is back in the camp, and it is tried once more at the next door. After that they are
  in the next run.
- **A lost connection finds its room again.** Whoever comes back within a minute is in the same room without pressing anything, and in
  the run a door later. For two minutes after a game went silent its slot and its spelunker stay its own, and it stays the room's host.
  A game that was started again gets them back with the room's code, or in a public room with **MATCHMAKING** and a game in progress.
- **If the relay hears nobody of a room**, its own line is gone, or one that they all share. The room and the run stay then, for as long as
  their games look for it (95 seconds). Until now they were closed after 8. If it took less than 30 seconds, everybody plays on where they were.
- `mo_nojoin.on` in any one pack folder turns coming in off for the room. The run header says `joins=on`.

### Changed

- **How long the others wait for a game that loads.** The relay cannot tell a slow machine from one whose game has closed there, so it was a
  minute for everybody. Now it goes by how long that machine has needed so far: three times as long as its longest load in this room,
  20 seconds at least and a minute at most. For its first load in a room it stays a minute.
- **The room's host is whoever has been in it the longest.** Until now it was the lowest slot, so somebody who had just joined could
  become the host by it.
- **Every floor is built with the room host's pet and save**, on all games. The pet is the one from the options, and some mods go by how many shortcuts
  and characters somebody has unlocked. Both used to be sent around in the camp, and whoever had not got them in time built another floor. Now
  the relay gives them with the start of the run and with every door. The save itself is never written: the values are in the game's
  memory for the length of a load, and the player's own come back after the run.
- **Any player in the run may restart it** once everybody has voted for it. Until now the relay took that from the host alone.
- The end of a run is one question to the relay instead of one message that could get lost. A restart pressed on the death screen
  waits until it is known whether the run is over for everybody.
- **The relay that a player's own game starts (Server IP `127.0.0.1`) goes on for the others** when that player leaves the room. It ends by itself
  with its last room. Until now it was closed under everybody else.
- A player's connection now has an id of its own, so whatever still arrives from the one before it does nothing. The id of the
  game is in `mo_player_id.txt`. Please do not pass that file on.

### Fixed

- **Half of the old host's save could be mixed with half of the new one's**, if the host left while it was being sent.
- **A machine that needs more than 8 seconds for a floor could be thrown out of the run for it.** Its game says that it loads, and has 20
  seconds then. But if the last input from before came in after that, the relay took the game for back.
- **What a door said about somebody who left at that very door was not used.** The next floor is still built with them, so one game could
  build another one. Then it was loaded again.
- **Whoever was cut off on the death screen left the room after three seconds**, while the others were getting ready for the next run. Their game
  waits for the answer now.
- Going through the camp's main door while a run is on said "Starting the run!", and ten seconds later that the server does not answer. It says
  now that a run is on.
- **Instant Restart by somebody who is not in the run that is on, or who may not start one, said nothing at all.** On the death screen that player
  stayed where they were. In the camp the third press began a run of their own. Now they are told how it is, and from the death screen their game goes to
  the camp, to come in at the next door.
- **After the server had come back into a run, a pet or a hired hand could be cursed on its game alone (since dev125).** A "no" was
  written as 0 there, which counts as a yes.
- **Instant Restart pressed just as everybody had died could tear the party apart.** A press in the last half a second before the death screen,
  or while that came, took this one game back from it. It stood on the floor with everybody dead, and the others were told that the run goes
  on, and left the room. If the vote passed in that moment, the old death could end the new run on some games. Dev130 has this too: 26 of the
  32 tests for it fail there. Now such a press is a vote and nothing else, and the way to the death screen goes on.
- **With one player and the server's game, a line that was gone for long could leave the server waiting for the rest of the run.** What the
  player had pressed in that time was lost on the way, and only the server's game still wanted it. Each door took 20 seconds then. After 3 seconds
  of asking in vain it steps out now, and comes back at a later door.
- **The zip made with `tools/spike2.py --package` took this machine's own files along**: player and server ids, logs, and the settings
  of the Discord bot with its password. It leaves them out now.

### Limits

- The run is handed over as the floor begins. What a mod keeps where this pack cannot read it stays behind. If that makes another
  floor, the new player is out of the run again, and after the second time they wait for the next one.
- Whoever has just come in has no say for 20 seconds where the games differ, but for a life. No floor is loaded again for them either.
- A new player's machine has 50 seconds to load the floor. If the others are through it before that, they wait at its end for 5 seconds at most.
- Somebody from far away who comes in later does not change the input delay of the run. That is agreed on when a run starts. With 130 ms more each way
  than the others everybody stood still for 0.15 seconds now and then in a simulated room, with 80 ms nobody did.
- With `--referee off` or `log` and without the server's game nobody says who comes in. Whoever is out of a run waits for the next one then.
- The rollback revision stays **20**.

## 2.0.0-dev130

**Players' games put each other right.** Third of six steps. In a room without a server's game the relay now also
sees to what no number says: somebody dead on one game only, a curse, poison, what is held or worn, monsters, items and
blocks. It says whose game is right, and that player's game gives what the server's game gives where there is one.
With a server's game in the room nothing changes but one thing, under Fixed. This needs relay **1.0.34** and dev130 on every
game. It has run in simulated rooms only.

### Evidence

- With dev129 a player who was dead on one game only, or cursed, stayed so until the next door, and
  an item, monster or block that differed was never put right in a room without a server's game.
- 19 faults (life, layer, place, curse, poison, power-up, held item, bombs, ropes, health, gold, items, monsters and
  blocks) in simulated rooms of 2, 3 and 4 players, on the room host's game and on the last player's, 114 rooms: afterwards every
  game stood exactly where it stands if nothing ever goes wrong. Where the room goes by the game with the fault (two players, the
  room host's) both had it, and the same.
- Only a game that the room does not go by is ever written to. While all agree nobody says or does anything.
- The game that takes stood still for 0.07 to 0.13 seconds in rooms with 20 ms each way.

### Added

- **Taking spelunkers from another player (`refv=3`).** The game that is wrong picks a frame just ahead, asks the one the
  relay names, waits there, and makes its own the same: brought back, dead, cursed, equipped, moved.
- **Everybody dead on one game only** is put right before the engine ends the run there. If every game says it, it is the end.
- **Monsters, items and blocks.** For each kind that differs the relay names one game that goes for the room. It asks the others what
  they have, and tells them what to do about it once two looks in a row say the same. A game that takes long to look at a
  kind of thing looks every fourth time only. An even split among the others waits for it. Such a thing is right after 10 to
  17 seconds, else after 2 to 5.
- Nobody waits for a player whose connection has failed. Whoever stands still for one plays on after 0.2 seconds.
- What does not stay right is left alone after three times, until the next floor. With **AUTO RESYNC FLOOR** on every game that floor
  starts again instead, once.
- `--referee decide` when starting the relay goes back to dev129. `mo_notake.on` and `mo_noworld.on` on any one game turn one half
  of it off for the room, as before. The run header says `referee=3`.
- The test files `mo_part.on` and `mo_world.on` now also work without a server's game. TESTING.md test 5.

### Fixed

- **The server's game could give its own fault to everybody (since dev123).** If it alone had an item, monster or block too many or too
  few, both players outvoted it. But if one of them took long to look at that kind, it heard the other alone in between, and
  one player alone does not outvote it. In a simulated room its fault went to both players. Now it waits for that look as well.

### Limits

- With two players the relay cannot know who is right. A life beats a death. Everything else goes by who had no dropout or repair in the last
  20 seconds, and then by the room host's game.
- Everybody dead on one game only is put right within the three seconds that its engine takes to end the run. If that game's connection
  or the right game's fails for longer just then, or the others go through the door in that second, the run ends for that player
  alone, as before.
- While somebody's packets have stopped nothing is compared, up to the 8 seconds after which they are out of the run.
- Not put right, as with a server's game: what hangs on other things (a monster with something in its hands, tamed
  mounts), shops, traps with parts, and what a monster is up to beyond its place and speed.
- The rollback revision stays **20**.

## 2.0.0-dev129

**A room plays without the third game.** Second of six steps. Where no server's game is in the room, the relay now
decides, from what the players' games report: where a door leads and with what, and during a level everybody's
bombs, ropes, health and gold and where they stand. A game that is wrong puts itself right. A floor that came out
differently is loaded again. With a server's game in the room nothing changes. This needs relay **1.0.33** and
dev129 on every game. It has run in simulated rooms only.

### Evidence

- Until now a room of players only was never corrected. In a simulated room of two with dev128, three bombs too
  many on one game were still there on the next floor, and a door at which one game had another seed led to
  two different floors.
- With dev129 in the same rooms, 2 to 4 players: bombs and ropes are right after 0.1 to 2 seconds, health, gold and a
  spelunker in the wrong place after 2.1 to 4, because the games are compared every 2 seconds. Another floor is
  loaded again and is alike then. Doors open as fast as before. With three players and one line that is 150 ms slower
  each way they take 0.1 seconds longer.
- While all games agree, none is written to and the relay says nothing to them. A run is the same
  frame by frame with the relay's word and without it.
- Hundreds of random stories in simulated rooms (2 to 4 players, faults, lost and late packets, restarts, somebody
  leaving) and three independent reviews found the faults below. Each one has a test now that fails without its fix.

### Added

- **The relay decides (`refv=2`)** by the rules of dev128: most of the games, and where they split evenly, alive before
  dead, then whoever had no dropout or repair in the last 20 seconds, then the room host. It tells only the game that is
  wrong, and says what was right at the judged frame. The game adds the difference to what it has by then, so what
  was thrown, picked up or walked since stays.
- **Doors.** All load one floor with one seed. Bombs, ropes, health and what somebody holds, rides or wears are put
  right where a game had them otherwise. A player who is alive on one of two games is alive afterwards. Whoever
  leaves at a door keeps nobody waiting.
- **Floors.** Where the fingerprints of a new floor differ, a game that has the right one sends everybody there once
  more, with "resyncing to floor". Where that did not help twice in a run, it is not tried again in that run.
- Whoever has just joined a run has no say for 20 seconds beside those who were in it. They have it from somebody else's
  game, so two of them who lack the same are no majority.
- If the server's game steps out of a run, the relay takes over at once, also at a door where everybody waits. If it
  comes back, it decides again.
- `--referee log` when starting the relay goes back to dev128 (it judges along and writes it down), `--referee off` looks
  at nothing. The run header says `referee=2`, `1` or `0`.
- Two files for a test, `mo_count.on` and `mo_door.on`, and `mo_nudge.on` now also works without a server's game.
  TESTING.md test 5.

### Fixed

- **Two games could wait for each other for ever at an exit (since dev127).** If one player's last packets before a
  door were lost, the others went through and that one stood on the old floor. Both sides then said that they
  were only being held up, so nobody asked for the floor again. Now the relay fills in what is missing, and the one
  left behind follows after about 3.5 seconds, without loading the floor again.
- **A restart pressed at the wrong moment could take one player elsewhere alone.** It takes everybody's vote, so the
  press is cancelled, but by then it had overwritten where the game was going. Pressed on the transition, that game
  went back to the floor it came from. Pressed as the party left a floor, it stayed there. Pressed in the first three
  seconds of a run, or of a floor that had been loaded again, it went to 1-1 without a vote.
- **Whoever joined a run had everybody without mount, held item, power-ups and Kapala blood on their own game.** One
  field of the hand-over, the elixir, was read as a number and is none. That ended the reading there. The same on a
  floor that is loaded again. Now everybody has there what they came to that floor with.
- **A floor loaded again could give the gold of the floors before twice** to somebody who had died on one of them. So
  did everybody's games when somebody joined a run.
- **Whoever joined a run had none of the gold that was found on the floors before**, for anybody, until it was put right
  some seconds later. It comes along now.
- **With a test player and no server's game, every door took 20 seconds.** It is quick now.

### Limits

- Not yet between players, and next: one who is dead on one game only during a level, a curse, poison and what somebody
  carries during a level, monsters, items and blocks. At a door all of that but the last three is put right.
- With two players the relay cannot know who is right. It goes by the rule. If the room host's game is the wrong one, both
  have it wrong afterwards, and the same.
- If a hosted mod keeps something for itself that no floor brings along, two games can build another floor from the same
  seed again and again. The relay has it loaded again twice in a run and no more.
- Should one game alone leave a transition for something that is no level, it goes there alone.
- The bundled test player has no game, so it is in no comparison. It is waited for at doors as before.
- The rollback revision stays **20**.

## 2.0.0-dev128

**The relay judges along.** First of six steps to rooms that need no third copy of the game. The relay now
compares what the players' games report, works out by itself which of them is right, and **writes that
down next to what the server's game decided**. Nothing in play changes. This needs relay **1.0.32** and
dev128 on every game. It has run in simulated rooms only.

### Evidence

- The owner played dev127 (room UNUJ, two players and the server's game, Spelunky 2.5, `mo_late.on` on player 1,
  1-1 to 1-4) and said that it "worked really well". The connection failed 13 times on purpose. None of the
  frames that the relay decided had been played otherwise before. The late game had caught up 1.4 to 2.1 seconds
  after the short failures and 4.4 to 6.0 seconds after those of three seconds. Nothing had to be put right, and
  no door changed anything.
- Dev120 was as clean over 19 levels (room SDKY). So the players' own games agree nearly all the time,
  and what a referee needs is in the messages that the relay passes on anyway.
- In simulated rooms every game is sent the same messages at the same moments with the relay's
  referee and without it: 2 and 4 players, 3 with faults, restarts on the same seed, somebody leaving, the server's game
  dying and coming back, on good lines and on bad ones.

### Added

- **`server/referee.py`**, the rules. The most games are right. Where they split evenly: alive beats dead, then a game
  that just had a dropout or a repair loses, then the room host's game wins. It judges
  life, places, health, bombs and ropes, gold, curse, poison, what is held, power-ups, items, monsters and blocks at every
  check, the way out at every door, and the fingerprint of every new floor.
- **Lines in `server/relay_log.txt`** that begin with `referee:`. One for each floor, one for the whole run, and
  one for each check at which something differed, up to 40 for a floor. SERVER_MODE.md says how to read them.
- Every player's game now tells the relay at a door what it would load next. The relay keeps that to itself.
- `--referee off` when starting the relay turns it off. The run header says `referee=on`.

### Fixed

- One of our own tests proved nothing: that a server which came back decides the next door. It does.

### Limits

- The relay has no world of its own. Where two players' games differ it can only go by the rule. How often that rule takes
  the side of the server's game is what this build is for.
- **The relay now has two files.** Copy the whole `server` folder. With `server.py` alone it works as before and says at
  its start that it compares nothing.
- A room with the bundled test player has no referee: that player has no world to report. In a room without the server's game
  it sees less: the players do not send places, conditions, things and their view of a door there yet.
- The rollback revision stays **20**.

## 2.0.0-dev127

**One bad connection no longer holds everyone.** When a player's packets stop, the others play on. The
relay repeats that player's last input, and their own game catches up when it is heard again. This
needs relay **1.0.31** and dev127 on every game. It has run in simulated rooms only.

### Evidence

- The owner played dev126 on 23 December 2026 and called it good.
- Every game plays a frame once it has everyone's input for it. So a player whose connection was gone for
  a second stopped the game of all others for that second. In a simulated room with dev126 the others
  stood still for 0.95 seconds of a 1-second gap and for 2.95 seconds of a 3-second one. With dev127
  it is 0.1 seconds in both.
- A connection that gets slower during a run slowed everybody down for good, because the input delay is
  measured at its start. In the simulated room 0.1 seconds more each way meant 49 frames a second for all,
  0.2 seconds more meant 32. With dev127 the others keep 59.

### Added

- **The relay decides a late player's input.** After 0.15 seconds without a packet it repeats their
  last input for half a second, and then nothing is pressed for them. It sends that to every game, the
  late player's own included, so all games still play the same frames with the same input. It works
  in rooms without a simulation server too.
- **The late game catches up.** It plays what it missed at several times the usual speed, without a load
  or a save. What its player presses counts again from the moment their packets get through.
- `mo_late.on` in a pack folder makes that game's connection fail on purpose, `mo_nocover.on` in any one
  turns all this off for the room. The run header says `lateinput=on`.

### Fixed

- **A game that was gone for more than 4 seconds between two floors** was taken for stuck when it was heard
  again, and everybody lost the floor to a restart. It only had to play on. Dev126 did that too.
- **The last player left in a run** plays on when their connection fails, and the server's game never got the
  input of that time, so it was lost for the rest of the run. Now it gets all of it.

### Limits

- **For the late player** it is no fun: their spelunker goes on with what it was doing for half a second
  and then stands still, and they cannot see it. It can fall, or be hit. Nothing can give them that
  time back.
- **Only in levels.** At a door and on the way between floors everybody still waits for everybody.
- A machine without any speed to spare cannot catch up. Then the others wait for it once, about as
  long as they did before.
- After 8 seconds without a sign of life a player is out of the run, as before.
- For a moment around the start of a bad connection the late game may have played a few frames before it
  hears that they were decided otherwise. The log counts them. In the simulated rooms this happened rarely,
  and the server put right within seconds what came of it.
- A game with `mo_rollback.on` is waited for as before.
- The rollback revision is now **20**. Older verdicts no longer count. Only `mo_rollback.on` needs them.

## 2.0.0-dev126

**The server's way back gets the run of the installed Spelunky 2.5**, and a way back that cannot work
is not tried over and over. The relay stays **1.0.30**, and dev126 is needed on every game. It has run in
simulated rooms only.

### Evidence

- Room FTXT, 23 December 2026, the first test of dev125: two players and the server, Spelunky 2.5,
  `mo_back.on` on the server. It stepped out on 1-1 as the test wants it, came in on 1-2 and on 1-3, and
  both times its floor "generated differently from every player's". It never got back into the run.
- The player who hosted sent both floors `without the hosted mods' run (fyi.spelunky-25-2:
  /src/items/qilinQuest.lua:rapidQilinStates was not found)`. This version of 2.5 has no
  rapid-fire Qilin any more, and this pack handed over all of the mod's run or nothing.
- Without it 2.5 starts a run of its own in the server's game. Its public Beta.2, the version whose
  code could be read, then picks one of four areas by chance. That fits the logs: the same seed, and
  other entities from the first floor on.
- The two players' own floors were the same all the time.
- The players also reported that for one floor there were **no health and items in the top left**. None
  of the logs says anything about that display, and **the cause is not known**.

### Fixed

- **What is known of a hosted mod's run is handed over to the server, and the rest is named in the log**:
  `BACK: the hosted mods' run goes without what this build does not know`. One feature that a new
  version of the mod does otherwise costs no more than itself. The server's floor is still
  compared with the players' before it counts for anything.
- **No hopping in and out.** Where the run of a hosted mod could not be handed over or put in, and the floor
  came out different for it, the server stays in the camp until the next run. It used to go in and out
  again on three floors.

### Added

- The log says once a floor how the game draws the health and items, and again when that changes for more
  than two seconds: `HUD at 3:120: drawn, height 1.0, row 1 on, row 2 on`. If it is not drawn, the line says
  whether the game or a mod keeps it back. It reads twice a second and writes nothing to the game.

### Limits

- Whether the server's floor now comes out the same with the installed 2.5 is for the next test to
  show. If this version keeps something new that a floor is built from, the log will show different
  floors although the run came across.
- A **player** who comes back in the middle of a run still gets all of a mod's run or none, so with this
  version of 2.5 they wait for the next run, as before.
- The rollback revision is now **19**, because the code that hosts the mods changed. Older verdicts no longer
  count. Only `mo_rollback.on` needs them.

## 2.0.0-dev125

**The server comes back into the run.** Until now a server that stepped out of a run, or whose
game closed, was out until the next run from the camp. Now it waits in the camp and comes in at
the next floor, and is the world host again a few seconds later. This needs relay **1.0.30** and
dev125 on every game. It has run in simulated rooms only.

### Evidence

- The owner played dev124 on 23 December 2026 and called it good.
- In room FVSF (22 December 2026) the server's game died in a load on the way out of 1-3. Since
  dev116 the players go on without it within five seconds, but then nothing is put right any more
  for the rest of the run. In rooms XWKS, XPUI and MHFA the server's game stopped near a load too.
- A server's game that was started again did not get its old room back: it opened a new one, without
  the players. With a fixed room code it was refused for as long as that room was there.
- The tests can now play whole games of several machines in a simulated room. That also showed older
  faults, below under Fixed.

### Added

- **The same room.** The server keeps an id in `mo_server_id.txt`. A game that is started
  again gets its room back by it, with the players in it.
- **Into the run at a later floor.** The relay asks the player who hosts the world for the run.
  That game hands over what the engine and the hosted mods carry from floor to floor, from its next
  load, with the engine's ten random streams. The server's game goes from the camp
  straight to that floor. Nobody else is warped, waits or restarts anything.
- **Nobody's reference until it has shown that it fits.** The server first plays along in
  silence. Its floor must have come out like the host's, and its spelunkers must be where the
  players' are at two checks in a row. That takes about four seconds. Then it is the world host
  again, and players see "The server is back in this run".
- If it does not fit, it goes back to the camp and tries again at a later floor, until three tries of a
  run have failed. The players' games are not touched by that.
- It also comes in at a later floor when it was not there at the start of a run, or not on the
  players' screen.
- `mo_back.on` in the server's pack folder makes it step out on purpose, ten seconds into floors 1, 4,
  7 and so on, to see it come back. `mo_noback.on` in any one pack folder turns all of this off
  for the room.

The idea to carry the random streams along is from "Resume The Run" by polo5021
(spelunky.fyi), which brings a saved run back: a warp steps them otherwise than a door does. No
code is taken from it.

### Changed

- The room of a server stays open while the server's game is away. Before, the lowest player leaving
  then closed it for everybody.
- After it came back, the server steps out if a later floor of its own differs from that of the only
  player. Otherwise two players or more still have to agree against it.
- What a player who leaves on the screen between two floors was carrying now lies at the start of the
  next floor. It used to be lost with that screen.

### Fixed

- **A player who leaves just as the screen changes** was gone from another frame on on each game,
  depending on when it heard of it. Their things could then lie in different places, or on one
  game only. A server that was still loading the floor built it without them.
- A restart just as the screen changes left one number of the old run (`time_last_level`) different
  between the games.

### Limits

- **Somebody or something has to start the server's game again** after it closed. From the main menu on
  it finds its way by itself.
- Not tried in the real game, above all with Spelunky 2.5: whether a floor comes out
  the same for a game that comes from the camp. If it does not, the log says so and the run goes on
  without the server, as before.
- A hosted mod's run is handed over where this pack has a way to read it, as for a player who joins
  in the middle. For any other mod the server tries without, and its floor decides.
- Not onto the floor being played, only at the next door.
- The rollback revision is still **18**. Verdicts from dev124 still count.

## 2.0.0-dev124

**Gold is put right during a level**, a block that comes back looks as it did, and a monster
whose look differs is no longer left missing. This needs relay **1.0.29** and dev124 on every
game. It has run in simulated rooms only.

### Evidence

- Room RAJY, 23 December 2026, dev123 with Spelunky 2.5 on three games, `mo_world.on` on PLAYER 2's
  game and then on the server's. Moving, removing, breaking and rebuilding things in the middle of
  a level all worked in the real game. Bombs and ropes after a revival had "no issues", so the bag
  of dev122 is right.
- **Gold:** the test put a gold bar on one game only. PLAYER 1 took it there before it was
  removed. That game showed 500 more from then on. The same happened on the server's game. The
  only comparison of gold there was looks at what a floor has given at its start, which is always
  nothing, so a floor that ended different stayed different.
- **The block:** a piece of mine wood came back, and looked slightly wrong. A block that breaks
  leaves broken edges on the ones next to it, and the engine helper we used leaves such blocks alone.
  Mine wood also has poles hanging on it, which go with the block.
- **Two fish** that were gone on PLAYER 2's game never came back. The log says "does not look the
  same" six times. What we made had another texture than what the level had made, and was
  taken away again. Which texture it was, the log did not say.

### Added

- Every two seconds the games compare the gold of all four players, the dead included, and
  what the shops took and gave. What differs in the same direction at two checks in a row is put
  right, so about two to four seconds after it happened. Gold picked up or spent since is kept.
  The server is right, unless two or more players all agree on another number. Then the
  server takes theirs.
- What the floors before had left different is put right too, on the next floor.
- The log says `GOLD differs` and `GOLD from the server`, and the run header `servergold=on`.

### Fixed

- A block that is put back gets the other game's texture, tile, direction, edges and poles, and
  the four blocks next to it get the edges they have there.
- A thing or monster that is put back gets the other game's texture. A hosted mod may make
  another sort of it by chance: that is tried twice with other random numbers, and then it is
  kept and given the right look, instead of being taken away.
- Textures that mods define can have different numbers on two games. They are now compared by what
  they are.

### Limits

- A texture this pack did not define itself, another script's for example, is neither asked about
  nor copied, because a wrong number can close the game. The thing is there, with its usual look.
- Such a monster is right in place, health and look. What a hosted mod keeps about it in
  its own code is not copied.
- Whatever else a hosted mod hung on a block is not put back with it.
- The list of treasures on the screen between two floors is not changed, only the gold.
- The rollback revision is still **18**. Verdicts from dev123 still count.

## 2.0.0-dev123

The server **puts the rest of the world right too**: items, monsters, mounts, push blocks and
blocks that are not the same on one game. Until now it only wrote that down. This needs relay
**1.0.28** and dev123 on every game. It has run in simulated rooms only, and dev122's fix for
wrong bomb and rope counts is in it.

### Evidence

- Room SDKY, 23 and 24 December 2026: on 4-1 the server had three gold bars where both players
  had one stack somewhere else, for the rest of the floor. That very case is now a test. It
  fails on dev122 and is put right on dev123, about two seconds after it is first seen.
- In the same room every game stopped comparing the world on 7-1 and 7-2, because one kind of
  thing took up to 11 ms.
- In room GJYD the bubbles one can stand on differed between every pair of games, always.

### Added

- When the same difference shows at two looks in a row, two seconds apart, the server tells the
  wrong game what to do: a thing goes, comes, moves back, a monster dies there too, a block is
  broken or comes back. Nobody waits for it.
- The server is right, unless there are two or more players and all of them have it the same
  other way. Then the server puts its own world right. What it has not got it gets from a player.
- What somebody picked up, threw, moved or bought in the meantime is left to them. Nothing is
  put into a wall, on top of anybody, or taken from under them.
- Monsters that walk are moved by the distance between the two games. One that walks on one game
  and stands on the other gets the other's place, speed and way of walking.
- `mo_noworld.on` in **any one** game's pack folder keeps the whole room as before. It is read
  when the room is made or joined. The run header says `serverworld=on` or `off`.
- `mo_world.on` in a pack folder, a test: every ten seconds of a floor's first minute something
  near a player goes wrong on that game alone. See TESTING.md test 5.

### Changed

- A kind that is slow to look at is looked at every fourth time instead of ending all looking.
  Only one that takes 14 ms or more stops, and the others go on. The line `WORLD of floor` says
  how long each kind took.
- Blood, rubble and leaves are no longer asked about at every look, and the bubbles one can
  stand on are left out.

### Fixed

- A block that was broken and built again at the same place no longer shows up as two
  differences next to a real one.

### Limits

- Shopkeepers, bosses, doors, altars, traps with parts, things in a shop, and whatever somebody
  holds or wears are left alone, and the log says so.
- What never rests and never keeps its distance, such as fish a few hundredths of a tile apart, is
  left alone.
- A hosted mod's own code runs for a thing that is made on one game only, as it did on the
  others earlier. If it then looks different from theirs it is taken away again.
- The same thing is tried four times, or six for a type that moves about, and then left.
- What a monster is up to beyond its place, speed and walking is not copied. It may part again.
- The rollback revision is still **18**. Verdicts from dev122 still count.

## 2.0.0-dev122

Fixes **wrong bomb and rope counts after a spelunker was brought back**. Who dies in co-op
leaves a bag with its bombs and ropes, and a death on one game only had left a bag on that
game only. This needs relay **1.0.27** and dev122 on every game.

### Evidence

- Room GJYD, 23 December 2026, dev121 with Spelunky 2.5 on three games, `mo_part.on` on the
  server. PLAYER 1 was dead there alone at 1:600 and was brought back at 1:611, 67 ms of
  waiting. **`spawn_player` during a level works in the real game.** At the next check that
  spelunker had 4 bombs and 4 ropes on the server and 2 and 2 on both players' games. The
  count was put right one frame after the check. On the next floor the curse was put right too.
- In room SDKY a player with 13 bombs and 2 ropes died, and the other went from 5 and 4 to
  exactly 18 and 6. So the bag holds what the dead one had. The one brought back stood on its
  own bag and picked it up: twice as much. A teammate walking there would have got it as well,
  on that game alone, and later, which is why it came and went.

### Fixed

- The bags that lie on the floor now come along with the spelunkers, as they are on that exact
  frame. A bag only the wrong game has goes, and one it has not comes, with the same in it.
- A spelunker that has to die on the wrong game too leaves what it left on the others there,
  not what the wrong game thought it had.
- The engine may make a bag some frames after the death. So the game watches for a new bag, or
  anybody with more than before, for 2.5 seconds after a life was changed, and asks once more
  if it sees one. After a death it asks once more in any case. That is one more short stop.

### Limits

- A room with an older game or relay in it takes no spelunkers from each other at all
  (`servertakes=off`), because an older game would not say that it has a bag.
- Only this bag comes along. Other things that lie about are stage 3 of the plan.
- With eight bags or more on a floor they are left as they are.
- The rollback revision is still **18**. Verdicts from dev121 still count.

## 2.0.0-dev121

A game whose spelunkers are wrong now **takes the right ones, on an exact frame**. A player
dead on one game only is brought back there, or dies there too. The same goes for a curse,
poison, power-ups, a held item, and a spelunker that moves differently or is on the wrong
layer. This needs relay **1.0.26** and dev121 on every game. It has run in simulated rooms
only: bringing somebody back during a level has not been seen in the real game yet.

### Evidence

- Room SDKY, 23 and 24 December 2026, dev120 with Spelunky 2.5 on three games: one run from
  1-1 to 7-2, 19 levels. Every floor matched, all 18 door decisions found nothing to
  change, the server stayed to the end, and no spelunker was ever apart. It is the longest
  clean run so far.
- In that run one difference was found outside the spelunkers, on 4-1: three gold bars on
  the server where both players had one stack elsewhere. Its cause is not known.
- The message `refused a request to clear callback 772`, once on every game after 1-1, came
  from this mod's own guard, not from Spelunky 2.5 failing. Nothing was lost by it.

### Added

- When a game is found wrong, it picks a frame just ahead and asks for the spelunkers as
  they will be on it. It waits there for the answer, makes its own the same and plays on.
  Nothing old is ever put on top of something newer. The others only wait with it, as for
  any late input, for about as long as the server is behind plus one trip there and back.
- Who is wrong: for alive or dead, what more of the games have, and alive where they are
  even, at the first check. For the rest the server is right, unless two or more players
  all agree on something else. That takes two checks in a row.
- A server that is wrong takes from a player, where it used to leave the run.
- When everyone is dead on one game only, it asks at once instead of at the next check,
  because the game is about to end the run there.
- `mo_notake.on` in **any one** game's pack folder keeps the whole room as before. It is read
  when the room is made or joined. The run header says `servertakes=on` or `off`.
- `mo_part.on` in a pack folder, a test: ten seconds into each floor one spelunker is dead,
  cursed or poisoned on that game alone, in turn. See TESTING.md test 5.

### Changed

- Clearing a callback a second time is no longer an error on the screen. The engine does
  nothing for it either. One the hosted mod never registered is still left alone, and only
  the log says so, with the line in the mod.
- The `Desync detected` message comes one check later in such a room, because the third
  check is often the one that repairs.
- Rollback revision is now **18**. Verdicts from earlier builds no longer qualify.

### Limits

- Only spelunkers are made the same. A held item is dropped, or picked up where one of its
  kind lies about. None is made, and mounts and worn back items are left alone.
- After three tries that did not hold, nothing more is taken for that reason until a check
  finds it right again. What was done before dev121 is done instead.
- Where every game has something of its own wrong, there is nobody to take from.
- A game with no answer waits 2.5 seconds at most and plays on as it was.

## 2.0.0-dev120

Every game now rolls **the same dice** during a level, and the simulation server compares
**the whole world**, not only the spelunkers. The comparison only writes logs so far. This
needs relay **1.0.25** and dev120 on every game. It has run in simulated rooms only.

The owner played dev119 on 23 December 2026 and called it good. The `mo_nudge.on` test
passed both ways, on PLAYER 2's machine and on the server: the first corrections during a
level seen in the real game.

### Why

- The engine rolls from ten random streams. Each game kept its own from the start of a
  floor. One roll that only one game made moved that stream for the rest of the floor. In
  room FVSF five of the ten had parted on 1-1 while the living player still matched.
- After a floor starts, only spelunkers were compared. A monster, crate or block that only
  one game had went unnoticed until somebody walked into it.

### Added

- At every simulated frame of a level all games set all ten streams to the same new
  values, worked out from the run, the floor and the frame. A roll too many is forgotten by
  the next frame, and so is one made while drawing the screen. Loads and transitions are
  left alone, so floors are built as before. The run header says `shareddice=on`. It works
  in rooms without a simulation server too.
- Every two seconds each game counts and hashes its monsters, mounts, items, moving blocks
  and blocks, one kind at a time. Where a player's differ from the server's, the server
  asks that player which ones and its log names them, for example `WORLD 3:260 slot 2
  monsters: MONS_SNAKE 10.00,100.00 hp1 here, 10.40,100.00 hp1 there`. Blood, rubble and
  leaves are left out.
- One line each at the end of a floor: `DICE of floor ...`, with the streams that were
  also drawn from between two frames, and `WORLD of floor ...`, with how often each kind
  was apart and the longest a look took.
- `mo_nodice.on` in **any one** game's pack folder keeps the whole room on its own dice,
  as before. It is read when the room is made or joined.

### Changed

- `STREAMS at ...` and `prng streams differ` now compare what was rolled since the check
  before, when the dice are shared.
- The relay sends the new questions and answers only to the game they are for.

### Limits

- A game with a monster too many still rolls otherwise **within** each frame, so worlds
  that have parted are not brought back together by this. That is what comes next.
- Whether different rolls are what makes real rooms part is not proven.
- Nothing the comparison finds is put right yet.
- A game on which one look takes 4 ms or more three times stops looking for that floor.
- Rollback revision **17** still applies.

## 2.0.0-dev119

The simulation server now settles **where a spelunker is** during a level, without
rollback. Every game needs dev119. The relay stays at **1.0.24**. This has run in
simulated rooms only. The owner played dev118 on 23 December 2026 and called it good.
No logs came with that.

### Why

- A player's game that had a spelunker in another place was told so every two seconds,
  and without rollback it only wrote that down. The games stayed apart until the door.
- A server that alone had one in another place left the run after three checks, even
  when moving that spelunker was all it took.

### Added

- Each position check also says exactly where every living spelunker is and how it
  moves. When the server finds the same spelunker elsewhere at **two checks in a row**
  (two to four seconds), it says where its own was. The player's game adds the **distance** at that
  frame to where the spelunker is now, so steps taken since then stay. A rider is
  moved with its mount.
- The same the other way: when every player agrees and the server does not, the server
  puts its own spelunker where theirs is and stays in the run.
- It is only done while both games move the spelunker alike (same state, speed, layer
  and mount), otherwise at a later check. It never puts one into something solid, or
  moves one that is dead, holds on to something, or is on its way through a door.
- `PLACED by the server ...` in the log of a game that was put right, `not placed: ...`
  with the reason where it was not.
- `STREAMS at ...` in the server's log: the first check at which a player's game had
  drawn other random numbers while every spelunker still matched. This is where games
  start to part, and it should help to find out why.
- `mo_nudge.on` in a pack folder, a test: ten seconds into each floor that machine
  moves one spelunker a tile or two on its own game, so you can watch it being put
  right (TESTING.md test 5).
- `mo_noplace.on` in the **server's** pack folder switches all of it off for the room.

### Changed

- The server leaves over positions after three checks only when it cannot be put
  right. If its spelunker is merely moving differently at that moment it waits for up
  to six. It also leaves after being put right three times with no check in agreement
  in between.
- Auto Resync Floor, where the room has it on, restarts a floor only when the
  spelunker cannot be put right in place.
- A correction with rollback no longer throws the camera to the corner of the map.
  Overlunky's `set_position` gives a camera that follows the entity the distance as
  its place.

### Limits

- What made the games part is still there. A crate or a monster only one game has can
  push them apart again. After three corrections in a row that did not hold, a
  player's game rests for three checks and then tries again.
- A spelunker dead on one game only, on the other layer, or on a ledge, rope or another
  player's back stays as before. So does what it holds.
- With one player and the server there is no majority, and the server's place counts.
- With rollback corrections on, a player's game takes those instead. Rollback revision
  **17** still applies.

## 2.0.0-dev118

The simulation server now settles **health** during a level, where health is all that
differs. This needs relay **1.0.24** and dev118 on every game. It has run in simulated
rooms only. No room has shown this difference by itself yet.

### Why

- Health is in the position checksum. A spelunker with one heart more on one game made
  that game a different world. The player was sent a position correction that ordinary
  play does not take, three checks could restart the floor for a room that had opted
  in, and a server that differed alone left the run. The heart itself stayed wrong
  until the door.
- A server that both players outvoted on bombs or ropes kept its own count (dev115).
  The door then gave **its** count to everyone.

### Added

- `healthv=1`: the message that carries bombs and ropes carries health as a third
  number. The server tells a player who alone differs, and the player adds the
  **difference** at that frame to what the spelunker has now. A hit or a cure since
  then survives.
- It takes the same kind of difference at **two checks in a row**, so about two to four
  seconds. A poison tick or a mod's timer that reaches one game just before a check and
  another just after it is no difference, and answering it could take a last heart.
- It never kills and never revives. A spelunker dead on one game only still goes
  through the position checks, as before.
- `serverhealth=on` in the log header. `SUPPLIES` lines name health too.

### Changed

- When every player agrees on another count, the server takes theirs: health after two
  checks, bombs and ropes at once. It no longer leaves a run over health alone.
- While the server settles it, a health difference does not raise the "Desync detected"
  popup. The log still has it.

### Limits

- **Most hits are not covered.** A hit that lands on one game only also throws the
  spelunker, so the positions differ and the position checks have it. This is for cures,
  poison and mods that change health where the spelunker stands.
- The cause stays: a turkey only one game has is still there. Poison, curse and mount
  health are not compared during a level. If poison itself is more than two seconds
  apart between two games, a correction can come before the late tick, and that heart is
  lost until the next correction.
- The players' own checksum is unchanged. With an older relay, or without a simulation
  server, everything is as on dev117. Rollback revision **17** still applies.

## 2.0.0-dev117

The server's crash files and Windows report for room FVSF arrived. This build
removes the likeliest cause **on the simulation server**. Relay **1.0.23** is
unchanged.

### What the files say

- Windows: `Spel2.exe`, BEX64, exception `c0000409` with data `7` in
  `ucrtbase.dll`. That is the C runtime's `abort()`: the game ended itself, as a
  program does after an error nothing caught. It did not read bad memory at that
  moment.
- `crash_frame.txt`: `OUT load:PRE_LAYER_DESTRUCTION 0 | sim 5:801`, the line
  NQQR left on dev97. The engine was destroying 1-3's entities.

### The likeliest cause

- Overlunky calls a mod's sound callbacks on the audio thread. In its source each
  call first **copies the callback, with a reference into the Lua state, without
  the Lua lock**, and drops the copy after letting the lock go. The main thread may
  be running Lua then. In a teardown it is dropping the references of every
  destroyed entity's hooks and `user_data`, without the lock as well. The first
  has been there since 2021.
- A small program with that locking and the same sol2 and Lua 5.4 crashed in 14 of
  14 runs of a few seconds, 6 of them with no teardown at all. Some ended in an
  uncaught error and `abort()`, as here. One reported a corrupted heap, as Windows
  did for room BSKU. With the lock held, or without a sound callback, none of 6
  crashed. Its rate of sounds is far above the game's.
- All three games in FVSF had 38 hosted sound callbacks registered.
- This fits what was seen. It is **not proven** to be what ended FVSF's game.

### Changed

- On a **simulation server** hosted sound callbacks are no longer handed to the
  engine. Nobody hears that game. The mod gets the ids the engine would have given
  and can clear them, so its state stays the players'. The floor block says
  `set_vanilla_sound_callback +38 (kept from the engine)`.
- `mo_soundhooks.on` in the server's pack folder hands them over again. Use it if
  the server starts to step out of runs with this build.

### Limits

- **Players' games are unchanged and still exposed.** Without its sound callbacks a
  mod sounds different, so that needs the owner's decision. The lock itself can
  only be fixed in Overlunky and Playlunky.
- A mod that changes gameplay from a sound callback would now do so on the players'
  games only. Those callbacks run at a different moment on each machine, so such a
  mod could not stay in step anyway.
- Callbacks a mod puts on a sound it plays itself (`sound:set_callback`) still run
  on the audio thread. Overlunky moves those instead of copying them, and drops them
  without the lock.
- Dev116 said a teardown marks each hosted callback. It marks those registered
  through the global functions. A hook a mod puts on an entity itself leaves none.
- Rollback revision **17**: an earlier PASS no longer counts. Ordinary play does not
  use one.

## 2.0.0-dev116

Room FVSF ran dev115 twice. In the first run the simulation server left on 1-1.
In the second its game closed as everyone left 1-3, and both players were left
standing at the door.

### Fixed

- **The server left over a dead body.** Player 1 had died on all three games. From
  1:1560 the body lay up to three tiles away on the server, in and out of a pool.
  The living player's record was the same on every game in all three checks. The
  position check counted the body, so after the third the server stepped out. Now
  the check covers who is dead, and not where a body lies or whether it is still
  there. A body can no longer cause a step-out, a correction, a floor restart or a
  desync warning. A living player who differs still counts as before, and so does
  one who is dead on one game and alive on another.
- **Players were held at the door when the server's game died.** The server had
  just said it was loading, which gives any game 60 seconds of silence. The relay
  kept it as world host, and the door waits up to 20 seconds for its decision.
  Relay **1.0.23** gives a server hosting a run **5 seconds** of silence, counted
  only while every player's game is heard from. Then a player becomes world host
  and the door opens. A floor that is slow for everybody does not count against it.
- A server that was only slow stays in the room, is told, ends that run and hosts
  the next one. Players still get the full 60 seconds for a load.

### Added

- `BODY at 1:1560: p1 ... here, ... on slot 1 | prng streams differ: ...` in the
  log, once a floor, when every living spelunker matches and a body does not.
- With `mo_trace.on`, a level's teardown marks each hosted callback it runs. The
  last line of `crash_frame.txt` then says which one was running, or which had
  just returned to the engine.

### Not found

- **What closed the server's game.** Its log ends at `load: PRE_LAYER_DESTRUCTION
  0`: the engine was taking 1-3 apart. The three worlds agreed until then and both
  players' games went through the same load. Room NQQR (dev97) lost a player's game at the
  same point and room UVLQ (dev78) one somewhere in a teardown, so it is older than
  dev115. It can happen again. This build keeps the players going when it does.
- **What parted the two players in the first run**, between 1:2760 and 1:2880, a
  thousand frames after the server had left. With the server gone nothing could settle it. Both
  then died, which ended the run and took everyone to the camp.

### Limits

- Simulated rooms run the shipped Lua through the Python relay. The relay was also
  run on real sockets with a server that goes silent in a load. **None of this has
  been tried in Spelunky 2 yet.** Rollback revision **16** is unchanged.

## 2.0.0-dev115

Room CNKE ran dev114 on all three games. All 17 floors matched, the
simulation game sent 15 door decisions and neither client needed a change.
No desync was logged. This build adds the first server decision that is
applied **during** a level.

The position check covers each spelunker's position, health, layer and mount.
In a simulated room with matching positions, one game had an extra bomb. The
old check said nothing, and only the next door put it right.

### Added

- The simulation game now decides how many **bombs and ropes** each living
  spelunker has. Every 120 frames, players send their counts with the existing
  position check. If the positions match and the counts differ, the server
  sends its counts for that frame. No rollback file, save, replay, floor
  restart or extra wait is involved.
- Players apply the **difference at the checked frame** to what they have now.
  A bomb thrown or picked up while the answer was on its way is kept.
  Duplicate and late answers cannot apply the same difference twice. A lost
  answer is replaced at the next check, two seconds later. A replay that goes
  back past a correction applies it again on the same frame.
- Relay **1.0.22** enables this when every participant supports it and accepts
  it only from the simulation game hosting the current run. The run header
  shows `serversupplies=on`. A change is logged as `SUPPLIES from the server`
  on the player and `SUPPLIES differ` on the server.

### Limits

- This corrects the count and nothing else. A pickup that exists in one game
  only, or a bomb that only one game threw, is still different.
- If two players agree with each other and not with the server, nobody is
  changed during the level. The next door still uses the server's counts.
- A player whose positions differ too is left to the existing recovery. A
  spelunker that died or was revived since the check is not changed.
- The tests run the shipped Lua for three games through the Python relay with
  a simulated engine. **This has not been tried in Spelunky 2 yet.** CNKE
  recorded no supply difference to correct, so it does not show how often one
  happens. Rollback revision **16** is unchanged.

## 2.0.0-dev114

The players reported clean restarts and play through World 2 on dev112.
Dev113 put the simulation game in charge of the destination, seed and
basic supplies. In a three-game test a client could still carry different
equipment through the same exit. No new live failure was reported.

### Added

- The simulation game decides which held item, mount, power-ups, poison
  timer, curse, elixir and Kapala blood each player carries through an
  ordinary exit. Clients correct differences once before loading. This uses
  the existing `floor_go` message and adds no checkpoints or round trips.
- Relay **1.0.21** enables the extra data when every participant supports
  it. The run header shows `servergear=on`. The relay logs how many records
  it accepted and clients log how many they checked as `gear=N`.

### Fixed

- In the simulated disagreement the client now recovers the missing item
  and mount with their metadata, removes a stale power-up and matches the
  server's effects. The matching client makes zero inventory writes.
  Incomplete records cannot clear a player's equipment.

### Evidence and limits

The Lua and Python tests cover the transfer, unavailable fields, malformed
messages and fallback to the basic door. In a local UDP test with four
simulated players, one missed the first decision. The retry delivered it
and all four matched the server. Live play still needs verification.
This change covers ordinary level exits. Mid-level recovery, companions,
money and rollback remain unchanged. Rollback revision **16**.

## 2.0.0-dev113

The players reported successful restarts and play through World 2 on
dev112. In the earlier QVVL run on dev111, both players reached generation
before the simulation game's seed arrived on all six transitions from
1-1 through 2-3. Those floors matched. The timing showed where the server
could take responsibility for the next floor while everyone was still at
the door.

### Added

- The simulation game now decides the destination, adventure seed before
  the load, and each active player's transferred health, bombs, ropes and
  time of death. Clients apply differences once as the door opens. The
  engine takes its usual seed step and handles revivals. No new checkpoints
  or per-frame packets are needed.
- Relay **1.0.20** checks the current simulation host, run ID, screen,
  player readiness and data bounds before accepting one `floor_go`.
  Waiting joiners and departed players have no vote. The bundled test
  player follows a real player's vote. A handoff lets players continue
  with the ordinary barrier.

### Fixed

- A player can use the confirmed decision even if an early readiness
  message arrived before its local transition. The relay stops forwarding
  duplicate votes after accepting a decision. Old votes and decisions
  cannot carry over when the same door repeats after a restart.

### Evidence and limits

Automated tests run the Lua transition code in three simulated games
through the Python relay. One client starts with a wrong branch, seed,
death record and supplies. The next floor agrees after a single engine
step. A matching client never resets its seed. In a local UDP test, all
six loads through 2-3 agreed even when one player missed the initial
decision at two doors and waited for retransmission. Live door timing, branching
exits and revivals still need test 5. Non-level exits and unavailable
destinations use a release without edits. Ordinary runs on relay 1.0.19
keep the older door behavior. Rollback revision **16** is unchanged.

## 2.0.0-dev112

Room QVVL ran dev111 on all three games. The three headers and the relay
startup line show **relay 1.0.18**. It had no run IDs. The seven floors to
2-3, the Quick Restart after death and the Instant Restart all had matching
floor digests across the room.

On the first restart's 1-1, player 1 reached offset 229 before the next
start. With a six-frame delay the last input was due at 234. On the new
1-1, player 2 and the simulation server were waiting for slot 1 at frame 6
with **31 frames spanning 0 to 234** already buffered. Six were the neutral
opening. The new run could not have supplied the other 25 yet. Both runs
numbered their first screen 1. Dev111 kept the first input received for
each frame, so old arrivals could block the new inputs.

At the first recorded position mismatch (1:240), each player's own
character differed from the server's copy and the other character agreed.
The third mismatch triggered the alarm at 1:480. Prediction was off.

### Fixed

- Dev112 rejects the old relay on connection. Install the pack on all
  three games, stop the previous Python process and start the bundled
  **relay 1.0.19**. Check the latest startup line in `server/relay_log.txt`.
- The game waits for the join reply before applying early events. A run
  starts only with the relay's ID for that specific start. The bundled
  test player now negotiates and checks IDs too.
- Each run header has `inputepoch=`. The position alarm reports the
  disagreement without guessing its cause.

### Evidence and limits

Four overlapping old packets reproduced the 31-frame buffer on 1.0.18.
With synthetic button values, old inputs won at 210–234. Relay 1.0.19
rejected all four packets. The logs do not record exact button values.
Stream c8 also differed at engagement on five earlier floors that played
without an alarm. Hosted Lua state sizes already varied before the restart.
Neither observation identifies the action that first changed movement.
Repeat test 5 in game. Rollback revision **16** and relay **1.0.19** are
unchanged. Ordinary play needs no rollback file or drills.

## 2.0.0-dev111

Use **relay 1.0.19** and **dev111** on every game, including the simulation
server. The last playtest was reported smooth. In the earlier SWTL logs, a
single hosted Lua capture averaged 139–160 ms near drill 35. Capturing that
state every two frames would overwhelm the 16.7 ms frame budget.

### Added

- The relay sizes input delay from the active players. With three stable
  recent ping measurements per player it uses one frame of headroom and a
  three-frame minimum. Two steady 50 ms links go from six frames to four.
  Everyone receives one delay for the run. This works without rollback.
- Players can ask the relay to repair a missing input after a 200 ms stall.
  The relay enforces the current world host's authority over floor seeds,
  warps, money and rejoin state. Only the active simulation server sends
  corrections and progress beacons. Players still simulate every frame.
- Optional `predict=4` now saves on demand in preallocated slots. With
  inputs ready, prediction takes zero saves. A known slow checkpoint or
  replay disables new guesses. The hosted Lua walk can stop early, and an
  incomplete save is discarded. The 6 ms save and 16 ms replay limits are
  soft. A native save or a replay already in progress can still take longer.
- `input timing` in each desync log shows the negotiated delay, completed
  waits, time waiting and predicted frames. See TESTING.md tests 5 and 12.

### Fixed

- Resends could contradict the relay's input history or move the departure
  cutoff backward. The first accepted value now drives live delivery, repairs
  and departure tails. A new run ID protects against delayed packets after
  restarts and roster changes.
- Repairs and departures resolve outstanding guesses. Later inputs can no
  longer leave a hole behind the prediction window. A pending replay keeps
  its speculative checksums private.

### Still open

The fake gate's 300-update late-input test took 33 prediction saves versus
212 on dev110 and reached the same final world as lockstep. This counts
saves, not milliseconds in the game. Real controller latency, the effect of
jitter and the cost of native saves still need a live comparison. Full world
simulation remains on every machine.

Rollback revision **16** requires a fresh PASS for prediction or corrections.
For ordinary play leave `mo_rollback.on` absent. The new relay features need
no drills.

## 2.0.0-dev110

From room SWTL on dev109. Both players and the simulation server started together.
Their hosted run digests differed before PRE_LOAD_SCREEN and matched after it.
All 14 floor seed and entity digests matched on all three machines. No position
mismatch, server correction or crash was reported. The relay stays at **1.0.18**.

Both players passed 34 drills. On drill 35, both replays first differed at
23:2449, frame 49 of 119. At 23:2519 only LEVEL_DECO (8) differed. No entities
changed, appeared or disappeared between the two final snapshots. Both players
restored the original world and continued in lockstep.

### Added

- **SETTINGS → AUTO RESYNC FLOOR** lets a party recover from persistent position
  drift without enabling rollback. Off by default. With a simulation server and
  every player opted in, three consecutive checks must single out the same
  player. The server and all other players must agree. If that player cannot
  use rollback corrections, the party can restart the current floor together.
  This costs everyone their progress on that floor. Limited to once per floor.
- A replay that differs only in random streams now names them in the FAIL
  verdict. The detailed report says which side moved since the last matching
  reading when both readings are available. A stream can influence a future
  spawn, so LEVEL_DECO still counts.

### Fixed

- In rooms of three or four players, the server could judge the frame as soon as
  two players disagreed and miss a later player's correction. It now waits for
  all active players. Checksums carry a run token to reject late reports from
  the previous run.
- While qualifying for rollback, keep only checkpoints needed for scheduled
  drills. At drill=10 this saves four captures per ten seconds of continuous
  play. In SWTL the two players averaged about 139 and 160 ms per Lua capture
  near drill 35. Once corrections are active every judged frame is kept.

### Still open

The logs do not identify the code that drew from LEVEL_DECO. Both clients
saw quicksand effects in that interval, but no per-draw trace tied them to
the stream. BSKU's native crash did not recur in SWTL. The new fallback has
been exercised against simulated peers and still needs real gameplay.

Rollback revision **15**. Six fresh identical drills qualify a player for
rollback. Ordinary lockstep and Auto Resync Floor need no drills.

## 2.0.0-dev109

From room BSKU on dev108, with two players and the simulation server. The relay
stays at **1.0.18**. Use **dev109** on all three games.

- The first 1-1 had the same adventure seed and all ten random streams matched at
  `gen[pre]`. By `gen[post]` the worlds differed. Player 1 spawned at (6,117)
  with water on the floor and 61 hosted level callbacks. Player 2 and the server
  spawned at (9,118) on a dry floor with 49 callbacks. Their entity fingerprints
  matched. The server sent four corrections to player 1, who had no current PASS.
- An instant restart on a new seed brought all three games together. Player 1's
  27 drills and player 2's 28 all came back IDENTICAL. The failed drill 16 in
  the accumulated report belonged to an earlier run. Both players earned PASS.
- On sequence 25, player 1 lost their last health at frame 407. Drill 27 ended
  at 719. At 809 all three games lost the body at the same position. Player 1's
  game stopped there. Player 2 waited at 816 until the relay dropped slot 1.

### Fixed

- A hosted mod could take its first rolls from the previous screen before the
  usual floor reseed. On a fresh network run, LOADING, PRE_LOAD_SCREEN and
  PRE_LOAD_LEVEL_FILES now start the mod's Lua random numbers from the agreed
  run seed, separately for each event. The two pre-load passes share an engine
  stream among their callbacks within each pass and put the original streams
  back afterwards. LOADING uses the run seed even when the old worlds differ.
- A restart vote can cancel a screen load. The entity hooks and user data used
  by rollback now stay through the vote and the actual teardown. Old hook
  callbacks and destructor watches cannot act on the next level's entities.
- A player with corrections enabled who got a different map and then a position
  correction requests a floor resync. Coordinates from the other map could put
  a player inside terrain. A floor difference alone still causes no warp.
  Late floor reports, warnings and regeneration requests carry the run token.
- The first floor after a restart gets its own Lua size comparison and player
  history even though its sequence number is 1 again. Waiting for a disconnected
  player no longer makes the callback sweeper replace paused POST_UPDATE hooks.

### Added

- Compare the `first load:` lines in all three logs for the first difference in
  the hosted run state. When the first floor and its hosted callbacks both
  differ, the games suggest Instant Restart. Players still decide by vote.
- Rollback reports mark the room, slot, run and revision. A failure from an
  older revision is identified as outdated before displaying its reason.
- With an empty `mo_trace.on`, the frame where a body disappears gets individual
  callback marks (up to 512 calls). Other frames keep the light trace.

### Still open

The early random draws are a reproducible way to split a first load. BSKU did
not record which draw or earlier state caused its split. A fresh game test is
needed. Windows reported heap corruption (0xc0000374). The last trace mark was
`IN+ mod intro.lua:518 PRE_UPDATE`, which names the first callback of a group.
The game log ends at 13:48:25 with no stack trace. What corrupted memory, and
whether the disappearance or a load was involved, remain unknown.

Rollback revision **14**. The players need six identical drills again.

## 2.0.0-dev108

From room MHFA: 1-1 to 3-1 with the simulation server, on dev107 and the updated
Playlunky. 2.5 loaded and ran on all three machines. The relay is still **1.0.18**.

What happened, in order:

- Both players' drills 1 to 15 came back identical, and their position checks agreed
  with each other and the server through 2-1. The hosted mod's Lua state was the same
  size on both players at every drill up to 2-1 (12,282 tables). At the first drill of
  2-2 it was 10,738 tables on player 1's game and 12,856 on player 2's, with every
  line of their two logs alike until then. From the second drill of 2-2 the entities
  coming and going in a stretch differed between them.
- At 11:2640 player 1's own spelunker was three tiles from where player 2 and the
  server had it. The server corrected player 1: the first corrections taken in a game
  test. The first held for two checks. The second, at 11:3000, put the spelunker five
  tiles up, where it stood on the server, and ten frames later it was gone from
  player 1's game.
- Player 1's drill 16 then went back to the checkpoint of 3000, which was still the
  world before the correction, came back "different", and wrote a FAIL verdict. The
  next position check disagreed, and the floor was resynced ("rolled back to the start
  of the level"). Player 1's rebuilt floor was one entity short of the server's (the
  parachute of the spelunker it had lost).
- The server's game stopped 28 frames into 2-3, in the level this time, with nothing
  after it in its log. The relay dropped it a minute later.
- On 2-4, with no world host, spelunker 1 came out of its coffin at a different height
  on the two players' games, was gone from player 2's 144 frames later, and the
  players' checks disagreed three times: the desync that ended the run.

### Fixed

- **Nothing a hosted mod held weakly was ever collected on a machine with rollback
  on.** A capture held every field of every table, weak or not, and the last record of
  each table was kept for the next capture to compare with. So a mod's weak caches
  only grew, its state with them (10,278 tables at 1-1 and 13,622 at 2-3 in ZMAQ, a
  capture 41 ms and then 88), and the mod went on finding in them what was gone on the
  server, which keeps no saves. Two players' mod states could differ by what each
  one's collector had or had not taken before the first save of a floor, as MHFA's
  did. Now what a mod holds weakly a capture holds weakly: a weak value is walked only
  where something else holds it, and what is kept under a weak key once the key has
  been reached some other way. A load puts back the entries still alive.
- **A drill after a correction went back to the world before the correction.** The
  checkpoint a correction starts from is now kept again with the correction in it, so
  a drill, or a second correction for the same frame, starts from the corrected world.
- **A correction that cost a spelunker its life went on as if it had worked.** A
  spelunker the server has, gone from this machine once the correction is made,
  resyncs the floor at once: that world differs from the server's by more than its
  spelunkers.

### Added

- **Every machine says how big the hosted mods' Lua state is at every floor**, the
  server too, in the floor's block of `desync_log.txt`: `hosted mods' Lua state: T
  tables, F fields and upvalues held strongly; W weak tables with E entries ...`. The
  world host's count goes out with its floor fingerprint, and a machine whose count
  differs says `HOSTED LUA STATE on seq N DIFFERS in size from the world host's`.
  What a mod holds strongly follows from the play, so machines in step count alike:
  the first floor that line appears on is where the mod's state parted. Until now only
  each player's rollback report had the number, and the server had none.
- **The first save's line counts the mod's weak tables**: `N weak tables, M of their
  entries held as weakly as the mod holds them`.

### Not found

- **Why player 1's game parted from the other two on 2-2.** The mod's state differed
  in size from the start of that floor; whether the weak caches were the cause or only
  the first sign, these logs don't say. The new lines will, floor by floor.
- **What stopped the server's game** (2-3 here, 28 frames in; leaving 2-1 in XPUI).
  Its `desync_log.txt` has nothing after the last frame it logged. Its
  `crash_frame.txt` and `crash_notes.txt` from that session would say what was running.
- Why the floor player 1 rebuilt after the resync lacked the parachute the server's
  had.

Rollback revision **13**: MHFA's verdicts (revision 12) no longer count, so the drills
run again.

## 2.0.0-dev107

From a test on dev106 after Playlunky updated: Spelunky 2.5 did not work properly.
Playlunky's changelog for that update ends "Make global `state` and `prng` always use
"local" versions of the data, to hopefully help with online compatibility". Checked
against Overlunky's source (`lua_vm.cpp`, `populate_lua_env`; `prng_lua.cpp`). The relay
is still **1.0.18**.

### Fixed

- **On the updated Playlunky every hosted mod read `state` and `prng` as nil.** Until
  that update everything the engine gives a script was a field of the script's
  environment. Now `state` and `prng` are not: the environment has a metatable whose
  `__index` answers those two names, with the current heap's, afresh on every read.
  The sandbox a hosted mod runs in read our environment with `rawget`, which asks no
  metatable. So 2.5, hosted, stopped at its first `state.` (`attempt to index a nil
  value (global 'state')`), on every machine and on every build of Modded Online, with
  rollback or without. The sandbox now reads the field first and, finding none, reads
  as a script does. It keeps nothing: the engine is asked again on every read, as its
  change means it to be. On an older Playlunky this finds what it found before.

  Modded Online's own code reads `state` and `prng` as ordinary globals and was not
  affected. Of Overlunky's files this build leans on, the ones compared with their
  state three days earlier are unchanged (`lua_backend.cpp`, `entity_lua.cpp`,
  `deprecated_func.cpp`, `savestate.cpp`): entity hooks, `user_data` and save states
  work as before. The update's other lines (`replace_drop`, injection flags) were not
  looked into; Modded Online does not call `replace_drop`.

### Not covered yet

- As dev106: what stopped the server's game leaving 2-1 in room XPUI, and what a
  capture of the hosted mod's Lua state costs. dev106's `user_data` fix has still not
  run in the game with 2.5 working.

Rollback revision **12** (the mod host is part of the code a verdict covers): verdicts
of revision 11 no longer count, so the drills run again.

## 2.0.0-dev106

From room XPUI: 1-1 to 2-3 with the simulation server, on dev105. The relay is still
**1.0.18**. The light trace held: the players never waited for the server (0 holds,
against 40 in ZMAQ), and the server's game ran world 1 at 600 frames in 10 s. The
spelunker lines of the three logs are the same, line for line, through nine screens
(171 lines each): the three worlds agreed to the last frame of 2-1. Leaving 2-1 the
server's game stopped on a black screen. Its log ends `<< preLoadScreen` at 9:1127, the
relay heard nothing from it after that and dropped it a minute later, and the players
went on without a world host. Both players' drills 1 to 10 came back identical. Drill
11 (2-3) came back different, the same on both: an alien that had died in the first
play was alive in the replay, and a snake the first play had was missing. A capture of
the hosted mod's Lua state took 33 to 63 ms on one player's game and 47 to 99 ms on the
other's.

### Fixed

- **A load left every entity's `user_data` as the stretch had left it.** Overlunky
  keeps what a script puts in `ent.user_data` in a map of the script's own, by the
  entity's uid, and erases an entity's when it is destroyed. A save and a load copy the
  heap and the state's own `user_data`, and nothing of that map. dev102 took the one
  for the other, and dev103 listed entity `user_data` as kept by Overlunky's save. It
  is where a mod keeps what it makes of an entity. So after a load:
  - an entity alive through the stretch kept its table as the stretch left it: a
    replay started its counters, flags and timers from the end of the stretch, and a
    drill that went home left them a second stretch on from the server's, the same
    on every player;
  - an entity destroyed in the stretch came back with none;
  - one spawned in the stretch read the stretch's when the replay spawned it again.

  Now the entity classes' `__newindex` is watched, as their `__index` is. Every save
  keeps each entity's `user_data` by uid, and the tables' fields go with the hosted
  mods' Lua state. Every load gives each entity of the save the value it had, clears
  one the save did not have, and clears one whose entity is not there yet the moment
  it is read. What the engine sets itself at a level's start (a player's, carried
  over) is found by reading every entity once a screen. A hosted `ON.USER_DATA`
  callback doesn't run for a load putting one back. No mod is named anywhere.
  `userdata=0` in `mo_rollback.on` turns it off.

  This fits each drill that came back different since dev103 (a monster dead in one
  play and alive in the other), and the server parting from both players after drills
  that had come back identical (ZMAQ). Whether 2.5 keeps its entities' state there is
  not known from here: the report's new line says.

### Added

- **The report says how many entities have a `user_data`**: `entity user_data: the
  first save found one on N entities (M of them the engine's own doing, found by
  reading every entity once: X ms)`, and each drill `(entity user_data over its
  loads: N put back, M cleared, K of entities not in the world loaded, L of those
  cleared when read again; E entities have one)`.
- **Each phase of a load is a line in every machine's `desync_log.txt`**: `load:
  PRE_LEVEL_DESTRUCTION`, `load: PRE_LAYER_DESTRUCTION 0`, ... to `load:
  POST_LOAD_SCREEN`, trace or no trace. XPUI's server log ends before its load's
  teardown, and what could say how far it got was in `crash_frame.txt` and
  `crash_notes.txt` on that box, which the next launch writes over.

### Changed

- **A ledge, a vine or a ladder is not something a spelunker rides.** XPUI's server
  said `riding nothing -> FLOOR_GENERIC` and the like 150 times in nine screens,
  against 21 lines about health, layers and held things, and a floor says only 120
  lines. Its place is still where it hangs.

### Not found

- **What stopped the server's game leaving 2-1.** Nothing in its log after our own
  PRE_LOAD_SCREEN step. The three worlds agreed until then, player 2 had died on that
  floor on all three, and both players' games went through the same load. Room XWKS's
  server stopped in a load too (dev100). The server box's `crash_frame.txt` and
  `crash_notes.txt` from that session would say which phase, if they are still there
  (`.prev.txt` after one relaunch).

### Not covered yet

- What a capture of the hosted mod's Lua state costs (as dev105): 33 to 99 ms every
  two seconds.
- A userdata object a mod changes in place (a `Vec2` it keeps and writes to).

Rollback revision **11**: XPUI's FAIL verdicts (revision 10) no longer count, so the
drills run again.

## 2.0.0-dev105

From room ZMAQ: 1-1 to 2-3 with the simulation server, on dev104. The relay is still
**1.0.18**. Both players' drills 1 to 12 came back identical. From 2-1 on, both players
froze for about 0.7 s every two to three seconds, 40 times in the run:
`holding for the simulation server: it is 181 frames behind`. The server's game ran
world 2 at 24 to 43 frames a second. On 2-3, at 15:1800, the server disagreed with both
players, with no drill come back different on that floor. dev104's new line said what
differed: on the server spelunker 1 was dead at (8.96, 92.49); on both players it was
alive with one health at (12.22, 94.35), riding something. The check at 15:1680 had
agreed, and no drill ran between the two. Three checks later the server stepped out.
Drill 13 then came back different on both players, 8 s after the server had gone.

A capture of the hosted mod's Lua state took 34 to 65 ms on average on one player's
game and 41 to 88 ms on the other's, a checkpoint every two seconds, growing with the
mod's state (10,269 tables at 1-1, 13,622 at 2-3).

### Fixed

- **The crash trace slowed the server until the players had to wait for it.**
  `mo_trace.on` wrote to the disk twice for every call of every hosted callback, some
  hundreds of calls a frame. ZMAQ's logs measured it on one callback of the content
  mod at the same moment: 2 us a call on the player with no `mo_trace.on`, 15 to 28 us
  on the player with it, 30 to 60 us on the server with it. An empty `mo_trace.on` is
  now the **light** trace:
  - Modded Online's own callbacks are marked as before;
  - a run of the hosted mod's callbacks is one mark, `IN+ mod <the first one>`: the
    game ended in that callback, in a hosted callback after it, or in the engine
    between them.

  A line `full` in `mo_trace.on` marks every hosted call singly, as before. The log's
  header says which is on, and the next session explains an `IN+` mark.

### Added

- **Every machine says what happens to each spelunker, on the frame it happens**:
  `SPELUNKER p1 at 15:1723: health 1 -> 0 | at 8.96,92.49`, and the same for a layer
  change, a mount, a held thing, and a spelunker gone or back. ZMAQ's three logs had
  nothing about spelunker 1 between the check that agreed and the one that did not.
  Lined up by `seq:offset`, the three logs now show the first frame the worlds part
  and what it was. Measurement only; a rollback replay says nothing.

### Not covered yet

- **Why the server and the players parted on 2-3.** No drill had come back different
  there, so dev104's rule (the server holds against players a failed drill touched)
  did not apply, and the server stepped out as before. Either an identical drill
  leaves something behind too, or the server's world went its own way. The spelunker
  lines are there to tell which frame, and what.
- **What a capture of the hosted mod's Lua state costs**: 35 to 90 ms every two
  seconds, on both players' games. It walks all of the mod's state each time.
- Why a drill's replay parts from the first play (as dev104).

Rollback revision **10** (how a hosted callback is marked is part of the code a
verdict covers): ZMAQ's verdicts (revision 9) no longer count, so the drills run again.

## 2.0.0-dev104

From room JOSE: 1-1 to 2-4 with the simulation server, on dev103. The relay is still
**1.0.18**. The hosted mod's Lua state was kept: the first save kept 10259 tables,
62613 fields and upvalues and 10874 upvalues of 9226 functions, with no coroutines. That
first capture took 62 ms on one player's game and 135 ms on the other's, every table
new. Both players' drills 1 to 13 came back identical. Drill 14 (2-4) came back
different, the same on both games. Its replay parted from the first play 51 frames in,
in the PARTICLES and AI/EXTRA_SPAWNS streams, after 76 rubble and 57 blood had gone.
Both games went back to the world they had left, identical. The next three position
checks agreed. Then, 480 frames after the drill, both players agreed with each other
three checks in a row and disagreed with the server, and the server stepped out of the
run. ZRWX (dev102) had gone the same way, 4 s after its drill 13.

### Fixed

- **After a drill that came back different, the server stepped out in favour of the
  worlds the drill had touched.** Drills fire on the same frame of a level on every
  player's game. So a drill that comes back different does so on all of them alike, and
  whatever going home misses, they all keep alike. Their checks then go on agreeing with
  each other, and the watch after such a drill counts only disagreements among players,
  so it never fires. The simulation server drills nothing, so it was the one world the
  drill had not touched. Yet two players agreeing against it was enough for it to step
  out. Now:
  - for the rest of that floor, a player's position checks carry a mark saying a drill
    came back different there;
  - the server needs two players without that mark to outvote it. Otherwise it holds,
    says so, and sends the players a correction;
  - a player with the mark resyncs the floor from the server's world on that
    correction, whether or not corrections are on.

  No mod is named anywhere.

### Added

- **The server says what differed when every player disagrees with it.** It logs its
  own spelunkers (position, health, layer, mount), the first player's, which random
  streams differ, and which players had a drill come back different on that floor, in
  `desync_log.txt`. JOSE's step-out left three hashes and nothing else to go on.
- **Each drill says what keeping the hosted mods' Lua state costs**: `(hosted mods' Lua
  state since the last drill: N captures, X ms on average, Y ms at worst; T tables, C
  changed at the last)`. JOSE's report gave only the first capture's cost. The players'
  worst frame in each 10 s window was 150 to 250 ms while drills ran, and 30 to 45 ms
  once they stopped.

### Not covered yet

- Why a drill's replay parts from the first play at all. Every one so far parted in the
  PARTICLES or AI/EXTRA_SPAWNS stream: JOSE's 51 frames in, ZRWX's 2, AQMB's 34, XWKS's 8.
- What going home after such a drill leaves behind. The world comparison found the
  world it left identical, and yet 480 frames later the players' spelunkers were not
  where the server's were. The server's new log line is the measure of it.

Rollback revision **9**: JOSE's FAIL verdicts (revision 8) no longer count, so the
drills run again.

## 2.0.0-dev103

From room ZRWX: 1-1 to 2-1 with the simulation server, on dev102. The entity hook watch
held in the real game: 1735 entity metatables watched, the self-check passed, and a
read of an entity's field cost 220 ns watched against 200 ns unwatched. Both players'
drills came back identical 12 times, over stretches where up to 11 hooked entities
came and went. Drill 13 (2-1) came back different, the same on both games. Its replay
parted from the first play two frames in, in the particle stream. In the first play,
in that stretch, player 2's ghost had taken a hired hand over and come back as a
spelunker; the replay ended with no such spelunker. About four seconds later the
server's position checks disagreed with both players three times, and the server
stepped out of the run. The relay held and is still **1.0.18**.

A load had put the engine back to the checkpoint, but not the content mod's own Lua
state. The replay ran the mod from where the stretch had left it. Going home then
left both drilling players' mod state as the replay had made it, unlike the server's.

### Fixed

- **A load left a hosted mod's own Lua state as the stretch had left it.** Every save
  now keeps everything the mod can reach: its globals, its modules, and every function
  of its own that anything holds (its callbacks, timers and entity hooks, and what the
  engine holds of it). That reaches its counters, flags and tables through table
  fields, metatables and its closures' upvalues. Every load puts it all back in place,
  so the engine's closures still hold the same tables. No mod is named anywhere: what
  is kept is whatever a hosted mod's own code can reach, and it stops at our state,
  Lua's libraries, the engine's API and our own functions.
- **A callback the mod registered inside a stretch ran from the replay's first frame,
  and twice after it.** **One it cleared inside a stretch was missing from the replay
  until then.** Overlunky keeps `set_callback`, the spawn and tile-code callbacks
  outside the saved game, as it keeps timers and entity hooks. Each now reaches the
  engine through a gate of ours. While a save may still be loaded, a clear only shuts
  the gate. Every load opens the ones its save had open and shuts the rest, and the
  ordered passes list the mod's callbacks again in the order they were registered. A
  shut one no remaining save can want is cleared for good. Without rollback, a clear
  is the engine's at once, as before.

### Added

- **The first save says how big the mod's state is**: `hosted mods' Lua state: the
  first save kept N tables, M fields and upvalues, K upvalues of F of its functions; a
  capture took X ms`. A capture copies only the tables that changed since the last.
- **Each drill says what its loads put back**: `(hosted mods over its loads: Lua state
  put back in N tables and M upvalues; K of their registrations shut, L opened again)`.
- **`luastate=0`** in `mo_rollback.on` turns both off; the drills then behave as on
  dev102.

### Not covered yet

- A coroutine's own stack, which Lua can't put back (the report counts coroutines).
- A table changed in a stretch that grew past its size may afterwards be walked by
  `pairs` in another order; a drill counts those.

Rollback revision **8**: ZRWX's FAIL verdicts (revision 7) no longer count, so the
drills run again.

## 2.0.0-dev102

From room AQMB: 1-1 to 1-4 with the simulation server, on dev101. Relay 1.0.18 ran on
Python 3.14 with its new event loop and kept its log. Both players' drills came back
identical 7 times. Drill 8 (1-4) came back different, the same on both games: three
butterflies, a slime and two scorpions had moved. Its replay first parted 34 frames
in, in random stream 5 (now named AI/EXTRA_SPAWNS on both machines). In that stretch
21 entities went (19 rubble, a crate, bones) and 2 came, all but a pickup effect of
types the content mod's spawn callbacks watch. The relay is still **1.0.18**.

### Fixed

- **A load left the entity hooks of every mod as they were.** Overlunky keeps the
  hooks a script puts on one entity (`set_pre_kill`, `set_post_update_state_machine`,
  any `set_pre_`/`set_post_` method, `set_pre_virtual`) by the entity's address,
  outside the saved game. A load doesn't touch them, so:
  - a replay that went back over an entity's spawn ran that entity's hooks twice;
  - a replay that went back over its death ran it with none;
  - a drill that went home kept the doubled ones.

  Now every entity class in our Lua state is watched, whatever the mod. Each hook
  reaches Overlunky as a proxy that runs the mod's function only while it's on.
  Every save keeps which hooks are on, and every load turns on the ones that were on
  then and turns off the rest. An entity destroyed since the save is hooked again,
  with the mod's own function and closure. Overlunky's deprecated per-entity globals
  go through the same ledger. No mod is named anywhere: it covers 2.5 and any other
  hosted mod, and our own door hooks.
- **A hook that cleared itself with a bare `clear_callback()` kept running in a
  replay.** In a replay every hook runs inside our own callback, where the sandbox
  refused bare clears. A watched hook's own clear now goes through. A clear made by
  an engine callback the hook set off is still told apart.

### Added

- **Each drill says what its loads did to the entity hooks**: `(entity hooks over its
  loads: N turned off, M turned back on, K hooked again)`.
- **What watching costs**, once a run: `entity hooks: a read of an entity's field
  costs X ns watched, Y ns unwatched`. Watching means one Lua call on every read of
  an entity's field. `hooks=0` in `mo_rollback.on` turns it off, and the drills
  behave as on dev101.
- **The watch checks itself** on the first entity there is. If reading through it
  doesn't match what the class reads, it takes itself off and says why.

### Not covered yet

- What a mod keeps in its own Lua tables across a load. A drill that still comes back
  different on dev102 is the measure of it.
- Hooks on an entity's rendering (`RenderInfo`). They only affect drawing.

Rollback revision **7**: AQMB's FAIL verdicts (revision 6) no longer count, so the
drills run again.

## 2.0.0-dev101

From room XWKS: 1-1 to 2-3 with the simulation server, on dev100. Both players' drills
came back identical 15 times. Drill 16 (2-1) came back different, the same on both
games: a tadpole and eight other entities had moved. Its replay first parted from the
first play eight frames in, after the update, in random stream 5, and nothing else
read had parted there. Both games went home to the world they had left. Then the
server's game stopped while loading 2-3, and six seconds later neither player heard
the relay any more. The run was lost. The relay is now **1.0.18**.

### Fixed

- **The relay went deaf when a game on its own machine died.** The relay runs on
  the SERVER box, next to the server's game. On Windows, a send to a local port that
  has just closed comes back to the sender as a ConnectionResetError on its next
  receive. asyncio's default Windows event loop stopped receiving for good on that
  error until a recent Python fixed it. So the relay kept sending, heard nothing,
  and stalled both players, in a room built to go on without its server (test 6d).
  On Windows the relay now runs on a selector loop, which reports the error and
  goes on receiving. Test 6h ends the server's game the way a crash does.
- **A room whose upkeep raised an error ended the relay**, and every room on it.
  The error is now logged, and the relay carries on.
- **A drill's trace line was in `desync_log.txt` twice.**

### Added

- **The relay keeps its own log**, `server/relay_log.txt` (2 MB, two older copies
  kept). Each start says which Python it runs on and which event loop. The console
  was the only record before.
- **Every drill says which entities came and went in the stretch it played again.**
  For a drill that came back different it lists them by type, and `*` marks the
  types the content mod's spawn callbacks watch. See "Entity hooks across a load"
  below.
- **The world comparison gives each entity that differs a line of its own**, with
  every field by name, in a fixed order. Drill 16 showed four fields of the tadpole
  and nothing of the eight others, and the two players listed the fields in
  different orders.

### Changed

- **A random stream with two names is called by both.** Overlunky names stream 5 both
  AI and EXTRA_SPAWNS. Player 1's report said one and player 2's the other, by
  whatever order the table listed them in. It is `AI/EXTRA_SPAWNS (5)` now.

### Found: entity hooks across a load

Overlunky keeps the hooks a script puts on one entity in maps keyed by the entity's
address, outside the game's heap, and erases them when the entity is destroyed. A
save and a load copy the heap (and each script's `user_data`), not those maps. So a
replay over a stretch where a hooked entity spawned runs that entity with its hooks
twice. The first play's are still there, and the spawn played again adds a second
set. A drill that then goes home keeps them doubled, on that machine only. A replay
over a stretch where a hooked entity died runs it without its hooks at all. 2.5 and
its Custom Entities library hook what they spawn. That fits drills that come back
different only now and then. It also fits the server disagreeing with both players
once at 1-4, right after both had drilled there. PHASE2_3.md has the details. The new
drill lines are there to check it before the hooks are put right.

### Not found

- **What stopped the server's game on the 2-3 load.** Its log ends right after the
  floor was generated, with nothing in any log on that box. Test 11 now puts
  `mo_trace.on` on the SERVER box too.

Rollback revision **6**: XWKS's FAIL verdicts (revision 5) no longer count, so the
drills run again.

## 2.0.0-dev100

From room REGR: 1-1 to 4-1 with the simulation server, on dev99, with no desync. Both
players' drills came back identical 18 times, the same drills on both games. Drill 19
(4-1, a floor of flowing lava) came back different, again the same on both games. Each
game went back to the world it had left, compared it (identical), and stayed in step
with the room: no resync was needed, no position check disagreed, and the run went
on until it ended on 4-1. The relay is still **1.0.17**.

### Added

- **A drill that comes back different says where its replay first parted from the
  first play.** A drill compares only the frame it comes back to, so it says what
  differs there, not where that began. Drill 19's replay came back with the static-
  and stream-lava sound sources moved, a lamp flame's flags changed, 10 entities
  missing and 38 extra, and the PARTICLES, ENTITY_VARIATION, LIQUID and LEVEL_DECO
  random streams apart. Through the stretch a drill is to play again, every frame is
  now read after its update and after its GAMEFRAME pass: the random streams and the
  camera, and after the update the liquids and the number of entities. The replay
  reads the same points. The report says where each of those first parts, in order:
  `the replay first parted from the first play at s:f, after its update (frame N of
  the 119 replayed): ...`, then `then at s:f, ...`. A drill whose replay came back
  identical says nothing more. This only measures: a drill costs a little more on a
  floor with a lot of liquid.
- **What's missing and extra after a drill is named by type,** and entity types in
  the report have their names: `missing: 912 LIQUID_LAVA x8, ...`, `uid 4358 type 869
  LOGICAL_STATICLAVA_SOUND_SOURCE x: ...`.

### Not found

- **What makes a replay on a floor of flowing lava come out otherwise.** The streams
  that parted aren't drawn from by the spelunkers or the monsters, and nothing that
  the position checks look at differed. The next drill that comes back different
  says where it began.

Rollback revision **5**: REGR's FAIL verdicts (revision 4) no longer count, so the
drills run again and earn a verdict again.

## 2.0.0-dev99

From room OAJZ: 1-1 to 4-3 with the simulation server. Player 2's drills came back
identical 22 times, then drill 23 came back to another world, and from there player 2
was on a world of its own until the run ended. Player 1 made no drill at all. The relay
is still **1.0.17**.

### Fixed

- **A drill that came back different left its machine on another world.** On player
  2, drill 23 (3-1, the first drill with a layer-door travel inside the stretch it
  played again) came back with 23 entities different, 17 missing and 6 extra. The game
  went on from that replayed world: from the next position checks on, player 2's
  spelunker had one heart less there than on player 1's machine, floor after floor.
  A drill now keeps the world it leaves in a save of its own (the fourth slot; the
  checkpoints keep the other three), with all of our state, and goes back to it once
  it has compared, whatever it found. After a drill that came back different, the
  world is compared again once back: if it still differs, the floor is resynced; if
  not, the next three position checks are watched, and one that disagrees resyncs
  the floor.
- **The resync asked for after that drill was never sent.** It was asked for from
  inside the replay, and nothing goes out to the network while one runs. It's asked
  for after the replay now. Every resync request, refused or sent, and the world
  host's answer, is in the log.
- **Player 1 refused every drill.** Its replay cost came from the revision-2 verdict
  on that machine (59.4 ms a frame, measured with dev97's one-frame drills), so each
  drill was over the 1200 ms budget. A verdict's figure now counts only for these mods
  on this rollback revision. A drill that isn't made is in `mo_rollback_report.txt`
  (the first three, then every tenth).

### Changed

- **A hosted mod's timers are ours, not the engine's.** Overlunky keeps a script's
  timers outside the saved game: `set_timeout`/`set_interval` count the level's
  frames, `set_global_interval`/`set_global_timeout` the frame counter, which a load
  takes back. So a replay never saw a timeout fire that had fired after its
  checkpoint, saw one set inside the stretch fire twice, and had the engine fire level
  timers inside `update_state()`, ahead of the replayed frame's own passes. The
  global ones stood still through a replay, and as long again after it. 2.5 sets 5
  to 409 timeouts a floor. Every one is now kept in Lua (level timers only in a room;
  alone they stay the engine's), run in the order the mod set them by one engine
  timer of each kind, so in the same place in the frame as before. A rollback keeps
  them and puts them back, and runs a replayed frame's timers at that frame's turn.
- **Our per-frame polls run inside the GAMEFRAME pass,** before the hosted mod's
  GAMEFRAME callbacks (2.5's ON.FRAME hooks are among them), in the same place in the
  first play and in a replay. The engine used to run them wherever its hash map put
  them, and a replay ran them after the mod's. One of them carries out layer-door
  travel.

### Not found

- **Exactly what made drill 23 come back different.** It was the first drill with a
  layer-door travel inside its stretch, and both changes above were in play there.
  The next session's drills say whether anything else is.
- The server stopped when the laptop running it went to sleep.

Rollback revision **4**: no verdict measured before counts, player 2's FAIL from OAJZ
and player 1's revision-2 PASS included. The drills earn one again.

## 2.0.0-dev98

From room NQQR, the first session with rollback on: on the player whose report came
back, all nine drills returned to the world they left, and six earned a PASS in the
room. The relay is still **1.0.17**.

### Fixed

- **Every drill replayed a single frame.** Drills fired one frame after a checkpoint
  (601, 1201, ...), so each went back one frame. That's a load and little else. They
  now fire on the frame before the next checkpoint, and each plays about 2 seconds
  (119 frames) again.
- **The earned verdict said a replayed frame costs 59.4 ms.** The drill's own
  comparison of the whole world was timed as part of the replay, and with one frame
  per replay it was nearly all of it. That figure is the estimate a correction is held
  to until this game has replayed one of its own, so any correction longer than
  about 20 frames would have been refused as over budget. A replayed frame is now
  timed without the load and without the drill's comparison.
- The self-test's "not run again" line is said only in a singleplayer game, and per
  rollback revision.

### Added

- **Crash breadcrumbs for rollback** (with `mo_trace.on`): `crash_frame.txt` marks
  every save, load and replay (`IN rollback:load`), and `crash_notes.txt` gets a line
  for every load and for how its replay ended.

### Not found

- **Player 1's game closed loading 1-5 from transition 4.** `crash_frame.txt`: `OUT
  load:PRE_LAYER_DESTRUCTION 0`. Our callback for the transition's teardown had
  returned, no content mod callback was running, and the engine died tearing the
  layer down. Nine drills had loaded on that run, the last on 1-4. Nothing ties them
  to it, and nothing rules them out: next time, `crash_notes.txt` will show whether a
  load came near.
- The other player waited about a minute before the relay dropped the crashed one.
  That's the loading grace: a game that has said it's loading a screen gets 60 s,
  because a slow floor and a crash look the same from outside.

Rollback revision **3**: the PASS NQQR earned with one-frame drills doesn't count.
The drills earn it again.

## 2.0.0-dev97

From room XXDE: 1-1 to 3-2, ten floors, with every floor's fingerprint the same on
all three machines, and no desyncs, corrections, errors or holds for the server. The
relay is still **1.0.17**.

### Changed

- **Drills no longer wait for the solo self-test; they earn the verdict.** It's the
  third session in a row where neither player had a verdict, so `drill=10` did
  nothing, and nor did anything else of rollback. Drills compare the whole world in
  the room itself, which is the check the self-test makes, so they stand in for it:
  - Six identical drills, and none different, write a PASS for these mods on this
    rollback revision, and corrections switch on ("Rollback: 6 drills came back
    identical -- corrections are on"). Never over a verdict that was measured.
  - One drill that comes back different writes a FAIL over anything, stops the
    drills, and resyncs the floor, since that machine's world is no longer the
    others'.
  - No drills against a FAIL for these mods on this revision.
  - Drills keep their own checkpoints now, with or without corrections.
  - At the first level: `Rollback drills on, every 10 s: corrections start after 6
    identical ones`.
- **Test 10 (the solo self-test) is optional.** Test 11 no longer needs it.
- Rollback revision **2**: a verdict from revision 1 doesn't count.

## 2.0.0-dev96

From room CAVX. 1-1 to 1-4 with the simulation server, no crash and no desync: every
floor's fingerprint was the same on all three machines. But neither player had a
self-test verdict for this build, so the drills asked for (`drill=10`) never ran.
That's the second session in a row with rollback asked for and off. The relay is
still **1.0.17**.

### Changed

- **A verdict no longer dies with every build.** It holds for the *rollback revision*
  it was measured on (`Rollback.REVISION`, `rollback=` in the verdict file), not for
  the Modded Online version. The revision names the code a verdict vouches for:
  `rollback.lua`, the host the hosted mods run in, the world capture, and what of the
  gate and of eventSync a load puts back or a replay runs. `tests/test_rollback.py`
  keeps a hash of that code, so it can't change without the number. A verdict from
  before revisions doesn't count: run 10b once more.
- **A room says on screen whether rollback is on**, at the first level of every run:
  `Rollback on: corrections, a drill every 10 s`, or `Rollback off:` and why. Before,
  only `mo_rollback_report.txt` said so.
- **Drills check the whole world.** Each one compares the world it left with the world
  the replay comes back to, entity by entity, as the self-test does, and says so in
  `mo_rollback_report.txt` (`drill N at s:f: ... IDENTICAL`). The other machines'
  checksums see only the spelunkers.

### Fixed

- **A rollback across a sweep frame kept what the first play had destroyed.** The
  leaked-entity sweep remembers which frame it last ran on, and since when each
  parked entity has been out there. A load put the entities back but not that memory,
  so a replay crossing a sweep frame skipped the sweep. That machine's world kept
  entities everyone else's had destroyed. The solo self-test couldn't see it: the
  sweep only runs in a room's run. That memory is now part of what a rollback keeps.
  It only matters once more than 1000 entities are parked (the Dwelling lair boss).
- **A rollback no longer leaves references to lights it took away.** The back-layer
  lights are engine objects owned by the level. A load puts the level back to before
  any made since, and refreshing one of those writes into memory that isn't a light
  any more: a native crash, with a player in the back layer during a rollback. A load
  now drops every reference, and the lights are made afresh.

## 2.0.0-dev95

From room XYSS, the first session on dev94. The relay is still **1.0.17**.

### Fixed

- **A player who left held everyone else on the transition.** Player 2's game
  closed by itself as they went through the exit of 1-1 in the second run. The relay
  dropped them, player 1 and the server went on, and then both stood on the
  transition "waiting for the other players before leaving": for a ready from player
  2, who could never send one. The transition barrier counted the run's whole roster,
  and a player who leaves stays in it (marked gone). It now skips anyone who has left,
  as the restart vote already did. Before, only its 20 s give-up let anyone out.
  Player 1's game also ended without a clean close about 10 s into that wait.

### Not found

- **Why player 2's game closed.** Nothing in any of the three logs points at it. There
  was no Lua error and no breadcrumb, and player 1 and the server simulated the same
  frames without trouble, so it happened in something only player 2's game did:
  drawing, the camera, sound. Rollback wasn't involved. Neither player had a self-test
  verdict for dev94, so corrections and drills were off (`the self-test has not been
  run`). With `mo_trace.on`, `crash_frame.txt` names the callback that was running
  when a game dies (TESTING.md test 11).

## 2.0.0-dev94

Both player machines passed the self-test on dev93 with Spelunky 2.5: 6 trips of 6
identical. The relay is still **1.0.17**. A verdict counts only for the build it was
measured on, so run test 10b again on both player machines first. It's three levels
of a singleplayer game.

### Added

- **Drills** (`drill=N` in `mo_rollback.on`, TESTING.md 11a): in a room, a player's
  game goes back to its latest checkpoint every N seconds of a level and plays
  forward again with the same inputs. Its world has to come out as it was, and the
  other machines' checksums say whether it did. The solo self-test can't show this,
  because alone the lockstep gate (whose state a load puts back too) isn't engaged.
  And a session may have no desync for a correction to fix. Off unless set. Needs the
  verdict.

### Fixed

- The dev93 note blamed the FX draws on 2.5's rocket nozzle effects. The second run
  named a different 2.5 callback in the same place: the label is just whichever of
  its callbacks the engine reached last before its own code drew. The draw itself is
  the engine's, outside the update, as dev93 said.

## 2.0.0-dev93

The relay is still **1.0.17**. Run test 10b again on both player machines: a verdict
counts only for the build it was measured on.

### Changed

- **A difference in the FX random stream alone no longer fails a self-test trip.**
  dev92's probe found where it comes from. On machine 2's 1-3, FX was drawn on 14
  frames of 120 after every one of the frame's callbacks, by the engine's own code,
  outside the update a replay redoes, while 2.5's rocket nozzle effects ran. Every
  other draw, from every stream, was inside the update, which a replay redoes. A draw
  that follows each machine's own game loop already differs between machines in plain
  lockstep, and the replayed world (every entity, the level, 2.5's run state) came out
  identical while FX was out of step. The report still says when FX differs. Every
  other stream still fails a trip if it differs.

## 2.0.0-dev92

A diagnostic for the self-test. The relay is still **1.0.17**. Run test 10b again on
both player machines; a verdict counts only for the build it was measured on.

### Added

- **The self-test reports who draws from the game's random streams.** With dev91 the
  replays reached the same world, entities and level alike, on 4 trips of 6. On the
  other 2, two of the game's random streams ended up elsewhere: FX, and on one trip
  EXTRA_SPAWNS too. Something draws from them outside what a replay redoes. While a
  trip records, the self-test now reads the ten streams at fixed points of every
  frame: our gate's PRE_UPDATE, our POST_UPDATE, after all of GAMEFRAME, our FRAME,
  GUIFRAME and input callbacks, and before and after every one of a hosted mod's
  callbacks, by name. The report lists every stretch between two readings where a
  stream moved, and on how many frames. A draw between our gate and the end of
  GAMEFRAME is the update's, and a replay redoes it. One anywhere else (drawing the
  screen, reading input, a mod's GUIFRAME) is not redone.

## 2.0.0-dev91

Fixes from the first rollback self-tests (TESTING.md test 10, with Spelunky 2.5). The
relay is still **1.0.17**. A verdict counts only for the build it was measured on, so
run test 10 again on every player machine.

### Fixed

- **A replay skipped two kinds of callbacks every frame.** One machine passed and the
  other failed: same entities, same level, but the game's random generator ended up
  somewhere else. The report showed why: per `update_state()`, POST_UPDATE 0.00 and
  GAMEFRAME 0.01.
  - **POST_UPDATE:** the replay runs from inside our own POST_UPDATE pass, so the
    engine's POST_UPDATE inside it found that pass busy and ran none of the ordered
    callbacks: ours, and 2.5's.
  - **GAMEFRAME:** the engine runs it only when its frame count has moved on. Inside
    one rendered frame that happens once, so the first replayed frame had a
    GAMEFRAME and no other did. A hosted mod's clock moves on at GAMEFRAME, so 2.5
    read one frame number for the whole replay. Whatever it, or we, do there (2.5's
    own draws from the game's random generator, our layer-door travel) wasn't done
    again.
  - Now the replay runs both itself, once per replayed frame, in the order a room
    runs them, and the engine's own firings of them are let go. It starts with the
    GAMEFRAME of the frame the checkpoint was kept on, which was still to come when
    it was kept.
- **A replay ran the whole POST_UPDATE pass a second time in that frame.** The
  replay's own PRE_UPDATEs ended the pass it ran inside. When the engine then reached
  the rest of that pass's callbacks, it started a new one, running the mod's callbacks
  and ours again.
- **The report names the random-number streams that differ** (`PRNG_CLASS`), instead
  of only saying "prng DIFFERS".

## 2.0.0-dev90

Phases 2 and 3 of the simulation server, a first cut (`PHASE2_3.md`). The server is
now **1.0.17**, and every game needs dev90. None of it runs unless `mo_rollback.on`
is in the pack folder, and none of it is used in a room until a solo self-test has
passed on that machine, with those mods, on this build (TESTING.md tests 10 to 12).

### Added

- **Rollback** (`src/rollback.lua`). A game can go back to a lockstep frame it kept
  and play forward again with `update_state()`, many frames inside one rendered
  frame. What it keeps is the engine's own save state of the level, plus what that
  doesn't hold: the gate's frame and what it did to departed players' spelunkers,
  the layer doors' per-frame state, and each hosted mod's determinism clock. While
  it replays, nothing is recorded, sent or waited for.
- **The self-test** (solo). On each of the first three levels, two seconds are
  played, then gone back over and played again with the same inputs, and the two
  worlds compared: entities, the level, the hosted mods' run state. It reports what
  differs, what a save, a load and a replayed frame cost, and how many update
  callbacks `update_state()` fires, and writes `mo_rollback_verdict.txt`. A trip
  cut short (the player leaves the level, or dies) isn't counted. Once it has
  passed, it isn't run again.
- **Phase 2: corrections from the server.** The server judges every player's
  position checksum against its own, as in dev88. Now a player whose spelunkers
  moved differently is sent the server's exact values for that frame (`fix`). With
  rollback on, the player goes back to its checkpoint of that frame, takes them,
  and plays forward to where it was: one short freeze where the floor used to be
  resynced.
  - Some things a field write can't put right: a spelunker dead on one side, on
    another layer, or riding or holding something else. Those resync the floor
    instead, and so do a correction that can't be made and a fourth on one floor.
  - Without rollback, the player only logs what differed.
  - A server that differs from every player still steps out, as before.
- **Phase 3: prediction** (`predict=N` in `mo_rollback.on`, up to 6 frames). A
  player missing the other's input for the next frame plays on with a guess (their
  last input) instead of waiting. When the real input differs, the game goes back
  and puts it right.
  - Guesses are made only on levels, never under a mod's own menu, and never on
    the server.
  - A checksum of a frame played on a guess is held until the guess is confirmed.
  - A level that ends on a guess is gone back over and finished in plain lockstep.

### Relay (1.0.17)

- The server's `fix` is held back, like its checksums, while it is out of the run
  in progress.

Not yet tried in game.

## 2.0.0-dev89

Fixes from room MQWI, the second test with two players and a simulation server. The
server is now **1.0.16**, and every game needs dev89.

### Fixed

- **After a restart the server built a different 1-2 and stepped out ("the server
  left").** The party wiped at 2-1 and Quick-Restarted from the death screen. The
  server's party died on the same frame, but its game then went on from its death
  screen to the camp, as a server between runs always did, so it came into the next
  run from the camp while the players came in from the death screen. 1-1 matched.
  1-2 did not: same seed, same inputs, but the players' games spawned a vault and
  the server's didn't (`quest_flags` 0x14 against 0x10), because what Spelunky 2.5
  does with a floor also depends on where the game has been. The server saw every
  player's floor disagree with its own and stepped out, as it should.
  - The server now **stays on its death screen** after a wipe, until the lobby host
    goes to the camp, and then follows them.
  - **A run start names the players' screen** (`run_start.from`: `camp`, `death`
    or a floor, `level`), and **the server says where it is** (`at`, every second
    and on every change).
  - **The relay starts the run with the server only from the same screen.** It
    waits up to 5 s for a server on its way there (still finishing the run that
    ended, or following the host to the camp), and the players see "Waiting a
    moment for the server to get here...". A server that can't get there sits that
    run out: the players play it in plain lockstep and are told, the server waits in
    the camp, and the next run started from the camp brings it back.
  - The server checks the screen again itself before it warps, and steps out of a
    run that started from somewhere else instead of building another world.
- **The server ran about a second behind after a restart.** It was the extra camp
  load above.
- **The server no longer ends a run before its own party has died.** It simulates
  only from the players' inputs, so it can be a moment behind them, and it was told
  the run was over (`run_over`) the instant the last player's game ended it. Then it
  never reached the death screen a Quick Restart starts from. The relay now gives
  it 4 s to finish the run in its own world, and its own game ending the run settles
  it sooner.
- **Nothing from the server's world reaches a run it is not in.** While it is out
  of the run in progress (sat out, stepped out, or still finishing the last one), the
  relay holds back its floor seeds, floor fingerprints, warps and beacons. Its lobby
  messages, such as asking for the room host's save, still go through. Floor seeds
  now also carry the run they belong to, so a seed from the last run that arrives
  after the next run has started is not used for this run's floor of the same
  number.
- **A server a screen behind no longer stands a departed player still too early.**
  From the moment their `player_left` arrived it treated their spelunker as gone,
  even on a screen they had played in full, and its world parted from the players'.
  It now does so only past their last frame, and asks the relay for any of their
  frames it is missing. The relay keeps the inputs of a player who has left the room
  until the next run starts.

Not yet tried in game.

## 2.0.0-dev88

Fixes from room EVVR, the first test with two players and a simulation server. The
server is now **1.0.15**, and every game needs dev88.

### Fixed

- **The simulation server got stuck on 1-3 and never came back.** Its game ran at
  55-58 fps with Spelunky 2.5 against the players' 60. Nothing waits on it, so it
  fell further behind on every floor. Once the players were two screens ahead,
  their packets deleted the input history of the screen it was still simulating
  (`perSlot[theirSeq - 2] = nil`). It waited on those frames for good, still the
  run's world host, so nothing checked the players' floors for the rest of the run.
  No input is pruned that way any more: screens behind our own go when a new one
  engages.
- **The players now wait for the server.** It says where its simulation is (a
  beacon every 6 frames). The door between floors waits for it, and the players
  hold if it falls more than 3 s behind, until it is back within 2.5 s and never
  longer than 8 s. A server that has gone quiet or stopped moving is never waited
  for. The waiting panel says WAITING FOR THE SERVER.
- **A frame the server never got is no longer lost for good.** The relay keeps
  every input it relays for the run's last six screens, and a stalled server asks
  for what it is missing (`fill`).
- **The server steps out of a run instead of misleading it.** It steps out when
  every player's floor, positions or hosted-mod state agree and its own don't, when
  its party dies alone, or when it is stuck for 20 s. It sends `resign`, the relay
  hands the world host to a player and tells everyone (`sim_out`), and the server
  keeps its room and comes back for the next fresh run. EVVR's second run is the
  case: 2.5 held 32 level hooks on the server against 48 on both players' games,
  the server's 1-2 came out differently, and as world host it told the players
  their floor was wrong. Then its party died in its own world and it left its own
  room.
- **Players no longer judge the server's positions.** With three machines, each
  compared against whichever checksum landed first.
- **The server no longer connects from the title screen**, where it left its own
  room twice on the way to the menu, **and never asks for a restart** (four
  `not_host` refusals in EVVR's log).

Not yet tried in game.

## 2.0.0-dev87

**Prototype: a simulation server** (phase 1). See `SERVER_MODE.md`. The server is
now **1.0.14**, and every player needs dev87.

### Added

- **Server mode.** `mo_server.on` in the pack folder turns a game into a
  simulation server: unattended, no player of its own. It creates a room on the
  server in config.json (optionally with the four-letter code on the flag's first
  line), writes the code to `mo_server_room.txt`, waits in the camp, and is the run
  host of every run. Floor seeds, the floor fingerprints everyone is checked
  against, the money tally and a returning player's fold-in all come from a game
  nobody is playing. It runs lockstep as an observer: it sends no input, so nobody
  waits on it.
- **Server 1.0.14: rooms with a simulation server.** It holds slot 5, outside the
  players. It is not in the lobby list, the ready check or the roster, and the
  lobby's host is still the lowest player. `run_start` names the run host
  (`host`). When the last player leaves, the room stays open and the simulation
  server is told the run is over (`run_over`). If the simulation server goes, the
  room carries on as an ordinary private room in plain lockstep.

- **The snapshot experiment** (`mo_snapshot.on`, see `SNAPSHOT_EXPERIMENT.md`).
  Solo, it saves the game state, records your inputs for a few seconds, loads,
  replays them, and reports whether the load restored everything and the replay
  reached the same world, with the hosted mod's state reported apart. In a
  networked run, every machine dumps a snapshot at the same lockstep frames, and
  `tools/snapshot_diff.py --pairs` compares them and says how big they are. It
  measures what phases 2 and 3 of the server plan rest on. Inert without the flag.

Not yet tried in game.

## 2.0.0-dev86

A player who comes back mid-run is brought in at the next floor again while 2.5 runs.
No server change: the server stays at **1.0.13**. Every player needs dev86 (the lobby
only lets the same version play together).

### Changed

- **Coming back mid-run works again with a hosted mod.** dev85 made a returning
  player wait for the next run, because a game that rejoins has none of Spelunky
  2.5's memory of the run, and room QZUX's rejoiner built a different 1-4 at once.
  Now the world host hands that memory over: 2.5's run state (its plan and every
  quest), which of its worlds the run is in, the custom items its item library
  carries from floor to floor, what four of its item files keep in their own
  variables across a load (a held ray gun's charge, a ridden Qilin's health and its
  rapid fire, and whether the Qilin quest's egg, the crystal Udjat or the worm meat
  is being carried), and the Summit climbers' rescue chain, which 2.5 keeps outside
  each floor's callbacks on purpose so it lasts from Summit-2 to Summit-4.
- **Taken when it is right, and given only to the player coming back.** 2.5 reads
  the screen being left as a floor loads. Everyone else is leaving the transition
  screen; the returning player is leaving the camp, where 2.5 would find none of it
  (and on one Ascent route 2.5 picks a different floor there). So the host takes the
  state at the end of its own start of loading that floor, after 2.5 has read its
  transition, and sends it with the floor that load is going to. The returning
  player waits a moment in the camp ("Bringing you back into the run..."), loads the
  same floor, and puts 2.5's state in before and after their own 2.5 load callbacks.
  Nobody else's game is touched.
- **Two floors of probation, and a safe way back.** If, on the floor they come back
  on or the next one, the returning player's floor comes out different from the
  host's, or 2.5's run state does, or their game drifts from the host's positions,
  they go back to the camp and join the next run. Everyone else keeps playing as if
  they had stayed away, and both sides are told why. The same happens if the host's
  state has not arrived after 10 seconds. A player whose fold-in failed waits for the
  next run for the rest of that run. A hosted mod nothing here can hand over still
  means the next run, as in dev85, with the reason in the toast; `mo_midrunjoin.on`
  in the pack folder still folds them in without any of this.

### Fixed

- **A hosted mod's callbacks run in the same order on every machine.** Overlunky
  runs callbacks in the order of its internal hash map, which depends on every
  callback ever registered and cleared on that machine, and a game that rejoined or
  restarted has a different history. dev77 fixed this for ON.LEVEL only. In a room,
  the hosted mod's callbacks for the load screen, the level files, generation, level
  creation and destruction, the update and the screen events (GAMEFRAME, CAMP,
  TRANSITION, START, RESET and the rest) now run in the order the mod registered
  them, with each event's return rules kept. Modded Online's own work for those
  events runs before every one of the mod's (state sync, seed and reset at the load
  screen and generation; the lockstep gate) or after all of them (the run-start
  window; the late input guard). Until now that held only where the engine happened
  to keep ours first. Alone, everything runs as before.

### Diagnostics

- The floor report carries a fingerprint of 2.5's run state and world. When it
  differs from the world host's it is logged, once a floor. While a returning player
  is on probation it fails their fold-in, and each machine writes its copy of 2.5's
  run state into its log, to set side by side.
- New log lines: `fold-in: sent the hosted mods' run ...`, `hosted run state from the
  world host: ...` and `fold-in FAILED (why)`.

### Known limits

- What is handed over is what Modded Online knows 2.5 keeps for a run. If 2.5 keeps
  something else that the returning player's game lacks and it shows within two
  floors, they go back to the camp; if it only shows later, the run can still desync.
- On the floor someone comes back on, everyone waits a little longer at the start:
  the returning player starts loading once the host has begun (about the host's fade
  plus one trip over the network).
- A future 2.5 that renames one of the values carried makes rejoins wait for the next
  run again, with the reason in the toast, until Modded Online is updated for it.

### Still open

- The crash right after 2.5's Quetzalcoatl altar hook (dev85): the session's logs
  are still needed.

### Tests

New: `tests/test_ordered_passes.py` (33: registration order, each event's return
rules, callbacks added during a pass, heads and tails), `tests/test_run_state.py` (41:
the handover, the item lists, the file values, the climbers' chain, refusals, the
fingerprint, the encoding) and `tests/test_fold_in.py` (53: the decision, the wait, the host's send,
the returning player's apply, the timeout, probation, the wiring, the immediate
send). Removed: `tests/test_rejoin_deferred.py`. 1311 passing, 1 skipped, under Lua
5.4 and 5.5; the server suite passes unchanged.

## 2.0.0-dev85

Rooms MGVG and QZUX desynced, a game crashed, and a player who crashed left a white
flag behind. No server change: the server stays at **1.0.13**. Both players need
dev85 (the lobby only lets the same version play together).

### Fixed

- **A floor built from the wrong seed when the host's arrived early (room MGVG).**
  The world host publishes the seed each floor was generated from, captured after
  the engine's step for that floor, which the engine takes during the load
  (`second += first`: MGVG's 1-1 -> 1-2 was 9E2D6480 + D29E34C0 = 70CB9940, the
  same step Overlunky's `get_adventure_seed` undoes to find a run's first seed). A
  peer that had the host's seed before it began loading set it as-is at
  PRE_LOAD_SCREEN, and the engine stepped it once more. MGVG's peer, seven frames
  behind after a 168 ms transition hold, built 1-2 from a seed one step too far:
  every engine random stream different at generation, another floor (1353 border
  tiles on the host's against 1640, a merchant on the host's only), and a POSITION
  DESYNC. In every
  earlier capture, every floor where the peer used its own seed matched. The
  peer now sets a seed only when its own is out of step with the host's, and
  before the load as the value the engine's step takes to it. A capture says so
  when it happens (`levelseed ord=N before the load: ours was ..., set to ...`).
- **No white flag where a player crashed or left.** In local co-op, which is how
  Modded Online runs every machine, the engine flies a white flag over the leader
  (the player its camera follows) and hands it on only when that player dies. A
  player who crashes or leaves is kept in the party alive and hidden, so the flag
  stayed behind at the spot they were last. It is hidden there now, and hidden
  altogether once one player is left: a party of one is single player, which has
  no flag. Their off-screen markers were already hidden the same way.

### Changed

- **A player coming back while a hosted mod runs joins the next run (room QZUX).**
  Folding a player back into a run under way rebuilds the party from the host's
  snapshot of the engine's state. Spelunky 2.5 keeps the run's history in its own
  memory, and a game that rejoins mid-run has none of it, least of all one restarted
  after a crash. QZUX's rejoiner built a different 1-4 from the same seed at once
  (4065 entities against 4022) and the run desynced six seconds later. With a hosted
  mod the run host no longer folds them in: they wait in the camp and come in with
  the next run, and both sides get a toast saying so. Without a hosted mod nothing
  changes; `mo_midrunjoin.on` in the pack folder folds them in anyway.

### Not fixed: the crash after 2.5's Quetzalcoatl altar hook

`crash_frame.txt` ends `OUT mod helpers2.lua:270 (onPreUpdate.callWrapper[hook=quetzalcoatlAltar@All,
dbg=suppressNative...) PRE_UPDATE | sim 19:2682`: that hook of 2.5's had returned, and
the game died before the next marked callback. Every callback registered through
`set_callback` and the other hooking APIs is marked, ours and 2.5's, so it died in the
engine's own update or in one of 2.5's per-entity hooks, which are not. Only one
machine crashed, on a simulation both machines run, so it depends on something on
that machine. Nothing of Modded Online's touches altars, sacrifices or corpses, and
the leak sweep does not run on that frame. The session's logs are needed.

### Tests

New: `tests/test_floor_seed.py` (the engine's step, MGVG's early seed, late and
mid-load seeds left alone, a peer out of step put back before the load and at
generation, the step undone across overflow), `tests/test_gone_player_flag.py`
(the flag over a departed player, a party of one, a flag left alone while two still
play, one riding on what the player carries, one not attached at all) and
`tests/test_rejoin_deferred.py` (no fold-in with a hosted mod, both sides told, as
before without one, the flag file). 1189 passing, 1 skipped, under Lua 5.4 and 5.5;
the server suite passes unchanged.

## 2.0.0-dev84

Room PTHP: a desync on 1-2, where one player saw a turkey back room the other did not
have; and two desync logs from each player for that one desync. No server change: the
server stays at **1.0.13**. Both players need dev84 (the lobby only lets the same
version play together).

### What the two logs show

Same seed and the same engine random state when 1-2 began, and two different floors:
2786 entities on the host, 2713 on the peer, and only the peer's had the turkey, the
locked door and the back room. The turkey room was what 1-2 looked like on one
machine, not what made it. The difference was already there at 1-1: Spelunky 2.5 had
**64** level hooks (hosted ON.LEVEL callbacks) running on the host and **38** on the
peer. 32 of one kind, from one line of 2.5 (`entityContext.lua:1381`), stood against
6. Those hooks are not cleared at the end of a run. They build up as the game is
played (0 when the game starts, 6 by 1-4, more on every floor after) and are carried
into every later run; the earlier logs show the same count on both machines when both
games started together. The host's game had been running for longer. The existing
`ON.LEVEL ORDER seq=1: DIFFERENT` line in the peer's log said so at 1-1, and nothing
on screen did. It is not Modded Online's doing: the full logs of rooms VOYY and UVLQ
show these hooks building up the same way on both machines with no clear refused, and
the ordered level batch clears each hook 2.5 asks to clear. A run cannot bring two
such games back together, and restarting Spelunky 2 on every machine does.

### Fixed

- **One desync log per player for each desync.** At the "Desync detected" popup each
  machine sends its log and tells the room. The other machine's report of that same
  floor came in after its own log had gone, and was taken for a new desync, so the
  whole run went again when it ended: two logs each. Every report now names its floor,
  and a report of the floor whose log already went is part of that desync. A desync on
  another floor still sends the run when it ends, as before.

### New

- **"Desync likely" at 1-1 when the hosted mod's state differs.** On the first floor
  of every run each peer compares the hosted mods' level hooks with the host's. When
  they differ, every player gets the toast `Desync likely: <mod> differs between your
  games — restart Spelunky 2 on every machine, then start a new run`, and the log
  gets a `HOSTED MOD STATE DIFFERS` line saying how many hooks of which kind run where.
  Once per run, on the first floor compared; nothing is changed or stopped, and nothing
  the hosted mod does or shows is touched.
- **The log names the hooks that differ.** `ON.LEVEL ORDER seq=1: DIFFERENT -- 38 hosted
  ON.LEVEL callback(s) here, 64 on the host (entityContext.lua:1381: 6 here, 32 on the
  host)`. Each floor's report carries a count of its level hooks by where they come
  from, and the floor block's `level order` line reads in runs:
  `entityContext.lua:1381 x32 helpers2.lua:430 x32` where it used to list one name 64
  times.
- README: "Start Spelunky 2 fresh on every machine before you play together".

### Tests

New `tests/test_mod_state.py`: the per-source count and the order line in runs, the
verdict naming what differs (and saying so when only the order does, or when a count
left places out), room PTHP's 64 against 38 told on both machines at 1-1, once a run,
again on a new run but not after a resync, a third player told by the one who found
it. Added to `tests/test_log_ship.py`: room PTHP replayed on two machines with the
reports crossing on the wire, both orders, one log each; a report of our floor, one
naming no floor and one of another floor. 1156 passing, 1 skipped, under Lua 5.4 and
5.5; the server suite passes unchanged.

## 2.0.0-dev83

On Linux, dev82 still said "Could not reach the server: the bridge did not start". No
server change: the server stays at **1.0.13**. Both players need dev83 (the lobby only
lets the same version play together).

### What the report narrows it to

dev82 checks that the bridge script is there before it launches it, and that check
passed, so the path is right. Python was found. Yet the bridge never wrote its log,
which it opens in its first lines: whatever Python was started with stopped before it
reached the script. A `py` launcher or a Python install that cannot start under Wine
does exactly that, and what it printed went to a console window, if there was one.
(Checked under Wine 9 here with the same game folder name, space included, and a pack
name in a different case from the folder's: with a working Python the bridge starts
and relays, so the path and the launch line are not it.)

### Fixed

- **Under Wine, a Python must answer before it is used.** Each candidate (each name
  `where` finds, then each install on disk, the launcher first) is asked for its
  version, and the first that answers `Python 3...` runs the helpers. One that does
  not is passed over, and what it said is kept: if none answers, the message is
  `Python for Windows is in Spelunky 2's Proton prefix, but it does not run ... "<py>"
  said <its words>`. Nothing is run to look on Windows, where `python.exe` can be the
  Microsoft Store's placeholder.
- **Under Wine, the helpers' own output is kept**, in `server/client_bridge.out` and
  `server/server.out`: the bridge runs inside `cmd /c` with its output sent there. When
  the bridge's log never appears, the menu's reason is the last thing Python printed:
  `Could not reach the server: the bridge did not start (<what Python said>)`. On
  Windows the launch is what it always was.
- **`modded_online_connect.log`, in the Spelunky 2 folder**, says what the connection
  machinery did: the pack folder and whether the settings file is there and the
  first-run popups answered, which Python was chosen and how (and which did not run),
  the exact command each helper was started with, and how far the bridge got when a
  connection failed. It is written whether or not a run ever starts, so there is always
  something to send. `modded_online_boot.log` names the pack folder too.
- **Settings survive reinstalling.** A copy is kept as `modded_online_settings.json` in
  the Spelunky 2 folder, read when the pack has no `config.json` of its own. Unpacking a
  new build over the old folder took the settings, and the answers to the first-run
  popups, with it, so the popups came back on the first launch of every build. A
  failed save is a toast now, as well as a line in the connection log.

### Tests

Added to `tests/test_python_detect.py` (a launcher that does not run passed over for an
interpreter that does, only broken ones named with what they said, a name `where` found
checked too, nothing run on Windows), `tests/test_bridge_report.py` (the Wine launch
line, the Windows one unchanged, Python's words when there is no log, the connection
log's lines) and `tests/test_pack_root.py` (settings kept through a reinstall, the
pack's own winning over the copy). 1125 passing, 1 skipped, under Lua 5.4 and 5.5; the
server suite passes unchanged.

## 2.0.0-dev82

On Linux: "the bridge did not start", and the first-run popups on every launch. No
server change: the server stays at **1.0.13**. Both players need dev82 (the lobby only
lets the same version play together).

### What was wrong

Those two symptoms have one cause in common: Modded Online looking for its own files in
the wrong folder. The settings file could not be written there, so the answers to the
first-run popups were never kept, and Python was told to run a bridge script that was
not there, so it never ran and never wrote the bridge's log. (A history note in
`util.lua` records the same pair from an earlier version, for the same reason.)

The mod found its folder only one way: by searching `load_order.txt` for an enabled
pack folder holding `src/modHost.lua` directly. If that search misses, every path falls
back to a folder named `fyi.modded-online-loader`. The likeliest way to miss it is a
download unpacked one folder too deep (`Mods/Packs/<zip name>/<folder>/main.lua`):
Playlunky finds and runs a `main.lua` anywhere inside a pack, but the search does not.
Nothing said so: the failed save was a debug line, and `start` succeeds whether or not
the script it is given exists.

### Fixed

- **The pack is found from the file the engine actually loaded.** Playlunky names each
  file it loads (`@Mods/Packs/<pack>/src/util.lua`); our root is that file's folder, and
  the pack is the folder right under `Mods/Packs`, however deep the files are. It is
  believed only if `src/modHost.lua` is there too; otherwise the load-order search runs
  as before. For a pack installed normally both give the same folder, so nothing moves.
- **Settings that cannot be saved are said out loud**, once, with the path and the
  reason, and that the first-run answers will not be kept.
- **A helper script that is not where it should be is named** instead of launched:
  `The connection bridge script is missing: <path>` in the menu, and the folder the mod
  expected its files in, in the log. The same for the server.

### Tests

New: `tests/test_pack_root.py` (a pack unpacked one folder deep, a normal install
unchanged, Windows separators, no load_order.txt needed, the search still used when
there is no file name, a name that does not check out not believed, an unsaveable
config said once, a missing bridge or server script named instead of launched).
1115 passing, 1 skipped, under Lua 5.4 and 5.5; the server suite passes unchanged.

## 2.0.0-dev81

Linux again: Python was found, and every connection then failed with "Could not reach
the server". No server change: the server stays at **1.0.13**. Both players need
dev81 (the lobby only lets the same version play together).

### What was most likely wrong

Every way of playing online except a server on this machine goes through the client
bridge, `server/client_bridge.py`, which the game starts in a window of its own. Under
Wine, a console program started that way whose console gets no window has a dead
stdout, and the bridge's first `print()` raised `OSError: [Errno 9] Bad file
descriptor`. It died a moment after it started, its port closed, and the game's
hellos went nowhere. Reproduced here with Wine 9 (what Proton 9 is built on) and a
Windows Python 3.13: the old bridge never relayed a packet; the new one answered
1.5 seconds after it was launched. Under Wine with a window to put the console in,
both versions relay, so this is the likeliest cause rather than a proven one: nothing
anywhere could say which had happened, because the bridge's window was gone and the
game knew only that no answer had come. If it still fails, the menu now says which
stage was the last one reached.

### Fixed

- **The bridge cannot die of its console.** Everything it says goes to its window if
  it can and to `server/client_bridge.log` next to it, and a write that fails is
  dropped. An uncaught error goes to the log with its traceback.
- **The bridge marks how far it got**: `bridge up`, `the game reached the bridge`,
  `the server answered`.
- **When a connection through the bridge never comes up, the game says why**, from that
  log: `Could not reach the server: the bridge did not start` (no log: Python never
  ran it), `...: the game's messages never reached the bridge`, `...: the server did
  not answer`, `...: the server's reply never reached the game`, `...: the bridge
  cannot send to the server`, or `...: the bridge stopped (<its error>)`. The log line
  the menu's reason came from goes to the desync log. The previous session's log is
  deleted before each launch, so it can never be read as this one's.
- The test players survive a dead console the same way (they already wrote a log).
  The server already did: it writes through `logging`, which drops a failed write.

### Tests

New: `tests/test_bridge_report.py` (each stage the log can end on, a crash named by
its error, a bridge that cannot send, the timeout's message and log line, the stale
log removed before a launch, and the real bridge relaying with its stdout closed,
which the old bridge failed). 1106 passing, 1 skipped, under Lua 5.4 and 5.5; the
server suite passes unchanged.

## 2.0.0-dev80

Playing on Linux: the mod finds a Windows Python installed inside the game's Proton
prefix, and says so in Proton's terms when there is none. Nothing about play changes,
and the server stays at **1.0.13**. Both players still need dev80, because the lobby
only lets the same Modded Online version play together.

### What happened

Spelunky 2 runs on Linux through Proton, as a Windows program in a Wine prefix, and so
does everything the mod starts. A player who had installed Python on Linux (Omarchy's
installer, `/usr/bin/python3`) got "Python is not installed": the game cannot see a
Linux program. It needs the Windows Python, installed inside the prefix.

Even that was not enough before this build. The mod found Python only through Windows'
`where` command, and Wine's `where` is a stub that prints nothing up to Wine 9 (Wine
implements it from 10.0). So on Proton 9 or older a Windows Python in the prefix was
still "not installed".

### Fixed

- **When `where` finds nothing, the mod looks where a Windows install puts Python**:
  the `py` launcher in `C:\Windows` or in the user's `Programs\Python\Launcher`, then
  Python 3.15 down to 3.8 in the user's `Programs\Python`, in `Program Files` (and the
  32-bit ones), in `C:\Python3x`, and in the Python install manager's own folders.
  Nothing is run to look: each place is a file check. A found path is launched quoted.
  On Windows this also finds an install whose "Add python.exe to PATH" was left
  unticked. The Microsoft Store placeholders are still not taken for Python.
- **Under Proton, the message says what to install and where**: `Python for Windows is
  not installed in Spelunky 2's Proton prefix ... e.g. protontricks-launch --appid
  418530 python-3.13.x-amd64.exe`, and points at the README's new "Playing on Linux
  (Proton)". Wine is recognised by the variables it puts in every Windows process's
  environment (`WINECONFIGDIR` and the rest).
- **The desync log says which Python the helpers run on**, once a session:
  `python: py (found by where)`, `python: "C:\windows\py.exe" (found where it was
  installed; where found none) | under Wine (Proton)`, or `python: none found`.

### Tests

New: `tests/test_python_detect.py` (Python on the PATH used by name as before, the Store
placeholder still not Python, an install off the PATH found, the newest first, the
launcher before any one interpreter, worked out once a session, Proton 9 finding the
prefix's Python, Proton 10 through `where`, the Proton message, Windows not taken for
Wine, the log line for each case, a found path launched quoted). 1097 passing, 1
skipped, under Lua 5.4 and 5.5; the server suite passes unchanged.

## 2.0.0-dev79

The crash leaving the summit's second floor, and the Lua error before it that left
nothing in the log. No server change: the server stays at **1.0.13**. Both players
must be on dev79, because what the leak sweep destroys changes, and so do the callback
ids (the new load marks below are callbacks of ours).

### What dev78's capture showed (room UVLQ, 1-1 to 2-2)

- **No desync.** Both runs (1-1 to 1-4, then 1-1 to 2-2) matched on every floor: no
  `FLOOR DESYNC`, no `POSITION DESYNC`, no checksum mismatch, and the two `level order`
  lines agreed on every floor. The dev78 fixes held.
- **The host crashed leaving 2-2.** Both machines reached the door on the same frame
  (11:7502) and ran our PRE_LOAD_SCREEN callback. The peer went on to build the
  transition and waited there for the host. The host's last trace mark was
  `OUT mod helpers2.lua:533`: 2.5's wrapper for its PRE_LEVEL_DESTRUCTION callbacks
  had returned. The process died after that, in 2-2's teardown, before the
  transition's PRE_LEVEL_GENERATION. None of our callbacks run during a teardown, so
  the trace could say no more, and every one of 2.5's PRE_LEVEL_DESTRUCTION callbacks
  is that same function of helpers2.lua's.
- **On 2-1 and 2-2 hosting did one thing solo 2.5 never does.** 2.5 parked about 360
  entities outside the level as each of those floors began, and the leak sweep
  destroyed all of them at frame 450 on both machines (366 on 2-1, 360 on 2-2). Solo,
  2.5 leaves them where they are until the level's teardown takes them, and 2.5 can
  still hold what it parked. Not proven to be the cause: an entity freed and then read
  again crashes one machine and not another, which is what happened here.
- **The Lua error a couple of floors earlier is in neither log.** Since dev77 an error
  raised through our wrapper of a hosted callback goes to the desync log, so this one
  came from somewhere else: one of Modded Online's own callbacks, whose errors were
  never logged, or a callback the engine calls directly. The sound, console,
  render-screen and instagib APIs handed theirs to the engine unwrapped, and a mod's
  entity hooks still do.

### Changed: the leak sweep leaves 2.5's usual parked entities alone

- **It waits for a pile-up.** Parked entities are destroyed only while more than 1000
  are parked on the floor. The lair boss's claws, the leak the sweep was built for, run
  into the thousands. Fewer stay where 2.5 put them, as when playing alone.
- **It never touches an ACTIVEFLOOR.** A push block or a falling platform can be a grid
  entity, and 2.5 parks with `move_entity`, which leaves the level's grid as it was. The
  engine removes a grid entity through `destroy_grid`, not a plain `destroy()`.
- **Each floor's log says what was parked**, once, whether or not any of it is touched:
  `parked outside the level by the mod: 360 at frame 150 (ITEM_ROCK 200, ...) -- left
  where the mod put them, as unhosted (swept past 1000)`. A sweep line says what it
  destroyed, by type.

### The next crash and the next error say more

- **A trace mark says what a hosted callback is for**: the event it was registered for
  or the API, and, where the mod's own wrapper keeps them, the name the mod gave it and
  where the function it wraps is defined:
  `OUT mod helpers2.lua:533 (<2.5's name for it> @ <file>.lua:<line>) PRE_LEVEL_DESTRUCTION`.
  2.5 registers nearly everything through Helpers2's wrappers, which close over a
  `callbackName` or `debugName` and the `callback` they protect; both are read once, at
  registration, and only while a trace or the profiler wants a name. A hosted error in
  the desync log carries the same name.
- **Each phase of a load leaves a mark**: `load:PRE_LEVEL_DESTRUCTION`,
  `load:PRE_LAYER_DESTRUCTION 0`, and so on to `load:POST_LOAD_SCREEN`, and each screen
  change a line in crash_notes.txt (`load: screen 12 -> 13`). Written only with
  `mo_trace.on`. The callbacks are registered on every machine whatever the flags, so
  the callback ids still match between machines.
- **The sound, console, render-screen and instagib callbacks go through the hosted
  wrapper** like the mod's other callbacks: named, run at our depth zero, and their
  errors logged. One registered with a value that cannot be called is named at
  registration (`passed a number, not a function, as the callback to
  set_vanilla_sound_callback(...)`), as dev77 does for the rest. The engine calls a
  sound callback from FMOD's thread whenever the sound plays, so those leave no trace
  mark: the trace is one line, and a sound could overwrite the mark that says where the
  main thread was. Their errors are still logged.
- **An error in one of Modded Online's own callbacks is logged too**, as
  `*** MODDED ONLINE ERROR in eventSync.lua:<line>: ...` with its stack, the first in
  full and then a line every few seconds. Playlunky shows ours and a hosted mod's under
  the same name, so the log can now say whose an error was. A mod's error passing up
  through one of ours (the ordered ON.LEVEL batch, the world capture) is logged once,
  as the mod's. The error still goes on to the engine unchanged.
- A render-screen hook's id is not taken for the mod's in the clear guard: a screen
  counts its own hooks from 1, so the same number can be one of our callbacks.

### Known, not fixed

- **A mod's entity hooks** (`set_pre_update_state_machine`, `set_pre_kill` and the
  rest) still go to the engine directly, so an error in one reaches spelunky.log only.
  2.5 protects its own with its `SafeCall`.
- **2.5's `Helpers2.gameFrame` registers for `ON.GAME_FRAME`**, which the engine does
  not define (it is `ON.GAMEFRAME`), so a callback registered through it never runs as
  a game-frame callback. That is 2.5's to fix, and the registration still goes to the
  engine as it is. The log now names the first such registration
  (`registered a callback (helpers2.lua:501) for an event that does not exist`), so
  the next capture says whether 2.5 ever calls it.

### Tests

New: `tests/test_engine_called_callbacks.py` (the sound callback wrapped in third
place and still the mod's to clear, each API's non-callable named, naming the mod's
arguments never raising, a render-screen hook still skipping the default rendering and
its id not the mod's, instagib's the mod's to clear, the event or API in errors and in
the trace, the mod's own name through one and two Helpers2-style wrappers, a long name
leaving room for the clock, a sound callback leaving the trace alone, a registration
for an event that does not exist named once, a mark per load phase, PRE_LOAD_SCREEN
never skipped, the same registrations with and without the trace, the census line, an
error of ours logged as ours and the error value kept, the mod's error through one of
ours logged once as the mod's). Added to: `tests/test_leak_sweep.py` (a summit-sized
floor left alone, a pile-up past the limit swept in uid order, only what was parked
long enough, never an ACTIVEFLOOR, the census once a floor). 1083 passing, 1 skipped,
under Lua 5.4 and 5.5; the server suite passes unchanged.

## 2.0.0-dev78

The run that desynced on 4-2 and then got stuck, and the Discord logs now go the
moment the "Desync detected" popup appears. No server change: the server stays at
**1.0.13**. Both players must be on dev78, because when a hosted mod's callbacks run,
and what a checksum packet carries, change.

### What dev77's capture showed (room VOYY, 1-1 to 4-2)

- **The lily pads and the ON.LEVEL order held.** Every floor from 1-1 to 4-1 matched on
  both machines, the swamp included, and the two `level order` lines agreed on every
  floor.
- **The first 1-1 after a restart desynced on its pet.** The first run ended at
  15:23:31 and the next 1-1 was built at 15:23:32. The peer had put its own pet setting
  back when the run ended, and the host's next broadcast (every two seconds) had not
  arrived: `gen[pre] ... pet=0` on the peer, `pet=2` on the host, a dog against a
  hamster, `FLOOR DESYNC seq=1`. The run after that matched.
- **4-2 desynced 45 seconds in** (`POSITION DESYNC` at 23:3000 on the host, 23:3120 on
  the peer). Player 2 had died on 4-1 and started 4-2 as a ghost, with a coffin on the
  floor. By the alarm player 2 had a body again on both machines: alive with 3 HP on the
  host, dead on the peer. The log has no event at the moment the two parted. What it
  does have is the profile:
  - the host's own POST_UPDATE callback ran 563 times in one ten-second window, once per
    simulated frame (the lockstep clock moved 563), and its GAMEFRAME profiler ran 600
    times in the same window. **GAMEFRAME fires on frames the lockstep gate holds.**
    The engine's frame counter moves on those frames, and GAMEFRAME fires on any frame
    it moved. Until now the code assumed it did not.
  - the mod's GAMEFRAME callbacks ran at that rate as well: 2.5's
    `custom_entities.lua:599` made 600 calls in that window. That is about forty calls
    more than the world moved on the host, and twenty-five more on the peer. The peer's
    machine was the slower one, so the host waited on it more.
  - hosted ON.FRAME callbacks have always been moved to GAMEFRAME. Unhosted, ON.FRAME
    fires only when `time_level` moves, which a held frame never does. Moved, they got
    the held frames too.
  - so anything 2.5 changes from a GAMEFRAME or ON.FRAME callback, or from a global
    timer (which counts the same frame counter; 2.5 registers one per floor), changed a
    different number of times on each machine. The log cannot say which callback it
    was. All of them are fixed below.
- **Then the stall.** The host had reached the transition after 4-2; the peer was still
  on 4-2. The stall detector resync-warped both to 4-3. The transition barrier on the
  host took its own warp's screen change for the host walking out of the door, and held
  it, waiting for a "ready" from the peer, which had never reached the transition. The
  peer built 4-3 and waited on the host's inputs; the host stood on the transition for
  the barrier's full 20 seconds, and the players left the run.

### Fixed: the mod's per-frame code no longer runs on frames where the world is paused

All of this applies in a room only. Playing alone there are no held frames, and
nothing changes.

- **A hosted mod's GAMEFRAME callbacks are skipped on a frame the gate held**, like its
  PRE_UPDATE and POST_UPDATE since dev75. ON.FRAME callbacks are still moved to
  GAMEFRAME, as they always were, and skip those frames too.
- **A hosted mod's global timers count only the frames the world moved.** Each
  `set_global_interval` and `set_global_timeout` is the engine's own interval, polled
  each frame the counter moves. Held frames do not count. With nothing held it fires
  where the engine's would: an interval at once and then every `frames`, a timeout
  once after `frames`. Clearing it by id, returning false to end an interval, and the
  floor block's count of what the mod registered work as before.
- **The lockstep gate decides each update before any of a hosted mod's PRE_UPDATE code
  runs.** The engine runs PRE_UPDATE callbacks in its hash order, and the ids that order
  comes from differ between machines. VOYY's host registered one more callback than the
  peer while the first floor loaded, and every id after it shifted. A mod's PRE_UPDATE
  callback that came before the gate's read the last update's decision: it ran on the
  first frame of every stall and was skipped on the frame the world moved again. It
  also read the input slots before the gate had written the agreed inputs, so slot 1
  held this machine's own pad. Now whichever comes first, the gate's callback or one of
  the mod's, runs the gate; the rest of the update reuses that decision. modHost wraps
  each hosted PRE_UPDATE callback in `InputSync.gateFirst`. An update ends at
  POST_UPDATE, or at BLOCKED_UPDATE when it was held. If neither arrives, a callback
  that runs a second time marks the next update. A mod that blocks the update from
  PRE_UPDATE still blocks it.

### Fixed: stuck on the transition after a resync

The transition barrier lets our own warps go. A resync, a run start or the trip back
to camp sets `suppressWarpUntil` before it calls `warp()`. While that window is open,
leaving the transition is not a door anyone took. The hold is released and the warp's
screen change stands. The barrier used to put back the door's screen change, which
would cancel the warp. No "ready" is sent either: a machine still holding on that
transition leaves when its own warp arrives, not through its door ahead of it, which
would build the floor twice.

### Fixed: a quick restart built 1-1 with the wrong pet

A peer keeps the room host's pet style from one run to the next while it stays in that
room, and adopts it again before each floor is built. Leaving the room puts the
player's own back, by whichever way they left.

### Fixed: the first input after a stall could be an old one

The late input guard, which folds a mod's write to our input slot into the shared
stream, runs on GAMEFRAME, so it ran on held frames too. Nothing is injected on those
frames. The guard found its own leftover in the slot, without the injection's marker,
and took it for a mod's write. On a machine whose player is not in slot 1, the first
input recorded after every stall was then an older one of ours instead of the pad's. It
now skips held frames.

### Desync logs go to Discord at the popup

- **When the "Desync detected" popup appears, this run's log goes at once**, for a
  player who switched on AUTOMATICALLY SEND LOGS. The room is asked for theirs too.
  Another machine waits up to five seconds for its own popup, so its log has its own
  `POSITION DESYNC` block, then sends. Each floor's desync is sent once per machine.
- While the run goes on, the upload is paced, about thirty parts a second (some
  30 KB/s), so it does not crowd out the lockstep inputs. After the run it goes at full
  speed.
- A FLOOR DESYNC, which only the peers see and which has no popup, still sends the run
  when it ends. So does a report from the room that never became a popup here. The
  resync warp after a popup does not send the run a second time; a new desync after it
  does.
- Our own `desyncseen` report coming back from the server (it sends every event to
  everyone, the sender too) is no longer counted as another player's.

### The checksum, compared on both machines and explained

- **The machine that was behind never compared.** `sendChecksum` stored its own hash
  over an entry where the other machine's had already arrived, and threw that away. So
  only the machine ahead could see a desync. Now whichever side arrives second compares.
- **A checksum carries what went into it**: each player's position, health, layer and
  mount, the level's frame, and the ten engine PRNG streams. The first three mismatches
  of a floor are logged with both machines' values for the SAME simulated frame:
  `CHECKSUM MISMATCH at 23:2760 (streak 1): here t=... p1 ...; p2 ... | there ... |
  prng streams differ: c3`. Until now a desync left a pair of hashes and the positions
  printed at the alarm, 240 frames later and at a different frame on each machine.

### Known, not fixed

- **Callbacks of the same kind still run in the engine's hash order**, and the ids it
  hashes differ between machines. Where two of a mod's callbacks on the same event
  depend on each other (both drawing from one stream, or one reading what the other
  moved), the two machines can still disagree. dev77 fixed this for ON.LEVEL only.
- **A hosted mod's render callbacks** (GUIFRAME, the draw-depth callbacks, entity render
  hooks) run once per rendered frame, a different number of times on each machine. If a
  mod changes the world from one of them, nothing here can make that deterministic.

### Tests

New: `tests/test_lockstep_hosting.py` (gateFirst on hosted PRE_UPDATE only, spawn hooks
keep every argument, global timers in solo and with stalls, timeouts once even when
they throw, clearing by id, the floor block's count, nothing added with the
determinism layer off), `tests/test_checksum_detail.py` (both sides compare, both
machines' values on a mismatch, three lines a floor, the alarm sends the log),
`tests/test_pet_style.py` (the host's pet kept across runs in a room, dropped on
leaving or in another room). Added to: `tests/test_held_frames.py` (GAMEFRAME and
ON.FRAME as the capture shows them, the gate decided once per update whoever asks, the
late guard on held frames), `tests/test_transition_barrier.py` (our own warp is never
held, a hold in place lets it through and keeps its screen change),
`tests/test_log_ship.py` (the popup's log goes at once, the room's follows, once per
floor, paced mid-run, the run end only for something new). 1045 passing, 1 skipped,
under Lua 5.4 and 5.5; the server suite passes unchanged.

## 2.0.0-dev77

The swamp's lily pads are back online, and the next crash will say where it was. No
server change: the server stays at **1.0.13**. Both players must be on dev77, because
what a hosted mod sees at ON.LEVEL, and the order it sees it in, changes.

### What dev76's capture showed (room FVJF, 1-1 to 4-2)

- **Every floor matched.** All 11 floor digests were the same on both machines: no
  `FLOOR DESYNC`, no `POSITION DESYNC`, no resync.
- **The water was the same on every wet floor** (2-1, 2-2, 2-3, 3-1 and 4-2): the
  liquid and the water-surface effects, to a hundredth of a tile and in the same order,
  at generation, at ON.LEVEL and at the first frame. The two logs' surface lists are
  identical, line for line.
- **2-1 read `SETTLING`, and it was not the water.** 2.5 asked twice for surfaces at
  ON.LEVEL. The host's first query got all 117 and its second none; the peer's first
  got none and its second all 117. The host's fingerprint is exactly the peer's times
  1000003, which is one full answer followed by an empty one instead of the other way
  round. dev76's verdict had no word for that, and fell through to `SETTLING`.
- **Why the order differed.** Overlunky keeps a script's callbacks in a
  `std::unordered_map` keyed by callback id, and fires them in the map's hash order,
  not the order they were registered in. The ids come from one counter, shared by
  Modded Online's own callbacks and the mod's, and 2.5 registers its hooks again every
  floor. Two machines that registered different things on the way to a floor (the
  host sat in the camp twice) give the same mod's callbacks different ids, and the map
  runs them in a different order.
- This is very probably what BGNY's 2-1 (dev75) was too: the pads drew from
  `PROCEDURAL_SPAWNS` after a different set of callbacks on each machine. dev75's
  ON.LEVEL anchor already closed that off, so hiding the surfaces was never needed.

### Fixed: the lily pads

Both changes apply in a room only; playing alone is unchanged.

- **A hosted mod's ON.LEVEL gets the engine's own water surfaces again**, so 2.5's swamp
  lily pads, and the HD mod's lily pads and the frogs on them, are back online. The
  probe still watches what each ON.LEVEL query returns.
- **A hosted mod's ON.LEVEL callbacks run in the order the mod registered them, on every
  machine.** Whichever the engine reaches first runs them all, in that order, and the
  rest return when the engine reaches them. The anchor keeps one callback's random draws
  from moving another's; the order keeps what one spawns (the pads) from being seen by
  another on one machine only. Where the engine's own behaviour depends on the map, the
  batch gives one answer on every machine:
  - a callback cleared during the pass, by one that ran before it, does not run;
  - a callback registered during the pass first runs on the next floor;
  - a bare `clear_callback()` clears the callback that made it, not the one the engine
    is running the pass from. One made inside an engine callback nested in it, such as
    an entity hook a spawn set off, is left to the engine, as before;
  - an error in one callback does not stop the others. It is raised when the engine
    reaches the callback that threw, so Playlunky still shows it;
  - each callback's return value is handed to the engine at its own turn.
- **The probe's ON.LEVEL look is taken inside that batch**, before the first of the
  mod's callbacks, because the engine can reach the probe's own callback after them.
- **A value that cannot be called is passed to the engine as it came.** It used to be
  wrapped in a function, which hid the mistake until the event fired and then raised
  the error from inside our wrapper.

### The probe

- **Two new verdicts.** `QUERY ORDER`: the same answers, but the mod's queries came in
  a different order, so its ON.LEVEL callbacks ran in a different order. `QUERIES`: the
  same water, and the mod asked for different things. FVJF's 2-1 now reads `QUERY ORDER`.
- The `water:` line says `seen` where it said `hidden`, and adds `any`, a fingerprint of
  the mod's answers that does not depend on the order of its queries.
- **A `level order:` line in each floor block** names the hosted ON.LEVEL callbacks in
  the order they ran. A non-host logs `ON.LEVEL ORDER seq=N: DIFFERENT` when its order
  is not the host's. In dev77 that can only happen if the mods registered them
  differently, and the two `level order` lines then show where.

### The friend's error on 4-1 and crash on 4-2

What the peer's files say:

- **4-1, 14:15:45** (spelunky.log): `Lua Error: Mod: fyi.modded-online-loader / Error:
  attempt to call a number value`, with an empty stack traceback. A hosted mod runs in
  our script, so its errors carry our name. An empty stack means the engine called the
  value itself: no Lua function was on the stack, so none of ours was. Something had
  registered a number where the engine expected a callback.
- **4-2, 14:16:36** (crash_frame.txt): `OUT mod determinism.lua:1042 | sim 21:115`. The
  last traced callback was one of the hosted mod's update callbacks, and it returned.
  The process died after it, in the engine's own update or rendering, outside any of
  Modded Online's code and outside every traced callback. `determinism.lua:1042` is the
  held-frame wrapper, so the trace could not say which of 2.5's ~200 update callbacks
  it was.

Neither is something this build can fix directly; the trace shows the crash was in the
engine, not here. What it changes is that the next one names itself:

- **The crash trace and the profile name the mod's own function**, not the
  `determinism.lua` wrapper around it. The ON.LEVEL batch marks each callback as it
  runs it.
- **The hosted mod's timers, spawn hooks and tile-code hooks go through the same
  wrapper** as its `set_callback` callbacks, so the trace and the profile see them too.
  Inside them our callback depth is now zero: a spawn hook set off by a spawn of ours
  used to run at our depth, where the mod's own bare `clear_callback()` was refused.
- **A hosted callback's error goes in the desync log**, the first from each callback in
  full with its stack, then one line every few seconds: `*** HOSTED MOD ERROR in
  file.lua:line: ...`. Playlunky still gets the same error.
- **`errorf` lines go in the desync log** as `*** ERROR: ...`, held until a run opens
  the log. A refused teardown, a skipped texture and the rest were printed only with
  ENABLE DEBUG MESSAGES on, and never logged.
- **A callback the engine cannot call is named when it is registered**: the API, the
  value, and the event, once per API.
- **The previous session's `crash_frame.txt` is reported correctly.** It used to be read
  after this session's first mark had overwritten it, so every header named the new
  session's first GUI frame. The FVJF peer's header says exactly that,
  `IN  guiframe:netCore | sim 0:0 | 14:05:36`, at 14:05:36. A session that traces now
  also keeps `crash_frame.prev.txt` and `crash_notes.prev.txt`, so a relaunch no longer
  destroys the evidence.
- **The hosting summary reaches the log**, including every texture the mod asked for
  and did not get. The peer's spelunky.log has 2.5 saying `Unknown texture definition
  key: swamp-king` on every swamp floor, and nothing of ours could say whether we had
  refused it.
- **Each floor block lists what the hosted mods registered since the last floor**, by
  kind (`set_callback +48, set_timeout +2`).

### Fixed: a mod could not clear its own global timeout

`set_global_timeout` was missing from the registration APIs the sandbox counts as the
mod's, so a hosted mod clearing one of its own was refused as though it had reached for
one of ours, and the timeout fired anyway.

### Known, not fixed

- **Every other callback kind still runs in the engine's hash order**: PRE_UPDATE,
  POST_UPDATE, GAMEFRAME, POST_LEVEL_GENERATION and the rest, ours and the mod's alike.
  Registering first never meant running first. One consequence: a hosted PRE_UPDATE
  can run before the lockstep gate's, and read the previous frame's held state.
- **`set_global_timeout` and `set_global_interval` count engine frames**, which advance
  during stalls and loading, so a hosted mod's global timer fires at a different
  simulated moment on each machine. The new per-floor registration line shows whether
  2.5 uses them.

### Tests

`tests/test_level_order.py` (new): two engines that reach the callbacks in different
hash orders run them in one; each runs once a floor; solo play keeps the engine's
order; the probe looks first; a bare clear lands on the callback that made it, through
the real host and registry too, but not when it is made inside a nested engine
callback; clears and registrations during the pass; errors and return values; the trace
names each callback.

`tests/test_error_lines.py` (new): `errorf` and SafeCall in the log, once each; hosted
errors logged under the mod's own name and still raised unchanged; the previous
session's trace survives this session's first mark; global timeouts can be cleared;
a non-callable callback is named once.

`tests/test_water_probe.py` and `tests/test_swamp_wheel_desync.py` are rewritten for the
surfaces coming back: the mod sees them, two machines with the same water grow the same
pads and keep the same coin, and FVJF's own 2-1 numbers read `QUERY ORDER`. Breaking the
new code on purpose (no batch, the wrong bare-clear answer, swallowed errors, the probe
looking late, the surfaces hidden again, an order-dependent fingerprint, the global
timeout unregistered, the previous mark read late) is caught every time.

## 2.0.0-dev76

A measurement build, so the lily pads can come back. Gameplay is exactly dev75's: in
a room, a hosted mod's ON.LEVEL still sees no water-surface effects, so 2.5's swamp
still has no lily pads online. No server change: the server stays at **1.0.13**.
Both players must be on dev76 for the two machines to be compared.

### Why measure

dev75 hides the water-surface effects at ON.LEVEL because the two machines can
disagree about them. Whether the lily pads can come back without that trade-off
depends on how they disagree, and nothing in the logs so far records the water:

- **MATCH:** they no longer do. The 2-1 difference came from the random-number
  streams, which dev75's ON.LEVEL anchor already sealed, and the hiding can go.
- **ORDER:** the same surfaces, listed in a different order. Sorting the answer
  brings the pads back unchanged.
- **SETTLING:** different when the mods look, the same by the first lockstep frame.
  Waiting for the water to settle brings them back.
- **DIFFERENT:** still different at the first frame. Only the world host's
  waterline, sent to everyone, can fix that.

### What it records

On every floor with water, in a room, each machine fingerprints the liquid and the
water-surface effects:

- **at generation,** before the mod's own post-generation hooks;
- **as ON.LEVEL begins,** ahead of every callback the mod registers. It looks twice,
  a few milliseconds apart: anything that changed in between was changed by another
  thread while Lua held the main one;
- **as the mod's own queries see them:** every query the dev75 filter answers, an
  empty one included, in the order the engine listed the surfaces;
- **as the gate engages,** on the first lockstep frame.

The fingerprints travel with the floor digest. Each floor block in the desync log
gets two more lines: `water:` with every fingerprint, and the list of surfaces as the
engine gave them. A player who is not the world host also gets one verdict line per
floor with water, comparing their machine with the host's:

    WATER PROBE seq=9: MATCH: the mod would have seen the same surfaces on both machines | ...

The verdict is about what the mod asked for. 2.5 asks for the front layer only, so a
back-layer surface that differs is shown in the line but does not change the verdict.

The probe only reads: no random-number draw, no spawn, no write to any entity. It
does nothing in solo play.

### Tests

`tests/test_water_probe.py`, on modelled machines:

- the four verdicts, and a dry floor saying nothing;
- the verdict follows what the mod asked for;
- every point is recorded, the probe looks before the mod does, and an empty query
  counts;
- water moving while the mods look is caught, and a clock that never advances
  cannot hang the load;
- each floor starts afresh, two hosted mods share one probe, and solo play is not
  measured;
- the probe draws nothing and changes nothing;
- the joining player says each verdict once, whichever report arrives first; the
  world host never judges itself; a host without water on its report is not judged.

`tests/test_floor_block.py`: the water lines go inside the floor's block. 18
deliberate breaks of the probe are each caught, and dev75's 29 still are.

## 2.0.0-dev75

The 2.5 swamp desync. In room BGNY (on dev73), the two machines built different shops
on 2-1: one kept the dice house, the other turned it into 2.5's new Wheel of Fortune.
No server change: the server stays at **1.0.13**. Both players must be on dev75,
because what a hosted mod sees at ON.LEVEL and on a stalled frame changes, and the
two machines have to agree on it.

### What the capture showed

- **1-1 to 1-4 matched,** and 2-1 generated identically: the seed and all ten PRNG
  streams were equal at `gen[pre]` and `gen[post]`.
- **At the first frame of 2-1, the floors differed in four entity types:**
  - the host: `ITEM_DICE_BET`=1, `ITEM_DIE`=2, `ITEM_CONSTRUCTION_SIGN`=1, `ITEM_LEAF`=7;
  - the peer: `ITEM_DICE_BET`=0, `ITEM_DIE`=0, `ITEM_CONSTRUCTION_SIGN`=2, `ITEM_LEAF`=8.
- **That is the Wheel of Fortune.** Converting a dice shop removes the bet machine and
  both dice, and adds an invisible construction sign (`hooks/wheelOfFortune.lua`). The
  peer had a Wheel House; the host still had the dice game.
- **Then:** a `POSITION DESYNC` at `9:2760`, a `FLOOR DESYNC` on 2-2, and a resync warp
  to 2-3.

### Why the shop differed

Whether a dice shop becomes a wheel is a coin, `prng:random_int(0, 1,
PROCEDURAL_SPAWNS)`, flipped on the first playable POST_UPDATE. The hook reads
nothing machine-dependent. The stream it draws from had already moved, and the extra
`ITEM_LEAF` says where.

- **2.5's swamp lily pads are `ITEM_LEAF`** (`hooks/swamp/water.lua`), placed at
  ON.LEVEL on the engine's `FX_WATER_SURFACE` effects.
- **Those effects are not part of the generated world.** The liquid system makes them
  after generation, out of water its worker threads are already moving; the HD mod's
  author pinned them to between POST_LEVEL_GENERATION and ON.LEVEL. So at ON.LEVEL
  the two machines hold different sets of them.
- **Each one costs draws on `PROCEDURAL_SPAWNS`.** The pads shuffle every surface
  effect (one draw each) and roll a one-in-five chance on each well-spaced one. One
  more surface effect on the peer meant one more pad, and a moved stream for
  everything drawn after it.
- **The coin is drawn from that same stream.** `PROCEDURAL_SPAWNS` is class 0, the
  level-generation stream, so the coin landed the other way.

This is the gap HANDOFF section 10 left open: dev65's snapshot answers `is_liquid_at`,
and these are entities. The HD mod's procedural lily pads, and the frogs it puts on
them, read the same effects.

### Fixed: what a hosted mod sees at ON.LEVEL

Both changes apply in a room only; playing alone is unchanged.

- **No water-surface effects during ON.LEVEL.** Inside a hosted mod's ON.LEVEL
  callbacks, `get_entities_by`, `get_entities_by_type`, `get_entities_at` and
  `get_entities_overlapping_hitbox` leave `FX_WATER_SURFACE` out. Every machine sees
  none, and builds the same floor. Gameplay, and every other callback, still gets the
  engine's own answer.
  - The cost: no swamp lily pads in 2.5 online, and in the HD mod's jungle no
    procedural lily pads or frogs on them. Both are decoration.
  - A query that cannot return them (another type, or a mask without `MASK.FX`) is
    passed straight through.
- **ON.LEVEL is anchored,** as POST_LEVEL_GENERATION already was. Each hosted ON.LEVEL
  callback starts from the floor's lockstep-identical base, and the engine's streams
  are put back afterwards, so nothing after it can tell what it drew. On this capture
  that alone would have kept the coin the same.
- **An anchor restores the streams even when its callback throws.** It used to skip
  the restore and leave our seed in force for the rest of the floor.

### Fixed: the wheel would turn on frames that did not happen

Found reading the wheel's code, not in the capture: nothing in it shows anyone using
the wheel.

ON.PRE_UPDATE and ON.POST_UPDATE fire once per rendered frame. That includes every
frame the lockstep gate holds the world still while it waits for the other machine.
The engine does not tick on those frames, but a hosted mod's callbacks still ran on
them, and how many there are depends on each machine's network.

- **2.5's wheel turns one step per POST_UPDATE,** so on the machine that stalled more
  it would stop, and pay out or open the prize cubby, on an earlier frame.
- **The same shape is elsewhere in 2.5:** the swamp's three-second water-poison count,
  the push the monkey propeller adds before physics, and every `everyNthFrame`
  wrapper.
- **Now** a hosted mod's PRE_UPDATE and POST_UPDATE callbacks are not called on a frame
  the gate held (`InputSync.heldFrame()`), for the same reason ON.FRAME has long been
  moved to ON.GAMEFRAME. Every other frame is untouched, including the engine's own
  pauses, which the mod sees and handles itself.

### Fixed: the menu pause through a fade

Also found reading the code. The gate clears the local menu pause (a player in their
pause menu, or tabbed out) on its own frames, so the shared world keeps running. It
never did during a fade. A tabbed-out player would still have the flag up on the frame
a level finishes fading in, and that frame's POST_UPDATE is where the wheel decides,
gated on `pause == 0`: that machine would decide a frame later, from a different
stream. The flag is now cleared during a run's fades too. Only that flag: the engine's
own fade pause stands.

### The floor block shows the streams at engage

Each floor's block in the desync log now has a `prng:` line, with all ten streams as
the gate engaged, in the `gen[...]` lines' form. `gen[post]` shows generation drew the
same on both machines; this shows whether everything after it did too. On this
capture the two would have disagreed while `gen[post]` matched, pointing straight past
the level generator.

### Tests

- **`tests/test_swamp_wheel_desync.py`:** the 2-1 capture, on two machines that differ
  only in their waterline, with a PRNG that keeps real state. Over 120 seeds they build
  the same shop every time; without the fix the coin lands differently on more than a
  sixth of them. Also covered:
  - every way of asking for the effects;
  - a query that cannot hold them is not touched;
  - solo play is unchanged;
  - the once-a-floor log line;
  - an answer that comes back as a container rather than a table, and one that
    cannot be read at all;
  - a throwing callback;
  - the anchor's base does not depend on callback order.
- **`tests/test_held_frames.py`:** a machine that stalled turns the wheel no further
  than one that did not; PRE_UPDATE is shielded too and keeps its return value; the
  gate's `heldFrame()`; the menu pause through a fade, run against the shipped
  `preUpdate`.
- **`tests/test_floor_block.py`:** the `prng:` line.

29 deliberate breaks of the above are each caught.

## 2.0.0-dev74

The camp lobby's puppets, working. In dev73's first test with two players, neither
player saw the other at all. No server change: the server stays at **1.0.13**.

### Fixed: no puppet packet was ever sent

The sender read our spelunker's position with `local x, y = p:get_absolute_position()`.
That call returns one Vec2, not two numbers, as eventSync's `playerWorldPos` already
reads it (`abs.x, abs.y`). So rounding the "x" was arithmetic on a Vec2, which failed
inside the `pcall` around the read on every frame.

- **Nothing was ever sent,** so nobody received anything and no puppet was ever
  spawned.
- **Nothing said so:** the failure was swallowed, and the camp comes before any run's
  log exists.
- **Why the tests passed:** the test stub's `get_absolute_position` made the same
  mistake. It now returns a Vec2, as `spel2.lua` declares (`fun(self): Vec2`). The
  real position is read from it, falling back to `x`/`y`.

### Never quiet again

- **What is said once a session,** to the desync log (held until the next run's
  header) and the menu probe's log:
  - `camp puppets: first packet sent`;
  - `first packet from slot N`;
  - `puppet up for slot N at (x, y)`;
  - a failed read or spawn, with the error.
- **Never a flood:** a puppet is spawned for the same player at most once a second,
  whatever goes wrong, so the camp can't fill up with rocks.
- **Recognising our puppets:** the marker in a puppet's `user_data` is checked only
  where it reads back at all, so a build where it doesn't can't make every puppet look
  like a stranger.

### Tests

`tests/test_camp_puppets.py`:

- the stub's position is a Vec2;
- the absolute position is what gets sent;
- a failed read is logged once;
- the firsts are logged;
- no respawn flood.

Four more deliberate breaks are each caught: dev73's own read, sending the relative
x/y, no respawn limit, and a failed read kept quiet.

## 2.0.0-dev73

The other players in the camp lobby. No server change: the server stays at
**1.0.13**.

### Everyone in the camp, before the run

Until now the camp was each player alone: the run is in lockstep, but the camp isn't,
so a room of four showed each player only their own spelunker until the host started
the run. Now every player in the camp sees the others there:

- climbing down the entry rope when they arrive;
- walking, jumping and climbing about the camp, facing the way they face;
- in their own character, with their name above them.

New `src/campPuppets.lua`. Each machine sends where its spelunker is and how it is
posed, and every other machine in the camp draws that player as a PUPPET.

**A puppet is a picture, not a player:**

- **What it is:** an item (`ITEM_ROCK`) wearing the player's character sheet, posed
  with their animation frame, at the player's size and draw depth.
- **What it can't do:** its physics are paused, and it passes through everything. It
  can't be picked up, whipped, stomped or hurt.
- **What can't see it:** it is in no player list, so the HUD, the camera, the camp's
  NPCs, the door ready-check and the hosted mods' player hooks don't see it.
- **What it doesn't show:** held items, the whip and back items. It's the body only.

**The stream:**

- **The channel:** packets go on the unreliable world channel, which the server
  already relays to the room in the lobby. No server change. The reliable event
  channel isn't used: it keeps every event for the life of the room, and positions
  would grow it without end and stall the chat behind them.
- **What and how often:** position, animation frame, facing, layer and character, up
  to 20 times a second while something changes. While a player stands still, a
  keepalive every 0.4 s. Positions are rounded to 1/100 of a tile.
- **The other end:** the puppet follows smoothly, and snaps across anything over 3
  tiles (a teleport). It is taken away when its player leaves the camp (they say so),
  leaves the room, or hasn't been heard from for 3 s.
- **Paused games:** sending is done from the GUI frame, so a player with their pause
  menu open keeps their puppet up on everyone else's screen.
- **Layers:** a player in the camp's other layer is out of sight, along with their
  name tag.
- **Name tags:** drawn in the game's font, with the old look as the fallback, like the
  rest.

### The run is never touched

Puppets exist only in the camp, outside any run:

- None is spawned while the camp fades.
- They're destroyed in the camp the moment the run starts, before its first level
  exists.
- They're forgotten when the camp is torn down (PRE_LEVEL_DESTRUCTION, a screen
  change), without touching an entity, because their uids are about to be given out
  again.
- A puppet's uid is checked every update to still be one of ours: the entity type and
  a marker in its `user_data`. A uid the engine has recycled is never written to.
- The camp already differs on every machine (each one's own movement, save and NPCs),
  so this adds nothing new for the run start to reset.

### netCore

`Network.onWorldKind(kind, handler)` takes one kind of world datagram ahead of the
general handler, so the puppets don't go through the run's world-sync code.

### Tests

`tests/test_camp_puppets.py` (new) checks:

- **sending:** what is sent, at most 20 a second, the keepalive, never outside the
  camp lobby or in a run, the "gone" packet;
- **the puppet:** spawned in the right sheet, size, depth, frame and facing;
  untouchable; following smoothly and snapping across a teleport;
- **the layer:** out of sight from the other one;
- **removal:** the stale, departed and gone cases; no puppet of ourselves; an unknown
  character drawn as Ana;
- **the run:** no puppet outside the camp or during the fade, destroyed as the run
  starts, a torn-down camp leaving no handle on its uids, a recycled uid never written
  to;
- **the rest:** the name tag above the puppet, and netCore's routing of the datagram.

Fifteen deliberate breaks of the new code are each caught by at least one test.

## 2.0.0-dev72

The MODDED ONLINE menu in the main menu's own font. No server change: the server
stays at **1.0.13**.

### The main menu's font and casing

The main menu draws Play, Online, Options and the rest in the game's italic style,
in Title Case. The MODDED ONLINE menu and its popups now do the same:

- **The font:** every line of the page and its popups is in the italic style: the
  title, the rows, their values, the text fields, the hints and the popups' text. The
  sizes are unchanged.
- **The casing:** the rows, their values and the popups' buttons are in Title Case,
  as the main menu writes its own. "HIDE ROOM CODE  OFF" reads "Hide Room Code  Off",
  and "I UNDERSTAND" reads "I Understand".
  - "IP" and "OK" stay in capitals.
  - A value with lowercase in it is left as it is ("1 file(s) synced").
  - The title on the scroll stays in capitals, as a heading.
  - The popups' titles are drawn as written ("Restart Required").
- **Unchanged:** the camp plaque, WAITING FOR PLAYERS, the character-select room
  code, the run status line and chat keep the bold upright style, which is what the
  game uses in a level.
- **The old look** (the fallback) is unchanged, in capitals.

### Tests

`tests/test_vanilla_ui.py` checks that the menu and popups are in the italic style,
that the in-level text is bold, and the Title Case rules. Three more deliberate
breaks are each caught: the menu back in bold, no Title Case, and the popups'
buttons in capitals.

## 2.0.0-dev71

The game's look at the right size. dev70's first screenshots showed everything drawn
correctly, and every line of text about 1.7 times too big. No server change: the
server stays at **1.0.13**.

### Fixed: the text was 1.7 times too big

vanillaUI measures the game's font once, from the quads the game lays out for an "H".
Those quads are tight around the capital, so what they give is the height of a
capital. dev70 took it for the whole glyph cell (the line height) and sized every line
for that. "MATCHMAKING", asked for at 44, had capitals 45 px tall.

Every size is now the height of a capital, in 1080p pixels, taken from the mockup the
layout was drawn on:

- the title on the scroll: 44;
- the rows and their values: 24 (25 for the selected row);
- the button hints: 22;
- popup text: 22, with the title at 32 and the buttons at 25;
- the camp plaque: 20, 15 and 17;
- chat: 17;
- the run status line: 15.

The vertical centring was already right and is unchanged.

### Fixed: the hints ran into each other

On SETTINGS, "LEFT / RIGHT  Change" was drawn over both "ESC / B  Back" and "Z / A
Select". The middle hint now gets the space between the other two and is shrunk to fit
it.

### Fixed: arrows on SYNC SAVE DATA

The gold arrows were drawn on any selected row with a value. SYNC SAVE DATA has a
result to show but nothing to step through. They now appear only where LEFT and RIGHT
change the value, and a value without them gets more room ("1 file(s) synced" was
squeezed small).

### Plaques fit their text

The camp plaque, WAITING FOR PLAYERS and the character-select room code are as wide as
their widest line, within limits, instead of a fixed width.

### Tests

`tests/test_vanilla_ui.py` checks that sizes are capital heights, that the middle hint
stays between the other two, that the arrows only appear on rows that change, and that
a plaque grows with its text. Forty-four deliberate breaks of the menu work are each
caught by at least one test.

## 2.0.0-dev70

The MODDED ONLINE menu now looks like the game's own OPTIONS screen. So do its
popups, the camp plaque, the character-select room code, the run's status line and
chat. No server change: the server stays at **1.0.13**.

### The look

Everything is drawn with the game's renderer (`set_post_render_screen`,
`ON.RENDER_POST_HUD`), from the game's own menu sprite sheets, in the game's font
(new `src/vanillaUI.lua`):

- **The menu page:**
  - the OPTIONS screen's layered brick walls (`menu_generic`, `menu_brick2`,
    `menu_brick1`);
  - the wood panel along the top, with the parchment scroll across it carrying the
    page's title;
  - the rows on the dark wall, the selected one on the red options bar;
  - a setting's value between the gold arrows, and text fields in the game's
    text-entry bar;
  - the ringed bottom panel with the button hints, and the connection status or
    error in its middle.
- **Popups:** the game's wood-framed panel, drawn in nine pieces so its border keeps
  its size at any height, with a gold title, the text wrapped to the frame and the
  buttons on the red bar.
- **Plaques:** the camp's room plaque, WAITING FOR PLAYERS and the character-select
  room code are drawn on the game's dark torn box. The status line and chat get a
  shadow over the game, and the line being typed sits in the text-entry bar.
- **The page fades in** over 0.15 s when it opens.

Where it comes from:

- **The sprite rectangles** were measured on the sheets themselves, extracted from
  `Spel2.exe` with the new `tools/extract_menu_sheets.py`.
- **The sheet sizes** are the ones the menu probe read back in game. If a sheet
  isn't that size, for example because a texture mod laid it out differently, the
  old look is kept and the log says which sheet.
- **The text:** the script API doesn't say whether the y given to `draw_text` is the
  top, middle or baseline of the text, so it's measured once from the glyphs the
  game lays out, and every line is centred on its row with that.

### Always a way back

The old look stays as the automatic fallback. It's drawn instead whenever the game's
look isn't actually drawing:

- before the render callbacks have run;
- if they stop;
- for a layer that raised an error. That layer stays on the old look for the session,
  and the error is logged once.

The first vanilla draw of each session is bracketed by a breadcrumb,
`mo_vanillaui.txt`, like modHost's `mo_fatal_calls.txt`. A session that died inside
that first draw leaves `drawing` behind, and from then on the old look is used until
the file is deleted. `mo_novanillaui.on` forces the old look.

### Fixed: the menu closed itself during HOST

In dev69's test, hosting closed the CONNECTING page with `no GUI frame for 7698 ms`.
The whole game had frozen for 7.7 s while the bridge launched, and the first update
afterwards ran before the first GUI frame. The watchdog took that for a menu nobody
could see. It now tells the two apart: a gap in the updates themselves means the whole
game was away, and the menu stays.

### Tests

- `tests/test_vanilla_ui.py` (new) checks:
  - the page is drawn from the right sheets in the right order;
  - the title, the rows, the hints, the moving red bar and the flipped arrow;
  - rectangles cut where they were measured;
  - text centred on its line whatever the font does;
  - long labels shrunk to fit;
  - the fallback before the render calls run and after they stop, and for a failed
    layer;
  - the flag file, a sheet of another size, and the breadcrumb both ways;
  - popups in nine pieces with their text wrapped and unchanged;
  - the camp plaque, the run status line and chat.
- `tests/menu_stub.py`: a recording renderer, texture definitions, quads and a font
  whose glyphs sit somewhere other than where they are drawn.
- `tests/test_menu_takeover.py`: the GUI stopping while the game runs closes the menu.
  The whole game freezing doesn't.

Forty deliberate breaks of the new code are each caught by at least one test: the 27
of dev69, and 13 more of the look and the watchdog.

## 2.0.0-dev69

The fix for dev68's main menu takeover, which switched itself off on the first
press. No server change: the server stays at **1.0.13**.

### Fixed: MODDED ONLINE switched itself off on the first press

In the first test, MODDED ONLINE showed on the main menu. The first press on it
opened something for a moment, then the row read ONLINE again and only the `[O]` key
was left. The desync log said why:

> main menu takeover: OFF -- the game opened its own Online menu after a press that
> was swallowed

That is the self-check working as meant. The mistake was where the press was
swallowed.

- **What dev68 did:** it hid the menu input in PRE_UPDATE and put the device's value
  back at POST_UPDATE. That is right for a transition, which is where inputSync syncs
  it.
- **Why that failed:** the main menu doesn't read its input between those two. Either
  it reads before PRE_UPDATE, so the hiding came too late, or after POST_UPDATE, so
  the put-back value handed it the very press we had hidden. Either way the game's
  menu took the press.
- **Now, the write point:** the input is read and hidden in `ON.POST_PROCESS_INPUT`,
  straight after the game builds it. The script API names that callback as the place
  to edit menu input.
- **Now, no put-back:** nothing is ever put back. Whatever reads the input after
  that, wherever it sits in the frame, reads our zero. The release latch already
  keeps swallowing a button that is still held when we let go, which was the only
  reason for the put-back.
- **Belt and braces:** PRE_UPDATE hides the input again if anything refilled it
  before the update. On the main menu its own direction flags
  (`screen_menu.controls`) are cleared too.
- **A build without POST_PROCESS_INPUT:** PRE_UPDATE does it all, still without the
  put-back.

The case that can't work from where we are is now reported instead of failing
quietly. That is a SELECT on the ONLINE row arriving when the menu is already on its
way to Online, which means the game read the press before our callback ran. It
switches the takeover off with `the game took the press before ... ran`.

### Fixed: the probe's flag file, as Windows names it

The first attempt to arm the menu probe made `mo_menuprobe.on.txt`. Windows Explorer's
New > Text Document does that, and with file extensions hidden it shows as
`mo_menuprobe.on`. The probe looked for the exact name only, so it never armed.
`mo_menuprobe.on` and `mo_nomenuhook.on` now count under either name. `.gitignore`
and the packaging script leave the `.txt` names out too.

### Better failure lines

The self-check's line now says which callback did the swallowing, the menu's state
at the press, and what the menu was doing when the game turned out to have taken it.
For example: `(in POST_PROCESS_INPUT, at menu state 7; 32 ms later the menu was id
0, state 8, moving to 2)`. A second failure would explain itself without a probe
session.

### On the clock

The repeat for a held direction (0.3 s, then every 70 ms) and the takeover's
time-outs now count milliseconds, not calls. How often the input callback runs, per
engine update or per display frame, is not known yet, and the menu should feel the
same either way.

### The probe says where in a frame the menu moves

`mo_menuprobe.on` now also writes down:

- the order its callbacks run in on the main menu, once;
- `menu moved between X and Y`: the two callbacks the main menu's state changed
  between. That is where the menu really reads its input;
- the input refilled before PRE_UPDATE, or changed during the update, if either ever
  happens.

The input it logs is taken in POST_PROCESS_INPUT, before anything of ours touches it.

### Tests

- `tests/menu_stub.py`: the stub's main menu can read its input at any of four places
  in a frame, can linger in its highlight state before moving on, and can have its
  input filled a second time before the update.
- The takeover is tested in every combination of those:
  - SELECT opens our menu and never the game's;
  - BACK never reaches the game's menu;
  - VANILLA ONLINE reaches the game;
  - the input stays hidden while our menu is up.
- Also new:
  - nothing is put back, and the menu's direction flags are cleared;
  - the PRE_UPDATE fallback works;
  - a press taken before our callback is reported, with the [O] chip back;
  - the repeat rate doesn't change with the call rate;
  - the failure line carries its detail;
  - the probe says where the menu moved, and writes the callback order once.

Twenty-seven deliberate breaks of the new code are each caught by at least one test.
The first of them puts the swallow back in PRE_UPDATE.

## 2.0.0-dev68

MODDED ONLINE moves into the game's own main menu, and the menu answers a
controller. It still looks as it did: the game-styled look comes next, once the new
menu probe has measured the game's own sprites in game. No server change: the server
stays at **1.0.13**.

### MODDED ONLINE is the main menu's ONLINE row

The game keeps its main-menu rows in a list the script API doesn't expose, so a row
can't be added. The ONLINE row is taken over instead (`src/mainMenuHook.lua`).

- **The label:** the row reads MODDED ONLINE on the main menu, in the game's casing.
  Everywhere else it's the game's own text: on other screens, in the game's Online
  menu, and once the script is switched off. "Online" (string `0xa1023681`) is used
  nowhere else, so no other text changes.
- **SELECT on it** opens the MODDED ONLINE menu. The press is swallowed before the
  engine's update, so the game's Online menu never opens.
- **VANILLA ONLINE**, the last row of our root page, gives the row back. The label
  is restored and one SELECT on that row is handed to the game, which opens its own
  Online menu. Backing out of that menu brings MODDED ONLINE back. A Modded Online
  room that's still open is left first, with a toast.
- **Which row is ONLINE:** index 1. The strings and the row icons on `menu_basic`
  are both in the order Play, Online, Options, Leaderboards, Player Profile, Quit
  Game. If a press on another row ever opens the game's Online menu, that row is
  used from then on, and the log says so.
- **A language change** reloads the string table and wipes the label. It's put back
  within a second, and the new language's text is what gets restored later.

### When it can't: the [O] chip

The `[O] MODDED ONLINE` chip and the O key are gone, except where the takeover can't
install. Then they come back, and the reason goes to the desync log. That happens
when:

- a piece of the script API is missing: `change_string`, `get_string`,
  `hash_to_stringid`, the main menu's fields, or `ON.PRE_UPDATE`;
- the menu input can't be read or written;
- the game opens its own Online menu after a press we swallowed. This self-check also
  closes our menu, since both menus would answer every press from then on;
- `mo_nomenuhook.on` is in the pack folder. That's the switch to use if the takeover
  misbehaves.

It installs on the title screen or the main menu, never during the logos, where the
string table may not be loaded yet.

### Controllers

The menu and the popups now read the game's own menu input, `game_props.input_menu`
(new `src/menuInput.lua`), so a controller works the way it does in the game's own
menus.

- **Nothing reaches the menu underneath:** while our menu or a popup is up, the input
  is read and then zeroed in PRE_UPDATE, the write point inputSync already uses on a
  transition. The game's menu stays where it was, highlighted on MODDED ONLINE.
  During a run the module does nothing, because inputSync owns the field then.
- **Held directions repeat** after about 0.3 s, counted in engine updates.
- **The keyboard** works as before (arrows, Z, ESC), and ENTER selects too. While our
  menu is up the keyboard is still taken from the game.
- **Closing:** the button that closed the menu is swallowed until it's let go (up to
  a second), so B or ESC can't also send the game's menu back to the title screen.
- **The press that opened the menu** can't pick a row: SELECT and BACK are ignored
  for 0.15 s after it opens.
- **A popup over the camp or character select** also stops the spelunker while it's
  up.
- **A watchdog:** if no GUI frame arrives for 2 s, the menu closes and the game gets
  its input back, so the main menu can never be left deaf behind a menu nobody can
  see.

### The menu

- **No CLOSE row:** BACK closes the menu. The root page is HOST, JOIN, MATCHMAKING,
  DISCORD and SETTINGS, plus VANILLA ONLINE with the takeover.
- **Settings change with LEFT and RIGHT,** like the game's own options. A held LEFT
  or RIGHT changes a setting once. SELECT still works.
- **A CONNECTING page:** hosting, joining and matchmaking used to close the menu at
  once. The menu now waits on a CONNECTING page (with CANCEL), shows the room once
  it's reached (`- ROOM ABCD -`), and closes as the screen fades out for character
  select. An error stays on the page, with BACK.

### Fixed: chat and the popups shared ENTER

In the camp, RESTART REQUIRED could come up while the chat box was open. ENTER then
answered the popup and sent the line at the same time, and T opened the box behind
it. Chat now leaves the keys alone while a popup is up.

### The menu probe (new diagnostic)

`mo_menuprobe.on` arms `src/menuProbe.lua`, which writes `mo_menuprobe.txt` a line at
a time, bounded at 400 lines. It records:

- which script API pieces exist, or the error when one doesn't;
- every MENU_* texture definition;
- the main-menu labels and the button-glyph strings;
- the main menu's state, and the menu input as the engine filled it, as they change;
- the OPTIONS screen's panels: where each sits, and which part of its sheet it shows;
- engine updates per GUI frame, and which render hooks fire on each screen.

Words in the flag file add modes. `draw` puts test text in the game font on the main
menu, and on OPTIONS every MENU_* sheet with the panels outlined on it, for a
screenshot. `capture` checks whether the game still reads the keyboard into the menu
input while the keyboard is taken. HANDOFF section 15 says what to run.

### Tests

- `tests/menu_stub.py` (new, not a test file) is the shared stub. It models the
  engine's update, the main menu, and how the game's menu answers the input its
  update actually read.
- `tests/test_main_menu_hook.py` (new): when a press is swallowed and when the menu
  opens, in every menu state; the label and its casing; the hand-over to VANILLA
  ONLINE and its time-outs; the self-checks; install, and every reason it can fail.
- `tests/test_menu_input.py` (new): edges and repeats; the game seeing nothing while
  our menu is up; nothing written during a run; PRE_UPDATE returning nothing; the
  release latch; the held press that opened the menu; popups in the camp.
- `tests/test_menu_takeover.py` (new) runs the three modules together: opening from
  the ONLINE row, controller and keyboard navigation, VANILLA ONLINE there and back,
  the fallback chip, the self-check, a build where ONLINE is another row, controller
  answers to the popups, LEFT and RIGHT on settings, the CONNECTING page, the
  watchdog, chat against a popup, and the module order in `main.lua`.
- `tests/test_menu_probe.py` (new): inert without the flag, a fresh file per launch,
  errors logged with their text, the line cap and the collapsing of repeats.
- `tests/test_settings_menu.py`: the root page without CLOSE, and ESC closing it.

Twenty-one deliberate breaks of the new code are each caught by at least one test.

## 2.0.0-dev67

Three things for the public test. No server change: the server stays at **1.0.13**.

### ENABLE DEBUG MESSAGES (new setting, off by default)

Every `print()` lands at the top left of the screen. Ours are diagnostics: setup
reports, hosting summaries and error traces. A hosted mod's own debug prints arrive
the same way, because it runs in our Lua state; hdmod's
`message("APPLIED IDOL OWNER ...")` is one. With the new SETTINGS switch off, none
of them show.

- **What it covers:** `main.lua` gates all five functions that print on screen:
  `print`, `message`, `printf`, `prinspect` and `messpect`. `MO_DEBUG` from the
  console still shows everything.
- **Nothing is lost:** the diagnostics still go to the desync log and the boot log.
- **Before the setting is known:** netCore reads `config.json` only after the first
  lines may have printed. Those are held, then shown or dropped once the setting is
  read. If netCore never loaded, they're shown.
- **The one exception:** the warning that a second copy of Modded Online is enabled
  always shows, because nothing else works in that state.
- The SETTINGS page has seven rows now, so they sit slightly closer together. Every
  other page keeps the full spacing.

### Restart Required

Ticking or unticking a mod in Playlunky's options, or pressing "Undo Modded Online's
setup", now brings up a RESTART REQUIRED popup in the menu's style. Before, the only
notice was a printed line, which the new setting now hides by default.

- It shows straight away on any screen except a level or a transition, where it
  would take the keyboard from the game. A change made mid-level waits for the camp
  or a menu.
- It never shows during an online run, because the change itself waits for the run
  to end.
- At a first launch it waits for the first-run popups.
- A change applied at boot (a tick from a session that was closed in the options
  panel) asks too.

### A new first popup

There are four first-run popups now. The new first one says how to set mods up:

> To use modded online, ensure all script mods (other than modded online) are
> disabled. To play a mod, please enable it under playlunky options and restart the
> game.

Players who already answered the popups won't see it. `"firstRunDone":false` in
`config.json` shows them all again.

The first-run popups and the restart notice now share one piece of code
(`popupFrame` in `src/menuUI.lua`). The pause before a press counts re-arms
whenever a popup comes back on screen.

### Removed: the old shim, and the stale tests

Two modules the game hadn't loaded since dev42 and dev44 are deleted:
`src/shimInjector.lua` (the old injected determinism shim, 527 KB) and
`src/optionSync.lua`. The six test files that tested only them went too:
`test_option_sync`, `test_determinism_shim`, `test_shim_boot`, `test_shim_clock`,
`test_world_mailbox` and `test_content_world_state`.

The world mailbox's tests were 8 of the 16 long-standing failures; the other half of
that mechanism left `eventSync` long ago. The other 8 were `tests/test_seeded_run.py`.
It tested the seeded-run flag removed in dev46, whose entry already listed the file
as gone, and it's deleted now too. The suite runs with no failures.

None of this changes anything that runs, because neither module was loaded.
`netCore`'s check for old injected blocks in other mods' `main.lua` stays, because
it matches the markers itself.

### Tests

- `tests/test_debug_messages.py` (new) runs the gate from `main.lua`. It checks
  that:
  - off hides everything, on shows all five printers, and the switch is read live;
  - MO_DEBUG shows everything;
  - early lines are held, then shown or dropped, in order and up to a limit;
  - a hosted mod's prints are gated too;
  - the second-copy warning always shows;
  - the gate is installed before anything can print.
- `tests/test_first_run.py` covers the four popups and the restart notice. For the
  notice it checks:
  - its text and button;
  - that it waits for the first-run popups;
  - where it shows and where it waits;
  - that it never shows during an online run;
  - one notice for two changes, and nothing saved.
- `tests/test_setup_options.py`: ticking, unticking, a change found at boot and the
  undo button all ask for a restart; nothing changing asks for nothing.
- `tests/test_settings_menu.py`: the new switch, its default, and the spacing of
  the seven rows.

Fourteen deliberate breaks of the new code are each caught by at least one test.

## 2.0.0-dev66

A SETTINGS page in the Modded Online menu with two new switches, and three popups
the first time Modded Online starts. No server change: the server stays at
**1.0.13**.

### The first-run popups

The first time Modded Online starts, three popups come up over the main menu, one
after another. They're drawn like the Modded Online menu: the same panel, banner,
rows and footer.

1. **Modded Online 2**: the notice about AI-assisted development, the old version
   corrupting mods, reinstalling them, and reporting bugs to the Modded Online
   Discord. It has one button, I UNDERSTAND.
2. **Automatically Send Desync Errors**: YES switches on AUTOMATICALLY SEND LOGS,
   and NO leaves it off.
3. **Automatically Sync Data**: YES switches on AUTOMATICALLY SYNC DATA, and NO
   leaves it off.

The text is as written. Titles and buttons are in capitals, like every other label
in the menu.

- **Once:** `firstRunDone` in `config.json` is saved after the last answer, and
  they never come back. Each answer is saved as it's given, so closing the game
  half way keeps those answers and shows the popups again from the start next time.
- **The answer is the setting:** NO switches a setting off even if an earlier build
  had it on.
- **Input:** ARROWS move, and Z or ENTER selects. The game's own menu underneath
  doesn't see these keys, and the MODDED ONLINE menu can't be opened until they're
  answered. A press in the first 0.6 s after a popup appears is ignored, so mashing
  through the notice can't answer the next one unread. The keyboard stays blocked
  for 0.3 s after the last answer, so that key press doesn't reach the game's menu.
- **Layout:** the panel is the menu's own width, as tall as its content, and
  centred. The text is 24 point, wrapped to the panel by measuring it, and steps
  down a size if it wouldn't fit the screen. A title too long for the banner steps
  down too.

### Fixed: centred text was never measured

Every centred label in the menu was placed by a rough estimate, never by
measurement. The code asked the draw context for `draw_text_size`, but the
context has no such method; in the script API it's a global (width, then height).
Every call failed, so the code fell back to an estimate that is two to three times
too wide at 1440p.

That put the MODDED ONLINE title, the page subtitles, the footer and the room-code
plaque left of centre. The first test of the popups showed it plainly: the title
and footer were off centre, and the text wrapped at a third of the panel. The
global is used now, and the estimate is kept only for a build without it.

The name tags over the other players during a run (`inputSync.lua`) had the same
bug. Every tag was drawn starting at its player instead of centred over them. They
use the global now, and they're drawn and measured at the same explicit size: 18,
the API's documented default, which their old size 0 stood for. The width measured
is therefore the width drawn. They're display only and don't touch the simulation.
`tests/test_name_tags.py` runs the shipped `guiTick` and `measureName`.
- Release zips leave out `config.json` (`tools/spike2.py`), so a fresh install
  always sees them.

### The menu

- **The root page** is now HOST, JOIN, MATCHMAKING, DISCORD, SETTINGS and CLOSE.
- **SETTINGS** holds HIDE ROOM CODE, TEST PLAYERS and SYNC SAVE DATA, moved there
  unchanged, plus the two new switches below. BACK (or ESC) returns to the root
  page.
- Both new switches are saved in `config.json` with the other settings, and both
  are off by default.

### AUTOMATICALLY SEND LOGS

This switches on the desync-log upload from dev65, which used to be an option in
Playlunky's options panel. That option is gone, since two switches in two places
could only disagree. Anyone who ticked it in dev65 needs to switch this on instead.

### AUTOMATICALLY SYNC DATA

This does SYNC SAVE DATA for you every time the game's main menu comes up.

- **When:** once per visit to the main menu. It waits until the menu has been up
  for 1.5 seconds and has finished fading in. Arriving there often means a run just
  ended, and the game may still be writing its save. The copy reads whole files, so
  it lets that save land first.
- **What:** the same copy as the button. The result shows on the SYNC SAVE DATA row,
  and the mod's own original is still kept once as `.before_mo`. The desync log
  says which of the two ran (`save share: AUTOMATICALLY SYNC DATA -> ...`).
- **When not:** never while this machine holds a room host's save, the same as the
  button.
- **Worth knowing:** it copies Modded Online's progress over the mod's own every
  time. Someone who also plays the mod on its own, outside Modded Online, should
  leave it off, or that progress is overwritten at the next main menu.

### Playlunky's options panel

The "Play <mod> online" checkboxes no longer carry a description each. It was the
same paragraph under every installed mod. The label says what the box does, and
ticking one still prints that Playlunky needs a restart. "Skip hosted mods' custom
textures" and "Undo Modded Online's setup" keep their descriptions, since those say
when to use them.

### The repository

Per-machine files that had been committed are now out of git and in `.gitignore`:

- `config.json`: it was already listed in `.gitignore`, but it had been committed
  before the rule, so every clone got one player's name and join address. The game
  writes its own on first use.
- `tools/load_order.backup.txt`: one machine's load order.
- `save.dat.parked_for_journal_test`: a save parked during a test.

`.gitignore` also covers every `*.log` now, such as the test players'
`test_player_<name>.log`. Test data that came from real logs now uses an address
reserved for documentation (`203.0.113.7`) and a made-up account name.

### Fixed: SYNC SAVE DATA after a restore that failed at launch

Suppose the last session ended while a peer was on the room host's save. At launch,
the player's own files are put back. If one of them can't be written back, the
host's file stays in the pack. Nothing had been borrowed since launch, so SYNC SAVE
DATA didn't know, and it would copy the host's progress into the player's own mod.

It now refuses while any parked copy is still on disk. Those are cleared only once
the player's own files are verifiably back. Without this, the automatic sync would
have made the same copy by itself.

### Tests

- `tests/test_settings_menu.py` (new) runs the real menu. It covers:
  - the root and SETTINGS pages;
  - both switches flipping and being saved;
  - the moved settings still working;
  - BACK and ESC;
  - every row clearing the footer.
- `tests/test_save_share.py` covers the automatic sync:
  - it waits for the menu to settle and fade in;
  - it runs once per visit, and again on the next visit;
  - it does nothing when off, or with a config from before the setting;
  - it runs only on the main menu;
  - it never copies a borrowed save;
  - after leaving a room, it copies the player's own save;
  - the failed-restore case above.
- `tests/test_log_ship.py`: the upload follows the new setting, which is off by
  default, and the Playlunky option is gone.
- `tests/test_first_run.py` (new) runs the real menu through the popups:
  - each one's title, exact text and buttons;
  - YES and NO in every combination, including NO over a setting that was on;
  - each answer saved as it's given, and `firstRunDone` only at the end;
  - ENTER, the pause before a press counts, and the keyboard kept from the game;
  - ESC and O doing nothing while the popups are up;
  - the main menu coming back afterwards, and the popups never returning;
  - closing half way, the title screen, and a config without the flag;
  - the wrapping, the layout order and the long title;
  - the text filling the panel, and the title and footer centred.

  The stubs give `draw_text_size` as a global, as the game does, with a width per
  character that differs from the fallback estimate. A test can therefore tell a
  measurement from a guess, which the old stubs (a method on the draw context)
  never could. Fourteen deliberate breaks of the code are each caught by at least
  one test, including the old method call and a swapped width and height.
- `tests/test_settings_menu.py` also checks that the menu's title and subtitle are
  centred.
- `tests/test_setup_options.py` (new) runs the real `SetupUI.install()`. It checks
  that:
  - the per-mod checkboxes have no description, passed as an empty string and
    not nil;
  - they still start ticked for what is armed;
  - the other two entries keep their descriptions.

## 2.0.0-dev65

A Jungle desync fix and the first version of sending desync logs to Discord.
**Server 1.0.13**: the log upload needs it. On an older server, the game simply
holds on to its log.

### The 2-4 desync: the water snapshot came back

The capture (room BITO) showed:

- **1-1 to 2-3 matched.** Every floor matched, and both machines left 2-3 on the
  same frame (`13:2588`).
- **2-4 generated identically.** All ten PRNG streams were identical at both
  `gen[pre]` and `gen[post]`.
- **The first frame differed.** The peer had one more `MONS_CRITTERCRAB` and one
  more `ITEM_LEAF` (1553 entities against 1551).
- **The party split by `15:720`.** On the host player 2 was dead; on the peer they
  were alive somewhere else. 3-1 then generated differently from a different party,
  and the resync warp to 3-2 followed.

The extra pair is one frog on one lily pad. hdmod's frogs are `MONS_CRITTERCRAB` and
its lily pads are `ITEM_LEAF`. Both are placed at `ON.LEVEL` by `add_jungle_deco`,
which rolls the shared PRNG only where `is_liquid_at` says there is open water.

Spelunky 2 simulates liquid across worker threads, so two machines a frame or two
into a level don't agree on the exact waterline tiles. One tile of difference
changes how many times `LEVEL_DECO` is drawn, and everything after it moves.

This is the bug the injected shim fixed in **v21**. It answered `is_liquid_at` during
a mod's `ON.LEVEL` callbacks from a snapshot taken at `POST_LEVEL_GENERATION`, before
any physics has run. Moving from injecting into the mod to hosting it carried
everything else over (ordered `pairs`, the anchors, the clock, the mod's own
`math.random`) but not this. The log header says `shims=fyi.hdmod=hosted`, and
nothing in `src/` outside the old shim mentioned liquid at all.

`src/determinism.lua` now does it again for hosted mods:

- **The snapshot** is taken at `POST_LEVEL_GENERATION`, registered ahead of every
  callback the mod registers.
- **The mod's `ON.LEVEL` callbacks** read `is_liquid_at` from that snapshot. The
  window closes even if a callback throws.
- **Everything else** still reaches the engine: piranhas, drowning, water a bomb
  displaced.
- **It applies to the same mods as before:** hdmod (by its `POSTTILE_STARTBOOL`
  global) and run-plan mods, and only in a room. A dry floor and solo play keep the
  engine's answer.

### Desync logs to Discord (new, opt-in)

A new option, **Send desync logs to the server's Discord**, lives in Playlunky's
options for Modded Online and is off by default. With it on, a run that desynced
sends its log to the Modded Online server when the run ends. The server posts it as
a `.txt` file to the Discord channel its operator set up, with a bot or a webhook.
Setup is in `server/DISCORD.md`.

- **What counts as desynced:** a `FLOOR DESYNC`, a `POSITION DESYNC` or a resync warp
  on this machine. The first machine to see one tells the room (a `desyncseen` event),
  so every player who opted in sends their side, and the host's log goes too even
  though only peers see a `FLOOR DESYNC`. The pair lands together under the same room
  and seed.
- **What is sent:** this run's own section of `desync_log.txt`, from its
  `=== Modded Online` header. A run longer than 4 MB keeps its start and its end and
  says what it cut.
- **How it travels:** `src/logShip.lua` sends base64 parts of 900 characters over the
  existing UDP connection. The server acknowledges them cumulatively; lost parts are
  resent and parts may arrive in any order. A log waiting for a server that forwards
  logs is kept for 30 minutes (two at most), including across leaving a room.
  Unticking the option stops an upload in progress.
- **Server (`on_logup`):**
  - It accepts only from a room's members, and only when Discord is configured.
    `joined` now tells the client whether it is (`logs`).
  - Limits: 4 MB per log, 6 logs per player per hour, 4 posts in flight.
  - It replaces IPv4 addresses with `x.x.x.x` and the account name in Windows user
    paths with `<user>`, and posts with mentions disabled.
  - The bot token comes from the environment or `server/discord_config.json`, which
    is git-ignored. It is never logged or sent to a client.
  - Discord's rate limit is waited out. A closing server waits up to 20 s for posts
    still in flight.
- **New netCore hooks:** `Network.sendServer` and `Network.onServerMessage` let a
  module talk to the server rather than the room.

### Also

- **`packopts=` ignores Modded Online's own `mo_` options.** These are the mod
  picker, the texture escape hatch and the new log option: per-player choices that
  build nothing. Hashing them made two machines' digests differ whenever two players
  simply chose differently. The count in that line drops accordingly.

### Tests

- `tests/test_liquid_snapshot.py`: two machines whose water settled differently roll
  identically; without the snapshot they would not. Gameplay still sees live water,
  and solo play, mods that don't build levels and dry floors are untouched. The
  window closes on a throw, and each floor gets its own snapshot.
- `tests/test_log_ship.py`:
  - base64 against Python's;
  - what triggers an upload, the room announcement and the option;
  - a full upload with lost parts, the window and per-frame cap;
  - refusal, keeping the log for the next server, stopping when unticked;
  - giving up, asking again for a lost answer;
  - trimming, and this run's section of the log.
- `tests/test_discord_logs.py`: redaction, the message and filename, the
  configuration, the exact HTTP request for a bot and a webhook, rate-limit retries
  and error reporting. Nothing talks to Discord.
- `server/test_server.py`: the upload end to end on the real UDP server:
  - refused with no Discord;
  - parts out of order and repeated, posted once;
  - a lost answer asked for again;
  - a damaged log reported;
  - the hourly limit.

## 2.0.0-dev64

Three bugs from the first full run after hdmod's tutorial, plus one found in the same
capture. The server is unchanged; 1.0.12 is still the build to run.

### Mama Tunnel's donations ran on one machine only

hdmod's shortcut donations (`lib/shortcut.lua`) ride on the vanilla Mama Tunnel dialog
on a TRANSITION, and that dialog is driven by the engine's MENU input,
`game_manager.game_props.input_menu`. The engine fills that field from each machine's own
devices. The lockstep gate fed the player slots and never touched it, so her dialog only
advanced on the machine whose player pressed. hdmod's `donate()` takes the bombs from
player 1 first, so the machine that pressed took the host's bomb and the other machine
never did. The capture shows player 1 with 4 bombs on the host's machine after the
transition, a bomb count that never matched again. It also shows a `POSITION DESYNC` on
that transition (`8:600`), while one machine's party stood in her dialog and the other's
walked.

Fixed in `src/inputSync.lua`. On a transition, the menu input now travels with the
gameplay input:

- **Recorded with the gameplay input.** Each player's menu input goes into the same
  per-frame record, above bit 16. `buttons_gameplay` is 16 bits, so the INPUTS bits
  and the sentinel are untouched. A level's records are bit-for-bit what they were.
- **Applied to the party.** On every simulated transition frame, `input_menu` and
  `input_menu_previous` hold the party's menu input, meaning everyone's presses
  together. This happens in our `PRE_UPDATE`, which runs before the engine's update
  and before hdmod's donation check (callbacks run in registration order).
- **Device value restored after the update.** The journal and pause menu read the
  field after the update (hdmod's own journal lock relies on that), so they still
  answer this player's own presses.
- **Synced buttons:** SELECT, BACK, LEFT, RIGHT, UP and DOWN. JOURNAL, DELETE and
  RANDOM stay local.
- **Presses into a player's own UI are not shared.** Presses made into a player's own
  pause menu, journal or chat box are not recorded. While a player's pause menu is
  open, that frame gets no menu input on any machine, because hdmod only handles a
  donation while `pause_ui.visibility == 0` on its own machine.
- **Taps during a stall are latched.** The gate records each frame once, so a tap
  that came and went while the gate was stalled used to be lost. It now lands in the
  next frame recorded.
- **The transition hold covers it too.** The first second of a transition already
  holds gameplay input neutral; it now holds menu input neutral as well.
- **Both fields are written, or neither.** `input_menu_previous` is written before
  `input_menu`, because overriding the current input without its previous one would
  read a held press as a new press every frame. If this build refuses either write,
  the sync switches itself off for the session and says so in the log, instead of
  overriding half the pair.

### The tutorial came back after the first real run

hdmod's prologue lives in the engine's `savegame.tutorial_state` (0 nothing, 1 journal
got, 2 key spawned, 3 door unlocked, 4 complete), and `camplib.is_prologue_active()` is
`tutorial_state <= 2`. hdmod never writes it; the engine moves it on when the key
unlocks the camp's main exit and the first adventure starts through it. Online that
door is inert (`can_enter` is false), so neither happened. The capture shows
`prologue=true ... tutorial=2` on the death screen after a full run, and every camp
after that replays the rope entry and the journal and keeps the main door locked.

Fixed in `src/determinism.lua` with a new hdmod adapter, `hd-prologue-exit`, beside
`hd-tutorial-door`. A run started from the main exit completes the prologue (state 4),
the way walking through that door would have. It only does so where the door could
have opened:

- **State 3:** the door is already unlocked.
- **State 2, camp right after the tutorial:** this is the camp where hdmod hands the
  party the key (`is_post_tutorial`).
- **State 2, tutorial finished before:** hdmod's tutorial record list is not empty.
  This also rescues a save that already lost the key once, like the host's save now.

States 0 and 1, and a party that never finished the tutorial, are left alone,
because in the game itself the door would still be locked. Every input to that
decision is identical on every machine.

### The Udjat key and chest on two floors, sometimes two keys

hdmod places its own Udjat key and chest (one level of 1-2 to 1-4, chosen once per
run). At the start of each run it also raises quest flags 17, 18 and 19 (Udjat eye,
black market and drill "already spawned"), so the game never places its own on top.
That run setup (`lib/flags.lua`) is gated on `QUEST_FLAG.RESET` in
`PRE_LEVEL_GENERATION`.

`applyFreshRunReset` zeroes `quest_flags` in both `PRE_LOAD_SCREEN` and
`PRE_LEVEL_GENERATION`, and our callbacks run before the hosted mod's, so hdmod never
saw the flag. The game then placed its own key and chest as well. The capture shows
it on the run's floors:

| Floor | Key | Chest | Quest flags | Whose |
|---|---|---|---|---|
| 1-2 | yes | yes | 17 clear | hdmod's pair |
| 1-3 | yes | no | 17 now set | the game's own |

Flag 18 is never set, because hdmod's block never ran.

hdmod's other run setup on that flag was lost the same way: its per-run feat counters,
its character-unlock coffins, its custom-entity carry-over and Yang's turkey pen.

Fixed in `src/eventSync.lua`. On a fresh run's first load, our early `PRE_LOAD_SCREEN`
and `PRE_LEVEL_GENERATION` callbacks raise the flag again after our reset, for the
hosted mods' callbacks (`showRunReset`). A callback that `main.lua` registers after
hosting lowers it again before the engine acts on the load (`installRunResetWindow`).
The engine sees exactly what it did before, every machine raises the flag at the same
point of the same ordered run start, and `POST_LEVEL_GENERATION` is a backstop.

The flag is only raised when all of these hold:

- the level ordinal is 0;
- the load is a LEVEL;
- the machine is in a run, with no restart pending;
- the closing callback is installed.

The other installed packs were checked: Randomizer reads the flag only in
`ON.LOADING`/`ON.TRANSITION` (outside the window), Pit of 100 Trials clears it itself,
and 2.5 resets per-run state on it.

### Also: two camps' doors at once

`campDoors` was emptied when a run ended but not when a camp was rebuilt without one,
for example going back to the menu and character select and then the camp again. The
previous camp's door uids stayed in it, and the capture logged `camp doors hooked:
1561=..., 1567=main exit, 1587=..., 1593=main exit`. Uids are recycled every level,
so pressing UP beside whatever entity inherited one could ready up or start the run.
`pollCampDoor` now empties the table when it hooks a camp.

### Tests

- `tests/test_transition_menu_sync.py`: two simulated machines run the real
  `preUpdate`, exchange records and must see the same menu input on every frame. It
  also covers:
  - one player's press reaching both machines on the same frame;
  - DOWN/LEFT being synced;
  - the hold, the stall latch and the post-update restore;
  - JOURNAL staying local;
  - pause, journal and chat exclusions;
  - the record layout.
- `tests/test_run_reset_window.py`: the engine's dispatch order around our early
  callback, hdmod's run setup and our late callback, every gate condition, and the
  wiring (shown after our reset, installed after hosting, the post-generation
  backstop).
- `tests/test_prologue_exit.py`: every `tutorial_state` and key case.
- `tests/test_camp_doors.py`: a rebuilt camp holds only its own doors.

## 2.0.0-dev63

Two bugs from the first full two-player run of hdmod's tutorial. **Server 1.0.12.**
The client half of the second fix works against a 1.0.11 server too.

### The tutorial's floors desynced from 1-2 onward

Both logs agreed on 1-1 and on the first generation of 1-2 (`ent=2020350654` on both
machines). What broke it:

1. hdmod opens a story journal at the start of every tutorial floor and holds the game
   in its fade pause until that player closes it. Each player closes theirs whenever
   they finish reading.
2. The peer closed first, engaged sequence 2 and waited for the host's inputs. The host
   was still reading: its gate cannot engage while its sim is held, so it kept
   resending its sequence-1 inputs.
3. After 4 s the peer's stall detector saw a live peer on a different sequence, read it
   as "they're stuck below us" and asked for a resync warp. Nothing had diverged yet.
4. The warp reached the host **while its journal was still open**. When the journal
   closes, hdmod resumes its fade with `state.loading = FADE.IN`, which overwrote the
   `FADE.OUT` that `warp()` had just started. So the host never regenerated 1-2. Its
   gate took hdmod's fade as the warp's load boundary and engaged the rebased sequence
   on the old floor. The peer regenerated (`ent=1257534570`). The logs show
   `FLOOR DESYNC` on 1-2 and 1-3 and `POSITION DESYNC` in between.

Gameplay looked synced because the inputs stayed in lockstep. The two worlds under
those inputs were different, which is why killing the peer still worked but the
desync notices kept coming.

Fixed at both points:

- **A held peer is not a desync** (`src/inputSync.lua`). Input packets now carry
  `h = 1` while the sender's sim is held by a load, a fade or a content mod's own
  pause. `stallDesyncRole` skips a peer that said so within the last 3 s. The 3 s
  covers the packets sent after hdmod reopens its fade but before the new sequence
  engages. A peer that stays on another sequence after its hold ends is detected
  exactly as before, just later. The death screen and other run screens outside the
  gate are not marked held. Packets from a running machine are byte-identical to
  dev62's.
- **A resync warp waits out a mod's own pause** (`src/eventSync.lua`,
  `applyPendingWarp`). It was already deferred while a load fade was in flight. Now it
  also waits while the fade pause (2) is up with no load, which is the same condition
  as inputSync's `modUiPause`. It holds the whole payload, so the rebase and the warp
  still happen together once the journal closes and hdmod's fade finishes.

### "Waiting for everyone to pick a character..." after the tutorial

After the tutorial both players reach the camp on the same frame (both logs show
`run ending` then `lobby ready announced ... roomStarted=true` at `11:1305`). Each
machine sends `endrun` and then `ready`, and the server receives the two machines'
messages interleaved. So the first finisher's `ready` arrived before the last
finisher's `endrun`, and that `endrun` reopened the room and cleared every ready. The
client announces readiness once per camp visit, so it never sent it again. The lobby
stayed at `1 / 2 READY` and the host's door refused to start.

- **Server 1.0.12** (`server/server.py`): `Client.readied_after_leaving` records a
  ready sent after the player left the run. Both reopen paths (everyone ended the
  adventure, and a party wipe) keep that ready and clear the rest, which is still
  True from before the run. `SERVER_VERSION` and `EXPECTED_SERVER_VERSION` are 1.0.12.
- **Client self-heal** (`module.pollReadyHeal`, `src/eventSync.lua`): in the lobby,
  after this camp visit has announced, and only once the room has **reopened**
  (`roomStarted == false`), if the lobby list shows our ready differing from ours,
  resend it, at most once a second. It never resends into a started room, because a
  ready there asks to rejoin the running game. This also covers a lost `ready`
  datagram, since `ready` is one unacknowledged UDP send. It also fixes the bug on a
  server that has not been redeployed.

### Tests

- `tests/test_journal_pause_sync.py`: the detector with a held, a running and a
  formerly held peer; `h` on the wire only when held; `preUpdate`'s held decision
  (mod pause, load, running, death screen); the warp held inside the pause and
  applied after it.
- `tests/test_ready_heal.py`: the resend, its rate limit, never into a started room,
  public-room door votes, malformed lobby lists.
- `server/test_server.py`: "finishing the run together keeps a ready sent from the
  camp". Five of its checks fail against 1.0.11.
- `tests/test_tutorial_door.py`: the version check now asserts the two halves are
  equal and at least 1.0.11, instead of pinning 1.0.11.

## 2.0.0-dev62

Tutorial level 2 still crashed under dev61. **dev61's fix was the wrong shape;
this replaces it.**

### What the capture said

The dev61 log line fired exactly as designed — `NOT overriding -- the mod is opening
page 10 and the engine's list has only 8` — and the game died straight after hdmod
returned its list (`crash_frame.txt`: `OUT mod hdmod_journal.lua:965`). dev61 let
hdmod's own 12-page list through to reach page 10, and that **grew** the engine's list.

So growth is fatal when hosted on the tutorial's path too, not only the camp's. The
measured rule is now unconditional: **8 pages has never crashed, in any context; 12
and 20 always have.**

### The fix: a window, never growth

hdmod only ever *shows* four story pages per tutorial lock, so 8 is always enough room
— it just has to be the right 8. When hdmod opens a story page past the engine's count:

1. **The engine gets 8 pages that are the story entries being shown** — ids
   `600 + offset + 1 .. 600 + offset + 8`, with `offset = page - 2`, so the spread
   being opened is the window's first. hdmod draws every page from its own id
   (`page_number - page_offset`), so the content is right wherever it sits.
2. **The journal is pointed inside the window.** Overlunky's `show_journal` writes the
   full page into `current_page` with no bounds check; the sandbox's `show_journal`
   corrects it to `page - offset` the moment the real call returns, still inside
   hdmod's callback, before the engine runs a frame.
3. **hdmod sees full story numbering.** Its story lock compares
   `journal_ui.flipping_to_page` with `start + 1` and `start + count - 1`, so the
   sandbox's `game_manager` adds the offset back on the way out, while the window is
   in force and the story chapter is what is on screen.

`offset` is always even (hdmod only opens even pages), so no page changes side.
Window pages past hdmod's 20 entries (post-tutorial only) sit beyond the lock, where
it never lets the player flip.

### Why the proxy is safe

Audited against hdmod before writing it. hdmod only ever reads `game_manager.<field>`
— seven fields — and never calls a method on `game_manager` or `journal_ui`, passes
either to a function, writes a page field, or uses `type`, `pairs`, `rawget`,
`tostring` or a comparison on them. Everything except the two page fields is the real
object, and everything is the real object while no window is in force. It is installed
only with `mo_nojournalpages.on`; without the flag hdmod sees exactly what it always
did.

The camp (journal pickup, page 2) and tutorial level 1 (page 6) fit in 8 and are still
clamped exactly as before.

## 2.0.0-dev61

The tutorial crashed on entering level 2. **Caused by the journal workaround itself.**

### What the log said

`mo_journal.txt` from a fresh-save run, identical on both captures:

| Where | Engine offers | Override returned | Result |
|---|---|---|---|
| camp (`screen=11`) | 8 | 8 | fine |
| tutorial level 1 (`screen=12 level=1`) | 8 | 8 | fine |
| tutorial level 2 (`screen=12 level=2`) | 8 | 8 | **crash** |

The page list is the same on both levels, so the list is not what changed. What
changes is the page hdmod OPENS: `schedule_story_on_fade_in` calls
`show_journal(STORY, start + 1)`, and the tutorial locks are `{5,4}`, `{9,4}`,
`{13,4}`, then `{17,4}` after it — pages **6, 10, 14, 18**.

### Why that kills it

Overlunky's `show_journal` (`src/game_api/screen.cpp`) ends with

```cpp
gm->journal_ui->current_page = page;
gm->journal_ui->flipping_to_page = page;
```

and **no check against how many pages the chapter has**. `sameids` clamps the story
chapter to the engine's 8, so level 2 set the journal to page 10 of 8 and the engine
indexed off the end of the vector. Level 1 opens at 6, which is the only reason it
ever survived.

No mode of the flag could have fixed this: every mode returns the engine's count.

### The fix

The sandbox wraps `show_journal`, so the page being opened is known while the chapter
loads — Overlunky loads it synchronously and only writes the page afterwards, so the
chapter callback is the one moment the list is decided and nothing else can tell. The
override no longer clamps when that page is past the engine's count; the mod's own
list stands, since it is the only one that contains the page.

Every hdmod lock that opens within the engine's 8 also ENDS within it (journal pickup
`{1,4}`, tutorial level 1 `{5,4}`, replay `{1,8}`), so those are still clamped exactly
as before and the camp is unchanged. A test reads hdmod's own lock table and fails if
that ever stops being true.

### What is still not known

Level 2 onward now **grows** the story chapter (8 → 12 / 16 / 20) on the tutorial's
path. The only growth ever captured crashing is the camp's, which goes through
hdmod's chapter-0 hook and opens the story chapter from *inside* an Overlunky journal
callback. The tutorial opens it from an ordinary `POST_UPDATE`. Growth on that path
has never been tested — the clamp always got there first. If level 2 still crashes,
the last line of `mo_journal.txt` will read `NOT overriding -- the mod is opening page
10`, and that says growth itself is the problem on any path.

Also ruled out while reading Overlunky's source, so nobody re-derives them:
`JournalPageStory::construct` initialises every field that matters (the only one it
leaves is padding); backend locks are `recursive_mutex`, so re-entry is safe; and
although `set_callback` inserts straight into the `unordered_map` every dispatch loop
iterates, cleared callbacks are erased and `erase` never shrinks the bucket array, so
the map's capacity is fixed at boot far above its live size and cannot rehash during
play. `max_page_count` reads `2147483647` — Overlunky sets it on every override — so it
is not the limit either.

## 2.0.0-dev60

dev59 verified in game, and the verification turned up a much older bug that had
nothing to do with the journal crash.

### Confirmed working

`mode=sameids` on an empty flag, the engine's count with hdmod's own page ids; the
render probe collapsed to one line instead of four hundred; and — on the tutorial
level itself — `screen=12` (LEVEL) with `worldstate=2` (TUTORIAL), which is dev55's
adapter doing its job at the point that actually matters rather than only at run
start.

`sameids` still truncates hdmod's 20 story pages to the engine's 8. It remains a
workaround.

### get_game_manager() is not on this Playlunky build

Every JournalUI field in the capture read back `attempt to call a nil value (global
'get_game_manager')`. Not "journal_ui is nil" — the function is not a global at all.

Two real features called it inside a bare `pcall` and took the failure as "no journal
is open": `pollPlayFlow`, which waits for the death-recap book to finish animating
before launching character select, and `pollCloseStrayJournal`, which force-closes a
journal drawn over the character select. Neither has ever run on this build. The
wedged endless page-turn on CHOOSE ADVENTURER that the first one was written to
prevent was never actually being prevented.

A `pcall` around a missing global is indistinguishable from a legitimate "nothing
here", which is why this survived so long — it took a probe that printed the message
instead of swallowing it. `GameManager()` and `JournalUI()` in `src/util.lua` now try
`get_game_manager()` and then the `game_manager` global, latch the miss so a dead
lookup is not repeated every frame, and report which accessor worked.

It also parks the `max_page_count` hypothesis: that field cannot be read at all until
one of those accessors resolves on this build.

## 2.0.0-dev59

The tutorial door is confirmed working in game, and the journal now opens hosted
rather than killing the process. Four fixes, every one of them forced by a real
capture rather than guessed at.

### An empty override flag did the wrong useful thing

A player who creates `mo_nojournalpages.on` to stop the crash got `mode=restore` —
the engine's own page list, which is the non-crashing **control** for an experiment.
The crash stops, and the journal silently shows *vanilla* pages instead of hdmod's.
Empty now means `sameids`: the engine's count with the mod's own ids, which stops the
crash *and* keeps the mod's content. `restore` is still there by writing it in.

### The page-render probe burned the whole capture budget

It fires every frame the journal is open, so the first non-crashing capture spent all
400 lines on one identical line repeated — about a second of rendering. Useless by
itself, and actively harmful: a crash after that point would have had nowhere left to
write. Repeats are collapsed to one line plus a count.

### journal_ui cannot be read when the chapter loads

Every field came back `attempt to index a nil value` — the UI does not exist yet at
`POST_LOAD_JOURNAL_CHAPTER`. `max_page_count`, the leading candidate for the size a
grown list overflows, is now read at RENDER time, which is the one point it
demonstrably exists because it is drawing.

### An error message that was 87% path

`ERR(Mods/Packs/Modded Online DEV/src/modHost.lua:245: attempt to` — sixty
characters, fifty-two of them the path to the file doing the reporting. Lua's
`file:line:` prefix is stripped and the message kept.

## 2.0.0-dev58

The first real capture of the journal crash arrived, and it settles three things and
leaves one open. See HANDOFF.md #2 for the log and the reading.

Settled: the engine offers **8** pages hosted; **no page render is ever attempted**
(the page-render probe writes to the same file and never fired, so the process dies
in the engine's page *setup*, not in a draw — previously an inference, now measured);
and hdmod's own page clamp cannot engage in the camp because `screen` is CAMP not
LEVEL and `HD_WORLDSTATE_STATE` is NORMAL not TUTORIAL, which is why it returns all
20 pages there.

That last point means the camp journal and the tutorial journal are different cases.
In the tutorial both of those conditions hold — the second one only since dev55 — so
hdmod clamps its own list and never hands over the long one.

### Two fixes to the probe, from what the capture could not say

* `journal_ui state=? page_shown=?` — a `?` says the read failed and not what it
  failed on, which is a diagnostic that cannot itself be debugged. It now reports the
  error, so "no such field on this build" and "journal_ui is nil at this point in the
  load" stop looking identical.
* **`max_page_count` is now read.** It is the leading hypothesis for the mechanism
  and HANDOFF.md has flagged it unread for two sessions: the engine offers 8, hdmod
  returns 20, and returning 8 with hdmod's own ids does not crash — so the growth is
  what kills it, and something downstream is sized for the incoming count. If that
  field reads 8, the fix is to raise it before returning a longer list rather than to
  truncate the journal.

## 2.0.0-dev57

Two captures of the journal crash came back with the same file in them, from a
session in May, and neither of us noticed for two rounds. Both reasons are fixed.

### The repo was shipping a stale desync log

`desync_log.txt` and `desync_log.prev.txt` are listed in `.gitignore` — and were
committed anyway, which `.gitignore` does not undo. So every clone put a capture from
somebody else's session into the pack folder, where it reads exactly like a real one:
right filename, right format, plausible contents. Its header says `Modded Online 1.0`,
hosts crossoverlunky rather than hdmod, talks to server 1.0.10, and ends with a clean
`run end`. Now untracked.

### The desync log could not have held this crash anyway

`DesyncLog.init` runs from `InputSync.beginSession` — the log is opened and rotated
only when a networked **run** starts. Opening the journal in the lobby camp happens
before any run, so `DesyncLog.line` drops every line (`logPath` is nil) and
`earlyEvent` buffers for a run header that never comes. The dev56 change routed the
journal measurement to `earlyEvent`, which for this crash meant writing it into a
buffer that dies with the process.

`mo_journal.txt` is the sink that survives: opened and closed per line so it is
flushed before the process dies, written whether or not a run is in progress, bounded
at 400 lines, and mirrored to `spelunky.log` via `print` as a second independent sink.
Journal *chapter* loads are rare, so a file handle per line costs nothing.

It also records that the probe armed at all, so an empty file no longer means both
"never armed" and "armed, journal never opened"; and the page-render probe writes
there too, so whether the engine got as far as drawing a page — the fact that
separates page SETUP from the first DRAW — leaves the dying process.

## 2.0.0-dev56

The journal crash is still not fixed. What is fixed is that **the workaround for it
did nothing**, and that the one measurement needed to fix it properly no longer costs
a file write every frame.

### The documented workaround was inert

HANDOFF.md tells you to create `mo_nojournalpages.on` to stop hdmod's journal killing
the game. That override lives inside the callback `installJournalProbe` registers —
and the registration was gated on `DesyncLog.tracing()` alone:

```lua
if not armed or rawget(_G, "ON") == nil or ON.POST_LOAD_JOURNAL_CHAPTER == nil then
    return false
end
```

So creating the flag you are told to create installed **nothing**: no callback, no
override, the same crash, and no way to tell that apart from "the workaround does not
work". It silently required a second, undocumented flag (`mo_trace.on`) that writes
every frame. It now arms on its own flag.

### The missing measurement has its own flag

HANDOFF.md has called the same question open for two sessions — *does the engine
offer 8 pages standalone too?* — and it decides which of two completely different
chases is the real one. Nobody has taken it because the probe that answers it needed
the per-frame tracer.

`mo_journalprobe.on` arms the logging half alone. It overrides nothing, and the
callback runs when a journal *chapter* loads rather than per frame, so it costs
nothing to leave on. The `engine pages in:` line now goes to the **desync log** as
well as the trace, so it survives without `mo_trace.on` at all.

No flag and no tracer still installs nothing: the probe registers a
`POST_LOAD_JOURNAL_CHAPTER` callback, and leaving that on for everyone would change
the exact code path the crash lives in.

## 2.0.0-dev55

hdmod's tutorial door puts the party in the tutorial. **Both players need dev55, and
the SERVER needs 1.0.11** — this is half a server fix and it does nothing without it.

### The server was throwing the answer away

dev54 already had the whole client-side mechanism: the camp door's destination rides
along in `run_start`, and each machine matches it against its own
`camplib.DOOR_TUTORIAL_UID` and sets `HD_WORLDSTATE_STATE = TUTORIAL`. Ten unit tests
covered it. It never worked once in game, and nothing said why.

`parse_start_dest` in `server/server.py`:

```python
if world == 1 and level == 1:
    return None  # the main door: the default start, nothing to carry
```

hdmod spawns its tutorial door with `spawn_door(x, y, l, 1, 1, THEME.DWELLING)`. Its
destination **is** 1-1 — so of every door in the game, the one door this feature
exists for was the one the server discarded. `run_start` carried no `start`, every
machine's adapter was handed `nil`, and it correctly did nothing. The adapter, the
dispatch and the tests were all right; the field was empty before any of them ran.

Dropping the collapse is safe because the client never sends a destination for the
main exit: `pollCampDoor` records `false` for `FLOOR_DOOR_MAIN_EXIT` and only reads
`get_target()` for `FLOOR_DOOR_STARTING_EXIT`. "The main door" arrives as an absent
field, not as `[1, 1, theme]`. A present 1-1 is a real door that leads to 1-1, which
is a different thing and is now kept.

### Recognising the door and acting on it are now two steps

`startDoor` has to run at `run_start`: it matches on the camp door, and the door is
gone the moment we warp. But the mod's own load and reset callbacks run between that
and generation, and hdmod's camp setup writes `HD_WORLDSTATE_STATE = NORMAL`. So
recognition happens where the evidence is, and the *consequence* is re-applied at
`PRE_LEVEL_GENERATION` while `levelOrdinal` is 0 — the last write before the world is
built, gated exactly like the fresh-run kit reset and for the same reason. It never
re-runs the door match: by then the camp is gone and the door's uid may have been
recycled by another entity. The hits are dropped in `clearRunState`, so a recognised
tutorial cannot leak into the next run.

### It is no longer possible for this to fail silently

The three things that made a whole session of work produce no evidence:

* **`runStartedFromDoor` logged only a hit.** A dispatch that found nothing was
  indistinguishable from one that never happened. Every outcome now reaches the
  desync log, naming the destination that arrived and why each adapter said no.
* **`pollCampDoor` never said what it hooked.** Now one line per camp listing each
  door and its target — the other half of the pair, so "the door was never hooked"
  and "the destination was lost on the way" can be told apart.
* **An out-of-date server looks exactly like this bug.** A machine that readied at a
  door and gets a `run_start` with no destination now says so, in a toast and in the
  log, and names the server. It is deliberately NOT worked around by substituting our
  own door: only the machine that pressed it knows it, so the peers would build a
  different world. A wrong-but-identical run beats a right-for-one-player one.

### Restarting inside the tutorial stays in the tutorial

An instant restart re-sends the door the run began at — the server keeps it on the
room so a restart returns to the same shortcut — but by then the camp is gone and
`DOOR_TUTORIAL_UID` names a dead entity, so the match failed and the restart landed
in an ordinary run. Reading the door's target is only possible while the camp is up;
comparing against it is not, so the two are separated and the target is remembered
per sandbox. It is a target, not a licence: a normal run started afterwards still
sends no destination and is still left alone.

### Two smaller things found on the way

* **The adapter required `camplib` to be detected.** Detection runs once, right after
  the mod's main chunk, so a global assigned any later made the adapter invisible for
  the rest of the session. `worldlib.HD_WORLDSTATE_STATUS` already names hdmod;
  `camplib` is what the adapter works on, not what identifies it, and is now looked up
  where it is used.
* **The main exit and a door leading to 1-1 shared the "1-1" label.** So
  `everyoneSameDest` called them agreement, and pressing one while readied at the
  other read as un-readying instead of moving your vote. The main exit is now `main`.

## 2.0.0-dev54

The pack goes back to a WORKING state, not an empty one. **Both players need dev54.**

### What the log said

The `saveshare=` line added in dev53 answered it on the first try:

```
saveshare=BORROWING the room host's save | 2/2 file(s) present, 0 parked, 2 marked absent
```

**Zero parked, two marked absent**: the peer's pack held NEITHER save file before
joining. dev53 therefore did exactly what it was told and deleted both on leaving --
which is why `savegame.sav` vanished. `save.dat` came back because Playlunky writes it
again on the next ON.SAVE, so the one file that looked "kept" was simply recreated.

Deleting was a faithful undo and a useless one. hdmod NEEDS its `savegame.sav`:
without it the game hands hdmod the player's real save and the HD campaign opens with
everything already unlocked.

### Why the files were missing at all

dev50 moved `savegame.sav` out of packSetup's `COPY_FILES` and into seeding, and
seeding only runs when packSetup APPLIES -- when the armed selection changes. A player
who armed the mod under an older build was never seeded, so the pack held nothing to
park, which is how a peer came to borrow with nothing of its own to give back.

That is the root cause of all three failed attempts at this: the restore was correct
each time, and there was nothing for it to restore.

### Two changes

* **Seeding runs at boot**, for every hosted pack, copy-if-missing. A pack can no
  longer be short of the files it needs, whatever it was armed under.
* **Restoring an absent-marked file re-seeds it from the mod** instead of leaving a
  hole, and the mod is then reloaded from that file rather than from nothing. A
  parked copy still wins: a player who HAD a save gets their save, not a fresh one.

### One thing to expect on the first launch

Seeding fixes the FILE. The engine reads `savegame.sav` at launch, so a pack that was
missing it gets the right file on this launch and actually uses it on the next. The
live field sync covers what matters in the meantime.

330 tests, 61 in `tests/test_save_share.py`.


## 2.0.0-dev53

The peer's save really does come back now. **Both players need dev53.**

### What was actually wrong

`adopt()` parked a copy of the peer's file **only if that file already existed**:

```lua
if fileExists(mine) and not fileExists(kept) then ... park it ... end
```

A parked copy cannot exist for a file that was never there, so for a peer with no
`save.dat` of their own nothing was recorded, nothing was restored, and the host's
save simply stayed -- permanently. Putting such a file back means DELETING it, and
that case was never handled.

That is not a rare corner. **The packaged zip deliberately ships neither save file**,
so a freshly installed loader has neither until packSetup happens to seed them: a peer
installing a new build and joining a room is exactly this case.

Worse, it was **silent**. With nothing parked the restore path had nothing to do and
logged nothing, so the peer left holding somebody else's progression with no trace of
why -- which is why two rounds of this were spent on the wrong mechanisms.

Verified by reproducing it: with the dev52 code, a peer that had no save file keeps
`HOST-dat` after leaving.

### The fix

A file that did not exist before the borrow gets a `.mo_absent` marker, and restoring
it means removing it. The marker is a file, so it survives closing the game, and it is
retired with the parked copies -- never before.

### ...and it can be seen now

The desync log header carries a `saveshare=` line every session: whose save this is,
how many of the two files are present, how many are parked, how many are marked
absent. The previous two fixes were both correct and both invisible; this one can be
checked from a log rather than reasoned about.

325 tests, 56 in `tests/test_save_share.py` -- including a peer that never had a save,
a mix of one parked and one absent, and the marker surviving a restart.


## 2.0.0-dev52

Giving the peer's save back now survives anything, including simply closing the game.
**Both players need dev52.**

### Why restoring the file was not restoring anything

Two writers put the borrowed state back after we had undone it:

* **Playlunky reads a pack's `save.dat` and hands it to ON.LOAD before any of our Lua
  runs.** So a restore done when saveShare loads fixed the FILE while the mod in
  memory still held the host's state -- and the mod's next ON.SAVE wrote that straight
  back over the file we had just fixed. The parked copy was already deleted by then.
* **The engine writes `savegame.sav` from its own memory whenever it saves**,
  including on the way out. Closing the game while borrowing therefore left the host's
  field values in the player's savegame.sav, and the next launch loaded them back
  into engine memory before we could restore the file.

Both of those undo a correct restore, quietly, and neither leaves a trace.

### The restore is now two-phase and idempotent

At load the parked copies go back and are **verified by reading them back**, but they
are NOT retired. `main.lua` then calls `SaveShare.finishStartupRestore()` after
hosting -- the first moment the mod exists to be re-run -- which re-runs its loader
from the restored file and only then deletes the parked copies. A crash between the
two phases simply means the next launch does it again.

A file that cannot be written back keeps its parked copy and says so, rather than
losing the player's progression to a failed write.

### The field values are parked on disk as well

`mo_own_fields.txt` holds the player's own `savegame` scalars from the moment the
borrow starts. After a restart it is the only record of what they were, so it is what
puts them back into engine memory before the engine can write them out again. It is
retired with the parked files, never before.

### One list

`SaveShare.artifacts()` names every per-machine file this can leave behind. packSetup's
teardown and `--package` both read it, so neither can drift from the other -- which is
the failure the packaging test already exists to catch.

320 tests, 51 in `tests/test_save_share.py`.


## 2.0.0-dev51

The shared save applies immediately. No restart. **Both players need dev51.**

dev50 shipped the file transfer and said a peer would get parity at their next
launch. That is not a solution -- least of all for somebody who just matchmaked into
a lobby -- so the swap now has three parts, and the files are only one of them.

### 1. The live `savegame` fields

The engine parses `savegame.sav` at launch and then works from memory, so writing the
file changes nothing in the session in progress. The host now also publishes the
scalar fields straight out of its in-memory `savegame`, and a peer writes them where
a running mod actually reads them: `shortcuts` (Mama Tunnel), `characters` and
`players` (the HD mod's unlock rolls), `tutorial_state`, `deepest_area`, and the
completion flags. Booleans are written as booleans -- assigning a number to one is a
native type error, not a Lua one.

Not live: the journal arrays (`places`, `people`, `items`, `bestiary`). They are
per-entry bitfields that change what the journal DISPLAYS and nothing that generates,
so they ride the file and land at the next launch.

### 2. The mod's own loader, re-run

Playlunky hands a pack's `save.dat` to ON.LOAD once, at script load. That is the
other half of why a file arriving mid-session used to mean nothing.

Hosting removes the problem entirely. The mod's ON.LOAD handler is an ordinary Lua
function in OUR state, so `ModHost.reloadSaveData` simply calls it again with the new
contents. The context it hands over only has to answer `:load()`, and the HD mod's
handler (`lib/save.lua`) does exactly that -- decode the JSON, then re-run its own
migration, load and post-load callbacks. That is a full reload of its save state in
place, which is as close to a soft reset as the mod itself has.

Each handler is pcall'd: one mod's loader throwing must not strand the rest, and this
runs on a peer that has just joined somebody else's room.

### 3. The files, as before

They make the borrow persistent and let it be handed back exactly.

### Leaving undoes all three

Own fields back, own `save.dat` handed to the mod's loader again, own files restored.
A test pins the last one specifically, because a mod left holding the host's save
state after leaving is the same bug as never restoring the file.

### Also

`eventSync`'s dev47 load-window hold now stands down while saveShare is borrowing.
Both were managing `shortcuts` and `characters`; saveShare holds them for the whole
room rather than just across a load, and two mechanisms taking turns to own one field
is how they end up fighting.

313 tests, 42 of them in `tests/test_save_share.py`.


## 2.0.0-dev50

Shared save data for the hosted mod. **Both players need dev50.**

### The rule

While you are in a room, everyone plays on the ROOM HOST's save. The host publishes
`save.dat` and `savegame.sav`, every peer borrows them, and a peer's own copies come
back the moment it leaves. The host's own progress is never touched, so it
accumulates normally.

`src/saveShare.lua` is new. The files travel base64-encoded over the reliable event
channel in 800-character chunks, four per frame -- hdmod's two files are about 17 KB,
roughly 24 chunks, and posting them in one frame would hand the channel a burst it
would then have to resend as a burst. A peer asks once on joining; the host answers.

### What is and is not written

Only files inside **Modded Online's own pack**. The mod's folder is never written
except by SYNC SAVE DATA, which is a button. That boundary is deliberate: a loader
that quietly edits other packs is what stopped those packs booting on their own.

Before a peer's files are replaced they are copied aside, and the swap is **abandoned
if that copy cannot be written** -- it fails closed, because the failure it guards
against is another player's progression sitting permanently in this player's save.
The parked copy is also restored at load, so a session that crashed while borrowing
does not leave the host's save behind.

### SYNC SAVE DATA

In the Modded Online menu. Everything played under Modded Online writes to OUR pack,
not the mod's, so the mod on its own never sees it; this is how a player claims it.
The mod's own copy is kept once, as `save.dat.before_mo`, so it is undoable by hand.
It refuses while the host's save is borrowed -- that progress is not this player's to
keep -- and the button's label reports what happened.

### Seeding, and why the files left COPY_FILES

`savegame.sav` used to be in packSetup's `COPY_FILES`, which is copied on **every**
apply. That would throw away everything played under Modded Online each time the same
mod was re-armed. Both files are now seeded once, only when we do not already have a
copy. They are still removed on teardown, so switching mods still starts the new one
clean.

### When it takes effect -- read this

These files are read by the engine and by Playlunky **at launch**. Writing them
mid-session fixes the NEXT launch, not the one in progress; the engine also rewrites
`savegame.sav` from memory when it next saves. So a peer who joins mid-session gets
parity from their next restart.

What already keeps the CURRENT session honest is the separate in-memory sync added in
dev47, which pushes the host's `savegame.shortcuts` and `savegame.characters` for the
moment a mod reads them -- the two fields that actually steer generation. The two
mechanisms are complementary: one makes this run deterministic, the other makes the
progression itself shared and persistent.

### Tests

`tests/test_save_share.py`, 29 of them, against an in-memory filesystem -- nothing
touches disk. Base64 round-trips every byte value and every length modulo 3; a 14 KB
file survives chunking; no chunk can fragment a datagram; the peer's save is set
aside first, comes back byte-for-byte, and is **left alone entirely** when it cannot
be backed up; a crashed session restores at load; only the room host is authoritative;
a half-delivered generation changes nothing; seeding never overwrites; and the button
refuses while borrowing.

Two of those tests were written wrong first and said so: `publish()` only queues and
`poll()` sends, and Lua tables cannot cross between lupa runtimes.


## 2.0.0-dev49

Fixes the deadlock dev48 shipped. **Both players need dev49.**

### The barrier ran exactly once

`holdTransitionExit` sets `screen_next` back to `SCREEN.TRANSITION` to hold the
machine -- and its own early return at the top,
`if state.screen_next == SCREEN.TRANSITION then return end`, then matched on the
very next frame. So the barrier evaluated ONCE per transition: readiness was never
re-checked, the once-a-second resend never fired, and the 20-second give-up timer
never ran.

All three symptoms are in the two dev48 logs, and all three are that one guard:

* both machines announce the hold on the **identical** frame (`2:75` and `2:75`,
  `4:71` and `4:71`) and neither ever releases;
* the single release reads **99130 ms**, far past a 20-second give-up that should
  have fired first -- it happened only because the player walked into the door
  again, which set `screen_next` back to LEVEL and re-entered the logic;
* the held peer reports `next cseq out 3` -- three outbound events for a whole
  session, i.e. the resend never ran.

That is the "50% of the time", and it is every transition, Mama Tunnel or not:
whether it worked depended on whether you happened to re-trigger the door after the
other player's signal had landed.

### Releasing now puts the screen change back

Dropping the override was never enough. We had overwritten the engine's own
`screen_next` and `loading`, so releasing left the transition it had already
committed to simply gone, and the player had to walk into the door a second time to
start a new one. Both values are captured once when the hold begins and restored on
release and on give-up.

Giving up also latches, so the barrier cannot immediately re-hold the transition it
just abandoned.

### The tests that shipped the bug

They called a `leaving()` helper repeatedly, and that helper re-set `screen_next` to
LEVEL every time -- which papered over the early return, because real frames never
do that. They now drive plain frames, and the new
`test_the_barrier_keeps_evaluating_while_it_holds` fails against the dev48 code.
Verified by patching the guard back out in memory: still held after readiness
arrives, one `tready` for the session, still held after 100 seconds -- all three
observed symptoms, reproduced.


## 2.0.0-dev48

Nobody leaves a transition alone. **Both players need dev48.**

### What the two logs showed

Both machines entered the transition at seq:offset **7:873** -- perfect lockstep --
and then the peer left at **8:259** while the host was still standing there, stalling
at 8:265 on inputs that were never coming.

Entering a transition is lockstepped. **Leaving one was not**: each machine walks out
when its own player finishes with Mama Tunnel, and a dialogue takes as long as the
person reading it. dev47 synchronised her STATE so both machines get the same
encounter. That was necessary and not sufficient -- the same encounter still takes
two different amounts of time to dismiss, and the dev47 note claiming no waiting
screen was needed was simply wrong.

The damage was not the gap. In order: the peer generated 2-1 alone on its own
evolved seed; the stall detector resync-warped the party to 2-1 on the host's seed;
and the peer generated 2-1 **a second time**. The HD mod builds its levels in Lua and
advances its own state while doing it, so the peer's second 2-1 was a different world
-- `FLOOR DESYNC seq=17`, seed matching (544689640 on both) and entities not
(586027692 vs 1409357526): Jungle frogs and a tikiman on one machine, jiangshi, a
vampire and an eggplant altar on the other.

### The barrier

A machine that reaches the exit announces `tready` for that transition and is then
held until every slot still in the run has done the same, with the existing WAITING
FOR PLAYERS plaque shown while it waits.

The hold is the same one `suppressMenuScreens` uses for the settings screen: refuse
the screen change on the frame the engine commits to it, from inputSync's PRE_UPDATE
because that is the only callback that fires during a fade. That keeps the lockstep
gate engaged and keeps the held machine recording and sending input, so holding
cannot cause the stall it exists to prevent -- to everyone else the player is simply
standing on the transition, which is what they are.

It gives up after 20 seconds and says so in the log. A player who crashed or alt-F4'd
will never signal, and the resync is a worse outcome than the hold but a much better
one than a party frozen with no way out.

### Two initialisation bugs found by writing the tests

Both were "0 means unset" mistakes on values that can legitimately BE 0, since
`get_ms()` is milliseconds since launch:

* `heldMs == 0` meant "not holding", so a hold beginning in the first millisecond
  after launch would never start its give-up timer. Now an explicit flag.
* `sentMs = 0` meant "announced at time zero", which skipped the FIRST announcement
  whenever the clock was within a second of the reset -- the barrier would then hold
  until the resend a second later. Now `nil`.

### And one that did not compile at all

The first draft declared eleven new locals in eventSync's main chunk. Lua's hard
limit is 200 per chunk and the file was within a handful of it, so it failed outright
-- caught by `tests/test_lua_compiles.py`, which exists because `luaparser` is more
permissive than real Lua. All of the barrier's state is on one table now.


## 2.0.0-dev47

Mama Tunnel works in co-op. **Both players need dev47** -- this changes what a
peer's machine reads while a floor is built.

### What was actually wrong

The dev46 capture desynced at the **1-4 -> 2-1 transition**, not at 1-2: the
sequence jumps 7 -> 17 there, with 34 lockstep stalls, a resync warp, and a
position desync on the floor after. dev44, with QUEST_FLAG.SEEDED still set, ran
1-1 to 3-4 with zero of any of those.

The cause is not the interaction, it is the STARTING STATE of the transition
screen. Mama Tunnel's encounter is decided from `savegame.shortcuts` -- the local
player's own shortcut progress. One player got the cutscene, the other walked
straight through, and two machines on different screens holding different entities
cannot be held together by lockstep. Removing QUEST_FLAG.SEEDED is what re-enabled
the shortcut flow at all; a seeded run has neither that nor the unlock branch.

### The fix

The room host publishes `savegame.shortcuts` and `savegame.characters`, and every
peer adopts them for the moment a mod reads them. Same shape as the pet-style sync
that already existed, and it leaves the lockstep core untouched.

`characters` is in there because it is the other half of the same problem: the HD
mod picks a per-floor character unlock from it and draws from the level-generation
PRNG to do it, so two players with different unlocks consume a different number of
draws. That is the 1-2 / 2-1 desync predicted when the flag came out.

With the transition identical on both machines, the interaction is just button
presses -- which are lockstepped already -- so no waiting screen is needed. Both
players see her, the party's decision plays out the same way on both machines, and
progress lands in each player's own save afterwards.

### The dangerous part is the restore, and it is what the tests are about

`set_setting` (the pet style) is documented as temporary. `savegame` is EXACTLY
what the game serialises into `savegame.sav`, so an override left standing is one
that writes the HOST's progress into a PEER's file.

It is therefore held only across a load and released the moment the screen settles
-- the same technique the HD mod uses on this very field, where
`prevent_shortcut_encounter` sets `savegame.shortcuts` and restores it on the next
`ON.POST_UPDATE`. The release runs every frame rather than on a hook, there is a
five-second watchdog behind it for a load that never completes, and the run-end
path releases too. No write can happen while the override is up, and if the process
dies mid-override the file on disk was never touched: we only ever wrote memory.

`tests/test_save_sync.py` covers all of it -- restore on settle, the watchdog, the
host never overriding itself, only the room host being authoritative, every field
restored rather than just the first, and a second hold being unable to record the
host's value as the player's own.

### One placement worth naming

The hold sits ABOVE `onPreLoadScreen`'s `screen_next ~= SCREEN.LEVEL` check. A Mama
Tunnel encounter is a `SCREEN.TRANSITION`, so a hold placed below that line would
have been skipped for precisely the screen it exists for. A test pins the ordering.


## 2.0.0-dev46

`QUEST_FLAG.SEEDED` is no longer set. Requested explicitly, with the cost stated
and accepted. **Both players must be on dev46** -- one machine setting the flag and
the other not is a generation mismatch by itself.

### What changes

The seed stops appearing in the top-right HUD; the run presents as an ordinary
adventure run again. Networked runs will also start RECORDING progress to your save
once more, which is the other half of what the flag suppressed.

`markRunSeeded`, `clearRunSeeded`, `QUEST_SEEDED_BIT` and the three call sites are
gone, along with `tests/test_seeded_run.py`.

### The risk this reopens, stated plainly

The flag was not cosmetic. Unseeded, the HD mod picks a per-floor **character
unlock** from the LOCAL player's own unlocked roster, and draws from the
level-generation PRNG to make the choice. Two players with different unlocks
therefore consume a different number of draws, and everything generated afterwards
lands somewhere else: same seed, same mods, same settings, completely different
level. It is gated on `world == unlocked + 1` plus a per-world theme, so it breaks
at the FIRST eligible floor of each world -- **1-2** in Dwelling and **2-1** in
Jungle. Two separate captures desynced on exactly those floors before the flag was
added.

If that returns, it will look like an unexplained generation desync at 1-2 or 2-1.

### The instrument is deliberately kept

`seeded=` stays in the `gen[pre]`/`gen[post]` lines of the desync log. It no longer
echoes something we did -- it now reports what the engine and other mods left the
flag as, which makes it worth more than before, not less. A desync at 1-2 or 2-1
with `seeded=0` on both machines is this, confirmed.


## 2.0.0-dev45

The pinned test seed is gone. Nothing about how a normal run is seeded changes:
the server still rolls an adventure seed and hands it to every machine, which is
the whole basis of lockstep.

### What went

`config.testSeed`, the **TEST SEED** field in the menu, `Network.parseSeed`,
`Network.pinnedSeed`, and the server's `parse_pinned_seed` / `Room.pinned_seed`.

It existed to make a floor that crashed reproducible on demand -- pin a seed, and
instant restart replays the same run instead of rolling a new one. It never
reliably did that; `netCore` still carried a note about "a pinned seed that a
restart re-rolled" as a known symptom, and the pin had to be re-sent on every
restart to work around the room forgetting it.

The server now IGNORES a `seed` field on `start` and `restart`. That is worth a
test rather than an assumption: the public server sees clients of several
versions, and one from before this release still sends the field. `test_server.py`
checks it cannot steer a run.

`seed` remains a parameter of `start_run` -- it carries the host's seed on a
MID-RUN JOIN, which is unrelated and load-bearing.

### Also removed

`config.autoShim`, a default with no readers since injection was replaced by
hosting in dev42.

### QUEST_FLAG.SEEDED stayed in this release

...and was removed in dev46 at the user's request, after the trade-off below
was put to them. See that entry.

## 2.0.0-dev44

The profiler paid for itself on its first session: it named the two most expensive
things Modded Online does, and one of them was a module already suspected of being
dead. Server unchanged. Determinism unchanged except where stated.

### What the capture said

An eleven-minute hdmod run, 60fps, with 9-19 frames per ten seconds over 20ms --
small, frequent hitches rather than big stalls, which is what "stuttery" describes.
Modded Online's own callbacks came to about 5% of wall time in total. Two entries
stood out, and both were spikes rather than averages:

```
PROFILE   0.6% of window,     600 calls, worst   34ms, spikes   1  ours eventSync.lua:4059
PROFILE SPIKE worst   16ms,   1 over 8ms,    4149 calls  ours optionSync.lua:392
```

### optionSync is gone (397 lines)

It published the host's mod settings so everyone in a room played on the same
values. It could not have worked since dev42: the half that *applied* them ran
inside each pack's own Lua state and arrived there in the injected block. What was
left wrote a file nothing reads, from a callback on every GUI frame, spiking 14-16ms.

**A real gap comes with it, and it is not new to this release.** Mod options feed
level generation, and they are now neither synchronised nor gated -- `netCore`
deliberately left them out of the join key *because* optionSync was syncing them.
Two players whose hosted-mod settings differ will generate different worlds from the
same seed. Set them the same on both machines. The comment in `loadOrderSignature`
now says this instead of the opposite, the README says it where players will see it,
and closing it properly means gating on a filtered subset of options -- a design
decision rather than a tidy-up, because the mod-picker checkboxes are options too
and legitimately differ between two players with different mods installed.

### The world mailbox is gone (80 lines)

Four bytes smuggled through `state.arena.player_lives` to carry a content mod's own
world counter between machines, because "Playlunky gives two packs no channel between
them". Hosting removed that barrier -- the mod runs in our state, and its world
counter is a value in its own module table. The remaining half could not fire: the
producer needed a `MAILBOX_PUB` tag that only the injected block ever wrote, so
`meta.cw` was never set and the write path never ran.

### The leak sweep: every 30 simulated frames -> every 150

The largest spikes in our own code -- not the largest average, which is the input
gate at ~2.3% of wall time, but a 0.6% average hiding a 34ms frame. It walks every
`MONSTER|ITEM|ACTIVEFLOOR|DECORATION|FX|EXPLOSION|ROPE` entity on the floor with a
`get_entity` and a `pcall` each, allocating a uid list and two tables every time,
twice a second -- and it destroyed nothing at all across the whole capture.

**This costs no destruction latency.** An entity is destroyed at the first sweep
where `now - since >= SWEEP_GRACE` (300 frames), and both values are multiples of the
interval: first seen at sweep 150, destroyed at sweep 450, exactly 300 frames later,
which is what an interval of 30 gave too. Only the delay before an entity's *first*
sighting grows, by at most 2.5s, against a grace period deliberately set to 5s.
`tests/test_leak_sweep.py` pins the arithmetic, because an interval that does not
divide the grace would cost latency silently.

It is lockstep-critical: every machine must use the same interval or they destroy
different sets on different frames. Both players must be on dev44.

### ...and it can no longer re-sweep a stalled frame

`POST_UPDATE` fires per rendered frame. While the lockstep gate holds the simulation
still, `state.time_level` stops advancing -- and if it stopped on a multiple of the
interval, the scan ran again on every rendered frame of the stall. Harmless, but it
is most of the work in the worst frames measured, and a stall is when the game can
least afford it.


## 2.0.0-dev43

The profiler can now see a stutter, and is on without anyone arming it. Server
unchanged. No change to gameplay, networking or determinism.

### On by default

It was behind `mo_profile.on`, and three sessions running came back with
`profile=off` in the header. The flag file lives in the pack folder, so installing
a new build replaces the folder and takes the flag with it. A diagnostic that is
only armed when someone remembers to arm it is not armed. `mo_profile.off` turns
it off.

Measured cost with it on: **0.0039 ms per frame** across twelve per-frame
callbacks -- the same as the 0.003 ms measured with it off, because our own
callbacks add no clock reads at all. The registry already stamps `lastRanMs` for
the revival sweep, so the start time is a value we were recording anyway; only a
hosted mod's callbacks add a `get_ms` each.

If `get_ms` is missing the profiler stays quiet rather than reporting all zeros,
which would read as "nothing costs anything" when it means "nothing was measured".

### An average cannot see a stutter

The old report ranked callbacks by share of wall time. A callback costing 25ms once
a second is 2.5% of the window: it ranks near the bottom of the list while being
exactly what the player feels. Every report now carries the worst single call and a
count of calls over 8ms, and anything that spikes without being expensive on
average gets its own line even when it misses the ranking:

```
PROFILE frames=711 in 10.0s  worst=39ms  over-20ms=0  over-33ms=2
PROFILE   7.1% of window,     711 calls, worst    1ms, spikes   0  ours inputSync.lua:2019
PROFILE SPIKE worst   25ms,   2 over 8ms,     711 calls  mod  feats.lua:214
```

### Frame timing, independent of blame

The frames line is measured directly, once per frame, and is not about callbacks at
all. It answers the prior question -- are the frames hitching, and by how much --
and if our callbacks account for none of it, that is itself the answer: the cost is
in the engine or in the hosted mod's own per-entity updates, where a callback
profiler cannot see it. Deltas over 250ms are ignored, since those are levels
generating or the window being alt-tabbed away from, and counting them would put a
4,000ms "worst frame" at the top of every report and bury the 30ms one.

Unlike the revival sweeper, this is registered on GAMEFRAME only: it must run
exactly once per frame or the deltas are meaningless.


## 2.0.0-dev42

**The shim is gone.** Server unchanged.

### 9,636 lines removed

`src/shimInjector.lua` was 41% of the entire codebase: the determinism payload plus
all 27 versions kept verbatim so an old block could be stripped by exact text.
Nothing writes those blocks any more -- hosting replaced injection -- and it had two
live references left, one of which barely worked. Only nine of the twenty-seven
were reachable from the module, which is how hdmod's v21 block sailed through and
ran our determinism a second time inside ours.

`stripPayloads` is now `ourBlockIn`: five lines that find the marker. A mod still
carrying one is refused with an explanation, which is what already happened
whenever stripping failed.

### What else went

* the shim's restart prompt in the menu
* `spike1`'s payload extraction and un-shimming; it refuses a shimmed pack instead
* `spike2`'s `--link`, `--unlink`, `--apply`, `--revert`, `--setup`, and the five
  helpers left orphaned behind them. The mod picker does all of it from inside the
  game, and two ways of arranging the same files is how they came to disagree.
* six test files, 108 tests, whose subject was the shim payload itself

**247 passing**, down from 355. Every removed test was of removed code; the ones
that remain all still pass, and `tools/spike1.py` still hosts 2.5's 633 modules.

### Also

The desync log header now says whether the profiler is on. A log with no PROFILE
lines otherwise means either the flag is missing or the session was shorter than
one ten-second report, and those need different advice.

---

## 2.0.0-dev41

A profiler, because the crash breadcrumb cannot answer "it feels stuttery".
Server unchanged.

### Why the trace came back empty

The log said `frametrace=ON` and contained no trace lines at all. `mo_trace.on` is
a **crash breadcrumb**: it records what was running when the process died, and
reports only frames over a spike threshold. A session of many small hitches
produces exactly what came back -- nothing.

Worse, it writes a line to a file for every marked callback on every frame, so
leaving it on is itself a cause of stutter. It should be deleted when not chasing
a crash.

### mo_profile.on

Every callback wrapped by the registry is timed -- ours and the hosted mod's alike,
since both go through a wrapper already -- and a summary goes to the desync log
every ten seconds. `mod` and `ours` are labelled separately, which is the first
question worth answering: whether the cost is the loader or the mod it is hosting.

*(Superseded in dev43: on by default, and it reports spikes as well as averages.)*

## 2.0.0-dev40

Two pieces of redundant per-frame work removed. Server unchanged.

### Measured first

Over 20,000 frames -- about five and a half minutes of play:

```
our callbacks, unwrapped     3.8 ms total
our callbacks, wrapped      62.5 ms total     ~0.003 ms per frame
sweeper scan, 3x per frame  30.3 ms total
```

So the callback wrapper and the revival scan are **not** a stutter, and neither is
worth removing on performance grounds. Worth knowing before changing anything.

### What was genuinely redundant

**The network tick ran twice a frame.** dev7 added a PRE_UPDATE pump because a
hosted mod's teardown can take the GUIFRAME one away and then nothing drains the
receive queue. That is worth guarding; doing the work twice on every frame of a
healthy session is not. It now runs only when a GUI frame has not been seen for
100ms, so the safety net is intact and the duplication is gone.

**The revival scan ran three times a frame.** It is registered on three callback
kinds so that losing any one still leaves a survivor to revive the rest -- that
part matters. Scanning on each of them did not: the tightest budget is 300ms, so a
scan every 250ms detects everything just as fast.

### If it is still stuttery

The numbers above say it is unlikely to be us. The likelier causes are the
conversion caches cleared in dev39, which make the first launch or two rebuild a
great deal, and the hosted mod itself running in the same Lua state.
`create mo_trace.on` for the per-frame trace if it persists.

**353 passing.**

---

## 2.0.0-dev39

**An image_map patches VANILLA textures, globally.** Server unchanged.

### Where the textures were actually coming from

"Even with no script mods enabled, we saw some hdmod textures" ruled out every
pack, ours included. They were in Playlunky's global generated tree:

```
.db/Data/Textures/   deco_eggplant, deco_extra, deco_ice, floor_babylon,
                     floor_eggplant, floor_sunken, floormisc, floorstyled_pagoda,
                     floorstyled_vlad, floorstyled_wood, fx_rubble,
                     journal_stickers        -- all stamped Aug 27 18:05
```

Twelve files: exactly hdmod's twelve `image_map` targets. A map does not only
affect the pack declaring it -- Playlunky applies it to the **vanilla** texture and
writes the result to a tree shared by every session. Our pack carried hdmod's map,
so hdmod's patches were burned into the vanilla atlases, and taking the map away
gave Playlunky no reason to undo them.

**Nothing inside our own pack could have fixed this**, which is why cleaning it
over and over did not, across five releases.

### Recorded going in, removed coming out

Installing a map now records the atlases it will make Playlunky rewrite; the
teardown deletes exactly those generated files and the global index, and Playlunky
rebuilds them from `.db/Original/` -- the pristine copies it keeps for the purpose.
Only names we recorded are touched; a test asserts an unrelated global texture
survives.

### Also fixed on this machine

The twelve patched atlases have been removed and the index cleared, with copies
kept aside. The next launch regenerates them from the originals.

**353 passing.**

---

## 2.0.0-dev38

Two bugs of mine, both visible in one console screenshot. Server unchanged.

### Every boot tore down its own working setup

```
clearing what an earlier version left in this pack:
  Data/ removed          <- the setup that was working
  res/ removed
  conversion cache cleared
the setup is incomplete (...)   <- because it had just been deleted
  fyi.spelunky-25-2: Data linked  <- rebuilt from scratch
```

`migrate` was made to delegate straight to the teardown in dev33, and stopped
telling an older version's leftovers apart from the setup in use. Playlunky mounts
before any of that runs, so its view was permanently **one boot stale** -- after
switching to 2.5 the game was still showing hdmod's textures, because the ones it
had mounted were what the previous boot rebuilt. It also cleared the conversion
cache every launch, so nothing was ever converted twice in a row.

The `.mo_source` mark tells them apart: assets belonging to the armed mod are the
current setup, anything else is residue. A working setup now survives a boot
untouched.

### "TEXTURES NOT FOUND" for textures that were present

```
TEXTURES NOT FOUND under this pack -- its assets are not linked in:
res/MISC/notexture.png, res/TRAPS/turret.png, res/ATLASES/textures10.png ...
```

All present. 417 files in `res/`, 417 in ours, subdirectories and all. They were
**skipped on purpose** by dev36's rule and filed as missing, which is a different
thing and points at a different cause. Wrong diagnostics have cost more launches
here than wrong code, so the two are counted separately now:

```
  214 texture definitions skipped on purpose (see the line above); the files
  themselves are present
```

**351 passing.**

---

## 2.0.0-dev37

**Found it: Playlunky never converted our copies.** Server unchanged.

### The numbers

```
                raw res    converted res
our pack          205            0
fyi.hdmod         205          176   (including cameo_yang.DDS)
```

Playlunky does not serve a pack's PNGs to the game -- it serves the DDS it builds
from them. hdmod has those; our copies were never built. So hosted,
`define_texture("res/cameo_yang.png")` had nothing to load and killed the process,
while hdmod on its own worked perfectly. That is exactly the pair of facts reported,
and it is not the links, the paths, the setup or the mod.

### res is borrowed; Data is not

dev28 stopped borrowing the mod's converted output because doing so applied its
`image_map` twice -- hdmod's wall decoration came out wrong. That reasoning holds
for `Data/`, which is what a map writes INTO. It does not hold for `res/`, which is
what a map reads FROM: those are the mod's own images, converted plainly, with
nothing baked in.

So `res/` is borrowed and `Data/` is left for Playlunky to build. Both halves of
dev28's finding survive.

Hosting is refused if the borrow did not happen, rather than crashing on the first
texture; and a mod that has never been launched on its own has no converted tree to
borrow, which the setup now says in as many words.

**347 passing**, including one asserting `res` is taken and `Data` is not.

---

## 2.0.0-dev36

Server unchanged.

### What the boot log settled

```
  fyi.hdmod: define_texture res/locked_feat.png
  fyi.hdmod: define_texture res/cameo_yang.png     <- last line
```

The assets are fine. `res/` holds all 205 of hdmod's files, `cameo_yang.png` among
them, hard-linked (`link count 2`) -- and the call before it **succeeded**. So this
is not a missing file, not a broken link and not a stale folder. Particular
`define_texture` calls kill this engine build, and the ones that die are the cameo
textures, which are built by mutating a vanilla definition rather than a fresh one.

### One crash is enough

dev24 remembered the exact call that died and skipped it next boot. hdmod defines
around twenty cameo textures the same way, so that converges at one launch per
texture -- useless.

The first crash is now taken as evidence about the engine, not about the file:
once any `define_texture` has died on this machine, none are attempted again.

```
mod host: not defining fyi.hdmod's textures. A define_texture call has crashed
this machine before, so none are attempted -- the mod runs with vanilla sprites
and everything else intact. Delete mo_fatal_calls.txt in this pack to try again.
```

World generation, callbacks, levels, sounds and multiplayer are untouched. One
crash, then a mod that runs.

**344 passing.**

---

## 2.0.0-dev35

**Removes `fyi.modded-online-assets`, a pack dev32 created and dev33 abandoned.**
Server unchanged.

### The wrong textures were coming from a pack of ours

dev32 moved a hosted mod's assets into their own pack. That could not work --
Overlunky resolves a relative asset path against the pack root of the script that
ASKS, and the asking script is ours -- so dev33 reverted it.

The revert stopped *creating* that pack and left the one already on disk. Still a
folder, still a `load_order.txt` line, still a converted tree, still full of hdmod's
files -- and Playlunky went on mounting it in every session afterwards, including
ones where nothing was hosted. Disabling it by hand is what finally fixed the
textures, which is the correct diagnosis: it was ours, and it should never have
outlived the release that made it.

### Removed on sight

The folder, its converted tree and its load_order line, at boot and in
`--clean`. Two tests cover it, one for the folder and one for the line: a pack
removed but still listed is only half a fix.

### A rule this should have followed

A revert has to undo what the change DID, not just stop it doing it again. dev33
described itself as a revert while leaving its predecessor's artefact in place on
both machines, and cost two more sessions of wrong textures for it.

**343 passing.**

---

## 2.0.0-dev34

**The mix of two mods' textures, explained and refused.** Server unchanged.

### What was happening

`rmdir` fails **silently** on a directory Playlunky has mounted -- and it mounts
every one of these at startup. So pressing *Undo Modded Online's setup* removed
nothing, reported nothing, and ticking the next mod then mirrored its files **on
top** of the previous mod's. One folder, two mods' textures. That is the mix.

This constraint has been in the code's own comments since dev20 and the teardown
never checked for it: `clearAssets` called `rmdir` and moved on without asking
whether anything had actually gone.

### Refused, not blended

Every removal is verified now. If the previous mod's files are still held open, the
swap is **abandoned whole**:

```
NOTHING CHANGED YET. Close Spelunky and start it again -- the swap finishes on
the next launch, before anything is mounted.
```

Nothing is half-done: no new files are mirrored, the armed selection is left
pointing at the mod that IS set up, and the load order is untouched. The next boot
retries the whole thing from a clean state. Blending is worse than doing nothing,
because doing nothing says so.

### Note on the in-game button

It can write files and edit the load order from inside the game. It cannot delete
asset folders the running game has mounted, and no version of it ever could. When
that is what is needed it now says so rather than appearing to succeed.

With the game closed, `py tools/spike2.py --clean` has no such limit.

**341 passing.**

---

## 2.0.0-dev33

**dev32's separate assets pack was wrong. Reverted; the discipline is kept.**
Server unchanged.

### Why it crashed

Overlunky resolves a relative asset path against the pack root of **the script that
asks**: `list_dir` is documented "relative to the script root", `create_sound`
"relative to this script". Hosting means the script asking is ours, so hdmod's
opening `define_texture("res/locked_feat.png")` is looked for in OUR folder.

That constraint is the entire reason the assets were there. I moved them for
tidiness without re-checking it, and the first texture died.

### What is kept

The separate pack was the wrong answer to a real problem -- state outliving the mod
it belonged to. The answer is the teardown, not the location.

`clearAssets` removes **all** of it: linked folders, copied files, the sprite map,
the source mark, Playlunky's converted output for this pack, and its `mod.db`. It
runs before every build. Nothing is kept because it looks current -- deciding what
to keep is how one mod ended up serving another mod's files, four separate times.

Also kept from dev32: leftovers from older versions cleared automatically at boot,
the deletion boundary, hard links rather than junctions, never borrowing a mod's
converted output, and determinism only while a room is live.

### Honest note

This reverts a design change I recommended and you approved on that recommendation.
The reasoning was right about the problem and wrong about the constraint -- which
was written in `packSetup.lua`'s own first line, by me, and which I did not re-read
before proposing to move the assets.

**339 passing.**

---

## 2.0.0-dev32

**A hosted mod's assets live in a disposable companion pack.** Server unchanged.

### Why the links are needed at all

Hosting means running the mod's Lua in OUR state. If the mod stays enabled,
Playlunky runs its `main.lua` a second time in its own VM -- two live copies, every
callback and texture doubled. So hosting requires disabling it, and disabling it
stops Playlunky mounting its assets. There is no assets-only mode in
`playlunky.ini`: a pack is loaded whole or not at all.

The links are required *by hosting itself*. Enabling the mod normally means not
hosting it, and hosting is the only way to reach the mod's own `math.random` and
`pairs` without editing its `main.lua`.

### fyi.modded-online-assets

Every bug here had one shape: state accumulating in the pack that also holds our
code, and outliving the switch that should have removed it. A stale `mod_info.json`
applying one mod's sprite map to another's textures. Converted output surviving in
`.db/Mods/<us>/Data/Textures` with no `Data` behind it -- still served, with Modded
Online switched off. Four of those were fixed one at a time and a fifth appeared.

The companion holds the hard links, the copies and the sprite map, and **no
`main.lua`**, so Playlunky serves its assets and runs no script. It exists only
while a mod is hosted, and its line in `load_order.txt` appears and disappears with
it.

Stopping is now **one delete**: the folder and its converted tree. Not the reversal
of half a dozen changes -- nothing survives a step that was missed, because there
are no steps to miss. Our own pack holds only our code again.

### Old state is cleared on sight

Both machines have assets and converted output in the loader pack from earlier
versions. The first boot removes them and says what it removed. No commands to run.

### Kept

Hard links rather than junctions; the deletion boundary; the one-asset-mod rule;
never claiming a `load_order` line the player commented themselves.

**339 passing** -- fewer than dev31 because tests of the old layout were replaced,
not deleted: the ones that matter now assert the companion holds the assets, our
pack holds none, and neither mod's own files are ever touched.

---

## 2.0.0-dev31

Two bugs, both of them ours. Server unchanged.

### Every 1-1 with the same level feeling

`determinism.lua` had no reference to `Network` or `isInRun` anywhere. It seeded the
mod's `math.random` from the floor base on **every** floor -- in a room or not. So
single-player runs repeated themselves.

Determinism is for agreeing with another machine. Outside a room there is no other
machine, and forcing it there is not neutral. It is gated on a live run now, and
**hosting a mod no longer changes how it plays alone**.

### A hosted mod's textures in a different mod, with Modded Online off

Our pack held no `Data` folder at all, and this was still on disk and still being
served:

```
.db/Mods/fyi.modded-online-loader/Data/Textures/base_eggship.DDS
```

Playlunky's converted output for our pack outlives the assets it was built from. It
is keyed to the pack folder, not to the load order, so disabling Modded Online does
not stop it being used -- which is how one mod's textures reached another with the
loader switched off on both machines.

Clearing now removes that whole tree including its `mod.db`, and leftover converted
output counts as a leftover, so the boot-time clean catches it too. That folder is
ours end to end -- Playlunky's output for our own pack -- so it is inside the
boundary dev30 drew.

### The "globals not found" lines are not errors

`item_draw_info`, `sp25DebugLogging`, `Sp25GameStateClass` and the rest are names the
mod READ that were not defined at that moment -- either engine APIs this Playlunky
build does not have, or the mod's own globals it sets later. Both mods report
`LOADED` on the same line, with 199 and 633 modules. It is a report, not a failure.

**353 passing.**

---

## 2.0.0-dev30

**We destroyed other mods' converted textures.** Server unchanged.

### What happened

Versions before dev28 junctioned `.db/Mods/<us>/res` and `.db/Mods/<us>/Data` at
another pack's converted output, and the teardown then deleted recursively THROUGH
those junctions.

```
fyi.hdmod/Data/Textures        34 files   (source, untouched)
.db/Mods/fyi.hdmod/Data/...     0 files   (converted, deleted)
fyi.hdmod/res                 205 files   (source, untouched)
.db/Mods/fyi.hdmod/res          1 file    (converted, deleted)
```

No mod's own files were lost. What was destroyed is the DDS Playlunky builds from
them -- and `mod.db` still listed every one as converted, so Playlunky rebuilt
nothing. The mod then would not boot **on its own, with Modded Online switched
off**, which is exactly the report.

The junction check meant to prevent this was added in dev26 and was not enough.

### A boundary, not a check

`removeMirror` now refuses any path that is not inside our own pack or our own
`.db` folder, whatever shape it turns out to be. `--clean` refuses the same way.
Detection can be wrong; a boundary cannot. Modded Online has no business writing in
another pack's folder at all, which is the whole promise of not editing mods.

### Repairing what was already broken

```
py tools/spike2.py --repair
```

Finds packs whose converted tree is far emptier than their source and clears their
conversion cache, so Playlunky rebuilds from the mod's own files on its next launch.
That launch is slow; nothing is lost.

**352 passing**, including one asserting that switching mods leaves both mods'
source AND converted files untouched.

---

## 2.0.0-dev29

**A hosted mod's assets must not outlive the hosting.** Server unchanged.

### The failure

Host a mod, play, quit, then launch that mod normally with Modded Online switched
off: one machine would not boot at all, the other booted wearing the wrong textures
-- with the loader disabled.

Playlunky serves what is in a pack folder. Our mirrored copy of the mod's `Data`,
`res` and `soundbank`, and the copied `mod_info.json` and string files, were all
still sitting there. Re-enable the mod and two packs supply the same files.

This is the state `spike2.py`'s old `incoherent()` guard was written for, back when
the setup was a script. The in-game picker never learned it.

### Cleared as soon as nothing is hosted

If the loader boots with no mod selected but its folder still holds one's assets, it
clears them and says so. Unticking a mod is now enough on its own.

### And a way out with the game closed

```
py tools/spike2.py --clean
```

Removes the mirrored folders, the copies, the host flag and the converted output,
and puts back exactly the `load_order.txt` lines we commented. Written for the case
the in-game button cannot reach: nothing can run inside a game that will not start.

It checks each folder's shape before deleting it. `shutil.rmtree` on hard links
removes those names only; the same call THROUGH a junction destroys the mod it
points at, and anyone who set up before dev26 still has junctions. A test asserts
the mod's files survive.

### Still open

Textures not updating when switching between mods. dev27 clears the copies and dev28
stopped borrowing converted output, so the next switch should be clean -- but the
first boot after one has a lot of converting to do and is slow, not stuck.

**351 passing.**

---

## 2.0.0-dev28

**The wall decoration was patched twice.** Server unchanged.

### What was happening

hdmod's `image_map` slices its own `res/*.png` INTO twelve vanilla atlases:

```
Data/Textures/deco_ice.png    <- res/boulder.png
Data/Textures/deco_extra.png  <- res/bouldertrap_deco.png
Data/Textures/floormisc.png   <- res/tikitrap.png, res/elevator.png, ...
```

The setup hard-linked hdmod's **already-converted** `.db` output into our pack. That
output has the image_map baked in. Playlunky then read our copy of the same map and
applied those patches a second time, on top of themselves -- so precisely the
twelve patched atlases came out wrong, and everything served whole looked right.

### The converted tree is no longer borrowed

It was only ever borrowed because junction-linked assets were invisible to Playlunky
-- it catalogued them and converted nothing, so the mod's own DDS had to stand in.
dev26's hard links made the raw files visible, which fixed the crash and made this
workaround harmful in the same stroke.

Playlunky converts our pack from the mirrored raw files now, applying the map
exactly once. **The first boot after a switch has real work to do** -- 124 MB of
PNGs for hdmod -- and takes noticeably longer for it.

### Two requirements that came with it are gone

A mod no longer has to have been played normally first. That refusal existed because
a mod that had never been enabled had no converted output to borrow; nothing needs
it now.

**349 passing.**

---

## 2.0.0-dev27

**The crash is gone** -- dev26's hard-link mirror did it. Server unchanged.

### The leftovers

```
Custom image mapping from file res/worm_deco.png is registered for mod
fyi.modded-online-loader, but the file does not exist in the mod
```

That is hdmod's `image_map` being read against 2.5's `res/`. Switching mods cleared
the mirrored folders and `savegame.sav`, but **not** `mod_info.json` and the string
mods -- neither is in COPY_FILES, both were handled separately on the way in and
forgotten on the way out.

So the previous mod's sprite remapping and text stayed behind and were applied to
the next mod. That is the 2.5 run wearing some of hdmod's textures, and the missing
sounds and text in a 2.5-only boot.

Both are cleared on a switch now.

### And the state that is already on disk

Fixing the teardown does nothing for a pack that is *already* holding the wrong
copies -- which both machines are right now. `mo_assets_from.txt` records which mod
the root copies came from, and the setup check reports a mismatch:

```
the copied mod_info.json and string files came from fyi.hdmod, not
fyi.spelunky-25-2 -- untick the mod and tick it again to rebuild them
```

Copies from a different mod are worse than copies that are missing: they are applied,
silently and wrongly, rather than simply being absent.

**349 passing.**

---

## 2.0.0-dev26

**Assets are mirrored as hard links now, not junctioned.** Server unchanged.

### The one fact that survived every wrong theory

`io.open` reads `res/locked_feat.png` through our junction perfectly on the machine
that crashes -- that is *why* the dev21 guard let the call through -- and the engine
still cannot find it.

A junction is a reparse point. Lua's `io.open` follows one without noticing. A
directory walk that skips reparse points, as file-system code often does to avoid
loops, never sees the files at all. That is precisely a texture Lua can read and the
engine cannot, which is the crash.

### Hard links have nothing to traverse

A hard link is not a reparse point; it is another name for the same file. Nothing to
skip, nothing to follow, and no extra disk -- the two names share the data. hdmod is
499 files and about 160 MB, which takes a moment and no more.

Each mirrored folder carries a `.mo_source` file naming the mod it was built from,
which is a plainer answer to "whose files are these?" than parsing `dir /al` for a
bracketed target -- and does not depend on the word JUNCTION, which is localised.

### The upgrade hazard, handled

`rmdir /s` on a folder of hard links deletes those names only; the mod keeps its own
and the data survives. On a **junction** the same command deletes straight through
it and destroys the player's mod -- and anyone upgrading from the previous layout
has exactly that on disk. So the shape is checked before the command is chosen, and
a test asserts the mod's files are still there afterwards.

### If it works

`mo_notextures.on` can be deleted and the custom textures come back. If it does not,
that file still gets the game running.

**347 passing.**

---

## 2.0.0-dev25

Server unchanged.

### Both escape hatches needed a boot to survive first

The dev24 log has neither a `previous boot stopped after:` line nor a
`skipping hosted textures` line. So the sticky list was never seeded and the
checkbox was never on -- and both were shipped for a machine that crashes during
boot, which is the one situation where a player cannot reach an options panel or
complete a launch. That was the wrong shape for the problem twice over.

### mo_notextures.on

An empty file in the pack folder. If it exists, every `define_texture` from a
hosted mod returns -1 without reaching the engine. No menu, no saved setting, no
surviving boot required -- the same reasoning as `mo_host.on` itself, and for the
same reason: *if hosting a mod takes the game down before a menu can be drawn,
a file is the only thing that still works.*

The boot trace names which way it went, so a log answers "was it actually on?"
without anyone having to ask:

```
hosted textures: DISABLED (mo_notextures.on)
```

The mod runs with vanilla sprites. World generation, callbacks, saves and
multiplayer are untouched.

**347 passing.**

---

## 2.0.0-dev24

Server unchanged.

### Why dev22's skip never fired

The dev22 log has no `previous boot stopped after:` line, so `unfinished` was nil
and there was nothing to skip. The boot trace is **truncated every launch**: reading
the previous run's last line only tells you anything if that run was the crash. One
successful boot in between -- or moving the file somewhere to send it -- and the
record is gone. Depending on it was the wrong design.

### A list that only grows

A call found to have killed a boot is now appended to `mo_fatal_calls.txt` in the
pack, and consulted on every boot from then on. It survives good boots, moved logs
and reinstalls of the mod. Delete the file to try the call again.

### And a switch that depends on nothing

**Skip hosted mods' custom textures** -- a checkbox under Modded Online. Every
`define_texture` from a hosted mod returns -1 without reaching the engine. The mod
runs with vanilla sprites; world generation, callbacks and multiplayer are
untouched.

Everything else added for this crash needs to survive a boot before it can learn
anything. This does not, which is the whole reason it exists: a machine that will
not start has no way to tell you why.

Read straight from the option rather than through the picker, so it still works if
the picker itself failed to load.

**345 passing.**

---

## 2.0.0-dev23

Server unchanged.

### The gap the raw-file check left

dev21's guard let `define_texture(res/locked_feat.png)` through, which it only does
when the file is present under our pack. So the raw file was reachable and the call
still killed the process.

Playlunky does not serve a pack's PNGs to the game. It writes DDS into
`.db/Mods/<pack>/` and the engine reads textures from **there**. `setupProblems`
checked the raw `Data`/`res`/`soundbank` links and whether the MOD had a converted
tree -- but never whether OUR converted links exist or point at the right mod.
Which is exactly the check that would have caught a machine where the raw file is
reachable and the converted one is not.

It checks both now, and refuses:

```
mod host: NOT hosting fyi.hdmod -- its setup is incomplete: the converted res/ was
never linked into fyi.modded-online-loader -- the game reads textures from there,
not from the raw files.
```

### Why the first boot works and the second does not

Boot 1 has nothing selected, so nothing is hosted and nothing asks for a texture.
It also creates the links. Boot 2 hosts, and asks -- and Playlunky may not have
produced our converted tree yet, because on boot 1 our pack had no assets for it to
convert.

If that is the shape of it, the refusal above appears instead of a crash, and the
boot AFTER it should work: Playlunky will have converted by then.

**343 passing.**

---

## 2.0.0-dev22

Server unchanged.

### What dev21 established

```
  fyi.hdmod: define_texture res/locked_feat.png     <- last line
```

The guard let that call through, which it only does when the file IS present under
our pack. So the junction is right, the texture is there, and `define_texture`
kills the process anyway. Two theories dead: not a missing texture, not a stale
link.

What still fits, and fits 2.5 equally: **the mod is running twice.** Hosting
requires it disabled in load_order.txt. If that edit did not take -- read-only
file, a name that did not match, or the player re-enabled it in Modlunky after --
then Playlunky runs the mod as its own script AND we run it inside ours. Every
texture gets defined twice, and the second one is not something the engine
survives.

So hosting now refuses a pack that is still enabled:

```
mod host: NOT hosting fyi.hdmod -- it is still ENABLED in load_order.txt, so
Playlunky is running it too. Running it twice defines every texture twice and
crashes the game. Disable fyi.hdmod in Modlunky, leaving Modded Online enabled.
```

### A native crash cannot be caught, only avoided

The trace records each call BEFORE it is made, so the previous boot's last line
names the call that never returned. That line is now handed to the host, and the
call it names is **not made again**:

```
mod host: SKIPPING define_texture(res/locked_feat.png) -- it is what the previous
boot died on. This mod will be missing that texture; the game should now start.
```

Only that exact call is skipped; every other texture goes through untouched. A mod
missing one sprite is a great deal better than a game that will not launch, and it
gets the second machine past the wall while the underlying cause is settled.

**342 passing.**

---

## 2.0.0-dev21

Server unchanged.

dev20's junction fix did not change the second machine's outcome -- the trace ends
on the same line. So either the link was already right, or something else is wrong.
`define_texture` was still not mediated at all, which meant the diagnosis was still
inference from where the trace stopped rather than from the call itself.

### define_texture is checked now, and named

It is the one engine call known to take the process down. Overlunky resolves a
relative `texture_path` against the pack root of the script that ASKS -- hosted,
that is ours, not the mod's -- and if the file is not there the call dies in native
code with nothing a `pcall` can catch.

The path is now checked before the call. If it is not under this pack the call is
skipped and `-1` returned, which is the value hdmod itself initialises its texture
handles to, and the console says:

```
mod host: fyi.hdmod asked for the texture res/locked_feat.png, which is not at
Mods/Packs/fyi.modded-online-loader/res/locked_feat.png. Its assets are not linked
into this pack, or are linked to a different mod. Skipping it -- letting the call
through crashes the game.
```

Every call is traced with its path either way, so the boot log now says which
texture, not just which file was running. Absolute paths are left alone: those are
the engine's business.

The host summary lists everything skipped, so a mod that loads with the wrong assets
linked says so rather than looking fine and rendering wrong.

**340 passing**, including one test each way: a missing texture must be refused, and
a present one must still reach the engine.

---

## 2.0.0-dev20

Server unchanged.

### What dev19's trace showed

```
  fyi.hdmod: .../lib/state_dev_section.lua [done]
  fyi.hdmod: set_callback function: ...
  fyi.hdmod: .../lib/feelings.lua [done]        <- last line
```

`feelings.lua [done]`, so the option registrations were fine -- the dev19 nil
hypothesis was wrong, and the trace said so rather than costing another guess. No
`feats.lua [done]` either, so the process died inside `feats.lua`, and its only
load-time act is:

```lua
tdef.texture_path = "res/locked_feat.png"
LOCKED_FEAT_TEXTURE = define_texture(tdef)
```

Overlunky resolves that against the CALLING script's pack root, which when hosting
is ours. So it needs `fyi.modded-online-loader/res/locked_feat.png`, through the
junction.

### The bug

`linkAssets` only ever asked whether `res/` **exists**, never what it points at. And
the unlink that should have re-aimed it is `rmdir`, which **fails silently on a
directory Playlunky has mounted** -- which is every one of these, from boot.

So a junction can be left aimed at the previously hosted mod. It reads as present,
passes every check, and then the mod being hosted asks for one of ITS files through
it. A missing file at `define_texture` is a native crash: no Lua error, no log.
That is why it happened with 2.5 as well -- nothing to do with either mod.

### The fix

Junction targets are read now, not just their existence. A link aimed at another
mod is removed and re-pointed; if the game has it open and `rmdir` fails, hosting
refuses and says so:

```
res/ is linked to .../fyi.spelunky-25-2/res, not to fyi.hdmod -- the previous
mod's link could not be removed while the game had it open
```

The bracketed target is parsed rather than the word JUNCTION, which is localised.

**338 passing.**

---

## 2.0.0-dev19

Server unchanged.

### Where the trace pointed

```
  fyi.hdmod: .../lib/feelings.lua
  fyi.hdmod: .../lib/state_dev_section.lua      <- last line
```

`state_dev_section.lua` cannot crash: its whole body is one `table.insert`. So it
finished, and the process died in whatever ran next -- which is `feelings.lua`,
line 5, immediately after the require that pulled it in:

```lua
optionslib.register_option_bool(
    "hd_debug_feelings_toast_disable",
    "Feelings - Disable script-enduced toasts",
    nil,      -- long_desc
    false, true)
```

A `nil` arriving where the binding wants a string is a native crash on some builds:
no Lua error, no log, nothing a `pcall` of ours can see. It does not crash on every
build, which is why one machine hosts hdmod's 199 modules and the other stops at
ten.

### The fix

Option registrations now reach the engine with an empty string where the mod passed
nil. Only the two description slots are touched; the value after them may
legitimately be `false`, nil or a function depending on the API, and is passed
through untouched. The option reads identically either way.

### And if that was not it

The trace now records module COMPLETION as well as start, so a log ending on a
module says whether it died inside that file or in the one that required it. Every
registration call is named before it is made, too -- so if an engine call is what
kills the process, the last line is that call and its argument.

**336 passing.**

---

## 2.0.0-dev18

The boot trace paid for itself immediately. Server unchanged.

### What it said

```
all modules loaded
checking for a second Modded Online
setupUI: registering the mod picker
hosting fyi.hdmod          <- and nothing after it
```

So: everything of ours loaded, and the process died INSIDE hosting -- in native
code, where no `pcall` of ours can see it. And it happens with 2.5 as well, so it
is not about either mod. Hosting itself is running against a setup that is not
actually there on that machine.

The likeliest single cause is `mklink /J` failing quietly. It needs no elevation,
which is why it was chosen, but it still refuses across volumes and on some
configurations -- and a mod whose `Data` and `res` are missing defines its textures
at load against files that do not exist.

### Checked before hosting, not reported after

`PackSetup.setupProblems` now answers whether a pack is actually ready, and hosting
refuses if it is not:

```
mod host: NOT hosting fyi.hdmod -- its setup is incomplete: res/ was never linked
into fyi.modded-online-loader -- mklink failed, or the setup never ran. Untick it
under Modded Online, restart, tick it again and restart once more.
```

It covers the unlinked folders, textures Playlunky has never converted, and files
that were not copied across. The converted-textures case existed already -- as a
*note* in the setup report that hosting then went ahead and ignored.

### And if it still dies there

The trace now names each of the mod's own files as it runs -- 2.5 is 56 modules,
hdmod 199. If one of them takes the process down natively, the last line of
`modded_online_boot.log` is the file that did it.

**334 passing.**

---

## 2.0.0-dev17

**A boot trace that survives the crash it exists to describe.** Server unchanged.

### modded_online_boot.log

Written and **flushed at every step** of loading, into the Spelunky 2 folder:

```
Modded Online 2.0.0-dev17 boot
require src.util
require src.callbacks
... one line per module ...
all modules loaded
checking for a second Modded Online
setupUI: registering the mod picker
hosting fyi.hdmod
hosted fyi.hdmod
READY
```

A file not ending in `READY` is an unfinished boot, and its last line names what
was running. The next launch reads it *before* truncating it and prints the
unfinished step to the console, so the player is told without having to be asked
for a file.

**No file at all is itself an answer**: our script never ran, and the crash is in
Playlunky before any Lua -- asset processing, most likely.

It lives in the game root because it must open before `src.util`, which is where
PackDir lives; it cannot ask which pack it belongs to. Every part of it is pcall'd
and degrades to a no-op, since `io` is absent unless Playlunky granted unsafe mode
-- a diagnostic that breaks the boot to report a boot problem would be worse than
none.

### Two copies of Modded Online

Now detected and called out by name. Both would bind the same UDP port, register
every callback twice, and make `PackDir()` resolve to whichever the load order
reached first. It is an easy state to reach -- install the loader build without
disabling the one already there -- and from outside it looks like the new build
simply crashing on boot.

### Hosting is named one mod at a time

`autoHost` looped internally, so a mod that took the game down left no record of
which mod it was. main.lua drives the loop now and traces each pack before and
after.

Indexing `SetupUI` or `ModHost` at load is guarded too: a module that failed to
load would otherwise kill the boot *while reporting a boot problem*, and the trace
would blame the wrong line.

**329 passing.**

---

## 2.0.0-dev16

**The zip was shipping one machine's mod setup to another.** Server unchanged.

### What was in it

```
fyi.modded-online-loader/mod_info.json      3539   <- image_map for res/boulder.png
fyi.modded-online-loader/savegame.sav      13862   <- a save file
fyi.modded-online-loader/strings00_mod.str  6106
```

All three are hdmod setup artifacts belonging to the machine that built the zip. On
a machine without the `res` junction, Playlunky tries to slice sprites out of images
that are not there during texture processing -- a native crash at boot, before any
Lua runs, which is why the second player had no log and nothing to go on.

### Why it happened

`--package` and `src/packSetup.lua` kept separate lists of what the setup creates.
They agreed until packSetup started carrying three new files across, and then the
zip excluded the old three and shipped the new ones.

They are one list now: `--package` reads `LINK_DIRS`, `COPY_FILES`, `COPY_GLOB` and
`INFO_FILE` straight out of packSetup.lua, and **refuses to build** rather than ship
a partial exclusion list if it cannot read them. Five tests in
`tests/test_packaging.py` hold the two together, including one that fails if
`package()` ever restates a name instead of reading it.

### For the second machine

Unzip into `Mods/Packs`, enable Modded Online in Modlunky, tick the mod under its
options, restart. Nothing else -- the setup is per-machine and deliberately not in
the zip. `--package` now says exactly that when it finishes.

**321 passing.**

---

## 2.0.0-dev15

Server unchanged (1.0.10).

### The jungle snail

Playlunky reads sprite remapping out of a pack's `mod_info.json`. hdmod has 27
entries there, slicing pieces of its own `res/*.png` into the vanilla atlases --
so anything served whole from `Data/Textures` looked right and anything remapped
kept its vanilla sprite.

Only the `image_map` is carried across. The rest of that file is the pack's name,
version and author, and copying it whole would list Modded Online as "HDMod" in
Modlunky. Verified the map round-trips our JSON encoder byte-identically first.

### An update now actually applies

dev14 started carrying `savegame.sav` and the string mods across, but only ever did
that work when the selection CHANGED -- so upgrading and booting did nothing, and
the mod kept running on the wrong save. The selection matching what is armed is not
the same as the arrangement being complete, and the boot check now tests the second
thing too.

It only ever adds. The mod that owns the asset folders has not changed on that path,
so nothing is unlinked and no mounted junction is disturbed.

**316 passing.**

---

## 2.0.0-dev14

hdmod hosts. Server unchanged (1.0.10).

```
mod host: LOADED | 199 modules, 199 chunks, 203 registrations, 1 unknown globals
  modules the mod asks for but does not ship: lib.entities.hdtype
```

### All progression unlocked

hdmod reads its shortcut unlocks straight out of the savegame --
`MET_TERRA_SAVEGAME_VALUE` and friends in `lib/shortcut.lua` -- and ships its own
fresh `savegame.sav`. Playlunky substitutes that for INSTALLED packs, and hosting a
mod means it is no longer installed. So the game handed hdmod the player's real
Spelunky 2 save, which is finished, and the HD campaign opened with every shortcut
already open.

The same applies to `strings00_mod.str`; the log says it outright -- "Successfully
generated a full string file from installed string mods". Both are now copied into
our pack alongside the junctions, `*_mod.str` by pattern.

### Not disturbing what does not need disturbing

Applying a selection used to unlink everything first, unconditionally. Unlinking is
the dangerous half -- it deletes junctions Playlunky mounted at startup, and it
deletes the copied `savegame.sav`, which after a session of play IS the player's
progress. Ticking a second, script-only mod alongside hdmod changes the selection
but not the mod that owns the asset folders, and now leaves both alone.

Switching to a different asset mod still replaces both, which is the point.

### Quieter

hdmod clears callback `-1`, its stand-in for "no callback", and the engine ignores
it. Refusing it changed nothing but put an alarming ERROR line in the log at the
exact moment of an unrelated crash. Ids that cannot exist are a no-op now.

**314 passing.**

---

## 2.0.0-dev13

A module with no file is **nil**, not an error. Server unchanged (1.0.10).

### The evidence

Two independent mods `require` a file they do not ship:

* 2.5 asks for `src.texture`
* hdmod asks for `lib.entities.hdtype` -- the only missing require in its main.lua,
  and the file exists nowhere in the game folder

Both run fine under Playlunky, and hdmod's is a **bare** `require` on line 42 of
main.lua with nothing to catch a throw. So Playlunky hands back nil rather than
raising. Ours raised, which took the host down before hdmod had registered its
options -- and its own options GUI then indexed a nil every frame at
`lib/options.lua:104`. That was never a second bug; it was always this one.

### The rule

Only *"there is no such file"* is tolerated. A module that exists and then fails to
compile, or throws, is still an error and still stops the mod -- hiding a real fault
would be worse than the crash. The distinction has a test each way.

Absent modules are remembered, so a mod asking repeatedly does not re-walk the disk,
and the host summary names them:

```
modules the mod asks for but does not ship: lib.entities.hdtype
```

### spike1 can examine any pack now

It read the engine's API stubs from the pack under test, and only 2.5 bundles
Overlunky's `spel2.lua`. Hosting hdmod therefore died on a nil `ON` two modules in --
a hole in the tool, not in the mod. It now borrows the stubs from whichever pack has
them, checking for the stub FILE rather than the folder, because one installed pack
has an empty `apiFiles` directory and picking it seeded nothing.

**311 passing.**

---

## 2.0.0-dev12

Three fixes. Server unchanged (1.0.10).

### A module may name a sibling

hdmod's `lib/journal/hdmod_journal.lua` does `require("journal_data")` for the file
sitting next to it, and elsewhere requires the SAME file as
`lib.journal.journal_data`. The resolver only ever tried the pack root, so the first
spelling failed -- and one failed `require` took the whole host down:

```
mod host: FAILED | 6 modules, 6 chunks, 6 registrations
  first error: import 'journal_data' -> Mods/Packs/fyi.hdmod/journal_data.lua
```

Six modules in, hdmod's options had not registered yet, so its own options GUI
reached `registered_options["hd_og_bomb_cascade"]`, got nil, and threw every frame
at `lib/options.lua:104`. One root cause, two symptoms.

Modules now resolve from the pack root first and then beside the requiring file, and
the cache is keyed on the **resolved path** rather than the module name -- so both
spellings are one instance. Keyed on the name, hdmod would build its journal data
twice and the second copy is the one its GUI would close over.

A module that fails now names every path it tried.

### Mods switching themselves on in Modlunky

Ours, and precisely this: selecting a mod that was **already** commented out in
`load_order.txt` recorded us as the owner of that line. Deselecting it later then
un-commented it -- enabling a mod the player had disabled themselves, with nobody
having touched it.

We now claim a line only if we were the ones who commented it.

### `src.texture`, again

Still not ours, and still not a crash on its own. There is no `texture.lua` anywhere
in that 2.5 install; `sp25preimports()` asks for a module the pack does not ship and
its own SafeImport swallows the failure. If a machine is crashing, the cause is
further down its log than this line.

**310 passing.**

---

## 2.0.0-dev11

Diagnosis of the two dev10 failures, and one guard. Server unchanged (1.0.10).

### `src.texture` is not ours

```
Sp25 [ERROR] SafeImport(src.texture) failed:
  Mods/Packs/fyi.spelunky-25-2/src/texture.lua: No such file or directory
```

The wording is ours (`modHost.lua` raises it), but the fact is not: that install of
2.5 has no `src/texture.lua`. `src/theming/textures.lua` exists and loads; plain
`src.texture` does not exist anywhere in the pack. 2.5's `sp25preimports()` asks for
a module it does not ship, its own SafeImport catches the failure, and it carries on
-- hosted or not. Nothing to fix here.

### The HD mod's unbootable game

`fyi.hdmod/main.lua` line 1:

```
-- [ModdedOnline-DeterminismShim-v21] auto-added by Modded Online
```

An older shipping build had injected a v21 determinism payload into it, lines 1-507,
with a second option-sync block at 509-748. Hosting ran that block **inside our own
state**, where it re-wraps `set_callback` -- which in this build is the callback
registry itself. The game reached `Game initialized` and died with no Lua error and
nothing in `spelunky.log` to say why.

### The guard

`autoHost` now refuses a mod whose `main.lua` still contains a `[ModdedOnline-...]`
marker, and says which marker and which pack. It only detects: removing the block is
the injector's business, and reinstalling the mod clears it. A boot that fails
silently is the worst outcome available, and this is the difference between that and
one line in the console.

### Noted, not acted on

`stripPayloads` matches archived payloads by exact text, and `shimInjector` exports
only `SHIM_V1`..`SHIM_V9` on the module -- so `injector["SHIM_V21"]` is nil and the
versioned pass silently matches nothing. The option-sync block strips because
`OPT_SHIM` **is** exported. Left alone deliberately.

**305 passing.**

---

 2.0.0-dev10

**Mods are chosen in Playlunky's options panel now.** No terminal, no junctions by
hand, no editing `load_order.txt`, and no longer only 2.5. Server unchanged (1.0.10).

### What you do
Launch with Modded Online enabled. Under its options there is a checkbox per installed
script pack -- *Play `<mod>` online*. Tick one and everything the old
`tools/spike2.py --setup` did happens by itself:

* the mod is commented out in `load_order.txt`, because Modded Online runs it instead
  and two copies would fire every callback twice;
* its `Data`, `res` and `soundbank` are junctioned into our pack, because Overlunky
  resolves a relative asset path against the pack root of the script that asks -- and
  the script asking is ours;
* its **converted** tree under `.db` is junctioned too. Playlunky serves DDS, not the
  mod's PNGs; linking only the source tree is what once changed world generation
  without changing a single texture.

Then **restart Playlunky.** That part cannot be automated away: the load order and the
asset mounts are both read once, at startup. Every message says so.

### More than one mod
Any number of script-only mods can be hosted together. At most **one** mod with assets,
because every hosted mod's `Data` is junctioned into our pack under that exact name and
two cannot both own it. Select a second and it is refused, by name, with the reason.

A mod that has never been booted normally is called out too: Playlunky only converts
textures for an *enabled* pack, so hosting one it has never seen gives you correct world
generation and missing textures. Better said out loud than discovered in the mines.

### Getting back out
An *Undo Modded Online's setup* button unlinks everything and restores the
`load_order.txt` lines. The restore is line-level and remembers exactly which lines we
commented -- a whole-file backup goes stale the moment you install another mod, and
putting it back would silently undo your own edits. Mods you had disabled yourself stay
disabled.

Nothing is applied mid-run: it would delete the junctions the running game has its
textures mounted through. A tick made during a run is held and applied when you leave.

### Also
`mo_host.on` now holds one pack per line. The old reader stripped *all* whitespace,
which would have welded two names into one nonexistent pack rather than failing
visibly.

`tools/spike2.py` keeps `--package`, and stays as the way to recover an install from
outside the game -- the one thing a menu cannot do.

### Testing
`tests/test_pack_setup.py` fakes the whole Windows vocabulary (`dir`, `if exist`,
`mklink`, `rmdir`) over an in-memory tree, because this code edits a file you also edit
by hand and creates and destroys junctions. It proves the reversibility directly.

`tests/test_lua_compiles.py` is new and overdue: every Lua file must **compile** under a
real Lua, not merely parse. `luaparser` twice accepted a string literal containing a raw
newline during this session; a parse check a broken file can pass is not a check.

**304 passing.**

---


## 2.0.0-dev9

**The freeze is gone.** dev8 carried a full four-floor run with lockstep intact and no
hang. Server unchanged (1.0.10).

### What dev8 got wrong
The revival budget. One flat five seconds, applied to every kind.

Three `REVIVED` lines appeared, so callbacks of ours are still being destroyed -- but
the important number is the five-second latency, not the count. Five seconds is ~300
frames. If the callback that died is the lockstep gate, that is 300 frames in which
nothing holds the input slots neutral, so each machine drives its own player and
neither sees the other's input.

The 1-4 floor digest says exactly that happened:

```
host:  time_level=256   p1 30.40,120.05   p2 30.25,120.12  ovl=CHAR_ROFFY_D_SLOTH
peer:  time_level=247   p1 26.00,120.05   p2 26.00,120.05  ovl=none
```

Every earlier floor read `time_level=2` on both machines. So this is not entity
placement and not world generation -- the floor seed matched (`1754640132` on both).
It is the two machines running unlocked across a floor entry, which is the reported
symptom: one player moved before the other loaded in.

### Budgets per kind
PRE_UPDATE and GUIFRAME fire on every frame, including during fades and while the gate
is holding, so they now get **300ms and 600ms**. GAMEFRAME and POST_UPDATE genuinely
pause whenever the simulation does and keep the loose five seconds.

### The rebase guard, which is what makes tight budgets safe
Generating 1-4 (4,023 entities) blocks every callback, ours included. Judged naively,
a tight budget would call all of them dead on every floor. So the sweeper now checks
its **own** clock first: if it has not run for 250ms, the process was away, nothing is
stale, and it re-baselines and judges nothing that pass.

### Naming what died
Six of our registrations are ON.PRE_UPDATE -- the lockstep gate, the crash-trace
marker, two network pumps, chat and eventSync. A line reading only `PRE_UPDATE` cannot
tell a desync from a harmless breadcrumb, and that is exactly the question dev8's logs
could not answer. Revivals now carry the defining source and line.

### Whether the guard is guarding the right door
The `REVIVED` line now also reports how many bare `clear_callback()` calls the depth
guard has refused. If callbacks keep dying while that stays at **zero**, the bare form
is not how they are being reached and the dev8 diagnosis is incomplete.

18 tests in `tests/test_callbacks.py`, **266 passing**.

---

## 2.0.0-dev8

**Root cause found and fixed.** Server unchanged (1.0.10).

### What dev7 proved, and what it disproved
The dev7 watchdog fired, but it also disproved its own label. It said "GUI FRAMES
STOPPED"; meanwhile inputSync's *own* GUIFRAME callback kept printing `.. alive`
throughout. GUI frames were arriving fine.

What actually happened at the 1-2 -> 1-3 transition is that a **subset** of our
callbacks was destroyed:

* `netCore`'s network tick (GUIFRAME) — hence the frozen rx counters in dev6
* the **lockstep gate** (PRE_UPDATE) — hence no `STALL` lines, a frame counter stuck
  at `4:71` for 52 seconds, and the host walking on to 1-4 while the peer stayed on
  1-3
* the floor digest — no `FLOOR seq=` line for 1-3 at all
* the world ordinal, which is why 1-4 logged `levelseed ord=2 SKIPPED`

Name tags and door handling live in those same callbacks. That is the rename to
"Spelunker" and the dead doors — not separate bugs, the same one.

### The cause
`fyi.spelunky-25-2` contains **38 bare `clear_callback()` calls** — the form that
names no id and means *"clear whichever callback is running right now"*.

Under the shim this was harmless: the mod was a separate Playlunky script with a
separate callback id space, so the worst a bare clear could reach was one of the mod's
own. **Hosting merged the id spaces.** The dev2 ownership guard mediates
`clear_callback(id)`, but waved every bare call straight through on the assumption
recorded in its own comment — *"the one currently running, which is the mod's"*. That
assumption is what hosting broke, and it is the only teardown call that never names
what it is destroying.

### The fix — `src/callbacks.lua`
A registry loaded before every other module, which replaces the global
`set_callback` so every registration we make is recorded. Two halves:

* **Depth.** It knows when one of our callbacks is on the stack. modHost now refuses
  a bare clear raised at that moment. Inside the mod's own callbacks the depth is
  zeroed, so the mod's 38 bare clears keep working exactly as they always did.
* **Revival.** Per-frame callbacks that stop firing for 5s during a run are
  re-registered. The clear comes *first*, so a callback that was merely idle can
  never end up registered twice — two lockstep gates would advance the frame counter
  twice, a guaranteed desync.

The sweeper runs from PRE_UPDATE, GUIFRAME *and* GAMEFRAME, because the whole premise
is that any one of them can be taken away; any survivor revives the rest.

14 new tests in `tests/test_callbacks.py` cover both halves, including the two cases
that must NOT regress: the mod clearing its own callback bare, and our never reviving
a callback the mod deliberately retired. **262 passing.**

### Kept from dev7
The PRE_UPDATE network pump stays as second-line insurance, and the watchdog stays as
the report that a teardown reached us — with wording that now matches what it detects.

---

## 2.0.0-dev7

**The freeze is diagnosed.** Server unchanged (1.0.10).

### What the dev6 capture showed
Every receive counter frozen on BOTH machines, identical across nineteen stall lines
covering 54 seconds:

```
host:  rx ... pong=186 state=4753 world=25
peer:  rx ... pong=141 state=4856 world=229
```

`pong` too — and the host's server is on `127.0.0.1`, where a packet cannot be lost.
So nothing was arriving, and it was not the network.

The `.. alive` heartbeat stops at `13:39:01`; the `STALL` lines continue to
`13:39:57`. That difference is the whole diagnosis:

* `STALL` is logged from **ON.PRE_UPDATE** — still running
* `.. alive` and `netCore.tick` are **ON.GUIFRAME** — stopped

**Our GUIFRAME callbacks are being cleared.** Nothing drains the receive queue, so no
state, no pong and no events arrive; `levelseed` is never applied; the menu, chat and
name tags are gone too; and the silence probe added in dev4 could never print, because
it runs from `tick()`, which is itself GUIFRAME. The server's `slot 2 timed out` is a
consequence eight seconds later, not a cause.

Same root as the post-generation callback dying: hosting puts the mod's callbacks and
ours in **one** Playlunky script, and 2.5 runs `Hooks.unhookAll()` on every floor. The
dev2 ownership guard stops `clear_callback(id)` for ids we own; something still gets
through.

### The fix: stop depending on GUI frames
Both halves of the lockstep loop now also run from `ON.PRE_UPDATE`, which survives:

* **`netCore.tick`** — drains the receive queue. Safe to call twice a frame: the drain
  is idempotent and every send inside is already gated on elapsed time.
* **the input resend keepalive** — the other half, and just as necessary. While the
  gate holds, `myRecorded` stops advancing, so that keepalive is the *only* thing
  putting our inputs back on the wire. With GUIFRAME dead neither machine resends, so
  neither can unblock the other and a recoverable stall becomes permanent.

Receiving alone would not have been enough.

### And a watchdog that names it
```
GUI FRAMES STOPPED 3s ago while the sim is still running -- our ON.GUIFRAME
callbacks have been cleared (menu, chat and the network tick all live there;
the network is being pumped from PRE_UPDATE)
```

This does **not** repair the callback loss — the menu and chat are still gone when it
happens. It stops that loss from taking the connection down with it, and it says
plainly when it occurs so the remaining work is visible rather than inferred.

---

## 2.0.0-dev6

Server unchanged (**1.0.10**). Logging only — enough of it to end the guessing.

### What dev5 did establish
The host published every seed again (`levelseed ord=0/1/2 SENT`) and the peer received
none, so delivery remains the failure. And a sharper fact from the stall lines: the
host holds the peer's inputs for offsets **0 through 3** and stops at **4**, with
`inputdelay=4`. Offsets 0-3 are the transition's neutral hold; offset 4 is the first
*real* input of the floor. So no genuine input for that floor crosses in either
direction — it is not that the machines drift apart, it is that the floor never starts.

### Why the silence notice still did not appear
It waited 10 seconds. Both captures end six seconds into the freeze. A diagnostic that
needs more patience than the person staring at a frozen screen is not a diagnostic —
it now fires at 4.

### Three lines that should settle it
* **`STALL` now reports what we hold and what is arriving.** A stall names one missing
  frame; on its own that cannot distinguish "their packets stopped" from "their packets
  arrive and we reject this one":

  ```
  STALL: waiting on slot 2 for seq 5 offset 4 (3000 ms; mine recorded to 8)
      | theirs for this seq: 4 frames, offsets 0..3 | rx state=1873 ack=41 ping=12
  ```

  If `rx state=` climbs between two of these while the offsets do not, packets are
  arriving and being discarded. If it is frozen, they are not arriving.

* **`SEND while stalled: seq 5 offsets 0..8 (9 frames)`** — proof the frames the peer
  is waiting on are still going back on the wire every 40 ms. `REDUNDANCY` covers
  offset 4 comfortably, so a stall with this line present and the peer's `rx` flat
  means the packets are not crossing at all, and the problem is below lockstep.

* **`SEND SKIPPED while stalled`** for the other case: if `sendRecentInputs` bails on
  its own guard, the two machines starve each other by construction and nothing else
  matters.

Together these say, in one capture, whether this is transport or logic. Every previous
session could only infer it.

---

## 2.0.0-dev5

Server **1.0.10**. Answers to two direct questions, and the instrumentation mistake
that has been costing runs.

### Spelunky 2.5 is not being modified
Verified rather than assumed: `fyi.spelunky-25-2/main.lua` contains **zero**
`ModdedOnline-` markers and begins with 2.5's own
`require("src.logging")`. Injection in this build is opt-in (`autoShim == true`) and
nothing turns it on, so the old behaviour is gone. The mod on disk is untouched.

### The seeded-run flag stays
It is set at two lockstep-identical points and both machines log `seeded=1` /
`quest_flags=0x40`, so it is the same on every machine and cannot produce a one-sided
freeze. It is also load-bearing: without it the HD mod takes its unseeded branch,
picks a character unlock from `savegame.characters` — which differs per player — and
draws from `PRNG_CLASS.LEVEL_GEN` to do it, so two players consume a different number
of generation draws and everything after lands elsewhere. It also stops a networked
run recording progress into anyone's save. The top-right icon is the engine honestly
reporting what the run is. Removing it would reintroduce a fixed desync.

### The probe was in a function that cannot run when the thing it watches fails
`applyReadyEvents` is called **only from `handleMessage`, only when an event
arrives**. The silence notice was written inside it — so a channel delivering nothing
never reached the check meant to detect exactly that. It is the same shape as the gap
notice already there, which keys off a non-empty buffer and therefore sees an event
arriving *out of order* while staying quiet when none arrive at all.

Moved to `tick()`, which runs every GUI frame regardless:

```
inbound events SILENT 12s: applied to 4, 0 buffered, next cseq out 31.
    Received: state=1873 ack=41 ping=12
```

### The server dropped events without saying so
`on_event` discards any event whose `cseq` runs ahead of `client.next_client_seq` —
correct, because acking a gapped event loses it forever — but it did so with **no ack
and no log**. The client then re-sends that event forever while every later event on
its reliable channel waits behind it, and neither end says a word. That is
indistinguishable from a relay failure, which is exactly the ambiguity four sessions
have been stuck in. `next_client_seq` is also reset to 1 on rejoin while the client's
outgoing `nextCseq` keeps climbing, so the two can genuinely disagree.

The drop is now logged, rate-limited, naming the room, slot, both sequence numbers and
the event kind.

Between the two, the next run says from both ends whether events reach the peer.

---

## 2.0.0-dev4

The dev3 instrumentation answered its question and exposed a better one.

### Resolved: it is delivery, not publishing
The host published every seed — `levelseed ord=0/1/2/3 SENT`, not one `SKIPPED` — and
the peer logged `no host seed yet` for 1, 2 and 3. So `publishLevelSeed` works and the
events do not arrive.

### Two things I got wrong, and what they cost
* **The queue probe watched the wrong side.** `pendingOut` is the OUTGOING queue. It
  drained normally all run (depth 1, oldest cseq climbing 31 to 70) because the SERVER
  acknowledges us — which it does even when nothing reaches the peer. It could never
  have shown this bug.
* **The alarming "1787674360627 ms old" was not a clock bug.** `sentAt = 0` on enqueue
  is deliberate (`netCore.lua:955`) so the next tick sends immediately, so a
  just-enqueued entry always reads as ~56 years old. A resend-storm theory built on
  that would have been wrong; checking the line that sets it was cheaper than testing
  the theory.

### The blind spot that hid this for four runs
`applyReadyEvents` already has a gap notice — *"inbound events STALLED: waiting on
event N, M later one(s) held back"*. It never fired, and it never could: it keys off a
**non-empty** `bufferedIn`, so it detects an event arriving OUT OF ORDER and is silent
when the channel stops delivering **entirely**. Nothing arrives, nothing is buffered,
nothing is said — while play continues perfectly on the unreliable state channel and
every world event is quietly ignored.

That is the exact failure the file's own comment warns about, minus the one case it
cannot see.

Now watched properly:

```
inbound events SILENT for 12s: applied up to 4, nothing buffered.
    Received so far: state=1873 ack=41 ping=12
```

The type tally is the point — it says whether `event` messages reach this client at
all, which separates a server relay problem from a dispatch problem in one line. The
outgoing-queue notice is gone; it only ever measured the half that works.

---

## 2.0.0-dev3

Instrumentation, not a fix. The previous run left two very different failures
indistinguishable, and guessing between them has already cost one insufficient fix.

### What the dev2 run established
Three floors byte-identical again (`ent=1772184`, `2129043406`, `2137637703`), so
determinism continues to hold. And the callback-ownership guard **fired**:

```
01:18:54  refused a request to clear callback 11, which the hosted mod did not register
```

at the exact moment 1-2 was loading — so 2.5 really is reaching for our callbacks, and
the guard really does block it. But our `ON.POST_LEVEL_GENERATION` handler *still*
stopped firing after the first floor, so blocking clear-by-id is not the whole
mechanism. Only the first refusal is logged, so there may have been many more.

### The fork that the logs cannot resolve
`publishLevelSeed` is called from `onPreLevelGeneration`, which runs every floor, and
`levelOrdinal` advances in `onGateEngaged`, which also runs every floor (the per-floor
digest proves it). So the host either **skips the publish** or **sends into a reliable
stream the peer never drains**. The peer's `no host seed yet for ordinal N` reads
identically either way, and picking wrong means another wasted run.

Two lines settle it:

* `levelseed ord=N SENT` / `levelseed ord=N SKIPPED (already published)` — says which
  branch the host took, instead of leaving it to be inferred.
* `reliable queue: N unacknowledged (oldest cseq C, M ms old)` every five seconds —
  an event that is never acknowledged sits at the head forever and everything behind
  it waits. If that number climbs and never falls, the stream is the answer.

The queue line is computed defensively on purpose: the first draft did
`now - entry.sentAt` with no nil guard, which would have thrown inside the very
diagnostic being added and hidden the result.

---

## 2.0.0-dev2

A two-machine run: four floors byte-identical, then both machines froze on 1-4.

### The good half
```
host:  digest seed=1375211940 ent=1972259484
peer:  digest seed=1375211940 ent=1972259484
```
Four floors, matching down to `MONS_CRITTERSLIME` and `FLOOR_DOOR_EGGPLANT_WORLD` —
2.5's own custom content, generated identically on two machines with the mod hosted
inside Modded Online's Lua state and **nothing injected into any file**. The
determinism core works.

### The freeze, and what shared ownership costs
The stall line added for this run said it immediately, and symmetrically:

```
host:  STALL: waiting on slot 2 for seq 7 offset 6 (9021 ms; mine recorded to 12)
peer:  STALL: waiting on slot 1 for seq 7 offset 6 (6036 ms; mine recorded to 12)
```

Each had produced its own inputs and received none of the other's — a delivery
failure, not a divergence. The cause was upstream, and visible by counting brackets:

| | pre-gen | post-gen |
|---|---|---|
| shim era (log 42) | 18 | 18 |
| hosted (log 44) | 14 | **4** |

**Our `ON.POST_LEVEL_GENERATION` handler stopped firing after the first floor.** That
is where the per-floor seed is captured, so `levelseed` was never published — six
`no host seed yet for ordinal N` lines in the hosted logs against **zero** in the shim
era — and the reliable ordered stream head-of-line stalled behind the missing event
until inputs stopped flowing entirely.

Why: under Playlunky a script can only clear its own callbacks, because **a script is
the unit of ownership**. Hosting dissolves that. 2.5 calls `clear_callback()` in a
dozen places (`helpers2.lua:50,287,611`, `cobraLib.lua:37`, hook files) and clears its
recorded ids from `Hooks.unhookAll()` on **every floor** — and those calls now land in
our callback list.

The host already mediates registration, so it now mediates teardown: the sandbox
records which ids the mod registered and refuses the rest, counting them into the
report. A bare `clear_callback()` still passes through, because it means "the callback
currently running" and the only callbacks running the mod's code are the mod's own.

This is the first thing to go wrong that is *inherent* to hosting rather than
incidental, and it will not be the last: sharing a script means sharing everything
Playlunky scopes per script. Options, saves and callback ids are three so far.

`tests/test_mod_host.py` grew five tests for the boundary, including the exact bug.

---

## 2.0.0-dev1

Spikes 1-3 all passed, and the determinism core is ported.

### Spike 3: it runs
From the log of the boot that worked, with 2.5 disabled in `load_order.txt`:

```
Playlunky :: Mod fyi.spelunky-25-2 registered as a script mod ...   (0 occurrences)
[fyi.modded-online-loader]: [ModdedOnline] mod host: LOADED
    | 633 modules, 633 chunks, 214 registrations, 8 unknown globals
```

Playlunky never loaded 2.5; Modded Online did, in its own Lua state, and the game came
up with 2.5's worlds, art and custom entities. **Nothing was written to any file on
disk.** 633 modules rather than the headless spike's 56, because the real game runs
`game:init()` -> `Hooks.runHooks`, which pulls in every per-world hook module.

### `src/determinism.lua`
The injected payload's guarantees, lifted into the host and made mod-agnostic. The
universal core applies to every hosted mod; per-mod behaviour is an adapter that
feature-detects, so a mod nobody has tested still gets the full core rather than
nothing.

Two things changed shape in the move, and both had to:

* **The mod gets its own generator.** Under the payload each pack had its own Lua
  state, so reseeding was contained. Hosting puts the mod in *our* state, where
  `math.randomseed` reaches the generator `netCore.lua:183` seeds from the wall clock
  to build a client id. Each hosted mod now gets a private xorshift64\*, which is also
  identical across Lua builds — Lua's own generator is not.
* **Ordered `pairs` is on by default.** The payload enabled it only for mods it had
  already watched desync. `orderedPairs = false` is there for a mod that measurably
  cannot afford it.

Callback ordering stopped being a problem rather than being solved: the payload had to
be *prepended* to the mod's file to register ahead of it, which is where v25's
nil-callback bug came from. Inside our own state we simply register first.

### Tests
`tests/test_determinism.py`, 27 tests, written to fail the way the original desyncs
failed. One earned its place immediately: a bucket test caught that masking the
generator state to 63 bits cost the top bit of every output, so `random()` returned
only `[0, 0.5)` — half the range never appeared. Two more assertions in that file were
vacuously true (`is not` between two `lupa` evals compares wrappers, not Lua values)
and now compare inside Lua.

215 tests total.

### The hole hosting opened in the compatibility check
`netCore` built the mod-compatibility signature by walking `load_order.txt`. Hosting a
mod requires that mod to be **disabled** there — that is what stops Playlunky loading
it a second time — so the mod actually being run became invisible to the check whose
entire job is proving both machines run the same mods. Two players on different builds
of 2.5 would have matched, played, and desynced for a reason with nothing to do with
the loader.

Fixed with one shared definition, `Network.syncedScriptPacks()` — enabled script packs
plus hosted ones — used by the signature, by `allPackOptions`, by `optionSync` and by
the desync-log header. All four are asking the same question: what code is *running*.

A hosted pack is tagged `hosted` where the shim version would go, so a machine running
a mod inside our state and a machine letting Playlunky run it with an injected payload
are not treated as compatible. They are not the same execution model. And only a
*successful* host is recorded: if hosting failed here and worked there, the signatures
should differ, because one machine is running that mod and the other is not.

`tests/test_hosted_signature.py`, 10 tests, including the bug itself stated as a test.

### Not done
The **2.5 adapter** — world mailbox, `resetGame` equaliser, world-state capture — is
not ported. Those fixed the last two desyncs before this fork, so a networked run
today would regress to them. And no two-machine run has been attempted, which is the
only test that actually matters.

---

## 2.0.0-dev0

**Fork point.** Copied from `fyi.modded-online` at 1.0.22 / determinism shim v28.
Disabled in `load_order.txt`; the shipping mod is untouched and still the one that
runs.

The goal of this build is to delete `src/shimInjector.lua` — 8,758 lines that prepend
a determinism payload into other packs' `main.lua` on disk, with 27 archived payload
versions kept so an old block can be stripped by exact text on upgrade. Editing
someone else's mod is the design flaw; the payload's *contents* are correct and
field-proven and get carried over.

Instead: read the content mod's Lua and run it in our own Lua state, against an
`_ENV` we build. No file on disk is modified. This is the Forge/Fabric arrangement —
transform at load, never touch the artifact.

### In this commit
* `LOADER.md` — the brief: why, the four facts it rests on (each verified against this
  install, not assumed), the spike plan, what must not regress, and the open questions.
* `src/modHost.lua` — Spike 1. Loads a pack's module graph into a sandbox and reports
  what it loaded, what it tried to register, and which globals it asked for that
  neither we nor the engine had. That last list is the answer the spike exists for:
  it is exactly the set of Playlunky per-pack APIs still to emulate.
* Inert by default. Every registration API is a recorder, so hosting a mod cannot
  reach the engine — which is what makes running the spike safe in a live game.
* `tests/test_mod_host.py` — 14 tests: global isolation both ways, engine
  pass-through, import caching, cycle termination, a missing module skipped and named
  rather than fatal, errors that carry the mod's own file and line, and a check that
  nothing here runs by itself.

### Spike 1 result
`tools/spike1.py` runs the host from the command line — seconds instead of a game
boot — with `_G` seeded from the Overlunky API definitions 2.5 already bundles, so a
global reported missing is genuinely missing. Against `fyi.spelunky-25-2`:

```
stripped a Modded Online payload [ModdedOnline-DeterminismShim-v28] from main.lua
mod host: LOADED | 56 modules, 56 chunks, 24 registrations, 5 unknown globals
skipped: none
```

It reaches `game:init()` and loads `src/hooks/_HOOKS` and `src/items/_ITEMS`. All five
unknowns are 2.5's own read-then-default idiom, verified in its source rather than
assumed — `src/logging.lua:4` does `_G.sp25DebugLogging = _G.sp25DebugLogging or false`
and `src/game.lua:4-7` does `X = X or SafeImport(...)` for the other three. The first
read of each is nil **by design**, and for the game.lua ones that read is what triggers
the import that defines it. Nothing is missing.

**The approach holds.** A total conversion's whole module graph loads inside our Lua
state, in a sandbox, with nothing touched on disk.

Two things the first run got wrong, both found by reading its output sceptically
rather than by anything failing:

* **It was measuring the mod plus our own payload.** `fyi.spelunky-25-2/main.lua` line
  1 is `[ModdedOnline-DeterminismShim-v28]`; 2.5's own `meta` does not start until line
  1118. So 14 of the 38 registrations were ours, and the missing global `is_liquid_at`
  was our payload asking for it, not 2.5. The tool now strips any known payload by
  exact text before hosting — the same archives `shimInjector.lua` keeps for its own
  upgrade path — and says which version it removed.
* **The engine-API extractor required ALL-CAPS names**, so `Color = {}` and every other
  mixed-case class was reported as a global the host had failed to provide. It now also
  reads annotation-only `--- @class` declarations: 86 enums became 611.

A measurement tool that is quietly wrong is worse than none, because its output looks
like a finding. `tests/test_spike1.py` pins both.

And: a harness gap and a hosting gap look identical from outside. With `get_local_state()` stubbed to nil the report read "30
modules, no errors" — because 2.5's first act is `Sp25GameClass:construct()` ->
`resetGame()` -> `get_local_state().screen`, and 2.5 wraps its own startup in a
`SafeCall` that swallows the failure. The tool now stubs it properly and says what the
mod itself printed.

### Not done yet
Assets. Disabling a mod to stop its Lua also unmounts its `Data/`, so Spike 2 is an
assets-only twin pack of directory junctions. Five *enabled* packs on this install
already have no `main.lua` at all, so the shape is known to work.

---

## 1.0.22

Server unchanged (**1.0.9**). Determinism shim **v28**. No behaviour changes — this
release is entirely about the lag and stutter, and every change either removes an
allocation, removes a syscall, or removes work whose result was thrown away.

### The stutter was the crash trace, and it was armed
`mo_trace.on` was still sitting in the mod folder from the 1-4 crash hunt. That file
turns on per-frame crash tracing: 13 callbacks × enter + exit = **26 marked calls per
frame**, each one a `string.format`, a 180-byte pad allocation, a seek, a write and a
**forced flush**. Twelve of those run on GUI frames, which the code itself notes are
uncapped on borderless fullscreen. At 144 Hz that is ~2,500 forced writes a second
into a Defender-monitored path.

Deleted. Beyond that:

* the trace now **disarms itself when a run ends**. It was armed in `init()` and
  never cleared, so after one session the GUI-frame marks — registered at load and
  never removed — kept writing on the main menu, which is exactly where the frame
  rate is uncapped.
* the pad is built once instead of per mark, the `pcall` body is a named function
  instead of a closure, and the newline is a second write argument instead of a
  second string.
* the flush stays. Lua buffers in userspace, and a native crash takes the process
  down with that buffer unwritten — which is the one thing this file exists to
  prevent.

### The floor-entry hitch: ~4000 lines of entity dump per floor
The per-floor log was **98.9% of the file** — 1.6 MB and 30,000 lines for a nine-floor
session, 17,612 of them `FLOOR_BORDERTILE`. Producing it swept every entity a
*second* time (the digest had just swept them), allocated a table per entity, sorted
~4000 of them through a Lua comparator, formatted ~4000 strings and wrote ~190 KB —
inside the frame the floor engaged on.

The full entity list is now **opt-in via `mo_dump.on`**, documented in the README.
What stays by default is what detection and diagnosis actually need: the digest, the
run state that gates generation, every player's kit, and the per-type histogram —
and the histogram is now built from the tally the digest sweep already makes, so the
second sweep is gone entirely. The logger performs **zero** entity sweeps of its own.

### `SafeCall`: three heap objects per call, ~37 calls per frame
`SafeCall` wraps every per-frame callback in the mod. It allocated an `args` table, a
forwarding closure and a `table.pack` result on every call — and all but three call
sites pass no arguments at all. That is ~6,600 allocations a second of pure
bookkeeping, and GC churn is what microstutter is made of.

Zero-argument calls now go straight to `xpcall(fn, handler)` with the handler hoisted
to a file-level local. Measured over 400,000 calls: **289 ms and 27 KB allocated
before, 45 ms and 0 KB after.** The argument path is untouched, the traceback is
still taken at the frame that raised (verified — the report keeps its stack), and
error reporting still fires once then rate-limits.

### Per-frame allocations elsewhere
* **`get_frame` / `get_ms`** (shim v28) — memoized per *simulated* frame. 2.5 calls
  these from per-entity update paths, so they ran once per live custom entity per
  frame, each time paying a `pcall` and a `get_local_state()` crossing to read a
  number that cannot change within a frame. 400 clock calls in one frame now cost
  **one** engine read. The cache is dropped on `ON.GAMEFRAME` and at the three load
  events, so the restart-carries-forward behaviour is observed exactly where it was —
  `tests/test_shim_clock.py` drives the memoized clock and the pre-cache logic
  through a run, a restart and a second run and asserts they agree frame for frame.
* **the shim's PRNG anchor** — `pcall(prng.get_pair, prng, c)` instead of
  `pcall(function() ... end)`: 21 closures per anchored hook, gone. Same calls, same
  values, same order.
* **the shim's per-frame reseed** — one named function and one `ON.GAMEFRAME`
  registration instead of two callbacks and a fresh closure every frame. The counter
  is still bumped before the seed is taken from it.
* **the leaked-entity sweep** — `pcall(readEntityX, e)` instead of a closure per
  entity, several hundred of them twice a second.
* **the JSON encoder** — a plain string now skips the escape `gsub` entirely. Input
  packets go out every frame plus a resend every 40 ms, and every key in the wire
  protocol is one or two letters, so this ran a closure-driven scan hundreds of times
  a second to change nothing. Verified byte-identical over 4000 fuzzed strings.
* **`netCore.tick`** — the resend list is only built and sorted when something is
  actually pending, instead of allocating and sorting every GUI frame to find out it
  is not. The ascending-cseq order inside is untouched; the server stalls without it.
* **name tags** — the measured text width is cached per name string instead of
  re-measured for every remote player on every display frame.
* **the in-run status line** — rebuilt only when the room, player count, ping or the
  hide-room-code toggle changes, rather than formatted at display rate.
* **the typing notice** and the two per-frame state probes (`readOnLevel`,
  `readQuestResetState`) — closures replaced with named functions; the protected
  reads stay inside the protected call, so a bad frame is still skipped silently
  rather than logged.

### Deliberately not touched
`moOrderedPairs` and the per-tile liquid scan are the two genuinely expensive things
the shim can install, and both are gated off for Spelunky 2.5. They are also the
determinism guarantee itself, so making them cheaper means changing iteration order
or a spawn predicate. Likewise the input-transformation body, the fixed 1..4
injection order, the checksum fold order, the resend cadence, the sweep's 30-frame
cadence and sorted destroy order, and `main.lua`'s registration position all stay
exactly as they are.

---

## 1.0.21

Server unchanged (**1.0.9**). Determinism shim **v27**.

### A folded-in player now gets the party's world
This is the desync from log 42: slot 1 left after 1-4, slot 2 played on and walked
into the exit door, slot 1 was folded back in on the same frame. 2-1 generated from
one seed with identical `gen[pre]` on both machines and `gen[post]` differing on four
PRNG streams.

2.5 advances its world **only** when a door is taken (`DoorLib.setupDoor` ->
`SetPostEnter` -> `onSp25WorldTransition`). A player warped into a run in progress
never takes one, so their copy stays on the world they left while the party's has
moved on. `newLevelHooks` then restores the entity db, drops every hook and installs
the set for `self.sp25World` — so the two machines build the same floor with
different world hooks. Hence 1-1's music on 2-1.

It cannot be worked out locally. `Themes.getThemeForSp25World` is many-to-one, so
2.5's own table does not invert: several custom worlds share one engine theme inside
a tier. The joiner has to be **told**, by the machine that took the door.

Playlunky gives two packs no channel — no `package`, no `io` for a mod that is not
`unsafe`, and `user_data` belongs to the script that wrote it. Engine state is the one
thing both Lua states can see, so four bytes of it carry the handoff:

```
state.arena.player_lives  [1] tag  0xA5 "the world I hold" / 0x5A "adopt this one"
                          [2] index into the SORTED list of world ids
                          [3] 2.5's own world counter
                          [4] (index + counter * 31) % 256   guard byte
```

`player_lives` is arena-match scratch: lives left in a deathmatch. It means nothing
during an adventure run, an arena match rewrites it on start, and nothing persists
it. The ids are numbered from a **sorted** list, because `pairs` order is not stable
across Lua states — that is what desynced randomizer.

The route: the shim publishes 2.5's world at every stage of a floor; our snapshot
carries the two bytes host-to-joiner beside the level count and Kali state it already
sends; every machine writes the request at `PRE_LOAD_SCREEN`, which is ahead of the
shim's `ON.LOADING` read, so an adopted world is in place before the floor is themed.
A machine already standing there adopts nothing and logs nothing. Requests are
consumed on read, so a value is never adopted twice, and the guard byte keeps foreign
numbers in those four bytes from being read as a handoff.

This is the first thing that writes 2.5's route directly, and the rule around it
changed rather than disappeared: the value must come from another machine, and
`onSp25WorldTransition` is never called (it would advance the counter, and we are
copying one). Pinned by `test_content_world_state.py`.

**Known gap:** 2.5 also makes one-per-run choices from `prng` draws — the Summit
chapel level is picked once and stored in `globalState`. A joiner never made that
draw, so a rejoin into Summit can still diverge. Four bytes cannot carry that, and it
needs its own answer.

Covered by `tests/test_world_mailbox.py` (15 tests), including the two halves
agreeing on the byte layout — they live in different files and different Lua states,
and nothing but that test couples them.

---

## 1.0.20

Server unchanged (**1.0.9**). Determinism shim **v26**.

### The boot error, and why 1.0.19's fix never actually ran
1.0.19 registered its world-capture callback forty lines above the `local function`
that defines it. The name therefore resolved as a global, `set_callback` was handed
`nil`, Playlunky accepted it, and the first time it fired it raised:

```
Mod: fyi.spelunky-25-2
Error: attempt to call a nil value
stack traceback:
```

The empty traceback is the tell — the call comes from the host, not from Lua.

The same line is why the run still desynced. With the capture never installed,
nothing ever held 2.5's game object, so the reset built on top of it returned early
every single time. The 1.0.19 fix has not yet run once on a real machine.

Fixed by registering below the declarations. `tests/test_shim_boot.py` now executes
every payload the way Playlunky does — in a stub environment with **no** catch-all
`__index`, so a name that has fallen out of scope comes back `nil` exactly as it
does in the game — and asserts nothing but functions reach `set_callback`. v24 and
v25 are kept verbatim and pinned as *still reproducing* the fault: an archive is
stripped from an installed pack by exact text, so editing one would leave the broken
copy in place forever.

### What the 1.0.19 desync logs actually show
Not a fresh-run problem. Reading the two logs side by side:

* both machines generate 1-1 through 1-4 byte-identically
* slot 1 leaves the run after 1-4; slot 2 is promoted world host and plays on alone
  for about seventy seconds, including two layer travels
* slot 1 rejoins at the exact moment slot 2 walks into the 1-4 exit door
* 2-1 `gen[pre]` matches on both machines — same seed, same ten PRNG streams
* 2-1 `gen[post]` differs on streams 0, 2, 5 and 8

So generation itself diverged, on the first floor of a new world, right after a
mid-run fold-in. Slot 2 reached Jungle **through the door**, which is the only thing
that advances 2.5's world. Slot 1 was **warped** in, so its 2.5 was still on the
world it left. Two different sets of world hooks, one seed, different spawns.

This is the mid-run case, and it is still open. The new-run reset cannot help here:
the run seed does not change on a fold-in, which is correct — resetting a joiner to
Dwelling while the party stands in Jungle trades one wrong state for another.

---

## 1.0.19

Server unchanged (**1.0.9**). Determinism shim **v25**.

### The desync that had nothing to do with rejoining
Reported case: one player boots the game and opens a room; the other plays a bit of
singleplayer, returns to the main menu, then joins. The second player desyncs. No
one left, no one rejoined.

Spelunky 2.5 builds **one** game object per launch — its `main.lua` calls
`Sp25GameClass:construct()` once — and that object holds the current world, the
hooks installed for it and the entity-DB tuning. Its resets hang off `ON.RESET`,
`ON.CAMP`, death, and a `QUEST_FLAGS.RESET` seen at `PRE_LOAD_SCREEN`. A machine
that Modded Online **warps** into a run gets none of those. So the player who had
already played that launch started the shared run still carrying the previous run's
world, hooks and tuning, and generated a different floor from the same seed than
the player who had just booted.

This is the same leak as the known singleplayer bug where **textures are wrong
after going to the title and starting another run** — `resetGame()` is what puts
those back, and nothing was calling it.

The fix uses the handle 1.0.18 exposed: on the new-run signal every machine sees on
the same lockstep frame (the adventure seed's first value changing), the shim calls
2.5's **own** `resetGame()`. It runs on every machine, not just the stale one — an
equaliser that runs in one place only moves the difference somewhere else.

That signal is already where two other mods' carried-over run plans get cleared
(randomizer's `level_order`, the HD mod's `POSTTILE_STARTBOOL`). 2.5's game object
is the third instance of the same bug, so the repair sits with them.

Nothing is written to 2.5's route by hand, and mid-run realignment is still not
attempted — a rejoiner folded into floor 3 is a different problem, since 2.5's
custom worlds do not map one-to-one onto engine worlds. The per-floor log line now
carries `resets=N` so two machines' logs diff cleanly.

Covered by `tests/test_content_world_state.py` (16 tests), including the equaliser
property, a reset that raises, and a mod with no `resetGame` at all.

---

## 1.0.18

Server unchanged (**1.0.9**).

### Reading 2.5's world state: third attempt, and the first that can work
The v23 probe reported, out loud, why the previous two attempts found nothing:

```
NOT FOUND | package=false loaded=nil modules=0 keys=[] Sp25GameClass=true GameLib=true
```

Playlunky gives a pack **no `package` table at all**, so looking 2.5's modules up
in a registry was never going to work — v22 and v23 were both built on a premise
that does not hold here. The same line confirmed what does: `Sp25GameClass` is a
global.

Every 2.5 game instance is `setmetatable({}, gameClass)`, so the class is the
`__index` of the live object. The shim (now **v24**) wraps `newLevelHooks` on that
global class — called once per floor from 2.5's own PRE_LEVEL_GENERATION — and the
`self` it receives *is* the instance. No edit to the mod, no `debug` tricks, and
the wrapped method still runs normally. The report moved to
POST_LEVEL_GENERATION so the first floor of a run is covered too.

Still read-only, for the same reason as before: 2.5's custom worlds do not map
one-to-one onto engine worlds, so rewriting its route could do more damage than a
stale one.

### Why this matters beyond rejoining
2.5 carries state across runs within a game launch — the known "textures are wrong
after exiting to the title and starting another run" bug is the visible symptom.
That means **any** two machines whose 2.5 history differs can generate different
worlds from the same seed: a player who played singleplayer before joining is the
same failure as a player who left and rejoined. This handle is what makes that
state comparable between two captures for the first time.

Covered by `tests/test_content_world_state.py`.

---

## 1.0.17

Server unchanged (**1.0.9**).

### The world-state probe looked in one place and then said nothing
v22 read Spelunky 2.5's world state from a hard-coded `package.loaded` key. On a
real run that came back empty and the probe returned quietly, so a whole session
produced no line at all — and a silent miss is indistinguishable from "this mod
keeps no such state". That is the same failure shape that has cost several rounds
here, and it was mine again.

Discovery (shim **v23**) no longer depends on the key. Playlunky may cache a
pack's modules under whatever name it likes, so the probe searches for the SHAPE
instead: a table carrying both `sp25World` and `spelunky2World`, either directly or
one level down under `game`, which is where 2.5 publishes it. It reports where it
found it, and if it finds nothing it now says so **out loud, once**, listing what
it could see — whether `package` exists, how many modules are cached, a sample of
their keys, and whether 2.5's globals are present.

So the next run either prints the world state or prints exactly why it cannot.

Covered by `tests/test_content_world_state.py`.

---

## 1.0.16

Server unchanged (**1.0.9**).

### Spelunky 2.5's own world state is now visible
The rejoin desync comes from state Modded Online could not see. 2.5 keeps its own
idea of which world the run is in, advances it **only when a door is taken**, and
resets it to Dwelling in `resetGame()`. A player folded back into a run is warped
in rather than walking through a door, so their copy stays where the reset left
it: hence 1-1 music on a later floor, and generation decisions that diverge from
the party's from that floor on. Everything we transfer — `level_count`, the aggro
and kali counters, the quest and presence flags — is engine-side and was already
correct.

It turns out to be reachable without editing 2.5 at all. Its `SafeImport` uses
`require`, so every module is cached in `package.loaded`, and 2.5 itself hands the
live game instance to one of them (`CrashDiagnostics.setGame`). The determinism
shim (now **v22**) already runs inside that same Lua state, so it can read it.

Each floor now logs one line to the Playlunky log:

```
[ModdedOnline] content world state: sp25=4 s2world=3 route=2->4 | engine w3-1 th2 lc=6
```

Compare it between two machines and the divergence is explicit rather than
inferred — the rejoiner will show the mod's world counter back at zero while the
engine is several worlds along.

**Deliberately read-only.** Realigning it means choosing the right sp25 world for
an engine world and theme, and 2.5's custom worlds do not map onto those one to
one — two different sp25 worlds both present as a Jungle-themed engine world. A
write there could corrupt the route worse than leaving it stale. This report is
what a correct realignment needs first, and it costs nothing for a mod that keeps
no such state.

Covered by `tests/test_content_world_state.py`.

---

## 1.0.15

Server build **1.0.9** — copy `server/server.py` and **restart the server
process**.

### "server-side fixes are NOT active" was crying wolf
The mod warns when the server it is talking to is not the build it shipped with,
and the constant behind that check had fallen three bumps behind: the server went
1.0.5 -> 1.0.8 while the mod went on expecting 1.0.5. So a correctly updated
server was reported as out of date, which is precisely the opposite of what the
warning is for, and sends you hunting a deployment problem that isn't there.

Both constants are now checked against each other by `tests/test_version_sync.py`,
so they cannot drift apart again — along with the changelog, which must lead with
the version `main.lua` claims.

### Instant restart was refused after the host left
The restart request was gated on the *lowest occupied slot* rather than on whoever
is actually running the run — the same fault as the fold-in gate fixed in 1.0.12.
A departed player keeps their slot, and a rejoining one reclaims it, so that check
named someone who might not be playing at all and the peer really running the game
had its restart refused with `not_host`. Captured in a log as exactly that.

While a run is in progress the run host drives restarts; outside one, the lobby
host does, as before.

---

## 1.0.14

Server build **1.0.8** — copy `server/server.py` and **restart the server
process**.

### Rejoining no longer hands your kit back
A departed player's spelunker is stood still rather than removed, so the host's
snapshot of it still held the full kit they walked away with — and folding them
back in handed it straight back, which let a player bank consumables by leaving
and rejoining. A rejoiner now comes in with **no bombs and no ropes**, keeping the
health they left with (the idle body already holds it).

The server names the folded-in slots in the `run_start`, and the edit is applied
to that snapshot before it is written, so every machine makes the identical change
to the identical payload. It cannot be decided locally: the returning player's own
machine cleared its departed-player state when its run ended, so it no longer
knows it was the one who left.

Covered by `tests/test_rejoin_kit.py`.

---

## 1.0.13

Server build **1.0.7** — copy `server/server.py` and **restart the server
process**.

### Leaving the run is not leaving the room
1.0.12 handed the run host on when a player was dropped from the ROOM, but the
path a player actually takes when they "leave the game" is *End Adventure*: it
leaves the RUN and stays in the ROOM, so the drop never happens and the promotion
never fired. The room went on naming a run host that had stopped playing, so the
peer still simulating had its fold-in request rejected for not being the run host,
and the rejoining player stayed in the lobby — the same symptom, one layer down.

Ending your adventure now hands the role on, and "in the run" excludes anyone who
has left it, not just a late-joiner. Readying up to rejoin no longer makes you the
run host either: the peer driving the run keeps the role until the fold-in
actually happens.

### The header counted players who had left
`MODDED ONLINE  room XXXX  2 players` still said 2 after one player left. A
departed player keeps their slot in the roster on purpose — their spelunker is
stood still rather than removed, which is what keeps the simulation
deterministic — but the header was counting the roster instead of who is actually
playing. It now counts the latter.

Their spelunker and its loot row still appear on the transition screen. That is
the same deliberate design: removing a player mid-run would fork the simulation.

Covered by `tests/test_run_host_tracking.py`.

---

## 1.0.12

Server build **1.0.6** — you must copy the new `server/server.py` and **restart
the server process**; this release's fix is server-side.

### A host could leave but never rejoin
Folding a returning player in is driven by the run host, and the server decided
who that was with `room.host()` — "lowest occupied slot". Those are not the same
thing, and the gap is the whole bug:

1. player 1 (slot 1) leaves; player 2 carries the run on
2. player 1 comes back and is handed slot 1 again, because it is free
3. `room.host()` is therefore player 1 — the player still *waiting* to be folded in
4. player 2, which really is driving the run, sends its `joinfloor` request
5. the server sees `client is not room.host()` and drops it, silently
6. player 2 goes through the door alone, and player 1 stays in the lobby for good

It only ever bit the host, because only the host's slot is low enough to reclaim
the role on the way back in — which is why a peer leaving and rejoining always
worked.

The room now tracks `run_host_slot` separately from the lobby host, promotes it to
the lowest slot still *playing* when its holder leaves, and refuses to count a
late-joiner as the run host however low its slot. That mirrors the client's
`Network.runHostSlot` exactly, so the two halves finally agree on who is driving.
The server logs the handoff and logs any `joinfloor` it ignores, rather than
discarding it without a word.

Covered by `tests/test_run_host_tracking.py`.

---

## 1.0.11

### Rejoining mid-run never put you back in the game
A returning player is folded in by the world host, but only after the server has
been told they are **ready** — and that announcement could never happen for them.

It ran in one place only: the screen-change handler, behind
`phase == LOBBY and screen == CAMP`. A player leaving mid-run satisfies those in
the wrong order. `leaveRun` drops the phase to IDLE *first*, and the warp back to
the camp happens while it is still IDLE, so that screen change is skipped. By the
time they re-enter the room the phase becomes LOBBY while they are **already
standing in the camp**, and no further screen change ever comes. So readiness was
never announced, the server never emitted `join_pending`, the host was never told
to fold them in, and they sat in the camp indefinitely.

Announcing is now driven by a poll as well, so being in the camp and in a lobby is
enough on its own, whichever order those became true. The desync log records the
announcement, which previously left no trace at all.

Covered by `tests/test_lobby_ready.py`.

---

## 1.0.10

### The host could leave but never rejoin
A player who left and came back was folded into the run by the **world host** —
the one machine whose simulation is authoritative. That role is picked once, at
run start, as the lowest slot in the roster, and it was never moved again. So
when the player holding it left, every remaining machine went on pointing at a
slot that was no longer in the game and `isWorldHost()` was false *everywhere*.

Everything only the world host does then quietly stopped — publishing the
authoritative world and seed, and folding a late joiner in, which returns at its
first line for anyone who is not the world host. That is why the same rejoin
worked one way round and not the other: with a non-host gone the host was still
there to pull them back in, and with the host gone nobody was, so the returning
player sat in the lobby forever.

The role now passes to the lowest slot still playing, on the ordered
`player_left` event, so every machine agrees on the new host at the same point.
The desync log records the handoff.

Covered by `tests/test_world_host_handoff.py`.

---

## 1.0.9

### Rejoining left the whole party laggy
Not framerate — input lag, and it stayed for the rest of the run.

The lockstep input delay is sized from the two worst pings in the room, and sized
**once**, at run start. A rejoin is a run start. The catch is how a ping is
measured: the client stamps a request and times the reply in Lua, which only
means "network round trip" if our frame loop kept running throughout — and while
a level generates the game runs no script at all. A rejoin *is* a level load, so
the reply spanned it and the client reported a second or more of loading as its
ping. That pinned the room at the 20-frame ceiling (~333 ms), for everyone,
until the run ended.

The client now discards any sample whose window contains a stall, keeping the
previous value instead: reporting nothing new is better than telling the server a
link is a second slow when it isn't. The server deliberately still **caps** a
genuinely awful connection rather than ignoring it — under-sizing the delay for a
real 2 s link stalls the lockstep constantly, which is worse than input lag.

The desync-log header now records `inputdelay=`, which appeared nowhere before,
so "it went laggy after X" can be confirmed from a capture instead of inferred.

Covered by `tests/test_ping_sampling.py`.

---

## 1.0.8

### Rejoining after you leave
Leaving a run hides your spelunker rather than removing it — that is deliberate,
because deleting a player mid-run would fork the simulation. But the hiding was a
one-way door: `INVISIBLE`, `PASSES_THROUGH_EVERYTHING` and `NO_GRAVITY` were set
on the entity, and every path that could have cleared them bails the moment
nobody is marked as gone. So the flags outlived the departure. Coming back — to
the run in progress or to a fresh one — left you invisible, weightless and
falling through the floor, with nobody else able to see you either.

There is no `player_joined` event; a returning player always arrives on a
`run_start`, which clears the departed list wholesale, and that is precisely when
the last thing holding the undo information disappeared. The mod now remembers
which spelunkers it hid and gives them their bodies back once their slot is no
longer departed. It only ever clears the three flags it set itself, so a player
made invisible or weightless by another mod, or by an item, is left alone.

### Leftover HUD rows
A departed player's co-op HUD row was blanked by setting `opacity`, which the API
documents as controlling the row's *background* — not its contents. Their hearts,
bombs and ropes kept drawing over an empty slot. The row is now emptied properly,
and handed back intact when that player returns: the inventory slot is switched
off on departure and the engine never switches it back on by itself, so a
returning player previously had no inventory row at all.

Covered by `tests/test_player_return.py`.

---

## 1.0.7

Supersedes the previous public release, **1.0.46**.

**Everyone in a lobby must update together**, and if you run your own server you
must copy the new `server/server.py` **and restart the server process** — editing
the file does nothing to an already-running server. The mod now tells you in-game
if the server you're on is behind what it needs, and `py server/server_version.py`
reports any server's build from the command line.

The server build for this release is **1.0.5**; the mod tracks that separately
from its own version, so client-only releases no longer ask you to re-upload a
server that is already correct.

---

## Major fixes

### Mod settings are now synced from the host
Mod options feed level generation — the HD mod's own generator reads its settings
to pick room pools — so two players with the same mods and the same seed but
**different settings built different worlds**. A capture showed exactly that:
identical level seed on 1-2, but 427 vs 495 floor tiles, different ladders, an
altar on one machine and not the other, and a player who then fell out of a world
that only existed on one side. The seed distribution was flawless; the settings
weren't.

Everyone in a room now borrows the **host's** mod settings for as long as they're
in it, the same way the pet style already worked. You no longer have to hunt
through forty toggles to find the one that differs, and people who like different
settings can still play together.

**Your own settings and progress are never changed.** Modded Online does not
write any mod's save file at all — that file holds journal progress, unlocks and
tutorial flags as well as options, and nothing here touches it. Your values are
put back in memory *before* each mod saves, so a mod only ever writes its own
settings out, even mid-run; they're restored the moment you leave the room, and a
copy is written to `Mods/Packs/mo_options_backup.txt` before a single value is
changed. If that backup can't be written, nothing is overridden at all.

Settings that can't affect the world — window positions, the dev panel, overlay
toggles — are left alone on both sides.

### Jungle floors desynced from the engine's multithreaded water
Spelunky 2 simulates liquid across worker threads, so two machines two frames
into a level do **not** agree on the exact tiles at a waterline. That would be
harmless if mods only drew water — but the HD mod makes *spawn decisions* from
it, at `ON.LEVEL`, in the form:

```lua
if validlib.is_valid_lillypad_spawn(x, y, l) and prng:random_chance(7, LEVEL_DECO) then
```

Lua's `and` short-circuits, so the roll only happens when the liquid test passes.
**One tile of disagreement anywhere along a shoreline changes how many times the
shared PRNG is drawn**, and every draw after it lands somewhere else — for the
rest of the floor, and into the next one.

A capture showed it exactly: identical seed, identical options, all ten PRNG
streams identical at both `gen[pre]` *and* `gen[post]`, and then 16 vs 9
anchovies, 39 vs 38 lilypads and 2 vs 3 frogs at `ON.LEVEL` — after which every
later Jungle floor differed, while every Dwelling and Ice Caves floor matched
byte for byte. That pass returns immediately unless the theme is Jungle, which is
why only 2-x broke.

The determinism shim (now **v21**) answers `is_liquid_at` during a mod's
`ON.LEVEL` callbacks from a snapshot taken at `POST_LEVEL_GENERATION`, where zero
physics updates have run and the water is a pure function of the shared seed and
layout. Gameplay liquid checks — piranhas, drowning, bomb-displaced water — go
straight through to the engine as before, dry levels keep the engine's answer
untouched, and only mods that generate their own levels are affected, so Spelunky
2.5 is unchanged.

### Online runs are now marked as SEEDED, which they are
The server hands out the adventure seed and every machine generates from it — but
the engine was never told, so `state.quest_flags` still said "adventure run" and
mods took the branch meant for a solo player building up their own save file.

The HD mod does exactly that, in the one place it reads the flag. On an unseeded
run it picks a **character unlock** for the floor, and that choice reads how many
HD characters *this* player has unlocked, then draws from the level-generation
PRNG to pick one. Two players with different unlocks therefore took different
branches **and consumed a different number of generation draws**, so everything
drawn afterwards landed somewhere else: same seed, same mods, same settings, same
PRNG going in — completely different level. It's gated on `world == unlocked + 1`
plus a per-world theme, which makes the *first eligible floor of each world* the
one that breaks. Two separate captures desynced on exactly those floors: **1-2**
in Dwelling and **2-1** in Jungle.

Setting the flag costs nothing — no save file is read or written, in memory or on
disk, so nobody's progress can move. It also stops a networked run from
*recording* progress, which keeps two players' saves from drifting further apart
the longer they play together, and any other mod that respects the flag
(Randomizer 2.0 anchors itself on it) becomes deterministic for free. The flag is
set at the two lockstep-identical points every machine passes before a floor is
built, and handed back the moment the run ends, so solo play is unchanged.

The desync log now records `seeded=` beside the other generation inputs.

### The HD mod generated different worlds from the same seed
Two players with identical mods, identical settings, identical seeds and
identical PRNG state going into 2-1 still got completely different Jungle
floors — different rooms, different enemies, different shop, different spawn
points. Everything Modded Online controls matched; the divergence was inside the
HD mod's own Lua generator, which branched on state of its own. Two causes, both
fixed in the injected determinism shim (now **v20**):

- **Deterministic table iteration for mods that generate their own levels.** Lua
  seeds its string hash per process, so `pairs` over string keys walks a
  different order on every machine and every launch — a coin flip, every floor,
  that no amount of seed agreement can fix. Ordered iteration existed already but
  was welded to the same switch as the PRNG anchors, and those anchors are what
  once broke Spelunky 2.5's 1-4, so the whole package stayed off for every mod
  without a `level_order` global. The two are separate switches now: the HD mod
  gets ordered iteration, Spelunky 2.5 is left on precisely the behaviour it has
  been playing on.

- **The HD mod's run plan survived an instant restart on everyone but the
  presser.** It keeps its own plan of the run — which level each *feeling* loads
  on (tiki village, hive, restless, rushing water, the vault, the black market
  entrance), whether the worm has been visited — and only rebuilds it on
  `ON.RESET`, which the machine that pressed instant restart receives and a peer
  warped by the synchronised restart does not. Peers carried the dead run's plan
  into the new one. It's now cleared on the new-run signal every machine agrees
  on, exactly as a randomizer's `level_order` already was.

The desync log also samples **all ten PRNG streams** at each floor's generation
instead of three. The three it sampled were not the one the HD mod names when it
draws, so a capture could show "inputs matched" while the stream that mattered
had already diverged.

### "Mods don't match the room" now says what doesn't match
The rejection used to print one opaque digest — *"host runs: 1 scripts/199
files/19f26e1d"* — which told you only that something differed. Two players with
the same mod and the same 199 files had no way to find out which of the four
inputs to that digest had moved, and neither did the log.

The fingerprint is per-pack now (`name:files:hash:shim`), so a rejection is a
real diff and names the fix:

- *"'fyi.hdmod' is the same mod as the room's 'HDmod-1.3.1', just a differently
  named folder — rename your Mods/Packs folder…"*
- *"'fyi.hdmod' is a different VERSION: yours has 199 .lua files, the room's has
  204."*
- *"'fyi.hdmod' has the same 199 files but they are not the same files — one of
  you has an edited or differently packaged build."*
- *"'fyi.hdmod' is patched differently: yours is v19, the room's is v19+optv1.
  …whoever is behind should start the game once more and rejoin."*
- *"You have 'X' enabled and the room does not"* / *"The room has 'X' enabled and
  you do not"*

The full breakdown goes to the in-game log and the whole signature is now in the
desync-log header as `mods=`, so two captures side by side answer it as well. A
mod's folder name is no longer baked into its file hash, which is what makes the
rename case detectable at all.

### Doors on transition screens could be swallowed
The layer-door interception used the door list from the level you had just left
(nothing rescans it off-level), and entity ids get recycled between screens. If a
recycled id landed next to a player on a transition screen — likely, since players
stand right beside the exit door there — the door press was eaten and the
transition couldn't be taken. Most visible on transitions that offer a **shortcut**,
where more doors are clustered around the players. The interception is now
restricted to actual levels.

### Back layers were unreachable
Layer doors did nothing — a press was swallowed and no travel happened. The cause
was a callback-id mix-up: the mod released an engine hook with `clear_callback`,
which addresses a completely different registry, so instead of removing the hook
it deleted **one of the mod's own callbacks at random, once per floor**. Silently,
with no error. By 1-4 the callback that performs layer travel was simply gone.
Back-layer lights, money tracking and several other per-frame systems were being
deleted the same way.

### Players dropped mid-run for loading a level
While a level generates, the game runs no script code at all, so it sends nothing
— which the server could not tell apart from a crash. Walking into an exit door on
a heavy floor, or using instant restart, got you evicted from your own run. If you
were the host, that closed the room, and everyone sat on **WAITING FOR PLAYERS**
until the session timed out. Clients now announce a load *before* they block, and
the server grants a much longer grace while one is in progress.

### Reliable events could be lost or stop entirely
Two independent faults in the ordered event channel — the one that carries
restarts, kills, purchases and every other world-affecting interaction:

- The server acknowledged events **before** checking they could be applied, so an
  event arriving out of order was confirmed to the sender and then discarded. The
  sender never re-sent it. Gone for good.
- The server gave up re-sending after ~10 seconds. Because clients apply this
  channel strictly in order, one missed event meant every later one piled up
  unapplied — a client's event channel could die for the rest of the run while the
  game carried on looking completely normal.

Symptoms ranged from instant restart doing nothing to another player's actions
silently ceasing to register.

### Long boss fights ended in a crash
Spelunky 2.5 disposes of transient entities (lair-boss claws, rubble, replaced
pickups) by parking them far outside the level and scheduling a delete for their
next update — which never arrives, because entities out there are never updated.
They accumulate forever. A long lair-boss fight degraded from 60 to ~45 simulated
FPS and then took the process down. The mod now clears them up safely.

### Instant restart
Fixed several separate faults: restarting from any floor other than 1-1, restarts
that only worked every other time, and votes that could be swallowed entirely.

---

## New features

### Test players
Set **TEST PLAYERS** in the menu to 1–3 and every room you open gets that many
stand-in players, so the multiplayer paths can be exercised with nobody else
online. Each is a real client with a real slot on the real server — the roster
grows, extra spelunkers spawn, the co-op HUD gains rows. They vote yes on instant
restart, so restarting works on your own. Off by default.

### Seed pinning
**TEST SEED** pins the adventure seed for runs you host, written as the game
prints it (`057AF45C-68CB3C2B`). Instant restart replays the same run instead of
rolling a new one, which makes a floor that misbehaved reproducible on demand.

### Python is required, and now says so
The server, bridge and test players are Python scripts. Without Python the mod
used to produce a bare Windows error from a console you never asked for. It now
detects Python properly, explains what's needed, and opens the download page.
`py`, `python` and `python3` are all accepted, and Windows' Microsoft-Store
placeholder for `python.exe` is correctly not mistaken for an install.

### Server version handshake
The server reports its build on connect; the mod warns in-game and in the log if
it differs from yours. Because the server is a separate process, it is easy for it
to silently sit on old code while every client-side fix looks applied.

---

## Minor changes

- **Chat now opens with `T`** instead of Enter. Enter still sends, Esc cancels.
- Your other script mods now carry **two** clearly marked Modded Online blocks at
  the top of their `main.lua` — the determinism shim (`[ModdedOnline-Determinism
  Shim-v20]`) and the settings sync (`[ModdedOnline-OptionSync-v1]`). Both are
  added automatically, both are safe to delete, and `autoShim: false` in
  `config.json` stops either from being added. As always, a newly added or
  upgraded block only takes effect on the **next** launch.
- Fixed a crash when the engine returned a malformed player object — previously
  took down the camera and back-layer lighting.
- Liveness heartbeat is far more frequent, so a brief hitch can't be mistaken for
  a disconnect.
- A locally hosted server now **replaces** an older instance still running, rather
  than deferring to it. Previously an update could appear to have no effect.
- Reliable events are sent in order rather than arbitrary order, so the common
  case needs no recovery at all.
- The desync log records which server the session used and its build (`server=`),
  whether leaked-entity cleanup was active (`leaksweep=`), why a restart press was
  or wasn't accepted, and when the inbound event channel stalls.
- Test players write their own log next to the desync log.

---

## For server operators

- `RUN_TIMEOUT_S` 2 s → 8 s, plus a 60 s grace for a client that has announced a
  load. **Do not lower these**: they are sized for the slowest plausible level
  generation, and going under it evicts healthy players mid-run.
- Reliable events are now re-sent until acknowledged, with no give-up, for as long
  as the client is in the room. A genuinely dead client is removed by the timeout
  sweep instead.
- A host may pin an adventure seed for a room; instant restart replays it.
- New tools in `server/`: `server_version.py` (report any server's build),
  `fake_player.py` (stand-in player), `test_fake_player.py` (end-to-end tests).
  `test_server.py` has grown coverage for the event-channel and timeout fixes.
