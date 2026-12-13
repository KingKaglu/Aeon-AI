"""Learned screen routines: a path that worked once runs in one go next time.

His order 2026-12-13: "log out of TikTok takes a few minutes, even though it
is easy". The slow part of screen work is the model deciding every step. A
routine is a `computer do` step list that already worked, saved under a name
with the phrases he uses for it. Next time:

- the voice runs it with `screen_do recipe=<name>` (no worker at all),
- the worker runs it with `computer action=routine_run name=<name>`,
- either way the steps run locally in one `screen_tools._do` call.

Built-in recipes (BUILTIN) ship with the code; learned ones live in
workspace/screen-routines.json (gitignored: his sites, his words). A learned
routine with the same name replaces the built-in one. A routine that failed
twice in a row is reported as stale so the brain re-learns it instead of
trusting it.

Safety: a routine never carries `confirm` (an approval is one-shot and his,
never stored), and every step still passes screen_tools' gate when it runs.
Pure module: no Windows/Linux screen imports, so it is testable anywhere.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PATH = os.environ.get("GOAT_ROUTINES_PATH") or os.path.join(
    ROOT, "workspace", "screen-routines.json")

MAX_STEPS = 15                      # same cap as screen_tools.DO_MAX_STEPS
MAX_ROUTINES = 60
STALE_AFTER = 2                     # failures in a row
_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_\-]{1,47}$")
_NOT_A_STEP = ("do", "screenshot", "routine_run", "routine_save",
               "routines", "routine_forget")
_DROP_KEYS = ("confirm",)

BUILTIN: dict[str, dict] = {
    # TikTok web, 2026-12: left rail "More" opens a menu with "Log out"; a
    # dialog asks again with a second "Log out". Zooming out first keeps the
    # rail's labels visible on a small window.
    "tiktok_logout": {
        "triggers": ["log out of tiktok", "log out tiktok", "logout tiktok",
                     "sign out of tiktok", "log me out of tiktok",
                     "tiktok-დან გამოსვლა", "გამოდი tiktok-იდან",
                     "გამოდი ტიკტოკიდან"],
        "steps": [
            {"action": "focus", "target": "TikTok"},
            {"action": "key", "text": "ctrl+minus ctrl+minus ctrl+minus"},
            {"action": "click_text", "text": "More"},
            {"action": "click_text", "text": "Log out", "label": "Log out"},
            {"action": "click_text", "text": "Log out", "label": "Log out",
             "optional": True},
            {"action": "key", "text": "ctrl+0", "optional": True},
        ],
        # With the Aeon Web Hands extension: the same path by DOM, no pixels.
        "web_steps": [
            {"action": "web", "op": "activate", "match": "tiktok"},
            {"action": "web", "op": "click_text", "match": "tiktok", "text": "More"},
            {"action": "web", "op": "click_text", "match": "tiktok",
             "text": "Log out", "label": "Log out"},
            {"action": "web", "op": "click_text", "match": "tiktok",
             "text": "Log out", "label": "Log out", "seconds": 2,
             "optional": True},
        ],
        "note": "TikTok tab must be open in a browser window",
    },
}

_lock = threading.Lock()


def _norm(s: str) -> str:
    s = (s or "").lower().strip()
    s = re.sub(r"^(?:(?:hey|ok(?:ay)?|aeon|goat|please|can you|could you|"
               r"would you)\W+)+", "", s)
    s = re.sub(r"\W+please\W*$", "", s)
    s = re.sub(r"[\s.,!?;:\"']+", " ", s)
    return s.strip()


def _load() -> dict:
    try:
        with open(PATH, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(data: dict) -> None:
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    tmp = PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, PATH)


def all_routines() -> dict[str, dict]:
    """Built-ins overlaid by learned ones."""
    out = {k: dict(v, builtin=True) for k, v in BUILTIN.items()}
    for k, v in _load().items():
        if isinstance(v, dict) and isinstance(v.get("steps"), list):
            out[k] = dict(v, builtin=False)
    return out


def names() -> list[str]:
    return sorted(all_routines())


def get(name: str) -> dict | None:
    return all_routines().get(str(name or "").strip().lower())


def clean_steps(steps) -> list | str:
    """A safe copy of a step list, or an error line."""
    if isinstance(steps, str):
        try:
            steps = json.loads(steps)
        except ValueError:
            return "steps must be a list of actions"
    if not isinstance(steps, list) or not steps:
        return "steps must be a non-empty list"
    if len(steps) > MAX_STEPS:
        return f"at most {MAX_STEPS} steps"
    out = []
    for i, st in enumerate(steps, 1):
        if not isinstance(st, dict):
            return f"step {i} is not an object"
        act = str(st.get("action") or "").strip().lower()
        if not act:
            return f"step {i} has no action"
        if act in _NOT_A_STEP:
            return f"step {i}: {act} can't be part of a routine"
        st = {k: v for k, v in st.items() if k not in _DROP_KEYS}
        st["action"] = act
        out.append(st)
    return out


def save(name: str, steps, triggers=None, note: str = "") -> str:
    """Save (or replace) a learned routine. Returns a one-line result."""
    name = str(name or "").strip().lower().replace(" ", "_")
    if not _NAME_RE.match(name):
        return "ERROR: name must be 2-48 chars of a-z, 0-9, _ or -"
    clean = clean_steps(steps)
    if isinstance(clean, str):
        return f"ERROR: {clean}"
    trig = []
    for t in (triggers or []):
        n = _norm(str(t))
        if n and n not in trig and len(n) <= 120:
            trig.append(n)
    with _lock:
        data = _load()
        if name not in data and len(data) >= MAX_ROUTINES:
            return f"ERROR: {MAX_ROUTINES} routines already; forget an old one first"
        old = data.get(name) or {}
        data[name] = {"steps": clean, "triggers": trig[:12],
                      "note": str(note or "")[:200],
                      "saved": time.strftime("%Y-%m-%d %H:%M"),
                      "runs": int(old.get("runs") or 0), "fails_in_row": 0}
        _write(data)
    return f"saved routine {name!r}: {len(clean)} steps, {len(trig)} trigger phrases"


def auto_name(said: str) -> str:
    """A routine name from his words: "log out of TikTok" -> log_out_of_tiktok.
    Georgian words keep their letters' latin-free form out: falls back to a
    stable hash so the same words always land on the same routine."""
    import hashlib
    words = re.findall(r"[a-z0-9]+", _norm(said))
    stem = "_".join(words)[:40].strip("_")
    if len(stem) < 4:
        stem = "task_" + hashlib.sha1(_norm(said).encode()).hexdigest()[:8]
    return stem


def forget(name: str) -> str:
    name = str(name or "").strip().lower()
    with _lock:
        data = _load()
        if name not in data or data[name].get("stats_only"):
            return (f"{name!r} is built in, can't be forgotten (save one with the "
                    f"same name to replace it)" if name in BUILTIN
                    else f"no learned routine {name!r}")
        del data[name]
        _write(data)
    return f"forgot routine {name!r}"


def record(name: str, ok: bool, ms: int) -> None:
    """Count a run. Built-ins get a learned shadow entry only for their stats."""
    name = str(name or "").strip().lower()
    with _lock:
        data = _load()
        r = data.get(name)
        if r is None:
            base = BUILTIN.get(name)
            if base is None:
                return
            r = {"stats_only": True}
        r["runs"] = int(r.get("runs") or 0) + 1
        r["fails_in_row"] = 0 if ok else int(r.get("fails_in_row") or 0) + 1
        r["last_ms"] = int(ms)
        r["last_run"] = time.strftime("%Y-%m-%d %H:%M")
        data[name] = r
        try:
            _write(data)
        except OSError:
            pass


def _stats(name: str) -> dict:
    return _load().get(name) or {}


def steps_for(name: str, web: bool = False) -> list | str:
    """The steps to run. web=True (the extension is connected) prefers the
    routine's DOM path when it has one."""
    r = get(name)
    if r is None:
        return f"no routine {name!r}; known: {', '.join(names()) or 'none'}"
    if web and isinstance(r.get("web_steps"), list) and r["web_steps"]:
        return list(r["web_steps"])
    return list(r["steps"])


def stale(name: str) -> bool:
    return int(_stats(name).get("fails_in_row") or 0) >= STALE_AFTER


def match(text: str) -> str | None:
    """The routine whose trigger phrase IS this utterance (after trimming
    politeness), or None. Exact only: a routine clicks, so no fuzzy guesses."""
    n = _norm(text)
    if not n:
        return None
    for name, r in all_routines().items():
        if n in (r.get("triggers") or []) and not stale(name):
            return name
    return None


def listing() -> str:
    rows = []
    for name, r in sorted(all_routines().items()):
        st = _stats(name)
        bits = [f"{len(r['steps'])} steps"]
        if r.get("builtin") and not st.get("steps"):
            bits.append("built in")
        if st.get("runs"):
            bits.append(f"{st['runs']} runs")
        if st.get("last_ms"):
            bits.append(f"last {st['last_ms'] / 1000:.1f}s")
        if stale(name):
            bits.append("STALE: failed twice, re-learn it")
        trig = ", ".join((r.get("triggers") or [])[:3])
        rows.append(f"- {name} ({'; '.join(bits)})" + (f" — {trig!r}" if trig else "")
                    + (f" [{r['note']}]" if r.get("note") else ""))
    return "\n".join(rows) or "no routines yet"
