"""Offline tests for helpers.py (side workers) and how their news is voiced.

Fake runners stand in for Claude sessions: no SDK call, no network, no cost.

Run: py -3.13 test_helpers.py
"""
from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers  # noqa: E402

PASS, FAIL = [], []


def check(name: str, cond: bool, detail: str = "") -> None:
    (PASS if cond else FAIL).append(name)
    print(f"{'PASS' if cond else 'FAIL'}  {name}" + (f"  — {detail}" if detail else ""))


async def main():
    ended = []

    async def runner(h, on_step):
        on_step("browser click_text More")
        on_step("browser click_text More")           # duplicate step collapses
        on_step("browser click_text Log out")
        await asyncio.sleep(0.2 if "slow" not in h.task else 5)
        if "boom" in h.task:
            raise RuntimeError("tool broke")
        return f"did: {h.task}"

    pool = helpers.HelperPool(runner, notify=ended.append, max_helpers=2)
    a = pool.start("log out of tiktok", "log me out of tiktok")
    b = pool.start("slow job")
    c = pool.start("third job")
    check("starts up to the cap", a is not None and b is not None)
    check("full pool refuses", c is None and not pool.can_start())
    check("both run at once", len(pool.running()) == 2)
    await asyncio.sleep(0.05)
    note = pool.status_note()
    check("status shows running helpers", "helper #1 WORKING" in note and "Log out" in note, note)
    check("steps deduplicated", list(a.steps).count("browser click_text More") == 1)
    await asyncio.sleep(0.4)
    check("fast one finished", a.state == "done" and a.report == "did: log out of tiktok")
    check("notify called once", [h.id for h in ended] == [1])
    check("slot freed", pool.can_start())
    check("stop one", pool.stop(b.id) == 1)
    await asyncio.sleep(0.05)
    check("stopped state", b.state == "stopped" and ended[-1] is b)
    f = pool.start("boom job")
    await asyncio.sleep(0.4)
    check("failure reported, not raised", f.state == "failed" and "tool broke" in f.report)
    check("empty task refused", pool.start("   ") is None)

    # The voice side: a finished helper becomes a voiced event.
    try:
        import talk_brain
    except Exception as e:  # noqa: BLE001 — voice deps missing: skip this half
        print(f"SKIP  talk_brain half ({type(e).__name__}: {e})")
        return
    w = talk_brain.WorkerWatch()
    w.helper_event(a)
    ev = w.due(quiet=True, engaged_s=100, held=False)
    check("helper event due", ev is not None and ev["kind"] == "helper")
    txt = w.event_prompt(ev)
    check("event names the outcome", "FINISHED" in txt and "did: log out of tiktok" in txt, txt[:120])
    w.helper_event(a)
    w.start("main job", "", "Opus", "deep")
    check("new main job keeps helper news", any(p["kind"] == "helper" for p in w.pending))


if __name__ == "__main__":
    asyncio.run(main())
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
