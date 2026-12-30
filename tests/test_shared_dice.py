"""The engine's ten random streams, the same on every game in every frame (dev120).

Each game kept its own streams from the start of a floor on. A single draw one game took
and another did not (drawing the screen takes some, and screens are not drawn alike)
moved that stream for good, and everything rolled from it came out differently from then
on: a monster's next decision, what a crate holds. Room FVSF had parted in five of the
ten on 1-1 while every living spelunker still matched.

Now the gate sets all ten at each simulated frame of a level, from the run, the floor and
the frame alone. Three games run the shipped gate through the real Python relay
(tests/test_server_places.py), over the engine's generator as Overlunky writes it down.

Run:  python -m pytest tests/test_shared_dice.py -q
"""
import pytest

import test_rollback_net as net
import test_server_places as places
import test_server_supplies as three
import test_sim_server as relay

PRNG = """
sets, order = 0, {}
local streams = {}
for class = 0, 9 do streams[class] = { 1000 + class, 77 * (class + 1) } end
prng = {
    get_pair = function(_, class) return streams[class][1], streams[class][2] end,
    set_pair = function(_, class, a, b)
        assert(math.type(a) == "integer" and math.type(b) == "integer")
        assert(a ~= 0 or b ~= 0, "a stream of zeros never moves again")
        streams[class] = { a, b }
        sets = sets + 1
    end,
}
-- prng.cpp, PRNG::get_and_advance
function draw(class)
    local s = streams[class]
    local low, high = s[1], s[2]
    local rest = high - low
    streams[class] = { high * -0x2c7cc17fb0b3a8b5, (rest << 27) | (rest >> 37) }
    return low
end
function streamsNow()
    local out = {}
    for class = 0, 9 do out[#out + 1] = streams[class][1] .. ":" .. streams[class][2] end
    return table.concat(out, " ")
end
rolls, drawn, between = {}, {}, {}
local plain = frame
function frame()
    plain()
    -- the engine's update, and everything that rolls in it
    local n = drawn[offset - 1] or 1
    for i = 1, n do rolls[offset - 1] = draw(1) & 0xFFFF end
    if module.noteDraws ~= nil then module.noteDraws() end
    -- then the screen is drawn, as often as this machine likes
    local extra = between[offset - 1] or between.all
    if extra ~= nil then
        for _ = 1, extra do draw(2); draw(1) end
    end
end
"""


class Room(places.Room):
    def __init__(self, dicev=1, own=()):
        super().__init__()
        shared = [dicev and slot not in own for slot in (1, 2, 5)]
        self.shared = all(shared)
        for slot, rt in self.games.items():
            rt.execute(PRNG)
            rt.globals().Network.inputEpoch = self.room.input_epoch
            rt.globals().Network.sharedDice = self.shared

    def rolls(self, frame):
        return tuple(rt.eval(f"rolls[{frame}]") for rt in self.games.values())

    def all_rolls(self, slot):
        return {int(k): int(v) for k, v in self.games[slot].eval("rolls").items()}


def test_screens_drawn_differently_no_longer_change_what_is_rolled():
    room = Room()
    room.games[1].execute("between.all = 3")
    room.games[2].execute("between.all = 1")
    room.play(400)
    assert room.all_rolls(1) == room.all_rolls(2) == room.all_rolls(5)
    assert len(set(room.all_rolls(1).values())) > 380, "and they are rolls, not one number"
    room.quiet()


def test_without_it_they_part_at_once():
    room = Room(dicev=0)
    room.games[2].execute("between[10] = 1")
    room.play(130)
    assert len(set(room.rolls(5))) == 1 and len(set(room.rolls(60))) == 2
    assert all(rt.eval("sets") == 0 for rt in room.games.values()), "an older room is left alone"


def test_a_roll_too_many_is_forgotten_by_the_next_frame():
    room = Room()
    room.games[2].execute("drawn[50] = 4")
    room.play(200)
    a, b = room.all_rolls(1), room.all_rolls(2)
    assert [f for f in a if a[f] != b[f]] == [50]


def test_every_stream_is_its_own_and_no_frame_repeats():
    room = Room()
    seen = set()
    for f in range(1, 200):
        room.play(f)
        rt = room.games[1]
        rt.execute("drawn = setmetatable({}, { __index = function() return 0 end })")
        now = rt.eval("streamsNow()").split()
        assert len({pair.split(":")[0] for pair in now}) == len({pair.split(":")[1] for pair in now}) == 10
        assert not seen & set(now)
        seen |= set(now)


def test_the_next_run_and_the_next_floor_roll_other_numbers():
    rolled = set()
    for seq, epoch, token in ((3, 7, 77), (4, 7, 77), (3, 8, 77), (3, 7, 78)):
        room = Room()
        rt = room.games[1]
        rt.execute(f"seq = {seq}; Network.inputEpoch = {epoch}; EventSync.runToken = {token}; offset = 40")
        rt.execute("module.rollDice(false)")
        rolled.add(rt.eval("streamsNow()"))
        rt.execute("module.rollDice(false)")
        assert rt.eval("streamsNow()") in rolled, "from those three and the frame alone"
    assert len(rolled) == 4


def test_the_same_game_goes_from_floor_to_floor():
    here, fresh = Room().games[1], Room().games[1]
    for rt in (here, fresh):
        rt.execute("offset = 40")
    here.execute("module.rollDice(false); seq = 4; module.rollDice(false)")
    fresh.execute("seq = 4; module.rollDice(false)")
    assert here.eval("streamsNow()") == fresh.eval("streamsNow()")
    here.execute("Network.inputEpoch = 9; module.rollDice(false)")
    fresh.execute("Network.inputEpoch = 9; module.dice = nil; module.rollDice(false)")
    assert here.eval("streamsNow()") == fresh.eval("streamsNow()")


def test_a_held_frame_rolls_nothing():
    room = Room()
    room.play(50)
    rt = room.games[1]
    rt.execute("function requestFill() end; inputBuf[2][3][50] = nil; before = sets; now = streamsNow()")
    rt.execute("serverLink.FILL_AFTER_MS, serverLink.FILL_ASK_MS, serverLink.fillAskedMs = 1e9, 1e9, {}")
    assert rt.eval("preUpdateG()") is True
    assert rt.eval("sets == before and streamsNow() == now") is True
    rt.execute("inputBuf[2][3][50] = 0; frame()")
    assert rt.eval("sets - before") == 10


@pytest.mark.parametrize("screen", ["TRANSITION", "DEATH"])
def test_only_a_level_is_touched(screen):
    room = Room()
    room.games[1].execute(f"engagedScreen, levelScreen = SCREEN.{screen}, SCREEN.{screen}; before = streamsNow()")
    room.games[1].execute("module.rollDice(false)")
    assert room.games[1].eval("sets") == 0 and room.games[1].eval("streamsNow() == before") is True


def test_a_replayed_frame_rolls_what_it_rolled():
    room = Room()
    room.play(200)
    rt = room.games[2]
    first = room.all_rolls(2)
    rt.execute("Rollback = { resimulating = true }; offset = 150")
    rt.execute("for _ = 1, 50 do frame() end")
    rt.execute("Rollback.resimulating = false")
    assert room.all_rolls(2) == first
    room.play(400)
    assert room.all_rolls(1) == room.all_rolls(2)
    assert room.lines(5, "STREAMS") == [], "what a replay leaves out is no difference"
    assert rt.eval("module.dice.frames") == 400, "and counts once"


def test_what_a_replay_undid_is_not_compared():
    room = Room()
    room.games[2].execute("drawn[160] = 3")  # on a guess that was wrong
    room.play(200)
    room.games[2].execute("drawn = {}; Rollback = { resimulating = true }; offset = 150")
    room.games[2].execute("for _ = 1, 50 do frame() end; Rollback.resimulating = false")
    room.play(500)
    assert room.lines(5, "STREAMS") == []


# The real rollback, over a world its saves hold and whose movement is rolled. What is
# rolled in a frame has to come out the same when a replay plays that frame again.
ROLLED = """
Network.sharedDice, Network.inputEpoch, serverLink.FILL_AFTER_MS = true, 7, 1e9
local untagged = onRemoteInputsG
onRemoteInputsG = function(slot, d) d.epoch = 7; return untagged(slot, d) end
world[1].s = {}
for class = 0, 9 do world[1].s[class] = { 1000 + class, 77 * (class + 1) } end
prng = {
    get_pair = function(_, class) return world[1].s[class][1], world[1].s[class][2] end,
    set_pair = function(_, class, a, b) world[1].s[class] = { a, b } end,
}
local plainStep = step
function step()
    plainStep()
    for class = 0, 1 do
        local s = world[1].s[class]
        world[1].s[class] = { s[2] * -0x2c7cc17fb0b3a8b5, ((s[2] - s[1]) << 27) | ((s[2] - s[1]) >> 37) }
        world[class + 1].vx = world[class + 1].vx + (s[1] & 7) / 1024
    end
end
set_callback(function() module.noteDraws() end, ON.POST_UPDATE)
"""


@pytest.mark.parametrize("flag", ["drill=1\ncorrect=1", "predict=4\nevery=1\ncorrect=0"])
def test_a_game_that_drills_or_guesses_rolls_what_one_that_does_not_rolls(tmp_path, flag):
    worlds = []
    for name, given in (("a", flag), ("b", None)):
        (tmp_path / name).mkdir()
        rt = three.rollback_rt(tmp_path / name, given)
        rt.execute(ROLLED)
        net.drive(rt, 600, delayed=given == flag and "predict" in flag)
        upto = net.run_to(rt, 650 if not worlds else worlds[0][0])
        assert upto >= 600 and rt.eval("#errors") == 0 and rt.eval("module.dice.frames") > 0
        worlds.append((upto, net.world(rt)))
        if given == flag:
            assert rt.eval("Rollback.stats.replays") >= 2 and rt.eval("Rollback.stats.failed") == 0
    assert worlds[0] == worlds[1]


# ------------------------------------------------------------------ what the log says


def test_the_server_names_a_stream_drawn_from_differently_since_the_last_check():
    room = Room()
    room.games[2].execute("drawn[150] = 2")
    room.play(130)
    assert room.lines(5, "STREAMS") == []
    room.play(400)
    lines = room.lines(5, "STREAMS")
    assert len(lines) == 1 and "3:240" in lines[0] and lines[0].endswith("slot 2 c1"), lines


def test_each_check_is_about_the_frames_since_the_last():
    room = Room()
    room.games[2].execute("drawn[150] = 2")
    room.play(220)
    a, b = (list(room.games[n].eval("module.draws()").values()) for n in (1, 2))
    assert [c for c in range(10) if a[c] != b[c]] == [1]
    room = Room()
    room.games[2].execute("drawn[150] = 2")
    room.play(300)
    a, b = (list(room.games[n].eval("module.draws()").values()) for n in (1, 2))
    assert a == b


def test_a_screen_drawn_differently_is_no_difference():
    room = Room()
    room.games[1].execute("between.all = 3")
    room.play(400)
    assert room.lines(5, "STREAMS") == []


def test_the_floors_last_line_says_what_was_drawn_between_frames():
    room = Room()
    room.games[1].execute("between.all = 1")
    room.play(100)
    for slot in (1, 2):
        room.games[slot].execute("module.tellFloor(); module.tellFloor()")
    said = room.lines(1, "DICE")
    assert len(said) == 1 and "on 100 frames" in said[0] and "c1 on 99" in said[0] and "c2 on 99" in said[0], said
    assert "between" not in room.lines(2, "DICE")[0]


def test_leaving_a_floor_writes_them():
    room = Room()
    room.play(100)
    rt = room.games[1]
    rt.execute("local plain = get_local_state; get_local_state = function() local s = plain(); s.loading = 1; return s end")
    rt.execute("preUpdateG(); preUpdateG()")
    assert len(room.lines(1, "DICE")) == 1


def test_a_game_that_cannot_set_them_says_so_once_and_plays_on():
    room = Room()
    room.games[2].execute("prng.set_pair = function() error('no such thing') end")
    room.play(300)
    assert len(room.lines(2, "could not be set")) == 1
    assert room.games[2].eval("#errors") == 0


def test_what_was_drawn_is_read_after_a_hosted_mods_own_callbacks():
    at = net.INPUT_SYNC.index('module.ordered(ON.POST_UPDATE, "inputSync:dice", function()')
    call = net.INPUT_SYNC[at:net.INPUT_SYNC.index("\nend\n", at)]
    assert "module.noteDraws)" in call and call.endswith("end, true)"), "a tail of the pass"


def test_the_gate_sets_them_before_anything_in_the_frame_rolls():
    source = net.INPUT_SYNC[net.INPUT_SYNC.index("local function preUpdate()"):]
    roll = source.index("module.rollDice, replaying")
    for later in ("filterGameplayInput(coopIndex, value)", "dropGoneKit, coopIndex", "player:kill(false, nil)",
                  "module.settleSupplies, replaying", "module.sendChecksum()"):
        assert roll < source.index(later), later
    for held in ("return true -- a reset/rebase warp", "requestFill(netSlot)\n                end\n                return true",
                 "serverLink.WAIT_MAX_MS then\n                return true"):
        assert source.index(held) < roll, held


# ------------------------------------------------------------------ agreed by the room


def room_with(*without, sim=True, late=False):
    server = relay.Recorder()
    hello = {"inputv": 1, "supplyv": 1, "healthv": 1, "floorv": 1, "gearv": 1}
    has = lambda who: {} if who in without else {"dicev": 1}
    if sim:
        server.on_create(relay.hello("create", "sim", 200, sim=1, **hello, **has("sim")), relay.addr(200))
        room = next(iter(server.rooms.values()))
        first = 1
    else:
        server.on_create(relay.hello("create", "p1", 201, **hello, **has("p1")), relay.addr(201))
        room = next(iter(server.rooms.values()))
        first = 2
    for n in range(first, 3):
        server.on_join(relay.hello("join", f"p{n}", 200 + n, room=room.code, **hello, **has(f"p{n}")),
                       relay.addr(200 + n))
    server.start_run(room)
    return relay.run_starts(server, room.clients["p1"])[-1]


@pytest.mark.parametrize("sim", [True, False])
def test_a_room_shares_them_when_every_game_can(sim):
    assert room_with(sim=sim).get("dicev") == 1


@pytest.mark.parametrize("who", ["sim", "p1", "p2"])
def test_one_game_that_does_not_keeps_the_whole_room_out(who):
    start = room_with(who)
    assert "dicev" not in start and start.get("healthv") == 1, "and nothing else is lost"
