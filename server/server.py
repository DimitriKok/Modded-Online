"""Modded Online — self-hosted UDP server for Spelunky 2 script mods (Spelunky 2.5).

The server is the authority for:
  * lobby membership and player slots (rooms joined by 4-letter code)
  * the adventure seed for each run (identical seed + identical mods
    => identical deterministic world generation on every client)
  * the ordered, reliable event channel (perk purchases, kills,
    level transitions, mod-defined events)

Player movement state is relayed unreliably at whatever rate clients send
(latest datagram wins). Events are sequenced globally per room and re-sent
until every client acknowledges them, so world-affecting interactions apply
in the same order everywhere.

Transport notes: a game says `port` = 0 in its hello and is answered where it
sends from, by one socket that it keeps (since 2.0.0-dev133; before that
client_bridge.py was such a socket). Without one it has udp_send, which takes a
fresh socket per datagram, and udp_listen: it declares the port that it listens
on, and is answered at (observed source IP, declared port). That is only for a
relay on the same machine or in the same network.

Desync logs: a player who opts in (the game's AUTOMATICALLY SEND LOGS setting)
uploads the log of a run that desynced, and this server posts it to the Discord
channel its operator configured -- see DISCORD.md.

Run:  py server.py [--port 26000] [--verbose]
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import collections
import contextlib
import errno
import hashlib
import ipaddress
import json
import logging
import logging.handlers
import math
import os
import random
import re
import secrets
import signal
import socket
import string
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # (Python's embeddable package does not look beside the script)
try:
    import intake
except ImportError:
    sys.exit("intake.py is missing next to server.py. Copy the whole server folder, not server.py alone.")
try:
    import referee as referees
except ImportError:  # only server.py was copied to this machine: said at the start (main)
    referees = None

PROTOCOL_VERSION = 1
# The oldest `pv` in a hello that this relay still serves. Raised when it stops understanding a game that was
# given out: that game is told so (`old_game`) and does not wait for an answer.
OLDEST_PROTOCOL = 1
# This server's build, reported to every client so it can tell whether the server
# it is talking to is the one that shipped with it.
#
# A number of its own: raise it with every change here, and EXPECTED_SERVER_VERSION
# in src/netCore.lua with it. It exists because the two halves of
# this mod can silently diverge: the server is a separate process, and when you
# host on a REMOTE server (the official one, or a friend's) it runs whatever code
# is deployed there, not what you just updated. Every server-side fix — the
# loading grace, the reliable-event repairs, replaying a pinned seed on restart —
# is then simply absent, and the symptom is a client-side mystery. That cost
# several rounds of debugging a "waiting for other players" hang that had already
# been fixed, on a server that did not have the fix.
SERVER_VERSION = "1.0.40"
# The public version of 2026 takes every relay with another number than this for an old one, and asks its players to
# update the server. So that is the number it hears. Later ones know that a newer relay is fine.
SAID_TO_OLD_GAMES = {"2.0.0-dev86": "1.0.13"}
DEFAULT_PORT = 26000
MAX_PLAYERS_PER_ROOM = 4
CHARS = (194, 216)  # the engine's types that a player can be (src/eventSync.lua). The others' games make one of it
# The referee (referee.py) compares what the players' games report and works out which of them
# is right. --referee says what comes of it, and `refv` in a run_start tells the games:
#   off     nothing at all
#   log     lines in this log
#   decide  the games go by it wherever no simulation server's game is the world host: where a
#           door leads and with what, bombs, ropes, health, gold, where a spelunker stands.
#           A floor that came out differently is loaded again
#   repair  the players' games put each other right as well, in what no number says: who is
#           alive, cursed or poisoned, what they hold and wear, monsters, items, blocks
REFEREE_MODES = {"off": 0, "log": 1, "decide": 2, "repair": 3}
DECIDES, REPAIRS = REFEREE_MODES["decide"], REFEREE_MODES["repair"]
REFEREES_PER_RUN = 3  # a fault in one costs what it was at. After so many there is none in that run
# The slot a SIMULATION SERVER holds (see "simulation server" in Room). Outside
# 1..MAX_PLAYERS_PER_ROOM on purpose: it never takes a player's place, never appears
# in a run's roster, and is never whom host() picks.
SIM_SLOT = 5
# Every player's input is kept here as it is relayed, for the screens of the run most
# recently played, so a simulation server can ask for a frame it never got (on_fill).
# Nobody waits on the server, so a frame it lost is one no player will ever send
# again: their packets carry only their last few frames.
INPUT_HISTORY_SEQS = 6
FILL_MAX_FRAMES = 120
# The screen a run starts from (run_start's `from`): the camp, the death screen after
# a party wipe (a Quick Restart), or a floor of the run being restarted (a vote). A
# simulation server only takes a run it starts from the same screen as the players.
# Room MQWI (dev88): the party Quick-Restarted from the death screen, the server had
# already gone from its own death screen to the camp, and 2.5 built 1-2 differently on
# the server from the same seed -- where a game has been decides what 2.5 does next.
START_SCREENS = ("camp", "death", "level")
# Where a simulation server says it is (on_at): one of those, or anywhere else.
SIM_SCREENS = START_SCREENS + ("other",)
SCREEN_CAMP = 11  # as the game numbers its screens
# One bad connection no longer holds everyone (coverv, dev127). A frame is played once
# everyone's input for it is there, so a player whose packets stopped for half a second
# stopped the game for all. Now the relay decides that player's frames: it repeats their
# last input, and what it decides is their input, for every game and for their own.
#
# A game may play its own frames as it recorded them only as long as the relay cannot
# have decided them otherwise. So the relay decides nothing before
#   * the player was silent for LATE_S while the one who needs the frame was heard, or
#   * their game has said that it plays only what the relay has confirmed.
# See "a late player" in ModdedOnlineServer, and module.cover in src/inputSync.lua.
LATE_S = 0.15
# The last input is repeated this many frames, then they stand still.
LATE_REPEAT = 30
# Never further past the frame their game was last on than this (10 s: RUN_TIMEOUT_S
# drops a silent player before).
LATE_MAX = 600
# Heard from again, but not a quarter nearer to the others in this long (a machine that is
# busy enough as it is): they wait until it is with them, as they always did for a slower
# game.
LATE_STUCK_S = 3.0
# Nothing had to be decided for this long: their game may go back to playing ahead.
LATE_CALM_S = 1.0
# Of the last LATE_WINDOW_S seconds, this long spent waiting for one player's input: their
# connection has become slower than the run's input delay allows.
LATE_WINDOW_S = 2.0
LATE_WAITED_S = 0.2
# Or it shakes: some of their packets come in time and some do not. Then somebody has waited for so many frames of theirs in a
# second, or more, in so many of the last so many seconds. Not for less: whoever plays only what is confirmed waits for what
# they press as well, on such a line for 0.2 to 0.3 seconds and not for 0.1.
LATE_SHAKES_FRAMES, LATE_SHAKES_S, LATE_SHAKES_OF_S = 6, 6, 10
# How much of what was decided goes along each time, in case a packet is lost.
LATE_TAIL = 20
# A silent player's game is told what was decided this often.
LATE_TELL_S = 0.05
# How long a run start waits for the simulation server to get to the players' screen
# (still finishing the run that ended, or on its way to the camp) before the run
# starts without it.
SIM_WAIT_S = 5.0
# How long, once every player has ended the run, the simulation server has to finish
# it in its own world before it is told the run is over (run_over). It simulates only
# from the players' inputs, so it can be a moment behind them; told at once, it ended
# its run short of its own party's death, and never reached the death screen the
# players restart from.
SIM_FINISH_S = 4.0
# What a simulation server sends as the world host of a run -- a floor's seed, its
# fingerprint, a resync warp, the transition barrier, where its simulation is: not
# relayed once it is out of the run in progress (Room.sim_in_run). Its world is not
# that run's, and a floor seed from it would sit waiting for a floor of the same
# number in the players' run. Anything else it sends is the lobby's (asking for the
# room host's save, say) and always goes through.
SIM_RUN_EVENTS = frozenset({
    "levelseed", "worldchk", "floor_warp", "runpart",
    "tready", "floor_go", "money", "modstate", "resync_req", "menu", "restart_vote", "desyncseen",
})
SIM_RUN_WORLD = frozenset({"seed", "sv", "chk", "fix", "sup", "ask", "ans", "take", "want", "have", "out",
                           "mend", "lend", "gold"})
# What one player's game sends another's, or this relay, where the referee says who puts whom
# right (between_players). What each has to have besides `k`, and what it may have.
BETWEEN_PLAYERS = {
    "out": ({"s", "f"}, {"r"}),
    "want": ({"s", "f", "n", "to"}, {"r"}),
    "have": ({"s", "n", "to"}, {"r", "f", "p", "b", "gone"}),
    "ask": ({"s", "f", "g", "to", "b"}, {"r"}),
    "ans": ({"s", "f", "g", "to", "d", "n", "o", "p"}, {"r"}),
    "mend": ({"s", "f", "g", "to", "n", "o"}, {"r", "l"}),
    "lend": ({"s", "f", "g", "to", "n", "o"}, {"r"}),
}
# These decisions have one source. The lobby host still starts runs and
# votes like any player when a simulation server owns the world.
RELAY_EVENTS = frozenset({"run_start", "run_over", "player_left", "sim_out", "sim_ask", "sim_in", "coming"})
WORLD_HOST_EVENTS = frozenset({"levelseed", "money", "floor_warp", "floor_go", "simrun", "runpart"})
# What the mods of everybody in a room go by. The room's host says it, and while a run is on its world host, to who is
# out of it (src/saveShare.lua).
PROGRESS_EVENTS = frozenset({"savedata", "savefields", "saveown"})
# how long a silent client stays in the room before being dropped. Kept
# short so the party isn't stuck waiting on someone who closed their game
# (the lockstep sim stalls until the drop resolves the departure). Trade-off:
# a modded loading screen that stalls the game's Lua VM (no heartbeats)
# longer than this gets that player dropped mid-run.
CLIENT_TIMEOUT_S = 15.0
# With no player of a room heard at all it is not every one of them who is gone, but the relay's own
# line, or one that they share. Nobody waits for anybody then, so the room and its run stay
# until their games have given up on it (30 s) and stopped looking for it (another 60).
EVERYBODY_SILENT_S = 95.0
# A player who is ACTIVELY in a run resends inputs constantly, so prolonged
# silence means it has quit / crashed / closed the game — drop it faster than
# CLIENT_TIMEOUT_S so the lockstep doesn't freeze everyone else on "Waiting for
# other players". Only applies to clients in a started run and still playing (not
# soft-leavers, who merely heartbeat).
#
# MUST STAY WELL CLEAR OF A LEGITIMATE PAUSE IN A CLIENT'S TRAFFIC. Input
# datagrams stop entirely while a level generates: the game's Lua callbacks do
# not run, so nothing is sent, and the client's heartbeat cannot cover the gap
# either. At 2.0 s this dropped players mid-run for doing nothing worse than
# loading a floor -- an instant restart (fresh-run reset + full regeneration) hit
# it almost every time. The victim's game keeps the roster it was given at
# run_start and waits forever on a slot the server has already evicted, which is
# the "we restarted and I'm stuck on WAITING FOR PLAYERS" report.
# Being wrongly evicted costs the rest of this floor (dev131: the game hears it, joins
# again and is brought in at a later door); waiting a few extra seconds for a genuine
# crash does not. So this is sized for the slowest plausible level generation.
RUN_TIMEOUT_S = 8.0
# A client that has told us it is LOADING gets this long instead.
#
# Silence is the only liveness signal we have, and it cannot tell "crashed" from
# "blocked": while the game builds a level its Lua callbacks do not run at all, so
# it sends nothing no matter how healthy it is. On a heavy floor -- thousands of
# entities, a content mod's transition hooks -- a single blocked frame can run for
# tens of seconds. At 8 s that read as a dead client, and the player was evicted
# for the crime of walking into an exit door, and their game sat on WAITING FOR
# PLAYERS. A capture shows it exactly: the sim ran on for the ~79 frames of peer
# input it still had buffered, then froze for good.
# So the client now says "I am about to load" BEFORE it blocks (see netCore's
# loading notice), and that buys this much grace. The cost is only paid when a
# client genuinely dies mid-load, which is the one case worth waiting out.
LOADING_GRACE_S = 60.0
# Two datagrams can change places on the way. After the notice right before the engine blocks (`b`),
# input for so many frames more on the same screen was sent before it. Until 1.0.35 one such packet
# took the minute back, and a machine that needs 9 s for a floor was out of the run. The other
# notices come while a game may well stand at a door, and any input ends their grace.
LOADING_OVERTAKEN = 30
# ...but only this long from when another player of the run is back from the same: everyone
# loads the same floor, and those who are done with it stand still until the last one is
# there. A game that died in a load, where most of them do, kept them standing for the whole
# minute (until 1.0.35). But a machine that needs 25 s for every floor is no dead game: once one
# has loaded anything, so many times its longest is waited for, and until then the minute (`patience`).
LOADING_ALONE_S = 20.0
LOADING_LONGER = 3
# What is no floor of the run that is on, the camp for one, a game says since dev133, too. Until then one that needed
# more than 15 s for the camp was out of the room, and out of the run after 8 if one had begun. Nobody stands still for it
# as a rule, but whoever starts a run waits for the word of whoever has the room (src/saveShare.lua), and a run that begins
# has them in it. So this long while nothing is known of how long that takes there. Whoever is slower is back by themselves.
LOADING_OUTSIDE_S = 30.0
# A simulation server hosting a run gets neither of those (dev116). The players cannot
# leave a floor without its decision, and room FVSF's server game died inside the load
# at the exit of 1-3: it had just said it was loading, so the relay kept it as the world
# host for 60 s, and both players stood at the door until they quit. Unlike a player it
# can be done without, so this long unheard while every player's game is heard from, it
# is put out of the run (sim_silence) as if it had stepped out: a player becomes the
# world host and the door opens. It keeps its place in the room. A floor that is slow
# to build blocks the players' games as well, and the time counts from when the last of
# them is back. A game that is running is heard from several times a second.
SIM_SILENCE_S = 5.0
# ...and one that has asked for the same frame of a player's input for this long, where that
# player is past it and this relay never had it: it was lost, and no game waits for it but the
# server's (dev131). A game sends what has not arrived again as long as it is on that floor.
SIM_LACKS_S = 3.0
# Such a game says where it is every second. In the first moments of a run that can be from before it has heard of it, and
# until 1.0.36 it counted as the end of the run on that game: the players went on asking it at every door, and nothing that
# it said was passed on any more. If it is really somewhere else, it says so again.
SIM_HEARS_S = 3.0
# The way back into a run for a simulation server that is out of it (dev125): it stepped
# out, it was put out, it sat the start out, or its game died and was started again. Once
# it stands in the camp the run's world host, a player, is asked for the run (sim_ask) and
# sends it from its next floor's load (simrun). The server builds that floor and plays it
# from the players' inputs like everyone, but as nobody's reference: nothing it says is
# relayed. When its floor and its spelunkers have come out like the players' it says so
# (`at`, ok=1) and is the world host again (sim_in). Otherwise it goes back to the camp and
# nobody was any the wiser. So many failures and it waits for the next run.
SIM_RETURNS = 3
# Out again this soon after it came back counts as one of them.
SIM_RETURN_HOLDS_S = 60.0
# A server that says nothing about the floor it is trying is not trying it.
SIM_RETURN_QUIET_S = 20.0
# The run as the world host hands it over, as JSON. The games read 32 KB at most.
SIM_RUN_MAX = 26_000
# A player comes into a run at a door (dev131): at how many doors of one run that is tried with
# them, for how many frames their input is decided here before their game has been heard on that
# floor (nobody stands still for it, so that is as long as any machine needs, but less than
# LOADING_GRACE_S, which would cost them their place in the room), how long the
# others stand still for them if they are through that floor before, how long the world host has
# to send the run, how many bytes it may have, and how many characters go into each part.
# A try is what goes wrong. Whoever is there and leaves by themselves (End Adventure) has all of them again. If
# everybody is dead on their game alone, only if they were there for JOIN_STAYS_S before, or went through a door.
JOIN_TRIES = 2
JOIN_STAYS_S = 20.0
JOIN_MAX_FRAMES = 3000
JOIN_DOOR_S = 5.0
JOIN_RUN_S = 10.0
JOIN_RUN_MAX = 60_000
JOIN_PART_CHARS = 1000
# What their own game says about it where it did not work out (`why` in `endrun`), and what the others read.
JOIN_FAULTS = {"run": "the run that came was not whole", "camp": "their game was not in the camp any more",
               "mod": "a mod's run was not the others'", "floor": "their floor came out different",
               "behind": "their game did not catch up with the others"}
# A game that says it is this room's simulation server started again takes its place once
# the one we know has been silent this long. Two games with one id: a copied folder.
SIM_TAKEOVER_S = 3.0
# The same for a player: their game crashed and was started again. Until 1.0.35 a player was
# somebody new after every launch, who found the room full, or their own place taken by
# themselves. See `h` in join_room.
PLAYER_TAKEOVER_S = 3.0
# A player whose game went silent keeps the place in the room this long: who else comes gets
# another one while there is one, and a stranger from the matchmaking none.
PLACE_KEPT_S = 120.0
# Who came before whom is kept for longer, of so many of them (Room.ranks).
RANKS_KEPT = 64
# A game from before dev131 does not say which connection of it a hello is from. It says the same one again every
# second for 12 seconds, until it has an answer (netCore, CONNECT_TIMEOUT_MS). See `over`.
SAME_HELLO_S = 15.0
# Everybody died on one player's game. Is the run over, or was it that game alone, a player who
# gave up? The others are not there yet, or play on this many frames past it (goes_on).
ENDED_FRAMES = 30
# A player not heard from for this long is not playing either (its game is loading).
PLAYER_QUIET_S = 2.0
# In a PUBLIC room anyone may press "Quick Restart" on the death screen, so
# several restart requests (different nonces) can land at once. Serve the first
# and coalesce any others within this window into that single run — comfortably
# longer than simultaneous presses, far shorter than a real play+wipe cycle so a
# genuine next-death restart is never blocked.
RESTART_DEDUP_S = 3.0
EVENT_RESEND_INTERVAL_S = 0.25
# Reliable events are re-sent until acked, with NO give-up (see flush_events for
# why giving up permanently kills a client's event channel). This is only how many
# retries pass before we say so in the log, so a peer that is genuinely not acking
# is visible instead of silent.
EVENT_RESEND_STUCK_NOTICE = 40  # ~10 s
# So many of them are under way to one game at a time, and the next ones follow as it says that it has them.
# Said again is no more than this per second (and so much at once): for a line that loses packets that is plenty,
# and whoever pretends to be somebody else's address does not get to send them more than that.
EVENTS_AHEAD = 64
AGAIN_BYTES_PER_S, AGAIN_BYTES = 20_000, 200_000
# A game that has heard nothing of the last so many events, or bytes of them, will not catch up. They are kept
# until everybody has them.
EVENTS_BEHIND, EVENT_BYTES_BEHIND = 5000, 4_000_000
# What one player's game may have passed on to the others, per second, and for how many seconds of it at once.
# In a run that is about 110 packets with 22 kB, and the save of a large mod is some 100 kB in one go.
PASSED_ON_PACKETS, PASSED_ON_BYTES, PASSED_ON_BURST_S = 400, 60_000, 10.0
TICK_INTERVAL_S = 0.05
# So long what comes waits until the relay looks at it, on average over some seconds, when it has all that this
# machine can do. It opens no new room then. A word of its own that has not come back for a second was
# thrown away (feel_own_port).
#
# The system's queue is left as short as it is (0.2 MB on Linux). With 8 MB and twice as many rooms as it could take, every
# packet waited half a second in simulated rooms, and all games stood still. As it is, a sixth of the packets was lost
# there and most games ran on, because each packet has the last 26 frames in it (server/load_test.py).
LAG_MOST_S, LAG_OVER_S, WORD_LOST_S = 0.1, 5.0, 1.0
FORGET_S = 5.0        # how often it lets go of addresses that it need not know any more
STATISTICS_S = 600.0  # how often it writes down how much there was to do
ALIVE_S = 2.0         # how often it tells systemd who is there, if that does not ask for more. An update goes by it

# Lockstep input-delay negotiation. The clients run a lockstep simulation that
# stalls (slow motion for EVERYONE) whenever a player's inputs arrive later
# than the input-delay budget. We hand every client the SAME value (it must be
# identical on all machines to stay deterministic) sized to the worst latency,
# so high-latency lobbies play at normal speed. Delay is in 60 Hz sim frames.
#
# The budget only needs to cover the worst ONE-WAY latency between two players,
# not a round trip: a player's input for frame F is sent one delay-window early
# and just has to arrive before the peer reaches F. For a relayed game that
# one-way path is (sender -> server) + (server -> receiver) ~= half the sender's
# ping plus half the receiver's ping. So it's set by the two highest pings, and
# a single very-laggy player no longer taxes everyone with their whole RTT.
FRAME_MS = 1000.0 / 60.0
# The mods' own count of frames (`clk`, name_clock). So much further than the highest that is known of it does it go: that one was said half a second ago, and until every game is on its way
# it goes on. And never past what fits where a mod may write it in the game.
CLOCK_AHEAD = 600
CLOCK_MOST = 2**30
MIN_INPUT_DELAY = 4
MAX_INPUT_DELAY = 20        # ~333 ms; past this the game is unplayable regardless
INPUT_DELAY_MARGIN = 3      # frames of jitter headroom on top of the estimate

# Only shrink the buffer when every player has three distinct, recent RTTs.
# Pong reception is quantised by the game loop, so allow one frame of spread.
PING_WINDOW = 3
PING_FRESH_S = 2.5
STABLE_MIN_DELAY = 3
STABLE_MARGIN = 1

# Matchmaking: a room whose members haven't reported a ping yet (they all joined
# less than one heartbeat ago) has no measurable quality. Score it as this many
# ms so it neither always wins (an unreported ping reads as 0) nor never wins —
# roughly a typical cross-country round trip.
UNKNOWN_PING_MS = 120

def parse_start_dest(value):
    """Validate a camp-door destination from the wire: [world, level, theme].

    Returns a clean list of ints, or None for "no door" (the main exit). Bounds
    keep a malformed or hostile packet from warping a party somewhere nonsensical.

    A destination of 1-1 IS KEPT. This used to collapse to None on the reasoning
    that 1-1 is where a run starts anyway, so carrying it was pointless -- and
    that quietly broke hdmod's tutorial. Its tutorial door is a camp door whose
    target is literally 1-1 (`spawn_door(x, y, l, 1, 1, THEME.DWELLING)`), so the
    one field that told every machine WHICH door the run began at was thrown away
    for exactly that door, `run_start` carried no `start`, and the client's
    tutorial adapter was handed nil and correctly did nothing. The run then built
    an ordinary 1-1 instead of the tutorial.

    Dropping it is safe because the client never sends a destination for the main
    exit: `pollCampDoor` records `false` for FLOOR_DOOR_MAIN_EXIT and only reads
    `get_target()` for FLOOR_DOOR_STARTING_EXIT, so "the main door" arrives here
    as an absent field, not as [1, 1, theme]. A present 1-1 means a real door
    that leads to 1-1, which is a different thing and now stays distinguishable.
    """
    if not (isinstance(value, list) and len(value) == 3):
        return None
    if not all(isinstance(v, int) for v in value):
        return None
    world, level, theme = value
    if not (1 <= world <= 16 and 1 <= level <= 99 and 0 <= theme <= 32):
        return None
    return [world, level, theme]


def parse_start_screen(value, allowed=START_SCREENS):
    """A screen name from the wire (run_start's `from`, a simulation server's `at`),
    or None for anything else."""
    return value if isinstance(value, str) and value in allowed else None


log = logging.getLogger("modded-online")


def now() -> float:
    return time.monotonic()


class Packet(dict):
    """A message that goes out more than once, to several games or again: it is written as JSON the first time only,
    and must not be changed after that."""
    __slots__ = ("data",)


def packed(msg: dict) -> bytes:
    data = getattr(msg, "data", None)
    if data is None:
        data = json.dumps(msg, separators=(",", ":")).encode("utf-8")
        if type(msg) is Packet:
            msg.data = data
    return data


class Quiet:
    """For lines of the log that anybody can cause as often as they like: a few of each sort, then only how
    many more there were."""
    MOST, FOR_S = 5, 30.0

    def __init__(self):
        self.sorts: dict[str, list] = {}  # sort -> [since when, how many]

    def lets(self, sort: str) -> bool:
        t = now()
        seen = self.sorts.get(sort)
        if seen is None or t - seen[0] > self.FOR_S:
            if seen is not None and seen[1] > self.MOST:
                log.info("(%d more like the last of these: %s)", seen[1] - self.MOST, sort)
            if len(self.sorts) > 500:  # (some of them name a room)
                self.sorts = {k: v for k, v in self.sorts.items() if t - v[0] <= self.FOR_S}
            seen = self.sorts[sort] = [t, 0]
        seen[1] += 1
        return seen[1] <= self.MOST


# ---------------------------------------------------------------- desync logs
#
# The game has no HTTP of its own -- only UDP to this server -- so a log can only
# leave a player's machine by itself through here. Only players who switched the
# option on ever send one, and only a server whose operator configured Discord ever
# accepts one (see DISCORD.md). Everything the client sends is untrusted.

LOG_MAX_BYTES = 4 * 1024 * 1024    # one upload, decoded
LOG_PART_CHARS = 1200              # base64 per datagram (the client sends 900)
LOG_MAX_PARTS = 8000               # 4 MB in 900-char parts is ~6200
LOG_UPLOADS_PER_HOUR = 6           # per client
LOG_UPLOAD_IDLE_S = 60.0           # an upload that stops arriving is dropped
LOG_POSTS_IN_FLIGHT = 4            # Discord posts running at once, server-wide
LOG_SHUTDOWN_WAIT_S = 20.0         # how long a closing server waits for them
DISCORD_API = "https://discord.com/api/v10"
DISCORD_CONTENT_MAX = 1900         # Discord's limit is 2000
DISCORD_CONFIG_FILE = "discord_config.json"
DISCORD_WEBHOOK_PREFIXES = tuple(
    f"https://{host}/api/webhooks/"
    for host in ("discord.com", "discordapp.com", "canary.discord.com", "ptb.discord.com"))

_BASE64_PART = re.compile(r"^[A-Za-z0-9+/]*={0,2}$")
_IPV4 = re.compile(rb"(?<![0-9.])(?:[0-9]{1,3}\.){3}[0-9]{1,3}(?![0-9.])")
_IPV6 = re.compile(rb"(?<![0-9A-Za-z:])[0-9A-Fa-f]{0,4}(?::[0-9A-Fa-f]{0,4}){2,7}(?![0-9A-Za-z:])")
_USER_DIR = re.compile(rb"((?:[A-Za-z]:|[\\/])[\\/]*(?:Users|home)[\\/]+)[^\\/\r\n]+", re.IGNORECASE)
_STEAM_ID = re.compile(rb"(?<![0-9])7656119[0-9]{10}(?![0-9])")


def _ipv6_out(found: re.Match) -> bytes:
    """A clock ("20:03:05") has colons too, and is no address."""
    try:
        ipaddress.IPv6Address(found[0].decode("ascii"))
    except ValueError:
        return found[0]
    return b"x:x"


def redact_log(data: bytes) -> bytes:
    """Take out what identifies a player or their PC rather than the game: IP addresses
    (the header names the server, a stall line can name a peer), the account name in a
    path below Users or home, and Steam ids. Nothing else is changed."""
    data = _IPV6.sub(_ipv6_out, _IPV4.sub(b"x.x.x.x", data))
    return _STEAM_ID.sub(b"<steam id>", _USER_DIR.sub(rb"\1<user>", data))


def _clean_field(value, limit: int) -> str:
    """One untrusted field for a Discord message: printable, no code-span breakers,
    bounded."""
    text = "".join(ch for ch in str(value) if ch.isprintable())
    text = text.replace("`", "'").replace("@", "@\u200b")
    return text[:limit]


def log_filename(room: str, slot: int, name: str, when: float | None = None) -> str:
    safe_name = re.sub(r"[^A-Za-z0-9_-]", "", str(name))[:24] or "player"
    safe_room = re.sub(r"[^A-Za-z0-9]", "", str(room))[:8] or "room"
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime(when))
    return f"desync_{safe_room}_s{int(slot)}_{safe_name}_{stamp}.txt"


def describe_log(meta: dict, name: str, room: str, slot: int, is_host: bool) -> str:
    """The message that goes with the file. Every client value is cleaned, and the
    post itself disables mentions, so a player name cannot ping anyone."""
    lines = [
        f"**Desync log** \u00b7 {_clean_field(meta.get('reason', 'desync'), 200)}",
        f"Player `{_clean_field(name, 32)}` (slot {int(slot)}"
        + (", world host" if is_host else "") + f") \u00b7 room `{_clean_field(room, 8)}`"
        + f" \u00b7 run seed `{_clean_field(meta.get('seed', '?'), 40)}`",
        f"Modded Online `{_clean_field(meta.get('version', '?'), 40)}`"
        f" \u00b7 server `{SERVER_VERSION}`",
    ]
    mods = _clean_field(meta.get("mods", ""), 400)
    if mods:
        lines.append(f"Mods: `{mods}`")
    return "\n".join(lines)[:DISCORD_CONTENT_MAX]


class DiscordForwarder:
    """Posts one text file to one Discord channel, as a bot or through a webhook.

    Configured only by the server's operator, never by a client: the environment
    (MO_DISCORD_BOT_TOKEN + MO_DISCORD_CHANNEL_ID, or MO_DISCORD_WEBHOOK_URL) or the
    same keys in discord_config.json beside this file. The token is never logged,
    never put in a reply to a client and never part of an error message.

    `post` blocks (HTTP), so the server runs it on a worker thread.
    """

    def __init__(self, bot_token: str | None = None, channel_id: str | None = None,
                 webhook_url: str | None = None, opener=None, sleep=None):
        self.problem = None
        self.bot_token = (bot_token or "").strip() or None
        self.channel_id = str(channel_id or "").strip() or None
        self.webhook_url = (webhook_url or "").strip() or None
        if self.channel_id is not None and not self.channel_id.isdigit():
            self.problem = "the channel id must be the channel's number (Developer Mode -> Copy Channel ID)"
            self.channel_id = None
        if self.webhook_url is not None and not self.webhook_url.startswith(DISCORD_WEBHOOK_PREFIXES):
            self.problem = "the webhook url is not a Discord webhook url"
            self.webhook_url = None
        if self.bot_token is not None and self.channel_id is None and self.webhook_url is None:
            self.problem = self.problem or "a bot token needs a channel id to post to"
        self._open = opener or urllib.request.urlopen
        self._sleep = sleep or time.sleep

    @property
    def enabled(self) -> bool:
        return self.webhook_url is not None or (
            self.bot_token is not None and self.channel_id is not None)

    def describe(self) -> str:
        if self.webhook_url is not None:
            return "posted to Discord through a webhook"
        if self.enabled:
            return f"posted to Discord by the bot, in channel {self.channel_id}"
        return "not forwarded (no Discord configured -- see DISCORD.md)"

    @classmethod
    def from_environment(cls, config_dir: str, environ=None) -> "DiscordForwarder":
        """Environment first, then discord_config.json in `config_dir`."""
        environ = os.environ if environ is None else environ
        settings = {}
        path = os.path.join(config_dir, DISCORD_CONFIG_FILE)
        problem = None
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as fh:
                    loaded = json.load(fh)
                if isinstance(loaded, dict):
                    settings = loaded
                else:
                    problem = f"{DISCORD_CONFIG_FILE} is not a JSON object"
            except (OSError, ValueError) as exc:
                problem = f"could not read {DISCORD_CONFIG_FILE}: {exc}"
        forwarder = cls(
            bot_token=environ.get("MO_DISCORD_BOT_TOKEN") or settings.get("bot_token"),
            channel_id=environ.get("MO_DISCORD_CHANNEL_ID") or settings.get("channel_id"),
            webhook_url=environ.get("MO_DISCORD_WEBHOOK_URL") or settings.get("webhook_url"),
        )
        forwarder.problem = forwarder.problem or problem
        return forwarder

    def build_request(self, content: str, filename: str, data: bytes) -> urllib.request.Request:
        boundary = "----ModdedOnline" + secrets.token_hex(12)
        payload = {
            "content": content,
            "allowed_mentions": {"parse": []},
            "attachments": [{"id": 0, "filename": filename}],
        }
        crlf = b"\r\n"
        body = b"".join([
            b"--", boundary.encode(), crlf,
            b'Content-Disposition: form-data; name="payload_json"', crlf,
            b"Content-Type: application/json", crlf, crlf,
            json.dumps(payload).encode("utf-8"), crlf,
            b"--", boundary.encode(), crlf,
            b'Content-Disposition: form-data; name="files[0]"; filename="',
            filename.encode("ascii", "replace"), b'"', crlf,
            b"Content-Type: text/plain; charset=utf-8", crlf, crlf,
            data, crlf,
            b"--", boundary.encode(), b"--", crlf,
        ])
        headers = {
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "User-Agent": f"DiscordBot (https://github.com/DimitriKok/Modded-Online, {SERVER_VERSION})",
        }
        if self.webhook_url is not None:
            url = self.webhook_url + ("&" if "?" in self.webhook_url else "?") + "wait=true"
        else:
            url = f"{DISCORD_API}/channels/{self.channel_id}/messages"
            headers["Authorization"] = f"Bot {self.bot_token}"
        return urllib.request.Request(url, data=body, headers=headers, method="POST")

    def post(self, content: str, filename: str, data: bytes) -> tuple[bool, str]:
        """Returns (posted, why). Retries Discord's rate limit and a dropped
        connection a few times; anything else is reported, not retried."""
        if not self.enabled:
            return False, "this server does not post logs to Discord"
        for attempt in range(4):
            request = self.build_request(content, filename, data)
            try:
                with self._open(request, timeout=30) as response:
                    status = getattr(response, "status", 200)
                    if 200 <= status < 300:
                        return True, "posted"
                    return False, f"Discord answered HTTP {status}"
            except urllib.error.HTTPError as exc:
                detail = ""
                try:
                    detail = exc.read().decode("utf-8", "replace")
                except Exception:
                    detail = ""
                if exc.code == 429:
                    wait = 2.0
                    try:
                        wait = float(json.loads(detail).get("retry_after", wait))
                    except (ValueError, AttributeError, TypeError):
                        pass
                    self._sleep(min(max(wait, 0.5), 15.0))
                    continue
                message = ""
                try:
                    message = str(json.loads(detail).get("message", ""))[:120]
                except (ValueError, AttributeError, TypeError):
                    pass
                return False, f"Discord answered HTTP {exc.code}" + (f": {message}" if message else "")
            except (urllib.error.URLError, OSError) as exc:
                if attempt < 2:
                    self._sleep(2.0)
                    continue
                reason = getattr(exc, "reason", exc)
                return False, f"could not reach Discord: {reason}"
        return False, "Discord kept rate-limiting the upload"


class Late:
    """One player on one level, as far as deciding their input goes (see LATE_S)."""

    def __init__(self, delay: int, shook: float = 0.0):
        self.num = -1         # the newest packet's number, by their own count
        self.at = 0           # the frame their game was on in it
        self.known = -1       # up to there their game knows what their input is
        self.careful = False  # their game plays only frames it knows
        self.low = self.high = 0  # round trips of the last second as they see them, ms
        self.upto = delay - 1  # their input is settled up to here, without a gap
        self.real = delay - 1  # the last frame of it that they sent themselves
        self.decided = -1     # the last frame decided here
        self.decided_at = None
        self.count = 0        # frames decided since they were last in step
        self.since = 0.0
        self.open = False     # frames may be decided without waiting for LATE_S of silence
        self.best = None      # how far behind they were when they last had caught up some
        self.best_at = 0.0
        self.stuck = False
        self.told_at = 0.0
        self.waits: list[tuple[float, float]] = []  # when, and how long, somebody waited for them
        self.waited: dict[int, dict[int, float]] = {}  # ...and in each of the last seconds which slot how long
        self.longest: dict[int, int] = {}   # the longest round trip in each of them, ms
        self.shaky = False    # their line shakes: that is why their game was told to be careful here
        self.shook = shook    # ...and on the level before: until then the first packet that takes too long is enough
        self.slow = False     # their machine does not keep up, whatever their line does
        self.most = LATE_MAX  # so many frames past theirs are decided and no more: then all wait

    @staticmethod
    def note(seconds: dict, t: float, value):
        if int(t) not in seconds:
            for old in [second for second in seconds if t - second > LATE_SHAKES_OF_S]:
                del seconds[old]
        seconds[int(t)] = value

    def shakes(self, t: float) -> bool:
        """Has somebody waited for them again and again for some seconds now?"""
        least = (LATE_SHAKES_FRAMES - 0.5) * FRAME_MS / 1000
        return sum(max(waited.values()) > least for second, waited in self.waited.items()
                   if t - second <= LATE_SHAKES_OF_S) >= LATE_SHAKES_S

    def trip(self, t: float) -> int:
        """Their longest round trip in these last seconds, ms."""
        return max((ms for second, ms in self.longest.items() if t - second <= LATE_SHAKES_OF_S), default=self.high)


class Client:
    """One connected game client."""

    def __init__(self, addr, listen_port: int, name: str, client_id: str):
        self.ip = addr[0]
        self.listen_port = listen_port
        # listen_port 0 => relay mode: the client sits behind a NAT with no
        # forwarding and talks through a persistent bridge socket; replies go
        # to the observed source address of its datagrams
        self.reply_to_source = listen_port == 0
        self.source_addr = addr
        self.name = name
        self.client_id = client_id  # random id chosen by the client, survives IP changes
        self.slot = 0  # 1..4, assigned by the room (SIM_SLOT for a simulation server)
        # A simulation server: a headless copy of the game that runs the room's world
        # with no player of its own (the client's server mode, mo_server.on). It
        # owns the room it created, is the run host of every run, and is never a
        # player: not in the lobby list, the run roster, the ready check or the
        # player count.
        self.sim = False
        # A simulation server's own report of where its game is (on_at): one of
        # SIM_SCREENS, or None until it first says so (an older one never does).
        self.at = None
        # this client's lockstep input as relayed: seq -> {frame offset: input}
        # (see INPUT_HISTORY_SEQS). Emptied at every run start: sequence numbers
        # start again from 1 with each run. And how many new frames of it there may be
        self.inputs: dict[int, intake.Frames] = {}
        self.new_frames = intake.Bucket(intake.FRAMES_PER_S, intake.FRAMES_BURST, now())
        # ...and how many frames of others who are gone they may have made up (stands_still): of three at most
        self.still_frames = intake.Bucket(3 * intake.FRAMES_PER_S, intake.FRAMES_BURST, now())
        # how much of theirs is passed on to the others
        self.passed_on = intake.Share(PASSED_ON_PACKETS, PASSED_ON_BYTES, PASSED_ON_BURST_S, now())
        # has anything come from them since we answered their hello? Whoever only pretends to be at that
        # address never saw the answer
        self.answered = False
        self.nth = 0  # who came into the room before whom (Room.host)
        self.came = 0  # the how manieth to come into it that was. With another connection it is another number
        self.ready = False
        self.char = 194  # chosen character (ENT_TYPE), sent with the ready message
        # their own pet, shortcuts and characters, as their game said them last (read_house)
        self.house = None
        # Which camp door this player readied at, as [world, level, theme], or
        # None for the main door (a normal 1-1 start). The camp's shortcut doors
        # start the run deeper in, and EVERY player has to be readied at the SAME
        # one — the client compares these and the lobby list shows them.
        self.start_dest = None
        self.in_level = False
        # ended their adventure this run (returned to the lobby); others keep
        # playing with this slot stood still, and the run is over once everyone
        # has. Reset at each run start.
        self.left_run = False
        self.died = None  # ...because everybody was dead on their game: at (screen, frame)
        # `ready` as this player set it AFTER leaving the run, i.e. standing in the
        # camp for the next one. The lobby reopening when the last player leaves
        # keeps this one and clears the rest: `ready` alone cannot tell the two
        # apart, because it is still True from before the run started.
        self.readied_after_leaving = False
        # since when this player is silent in a run while another one is there (tick_room)
        self.alone_since = None
        # a matchmaker who dropped into a game ALREADY in progress and hasn't yet
        # readied to join it. They sit in the room (in the camp) but stay OUT of
        # the run's roster until they ready up; then the next run start includes
        # them. Never true for a normal join.
        self.late_pending = False
        self.last_seen = now()
        # while this is in the future the client has warned us it is loading a
        # screen and cannot send anything; see LOADING_GRACE_S. And the furthest input we had of
        # it as its engine blocked (LOADING_OVERTAKEN), and whether any has come since. Since when it
        # is loading, and the longest that has ever taken it (`patience`)
        self.loading_until = 0.0
        self.loading_from = (0, 0)
        self.heard_since = True
        self.loading_since = None
        self.longest_load = None
        # Does this game say it of every screen, with its own clock (dev133)? Older ones do in a run only
        self.says_loads = False
        self.loading_at = None  # that clock as it said so: whatever is from later is from after the load (is_back)
        # is it no floor of the run that is on (`outside`)? Is it the camp, and the longest that has ever taken it?
        self.loads_outside = self.loads_camp = False
        self.longest_camp = None
        self.turned_away = 0.0  # when this relay gave up on its coming into a run (gone_quiet)
        self.deaf_since = None  # since when it takes nothing of what is said to it, although it is heard (tick_room)
        self.hears_since = 0.0  # ...and since when it does again after that
        self.ping_ms = 0          # latest round-trip the client reported (heartbeat)
        self.clock = None  # how far its mods' count of frames was, and when it said so (name_clock)
        self.ping_samples: list[tuple[int, float, int]] = []  # pong stamp, receipt time, RTT in ms
        self.input_epochs = False
        self.floor_capable = False
        self.gear_capable = False
        self.supply_capable = False
        self.health_capable = False
        self.gold_capable = False
        self.dice_capable = False
        self.take_capable = False
        self.world_capable = False
        self.back_capable = False
        self.cover_capable = False
        self.join_capable = False
        self.referee_level = 0  # the most of REFEREE_MODES that this game goes along with
        # let into the run at a door, and not there yet: {"s": its first screen, "since", "host":
        # whose run it gets, "run": it is on its way}. And how often in this run
        self.joining = None
        self.join_tries = 0
        self.came_in = (0, 0.0)  # the last time that it worked out: on which screen, and when they were there
        self.told_floor = 0  # the transition at which they wait for this relay's word, alone (try_door)
        # A test player (fake_player.py): it is in the run and has no game, so there is no
        # world of its own to compare with the others, and nothing for it to go along with.
        self.no_world = False
        # where this player is (LATE_S): the screen and frame of their newest input, their
        # levels of late, when input last came, and since when it comes without a pause
        self.place = (0, 0)
        self.levels: dict[int, Late] = {}
        # a simulation server's game: whose input it lacks, from which frame, and since when (never_comes)
        self.lacks: dict[int, tuple] = {}
        self.input_at = 0.0
        self.input_since = 0.0
        # which connection of this game this is: a hello said again because its answer was
        # lost has the same, a game started again another
        self.hello = ""
        self.hello_kind = None  # and what it asked for (create, join, matchmake), and when it said so last
        self.hello_at = now()
        self.base = 0
        self.ready_screen = 0
        # the last input datagram we relayed from this client. On a mid-run
        # departure it's handed to the survivors so they converge on identical
        # inputs for the departed slot instead of each guessing (which desyncs).
        self.last_input = None
        # reliable channel bookkeeping
        self.next_client_seq = 1  # next unduplicated event seq expected from this client
        self.acked_up_to = 0      # highest server event seq this client has acked
        self.said: dict[int, list] = {}  # those since: seq -> [when it was sent last, how often]
        self.again = intake.Bucket(AGAIN_BYTES_PER_S, AGAIN_BYTES, now())
        # desync log upload in progress (see on_logup), the last one finished, and
        # when this client's recent uploads began (the per-hour limit)
        self.log_upload = None
        self.log_done = None
        self.log_times: list[float] = []

    @property
    def push_addr(self):
        if self.reply_to_source:
            return self.source_addr
        return (self.ip, self.listen_port)

    def to_lobby_entry(self) -> dict:
        return {"slot": self.slot, "name": self.name, "ready": self.ready, "char": self.char,
                "dest": self.start_dest, "n": self.came}

    @property
    def launch(self) -> str:
        """Which start of their game this is: a hello says `<launch>-<number>`."""
        return self.hello.rpartition("-")[0]


class Room:
    """A lobby / game session identified by a join code."""

    def __init__(self, code: str, mod_name: str, mod_version: str):
        self.code = code
        self.mod_name = mod_name
        self.mod_version = mod_version
        self.clients: dict[str, Client] = {}  # client_id -> Client
        self.opened_by = ""  # the address it was opened from, as intake.address_key has it
        # [world, level, theme] the run starts at (a camp shortcut), or None for
        # 1-1. Kept on the ROOM so an instant restart returns to the same door.
        self.start_dest = None
        self.started = False
        self.seed = None
        self.last_restart_nonce = None  # (slot, nonce) of it: a client resends its request
        self.last_restart_at = 0.0      # coalesce simultaneous restart presses (public rooms)
        self.event_seq = 0
        self.input_epoch = None
        self.server_floors = False
        self.server_gear = False
        self.server_supplies = False
        self.server_health = False
        self.shared_dice = False
        self.server_gold = False
        self.server_takes = False
        self.server_world = False
        # who compares the players' games in this run (referee.Referee), or None. How much of
        # its word counts (REFEREE_MODES), and the player whose game was asked to load its
        # floor again with everybody
        self.referee = None
        self.referee_level = self.referee_faults = 0
        self.floor_from = 0
        self.warped_to = 0  # the number of the newest floor that everybody was sent to again
        # a late player's input may be decided here (LATE_S), and the run's input delay
        self.covers = False
        # players may come into the run at a door, the players' slots by the number of their
        # spelunker (1 to 4), and the world host's run for somebody new, as far as it has come
        self.joins = False
        self.order: list[int] = []
        self.run_parts = None
        self.input_delay = MIN_INPUT_DELAY
        self.clock = 0  # where the mods' count of frames went to last (name_clock)
        # the id of the simulation server whose room this is, also while it is gone
        self.sim_id = None
        # the latest run_start as sent, for a server coming back into the run
        self.run_payload = None
        # who left the run since: their player_left payloads
        self.run_left: list[dict] = []
        # whose the spelunker of each slot is in this run, by the id of their game
        self.run_people: dict[int, str] = {}
        # its way back: {"n": which attempt, "seen": when it last said how it goes, None
        # while the run has only been asked for}. See SIM_RETURNS.
        self.back = None
        self.back_n = 0
        self.returns_left = SIM_RETURNS
        self.returned_at = None
        self.last_floor_screen = 0
        self.event_log: list[dict] = []  # sequenced events somebody has not acknowledged yet
        self.event_bytes = 0  # ...and how many bytes they are
        self.lobby_n = 0  # which lobby message is the latest (push_lobby)
        # who is in the room (Client.came), and the first lobby message that said so
        self.people: set[int] = set()
        self.people_n = 0
        # players whose game went silent: client id -> (slot, when). See PLACE_KEPT_S
        self.places: dict[str, tuple[int, float]] = {}
        # ...and who of them came before whom (Client.nth): client id -> nth. They have not left. So the room is that
        # of whoever opened it as soon as they are back, however long that takes
        self.ranks: dict[str, int] = {}
        self.arrivals = 0  # how many came into this room so far
        # what the mods are on for the next run (note_word): everybody up to this arrival has all of what has come through last.
        # None: nothing has since the last run began. And what is on its way: who says it -> [which one, that, the last part]
        self.word = None
        self.word_comes: dict[int, list] = {}
        self.created_at = now()
        # matchmaking: public rooms are the ones Matchmaking (and hosting on the
        # official server) find-or-create; private (friend / dedicated-hosted)
        # rooms stay False and are never handed out by matchmake. Rooms are
        # matched purely on the mod fingerprint (mod_version) — i.e. an identical
        # enabled-script list, which is what deterministic lockstep requires.
        self.public = False
        # The slot whose game is the authoritative world simulation for the run in
        # progress. NOT the same thing as host() below: a host who left the run is still
        # the room's while they wait in the camp. Mirrors the client's
        # Network.runHostSlot, including promotion when the holder leaves.
        self.run_host_slot = 0
        # The simulation server is running the room's latest run as its world host:
        # from a run_start it hosts until its own game ends the run (endrun, or
        # `at` somewhere other than a floor), it is told the run is over
        # (end_sim_run), or it steps out (on_resign). Only then is anything it sends
        # relayed: once it is out of the run, a seed or a floor fingerprint from its
        # world is not the run's, and players who already started the next run would
        # take it for theirs.
        self.sim_in_run = False
        # is any player heard, and since when again after nobody was (tick_room). And when the last run began
        self.heard, self.heard_since, self.heard_until, self.began_at = True, 0.0, 0.0, 0.0
        self.unheard: collections.deque[tuple[float, float]] = collections.deque(maxlen=8)  # from when to when nobody was
        # when its own game last ended its run (its endrun): it is on its way to its
        # death screen, a Quick Restart from there is worth waiting for
        self.sim_ended_at = 0.0
        # every player has ended the run and the server has until then to finish it
        # (SIM_FINISH_S); 0 = not waiting
        self.sim_finish_until = 0.0
        # a run start waiting for the server to reach the players' screen (SIM_WAIT_S):
        # {"frm": screen, "until": deadline, "came": how many had come into the room by then}
        self.held_start = None
        # the last time a player in the run was silent too, or the run's start: a
        # silent simulation server has SIM_SILENCE_S from here (sim_silence)
        self.players_back_at = 0.0
        # input history of players who left the room during the run, for on_fill:
        # the server may still be simulating the frames they played
        self.departed_inputs: dict[int, dict[int, intake.Frames]] = {}
        self.stood_still: set[tuple[int, int]] = set()  # whose input was settled after they had gone, and on which screen

    @property
    def sim(self) -> Client | None:
        """The room's simulation server, if it has one.

        The world it runs is the authoritative one: it is the run host of every run
        (promote_run_host). The players in it ready up, start and restart exactly
        as in any private room; host() is still one of the PLAYERS. Should it go,
        the room carries on as an ordinary private room (drop_client)."""
        return next((c for c in self.clients.values() if c.sim), None)

    def scoped_inputs(self) -> bool:
        """All games in the run understand run IDs and the lower delay floor."""
        return all(c.input_epochs for c in self.clients.values() if not c.late_pending)

    def players(self) -> list[Client]:
        """Everyone in the room but a simulation server."""
        return [c for c in self.clients.values() if not c.sim]

    def in_run(self):
        """Clients that are part of the run in progress.

        Two kinds of client are deliberately excluded, because both sit in the
        room without simulating the run and neither may be treated as the one
        driving it:
          * a late-joiner, who may even be the room's host; and
          * someone who ended their adventure (left_run) -- leaving the RUN does
            not leave the ROOM, which is exactly why the in-game header still
            counted them and why the run host was never handed on."""
        return [c for c in self.clients.values()
                if not c.late_pending and not c.left_run]

    def promote_run_host(self) -> int:
        """Hand the run host to the lowest slot still IN the run. Returns it.

        A simulation server keeps it whoever else leaves: that is what it is for.
        Only once it has gone, or stepped out of the run (on_resign), does the role
        fall back to a player."""
        if self.sim is not None and not self.sim.left_run:
            self.run_host_slot = self.sim.slot
            return self.run_host_slot
        playing = self.in_run()
        self.run_host_slot = min((c.slot for c in playing), default=0)
        return self.run_host_slot

    def kept_places(self) -> dict[str, int]:
        """The places of players whose game went silent a moment ago: client id -> slot."""
        self.places = {cid: at for cid, at in self.places.items() if now() - at[1] < PLACE_KEPT_S}
        return {cid: at[0] for cid, at in self.places.items()}

    def free_slot(self, cid: str = "") -> int:
        """The place for somebody who comes in: their own from before, else one that is nobody's,
        else one whose player may still come back. 0: the room is full."""
        used = {c.slot for c in self.players()}
        free = [slot for slot in range(1, MAX_PLAYERS_PER_ROOM + 1) if slot not in used]
        kept = self.kept_places()
        if kept.get(cid) in free:
            return kept[cid]
        return next((slot for slot in free if slot not in kept.values()), free[0] if free else 0)

    def host(self) -> Client | None:
        """The player who has been in the room longest. One whose game crashed is that again when they
        come back (Room.ranks), because the progress that everybody plays on is theirs, and what is
        reached there counts for nobody else. Never a simulation server: the players' lobby decides
        when to start, as in any private room.

        Until 1.0.35 it was the lowest slot. Then the first stranger to come after the host had
        gone was the host at once, with a save of their own that nobody else had (saveShare.lua)."""
        return min(self.players(), key=lambda c: c.nth, default=None)

    def awaits_host(self) -> bool:
        """Has somebody who was here before the host dropped out a moment ago? They have the room again when they
        are back, and until then everybody stays on their progress (saveShare.lua)."""
        host = self.host()
        return host is not None and any(self.ranks.get(cid, host.nth) < host.nth for cid in self.kept_places())

    def first(self, playing: list[Client]) -> Client | None:
        """The one of these players who counts where there is no other reason to choose: the
        room's host, or if they are not one of them, whoever has the lowest slot."""
        host = self.host()
        return host if host in playing else min(playing, key=lambda c: c.slot, default=None)

    def others(self, client_id: str):
        return [c for c in self.clients.values() if c.client_id != client_id]


class ModdedOnlineServer(asyncio.DatagramProtocol):
    def __init__(self, dedicated: bool = False, discord: DiscordForwarder | None = None,
                 referee: str = "repair", limits: intake.Limits | None = None, trusted=(), log_addresses: bool = False):
        # dual-stack: one transport per address family (IPv4 + IPv6). IPv6
        # lets players host on CGNAT connections (5G home internet) where
        # IPv4 port forwarding is impossible.
        self.transports: list = []
        self.ways: dict[bool, object] = {}  # is it for IPv6? -> the one of them that is
        self.rooms: dict[str, Room] = {}
        # set when the last room closes: the self-hosted session is over, so the
        # server process exits (the tick loop watches)
        self.shutdown = False
        self.stopping = False  # the system has told us to end (stop)
        # What systemd has started has to say that it is alive, twice as often as it is asked to (tell_systemd)
        asked = os.environ.get("WATCHDOG_USEC", "")
        self.alive_every, self.alive_at = min(ALIVE_S, int(asked) / 2e6) if asked.isdigit() else ALIVE_S, now()
        # dedicated (--dedicated): run this server on a separate machine that
        # stays up across sessions. It NEVER exits on its own when the last player
        # leaves — rooms just close and it waits for the next one. Auto-launched
        # local servers leave this off so they clean themselves up when done.
        self.dedicated = dedicated
        # Where desync logs go. Off unless the operator configured Discord: the
        # default object refuses every upload (see on_logup).
        self.discord = discord if discord is not None else DiscordForwarder()
        self.posts_in_flight = 0
        # one of REFEREE_MODES
        self.referee_mode = referee if referees is not None else "off"
        # who may send how much, and what a message has to look like (intake.py). `trusted` addresses have no
        # limits of their own. This machine is one: test tools, and everybody who comes through a tunnel program here
        self.limits = limits if limits is not None else intake.Limits()
        self.gate = intake.Gate(self.limits, now(), ("127.0.0.1", "::1", *trusted))
        # Addresses are not written down (`who`). The salt is this process's alone, so that not even a list of
        # all addresses there are tells which one it was.
        self.log_addresses = log_addresses
        self.salt = secrets.token_bytes(16)
        self.quiet = Quiet()
        self.count: collections.Counter = collections.Counter()  # since the last line about it (statistics)
        self.refusals: collections.Counter = collections.Counter()
        self.counted_since, self.cpu = now(), time.process_time()
        self.own_port = None  # this relay's own address, as it sees itself
        self.word, self.word_at, self.word_came = 0, None, False  # the last thing it said to itself, and when
        self.lag, self.lag_since = 0.0, now()  # how long what comes waits, on average over some seconds

    # ---------------------------------------------------------------- plumbing

    def connection_made(self, transport):
        self.transports.append(transport)
        sock = transport.get_extra_info("socket")
        if sock is not None:
            self.ways.setdefault(sock.family == socket.AF_INET6, transport)
            if self.own_port is None:
                host, *rest = sock.getsockname()
                self.own_port = ({"0.0.0.0": "127.0.0.1", "::": "::1"}.get(host, host), *rest)

    def feel_own_port(self, t: float):
        """How long does what comes wait until this relay looks at it? It says a word to its own port and sees.
        Its ticks are on time even with more to do than it can: between two of them it looks at one datagram after the
        other, and the system throws away what it has no room for."""
        if self.own_port is None or self.word_at is not None and t - self.word_at < WORD_LOST_S:
            return
        if self.word_at is not None and self.word_came:  # (if none ever came, something on this machine is in the way)
            self.waited(t - self.word_at, t)
        self.word += 1
        self.word_at = t
        self.transports[0].sendto(b"%d" % self.word, self.own_port)

    def hear_own_word(self, data: bytes, t: float):
        if self.word_at is not None and data == b"%d" % self.word:
            self.waited(t - self.word_at, t)
            self.word_at, self.word_came = None, True

    def waited(self, seconds: float, t: float):
        seconds = min(seconds, 2 * WORD_LOST_S)  # (after this machine has slept for an hour, too)
        self.lag += (seconds - self.lag) * min(1.0, (t - self.lag_since) / LAG_OVER_S)
        self.lag_since = t

    def transport_for(self, addr):
        return self.ways.get(":" in addr[0]) or (self.transports[0] if self.transports else None)

    def send(self, addr, msg: dict):
        transport = self.transport_for(addr)
        if transport is None:
            return
        data = packed(msg)
        self.count["out"] += 1
        self.count["bytes out"] += len(data)
        try:
            transport.sendto(data, addr)
        except OSError as exc:
            if self.quiet.lets("send failed"):
                log.warning("send to %s failed: %s", self.who(addr), exc)

    def broadcast(self, room: Room, msg: dict, exclude_id: str | None = None):
        packet = Packet(msg)
        for client in room.clients.values():
            if client.client_id != exclude_id:
                self.send(client.push_addr, packet)

    def who(self, addr) -> str:
        """An address as the log has it: the same word for the same one for as long as this relay runs, which is
        what it takes to follow somebody through the log, and not the address (--log-addresses)."""
        if self.log_addresses:
            return f"{addr[0]}:{addr[1]}"
        tag = hashlib.blake2b(intake.address_key(addr[0]).encode("utf-8"), key=self.salt, digest_size=3)
        return f"<{tag.hexdigest()}>:{addr[1]}"

    def datagram_received(self, data, addr):
        t = now()
        if addr == self.own_port:
            self.hear_own_word(data, t)
            return
        self.count["in"] += 1
        self.count["bytes in"] += len(data)
        if not self.gate.lets_in(addr[0], len(data), t):
            self.refused("more than one address may send", addr)
            return
        msg, why = intake.read(data)
        if msg is None:
            self.refused(why, addr)
            return
        kind = msg["t"]
        if kind in ("create", "join", "matchmake") and not self.may_say_hello(msg, addr, t):
            return
        msg["size"] = len(data)
        try:
            getattr(self, "on_" + kind)(msg, addr)
        except Exception:
            self.count["failed"] += 1
            if self.quiet.lets(f"error handling {kind}"):
                log.exception("error handling %r from %s", kind, self.who(addr))

    def refused(self, why: str, addr):
        """Something that came is not looked at. The one who sent it gets no answer."""
        self.count["refused"] += 1
        self.refusals[why] += 1
        if self.quiet.lets("refused: " + why):
            log.info("refused a datagram from %s: %s", self.who(addr), why)

    def may_say_hello(self, msg, addr, t: float) -> bool:
        if not self.gate.allows("hello", addr[0], t):
            self.refused("too many hellos from one address", addr)
            return False
        if msg.get("pv", PROTOCOL_VERSION) < OLDEST_PROTOCOL:
            self.refuse(msg, addr, "old_game")
            return False
        return True

    def full(self, addr) -> str | None:
        """Why nobody can open a room from there now, or None."""
        if len(self.rooms) >= self.limits.rooms or self.lag > LAG_MOST_S:
            if self.quiet.lets("no new room"):
                log.warning("no new room for %s: %d rooms are open, and what comes waits %.0f ms",
                            self.who(addr), len(self.rooms), self.lag * 1000)
            return "server_full"
        key = intake.address_key(addr[0])
        from_there = sum(room.opened_by == key for room in self.rooms.values())
        return "too_many_here" if from_there >= self.limits.rooms_of_one and not self.gate.is_trusted(addr[0]) else None

    def crowded(self, addr) -> bool:
        """Are there as many players from there as one address may have?"""
        key = intake.address_key(addr[0])
        there = sum(intake.address_key(c.ip) == key for room in self.rooms.values() for c in room.clients.values())
        return there >= self.limits.players_of_one and not self.gate.is_trusted(addr[0])

    def find_client(self, msg, addr) -> tuple[Room, Client] | tuple[None, None]:
        room = self.rooms.get(str(msg.get("room", "")).upper())
        if room is None:
            return None, None
        client = room.clients.get(str(msg.get("cid", "")))
        if client is None or msg.get("h") and client.hello and msg["h"] != client.hello:
            return None, None  # nobody we know, or a connection of theirs that is over
        if msg.get("t") == "ping" and client.hello and not msg.get("h"):
            return None, None  # their game was started again, and its hello is still to come: no word from the one we know
        client.last_seen = now()
        client.answered = True
        client.ip = addr[0]      # follow IP changes, keep declared listen port
        client.source_addr = addr  # relay-mode replies chase the live NAT mapping
        self.gate.heard(addr[0], client.client_id, client.last_seen)
        return room, client

    @staticmethod
    def passes_on(client: Client, msg) -> bool:
        """Is there room for this in what is passed on of that player's (PASSED_ON_BYTES)?"""
        return client.passed_on.take(msg.get("size", 0), client.last_seen)

    # ---------------------------------------------------------------- lobby

    def on_create(self, msg, addr):
        """{"t":"create","cid":..,"name":..,"port":..,"mod":..,"modv":..}
        Hosting ALWAYS opens a private (code-only) room. Matchmaking never hands
        these out — only rooms it opened itself (see on_matchmake) are public —
        so a hosted game can only be joined by someone with its room code."""
        cid = str(msg.get("cid", ""))
        sim = bool(msg.get("sim"))
        if sim and cid and self.sim_again(msg, addr):
            return
        # A game from before dev131 has no other way back into a room it hosts, and their friends have that code
        theirs = None if sim or msg.get("h") else next((room for room in self.rooms.values() if cid in room.clients
                                                        and room.clients[cid] is room.host()
                                                        and not room.public and room.sim_id is None), None)
        if not sim and not self.take_over(msg, addr, into=theirs):
            return
        # resend of a create whose `joined` reply was lost: this client is already
        # hosting a room — hand that one back instead of spawning a duplicate.
        for room in self.rooms.values():
            if room is theirs or cid and cid in room.clients:
                self.join_room(room, msg, addr, sim_ok=sim)
                return
        # A simulation server may ask for a fixed code, so the players of an
        # always-on server can keep one code. Taken, or not four letters: a fresh one.
        code = None
        wanted = str(msg.get("code") or "").upper()
        if sim and len(wanted) == 4 and wanted.isascii() and wanted.isalpha():
            if wanted in self.rooms:
                self.refuse(msg, addr, "code_taken", room=wanted)
                return
            code = wanted
        # room.public stays False (Room default): hosted rooms are never public
        room = self.open_room(msg, addr, code)
        if room is None:
            return
        self.join_room(room, msg, addr, sim_ok=sim)
        log.info("room %s created by %s (%s)%s", room.code, intake.name_of(msg.get("name")), self.who(addr),
                 " -- a simulation server" if sim else "")

    def open_room(self, msg, addr, code: str | None = None) -> Room | None:
        """A new room for whoever says hello, or None: there is no room for one, and they know why."""
        why = self.full(addr) or ("too_many_here" if self.crowded(addr) else None)
        if why is not None:
            self.refuse(msg, addr, why)
            return None
        code = code or self.new_room_code()
        room = self.rooms[code] = Room(code, str(msg.get("mod", "?")), str(msg.get("modv", "?")))
        room.opened_by = intake.address_key(addr[0])
        self.shutdown = False  # (the one they came from may just have been the last)
        return room

    def sim_again(self, msg, addr) -> bool:
        """A simulation server that already has a room is back: its game died and was started
        again, or lost the relay for a while. It keeps its id across launches and says which
        connection this is (`h`; a game before dev125 says nothing and is treated as ever).
        It gets its room back, with everyone in it and any run in progress, and comes in from
        outside that run like one that stepped out. False: not that."""
        cid, h = str(msg["cid"]), str(msg.get("h") or "")
        room = next((r for r in self.rooms.values() if r.sim_id == cid), None)
        if room is None or not h:
            return False
        known = room.clients.get(cid)
        if known is not None and known.hello == h:
            return False  # the same hello again
        if str(msg.get("mod", "?")) != room.mod_name or str(msg.get("modv", "?")) != room.mod_version:
            log.info("room %s: its simulation server is back with other mods: not its room any more",
                     room.code)
            room.sim_id = None
            if known is not None:
                self.drop_client(room, known, "came back with other mods")
            return False
        if known is not None:
            if now() - known.last_seen < SIM_TAKEOVER_S:
                self.refuse(msg, addr, "sim_in_use", room=room.code)
                return True
            if room.started and room.sim_in_run:
                self.sim_leaves_run(room, known, "its game was started again")
            room.sim_in_run = False
            room.back = None
            room.clients.pop(cid)
        self.join_room(room, msg, addr, sim_ok=True, again=True)
        log.info("room %s: its simulation server is back (%s)%s", room.code, self.who(addr),
                 ", a run is in progress" if room.started else "")
        self.release_held_start(room)
        return True

    def take_over(self, msg, addr, into: Room | None = None) -> bool:
        """A player says hello. Their game keeps its id, and `h` says which connection of it this
        is, as `<launch>-<number>`. The one we know: its hello said again, because the answer was
        lost. Another one: they left and joined again, their game had lost us for a while, or it
        was started again. Then what this relay still has of them is over, wherever it is: its
        channel, its part in the run. They come in anew, into the same place if it is the same
        room (`into`). A game from before dev131 does not say `h`: see `over`.

        False: a game that is running somewhere else has this id (a copied pack folder). It takes
        another one then. Or this hello is from before the connection we know, and only came late."""
        cid, h = str(msg.get("cid", "")), str(msg.get("h") or "")
        if any(self.before(h, room.clients[cid].hello) for room in self.rooms.values() if cid in room.clients):
            return False
        stale = [(room, room.clients[cid]) for room in self.rooms.values()
                 if cid in room.clients and self.over(room.clients[cid], msg)]
        if any(c.launch != h.rpartition("-")[0] and now() - c.last_seen < PLAYER_TAKEOVER_S for _, c in stale):
            log.info("%s (%s) says hello with the id of a game that is there", intake.name_of(msg.get("name")),
                     self.who(addr))
            self.refuse(msg, addr, "id_in_use")
            return False
        for room, client in stale:
            self.drop_client(room, client, "is back with another connection" if room is into
                             else "went to another room", coming=room is into)
        return True

    @staticmethod
    def over(client: Client, msg) -> bool:
        """Is this hello by another connection of that game than the one we know?

        One from before dev131 does not say (`h`). If its answer was lost, it says the same hello again within a moment,
        and no event has gone either way. Until 1.0.36 any hello of such a game was taken for one that is back, and
        it was not told where its channel starts now: where something had been said in the room before, it never
        heard another word of it, no run start either, whether it was back or only its first answer had got lost."""
        h = str(msg.get("h") or "")
        if h and client.hello:
            return h != client.hello
        return (client.acked_up_to > client.base or client.next_client_seq > 1
                or client.hello_kind != msg.get("t") or now() - client.hello_at > SAME_HELLO_S)

    @staticmethod
    def before(h: str, known: str) -> bool:
        """Is this an earlier connection of the very game that has the one we know?"""
        (launch, _, n), (known_launch, _, known_n) = h.rpartition("-"), known.rpartition("-")
        return (launch == known_launch and all(v.isdecimal() and len(v) < 10 for v in (n, known_n))
                and int(n) < int(known_n))

    @staticmethod
    def reply_addr(msg, addr):
        """Where somebody listens who is in no room (port 0: where they send from)."""
        return addr[0], int(msg.get("port", 0)) or addr[1]

    def refuse(self, msg, addr, why: str, **more):
        """The answer to a hello that does not get in. `h` says to which: whoever has tried
        something else in the meantime must not take it for the answer to that."""
        self.send(self.reply_addr(msg, addr), {"t": "error", "err": why, "h": msg.get("h"), **more})

    def on_join(self, msg, addr):
        """{"t":"join","room":..,"cid":..,"name":..,"port":..,"mod":..,"modv":..}"""
        code = str(msg.get("room", "")).upper()
        room = self.rooms.get(code)
        name, mods = intake.name_of(msg.get("name")), intake.shown(msg.get("modv"), 400)
        if not self.gate.allows("guess", addr[0], now(), look=True):
            # Whoever tries code after code finds a room sooner or later. Said before it is known whether
            # there is one, or the answer would tell.
            self.refuse(msg, addr, "slow_down", room=code)
            return
        if room is None:
            self.gate.allows("guess", addr[0], now())
            if self.quiet.lets("no such room"):
                log.info("join rejected: no room %s, for %s (%s) from %s", intake.shown(code, 16), name, mods, self.who(addr))
            self.refuse(msg, addr, "no_such_room", room=code)
            return
        if str(msg.get("mod", "?")) != room.mod_name or str(msg.get("modv", "?")) != room.mod_version:
            if self.quiet.lets("mod mismatch"):
                log.info("join rejected: mod mismatch (%s from %s has %s %s, room %s has %s %s)", name, self.who(addr),
                         intake.shown(msg.get("mod")), mods, code, intake.shown(room.mod_name),
                         intake.shown(room.mod_version, 400))
            self.refuse(msg, addr, "mod_mismatch", room=code, mod=room.mod_name,
                        modv=self.no_longer_than(room.mod_version, msg))
            return
        # Joining by code works even mid-run: an already-started room takes the
        # player as a LATE-JOINER. They pick a character, wait in the camp, and
        # come in at the run's next door (let_in). A room that has not started is
        # a normal join.
        if msg.get("sim") or self.take_over(msg, addr, into=room):
            self.join_room(room, msg, addr)

    @staticmethod
    def no_longer_than(mods: str, msg) -> str:
        """The room's mods for somebody who has others, up to a kilobyte more than they have sent: an answer much
        longer than the question is what people use other people's servers for. Cut between two mods, and those that
        they have too come first: their game says of one that is not in the answer that the room does not have it."""
        most = msg.get("size", len(mods)) + 1000
        if len(mods) <= most:
            return mods
        version, plus, rest = mods.partition(" + ")
        theirs = {mod.partition(":")[0] for mod in str(msg.get("modv")).partition(" + ")[2].split("|")}
        rest = "|".join(sorted(rest.split("|"), key=lambda mod: mod.partition(":")[0] not in theirs))
        return (version + plus + rest)[:most].rpartition("|")[0]

    def join_room(self, room: Room, msg, addr, sim_ok: bool = False, again: bool = False):
        cid = str(msg.get("cid", ""))
        listen_port = int(msg.get("port", 0))  # 0 = relay mode (reply to source)
        name = intake.name_of(msg.get("name"))
        if not cid:
            return
        # A simulation server only ever runs a room it created (on_create). Joining
        # someone else's as one would give their run a member that never sends an
        # input, and every machine would wait on it forever.
        sim = bool(msg.get("sim"))
        if sim and not sim_ok:
            self.refuse(msg, addr, "sim_needs_own_room", room=room.code)
            return
        client = room.clients.get(cid)
        if client is not None:
            # The answer to this very hello was lost, or the hello came twice: its channels stand as they are.
            # Another connection of theirs has come in anew (take_over), but for a simulation server from before dev125.
            # That one does not say which it is, and keeps its place. Both its channels start again.
            if self.over(client, msg):
                client.next_client_seq, client.said = 1, {}
                client.acked_up_to = client.base = room.event_seq
            client.ip, client.source_addr, client.last_seen = addr[0], addr, now()
            client.listen_port, client.reply_to_source = listen_port, listen_port == 0
        else:
            if not sim and len(room.players()) >= MAX_PLAYERS_PER_ROOM:
                self.refuse(msg, addr, "room_full", room=room.code)
                return
            if room.clients and self.crowded(addr):  # (a new room: see open_room)
                self.refuse(msg, addr, "too_many_here", room=room.code)
                return
            client = Client(addr, listen_port, name, cid)
            client.sim = sim
            client.input_epochs = msg.get("inputv") == 1
            client.floor_capable = msg.get("floorv") == 1
            client.gear_capable = msg.get("gearv") == 1
            client.supply_capable = msg.get("supplyv") == 1
            client.health_capable = msg.get("healthv") == 1
            client.gold_capable = msg.get("goldv") == 1
            client.dice_capable = msg.get("dicev") == 1
            client.take_capable = msg.get("takev") == 2
            client.world_capable = msg.get("worldv") == 2
            client.back_capable = msg.get("backv") == 1
            client.cover_capable = msg.get("coverv") == 1
            client.join_capable = msg.get("joinv") == 1
            client.says_loads = msg.get("loadv") == 1
            if "clk" in msg:
                client.clock = (msg["clk"], now())
            level = msg.get("refv")
            client.referee_level = level if type(level) is int and level > 0 else 0
            client.no_world = msg.get("noworld") == 1
            client.hello = str(msg.get("h") or "")
            client.slot = SIM_SLOT if sim else room.free_slot(cid)
            room.arrivals += 1
            if not room.players() and not room.kept_places():
                room.ranks = {}  # a room that a simulation server has kept open: other people, or another evening
            room.places.pop(cid, None)
            client.came = room.arrivals
            client.nth = room.ranks.pop(cid, 0) or room.arrivals
            if sim:
                room.sim_id = cid
            # Nothing of what was said in this room before is their business: their channel starts
            # at "now". Until 1.0.35 only a late-joiner's did. Whoever came into a lobby after a
            # run got every event since the room was opened, the start of that run too, and their
            # game went off into it alone.
            client.acked_up_to = client.base = room.event_seq
            if again:
                # the room's own server, started again: a run in progress goes on without it for now
                client.left_run = room.started
            elif room.started and not sim:
                # dropping into a game in progress: stay OUT of the current run's
                # roster/lockstep until readied, and brought in at a door or
                # swept into the next run start.
                client.left_run = True
                client.late_pending = True
            room.clients[cid] = client
        client.hello_at, client.hello_kind = now(), msg.get("t")
        log.info("room %s: %s joined as slot %d%s, pushing to %s, mods %s",
                 room.code, client.name, client.slot,
                 " (a run is in progress)" if client.late_pending else "", self.who(client.push_addr),
                 intake.shown(room.mod_version, 400))
        self.send(client.push_addr, {
            "t": "joined", "room": room.code, "slot": client.slot, "h": client.hello or None,
            "pv": PROTOCOL_VERSION, "srv": SAID_TO_OLD_GAMES.get(room.mod_version.split(" ")[0], SERVER_VERSION),
            "mod": room.mod_name, "modv": room.mod_version,
            # where their reliable channel starts: what was said before is not for them
            "base": client.base,
            # will a desync log sent here reach a Discord channel?
            "logs": self.discord.enabled,
        })
        self.push_lobby(room)

    def on_matchmake(self, msg, addr):
        """Matchmaking: {"t":"matchmake","cid":..,"name":..,"port":..,"mod":..,"modv":..}.
        Drop the caller into an open PUBLIC room with the same mod list (matched
        on the mod fingerprint), opening a fresh public one if none are waiting.
        No room code is needed — the reply is a normal `joined`, so the client
        flow is identical to a create/join from there on."""
        cid = str(msg.get("cid", ""))
        if not cid:
            return
        if msg.get("sim"):
            self.refuse(msg, addr, "sim_needs_own_room")
            return
        mod_name = str(msg.get("mod", "?"))
        mod_version = str(msg.get("modv", "?"))
        want_started = bool(msg.get("started"))
        find_only = bool(msg.get("find"))  # find an open lobby but DON'T open a new one

        # Resend / already placed: if this client is already in a room, rejoin
        # THAT one. A lost `joined` reply makes the client resend its matchmake;
        # without this it could be matched into a second room and end up in two.
        for room in self.rooms.values():
            if cid in room.clients and not self.over(room.clients[cid], msg):
                self.join_room(room, msg, addr)
                return

        # Rooms with our mod list and a free slot that have not started yet, or that have
        # (`started`: they come in as a late-joiner, see join_room). The one that their game dropped
        # out of goes first (Room.ranks). Of the others the one with the LOWEST
        # OVERALL PING (room_ping_score) rather than just the oldest — that is the room whose
        # lockstep input delay will be smallest.
        rooms = self.matchmake_candidates(mod_name, mod_version, started=want_started, cid=cid)
        room = min(rooms, default=None,
                   key=lambda r: (cid not in r.ranks and cid not in r.clients, self.room_ping_score(r)))
        # None waiting. A plain "Start Queue" (find_only) does NOT open one — it
        # reports back so the client can offer "start a new game" vs "join a game
        # in progress". START NEW GAME comes back without find_only and opens one. Until then
        # nothing has happened: their place in a game may still be waiting for them.
        if room is None and (want_started or find_only):
            self.refuse(msg, addr, "no_started_game" if want_started else "no_unstarted_game")
            return

        if not self.take_over(msg, addr, into=room):
            return
        if room is not None:
            log.info("matchmake: %s joins %s public room %s (best of %d by ping, score %s)",
                     intake.name_of(msg.get("name")), "running" if want_started else "open", room.code, len(rooms),
                     self.room_ping_score(room))
            self.join_room(room, msg, addr)
            return

        # Open a fresh public room with this mod list.
        room = self.open_room(msg, addr)
        if room is None:
            return
        room.public = True
        log.info("matchmake: no open room — %s opened public room %s", intake.name_of(msg.get("name")), room.code)
        self.join_room(room, msg, addr)

    def on_ready(self, msg, addr):
        """{"t":"ready","room":..,"cid":..,"ready":true/false,"char":ENT_TYPE}"""
        room, client = self.find_client(msg, addr)
        if client is None or client.sim:
            return  # a simulation server is never a player waiting to start
        client.ready = bool(msg.get("ready"))
        char = msg.get("char")
        if isinstance(char, int) and CHARS[0] <= char <= CHARS[1]:
            client.char = char
        client.house = self.read_house(msg.get("house")) or client.house
        # which camp door they are standing at (None = main door / 1-1)
        client.start_dest = parse_start_dest(msg.get("dest"))
        if room.started and client.left_run:
            client.readied_after_leaving = client.ready
        # Ready is ready: the next run start includes them. Until 1.0.35 only while a run was
        # on, so a late-joiner who got to the camp after it had ended was left out of every
        # later run, and the others could start without them.
        if client.ready:
            client.late_pending = False
        # Ready while a run is on that they are not part of: they came late, left it or lost the
        # connection. They come in at its next door (let_in), or with the next run.
        if client.ready and room.started and client.left_run:
            log.info("room %s: %s waits to come into the run%s", room.code, client.name,
                     "" if client in self.waiting(room) else ", and has to wait for the next one")
        self.push_lobby(room)

    def on_start(self, msg, addr):
        """Host requests run start: {"t":"start","room":..,"cid":..,"seed":optional}"""
        room, client = self.find_client(msg, addr)
        if client is None or room.started or room.held_start is not None or not self.knows_who_is_there(room, client, msg):
            return
        if client is not room.host():
            self.send(client.push_addr, {"t": "error", "err": "not_host"})
            return
        if not all(c.ready for c in room.players()):
            self.send(client.push_addr, {"t": "error", "err": "not_all_ready"})
            return
        client.house = self.read_house(msg.get("house")) or client.house
        # the door the run is starting from; remembered on the ROOM so an instant
        # restart drops everyone back at the same shortcut instead of 1-1
        room.start_dest = parse_start_dest(msg.get("dest"))
        # everyone is ready, and players are only ready in the camp
        self.begin_run(room, "camp")

    def on_restart(self, msg, addr):
        """Instant restart: {"t":"restart","room":..,"cid":..,"n":nonce,"from":screen,"e":run}
        Starts a fresh run (new seed, same party) for everyone immediately —
        mid-run or from the post-wipe death screen; simultaneous presses are
        coalesced into one run. The client resends under one nonce until
        run_start arrives; duplicates (same nonce) are ignored.

        While a run is on, any player IN it may: their games have counted the votes, and
        one of them asks (tallyRestartVotes). Until 1.0.35 only the lobby host's game asked
        and only the run host was heard, so there was no restart while the host was in the camp.
        Nobody who is out of the run restarts it. After a wipe anybody may, from the death
        screen, or anywhere in a public room. The camp's start is the host's. If everybody is dead
        on their game and the others' are not that far yet (goes_on), nobody knows which it is:
        then there is no answer, and they ask again."""
        room, client = self.find_client(msg, addr)
        if client is None or room.held_start is not None:
            return  # (a start already waiting for the simulation server serves this)
        if type(msg.get("e")) is int and msg["e"] != room.input_epoch:
            return  # asked for in the run before: another has begun since, theirs will hear of it
        if not self.knows_who_is_there(room, client, msg):
            return
        frm = parse_start_screen(msg.get("from"))
        if room.started:
            may = client in room.in_run()
            if may and frm == "death" and client.hello:
                return  # the run is over on their game, which says so until it is heard (on_endrun)
            if not may and client.died is not None and self.goes_on(room, *client.died) == "wait":
                return
        else:
            may = not client.sim and (client is room.host() or room.public or frm == "death")
        if not may:
            self.send(client.push_addr, {"t": "error", "err": "not_host"})
            return
        nonce = (client.slot, str(msg["n"])) if msg.get("n") else None
        if nonce is not None and nonce == room.last_restart_nonce:
            return  # a resend of a restart we already served
        # coalesce simultaneous presses (public: several players may hit Quick
        # Restart at once, each with its own nonce) into a single run. Whoever names the
        # run that is on (`e`, above) has heard of it, and means another one.
        if type(msg.get("e")) is not int and now() - room.last_restart_at < RESTART_DEDUP_S:
            return
        room.last_restart_at = now()
        room.last_restart_nonce = nonce
        # Whoever asks for a run plays in it, although they came during another one and have not been through a door of
        # the camp since. Until 1.0.37 it began without them, and with nobody in it if nobody else was there.
        client.late_pending = False
        log.info("room %s: %s restarted the run", room.code, client.name)
        # the screen the restart was pressed on (an older client does not say)
        self.begin_run(room, frm)

    @staticmethod
    def may_say_it(room: Room, client: Client, p) -> bool:
        """What the mods are on (PROGRESS_EVENTS) is for the next run if whoever has the room says it, and for the one that is
        on (`r`) if its world host does. Somebody else may not have heard yet that this is not them any more, and a run may
        have begun since they have said it (`e`: the last one that they had heard of). None of that is passed on. So the last
        word that comes through whole is the one that counts, for every game. One from before dev133 does not say which of
        the two it is (`w` comes with all that a later one says)."""
        hosts_it = room.started and client.slot == room.run_host_slot
        if not isinstance(p, dict) or "w" not in p:
            return hosts_it or client is room.host()
        heard = p["e"] if type(p.get("e")) is int else 0
        if (room.input_epoch or 0) > max(heard, client.base):  # (its number is that of the event with which it began)
            return False
        return hosts_it if p.get("r") == 1 else client is room.host()

    @staticmethod
    def note_word(room: Room, client: Client, kind: str, p):
        """Something is said for the next run, in parts. Whoever is there by the first one has all of it when the last one is
        through. (The games count the parts just so. What comes from before dev133 is not said for a run.)"""
        if not isinstance(p, dict) or "w" not in p or p.get("r") == 1:
            return
        if kind == "saveown":
            room.word = room.arrivals
            return
        which, i = (p.get("g"), p.get("n")), p.get("i")
        if i == 1:
            room.word_comes[client.came] = [which, room.arrivals, 0]
        comes = room.word_comes.get(client.came)
        if comes is not None and comes[0] == which and i == comes[2] + 1:
            comes[2] = i
            if i == p.get("n"):
                room.word = comes[1]

    def knows_who_is_there(self, room: Room, client: Client, msg) -> bool:
        """Has the game that asks for a run heard who has come or left last (`ln`: the lobby message it has seen)?
        It asks as soon as everybody in the room has what the mods are on, as far as it knows (src/saveShare.lua).
        If somebody has come since, it hears of them now and asks again a second later. A game from before dev133
        does not say what it has heard."""
        if type(msg.get("ln")) is int and msg["ln"] < room.people_n:
            self.send(client.push_addr, self.lobby(room))
            return False
        return True

    def sim_fit(self, room: Room, frm) -> str:
        """Can the room's simulation server start a run from `frm`, the players'
        screen? "now": it is there. "wait": it is on its way. "out": it cannot get
        there, and the run starts without it.

        It has to have been where they were. Its game simulates the players'
        inputs, but what Spelunky 2.5 does with a floor also depends on where the
        game has been before it: room MQWI's server went from its death screen to
        the camp while the players Quick-Restarted from theirs, and built 1-2
        differently from the same seed."""
        sim = room.sim
        if sim is None or frm is None or sim.at is None:
            return "now"  # no server, an older client, or a server that never said
        if sim.at == frm:
            # A floor is only the same floor while it is still in the run: a server
            # that stepped out stays on whatever floor its world was on.
            if frm == "level" and not (room.started and room.sim_in_run):
                return "out"
            return "now"
        if frm == "death":
            # Only by dying with the party, after which the room has reopened: still
            # running the run that ended (it can be a moment behind the players), or
            # its own game has just ended it.
            finishing = (not room.started and sim.at == "level"
                         and (room.sim_in_run or now() - room.sim_ended_at < SIM_WAIT_S))
            return "wait" if finishing else "out"
        if frm == "camp":
            # It follows the lobby host to the camp, from anywhere -- but not out of a
            # run it is still running for players who are still on its floors.
            return "out" if (room.started and room.sim_in_run) else "wait"
        return "out"  # another floor of the run: only in the run itself

    def begin_run(self, room: Room, frm):
        """Start a fresh run from the players' screen `frm`, now or once the
        simulation server is there too (release_held_start)."""
        fit = self.sim_fit(room, frm)
        if fit == "wait":
            room.held_start = {"frm": frm, "until": now() + SIM_WAIT_S, "came": room.arrivals}
            log.info("room %s: run start from the %s waits for the simulation server (at %s)",
                     room.code, frm, room.sim.at if room.sim is not None else "?")
            self.push_lobby(room)
            return
        if fit == "out":
            log.info("room %s: the simulation server is not on the %s (at %s): "
                     "starting without it", room.code, frm,
                     room.sim.at if room.sim is not None else "?")
        self.start_run(room, frm=frm, sim_hosts=fit == "now")

    @staticmethod
    def gone_quiet(room: Room) -> list[Client]:
        """The players whom a run that begins has to do without (dev133): nothing has come from their game for as long as it
        would take to put it out of a run, and it is not that it loads something. In the run, everybody else would stand
        at its start until they are out. As it is they come in at a door as soon as they are back.

        A game from before dev133 may be loading the camp and does not say so. But of any game that has not come into the run
        before this one in time, nothing since is enough, although it has said that it loads a floor."""
        t = now()
        if not room.heard:
            return []  # (as of the last tick nobody is heard: that is this relay's line, and whoever asks is the first to get through)

        def alone(c: Client) -> float:
            """For how long nothing has come from them while others were heard. The rest of the time says nothing about them. But whoever was gone
            before it is not back for it: with two in a room it is enough that the other one's machine loads the camp."""
            return t - c.last_seen - sum(since - max(until, c.last_seen) for until, since in room.unheard if since > c.last_seen)

        return [c for c in room.players() if t - c.last_seen > RUN_TIMEOUT_S and alone(c) > PLAYER_QUIET_S + 1
                and (c.last_seen <= c.turned_away or c.says_loads and t >= c.loading_until)]

    def release_held_start(self, room: Room):
        """Start a held run once the simulation server is on the players' screen, or
        without it once it cannot be or SIM_WAIT_S has passed."""
        held = room.held_start
        if held is None:
            return
        fit = self.sim_fit(room, held["frm"])
        if fit == "wait" and now() < held["until"]:
            return
        room.held_start = None
        if not room.players():
            log.info("room %s: dropped a held run start, nobody is left to play it", room.code)
            self.push_lobby(room)
            return
        if any(c.came > held["came"] and not c.late_pending for c in room.clients.values()):
            # What the mods are on may still be on its way to them (knows_who_is_there), and in the camp they have
            # chosen nobody yet. The game that has asked for the run asks again until it is there.
            log.info("room %s: somebody has come while the run start was waiting, so it has to be asked for again", room.code)
            room.last_restart_nonce, room.last_restart_at = None, 0.0
            self.push_lobby(room)
            return
        if fit != "now":
            log.info("room %s: the simulation server did not get to the %s (at %s): "
                     "starting without it", room.code, held["frm"],
                     room.sim.at if room.sim is not None else "?")
        self.start_run(room, frm=held["frm"], sim_hosts=fit == "now")

    def start_run(self, room: Room, seed=None, frm=None, sim_hosts=True):
        """Send everyone a run_start: a new run, which begins at 1-1 or behind a shortcut. (Who
        comes into one that is under way does so at a door, see let_in.)

        It names the screen the players start it from (`frm`, see
        START_SCREENS); `sim_hosts` False has the room's simulation server sit it
        out, because it is not on that screen (sim_fit)."""
        # Everyone in the room joins the run EXCEPT late-joiners who haven't
        # readied yet — they keep waiting in the camp for a later run start — and those
        # whose game has gone quiet. A simulation server is not a participant either: it
        # runs the world and has no spelunker in it.
        quiet = self.gone_quiet(room)
        participants = [c for c in room.players() if not c.late_pending and c not in quiet]
        room.held_start = None
        if not participants:
            # Whoever asked has left while it waited for the simulation server. Nobody would be there to end this run (dev134).
            log.info("room %s: dropped a run start, nobody is there who would play it", room.code)
            room.last_restart_nonce, room.last_restart_at = None, 0.0
            self.push_lobby(room)
            return
        was_started = room.started
        room.started = True
        room.sim_finish_until = 0.0
        room.players_back_at = room.began_at = now()
        room.departed_inputs, room.stood_still = {}, set()
        room.back = None  # whatever run the server was on its way into, it is this one now
        room.run_left = []
        room.returns_left = SIM_RETURNS
        for c in participants:
            c.died = None
            c.left_run = False  # fresh run: everyone (incl. a readied late-joiner) is back in
            c.readied_after_leaving = False
        for c in room.players():
            if c.late_pending:
                c.left_run = True  # still choosing a character: out of this one, and may come in later
        for c in quiet:
            log.info("room %s: nothing from %s (slot %d) for %.0f s: the run begins without them",
                     room.code, c.name, c.slot, now() - c.last_seen)
            c.left_run, c.died = True, None
            c.ready = c.readied_after_leaving = False  # (their game says it again as soon as it is back: end_adventure)
        # sequence numbers start again with every run_start: old history would answer
        # a fill with another run's inputs
        for c in room.clients.values():
            c.inputs = {}
            c.last_input = None
            c.loading_from = (0, 0)
            c.loads_outside = c.says_loads and c.loading_since is not None  # (what they load now is no floor of this one)
            if not c.says_loads:
                c.loading_since = None  # (it may be done long ago. This game does not say that)
            c.ready_screen = c.told_floor = 0
            c.place, c.levels, c.lacks = (0, 0), {}, {}
            c.joining, c.join_tries, c.came_in = None, 0, (0, 0.0)
        room.order, room.run_parts = sorted(c.slot for c in participants), None
        room.run_people = {c.slot: c.client_id for c in participants}

        # The Spelunky adventure seed is a pair of ints (set_adventure_seed(first, second)).
        if not (isinstance(seed, list) and len(seed) == 2
                and all(isinstance(v, int) and 0 <= v < 2**32 for v in seed)):
            # 32 bits, matching the range validated on the line above. This read
            # getrandbits(31) for its whole life, so bit 31 of the FIRST value was
            # ALWAYS zero — and that first value is the run constant world
            # generation is derived from (see moPrngFloorBase in the shim). Half of
            # Spelunky 2's seed space, and every world only reachable from it, was
            # therefore unreachable online: across 317 recorded adventure seeds,
            # exactly 0 had bit 31 set where ~158 were expected. It showed up in
            # play as layouts that never appear — notably 1-4 lair bosses turning
            # up far less often than in 2.5 on its own.
            seed = [random.getrandbits(32), random.getrandbits(32)]
        room.seed = seed
        # The run host is the room's, or whoever has the lowest slot if that one does not take
        # part -- unless the room has a simulation server, which is the run host of every run.
        # The payload names it (`host`). One that stepped out of the last run (on_resign) is
        # back with this one, if it starts from the screen that game is on (sim_fit).
        sim = room.sim
        hosts = sim is not None and sim_hosts
        if hosts:
            if room.sim_in_run and not was_started:
                # still in the run that ended (an older server game, which never says
                # where it is): it leaves that one first, as it always did
                self.end_sim_run(room)
            sim.left_run = False
            if sim.at is not None:
                sim.at = "level"  # (from here on. The next run may be asked for before it has said so)
            room.run_host_slot = sim.slot
            room.sim_in_run = True
        else:
            if sim is not None:
                # It sits this run out, as one that stepped out does: the players play
                # it in plain lockstep and the next run is its next chance. Still
                # finishing the run that ended, it is told that is over first: these
                # are sequenced, so its game leaves that run before it sees this one.
                if room.sim_in_run and not was_started:
                    self.end_sim_run(room)
                sim.left_run = True
                room.sim_in_run = False
            first = room.first(participants)
            room.run_host_slot = first.slot if first is not None else 0
        # Screen numbers restart even on same-seed restarts.
        # Assign the run_start sequence AFTER any intervening run_over.
        room.input_epoch = room.event_seq + 1 if room.scoped_inputs() else None
        # What the server decides stays the same for the whole run, whoever hosts it: a run
        # that starts without it is ready for it to come back (dev125). Two games that
        # took up a decision on different frames would wait for each other at a door.
        members = room.in_run()
        able = hosts
        if not hosts and room.sim_id is not None and all(c.back_capable for c in members):
            able = sim is None or sim.back_capable
            members = members + ([sim] if sim is not None else [])
        able = able and room.input_epoch is not None
        members = members if able else room.in_run()
        self.start_referee(room, participants, members)
        # Somebody decides what no game can decide alone: the server's game, or this relay.
        settled = able or room.referee_level >= DECIDES
        room.server_floors = settled and all(c.floor_capable for c in members)
        room.server_gear = room.server_floors and all(c.gear_capable for c in members)
        room.server_supplies = settled and all(c.supply_capable for c in members)
        room.server_health = room.server_supplies and all(c.health_capable for c in members)
        # A count of everyone's gold.
        room.server_gold = settled and all(c.gold_capable for c in members)
        # Every game rolls each frame from the same numbers, or none does. It takes no
        # simulation server.
        room.shared_dice = room.input_epoch is not None and all(c.dice_capable for c in members)
        # What takes a game that has it right: the server's, or the player's whom the referee names.
        settled = able or room.referee_level >= REPAIRS
        # A game that is wrong takes the spelunkers of one that is right, on an exact frame.
        room.server_takes = settled and all(c.take_capable for c in members)
        # What differs in the rest of the world is put right as well.
        room.server_world = settled and all(c.world_capable for c in members)
        if room.referee is not None:
            room.referee.can_take = room.referee_level >= REPAIRS and room.server_takes
            room.referee.can_mend = room.referee_level >= REPAIRS and room.server_world
        room.last_floor_screen = 0
        delay, stable = self.input_budget(room)
        room.input_delay = delay
        # A late player's input may be decided here. It takes every game in the run, and the
        # server's, now or later: all of them have to know it for that player's input.
        room.covers = room.input_epoch is not None and all(c.cover_capable for c in members)
        # Somebody new, or back again, may come in at a door. The others play on meanwhile, so it
        # takes what a late player takes, and one who says to all of them which door it is.
        room.joins = room.covers and room.server_floors and all(c.join_capable or c.no_world for c in members)
        log.info("room %s starting, seed=%08x:%08x, players=%d, input delay=%d frames (worst player ping=%d ms, %s)%s",
                 room.code, seed[0], seed[1],
                 len(participants), delay, max((c.ping_ms for c in participants), default=0),
                 "stable" if stable else "standard",
                 "" if sim is None else (" -- the simulation server hosts" if hosts
                                         else " -- without the simulation server"))
        payload = {"seed": room.seed,
                   "slots": {str(c.slot): c.name for c in participants},
                   "chars": {str(c.slot): c.char for c in participants},
                   "delay": delay,
                   "host": room.run_host_slot}
        # Does what was said last for this run count? If somebody in it does not have it, nobody goes by it (src/saveShare.lua).
        payload["word"] = int(room.word is not None and all(c.came <= room.word for c in room.in_run()))
        room.word, room.word_comes = None, {}
        if room.input_epoch is not None:
            payload["epoch"] = room.input_epoch
        if room.server_floors:
            payload["floorv"] = 1
        if room.server_gear:
            payload["gearv"] = 1
        if room.server_supplies:
            payload["supplyv"] = 1
        if room.server_health:
            payload["healthv"] = 1
        if room.server_gold:
            payload["goldv"] = 1
        if room.shared_dice:
            payload["dicev"] = 1
        if room.server_takes:
            payload["takev"] = 1
        if room.server_world:
            payload["worldv"] = 1
        if room.covers:
            payload["coverv"] = 1
        if room.joins:
            payload["joinv"] = 1
        if room.referee_level:
            payload["refv"] = room.referee_level
        owner = self.whose_house(room)
        if owner is not None:
            payload["house"] = owner.house
        self.name_clock(room, payload, "a run begins")
        if room.start_dest is not None:
            # fresh run from a camp SHORTCUT door: everyone warps here, not 1-1
            payload["start"] = room.start_dest
        if frm is not None:
            # the players' screen: a simulation server told to host it checks it is
            # on the same one before it warps (see the client's onRunStart)
            payload["from"] = frm
        if sim is not None and not hosts:
            payload["simout"] = True  # the players say so, once
        if able and not hosts:
            payload["simback"] = True  # it will try to come in at a later floor
        room.run_payload = {k: v for k, v in payload.items() if k not in ("simout", "simback", "from", "clk")}
        self.sequence_event(room, origin_slot=0, kind="run_start", payload=payload)
        # The room as it is now. Who was left out hears that they are not ready any more, and says it again. And one from before the
        # start that is overtaken on the way is told by its number: a game that took it at its word was out of the run (dev133).
        self.push_lobby(room)

    # ------------------------------------------------------------------ the mods' count of frames

    @staticmethod
    def furthest_clock(clients) -> int | None:
        """How far that count may be by now on any of these games. It is said twice a second, and goes on by 60 in one."""
        t = now()
        return max((c.clock[0] + int((t - c.clock[1]) * 60) for c in clients if c.clock is not None), default=None)

    def name_clock(self, room: Room, payload: dict, why: str):
        """`get_frame()` of the hosted mods has to be the same number on every game of a run, or what a mod does at every so-and-so-many frames comes at another moment on each. It must
        not go back either: what a mod waits for would be minutes away. So as they all load a floor at the same time, all of them go to one number that is further than that of any
        game in the room, and than the one that was named before (not all of them may have said yet that they are there). A pack before dev139 says nothing of it, nor does a game
        without a hosted mod. If nobody does, nor do we."""
        most = self.furthest_clock(room.clients.values())
        payload.pop("clk", None)  # (nobody else's word)
        if most is None:
            return
        payload["clk"] = room.clock = min(max(most, room.clock) + CLOCK_AHEAD, CLOCK_MOST)
        log.info("room %s: the mods' count of frames goes to %d on every game, %s. The furthest was at %d", room.code, room.clock, why, most)

    # ------------------------------------------------------------------ the referee

    def start_referee(self, room: Room, participants, members):
        """A run begins: somebody new to compare its games, where every one of them can say what
        that takes. How much of it counts is what all of them go along with (`refv`)."""
        self.end_referee(room)
        room.floor_from = room.warped_to = 0
        room.referee_level = min([REFEREE_MODES[self.referee_mode],
                                  *(c.referee_level for c in members if not c.no_world)])
        slots = [c.slot for c in participants if not c.no_world]
        if room.input_epoch is None or not slots:
            room.referee_level = 0
        elif room.referee_level:
            room.referee, room.referee_faults = referees.Referee(slots, min(slots)), 0

    @staticmethod
    def whose_game(room: Room) -> int | None:
        """The slot whose game the referee goes by where nothing else tells two of them apart."""
        first = room.first([c for c in room.in_run() if not c.sim and not c.no_world])
        return first.slot if first is not None else None

    def close_room(self, room: Room):
        self.end_referee(room)
        self.rooms.pop(room.code, None)

    def end_referee(self, room: Room):
        """The run is over, one way or another: what the referee saw of it goes into the log."""
        if room.referee is not None:
            self.ask_referee(room, "end")
            room.referee = None

    def ask_referee(self, room: Room, what: str, *args):
        """The referee's part in something that came. Whatever goes wrong in there is its own
        trouble, and the run goes on: another one takes its place, who starts with who is in the
        run now, who of them has just come in, what their games can do, and nothing else. After
        REFEREES_PER_RUN of them it is off for the rest of it."""
        judge = room.referee
        if judge is None:
            return None
        judge.judging, judge.absent = self.relay_judges(room), self.absent(room)
        judge.coming = {c.slot for c in room.players() if c.joining is not None}
        judge.rules.host = self.whose_game(room) or judge.rules.host
        try:
            answer = getattr(judge, what)(*args)
            lines = judge.take_lines()
        except Exception:
            room.referee_faults += 1
            slots = [c.slot for c in room.in_run() if not c.sim and not c.no_world]
            more = bool(slots) and room.referee_faults < REFEREES_PER_RUN
            log.exception("room %s: the referee failed at %r and %s", room.code, what,
                          "another one takes its place" if more else "is off for this run")
            room.referee = referees.Referee(slots, min(slots)) if more else None
            if more:
                room.referee.can_take, room.referee.can_mend = judge.can_take, judge.can_mend
                for slot in [n for n in slots if judge.is_new(n, judge.rules.screen)]:
                    room.referee.join(slot, judge.new[slot])
            return None
        for line in lines:
            log.info("room %s referee: %s", room.code, line)
        return answer

    @staticmethod
    def relay_judges(room: Room) -> bool:
        """Do the games go by the referee? Not where the simulation server's game is the run's
        world host: then by that one. The games tell it by the same (module.judgeSlot)."""
        return room.referee_level >= DECIDES and 0 < room.run_host_slot <= MAX_PLAYERS_PER_ROOM

    def absent(self, room: Room) -> set[int]:
        """The players for whom nobody should wait now: nothing comes from them, or their game is still
        catching up. One that is only a little late all the time is not one of them."""
        t, out = now(), set()
        for c in room.players():
            late = c.levels.get(c.place[0])
            if late is not None and late.open and (t - c.input_at >= LATE_S
                                                   or self.frames_behind(room, c, late) > LATE_REPEAT):
                out.add(c.slot)
        return out

    def give_orders(self, room: Room, orders):
        """What the referee has for the games: (slot, message) each. Said once: whoever does not get
        it is off at the next check, too."""
        for slot, d in orders or ():
            if d["k"] == "gold" and not room.server_gold or d["k"] == "sup" and not room.server_supplies:
                continue
            if d["k"] == "sup" and not room.server_health:
                d = dict(d, p={i: v[:2] for i, v in d["p"].items()})
            other = self.player_in_run(room, slot)
            if other is not None:
                self.send(other.push_addr, {"t": "world", "slot": 0, "epoch": room.input_epoch, "d": d})

    @staticmethod
    def player_in_run(room: Room, slot) -> "Client | None":
        return next((c for c in room.in_run() if c.slot == slot and not c.sim), None)

    def between_players(self, room: Room, client: Client, d: dict):
        """A player's game puts another's right, or asks it for what that takes. It goes to that one
        alone, and only where it follows from what the referee said (Referee.between)."""
        if client not in room.in_run() or not self.valid_between(d):
            return
        if d["k"] == "out":
            self.ask_referee(room, "out", client.slot, d["s"], d["f"])
            return
        packet = {"t": "world", "slot": client.slot, "epoch": room.input_epoch, "d": d}
        other = self.player_in_run(room, d["to"])
        if other is not None and self.ask_referee(room, "between", client.slot, d):
            self.send(other.push_addr, packet)
        elif d["k"] == "want":
            # It stands still until it hears something: said for the one it asked.
            packet.update(slot=d["to"], d={"k": "have", "s": d["s"], "n": d["n"], "to": client.slot, "gone": 1,
                                           "r": d.get("r")})
            self.send(client.push_addr, packet)

    def try_door(self, room: Room):
        """Everybody in the run is done with a transition, and no simulation server's game is
        there to say where it leads: this relay does. They wait for it (module.judgeSlot), so
        it answers whatever becomes of the referee: with `skip` they leave as they are."""
        players = [c for c in room.in_run() if not c.sim]
        if not (room.started and room.server_floors and self.relay_judges(room) and players):
            return
        s = players[0].ready_screen
        if s <= room.last_floor_screen or any(c.ready_screen != s for c in players):
            return
        if len(players) == 1 and players[0].told_floor != s:
            return  # alone they go where their own game says, unless they saw somebody in the camp
        room.last_floor_screen = s
        plan = self.ask_referee(room, "decide", s) or {"skip": 1}
        if "skip" not in plan and self.waiting(room):
            self.let_in(room, s)
        owner = self.whose_house(room)
        if owner is not None:
            plan = dict(plan, house=owner.house)
        log.info("room %s floor_go epoch=%d screen=%d destination=%s-%s theme=%s kit=%d gear=%d, decided here",
                 room.code, room.input_epoch, s, *(plan.get(k, "?") for k in ("w", "l", "t")),
                 len(plan.get("kit", {})), len(plan.get("gear", {})))
        self.sequence_event(room, origin_slot=0, kind="floor_go",
                            payload={"e": room.input_epoch, "s": s, **plan})

    # A floor is built from more than the seed: from the pet in the player's options, and with
    # some mods from how far their save has got. So everybody in a run builds from one player's,
    # and src/house.lua has the client's half of it. Each game says its own when it is ready,
    # when it starts a run and at every door (`house`). Whoever decides the door says which count
    # from there on: this relay, or the simulation server's game, which hears the right one's alone.
    # Who comes into the run gets them with the run, as they are on the world host's game.

    @staticmethod
    def read_house(v) -> list[int] | None:
        """A player's pet style, shortcuts and characters. -1: their game could not read it."""
        ok = isinstance(v, list) and len(v) == 3 and all(type(n) is int and -1 <= n <= limit
                                                         for n, limit in zip(v, (255, 255, 0xffffffff)))
        return v if ok else None

    @staticmethod
    def whose_house(room: Room) -> Client | None:
        return room.first([c for c in room.in_run() if not c.sim and c.house is not None])

    def takes_over(self, room: Room):
        """The simulation server's game was this run's world host and is gone. What it had not
        put right yet is the referee's from here on, if the room goes by that one."""
        if self.relay_judges(room):
            self.ask_referee(room, "newest_floor")
            self.floor_again(room)

    def floor_again(self, room: Room):
        """A floor came out differently: the player whose floor the room goes by is asked to take
        everybody to it once more (`resync_req`), and does so with a floor_warp. If it did so for
        somebody who has just come in, only they are out again."""
        for slot in room.referee.take_out() if room.referee is not None else ():
            client = self.player_in_run(room, slot)
            if client is not None:
                self.turn_away(room, client, "their floor came out differently")
        order = room.referee.take_reload() if room.referee is not None else None
        if order is not None and self.relay_judges(room):
            slot, (w, l, t) = order
            room.floor_from = slot
            self.sequence_event(room, origin_slot=0, kind="resync_req",
                                payload={"regen": 1, "w": w, "l": l, "t": t, "by": slot})

    @staticmethod
    def newer_warp(room: Room, client: Client, p) -> bool:
        """Everybody is sent to a floor again. Not to one they are on their way to already: whoever
        was asked for it may send it when somebody else has, and a number belongs to one floor."""
        q = p.get("q") if isinstance(p, dict) else None
        if type(q) is not int or q <= room.warped_to:
            log.info("room %s: slot %d sends everybody to a floor again, and they are on the way there "
                     "already: not passed on", room.code, client.slot)
            return False
        room.warped_to = q
        return True

    @staticmethod
    def read_view(p):
        """A player's own view of the next floor (`v` in its tready), by the rules a decision
        has to keep: a referees.View, or None."""
        o = p.get("o") if isinstance(p, dict) else None
        origin = tuple(o) if (isinstance(o, list) and len(o) == 3
                              and all(type(v) is int and 0 <= v <= 255 for v in o)) else None
        if isinstance(p, dict) and "n" in p:  # it leaves for that screen, which is no level
            ok = not p.keys() - {"n", "o"} and type(p["n"]) is int and 0 <= p["n"] <= 255
            return referees.View((p["n"],), origin, None, {}, {}) if ok else None
        if not (isinstance(p, dict) and not p.keys() - {"w", "l", "t", "a", "b", "tt", "kit", "gear", "o"}
                and ModdedOnlineServer.valid_target(p) and ModdedOnlineServer.valid_kits(p)):
            return None
        gear = p.get("gear", {})
        if not isinstance(gear, dict) or gear.keys() - p.get("kit", {}).keys() or not all(
                ModdedOnlineServer.valid_gear(v) for v in gear.values()):
            return None
        return referees.View((p["w"], p["l"], p["t"]), origin, (p["a"], p["b"]),
                             {int(i): tuple(v) for i, v in p.get("kit", {}).items()},
                             {int(i): tuple(v) for i, v in gear.items()}, p.get("tt"))

    def negotiate_input_delay(self, room: Room) -> int:
        return self.input_budget(room)[0]

    @staticmethod
    def input_budget(room: Room) -> tuple[int, bool]:
        """Size the buffer once, for the players who actually send inputs.
        The observer can lag behind and fetch history. A waiting player sends
        nothing until a new run_start includes them. Neither delays the party.
        """
        players = [c for c in room.players() if not c.late_pending]
        if len(players) < 2:
            return MIN_INPUT_DELAY, False
        cutoff = now() - PING_FRESH_S
        stable = room.scoped_inputs()
        peaks = []
        for c in players:
            recent = [ms for _, when, ms in c.ping_samples if when >= cutoff]
            if (len(recent) < PING_WINDOW or max(recent) - min(recent) > FRAME_MS
                    or recent[-1] != c.ping_ms):
                stable = False
                break
            peaks.append(max(recent))
        # Cover the slowest sender -> relay -> receiver path. On a stable
        # connection use the high end of both ranges before trimming headroom.
        pings = sorted(peaks if stable else [c.ping_ms for c in players], reverse=True)
        frames = math.ceil((pings[0] + pings[1]) / (2 * FRAME_MS))
        if stable:
            return min(MAX_INPUT_DELAY, max(STABLE_MIN_DELAY, frames + STABLE_MARGIN)), True
        return min(MAX_INPUT_DELAY, max(MIN_INPUT_DELAY, frames + INPUT_DELAY_MARGIN)), False

    def room_ping_score(self, room: Room) -> tuple:
        """Matchmaking rank for a candidate room — LOWER IS BETTER.

        "Overall ping" for a lockstep party is NOT the average: the whole run
        moves at the speed of its worst links, and negotiate_input_delay above
        sizes the party's shared input-delay budget from exactly the TWO highest
        pings. So rank by that same quantity, then by the single worst ping, then
        by the mean, then by room code so the choice is deterministic (and
        testable). Ranking by the average would pick (250,10,10) — a great mean
        but a terrible run — over (95,95,95); ranking by the single worst ping
        would pick (90,90) over (100,10), which negotiates a WORSE delay.

        A ping of 0 means "not reported yet" (Client.ping_ms starts at 0 and a
        client's first heartbeat carries its pre-connection value), so those
        members are skipped and a room with no reports at all scores
        UNKNOWN_PING_MS. Tolerates a missing/None ping without raising.
        """
        pings = sorted((c.ping_ms for c in room.clients.values() if (c.ping_ms or 0) > 0),
                       reverse=True)
        if not pings:
            pings = [UNKNOWN_PING_MS]
        top_two = pings[0] + (pings[1] if len(pings) > 1 else 0)
        return (top_two, pings[0], sum(pings) / len(pings), room.code)

    def matchmake_candidates(self, mod_name: str, mod_version: str, started: bool, cid: str = "") -> list:
        """Every public room with a free slot and the SAME mod list (identical
        scripts => identical deterministic world), in whichever run state the
        caller asked for. Includes rooms opened by an official host, so
        matchmakers fill hosted public games too. The place of a player whose game
        crashed is not free while they may still come back to it (PLACE_KEPT_S), and a room
        where nobody is heard is most likely empty (EVERYBODY_SILENT_S). Neither goes for the
        player who asks (`cid`): that place is theirs, and so was that room."""
        return [room for room in self.rooms.values()
                if (room.public and room.started == started
                    and (room.heard or cid in room.clients or not room.players())
                    and room.mod_name == mod_name and room.mod_version == mod_version
                    and len(({c.client_id for c in room.players()} | room.kept_places().keys()) - {cid})
                    < MAX_PLAYERS_PER_ROOM)]

    def push_lobby(self, room: Room):
        """Something about the room has changed. Plain datagrams: each says which one it is (`n`),
        a heartbeat says which its game has seen last, and whoever missed one gets it again
        (on_ping)."""
        room.lobby_n += 1
        people = {c.came for c in room.clients.values()}
        if people != room.people:
            room.people, room.people_n = people, room.lobby_n
        self.broadcast(room, self.lobby(room))

    def lobby(self, room: Room) -> dict:
        sim = room.sim
        return {
            "t": "lobby", "room": room.code, "n": room.lobby_n,
            # players only: every client reads this list as "who has to be ready"
            # and "whose name is first is the host"
            "players": [c.to_lobby_entry() for c in sorted(room.players(), key=lambda c: c.nth)],
            "started": room.started,
            "awaits": room.awaits_host(),
            # who waits in the camp and comes into the run at its next door. None: nobody can
            "joins": [c.slot for c in self.waiting(room)] if room.started and room.joins else None,
            "public": room.public,
            # the room's simulation server, if it has one
            "sim": {"slot": sim.slot, "name": sim.name, "n": sim.came} if sim is not None else None,
            # a run start is waiting for it to get to the players' screen (begin_run)
            "hold": room.held_start is not None,
        }

    # ---------------------------------------------------------------- in-run

    def on_state(self, msg, addr):
        """Unreliable player state: {"t":"state","room":..,"cid":..,"d":<opaque>}
        Relayed immediately to everyone else, stamped with the sender's slot."""
        room, client = self.find_client(msg, addr)
        if client is None or not self.passes_on(client, msg):
            return
        d = msg.get("d")
        # remember the latest lockstep input tail (seq/base/list) so a departure
        # can be resolved deterministically for the remaining players
        if isinstance(d, dict) and "i" in d:
            if (not room.started or client.sim or client.left_run or client.late_pending
                    or d.get("epoch") != room.input_epoch):
                return
            place = d.pop("l", None)
            d = self.keep_inputs(client, d)
            if d is None:
                return
            # UDP can reverse two resends. A player_left must carry the
            # furthest frame we ever relayed, even after that reversal.
            last = client.last_input
            if last is None or (d["s"], d["f"] + len(d["i"])) > (last["s"], last["f"] + len(last["i"])):
                client.last_input = d
            # simulating again, so whatever it was loading is done: give up the
            # grace immediately rather than letting it run its full length. But not
            # for what it had sent just before and what comes only now
            client.heard_since = True
            if (d["s"], d["f"] + len(d["i"])) > (client.loading_from[0], client.loading_from[1] + LOADING_OVERTAKEN):
                client.loading_until, client.loading_from = 0.0, (0, 0)
                client.loads_outside = client.loads_camp = False
                if client.loading_since is not None:
                    client.longest_load = max(client.longest_load or 0.0, now() - client.loading_since)
                    client.loading_since = None
            if room.referee is not None:
                self.give_orders(room, self.ask_referee(room, "place", client.slot, d["s"],
                                                        max(0, d["f"] + len(d["i"]) - 1 - room.input_delay)))
            self.broadcast(room, {"t": "state", "slot": client.slot, "d": d},
                           exclude_id=client.client_id)
            if room.covers:
                self.hear_input(room, client, d, place)
            return
        self.broadcast(room, {"t": "state", "slot": client.slot, "d": d},
                       exclude_id=client.client_id)

    # ------------------------------------------------------------- a late player
    #
    # Every packet of input says in `l` where its game is: [number of the packet, the frame
    # it is on, up to where it knows its own input, 1 if it plays only those frames, the
    # shortest and the longest round trip of the last second in ms, the slot it waits for or
    # 0]. Only on a level, and only from a game that can catch up. Without it nothing is
    # decided for that player there. Each is answered with `own`:
    #   s, p   the screen, and the packet answered
    #   n      their input is settled up to here
    #   d      the last frame of it decided here (-1: none), and with f and i what is settled
    #          from the frame after the last one they know, where some of it was decided
    #   u      1 while more may be decided at any time
    #   w      the frame that is needed about now, for a game that is behind to know which
    #          frame the player's buttons will still be in time for. Not to one that does not
    #          catch up: its player would go on playing what they see that much too late. The
    #          others wait for it instead, once, until it is with them again
    #   a      the frame the others are on about now
    #   ok     it is in step again: it may go back to playing ahead of the answers
    #   go     its connection is too slow for this run's delay: it should not

    def hear_input(self, room: Room, client: Client, d: dict, place):
        """A player's input has come and is kept: note where they are, decide what they
        need of others who are late, and answer."""
        t = now()
        paused = t - client.input_at >= LATE_S
        passed = 0.0 if paused else min(t - client.input_at, 0.05)
        if paused:
            client.input_since = t
        client.input_at = t
        seq, end = d["s"], d["f"] + len(d["i"]) - 1
        if not (isinstance(place, list) and len(place) == 7 and all(type(v) is int for v in place)
                and place[1] <= end + intake.FRAMES_AHEAD):  # (a game sends what it has in pieces, so past it is well possible)
            place = None
        late = client.levels.get(seq)
        if place is not None and late is None and seq >= client.place[0]:
            before = client.levels.get(max(client.levels, default=None))
            late = client.levels[seq] = Late(room.input_delay, t + LATE_SHAKES_OF_S if before and before.shaky else 0.0)
            for old in [s for s in client.levels if s < seq - 1]:
                del client.levels[old]
        client.place = max(client.place, (seq, end - room.input_delay if place is None else place[1]))
        if client.joining is not None and seq >= client.joining["s"]:
            log.info("room %s: slot %d is there after %.1f s", room.code, client.slot, t - client.joining["since"])
            client.joining, client.came_in = None, (client.joining["s"], t)
        if late is not None:
            kept = client.inputs[seq]
            while late.upto + 1 in kept:
                late.upto += 1
            if end > late.decided:
                late.real = max(late.real, end)
            if place is not None and place[0] > late.num:
                # What passed since their last packet, less the frames played in it. (Not by the packets
                # alone: a game that holds a frame goes on sending. Until dev135 whoever waited for a
                # frame here and a frame there was not heard, and everybody played 48 to 53 a second.)
                waited = passed - max(0, place[1] - late.at) * FRAME_MS / 1000
                self.note_place(room, client, late, place, t, paused)
                if place[6] and waited > 0:
                    other = next((c for c in room.players() if c.slot == place[6]), None)
                    if other is not None and seq in other.levels:
                        theirs = other.levels[seq]
                        theirs.waits.append((t, waited))
                        second = theirs.waited.get(int(t), {})
                        theirs.note(theirs.waited, t, {**second, client.slot: second.get(client.slot, 0.0) + waited})
        if seq == client.place[0]:
            # One who is late themselves waits for the others, but for those who are off that
            # screen: they will not say any more about it (dev129).
            behind = late is not None and late.open
            for other in room.players():
                if (other is not client and not other.left_run and not other.late_pending
                        and (not behind or other.place[0] > seq)):
                    self.decide_input(room, other, client, seq, t)
        if place is not None and late is not None and seq == client.place[0]:
            self.tell_own(room, client, late, seq, t)

    def note_place(self, room: Room, client: Client, late: Late, place, t: float, paused: bool):
        """What a player's newest packet says about their game."""
        late.num, late.at, late.known, careful, late.low, late.high = place[:6]
        if late.high > late.longest.get(int(t), -1):
            late.note(late.longest, t, late.high)
        late.careful = careful == 1
        if late.careful:
            if not late.open:
                late.open, late.since, late.count = True, t, 0
        elif late.open and late.known >= late.decided:
            late.open = late.stuck = late.shaky = False
            if late.count:
                log.info("room %s: slot %d is in step again after %.1f s: %d frames were decided for them",
                         room.code, client.slot, t - late.since, late.count)
        behind = self.frames_behind(room, client, late)
        # A game that plays only what is confirmed is behind by the length of its line, and never gets nearer. That is
        # as good as with them. (Until dev135 everybody waited 0.2 seconds for it, every four seconds, for good.)
        near = behind <= max(room.input_delay, self.frames_of(late.high / 2))
        if paused or late.best is None or late.best - behind > max(5, late.best / 4) or near:
            late.best, late.best_at = behind, t
            if near and not late.shaky:
                late.stuck = False
        elif t - late.best_at > LATE_STUCK_S and late.open and not late.stuck:
            late.stuck = late.slow = True
            log.info("room %s: slot %d is %d frames behind and not catching up: the others wait for them",
                     room.code, client.slot, behind)

    def in_step(self, room: Room, client: Client, seq: int):
        """The other players on that level whose input is not being decided."""
        t = now()
        return [c for c in room.players()
                if c is not client and not c.left_run and not c.late_pending and c.place[0] == seq
                and t - c.input_at < LATE_S and not (seq in c.levels and c.levels[seq].open)]

    @staticmethod
    def frames_of(ms: float) -> int:
        return min(MAX_INPUT_DELAY, math.ceil((ms or 0) / FRAME_MS))

    @staticmethod
    def front(room: Room, client: Client, seq: int) -> int | None:
        """The frame the furthest of the others on that level is on by now, late or not."""
        return max((round(c.place[1] + (c.ping_ms or 0) / 2 / FRAME_MS) for c in room.players()
                    if c is not client and not c.left_run and not c.late_pending and c.place[0] == seq),
                   default=None)

    def frames_behind(self, room: Room, client: Client, late: Late) -> int:
        """How far a player's game is behind the others'."""
        front = self.front(room, client, client.place[0])
        return 0 if front is None else max(0, front - late.at - round(late.low / 2 / FRAME_MS))

    def needed_by(self, client: Client) -> int:
        """The last frame a player needs to have before anything sent later reaches them."""
        return client.place[1] + self.frames_of(client.ping_ms) + 2

    def decide_input(self, room: Room, client: Client, needs: Client, seq: int, t: float):
        """`needs`, whose packet just came, plays on that level. If `client` is late there,
        settle their input as far as it is needed."""
        late = client.levels.get(seq)
        if late is None or client.place[0] < seq:
            return
        upto = self.needed_by(needs)
        if client.place[0] == seq:
            # not over the last thing they said, nor while they load
            silent = (t - max(client.input_at, needs.input_since) >= LATE_S
                      and (client.heard_since or t >= client.loading_until))
            if not silent and (late.stuck or not late.open):
                return
            if silent and late.stuck:
                late.stuck, late.best = False, None  # another pause, not a slow machine
            upto = min(upto, late.at + late.most)
        # else they have played it to its end: what is missing was lost and never comes
        kept = client.inputs.get(seq)
        if kept is None:
            return
        first = late.upto + 1
        if upto >= first:
            if not late.open:
                late.count = 0
            last = kept.get(late.real, 0)
            for f in range(first, upto + 1):
                if f not in kept:
                    kept[f] = last if f - late.real <= LATE_REPEAT else 0
                    late.decided = f
                    late.count += 1
            late.upto = upto
            while late.upto + 1 in kept:
                late.upto += 1
            late.decided_at = t
            if room.referee is not None and client.place[0] == seq and late.decided >= first:
                self.ask_referee(room, "dropout", client.slot, seq, first, late.decided, not late.open)
            if client.place[0] == seq and not late.open:
                late.open, late.since = True, t
                log.info("room %s: slot %d is late at %d:%d, the others play on", room.code,
                         client.slot, seq, first)
        elif late.decided < 0:
            return
        base = max(0, late.upto - LATE_TAIL + 1)
        d = {"s": seq, "f": base, "i": [kept.get(f, 0) for f in range(base, late.upto + 1)],
             "epoch": room.input_epoch, "by": 1}
        packet = {"t": "state", "slot": client.slot, "d": d}
        if upto < first:
            self.send(needs.push_addr, packet)  # again, should they have missed it
            return
        last = client.last_input
        if last is None or (seq, late.upto + 1) > (last["s"], last["f"] + len(last["i"])):
            client.last_input = d
        self.broadcast(room, packet, exclude_id=client.client_id)
        if client.place[0] == seq and t - client.input_at >= LATE_S and t - late.told_at >= LATE_TELL_S:
            self.tell_own(room, client, late, seq, t)

    def tell_own(self, room: Room, client: Client, late: Late, seq: int, t: float):
        """Tell a player's game what their input is, as every other game has it."""
        late.told_at = t
        others = self.in_step(room, client, seq)
        reply = {"t": "own", "epoch": room.input_epoch, "s": seq, "p": late.num, "n": late.upto,
                 "d": late.decided, "u": 1 if late.open else 0}
        front = self.front(room, client, seq)
        if front is not None:
            reply["a"] = front
        if others and not late.stuck:
            reply["w"] = max(self.needed_by(c) for c in others)
        if late.decided > late.known:
            kept = client.inputs[seq]
            base = late.known + 1
            upto = min(late.upto, base + FILL_MAX_FRAMES - 1)
            reply["f"], reply["i"] = base, [kept.get(f, 0) for f in range(base, upto + 1)]
        ping = max((c.ping_ms or 0 for c in others), default=0)
        budget = room.input_delay * FRAME_MS
        if late.open:
            near = 2 if t - late.since < LATE_STUCK_S else room.input_delay
            alone = any(c.place[0] > seq for c in room.players()  # the others have left this level
                        if c is not client and not c.left_run and not c.late_pending)
            # One whose line shakes goes back after some seconds without that. Or as soon as they are with the others again, if
            # their machine does not keep up: then the others wait for them whatever they do, and evenly is better than all at once.
            in_vain = late.shaky and late.stuck
            longest = late.trip(t) if late.shaky else late.high
            if (late.careful and (in_vain or late.decided_at is None or t - late.decided_at >= LATE_CALM_S)
                    and not alone and self.frames_behind(room, client, late) <= near
                    and (in_vain or not others or (longest + ping) / 2 <= budget)):
                reply["ok"] = 1
        else:
            late.waits = [w for w in late.waits if t - w[0] <= LATE_WINDOW_S]
            # Whoever has the slow line waits for the others as well: what they send comes late to them. So it is for
            # the one with the longest way of all. Until dev135 it could be the other one, for good.
            if (others and (late.low + ping) / 2 > budget
                    and sum(w[1] for w in late.waits) > LATE_WAITED_S
                    and self.is_worst(client, others, seq, lambda line: line.low)):
                reply["go"] = 1
            # A line that shakes has a short way as well, and may be shorter than the others'. So it is for the one that shakes the most.
            elif (others and not late.slow and (late.shaky or t < late.shook or late.shakes(t)) and (late.trip(t) + ping) / 2 > budget
                    and self.is_worst(client, others, seq, lambda line: line.high - line.low)):
                reply["go"], late.shaky = 1, True
        self.send(client.push_addr, reply)

    @staticmethod
    def is_worst(client: Client, others: list, seq: int, by) -> bool:
        """Is nobody else's line on that level worse than theirs?"""
        lines = {c.slot: by(c.levels[seq]) if seq in c.levels else 0 for c in [client, *others]}
        return max(lines, key=lambda slot: (lines[slot], slot)) == client.slot

    @staticmethod
    def keep_inputs(client: Client, d: dict):
        """Live packets, departure tails and repairs all use the first accepted value."""
        seq, base, frames = d.get("s"), d.get("f"), d.get("i")
        if (type(seq) is not int or seq < 0 or type(base) is not int or base < 0
                or not isinstance(frames, list) or not frames
                or any(type(v) is not int for v in frames)):
            return None
        kept = client.inputs.get(seq)
        if kept is None and len(client.inputs) >= INPUT_HISTORY_SEQS and seq < min(client.inputs):
            return None  # stale packet for an already expired screen
        known = 0 if kept is None else len(kept)
        new = base + len(frames) - known
        if new > 0 and (base > known + intake.FRAMES_AHEAD or not client.new_frames.take(new, now())):
            return None  # so many frames nobody has played
        if kept is None:
            kept = client.inputs[seq] = intake.Frames()
            if len(client.inputs) > INPUT_HISTORY_SEQS:
                del client.inputs[min(client.inputs)]
        return dict(d, i=kept.keep(base, frames))

    def on_fill(self, msg, addr):
        """A player or simulation server stalled on a missing input:
        {"t":"fill","slot":2,"s":5,"f":3710}. Answer with that slot's frames from
        there on, as relayed, as far as they run without a gap (FILL_MAX_FRAMES at
        most): {"t":"fill","slot":2,"s":5,"f":3710,"i":[...]}. Nothing to send, no
        answer -- it asks again while it stays stalled."""
        room, client = self.find_client(msg, addr)
        if client is None or msg.get("epoch") != room.input_epoch:
            return
        try:
            slot, seq, base = int(msg["slot"]), int(msg["s"]), int(msg["f"])
        except (KeyError, TypeError, ValueError):
            return
        source = next((c for c in room.clients.values() if c.slot == slot), None)
        kept = source.inputs.get(seq) if source is not None else None
        if not kept or base not in kept:
            # a player who has left the room: the server may still be simulating
            # frames they played before they went
            kept = room.departed_inputs.get(slot, {}).get(seq)
        if not kept or base not in kept:
            kept = self.stands_still(room, client, slot, seq, base)
        if not kept or base not in kept:
            self.never_comes(room, client, source, seq, base)
            return
        client.lacks.pop(slot, None)
        frames = []
        f = base
        while f in kept and len(frames) < FILL_MAX_FRAMES:
            frames.append(kept[f])
            f += 1
        reply = {"t": "fill", "slot": slot, "s": seq, "f": base, "i": frames}
        if room.input_epoch is not None:
            reply["epoch"] = room.input_epoch
        self.send(client.push_addr, reply)

    def stands_still(self, room: Room, asks: Client, slot: int, seq: int, base: int):
        """Somebody is out of the run, and what they pressed from this frame on was never said, although we had heard of a later one:
        their game had left that floor alone, or it was lost. It never comes, and whoever played on there stood for good (dev133). They
        stand still in it, on every game. (As long as they are in the run, decide_input and the referee see to it.)"""
        if any(c.slot == slot for c in room.in_run()):
            return None
        inputs = next((c.inputs for c in room.players() if c.slot == slot and c.inputs), room.departed_inputs.get(slot))
        if not inputs or seq <= max(inputs) - INPUT_HISTORY_SEQS:
            return None  # (it may only be forgotten here, and some of the games have it)
        known = len(inputs.get(seq, ()))
        end = base + FILL_MAX_FRAMES if seq < max(inputs) else min(base + FILL_MAX_FRAMES, known)
        if base >= end or base > known + room.input_delay or not asks.still_frames.take(end - base, now()):
            return None
        if (slot, seq) not in room.stood_still:
            room.stood_still.add((slot, seq))
            log.info("room %s: slot %d is out of the run, and what they pressed from %d:%d on never came: they stand still there",
                     room.code, slot, seq, base)
        kept = inputs.setdefault(seq, intake.Frames())
        for f in range(base, end):
            kept.setdefault(f, 0)
        return kept

    def never_comes(self, room: Room, sim: Client, source: Client | None, seq: int, base: int):
        """A simulation server's game lacks a frame that this relay never had. If its player is past
        that frame it was lost, and that game would stand there for good and still be the world host:
        it steps out of the run, and comes back at a later door (SIM_LACKS_S)."""
        if not room.sim_in_run or sim is not room.sim or sim.left_run or source is None or source.left_run:
            return
        if self.position(room, source) <= (seq, base):
            sim.lacks.pop(source.slot, None)
            return
        known = sim.lacks.get(source.slot)
        if known is None or known[0] != (seq, base):
            sim.lacks[source.slot] = (seq, base), now()
        elif now() - known[1] > SIM_LACKS_S:
            sim.lacks.clear()
            self.sim_leaves_run(room, sim, f"what slot {source.slot} pressed at {seq}:{base} was lost on the way here")

    def on_resign(self, msg, addr):
        """The simulation server steps out of the run in progress: {"t":"resign",
        "why":...}. Its world fell out of step with the players' (theirs all agree and
        its own does not), its own party died alone, or it is stuck. It keeps its room;
        the run's world host passes to a player, everyone is told (sim_out), and the
        next fresh run brings the server back. Resent by the game until sim_out comes
        back: answered once."""
        room, client = self.find_client(msg, addr)
        if client is None or not client.sim or not room.started or client.left_run:
            return
        self.sim_leaves_run(room, client, intake.shown(msg.get("why") or "", 160))

    def sim_leaves_run(self, room: Room, client: Client, why: str):
        """The simulation server is out of the run in progress, and a player is its
        world host from here. The server is told as well."""
        client.left_run = True
        room.sim_in_run = False
        promoted = room.promote_run_host()
        if room.returned_at is not None and now() - room.returned_at < SIM_RETURN_HOLDS_S:
            room.returns_left -= 1  # coming back did not hold
        room.returned_at = None
        log.info("room %s: the simulation server stepped out of the run (%s) -> run host slot %d",
                 room.code, why or "no reason given", promoted)
        self.sequence_event(room, origin_slot=0, kind="sim_out",
                            payload={"slot": client.slot, "name": client.name, "why": why,
                                     "host": promoted})
        self.takes_over(room)
        self.try_door(room)
        self.push_lobby(room)

    def sim_may_return(self, room: Room) -> bool:
        """Is the room's simulation server out of the run in progress, in the camp, and as
        able as the run was started for?"""
        sim = room.sim
        playing = [c for c in room.in_run() if not c.sim]
        return (sim is not None and room.started and not room.sim_in_run and sim.left_run
                and sim.at == "camp" and room.held_start is None and room.returns_left > 0
                and room.input_epoch is not None and room.run_payload is not None and bool(playing)
                and all(c.back_capable for c in [sim, *playing]) and self.able(room, sim))

    @staticmethod
    def able(room: Room, c: Client) -> bool:
        """Can this game do all that the run in progress was started with?"""
        return all(can or not need for need, can in (
            (room.input_epoch, c.input_epochs), (room.server_floors, c.floor_capable), (room.server_gear, c.gear_capable),
            (room.server_supplies, c.supply_capable), (room.server_health, c.health_capable),
            (room.server_gold, c.gold_capable), (room.shared_dice, c.dice_capable), (room.server_takes, c.take_capable),
            (room.server_world, c.world_capable), (room.covers, c.cover_capable),
            (room.referee_level, c.referee_level >= room.referee_level)))

    def sim_return(self, room: Room):
        """Every tick: ask the run for the way in for a server that waits in the camp, and
        stop waiting for one that has gone quiet about it."""
        back = room.back
        if back is None:
            if self.sim_may_return(room):
                room.back_n += 1
                room.back = {"n": room.back_n, "seen": None}
                log.info("room %s: the simulation server is in the camp: asking slot %d for the run"
                         " (attempt %d)", room.code, room.run_host_slot, room.back_n)
                self.sequence_event(room, origin_slot=0, kind="sim_ask",
                                    payload={"n": room.back_n, "slot": room.sim.slot})
        elif (back["seen"] is not None and room.sim is not None and now() > room.sim.loading_until
                and now() - back["seen"] > SIM_RETURN_QUIET_S):
            self.sim_return_failed(room, "it said nothing about it")

    def accept_sim_run(self, room: Room, client: Client, p):
        """The run from the world host's own load of its next floor: the payload for the
        simulation server, with what the relay knows of the run, or None."""
        back = room.back
        if not (isinstance(p, dict) and back is not None and back["seen"] is None
                and p.get("n") == back["n"] and self.sim_may_return(room)):
            return None
        if not self.valid_run({k: v for k, v in p.items() if k != "n"}):
            log.warning("room %s: the run for the simulation server is not one a game writes", room.code)
            return None
        size = len(json.dumps(p, separators=(",", ":")).encode("utf-8"))
        if size > SIM_RUN_MAX:
            log.warning("room %s: the run is too big for the simulation server (%d bytes)", room.code, size)
            return None
        back["seen"] = now()
        log.info("room %s: the simulation server tries screen %d, floor %d-%d, from slot %d's load (%d bytes)",
                 room.code, p["s"], p["w"], p["l"], client.slot, size)
        return self.whole_run(room, p)

    @staticmethod
    def valid_run(p) -> bool:
        """Is this a run in progress as a game writes it at its own load (serverReturn.lua)?"""
        def whole(v, low, high):
            return type(v) is int and low <= v <= high
        return (isinstance(p, dict)
                and not p.keys() - {"s", "ord", "w", "l", "t", "a", "b", "st", "gen", "mod", "dk", "e", "house"}
                and whole(p.get("s"), 1, 0x7fffffff) and whole(p.get("ord"), 1, 0x7fffffff)
                and whole(p.get("w"), 1, 255) and whole(p.get("l"), 1, 255) and whole(p.get("t"), 0, 255)
                and whole(p.get("a"), -2**63, 2**63 - 1) and whole(p.get("b"), -2**63, 2**63 - 1)
                and all(isinstance(p.get(k), dict) for k in ("st", "gen")) and isinstance(p.get("mod", {}), dict)
                and whole(p.get("e", 0), 0, 0x7fffffff)
                and ("house" not in p or ModdedOnlineServer.read_house(p["house"]) is not None)
                and isinstance(p.get("dk", []), list) and all(type(v) is int for v in p.get("dk", [])))

    @staticmethod
    def whole_run(room: Room, p: dict) -> dict:
        """...with what this relay knows of it."""
        return dict(p, run=dict(room.run_payload, host=room.run_host_slot), left=room.run_left)

    # ---------------------------------------------------------------- into a run at a door

    def waiting(self, room: Room) -> list[Client]:
        """The players who come in at the run's next door: ready in the camp, and out of the run
        since it began or since they left it."""
        return [c for c in room.players()
                if room.started and room.joins and c.left_run and c.readied_after_leaving and not c.late_pending
                and c.join_tries < JOIN_TRIES and c.join_capable and self.able(room, c)]

    def let_in(self, room: Room, s: int, level: bool = True):
        """The room leaves transition `s`, and whoever waits in the camp is in the run from there
        on. Everybody hears it ahead of where the door leads (`coming`), because every game puts the
        same spelunkers into the next floor. Their own games get the run from the world host's load
        of it (take_run_part) and come after the others, who play on meanwhile: until they are heard,
        their input is decided here like that of any late player. `level`: is it a floor? Else
        nobody comes in, and that is said, too, to a game that waits to hear it.

        `j` has for each of them: name, looks, how many tries are left, and 1 if that slot's
        spelunker in this run was theirs. Then they have its health and gold back. A stranger can
        get the slot of somebody who left, and nothing of theirs."""
        new, back = sorted(self.waiting(room), key=lambda c: c.slot) if level else [], []
        t = now()
        for c in new:
            c.left_run = c.readied_after_leaving = False
            c.joining = {"s": s + 1, "since": t, "host": room.run_host_slot, "run": False}
            c.join_tries += 1
            c.inputs = {s + 1: intake.Frames([0] * room.input_delay)}
            c.last_input = {"s": s + 1, "f": 0, "i": [0] * room.input_delay, "epoch": room.input_epoch}
            c.place = (s + 1, 0)
            late = Late(room.input_delay)
            late.open, late.careful, late.since, late.most = True, True, t, JOIN_MAX_FRAMES
            c.levels, c.input_at, c.input_since = {s + 1: late}, t, t
            if c.slot not in room.order:
                room.order.append(c.slot)
            back.append(room.run_people.get(c.slot) == c.client_id)
            room.run_people[c.slot] = c.client_id
            room.run_left = [left for left in room.run_left if left["slot"] != c.slot]
            run = room.run_payload
            room.run_payload = dict(run, slots={**run["slots"], str(c.slot): c.name},
                                    chars={**run["chars"], str(c.slot): c.char}, order=list(room.order))
            log.info("room %s: slot %d (%s) comes in on screen %d, with the run from slot %d (try %d)",
                     room.code, c.slot, c.name, s + 1, room.run_host_slot, c.join_tries)
        room.run_parts = None
        said = {"e": room.input_epoch, "s": s, "o": list(room.order), "j": {
            str(c.slot): [c.name, c.char, JOIN_TRIES - c.join_tries, int(was)] for c, was in zip(new, back)}}
        # Their mods' count of frames goes to where it is in the run (`st` in the run that they get). If theirs is further, or may be by then, everybody's goes past both at this door.
        theirs = self.furthest_clock(new)
        if theirs is not None and theirs + CLOCK_AHEAD > (self.furthest_clock(room.in_run()) or 0):
            self.name_clock(room, said, "somebody comes in who is as far")
        self.sequence_event(room, origin_slot=0, kind="coming", payload=said)
        for c in new:
            self.ask_referee(room, "join", c.slot, s + 1)
        if new:
            self.push_lobby(room)

    def take_run_part(self, room: Room, client: Client, p):
        """The run for whoever comes in now, from the world host's own load, in parts: {"s": screen,
        "i": 1..n, "n": how many, "d": base64}. Once it is whole it goes to them, and to nobody else."""
        new = [c for c in room.in_run() if c.joining is not None and not c.joining["run"]]
        if not (isinstance(p, dict) and new and all(type(p.get(k)) is int for k in ("s", "i", "n"))
                and 1 <= p["i"] <= p["n"] <= JOIN_RUN_MAX * 4 // 3 // JOIN_PART_CHARS + 1
                and isinstance(p.get("d"), str) and len(p["d"]) <= JOIN_PART_CHARS and p["s"] == new[0].joining["s"]):
            return
        parts = room.run_parts
        if parts is None or parts["n"] != p["n"] or parts["from"] != client.slot:
            parts = room.run_parts = {"n": p["n"], "from": client.slot, "got": {}}
        parts["got"][p["i"]] = p["d"]
        if len(parts["got"]) < parts["n"]:
            return
        room.run_parts = None
        try:
            run = json.loads(base64.b64decode("".join(parts["got"][i + 1] for i in range(parts["n"])), validate=True))
        except (ValueError, KeyError):
            run = None
        if not self.valid_run(run) or run["s"] != p["s"]:
            log.warning("room %s: the run for who comes in is not one a game writes", room.code)
            return
        data = base64.b64encode(json.dumps(self.whole_run(room, run), separators=(",", ":")).encode("utf-8")).decode("ascii")
        parts = [data[at:at + JOIN_PART_CHARS] for at in range(0, len(data), JOIN_PART_CHARS)]
        log.info("room %s: slot %d's run (%d bytes) goes to slot %s in %d parts", room.code, client.slot, len(data) * 3 // 4,
                 "+".join(str(c.slot) for c in new), len(parts))
        for c in new:
            c.joining["run"] = True
        for i, d in enumerate(parts):
            self.sequence_event(room, origin_slot=0, kind="runpart", only={c.slot for c in new},
                                payload={"s": p["s"], "i": i + 1, "n": len(parts), "d": d})

    def joins_upkeep(self, room: Room):
        """Every tick: is somebody who was let in on their way?"""
        for c in room.players():
            if c.joining is None or not room.started or c.left_run:
                continue
            gone = now() - c.joining["since"]
            # The others are through that floor already, and stand still on the screen behind it.
            if any(o.place[0] > c.joining["s"] for o in room.players() if not o.left_run):
                c.joining.setdefault("door", now())
            if not c.joining["run"] and c.joining["host"] != room.run_host_slot:
                self.turn_away(room, c, "the player whose run it was to be is gone", theirs=False)
            elif not c.joining["run"] and gone > JOIN_RUN_S:
                self.turn_away(room, c, "the run did not come")
            elif gone * 1000 / FRAME_MS > JOIN_MAX_FRAMES or now() - c.joining.get("door", now()) > JOIN_DOOR_S:
                self.turn_away(room, c, "their game was not there in time")

    def turn_away(self, room: Room, client: Client, why: str, theirs: bool = True):
        """It did not work out: they are out of the run again. Their game goes back to the camp, and they
        come in at the next door, if they have a try left, or with the next run. `theirs`: was it their
        game's fault? Else it was no try."""
        if not theirs:
            client.join_tries -= 1
        client.turned_away = now()
        log.info("room %s: slot %d could not come in: %s", room.code, client.slot, why)
        self.end_adventure(room, client, why)

    def sim_return_failed(self, room: Room, why: str):
        room.back = None
        room.returns_left -= 1
        log.info("room %s: the simulation server did not get back into the run (%s), %d attempt(s) left",
                 room.code, why or "no reason given", room.returns_left)

    def sim_returns(self, room: Room, client: Client):
        """Its floor and its spelunkers came out like the players': the world host again."""
        n = room.back["n"]
        room.back = None
        client.left_run = False
        room.sim_in_run = True
        room.returned_at = room.players_back_at = now()
        room.promote_run_host()
        log.info("room %s: the simulation server is back in the run", room.code)
        self.sequence_event(room, origin_slot=0, kind="sim_in",
                            payload={"slot": client.slot, "name": client.name, "n": n,
                                     "host": room.run_host_slot})
        self.push_lobby(room)

    def sim_silence(self, room: Room):
        """Every tick: put a simulation server whose game has stopped answering out
        of the run it hosts, while every player in it is there (SIM_SILENCE_S). And one
        that has ended the run there, if the players' goes on for as long."""
        sim = room.sim
        if sim is None or not room.started or sim.left_run:
            return
        if any(now() - c.last_seen > PLAYER_QUIET_S for c in room.in_run() if not c.sim):
            room.players_back_at = now()
            return
        silent = now() - max(sim.last_seen if room.sim_in_run else room.sim_ended_at, room.players_back_at)
        if silent > SIM_SILENCE_S:
            self.sim_leaves_run(room, sim, f"its game stopped answering for {silent:.0f} s" if room.sim_in_run else "its game has ended this run")

    def on_at(self, msg, addr):
        """A simulation server says where its game is: {"t":"at","w":screen}, one of
        SIM_SCREENS ("level" for as long as it is in a run). Sent when that changes
        and every second besides. A run start waiting for it may go now."""
        room, client = self.find_client(msg, addr)
        if client is None or not client.sim:
            return
        at = parse_start_screen(msg.get("w"), SIM_SCREENS)
        if at is None:
            return
        before = at != "level" and room.sim_in_run and room.started and now() - room.began_at < SIM_HEARS_S
        if at != client.at and not before:
            log.info("room %s: the simulation server is at the %s", room.code, at)
            client.at = at
        if at != "level" and room.sim_in_run and not before:
            # its game has ended the run (a party wipe takes it to the death screen)
            # even if the endrun saying so was lost
            room.sim_in_run = False
            room.sim_ended_at = now()
        # how it is getting on with coming back: `b` says which attempt
        back = room.back
        if back is not None and back["seen"] is not None and msg.get("b") == back["n"]:
            back["seen"] = now()
            if msg.get("ok") == 0:
                self.sim_return_failed(room, intake.shown(msg.get("why") or "", 160))
            elif msg.get("ok") == 1 and at == "level" and room.started:
                self.sim_returns(room, client)
        self.release_held_start(room)

    def on_loading(self, msg, addr):
        """{"t":"loading","at":clock} — the client is about to block on a screen load and
        will go quiet. Hold off the in-run drop timer until it comes back. `b`: 1 on the
        last word before it does. `o`: it is in no run, and this is the screen that it loads."""
        room, client = self.find_client(msg, addr)
        if client is None:
            return
        self.is_back(room, client, msg.get("at"))  # (from the load before this one)
        client.loading_until = now() + LOADING_GRACE_S
        client.loading_at = msg.get("at")
        client.loads_outside, client.loads_camp = msg.get("o") is not None, msg.get("o") == SCREEN_CAMP
        client.heard_since = False
        last = client.last_input
        if msg.get("b") == 1:
            client.loading_since = client.loading_since or now()
            if last is not None and client.joining is None:  # (else they have sent nothing for that floor yet)
                client.loading_from = (last["s"], last["f"] + len(last["i"]))

    @staticmethod
    def outside(room: Room, client: Client) -> bool:
        """What this game loads, is that no floor of the run that is on? Of an older one it is not known."""
        return client.says_loads and not client.sim and (client.loads_outside or not room.started or client.left_run)

    def is_back(self, room: Room, client: Client, at):
        """This game has said something, at `at` by its clock. If that is later than when it began to load, and it is no
        floor of the run (their input says so then, on_state), that is done. Until 1.0.36 a game that was closed on the
        death screen was waited for as one that loads: for that minute it was in every run that began."""
        if (self.outside(room, client) and type(at) in (int, float) and client.loading_at is not None
                and at > client.loading_at):
            if client.loads_camp and client.loading_since is not None:
                client.longest_camp = max(client.longest_camp or 0.0, now() - client.loading_since)
            client.loading_until, client.loading_since = 0.0, None
            client.loads_outside = client.loads_camp = False

    @staticmethod
    def longest(client: Client) -> float | None:
        """The longest that what it loads has ever taken this machine. How long it needs for a floor and for the camp says
        nothing about each other: with some mods one takes many times as long."""
        return client.longest_camp if client.loads_camp else client.longest_load

    def patience(self, room: Room, client: Client) -> float:
        """How long a game that has said it is loading is waited for. In a run that is from when one of the others is
        through the same: LOADING_ALONE_S."""
        outside, known = self.outside(room, client), self.longest(client)
        if known is None:
            return LOADING_OUTSIDE_S if outside else LOADING_GRACE_S
        return max(LOADING_ALONE_S, LOADING_LONGER * known)

    def on_world(self, msg, addr):
        """Unreliable authoritative-world stream from the host's game (entity
        positions etc). Same relay semantics as player state."""
        room, client = self.find_client(msg, addr)
        if client is None or not self.passes_on(client, msg):
            return
        d = msg.get("d")
        packet = {"t": "world", "slot": client.slot, "d": d}
        kind = str(d.get("k")) if isinstance(d, dict) else ""
        if kind in ("put", "apart"):
            return  # this relay's own words (Referee.order), and nobody else's
        if kind in SIM_RUN_WORLD:
            if msg.get("epoch") != room.input_epoch or (client.sim and not room.sim_in_run):
                return
            if kind in BETWEEN_PLAYERS and not client.sim and self.relay_judges(room):
                self.between_players(room, client, d)
                return
            if kind in ("sv", "fix", "sup", "ask") and not client.sim:
                return
            if room.referee is not None:
                if kind == "chk":
                    check = self.ask_referee(room, "report", client.slot, d)
                    if check is not None:
                        self.give_orders(room, check.orders)
                    self.floor_again(room)
                elif client.sim and kind not in ("seed", "sv"):
                    self.ask_referee(room, "heard", kind)
            if kind == "chk" and client.sim:
                return  # its own record, for the referee: the players only compare with each other
            if kind == "sup" and not (room.server_supplies and client.slot == room.run_host_slot
                                      and self.valid_supplies(d, 3 if room.server_health else 2)):
                return
            if kind == "seed" and client.slot != room.run_host_slot:
                return
            if room.input_epoch is not None:
                packet["epoch"] = room.input_epoch
            if kind == "gold":
                other = self.gold_to(room, client, d)
                if other is not None:
                    self.send(other.push_addr, packet)
                return
            if kind in ("take", "want", "have", "out"):
                for other in self.takes_between(room, client, d):
                    self.send(other.push_addr, packet)
                return
            if kind in ("mend", "lend"):
                other = self.mends_to(room, client, d)
                if other is not None:
                    self.send(other.push_addr, packet)
                return
            if kind in ("ask", "ans"):
                # a question about one player's world and its answer: nobody else's business
                other = (next((c for c in room.in_run() if not c.sim and c.slot == d.get("to")), None)
                         if kind == "ask" else room.sim if room.sim_in_run and client in room.in_run() else None)
                if other is not None and room.run_host_slot == SIM_SLOT and not (kind == "ans" and client.sim):
                    self.send(other.push_addr, packet)
                return
        self.broadcast(room, packet, exclude_id=client.client_id)

    @staticmethod
    def gold_to(room, client, d):
        """Whom the simulation server's count of the gold goes to (dev124): the one player it
        names, {"k":"gold","s":screen,"f":frame,"to":slot,"m":{"1":gold},"r":run}, for the
        four players and, as "5", what the shops took and gave. None, unless it is that."""
        m = d.get("m")
        if not (room.server_gold and room.sim_in_run and client.sim and room.run_host_slot == SIM_SLOT
                and not d.keys() - {"k", "s", "f", "to", "m", "r"}
                and all(type(d.get(k)) is int and 0 < d[k] <= 0x7fffffff for k in ("s", "f", "to"))
                and isinstance(d.get("r"), (int, str, type(None)))
                and isinstance(m, dict) and m and not m.keys() - {"1", "2", "3", "4", "5"}
                and all(type(n) is int and abs(n) <= 0x7fffffff for n in m.values())):
            return None
        return next((c for c in room.in_run() if not c.sim and c.slot == d["to"]), None)

    @staticmethod
    def mends_to(room, client, d):
        """Whom an order about the world goes to (dev123). `mend` says what to do about things
        that differ: from the simulation server to the player it names, or from a player to
        the simulation server, which has asked it with `lend` for what it has not got. Whole
        numbers only. None, unless it is one the games write."""
        if not (room.server_world and room.sim_in_run and room.run_host_slot == SIM_SLOT
                and client in room.in_run()):
            return None
        need = {"k", "s", "f", "g", "n", "o"} | ({"to"} if client.sim else set())
        if (d["k"] == "lend" and not client.sim or not need <= d.keys() or d.keys() - need - {"r"}
                or not all(type(d[k]) is int and 0 < d[k] <= 0x7fffffff for k in need - {"k", "o"})
                or not isinstance(d.get("r"), (int, str, type(None)))):
            return None
        if not ModdedOnlineServer.valid_orders(d["o"]):
            return None
        if not client.sim:
            return room.sim
        return next((c for c in room.in_run() if not c.sim and c.slot == d["to"]), None)

    @staticmethod
    def takes_between(room, client, d):
        """Whom one of the four messages goes to by which a game takes another's
        spelunkers: from the simulation server to the players it names, from a player to
        the simulation server. Nobody, unless it is one the games write.
            take  sim -> players   yours are wrong, as of frame f
            want  either way       yours, on frame f (a player's to say)
            have  either way       here they are: p, and the bags of who died there: b (dev122).
                                   Or which frame it will be, or why not
            out   player -> sim    everyone is dead here since frame f"""
        kind = d["k"]
        if not (room.server_takes and room.sim_in_run and room.run_host_slot == SIM_SLOT
                and client in room.in_run()):
            return []
        need, may = {"take": ({"f", "to"}, set()), "out": ({"f"}, set()),
                     "want": ({"n", "to"}, set()) if client.sim else ({"n", "f"}, set()),
                     "have": ({"n", "to"}, {"f", "p", "b", "late"}) if client.sim else ({"n"}, {"f", "p", "b", "gone"}),
                     }[kind]
        keys = d.keys() - {"k", "r"}
        if (kind == "take" and not client.sim or kind == "out" and client.sim
                or not need | {"s"} <= keys or keys - need - may - {"s"}
                or not all(type(d[k]) is int and 0 < d[k] <= 0x7fffffff for k in keys - {"to", "p", "b"})
                or not isinstance(d.get("r"), (int, str, type(None)))):
            return []
        if not ModdedOnlineServer.valid_spelunkers(d):
            return []
        if not client.sim:
            return [room.sim]
        to = d["to"] if kind == "take" else [d["to"]]
        players = {c.slot: c for c in room.in_run() if not c.sim}
        if not (isinstance(to, list) and to and all(type(n) is int and n in players for n in to)):
            return []
        return [players[n] for n in sorted(set(to))]

    @staticmethod
    def valid_spelunkers(d) -> bool:
        """The spelunkers in a `have`, if there are any: `p`, and the bags of the dead, `b`."""
        def value(n):
            return type(n) is int and abs(n) <= 0xffffffff or type(n) is str and len(n) <= 32
        p, b = d.get("p"), d.get("b")
        if "p" in d and not (isinstance(p, dict) and not p.keys() - {"1", "2", "3", "4"}
                             and all(isinstance(v, list) and 2 <= len(v) <= 48 and all(map(value, v))
                                     for v in p.values())):
            return False
        return "b" not in d or ("p" in d and isinstance(b, list) and 0 < len(b) <= 8
                                and all(isinstance(v, list) and len(v) == 7 and all(map(value, v[1:5]))
                                        and all(type(n) is int and 0 <= n <= 255 for n in (v[0], v[5], v[6]))
                                        for v in b))

    @staticmethod
    def valid_orders(o) -> bool:
        """What to do about each thing, in a `mend`, or what is asked for in a `lend`."""
        return (isinstance(o, list) and 0 < len(o) <= 12
                and all(isinstance(v, list) and 5 <= len(v) <= 16
                        and all(type(n) is int and abs(n) <= 0xffffffff for n in v) for v in o))

    @staticmethod
    def valid_between(d) -> bool:
        """Is it one of BETWEEN_PLAYERS as the games write them?"""
        def whole(key, low=1, high=0x7fffffff):
            return key not in d or type(d[key]) is int and low <= d[key] <= high

        def numbers(v, least, most):
            return isinstance(v, list) and least <= len(v) <= most and all(
                type(n) is int and abs(n) <= 0xffffffff for n in v)
        kind = d["k"]
        need, may = BETWEEN_PLAYERS[kind]
        if not (need <= d.keys() - {"k"} <= need | may and isinstance(d.get("r"), (int, str, type(None)))
                and whole("s") and whole("f") and whole("to", 1, MAX_PLAYERS_PER_ROOM) and whole("g", 1, 5)
                and whole("n", 0 if kind == "ans" else 1) and whole("gone", 1, 1) and whole("l", 1, 1)):
            return False
        if kind == "have":  # them, the frame they will be of, or that it is not possible
            return ("f" in d or "gone" in d and "p" not in d) and ModdedOnlineServer.valid_spelunkers(d)
        if kind == "ask":  # the 32 sums of what it has
            return numbers(d["b"], 32, 32)
        if kind == "ans":  # which of them differ, and what is in those: 28 things of 6 numbers at a time
            return whole("d", 0, 0xffffffff) and whole("o", 0) and numbers(d["p"], 0, 168) and len(d["p"]) % 6 == 0
        return kind not in ("mend", "lend") or ModdedOnlineServer.valid_orders(d["o"])

    @staticmethod
    def valid_supplies(d, numbers):
        """What the simulation server says each spelunker had at one judged frame:
        {"k":"sup","s":screen,"f":frame,"to":[slots],"p":{"1":[bombs,ropes]},"r":run}
        and health third in a run with healthv=1 (0: nothing said about it)."""
        to, p = d.get("to"), d.get("p")
        return (not d.keys() - {"k", "s", "f", "to", "p", "r"}
                and all(type(d.get(k)) is int and 0 < d[k] <= 0x7fffffff for k in ("s", "f"))
                and isinstance(to, list) and 0 < len(to) <= MAX_PLAYERS_PER_ROOM
                and all(type(v) is int and 0 < v <= MAX_PLAYERS_PER_ROOM for v in to)
                and isinstance(p, dict) and p and not p.keys() - {"1", "2", "3", "4"}
                and all(isinstance(v, list) and len(v) == numbers
                        and all(type(n) is int and 0 <= n <= 255 for n in v) for v in p.values()))

    @staticmethod
    def valid_gear(values):
        # Match tbar.readGear. Item and mount metadata and the poison timer
        # are signed shorts. Only the games know their actual entity types.
        return (isinstance(values, list) and len(values) == 38
                and all(type(values[i]) is int and -32768 <= values[i] <= 32767 for i in (1, 3, 4))
                and type(values[5]) is bool and type(values[6]) is bool
                and type(values[7]) is int and 0 <= values[7] <= 255
                and all(type(v) is int and 0 <= v <= 0xffffffff
                        for v in [values[0], values[2], *values[8:]]))

    @staticmethod
    def valid_target(p):
        """Where a door leads, and the seed the next floor is built from. With `tt` the run's time there (dev139)."""
        return (all(type(p.get(f)) is int and low <= p[f] <= 255 for f, low in (("w", 1), ("l", 1), ("t", 0)))
                and all(type(p.get(f)) is int and -(2**63) <= p[f] < 2**63 for f in ("a", "b"))
                and type(p.get("tt", 0)) is int and 0 <= p.get("tt", 0) <= 0xffffffff)

    @staticmethod
    def valid_kits(p):
        """What each spelunker takes along: health, bombs, ropes, time of death."""
        kit = p.get("kit", {})
        return (isinstance(kit, dict) and not kit.keys() - {"1", "2", "3", "4"}
                and all(isinstance(values, list) and len(values) == 4
                        and all(type(v) is int and 0 <= v <= limit
                                for v, limit in zip(values, (255, 255, 255, 0xffffffff)))
                        for values in kit.values()))

    @staticmethod
    def accept_door_event(room, client, msg):
        """Count a player's vote or authorize one decision for this run and screen.
        Screen numbers advance even if a mod repeats a floor or its level_count.
        A promoted player can still use the barrier, but cannot issue floor_go.
        """
        p = msg.get("p")
        if not (room.started and room.server_floors and client in room.in_run()
                and type(msg.get("epoch")) is int and msg["epoch"] == room.input_epoch
                and isinstance(p, dict) and type(p.get("e")) is int and p["e"] == room.input_epoch
                and type(p.get("s")) is int and room.last_floor_screen < p["s"] <= 0x7fffffff
                and type(p.get("k")) is int and 0 <= p["k"] <= 0xffffffff):
            return False
        if msg["k"] == "tready":
            if client.sim or p["s"] < client.ready_screen or set(p) - {"v", "w", "house"} != {"e", "s", "k"}:
                return False
            client.ready_screen = p["s"]
            if p.get("w") == 1:
                client.told_floor = p["s"]
            return True

        players = [c for c in room.in_run() if not c.sim]
        if not (client.sim and room.sim_in_run and client.slot == room.run_host_slot
                and players and all(c.ready_screen == p["s"] for c in players)):
            return False
        if "house" in p and ModdedOnlineServer.read_house(p["house"]) is None:
            return False
        if "skip" in p:  # a cutscene or an unavailable destination, release only
            if set(p) - {"wj", "house"} != {"e", "s", "k", "skip"} or type(p["skip"]) is not int or p["skip"] != 1:
                return False
        else:
            if (p.keys() - {"e", "s", "k", "w", "l", "t", "a", "b", "tt", "kit", "gear", "wj", "house"}
                    or not ModdedOnlineServer.valid_target(p) or not ModdedOnlineServer.valid_kits(p)):
                return False
            kit = p.get("kit", {})
            if "gear" in p:
                gear = p["gear"]
                if (not room.server_gear or not isinstance(gear, dict) or not gear
                        or gear.keys() - kit.keys()
                        or not all(ModdedOnlineServer.valid_gear(v) for v in gear.values())):
                    return False
        room.last_floor_screen = p["s"]
        log.info("room %s floor_go epoch=%d screen=%d destination=%s-%s theme=%s gear=%d",
                 room.code, p["e"], p["s"], p.get("w", "?"), p.get("l", "?"), p.get("t", "?"), len(p.get("gear", {})))
        return True

    def judge_door_event(self, room: Room, client: Client, kind: str, p: dict):
        """A player wants to leave a transition and says what it would load, or the simulation
        server's game has decided that: the referee compares the two."""
        if kind == "tready":
            view = self.read_view(p["v"]) if "v" in p else None
            if view is not None:
                self.ask_referee(room, "view", client.slot, p["s"], view)
            return
        said = self.read_view({"n": 0} if "skip" in p else
                              {k: p[k] for k in p.keys() & {"w", "l", "t", "a", "b", "tt", "kit", "gear"}})
        self.ask_referee(room, "door", p["s"], said)

    def on_event(self, msg, addr):
        """Reliable client event: {"t":"event","room":..,"cid":..,"cseq":n,"k":kind,"p":payload}
        Deduplicated by per-client seq, then globally sequenced and broadcast."""
        room, client = self.find_client(msg, addr)
        if client is None:
            return
        cseq = int(msg.get("cseq", 0))
        # NEVER ack an event we are not going to apply. This used to ack first and
        # validate second, on the assumption noted here that "the client resends in
        # order" -- it does not. The client keeps every unacked event in a table and
        # re-sends the whole table on a timer, in Lua hash order, dropping each one
        # the moment it is acked. So if event N is lost in flight and N+1 arrives
        # first, the old code ACKED N+1 (client: "delivered", forgets it) and then
        # dropped it for being out of order. N is resent and accepted; N+1 is gone
        # for good, with nothing anywhere to say so.
        # Seen in a capture as `restart vote CAST` followed by a vote that never
        # came back -- votes 0/2 forever, instant restart doing nothing -- but the
        # same hole silently eats ANY world-affecting event, which is a desync.
        # Leaving a gapped event UNACKED is what makes the client keep re-sending
        # it until the missing one lands and it can be taken in order.
        if cseq > client.next_client_seq:
            # Dropped on purpose (see above) -- but say so. This return was silent,
            # and a silent drop here is indistinguishable from the client never
            # sending: the client keeps the event queued and re-sends forever, the
            # server keeps discarding it, and every later event on that client's
            # reliable channel waits behind it. Four two-machine sessions could not
            # tell this apart from a relay failure, because neither end said a word.
            if self.quiet.lets(f"room {room.code}: a gap in the events of slot {client.slot}"):
                log.warning(
                    "room %s: slot %s sent event cseq=%s but next expected is %s "
                    "(kind=%s) -- holding for the gap to arrive",
                    room.code, client.slot, cseq, client.next_client_seq,
                    intake.shown(msg.get("k", "?")))
            return
        # Only what goes on counts. A copy counted as well until 1.0.36: behind one lost piece of a save the game says the
        # next 64 again four times a second, and those copies took the room of the pieces themselves.
        if cseq == client.next_client_seq and not self.passes_on(client, msg):
            return  # (no answer: it is said again, and there is room for it a moment later)
        self.send(client.push_addr, {"t": "event_ack", "cseq": cseq, "h": client.hello or None})
        if cseq < client.next_client_seq:
            return  # already applied; the ack above stops the client re-sending
        client.next_client_seq += 1
        # Reject only after advancing the sender's sequence. Otherwise a
        # queued decision from the old host could jam the entire channel.
        kind = str(msg.get("k", "?"))
        if kind in RELAY_EVENTS:
            return
        if not intake.payload(kind, msg.get("p")):
            self.refused("event: " + kind, addr)
            return
        asked = kind == "floor_warp" and room.floor_from == client.slot  # by us (floor_again)
        if kind in WORLD_HOST_EVENTS and (client.slot != room.run_host_slot and not asked
                                         or msg.get("epoch") != room.input_epoch):
            return
        if kind in PROGRESS_EVENTS:
            if not self.may_say_it(room, client, msg.get("p")):
                return
            self.note_word(room, client, kind, msg.get("p"))
        if client.sim and not room.sim_in_run and kind in SIM_RUN_EVENTS:
            # acked, so its channel keeps moving, but not the run's (SIM_RUN_EVENTS)
            log.info("room %s: not relaying the simulation server's %s: it is out of the run", room.code, kind)
            return
        if kind == "floor_go" or (kind == "tready" and room.server_floors):
            if not self.accept_door_event(room, client, msg):
                return
            if room.referee is not None:
                self.judge_door_event(room, client, kind, msg["p"])
        elif kind == "worldchk" and room.referee is not None and isinstance(msg.get("p"), dict) \
                and msg.get("epoch") == room.input_epoch:
            self.ask_referee(room, "built", client.slot, msg["p"])
        elif kind == "floor_warp":
            if self.relay_judges(room) and not self.newer_warp(room, client, msg.get("p")):
                return
            self.ask_referee(room, "again", msg.get("p"), client.slot)
            if asked:
                room.floor_from = 0
            # Who is on the way to that floor has it from before this, and with another number.
            for c in room.in_run():
                if c.joining is not None:
                    self.turn_away(room, c, "everybody loads this floor again", theirs=False)
        payload, only = msg.get("p"), None
        if kind == "tready" and isinstance(payload, dict):
            for ours in ("v", "w"):
                payload.pop(ours, None)  # the relay's to know: nobody else is sent it
            client.house = self.read_house(payload.pop("house", None)) or client.house
            if room.sim_in_run and client is self.whose_house(room):
                payload["house"] = client.house  # for that game, which decides this door
        if kind == "floor_warp" and isinstance(payload, dict):
            self.name_clock(room, payload, "a floor is loaded again")
        if kind == "floor_go" and payload.pop("wj", None) == 1:
            self.let_in(room, payload["s"], "skip" not in payload)  # that game waits to hear it, too
        if kind == "runpart":
            self.take_run_part(room, client, payload)
            return
        if kind == "simrun":
            payload = self.accept_sim_run(room, client, payload)
            if payload is None:
                return
            only = SIM_SLOT
        self.sequence_event(room, origin_slot=client.slot, kind=kind, payload=payload, only=only)
        if kind == "tready":
            self.try_door(room)
        elif kind == "worldchk":
            self.floor_again(room)

    def sequence_event(self, room: Room, origin_slot: int, kind: str, payload, only=None):
        """`only`: the slot the payload is for, or several. The others hear that there was such an
        event and nothing more, so that everyone's channel stays one row without gaps."""
        room.event_seq += 1
        said = Packet(t="event", room=room.code, seq=room.event_seq, slot=origin_slot, k=kind, p=payload)
        only = {only} if type(only) is int else only
        room.event_log.append({"seq": room.event_seq, "said": said, "only": only,
                               "else": None if only is None else Packet(said, p={})})
        room.event_bytes += len(packed(said))
        self.flush_events(room)
        if kind == "player_left":
            if payload["slot"] != SIM_SLOT:
                room.run_left.append(payload)
                for check in self.ask_referee(room, "left", payload["slot"]) or ():
                    self.give_orders(room, check.orders)
                self.floor_again(room)
            else:
                self.takes_over(room)
            self.try_door(room)  # everybody else may have been waiting for this one

    def flush_events(self, room: Room):
        """(Re)send any events not yet acked by every client.

        RESENDS NEVER GIVE UP WHILE THE CLIENT IS STILL HERE. They used to stop
        after EVENT_RESEND_MAX attempts, which sounds harmless and is not: the
        client applies this channel STRICTLY IN ORDER (netCore.applyReadyEvents
        walks appliedSeq+1 upward), so a client that misses one event buffers
        every later one and applies NONE of them. If the server has also stopped
        re-sending the one it is missing, there is no path back -- that client's
        reliable channel is dead for the rest of the run while the unreliable
        state channel carries on, so the game plays on perfectly normally and
        merely ignores every world event from then on.
        That is what "instant restart does nothing" was: the vote left, the
        server sequenced it, and the reply landed in a buffer that would never be
        drained. `restart vote CAST` with no `restart vote from slot 1` after it,
        forever, in two separate captures.
        A client that is genuinely gone is removed by the timeout sweep in tick(),
        which is the right mechanism for that -- and once it is gone it is no
        longer in room.clients, so nothing here is sent to it anyway.

        What everyone has is let go of: whoever comes in later starts at "now" (join_room).
        """
        if not room.event_log:
            return
        acked = min((c.acked_up_to for c in room.clients.values()), default=room.event_seq)
        done = max(0, acked + 1 - room.event_log[0]["seq"])
        room.event_bytes -= sum(len(packed(event["said"])) for event in room.event_log[:done])
        del room.event_log[:done]
        for client in room.clients.values():
            self.say_events(room, client)

    def say_events(self, room: Room, client: Client):
        """The next events of a room for one of its games: those it has not had yet, and those again that it
        does not say it has, oldest first. Until 1.0.36 everything there was at once, and then all of it
        again four times a second, to whoever had stopped listening, too (EVENTS_AHEAD)."""
        if not room.event_log or client.acked_up_to >= room.event_seq:
            return
        t = now()
        first = max(0, client.acked_up_to + 1 - room.event_log[0]["seq"])
        for event in room.event_log[first:first + EVENTS_AHEAD]:
            packet = event["said"] if event["only"] is None or client.slot in event["only"] else event["else"]
            said = client.said.get(event["seq"])
            if said is None:
                client.said[event["seq"]] = [t, 1]
            elif t - said[0] < EVENT_RESEND_INTERVAL_S:
                continue
            elif not client.again.take(len(packed(packet)), t):
                break
            else:
                said[0], said[1] = t, said[1] + 1
                if said[1] == EVENT_RESEND_STUCK_NOTICE and event["seq"] == client.acked_up_to + 1:
                    log.warning("room %s: event %d (%s) still not taken by slot %s after %d times: it is said again until"
                                " they do", room.code, event["seq"], event["said"]["k"], client.slot, said[1])
            self.send(client.push_addr, packet)

    def on_ack(self, msg, addr):
        """{"t":"ack","room":..,"cid":..,"seq":n} — client has applied events up to seq."""
        room, client = self.find_client(msg, addr)
        if client is None:
            return
        upto = min(int(msg.get("seq", 0)), room.event_seq)
        if upto > client.acked_up_to:
            if client.deaf_since is not None and now() - client.deaf_since > PLAYER_QUIET_S:
                client.hears_since = now()
            client.acked_up_to, client.deaf_since = upto, None
            client.said = {seq: said for seq, said in client.said.items() if seq > upto}
            self.say_events(room, client)  # what had to wait until now

    def reopen(self, room: Room, why: str):
        """The run is over for every player: the room is a lobby again."""
        room.started = False
        room.seed = None
        room.last_restart_at = 0.0  # a reopened room is a fresh restart opportunity
        # Keep the readiness of whoever is ALREADY back in the camp and readied.
        # Every player who finishes the run reaches the camp at the same moment
        # and sends endrun then ready from the same frame; the server sees them
        # interleaved, so the first finisher's ready lands BEFORE the last
        # finisher's endrun reopens the room. Clearing every ready here wiped
        # it, the client (which announces once per camp visit) never sent it
        # again, and the host's door said "Waiting for everyone to pick a
        # character..." forever. Ready from before the run is still cleared.
        for c in room.clients.values():
            c.left_run = False
            c.ready = c.readied_after_leaving
            c.readied_after_leaving = False
        log.info("room %s: %s, lobby reopened", room.code, why)
        # a simulation server may still be running the end of it
        self.sim_run_ending(room)

    def on_reset(self, msg, addr):
        """The run ended (party death): reopen the room so the same lobby can
        ready up and start another run. Idempotent — every client sends it. `e` says which
        run: one that comes late does not end the next."""
        room, client = self.find_client(msg, addr)
        if (client is None or not room.started or client.sim or client.left_run
                or msg.get("e") is not None and msg["e"] != room.input_epoch):
            return  # (whether the players' run is over is no simulation server's call, nor theirs who are out of it)
        self.reopen(room, "run over")
        self.push_lobby(room)

    def on_endrun(self, msg, addr):
        """A client ended their adventure mid-run and returned to the lobby
        ({"t":"endrun","e":run,"s":screen,"f":frame}). The rest keep playing — the leaver's
        slot is stood still on their machines via a player_left (deterministic markGone), same
        as a disconnect, except the client STAYS in the room / lobby. Once every
        player has ended, the run is over and the room reopens as a lobby.

        `s` and `f`: everybody died there on their game. That is the end of the run on every
        game, or one player who gave up, or a game that went its own way: `ended` says which
        (goes_on). Asked again until it is known. Until 1.0.35 it was one datagram, and a game
        whose room had not reopened after three seconds left it: one lost packet, or one player
        some seconds behind, and a party that had died together was torn apart."""
        room, client = self.find_client(msg, addr)
        if client is not None and client.sim:
            # Its own game ended the run it was running: its party died (the death
            # screen next), as every player's game does at a wipe -- before or after
            # theirs, as it is ahead or behind. It has no adventure to end, and a
            # player_left naming the run host would make every client promote a player
            # in its place: the run ending is the players' business (run_over,
            # on_reset). What it tells us is that the server has finished the run.
            if room.sim_in_run and msg.get("e") in (None, room.input_epoch):
                room.sim_in_run = False
                room.sim_ended_at = now()
                room.sim_finish_until = 0.0
                self.release_held_start(room)
            return
        if client is None:
            return
        epoch = msg.get("e")
        if epoch is not None and epoch != room.input_epoch:
            self.send(client.push_addr, {"t": "ended", "e": epoch, "st": "over"})
            return  # another run has begun since: this one is over, and that one is not meant
        if room.started and not client.left_run:
            client.died = (msg.get("s"), msg.get("f"))
            why = msg.get("why")  # they came in at a door, and it did not work out
            if isinstance(why, str) and why in JOIN_FAULTS and client.join_tries:
                self.turn_away(room, client, JOIN_FAULTS[why])
            else:
                self.end_adventure(room, client)
        self.is_back(room, client, msg.get("at"))
        if epoch is not None:
            self.send(client.push_addr, {"t": "ended", "e": epoch, "st": self.goes_on(room, msg.get("s"), msg.get("f"))})

    @staticmethod
    def position(room: Room, client: Client) -> tuple[int, int]:
        """The screen and frame a player's game is on, by the last we heard of it. Not by the
        input we have of them: some of that may be decided here, for a game that stands still."""
        last = client.last_input
        if room.covers or last is None:
            return client.place
        return last["s"], last["f"] + len(last["i"]) - 1 - room.input_delay

    def goes_on(self, room: Room, s=None, f=None) -> str:
        """Everybody died on one player's game, at this frame. "over": on everyone's, the
        room is a lobby again. "on": another player's game is past that frame, with somebody
        alive. "wait": none of them has got there yet."""
        if not room.started:
            return "over"
        if type(s) is not int or type(f) is not int:
            return "on"  # nobody died: they left the run
        there = [self.position(room, c) for c in room.in_run() if not c.sim]
        return "on" if any(at > (s, f + ENDED_FRAMES) for at in there) else "wait"

    def end_adventure(self, room: Room, client: Client, why: str | None = None):
        """A player is out of the run, and stays in the room. `why`: it was not their own doing."""
        screen, since = client.came_in
        if why is None and client.joining is None and (client.died is None or client.died[0] is None or client.place[0] > screen
                                                       or now() - since > JOIN_STAYS_S):
            client.join_tries = 0  # it had worked out. Until 1.0.37 they had to wait for the next run after the second time
        client.left_run = True
        client.joining = None
        # Anything readied before this was readiness for the run being left. Their game says it
        # again in the camp, and until what the lobby shows is right (pollReadyHeal).
        client.ready = client.readied_after_leaving = False
        log.info("room %s: %s ended their adventure (slot %d)", room.code, client.name, client.slot)
        # Ending your adventure leaves the RUN but not the ROOM, so drop_client
        # never runs. The room must not go on naming a run host that has stopped
        # playing: what the world host decides is taken from nobody else.
        if client.slot == room.run_host_slot:
            promoted = room.promote_run_host()
            log.info("room %s: run host slot %d ended their adventure -> promoted slot %d",
                     room.code, client.slot, promoted)
        # hand the others the leaver's last relayed input tail so they converge
        # on identical inputs for this slot before standing it still
        more = {"why": why, "more": client.join_tries < JOIN_TRIES} if why else {}
        self.sequence_event(room, origin_slot=0, kind="player_left",
                            payload={"slot": client.slot, "name": client.name, "last": client.last_input, **more})
        if all(c.left_run for c in room.players()):
            self.reopen(room, "everyone ended the adventure")
        self.push_lobby(room)

    # ---------------------------------------------------------------- desync logs

    def on_logup(self, msg, addr):
        """A desync log, in pieces:
            {"t":"logup","op":"begin","u":id,"n":parts,"bytes":size,"meta":{...}}
            {"t":"logup","op":"part","u":id,"i":1..n,"d":base64}
        Answered with op "ready" / "refused" / "ack" (upto = parts held in a row from
        the first) / "done" (ok, why) once Discord has answered."""
        room, client = self.find_client(msg, addr)
        if client is None:
            return
        upload_id = str(msg.get("u", ""))[:40]
        if not upload_id:
            return
        op = msg.get("op")
        if op == "begin":
            self._logup_begin(room, client, upload_id, msg)
        elif op == "part":
            self._logup_part(room, client, upload_id, msg)

    def _logup_reply(self, client: Client, upload_id: str, op: str, **fields):
        reply = {"t": "logup", "op": op, "u": upload_id}
        reply.update(fields)
        self.send(client.push_addr, reply)

    def _logup_finished(self, client: Client, upload_id: str) -> bool:
        """Answer a repeat for an upload that already completed, so a client whose
        ack or done was lost stops resending."""
        done = client.log_done
        if done is None or done.get("u") != upload_id:
            return False
        self._logup_reply(client, upload_id, "ack", upto=done.get("n", 0))
        if "ok" in done:
            self._logup_reply(client, upload_id, "done", ok=done["ok"], why=done["why"])
        return True

    def _logup_begin(self, room: Room, client: Client, upload_id: str, msg: dict):
        if self._logup_finished(client, upload_id):
            return
        if not self.discord.enabled:
            self._logup_reply(client, upload_id, "refused",
                              why="this server does not post desync logs to Discord")
            return
        current = client.log_upload
        if current is not None and current["u"] == upload_id:
            self._logup_reply(client, upload_id, "ready", upto=current["upto"])
            return
        try:
            parts = int(msg.get("n", 0))
            size = int(msg.get("bytes", 0))
        except (TypeError, ValueError):
            return
        if not (1 <= parts <= LOG_MAX_PARTS and 1 <= size <= LOG_MAX_BYTES):
            self._logup_reply(client, upload_id, "refused", why="that log is too large to send")
            return
        if parts * LOG_PART_CHARS < math.ceil(size / 3) * 4:
            return  # cannot hold the size it claims: malformed
        if sum(c.log_upload is not None for r in self.rooms.values() for c in r.clients.values()) >= self.limits.uploads:
            self._logup_reply(client, upload_id, "refused", why="the server is busy with other logs")
            return
        cutoff = now() - 3600.0
        client.log_times = [t for t in client.log_times if t > cutoff]
        if len(client.log_times) >= LOG_UPLOADS_PER_HOUR or not self.gate.allows("upload", client.ip, now()):
            self._logup_reply(client, upload_id, "refused",
                              why="too many desync logs from you this hour")
            return
        meta = msg.get("meta")
        client.log_times.append(now())
        client.log_upload = {
            "u": upload_id, "n": parts, "bytes": size, "parts": [None] * parts,
            "got": 0, "upto": 0, "meta": meta if isinstance(meta, dict) else {},
            "last": now(),
        }
        log.info("room %s: %s is sending a desync log (%d bytes in %d parts)",
                 room.code, client.name, size, parts)
        self._logup_reply(client, upload_id, "ready", upto=0)

    def _logup_part(self, room: Room, client: Client, upload_id: str, msg: dict):
        upload = client.log_upload
        if upload is None or upload["u"] != upload_id:
            self._logup_finished(client, upload_id)
            return
        try:
            index = int(msg.get("i", 0))
        except (TypeError, ValueError):
            return
        data = msg.get("d")
        if not (1 <= index <= upload["n"]) or not isinstance(data, str):
            return
        if len(data) > LOG_PART_CHARS or not _BASE64_PART.match(data):
            return
        upload["last"] = now()
        if upload["parts"][index - 1] is None:
            upload["parts"][index - 1] = data
            upload["got"] += 1
            while upload["upto"] < upload["n"] and upload["parts"][upload["upto"]] is not None:
                upload["upto"] += 1
        self._logup_reply(client, upload_id, "ack", upto=upload["upto"])
        if upload["got"] == upload["n"]:
            self._logup_complete(room, client, upload)

    def _logup_complete(self, room: Room, client: Client, upload: dict):
        upload_id = upload["u"]
        client.log_upload = None
        client.log_done = {"u": upload_id, "n": upload["n"]}
        try:
            data = base64.b64decode("".join(upload["parts"]), validate=True)
        except (ValueError, TypeError):
            data = None
        if data is None or len(data) != upload["bytes"]:
            client.log_done.update(ok=False, why="the log arrived damaged")
            self._logup_reply(client, upload_id, "done", ok=False, why="the log arrived damaged")
            return
        if self.posts_in_flight >= LOG_POSTS_IN_FLIGHT:
            client.log_done.update(ok=False, why="the server is busy posting other logs")
            self._logup_reply(client, upload_id, "done", ok=False,
                              why="the server is busy posting other logs")
            return
        content = describe_log(upload["meta"], client.name, room.code, client.slot,
                               client.slot == room.run_host_slot)
        filename = log_filename(room.code, client.slot, client.name)
        self._post_log(client, upload_id, content, filename, redact_log(data))

    def _post_log(self, client: Client, upload_id: str, content: str, filename: str, data: bytes):
        loop = asyncio.get_running_loop()
        self.posts_in_flight += 1
        future = loop.run_in_executor(None, self.discord.post, content, filename, data)

        def finished(fut):
            self.posts_in_flight -= 1
            try:
                ok, why = fut.result()
            except Exception as exc:  # the worker itself failed: never leave the client waiting
                ok, why = False, f"posting failed: {type(exc).__name__}"
            client.log_done = {"u": upload_id, "n": client.log_done.get("n", 0)
                               if client.log_done else 0, "ok": ok, "why": why}
            log.info("desync log from %s %s: %s", client.name,
                     "POSTED" if ok else "NOT posted", why)
            self._logup_reply(client, upload_id, "done", ok=ok, why=why)

        future.add_done_callback(finished)

    def on_ping(self, msg, addr):
        """{"t":"ping","at":clock,"ping":ms,"sample":clock,"h":connection,"port":port,"ln":n,"clk":n}: a
        heartbeat."""
        room, client = self.find_client(msg, addr)
        if client is None:
            # A game that takes itself for one of ours: its connection was gone for too long, or
            # this relay was started again. Until 1.0.35 it got no answer and stood still for its
            # own 30 seconds. It joins again (netCore.lua, rejoin), if `h` is its own. One that is
            # still saying hello says no `h`, nor does a game before dev131.
            theirs = self.rooms.get(str(msg.get("room", "")).upper())
            if msg.get("h"):
                self.send(self.reply_addr(msg, addr), {"t": "gone", "room": msg.get("room", ""), "h": msg["h"]})
            elif theirs is not None and str(msg.get("cid", "")) in theirs.clients:
                # ...and with the answer it knows how good its line is by the time it is in the room
                self.send(self.reply_addr(msg, addr), {"t": "pong", "at": msg.get("at")})
            return
        ping = msg.get("ping")
        if isinstance(ping, (int, float)) and 0 <= ping < 60000:
            stamp = msg.get("sample")
            samples = client.ping_samples
            if type(stamp) is int and ping > 0:
                if not samples or stamp > samples[-1][0]:
                    samples.append((stamp, now(), int(ping)))
                    del samples[:-PING_WINDOW]
                    client.ping_ms = int(ping)
            else:
                # Still answer a legacy heartbeat or a missed measurement,
                # but never qualify on repeated copies of the last good RTT.
                samples.clear()
                client.ping_ms = int(ping)
        if "clk" in msg:
            client.clock = (msg["clk"], now())
        self.is_back(room, client, msg.get("at"))
        self.send(client.push_addr, {"t": "pong", "at": msg.get("at")})
        if type(msg.get("ln")) is int and msg["ln"] != room.lobby_n:
            self.send(client.push_addr, self.lobby(room))  # they missed the last one (push_lobby)

    def on_leave(self, msg, addr):
        """{"t":"leave","h":connection}: said three times, because nobody answers. One that comes
        after they have joined again is of the connection before (find_client)."""
        room, client = self.find_client(msg, addr)
        if client is not None:
            self.drop_client(room, client, "left")

    # ---------------------------------------------------------------- upkeep

    def maybe_shutdown(self):
        """A default (auto-launched) server exits once it holds no rooms; a
        --dedicated server stays up for the next session."""
        if self.rooms:
            return
        if self.dedicated:
            log.info("no rooms remain; dedicated server staying up for the next session")
        else:
            log.info("no rooms remain — shutting down")
            self.shutdown = True

    def end_sim_run(self, room: Room):
        """Tell a room's simulation server that the run it is running is over.

        A player's game finds out for itself (it died, or it ended its adventure);
        the simulation server has no spelunker to find out with, so it would go on
        simulating a world nobody is in, holding its run open for the next start."""
        room.sim_in_run = False
        room.sim_finish_until = 0.0
        room.back = None
        if room.sim is not None:
            self.sequence_event(room, origin_slot=0, kind="run_over", payload={})

    def sim_run_ending(self, room: Room):
        """Every player has ended the run (the room has reopened). The simulation
        server running it gets SIM_FINISH_S to finish it in its own world first:
        it simulates only from the players' inputs, so it can be a moment behind
        them, and its party's death -- which takes it to the death screen a Quick
        Restart starts from -- is still a few frames away. Told at once, as until
        1.0.16, it ended its run short of that, and then went to the camp. Its own
        game ending the run (on_endrun, on_at) settles this sooner; tick() ends it
        once the time is up."""
        if room.sim is None:
            return
        if room.sim_in_run:
            room.sim_finish_until = now() + SIM_FINISH_S
        else:
            self.end_sim_run(room)  # not running it (or already done): harmless

    def sim_upkeep(self, room: Room):
        """Every tick: a simulation server that has not finished the run that ended
        in SIM_FINISH_S is told it is over, and a run start waiting for it goes
        once it is there or its time is up."""
        if room.sim_finish_until and now() >= room.sim_finish_until:
            room.sim_finish_until = 0.0
            if room.sim_in_run and not room.started:
                log.info("room %s: the simulation server has not finished the run in %.0f s:"
                         " telling it the run is over", room.code, SIM_FINISH_S)
                self.end_sim_run(room)
        self.release_held_start(room)

    def drop_client(self, room: Room, client: Client, why: str, coming: bool = False,
                    silent: bool = False):
        """Somebody is gone from the room. It stays for whoever is left in it, and so does their
        run: every player's game simulates the whole world, and the host's roles pass on
        (Room.host, promote_run_host). Until 1.0.35 a private room closed with its host, so a
        crash of one game ended the run for all.

        The simulation server is no exception, and it is still its room while it is away: it
        comes back (dev125). `silent`: they may come back, too. `coming`: they are about to."""
        in_run = client in room.in_run()
        room.clients.pop(client.client_id, None)
        if (silent or coming) and not client.sim:
            room.places[client.client_id] = (client.slot, now())
            room.ranks[client.client_id] = client.nth
            if len(room.ranks) > RANKS_KEPT:
                del room.ranks[max(room.ranks, key=room.ranks.get)]
        log.info("room %s: %s (slot %d) %s", room.code, client.name, client.slot, why)
        if client.inputs and not client.sim:
            # the server may still be simulating frames this player played (on_fill),
            # until the next run start
            room.departed_inputs[client.slot] = client.inputs
        if not room.clients and not coming:
            self.close_room(room)
            log.info("room %s closed (empty)", room.code)
            self.maybe_shutdown()
            return
        if room.sim is not None and not room.players():
            # The last player left a simulation server's room. The room stays open
            # for the next ones, as a lobby, and the server stops its run -- at once:
            # nobody is left to start the next one from where it is.
            room.held_start = None
            if room.started:
                room.started = False
                room.seed = None
                room.last_restart_at = 0.0
                log.info("room %s: the last player left, lobby reopened", room.code)
                self.end_sim_run(room)
            elif room.sim_in_run:
                self.end_sim_run(room)  # it was still finishing the last one
            self.push_lobby(room)
            return
        if client.sim:
            room.sim_in_run = False
            room.sim_finish_until = 0.0
            room.back = None
        # The run host left: hand the role to the lowest slot still playing. Without
        # this the room kept pointing at a slot that had gone, and whoever got that
        # slot next was taken for the world host.
        if client.slot == room.run_host_slot:
            promoted = room.promote_run_host()
            log.info("room %s: run host slot %d left -> promoted slot %d",
                     room.code, client.slot, promoted)
        # Hand the survivors the leaver's last relayed input tail so they can converge on
        # identical inputs for this slot before standing it still. Somebody who only waited in
        # the camp is not missed in the run (and their slot may be that of one who has left it:
        # a second word about it, without any input, would move the frame that one is gone from).
        if in_run or client.sim:
            self.sequence_event(room, origin_slot=0, kind="player_left",
                                payload={"slot": client.slot, "name": client.name,
                                         "last": client.last_input})
        if room.started and not any(not c.sim for c in room.in_run()):
            # the others wait in the camp: with nobody in the run there was no way out of it
            self.reopen(room, "nobody is left in the run")
        self.push_lobby(room)
        # a run start waiting for the server goes without it, now that it has gone
        self.release_held_start(room)

    async def tick(self):
        forgot = now()
        while not self.shutdown and not self.stopping:
            await asyncio.sleep(TICK_INTERVAL_S)
            t = now()
            self.feel_own_port(t)
            if t - self.alive_at >= self.alive_every:
                self.alive_at = t
                tell_systemd("WATCHDOG=1\nSTATUS=" + self.who_is_there())
            if t - forgot >= FORGET_S:
                forgot = t
                self.gate.forget(t)
            if t - self.counted_since >= STATISTICS_S:
                self.statistics()
            for room in list(self.rooms.values()):
                # One room's upkeep failing is that room's trouble. Uncaught, it ended
                # tick(), and with it the process: every room on the relay gone.
                try:
                    self.tick_room(room)
                except Exception:
                    log.exception("room %s: its upkeep failed (the relay carries on)", room.code)
        # A log that finished arriving is posted on a worker thread; closing now
        # would throw it away with the process.
        deadline = now() + LOG_SHUTDOWN_WAIT_S
        while self.posts_in_flight > 0 and now() < deadline:
            await asyncio.sleep(0.2)
        log.info("server stopped")

    def stop(self, why: str):
        """The system wants us to end: an update, or the machine goes off. The rooms are nowhere but here, so
        whoever plays now is out as soon as another relay says that it does not know them."""
        log.info("told to stop (%s): %s", why, self.who_is_there())
        self.stopping = True

    def who_is_there(self) -> str:
        """For whoever runs this relay: would anybody notice if it was started again now?"""
        if not self.rooms:
            return "nobody is playing"
        players = sum(len(room.players()) for room in self.rooms.values())
        playing = sum(sum(not c.sim for c in room.in_run()) for room in self.rooms.values() if room.started)
        return (f"{len(self.rooms)} room{'s' * (len(self.rooms) != 1)} with {players} player{'s' * (players != 1)},"
                f" {playing or 'none'} of them in a run")

    def statistics(self):
        """How much there was to do since the last time, if there was anything."""
        n, t, cpu = self.count, now(), time.process_time()
        if n["in"]:
            took = max(1.0, t - self.counted_since)
            log.info("in the last %.0f minutes: %d datagrams in (%.1f MB), %d out (%.1f MB), %d refused%s, %d faults, "
                     "%.0f %% of a core. What comes waits %.0f ms. Now: %d rooms with %d players", took / 60, n["in"],
                     n["bytes in"] / 1e6, n["out"], n["bytes out"] / 1e6, n["refused"],
                     "".join(f", {k} x {why}" for why, k in self.refusals.most_common(6)).replace(",", ":", 1), n["failed"],
                     100 * (cpu - self.cpu) / took, self.lag * 1000, len(self.rooms),
                     sum(len(room.players()) for room in self.rooms.values()))
        self.count.clear()
        self.refusals.clear()
        self.counted_since, self.cpu = t, cpu

    @staticmethod
    def hears_nothing(room: Room, client: Client) -> bool:
        """Every tick: has this player's game taken nothing of what was said to it for so long, although it is heard itself?
        Such a line, open one way only, kept the others waiting for whoever had the room until that game gave up on
        us by itself, more than half a minute later (dev133). If it is so with every game, it is our own line, and the first
        of them that hears something again is only the first. A game from before dev133 has its time as before."""
        t = now()
        if (client.sim or not client.says_loads or client.acked_up_to >= room.event_seq
                or t - client.last_seen > PLAYER_QUIET_S):
            client.deaf_since = None
        elif client.deaf_since is None:
            client.deaf_since = t
        return (client.deaf_since is not None and t - client.deaf_since > CLIENT_TIMEOUT_S
                and any(t - c.last_seen <= PLAYER_QUIET_S and t - (c.deaf_since or t) < CLIENT_TIMEOUT_S / 2
                        and t - c.hears_since > PLAYER_QUIET_S for c in room.players() if c is not client))

    def tick_room(self, room: Room):
        """One room's share of a tick: timeouts, the simulation server, resends."""
        heard = any(now() - c.last_seen <= PLAYER_QUIET_S for c in room.players())
        if heard and not room.heard:
            room.heard_since = now()
            room.unheard.append((room.heard_until, room.heard_since))
        elif room.heard and not heard:
            room.heard_until = max((c.last_seen for c in room.players()), default=now())
        room.heard = heard
        # Who waits for whoever is silent: who plays, and who has died and is told to "wait" until it is known if the run is over (on_endrun).
        there = [c for c in room.players() if now() - c.last_seen <= PLAYER_QUIET_S
                 and (not c.left_run or c.died is not None and self.goes_on(room, *c.died) == "wait")]
        for client in list(room.clients.values()):
            # a client actively in the run streams inputs constantly, so a
            # brief silence means it's gone — drop it fast so the others
            # don't freeze. Soft-leavers / lobby clients only heartbeat, so
            # they keep the long timeout. So does a simulation server: nobody
            # waits for it beyond sim_silence.
            playing = room.started and not client.left_run and not client.sim
            timeout = RUN_TIMEOUT_S if playing else CLIENT_TIMEOUT_S
            if now() < client.loading_until:
                # it warned us it was going quiet to load a screen. (Whom this relay has given up on at a door is still at that floor. With a
                # new connection they would try as often again, and nobody waits for them but for the word of whoever has the room.)
                there_still = client.last_seen <= client.turned_away and client is not room.host()
                timeout = max(timeout, LOADING_GRACE_S if there_still or not self.outside(room, client) else self.patience(room, client))
            if not heard and not client.sim and client.answered:
                timeout = max(timeout, EVERYBODY_SILENT_S)
            if not playing or client in there or not there or client.joining is not None:
                client.alone_since = None  # (nobody stands still for who is still on their way in)
            elif client.alone_since is None:
                client.alone_since = now()
            since = client.last_seen if client.sim else max(client.last_seen, room.heard_since)
            if not client.sim and not client.says_loads:
                since = max(since, room.began_at)  # (it may have been loading the camp as the run began)
            if (now() - since > timeout
                    or client.alone_since is not None and now() - client.alone_since > self.patience(room, client)):
                why = f"timed out after {now() - client.last_seen:.0f} s"
                if client.loading_since is not None:
                    what, known = "load of the camp" if client.loads_camp else "load", self.longest(client)
                    why += (f", in the first {what} that this relay saw of that machine" if known is None
                            else f", in a {what}. The longest before took it {known:.0f} s")
                self.drop_client(room, client, why, silent=True)
            elif self.hears_nothing(room, client):
                self.drop_client(room, client, "is heard and hears nothing of what is said to it", silent=True)
            # an upload that stopped arriving holds up to 4 MB: let it go
            upload = client.log_upload
            if upload is not None and now() - upload["last"] > LOG_UPLOAD_IDLE_S:
                client.log_upload = None
        if len(room.event_log) > EVENTS_BEHIND or room.event_bytes > EVENT_BYTES_BEHIND:
            furthest = min(room.clients.values(), key=lambda c: c.acked_up_to)
            self.drop_client(room, furthest, f"has taken none of the last {len(room.event_log)} events", silent=True)
        if room.referee is not None and (not room.started or room.code not in self.rooms):
            self.end_referee(room)
        if room.code in self.rooms:
            self.sim_silence(room)
            self.sim_upkeep(room)
            self.sim_return(room)
            self.joins_upkeep(room)
        self.flush_events(room)

    def new_room_code(self) -> str:
        while True:
            code = "".join(secrets.choice(string.ascii_uppercase) for _ in range(4))
            if code not in self.rooms:
                return code


# The relay's own log, next to this script, kept to a few MB. Until 1.0.18 the console
# was the only record, and room XWKS's relay left none of what it saw when its run
# ended.
RELAY_LOG = "relay_log.txt"
RELAY_LOG_BYTES = 2_000_000
RELAY_LOG_KEEP = 2
RELAY_LOG_KEEP_DEDICATED = 14  # a relay for everybody has many rooms in there: 30 MB of them


def relay_log_handler(directory: str, keep: int = RELAY_LOG_KEEP) -> logging.Handler | None:
    """A handler writing the relay's log to RELAY_LOG in `directory`, or None if the
    file cannot be opened there (the relay runs on without it)."""
    path = os.path.join(directory, RELAY_LOG)
    try:
        handler = logging.handlers.RotatingFileHandler(
            path, maxBytes=RELAY_LOG_BYTES, backupCount=keep, encoding="utf-8")
    except OSError as exc:
        log.warning("no relay log file at %s: %s", path, exc)
        return None
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    return handler


def tell_systemd(words: str):
    """To the systemd that has started us, if one has (Type=notify in modded-online.service). It shows what comes after
    STATUS=, and starts us again if nothing comes for too long."""
    where = os.environ.get("NOTIFY_SOCKET", "")
    if not where or not hasattr(socket, "AF_UNIX"):
        return
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.setblocking(False)
            sock.sendto(words.encode("utf-8"), "\0" + where[1:] if where[0] == "@" else where)
    except OSError as exc:
        log.debug("systemd did not hear %r: %s", words, exc)


def ipv6_socket(port: int) -> socket.socket:
    """For IPv6 alone. On Linux one on "::" is for IPv4 as well unless it says so, and that port is taken: until
    1.0.36 a relay on Linux never had this one."""
    sock = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(getattr(socket, "IPPROTO_IPV6", 41), socket.IPV6_V6ONLY, 1)
        sock.setblocking(False)
        sock.bind(("::", port))
    except OSError:
        sock.close()
        raise
    return sock


def relay_loop_factory():
    """The event loop the relay runs on: None for asyncio's default.

    On Windows, a selector loop rather than the default proactor. Windows hands an
    ICMP "port unreachable" -- this relay sending to a port on its own machine that
    has just closed, like a crashed simulation server's game -- back to the relay's
    socket as a ConnectionResetError on its next receive. The proactor's datagram
    transport stopped receiving for good on that error, until a fix in a recent
    Python: the relay went on sending, heard nothing, and timed every client out.
    Room XWKS lost its run that way, six seconds after its world host's game stopped
    on a floor load. A selector loop reports the error and goes on receiving.
    """
    if sys.platform == "win32":
        return asyncio.SelectorEventLoop
    return None


def run() -> int:
    """Start the relay on the loop relay_loop_factory picks. Returns what the process ends with."""
    factory = relay_loop_factory()
    if factory is None:
        return asyncio.run(main())
    if sys.version_info >= (3, 12):
        return asyncio.run(main(), loop_factory=factory)
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    return asyncio.run(main())


async def main() -> int:
    parser = argparse.ArgumentParser(description="Modded Online server for Spelunky 2 script mods")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--dedicated", action="store_true",
                        help="stay running across sessions (don't exit when the host leaves) — "
                             "use this when running the server on its own machine")
    parser.add_argument("--referee", choices=REFEREE_MODES, default="repair",
                        help="what to do where the games of a room differ and no simulation server's game"
                             " decides it: 'repair' (the default) has them go by the one that is right, and put"
                             " each other right. 'decide' leaves out what one game needs another's help for."
                             " 'log' only writes down which one is right, 'off' does not look")
    parser.add_argument("--max-rooms", type=int, default=intake.Limits.rooms, metavar="N",
                        help=f"so many rooms at the same time ({intake.Limits.rooms})")
    parser.add_argument("--trust", action="append", default=[], metavar="ADDRESS",
                        help="an IP address that may open as many rooms, have as many players and send as much as it"
                             " likes: your own, for a load test. Can be given more than once")
    parser.add_argument("--log-folder", metavar="FOLDER", default=os.path.dirname(os.path.abspath(__file__)),
                        help=f"where {RELAY_LOG} goes (the folder that server.py is in)")
    parser.add_argument("--log-addresses", action="store_true",
                        help="write the players' IP addresses into the log. Without it there is a mark for each"
                             " that says which lines belong together, and not where they are from")
    args = parser.parse_args()

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")

    consoles = list(logging.getLogger().handlers)

    loop = asyncio.get_running_loop()
    discord = DiscordForwarder.from_environment(os.path.dirname(os.path.abspath(__file__)))
    protocol = ModdedOnlineServer(dedicated=args.dedicated, discord=discord, referee=args.referee,
                                  limits=intake.Limits(rooms=args.max_rooms), trusted=args.trust,
                                  log_addresses=args.log_addresses)
    try:
        transport4, _ = await loop.create_datagram_endpoint(
            lambda: protocol, local_addr=(args.host, args.port))
    except OSError as exc:
        # the game auto-launches this script on "Host new game"; a second
        # launch while a server is already running is a harmless no-op
        taken = exc.errno == errno.EADDRINUSE
        if taken:
            log.info("port %d is already in use — server already running, exiting", args.port)
        else:
            log.error("cannot listen on %s:%d: %s", args.host, args.port, exc)
        await asyncio.sleep(3)
        return 0 if taken and not args.dedicated else 1  # (a service that cannot do its work has failed)
    # the file only once this one is the relay: a second launch leaves it to the first
    handler = relay_log_handler(args.log_folder, RELAY_LOG_KEEP_DEDICATED if args.dedicated else RELAY_LOG_KEEP)
    if handler is not None:
        logging.getLogger().addHandler(handler)
    log.info("relay %s on Python %s (%s), event loop %s%s", SERVER_VERSION,
             sys.version.split()[0], sys.platform, type(loop).__name__,
             "" if handler is None else ", logging to " + RELAY_LOG)
    if discord.problem:
        log.warning("Discord: %s", discord.problem)
    log.info("desync logs from players who opted in: %s", discord.describe())
    if referees is None:
        log.warning("referee.py is missing next to server.py: this relay compares nothing. Copy the"
                    " whole server folder, not server.py alone.")
    else:
        log.info("the referee: %s (--referee %s)", {
            "off": "off", "log": "compares the players' games and writes down what it finds",
            "decide": "compares the players' games, and they go by it where no simulation server's game decides",
            "repair": "compares the players' games. Where no simulation server's game decides, they go by it"
                      " and put each other right",
        }[protocol.referee_mode], protocol.referee_mode)
    log.info("Modded Online server listening on %s:%d (IPv4, protocol v%d)%s, up to %d rooms",
             args.host, args.port, PROTOCOL_VERSION,
             " [dedicated: stays up across sessions]" if args.dedicated else "", args.max_rooms)
    transport6 = None
    if args.host == "0.0.0.0":  # also listen on IPv6 for CGNAT-friendly hosting
        try:
            transport6, _ = await loop.create_datagram_endpoint(lambda: protocol, sock=ipv6_socket(args.port))
            log.info("Modded Online server listening on [::]:%d (IPv6)", args.port)
        except OSError as exc:
            log.warning("IPv6 listener unavailable: %s", exc)
    for name in ("SIGTERM", "SIGINT"):
        with contextlib.suppress(NotImplementedError):  # (Windows has none of this, and ends us by itself)
            loop.add_signal_handler(getattr(signal, name), protocol.stop, name)
    if handler is not None and os.environ.get("NOTIFY_SOCKET"):
        # What a service says there goes into the system's journal, which is kept for longer than our own log. The
        # players' names are no business of that one. It gets how we started, and what goes wrong
        for console in consoles:
            console.setLevel(logging.WARNING)
    tell_systemd("READY=1\nSTATUS=" + protocol.who_is_there())
    try:
        await protocol.tick()
    finally:
        transport4.close()
        if transport6 is not None:
            transport6.close()
    if protocol.posts_in_flight:  # tick() has waited long enough. Python would wait for these threads until they give up
        logging.shutdown()
        os._exit(0)
    return 0


if __name__ == "__main__":
    sys.exit(run())
