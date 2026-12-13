"""Qt check: the Holo page (Jarvis view) — events, auto-open, show + live reload.

Offscreen, real GoatWindow + Qt WebEngine. Run: py -3.13 test_holo_ui.py
(part of run_tests.py --qt). Skips cleanly if Qt WebEngine is missing.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_qt  # noqa: E402

_cfg = os.path.join(tempfile.gettempdir(), "aeon-holo-ui-test.json")
with open(_cfg, "w", encoding="utf-8") as fh:
    json.dump({"theme": "midnight", "scale": 1.0, "ontop": False}, fh)
ui_qt.UI_CONFIG = _cfg
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

FAILS: list = []


def check(cond, what):
    print(("  ok   " if cond else "  FAIL ") + what)
    if not cond:
        FAILS.append(what)


def spin(s):
    t = time.time()
    while time.time() - t < s:
        QApplication.processEvents()
        time.sleep(0.02)


def js(w, expr):
    out = []
    w.holo.view.page().runJavaScript(expr, 0, out.append)
    for _ in range(100):
        if out:
            return out[0]
        spin(0.03)
    return None


QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
app = QApplication.instance() or QApplication([])
w = ui_qt.GoatWindow()
w.resize(1600, 960)
w.show()
spin(0.5)
check("holo" in w.pages, "Holo page exists")
if w.holo.view is None:
    print("SKIP  no Qt WebEngine here")
    sys.exit(0)
# events before the page loads are queued, then delivered
w.show_page("home")
w._last_you = (time.time(), "build the landing page")
w._on_event("work_start", "Opus 5.5|Build the landing page")
w._on_event("work_step", "Write landing/index.html")
w._on_event("work_step", "Bash npm run build")
spin(0.2)
check(w._page == "holo", "a job given from Home opens the Holo")
check(not w._col_open, "work card steps aside on the Holo")
for _ in range(150):
    if w.holo._ready:
        break
    spin(0.05)
check(w.holo._ready, "holo.html loaded")
spin(0.3)
check(js(w, "document.getElementById('task').textContent") == "Build the landing page",
      "job title reached the hologram")
check(js(w, "document.getElementById('tSteps').textContent") == "2", "steps counted")
check("landing page" in (js(w, "document.getElementById('said').textContent") or ""),
      "his words shown")
w._on_event("helpers", json.dumps([{"id": 1, "task": "Log out of TikTok", "state": "running",
                                    "step": "browser click_text Log out", "secs": 2}]))
spin(0.3)
check("Log out of TikTok" in (js(w, "document.getElementById('helpers').textContent") or ""),
      "helper on the Holo")
w._on_event("work_done", "done")
spin(0.3)
check(js(w, "document.getElementById('status').textContent") == "mission complete", "complete state")

# show + live reload
d = tempfile.mkdtemp(prefix="aeon-holo-")
p = os.path.join(d, "design.html")
with open(p, "w", encoding="utf-8") as fh:
    fh.write("<h1 id=h>v1</h1>")
import screen_tools  # noqa: E402
w._on_event("holo_show", json.dumps(screen_tools.show_target({"path": p, "title": "Test design"})))
spin(0.8)
check(w._page == "holo", "show opens the Holo")
check(js(w, "document.getElementById('show').style.display") == "block", "Show tab on")
src1 = js(w, "document.getElementById('frame').src") or ""
check(src1.startswith("file://") and "design.html" in src1, f"design loaded ({src1[:60]})")
with open(p, "w", encoding="utf-8") as fh:
    fh.write("<h1 id=h>v2</h1>")
spin(1.2)
src2 = js(w, "document.getElementById('frame').src") or ""
check(src2 != src1, "file edit reloads the design")
w.show_page("chat")
spin(0.2)
check(not w.holo._active, "Holo pauses off screen")
print(f"\n{'ALL PASS' if not FAILS else f'FAIL ({len(FAILS)})'}")
sys.exit(1 if FAILS else 0)
