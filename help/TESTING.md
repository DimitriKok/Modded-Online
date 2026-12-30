# Testing in the real game

Each test says what to do, what you should see, and what to save. Stop at the first
one that fails, save what it lists, and report it before going further.

**Not played yet, in this order.** All of them are in [test 5](#5-two-players-30-min), under these names:

1. *The mods' count of frames* (dev139) and *HDmod between two floors, and which boss 2.5 has* (dev138). Two players, one evening for both.
2. *HDmod's first time in the camp, and its Olmec* (dev137). The owner has played that build with HDmod: "it seemed to work as intended". Only if you have not seen its Olmec since then, there is step 6.
3. *A mod with folders of its own* (dev135). One PC is enough for most of it.
4. *A mod's own journal* (dev136). One PC is enough for its first half, and it needs no relay. (If you have played HDmod's tutorial through with this build or dev136, and the journal never closed the game, it is done.)
5. *No Python any more, and the relay on the Ubuntu machine* (dev133 and dev134), which has *A relay for everybody* (dev132) in it. Then the second half of the two before, *A mod's menus* and *Instant Restart and the mods* (dev136).
6. *Leaving and coming back* (dev131).
7. *The players' games put each other right* (dev130) and *Two players without the server's game* (dev129).
8. *The relay judges along* (dev128). Only this one needs the server's game.

Tests 3, 4, 6, 7 and 9 to 12 are about the simulation server, the snapshot experiment and rollback. An ordinary
build needs none of them. Background: `SERVER_MODE.md`, `PHASE2_3.md` (rollback and prediction) and
`SNAPSHOT_EXPERIMENT.md`. At the end are [all switch files](#switch-files) and [how to test alone](#testing-alone-test-players).

---

## 0. What you need

**Machines.** Spelunky 2 can't run twice on one PC, so:

| Role | |
|---|---|
| **PLAYER** machines | 2 PCs. With 1 PC, TEST PLAYERS fills the second slot |
| The relay | The Ubuntu machine ([HOSTING.md](HOSTING.md)), or any PC with Python 3.8 or newer. It needs no Spelunky 2 |
| **SERVER** box | Only for tests that name it as a machine with a game: one more PC, which runs the simulation server's game, and in the older tests the relay as well |

Each machine with a game needs **its own copy of Spelunky 2 on its own Steam account**, and
Playlunky 0.18.0 or newer. Since dev133 the game needs no Python. TEST PLAYERS and a relay on that PC do. The
SERVER box can be any Windows PC or a Linux PC with Proton. It doesn't need to be headless for these tests: leave its
window open, because watching it is part of the test.

**Network.** Easiest is all machines on the **same LAN**. Note the SERVER box's LAN
address (Windows: `ipconfig` → IPv4 Address, e.g. `192.168.1.50`). The first time
Python runs the server, Windows asks about the firewall: **allow it on private
networks**. Over the internet instead, the SERVER box's router must forward
**UDP 26000** to it.

**A notebook.** For every test, write down pass/fail and anything odd. Note the
time of anything odd: it makes the logs easy to find.

---

## 1. Install the build (every machine)

1. Close Spelunky 2.
2. Back up your current Modded Online pack folder (`Spelunky 2/Mods/Packs/<your
   Modded Online folder>`) somewhere outside `Mods/Packs`.
3. Download this repo's **`main`** branch as a ZIP (GitHub → Code → Download ZIP).
4. Copy the ZIP's contents **over** those of your Modded Online pack folder, and let them replace the files there. Do not delete the others: your
   ticks and what you have reached in the mods are among them. Keep the folder name you already use, and make sure `main.lua` sits
   directly inside it (`Mods/Packs/<folder>/main.lua`, not one folder deeper).
5. Your own `config.json` is not in the ZIP, so it stays.
6. In that pack folder, **delete** any `desync_log.txt`, `desync_log.prev.txt`,
   `mo_snapshot_*`, `mo_rollback_*` and `mo_server*` files left from before.
   Don't put `mo_rollback.on` anywhere yet: that's for tests 10 to 12.
7. Make sure **the same mods are enabled, in the same order, on every machine**,
   the SERVER box included. The room refuses anyone whose mod list differs.
   **Spelunky 2.5 is enabled through Modded Online, not on its own:** keep the 2.5
   pack installed in `Mods/Packs`, then in game open Playlunky's options panel, and
   under **Modded Online** tick **Play (name of its folder) online**. Restart the game: the tick only
   takes effect on the next launch. (Modded Online itself has to be ticked there at every start.) Modded Online then switches 2.5 off as its own
   pack in `load_order.txt` and runs it itself. Don't re-enable 2.5 in Modlunky:
   then it runs by itself and not in step with the other games, and the bottom line of our
   menu says so. If you launch through Modlunky, check 2.5 still shows as disabled there.
8. Start the game once. Check the version shown by Modded Online (or `meta.version`
   in `main.lua`) is **2.0.0-dev139** on every machine. The relay comes in the same ZIP
   and must be **1.0.40**. On the Ubuntu machine: HOSTING.md, "Update". On a Windows PC, close the
   relay window if it is still open from last time and start it again (test 3). If you keep it in another place, copy the
   **whole `server` folder** there. A running relay keeps its old version until it is started again. Every
   `desync_log.txt` header then says `server=... (v1.0.40)`, and the **latest**
   startup lines of the relay's log say `relay 1.0.40` and `the referee: compares the players'
   games`. The log is `server/relay_log.txt`, or `/var/log/modded-online/relay_log.txt` on the Ubuntu
   machine. A rejected connection is
   recorded in `modded_online_connect.log` in the game directory.
9. **Restart every game, including the server's, before each test session.**
   Keep the games open for the Instant Restart comparison in test 11. Spelunky 2.5
   keeps level hooks from earlier play, and a game that has played different floors
   builds different levels from the same seed. A run started on games with
   different histories is likely to desync (the game says "Desync likely ...
   restart Spelunky 2 on every machine"). If only the server differs, it steps out
   of the run and the players play on without it.

---

## 2. Check that normal play still works (players only, ~10 min)

After a change in shared code, first make sure nothing regressed.

1. PLAYER 1: MODDED ONLINE → HOST → Dedicated server, Server IP `127.0.0.1` (this
   needs Python on that PC), or Official server. Note the room code.
2. PLAYER 2: JOIN → the same kind of server, with PLAYER 1's LAN address if it is a dedicated one, + the code.
   (One player machine only? PLAYER 1 turns on SETTINGS → TEST PLAYERS instead.)
3. Start a run and play 1-1 to 1-3.

**Pass:** it plays like the build before. **Fail:** anything that worked there
and doesn't now. Save both machines' `desync_log.txt` and stop here.

---

## 3. Start the simulation server (SERVER box)

Only for tests with the server's game. Since dev130 a room needs none.

**Keep the SERVER box awake for the whole session.** In room OAJZ the server stopped
when its laptop went to sleep. On Windows: Settings → System → Power (& battery) →
Screen and sleep → set "When plugged in, put my device to sleep after" to **Never**,
and keep it plugged in. A closed lid can also put a laptop to sleep (Control Panel →
Power Options → "Choose what closing the lid does" → **Do nothing**).

1. Open a command prompt in the SERVER box's Modded Online pack folder and start the
   relay:

   ```
   py server/server.py --dedicated --port 26000
   ```

   Leave this window open for every test. **Check:** it prints
   `Modded Online server listening on 0.0.0.0:26000 ..., up to 100 rooms`.
2. In the same pack folder, create an empty text file named exactly
   **`mo_server.on`** (Windows: turn on "File name extensions" in Explorer, so it
   isn't secretly `mo_server.on.txt`). To keep one room code, put four letters on its
   first line, e.g. `SPEL`.
3. Leave `config.json`'s `serverHost` as `127.0.0.1` and `serverPort` as `26000`
   (the defaults).
4. Start Spelunky 2 on the SERVER box. Press through the intro to the **main menu**, tick
   Modded Online in Playlunky's options if it is off, and then **don't touch anything**.

**What you should see, within about 10 seconds of the main menu:**

- [ ] A message: `SIMULATION SERVER -- room XXXX`
- [ ] The relay window logs `room XXXX created by ... -- a simulation server`
- [ ] The file `mo_server_room.txt` appears in the pack folder with the code in it
- [ ] The game warps by itself into the **camp**, and the spelunker stands still

**If it doesn't reach the camp** (it stays on the main menu, or crashes), this is
the main unknown in phase 1: warping to the camp straight from the main menu.
Save these and stop:
- `modded_online_boot.log` and `modded_online_connect.log` (Spelunky 2 folder);
- `spelunky.log` (Spelunky 2 folder);
- what was on screen.

---

## 4. One player joins and plays (~15 min)

1. PLAYER 1: MODDED ONLINE → JOIN → Dedicated server. Enter the **SERVER
   box's LAN address** and the code from `mo_server_room.txt`.
2. PLAYER 1 picks a character and walks into the camp.

   **Check:**
   - [ ] The relay window logs PLAYER 1 joining as **slot 1**.
   - [ ] PLAYER 1 sees no extra player in the camp. The server is invisible to
     players.
3. PLAYER 1 starts the run at the main camp door, as the host of any private room.

   **Check:**
   - [ ] The run starts on both screens: PLAYER 1's and the SERVER box's.
   - [ ] **On the SERVER box, watch the spelunker.** It must move exactly as PLAYER 1
     moves it: same jumps, same whips, same deaths, a moment later at most.
   - [ ] PLAYER 1 never sees "WAITING FOR PLAYERS" because of the server.
4. Play 1-1 to 1-4.

**Pass:** the SERVER box's spelunker mirrors PLAYER 1 the whole way and there is no
desync popup. **Fail:** the spelunker on the SERVER box stands still, moves on its
own, or goes out of step, or there's a desync popup. Save:
- `desync_log.txt` from **both** machines;
- the relay window's text (copy and paste it into a file);
- the time it went wrong.

---

## 5. Two players (~30 min)

**The mods' count of frames (dev139).** Many mods do something every so-and-so-many frames, as HDmod does with its bubbles of acid. In a room each game had a count of its own for that, so it came at other moments for each player. You will hardly see
that on the screen, but the logs say it. Ten minutes with two players, and it can be the same evening as the next test.

1. **Update the relay first**, or nothing of this happens: HOSTING.md, "Update". Then install this build on both PCs. Tick HDmod on both.
2. PLAYER 1 starts the game, chooses HOST, and walks about in the camp for three minutes. So that game has counted further than the other one will.
3. Only then PLAYER 2 starts the game, and joins. Play two floors together. On one of them PLAYER 2 opens the pause menu for ten seconds, while PLAYER 1 plays on. Then Instant Restart, both of you, and one floor more.
4. Close both games, and keep both `desync_log.txt`.

**Pass:** it plays as before, and HDmod's songs go on as usual at each start and restart. Both logs have a line like `the mods' count of frames, a run begins: 12946 on every game. Here it was at 12321` for each of the two starts, with the **same first number** in both logs.
In the lines with `gen[pre]` the number after `clk=` is the same in both for each floor. A line `the run's time is ... in this room, and was ... here: put right` is no failure. It says that one game was through the door before that one at another moment, and that this is over now. PLAYER 2 sees the world go on behind the menu, and it closes as usual. If their log has a line with `the pause menu here`, that is no failure either: it answers a question about the real game. **Fail:** it is another number, a line ends in `SO IT GOES BACK` or says `the relay names none` (then the relay is still the old one), or a song stands still or comes on top of
another one as a run begins. Send both `desync_log.txt`, and the relay's log if you can.

**HDmod between two floors, and which boss 2.5 has (dev138).** On dev137 HDmod had a red Lua error on the screen after 4-2, and with Spelunky 2.5 the boss of the Olmec area was Olmec every time. The first was our fault and is
corrected. The second may have been one, or luck, and this test says which.

1. Tick HDmod alone on both. Play through the temple, 4-1 to 4-3. There is no red text on the screen after any floor.
2. If there is a golden idol on one of those floors, take it. The walls close and the ceiling comes down, as in HDmod without Modded Online. That happens on the floor, and at no other time.
3. Now tick Spelunky 2.5 alone on both, and restart the games. Play to the Olmec area, and write down which boss it is. A shortcut in the camp that leads there will do, if you have one. Then begin another run, and so on.
4. As soon as another one than Olmec comes, you are done.

**Pass:** no red text, the trap works, and there has been another boss. **Fail:** a red text, for which a picture of the screen and both `desync_log.txt` are needed. Or Olmec five times in a row: by chance that comes only one time in 32 even if
there are no more than two bosses. For that send both `desync_log.txt`, say how many bosses your version has, and send its `main.lua` and its folder `src` in a ZIP (from the folder of Spelunky 2.5 in `Mods/Packs`). How it
picks the boss is in there.

**HDmod's first time in the camp, and its Olmec (dev137).** Until dev136 the camp began with HDmod's story journal and locked doors again and again, whatever had been reached, and Olmec was in his second phase from the start, and there twice.
About fifteen minutes with two players for the camp, and five on one PC for Olmec. HDmod is ticked on both, no other mod.

1. Leave your saves as they are. If the camp still begins with the journal on the ground, that is the case to try. PLAYER 1 chooses HOST and PLAYER 2 JOIN.
2. In the camp both go to the **main exit**, and not to the door of HDmod's tutorial. The run begins on both screens, once.
3. Die, both, and go back to the camp. For **both** of you there is no journal on the ground, you do not come in by the rope as on the first day, and the doors are open.
4. Leave the room, both. Each of you goes into the camp alone, with Modded Online and HDmod still ticked. It is the same there. Close the game from the main menu, start it again, tick Modded Online, and look once more.
5. If one of you has never played HDmod, or can start with a new save: play its tutorial through together first, and then steps 2 to 4. After the tutorial alone the first time is not over yet. That is right. It ends with the first real run.
6. Olmec, alone and without a room: play to 4-4, or use HDmod's own button for it if your version has one (in Playlunky's options panel under Modded Online: Dev Tools, Warps, `OLMEC`). Watch the opening scene to its end.
   There is one of him in it, as in HDmod without Modded Online. After it he is in one piece, jumps and comes down on you, and stays that way until he is in the lava. He never opens. At the next chance look at him with two players as well.

**Pass:** all of it. **Fail:** the first time comes back for one of you, or Olmec opens and flies, or there are two of him. For the camp send both `desync_log.txt` and say who had the room. In them are
`camp doors hooked: ... | prologue at 4 of 4` for each camp in a room, and `the run began through the camp's main exit`. For Olmec send `desync_log.txt`, `modded_online_boot.log` and a picture of the screen, and say if it was in the opening
scene or in the fight. The first of these has `What the mods do there (ON.LOGO) is done now: HDmod: 3`, or another name and number.

**A mod with folders of its own (dev135).** On dev134 a mod did not run here if it keeps its pictures or sounds outside of the folders `Data`, `res` and `soundbank`, or if it looks whether each of its scripts is
there. However often the game was started again, the menu said "does not run yet. Restart the game". This shows that such a mod runs now. Five minutes on one PC, then ten with two players.

1. Install this build over the old one (test 1). The mod stays ticked. Start the game with Playlunky and tick Modded Online if it is off. The game asks for a restart, because the mod's pictures have just come into our
   folder. Go to the main menu and close it there.
2. Start it again. This time it takes longer, maybe a minute or more: Playlunky converts the pictures, once. The bottom line of MODDED ONLINE says nothing about the mod now, and
   `modded_online_boot.log` in the Spelunky 2 folder has the line `hosted` with its name.
3. Alone and without a room, play some floors of it: its levels, creatures, pictures, sounds and songs are there as without Modded Online.
4. PLAYER 2 does the same on the other PC, with the same version of the mod. Then PLAYER 1: HOST → OFFICIAL SERVER, PLAYER 2 joins, and you play four floors. Both see the same floors, creatures and things, and
   what the mod does to one of you looks the same on both screens.
5. With the next update of that mod: copy it over the old one and start the game. It asks for one more restart only if a picture, sound or level in it has changed. After that you see the new ones.

**Pass:** all of it. **Fail:** the bottom line says `stopped with an error as the game started` and what the error was, the game closes as it starts, pictures are missing, or you two see different things. Send
`modded_online_boot.log` and `spelunky.log` from the Spelunky 2 folder and `desync_log.txt` from the pack's folder, for step 4 from both PCs. If the game closes as it starts, an empty file `mo_notextures.on` in the
pack's folder leaves the mod's pictures out.

**A mod's own journal (dev136).** A mod can put pages of its own into the journal. Until dev135 the game closed as soon as there were more of them than it has itself, also for somebody who plays alone.
HDmod's tutorial opens such a journal on every floor. About ten minutes alone, then ten more with a second player.

1. In the pack's folder delete `mo_nojournalpages.on` if it is there (nobody needs it any more), and `mo_journal.txt`. Tick HDmod under Modded Online (**Play (name of its folder) online**), take the ticks of all other mods away,
   and restart the game.
2. Alone, without a room: go to the camp. As soon as HDmod gives you the journal, open it with its button. In its story **turn the pages to the last one, and back to the first**. There are 20, each has its own picture, and none
   comes twice. If the mod does not let you turn them there, do it after the tutorial.
3. Go through the door of HDmod's tutorial. If you have finished that before, the door is still there. The journal opens by itself as a floor begins. Read, turn the pages, close it, and play on to the end of the tutorial.
4. With a second player, both with HDmod ticked and in step 1's state: PLAYER 1 chooses HOST, PLAYER 2 JOIN, and both go through the tutorial's door. Each of you closes your own journal. PLAYER 2 reads one of them for half a
   minute: PLAYER 1 waits for that long, and then both play on. Go on to the end of the tutorial.

**Pass:** the game stays open, all 20 pages can be read, and after each journal both play on together. **Fail:** it closes, or a page is missing, twice there or on the wrong side. Send `mo_journal.txt` and
`desync_log.txt` from the pack's folder, `spelunky.log` from the Spelunky 2 folder, and say at which page it was. If it closed, `crash_frame.txt` too if there is one.

**A mod's menus (dev136).** Some mods stop the game for a menu that everybody operates together, such as the level-up screen of *Darkside / Pit of 100 Trials*. Until dev135 a press could get lost on one of the games, and
whoever looked at such a menu for 20 seconds picked on their own from then on. About ten minutes, two players, with such a mod ticked.

1. HOST and JOIN, and play until the first menu comes. PLAYER 1 moves about in it and picks. Both see the same cursor, and both get the same.
2. In the next one PLAYER 2 picks. In the one after that nobody touches anything for half a minute, and then PLAYER 1 picks. In the one after that both press at the same time, again and again.
3. In both `desync_log.txt` search for `mod UI menu sync ended`. For each menu the number after `applied=` is the same in both files. `ABANDONED` is not there.

**Pass:** the same choice on both screens each time. **Fail:** anything else. Send both `desync_log.txt`, and say which menu it was.

**Instant Restart and the mods (dev136).** Until dev135 the mods of whoever pressed Instant Restart began their run anew at once, also if the others did not go along with it. Then their next floors could be different. About ten minutes,
two players, with HDmod or Spelunky 2.5 ticked.

1. HOST and JOIN, and begin a run. On 1-1 PLAYER 1 presses Instant Restart, and PLAYER 2 does not. Nothing happens but the vote on the screen, and after 20 seconds `Restart vote expired`. Play on through 1-2 and 1-3. Both see the same floors.
2. On 1-3 PLAYER 2 presses it alone, and both play on to 1-4. There both press it. The run begins again at 1-1 for both, and they see the same floor. (With HDmod it led to 2-1 until dev135.) Play to 1-3.
3. Go through the next door, both. As the next floor is still dark, PLAYER 1 presses Instant Restart alone. The floor comes in as always, and both play on. Once more on the way into a transition.
4. Die, both. One of you presses Quick Restart on the death screen. Play 1-1 and 1-2.
5. In both `desync_log.txt` search for `run start: the floor is loaded`. It is there once for each run and says `the hosted mods have heard that a run begins`. Send one of these lines in any case: the numbers in it are not known yet.

**Pass:** the same floors on both screens all the time. **Fail:** a different floor, a popup about a desync, a game that stands still, or a restart that leads somewhere else than to 1-1. Send both `desync_log.txt`, and say what was pressed before it.

**No Python any more, and the relay on the Ubuntu machine (dev133).** The game talks to the relay by itself now. Until dev132 a Python program on each
PC did that. This shows that it works in the real game, through real routers and Windows' firewall, and that the relay is at home on the Ubuntu
machine. About forty minutes, two players, both at home behind their own routers if you can.

1. Put the relay on the Ubuntu machine: [HOSTING.md](HOSTING.md), "Install it". At the end `py server\server_version.py` in the pack's folder on
   one of the two PCs has to say `[OK]`.
2. On both PCs close every window of a relay from before, and open the Task Manager (Ctrl+Shift+Esc). **No Python** may be in its list, now and all the time
   until step 7.
3. PLAYER 1: MODDED ONLINE → HOST → OFFICIAL SERVER. If Windows asks whether Spelunky 2 may use the network, allow it.
4. Do steps 2 to 7 of the next test (*A relay for everybody*) in this room, PLAYER 2 by JOIN → OFFICIAL SERVER: a mod with a save of its own, a wrong code first,
   the chat, three floors, an Instant Restart, End adventure and back. At the end of its step 7 stay in the run, both on a floor. Keys must feel as quick as on
   dev131 or quicker, and nothing may stutter.
5. On one floor PLAYER 2 pulls the network cable (or turns the Wi-Fi off) for three seconds. PLAYER 1 plays on, and PLAYER 2 catches up.
6. Both leave. PLAYER 1 chooses MATCHMAKING → START QUEUE, finds nobody, and chooses **START NEW GAME**. Then PLAYER 2 chooses START QUEUE and must be sent to
   PLAYER 1. Both go through the camp's main door, and you play one more floor. PLAYER 2 closes the game (Alt+F4), starts it again, ticks Modded Online, and gets
   back into the room by START QUEUE and **JOIN EXISTING GAME**. In the camp PLAYER 2 goes through the main door ("Ready! You come in at the run's next door"), and is
   in the run once PLAYER 1 has gone through the exit. **Before PLAYER 2 starts the game again**, look at the date of `savegame.sav` (step 9 says where): is it the
   minute in which the game was closed, or older? Nobody knows yet whether the game writes its save then.
   One minute more for dev134: PLAYER 2 leaves the room, gets back into it in the same way, and goes through **no** door of the camp. PLAYER 1 leaves the room. Then PLAYER 2 presses Instant Restart in the
   camp, and a run begins. Until dev133 PLAYER 2 read "A run is on. You're in the next one", and there never was one.
7. In the Spelunky 2 folder of both PCs `modded_online_connect.log` has `by a socket of our own`.
8. On the Ubuntu machine: `systemctl status modded-online` says `active (running)` and who is playing. In its log
   (`sudo less /var/log/modded-online/relay_log.txt`) search as in step 8 of the next test, and for `hears nothing` and `the run begins without them` as well. Such a line
   names a player. It is right for one whose game was closed at that time, and a fault for anybody else. Then the load test there.
   One minute more for dev134, when nobody else is playing: PLAYER 1 chooses HOST → OFFICIAL SERVER, a character, and stands in the camp. On the Ubuntu machine: `sudo systemctl restart modded-online`. PLAYER 1
   reads "Could not get back into the room: the server has no such room any more", goes back to the main menu by the game's own pause menu, and chooses HOST again. The character select comes, and PLAYER 1
   stays in the new room. Until dev133 it did not come, and three seconds later the game said "Left the online session".
9. **Your own progress.** First copy `savegame.sav` from the Spelunky 2 folder to a safe place, on both PCs. If a ticked mod brings one of its own, the game uses
   the one in Modded Online's folder in its place. Copy that too.
   - PLAYER 2 dies once as a guest in PLAYER 1's room, so that the death screen comes, leaves the room, goes to the main menu and closes the game. Then PLAYER 2
     starts it again and does **not** tick Modded Online. Characters and shortcuts are PLAYER 2's own, as before. Until dev132 they were PLAYER 1's. It shows best
     if one of you has more of them than the other.
   - On one PC, with the mod that has a save of its own: take its tick away in Playlunky's options, go to the main menu, close the game **with Quit Game** and start it. Now the
     game has your own characters and shortcuts, and Modded Online does **not** ask for one more restart. Tick the mod again and restart. What you had reached in it here is still
     there. Until dev132 that was deleted.
   - If you have three more minutes: take that mod's tick away once more, wait two seconds in the main menu, and take away **Modded Online's own tick** in the same panel. Play until
     you die, and close the game. The `savegame.sav` in the Spelunky 2 folder is older than that death. The next time Modded Online asks for one more restart, and after that
     characters and shortcuts are your own.
   - With a mod that has a save of its own: PLAYER 1 reaches or buys something in it, both die, and **PLAYER 2** presses Quick Restart on the death screen. Both see the same floor. Then both press
     Instant Restart in the level. Each time the run begins about a third of a second later than you know it, and not a whole second. (If one ever begins twice in a row and PLAYER 1 reads "You have just reached something
     new in the mods", that is right: PLAYER 1 had gone through a door in that third of a second.)
   - Then both die again. PLAYER 1, who has the room, closes the game on the death screen (Alt+F4), and PLAYER 2 presses Quick Restart **once**. After 15 seconds at most the run begins for PLAYER 2, who
     can play at once. Until dev132 PLAYER 2 stood still in the new level for 20 seconds.
   - If you have one more minute: both die, and PLAYER 2 takes the network away on the death screen (Wi-Fi off, or the cable out). PLAYER 1 waits ten seconds and presses Quick Restart. The run begins for PLAYER 1
     at once. Then PLAYER 2's network comes back. Within half a minute PLAYER 2 reads "A run is on. You come in at its next door", is in the camp without having pressed anything, and is in the run once PLAYER 1
     has gone through the exit.
   - Search both `desync_log.txt` for `has does not come`. It must not be there. With such a mod PLAYER 2's has `now on the progress that slot 1 has said`.
10. If one of you has a **Linux PC or a Steam Deck**: install Modded Online there with a mod that has pictures of its own, and join. Nobody has tried this with the
   real game yet.

**Pass:** all of it, and no Python on either PC. **Fail:** "Could not reach the server" on one PC while `py server\server_version.py` says `[OK]` on the same
one, Python in the list, or anything that was better before. Send `modded_online_connect.log` and `desync_log.txt` from both PCs. The way back is
`"useBridge": true` in `config.json` on that PC: then it goes through the Python program as on dev132. If something is wrong in step 9, send the files with `.mo_` in
their names from the pack's folder as well, and its `savegame.sav` if there is one, and put your copies back while the game is closed.

**A relay for everybody (dev132).** The relay now turns away whatever no game sends. This shows that it turns away nothing that a real game
sends, and how much the Ubuntu machine can take. About twenty minutes, two players. With dev133 it is part of the test above.

1. On the SERVER box delete `server/relay_log.txt` and what is there of `relay_log.txt.1` and so on: older relays wrote addresses into them. Then
   start the relay, and no game. The line with `listening on 0.0.0.0` ends with `up to 100 rooms`.
2. If you have a mod with a save of its own, enable it on both machines for this test. If one of you can, take a Steam name with
   accents or signs of another alphabet in it. Everybody reads a `?` for each of those, as before. What counts is that you get into the room.
3. PLAYER 1 hosts. PLAYER 2 first tries to join with a **wrong code**, which must be refused at once with a line that says so, and then with the right one.
4. In the camp both write something in the chat (T). Both must see both.
5. Start a run and play three floors, with a transition, a shop and a layer door in it if you can. Vote for an Instant Restart in the middle of a floor.
6. Play one more floor. PLAYER 2 picks **End adventure**, joins again with the same code and comes in at the next door.
7. Die, both, and on the death screen **both** press Quick Restart, half a second apart. One new run begins, and nobody stands still in it. (Until dev132 the second press
   threw that run away.) Play one more floor. Then both leave.
8. Close the relay's window and open `server/relay_log.txt`. Search for **`refused a datagram`** and for **`error handling`**. Neither must be there. Search
   for the first numbers of your own IP addresses. They must not be there either.

**Pass:** all of it as on dev131, and nothing found in step 8. **Fail:** something that worked no longer does, or one of the two is found. Send
`server/relay_log.txt` and both `desync_log.txt` files.

**The load test.** On the Ubuntu machine, with Python 3.8 or later. It does not touch a relay that runs there already.

1. Copy the whole `server` folder there. In it: `python3 load_test.py --rooms 20 --players 4 --seconds 60`. It takes a bit more than a minute.
2. If it does not say `THAT IS MORE THAN IT CAN DO`, try again with the number of rooms it is said to be good for. If it does, with the number
   it says to try.
3. Send all that it printed. From that comes how many rooms the public server gets (`--max-rooms`).

**Leaving and coming back (dev131).** Without the server's game, as in the two tests after this one. About fifteen minutes, two players.
With a third one it is better still: then two of them play on each time.

1. Start the relay on the SERVER box, and no game there. PLAYER 1 hosts, PLAYER 2 joins. Before that, each of the two picks **another pet** in
   the game's own options (Options, Gameplay). The run header on both machines should say `joins=on`.
2. Start a run from 1-1. Both screens must show **PLAYER 1's pet**, on this floor and on all others.
3. On 1-2, **close PLAYER 1's game**, the host's (Alt+F4 or the Task Manager), while both stand on the ground.
   PLAYER 2 must be able to play on at once. PLAYER 1's spelunker keeps doing what it did last for half a second, then it stands
   still, and after about eight seconds it is gone and "PLAYER 1 left" shows.
4. **Start PLAYER 1's game again at once** and join with the **same code**. PLAYER 1 is in the camp. Nothing happens on PLAYER 2's screen.
5. PLAYER 2 goes through the exit and the transition as always. "PLAYER 1 comes in at this door" shows. **PLAYER 2 must not wait**, neither at
   the door nor on 1-3. PLAYER 1's spelunker stands at the entrance of 1-3 until PLAYER 1's game has loaded it, which takes as long as a floor
   takes to load on that machine, and a second or two more. Then PLAYER 1 plays, in the color they had, with the health and the gold they had,
   and without bombs, ropes and items.
6. Compare both screens: same rooms, same monsters and items, same pet, same hearts and gold. Play the floor to the end together, and one more.
7. On 1-4 PLAYER 2 picks **End adventure**. That leaves the room as well, as always, and PLAYER 1 plays on. PLAYER 2 joins with the same code
   again, waits in the camp, and comes in at the next door in the same way.
8. On the floor after that, **pull PLAYER 2's network cable for 20 seconds** (or turn the Wi-Fi off), and plug it in again. PLAYER 2 is out of
   the run then, but must be back in the room by itself within a minute ("Back in the room"), and comes in at the next door.
9. Die on purpose, both. On the death screen one of them presses Quick Restart. The new run starts for both.
10. In the middle of a level pull the **SERVER box's** network cable for ten seconds. Both stand still, and then both play on, in the same run.
11. Close PLAYER 2's game for good. PLAYER 1 goes through two more doors alone. They must open as fast as in a game of one's own.

**Pass:** whoever stays never waits and never sees a floor load again, and whoever comes in is on the same floor as the others. **Fail:**
"Could not come into the run", twice in a row; the two see different floors or different pets; somebody waits longer than five seconds; the room
closes; a game closes. Send both `desync_log.txt` files and `server/relay_log.txt`: the lines with `JOIN:` say how it went. An empty `mo_nojoin.on` in
any one pack folder turns coming in off for the room.

**The players' games put each other right (dev130).** Without the server's game, as in the test after this one. Five floors, about a
minute on each.

1. Start the relay on the SERVER box, and no game there. Its window says `Where no simulation server's game decides, they go by it and
   put each other right`. PLAYER 1 hosts, PLAYER 2 joins, as in the next test. The run header on both machines should say
   `referee=3`, `servertakes=on` and `serverworld=on`.
2. Play one floor normally.
3. Close PLAYER 2's game, put two empty files named `mo_part.on` and `mo_world.on` in the pack folder on **PLAYER 2's** machine only, start
   it again and start a new run from 1-1. Stay at least a minute on each of the first four floors. Stand near some items, not at
   a ledge.
4. **On PLAYER 2's screen only**, ten seconds into each floor PLAYER 2's spelunker drops dead (on the next floor it is cursed, then poisoned, then
   dead again), and every ten seconds something else is wrong: an item is gone, a gold bar too many lies next to somebody, a block is broken, a monster
   drops dead, an item lies elsewhere, a monster is gone.
5. The dead one must be back within a second. Curse and poison go after about two seconds, and everything else is right after
   four or five. PLAYER 2's screen may stand still for a moment then, a tenth of a second or two.
6. PLAYER 1's screen never shows anything odd, and never stands still.
7. Delete both files.

**Pass:** both screens are the same after each one: spelunkers, hearts, bombs, ropes, gold, items, blocks and monsters. **Fail:** something stays
wrong for longer than ten seconds, comes twice, or happens to PLAYER 1; somebody stands still for longer than a moment; a game closes. Send
both `desync_log.txt` files and `server/relay_log.txt`, and `crash_frame.txt` if a game closed.

If you like, play one more floor with both files on **PLAYER 1's** machine instead. It must look the same with the two swapped: a
life always beats a death, and the game that had to be put right then counts as the less reliable one for the next 20 seconds.

**Two players without the server's game (dev129).** The relay alone keeps the two games together. Seven floors, about
twenty minutes. Spelunky 2 does not run on the SERVER box this time.

1. On the SERVER box start only the relay: `py server/server.py --dedicated --port 26000`. Its window says `the referee: compares
   the players' games`. (Or use the relay on the Ubuntu machine, here and in the two tests above, with OFFICIAL SERVER.)
2. PLAYER 1: MODDED ONLINE, HOST, DEDICATED SERVER, with the SERVER box's address. PLAYER 2 joins with the code PLAYER 1
   sees. Start a run from 1-1. The run header on both machines should say `referee=3` (`2` on dev129), and `worldHost=true` on
   PLAYER 1's.
3. Play two floors normally. Doors must open as fast as always.
4. Close PLAYER 2's game. Put three empty files, `mo_count.on`, `mo_nudge.on` and `mo_door.on`, in the pack folder on
   **PLAYER 2's** machine only. Start it again, join, and start a new run from 1-1.
5. Play seven floors, at least twenty seconds on each, PLAYER 2 on open, flat ground at ten seconds. **On PLAYER 2's screen only**:
   - Ten seconds into every floor PLAYER 2 has other bombs, ropes and health and 500 more gold (more of them on one floor, fewer on
     the next), and jumps a tile or two to the side. Bombs and ropes must be right again within two seconds. Health, gold and the
     place within about four.
   - At every door something else is wrong there: bombs and ropes, health, a compass too many, the seed of the next floor, the way
     to another level (this one skips a floor on that game). Both must arrive on the same floor with the right things.
   - The sixth door leads to a floor with a rock too many. Both screens say "Players desynced, resyncing to floor", and the same floor
     loads once more.
6. After each: same place, bombs, ropes, hearts and gold on both screens. PLAYER 1's screen never shows anything odd.
7. Delete the three files.
8. Once, press Instant Restart on PLAYER 2 alone while both walk through a transition. Nothing may come of it but the vote on the
   screen: both go to the next floor.

**Pass:** both screens are the same after each one, and PLAYER 1 notices nothing but the one floor that loads again. **Fail:** something
stays wrong for longer than ten seconds, comes twice, or happens to PLAYER 1; the two land on different floors; somebody waits at a
door; a floor loads again and again. Send both `desync_log.txt` files and `server/relay_log.txt`. Then start the relay with
`--referee log` and say whether normal play is as on dev127.

**Regular play with the server's game.** Use `mo_server.on` on the server. Leave
`mo_rollback.on` out on all three machines. Before joining, both players can
enable **SETTINGS → AUTO RESYNC FLOOR**. This permits a shared restart of the
current floor, losing its progress, if three consecutive server checks identify
the same outlier. Leave it off to keep manual control. The setting is saved.
A normal run needs no forced desync or rollback reports.

**The relay judges along (dev128).** Where the server's game is in the room it decides, and the relay only
writes down what it would have said. This test gives it something to judge. Six floors, with the server's game as always.

1. Start the relay and the three games. The run header on all three should say `referee=3`.
2. Play two floors normally from 1-1. Nothing should be different from dev127.
3. **PLAYER 2 wrong.** Close PLAYER 2's game, put two empty files named `mo_part.on` and `mo_world.on` in the pack folder on
   **PLAYER 2's** machine only, and start it again. Start a new run with both players and play two floors. Stay at
   least a minute on each. Things go wrong on PLAYER 2's screen every ten seconds, and the server puts them right as
   in the two tests further down (dev123, dev121).
4. **PLAYER 1 wrong.** Delete both files on PLAYER 2's machine and put them on **PLAYER 1's**. Restart both games and
   play two floors of a new run in the same way.
5. Delete the files.

**Pass:** play is as on dev127. **Send only `server/relay_log.txt`.** Its lines with `referee:` say how often the relay's
word would have been the server's. In step 3 it should be so nearly every time. In step 4 only for the player who dropped
dead: for everything else the rule for two has to go by the room host's game, and that is the wrong one there. **Fail:** anything in play that is worse than on
dev127. Then start the relay with `--referee off` and say whether it is gone.

**A bad connection of one player (dev127, passed in room UNUJ, December 2026).** No need to repeat it unless
something about it changed. About three floors. The run header on all three machines
should say `lateinput=on`. This makes PLAYER 2's connection fail on purpose, again and again.

1. Put an empty file named `mo_late.on` in the pack folder on **PLAYER 2's** machine only. Both players join
   and start a run from 1-1.
2. Ten seconds into each level, and every fifteen seconds after that, PLAYER 2's connection fails, in this
   order: for 1 second, for half a second in one direction, for half a second as if the game hung,
   for 3 seconds. Then from the beginning.
3. **On PLAYER 1's screen** the game must go on every time. A short catch of about a tenth of a second is
   normal. PLAYER 2's spelunker goes on with what it was doing for half a second and then stands still.
4. **On PLAYER 2's screen** the game stops, then runs very fast for a moment, and is where
   PLAYER 1's is. From then on whip, jump and bombs work as usual. It is best to stand on safe ground at
   ten seconds, because PLAYER 2 cannot steer meanwhile.
5. Compare after each one: both spelunkers in the same place on both screens, same health, bombs and
   ropes, same monsters.
6. Leave one floor by the door **while** PLAYER 2 is gone for the 3 seconds (55 seconds into a floor if you
   stay that long). PLAYER 1 waits at the door for PLAYER 2 as at any door. The floor must not
   start again.
7. Delete the file. If you like: play a floor with PLAYER 2 on a bad Wi-Fi, or pull the cable for two
   or three seconds. Not for eight: then PLAYER 2 is out of the run, as before.

**Pass:** PLAYER 1 never stands still for longer than a moment inside a level, and both screens are the same
afterwards. The logs have `PART (mo_late.on)` and `LATE: we were` on PLAYER 2's machine and
`LATE: slot 2 is` on the others. **Fail:** PLAYER 1's game stops for as long as PLAYER 2's, PLAYER 2 does not
catch up or is somewhere else afterwards, what PLAYER 2 presses does nothing any more, sounds or timers of
the mod are wrong after the fast part, a floor starts again, or a game closes. Then send all
three `desync_log.txt` files and `server/relay_log.txt`, and `crash_frame.txt` if one closed. An empty
`mo_nocover.on` in the SERVER box's pack folder (restart its game) turns this off for the room.

**The server comes back into the run (dev125, repaired in dev126, passed on 23 December 2026).** No need to
repeat it unless something about it changed. Two parts, about five floors each.
Play normally all the time. On dev125 (room FTXT, 23 December 2026) the server came in on 1-2 and on 1-3 and
went out again both times, because Spelunky 2.5's run was not handed over to it. If you have little time, do
the first part only.

*On purpose:*

1. Put an empty file named `mo_back.on` in the **SERVER box's** pack folder and start its game. Both
   players join and start a run from 1-1.
2. Ten seconds into 1-1 the players see "The server stepped out of this run". The SERVER box goes to
   the camp. Play on, nothing else should happen.
3. Go through the door. The SERVER box leaves the camp by itself and shows the **same floor** as the
   players: same rooms, same monsters, same items. About five seconds in, the players see
   "The server is back in this run". On 1-2 it must come in **once** and stay.
4. Play to 2-1. On 1-4 it steps out once more and should be back on 2-1.
5. Close the game on the SERVER box, delete the file.

*For real:*

6. Start its game again and a new run. On 1-2 close the SERVER box's game (Task Manager), and leave the
   relay running. Within about five seconds the players see that it stepped out.
7. **Start its game again at once** and press through the intro to the main menu. Play on meanwhile. It
   goes to the camp by itself, with the **same room code**, and comes in at the next door the
   players take after that. "The server is back in this run" follows about five seconds later.
8. Play two more floors.

**All the time:** are health, bombs and ropes in the top left of every screen? If they are missing,
write down **which screen** (PLAYER 1, PLAYER 2, SERVER box), **which floor**, and whether the money and time in
the top right are missing too. The log now has a line about it on each floor (`HUD at`).

**Pass:** it is back both times, both screens and the server's show the same floor, and the players were
never warped, never had to wait longer than at any door, and lost nothing. **Fail:** "BACK: not this time"
in the SERVER box's `desync_log.txt`, players see that a floor starts again, or a game closes. A server
that does not get back in is not a disaster, the run goes on without it as before. But send
all three `desync_log.txt` files and `server/relay_log.txt`, because the reason is in them. If players
are disturbed by it, put an empty `mo_noback.on` in the SERVER box's pack folder and restart its
game.

**The rest of the world and the gold put right (dev123 and dev124, passed on 23 December 2026).**
No need to repeat it unless something about it changed. This breaks
something near a player every ten seconds, on one game only, for the first minute of each floor.
The run header on all three machines should say `serverworld=on` and `servergold=on`.

1. Put an empty file named `mo_world.on` in the pack folder on **PLAYER 2's** machine only.
   Start a run from 1-1 with both players. Stand still near some items for the first minute. Touch
   nothing that changes but the gold bar.
2. On PLAYER 2's screen only, every ten seconds, in this order: an item is gone, there is a gold
   bar too many next to somebody, a block is broken, a monster drops dead, an item lies
   somewhere else, a monster is gone. If there is nothing of the kind, that turn is skipped.
3. Each one should be as before **within about five seconds**, without a pause. Compare the two
   screens: same items, same blocks, same monsters in the same places.
   - **The gold bar:** somebody takes it at once, before it goes. PLAYER 2's screen shows 500 more.
     Within about five seconds both screens must show the same gold again.
   - **The block:** it and the ones next to it look as they did before.
   - **The monster:** it comes back, also if it is a fish.
4. Then play the floor to the end. Pick up something that came back, and open it if it is a
   crate. Walk over a block that came back.
5. Delete the file. Put it in the **SERVER box's** pack folder and play one more floor. It now
   happens on the server's screen only. The server must stay in the run. Its gold must go back to
   what both players have.
6. Delete the file.

**Pass:** both screens are the same after each one, and so is the gold. The log of the machine with the file has
`PART (mo_world.on)` and then `MENDED`, and for the gold `GOLD from`. **Fail:** something stays wrong or comes twice, something
vanishes that was right, a monster stands in a wall, the game stutters, or a game closes. Send
all three `desync_log.txt` files, and `crash_frame.txt` if one closed. Then put an empty
`mo_noworld.on` in the SERVER box's pack folder and restart its game: that turns this off for the
room, and `serverworld=off` shows it.

In normal play without the file, a `MENDED` or `GOLD from` line on any machine means a real
difference was put right: please send the three logs then, even if play felt fine.

**A player brought back during a level (dev121, bag fixed in dev122).** This makes something
go wrong on purpose, on one game at a time. It takes three floors. The run header on all three
machines should say `servertakes=on`. On 23 December 2026 the player came back and the curse
went, but one player sometimes had too many bombs and ropes afterwards. With dev123 that was
right too. There is no need to play this one again, unless something looks wrong.

1. Put an empty file named `mo_part.on` in the pack folder on **PLAYER 2's** machine only.
   Start a run from 1-1 with both players.
2. **First floor.** Ten seconds in, PLAYER 2 drops dead on **their own** screen only. On
   PLAYER 1's screen nothing happens. Within about three seconds the game stops for a
   moment, and PLAYER 2 is back where PLAYER 1's screen has them. Check that PLAYER 2 can
   move, whip, throw a bomb and leave by the door, that the camera follows them, and that no
   ghost and no second PLAYER 2 is left. **Bombs and ropes of both players are the same as
   before**, also after both walked over the place where it happened. A short second stop
   within two seconds is normal.
3. **Second floor.** PLAYER 2 is cursed on their own screen, and is not any more within
   about five seconds.
4. **Third floor.** The same with poison.
5. Delete the file. Put it in the **SERVER box's** pack folder and play three more floors.
   It now happens to PLAYER 1, on the server's screen only. The server must stay in the run.
6. Delete the file.

**Pass:** each one is put right, and the run goes on. The log of the machine with the file
has `PART` and then `TAKEN from`. **Fail:** PLAYER 2 stays dead, comes back twice, cannot be
moved or is stuck, the pause is longer than about three seconds, or a game closes. Send all
three `desync_log.txt` files, and `crash_frame.txt` if one closed. Then put an empty
`mo_notake.on` in the SERVER box's pack folder and restart its game: that turns all of this
off for the room, and `servertakes=off` shows it.

In normal play without the file, a `TAKEN` line on any machine means a real difference was
put right: please send the three logs then, even if play felt fine.

**The same dice, and the whole world compared (dev120, passed 1-1 to 7-2 on 23 December
2026).** Nothing to do but play.

1. The run header on all three machines should say `shareddice=on`. If it says `off`, one
   game or the relay is not up to date, or has a `mo_nodice.on`.
2. Play a normal run of at least four or five floors, with monsters, shops, bombs and
   broken blocks. It should look and feel as before: monsters move and turn, crates hold
   different things, torches flicker.
3. Send all three `desync_log.txt` files **even if the run was good**. The end of each
   floor in the server's log now says which monsters, items or blocks were not the same
   on a player's game. That decides what gets put right first.

**Fail:** monsters that all move alike or stand still, a crate or shop that is the same
every time, a new stutter every two seconds, or more desyncs than on dev119. Then put
an empty `mo_nodice.on` in the SERVER box's pack folder, restart its game, let everyone
join the new room and say whether it is gone. The header should then say
`shareddice=off`.

**Check first that the server stays, and that a door opens without it (new in
dev116).** Play a normal run of a few floors. If a player dies, let the others play
on for at least ten seconds, near water if there is some. The SERVER box must stay in
the run: "The server stepped out" there is a **fail**. Then, on a later floor, end
the SERVER box's game in Task Manager as both players walk into the exit. Leave the
relay running. Both players should wait at the transition for about 5 seconds, see
"The server stepped out of this run", and load the next floor together. More than 10
seconds, or two different floors, is a fail. Keep the relay log and all three
`desync_log.txt` files if either fails.

**If the server's game closes by itself**, copy `crash_frame.txt` and
`crash_notes.txt` from its pack folder **before starting the game or updating the
pack**. After one relaunch they are `crash_frame.prev.txt` and
`crash_notes.prev.txt`. Leave `mo_trace.on` in place on that machine. Also send the
Reliability Monitor details (end of test 11): the exception code and its data say
whether the game ended itself (`c0000409`, `7`) or read bad memory (`c0000005`).

**The server without sound callbacks (new in dev117).** On the first floor of a run
the SERVER box's `desync_log.txt` should say `set_vanilla_sound_callback +38 (kept
from the engine)`, or another number with other mods. The players' logs have the
number alone, and their sound is as before. If the server now steps out of runs it
used to stay in, put an empty `mo_soundhooks.on` in its pack folder, restart its
game and say so.

**Bombs and ropes during a level (dev115).** The run header
on all three machines should say `serversupplies=on`. Play 1-1 to 1-4 normally,
with both players throwing bombs and ropes in quick succession and picking some
up. Every count on screen should follow what you did. A count that jumps by
itself, or a bomb that comes back or disappears, is a **fail**: note who, the
floor and the time, and keep all three `desync_log.txt` files. If the games
agree, nothing about supplies is logged. That is a pass. A line `SUPPLIES from
the server ... bombs 4 -> 3` means a real difference was found and corrected:
please send the three logs then, even if play felt fine.

**Health during a level (dev118).** The run header on all three machines should
say `serverhealth=on`. Play normally and watch the hearts: each change should follow
something you saw, such as a hit, a turkey or poison. Hearts that move by themselves, or
a player who drops dead with no cause, are a **fail**: note who, the floor and the time,
and keep all three `desync_log.txt` files. Nothing in the log is a pass. If a
`SUPPLIES from ... health 4 -> 3` line appears, on any machine, a real difference was
corrected: please send the three logs, even if play felt fine.

**A spelunker put back by the server (dev119, passed both ways on 23 December 2026).**
No need to repeat it unless something about it changed. This one makes a difference on
purpose, so it takes a minute and does not wait for a real desync.

1. Put an empty file named `mo_nudge.on` in the pack folder on **PLAYER 2's** machine
   only. Start a run and keep PLAYER 2's spelunker on open, flat ground.
2. Ten seconds into the floor PLAYER 2's own game moves that spelunker a tile or two
   to the side. The other screens do not show it.
3. Stand still, or walk normally. Within about four seconds the spelunker jumps to
   where the other screens have it, and all three agree again. Hanging on a ledge or
   rope, or being in the air at the wrong moment, makes it take a few seconds more.
4. Delete the file, put it in the **SERVER box's** pack folder instead, and play one
   more floor. PLAYER 1's spelunker jumps on the server's screen only, and jumps back.
   The server must stay in the run.
5. Delete the file.

**Pass:** it comes back each time, the camera stays with it, and nobody dies or gets
stuck in a wall. The log of the machine with the file has `NUDGE` and then `PLACED by`.
**Fail:** it does not come back within about ten seconds of standing on the ground, it ends up in a wall, the
view jumps to a corner of the map, or the server steps out. Send all three
`desync_log.txt` files then. In normal play without the file, a spelunker that jumps
by itself means a real difference was corrected: send the logs, even if play felt fine.

**Then check server-controlled doors.** Start with both players and the
simulation game. Spend a bomb or rope before leaving 1-1. Pause briefly on
one transition while the other player is ready. Check that everyone loads
the same floor once, with the correct supplies. At a branching exit check
that all three games take the same route into World 2. If a player dies,
check the next revival and the surviving player's supplies.

Take a held item through a door and check it on both games. Drop it before
the next exit and check that it stays gone. If a mount, power-up, curse or
poison comes up naturally, check that too. Pay attention to the first floor
after a restart.

The run header should also say `serverfloors=on` and `servergear=on`. For a normal door look for one
`floor_go` in the relay log, `sent` on the simulation game and `applied`
on both players with matching run ID, screen and destination. The relay
counts gear records sent and each client counts records checked. Expect
`gear=2` with two active players and complete inventories. Normally
`changes=0` means the player already agreed. A cutscene may say
`release only`. A long door wait, unexpected change, wrong destination or
lost supplies is worth investigating. No log upload is needed for a good run.

**Check the same door after restart.** Let both players sit in the lobby for
about three seconds. Play until a party wipe, then Quick Restart from the
death screen. On 1-1, move around for about four seconds and have both
players vote for Instant Restart. Keep all three games running throughout.
On the new 1-1, take a different route for at least 15 seconds. Play through
the exit if possible. Repeat the Instant Restart once more.

If a problem occurs, keep the relay log and each game's `desync_log.txt`. The `inputepoch=`
number should agree across all games for each start and increase at each
restart. Check for position mismatches or corrections, especially around
frames 240, 360 and 480. A brief wait at frame 6 is normal. Report a wait
there if the log already shows inputs hundreds of frames ahead.

Check the relay's `input delay` line for `stable` or `standard` and compare
it to `inputdelay=`
on all three machines. A standard start is valid if the ping varies.
Look for `input timing` at frame 120 and every 600 frames thereafter.
`waits`, `wait_ms` and `guessed` are cumulative for this screen. The
checkpoint figures cover this game session. With rollback off both
`guessed` and `session_prediction_saves` should be zero. Note any stutter,
sluggish controls or waits at doors and whether the server stayed in.

1. PLAYER 2 joins the same code the same way. (One player machine only? Turn on
   TEST PLAYERS on PLAYER 1 before joining, and skip the checks that need a second
   human.)
2. Start a run. Play **1-1 through to 2-1 at least**, ideally further. Do the things
   that have desynced before: shops, a back-layer door, Mama Tunnel, deaths, carrying
   each other.

**Check:**
- [ ] Both players and the SERVER box show the same run, all the way through. In
  the SERVER box's `desync_log.txt` the floors keep coming (`---- FLOOR seq=...`)
  and nothing says `stepping out`.
- [ ] No desync popups. If one appears, note the floor and time and keep playing:
  With automatic recovery on, look for `AUTO RESYNC FLOOR` in the affected
  player's log and `this floor sent again` on the server. Check that the whole
  party returns to the same floor together and the floor does not loop.
- [ ] Note how often players see **WAITING FOR THE SERVER**, and for how long. A
  moment at a door is expected if the server's PC is slower than the players'.
  For long or frequent waits, check the server's frame rate and whether
  the relay received a matching `floor_go`.
- [ ] If a player dies, the run goes on for the other and the server keeps up
  (room EVVR's fell behind and got stuck a floor after a player died).

If a door fails, keep `desync_log.txt` from all three machines and the relay log.

---

## 6. Leaving, crashing and restarting (~20 min)

Do these in order, in one session, with both players and the server.

| # | Do this | You should see |
|---|---|---|
| 6a | Mid-run, both players vote an **instant restart** | A fresh run starts for everyone, the SERVER box included. |
| 6a2 | Let the whole party die (a wipe). Watch the SERVER box: it must **stay on its death screen**. Then PLAYER 1 (the lobby host) presses **Quick Restart** on the death screen | The SERVER box stays on the death screen until the restart, then starts the new run at the same moment as the players, not a second behind. Play to 1-3: no "the server stepped out" message. (Room MQWI's server went to the camp here, built a different 1-2, and stepped out.) |
| 6a3 | Wipe again. This time both players go to the **camp** (continue on the death screen), and PLAYER 1 starts from the main door | The SERVER box goes to the camp a moment after PLAYER 1 does, and the run starts with it. If players see "Waiting a moment for the server to get here...", note how long it lasted. |
| 6b | PLAYER 2 picks **End adventure** | PLAYER 1 plays on alone and the SERVER box keeps mirroring PLAYER 1. |
| 6c | PLAYER 2 joins again by the same code and waits in the camp | PLAYER 2 comes in at the next door PLAYER 1 goes through. PLAYER 1 does not wait. |
| 6d | **Close the game on the SERVER box** mid-floor (leave the relay running) | Within about 5 s both players get "The server stepped out of this run — playing on without it" and carry on. Up to a minute later they also get "The server left". The run doesn't stop: this is the fallback to normal lockstep. Started again, the server comes back at a later floor (test 5). |
| 6e | Both players quit to the main menu, then restart the SERVER box's game (flag still there) | It opens a room again (test 3's checks). The players' room from 6d closed when the last of them left, so a fixed code is free again. |
| 6f | Both players join the new room and start a run, then **both** quit to the main menu | Within a few seconds the SERVER box shows "Run over -- waiting for players" and is back in the camp. |
| 6g | Both players join again by the **same code** | A new run starts normally. |
| 6h | End the SERVER box's game process in Task Manager mid-floor. Leave the relay running. | Within about 5 seconds both players see that the server stepped out. They should be able to finish the floor and take the next door together. |

Each one that doesn't happen is a fail. Save `desync_log.txt` from every machine
and `server/relay_log.txt` from the SERVER box, noting which step it was.

---

## 7. Compare: player host vs. simulation server (the real result)

Same two players, same mods (the content mod you care about, e.g. 2.5), the same
amount of play each time.

1. **Three runs hosted by a player** (as in test 2), each to 2-4 or a party wipe.
2. **Three runs with the simulation server** (as in test 5), same length.
3. For each run, write down: deepest floor, number of desync popups, number of
   resyncs, and any crash.

Save every `desync_log.txt`. Rename each after the run so they don't overwrite each
other (e.g. `host_run1_P1.txt`, `sim_run2_SERVER.txt`).

**The answer phase 1 is after:** fewer desyncs with the simulation server means it
earns its place. The same means the desyncs are in the players' own games, not
the host's, and that's what phase 2 targets.

---

## 8. Snapshot experiment, solo (each PLAYER machine, ~15 min)

Not in a room: this test jumps your game back in time, which would break a
networked run.

**8a. Without content mods**

1. Disable all content mods (keep Modded Online enabled). Restart the game.
2. In the pack folder, create an empty file **`mo_snapshot.on`**.
3. Start an ordinary **single-player** run from the normal main menu. Don't use
   MODDED ONLINE.
4. On each of the first three levels: about **3 seconds** after the level starts,
   keep busy for the next **5 seconds**: run, jump, whip, throw something, drop a
   bomb, hit an enemy. Then the game **jumps back about 5 seconds** and replays
   your moves by itself. **Don't press anything during the replay** (it ignores
   you anyway). Keep playing normally once it's done.
5. Quit after level 3.

**8b. With your content mod**

Re-enable the content mod (e.g. 2.5) as you normally run it with Modded Online,
restart the game, delete the previous `mo_snapshot_*` files, and do 8a steps 3–5 again.

**What to read:** `mo_snapshot_report.txt` in the pack folder. For each round trip:

```
  load restores what was saved: IDENTICAL / DIFFERENT ...
  replay reaches the same world: IDENTICAL / DIFFERENT ...
```

**Save** (separately for 8a and 8b): `mo_snapshot_report.txt` and every
`mo_snapshot_trip*.json`.

**If the game crashes** when it jumps back, that's a result too. The report's
last line will say `about to load`. Save the report and `spelunky.log`.

---

## 9. Snapshot experiment, across machines (during a networked run)

Easiest to do alongside test 5.

1. Put `mo_snapshot.on` in the pack folder on **both PLAYER machines and the SERVER
   box**, then restart all three games (the flag is read at start).
2. Play a networked run as in test 5, for at least four floors.
3. Collect every `mo_snapshot_s*_slot*.json` from all three machines into **one
   folder** on one PC.
4. In a command prompt in the pack folder, run:

   ```
   py tools/snapshot_diff.py --pairs C:\path\to\that\folder
   ```

**What to read:** for each floor, `IDENTICAL` or the fields that differ, and a
size line: entity count, compressed size, whether it fits one 32 KB datagram, and
the bandwidth.

**Save:** the tool's output (`... > snapshot_diff.txt`) and the folder of dumps.

---

## 10. Rollback self-test, solo (each PLAYER machine, ~10 min)

**Optional since dev97.** The drills in test 11 make the same check in the room, and
earn the same PASS. Run this one to see the self-test's own report, or on a machine
you want to check before taking it into a room.

Phases 2 and 3 need a game to go back a couple of seconds and play them again, all
inside one frame. This test checks, on your machine and with your mods, that doing
that lands on the same world the first play did. **Nothing of phases 2 and 3 is used
in a room until this has passed** on that machine with those mods. Like test 8, it's
never run in a room.

**10a. Without content mods**

1. Disable all content mods (keep Modded Online enabled). If `mo_snapshot.on` is
   still in the pack folder, delete it: the self-test doesn't run while it's there
   (both use the game's save slots).
2. In the pack folder, create an empty file **`mo_rollback.on`**. Restart the game.
3. Start an ordinary **single-player** run from the normal main menu. Don't use
   MODDED ONLINE.
4. Play the first three levels normally, and keep busy: run, jump, whip, throw
   something, drop a bomb, hit an enemy. About **2 seconds** into each level the game
   remembers where it is; **2 seconds** later it goes back there and plays those 2
   seconds again by itself, all inside one frame. You'll see a short freeze and
   nothing else: if it worked, the world after the freeze is the one you were in.
5. Quit after level 3.

**10b. With your content mod**

Rename 10a's `mo_rollback_report.txt` and `mo_rollback_verdict.txt` (e.g.
`t10a_P1_rollback_report.txt`), re-enable the content mod (e.g. 2.5) as you normally
run it with Modded Online, restart the game, and do 10a steps 3 to 5 again.
**This is the verdict that counts:** a room uses rollback only with a PASS measured
with the same mods, on the same **rollback revision**. A new build that doesn't change
rollback keeps the verdict. When one does, a room says so on screen at the first level
("Rollback off: the self-test was run on rollback revision ...") and 10b needs doing
again. The test needs all three levels: quitting after one leaves no verdict.

**What to read:** `mo_rollback_verdict.txt`. Its first line is `PASS`, or `FAIL: ...`
and why. Then `mo_rollback_report.txt`, for each level:

```
trip 1 on ..., 120 frames:
  the load puts back what was saved: IDENTICAL / DIFFERENT (...)
  the replay reaches the world the first play did: IDENTICAL / DIFFERENT
    (what differs, if anything)
  120 update_state() calls in ... ms (... ms a frame); per call: PRE_UPDATE 1.00, POST_UPDATE 1.00, GAMEFRAME 1.00 (the engine's own: 0.01)
```

and at the end `VERDICT: PASS ...` or `VERDICT: FAIL -- ...`. Under each trip, `the
random streams while it recorded` lists where the game's random streams were drawn
from, frame by frame. Send the whole report either way. The **ms a frame** says
how long a correction freezes the game: 30 frames at 0.5 ms each is 15 ms.

**Save** (separately for 10a and 10b): `mo_rollback_report.txt` and
`mo_rollback_verdict.txt`. **Leave 10b's verdict file in the pack folder**: tests 11
and 12 need it. Once it says PASS, solo games don't run the test again.

**If 10a passes and 10b fails,** the report names what the content mod keeps that
the game's save doesn't (the entities and fields that differ, or "the hosted mods'
run state"). That's the next thing to build: stop here and send both reports.

**If the game crashes** at the freeze, that's a result too. The report's last line
will say `about to load`. Save the report and `spelunky.log`.

---

## 11. Rollback in a room (~45 min)

No singleplayer test is needed first any more (dev97): the drills are the test, in the
room itself. The SERVER box needs the same build as the players, but no
`mo_rollback.on`: it's the reference, so it corrects the players and never itself.

**Setup, on both PLAYER machines:**

1. Delete any old `mo_rollback_report.txt` and `mo_rollback_verdict.txt`. (An old
   verdict no longer counts anyway: this build is rollback revision 26. Deleting them
   keeps the files to this session.)
2. Put this line in `mo_rollback.on`:

   ```
   drill=10
   ```

3. Put an **empty** `mo_trace.on` next to it, for crash hunting, **on all three
   machines, the SERVER box included**. Only the players get `mo_rollback.on`.
   If a game closes by
   itself, its `crash_frame.txt` and `crash_notes.txt` say what was running. The log
   can't: room XYSS's player 2 closed at the exit of 1-1 with nothing in any log, and
   room XWKS's server game stopped while loading 2-3 the same way.

   Since dev105 an empty `mo_trace.on` is the **light** trace: it marks Modded
   Online's own callbacks, and one mark (`IN+ mod ...`) for each run of the content
   mod's callbacks, not one for every call. Until dev105 every call of the content
   mod wrote to the disk twice. In room ZMAQ that slowed the server's game to 24 to 43
   frames a second in world 2, and the players froze for it every two to three
   seconds. **Don't put the word `full` in the file** unless a crash has come back
   with an `IN+` mark and you are asked to: `full` marks every call, as before, and is
   that slow. Each log's header says which is on (`frametrace=ON ..., light: ...`).
4. Restart every game.

**Check the message at the start of the first level** on each player's screen:

- `Rollback drills on, every 10 s: corrections start after 6 identical ones`: you're
  testing.
- `Rollback on: corrections, a drill every 10 s`: also testing (that machine has a
  PASS already).
- `Rollback off: ...`: you're not. Stop and send that machine's
  `mo_rollback_report.txt`.

**Reading a stream-only FAIL (dev110).** Look for `random streams only` in
the verdict and `moved in original only`, `moved in replay only` or `moved in
both` in the report. Save the following `back on the world it left` line too.
A failed replay disables rollback. Check the live position logs separately.

**First run after launch.** Start from camp on all three freshly
launched games. Keep the first attempt in the logs even if the floors differ.
Check the entrance, water and layout before moving. If they differ, have both
players vote for Instant Restart and compare 1-1 again. Keep both attempts.
Compare the `first load:` lines across machines, then `gen[pre]`, `gen[post]`,
the floor's entity digest and the level callback counts. Look for the room,
slot and run number in each rollback report.

**11a. Drills: a rollback that should change nothing**

Play a run with the simulation server as in test 5, to 1-4 at least. Every 10 seconds
of a level, each player's game goes back about 2 seconds and plays them again, all
inside one frame. You'll see a short freeze, up to a few tenths of a second, and
nothing should change. **Listen** at the freezes too: if sounds repeat, stack up or
cut out, note it.

If a player's game closes during a level load, the others wait before it's dropped: 20
seconds, longer if that machine has needed more than 7 for a floor so far, and a minute at
the first load. A game that's loading sends nothing, so the relay can't tell a crash from
a slow floor.

After 6 drills in a row come back identical (about a minute of play), the game says
`Rollback: 6 drills came back identical -- corrections are on` and writes its own PASS
in `mo_rollback_verdict.txt`. If a drill comes back different, the game goes back to
the world it had before the drill, so it stays in step with the others, and says
`Rollback: a drill came back different -- rollback is off here`. Drills stop on that
machine. Only if going back doesn't put the world right, or a position check
disagrees in the next 6 seconds, is the floor resynced, and then it says `...
resyncing the floor`. Note the time either way.

Since dev104, for the rest of a floor where a drill came back different, the server
judges that player's world: if it disagrees, it **doesn't step out** of the run as it
did in rooms ZRWX and JOSE. Instead that player's floor is resynced from the server's.
On the SERVER box's `desync_log.txt` that's `CHECKSUM at s:f: every player agrees (...)
and the server does not (...), but N of them had a drill come back different on this
floor: the server holds, and they are told`. On the player's it's `CORRECTION from the
server for s:f ...` with what differed, then `a drill came back different on this
floor: resyncing the floor from the server's`. **Note whether the server stays in the
run after a drill that came back different.**

**What to read:** each player's `mo_rollback_report.txt` has one line per drill,
`drill N at s:f: the replay came back to the world it left: IDENTICAL`, or what
differs, and then `back on the world it left: IDENTICAL`. That checks every entity,
not only the spelunkers the checksums look at. A drill that came back different
also names what's missing and extra by type (`missing: 419 ITEM_LAMPFLAME x1, ...`)
and says where its replay first parted from the first play: `the replay first parted
from the first play at s:f, after its update (frame N of the 119 replayed): ...`,
then `then at s:f, ...` for each thing that parted later (each random stream, the
camera, the liquids, the number of entities). A drill that wasn't made says why:
`drill at s:f not made (N so far): ...` (the first three, then every tenth). In
`desync_log.txt`: `rollback drill at <floor>:<frame>`, then `rollback: replayed offsets
A..B for 1 request(s): ok, ...`. A resync shows as `resync of this floor (...) asked
of the world host`, or `NOT asked for: ...` and why.

Every drill also says which entities came and went in the stretch it played again:
`(its stretch: 3 entities came and 1 went, 1 and 0 of them of types a hosted mod's
spawn callbacks watch)`. A drill that came back different lists them by type, `*`
marking the types the content mod's spawn callbacks watch, and names each entity
that differs on a line of its own.

Since dev102 a load also sets the entity hooks right, whatever mod put them there
(see PHASE2_3.md, "Entity hooks across a load"). The report's first lines say
`entity hooks: watched on N entity metatables`, and once a run, `entity hooks: a read
of an entity's field costs X ns watched, Y ns unwatched`. Each drill adds
`(entity hooks over its loads: N turned off, M turned back on, K hooked again)`. If
the game runs noticeably slower than on dev101 with `mo_rollback.on` present, note
it, and add a line `hooks=0` to `mo_rollback.on` to compare. That turns the watch
off, and the drills go back to dev101's behaviour. `entity hooks: NOT watched` with a
reason means the watch took itself off: send the report.

Since dev103 a load also puts back the content mod's own Lua state (its counters,
flags, tables and closures) and the callbacks it set or cleared since the save,
whatever the mod (see PHASE2_3.md, "A hosted mod's own state across a load"). The
report's first lines say `hosted mods' Lua state: kept by every save, with what they
registered`. At the first checkpoint it adds `hosted mods' Lua state: the first save
kept N tables, ... a capture took X ms`. **Send that line whatever happens**: it's
the first measurement of how big 2.5's state is. Each drill adds `(hosted mods over its
loads: Lua state put back in N tables and M upvalues; K of their registrations shut,
L opened again)`.

Since dev104 each drill also adds `(hosted mods' Lua state since the last drill: N
captures, X ms on average, Y ms at worst; ...)`: what the checkpoints cost since the
last drill. **Send those lines too.** In room JOSE the first capture took 62 ms on one
game and 135 ms on the other.

Since dev106 a load also puts back every entity's `user_data`, which Overlunky keeps
out of its save states (see PHASE2_3.md, "An entity's `user_data` across a load").
The report's first lines say `entity user_data: kept by every save; every load puts
each entity's back`. At the first checkpoint it adds `entity user_data: the first save
found one on N entities (...)`. **Send that line whatever happens**: N says whether
2.5 keeps anything there at all. Each drill adds `(entity user_data over its loads: N
put back, M cleared, ...)`. To compare, add a line `userdata=0` to `mo_rollback.on`:
that turns it off, and the drills behave as on dev105.

If the game hitches every 2 seconds with `mo_rollback.on` present, and didn't on
dev102, note it. Add a line `luastate=0` to `mo_rollback.on` to compare: that turns
it off, and the drills behave as on dev102. `hosted mods' Lua state: NOT kept` with a
reason means a capture couldn't be made: send the report.

Since dev105 every machine's `desync_log.txt` also says what happens to each
spelunker on the frame it happens: `SPELUNKER p1 at 15:1723: health 1 -> 0 | at
8.96,92.49`, and the same for a layer change, a mount, a held thing, and a spelunker
that is gone or back. If the server steps out, these lines in the three logs show the
first frame the worlds parted and what it was. **If you see a player take a hit or die
on your screen and not on the other player's, note the time.**

Since dev108 every floor's block in every machine's `desync_log.txt`, the SERVER box's
too, has a line `hosted mods' Lua state: T tables, F fields and upvalues held
strongly; ...`. A player's log says `HOSTED LUA STATE on seq N DIFFERS in size from
the world host's` on the first floor where the counts differ in a run. **Note that
floor** and compare it with the first difference in the world or the players.
BSKU had different counts even when the worlds agreed and every drill matched.

**If a player crashes**, copy `crash_frame.txt` and `crash_notes.txt` from their
machine before launching the game again. With an empty `mo_trace.on`, look in
the notes for `pN gone at S:F`. On the frame a body disappears, dev109 marks up
to 512 individual hosted calls in the frame file. Send both files even if the
note is missing.

**If the SERVER box's game freezes or goes black**, don't relaunch it before you have
copied its `desync_log.txt`, `crash_frame.txt` and `crash_notes.txt` somewhere: the
next launch writes over them. Since dev106 its `desync_log.txt` ends with the phase of
the load it had reached (`load: PRE_LEVEL_DESTRUCTION`, `load: POST_LAYER_DESTRUCTION
0`, ...). Note what was on its screen and whether the window still answered.

**If the players freeze every few seconds** with `holding for the simulation server:
it is 181 frames behind` in their logs, the server's game is too slow. Look at the
`PROFILE frames=N in 10.0s` lines in the SERVER box's log: N should be near 600. Note
what else is running on that box.

**Pass:** no crash and no desync popup, every drill `IDENTICAL`, and no `CORRECTION
from the server` or position mismatch in that player's log in the few seconds after a
drill. **Fail:** any of those. A rollback that should change nothing changed the
world.

**11b. Real corrections**

Once a machine has said `corrections are on`, keep playing: from then on the server's
corrections are taken on that machine. The drills can stay on. Play as deep as you
can, doing what has desynced before (shops, back-layer doors, Mama Tunnel, carrying
each other). A run may go by with no corrections at all: that's a pass too.

**What you should see:** mostly nothing. When a player's spelunkers drift from the
server's, that player's game freezes for a moment and carries on with the server's
positions. Before, the floor was resynced.

**What to read,** in `desync_log.txt`:

- SERVER box: `CORRECTION sent for <floor>:<frame> to slot(s) ...`. Since dev104,
  whenever every player disagrees with the server, a line `at s:f: the server ... |
  slot N ... | ...` also gives both sides' spelunkers (position, health, layer,
  mount) and which random streams differ.
- That player: `CORRECTION from the server for ...` with what differed (e.g. `p1 x:
  ... here, ... on the server`), then `rollback: replayed offsets A..B for 1
  request(s): ok, ...`. Or `not made in place (...): resyncing the floor` and why.

**Pass:** no crash; after a correction the players' positions agree again (no
desync popup); a floor is resynced only where the log says why. **Fail:** a crash at
a freeze, a desync popup after a correction, or the same player corrected again and
again.

**Send,** from all three machines: `desync_log.txt` and `mo_rollback_report.txt`, plus
each player's `mo_rollback_verdict.txt`, and the SERVER box's `server/relay_log.txt`.
If a game closed by itself: its `crash_frame.txt`, `crash_notes.txt`, `spelunky.log`
(Spelunky 2 folder), and the `desync_log.txt` of its *next* launch, whose first lines
say how the crashed one ended. On Windows, Reliability Monitor (search the Start
menu for "reliability") lists the crash with the module it died in: a screenshot of
its details helps.

---

## 12. Optional prediction trial (dev139)

1. First play test 5 without rollback. Keep its logs for comparison.
2. On the players only, qualify with a revision 26 PASS for the same mods
   from test 10b or 11. Check `checkpoint max ms` in `mo_rollback_verdict.txt`.
   At 6 ms or above, keep ordinary play. A PASS alone cannot make a slow
   checkpoint cheap. Leave the server on `mo_server.on` alone.
3. Replace the players' `mo_rollback.on` contents with just `predict=4`.
   Restart all three games. Leave out `every`, `drill` and `force`. This
   uses spare engine slots and leaves periodic corrections off.
4. Play to 1-4. Check `mo_rollback_report.txt` for `corrections off,
   prediction ON, up to 4 frames` or `on-demand prediction off` with a
   reason. The latter means the game is waiting for confirmed inputs.
   Compare `input timing` on similar floors. On a clean link no predictions
   may be needed. A positive `guessed` count shows actual use.
5. Keep all three desync logs, player reports and verdicts, and
   `server/relay_log.txt`. Note the room and floor of any snap, hitch,
   crash, desync or server handoff. A pass needs smooth play and matching
   worlds. Treat a run with zero guesses as an ordinary latency test.
   Remove `mo_rollback.on` and restart to return to ordinary play.

---

## 13. Afterwards

1. **Delete `mo_snapshot.on`** from every machine. The networked dumps cost a
   moment on every floor.
2. **Delete `mo_server.on`** from anything that isn't the SERVER box. A player game
   with it would try to become a server.
3. `mo_rollback.on` can stay: without a PASS for the same mods and build it does
   nothing in a room. Delete it to switch phases 2 and 3 off.
4. Send back, per test: pass/fail, your notes, and the files listed. Name each file
   after its test and machine (e.g. `t5_P2_desync_log.txt`).

## Results sheet

| Test | Pass/Fail | Notes |
|---|---|---|
| 2 Normal play still works | | |
| 3 Server reaches the camp by itself | | |
| 4 One player; server mirrors them | | |
| 5 Two players, 1-1 to 2-1+ | | |
| 6a Restart vote | | |
| 6a2 Wipe, Quick Restart: server comes along, no step-out | | |
| 6a3 Wipe, camp start: server follows to the camp | | |
| 6b End adventure | | |
| 6c Rejoin mid-run | | |
| 6d Server closed mid-run, players carry on | | |
| 6e Server restarts, new room | | |
| 6f Last players leave, server back to camp | | |
| 6g Rejoin same code | | |
| 6h Server's game killed mid-run, players carry on | | |
| 7 Desyncs: player host (3 runs) | | |
| 7 Desyncs: simulation server (3 runs) | | |
| 8a Snapshot solo, no mods: load / replay | | |
| 8b Snapshot solo, content mod: load / replay | | |
| 9 Snapshot across machines: identical? size? | | |
| 10a Rollback self-test, no mods: PASS? ms a frame? | | |
| 10b Rollback self-test, content mod: PASS? | | |
| 11a Drills: any popup, correction or sound glitch after one? | | |
| 11b Corrections: how many, and anything after them | | |
| 12 Prediction: smoother? twitching? popups? | | |

## Switch files

An empty file with one of these names in the pack's folder switches something, for this one game unless it says otherwise. Restart the game after
putting one there or taking it away. Turn on *File name extensions* in Explorer first: `mo_part.on.txt` is another file. **A released build** (its
version is a plain `2.0.0`) knows only those of the first table. All others do nothing there, because one player with such a file could spoil a room
of strangers.

| In every build | |
| --- | --- |
| `mo_server.on` | This game has no player and runs a room of its own: the simulation server (SERVER_MODE.md). Four letters on the first line are the room's code |
| `mo_host.on` | Which mods are played. The pack writes it itself from the ticks in Playlunky's options |
| `mo_trace.on` | Marks in `crash_frame.txt` for finding the cause of a crash. With the word `full` in it also at every call of a hosted mod, hundreds a frame, which is slow. Only while you are after a crash |
| `mo_dump.on` | Every entity of each floor in the log, to compare two machines line by line. About 190 KB for each floor |
| `mo_log.off` | No log at all |
| `mo_profile.off` | No times in the log |
| `mo_notextures.on` | None of a mod's own textures, if the game does not start with them |
| `mo_nojournalpages.on` | Nobody needs it any more: the journal never gets more pages than the game has for it, whatever a mod returns. With the word `restore` in it, it gets the game's own instead of a mod's, to compare. In a released build it also writes `mo_journal.txt` |
| `mo_nolights.on` | Back layers without the light around a player |
| `mo_nomenuhook.on` | The game's own ONLINE row stays as it is. **O** opens our menu |
| `mo_novanillaui.on` | Our menu in its older look |

| Makes a fault on this game, for test 5 | |
| --- | --- |
| `mo_count.on` | Other bombs, ropes, health and gold |
| `mo_nudge.on` | A spelunker is elsewhere |
| `mo_door.on` | Something else is wrong at every door |
| `mo_part.on` | A player is dead, cursed or poisoned |
| `mo_world.on` | An item, a block or a monster is gone, broken or elsewhere |
| `mo_late.on` | The connection fails again and again |
| `mo_back.on` | The simulation server steps out of the run. On its machine only |

| Turns something off for the whole room | |
| --- | --- |
| `mo_nojoin.on` | Coming into a run at a door |
| `mo_nocover.on` | The relay filling in for a late player |
| `mo_notake.on` | Taking spelunkers whole from another game |
| `mo_noworld.on` | Putting monsters, items and blocks right |
| `mo_nodice.on` | The same dice in every frame |
| `mo_noback.on` | The simulation server's way back into a run |
| `mo_noplace.on` | Putting a spelunker where the others have them. Only on the simulation server's machine |

| To find a cause, on one game | |
| --- | --- |
| `mo_nodeterminism.on` | A hosted mod gets the engine's own dice and clocks. This desyncs |
| `mo_nowrap.on` | A hosted mod's callbacks go to the engine without ours around them |
| `mo_nosweep.on` | What a mod parks outside the level stays there (SERVER_MODE.md, "Parked entities") |
| `mo_nolayerdoors.on` | Layer doors in a level do nothing |
| `mo_soundhooks.on` | The simulation server gives the engine a mod's sound callbacks after all |
| `mo_rollback.on` | Rollback and its tests, by what is written in it (tests 10 to 12) |
| `mo_snapshot.on` | The snapshot experiment (tests 8 and 9) |
| `mo_journalprobe.on`, `mo_menuprobe.on` | What the engine does with the journal or the menus, in `mo_journal.txt` and `mo_menuprobe.txt` in the pack's folder. What a mod's own journal gets is in `mo_journal.txt` without it too, in a test build |

## Testing alone (TEST PLAYERS)

Set **TEST PLAYERS** (MODDED ONLINE → SETTINGS, in a test build only) to 1, 2 or 3, and every room that you open gets that many players who stand still. Each is
a real client (`server/fake_player.py`) with a socket and a slot of its own on the real relay, so more spelunkers appear, the display gets more
rows, and layer doors, transitions, restarts and somebody leaving all run as with people. It needs Python on this PC. They are started as you
enter a lobby, so set the number before you host.

- **Instant Restart works alone.** Each of them votes yes once as soon as it sees your vote.
- **They cannot show that two games agree.** They simulate nothing, so they send no checks. A real desync takes two real machines.
- They send what they press about two seconds ahead, so your game never waits for them. If it stutters all the same, look for a `mo_trace.on`.
- **Set it to OFF for normal play.** The number is kept, and you would bring them into a friend's room. The game says so when it does.

By hand, which is how to give one buttons to hold:

```
py server/fake_player.py 127.0.0.1 26000 ABCD --name Tester --hold right+jump
```

Ctrl+C in its window ends it. `py server/test_fake_player.py` tries it against the real relay.
