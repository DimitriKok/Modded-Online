"""A floor is built from more than the run's seed: from the pet in the options of a game, and with some
mods from how far a player's save has got. Every game in a run builds from one player's (dev131,
src/house.lua, and `house` in server/server.py).

Room VOYY, dev77: a run began one second after the last one had ended. The host's game had the
hamster, the other one its own dog, and the very first floor differed. In an earlier capture one player
met Mama Tunnel behind 1-4 and the other walked straight through: 34 stalls and two different 2-1. Until
dev131 the host's game sent its own around every two seconds, and whatever began sooner than
that was built from two players' values.

The dangerous half is giving them back. `savegame` is what the game writes into savegame.sav: a value
left standing in there ends up in somebody else's file.

Run:  python -m pytest tests/test_house.py -q
"""

from __future__ import annotations

import pathlib

import lupa
import pytest

import test_relay_decides as decides
import test_relay_joins as joins
import test_server_return as back
from player_rooms import Bench
from test_joins import alike, comes_in, goes_on, opened, party, walks
from test_player_comes_back import DOWN
from test_referee_relay import moves, ready
from test_sim_server import addr, client, hello, send_from

PACK = pathlib.Path(__file__).resolve().parent.parent
HOUSE = (PACK / "src" / "house.lua").read_text(encoding="utf-8")
EVENT_SYNC = (PACK / "src" / "eventSync.lua").read_text(encoding="utf-8")


# ------------------------------------------------------------------ one game by itself


ENV = """
FADE, ON, GAME_SETTING = { NONE = 0, OUT = 1 }, { GUIFRAME = 104 }, { PET_STYLE = 20 }
SCREEN = { MENU = 4, CAMP = 11, LEVEL = 12, TRANSITION = 13, DEATH = 14, SPACESHIP = 15, WIN = 16 }
pet, stored, loading, clock, inRun = 1, { shortcuts = 4, characters = 19 }, 0, 0, true
goesTo = SCREEN.LEVEL
writes, lines = {}, {}
savegame = setmetatable({}, { __index = function(_, k) return stored[k] end,
    __newindex = function(_, k, v) writes[#writes + 1] = k; stored[k] = v end })
function get_setting(k) return k == GAME_SETTING.PET_STYLE and pet or nil end
function set_setting(k, v) writes[#writes + 1] = "pet"; pet = v; return true end
function get_local_state() return { loading = loading, screen_next = goesTo } end
function get_ms() return clock end
function SafeCall(_, f) f() end
function set_callback(f, on) if on == ON.GUIFRAME then guiframe = f end end
Network = { isInRun = function() return inRun end }
DesyncLog = { event = function(fmt, ...) lines[#lines + 1] = fmt:format(...) end }
"""
OURS, THEIRS = [1, 4, 19], [2, 7, 99]


class Alone:
    def __init__(self, before=""):
        self.rt = lupa.LuaRuntime(unpack_returned_tuples=True)
        self.rt.execute(ENV + before)
        self.rt.execute(HOUSE)

    def __call__(self, lua):
        self.rt.execute(lua)
        return self

    def take(self, values):
        self.rt.eval("function(t) House.take(t) end")(self.rt.table_from(values) if isinstance(values, list) else values)
        return self

    def frame(self, loading=0, ms=16):
        return self(f"loading, clock = {loading}, clock + {ms}; guiframe()")

    @property
    def there(self):
        """What the engine and a mod find just now."""
        return [self.rt.eval(v) for v in ("pet", "stored.shortcuts", "stored.characters")]

    @property
    def own(self):
        return list(self.rt.eval("House.own()").values())

    @property
    def writes(self):
        return list(self.rt.eval("writes").values())


def test_the_pet_stays_for_the_run_and_the_save_only_across_a_load():
    g = Alone().take(THEIRS)
    assert g.there == [2, 4, 19]
    for _ in range(3):  # floor after floor
        g("House.hold(true)")
        assert g.there == THEIRS
        g.frame(loading=1)("House.hold()").frame(loading=1)
        assert g.there == THEIRS, "until the screen has settled: a mod looks there in POST_LOAD_SCREEN, too"
        g.frame()
        assert g.there == [2, 4, 19]
    g("inRun = false").frame()
    assert g.there == OURS


@pytest.mark.parametrize("to, whose", [("LEVEL", THEIRS), ("TRANSITION", THEIRS), ("DEATH", [2, 4, 19]), ("CAMP", [2, 4, 19]),
                                       ("MENU", [2, 4, 19]), ("SPACESHIP", [2, 4, 19]), ("WIN", [2, 4, 19])])
def test_only_what_has_to_be_the_same_everywhere_is_loaded_with_it(to, whose):
    """The ends of a run are where a game is likely to write its file."""
    g = Alone().take(THEIRS)(f"goesTo = SCREEN.{to}; House.hold(true); House.hold()")
    assert g.there == whose
    assert g.frame().there == [2, 4, 19]


def test_a_pet_chosen_in_the_options_during_a_run():
    """It is this player's from then on. The run's comes back with the next floor."""
    g = Alone().take(THEIRS)("House.hold(true)").frame()
    assert g.own[0] == 1
    g("pet = 0")
    assert g.own[0] == 0
    g("House.hold(true)").frame()
    assert g.there[0] == 2 and g.own[0] == 0
    g.take([3, 7, 99])("House.hold(true)").frame()
    assert g.there[0] == 3 and g.own[0] == 0, "another player's count from here on"
    assert g("House.over()").there[0] == 0 == g.own[0]
    g.take(THEIRS)("pet = 3; House.over()")
    assert g.there[0] == 3 == g.own[0], "chosen on the last floor"


def test_what_a_game_says_is_its_own_players_whatever_is_in_force():
    g = Alone()
    assert g.own == OURS
    g.take(THEIRS)("House.hold(true)")
    assert g.there == THEIRS and g.own == OURS
    assert [g.rt.eval(f"House.parked('{name}')") for name in ("shortcuts", "characters", "players")] == [4, 19, None]
    g.frame()
    assert g.own == OURS and g.rt.eval("House.parked('shortcuts')") is None


def test_a_load_that_never_ends_does_not_keep_it():
    g = Alone().take(THEIRS)("House.hold(true)").frame(loading=1, ms=4900)
    assert g.there == THEIRS
    g.frame(loading=1, ms=200)
    assert g.there == [2, 4, 19]


def test_asked_twice_it_does_not_take_the_runs_for_ours():
    """Both hooks of one load, and a load that begins before the one before it has settled."""
    g = Alone().take(THEIRS)("House.hold(true); House.hold(); House.hold(true); House.hold()")
    assert g.there == THEIRS and g.own == OURS
    assert g.frame().there == [2, 4, 19]


def test_a_floor_without_the_first_of_the_two_hooks():
    g = Alone().take(THEIRS)("House.hold()")
    assert g.there == THEIRS and g.frame().there == [2, 4, 19]


def test_what_is_the_same_anyway_is_never_written():
    g = Alone().take(OURS)("House.hold(true); House.hold()").frame()("House.over()")
    assert g.writes == [] and g.there == OURS
    g = Alone().take([1, 4, 99])("House.hold(true)").frame()("House.over()")
    assert g.writes == ["characters"] * 2


def test_what_nobody_could_read_is_left_alone():
    g = Alone().take([-1, -1, 99])("House.hold(true)")
    assert g.there == [1, 4, 99]
    g = Alone("savegame, get_setting = nil, function() error('no such setting') end")
    assert g.own == [-1, -1, -1]
    g.take(THEIRS)("House.hold(true)").frame()("House.over()")
    assert g.writes == []


@pytest.mark.parametrize("nonsense", [None, 7, "2 7 99", [], [2, 7], [2, 7, "x"], [2.5, 7, 99], [-2, 7, 99], [256, 7, 99],
                                      [2, 256, 99], [2, 7, 2**32], [2, [7], 99], [False, 7, 99]])
def test_nonsense_is_not_taken(nonsense):
    g = Alone().take([3, 5, 21])
    if isinstance(nonsense, list):
        nonsense = [g.rt.table_from(v) if isinstance(v, list) else v for v in nonsense]
    g.take(nonsense)("House.hold(true)")
    assert g.there == [3, 5, 21]


def test_somebody_elses_from_one_door_on():
    g = Alone()
    assert g.rt.eval("House.counts()") is None
    g.take(THEIRS)("House.hold(true)").take([3, 5, 21])
    assert list(g.rt.eval("House.counts()").values()) == [3, 5, 21], "for who comes in here"
    assert g.there == [3, 4, 19], "what is ours is back before anything new is set aside"
    g("House.hold(true)")
    assert g.there == [3, 5, 21] and g.own == OURS
    assert g("House.over()").there == OURS
    assert len(list(g.rt.eval("lines").values())) == 2


def test_the_same_again_at_every_door_is_one_line():
    g = Alone()
    for _ in range(5):
        g.take(THEIRS)
    assert list(g.rt.eval("lines").values()) == [
        "HOUSE: floors are built with pet, shortcuts and characters 2 7 99 (our own: 1 4 19)"]


@pytest.mark.parametrize("how", ["House.over()", "inRun = false; guiframe()"])
def test_a_run_that_ends_in_the_middle_of_a_load(how):
    g = Alone().take(THEIRS)("House.hold(true); loading = 1")(how)
    assert g.there == OURS
    g("inRun = true; House.hold(true)")
    assert g.there == OURS, "nor does the next one begin with it"


def test_what_a_player_earns_in_a_run_is_theirs():
    """A mod gives a shortcut on the settled transition. What it writes while loading is not kept."""
    g = Alone().take(THEIRS)("House.hold(true); savegame.shortcuts = 8").frame()
    assert g.there == [2, 4, 19]
    g("savegame.shortcuts = savegame.shortcuts + 1")
    assert g.own == [1, 5, 19]
    g("House.hold(true)")
    assert g.there == THEIRS and g.frame().there == [2, 5, 19]


@pytest.mark.parametrize("ms", [0, 120, 240])
def test_a_floor_that_everybody_is_sent_to_is_built_from_the_same(monkeypatch, ms):
    """The room's host has left on the floor before. One game hears at one go where the door leads, from
    whose pet and save on, and that everybody loads another floor. It went straight there."""
    room = opened(monkeypatch, 3)
    room.floor(3)
    room.leaves(room.players[0])
    room.run(1)
    two = room.players[1:3]
    rule = room.bend(("floor_go", "floor_warp", "tready", "player_left"), [], way="down", port=two[1].port)
    room.until(lambda: any(p.kind == "floor_warp" for p in room.wire), 60)
    room.run(ms / 1000)
    room.rules.remove(rule)
    room.until(lambda: all(g.at[0] >= 11 and g.at[1] > 30 for g in two), 40)
    built = [tuple(g.rt.eval("builtFrom").values()) for g in two]
    assert built[0] == built[1]
    assert not room.said("still came out differently")


def test_the_hooks_that_hold_it():
    """A transition is a screen of its own, and Mama Tunnel stands there: before the way out of
    everything that is no level. And before anything is generated."""
    hook = EVENT_SYNC[EVENT_SYNC.index("local function onPreLoadScreen()"):]
    assert hook.index("House.hold(true)") < hook.index("screen_next ~= SCREEN.LEVEL")
    hook = EVENT_SYNC[EVENT_SYNC.index("local function onPreLevelGeneration()"):]
    assert hook.index("House.hold()") < hook.index("screen_next ~= SCREEN.LEVEL")


# --------------------------------------------------------------------------- the relay


HOUSES = {n: [n, 2 * n, 16 * n] for n in range(1, 9)}


@pytest.fixture
def each_says(monkeypatch):
    """Every game says its own when it is ready, by the number in its id."""
    kept = back.srv.ModdedOnlineServer.on_ready

    def on_ready(self, msg, at):
        return kept(self, {"house": HOUSES[int(msg["cid"][1:])], **msg}, at)
    monkeypatch.setattr(back.srv.ModdedOnlineServer, "on_ready", on_ready)


def starts(server, room, cid="p1"):
    return server.got(client(room, cid), "run_start")


def again(server, room, cid="p1"):
    """The run is started again. What everybody is told of it."""
    server.later(room, 5)
    server.sent.clear()
    send_from(server, room, cid, {"t": "restart"})
    said = {str(p) for c in room.in_run() for p in starts(server, room, c.client_id)}
    assert len(said) == 1
    return starts(server, room, cid)[-1]


def goes(server, room, cid, how="leave"):
    if how == "crash":
        server.later(room, 16, quiet=(cid,))
    else:
        send_from(server, room, cid, {"t": how})


@pytest.mark.parametrize("sent, taken", [([1, 4, 19], [1, 4, 19]), ([-1, -1, -1], [-1, -1, -1]), ([255, 255, 2**32 - 1],) * 2,
                                         *((v, None) for v in (None, 7, "x", {}, [], [1, 2], [1, 2, 3, 4], [-2, 0, 0], [256, 0, 0],
                                                               [0, 256, 0], [0, 0, 2**32], [1.0, 2, 3], [True, 2, 3],
                                                               ["1", 2, 3], [None, 2, 3], [[1], 2, 3]))])
def test_what_a_game_may_say(sent, taken):
    assert back.srv.ModdedOnlineServer.read_house(sent) == taken


def test_a_run_starts_with_the_hosts(monkeypatch, each_says):
    server, room = decides.alone(monkeypatch, players=3)
    assert again(server, room)["house"] == HOUSES[1]
    # the last word of a game counts, and a wrong one changes nothing
    send_from(server, room, "p1", {"t": "ready", "ready": True, "house": [9, 9, 9]})
    send_from(server, room, "p1", {"t": "ready", "ready": True, "house": [9, 9]})
    assert again(server, room)["house"] == [9, 9, 9]


def test_or_with_the_first_ones_of_those_who_play(monkeypatch, each_says):
    """The host's game was started again, and they are not ready yet."""
    server, room = decides.alone(monkeypatch, players=3)
    goes(server, room, "p1", "crash")
    come(server, room, 1, h="p1b-1")
    start = again(server, room, "p2")
    assert room.host() is client(room, "p1") and client(room, "p1") not in room.in_run()
    assert start["host"] == 2 and start["house"] == HOUSES[2]


def test_who_starts_the_run_says_it_once_more(monkeypatch):
    """They may have pressed READY an hour ago."""
    server = back.Relay(monkeypatch)
    server.on_create(hello("create", "p1", 201, **decides.CAPS), addr(201))
    room = next(iter(server.rooms.values()))
    server.on_join(hello("join", "p2", 202, room=room.code, **decides.CAPS), addr(202))
    for cid in ("p1", "p2"):
        send_from(server, room, cid, {"t": "ready", "ready": True, "house": [1, 1, 1]})
    send_from(server, room, "p1", {"t": "start", "house": [1, 5, 1]})
    assert [starts(server, room, cid)[-1]["house"] for cid in ("p1", "p2")] == [[1, 5, 1]] * 2


def test_games_that_say_nothing_of_it(monkeypatch):
    server, room = decides.alone(monkeypatch)
    assert "house" not in again(server, room)
    for cid in ("p1", "p2"):
        moves(server, room, cid, 2, 5)
        ready(server, room, cid)
    assert ["house" in p for p in server.got(client(room, "p2"), "floor_go")] == [False]


def at_the_door(server, room, says, s=2, **more):
    """Everybody is done with this transition. What the relay says of the door, the same to all."""
    server.sent.clear()
    cids = sorted(says)
    for cid in cids:
        moves(server, room, cid, s, 5)
    for cid in cids:
        ready(server, room, cid, s=s, house=says[cid], **more)
    doors = [server.got(client(room, cid), "floor_go") for cid in cids]
    assert all(d == doors[0] and len(d) == 1 for d in doors), doors
    assert not any("house" in p for cid in cids for p in server.got(client(room, cid), "tready")), "that is the relay's to know"
    return doors[0][0]


def test_every_door_says_which_count_from_there_on(monkeypatch, each_says):
    server, room = decides.alone(monkeypatch, players=3)
    says = {"p1": [1, 3, 16], "p2": HOUSES[2], "p3": HOUSES[3]}
    assert at_the_door(server, room, says)["house"] == [1, 3, 16]
    # the host goes, and what counts changes with the next door
    for cid in says:
        moves(server, room, cid, 3, 60)
    goes(server, room, "p1")
    assert at_the_door(server, room, {"p2": [2, 5, 32], "p3": HOUSES[3]}, s=4)["house"] == [2, 5, 32]


def test_also_a_door_that_leads_to_no_level(monkeypatch, each_says):
    server, room = decides.alone(monkeypatch)
    monkeypatch.setattr(server, "ask_referee", lambda *a: None)
    door = at_the_door(server, room, {"p1": HOUSES[1], "p2": HOUSES[2]})
    assert door == {"e": room.input_epoch, "s": 2, "skip": 1, "house": HOUSES[1]}


def test_who_comes_in_gets_what_counts_with_the_run(monkeypatch, each_says):
    """From the world host's game, and as they are on it at that load: a player who is alone in the run
    goes through a door without a word to the relay."""
    server, room, new = joins.let_in(monkeypatch)
    joins.sends_the_run(server, room, "p1", joins.the_run(house=[1, 3]))
    joins.sends_the_run(server, room, "p1", joins.the_run(house=[1, 3, None]))
    assert joins.got_the_run(server, room, new) is None, "that is no run a game writes"
    joins.sends_the_run(server, room, "p1", joins.the_run(house=[1, 3, 16]))
    assert joins.got_the_run(server, room, new)["house"] == [1, 3, 16]


# ...and with the simulation server's game, which decides the doors itself


def with_the_server(monkeypatch, players=2):
    server, room = back.playing(monkeypatch, players=players)
    for c in room.clients.values():
        moves(server, room, c.client_id, 2, 5)
    server.sent.clear()
    return server, room


def says_done(server, room, cid, s=2, **more):
    back.event(server, room, cid, "tready", {"e": room.input_epoch, "s": s, "k": 1, **more})


def decides_the_door(server, room, s=2, **more):
    back.event(server, room, "sim", "floor_go", {"e": room.input_epoch, "s": s, "k": 1, "skip": 1, **more})


def test_that_game_hears_the_right_ones_alone(monkeypatch, each_says):
    server, room = with_the_server(monkeypatch, players=3)
    for cid, says in (("p3", HOUSES[3]), ("p1", [1, 3, 16]), ("p2", HOUSES[2])):
        says_done(server, room, cid, house=says)
    heard = server.got(client(room, "sim"), "tready")
    assert [p.get("house") for p in heard] == [None, [1, 3, 16], None]
    decides_the_door(server, room, house=[1, 3, 16])
    for cid in ("p1", "p2", "p3"):
        assert server.got(client(room, cid), "floor_go")[0]["house"] == [1, 3, 16]


@pytest.mark.parametrize("bad", [None, "x", [1, 2], [1, 2, 300000000000], [1.5, 2, 3]])
def test_and_is_not_believed_whatever_it_says(monkeypatch, each_says, bad):
    server, room = with_the_server(monkeypatch)
    for cid in ("p1", "p2"):
        says_done(server, room, cid, house=HOUSES[int(cid[1])])
    decides_the_door(server, room, house=bad)
    assert server.got(client(room, "p1"), "floor_go") == []
    decides_the_door(server, room)  # one that says nothing of it is as before
    assert ["house" in p for p in server.got(client(room, "p1"), "floor_go")] == [False]


# ---------------------------------------------------------------------- who the host is


def host_as_they_see_it(server, room):
    lobby = [m for a, m in server.sent if m.get("t") == "lobby"][-1]
    assert lobby["players"][0]["slot"] == room.host().slot, "every client takes the first of the list for the host"
    return room.host().client_id


def in_the_lobby(monkeypatch, players=3):
    server = back.Relay(monkeypatch)
    server.on_create(hello("create", "p1", 201, h="p1a-1", **decides.CAPS), addr(201))
    room = next(iter(server.rooms.values()))
    for n in range(2, players + 1):
        come(server, room, n)
    return server, room


def come(server, room, n, h=None):
    server.on_join(hello("join", f"p{n}", 200 + n, room=room.code, h=h or f"p{n}a-1", **decides.CAPS), addr(200 + n))


@pytest.mark.parametrize("how", ["leave", "crash"])
def test_the_host_is_who_has_been_there_longest(monkeypatch, how):
    """A stranger gets the free place, slot 1. Until dev131 that made them the host at once, and a mod's
    save went over to theirs in the others' games."""
    server, room = in_the_lobby(monkeypatch)
    assert host_as_they_see_it(server, room) == "p1"
    goes(server, room, "p1", how)
    server.later(room, 0 if how == "leave" else back.srv.PLACE_KEPT_S)
    assert host_as_they_see_it(server, room) == "p2"
    come(server, room, 4)
    assert client(room, "p4").slot == 1 and host_as_they_see_it(server, room) == "p2"
    send_from(server, room, "p2", {"t": "leave"})
    assert host_as_they_see_it(server, room) == "p3"
    send_from(server, room, "p3", {"t": "leave"})
    assert host_as_they_see_it(server, room) == "p4"


@pytest.mark.parametrize("seconds", [10, 90, 130, 3600])
def test_a_host_whose_game_crashed_is_it_again_if_they_come_back(monkeypatch, seconds):
    """However long that takes: what everybody plays on is theirs. Until dev132 it was so for two minutes. After that the others were on the
    progress of whoever had the room by then, and what the host reached from there on was lost to them."""
    server, room = in_the_lobby(monkeypatch)
    goes(server, room, "p1", "crash")
    server.later(room, seconds)
    assert host_as_they_see_it(server, room) == "p2"
    come(server, room, 1, h="p1b-1")
    assert client(room, "p1").slot == 1, "nobody has taken their place"
    assert host_as_they_see_it(server, room) == "p1"


def test_also_if_somebody_has_their_place_by_then(monkeypatch):
    server, room = in_the_lobby(monkeypatch, players=4)
    goes(server, room, "p1", "crash")
    come(server, room, 5)  # there is no other place
    assert client(room, "p5").slot == 1
    send_from(server, room, "p2", {"t": "leave"})
    come(server, room, 1, h="p1b-1")
    assert client(room, "p1").slot == 2 and host_as_they_see_it(server, room) == "p1"


def test_they_come_back_in_another_order(monkeypatch):
    server, room = in_the_lobby(monkeypatch)
    goes(server, room, "p1", "crash")
    goes(server, room, "p2", "crash")
    assert host_as_they_see_it(server, room) == "p3"
    for n in (2, 1):
        come(server, room, n, h=f"p{n}b-1")
        assert host_as_they_see_it(server, room) == f"p{n}"


def test_so_many_are_remembered(monkeypatch):
    """In a room that is open for weeks. Whoever came first counts the most."""
    monkeypatch.setattr(back.srv, "RANKS_KEPT", 2)
    server, room = in_the_lobby(monkeypatch, players=4)
    for cid in ("p2", "p3", "p1"):
        goes(server, room, cid, "crash")
    assert room.ranks == {"p1": 1, "p2": 2}
    come(server, room, 3, h="p3b-1")
    assert host_as_they_see_it(server, room) == "p4" and client(room, "p3").nth == 5


@pytest.mark.parametrize("how, seconds, host", [("crash", 10, "p1"), ("crash", 130, "p3"), ("leave", 10, "p3")])
def test_the_room_of_a_simulation_server_and_the_next_people(monkeypatch, how, seconds, host):
    """It stays open when the last player goes. Whoever comes the next evening is somebody else, or it is their first time there again."""
    server = back.Relay(monkeypatch)
    server.on_create(hello("create", "sim", 200, sim=1, **decides.CAPS), addr(200))
    room = next(iter(server.rooms.values()))
    come(server, room, 1), come(server, room, 2)
    goes(server, room, "p1", how)
    send_from(server, room, "p2", {"t": "leave"})
    server.later(room, seconds)
    come(server, room, 3)
    assert host_as_they_see_it(server, room) == "p3"
    come(server, room, 1, h="p1b-1")
    assert host_as_they_see_it(server, room) == host


@pytest.mark.parametrize("who, how, seconds, awaits", [("p1", "crash", 0, True), ("p1", "crash", 90, True), ("p1", "crash", 120, False),
                                                       ("p1", "leave", 0, False), ("p3", "crash", 0, False)])
def test_the_lobby_says_whether_somebody_may_be_back_who_had_the_room(monkeypatch, who, how, seconds, awaits):
    """So long everybody stays on their progress. (And the next host's game counts to two minutes by itself: nothing else may happen then.)"""
    server, room = in_the_lobby(monkeypatch)
    assert server.lobby(room)["awaits"] is False
    goes(server, room, who, how)
    server.later(room, seconds)
    assert server.lobby(room)["awaits"] is awaits
    assert [m for _, m in server.sent if m["t"] == "lobby"][-1]["awaits"] is (how == "crash" and who == "p1"), "as they have heard it last"
    if how == "crash":
        come(server, room, int(who[1]), h=who + "b-1")
        assert server.lobby(room)["awaits"] is False


def test_the_lobby_tells_two_who_had_the_same_slot_apart(monkeypatch):
    """A game sees no more than the last message. Who has just come does not have what is said to everybody."""
    server, room = in_the_lobby(monkeypatch)

    def seen():
        return [(one["slot"], one["n"]) for one in server.lobby(room)["players"]]
    assert seen() == [(1, 1), (2, 2), (3, 3)]
    goes(server, room, "p2")
    come(server, room, 7)
    assert seen() == [(1, 1), (3, 3), (2, 4)]
    come(server, room, 3)       # the answer to that hello was lost
    assert seen() == [(1, 1), (3, 3), (2, 4)]
    goes(server, room, "p1", "crash")
    come(server, room, 1, h="p1b-1")
    assert seen() == [(1, 5), (3, 3), (2, 4)]


def says_progress(server, room, cid, kind, **more):
    """Is it passed on to the others?"""
    c, before = client(room, cid), room.event_seq
    p = {"savedata": {"g": 1, "f": "save.dat", "c": 1, "i": 1, "n": 1, "d": "AAAA"}, "savefields": {"shortcuts": 4}, "saveown": []}[kind]
    p = {**(p or {}), **more} if more else p
    send_from(server, room, cid, {"t": "event", "cseq": c.next_client_seq, "k": kind, "p": p})
    assert [m for a, m in server.sent if a == addr(c.listen_port) and m["t"] == "event_ack"][-1]["cseq"] == c.next_client_seq - 1
    return room.event_seq == before + 1


@pytest.mark.parametrize("kind", ["savedata", "savefields", "saveown"])
def test_only_who_has_the_room_says_what_it_plays_on(monkeypatch, kind):
    """And in a run its world host. A game that has not heard yet that the first player is back would give everybody another progress."""
    server, room = in_the_lobby(monkeypatch)
    assert [says_progress(server, room, cid, kind) for cid in ("p1", "p2", "p3")] == [True, False, False]
    goes(server, room, "p1", "crash")
    assert [says_progress(server, room, cid, kind) for cid in ("p2", "p3")] == [True, False]
    back.relay.start(server, room)
    assert room.started and room.run_host_slot == 2
    come(server, room, 1, h="p1b-1")
    assert [says_progress(server, room, cid, kind) for cid in ("p1", "p2", "p3")] == [True, True, False]
    send_from(server, room, "p2", {"t": "endrun"})
    assert room.run_host_slot == 3
    assert [says_progress(server, room, cid, kind) for cid in ("p1", "p2", "p3")] == [True, False, True]
    send_from(server, room, "p3", {"t": "endrun"})
    assert not room.started
    assert [says_progress(server, room, cid, kind) for cid in ("p1", "p2", "p3")] == [True, False, False]


@pytest.mark.parametrize("kind", ["savedata", "saveown"])
def test_and_each_of_them_only_what_is_theirs_to_say(monkeypatch, kind):
    """Since dev133 a word says whether it is for the run that is on. The world host of that run may think that the room is theirs too, because they
    have not heard yet that the first player is back. So what comes through last is always from whoever has the room at that moment."""
    server, room = in_the_lobby(monkeypatch)

    def heard(**more):
        return [says_progress(server, room, cid, kind, w=1, **more) for cid in ("p1", "p2", "p3")]
    assert heard() == [True, False, False] and heard(r=1) == [False] * 3
    back.relay.start(server, room)
    began = room.input_epoch
    assert room.run_host_slot == 1
    assert heard(e=began) == heard(r=1, e=began) == [True, False, False]
    goes(server, room, "p1", "crash")
    come(server, room, 1, h="p1b-1")
    assert room.run_host_slot == 2 and room.host().slot == 1
    assert heard(e=began) == [True, False, False] and heard(r=1, e=began) == [False, True, False]


@pytest.mark.parametrize("kind", ["savedata", "saveown"])
def test_nor_what_a_run_has_overtaken(monkeypatch, kind):
    """They have said it before they heard that a run begins. In that one everybody gets further, and it is not what the next one is played on. `e` is
    the last run that they had heard of, and whoever has come since that one began does not say it."""
    server, room = in_the_lobby(monkeypatch)
    assert says_progress(server, room, "p1", kind, w=1)
    back.relay.start(server, room)
    first = room.input_epoch
    assert first and not says_progress(server, room, "p1", kind, w=1) and says_progress(server, room, "p1", kind, w=1, e=first)
    send_from(server, room, "p1", {"t": "restart", "n": 1, "w": "level"})
    second = room.input_epoch
    assert second > first
    for more in ({}, {"r": 1}):
        assert not says_progress(server, room, "p1", kind, w=1, e=first, **more)
        assert not says_progress(server, room, "p1", kind, w=1, e="now", **more)
        assert says_progress(server, room, "p1", kind, w=1, e=second, **more)
    goes(server, room, "p1", "crash")
    come(server, room, 1, h="p1b-1")
    assert says_progress(server, room, "p1", kind, w=1), "it was on as they came, and they have heard of no other one since"
    send_from(server, room, "p2", {"t": "restart", "n": 2, "w": "level"})
    assert room.input_epoch > second and not says_progress(server, room, "p1", kind, w=1)


def says_a_part(server, room, i, cid="p1", n=3, **more):
    epoch = {} if room.input_epoch is None else {"e": room.input_epoch}
    return says_progress(server, room, cid, "savedata", **{"w": 1, "i": i, "n": n, **epoch, **more})


def begins_with_it(server, room, cid="p1", nonce=[0]):
    """The next run begins. Does what was said last for it count?"""
    nonce[0] += 1
    room.last_restart_at = 0
    if room.started:
        send_from(server, room, next(c.client_id for c in room.in_run()), {"t": "restart", "n": nonce[0], "w": "level"})
    else:
        back.relay.start(server, room)
    word = server.events(client(room, cid), "run_start")[-1]["word"]
    assert word in (0, 1) and room.run_payload["word"] == word
    return bool(word)


def test_the_start_says_whether_everybody_has_what_was_said_last(monkeypatch):
    server, room = in_the_lobby(monkeypatch)
    assert all(says_a_part(server, room, i) for i in (1, 2, 3))
    assert begins_with_it(server, room)
    assert not begins_with_it(server, room), "that was said for the run before"
    assert all(says_a_part(server, room, i) for i in (1, 2))
    assert not begins_with_it(server, room), "it is not whole"
    assert says_a_part(server, room, 3, g=1) and not begins_with_it(server, room), "nor is this"
    assert says_progress(server, room, "p1", "saveown", w=1, e=room.input_epoch) and begins_with_it(server, room)


@pytest.mark.parametrize("last", [1, 2, 3])
def test_somebody_has_only_the_end_of_it(monkeypatch, last):
    """They have come after so many parts, or when it was through. Then they would play on something else than the others."""
    server, room = in_the_lobby(monkeypatch)
    for i in range(1, 4):
        assert says_a_part(server, room, i)
        if i == last:
            come(server, room, 4)
    assert not begins_with_it(server, room)


def test_it_is_said_again_for_them(monkeypatch):
    server, room = in_the_lobby(monkeypatch)
    assert says_a_part(server, room, 1)
    come(server, room, 4)
    for i in (2, 3):
        assert says_a_part(server, room, i)
    for i in (1, 2, 3):
        assert says_a_part(server, room, i, g=2)
    assert begins_with_it(server, room)


def test_they_are_not_in_that_run(monkeypatch):
    """They have come while the run before was on, and nobody has let them in yet."""
    server, room = in_the_lobby(monkeypatch)
    begins_with_it(server, room)
    assert says_a_part(server, room, 1)
    come(server, room, 4)
    assert says_a_part(server, room, 2) and says_a_part(server, room, 3) and client(room, "p4").late_pending
    assert begins_with_it(server, room)


@pytest.mark.parametrize("how", ["leave", "crash"])
@pytest.mark.parametrize("parts", [2, 3])
def test_whoever_has_said_it_is_gone_as_the_run_begins(monkeypatch, how, parts):
    """The others have all of it, or nobody has. What the next one has begun to say is not whole either."""
    server, room = in_the_lobby(monkeypatch)
    for i in range(1, parts + 1):
        assert says_a_part(server, room, i)
    goes(server, room, "p1", how)
    assert says_a_part(server, room, 1, "p2", w=2)
    assert begins_with_it(server, room, "p2") is (parts == 3)


def test_two_have_had_the_room_in_turn(monkeypatch):
    """The first one is back in the middle of what the next one says. The rest of that is not passed on, and does not get whole if they have the
    room again: the games count the parts too."""
    server, room = in_the_lobby(monkeypatch)
    goes(server, room, "p1", "crash")
    assert says_a_part(server, room, 1, "p2", n=4)
    come(server, room, 1, h="p1b-1")
    assert not says_a_part(server, room, 2, "p2", n=4) and says_a_part(server, room, 1)
    goes(server, room, "p1", "leave")
    assert says_a_part(server, room, 3, "p2", n=4) and says_a_part(server, room, 4, "p2", n=4)
    assert room.word is None
    assert not begins_with_it(server, room, "p2")


def test_and_the_next_one_has_begun_another_one_by_then(monkeypatch):
    """Its beginning is not passed on. What comes of it once the room is theirs again is not the end of the one before."""
    server, room = in_the_lobby(monkeypatch)
    goes(server, room, "p1", "crash")
    assert says_a_part(server, room, 1, "p2", n=2, g=1)
    come(server, room, 1, h="p1b-1")
    assert not says_a_part(server, room, 1, "p2", n=2, g=2)
    goes(server, room, "p1", "leave")
    assert says_a_part(server, room, 2, "p2", n=2, g=2) and room.word is None
    assert not begins_with_it(server, room, "p2")


def test_only_what_is_for_the_next_run_counts(monkeypatch):
    """What this one is played on goes to who is out of it. And a game from before dev133 takes what it hears at once, whatever the start says."""
    server, room = in_the_lobby(monkeypatch)
    begins_with_it(server, room)
    assert says_progress(server, room, "p1", "savedata", w=1, r=1, e=room.input_epoch) and not begins_with_it(server, room)
    assert says_progress(server, room, "p1", "savedata") and says_progress(server, room, "p1", "saveown") and not begins_with_it(server, room)


@pytest.mark.parametrize("asks", ["start", "restart"])
@pytest.mark.parametrize("what", ["somebody comes", "somebody goes", "the first one is back", "the first one has another connection"])
def test_no_run_for_a_game_that_has_not_heard_who_is_there(monkeypatch, asks, what):
    """It asks as soon as everybody that it knows of has what the mods are on (`SaveShare.mayStart`). If somebody has come since, the relay tells it
    so, and the game asks again a second later. One from before dev133 does not say what it has heard, and gets its run at once."""
    server, room = in_the_lobby(monkeypatch)
    if asks == "restart":
        back.relay.start(server, room)
    if what == "the first one is back":
        goes(server, room, "p1", "crash")
    heard = room.lobby_n
    if what == "somebody goes":
        goes(server, room, "p3")
    else:
        come(server, room, 4 if what == "somebody comes" else 1, h="p1a-2" if what == "the first one has another connection" else "p0b-1")
    server.later(room, 3)
    for c in room.players():    # (everybody is told that too, and it is nobody new)
        send_from(server, room, c.client_id, {"t": "ready", "ready": True})
    asker = room.host() if asks == "start" else client(room, "p2")
    news = room.people_n
    assert heard < news < room.lobby_n

    def begins(n, **what):
        run = room.run_payload
        server.sent.clear()
        send_from(server, room, asker.client_id, {"t": asks, "n": n, "from": "level", **what})
        return room.run_payload is not run

    assert not begins(1, ln=0) and not begins(1, ln=heard) and not begins(1, ln=news - 1)
    told = [m for m in server.to(asker) if m["t"] == "lobby"]
    assert [m["n"] for m in told] == [room.lobby_n] and len(told[0]["players"]) == len(room.players())
    assert begins(1, ln=news)
    if asks == "restart":
        server.later(room, 3)
        assert begins(2)


def test_a_search_leads_back_to_the_room_that_they_dropped_out_of(monkeypatch):
    """Whenever that was, and also if there is one with a better line."""
    server = back.Relay(monkeypatch)
    server.on_matchmake(hello("matchmake", "p1", 201, h="p1a-1", **decides.CAPS), addr(201))
    room = next(iter(server.rooms.values()))
    come(server, room, 2)
    goes(server, room, "p1", "crash")
    server.later(room, 600)
    server.on_create(hello("create", "p8", 208, h="p8a-1", public=1, **decides.CAPS), addr(208))
    other = next(one for one in server.rooms.values() if one is not room)
    other.public = True
    send_from(server, other, "p8", {"t": "ping"})
    client(room, "p2").ping_ms, client(other, "p8").ping_ms = 200, 5
    server.on_matchmake(hello("matchmake", "p7", 207, h="p7a-1", find_only=1, **decides.CAPS), addr(207))
    assert "p7" in other.clients, "anybody else gets that one"
    server.on_matchmake(hello("matchmake", "p1", 201, h="p1b-1", find_only=1, **decides.CAPS), addr(201))
    assert "p1" in room.clients and host_as_they_see_it(server, room) == "p1"


def test_the_next_run_goes_by_the_host(monkeypatch, each_says):
    """The same one everywhere: the floors, the world host, the referee's last word."""
    server, room = decides.alone(monkeypatch, players=3)
    goes(server, room, "p1")
    come(server, room, 4)
    send_from(server, room, "p4", {"t": "ready", "ready": True})
    start = again(server, room, "p2")
    assert set(start["slots"]) == {"1", "2", "3"} and client(room, "p4") in room.in_run()
    assert start["host"] == room.run_host_slot == 2 and start["house"] == HOUSES[2]
    server.ask_referee(room, "decide", 2)
    assert room.referee.rules.host == 2


def test_the_referee_goes_by_the_host_who_is_back(monkeypatch, each_says):
    server, room = joins.run_of(monkeypatch, players=3)
    joins.checks(server, room, {}, {}, {})
    assert room.referee.rules.host == 1
    goes(server, room, "p1", "crash")
    for cid in ("p2", "p3"):
        moves(server, room, cid, 1, 400)
    server.ask_referee(room, "decide", 2)
    assert room.referee.rules.host == 2
    come(server, room, 1, h="p1b-1")
    server.ask_referee(room, "decide", 2)
    assert room.host() is client(room, "p1") and room.referee.rules.host == 2, "not while they wait in the camp"


# --------------------------------------------------------------------------- whole games


# Player n of the bench has the pet n, n shortcuts and 16 * n characters, the server's game none of all
# that. A floor there has a pet and a coffin on it, a transition a Mama Tunnel by the shortcuts.


def built_from(room):
    """Whose pet and save this screen has been built from: the same one's on every game."""
    seen = {tuple(g.rt.eval("builtFrom").values()) for g in room.alive}
    assert len(seen) == 1, seen
    first, *characters = seen.pop()
    assert characters in ([], [16 * first])
    return first


def through(room, *screens):
    """Everybody plays through these screens. Whose each of them is."""
    out = []
    for s in screens:
        room.floor(s)
        out.append(built_from(room))
        alike(room)
    return out


WATCH = """afterTick = function()
    local ours = savegame.shortcuts == petStyle + (earned or 0) and savegame.characters == 16 * petStyle
    left = not ours and state.loading == FADE.NONE and (left or 0) + 1 or 0
    longest = math.max(longest or 0, left)
end"""


def a_run(monkeypatch, players=3, **more):
    """...which begins as soon as everybody is ready, 0.2 s after the last one has said so."""
    room = Bench(monkeypatch, players=players, **{"server": False, **more})
    room.play = walks
    for g in room.alive:
        g.rt.execute(WATCH)
    room.start()
    return room


def nobody_has_anothers_save(room):
    """In no game was a value of somebody else's save in there for longer than until the first frame
    after the screen had settled."""
    assert max(int(g.rt.eval("longest or 0")) for g in room.alive) <= 1
    room.check()


@pytest.mark.parametrize("server", [False, True])
@pytest.mark.parametrize("players", [2, 3, 4])
def test_all_of_them_play_on_the_hosts_floors(monkeypatch, players, server):
    room = a_run(monkeypatch, players, server=server)
    assert through(room, 1, 2, 3, 4, 5) == [1] * 5
    nobody_has_anothers_save(room)
    for n, g in enumerate(room.players, 1):
        assert [int(g[v]) for v in ("savegame.shortcuts", "savegame.characters", "get_setting(20)")] == [n, 16 * n, 1]
        assert list(g.rt.eval("House.own()").values()) == [n, n, 16 * n]
    out = room.players[-1]
    out.rt.execute("Network.endMyRun(); Network.leave(true)")
    room.run(1)
    assert out["get_setting(20)"] == players, "their own pet again"


@pytest.mark.parametrize("server", [False, True])
def test_a_host_whose_game_crashed_is_back(monkeypatch, server):
    room = a_run(monkeypatch, server=server)
    room.floor(1)
    room.players[0].dead = True
    room.run(4)
    comes_in(room, room.starts_again(1))
    # In a room of players the relay opens the door, and lets them in first. The simulation server's
    # game has heard of player 2's alone by then.
    assert built_from(room) == (2 if server else 1)
    assert through(room, 4, 5) == [2 if server else 1, 1]
    goes_on(room, 1)


@pytest.mark.parametrize("server", [False, True])
def test_a_stranger_in_the_first_place(monkeypatch, server):
    room = a_run(monkeypatch, server=server)
    room.floor(1)
    room.leaves(room.players[0])
    room.run(1)
    new = room.newcomer()
    assert new["Network.slot"] == 1 and new["petStyle"] == 4 and not new["Network.isHost()"]
    comes_in(room, new)
    assert party(room) == {1: 1, 2: 2, 3: 3}
    assert [built_from(room), *through(room, 4, 5)] == [2, 2, 2]
    # and in the next run
    room.restart(who=1)
    assert through(room, 1, 2, 3) == [2, 2, 2]
    room.check()


@pytest.mark.parametrize("server", [False, True])
def test_the_next_run(monkeypatch, server):
    """With the simulation server's game in the room, nobody believed the host's word on it from
    the second run on, until dev131: only the last run's world host was believed."""
    room = a_run(monkeypatch, server=server)
    assert through(room, 1, 2) == [1, 1]
    room.restart(frm="transition")
    assert through(room, 1, 2) == [1, 1]
    room.leaves(room.players[0])
    room.run(0.5)
    room.restart(who=1, frm="transition")
    assert through(room, 1, 2, 3) == [2, 2, 2]
    nobody_has_anothers_save(room)


@pytest.mark.parametrize("server", [False, True])
def test_what_is_earned_counts_from_the_next_door_on(monkeypatch, server):
    """Mama Tunnel has what she wanted: a mod gives a shortcut on every game, each its own player."""
    room = a_run(monkeypatch, server=server)
    room.until(lambda: all(g.at[0] == 2 and g.at[1] > 30 for g in room.alive), 60)
    for g in room.alive:
        g.rt.execute("savegame.shortcuts, earned = savegame.shortcuts + 1, 1")
    room.floor(4)
    assert {tuple(g.rt.eval("builtFrom").values()) for g in room.alive} == {(2,)}
    assert [int(g["savegame.shortcuts"]) for g in room.players] == [2, 3, 4]
    nobody_has_anothers_save(room)


def test_the_end_of_a_run_is_loaded_with_each_players_own(monkeypatch):
    room = a_run(monkeypatch, 2)
    room.floor(3)
    for g in room.alive:
        g.rt.execute("""found = {}
            set_callback(function() found[state.screen_next or state.screen] = savegame.shortcuts end, ON.PRE_LOAD_SCREEN)
            set_callback(function() found[state.screen] = savegame.shortcuts end, ON.POST_LOAD_SCREEN)""")
    room.floor(5)
    room.play = lambda n, g: DOWN  # which kills them there
    room.until(lambda: all(g["state.screen"] == 14 for g in room.alive), 20)
    room.run(1)
    for n, g in enumerate(room.alive, 1):
        assert {s: g.rt.eval(f"found[{s}]") for s in (12, 13, 14)} == {12: 1, 13: 1, 14: n}
    nobody_has_anothers_save(room)


def test_alone_and_then_no_more(monkeypatch):
    room = a_run(monkeypatch, 2)
    room.floor(1)
    room.leaves(room.players[0])
    assert through(room, 2, 3, 4) == [1, 2, 2], "their own from the next door on"
    comes_in(room, room.newcomer())
    assert built_from(room) == 2
    goes_on(room, 1)
    assert built_from(room) == 2


@pytest.mark.parametrize("mode", ["off", "log"])
def test_where_nobody_decides_the_doors_it_stays_as_it_was(monkeypatch, mode):
    room = a_run(monkeypatch, mode=mode)
    room.floor(1)
    room.leaves(room.players[0])
    assert through(room, 2, 3, 4) == [1, 1, 1]
    nobody_has_anothers_save(room)


# ---------------------------------------------------------- a hosted mod's save, in a real room


@pytest.mark.parametrize("server", [False, True])
def test_whose_save_a_mod_goes_by(monkeypatch, server):
    """The host's on every game, also on that of somebody who comes in later, and when the host has
    gone. And each their own afterwards, which no file has lost in between (src/saveShare.lua)."""
    kept = "save.dat.some.mod.mo_kept"
    saves = {n: {kept: f"save of {n}"} for n in range(6)}
    room = Bench(monkeypatch, players=3, server=server, hosted=True, player_files=saves, server_files=saves[5])
    room.play = walks

    def there(g):
        return g["reached"], int(g["savegame.shortcuts"]), int(g["savegame.characters"])

    room.start()
    room.floor(1)
    assert {there(g) for g in room.alive} == {("save of 1", 1, 16)}
    room.floor(3)
    assert {there(g) for g in room.alive} == {("save of 1.", 1, 16)}
    room.leaves(room.players[0])
    room.run(1)
    new = room.newcomer(files=saves[4])
    comes_in(room, new)
    everybody = {there(g) for g in room.alive if g is not new}
    assert len(everybody) == 1 and everybody.pop()[1:] == there(new)[1:] == (1, 16)
    assert there(new)[0].startswith("save of 1.")
    for n, g in ((3, room.players[2]), (4, new), (2, room.players[1])):
        assert g.rt.eval("getFile(KEPT)") == f"save of {n}"
        g.rt.execute("Network.leave()")
        room.run(0.5)
        assert there(g) == (f"save of {n}", n, 16 * n)
    room.check()
