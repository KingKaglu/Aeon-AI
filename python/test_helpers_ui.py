"""Qt check: helpers and Web Hands show up in the window (2026-12-13).

Offscreen; builds a real GoatWindow and feeds it the engine's events.
Run: py -3.13 test_helpers_ui.py   (part of run_tests.py --qt)
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_qt  # noqa: E402

_cfg = os.path.join(tempfile.gettempdir(), "aeon-helpers-ui-test.json")
with open(_cfg, "w", encoding="utf-8") as fh:
    json.dump({"theme": "midnight", "scale": 1.0, "ontop": False}, fh)
ui_qt.UI_CONFIG = _cfg
from PySide6.QtWidgets import QApplication  # noqa: E402

FAILS: list = []


def check(cond, what):
    print(("  ok   " if cond else "  FAIL ") + what)
    if not cond:
        FAILS.append(what)


app = QApplication.instance() or QApplication([])
w = ui_qt.GoatWindow()
w.resize(1600, 960)
w.show()
QApplication.processEvents()
ev = w._on_event
items = [{"id": 1, "task": "Log out of TikTok", "state": "running",
          "step": "browser click_text Log out", "secs": 3, "report": ""},
         {"id": 2, "task": "Play my liked songs", "state": "done", "step": "",
          "secs": 6, "report": "Spotify is playing."}]
ev("helpers", json.dumps(items))
QApplication.processEvents()
wp = w.work_panel
check(wp.helpers_running(), "work column knows a helper is running")
check(wp.helpers_box.isVisibleTo(wp), "helpers box shown")
texts = " ".join(l.text() for l in wp._helper_lbls)
check("Log out of TikTok" in texts, f"running helper listed ({texts[:60]!r})")
check(w.helpers_pill.text() == "1 working", f"Brains card pill ({w.helpers_pill.text()!r})")
check(w._col_open, "column opened for a helper")
ev("helpers", json.dumps([dict(items[0], state="done", report="Logged out.")]))
QApplication.processEvents()
check(not wp.helpers_running(), "nothing running after it ends")
check(w.helpers_pill.text() == "free", "pill back to free")
ev("webhands", json.dumps({"connected": True, "running": True, "browser": "Brave",
                           "routines": 3, "learned": 2}))
QApplication.processEvents()
check(w.web_pill.text() == "connected", "Web Hands connected")
check("Brave" in w.web_sub.text() and "2 learned" in w.web_sub.text(), w.web_sub.text())
ev("webhands", json.dumps({"connected": False, "running": True, "routines": 1}))
QApplication.processEvents()
check(w.web_pill.text() == "not connected" and "install" in w.web_sub.text(),
      "not-connected state tells him how to install")
ev("helpers", "not json")
check(True, "bad payload doesn't crash")
print(f"\n{'ALL PASS' if not FAILS else f'FAIL ({len(FAILS)})'}")
sys.exit(1 if FAILS else 0)
