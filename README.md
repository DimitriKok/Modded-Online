# Modded Online

Online co-op for Spelunky 2 with your script mods, for 2 to 4 players. It was built with Spelunky 2.5 and runs any mod that is a Lua script.
Your mods stay as they are. The only thing that Modded Online ever writes into their folders is their save, and only if you let it ([Settings](#settings)).

There is nothing else to install, no port to forward and no server to run. You open a room, your friends type in its code.

## Install

You need Spelunky 2 for Windows with **Playlunky 0.18.0 or newer**. For Linux and the Steam Deck see [below](#linux-and-steam-deck).

1. Unpack Modded Online into `Spelunky 2/Mods/Packs`, so that you have `Mods/Packs/<any name>/main.lua`. If you have a version 2 already, put the new one
   [into its folder](#a-new-version). If you have the first Modded Online (version 1.0), take it out, because two of them cannot run together. Then install the
   mods again that you played with it: that one changed their files.
2. Start the game with Playlunky. In the main menu its options are at the right side of the screen, everywhere else **Ctrl+F4** opens them. **Tick the box
   at Modded Online.** Playlunky calls this mod *unsafe* because it uses the network and files, and leaves it off **at every start of the game** until you
   tick it.
3. Below it, tick the script mods that you want to play: *Play (name of the mod's folder) online*. Modded Online then runs them itself, and switches them off in
   `Mods/Packs/load_order.txt`. There they have to stay off, so do not switch them on again in Modlunky. Of the mods that have a folder named `Data`, `res` or
   `soundbank` tick only one: more than that it cannot run at a time.
4. If other script mods are on, switch them off, in Modlunky or with `--` before their names in `load_order.txt`. Skins, sprites and sounds that
   are no script can stay.
5. Restart the game and tick Modded Online again. Mods are loaded only when the game starts. The mods below it stay ticked. With a mod that has many pictures this
   start takes longer, because Playlunky converts them all once.

If something about your mods is not right yet, the bottom line of the menu in the next part says so. When you have updated one of them, the game may ask for one more
restart.

To play a mod without Modded Online again, take its tick away and restart the game. If it was already off when you ticked it, you also have to switch it on
again yourself. *Undo Modded Online's setup*, below the mods, takes all ticks away: press that before you remove Modded Online.

### Your progress in a mod

What you reach in a mod here stays. Modded Online keeps a copy of its own for each mod, and the mod's own is not touched. When you take the tick away your copy
waits, and with the next tick you go on where you were.

- When the game asks for a restart, go to its main menu first and close it there.
- **To go on in a mod without Modded Online**, press **SYNC SAVE DATA** in our [settings](#settings) before you take its tick away: that copies your progress into
  the mod. Whatever was there and did not come from here is kept.
- **When you come back** you go on from what you have reached without Modded Online since then. The game may ask for one more restart for that. If you had not
  pressed SYNC SAVE DATA after you last played it here, or if the mod was updated since, you go on from here instead. What you have reached without Modded Online
  stays in the mod's folder then, until you press SYNC SAVE DATA again. (Evenings in somebody else's room do not count. There you play on the host's progress.)
- **Before you give a mod's folder another name**, press SYNC SAVE DATA. Under the new name the mod goes on from what is in its own folder.
- Your progress is in the pack's folder: in the files with `.mo_` in their names, and in `savegame.sav` if there is one. If you delete that folder it is gone.

### A new version

Copy it over the old one, into **the folder that you have**, and delete nothing there: your ticks and your progress are in it. If the new one came in a folder of
another name, copy what is in that folder, and do not keep both.

Should you ever go back to an older one, press SYNC SAVE DATA before that. It looks for your progress in the mods' own folders only.

## Play

Main menu → **MODDED ONLINE**. That is the game's own Online row. The game's own online play is still there, as **VANILLA ONLINE** at the bottom of that
menu. Keyboard and controller both work, but you need a keyboard to type a code or in the chat.

- **HOST → OFFICIAL SERVER** opens a room for your friends. Give them its code of four letters.
- **JOIN → OFFICIAL SERVER** goes to a friend's room.
- **MATCHMAKING → START QUEUE** finds strangers with the same mods. If nobody waits, **START NEW GAME** opens a room where others will find you, and **JOIN
  EXISTING GAME** goes to one that is already being played.
- **DEDICATED SERVER**, under HOST and JOIN, is a server of your own or a friend's. [HOSTING.md](HOSTING.md) has how to run one.

In the camp, in a room for friends, whoever opened it starts the run through the **main door**. In a room from matchmaking everybody goes through that door
once to say that they are ready, and it starts when all are.

**All of you need the same**

- version of Modded Online, and the same script mods in folders of the same name. The room lets nobody in with others, and says what to change.
- **settings of those mods**. Nothing checks this for you. Many mods build their levels by their settings, so with other settings you get other levels.
- **level packs**, if you use any. Those are mods without a script that bring levels of their own. Nothing checks this either.
- fresh start: **restart the game on all PCs before you play together**. Mods remember things from earlier runs, and then build other levels.

Skins, sprites, sounds and the order of the mods may differ.

## In a run

- **Instant Restart is a vote.** When everybody has pressed it within 20 seconds, all start again together. Until then you play on.
- **The pause menu does not stop the others.** Your spelunker stands still until you are back.
- **Leaving.** The others play on, whoever leaves, the host too. What you carried stays for them. **End adventure** leaves the room. If your game crashes, you
  are out after 8 seconds (between two runs after 15), and your place in the room is kept for about two minutes.
- **Coming in later.** Join a room that is in a run, or come back after a crash, and you wait in the camp until the others go through the next door. Then
  you are in, with empty hands. If you were in this run before you have your health and gold back. In a room from matchmaking, go through a door of the
  camp first: that says that you are ready.
- **A bad connection** stops nobody in a level. If the server does not hear you for a moment, it repeats what you pressed last, and your game catches up.
- **Back layers**: everybody can go through a layer door alone. The camera stays with your own spelunker.
- **Chat**: press **T**, type, **Enter**. **Esc** drops it.

## When the games differ

Every PC plays the whole world by itself, and only what you press travels. Now and then something comes out differently on one of them. The
server compares what the games report about every two seconds and has the odd one put right: health, bombs, ropes, gold, places, who is alive, what
you carry, monsters, items and blocks. A floor that came out differently is loaded again for everybody. Mostly you do not notice.

If it says **Desync detected** or something is wrong that stays wrong, restart the run together. If it comes back, restart the game on all PCs, and
compare the mods' settings.

## Settings

Under MODDED ONLINE → **SETTINGS**. The first start asks for the two about logs and save data.

| | |
| --- | --- |
| **HIDE ROOM CODE** | For streaming |
| **SYNC SAVE DATA** | What you reach in a mod here is kept apart from the mod's own progress. This copies it into the mod |
| **AUTOMATICALLY SYNC DATA** | Does that whenever the main menu comes up. Good if you play a mod with and without Modded Online in turn |
| **AUTOMATICALLY SEND LOGS** | After a desync your log goes to the server, and from there to the Discord channel of whoever runs it. It has the names of the players in the room and your list of mods. IP addresses and your Windows user name are taken out |
| **ENABLE DEBUG MESSAGES** | The messages of Modded Online and the mods, in the corner of the screen |
| **AUTO RESYNC FLOOR** | If everybody has it on, a floor starts again when one game is out of step and cannot be put right. All lose what they did on that floor |

They are kept in `config.json` in the pack's folder, and in `modded_online_settings.json` in the Spelunky 2 folder, where a new version finds them.

In a room everybody plays on the progress of whoever opened it, in the mods and in what is unlocked in the game, and in a run with that player's pet. Otherwise
your games would build other levels. What you reach there in a mod is theirs. Yours is as it was when you leave, whatever happens in that room. Only the very first
time in the camp, with a journal on the ground and the main door locked, is over for you too once you have been in a run that began through that door.

When whoever opened it leaves, the room is somebody else's, and from the next run on everybody plays on that player's progress. After a crash those who are left stay on it for two
minutes, and whoever opened the room has it again as soon as they are back.

## If something does not work

- **"Could not reach the server"**: are you online, and does a firewall keep Spelunky 2 from using the network? If matchmaking does
  not work either, the server may be down. Ask on Discord (**DISCORD** in the menu).
- **The main menu has no MODDED ONLINE**: tick the box at Modded Online in Playlunky's options. It is off at every start of the game.
- **"This Playlunky is too old to play online"**: get Playlunky 0.18.0 or newer.
- **"No room with that code on this server"**: a room is on one server. If your friend picked DEDICATED SERVER, you have to join there.
- **A mod does not run**: is it ticked under Modded Online in Playlunky's options, and did you restart the game since? The bottom line of our menu says what
  it knows. If the mod stopped with an error, the error is there too, and in `modded_online_boot.log` in the Spelunky 2 folder. No restart helps against that: ask on
  Discord, and send that file.
- **The game closes as you tick Modded Online**: that is when it starts your mods. Tick it once more after that. If it was one of the mod's own pictures, they are
  left out from then on. If the game still closes, put an empty file with the name `mo_notextures.on` into the pack's folder, or take the mod out of `Mods/Packs`.
- **The game's Online row is not MODDED ONLINE**: press **O** in the main menu.
- **Something else**: ask on Discord, and send `desync_log.txt` from the pack's folder. It is about the last time that you played.
  `desync_log.prev.txt` is the one before. If you could not connect, send `modded_online_connect.log`, and if the game closed as it started
  `modded_online_boot.log`. Both are in the Spelunky 2 folder. Do not report problems to the makers of the other mods while Modded Online is on.

## Linux and Steam Deck

Spelunky 2 runs there through Proton, and Modded Online with it. Install it as above. Older versions needed Python in the game's Proton folder, this one
does not.

- Make sure that `main.lua` is directly in the pack's folder and not one folder deeper.
- The first time you tick a mod with files of its own, setting it up takes a while longer than on Windows.

## A server on your own PC

**HOST → DEDICATED SERVER** with the server IP `127.0.0.1` starts one on your PC. This needs
[Python](https://www.python.org/downloads/): tick **Add python.exe to PATH** in its installer, and restart the game. Friends in the same network join with your PC's
address, others need UDP port 26000 forwarded to it in your router. [HOSTING.md](HOSTING.md) has more on it, for Linux too, and on a server that stays on.

## For developers

| | |
| --- | --- |
| [AGENTS.md](AGENTS.md) | Start here: how it works, a map of the code, how to test and publish |
| [SERVER_MODE.md](SERVER_MODE.md) | What the server decides, and all of its messages |
| [HOSTING.md](HOSTING.md), [server/DISCORD.md](server/DISCORD.md) | Running a server, and where it sends logs |
| [LOADER.md](LOADER.md) | How other mods run inside this one |
| [TESTING.md](TESTING.md) | What to try in the real game, and how to test alone |
| [CHANGELOG.md](CHANGELOG.md) | Every build |
| [PHASE2_3.md](PHASE2_3.md), [SNAPSHOT_EXPERIMENT.md](SNAPSHOT_EXPERIMENT.md), [HANDOFF.md](HANDOFF.md) | Rollback, which is an experiment, and history |

In short: each game simulates the whole world, frame by frame in step with the others (deterministic lockstep). They have the same seed, the same dice in every
frame, and one source of time. The server is a Python program without any packages that passes on the inputs over UDP, keeps the order of
everything that matters, and is the referee where the games differ. It never runs the game.
