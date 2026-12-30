"""A floor that has to be loaded again (`floor_warp`): what goes along, and how it is noticed."""

from __future__ import annotations

import pytest

from player_rooms import Bench, stands
from whole_game import walk

# what the world host's spelunker 1 came to this floor with, as the engine has noted it: a rock in
# its hands, a mount, two power-ups, something worn that is no power-up, blood
KIT = """
    local v, ups = state.items.player_inventory[1], state.items.player_inventory[1].acquired_powerups
    v.held_item, v.held_item_metadata, v.mount_type, v.mount_metadata = ENT_TYPE.ITEM_ROCK, 77, 888, 3
    ups[1], ups[2], ups[5] = ENT_TYPE.ITEM_POWERUP_PASTE, ENT_TYPE.ITEM_POWERUP_COMPASS, 565
    v.bombs, v.kapala_blood_amount, v.elixir_buff = 9, 5, %s
"""
# ...and what it has got hold of there since: its partner in its arms, and one of the power-ups is gone
SINCE = """
    players[1].holding_uid = players[2].uid
    players[1].get_powerups = function() return { ENT_TYPE.ITEM_POWERUP_PASTE } end
"""
HAS = """(function() local v = state.items.player_inventory[1]
    local ups = v.acquired_powerups
    return string.format("%d bombs, elixir %s, blood %d, holds %s %d, rides %d %d, %s %s %d", v.bombs, tostring(v.elixir_buff),
        v.kapala_blood_amount, v.held_item == ENT_TYPE.ITEM_ROCK, v.held_item_metadata, v.mount_type, v.mount_metadata,
        ups[1] == ENT_TYPE.ITEM_POWERUP_PASTE, ups[2] == ENT_TYPE.ITEM_POWERUP_COMPASS, ups[5]) end)()"""


@pytest.mark.parametrize("server", [False, True], ids=["players' room", "with the server's game"])
@pytest.mark.parametrize("elixir", ["false", "true"])
def test_the_whole_kit_arrives(monkeypatch, server, elixir):
    """`elixir_buff` is true or false. Read as a number it stopped the whole list there: what
    somebody held or rode, the blood and the power-ups never got to anybody. Of those everybody
    gets what they came to that floor with, and that is all the engine's own: what a spelunker
    has in its hands by now may be another one."""
    room = Bench(monkeypatch, server=server)
    room.play = walk
    room.start()
    room.floor(3)
    room.play = stands
    room.run(0.5)
    host = room.sim if server else room.players[0]
    host.rt.execute(KIT % elixir + SINCE)
    room.players[1].rt.execute("EventSync.requestFloorRegen()")
    room.until(lambda: all(g.at[0] > 8 and g.at[1] > 0 for g in room.alive), 20)
    want = f"9 bombs, elixir {elixir}, blood 5, holds true 77, rides 888 3, true true 565"
    assert {g.port: g[HAS] for g in room.alive} == dict.fromkeys(room.games, want)
    assert room.same()
    room.check()


FINGERPRINT = """function()
    local a, b
    for uid = 1, 400 do
        local e = get_entity(uid)
        if e ~= nil and e.type.id == ENT_TYPE.ITEM_ROCK then a = a or e end
        if e ~= nil and e.type.id == ENT_TYPE.FLOOR_GENERIC then b = b or e end
    end
    return a, b
end"""


@pytest.mark.parametrize("change", [
    "a.x, a.y, b.x, b.y = b.x, b.y, a.x, a.y",   # they have changed places
    "a.x, b.x = a.x + 1, b.x - 1",               # one to the left, the other to the right
    "a.y, b.y = a.y + 2, b.y - 2",
    "a.x = a.x + 1",
], ids=["changed places", "apart", "up and down", "one alone"])
def test_the_fingerprint_sees_what_moved(monkeypatch, change):
    """It was a plain sum over kind and place, so whatever kept the sum the same went unseen."""
    room = Bench(monkeypatch, server=False)
    room.play = stands
    room.players[1].rt.execute(f"""
        local pick = {FINGERPRINT}
        set_callback(function()
            if state.screen == SCREEN.LEVEL then local a, b = pick(); {change} end
        end, ON.POST_LEVEL_GENERATION)""")
    room.start()
    room.floor(1)
    room.run(3)
    prints = {p.port: p.msg["p"]["e"] for p in room.wire if p.kind == "worldchk" and p.way == "up"}
    assert len(prints) == 2
    assert len(set(prints.values())) == 2, prints
    assert any("FLOOR DESYNC" in line for line in room.players[1].lines)


def test_the_same_floor_has_the_same_fingerprint(monkeypatch):
    """Whatever order the engine lists its things in."""
    room = Bench(monkeypatch, server=False)
    room.play = stands
    room.players[1].rt.execute("""
        local plain = get_entities_by
        get_entities_by = function(...)
            local found, turned = plain(...), {}
            for i = #found, 1, -1 do turned[#turned + 1] = found[i] end
            return turned
        end""")
    room.start()
    room.floor(1)
    room.run(3)
    prints = {p.port: p.msg["p"]["e"] for p in room.wire if p.kind == "worldchk" and p.way == "up"}
    assert len(prints) == 2 and len(set(prints.values())) == 1, prints
    assert all(type(v) is int and 0 <= v < 2**31 for v in prints.values())
