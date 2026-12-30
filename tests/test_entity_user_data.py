"""An entity's `user_data` across a load (src/entityHooks.lua, dev106).

Overlunky keeps what a script puts in `ent.user_data` in a map of the script's own, by
the entity's uid (LuaBackend::user_datas), and erases an entity's when it is destroyed.
A save and a load copy the heap and the STATE's user_data, nothing of that map. It is
where a mod keeps what it makes of an entity ("for custom entities or player stats").
So after rollback loads a save, an entity alive through the stretch has its table as the
stretch left it, one destroyed in the stretch comes back with none, and one spawned in
it still has its entry.

On the fake of Overlunky (entity_engine.py): first what a load does with nothing
watching, then the same with the entity classes watched. No mod is named.

Run:  python -m pytest tests/test_entity_user_data.py -q
"""

from __future__ import annotations

import pathlib

import lupa
import pytest

from entity_engine import ENTITY_ENGINE

PACK = pathlib.Path(__file__).resolve().parent.parent
ENTITY_HOOKS = (PACK / "src" / "entityHooks.lua").read_text(encoding="utf-8")
HOSTED_STATE = (PACK / "src" / "hostedState.lua").read_text(encoding="utf-8")
MOD_HOST = (PACK / "src" / "modHost.lua").read_text(encoding="utf-8").replace("\r\n", "\n")
NL = "\n"

HARNESS = r"""
clock = 0
function get_ms() clock = clock + 1; return clock end
-- the mod host, as far as hostedState.lua asks it: one hosted pack
ModHost = { stateRoots = function() return { packs = { "fake.mod" }, values = {} } end }
function save()
    local s = { heap = deepcopy(heap) }
    if EntityHooks.installed then
        s.hooks = EntityHooks.capture()
        s.data = EntityHooks.dataCapture()
        s.state = HostedState.capture()
    end
    return s
end
function load(s)
    heap = deepcopy(s.heap)
    if EntityHooks.installed then
        EntityHooks.restore(s.hooks)
        EntityHooks.dataRestore(s.data)
        HostedState.restore(s.state)
    end
end
function ud(uid) return get_entity(uid).user_data end
"""


def make(watch=True):
    rt = lupa.LuaRuntime(unpack_returned_tuples=True)
    rt.execute(ENTITY_ENGINE)
    rt.execute(ENTITY_HOOKS)
    rt.execute(HOSTED_STATE)
    rt.execute(HARNESS)
    if watch:
        assert rt.eval("EntityHooks.install()") is True, rt.eval("EntityHooks.why")
    return rt


# ------------------------------------------------------------------ what a load does, unwatched


def test_unwatched_an_entity_alive_through_the_stretch_keeps_what_the_stretch_made_of_it():
    rt = make(watch=False)
    rt.execute("""
        u = spawn(7); get_entity(u).user_data = { hits = 2 }
        cp = save()
        ud(u).hits = 5          -- the stretch
        load(cp)
    """)
    assert rt.eval("ud(u).hits") == 5, "the fake engine kept user_data in the save: not Overlunky's"


def test_unwatched_an_entity_destroyed_in_the_stretch_comes_back_with_none():
    rt = make(watch=False)
    rt.execute("u = spawn(7); get_entity(u).user_data = { custom = 'crab' }; cp = save(); destroy(u); load(cp)")
    assert rt.eval("get_entity(u) ~= nil") and rt.eval("ud(u)") is None


def test_unwatched_one_spawned_in_the_stretch_has_the_stretchs_when_it_spawns_again():
    rt = make(watch=False)
    rt.execute("""
        cp = save()
        u = spawn(7); get_entity(u).user_data = { n = 9 }
        load(cp)
        again = spawn(7)
    """)
    assert rt.eval("again") == rt.eval("u")
    assert rt.eval("ud(again).n") == 9


# ------------------------------------------------------------------ watched


def test_writes_and_reads_are_the_classes_own_through_the_watch():
    rt = make()
    rt.execute("u = spawn(7, 1.5); e = get_entity(u); e.x = 4.25; e.user_data = { a = 1 }; t = e.user_data")
    assert rt.eval("heap.ents[u].x") == 4.25
    assert rt.eval("rawequal(userDatas[u], t)") and rt.eval("t.a") == 1
    rt.execute("e.user_data = nil")
    assert rt.eval("userDatas[u]") is None and rt.eval("e.user_data") is None


def test_an_entity_alive_through_the_stretch_has_its_table_back_as_it_was_in_place():
    rt = make()
    rt.execute("""
        u = spawn(7); t = { hits = 2, list = { 1, 2 } }; get_entity(u).user_data = t
        cp = save()
        t.hits = 5; t.list[3] = 3; t.added = true
        load(cp)
    """)
    assert rt.eval("rawequal(ud(u), t)"), "the same table: whatever of the mod's holds it still does"
    assert rt.eval("t.hits") == 2 and rt.eval("#t.list") == 2 and rt.eval("t.added") is None


def test_one_given_another_table_in_the_stretch_has_the_saves_again():
    rt = make()
    rt.execute("""
        u = spawn(7); first = { n = 1 }; get_entity(u).user_data = first
        cp = save()
        get_entity(u).user_data = { n = 2 }
        load(cp)
    """)
    assert rt.eval("rawequal(ud(u), first)") and rt.eval("first.n") == 1
    assert rt.eval("EntityHooks.dataCounts().putBack") == 1


def test_an_entity_destroyed_in_the_stretch_is_back_with_its_own():
    rt = make()
    rt.execute("""
        u = spawn(7); t = { custom = 'crab', hp = 3 }; get_entity(u).user_data = t
        cp = save()
        t.hp = 0; destroy(u)
        home = save()
        load(cp)
    """)
    assert rt.eval("rawequal(ud(u), t)") and rt.eval("t.hp") == 3
    assert rt.eval("EntityHooks.dataCounts().putBack") == 1
    # ...and going home, where it is dead, nothing of it is left
    rt.execute("destroy(u); load(home)")
    assert rt.eval("get_entity(u)") is None and rt.eval("userDatas[u]") is None


def test_one_destroyed_after_the_last_save_and_before_the_load_is_back_with_its_own_too():
    """No save between its death and the load (a correction, not a drill): the ledger
    still has it, Overlunky does not."""
    rt = make()
    rt.execute("u = spawn(7); t = { hp = 3 }; get_entity(u).user_data = t; cp = save(); destroy(u); load(cp)")
    assert rt.eval("rawequal(ud(u), t)")


def test_one_given_user_data_in_the_stretch_has_none_after_the_load():
    rt = make()
    rt.execute("u = spawn(7); cp = save(); get_entity(u).user_data = { n = 1 }; load(cp)")
    assert rt.eval("ud(u)") is None and rt.eval("userDatas[u]") is None
    assert rt.eval("EntityHooks.dataCounts().cleared") == 1


def test_one_spawned_in_the_stretch_reads_as_new_when_the_replay_spawns_it_again():
    rt = make()
    rt.execute("""
        cp = save()
        u = spawn(7); get_entity(u).user_data = { n = 9 }
        load(cp)
        stillThere = userDatas[u] ~= nil     -- Overlunky has no way to drop it without its entity
        again = spawn(7)
        seen = get_entity(again).user_data   -- "if not ent.user_data then ..." in a mod
    """)
    assert rt.eval("stillThere") is True and rt.eval("again") == rt.eval("u")
    assert rt.eval("seen") is None, "the replay's entity read the first play's user_data"
    assert rt.eval("userDatas[u]") is None, "and it is gone from Overlunky too"
    c = rt.eval("EntityHooks.dataCounts()")
    assert (c.stale, c.staleCleared) == (1, 1)


def test_and_what_the_replay_gives_it_at_its_spawn_is_its_own():
    rt = make()
    rt.execute("""
        set_post_entity_spawn(function(ent) ent.user_data = { n = 0 } end, 0, 0, 7)
        cp = save()
        u = spawn(7); ud(u).n = 9
        load(cp)
        again = spawn(7)
    """)
    assert rt.eval("ud(again).n") == 0
    assert rt.eval("EntityHooks.dataCounts().staleCleared") == 0, "set before it was read: nothing to clear"
    # a save in the replay keeps the replay's, not the first play's
    rt.execute("mid = save(); ud(again).n = 4; load(mid)")
    assert rt.eval("ud(again).n") == 0


def test_going_home_gives_each_entity_the_first_plays_table_as_it_left_it():
    rt = make()
    rt.execute("""
        set_post_entity_spawn(function(ent) ent.user_data = { n = 0 } end, 0, 0, 7)
        through = spawn(7)
        cp = save()
        born = spawn(7)
        ud(through).n = 119; ud(born).n = 60
        firstThrough, firstBorn = ud(through), ud(born)
        home = save()
        load(cp)
        spawn(7)                                  -- the replay: born again
        ud(through).n = 300; ud(born).n = 300     -- ...and it went another way
        load(home)
    """)
    assert rt.eval("rawequal(ud(through), firstThrough)") and rt.eval("ud(through).n") == 119
    assert rt.eval("rawequal(ud(born), firstBorn)") and rt.eval("ud(born).n") == 60


def test_a_value_that_is_no_table_goes_back_too():
    rt = make()
    rt.execute("u = spawn(7); get_entity(u).user_data = 41; cp = save(); get_entity(u).user_data = 42; load(cp)")
    assert rt.eval("ud(u)") == 41


def test_what_the_engine_set_itself_is_found_at_the_screens_first_save():
    """A player's user_data, carried over from the level before, is set by the engine,
    past the class's __newindex."""
    rt = make()
    rt.execute("""
        p = spawn(1); t = { armour = 2 }; engineSetUserData(p, t)
        cp = save()
        t.armour = 0
        load(cp)
    """)
    assert rt.eval("t.armour") == 2 and rt.eval("rawequal(ud(p), t)")
    c = rt.eval("EntityHooks.dataCounts()")
    assert c.scanned == 1 and c.kept == 1


def test_a_load_putting_user_data_back_says_so_while_it_does():
    """modHost keeps a hosted ON.USER_DATA callback from running for it."""
    rt = make()
    rt.execute("""
        during = {}
        userDataCallbacks[1] = function() during[#during + 1] = EntityHooks.dataRestoring end
        u = spawn(7); get_entity(u).user_data = { n = 1 }
        cp = save()
        get_entity(u).user_data = { n = 2 }
        load(cp)
    """)
    assert list(rt.eval("during").values()) == [False, False, True]
    assert rt.eval("EntityHooks.dataRestoring") is False


def test_a_hosted_user_data_callback_does_not_run_for_a_restore():
    start = MOD_HOST.index("local function notForARestoredUserData(fn)")
    rt = lupa.LuaRuntime(unpack_returned_tuples=True)
    rt.execute(MOD_HOST[start:MOD_HOST.index(NL + "end" + NL, start) + 5] + """
        ran = 0
        cb = notForARestoredUserData(function(ent) ran = ran + 1; return ent end)
        EntityHooks = { dataRestoring = false }
        a = cb('e')
        EntityHooks.dataRestoring = true
        b = cb('e')
        EntityHooks = nil
        c = cb('e')
    """)
    assert rt.eval("ran") == 2 and rt.eval("a") == "e" and rt.eval("b") is None and rt.eval("c") == "e"
    assert "event == ON_USER_DATA then" in MOD_HOST and "fn = notForARestoredUserData(fn)" in MOD_HOST


def test_a_new_screen_starts_over():
    rt = make()
    rt.execute("""
        u = spawn(7); get_entity(u).user_data = { n = 1 }
        cp = save()
        EntityHooks.newScreen()
        heap = { ents = {}, nextUid = 1, nextPtr = 100, free = {} }; userDatas = {}
        v = spawn(7)
        fresh = save()
    """)
    assert rt.eval("next(fresh.data.map)") is None, "the last screen's uids are this screen's entities'"
    rt.execute("load(cp)")  # another screen's save: nothing is done with it
    assert rt.eval("ud(v)") is None


def test_userdata_off_is_the_classes_own_and_nothing_is_kept():
    rt = make()
    rt.execute("""
        EntityHooks.dataEnabled = false
        u = spawn(7); t = { n = 1 }; get_entity(u).user_data = t
        cp = save()
        t.n = 5
        load(cp)
    """)
    assert rt.eval("cp.data") is None and rt.eval("t.n") == 5
    assert rt.eval("EntityHooks.dataCounts().set") == 0


def test_an_error_writing_is_the_classes_own_and_nothing_is_noted():
    rt = make()
    rt.execute("u = spawn(7); e = get_entity(u); destroy(u)")
    rt.execute("ok, err = pcall(function() e.user_data = { n = 1 } end)")
    assert rt.eval("ok") is False and "the entity is gone" in str(rt.eval("err"))
    assert rt.eval("EntityHooks.dataCounts().set") == 0


def test_taking_the_watch_off_gives_the_classes_newindex_back():
    rt = make(watch=False)
    rt.execute("own = movableMeta.__newindex")
    assert rt.eval("EntityHooks.install()") is True
    assert rt.eval("rawequal(movableMeta.__newindex, own)") is False
    rt.execute("EntityHooks.uninstall()")
    assert rt.eval("rawequal(movableMeta.__newindex, own)") is True


def test_the_tables_are_where_hosted_state_starts_from():
    rt = make()
    rt.execute("u = spawn(7); t = { n = 1 }; get_entity(u).user_data = t; get_entity(spawn(7)).user_data = 7")
    values = list(rt.eval("EntityHooks.dataValues()").values())
    assert len(values) == 1 and rt.eval("rawequal(EntityHooks.dataValues()[1], t)")
