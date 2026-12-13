"""The screen organ, wired into GOAT's tool belt.

Everything in screen_hands / screen_browser / screen_policy is plumbing. This
file is the socket: it publishes two tools — `computer` and `browser` — through
an in-process MCP server, so they appear in the working brain's tool list right
next to Bash and Read, are called in exactly the same shape as every other
tool, and need no separate process, port, or config file (Giorgi's order
2026-09-14, item 5).

One tool per organ, with an `action` field, rather than twenty small tools:
that is the shape the model already knows from computer-use, and it keeps the
schema — which is re-sent on every single turn — small.

Two cross-cutting jobs live here too:
- The confirm gate (item 4). A confirm-tier action does not silently run: the
  tool hands back what it wants to do and why it is gated, and Giorgi's answer
  comes back as confirm=true on the retry. Nothing is refused, only slowed.
- The ledger (item 6). Every action, allowed or gated, lands in a JSONL log and
  is pushed to the app's left panel as it happens, so a misfire is visible
  instead of mysterious.
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import time
import traceback
from collections import deque

from claude_agent_sdk import create_sdk_mcp_server, tool

import game_hands
import game_mind
import game_pilot
import close_guard
import guards
import screen_browser
import screen_hands
import screen_policy
import screen_routines
import screen_sense
import web_bridge

LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "screen-actions.jsonl")
RECENT = deque(maxlen=120)

_emit = None          # set by goat_app: pushes a line onto the work ledger
on_routines = None    # set by goat_app: a routine was saved/forgotten/run
_confirm_hook = None  # optional: ask Giorgi live instead of bouncing the call


def set_emit(fn) -> None:
    """Let the app show screen actions on the left panel as they happen."""
    global _emit
    _emit = fn


def set_confirm_hook(fn) -> None:
    """Install an approval checker: fn(action, reason, args) -> bool|None.

    The app returns True only for a matching, one-shot approval already given
    by the user. None means no approval is available, so the tool asks first.
    """
    global _confirm_hook
    _confirm_hook = fn


_last_reply = 0.0     # monotonic time the last screen tool call returned
# One mouse, one keyboard: with helpers (helpers.py) two brains can drive the
# screen at once, so ACTING pixel actions take turns. Looking stays free;
# browser actions through the extension are per-tab and never wait here.
SCREEN_LOCK = asyncio.Lock()
_FREE_ACTIONS = ("live", "look", "find", "read", "changes", "screenshot",
                 "windows", "foreground", "cursor", "pixel", "monitors", "log",
                 "routines", "web", "routine_run", "routine_save",
                 "routine_forget")   # routine_run locks its own pixel path
LOG_MAX_BYTES = 5 * 1024 * 1024


def _log_line(entry: dict) -> None:
    """Append to screen-actions.jsonl; past LOG_MAX_BYTES it rolls to .old
    (it grew forever before 2026-12-13, and every call now adds a timing line)."""
    try:
        if os.path.getsize(LOG_PATH) > LOG_MAX_BYTES:
            os.replace(LOG_PATH, LOG_PATH + ".old")
    except OSError:
        pass
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass  # a log that cannot be written must never break the hand


def _record(entry: dict) -> None:
    entry["at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    RECENT.append(entry)
    _log_line(entry)
    if _emit:
        try:
            mark = {"ok": "", "gated": "needs ok: ", "error": "failed: "}.get(
                entry.get("status", "ok"), "")
            _emit("step", f"screen — {mark}{entry.get('what', '')}")
        except Exception:  # noqa: BLE001 — the UI is not allowed to break a tool
            pass


SHOT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         "live-shot.png")


def _show_shot(png: bytes) -> None:
    """Hand the screenshot the brain is about to read to the Live window
    (ui_qt.LiveWindow), so Giorgi sees what it sees. Written to a temp name
    and swapped in, so the UI never loads half a file."""
    if not _emit:
        return
    try:
        tmp = SHOT_PATH + ".tmp"
        with open(tmp, "wb") as fh:
            fh.write(png)
        os.replace(tmp, SHOT_PATH)
        _emit("work_shot", SHOT_PATH)
    except Exception:  # noqa: BLE001 — the UI is not allowed to break a tool
        pass


def _text(msg: str) -> dict:
    return {"content": [{"type": "text", "text": msg}]}


def _fail(msg: str) -> dict:
    return {"content": [{"type": "text", "text": msg}], "isError": True}


def _approval_key(action: str, args: dict, foreground: dict | None = None) -> str:
    exact = dict(args or {})
    exact.pop("confirm", None)
    if foreground is None:
        try:
            foreground = screen_hands.foreground() or {}
        except Exception:  # noqa: BLE001
            foreground = {}
    if not isinstance(foreground, dict):
        foreground = {}
    window = {k: foreground.get(k) for k in ("hwnd", "pid", "title")}
    return close_guard.approval_key(
        "screen", action, {"args": exact, "foreground": window})


_BROWSER_HINTS = ("brave", "chrome", "edge", "opera", "vivaldi", "chromium")
_HOST_RE = re.compile(r"^(?:https?://)?(?:[a-z0-9-]+\.)+[a-z]{2,}(?:[/:?#]|$)", re.I)


def _browser_url(fg: dict) -> str:
    """Address-bar text of the foreground Chromium browser via UI Automation,
    or "" (non-browser, or anything fails). Used only to recognise demo hosts,
    so a failure just keeps the normal gate."""
    title = str(fg.get("title") or "").lower()
    hwnd = fg.get("hwnd")
    if not hwnd or not any(b in title for b in _BROWSER_HINTS):
        return ""
    try:
        import comtypes
        import comtypes.client
        import fast_hands
        try:
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        except OSError:
            pass
        mod = fast_hands._uia()
        uia = comtypes.client.CreateObject(mod.CUIAutomation,
                                           interface=mod.IUIAutomation)
        root = uia.ElementFromHandle(int(hwnd))
        cond = uia.CreatePropertyCondition(mod.UIA_ControlTypePropertyId,
                                           mod.UIA_EditControlTypeId)
        found = root.FindAll(mod.TreeScope_Descendants, cond)
        # Only the browser's own address bar counts: page inputs (an order
        # price like "77200.5") must never pass for a URL.
        for i in range(min(found.Length, 40)):
            el = found.GetElement(i)
            if "address" not in (el.CurrentName or "").lower():
                continue
            try:
                pat = el.GetCurrentPattern(mod.UIA_ValuePatternId)
                val = pat.QueryInterface(mod.IUIAutomationValuePattern).CurrentValue
            except Exception:  # noqa: BLE001
                continue
            val = (val or "").strip()
            if _HOST_RE.match(val):
                return val
            return ""
    except Exception:  # noqa: BLE001
        return ""
    return ""


def _gate(action: str, args: dict) -> str | None:
    """Return a refusal-to-proceed message, or None when the action may run."""
    if not guards.asks():            # GOAT_GUARDS=off|none
        return None
    try:
        fg = screen_hands.foreground() or {}
    except Exception:  # noqa: BLE001
        fg = {}
    title = fg.get("title", "")
    url = _browser_url(fg) if screen_policy._hit(
        title, screen_policy.RISKY_WINDOWS) else ""
    tier, reason = screen_policy.classify(action, args, title, url)
    what = screen_policy.describe(action, args)
    if tier == screen_policy.AUTO:
        return None
    if screen_policy.covered_by_his_words(action, args, title):
        # He just said "log out of …": asking him again is the slow part.
        _record({"tool": "gate", "action": action, "what": what,
                 "status": "ok", "confirmed": "his words", "reason": reason})
        return None
    if _confirm_hook:
        try:
            answer = _confirm_hook(action, reason, args)
        except Exception:  # noqa: BLE001
            answer = None
        if answer is True:
            _record({"tool": "gate", "action": action, "what": what,
                     "status": "ok", "confirmed": "live", "reason": reason})
            return None
        if answer is False:
            _record({"tool": "gate", "action": action, "what": what,
                     "status": "gated", "confirmed": False, "reason": reason})
            return f"Giorgi said no to: {what}"
    key = _approval_key(action, args, fg)
    close_guard.ask(what, no_line="I won't do that.", key=key,
                    strict_yes=True)
    _record({"tool": "gate", "action": action, "what": what,
             "status": "gated", "reason": reason})
    return (f"CONFIRM FIRST — {what}\nWhy it is gated: {reason}.\n"
            f"Ask Giorgi in one short line. Only his next explicit yes can "
            f"approve this exact action; confirm=true alone is not approval. "
            f"After a yes, repeat this exact call with confirm=true. "
            f"Nothing has happened yet.")


async def _run(tool_name: str, action: str, args: dict, fn, *fn_args, **fn_kw):
    """Gate, run off the event loop, log, and shape the result."""
    blocked = _gate(action, args)
    if blocked:
        return _fail(blocked)
    what = screen_policy.describe(action, args)
    started = time.time()
    try:
        result = await asyncio.to_thread(fn, *fn_args, **fn_kw)
    except Exception as exc:  # noqa: BLE001 — a failed hand reports, never dies
        _record({"tool": tool_name, "action": action, "what": what,
                 "status": "error", "error": str(exc)})
        detail = traceback.format_exc(limit=2) if os.environ.get("GOAT_DEBUG") else ""
        return _fail(f"{action} failed: {exc}\n{detail}".strip())
    _record({"tool": tool_name, "action": action, "what": what, "status": "ok",
             "ms": int((time.time() - started) * 1000),
             "result": str(result)[:200]})
    return result


# --------------------------------------------------------------------------
# computer
# --------------------------------------------------------------------------

# Written out as real JSON Schema rather than the shorthand {name: type} form:
# the shorthand marks every field REQUIRED, and a model dutifully filling in
# x=0, y=0 to satisfy it turns "click where the mouse is" into a click on the
# top-left corner of the screen. Only `action` is required here; everything
# absent stays absent (caught by the first end-to-end probe, 2026-09-14).
COMPUTER_SCHEMA = {
    "type": "object",
    "properties": {
        "action": {
            "type": "string",
            "enum": ["do", "live", "look", "click_mark", "click_text", "find",
                     "read", "changes", "wait_for",
                     "screenshot", "click", "double_click", "right_click",
                     "middle_click", "move", "drag", "scroll", "type", "key",
                     "windows", "focus", "window_state", "foreground",
                     "cursor", "pixel", "monitors", "wait", "log",
                     "hide_self", "show_self", "hover_text",
                     "routine_run", "routine_save", "routines",
                     "routine_forget", "web"],
            "description": "What to do. See the tool description.",
        },
        "name": {"type": "string",
                 "description": "routine_run / routine_save / routine_forget: "
                                "the routine's name, e.g. tiktok_logout."},
        "triggers": {"type": "array", "items": {"type": "string"},
                     "description": "routine_save: his exact phrases for it, "
                                    "EN and KA, e.g. [\"log out of tiktok\", "
                                    "\"გამოდი ტიკტოკიდან\"]."},
        "steps": {
            "type": "array",
            "description": "do: the actions to run in a row, each an object "
                           "shaped like one call of this tool, e.g. "
                           '[{"action":"click_text","text":"File"},'
                           '{"action":"click_text","text":"Save As"},'
                           '{"action":"type","text":"notes.txt"},'
                           '{"action":"key","text":"enter"}]. Add '
                           '"optional":true to a step that may not apply.',
            "items": {"type": "object",
                      "properties": {"action": {"type": "string"}},
                      "required": ["action"]},
        },
        "mark": {"type": "integer",
                 "description": "Mark number from the last look, for click_mark."},
        "gone": {"type": "string",
                 "description": "wait_for: wait until this text is OFF screen."},
        "image": {"type": "boolean",
                  "description": "look: false = the mark list only, no picture."},
        "x": {"type": "integer", "description": "Real screen pixel X."},
        "y": {"type": "integer", "description": "Real screen pixel Y."},
        "x2": {"type": "integer", "description": "Drag end X."},
        "y2": {"type": "integer", "description": "Drag end Y."},
        "text": {"type": "string",
                 "description": "Text to type, or the chord for `key`."},
        "clicks": {"type": "integer",
                   "description": "Click count, scroll notches (+up/-down), "
                                  "key repeats, or log length."},
        "button": {"type": "string",
                   "enum": ["left", "right", "middle", "horizontal"],
                   "description": "Mouse button; 'horizontal' for sideways scroll."},
        "region": {"type": "string",
                   "description": 'Screenshot area "left,top,width,height" in '
                                  "real pixels. Zoom in rather than squinting."},
        "monitor": {"type": "integer", "description": "Capture one monitor, 1-based."},
        "target": {"type": "string",
                   "description": "Window title fragment or hwnd (focus, "
                                  "window_state, and the sight actions — "
                                  "default: the window he's on; \"screen\" = "
                                  "whole desktop)."},
        "state": {"type": "string", "enum": ["minimize", "maximize", "restore"]},
        "label": {"type": "string",
                  "description": "What the thing being clicked SAYS. Pass it on "
                                 "anything consequential - it is what lets the "
                                 "safety gate read the intent."},
        "seconds": {"type": "number",
                    "description": "wait / wait_for timeout (max 30); "
                                   "click_text: keep looking this long for "
                                   "the text to appear; live: how far back "
                                   "to report (default 60)."},
        "max_edge": {"type": "integer",
                     "description": "Longest screenshot edge, default 1400."},
        "grid": {"type": "boolean",
                 "description": "Coordinate grid on screenshots. Default true."},
        "confirm": {"type": "boolean",
                    "description": "Set true ONLY after Giorgi has said yes to a "
                                   "gated action."},
    },
    "required": ["action"],
    "additionalProperties": False,
}

COMPUTER_DESC = """See the screen and drive the mouse and keyboard directly.

Use this for anything that only exists as pixels — a GUI app, a settings
toggle, a dialog, a web page you must interact with. Prefer Bash/PowerShell
when a command can do the same job; use this when it cannot.

REAL SIGHT — never guess a pixel. The screen is read as things: UI
Automation gives every control's exact rectangle, Windows OCR every word.
THE LOOP: look -> click_mark / click_text -> read the change report that
comes back (it says what changed on screen) -> look again only if needed.

  live       - LIVE EYES, no picture, instant: the window he's on, open
               windows, and everything that happened in the last
               seconds=N (default 60): focus moves, windows/dialogs opening
               and closing, title changes (a price in a title), text that
               changed on screen. Start here. look/find/read/wait_for answer
               from the same always-current cache when it's fresh.
  look       - the window he's on (target=title or "screen" for all) as
               numbered MARKS on a screenshot + a list "[12] button 'Save'
               (840,512)". image=false for the list alone (cheaper).
  click_mark - mark=N: click that element's exact centre (button=, clicks=2
               for double). Replies with what changed.
  click_text - text="Sign in": find it (controls, then drawn text) and click.
  find       - text=...: exact positions of matches, no picture.
  read       - every line of text in the window, no picture.
  changes    - what changed since you last looked (areas + new text there).
  wait_for   - text="Done" (appears) / gone="Loading" / neither = until the
               screen settles; seconds=timeout (max 30). Use instead of
               wait + screenshot loops.
click / key / type also reply with what they changed.

FAST PATH — do: when you know the next few steps, send them ALL in one
call: action="do", steps=[{action, ...}, ...] (up to 15, any action here
except screenshot). They run locally in a row with no round trip between
them: each click_text waits up to 3 s for its text to appear, each
click/type/key waits for the screen to settle, and the run stops at the
first step that fails. One report comes back: a line per step, the last
step's full result, and what did not run. A menu path, a form, a dialog
(focus, click_text, type, key, wait_for) is ONE call, not five.
"optional":true on a step = skip it quietly if it fails (a cookie banner).

ROUTINES — a path that worked is never worked out twice:
  routines       - list saved routines (built in + learned) with run stats.
  routine_run    - name=...: run a saved routine in ONE local call (GOAT's
                   window steps aside and comes back by itself). Check this
                   list FIRST for any screen job he has asked for before.
  routine_save   - name=... steps=[...the do steps that just WORKED...]
                   triggers=[his phrases, EN + KA]. Save after any screen job
                   that took more than one call, minus the steps that failed.
                   His trigger phrase then runs it with no model at all.
  routine_forget - name=...
  hover_text     - text=...: move the mouse onto that text (menus that open
                   on hover). Works as a do step.

COORDINATES ARE REAL SCREEN PIXELS everywhere. For things that aren't text
or controls (a board game cell, a map, a canvas) use screenshot: its yellow
grid labels are real coordinates. A cyan crosshair marks the mouse.

more actions:
  screenshot   - picture. region="left,top,width,height" or monitor=N to zoom in
                 on part of the screen; grid=false for a clean image.
  click        - click at x,y. button=left|right|middle, clicks=2 for double.
  double_click / right_click / middle_click - shorthands for the same.
  move         - hover at x,y (tooltips, menus that open on hover).
  drag         - press at x,y, glide to x2,y2, release.
  scroll       - clicks=+up/-down at x,y; horizontal via button="horizontal".
  type         - type text literally at the focused caret. Unicode and
                 Georgian both work; \\n is Enter.
  key          - a chord: "enter", "ctrl+s", "alt+tab", "win+shift+s".
                 Several in a row: "ctrl+a ctrl+c".
  windows      - list open windows with titles and real-pixel rects.
  focus        - bring a window to the front by title fragment or hwnd
                 (target=...). ALWAYS focus a window before typing into it.
  window_state - target=... state=minimize|maximize|restore.
  foreground   - which window has focus right now.
  cursor       - where the mouse is.
  pixel        - RGB at x,y, to confirm a colour change cheaply.
  monitors     - screen count and geometry.
  wait         - seconds=N, to let an app finish drawing.
  log          - the last screen actions taken, for debugging a misfire.
  hide_self    - GOAT's own window floats on top of everything. Call this
                 BEFORE driving another app, or clicks aimed at that app land
                 on GOAT instead and screenshots show GOAT instead of the work.
  show_self    - put GOAT's window back exactly as it was. Always finish with
                 this once the screen work is done.

Pass label="Pay now" (whatever the thing you are clicking says) when clicking
anything consequential — it is what lets the safety gate see the intent.
Destructive or money-shaped actions come back asking for confirmation: relay
the question to Giorgi in one line, then repeat the call with confirm=true.
"""
# Read at boot, like the gate itself: with GOAT_GUARDS off the last
# paragraph says the gate is off instead of promising a question.
COMPUTER_DESC = guards.prompt(COMPUTER_DESC)


def _image(png: bytes) -> dict:
    return {"type": "image", "data": base64.b64encode(png).decode("ascii"),
            "mimeType": "image/png"}


async def _sight(action: str, args: dict, patience: float = 0.0) -> dict | None:
    """Real-sight actions (screen_sense, 2026-10-21). None = not one of them.
    `patience`: how long click_text keeps looking for text that isn't there
    yet (a `do` run passes it, so a step can follow the one that opens it)."""
    target = args.get("target")
    if action == "live":
        import live_eyes
        eyes = live_eyes.get()
        if eyes is None:
            return _fail("live eyes are off (GOAT_LIVE_EYES=off or not started); "
                         "use look/changes")
        secs = max(5.0, min(float(args.get("seconds") or 60), 600.0))
        txt = await asyncio.to_thread(eyes.digest, secs)
        _record({"tool": "computer", "action": action, "status": "ok",
                 "what": f"live — last {int(secs)}s"})
        return _text(txt)

    if action == "look":
        try:
            r = await asyncio.to_thread(
                screen_sense.look, target, True,
                args.get("image", True) is not False,
                int(args.get("max_edge") or 1400))
        except Exception as exc:  # noqa: BLE001
            _record({"tool": "computer", "action": action, "what": "look",
                     "status": "error", "error": str(exc)})
            return _fail(f"look failed: {exc}")
        _record({"tool": "computer", "action": action, "status": "ok",
                 "what": f"look — {r['count']} marks in {r['window'][:40]!r}"})
        content = [{"type": "text", "text": r["listing"]}]
        if r["png"]:
            _show_shot(r["png"])
            content.insert(0, _image(r["png"]))
        return {"content": content}

    if action in ("click_mark", "click_text"):
        button = str(args.get("button") or "left")
        clicks = int(args.get("clicks") or 1)
        try:
            if action == "click_mark":
                if args.get("mark") is None:
                    return _fail("click_mark needs mark=N from the last look")
                m = screen_sense.mark(int(args["mark"]))
                x, y = screen_sense._center(m["rect"])
                what = f"mark {args['mark']} {m['kind']} {m['name'][:50]!r}"
            else:
                want = args.get("text") or args.get("label")
                if not want:
                    return _fail('click_text needs text="what it says"')
                hits = await asyncio.to_thread(screen_sense.find, str(want), target)
                try:
                    patience = max(patience, float(args.get("seconds") or 0))
                except (TypeError, ValueError):
                    pass
                give_up = time.monotonic() + min(patience, 30.0)
                while not hits and time.monotonic() < give_up:
                    await asyncio.sleep(0.25)
                    hits = await asyncio.to_thread(screen_sense.find, str(want),
                                                   target)
                if not hits:
                    return _fail(f"no {want!r} on screen — look to see what is there")
                h = hits[0]
                x, y, m = h["x"], h["y"], {"name": h["name"]}
                what = f"{h['kind']} {h['name'][:50]!r} ({h['src']})"
        except ValueError as exc:
            return _fail(str(exc))
        gate_args = dict(args, x=x, y=y, label=args.get("label") or m["name"])
        out = await _run("computer", action, gate_args,
                         screen_sense.act_and_report,
                         lambda: screen_hands.click(x, y, button, clicks))
        if isinstance(out, dict):
            return out
        more = ""
        if action == "click_text" and len(hits) > 1:
            more = " Other matches: " + ", ".join(
                f"{o['name'][:30]!r} ({o['x']},{o['y']})" for o in hits[1:4]) + "."
        return _text(f"clicked {what} at ({x},{y}). {out[1]}.{more}")

    if action == "hover_text":
        want = args.get("text") or args.get("label")
        if not want:
            return _fail('hover_text needs text="what it says"')
        hits = await asyncio.to_thread(screen_sense.find, str(want), target)
        give_up = time.monotonic() + min(max(patience, 0.0), 30.0)
        while not hits and time.monotonic() < give_up:
            await asyncio.sleep(0.25)
            hits = await asyncio.to_thread(screen_sense.find, str(want), target)
        if not hits:
            return _fail(f"no {want!r} on screen to hover")
        h = hits[0]
        out = await _run("computer", "move", dict(args, x=h["x"], y=h["y"]),
                         screen_hands.move, h["x"], h["y"])
        if isinstance(out, dict) and "content" in out:
            return out
        await asyncio.sleep(0.35)            # hover menus open on a delay
        return _text(f"hovering {h['name'][:50]!r} at ({h['x']},{h['y']})")

    if action == "find":
        want = args.get("text") or args.get("label")
        if not want:
            return _fail('find needs text="what to look for"')
        try:
            hits = await asyncio.to_thread(screen_sense.find, str(want), target, 8)
        except Exception as exc:  # noqa: BLE001
            return _fail(f"find failed: {exc}")
        if not hits:
            return _text(f"{want!r} is not on screen")
        return _text("\n".join(
            f"{i}. {h['kind']} {h['name'][:60]!r} at ({h['x']},{h['y']}) [{h['src']}]"
            + (f" in line {h['line'][:60]!r}" if h.get("line") else "")
            for i, h in enumerate(hits, 1)))

    if action == "read":
        try:
            return _text(await asyncio.to_thread(screen_sense.read, target))
        except Exception as exc:  # noqa: BLE001
            return _fail(f"read failed: {exc}")

    if action == "changes":
        try:
            return _text(await asyncio.to_thread(screen_sense.changes, target))
        except Exception as exc:  # noqa: BLE001
            return _fail(f"changes failed: {exc}")

    if action == "wait_for":
        try:
            return _text(await asyncio.to_thread(
                screen_sense.wait_for, args.get("text"), args.get("gone"),
                not args.get("text") and not args.get("gone"),
                float(args.get("seconds") or 10), target))
        except Exception as exc:  # noqa: BLE001
            return _fail(f"wait_for failed: {exc}")
    return None


DO_MAX_STEPS = 15
DO_PATIENCE_S = 3.0        # a step's text may still be opening: wait this long
_NOT_A_STEP = ("do", "screenshot", "routine_run", "routine_save",
               "routines", "routine_forget")


def _said(res: dict) -> str:
    """The text of a tool result (pictures dropped)."""
    return " ".join(str(c.get("text", "")) for c in (res.get("content") or [])
                    if isinstance(c, dict) and c.get("type") == "text").strip()


async def _do(args: dict) -> dict:
    """Run several actions in a row, locally, and report once.

    His order 2026-11-15: "do things like click and everything faster". The
    local part of a click was never the slow part; one model round trip per
    click was (seconds each). A known path now costs one round trip in all.
    Every step still passes its own gate and lands in the ledger."""
    steps = args.get("steps")
    if isinstance(steps, str):          # some models send the list as JSON text
        try:
            steps = json.loads(steps)
        except ValueError:
            steps = None
    if not isinstance(steps, list) or not steps:
        return _fail('do needs steps=[{"action": ...}, ...]')
    if len(steps) > DO_MAX_STEPS:
        return _fail(f"do takes at most {DO_MAX_STEPS} steps; send the rest "
                     "in a second call")
    # Check the whole list before the first click: half a run is worse
    # than none.
    for i, step in enumerate(steps, 1):
        act = str(step.get("action", "")).strip().lower() \
            if isinstance(step, dict) else ""
        if not act:
            return _fail(f"step {i} has no action; nothing was run")
        if act in _NOT_A_STEP:
            return _fail(f"step {i}: {act} can't be a step (call it on its "
                         "own); nothing was run")
    t0 = time.monotonic()
    lines, done, stopped = [], 0, ""
    for i, step in enumerate(steps, 1):
        step = dict(step)
        optional = bool(step.pop("optional", False))
        act = str(step["action"]).strip().lower()
        if act == "look":
            step.setdefault("image", False)
        try:
            res = await _computer(step, patience=DO_PATIENCE_S)
        except Exception as exc:  # noqa: BLE001 — a step that throws is a failed step
            res = _fail(f"{act} failed: {exc}")
        if act in TAPE_ACTIONS or act in TAPE_BLOCKERS:
            _tape_add(dict(step), not res.get("isError"))
        said = " ".join(_said(res).split()) or "ok"
        failed = bool(res.get("isError"))
        last = i == len(steps)
        if failed and optional:
            lines.append(f"{i}. {act}: skipped (optional) - {said[:160]}")
            continue
        if failed:
            lines.append(f"{i}. {act}: FAILED - {_said(res)[:1500]}")
            stopped = (f"STOPPED at step {i} of {len(steps)}"
                       + (f"; steps {i + 1}-{len(steps)} did not run"
                          if not last else "") + ".")
            if said.startswith("CONFIRM FIRST"):
                stopped += (" After his yes, run that step on its own with "
                            "confirm=true, then send the remaining steps.")
            break
        done += 1
        lines.append(f"{i}. {act}: " + (_said(res)[:4000] if last else said[:300]))
    secs = time.monotonic() - t0
    _record({"tool": "computer", "action": "do",
             "what": f"do - {done}/{len(steps)} steps",
             "status": "error" if stopped else "ok", "ms": int(secs * 1000)})
    head = f"{done} of {len(steps)} steps done in {secs:.1f} s."
    body = (head + (" " + stopped if stopped else "") + "\n" + "\n".join(lines))
    return _fail(body) if stopped else _text(body)


@tool("computer", COMPUTER_DESC, COMPUTER_SCHEMA)
async def computer(args: dict) -> dict:
    """The model's entry point: time the call AND the gap before it.
    gap_ms = the model's thinking between two screen calls — the number
    that says whether a slow job was slow hands or slow round trips
    (summary: python scripts/screen_timing.py)."""
    global _last_reply
    t0 = time.monotonic()
    gap = int((t0 - _last_reply) * 1000) if _last_reply else None
    action = str((args or {}).get("action", "")).strip().lower()
    try:
        if action in _FREE_ACTIONS:
            res = await _computer(args)
        else:
            async with SCREEN_LOCK:
                res = await _computer(args)
        if action in TAPE_ACTIONS or action in TAPE_BLOCKERS:
            _tape_add(dict(args or {}), not res.get("isError"))
        return res
    finally:
        _last_reply = time.monotonic()
        entry = {"tool": "timing", "action": action,
                 "ms": int((_last_reply - t0) * 1000)}
        if gap is not None and gap < 15 * 60 * 1000:
            entry["gap_ms"] = gap
        entry["at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        _log_line(entry)


# ---- the tape: every job teaches a routine (2026-12-13) ------------------
# His order: "not just TikTok — every task should be this fast". While the
# main worker does a job, the replayable steps that SUCCEEDED are taped; when
# the job ends well, goat_app saves them as a routine under his words, so the
# same request next time is one local run (reflex on his exact phrase, or the
# voice's screen_do recipe= for a paraphrase). Not replayable = not saved:
# pixel coordinates and marks (the screen moves), typed text and filled
# values (could be private), a job that already ran a routine.
_tape: list | None = None
_tape_bad = ""
TAPE_ACTIONS = ("click_text", "hover_text", "key", "focus", "wait_for",
                "window_state", "scroll")
TAPE_BLOCKERS = ("click", "double_click", "right_click", "middle_click",
                 "click_mark", "drag", "move", "type", "routine_run", "game")


def tape_start() -> None:
    global _tape, _tape_bad
    _tape, _tape_bad = [], ""


def tape_stop() -> tuple[list, str]:
    """(steps, why-not) and stop taping. why-not empty = replayable."""
    global _tape, _tape_bad
    steps, bad = list(_tape or []), _tape_bad
    _tape, _tape_bad = None, ""
    if not bad and not steps:
        bad = "no screen steps"
    if not bad and len(steps) > screen_routines.MAX_STEPS:
        bad = f"{len(steps)} steps, more than a routine holds"
    return steps, bad


def _tape_add(step: dict, ok: bool) -> None:
    global _tape_bad
    if _tape is None or not ok:
        return
    act = step.get("action")
    if act in TAPE_BLOCKERS:
        _tape_bad = _tape_bad or f"{act} is not replayable"
        return
    if act == "web" and step.get("op") in ("fill", "type", "eval"):
        _tape_bad = _tape_bad or "typed values are not saved"
        return
    clean = {k: v for k, v in step.items() if k not in ("confirm",) and v is not None}
    if _tape and _tape[-1] == clean:
        return                          # a retry of the same step
    _tape.append(clean)


def _routines_changed() -> None:
    if on_routines:
        try:
            on_routines()
        except Exception:  # noqa: BLE001
            pass


async def run_routine(name: str) -> tuple[dict, bool, int]:
    """Run a saved routine in one local go: GOAT steps aside, the steps run
    through _do (every step still gated), GOAT comes back even on failure.
    Returns (tool result, ok, ms) and counts the run."""
    web = web_bridge.ready()
    steps = screen_routines.steps_for(name, web=web)
    if isinstance(steps, str):
        return _fail(steps), False, 0
    t0 = time.monotonic()
    if all(str(st.get("action")) == "web" for st in steps):
        # Pure DOM path: nothing to step aside for.
        res = await _do({"steps": steps})
        ok = not res.get("isError")
        ms = int((time.monotonic() - t0) * 1000)
        screen_routines.record(name, ok, ms)
        _routines_changed()
        return res, ok, ms
    async with SCREEN_LOCK:
        return await _run_routine_pixels(name, steps, t0)


async def _run_routine_pixels(name: str, steps: list, t0: float):
    aside = False
    try:
        try:
            r = await _computer({"action": "hide_self"})
            aside = not r.get("isError")
        except Exception:  # noqa: BLE001 — no window to move is fine
            pass
        res = await _do({"steps": steps})
    finally:
        if aside:
            try:
                await _computer({"action": "show_self"})
            except Exception:  # noqa: BLE001
                pass
    ok = not res.get("isError")
    ms = int((time.monotonic() - t0) * 1000)
    screen_routines.record(name, ok, ms)
    _routines_changed()
    return res, ok, ms


async def _computer(args: dict, patience: float = 0.0) -> dict:
    """One `computer` action. `patience` comes from a `do` run (see _sight)."""
    action = str(args.get("action", "")).strip().lower()
    if not action:
        return _fail("action is required")
    if action == "do":
        return await _do(args)
    if action == "web":
        # A browser action as a do step / routine step: {"action":"web",
        # "op":"click_text","match":"tiktok","text":"Log out"}.
        op = str(args.get("op") or "").strip().lower()
        if not op:
            return _fail('web step needs op (click_text, find, hover, fill, '
                         'wait_for, text, open, activate, navigate)')
        sub = {k: v for k, v in args.items() if k not in ("action", "op")}
        sub["action"] = op
        return await browser.handler(sub)
    if action == "routines":
        return _text(screen_routines.listing())
    if action == "routine_run":
        res, ok, ms = await run_routine(str(args.get("name") or ""))
        if not ok:
            return _fail(_said(res) + "\nThe routine did not finish: do the "
                         "rest by hand, then routine_save the path that worked "
                         "under the same name.")
        return res
    if action == "routine_save":
        out = screen_routines.save(str(args.get("name") or ""),
                                   args.get("steps"), args.get("triggers"),
                                   str(args.get("label") or ""))
        _record({"tool": "computer", "action": action, "what": out[:80],
                 "status": "error" if out.startswith("ERROR") else "ok"})
        _routines_changed()
        return _fail(out) if out.startswith("ERROR") else _text(out)
    if action == "routine_forget":
        out = screen_routines.forget(str(args.get("name") or ""))
        _routines_changed()
        return _text(out)

    def _xy():
        x, y = args.get("x"), args.get("y")
        return (int(x), int(y)) if x is not None and y is not None else (None, None)

    sight = await _sight(action, args, patience)
    if sight is not None:
        return sight

    if action == "screenshot":
        blocked = _gate(action, args)
        if blocked:
            return _fail(blocked)
        region = None
        if args.get("region"):
            try:
                parts = [int(float(v)) for v in str(args["region"]).replace(
                    " ", "").split(",")]
                if len(parts) != 4:
                    raise ValueError
                region = tuple(parts)
            except ValueError:
                return _fail('region must be "left,top,width,height"')
        try:
            png, meta = await asyncio.to_thread(
                screen_hands.capture, region, args.get("monitor"),
                int(args.get("max_edge") or 1400),
                args.get("grid", True) is not False)
        except Exception as exc:  # noqa: BLE001
            _record({"tool": "computer", "action": action, "what": "screenshot",
                     "status": "error", "error": str(exc)})
            return _fail(f"screenshot failed: {exc}")
        _show_shot(png)
        r, s = meta["region"], meta["image_size"]
        _record({"tool": "computer", "action": action, "status": "ok",
                 "what": screen_policy.describe(action, args),
                 "result": f"{r['width']}x{r['height']} -> {s['width']}x{s['height']}"})
        note = (f"Screen area {r['width']}x{r['height']} at ({r['left']}, {r['top']}), "
                f"shown at {s['width']}x{s['height']} (scale {meta['scale']}). "
                f"Grid labels are REAL screen coordinates"
                + (f", every {meta['grid_step']}px. " if meta['grid_step'] else ". ")
                + f"Mouse is at ({meta['cursor']['x']}, {meta['cursor']['y']}). "
                "To click a button, link or text here, don't compute "
                "coordinates from this picture: use click_text text=... or "
                "look + click_mark (exact).")
        return {"content": [
            {"type": "image", "data": base64.b64encode(png).decode("ascii"),
             "mimeType": "image/png"},
            {"type": "text", "text": note}]}

    if action in ("click", "double_click", "right_click", "middle_click"):
        x, y = _xy()
        button = {"right_click": "right", "middle_click": "middle"}.get(
            action, str(args.get("button") or "left"))
        clicks = 2 if action == "double_click" else int(args.get("clicks") or 1)
        # A raw coordinate is a guess: land it on the real element instead.
        snapped = ""
        if x is not None and y is not None:
            try:
                hit = await asyncio.wait_for(asyncio.to_thread(
                    screen_sense.snap, x, y, args.get("label")), 2.5)
            except Exception:  # noqa: BLE001 — no snap: the guess stands
                hit = None
            if hit:
                snapped = (f" Your ({x},{y}) missed; snapped onto {hit[2]} at "
                           f"({hit[0]},{hit[1]}). Next time: look + click_mark.")
                x, y = hit[0], hit[1]
                args = dict(args, x=x, y=y)
        out = await _run("computer", action, args, screen_sense.act_and_report,
                         lambda: screen_hands.click(x, y, button, clicks))
        if isinstance(out, dict):
            return out
        return _text(f"{action} at {out[0]} ({button}, {clicks}x).{snapped} "
                     f"{out[1]}")

    if action == "move":
        x, y = _xy()
        if x is None:
            return _fail("move needs x and y")
        out = await _run("computer", action, args, screen_hands.move, x, y)
        return out if isinstance(out, dict) else _text(f"mouse at {out}")

    if action == "drag":
        try:
            x1, y1 = int(args["x"]), int(args["y"])
            x2, y2 = int(args["x2"]), int(args["y2"])
        except (KeyError, TypeError, ValueError):
            return _fail("drag needs x, y, x2, y2")
        out = await _run("computer", action, args, screen_hands.drag,
                         x1, y1, x2, y2, str(args.get("button") or "left"))
        return out if isinstance(out, dict) else _text(
            f"dragged ({x1}, {y1}) -> ({x2}, {y2}), released at {out}")

    if action == "scroll":
        x, y = _xy()
        horizontal = str(args.get("button", "")).lower() == "horizontal"
        clicks = int(args.get("clicks") or -3)
        out = await _run("computer", action, args, screen_hands.scroll,
                         clicks, x, y, horizontal)
        return out if isinstance(out, dict) else _text(
            f"scrolled {clicks} notch(es) at {out}")

    if action == "type":
        text = args.get("text")
        if not text:
            return _fail("type needs text")
        out = await _run("computer", action, args, screen_sense.act_and_report,
                         lambda: screen_hands.type_text(str(text)))
        if isinstance(out, dict):
            return out
        return _text(f"typed {out[0]} characters. {out[1]}")

    if action == "key":
        combo = args.get("text") or args.get("label")
        if not combo:
            return _fail('key needs text, e.g. text="ctrl+s"')
        out = await _run("computer", action, args, screen_sense.act_and_report,
                         lambda: screen_hands.press(str(combo),
                                                    int(args.get("clicks") or 1)))
        if isinstance(out, dict):
            return out
        return _text(f"pressed {out[0]}. {out[1]}")

    if action == "windows":
        out = await _run("computer", action, args, screen_hands.windows)
        if isinstance(out, dict):
            return out
        lines = [f"{w['hwnd']}  {w['title'][:62]!r}  "
                 f"{w['width']}x{w['height']} at ({w['left']}, {w['top']})"
                 + ("  [minimized]" if w["minimized"] else "")
                 for w in out]
        return _text(f"{len(lines)} open windows:\n" + "\n".join(lines))

    if action == "focus":
        target = args.get("target") or args.get("text")
        if not target:
            return _fail('focus needs target="window title fragment"')
        out = await _run("computer", action, args, screen_hands.focus_window,
                         str(target))
        if isinstance(out, dict) and "content" in out:
            return out
        ok = "now in front" if out.get("focused") else "raised (focus contested)"
        return _text(f"{out['title'][:60]!r} {ok} — "
                     f"{out['width']}x{out['height']} at ({out['left']}, {out['top']})")

    if action == "window_state":
        target, state = args.get("target"), str(args.get("state") or "")
        if not target or not state:
            return _fail("window_state needs target and state")
        out = await _run("computer", action, args, screen_hands.window_state,
                         str(target), state)
        if isinstance(out, dict) and "content" in out:
            return out
        return _text(f"{out['title'][:60]!r} {state}d")

    if action == "foreground":
        out = await _run("computer", action, args, screen_hands.foreground)
        if isinstance(out, dict) and "content" in out:
            return out
        if not out:
            return _text("nothing has focus")
        return _text(f"{out['title'][:70]!r} (hwnd {out['hwnd']}, pid {out['pid']}) "
                     f"{out['width']}x{out['height']} at ({out['left']}, {out['top']})")

    if action == "hide_self":
        out = await _run("computer", action, args, screen_hands.stand_aside,
                         args.get("grid", True) is not False)
        if isinstance(out, dict) and "content" in out:
            return out
        if not out.get("aside"):
            return _text(out.get("reason", "GOAT's window was not found"))
        return _text("GOAT is out of the way — the screen below is clear now. "
                     "Call show_self when the work is done.")

    if action == "show_self":
        out = await _run("computer", action, args, screen_hands.step_back_in)
        if isinstance(out, dict) and "content" in out:
            return out
        return _text("GOAT is back on screen"
                     if out.get("restored") else
                     out.get("reason", "GOAT's window was not found"))

    if action == "cursor":
        return _text(f"mouse at {screen_hands.cursor_pos()}")

    if action == "pixel":
        x, y = _xy()
        if x is None:
            return _fail("pixel needs x and y")
        out = await _run("computer", action, args, screen_hands.pixel, x, y)
        return out if isinstance(out, dict) else _text(f"RGB at ({x}, {y}): {out}")

    if action == "monitors":
        out = await _run("computer", action, args, screen_hands.monitors)
        return out if isinstance(out, dict) else _text(json.dumps(out))

    if action == "wait":
        seconds = min(float(args.get("seconds") or 1.0), 30.0)
        await asyncio.sleep(seconds)
        return _text(f"waited {seconds}s")

    if action == "log":
        n = int(args.get("clicks") or 15)
        recent = list(RECENT)[-n:]
        if not recent:
            return _text("no screen actions yet this session")
        return _text("\n".join(
            f"{e['at']}  {e.get('status', 'ok'):5}  {e.get('what', e.get('action'))}"
            + (f"  ({e['reason']})" if e.get("reason") else "")
            for e in recent))

    return _fail(f"unknown action {action!r}. See the tool description for the list.")


# --------------------------------------------------------------------------
# browser
# --------------------------------------------------------------------------

BROWSER_SCHEMA = {
    "type": "object",
    "properties": {
        "action": {
            "type": "string",
            "enum": ["status", "launch", "tabs", "open", "activate", "close",
                     "navigate", "text", "eval", "click", "fill", "coords", "quit",
                     "windows", "tabsearch", "click_text", "find", "hover",
                     "wait_for"],
            "description": "What to do. See the tool description.",
        },
        "match": {"type": "string",
                  "description": "Which tab: id, title fragment, or URL fragment."},
        "url": {"type": "string", "description": "Page to open or navigate to."},
        "text": {"type": "string",
                 "description": "click_text / find / hover / wait_for / fill: "
                                "what the element SAYS (button text, aria-label, "
                                "placeholder), e.g. \"Log out\"."},
        "nth": {"type": "integer",
                "description": "click_text: which match, 1-based (default 1)."},
        "seconds": {"type": "number",
                    "description": "click_text/hover/fill: wait this long for the "
                                   "text to appear (default 3); wait_for: timeout."},
        "expression": {"type": "string", "description": "JavaScript to evaluate."},
        "selector": {"type": "string", "description": "CSS selector of an element."},
        "value": {"type": "string", "description": "Value for `fill`."},
        "browser": {"type": "string", "enum": ["chrome", "brave", "edge"],
                    "description": "Which browser to launch. Default chrome."},
        "limit": {"type": "integer",
                  "description": "Character cap for `text`. Default 6000."},
        "confirm": {"type": "boolean",
                    "description": "Set true ONLY after Giorgi has said yes to a "
                                   "gated action."},
    },
    "required": ["action"],
    "additionalProperties": False,
}

BROWSER_DESC = """Drive the browser as tabs and elements, not as pixels.

HIS OWN BROWSER FIRST (Aeon Web Hands extension, 2026-12-13): when `status`
says the extension is connected, every action below runs inside HIS everyday
browser with his sign-ins, in milliseconds, no screenshots:
  click_text - match=tab text="Log out": click the element that SAYS that
               (waits up to seconds=3 for it; hover menus are opened by the
               hover the click sends first). nth=2 for the second match.
  find       - match=... text=...: what on the page says that, no click.
  hover      - match=... text=...: open a menu that opens on hover.
  fill       - match=... text="Email" value=...: the field labelled so
               (or selector=...).
  wait_for   - match=... text=... seconds=N.
  text / tabs / open / activate / close / navigate - as below.
match = tab title or URL fragment ("tiktok"), or "active". For ANY web page
use these, never `computer` screenshots/OCR. A web job is usually ONE call
per click, and a known path is a `computer` routine with web steps.

Far more reliable than clicking a tab strip: tabs are addressed by title or URL
fragment, and page elements by CSS selector, so nothing breaks when the layout
shifts.

This talks to a browser GOAT starts on its own profile (Chrome refuses remote
debugging on the everyday profile — a security rule, not a bug). Sign-ins in
that profile persist, so it is a real browser you can keep using.

actions:
  status  - is a debuggable browser running, and on which port.
  launch  - start one. browser=chrome|brave|edge, url=optional first page.
  tabs    - list open tabs with titles and URLs.
  open    - url=... opens a new tab.
  activate- match=title-or-url fragment: bring that tab to the front.
  close   - match=...: close that tab.
  navigate- match=... url=...: point an existing tab somewhere else.
  text    - match=...: the visible text of a page (cheaper than a screenshot).
  eval    - match=... expression=...: run JavaScript, get the value back.
  click   - match=... selector=...: click a real element.
  fill    - match=... selector=... value=...: set an input and fire its events.
  coords  - match=... selector=...: where that element is ON SCREEN, so the
            `computer` tool can click or drag it. Use this for what the DOM
            cannot do - native file pickers, drag and drop, a PDF viewer.
            Call computer hide_self first so GOAT is not covering the page.
  quit    - close the GOAT-driven browser.
  windows - his OWN browser windows (including non-debuggable ones).
  tabsearch - match=...: jump to a tab in the browser HE is already using, via
            the browser's own Ctrl+Shift+A tab search. Use this when he means
            a tab in his everyday window rather than GOAT's.
"""


_WEB_ACTIONS = ("status", "tabs", "open", "activate", "focus", "close",
                "navigate", "text", "click", "click_selector", "fill",
                "fill_selector", "type", "click_text", "find", "hover",
                "wait_for")


def _tape_web(action: str, args: dict, res: dict) -> None:
    op = {"click_selector": "click", "fill_selector": "fill", "type": "fill",
          "focus": "activate", "click": "click_text" if args.get("text") else "click"
          }.get(action, action)
    if op not in ("click_text", "click", "hover", "fill", "open", "activate",
                  "navigate", "wait_for"):
        return
    step = {"action": "web", "op": op}
    for k in ("match", "text", "selector", "url", "nth", "label"):
        if args.get(k) is not None:
            step[k] = args[k]
    _tape_add(step, not res.get("isError"))


async def _web(action: str, args: dict) -> dict:
    """One browser action through the extension (his everyday browser)."""
    br = web_bridge.get()
    match = str(args.get("match") or "active")
    t0 = time.monotonic()
    try:
        if action == "status":
            h = br.hello or {}
            return _text(f"Aeon Web Hands connected (extension {h.get('version', '?')})"
                         " — his everyday browser, by text, no screenshots.")
        if action == "tabs":
            tabs = await br.acall("tabs")
            return _text(f"{len(tabs)} tabs:\n" + "\n".join(
                f"- [{t['id']}] {'*' if t['active'] else ' '} {t['title'][:64]!r}  "
                f"{t['url'][:90]}" for t in tabs))
        if action == "open":
            if not args.get("url"):
                return _fail("open needs url")
            t = await br.acall("open", url=screen_browser._url(str(args["url"])))
            return _text(f"opened {t['title'][:60]!r} {t['url'][:90]}")
        if action in ("activate", "focus"):
            t = await br.acall("activate", match=match)
            return _text(f"on {t['title'][:70]!r}")
        if action == "close":
            t = await br.acall("close", match=match)
            return _text(f"closed {t['title'][:70]!r}")
        if action == "navigate":
            if not args.get("url"):
                return _fail("navigate needs url")
            t = await br.acall("navigate", match=match,
                               url=screen_browser._url(str(args["url"])))
            return _text(f"{t['title'][:60]!r} is now at {t['url'][:90]}")
        if action == "text":
            r = await br.acall("text", match=match, limit=int(args.get("limit") or 6000))
            return _text(f"{r['title'][:70]!r} {r['url'][:90]}\n{r['text'] or '(empty)'}")
        if action == "find":
            want = args.get("text") or args.get("value")
            if not want:
                return _fail('find needs text="what it says"')
            r = await br.acall("find", match=match, text=str(want))
            if not r.get("count"):
                return _text(f"{want!r} is not on the page")
            return _text("\n".join(
                f"{i}. {h['tag']}{'/' + h['role'] if h['role'] else ''} {h['text']!r} "
                f"at viewport ({h['x']},{h['y']})" + ("" if h['interactive'] else " [not clickable]")
                for i, h in enumerate(r["hits"], 1)))
        if action == "wait_for":
            r = await br.acall("wait_for", match=match, text=args.get("text"),
                               gone=args.get("gone"),
                               seconds=float(args.get("seconds") or 10),
                               timeout=float(args.get("seconds") or 10) + 5)
            return _text(f"seen after {r.get('after_ms', 0)} ms")

        # The acting ones: click / hover / fill, by text or selector. Gate
        # first, on what the element says (or the selector/value).
        op = {"click_selector": "click", "fill_selector": "fill",
              "type": "fill", "click_text": "click"}.get(action, action)
        want = args.get("text")
        sel = args.get("selector")
        if not want and not sel:
            return _fail(f"{action} needs text=\"what it says\" or selector=...")
        if op != "hover":
            blocked = _gate("click_text" if op == "click" else "fill_selector",
                            {"label": str(want or sel), "text": str(want or ""),
                             "value": str(args.get("value") or ""),
                             "confirm": args.get("confirm")})
            if blocked:
                return _fail(blocked)
        kw = {"match": match, "seconds": float(args.get("seconds") or 3)}
        if want:
            kw["text"] = str(want)
        if sel:
            kw["selector"] = str(sel)
        if args.get("nth"):
            kw["nth"] = int(args["nth"])
        if op == "fill":
            kw["value"] = str(args.get("value") or "")
        r = await br.acall(op, timeout=kw["seconds"] + 15, **kw)
        ms = int((time.monotonic() - t0) * 1000)
        _record({"tool": "browser", "action": f"web_{op}", "status": "ok", "ms": ms,
                 "what": f"web {op} {str(want or sel)[:40]!r} in {r['tab']['title'][:30]!r}"})
        more = f" ({r['others']} other matches)" if r.get("others") else ""
        if op == "fill":
            return _text(f"filled {r.get('field')!r} in {r['tab']['title'][:50]!r}")
        if op == "hover":
            return _text(f"hovering {r.get('text')!r}")
        # Let the page react, then say where we are (a click often navigates).
        await asyncio.sleep(0.4)
        try:
            now = await br.acall("info", match=str(r["tab"]["id"]), timeout=3)
            where = f" Tab is now {now['title'][:50]!r} {now['url'][:80]}"
        except web_bridge.WebError:
            where = ""
        return _text(f"clicked {r.get('tag', '')} {r.get('text')!r}{more} in {ms} ms.{where}")
    except web_bridge.WebError as exc:
        _record({"tool": "browser", "action": f"web_{action}", "status": "error",
                 "what": f"web {action}", "error": str(exc)})
        return _fail(f"{action}: {exc}")
    except asyncio.TimeoutError:
        return _fail(f"{action}: the browser didn't answer in time")


@tool("browser", BROWSER_DESC, BROWSER_SCHEMA)
async def browser(args: dict) -> dict:
    action = str(args.get("action", "")).strip().lower()
    if not action:
        return _fail("action is required")
    b = screen_browser

    if web_bridge.ready() and action in _WEB_ACTIONS:
        res = await _web(action, args)
        _tape_web(action, args, res)
        return res
    if action in ("click_text", "find", "hover", "wait_for"):
        return _fail("the Aeon Web Hands extension isn't connected, so the page "
                     "can't be read by text. Use selector click/fill on GOAT's "
                     "own browser, or the computer tool. Setup: python "
                     "web_bridge.py install, then Load unpacked "
                     "browser-ext/aeon-web.")

    try:
        if action == "status":
            d = await asyncio.to_thread(b.discover)
            return _text(json.dumps(d, ensure_ascii=False))

        if action == "launch":
            out = await _run("browser", action, args, b.launch,
                             str(args.get("browser") or "chrome"),
                             b.GOAT_PORT, str(args.get("url") or "about:blank"))
            if isinstance(out, dict) and "content" in out:
                return out
            verb = "already running" if out.get("reused") else "started"
            return _text(f"{out.get('browser')} {verb} on port {out['port']}")

        if action == "tabs":
            out = await _run("browser", action, args, b.tabs)
            if isinstance(out, dict) and "content" in out:
                return out
            if not out:
                return _text("no open tabs")
            return _text(f"{len(out)} tabs:\n" + "\n".join(
                f"- {t['title'][:64]!r}  {t['url'][:90]}" for t in out))

        if action == "open":
            if not args.get("url"):
                return _fail("open needs url")
            out = await _run("browser", action, args, b.open_tab, str(args["url"]))
            return out if "content" in out else _text(f"opened {out['url']}")

        if action in ("activate", "focus"):
            if not args.get("match"):
                return _fail("activate needs match")
            out = await _run("browser", action, args, b.activate_tab,
                             str(args["match"]))
            return out if "content" in out else _text(f"on {out['active'][:70]!r}")

        if action == "close":
            if not args.get("match"):
                return _fail("close needs match")
            out = await _run("browser", "close_tab", args, b.close_tab,
                             str(args["match"]))
            return out if "content" in out else _text(f"closed {out['closed'][:70]!r}")

        if action == "navigate":
            if not (args.get("match") and args.get("url")):
                return _fail("navigate needs match and url")
            out = await _run("browser", action, args, b.navigate,
                             str(args["match"]), str(args["url"]))
            return out if "content" in out else _text(
                f"{out['title'][:60]!r} is now at {out['url']}")

        if action == "text":
            if not args.get("match"):
                return _fail("text needs match")
            out = await _run("browser", action, args, b.page_text,
                             str(args["match"]), int(args.get("limit") or 6000))
            return out if "content" in out else _text(out["text"] or "(page is empty)")

        if action in ("eval", "evaluate"):
            if not (args.get("match") and args.get("expression")):
                return _fail("eval needs match and expression")
            out = await _run("browser", action, args, b.eval_js,
                             str(args["match"]), str(args["expression"]))
            return out if "content" in out else _text(
                json.dumps(out.get("value"), ensure_ascii=False, default=str)
                if out.get("value") is not None
                else str(out.get("description") or out.get("type")))

        if action in ("click", "click_selector"):
            if not (args.get("match") and args.get("selector")):
                return _fail("click needs match and selector")
            out = await _run("browser", "click_selector", args, b.click_selector,
                             str(args["match"]), str(args["selector"]))
            return out if "content" in out else _text(
                f"clicked {out['clicked']} ({out['element']!r})")

        if action in ("fill", "fill_selector", "type"):
            if not (args.get("match") and args.get("selector")):
                return _fail("fill needs match, selector and value")
            out = await _run("browser", "fill_selector", args, b.fill_selector,
                             str(args["match"]), str(args["selector"]),
                             str(args.get("value") or ""))
            return out if "content" in out else _text(
                f"{out['filled']} = {out['value']!r}")

        if action == "coords":
            if not (args.get("match") and args.get("selector")):
                return _fail("coords needs match and selector")
            out = await _run("browser", action, args, b.element_coords,
                             str(args["match"]), str(args["selector"]))
            return out if "content" in out else _text(
                f"{out['text']!r} is at ({out['x']}, {out['y']}), "
                f"{out['w']}x{out['h']} on screen — in {out['window']!r}")

        if action == "quit":
            out = await _run("browser", "close_browser", args, b.close_browser)
            return out if "content" in out else _text(f"closed {out['closed']}")

        if action == "windows":
            out = await _run("browser", action, args, b.browser_windows)
            if isinstance(out, dict) and "content" in out:
                return out
            if not out:
                return _text("no browser windows open")
            return _text("\n".join(f"{w['hwnd']}  {w['title'][:80]!r}" for w in out))

        if action in ("tabsearch", "tab_search"):
            q = args.get("match") or args.get("value")
            if not q:
                return _fail("tabsearch needs match")
            out = await _run("browser", action, args, b.tab_search, str(q))
            return out if "content" in out else _text(
                f"tab search {q!r} — window is now {out['window_now'][:70]!r}")

        return _fail(f"unknown action {action!r}. See the tool description.")
    except screen_browser.BrowserError as exc:
        _record({"tool": "browser", "action": action, "status": "error",
                 "what": f"browser {action}", "error": str(exc)})
        return _fail(str(exc))


# --------------------------------------------------------------------------
# game (2026-10-21, his order: "I want it to be able to play games")
# --------------------------------------------------------------------------

GAME_SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"type": "string",
                   "enum": ["check", "play", "keys", "mouse", "autopilot",
                            "status", "stop", "snip", "probe"],
                   "description": "What to do. See the tool description."},
        "target": {"type": "string",
                   "description": "Game window title fragment (default: the "
                                  "window he's on)."},
        "seq": {"type": "string",
                "description": "keys: e.g. \"w:800 space*3 a+d:300 wait:200 "
                               "lclick mouse:+120,-30 down:shift\"."},
        "dx": {"type": "integer", "description": "mouse: relative move X."},
        "dy": {"type": "integer", "description": "mouse: relative move Y."},
        "x": {"type": "integer", "description": "mouse: absolute X (click)."},
        "y": {"type": "integer", "description": "mouse: absolute Y (click)."},
        "button": {"type": "string", "enum": ["left", "right", "middle", "none"]},
        "plan": {"type": "object",
                 "description": "autopilot: {fps, stop_after_s, rules:[...]}."},
        "goal": {"type": "string",
                 "description": "play: what GOAT should achieve in the game."},
        "notes": {"type": "string",
                  "description": "play: the controls and tips for this game."},
        "seconds": {"type": "number",
                    "description": "play: how long to play (default 180, max 900)."},
        "region": {"type": "string",
                   "description": "snip/probe/play: \"left,top,width,height\" "
                                  "(play: the game's view inside the window)."},
        "name": {"type": "string", "description": "snip: template name."},
        "frame": {"type": "boolean",
                  "description": "status: include the latest game frame."},
    },
    "required": ["action"],
    "additionalProperties": False,
}

GAME_DESC = """Play games on his laptop: game-grade input + a reflex autopilot.

NEVER for online games with anti-cheat (BattlEye, Easy Anti-Cheat, Vanguard,
FACEIT…): every action checks and refuses — tell him in one line why
(cheating on real players, gets his account banned). Single-player, offline
and browser games only. His own keyboard/mouse input instantly stops play
and releases every key. Games must run windowed or borderless (exclusive
fullscreen captures black). Call computer hide_self first.

HOW TO PLAY (his order 2026-11-02: GOAT plays itself, live; no screenshot
loops, no autopilot unless he asks for one)
- Any game with a picture, real-time or not: `play`. GOAT's game mind (a
  fast Gemini Live session) gets the game view straight from the screen
  ~1x a second and decides + acts itself each frame. You only start it
  (menus done, the world on screen), give goal + controls in notes, then
  read `status` (its thoughts and moves) now and then; if it plays badly,
  start it again with a sharper goal/notes. No screenshots of your own.
- Menus / pure-text screens: computer look/click_mark/click_text.
- Autopilot: only when he asks for reflex rules, or for twitch games the
  mind is too slow for (~1 s a decision).

actions:
  check     - is the game window OK to drive; its view rect in real pixels.
  play      - goal= (+ notes= controls/tips, seconds= default 180, region=
              the game's view inside the window, e.g. a browser canvas, so
              the mind doesn't see the page around it). GOAT plays itself.
  keys      - seq= scancode keys games actually feel: "w:800" holds 800 ms,
              "a+d:300" chord, "space*3", "wait:200", "lclick"/"rclick:150",
              "mouse:+120,-30" (relative camera move), "down:shift"/"up:shift"
              (stays held across calls). One call < 30 s.
  mouse     - dx/dy relative (camera/aim) or x/y absolute; button= to click.
  autopilot - plan={"fps":30,"stop_after_s":120,"rules":[RULE,...]}. Each
              frame, rules are tried in order; the first that fires acts
              (add "continue":true to let later rules fire too).
              RULE = {"name":..., "if":COND, "do":ACT, "cooldown_ms":120,
                      "max_hits":N, "after_s":S, "until_s":S}
              (after_s/until_s = seconds since start: games speed up, so
              give each phase its own rule, e.g. a jump zone further ahead
              later on.) Probe colours first — themes/dark mode change them.
              COND (coordinates = real screen pixels; "in":[x,y,w,h] limits
              the area, default the game view):
                {"color":[r,g,b],"tol":30,"min_px":12,"in":[...]} -> match =
                   centre of the biggest blob of that colour
                {"template":"games/templates/x.png","thr":0.8} (see snip)
                {"pixel":[x,y],"rgb":[r,g,b],"tol":25,"not":false}
                {"change":18,"in":[...]}  mean brightness change vs last frame
                {"text":"game over","in":[...]}  OCR, at most twice a second
                {"every_ms":1000}   {"always":true}
              ACT: {"keys":"space"} | {"click":"match"|[x,y]} |
                   {"aim":"match","gain":0.5,"then_click":true} (relative,
                   from view centre) | {"move_to":"match"} | "stop"
  status    - the mind (when playing): steps, decision ms, its last
              thoughts and moves, why it stopped; else the autopilot: fps,
              hits per rule, recent events. frame=true adds the latest frame.
  stop      - stop the mind and the autopilot, release everything.
  snip      - region= + name=: save that screen crop as a template.
  probe     - region=: the main colours there (to write colour rules), or
              x,y: the exact colour of one pixel.
"""


def _game_window(args: dict) -> dict:
    win = screen_sense.target(args.get("target"))
    if not win.get("hwnd"):
        raise ValueError("name the game window (target=...)")
    return win


@tool("game", GAME_DESC, GAME_SCHEMA)
async def game(args: dict) -> dict:
    action = str(args.get("action", "")).strip().lower()
    p = game_pilot.PILOT
    try:
        if action in ("status", "stop"):
            m = game_mind.MIND
            if action == "stop":
                m.stop("stopped by GOAT")
                p.stop("stopped by GOAT")
                return _text("play stopped, every key and button released")
            if m.status_d.get("started", 0) >= p.status_d.get("started", 0):
                s, png = m.status(bool(args.get("frame")))
            else:
                s, png = p.status(bool(args.get("frame")))
            text = json.dumps(s, ensure_ascii=False, default=str)
            return {"content": ([_image(png)] if png else [])
                    + [{"type": "text", "text": text}]}

        if action == "probe":
            return _text(await asyncio.to_thread(_probe, args))

        if action == "snip":
            return _text(await asyncio.to_thread(_snip, args))

        win = await asyncio.to_thread(_game_window, args)
        why = await asyncio.to_thread(game_hands.anticheat_block, win)
        if why:
            _record({"tool": "game", "action": action, "status": "gated",
                     "what": f"game {action} refused", "reason": why})
            return _fail(game_hands.REFUSAL.format(why=why))

        if action == "check":
            x, y, w, h = screen_hands.client_rect(win["hwnd"])
            return _text(f"OK to drive {win['title'][:60]!r} (hwnd {win['hwnd']}): "
                         f"view {w}x{h} at ({x},{y}). No anti-cheat found.")

        blocked = _gate(action, args)
        if blocked:
            return _fail(blocked)
        await asyncio.to_thread(screen_hands.stand_aside)

        if action == "keys":
            seq = args.get("seq") or args.get("text")
            if not seq:
                return _fail('keys needs seq="w:800 space"')
            out = await asyncio.to_thread(_play_seq, win, str(seq))
            _record({"tool": "game", "action": action, "status": "ok",
                     "what": f"game keys {str(seq)[:40]}", "result": out})
            return _text(out)

        if action == "mouse":
            out = await asyncio.to_thread(_mouse, win, args)
            _record({"tool": "game", "action": action, "status": "ok",
                     "what": "game mouse", "result": out})
            return _text(out)

        if action == "play":
            goal = str(args.get("goal") or "").strip()
            if not goal:
                return _fail('play needs goal="what to achieve"')
            region = _region(args) if args.get("region") else None
            p.stop("GOAT's mind took over")
            out = await asyncio.to_thread(
                game_mind.MIND.start, win, goal, str(args.get("notes") or ""),
                float(args.get("seconds") or 180), region)
            _record({"tool": "game", "action": action, "status": "ok",
                     "what": f"GOAT plays: {goal[:40]}", "result": out})
            return _text(out)

        if action == "autopilot":
            plan = args.get("plan")
            if not isinstance(plan, dict):
                return _fail("autopilot needs plan={fps, stop_after_s, rules}")
            out = await asyncio.to_thread(p.start, plan, win)
            _record({"tool": "game", "action": action, "status": "ok",
                     "what": f"autopilot {len(plan.get('rules') or [])} rules",
                     "result": out})
            return _text(out)
    except PermissionError as exc:
        return _fail(str(exc))
    except Exception as exc:  # noqa: BLE001 — a failed hand reports, never dies
        _record({"tool": "game", "action": action, "status": "error",
                 "what": f"game {action}", "error": str(exc)})
        return _fail(f"game {action} failed: {exc}")
    return _fail(f"unknown action {action!r}")


def _play_seq(win: dict, seq: str) -> str:
    """Focus the game, play the sequence; his input cuts it short."""
    import threading
    stop = threading.Event()
    screen_hands.focus_window(str(win["hwnd"]))
    time.sleep(0.1)
    watch = game_hands.HumanWatch(lambda why: stop.set())
    watch.start()
    try:
        out = game_hands.run(seq, stop)
    finally:
        watch.stop()
    if watch.fired.is_set():
        game_hands.release_all()
        return f"{out} — {watch.reason}, so I let go of everything"
    return out


def _mouse(win: dict, args: dict) -> str:
    screen_hands.focus_window(str(win["hwnd"]))
    button = str(args.get("button") or "none")
    if args.get("dx") is not None or args.get("dy") is not None:
        game_hands.mouse_rel(int(args.get("dx") or 0), int(args.get("dy") or 0))
        did = f"moved {args.get('dx') or 0},{args.get('dy') or 0}"
    elif args.get("x") is not None and args.get("y") is not None:
        screen_hands.move(int(args["x"]), int(args["y"]))
        did = f"moved to ({args['x']},{args['y']})"
    else:
        did = "stayed"
    if button != "none":
        game_hands.button_down(button)
        time.sleep(0.04)
        game_hands.button_up(button)
        did += f", {button} click"
    return did


def _region(args: dict) -> tuple:
    parts = [int(float(v)) for v in str(args.get("region") or "").split(",")]
    if len(parts) != 4:
        raise ValueError('region must be "left,top,width,height"')
    return tuple(parts)


def _snip(args: dict) -> str:
    import re as _re
    from PIL import Image
    l, t, w, h = _region(args)
    name = _re.sub(r"[^\w-]", "_", str(args.get("name") or "template"))[:40]
    raw = screen_sense._grab((l, t, w, h))
    img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    rel = f"games/templates/{name}.png"
    path = os.path.join(game_pilot.WORKSPACE, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.save(path)
    return f'saved {w}x{h} template: use {{"template": "{rel}"}}'


def _probe(args: dict) -> str:
    import numpy as np
    if args.get("x") is not None and args.get("y") is not None and not args.get("region"):
        r, g, b = screen_hands.pixel(int(args["x"]), int(args["y"]))
        return f"pixel ({args['x']},{args['y']}) = rgb({r},{g},{b})"
    l, t, w, h = _region(args)
    raw = screen_sense._grab((l, t, w, h))
    a = np.frombuffer(raw.bgra, np.uint8).reshape(raw.height, raw.width, 4)[..., :3]
    q = (a[..., ::-1] // 24 * 24 + 12).reshape(-1, 3)     # RGB, 24-level bins
    vals, counts = np.unique(q, axis=0, return_counts=True)
    order = np.argsort(-counts)[:8]
    total = counts.sum()
    return "main colours (rgb, share): " + ", ".join(
        f"({int(vals[i][0])},{int(vals[i][1])},{int(vals[i][2])}) "
        f"{100 * counts[i] / total:.0f}%" for i in order)


# --------------------------------------------------------------------------
# show (2026-12-13, his order: "when I ask you to design something, the
# visualization shows up in Aeon's app"): puts a page, SVG or image Aeon made
# on the Holo panel's Show tab, and the panel reloads it whenever the file
# changes, so he watches the design take shape.
# --------------------------------------------------------------------------

HOLO_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "workspace", "holo")
SHOW_EXT = {".html": "page", ".htm": "page", ".svg": "image", ".png": "image",
            ".jpg": "image", ".jpeg": "image", ".gif": "image", ".webp": "image",
            ".md": "page", ".txt": "page"}

SHOW_SCHEMA = {
    "type": "object",
    "properties": {
        "path": {"type": "string",
                 "description": "A file you made: .html/.svg/.png/.jpg/.gif/.webp/.md. "
                                "Absolute, or relative to the workspace."},
        "html": {"type": "string",
                 "description": "Or a whole self-contained HTML document to show "
                                "(saved to workspace/holo/<name>.html)."},
        "name": {"type": "string",
                 "description": "html: file name to save as, e.g. fasmetri-landing "
                                "(same name = the panel updates in place)."},
        "title": {"type": "string", "description": "One line shown under it."},
    },
    "additionalProperties": False,
}

SHOW_DESC = """Show Giorgi a visual you made, inside Aeon's own window (Holo panel,
Show tab) — a design, mockup, page, diagram, chart, poster, image.

Use it whenever the result of a job is something to LOOK at: after you write
the HTML/SVG/image, call show with its path (or pass html= directly). The
panel opens by itself and reloads the file every time you change it, so call
show once and keep editing the same file — he watches it take shape.
Self-contained files only (inline CSS/JS/SVG; no network fonts or CDNs)."""


def _md_page(md: str, title: str) -> str:
    import html as _h
    body = _h.escape(md)
    return ("<!doctype html><meta charset=utf-8><title>" + _h.escape(title) +
            "</title><style>body{margin:0;padding:48px 64px;background:#0b1220;"
            "color:#e6f1ff;font:16px/1.65 Inter,'Noto Sans Georgian',sans-serif}"
            "pre{white-space:pre-wrap;font:inherit}</style><pre>" + body + "</pre>")


def show_target(args: dict) -> dict:
    """Resolve show's arguments to {url, path, kind, title, name} or raise."""
    from pathlib import Path
    title = str(args.get("title") or "").strip()[:120]
    html = args.get("html")
    if html:
        name = re.sub(r"[^A-Za-z0-9_\-]+", "-", str(args.get("name") or title or "design"))
        name = name.strip("-")[:60] or "design"
        os.makedirs(HOLO_DIR, exist_ok=True)
        path = os.path.join(HOLO_DIR, name + ".html")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(str(html))
    else:
        raw = str(args.get("path") or "").strip()
        if not raw:
            raise ValueError("show needs path= or html=")
        p = Path(os.path.expanduser(raw))
        if not p.is_absolute():
            p = Path(os.path.dirname(HOLO_DIR)) / p
        path = str(p.resolve())
        if not os.path.isfile(path):
            raise ValueError(f"no file at {path}")
    ext = os.path.splitext(path)[1].lower()
    kind = SHOW_EXT.get(ext)
    if kind is None:
        raise ValueError(f"can't show {ext or 'that'} files; use html, svg or an image")
    shown = path
    if ext in (".md", ".txt"):
        os.makedirs(HOLO_DIR, exist_ok=True)
        shown = os.path.join(HOLO_DIR, os.path.basename(path) + ".html")
        with open(path, encoding="utf-8", errors="replace") as fh:
            page = _md_page(fh.read(), title or os.path.basename(path))
        with open(shown, "w", encoding="utf-8") as fh:
            fh.write(page)
    return {"url": Path(shown).as_uri(), "path": shown, "source": path, "kind": kind,
            "title": title or os.path.basename(path), "name": os.path.basename(path)}


@tool("show", SHOW_DESC, SHOW_SCHEMA)
async def show(args: dict) -> dict:
    try:
        tgt = show_target(args or {})
    except (ValueError, OSError) as exc:
        return _fail(f"show: {exc}")
    if _emit:
        try:
            _emit("holo_show", json.dumps(tgt, ensure_ascii=False))
        except Exception:  # noqa: BLE001
            pass
    _record({"tool": "show", "action": "show", "status": "ok",
             "what": f"show {tgt['name'][:60]}"})
    return _text(f"On his screen now (Holo → Show): {tgt['title']!r}. It reloads "
                 "by itself when you edit the file — keep improving the same file.")


SERVER = create_sdk_mcp_server("screen", "1.0.0", [computer, browser, game, show])

# What the work brain must have allow-listed for the tools to be callable.
TOOL_NAMES = ("mcp__screen__computer", "mcp__screen__browser",
              "mcp__screen__game", "mcp__screen__show")
