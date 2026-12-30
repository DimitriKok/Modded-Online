# Running a relay

The relay is the server of Modded Online. Every online game talks to one: it opens the rooms, passes on what the
players press, and settles it where their games differ. It is one Python program without any packages. Spelunky 2 is not
needed on that machine, and nobody has to sit at it.

You do not need this to play. **OFFICIAL SERVER** and **MATCHMAKING** in the game go to a relay that is already there. This page is for a machine that
stays on, for yourself or for everybody. [On your own PC](#on-your-own-pc) at the end is for an evening with friends.

## What the machine needs

- **Ubuntu 20.04 or newer, or Debian 11 or newer**, with systemd and Python 3.8 or newer. The Python that Ubuntu comes with is fine.
- **UDP port 26000 open from the internet**, in the provider's network and in the machine's own firewall.
- One processor core for about 20 rooms of four (measured where this was built, see [How many rooms](#how-many-rooms) for your machine). The relay uses one, however
  many there are. 50 MB of memory, and about 1 GB of traffic for a room of four in an hour.

## Install it

1. Copy the `server` folder of the pack onto the machine. In PowerShell on Windows, from the pack's folder:

   ```
   scp -r server ubuntu@YOUR.SERVER.ADDRESS:
   ```

2. Log in there and start the installer:

   ```
   ssh ubuntu@YOUR.SERVER.ADDRESS
   sudo bash server/install.sh
   ```

3. At the end it says `Relay 1.0.40 runs, and starts by itself with this machine.` Ask it from your own PC, over the real line. In the pack's
   folder:

   ```
   py server\server_version.py YOUR.SERVER.ADDRESS
   ```

   `[OK] The server is running the same build as this pack.` is what you want to see. If there is no answer, go to [Nobody can
   connect](#nobody-can-connect). If your relay has another port than 26000, put it behind the address: `YOUR.SERVER.ADDRESS:26100`.

   This needs [Python](https://www.python.org/downloads/) on your PC. Without it ask with the game: **JOIN → DEDICATED SERVER** with that address and any code.
   `No room with that code on this server` means that the relay answers.

On a Debian without `sudo` become root with `su -` first, and leave `sudo` out of all that is here. `server` is in your own folder then:
`bash /home/YOU/server/install.sh`.

**If an older relay runs there**, the installer changes nothing. It says which process has the port, from which folder, what has started
it, and how to stop it. Stop it, and start the installer again. It also lists what would start the old one again with the machine, if it finds
anything. If the old one sent desync logs to Discord, copy its `discord_config.json` into the new `server` folder before you install. If it was a service that
is called `modded-online` too, that one is kept as `modded-online.service.old`.

The installer puts the relay into `/opt/modded-online`, its settings into `/etc/modded-online.conf` and its log into
`/var/log/modded-online`. The relay runs as a user of its own that can do nothing else on the machine. If it ever ends or hangs, systemd starts it
again. The installer leaves everything else alone, the firewall too.

## Day to day

| | |
| --- | --- |
| Who is playing? | `systemctl status modded-online` has a line like `Status: "3 rooms with 7 players, 4 of them in a run"` |
| Its log | `sudo less /var/log/modded-online/relay_log.txt`, or as it goes on: `sudo tail -F /var/log/modded-online/relay_log.txt` |
| The log on your own PC | `ssh ubuntu@YOUR.SERVER.ADDRESS sudo cat /var/log/modded-online/relay_log.txt > relay_log.txt`. If `sudo` wants a password there, copy the file into your own folder on the machine and fetch it with `scp` |
| Start it again | `sudo systemctl restart modded-online` |
| Stop it until the next start of the machine | `sudo systemctl stop modded-online` |

**Starting it again throws everybody out of their rooms**, because the rooms are nowhere but in the running relay.

## Update

The same as installing it: copy the folder there again, and `sudo bash server/install.sh`. The copy alone changes nothing, because the relay runs in
`/opt/modded-online`. While somebody is playing the installer asks first. The new version is tried on another port before it takes over. If it does not start, the
one from before goes on.

```
sudo bash server/install.sh --back      the version from before again
sudo bash server/install.sh --remove    take it off the machine. The log and the settings stay
```

**Update the relay before the players.** Their games refuse a relay that is too old for them, and say so. The other way round it works: a
relay plays with games that are older than itself, back to the public version 2.0.0-dev86. (That one asks its players to update the server whenever a relay has
another number than its own. So this relay tells it the number that it expects.)

## Settings

They are in `/etc/modded-online.conf` and count from the next start on. `OPTIONS` has the relay's options in one line:

| | |
| --- | --- |
| `--port 26000` | The UDP port |
| `--max-rooms 100` | So many rooms at the same time |
| `--referee repair` | What to do where the games of a room differ. `decide` leaves out the repairs from one game to another, `log` only writes down which game is right. The step back if a decision ever does more harm than good |
| `--trust ADDRESS` | An address that may open as many rooms and have as many players as it likes: yours, for a load test from outside |
| `--log-addresses` | Write IP addresses into the log. Without it nobody can tell from the log where a player is from |

`server/DISCORD.md` says how the desync logs of players who allow it get into a Discord channel. On this machine the token and the channel go into
`/etc/modded-online.conf` instead of `discord_config.json`, the lines for them are there. If a `discord_config.json` lies in the
folder at the first installation, its values are taken over.

One address may open 8 rooms and have 16 players, and send so much and no more. [SERVER_MODE.md](SERVER_MODE.md#a-relay-for-everybody-dev132)
has all limits. Several players behind one router, or a school's network, count as one address.

## How many rooms

Stop the relay for a moment, and run this on the machine:

```
sudo systemctl stop modded-online
python3 server/load_test.py --rooms 20 --players 4 --seconds 60
sudo systemctl start modded-online
```

It starts a relay of its own, fills it with simulated players, and says how it went. If it writes `THAT IS MORE THAN IT CAN DO`, it also says how many to try. Set
`--max-rooms` to a number that it was fine with. When a relay cannot keep up, it opens no new rooms until it can again.

## Nobody can connect

Go through these in order. The first one that fails is it.

1. **Does it run?** `systemctl status modded-online` has to say `active (running)`. If not, `sudo journalctl -u modded-online -n 30` says why.
2. **Does it answer on its own machine?** `python3 server/server_version.py 127.0.0.1`
3. **Does it answer from outside?** `py server\server_version.py YOUR.SERVER.ADDRESS` from your PC, or the game as in step 3 of [Install it](#install-it). If 2
   works and this does not, something on the way blocks UDP port 26000. There are two places:
   - **The provider.** At Oracle Cloud: Networking → Virtual cloud networks → your network → its subnet → the security list → **Add Ingress
     Rules**: source `0.0.0.0/0`, protocol **UDP**, destination port 26000. TCP does not help.
   - **The machine's own firewall.** Oracle's Ubuntu images come with one that lets in nothing but SSH:

     ```
     sudo iptables -I INPUT 1 -p udp --dport 26000 -j ACCEPT
     sudo netfilter-persistent save
     ```

     If you use `ufw`: `sudo ufw allow 26000/udp`

## Have the game go there

- For friends: **HOST** or **JOIN → DEDICATED SERVER**, with the machine's address or name as the server IP. If the relay has another port than 26000,
  put it behind that: `relay.example.org:26100`. If your keyboard gives a full stop there and no colon, that does as well.
- If the machine has an IPv6 address only, the players need [Python](https://www.python.org/downloads/) on their PCs. A name that has both kinds of address leads to
  the IPv4 one. If nobody can reach that, type the IPv6 address itself. If your keyboard gives a full stop there and no colon, write it into `config.json` in the pack's
  folder while the game is closed: `joinHost` is for JOIN, `serverHost` for HOST.
- For **MATCHMAKING** and **OFFICIAL SERVER**, which is a build of your own: `PUBLIC_HOST` in `src/netCore.lua`. It can be a name in place of a number. With a
  name you can move to another machine without a new build of the mod.

## On your own PC

**HOST → DEDICATED SERVER** with the server IP `127.0.0.1` starts a relay on the PC that you play on. It ends when the last player has left its last room. It
needs [Python](https://www.python.org/downloads/): tick **Add python.exe to PATH** in the installer, and restart the game.

- Friends in your network choose **JOIN → DEDICATED SERVER** with your PC's address there. On Windows `ipconfig` shows it as *IPv4 Address*. If Windows asks
  whether Python may use the network, allow it.
- For friends elsewhere, UDP port 26000 has to be forwarded to your PC in your router, and they need the address that you have on the internet.

**On Linux and the Steam Deck** start the relay yourself, with the Python of your system, in a terminal in the pack's folder:

```
python3 server/server.py --dedicated --port 26000
```

Then **HOST → DEDICATED SERVER** with your PC's own address in your network (`ip addr` shows it), and **not** `127.0.0.1`: with that the game wants to start the
relay itself. It is a Windows program there and does not see your system's Python. It would need Python for Windows inside its Proton folder:

1. Install protontricks, and start Spelunky 2 once through Steam if you never have.
2. Get Python's Windows installer (64-bit) from python.org, the file `python-3.13.x-amd64.exe`, and run it there:

   ```
   protontricks-launch --appid 418530 ~/Downloads/python-3.13.x-amd64.exe
   ```

3. Leave **Use admin privileges when installing py.exe** ticked, tick **Add python.exe to PATH**, and choose **Install Now**.

If it does not run, Python's *Windows embeddable package (64-bit)* does as well: unpack it to `drive_c/Python313` in
`steamapps/compatdata/418530/pfx`.

## What it knows about the players

The names that they gave themselves, their mod list, what they press while they are in a run, and the desync logs of those who
switched that on. The log has names, rooms and what happened there. It has no addresses, unless you ask for them. 14 old log files of 2 MB
are kept, older ones are deleted. The journal of the system, which keeps things for longer, gets only how the relay started and what goes wrong.
