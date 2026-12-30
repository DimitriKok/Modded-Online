"""Entity hooks across a load (src/entityHooks.lua, dev102).

On the fake of Overlunky's per-entity hooks (entity_engine.py), first what a load does
to them with nothing watching -- the three ways a replay goes wrong -- then the same
with every entity class watched: no mod is named, the hooks of whatever registers
them are set right.

Run:  python -m pytest tests/test_entity_hooks.py -q
"""

from __future__ import annotations

import pathlib

import lupa
import pytest

from entity_engine import ENTITY_ENGINE

PACK = pathlib.Path(__file__).resolve().parent.parent
ENTITY_HOOKS = (PACK / "src" / "entityHooks.lua").read_text(encoding="utf-8")

HARNESS = r"""
clock = 0
function get_ms() clock = clock + 1; return clock end
function save()
    return { heap = deepcopy(heap), hooks = EntityHooks.installed and EntityHooks.capture() or nil }
end
function load(s)
    heap = deepcopy(s.heap)
    if EntityHooks.installed then EntityHooks.restore(s.hooks) end
end
-- one frame: the update, then the engine's update of the scripts
function frame() runEntities(); clearPending() end
-- the mod: every critter (type 7) hooked at its spawn, counting its updates
hits = {}
function hookCritters()
    set_post_entity_spawn(function(ent)
        ent:set_post_update_state_machine(function(self)
            hits[self.uid] = (hits[self.uid] or 0) + 1
        end)
    end, 0, 0, 7)
end
function hitsOf(uid) return hits[uid] or 0 end
"""


def make(watch=True):
    rt = lupa.LuaRuntime(unpack_returned_tuples=True)
    rt.execute(ENTITY_ENGINE)
    rt.execute(ENTITY_HOOKS)
    rt.execute(HARNESS)
    if watch:
        assert rt.eval("EntityHooks.install()") is True, rt.eval("EntityHooks.why")
    return rt


# ------------------------------------------------------------------ watching


def test_only_the_entity_classes_are_watched():
    rt = make(watch=False)
    rt.execute("ownIndex, ownState = movableMeta.__index, registry['sol.StateMemory*'].__index")
    assert rt.eval("EntityHooks.install()") is True
    assert rt.eval("EntityHooks.metatables") == 1
    assert rt.eval("rawequal(movableMeta.__index, ownIndex)") is False, "the entity class is watched"
    assert rt.eval("rawequal(registry['sol.StateMemory*'].__index, ownState)") is True, (
        "a type without entity hooks is not")
    assert rt.eval("registry['sol.Vec2'].__index") is not None
    assert rt.eval("type(registry['sol.Vec2'].__index)") == "table", "a table __index is left alone"
    assert rt.eval("EntityHooks.install()") is True, "a second install is a no-op"
    assert rt.eval("EntityHooks.metatables") == 1


def test_fields_read_as_before_through_the_watch():
    rt = make()
    rt.execute("u = spawn(3, 5.5, 0.25)")
    assert rt.eval("get_entity(u).x") == 5.5
    assert rt.eval("get_entity(u).uid") == rt.eval("u")
    assert rt.eval("get_entity(u).nothing") is None


def test_a_hook_runs_through_the_watch_and_keeps_the_engines_id():
    rt = make()
    rt.execute("u = spawn(3); id = get_entity(u):set_post_update_state_machine(function(self) hits[self.uid] = (hits[self.uid] or 0) + 1 end)")
    assert rt.eval("id") == 0
    rt.execute("frame(); frame()")
    assert rt.eval("hitsOf(u)") == 2


# ------------------------------------------------------------------ the fake is faithful


def test_unwatched_a_load_back_over_a_spawn_doubles_its_hooks():
    rt = make(watch=False)
    rt.execute("hookCritters(); s = save(); u = spawn(7); frame(); load(s); u2 = spawn(7)")
    assert rt.eval("u2") == rt.eval("u"), "spawned again, the same uid at the same address"
    assert rt.eval("hooksOf(u)") == 2
    rt.execute("before = hitsOf(u); frame()")
    assert rt.eval("hitsOf(u) - before") == 2


def test_unwatched_a_load_back_over_a_death_brings_the_entity_back_without_its_hooks():
    rt = make(watch=False)
    rt.execute("hookCritters(); u = spawn(7); s = save(); frame(); destroy(u); load(s)")
    rt.execute("before = hitsOf(u); frame()")
    assert rt.eval("hitsOf(u) - before") == 0


def test_unwatched_a_clear_before_the_load_is_lost_with_its_entity():
    rt = make(watch=False)
    rt.execute("hookCritters(); s = save(); u = spawn(7); get_entity(u):clear_virtual(0)")
    assert rt.eval("hooksOf(u)") == 0, "cleared: it no longer runs"
    rt.execute("load(s); clearPending(); spawn(7)")
    assert rt.eval("hooksOf(u)") == 2, "the engine carried the clear out while u was not there"


# ------------------------------------------------------------------ watched


def test_watched_the_hook_of_the_first_play_does_not_run_in_the_replay():
    rt = make()
    rt.execute("hookCritters(); s = save(); u = spawn(7); frame(); load(s); spawn(7)")
    rt.execute("before = hitsOf(u); frame()")
    assert rt.eval("hitsOf(u) - before") == 1
    assert rt.eval("EntityHooks.counts().off") == 1


def test_watched_an_entity_back_from_its_death_is_hooked_again():
    rt = make()
    rt.execute("hookCritters(); u = spawn(7); s = save(); frame(); destroy(u); load(s)")
    rt.execute("before = hitsOf(u); frame()")
    assert rt.eval("hitsOf(u) - before") == 1
    assert rt.eval("EntityHooks.counts().again") == 1


def test_a_hook_added_after_the_save_to_an_older_entity_is_off_after_the_load():
    rt = make()
    rt.execute("""
        u = spawn(3)
        s = save()
        get_entity(u):set_post_update_state_machine(function(self) hits[self.uid] = (hitsOf(self.uid)) + 10 end)
        load(s)
        before = hitsOf(u)
        frame()
    """)
    assert rt.eval("hitsOf(u) - before") == 0


def test_going_home_turns_the_first_plays_hooks_back_on_with_their_own_state():
    # a drill: back to its checkpoint, the stretch again, then home to the world it left
    rt = make()
    rt.execute("""
        seen = {}
        set_post_entity_spawn(function(ent)
            local n = 0 -- the mod's own per-entity state, in its closure
            ent:set_post_update_state_machine(function(self)
                n = n + 1
                seen[#seen + 1] = n
            end)
        end, 0, 0, 7)
        c = save()
        u = spawn(7)
        frame(); frame(); frame()   -- n is 3
        h = save()                  -- home
        load(c)
        spawn(7)                    -- the replay: a new closure, n from 0
        frame(); frame(); frame()
        load(h)
        frame()
    """)
    seen = list(rt.eval("seen").values())
    assert seen == [1, 2, 3, 1, 2, 3, 4], seen


def test_after_going_home_the_mods_id_from_the_replay_clears_the_hook_that_runs():
    rt = make()
    rt.execute("""
        ids = {}
        set_post_entity_spawn(function(ent)
            ids[#ids + 1] = ent:set_post_update_state_machine(function(self)
                hits[self.uid] = hitsOf(self.uid) + 1
            end)
        end, 0, 0, 7)
        c = save()
        u = spawn(7)               -- the first play's hook
        h = save()
        load(c)
        spawn(7)                   -- the replay's: its id is the one the mod holds now
        load(h)
        get_entity(u):clear_virtual(ids[2])
        before = hitsOf(u)
        frame()
    """)
    assert rt.eval("ids[1] ~= ids[2]") is True
    assert rt.eval("hitsOf(u) - before") == 0


def test_the_mods_id_clears_a_hook_hooked_again_under_another_id():
    rt = make()
    rt.execute("""
        u = spawn(3)
        id = get_entity(u):set_post_update_state_machine(function(self) hits[self.uid] = hitsOf(self.uid) + 1 end)
        s = save()
        destroy(u)
        load(s)                    -- hooked again: the engine's id is not the mod's
        get_entity(u):clear_virtual(id)
        frame()
    """)
    assert rt.eval("hitsOf(u)") == 0


def test_a_bare_clear_inside_a_hook_is_that_hooks_own():
    rt = make()
    rt.execute("""
        u = spawn(3)
        runs = 0
        get_entity(u):set_post_update_state_machine(function(self)
            runs = runs + 1
            if runs == 2 then
                -- what modHost's sandbox does with a bare clear_callback()
                if EntityHooks.clearRunning() then engineBareClear() end
            end
        end)
        frame()
        s = save()                 -- on
        frame()                    -- cleared itself
        frame()
        afterClear = runs
        load(s)                    -- on again, as at the save
        frame()
    """)
    assert rt.eval("afterClear") == 2
    assert rt.eval("runs") == 3
    assert rt.eval("EntityHooks.hookRunning()") is False


def test_a_hook_that_errors_says_so_and_leaves_nothing_running():
    rt = make()
    rt.execute("""
        u = spawn(3)
        get_entity(u):set_post_update_state_machine(function(self) error("the mod's own error") end)
        ok, err = pcall(frame)
    """)
    assert rt.eval("ok") is False
    assert "the mod's own error" in str(rt.eval("err"))
    assert rt.eval("EntityHooks.hookRunning()") is False


def test_the_deprecated_globals_are_watched_too():
    rt = make()
    rt.execute("""
        u = spawn(3)
        id = set_post_statemachine(u, function(self) hits[self.uid] = hitsOf(self.uid) + 1 end)
        s = save()
        destroy(u)
        load(s)
        frame()
        hitsAfterLoad = hitsOf(u)
        clear_entity_callback(u, id)
        frame()
    """)
    assert rt.eval("hitsAfterLoad") == 1, "hooked again after the load"
    assert rt.eval("hitsOf(u)") == 1, "and the mod's id cleared it"
    assert rt.eval("set_post_statemachine(424242, function() end)") is None


def test_virtuals_are_hooked_again_with_their_index():
    rt = make()
    rt.execute("""
        u = spawn(3)
        id = get_entity(u):set_post_virtual(2, function(self) hits[self.uid] = hitsOf(self.uid) + 1 end)
        none = get_entity(u):set_post_virtual(99, function() end)
        s = save()
        destroy(u)
        load(s)
        frame()
    """)
    assert rt.eval("id") == 0 and rt.eval("none") is None
    assert rt.eval("hitsOf(u)") == 1


def test_a_new_screen_starts_the_ledger_over():
    rt = make()
    rt.execute("""
        hookCritters()
        u = spawn(7)
        s = save()
        EntityHooks.newScreen()
        destroy(u)
        load(s)                    -- another screen's save: nothing of it is put back
        frame()
    """)
    assert rt.eval("hitsOf(u)") == 0
    assert rt.eval("EntityHooks.counts().again") == 0


def test_what_a_watched_read_costs_is_measured():
    rt = make()
    rt.execute("spawn(3); m = EntityHooks.measure()")
    assert rt.eval("m ~= nil and m.watched > 0 and m.plain > 0") is True


def test_a_save_in_the_replay_before_an_entity_is_back_does_not_take_its_hooks_for_gone():
    # its hooks are still at its address, waiting for it: going home must not add a
    # second set
    rt = make()
    rt.execute("""
        hookCritters()
        c = save()
        u = spawn(7)
        frame()
        h = save()                 -- home: u hooked
        load(c)                    -- the replay: u not there yet
        mid = save()               -- a checkpoint the replay takes before u is back
        spawn(7)
        frame()
        load(h)
        before = hitsOf(u)
        frame()
    """)
    assert rt.eval("hitsOf(u) - before") == 1


def test_an_entity_destroyed_in_the_replay_is_hooked_again_going_home():
    rt = make()
    rt.execute("""
        hookCritters()
        c = save()
        u = spawn(7)
        h = save()                 -- home: u alive and hooked
        load(c)
        spawn(7)
        destroy(u)                 -- the replay went otherwise: u destroyed, its hooks gone
        load(h)
        before = hitsOf(u)
        frame()
    """)
    assert rt.eval("hitsOf(u) - before") == 1


def test_a_bare_clear_from_an_engine_callback_inside_a_hook_is_not_the_hooks():
    # the hook sets off an engine callback (a spawn's, say) that clears itself: the
    # engine runs it from C -- string.gsub stands in for that here
    rt = make()
    rt.execute("""
        u = spawn(3)
        claimed = nil
        get_entity(u):set_post_update_state_machine(function(self)
            hits[self.uid] = hitsOf(self.uid) + 1
            string.gsub("x", "x", function()
                claimed = EntityHooks.clearRunning()
            end)
        end)
        frame()
        frame()
    """)
    assert rt.eval("claimed") is False
    assert rt.eval("hitsOf(u)") == 2, "the hook was not cleared"


def test_the_watch_checks_itself_on_the_first_entity():
    rt = make()
    assert rt.eval("EntityHooks.verify()") is None, "no entity yet: nothing to say"
    rt.execute("spawn(3); v = EntityHooks.verify()")
    assert rt.eval("v.ok") is True, rt.eval("v.why")


def test_a_watch_that_reads_otherwise_is_taken_off_and_the_engines_own_is_back():
    rt = make(watch=False)
    rt.execute("ownIndex, ownGlobal = movableMeta.__index, set_post_statemachine")
    assert rt.eval("EntityHooks.install()") is True
    assert rt.eval("rawequal(set_post_statemachine, ownGlobal)") is False
    # a class whose instances the watch reads wrong: its own index answers otherwise
    rt.execute("""
        spawn(3)
        local watched = movableMeta.__index
        rawset(movableMeta, "__index", function(self, key)
            if key == "uid" then return -1 end
            return watched(self, key)
        end)
        v = EntityHooks.verify()
    """)
    assert rt.eval("v.ok") is False and "reads otherwise" in str(rt.eval("v.why"))
    rt.execute("EntityHooks.uninstall()")
    assert rt.eval("EntityHooks.installed") is False
    assert rt.eval("rawequal(registry['sol.Movable*'].__index, ownIndex)") is True
    assert rt.eval("rawequal(set_post_statemachine, ownGlobal)") is True


def test_an_old_destructor_cannot_mark_a_reused_uid_dead_on_the_new_floor():
    rt = make()
    rt.execute("""
        hookCritters()
        u = spawn(7)
        late = hookLists[heap.ents[u].ptr].pre.dtor[1].fn
        destroy(u)
        EntityHooks.newScreen()
        heap.nextUid = u
        spawn(7)
        late()
    """)
    assert rt.eval("#EntityHooks.capture().on") == 1


def test_callback_from_an_unloaded_level_never_touches_the_new_level():
    rt = make()
    rt.execute("""
        hookCritters()
        u = spawn(7)
        old = hookLists[heap.ents[u].ptr].post.update_state_machine[1].fn
        destroy(u)
        EntityHooks.newScreen()
        heap.nextUid = u
        spawn(7)
        old(get_entity(u))
        frame()
    """)
    assert rt.eval("hitsOf(u)") == 1
