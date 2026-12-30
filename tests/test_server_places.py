"""Where a spelunker stands, decided by the simulation server in ordinary play (dev119).

A game whose spelunker stood somewhere else was told so (`fix`) and could do nothing
about it without rollback: the worlds stayed apart until the door. A server that alone
had one somewhere else left the run after three checks.

Now, once two checks in a row have said it and it moves alike on both games, the
DISTANCE between them is put on where it stands now. What has to hold: steps taken
since the judged frame survive, nobody is put into a wall, across layers, or moved
while dead, held or on the way out, and a game in agreement is never written to.

Three games run the shipped gate, checksum and judge through the real Python relay
(tests/test_server_supplies.py). The engine here is a table with a position, floor
tiles, and Overlunky's `set_position`, camera mistake included.

Run:  python -m pytest tests/test_server_places.py -q
"""
import json

import pytest

import test_rollback_net as net
import test_server_supplies as three


ENGINE = """
MASK = { FLOOR = 1, ACTIVEFLOOR = 2, MOUNT = 4, PLAYER = 8 }
ENT_FLAG = { SOLID = 3, IS_PLATFORM = 8 }
CHAR_STATE = { STANDING = 1, STUNNED = 18, ENTERING = 19, LOADING = 20, EXITING = 21, DYING = 22 }
function test_flag(flags, bit) return flags & (1 << (bit - 1)) ~= 0 end
function PackPath(name) return "%(dir)s/" .. name end
camera = { focused_entity_uid = -1, focus_x = 50, focus_y = 100 }
moves, tiles, entities = 0, {}, {}
function tile(uid, x, y, flags) tiles[uid] = { uid = uid, x = x, y = y, flags = flags or 4, layer = 0 } end
local methods = {
    get_absolute_position = function(self)
        local ov = self.overlay
        if ov == nil then return { x = self.x, y = self.y } end
        return { x = ov.x + self.x, y = ov.y + self.y }
    end,
    set_position = function(self, x, y) -- entity.cpp, Movable::set_position
        if self.overlay ~= nil then return end
        local dx, dy = x - self.x, y - self.y
        self.x, self.y = x, y
        moves = moves + 1
        if camera.focused_entity_uid == self.uid then camera.focus_x, camera.focus_y = dx, dy end
    end,
}
function movable(uid, x, y, more)
    local v = { uid = uid, x = x, y = y, velocityx = 0.0, velocityy = 0.0, layer = 0, state = 1, flags = 0 }
    for k, n in pairs(more or {}) do v[k] = n end
    for k, f in pairs(methods) do v[k] = f end
    entities[uid] = v
    return v
end
function person(uid, x, y)
    return movable(uid, x, y, { health = 4, move_state = 0, holding_uid = -1, inventory = { bombs = 4, ropes = 4 } })
end
function get_entity(uid) return entities[uid] or tiles[uid] end
function get_hitbox(uid, extrude, dx, dy)
    local e = entities[uid]
    return { x = e.x + (dx or 0), y = e.y + (dy or 0), r = 0.3 + (extrude or 0) }
end
function get_entities_overlapping_hitbox(kind, mask, box, layer)
    local found = {}
    for uid, t in pairs(tiles) do
        if t.layer == layer and math.abs(t.x - box.x) < 0.5 + box.r and math.abs(t.y - box.y) < 0.5 + box.r then
            found[#found + 1] = uid
        end
    end
    return found
end
world = { person(10, 10.5, 100.0), person(20, 20.5, 100.0) }
local plainState = get_local_state
get_local_state = function()
    local st = plainState(); st.camera = camera; return st
end
module.place = { samples = {}, made = {}, times = 0, last = 0, said = {} }
-- every frame, on every game: what the players' inputs do
walk = {}
local plainFrame = frame
function frame()
    plainFrame()
    for i, vx in pairs(walk) do
        local p = world[i]
        if p ~= nil then
            local body = p.overlay or p
            body.velocityx = vx
            body.x = body.x + vx
        end
    end
end
"""

LEFT = "w[1].x = w[1].x - 2.25"


class Room(three.Room):
    def __init__(self, tmp_path=None, healthv=1):
        super().__init__(healthv=healthv)
        self.dir = tmp_path
        for rt in self.games.values():
            rt.execute(ENGINE % {"dir": tmp_path or "/nonexistent"})

    def at(self, player=1):
        return tuple((round(rt.eval(f"world[{player}]:get_absolute_position().x"), 6),
                      round(rt.eval(f"world[{player}]:get_absolute_position().y"), 6)) for rt in self.games.values())

    def together(self):
        return all(len(set(self.at(p))) == 1 for p in (1, 2))

    def moves(self):
        return tuple(rt.eval("moves") for rt in self.games.values())

    def every(self, code, slots=(1, 2, 5)):
        for n in slots:
            self.games[n].execute(code)

    def quiet(self):
        for slot, rt in self.games.items():
            assert rt.eval("steppedOut") is None, slot
            assert rt.eval("desyncReported") is False, slot
            assert rt.eval("#errors") == 0, (slot, rt.eval("errors[1]"))


def test_a_spelunker_one_player_has_elsewhere_is_put_where_the_server_has_it():
    room = Room()
    room.act((2,), 50, LEFT)
    room.play(239)
    assert room.at() == ((10.5, 100.0), (8.25, 100.0), (10.5, 100.0)), "one check is not enough"
    room.play(250)
    assert room.at() == ((10.5, 100.0),) * 3 and room.moves() == (0, 1, 0)
    assert room.games[2].eval("world[1].x") == 10.5, "exactly, where it stands still"
    assert "p1" in room.lines(2, "PLACED by the server for 3:240")[0]
    room.play(1000)
    assert room.moves() == (0, 1, 0)
    room.quiet()


def test_a_room_in_agreement_moves_nobody():
    room = Room()
    room.every("walk[1], walk[2] = 0.05, -0.03")
    room.act((1, 2, 5), 130, LEFT)
    room.play(700)
    assert room.moves() == (0, 0, 0) and room.together()
    assert all(room.lines(n, "PLACED") == [] for n in room.games)
    room.quiet()


def test_steps_taken_since_the_judged_frame_survive():
    room = Room()
    room.every("walk[1] = 0.07")
    room.act((2,), 50, LEFT)
    room.play(280, hold=False)
    here = room.at()
    assert len(set(here)) == 1 and here[0][0] > 10.5 + 270 * 0.07
    room.play(1000)
    assert room.moves() == (0, 1, 0) and room.together()
    room.quiet()


def fixes_held(room, upto):
    """Play on with the server's corrections to player 2 kept back."""
    late = []
    deliver = room.deliver

    def keep(slot, packet):
        if packet["d"]["k"] == "fix":
            if slot == 2:
                late.append(packet)
        else:
            deliver(slot, packet)
    room.deliver = keep
    room.play(upto)
    room.deliver = deliver
    return late


def test_a_slow_answer_is_still_about_the_distance():
    room = Room()
    room.every("walk[1] = 0.07")
    room.act((2,), 50, LEFT)
    late = fixes_held(room, 300)
    assert not room.together()
    for packet in late + late[::-1] + late:
        room.deliver(2, packet)
    room.play(310)
    assert room.together() and room.moves() == (0, 1, 0)


def test_an_answer_older_than_a_whole_check_is_dropped():
    room = Room()
    room.act((2,), 50, LEFT)
    late = [p for p in fixes_held(room, 365) if p["d"]["f"] == 240]
    room.deliver(2, late[0])
    assert room.lines(2, "more than a check old")
    room.play(367)
    assert room.moves() == (0, 0, 0)


@pytest.mark.parametrize("at", [100, 220])
def test_a_difference_seen_once_is_left_alone(at):
    room = Room()
    room.act((2,), at, LEFT)
    room.act((2,), at + 100, "w[1].x = w[1].x + 2.25")
    room.play(700)
    assert room.moves() == (0, 0, 0)
    room.quiet()


def test_a_lost_answer_is_given_again():
    room = Room()
    room.act((2,), 50, LEFT)
    fixes_held(room, 350)
    room.play(370)
    assert room.together() and room.moves() == (0, 1, 0)


@pytest.mark.parametrize("change", ["w[1].velocityx = 0.1", "w[1].velocityy = -0.2", "w[1].state = CHAR_STATE.STUNNED"])
def test_one_still_flying_on_one_game_is_waited_for(change):
    room = Room()
    room.act((2,), 50, LEFT + "; " + change)
    room.act((2,), 300, "w[1].velocityx, w[1].velocityy, w[1].state = 0.0, 0.0, 1")
    room.play(359)
    assert room.moves() == (0, 0, 0)
    assert room.lines(2, "moving differently")
    room.play(370)
    assert room.together() and room.moves() == (0, 1, 0)


@pytest.mark.parametrize("change", ["w[1].layer = 1", "w[1].overlay = movable(77, 8.0, 100.0, { type = { id = 15, search_flags = MASK.FLOOR } })",
                                    "w[1].overlay = movable(78, 8.0, 100.0, { type = { id = 900, search_flags = MASK.MOUNT } })",
                                    "w[1].health = 0", "w[1] = nil"])
def test_what_no_distance_puts_right_is_left_alone(change):
    room = Room()
    room.act((2,), 50, LEFT + "; " + change)
    room.play(490)
    assert room.moves() == (0, 0, 0)
    assert room.lines(5, "CORRECTION sent for 3:240 to slot(s) 2")
    assert all("DESYNC detected" in str(e) for e in room.games[2].eval("errors").values())


def test_both_hold_on_to_a_ladder_in_different_places():
    room = Room()
    room.act((1, 2, 5), 40, "w[1].overlay = movable(77, 8.0, 100.0, { type = { id = 15, search_flags = MASK.FLOOR } }); w[1].x = 0.0")
    room.act((2,), 50, "w[1].overlay.x = 9.0")
    room.play(490)
    assert room.moves() == (0, 0, 0) and room.lines(2, "holding on")


MOUNTED = "w[1].overlay = movable(78, 10.5, 99.5, { type = { id = 900, search_flags = MASK.MOUNT } }); w[1].x, w[1].y = 0.0, 0.5"


def test_a_rider_is_moved_by_its_mount():
    room = Room()
    room.act((1, 2, 5), 40, MOUNTED)
    room.act((2,), 50, "w[1].overlay.x = w[1].overlay.x + 3")
    room.play(250)
    assert room.at() == ((10.5, 100.0),) * 3 and room.moves() == (0, 1, 0)
    assert room.games[2].eval("world[1].x") == 0.0, "the rider sits where it sat"
    room.quiet()


def test_a_mount_with_another_rider_since_is_left_alone():
    room = Room()
    room.act((1, 2, 5), 40, MOUNTED)
    room.act((2,), 50, "w[1].overlay.x = w[1].overlay.x + 3")
    late = [p for p in fixes_held(room, 250) if p["d"]["f"] == 240]
    room.deliver(2, late[0])
    room.games[2].execute("local on = world[1].overlay; world[1] = person(11, 0.0, 0.5); world[1].overlay = on")
    room.play(260)
    assert room.moves() == (0, 0, 0)


def test_nobody_is_put_into_a_wall():
    room = Room()
    room.act((2,), 50, LEFT)
    room.games[2].execute("tile(500, 10.5, 100.0)")
    room.play(490)
    assert room.moves() == (0, 0, 0)
    assert "something solid" in " ".join(room.lines(2, "PLACED") + room.lines(2, "not placed"))
    room.games[2].execute("tiles = {}")
    room.play(610)
    assert room.together() and room.moves() == (0, 1, 0)


def test_the_floor_it_stands_on_and_a_platform_are_no_wall():
    room = Room()
    room.every("tile(500, 10.5, 99.2); tile(501, 11.3, 100.0); tile(502, 10.5, 100.0, 1 << 7)")
    room.act((2,), 50, LEFT)
    room.play(250)
    assert room.together() and room.moves() == (0, 1, 0)


@pytest.mark.parametrize("own", [True, False])
def test_the_camera_is_not_thrown_across_the_level(own):
    room = Room()
    uid = 10 if own else 20
    room.every(f"camera.focused_entity_uid = {uid}")
    room.act((2,), 50, LEFT)
    room.play(250)
    assert room.moves() == (0, 1, 0)
    assert room.games[2].eval("camera.focus_x, camera.focus_y, camera.focused_entity_uid") == (50, 100, uid)


@pytest.mark.parametrize("change", [
    "world[1].health = 0", "world[1] = nil", "world[1] = person(11, 8.25, 100.0)", "world[1].layer = 1",
    "world[1].state = CHAR_STATE.ENTERING", "world[1].state = CHAR_STATE.EXITING", "world[1].state = CHAR_STATE.DYING",
    "world[1].overlay = movable(77, 8.0, 100.0, { type = { id = 15, search_flags = MASK.FLOOR } })",
    "FADE.NONE = 9",
    "host = 1", "awaitLoadBoundary = true"])
def test_what_became_of_it_since_the_judged_frame_stops_it(change):
    room = Room()
    room.act((2,), 50, LEFT)
    late = [p for p in fixes_held(room, 250) if p["d"]["f"] == 240]
    room.deliver(2, late[0])
    assert room.games[2].eval("module.place.waiting") is not None
    room.games[2].execute(change)
    room.games[2].execute("module.settlePlaces(false)")
    assert room.moves() == (0, 0, 0) and room.lines(2, "PLACED") == []


@pytest.mark.parametrize("change", [
    "seq = 4", "EventSync.runToken = 5; EventSync.sameRun = function(r) return r == 5 end", "host = 1",
    "active = false", "floorMismatchSeq = 3"])
def test_an_answer_for_another_screen_run_host_or_map_is_refused(change):
    room = Room()
    room.act((2,), 50, LEFT)
    late = [p for p in fixes_held(room, 250) if p["d"]["f"] == 240]
    room.games[2].execute(change)
    room.deliver(2, late[0])
    assert room.games[2].eval("module.place.waiting") is None


@pytest.mark.parametrize("w", [None, [], 5, {}, {"1": 5}, {"1": [1, 2]}, {"1": [1, 2, 3, 4, 5, 6, "x", 1]},
                               {"1": [1e300, 100, 0, 0, 1, 0, 0, 1]}])
def test_an_unreadable_record_moves_nobody(w):
    room = Room()
    room.act((2,), 50, LEFT)
    late = [p for p in fixes_held(room, 250) if p["d"]["f"] == 240][0]
    room.deliver(2, dict(late, d=dict(late["d"], w=w)))
    room.play(255)
    assert room.moves() == (0, 0, 0) and room.games[2].eval("#errors") == 0


# ------------------------------------------------- the server is the odd one out


def test_a_server_that_alone_has_one_elsewhere_takes_the_players_place_and_stays():
    room = Room()
    room.act((5,), 50, LEFT)
    room.play(250)
    assert room.at() == ((10.5, 100.0),) * 3 and room.moves() == (0, 0, 1)
    assert room.lines(5, "PLACED by the players for 3:240")
    room.play(1000)
    assert room.moves() == (0, 0, 1) and room.games[5].eval("serverLink.chkStreak") == 0
    room.quiet()


def test_a_server_that_cannot_be_put_right_still_leaves():
    room = Room()
    room.act((5,), 50, LEFT + "; w[1].layer = 1")
    room.play(359)
    assert room.games[5].eval("steppedOut") is None
    room.play(370)
    assert "moved differently" in room.games[5].eval("steppedOut")


def test_a_server_whose_spelunker_is_only_moving_differently_waits_a_little():
    room = Room()
    room.act((5,), 50, LEFT + "; w[1].velocityx = 0.1")
    room.act((5,), 420, "w[1].velocityx = 0.0")
    room.play(490)
    assert room.at() == ((10.5, 100.0),) * 3 and room.moves() == (0, 0, 1)
    room.play(1000)
    room.quiet()


def test_a_server_that_never_moves_it_alike_leaves_all_the_same():
    room = Room()
    room.act((5,), 50, LEFT + "; w[1].velocityx = 0.1")
    room.play(719)
    assert room.games[5].eval("steppedOut") is None
    room.play(730)
    assert "moved differently" in room.games[5].eval("steppedOut") and room.moves() == (0, 0, 0)


def test_a_place_that_held_does_not_count_against_the_next():
    for slot in (2, 5):
        room = Room()
        for n in range(5):
            room.act((slot,), 50 + 480 * n, LEFT)
        room.play(2400)
        assert sum(room.moves()) == 5 and room.together()
        room.quiet()


def test_after_three_in_a_row_it_rests_and_then_tries_again():
    # three partings of its own close together must not leave it apart for the whole floor
    room = Room()
    for at in (50, 250, 370, 490):
        room.act((2,), at, LEFT)
    room.play(950)
    assert room.moves() == (0, 3, 0) and not room.together()
    assert len(room.lines(2, "3 in a row did not hold")) == 3
    room.play(1000)
    assert room.moves() == (0, 4, 0) and room.together()
    room.play(1500)
    assert room.moves() == (0, 4, 0)


def test_a_server_that_a_player_took_over_from_decides_nothing():
    room = Room()
    room.act((5,), 50, LEFT)
    room.play(241)
    assert room.games[5].eval("module.place.waiting") is not None
    room.every("host = 1")
    room.play(500)
    assert room.moves() == (0, 0, 0)


def test_the_players_who_left_are_not_moved():
    room = Room()
    room.act((2,), 50, "w[1].x = w[1].x + 1; w[2].x = w[2].x + 1")
    room.play(200)
    room.every("goneSlots[1] = { seq = 3, upto = 200 }", (2, 5))
    room.play(500)
    assert room.games[2].eval("world[1].x") == 11.5


def test_a_difference_too_small_for_the_eye_is_put_right_when_the_hash_sees_it():
    room = Room()
    room.act((2,), 50, "w[1].x = 10.5 - 1e-6")
    room.play(250)
    assert room.moves() == (0, 1, 0) and room.games[2].eval("world[1].x") == 10.5


def test_a_server_that_will_not_stay_put_right_leaves_after_three_tries():
    room = Room()
    for at in range(50, 1500, 10):
        room.act((5,), at, "w[1].x = 5.0")
    room.play(1070)
    assert room.games[5].eval("steppedOut") is None and room.moves() == (0, 0, 3)
    room.play(1100)
    assert "moved differently" in room.games[5].eval("steppedOut")


def test_a_wall_on_the_server_does_not_keep_it_in_the_run_for_ever():
    room = Room()
    room.games[5].execute("tile(500, 10.5, 100.0)")
    room.act((5,), 50, LEFT)
    room.play(1100)
    assert room.moves() == (0, 0, 0) and "moved differently" in room.games[5].eval("steppedOut")


def test_a_floor_a_drill_came_back_different_on_is_no_witness():
    room = Room()
    room.act((5,), 50, LEFT)
    room.every("Rollback = { suspect = function() return true end }", (1, 2))
    room.play(500)
    assert room.moves() == (0, 0, 0)


def test_three_games_in_three_places_all_go_to_the_servers():
    room = Room()
    room.act((1,), 50, LEFT)
    room.act((2,), 50, "w[1].x = w[1].x + 1.5; w[2].x = w[2].x + 1")
    room.play(250)
    assert room.at(1) == ((10.5, 100.0),) * 3 and room.at(2) == ((20.5, 100.0),) * 3
    assert room.moves() == (1, 2, 0)
    room.quiet()


def test_health_and_bombs_follow_once_the_place_is_right():
    room = Room()
    room.act((2,), 50, LEFT + "; w[1].health = 2; w[1].inventory.bombs = 1")
    room.play(700)
    assert room.together() and room.bombs() == (4, 4, 4)
    assert [rt.eval("world[1].health") for rt in room.games.values()] == [4, 4, 4]
    room.quiet()


# ------------------------------------------------- with the optional floor restart


def opted_in():
    room = Room()
    room.every("""Network.config.autoFloorResync = true; restarts = {}
        EventSync.requestFloorRegen = function(s, f) restarts[#restarts + 1] = f end""")
    return room


def test_a_floor_is_not_restarted_for_what_can_be_put_right():
    room = opted_in()
    room.act((2,), 50, LEFT + "; w[1].velocityx = 0.1")  # still flying at the second check
    room.act((2,), 300, "w[1].velocityx = 0.0")
    room.play(800)
    assert room.together() and room.games[2].eval("#restarts") == 0


def test_a_floor_is_restarted_for_what_cannot():
    room = opted_in()
    room.act((2,), 50, LEFT + "; w[1].layer = 1")
    room.play(500)
    assert room.games[2].eval("#restarts") == 1 and room.moves() == (0, 0, 0)


def test_a_floor_is_restarted_when_it_does_not_hold():
    room = opted_in()
    for at in range(50, 1500, 10):
        room.act((2,), at, "w[1].x = 5.0")
    room.play(850)
    assert room.moves()[1] == 3 and room.games[2].eval("#restarts") == 1
    assert room.games[2].eval("restarts[1]") == 600
    room.play(1500)
    assert room.games[2].eval("#restarts") == 1, "once a floor"


# ------------------------------------------------- switches, the wire, the log


def test_one_file_on_the_server_turns_it_all_off(tmp_path):
    (tmp_path / "mo_noplace.on").write_text("")
    room = Room(tmp_path)
    room.act((2,), 50, LEFT)
    room.play(500)
    assert room.moves() == (0, 0, 0)
    assert all("ag" not in json.dumps(p) for p in fixes_held(room, 620))
    room = Room(tmp_path)
    room.act((5,), 50, LEFT)
    room.play(370)
    assert room.moves() == (0, 0, 0) and room.games[5].eval("steppedOut") is not None


def nudged(tmp_path, *slots):
    (tmp_path / "mo_nudge.on").write_text("")
    room = Room()
    room.every(f"function PackPath(name) return '{tmp_path}/' .. name end", slots)
    return room


@pytest.mark.parametrize("slot", [1, 2, 5])
def test_a_game_can_be_moved_apart_on_purpose_to_see_it_put_right(tmp_path, slot):
    room = nudged(tmp_path, slot)
    room.every("walk[1] = 0.03125")
    room.play(599)
    assert room.moves() == (0, 0, 0)
    room.play(602)
    who = 2 if slot == 2 else 1  # a player's own spelunker; the server has none, so the first
    assert len(set(room.at(who))) == 2 and len(room.lines(slot, "NUDGE")) == 1
    room.play(850)
    assert room.together() and sum(room.moves()) == 2
    assert room.lines(slot, "PLACED")
    room.play(3000)
    assert sum(room.moves()) == 2, "once a floor"
    room.quiet()


def test_a_nudge_waits_for_room_and_needs_a_server(tmp_path):
    room = nudged(tmp_path, 2)
    room.games[2].execute("for i, dx in ipairs({ 1, -1, 2, -2 }) do tile(500 + i, 20.5 + dx, 100.0) end")
    room.play(700)
    assert room.moves() == (0, 0, 0)
    room.games[2].execute("tiles[502] = nil; tiles[504] = nil")
    room.play(710)
    assert room.moves() == (0, 1, 0) and room.games[2].eval("world[2].x") == 19.5
    room = nudged(tmp_path, 1, 2)
    room.every("host = 1")
    room.play(900)
    assert room.moves() == (0, 0, 0)


def test_the_log_says_that_the_server_has_it_switched_off(tmp_path):
    (tmp_path / "mo_noplace.on").write_text("")
    room = Room(tmp_path)
    room.play(500)
    assert len(room.lines(5, "mo_noplace.on")) == 1 and not room.lines(1, "mo_noplace.on")


def test_a_room_a_player_hosts_reports_no_places():
    room = Room()
    assert room.games[1].eval("module.sampleWhere()") is not None
    room.games[1].execute("host = 1")
    assert room.games[1].eval("module.sampleWhere()") is None


def test_four_spelunkers_fit_in_one_packet():
    room = Room()
    sizes = []
    for n in (1, 5):
        rt = room.games[n]
        rt.execute("""coopSlots[3], coopSlots[4] = 3, 4
            for i = 1, 4 do
                world[i] = person(i * 10, 101.2345678901 + i, 118.9876543210 - i)
                world[i].velocityx, world[i].velocityy = 0.072499997913837433, -0.12345678901234
            end
            prng = { get_pair = function() return 0x7ffffffffffffff1, 0x7ffffffffffffff1 end }
            offset = 120""")
        rt.execute("module.sendChecksum()" if n == 1 else
                   "module.sendFix(3, 120, { 1, 2, 3, 4 }, coreG(), true, { 1, 2, 3, 4 }, module.sampleWhere())")
        sizes.append(len(rt.eval("out[#out]")))
    assert max(sizes) < 1350, sizes


def test_streams_that_part_while_the_spelunkers_agree_are_said_once_a_floor():
    room = Room()
    room.every("skew = 0; prng = { get_pair = function(_, c) return c == 7 and skew or 1, 1 end }")
    room.act((2,), 130, "skew = 5")
    room.play(700)
    line, = room.lines(5, "STREAMS")
    assert "3:240" in line and "slot 2" in line and "c7" in line and "slot 1" not in line
    assert room.moves() == (0, 0, 0)


# ------------------------------------------------------------------ with rollback


def places_rt(tmp_path, flag):
    rt = three.rollback_rt(tmp_path, flag)
    rt.execute("""
        MASK = { FLOOR = 1, ACTIVEFLOOR = 2, MOUNT = 4 }
        CHAR_STATE = { ENTERING = 19, LOADING = 20, EXITING = 21, DYING = 22 }
        module.place = { samples = {}, made = {}, times = 0, last = 0, said = {} }
        module.roomFor = function() return true end
        moves = 0
        for i = 1, 2 do local e = world[i]; e.y, e.velocityx, e.velocityy, e.layer, e.state = 100.0, 0.0, 0.0, 0, 1 end
        function get_player(i)
            local e = world[i]
            local function put(_, k, v) e[k] = v end
            return setmetatable({ inventory = setmetatable({}, { __index = e, __newindex = put }),
                set_position = function(_, x, y) e.x, e.y = x, y; moves = moves + 1 end },
                { __index = e, __newindex = put })
        end
        local plainSample = module.sendChecksum
        module.sendChecksum = function() plainSample(); module.sampleWhere() end
    """)
    return rt


def test_a_replay_across_the_frame_it_was_made_on_makes_it_again(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    drilled, plain = places_rt(tmp_path / "a", "drill=1\ncorrect=1"), places_rt(tmp_path / "b", None)
    for rt in (drilled, plain):
        net.run_to(rt, 135)
        rt.execute("""local v = module.place.samples[120][1]
            who = module.placesFrom(120, { ['1'] = { v[1] + 3, v[2], v[3], v[4], v[5], v[6], v[7], 1 },
                                           ['2'] = { table.unpack(module.place.samples[120][2], 1, 8) } })
            module.holdPlaces(120, who, 5)""")
        net.run_to(rt, 600)
        assert rt.eval("#module.place.made") == 1 and rt.eval("module.place.made[1].at") == 135
        assert rt.eval("#errors") == 0, rt.eval("errors[1]")
    assert drilled.eval("Rollback.stats.replays") >= 2 and drilled.eval("Rollback.stats.failed") == 0
    assert drilled.eval("moves") > plain.eval("moves") == 1
    assert drilled.eval("world[1].x") == plain.eval("world[1].x")


def test_the_servers_whole_record_takes_the_place_of_one_made_since(tmp_path):
    rt = places_rt(tmp_path, "correct=1")
    rt.execute("module.place.made = { { f = 120, at = 125, who = {} }, { f = 240, at = 245, who = {} } }; offset = 240")
    rt.execute("module.applyCore({})")
    assert rt.eval("#module.place.made") == 1 and rt.eval("module.place.made[1].at") == 125


def test_a_correction_with_rollback_leaves_the_camera_too():
    room = Room()
    room.games[2].execute("""camera.focused_entity_uid = 10
        module.applyCore({ ['1'] = { n = 1, x = "12.5", y = "100", hp = 4 } })""")
    assert room.games[2].eval("world[1].x, camera.focus_x, camera.focused_entity_uid") == (12.5, 50, 10)
