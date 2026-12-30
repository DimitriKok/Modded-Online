"""Our own reliable events go out at once where a load may follow, and in their order.

Run:  python -m pytest tests/test_event_flush.py -q
"""

from __future__ import annotations

import pathlib

import lupa

NET_CORE = (pathlib.Path(__file__).resolve().parent.parent / "src" / "netCore.lua").read_text(encoding="utf-8")
NET_CORE = NET_CORE.replace("\r\n", "\n")

ENV = """
module = {}
RESEND_MS = 250
clock = 1000
function nowMs() return clock end
wire = {}
function sendToServer(msg) wire[#wire + 1] = msg.cseq end
pendingOut = {}
"""


def runtime():
    rt = lupa.LuaRuntime(unpack_returned_tuples=True)
    rt.execute(ENV)
    start = NET_CORE.index("module.EVENTS_AHEAD =")
    rt.execute(NET_CORE[start:NET_CORE.index("\nend\n", start) + 5])
    return rt


def test_what_is_due_goes_out_in_ascending_order():
    rt = runtime()
    rt.execute("for _, c in ipairs({ 9, 3, 7 }) do pendingOut[c] = { msg = { cseq = c }, sentAt = 0 } end"
               "; pendingOut[5] = { msg = { cseq = 5 }, sentAt = 900 }")
    rt.eval("module.flushEvents")()
    assert list(rt.eval("wire").values()) == [3, 7, 9], "5 went out 100 ms ago"
    rt.execute("clock = 1150")
    rt.eval("module.flushEvents")()
    assert list(rt.eval("wire").values()) == [3, 7, 9, 5]


def test_all_of_it_once_more_where_a_load_comes_next():
    rt = runtime()
    rt.execute("for _, c in ipairs({ 2, 1 }) do pendingOut[c] = { msg = { cseq = c }, sentAt = clock } end")
    rt.eval("module.flushEvents")()
    assert list(rt.eval("wire").values()) == [], "both went out just now"
    rt.eval("module.flushEvents")(None, True)
    assert list(rt.eval("wire").values()) == [1, 2]


def test_no_more_than_the_relay_keeps_wait_for_an_answer_at_a_time():
    rt = runtime()
    rt.execute("for c = 1, 200 do pendingOut[c] = { msg = { cseq = c }, sentAt = 0 } end")
    rt.eval("module.flushEvents")()
    assert list(rt.eval("wire").values()) == list(range(1, 65))


def test_the_gui_frame_tick_sends_the_same_way():
    tick = NET_CORE[NET_CORE.index("local function tick()"):]
    assert "module.flushEvents(now)" in tick[:tick.index("\nend\n")]
