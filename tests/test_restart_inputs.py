"""QVVL, dev111. A Quick Restart and an Instant Restart both use screen 1.

On the latter's frame 6 the server and player 2 had 31 inputs from player 1
spanning 0..234. Only the six neutral frames belonged there. Recreate that
packet order through the game's real queued network handler and input buffer.
The example button values are synthetic. No controller trace was recorded.
"""
import json
from types import SimpleNamespace

import lupa
import pytest

import test_mod_signature as signature
import test_server_mode as game
import test_sim_server as relay
import test_trace_arming as trace
import fake_player


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "Mods/Packs/fyi.modded-online").mkdir(parents=True)
    rt = lupa.LuaRuntime(unpack_returned_tuples=True)
    rt.execute(signature.ENV + """
        sent, starts, notices = {}, 0, {}
        function toast(s) notices[#notices+1]=s end
        function set_callback(fn, event)
            if event == ON.GUIFRAME and not tick then tick=fn end
        end
        function udp_listen(_, _, fn) receive=fn; return {} end
        function udp_send(_, _, data) sent[#sent+1]=NetJson.decode(data) end
    """)
    rt.execute((game.PACK / 'src/json.lua').read_text(encoding='utf-8'))
    rt.execute(game.NET_CORE)
    # Run through the actual epoch assignment and session reset, stopping
    # before the game-specific roster installation and warp.
    start_head = game.extract(game.EVENT_SYNC, "local function onRunStart(payload)")
    start_head = start_head[:start_head.index("    module.enforceRoster()")] + "end\n"
    rt.execute("""
        module, serverLink = {rxCount=0, menuAhead={}}, {}
        MIN_INPUT_DELAY, MAX_INPUT_DELAY = 3, 20
        InputSync=module
        function module.coverable() return true end
        function set_adventure_seed() end
    """ + game.extract(game.INPUT_SYNC, "function module.beginSession(slots, delay, order)")
       + game.extract(game.INPUT_SYNC, "function module.acceptInputs(netSlot, s, base, frames)")
       + game.extract(game.INPUT_SYNC, "local function onRemoteInputs(netSlot, data)")
       + game.extract(game.INPUT_SYNC, "local function onFill(msg)")
       + game.extract(game.EVENT_SYNC, "function module.runTokenOf(seed)")
       + start_head + """
        Network.onState(onRemoteInputs)
        Network.onServerMessage("fill", onFill)
        Network.onEvent("run_start", function(p)
            starts=starts+1
            onRunStart(p)
            seq, offset=1,6
            buf={}
            inputBuf[1][1]=buf
            for i=0,5 do buf[i]=0 end
        end)
        function connect() Network.connect({t="join"}) end
        connect()
    """)
    return rt


def pump(rt, *packets):
    for packet in packets:
        rt.globals().receive(json.dumps(packet))
    rt.globals().tick()


def joined(version=relay.srv.SERVER_VERSION, base=0):
    return dict(t="joined", room="TEST", slot=2, srv=version, base=base)


def start(seq, **kw):
    p = dict(seed=[1, 2], slots={"1": "A", "2": "B"}, delay=6, **kw)
    return dict(t="event", k="run_start", slot=0, seq=seq, p=p)


def window(high, buttons, **kw):
    return dict(t="state", slot=1, d=dict(s=1, f=high-21, i=[buttons]*22, **kw))


def test_legacy_relay_cannot_open_an_unsafe_room_even_with_a_queued_start(client):
    pump(client, joined("1.0.18"), start(1), start(2),
         *(window(high, 0) for high in range(231, 235)))
    assert client.eval("starts") == 0, "both runs reused untagged screen 1"
    assert not client.eval("Network.isActive()")
    assert "1.0.18" in client.eval("Network.lastError")
    assert relay.srv.SERVER_VERSION in client.eval("Network.lastError")
    assert client.eval("sent[#sent].t") == "leave"
    # A connection retry to an updated server must work in this game session.
    client.execute("connect()")
    pump(client, joined(), start(1, epoch=1))
    assert client.eval("starts") == 1 and client.eval("Network.isInRun()")


def test_in_another_room_they_ask_for_a_run_of_that_room(client):
    """...and not for the one after a run that they have missed in the room before: the relay would not hear of it."""
    pump(client, joined())
    client.execute("Network.otherRun = 7; Network.leave(); sent = {}; connect()")
    pump(client, joined())
    client.execute("Network.requestRestart('r1', 'camp')")
    assert client.eval("sent[#sent].t") == "restart" and client.eval("sent[#sent].e") is None


@pytest.mark.parametrize("payload", [{}, {"epoch": 1}, {"epoch": "2"}])
def test_a_relay_version_alone_cannot_guarantee_a_fresh_run(client, payload):
    pump(client, joined(), start(1, epoch=1))
    pump(client, start(2, **payload), start(3, epoch=3))
    assert client.eval("starts") == 1
    assert not client.eval("Network.isActive()")
    assert "run ID" in client.eval("Network.lastError")


def test_a_start_before_the_join_reply_waits_for_the_handshake(client):
    pump(client, start(1, epoch=1))
    assert client.eval("starts") == 0
    pump(client, joined())
    assert client.eval("starts") == 1


def test_a_newer_relay_can_prove_compatibility(client):
    pump(client, joined("1.1.0"), start(1, epoch=1))
    assert client.eval("starts") == 1
    assert client.eval("Network.inputEpoch") == 1


def test_server_doors_are_negotiated_for_each_start(client):
    assert client.eval("sent[1].floorv, sent[1].gearv, sent[1].supplyv, sent[1].healthv, sent[1].goldv") == (1, 1, 1, 1, 1)
    pump(client, joined(), start(1, epoch=1, host=5, floorv=1, gearv=1))
    assert client.eval("Network.serverFloors, Network.serverGear") == (True, True)
    pump(client, start(2, epoch=2, host=5, floorv=1))
    assert client.eval("Network.serverFloors, Network.serverGear") == (True, False)
    pump(client, start(3, epoch=3, host=1))
    assert client.eval("Network.serverFloors, Network.serverGear") == (False, False)


def test_server_supplies_are_negotiated_for_each_start(client):
    pump(client, joined(), start(1, epoch=1, host=5, supplyv=1))
    assert client.eval("Network.serverSupplies, Network.serverHealth, Network.serverFloors") == (True, False, False)
    pump(client, start(2, epoch=2, host=5, supplyv=1, healthv=1))
    assert client.eval("Network.serverSupplies, Network.serverHealth") == (True, True)
    pump(client, start(3, epoch=3, host=5, floorv=1, gearv=1, healthv=1))
    assert client.eval("Network.serverSupplies, Network.serverHealth") == (False, False)


def test_taking_spelunkers_is_negotiated_for_each_start(client):
    assert client.eval("sent[1].takev") == 2
    pump(client, joined(), start(1, epoch=1, host=5, takev=1))
    assert client.eval("Network.serverTakes, Network.serverSupplies") == (True, False)
    pump(client, start(2, epoch=2, host=5, supplyv=1))
    assert client.eval("Network.serverTakes, Network.serverSupplies") == (False, True)


def test_putting_the_world_right_is_negotiated_for_each_start(client):
    assert client.eval("sent[1].worldv") == 2
    pump(client, joined(), start(1, epoch=1, host=5, worldv=1))
    assert client.eval("Network.serverWorld, Network.serverTakes") == (True, False)
    pump(client, start(2, epoch=2, host=5, takev=1))
    assert client.eval("Network.serverWorld, Network.serverTakes") == (False, True)


def test_the_gold_is_negotiated_for_each_start(client):
    pump(client, joined(), start(1, epoch=1, host=5, goldv=1))
    assert client.eval("Network.serverGold, Network.serverSupplies") == (True, False)
    pump(client, start(2, epoch=2, host=5, supplyv=1))
    assert client.eval("Network.serverGold, Network.serverSupplies") == (False, True)
    pump(client, start(3, host=5, goldv=1))
    assert client.eval("Network.serverGold") is False, "not without scoped inputs"


def test_the_shared_dice_are_negotiated_for_each_start(client, tmp_path):
    assert client.eval("sent[1].dicev") == 1
    pump(client, joined(), start(1, epoch=1, dicev=1))
    assert client.eval("Network.sharedDice") is True, "with no simulation server too"
    pump(client, start(2, epoch=2, host=5))
    assert client.eval("Network.sharedDice") is False


def test_a_late_players_input_is_decided_in_runs_where_every_game_knows_of_it(client):
    assert client.eval("sent[1].coverv") == 1
    pump(client, joined(), start(1, epoch=1, coverv=1))
    assert client.eval("Network.lateInputs") is True, "with no simulation server too"
    pump(client, start(2, epoch=2, host=5))
    assert client.eval("Network.lateInputs") is False
    pump(client, start(3, coverv=1))
    assert client.eval("Network.lateInputs") is False, "no input epoch: a relay of old"


def test_one_file_keeps_a_whole_room_waiting_for_the_late(client, tmp_path):
    client.execute("PackPath = function(name) return '%s/' .. name end" % tmp_path.as_posix())
    (tmp_path / "mo_nocover.on").write_text("")
    client.execute("Network.leave(); sent = {}; connect()")
    assert client.eval("sent[#sent].t") == "join"
    assert client.eval("sent[#sent].coverv") is None and client.eval("sent[#sent].worldv") == 2


def test_one_file_keeps_a_whole_room_on_its_own_dice(client, tmp_path):
    client.execute("PackPath = function(name) return '%s/' .. name end" % tmp_path.as_posix())
    (tmp_path / "mo_nodice.on").write_text("")
    client.execute("Network.leave(); sent = {}; connect()")
    assert client.eval("sent[#sent].t") == "join"
    assert client.eval("sent[#sent].dicev") is None and client.eval("sent[#sent].healthv") == 1


def test_one_file_keeps_a_whole_room_from_taking(client, tmp_path):
    client.execute("PackPath = function(name) return '%s/' .. name end" % tmp_path.as_posix())
    (tmp_path / "mo_notake.on").write_text("")
    client.execute("Network.leave(); sent = {}; connect()")
    assert client.eval("sent[#sent].t") == "join"
    assert client.eval("sent[#sent].takev") is None and client.eval("sent[#sent].dicev") == 1


def test_one_file_keeps_a_whole_room_from_having_its_world_put_right(client, tmp_path):
    client.execute("PackPath = function(name) return '%s/' .. name end" % tmp_path.as_posix())
    (tmp_path / "mo_noworld.on").write_text("")
    client.execute("Network.leave(); sent = {}; connect()")
    assert client.eval("sent[#sent].t") == "join"
    assert client.eval("sent[#sent].worldv") is None and client.eval("sent[#sent].takev") == 2


def test_a_late_join_drops_pre_baseline_events_and_does_not_rewind(client):
    pump(client, start(6), start(9, epoch=9), joined(base=8))
    pump(client, joined("1.0.18"), start(10, epoch=10))
    assert client.eval("starts") == 2
    assert client.eval("Network.inputEpoch") == 10
    assert client.eval("Network.serverVersion") == relay.srv.SERVER_VERSION


def test_same_screen_restart_takes_only_the_new_runs_inputs(client):
    pump(client, start(10, epoch=10), joined(base=9))
    assert client.eval("starts") == 1
    pump(client, start(11, epoch=11), start(11, epoch=11),
         *(window(high, 0, epoch=10) for high in range(231, 235)),
         dict(t="fill", slot=1, s=1, f=210, i=[0]*25, epoch=10))
    assert client.eval("starts") == 2
    assert dict(client.globals().buf) == dict.fromkeys(range(6), 0)
    pump(client, *(window(high, 1, epoch=11) for high in range(231, 235)))
    assert all(client.globals().buf[f] == 1 for f in range(210, 235))


def test_restarts_from_the_bundled_relay_reach_the_lua_gate(client):
    server = relay.Recorder()
    room = relay.modern_room(server)
    peer = room.clients["p2"]
    pump(client, *(p for p in server.to(peer) if p["t"] == "joined"))
    assert client.eval("sent[1].inputv") == 1
    for seed in ([0x50CAA3C9, 0x49C00F95], [0xFF7697F7, 0x874C06AF]):
        server.sent.clear()
        server.start_run(room, seed=seed)
        pump(client, *server.to(peer))
        assert client.eval("Network.inputEpoch") == room.input_epoch
    assert client.eval("starts") == 2
    server.sent.clear()
    for epoch, buttons in ((1, 0), (2, 1)):
        for high in range(231, 235):
            msg = window(high, buttons, epoch=epoch)
            relay.send_from(server, room, "p1", dict(t="state", d=msg["d"]))
    pump(client, *server.to(peer))
    assert client.eval("module.rxCount") == 4
    assert all(client.globals().buf[f] == 1 for f in range(210, 235))


def notices(client, last, screen=11):
    """What this game says as `clock` is 5000 and it is about to load the camp, or another screen."""
    client.globals().next_one = screen
    client.execute("""
        clock = 5000
        function get_ms() clock = clock + 1; return clock end
        SCREEN = { CAMP = 11 }
        function get_local_state() return { screen = 14, screen_next = next_one, loading = 2 } end
        sent = {}
    """)
    client.eval("Network.sendLoadingNotice")(last)
    return [{k: v for k, v in m.items() if k not in ("room", "cid", "h")} for m in client.globals().sent.values()]


@pytest.mark.parametrize("last", [None, True])
def test_a_game_in_a_run_says_that_it_loads(client, last):
    """With its clock, so that what was sent before that and comes later says nothing (server.py, is_back)."""
    pump(client, joined(), start(1, epoch=1))
    said = notices(client, last, screen=12)
    assert said == ([dict(t="loading", at=5001, b=1)] * 2 if last else [dict(t="loading", at=5001)])


def test_and_that_it_is_the_camp(client):
    """That is no floor of the run, so no input ends it. A game that takes long for the camp was out of the room after 20 s. (dev133)"""
    pump(client, joined(), start(1, epoch=1))
    assert notices(client, None) == [dict(t="loading", at=5001)]
    assert notices(client, True) == [dict(t="loading", at=5001, b=1, o=11)] * 2


@pytest.mark.parametrize("last", [None, True])
def test_but_not_to_an_older_relay(client, last):
    pump(client, joined("1.0.36"), start(1, epoch=1))
    assert notices(client, last) == ([dict(t="loading", at=5001, b=1)] * 2 if last else [dict(t="loading", at=5001)])


def test_and_so_does_one_in_the_camp_or_on_the_death_screen(client):
    """Until dev132 it said nothing there, and a machine that needed long for the camp was out of the room. (dev133)"""
    assert client.eval("sent[1].loadv") == 1
    pump(client, joined())
    assert client.eval("Network.phase") == "lobby"
    assert notices(client, True) == [dict(t="loading", at=5001, b=1, o=11)] * 2
    assert notices(client, None) == [], "a fade alone keeps nobody waiting here"


@pytest.mark.parametrize("why", ["relay", "server", "alone", "the line is gone"])
def test_but_not_if_nobody_could_end_that(client, why):
    """A relay before 1.0.37 waits the whole minute for whoever says it, until input comes. And nobody waits for a server's game."""
    if why != "alone":
        pump(client, joined("1.0.36" if why == "relay" else relay.srv.SERVER_VERSION))
    if why == "server":
        client.execute("Network.serverMode = {}")
    if why == "the line is gone":
        client.execute("Network.phase = 'connecting'")
    assert notices(client, True) == []


def test_the_end_of_a_run_has_the_clock_too(client):
    pump(client, joined(), start(1, epoch=1))
    client.execute("clock = 700; function get_ms() return clock end; sent = {}; Network.endMyRun(3, 512)")
    said = client.eval("sent[1]")
    assert said.t == "endrun" and [said.e, said.s, said.f, said.at] == [1, 3, 512, 700]
    client.execute("clock = 5000; tick()")
    again = client.eval("sent[#sent]")
    assert again.t == "endrun" and again.at == 700, "from then, also if it is said again"


def test_unattended_server_rejects_old_relay_before_publishing_a_room(client, tmp_path):
    client.execute("Network.serverMode={}")
    pump(client, joined("1.0.18"))
    assert not (tmp_path / "Mods/Packs/fyi.modded-online/mo_server_room.txt").exists()
    assert "1.0.18" in (tmp_path / "modded_online_connect.log").read_text(encoding="utf-8")
    client.execute("connect()")
    pump(client, joined())
    assert client.eval("Network.phase") == "lobby"
    assert (tmp_path / "Mods/Packs/fyi.modded-online/mo_server_room.txt").read_text().strip() == "TEST"


def test_the_test_player_keeps_the_relay_in_scoped_mode(monkeypatch):
    monkeypatch.setattr(fake_player, "log", lambda *_: None)
    bot = fake_player.FakePlayer(SimpleNamespace(host="localhost", port=0, room="test",
                                                 mod="m", modv="v", hold=1, name="bot"))
    sent = []
    bot.send = sent.append
    bot.send_join()
    assert sent[-1].get("inputv") == 1
    bot.on_event(start(11, epoch=11))
    bot.on_event(start(10, epoch=10))  # reordered first delivery
    bot.on_peer_state(window(234, 0, epoch=10)["d"])
    assert bot.window is None
    bot.on_peer_state(dict(s=1, f=0, i=[0]*7, epoch=11))
    assert bot.window["d"]["epoch"] == 11 and bot.window["d"]["f"] == 0


def test_logs_name_the_run_and_do_not_guess_a_cause_from_positions(tmp_path):
    rt = trace.runtime(tmp_path)
    rt.execute("Network.inputEpoch=481; Network.serverFloors=true; Network.serverGear=true; Network.serverSupplies=true; DesyncLog.init(); "
               "DesyncLog.positionDesync('1:480',1,2,3,1)")
    text = (tmp_path / "desync_log.txt").read_text(encoding="utf-8")
    assert "inputepoch=481\n" in text
    assert "serverfloors=on\n" in text
    assert "servergear=on\n" in text
    assert "serversupplies=on\n" in text
    assert "POSITION DESYNC at 1:480" in text and "a mod moved" not in text
