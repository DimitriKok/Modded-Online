"""Normal floor exits in a simulation room. In QVVL, on all six transitions
through 2-3, both clients reached generation without the host seed. Give
the simulation game the final say while the door is still held.
"""
import json
from types import SimpleNamespace

import pytest

import test_sim_server as relay
import test_transition_barrier as door
import test_floor_seed as seeds
import fake_player

A = 0x0F3964D2
B = 0x6C82771F


def room_with_door(gear=0):
    server = relay.Recorder()
    server.on_create(relay.hello("create", "sim", 200, sim=1, inputv=1, floorv=1, gearv=gear), relay.addr(200))
    room = next(iter(server.rooms.values()))
    for n in (1, 2):
        hello = relay.hello("join", f"p{n}", 200 + n, room=room.code, inputv=1, floorv=1, gearv=gear)
        server.on_join(hello, relay.addr(200 + n))
    server.start_run(room, seed=[A, B])
    return server, room


def send(server, room, cid, k, p, epoch=None):
    c = room.clients[cid]
    relay.send_from(server, room, cid, dict(t="event", k=k, p=p, cseq=c.next_client_seq,
                                           epoch=room.input_epoch if epoch is None else epoch))


def decision(s=2, e=1):
    return dict(s=s, e=e, k=1, w=1, l=2, t=1, a=A, b=B,
                kit={"1": [0, 0, 0, 565], "2": [4, 4, 3, 0]})


def ready(server, room, cid, s=2):
    send(server, room, cid, "tready", dict(s=s, e=room.input_epoch, k=1))


def grants(server, room):
    return server.events(room.clients['p1'], "floor_go")


def test_only_the_live_server_can_release_once_after_the_players_are_ready():
    server, room = room_with_door()
    assert relay.run_starts(server, room.sim)[-1].get("floorv") == 1
    ready(server, room, "p1")
    send(server, room, "sim", "floor_go", decision())  # missing slot 2
    assert not grants(server, room)
    ready(server, room, "p2")
    send(server, room, "p1", "floor_go", decision())
    send(server, room, "sim", "floor_go", decision(), epoch=0)
    send(server, room, "sim", "floor_go", decision(e=0))
    send(server, room, "sim", "floor_go", decision(s=4))
    assert not grants(server, room)
    send(server, room, "sim", "floor_go", decision())
    send(server, room, "sim", "floor_go", dict(decision(), l=3))
    assert grants(server, room) == [decision()]
    for cid in ("p1", "p2"):
        ready(server, room, cid, 4)
    send(server, room, "sim", "floor_go", decision(s=4))
    assert len(grants(server, room)) == 2


@pytest.mark.parametrize("bad", [dict(w=-1), dict(l=False), dict(a=1.5), dict(b=2**63),
                                dict(kit={"1": [0, 1, -1, 0]}), dict(kit={"5": [1, 2, 3, 4]}),
                                dict(tt=-1), dict(tt=2**32), dict(tt=1.5), dict(tt=True), dict(tt="9")])
def test_rejected_packets_leave_the_reliable_channel_usable(bad):
    server, room = room_with_door()
    for cid in ("p1", "p2"):
        ready(server, room, cid)
    send(server, room, "sim", "floor_go", dict(decision(), **bad))
    assert not grants(server, room)
    send(server, room, "sim", "floor_go", decision())
    assert grants(server, room) == [decision()]


def test_departure_and_waiting_joiner_do_not_block_a_floor_but_restarts_reset_readiness():
    server, room = room_with_door()
    ready(server, room, "p1")
    relay.send_from(server, room, "p2", {"t": "endrun"})
    server.on_join(relay.hello("join", "late", 208, room=room.code, inputv=1, floorv=1), relay.addr(208))
    assert room.clients["late"].left_run
    send(server, room, "sim", "floor_go", decision())
    assert len(grants(server, room)) == 1
    server.start_run(room, seed=[A, B])
    fresh = decision(e=room.input_epoch)
    ready(server, room, "p2")
    send(server, room, "p1", "tready", dict(k=1, s=2, e=1), epoch=1)
    send(server, room, "sim", "floor_go", fresh)
    assert len(grants(server, room)) == 1
    ready(server, room, "p1")
    send(server, room, "sim", "floor_go", fresh)
    assert grants(server, room)[-1] == fresh


def test_legacy_rooms_and_a_server_that_steps_out_cannot_issue_orders():
    server = relay.Recorder()
    room = relay.modern_room(server)
    server.start_run(room)
    assert 'floorv' not in relay.run_starts(server, room.sim)[-1]
    send(server, room, "sim", "floor_go", decision())
    assert not grants(server, room)
    server, room = room_with_door()
    ready(server, room, "p1")
    ready(server, room, "p2")
    relay.send_from(server, room, "sim", {"t": "resign"})
    send(server, room, "sim", "floor_go", decision())
    assert not grants(server, room)


def machine(slot):
    rt = door.runtime()
    rt.execute((door.PACK / "src/json.lua").read_text(encoding="utf-8"))
    rt.globals().mySlot = slot
    rt.execute("""
        Network.inputEpoch, Network.serverFloors = 1, true
        Network.slot, host, screen = mySlot, 5, 2
        Network.hostSlot = function() return host end
        Network.isWorldHost = function() return host==mySlot end
        Network.isServer = function() return mySlot==5 end
        Network.flushEvents = function() flushed=#sent end
        gone = {} -- slot -> the screen they left on
        InputSync = {
            position = function() return screen, 90 end,
            inRoster = function(n) return n==1 or n==2 end,
            isGone = function(n) return gone[n] ~= nil end,
            isBuiltWith = function(n) return gone[n] == nil or gone[n] >= screen end,
            serverWaitable = function() return mySlot~=5 end,
            wiped = function() return false end,
        }
        st=stateTable
        st.level_count, st.world_next, st.level_next, st.theme_next=1,1,2,1
        inv={{health=0,bombs=0,ropes=0,time_of_death=565,money=0},
             {health=4,bombs=4,ropes=3,time_of_death=0,money=700}}
        st.items={player_inventory=inv}
        a,b,sets=0x0F3964D2,0x6C82771F,0
        function get_adventure_seed() return a,b end
        function set_adventure_seed(u,v) a,b,sets=u,v,sets+1 end
        hostSeeds,levelOrdinal={},1
    """)
    return rt


def deliver(rt, kind, payload, slot):
    fn = "module.onTransitionReady" if kind == "tready" else "module.onFloorGo"
    parsed, error = rt.eval("NetJson.decode")(json.dumps(payload))
    assert error is None
    rt.eval(fn)(parsed, slot)


def outgoing(rt, n=1):
    return json.loads(rt.eval(f'NetJson.encode(sent[{n}])'))


def test_three_games_use_the_servers_route_and_transfer_before_the_engine_step():
    server, room = room_with_door()
    p1, p2, sim = (machine(slot) for slot in (1, 2, 5))
    # One client would take a different branch and carry a stale kit.
    p2.execute("""
        st.world_next, st.level_next, st.theme_next=2,1,3
        b=b+17; inv[1].health=2; inv[1].time_of_death=0
        inv[2].bombs=0; inv[2].ropes=1; inv[2].money=920
    """)
    door.leaving(sim)
    assert door.held(sim)
    for cid, rt in [("p1", p1), ("p2", p2)]:
        door.leaving(rt)
        assert door.held(rt)
        msg = outgoing(rt)
        assert msg["k"] == "tready" and msg["p"] == dict(e=1, k=1, s=2)
        send(server, room, cid, **msg)
    for evt in server.to(room.sim):
        if evt.get("k") == "tready":
            for rt in (p1, p2, sim):
                deliver(rt, evt["k"], evt["p"], evt["slot"])
    door.frame(p1)
    assert door.held(p1)
    door.frame(sim)
    assert not door.held(sim)
    assert sim.eval("flushed") == 1  # before the server blocks on its load
    assert outgoing(sim) == dict(k="floor_go", p=decision())
    send(server, room, "sim", **outgoing(sim))
    grant, = grants(server, room)
    for rt in (p1, p2):
        deliver(rt, "floor_go", grant, 5)
        door.frame(rt)
        assert not door.held(rt)
        assert rt.eval("st.world_next, st.level_next, st.theme_next") == (1, 2, 1)
        assert rt.eval("inv[1].health, inv[1].time_of_death, inv[2].bombs, inv[2].ropes") == (0, 565, 4, 3)
        assert rt.eval("st.loading") == 2
        rt.execute(seeds.extract("local function enforceLevelSeed(beforeLoad)") + """
            enforceLevelSeed(true)
            b=b+a
            enforceLevelSeed()
        """)
        assert rt.eval("b") == A + B
    assert p1.eval("sets") == 0  # an in-step client never reseeds
    assert p2.eval("sets") == 1 and p2.eval("inv[2].money") == 920


TIMED = """
    Network.takesRunTime = function() return true end
    told = {} -- (what the hosted mods' clock and dice go by)
    Determinism = { timeIs = function(total) told[#told + 1] = total end }
    DesyncLog.event = function(...) logLines[#logLines + 1] = string.format(...) end
"""


def times(rt, *frames):
    rt.execute("st.time_total = %d" % frames)


@pytest.mark.parametrize("ahead", [-37, -1, 1, 20])
def test_the_runs_time_is_the_servers_on_every_game(ahead):
    """One party was through the last door some frames before the others. Until dev138 the run's time stayed another one on that game, and everything that hosted mods roll and time
    goes by it. (dev139)"""
    server, room = room_with_door()
    p1, p2, sim = (machine(slot) for slot in (1, 2, 5))
    for rt, time in ((p1, 900), (p2, 900 + ahead), (sim, 900)):
        rt.execute(TIMED)
        times(rt, time)
        door.leaving(rt)
        assert door.held(rt)
    for cid, rt in (("p1", p1), ("p2", p2)):
        send(server, room, cid, **outgoing(rt))
    for evt in server.to(room.sim):
        if evt.get("k") == "tready":
            deliver(sim, evt["k"], evt["p"], evt["slot"])
    door.frame(sim)
    assert outgoing(sim)["p"] == dict(decision(), tt=900)
    send(server, room, "sim", **outgoing(sim))
    grant, = grants(server, room)
    for rt in (p1, p2):
        deliver(rt, "floor_go", grant, 5)
        door.frame(rt)
        assert not door.held(rt) and rt.eval("st.time_total") == 900
    said = "the run's time is 900 in this room, and was %d here: put right" % (900 + ahead)
    assert list(p2.eval("told").values()) == [900] and said in list(p2.eval("logLines").values())
    for rt in (p1, sim):  # (a game that agrees is never written to)
        assert list(rt.eval("told").values()) == [] and not [line for line in rt.eval("logLines").values() if "run's time" in line]
    times(p2, 901)  # (it goes on with the next floor)
    door.frame(p2)
    assert p2.eval("st.time_total") == 901 and list(p2.eval("told").values()) == [900]


@pytest.mark.parametrize("since", [0, 2])
@pytest.mark.parametrize("mine, right", [(880, 900), (900, 880), (3, 0), (900, 900)])
def test_the_relays_word_about_the_runs_time_is_a_difference(mine, right, since):
    """...to what this game has said as it came to the door, like all that the relay says of a count: if something has gone on here since, that stays."""
    rt = machine(1)
    rt.execute(TIMED + """
        host, Network.refereed, Network.refLevel = 1, true, 3
        function PackPath(name) return "/nowhere/" .. name end
    """)
    times(rt, mine)
    door.leaving(rt)
    assert door.held(rt) and outgoing(rt)["p"]["v"]["tt"] == mine
    times(rt, mine + since)
    deliver(rt, "floor_go", dict(decision(), tt=right), 0)
    door.frame(rt)
    assert not door.held(rt) and rt.eval("st.time_total") == right + since
    assert list(rt.eval("told").values()) == ([right + since] if mine != right else [])
    assert ("the run's time %d -> %d" % (mine, right) in list(rt.eval("logLines").values())[-1]) == (mine != right)


def test_it_is_never_less_than_nothing():
    """A mod has set the run's time back meanwhile."""
    rt = machine(1)
    rt.execute(TIMED + """
        host, Network.refereed, Network.refLevel = 1, true, 3
        function PackPath(name) return "/nowhere/" .. name end
    """)
    times(rt, 900)
    door.leaving(rt)
    times(rt, 5)
    deliver(rt, "floor_go", dict(decision(), tt=880), 0)
    door.frame(rt)
    assert not door.held(rt) and rt.eval("st.time_total") == 0


def test_a_relay_before_1_0_40_says_no_time():
    """...and is told none (Network.takesRunTime). Then it stays what it is here."""
    for takes in (True, False):
        rt = machine(1)
        rt.execute(TIMED + """
            host, Network.refereed, Network.refLevel = 1, true, 3
            function PackPath(name) return "/nowhere/" .. name end
        """ + ("" if takes else "Network.takesRunTime = function() return false end"))
        times(rt, 880)
        door.leaving(rt)
        assert ("tt" in outgoing(rt)["p"]["v"]) == takes
        deliver(rt, "floor_go", decision(), 0)
        door.frame(rt)
        assert not door.held(rt) and rt.eval("st.time_total") == 880 and list(rt.eval("told").values()) == []


def test_a_decision_with_a_time_that_makes_no_sense_is_none():
    for bad in (-1, 2**32, 1.5, "9", True):
        rt = machine(1)
        rt.execute(TIMED)
        times(rt, 900)
        door.leaving(rt)
        deliver(rt, "floor_go", dict(decision(), tt=bad), 5)
        door.frame(rt)
        assert door.held(rt) and rt.eval("st.time_total") == 900
        deliver(rt, "floor_go", dict(decision(), tt=905), 5)
        door.frame(rt)
        assert not door.held(rt) and rt.eval("st.time_total") == 905


def test_wrong_sender_old_order_and_other_screen_cannot_override_a_hold():
    rt = machine(1)
    door.leaving(rt)
    deliver(rt, "tready", dict(e=1, k=1, s=2), 2)
    deliver(rt, "tready", dict(e=1, k=1, s=2), 5)
    for slot, plan in [(1, decision()), (2, decision()), (5, decision(s=4)), (5, decision(e=0))]:
        deliver(rt, "floor_go", dict(plan, l=99), slot)
    door.frame(rt)
    assert door.held(rt)
    deliver(rt, "floor_go", decision(), 5)
    deliver(rt, "floor_go", dict(decision(), l=99), 5)
    door.frame(rt)
    assert not door.held(rt) and rt.eval("st.level_next") == 2
    rt.execute("inv[2].bombs=1")
    door.frame(rt)
    assert rt.eval("inv[2].bombs") == 1


def test_a_promoted_player_can_continue_and_a_warp_wins_over_the_decision():
    rt = machine(1)
    door.leaving(rt)
    deliver(rt, "tready", dict(e=1, k=1, s=2), 2)
    rt.execute("host=1")
    door.frame(rt)
    assert not door.held(rt)
    rt = machine(1)
    door.leaving(rt)
    deliver(rt, "floor_go", dict(decision(), l=99), 5)
    door.our_warp(rt, 200)
    door.frame(rt)
    assert rt.eval("st.level_next, st.loading") == (2, 1)


def test_test_player_readies_once_per_door_and_ignores_the_old_run(monkeypatch):
    monkeypatch.setattr(fake_player, 'log', lambda *_: None)
    bot = fake_player.FakePlayer(SimpleNamespace(host="localhost", port=0, room="test",
                                                mod="m", modv="v", hold=1, name="bot"))
    sent = []
    bot.send = sent.append
    bot.send_join()
    assert sent[-1].get('floorv') == sent[-1].get('gearv') == sent[-1].get('supplyv') == sent[-1].get('healthv') == 1
    bot.slot = 2
    bot.on_event(dict(seq=5, slot=0, k="run_start", p={"epoch": 5, "floorv": 1}))
    for n, e in enumerate([1, 5, 5], 6):
        bot.on_event(dict(seq=n, slot=1, k="tready", p=dict(s=2, k=1, e=e)))
    assert [m for m in sent if m.get("k") == "tready"] == [
        dict(t="event", cseq=1, k="tready", epoch=5, p=dict(s=2, k=1, e=5))]


def test_no_floor_capability_without_all_players_and_the_simulation_game():
    server, room = room_with_door()
    room.clients["p1"].floor_capable = False
    server.start_run(room)
    assert "floorv" not in relay.run_starts(server, room.sim)[-1]
    room.clients["p1"].floor_capable = True
    server.start_run(room, sim_hosts=False)
    assert "floorv" not in relay.run_starts(server, room.clients["p1"])[-1]
    assert room.run_host_slot == 1


def test_a_late_server_uses_early_votes_once_and_keeps_full_seed_precision():
    server, room = room_with_door()
    sim, player = machine(5), machine(1)
    sim.execute("screen=1; a=math.mininteger; b=math.maxinteger")
    for i in (1, 2):
        ready(server, room, f"p{i}")
        deliver(sim, "tready", dict(e=1, k=1, s=2), i)
    sim.execute("screen=2")
    door.leaving(sim)
    door.frame(sim)
    assert not door.held(sim)
    assert sim.eval("#sent") == 1
    send(server, room, "sim", **outgoing(sim))
    grant, = grants(server, room)
    assert (grant["a"], grant["b"]) == (-(2**63), 2**63 - 1)
    door.leaving(player)
    deliver(player, "tready", dict(e=1, k=1, s=2), 2)
    deliver(player, "floor_go", grant, 5)
    door.frame(player)
    assert player.eval("a, b") == (-(2**63), 2**63 - 1)


def test_a_fresh_start_reusing_both_numbers_needs_new_votes_and_a_new_decision():
    rt = machine(1)
    door.leaving(rt)
    deliver(rt, "tready", dict(e=1, k=1, s=2), 2)
    deliver(rt, "floor_go", dict(decision(), l=17), 5)
    rt.execute("Network.inputEpoch=11; module.resetTransition()")
    door.leaving(rt)
    deliver(rt, "tready", dict(e=1, k=1, s=2), 2)
    deliver(rt, "floor_go", dict(decision(), l=18), 5)
    door.frame(rt)
    assert door.held(rt) and not rt.eval("module.transitionWaitingOnServer()")
    assert outgoing(rt, 2)["p"] == dict(e=11, s=2, k=1)
    deliver(rt, "tready", dict(e=11, k=1, s=2), 2)
    door.frame(rt)
    assert door.held(rt) and rt.eval("module.transitionWaitingOnServer()")
    deliver(rt, "floor_go", dict(decision(e=11), l=3), 5)
    door.frame(rt)
    assert not door.held(rt) and rt.eval("st.level_next") == 3
    # A mod can repeat the level_count in the same run too.
    rt.execute("screen=4")
    door.leaving(rt)
    deliver(rt, "tready", dict(e=11, k=1, s=2), 2)
    deliver(rt, "floor_go", dict(decision(e=11), l=4), 5)
    door.frame(rt)
    assert door.held(rt) and rt.eval("st.level_next") == 3


@pytest.mark.parametrize("unavailable", ["st.screen_next=14", "get_adventure_seed=nil", "st.level_next=0"])
def test_cutscenes_and_missing_state_release_the_players_without_a_rewrite(unavailable):
    server, room = room_with_door()
    sim, player = machine(5), machine(1)
    sim.execute(unavailable)
    for i in (1, 2):
        ready(server, room, f"p{i}")
        deliver(sim, "tready", dict(e=1, k=1, s=2), i)
    door.frame(sim)
    send(server, room, "sim", **outgoing(sim))
    grant, = grants(server, room)
    assert grant == dict(e=1, s=2, k=1, skip=1)
    player.execute("st.level_next=7; a=99")
    door.leaving(player)
    deliver(player, "tready", dict(e=1, k=1, s=2), 2)
    deliver(player, "floor_go", grant, 5)
    door.frame(player)
    assert not door.held(player)
    assert player.eval("st.level_next, a") == (7, 99)


def test_a_departure_does_not_restore_gear_or_keep_the_door_shut():
    """They left on the floor before: what they had was dropped there."""
    sim, player = machine(5), machine(1)
    for rt in (sim, player):
        rt.execute("gone[2]=1; inv[2].bombs=0")
    deliver(sim, "tready", dict(e=1, k=1, s=2), 1)
    door.leaving(sim)
    assert not door.held(sim)
    assert outgoing(sim)["p"]["kit"] == {"1": [0, 0, 0, 565]}
    door.leaving(player)
    deliver(player, "floor_go", outgoing(sim)["p"], 5)
    door.frame(player)
    assert not door.held(player) and player.eval("inv[2].bombs") == 0


def test_who_leaves_at_the_door_is_in_its_word():
    """The next floor is built with them all the same, and what they have is dropped there (dev125)."""
    sim, player = machine(5), machine(1)
    sim.execute("gone[2]=2")
    deliver(sim, "tready", dict(e=1, k=1, s=2), 1)
    door.leaving(sim)
    assert not door.held(sim)
    assert outgoing(sim)["p"]["kit"] == {"1": [0, 0, 0, 565], "2": [4, 4, 3, 0]}
    door.leaving(player)
    deliver(player, "floor_go", outgoing(sim)["p"], 5)
    player.execute("gone[2]=2; inv[2].bombs=9")
    door.frame(player)
    assert not door.held(player) and player.eval("inv[2].bombs") == 4


def test_a_quiet_beacon_cannot_override_the_door_but_the_timeout_still_works():
    player = machine(1)
    player.execute("InputSync.serverWaitable=function() return false end")
    door.leaving(player)
    deliver(player, "tready", dict(e=1, k=1, s=2), 2)
    player.execute("nowValue=1001")
    door.frame(player)
    assert door.held(player) and outgoing(player, 2) == outgoing(player)
    player.execute("nowValue=20001")
    door.frame(player)
    assert not door.held(player)
    deliver(player, "floor_go", dict(decision(), l=99), 5)
    door.frame(player)
    assert player.eval("st.level_next, st.loading") == (2, 2)
    sim = machine(5)
    door.leaving(sim)
    sim.execute("nowValue=20001")
    door.frame(sim)
    assert not door.held(sim) and sim.eval("#sent") == 0


def test_the_relays_confirmed_quorum_survives_an_early_vote_before_the_local_gate():
    rt = machine(1)
    # The second player voted while this client was still loading. Even
    # without a cached local vote, the relay only issues a decision after
    # it has accepted both. It stops forwarding resends after the decision.
    door.leaving(rt)
    deliver(rt, "floor_go", dict(decision(), l=7), 5)
    door.frame(rt)
    assert not door.held(rt) and rt.eval("st.level_next") == 7


def equipped(slot):
    rt = machine(slot)
    rt.execute("""
        Network.serverGear=true
        ENT_TYPE={ITEM_A=101, MOUNT_B=202, ITEM_POWERUP_C=303, ITEM_POWERUP_D=404}
        local v=inv[2]
        v.held_item, v.held_item_metadata=101,-32768
        v.mount_type, v.mount_metadata=202,32767
        v.poison_tick_timer, v.cursed, v.elixir_buff, v.kapala_blood_amount=-1,false,true,6
        v.acquired_powerups={}
        for k=1,30 do v.acquired_powerups[k]=0 end
        v.acquired_powerups[1],v.acquired_powerups[30]=303,404
    """)
    return rt


GEAR = [101, -32768, 202, 32767, -1, False, True, 6, 303] + [0]*28 + [404]


def test_simulation_transfers_equipment_and_conditions_once_in_the_existing_grant():
    server, room = room_with_door(gear=1)
    sim, p1, p2 = (equipped(slot) for slot in (5, 1, 2))
    p1.execute("""
        local v=inv[2]
        v.held_item, v.held_item_metadata=0,0
        v.mount_type, v.mount_metadata=0,0
        v.poison_tick_timer, v.cursed, v.elixir_buff, v.kapala_blood_amount=10,true,false,1
        v.acquired_powerups[1], v.acquired_powerups[7], v.acquired_powerups[30]=0,303,0
        v.money=990
    """)
    # Observe even redundant writes on the in-step game.
    p2.execute("""
        writes=0
        function watch(t)
            return setmetatable({}, {__index=t, __newindex=function(_,k,v) writes=writes+1; t[k]=v end})
        end
        inv[2].acquired_powerups=watch(inv[2].acquired_powerups)
        inv[2]=watch(inv[2])
    """)
    for i, player in enumerate((p1, p2), 1):
        door.leaving(player)
        send(server, room, f"p{i}", **outgoing(player))
        deliver(sim, "tready", outgoing(player)["p"], i)
    door.leaving(sim)
    assert sim.eval("#sent") == 1
    assert outgoing(sim)["p"] == dict(decision(), gear={"2": GEAR})
    send(server, room, "sim", **outgoing(sim))
    grant, = grants(server, room)
    for player in (p1, p2):
        deliver(player, "floor_go", grant, 5)
        door.frame(player)
        assert not door.held(player)
        assert player.eval("inv[2].held_item, inv[2].held_item_metadata, "
                           "inv[2].mount_type, inv[2].mount_metadata") == tuple(GEAR[:4])
        assert player.eval("inv[2].poison_tick_timer, inv[2].cursed, "
                           "inv[2].elixir_buff, inv[2].kapala_blood_amount") == tuple(GEAR[4:8])
    assert p2.eval("writes") == 0
    assert json.loads(p1.eval("NetJson.encode(inv[2].acquired_powerups)")) == GEAR[8:]
    assert p1.eval("inv[2].money") == 990
    p1.execute("inv[2].held_item=0")
    door.frame(p1)
    assert p1.eval("inv[2].held_item") == 0


def test_gear_is_negotiated_separately_from_the_basic_door():
    server, room = room_with_door(gear=1)
    assert relay.run_starts(server, room.sim)[-1]["gearv"] == 1
    room.clients["p1"].gear_capable = False
    server.start_run(room)
    start = relay.run_starts(server, room.sim)[-1]
    assert start["floorv"] == 1 and "gearv" not in start
    for cid in ("p1", "p2"):
        ready(server, room, cid)
    plan = decision(e=room.input_epoch)
    send(server, room, "sim", "floor_go", dict(plan, gear={"2": GEAR}))
    assert not grants(server, room)
    send(server, room, "sim", "floor_go", plan)
    assert grants(server, room) == [plan]


@pytest.mark.parametrize("setup", ["Network.serverGear=false", "inv[2].acquired_powerups[30]=nil",
                                    "inv[2].elixir_buff=nil", "inv[2].mount_type=999"])
def test_partial_or_unsupported_equipment_preserves_the_basic_door(setup):
    sim, player = equipped(5), equipped(1)
    for rt in (sim, player):
        rt.execute(setup)
    for i in (1, 2):
        deliver(sim, "tready", dict(e=1, k=1, s=2), i)
    door.leaving(sim)
    assert outgoing(sim)["p"] == decision()
    player.execute("inv[2].bombs=1; inv[2].held_item=0")
    door.leaving(player)
    deliver(player, "floor_go", dict(decision(), gear={"2": GEAR}), 5)
    door.frame(player)
    assert not door.held(player)
    assert player.eval("inv[2].bombs, inv[2].held_item") == (4, 0)


@pytest.mark.parametrize("gear", [{"2": GEAR[:-1]}, {"3": GEAR}, {"2": [True]+GEAR[1:]},
                                  {"2": GEAR[:1]+[32768]+GEAR[2:]}, {"2": GEAR[:-1]+[-1]},
                                  {"2": GEAR[:5]+[0]+GEAR[6:]}, [], None])
def test_invalid_gear_cannot_consume_the_door(gear):
    server, room = room_with_door(gear=1)
    for cid in ("p1", "p2"):
        ready(server, room, cid)
    send(server, room, "sim", "floor_go", dict(decision(), gear=gear))
    assert not grants(server, room)
    send(server, room, "sim", "floor_go", dict(decision(), gear={"2": GEAR}))
    assert grants(server, room) == [dict(decision(), gear={"2": GEAR})]


def test_dropped_gear_stays_gone_and_unknown_remote_types_are_never_installed():
    player = equipped(1)
    door.leaving(player)
    empty = [0, 0, 0, 0, 120, True, False, 0] + [0]*30
    deliver(player, "floor_go", dict(decision(), gear={"2": empty}), 5)
    door.frame(player)
    assert player.eval("inv[2].held_item, inv[2].mount_type, inv[2].acquired_powerups[30]") == (0, 0, 0)
    assert player.eval("inv[2].poison_tick_timer, inv[2].cursed, inv[2].elixir_buff") == (120, True, False)
    player.execute("screen=4")
    door.leaving(player)
    deliver(player, "floor_go", dict(decision(s=4), gear={"2": GEAR[:-1]+[999]}), 5)
    door.frame(player)
    assert not door.held(player)
    assert player.eval("inv[2].held_item, inv[2].mount_type, inv[2].acquired_powerups[30]") == (0, 0, 0)
