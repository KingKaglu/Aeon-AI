"""Helpers: Claude side-workers that run next to the main worker.

His order 2026-12-13 ("manage your work better — little agents, like you
have"). Before this, Aeon had ONE working brain: a second job while it was
busy became a note queued INTO the running job, so "log me out of TikTok"
waited behind a twenty-minute build. Now a new job that arrives while the
main worker is busy starts a helper: its own short-lived Claude session
(same login, same tools, same safety hooks), running at the same time.

- Up to MAX_HELPERS at once (default 3); beyond that the job is queued as a
  note into the main worker, as before.
- A helper opens on the fast model (Sonnet) unless the job is marked deep.
- Its report reaches the voice through talk_brain.WATCH as a "helper" event,
  exactly like the main worker's report.
- Screen safety: pixel actions (`computer`) from two brains would fight over
  one mouse, so screen_tools serializes them with SCREEN_LOCK. Browser actions
  through the extension are per-tab and run in parallel.
- `GOAT_HELPERS=off` turns it off (everything queues into the main worker).

The SDK session code is injected (`runner`), so the pool is testable with no
SDK, no network and no cost (test_helpers.py).
"""
from __future__ import annotations

import asyncio
import itertools
import os
import time
from collections import deque

ENABLED = os.environ.get("GOAT_HELPERS", "on").strip().lower() not in (
    "off", "0", "no", "false")
MAX_HELPERS = max(1, int(os.environ.get("GOAT_HELPERS_MAX", "3") or 3))
TIMEOUT_S = 20 * 60          # a helper that runs this long is stopped


def _ago(s: float) -> str:
    s = int(s)
    return f"{s} s" if s < 60 else f"{s // 60} min {s % 60:02d} s"


class Helper:
    def __init__(self, hid: int, task: str, his: str, depth: str):
        self.id = hid
        self.task = task
        self.his = his
        self.depth = depth
        self.t0 = time.monotonic()
        self.t_end = 0.0
        self.state = "running"          # running | done | failed | stopped
        self.steps: deque = deque(maxlen=8)
        self.report = ""
        self.task_obj: asyncio.Task | None = None

    def line(self, now: float) -> str:
        if self.state == "running":
            cur = self.steps[-1] if self.steps else "thinking"
            return (f"helper #{self.id} WORKING {_ago(now - self.t0)} on "
                    f"\"{self.task[:160]}\" — current step: {cur}")
        return (f"helper #{self.id} {self.state.upper()} {_ago(now - self.t_end)} ago "
                f"after {_ago(self.t_end - self.t0)}: \"{self.task[:120]}\""
                + (f" — report: {' '.join(self.report.split())[-300:]}"
                   if self.report else ""))


class HelperPool:
    """runner(helper, on_step) -> awaitable[str report]; raises on failure.
    notify(helper) is called once when a helper ends (done/failed/stopped)."""

    def __init__(self, runner, notify=None, max_helpers: int = MAX_HELPERS,
                 changed=None):
        self.runner = runner
        self.notify = notify
        self.changed = changed          # called on start / step / end (the UI)
        self.max = max_helpers
        self.helpers: dict[int, Helper] = {}
        self._ids = itertools.count(1)

    def running(self) -> list[Helper]:
        return [h for h in self.helpers.values() if h.state == "running"]

    def can_start(self) -> bool:
        return ENABLED and len(self.running()) < self.max

    def start(self, task: str, his: str = "", depth: str = "quick") -> Helper | None:
        """Start a helper now, or None when the pool is full/off."""
        task = (task or "").strip()
        if not task or not self.can_start():
            return None
        h = Helper(next(self._ids), task, his, depth)
        self.helpers[h.id] = h
        # keep the last few finished ones for status questions
        done = [x for x in self.helpers.values() if x.state != "running"]
        for old in sorted(done, key=lambda x: x.t_end)[:-5]:
            self.helpers.pop(old.id, None)
        h.task_obj = asyncio.get_running_loop().create_task(self._run(h))
        self._changed()
        return h

    def _changed(self) -> None:
        if self.changed:
            try:
                self.changed(self.snapshot())
            except Exception:  # noqa: BLE001 — the UI never breaks a helper
                pass

    def snapshot(self) -> list[dict]:
        """What the UI and phone show: newest last, finished ones too."""
        now = time.monotonic()
        out = []
        for h in sorted(self.helpers.values(), key=lambda x: x.id)[-6:]:
            out.append({"id": h.id, "task": h.task[:160], "state": h.state,
                        "step": h.steps[-1] if h.steps else "",
                        "secs": int((h.t_end or now) - h.t0),
                        "report": " ".join(h.report.split())[-200:]})
        return out

    async def _run(self, h: Helper):
        def on_step(text: str):
            d = " ".join(str(text).split())[:120]
            if d and (not h.steps or h.steps[-1] != d):
                h.steps.append(d)
                self._changed()
        try:
            report = await asyncio.wait_for(self.runner(h, on_step), TIMEOUT_S)
            h.report = (report or "").strip()
            h.state = "done"
        except asyncio.CancelledError:
            h.state = "stopped"
            h.report = h.report or "stopped"
        except asyncio.TimeoutError:
            h.state = "failed"
            h.report = f"stopped after {TIMEOUT_S // 60} minutes without finishing"
        except Exception as e:  # noqa: BLE001 — a helper never takes Aeon down
            h.state = "failed"
            h.report = f"{type(e).__name__}: {e}"
        h.t_end = time.monotonic()
        self._changed()
        if self.notify:
            try:
                self.notify(h)
            except Exception:  # noqa: BLE001
                pass

    def stop(self, hid: int | None = None) -> int:
        """Stop one helper (or all). Returns how many were stopped."""
        n = 0
        for h in self.running():
            if hid is None or h.id == hid:
                if h.task_obj is not None:
                    h.task_obj.cancel()
                n += 1
        return n

    def status_note(self) -> str:
        now = time.monotonic()
        hs = sorted(self.helpers.values(), key=lambda x: x.id)
        if not hs:
            return ""
        return "[Helpers — side workers running next to Claude]\n" + "\n".join(
            h.line(now) for h in hs[-6:])


HELPER_PROMPT = (
    "\n\nYOU ARE A HELPER (side worker): the main working brain is busy on "
    "another job, so this one runs next to it. Do exactly this job, the "
    "shortest working route, then end with a 1-3 sentence report: what you "
    "did and the result. Don't touch files or windows the main job is using "
    "unless the job says so. For web pages use `browser` (by text), not "
    "screenshots. Don't call tell_voice; your report is voiced when you end.")
