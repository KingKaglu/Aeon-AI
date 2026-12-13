"""GOAT's face: a native, frameless, fullscreen Qt window. No browser.

Run:  cd C:/Users/giorg/projects/goat-standalone-master/python && python ui_qt.py

Design (v7 — "Aeon, your personal assistant", 2026-09-30, from his concept):
- Three columns on a midnight room: a left rail (goat mark, pages, a live
  presence card), the centre (greeting over a painted mountain range, quick
  actions, recent exchanges, the composer), and a right rail (search, the
  brain in use, tools / live activity, system switches, today).
- Built from what the older faces taught, not from the mockup's fiction:
  every card is a real GOAT capability (sight, hands, reflexes, web, skills,
  memory.md) — no invented models or features. The spoken reply still
  reveals word-for-word with the voice; the work log (steps, thinking,
  context meter) lives in the right rail's Activity card; collapse still
  goes to the dot + message card; Snap, the remembered box, the global zoom,
  themes and every shortcut carry over.
- The mountain scenery is painted (seeded ridges, snow, stars) and cached —
  no image files, no per-frame cost.

Older design notes (v6 — "the instrument, not the spaceship", now with margins):
Every AI-generated assistant UI is the same cyan-on-black cockpit: orbs,
hex grids, fake telemetry. This is deliberately the opposite — the design
language of a beautiful instrument sitting in a dark room:

- Warm near-black. One accent (amber). Paper-white type. No boxes, no
  borders, no panels, no glow-for-glow's-sake.
- ONE living element: a thin horizontal string of light stretched across
  the screen. It is GOAT's presence. Flat and breathing when idle; ripples
  with Giorgi's voice while listening; rolls in slow smooth waves while
  GOAT speaks (driven by the real speaker envelope); shivers finely while
  thinking.
- Below the string, the conversation is pure typography: his words small
  and quiet in amber-gray, GOAT's answer in large light editorial type.
  Older exchanges dim and stack upward like a page you can scroll.
- Tool use is a single quiet gray line ("· read — STATE.md"), not chips.
- Voice-first, typing first-class: a bare underline field sits quietly at
  the bottom, always there. Ctrl+K focuses it; Esc clears it (then Esc
  leaves fullscreen).
- Themes: four rooms for the same instrument (ember / paper / phosphor /
  graphite), each one accent, chosen from the top bar or Ctrl+T, persisted
  in ui-config.json.
- Settings drawer (⚙ or Ctrl+,): theme, text size, voice on/off + level,
  wake word, mic mute, new chat / restart — every switch typographic, saved
  instantly to ui-config.json, engine flags applied live via bind_engine().
- Footer is one small line of plain words: state · model · uptime. The
  shortcut hints give up their space to it rather than overprint (v6).
- v6, after reading the rendered window at 100% and 175%: the transcript is a
  real reading column (reading margins, measure capped near 78 characters),
  the page's BONES scale with the global zoom instead of only its type, and
  the scroll rails stopped reading as hard rules down the edges.

Threading: Qt owns the main thread; GoatApp's asyncio loop runs on a
daemon thread. Events cross via a Signal; typed input crosses back via
run_coroutine_threadsafe inside submit_text.
"""
import asyncio
import ctypes
import ctypes.wintypes
import html
import json
import math
import os
import random
import re
import shutil
import sys
import threading
import time

# Before numpy loads (2026-10-01, RAM): OpenBLAS reserves a work buffer per
# CPU thread at import — ~360 MB committed in this process for matrix math
# GOAT never does (audio blocks are tiny; the VAD runs in onnxruntime).
# One thread: same speed for GOAT's work, measured.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import numpy as np  # noqa: E402
from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QFileSystemWatcher,
    QPoint,
    QSize,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    Qt,
    QTimer,
    QUrl,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QGuiApplication,
    QIcon,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QPixmap,
    QRadialGradient,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QMenu,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
import subprocess

# tts_edge is imported where it's used: at the top it pulled scipy.signal
# and edge_tts (~2s) in FRONT of the window. The engine thread loads it
# anyway, behind the first paint.
from goat_paths import GOAT_ROOT
from ui_palette import CommandPalette, Entry, ProactiveCard

# Linux (2026-11-22 port): a PNG (make_icon.py writes aeon.png next to goat.ico)
ICON = os.path.join(GOAT_ROOT, "goat.ico" if sys.platform == "win32" else "aeon.png")
if not os.path.exists(ICON):
    ICON = os.path.join(GOAT_ROOT, "goat.ico")
INBOX = os.path.join(GOAT_ROOT, "inbox")  # pasted images land here
UI_CONFIG = os.path.join(GOAT_ROOT, "ui-config.json")

# ---- themes ----
# Same instrument, different rooms. Each theme keeps the design law:
# one accent, quiet type, no boxes. Values are the full palette a theme
# needs — nothing is derived at runtime so each can be hand-tuned.
# Brightened 2026-07-11 (Giorgi: "UI colours look little dark") — dark
# themes lifted a full step: backgrounds up from near-black, dim/faint
# raised so secondary text is READABLE, not archaeological.
THEMES = {
    # v10 (his order 2026-11-16: "this UI/UX for GOAT, rename it Aeon"): the
    # Aeon mockup. Near-black instrument, one lime accent, a particle sphere
    # for the presence, glass panes over a faded grid. "sphere" swaps the
    # ring-on-a-string for the 3D point sphere (Presence), "grid" paints the
    # faded grid (Backdrop), "aurora_k" turns the aurora down to a whisper.
    # "work" (Claude's light) is the mockup's ice blue.
    # v11 (his order 2026-11-22: "more AI than a normal desktop app"): the
    # presence mockup. Same instrument, but the sphere's light follows the
    # state (lime voice, ice-blue listening/work, violet thinking), tools
    # orbit it as satellites, a dot field replaces the grid, and an
    # Awareness pane shows what Aeon notices. "core" = the v11 sphere,
    # "dots" = the dot field, "aware" = the Awareness pane, "mind" = the
    # colour of thinking. "aeon v10" keeps the previous face.
    # v12 (his order 2026-11-25: "simplify it, more realistic and
    # futuristic"; mockup workspace/aeon-redesign): near-black room, cyan
    # glass orb, lime only for the send button and "listening", the top bar
    # down to the wordmark and one status capsule, four ghost icons on the
    # rail, Claude's column a small floating card. "v12" switches the layout
    # (GoatWindow._apply_v12); "aeon v11" keeps the previous face.
    "aeon": {
        "bg_top": "#05080c", "bg_bot": "#020305",
        "paper": "#eef4f8", "dim": "#93a3b3", "faint": "#5d6b7a",
        "accent": "#c6f24e", "accent2": "#e2ff9a", "string_base": "#4d5a66",
        "you_old": "#93a3b3", "reply_old": "#93a3b3", "sel": "#173a46",
        "rail": "#030507", "card": "#0a0f14", "line": "#141c24",
        "glow": "#0b2c38", "ok": "#6be3a8", "danger": "#ff7468",
        "work": "#6fdcff", "mind": "#b7a6ff", "glass": True, "sphere": True,
        "grid": True, "core": True, "v12": True, "halo": "#3fc6f0",
        "aurora": ("#6fdcff", "#0f6c8a", "#6fdcff", "#0f6c8a"),
        "aurora_k": 0.06,
    },
    "aeon v11": {
        "bg_top": "#070a0f", "bg_bot": "#05070b",
        "paper": "#eef2f7", "dim": "#9ba7b8", "faint": "#76829a",
        "accent": "#c8ff4d", "accent2": "#e4ff9e", "string_base": "#56616d",
        "you_old": "#9ba7b8", "reply_old": "#9ba7b8", "sel": "#38481a",
        "rail": "#06080c", "card": "#0b0f16", "line": "#1a212c",
        "glow": "#2d3a12", "ok": "#6be3a8", "danger": "#ff7468",
        "work": "#7fd4ff", "mind": "#b7a6ff", "glass": True, "sphere": True,
        "grid": True, "core": True, "dots": True, "aware": True,
        "aurora": ("#c8ff4d", "#7fd4ff", "#b7a6ff", "#7fd4ff"),
        "aurora_k": 0.12,
    },
    "aeon v10": {
        "bg_top": "#07090d", "bg_bot": "#05070a",
        "paper": "#f2f5f7", "dim": "#a3aeba", "faint": "#808b97",
        "accent": "#c8ff4d", "accent2": "#e4ff9e", "string_base": "#56616d",
        "you_old": "#a3aeba", "reply_old": "#a3aeba", "sel": "#38481a",
        "rail": "#06080b", "card": "#0e1116", "line": "#1e242c",
        "glow": "#2d3a12", "ok": "#6be3a8", "danger": "#ff7468",
        "work": "#7fd4ff", "glass": True, "sphere": True, "grid": True,
        "aurora": ("#c8ff4d", "#7fd4ff", "#c8ff4d", "#7fd4ff"),
        "aurora_k": 0.16,
    },
    # v9 (his order 2026-11-12: "a glassy UI"): frosted panes over slow
    # coloured light. "glass" turns the surfaces into light panes (build_style)
    # and the room into an aurora (Backdrop), so the panes have something to
    # catch. Every other theme stays exactly as it was.
    "glass": {
        "bg_top": "#0c1226", "bg_bot": "#05070e",
        "paper": "#f3f6ff", "dim": "#a9b4d0", "faint": "#6c7896",
        "accent": "#6fa8ff", "accent2": "#a9cbff", "string_base": "#4a5a80",
        "you_old": "#c3cfe8", "reply_old": "#b3bdd2", "sel": "#2a4a86",
        "rail": "#080c18", "card": "#151d33", "line": "#2a3550",
        "glow": "#6b5bd6", "ok": "#5fe0a0", "danger": "#ff7468",
        "work": "#ffc27a", "glass": True,
        "aurora": ("#4f7dff", "#9b6bff", "#22c7c0", "#ff6fae"),
    },
    # v7 (his concept, 2026-09-30): midnight navy, one electric-blue accent,
    # a dusk glow behind the mountains. The default room of the new face.
    "midnight": {
        "bg_top": "#0b1324", "bg_bot": "#060a14",
        "paper": "#e9eefa", "dim": "#8e9ab4", "faint": "#56627d",
        # v8 (2026-10-24): accent softened to #5aa2ff (the voice), Claude's
        # own colour added as "work".
        "accent": "#5aa2ff", "accent2": "#8cc0ff", "string_base": "#3a4a6b",
        "you_old": "#b9c6e0", "reply_old": "#aab4c8", "sel": "#1d3b6e",
        "rail": "#070c18", "card": "#0f1a2e", "line": "#1c2a44",
        "glow": "#6a4d63", "ok": "#4fd18b", "danger": "#ff6b5e",
        "work": "#f2b36b",
    },
    # The HUD (his order 2026-09-26: "the whole interface, like JARVIS").
    # "hud" switches on the painted layer — arc reactor, grid, corner
    # brackets — so every other theme stays exactly the instrument it was.
    "jarvis": {         # deep-space navy, arc-reactor cyan
        "bg_top": "#081521", "bg_bot": "#030a11",
        "paper": "#e2f7ff", "dim": "#82b5c9", "faint": "#39677e",
        "accent": "#3fd6ff", "string_base": "#2f86a6",
        "you_old": "#66c3e2", "reply_old": "#9fc6d5", "sel": "#0e4a66",
        "work": "#ffb35e", "hud": True,
    },
    "ember": {          # the original: warm dark, amber string
        "bg_top": "#1a1713", "bg_bot": "#14110e",
        "paper": "#f4ede0", "dim": "#948d7e", "faint": "#5c5649",
        "accent": "#ffb35e", "string_base": "#948d7e",
        "you_old": "#c09263", "reply_old": "#aca395", "sel": "#5a4429",
        "work": "#8fb8ff",
    },
    "paper": {          # daylight: warm paper, ink type, vermilion accent
        "bg_top": "#f6f1e7", "bg_bot": "#efe9db",
        "paper": "#1e1b16", "dim": "#7a7365", "faint": "#a29a86",
        "accent": "#c74a24", "string_base": "#7a7365",
        "you_old": "#a05a3c", "reply_old": "#5f5a50", "sel": "#f0c9b8",
        "work": "#2f6fb0", "ok": "#1f9d55", "danger": "#c0392b",
    },
    "phosphor": {       # night instrument: green-black, phosphor trace
        "bg_top": "#101812", "bg_bot": "#0c120d",
        "paper": "#e2f0e4", "dim": "#82997f", "faint": "#4a5f50",
        "accent": "#66f096", "string_base": "#82997f",
        "you_old": "#6aae80", "reply_old": "#9db3a1", "sel": "#265a38",
        "work": "#f0d066",
    },
    "graphite": {       # mono: near-black, white-hot string
        "bg_top": "#18181b", "bg_bot": "#121214",
        "paper": "#f0f0f2", "dim": "#94949b", "faint": "#5a5a63",
        "accent": "#ffffff", "string_base": "#94949b",
        "you_old": "#b6b6bc", "reply_old": "#a8a8af", "sel": "#44444f",
        "work": "#9aa0ff",
    },
}
THEME_ORDER = ["aeon", "aeon v11", "aeon v10", "glass", "midnight", "jarvis", "ember", "paper", "phosphor", "graphite"]


def _hex_mix(a: str, b: str, f: float) -> str:
    ca, cb = QColor(a), QColor(b)
    return QColor(int(ca.red() + (cb.red() - ca.red()) * f),
                  int(ca.green() + (cb.green() - ca.green()) * f),
                  int(ca.blue() + (cb.blue() - ca.blue()) * f)).name()


def _complete_theme(t: dict) -> dict:
    """The v7 face needs a few more tokens than the older rooms defined
    (rail, card, line, glow…). Derive them so every theme still works; a
    theme that sets them itself (midnight) keeps its hand-tuned values."""
    t = dict(t)
    t.setdefault("rail", _hex_mix(t["bg_bot"], "#000000", 0.25))
    t.setdefault("card", _hex_mix(t["bg_top"], t["paper"], 0.05))
    t.setdefault("line", _hex_mix(t["bg_top"], t["paper"], 0.12))
    t.setdefault("accent2", _hex_mix(t["accent"], t["paper"], 0.35))
    t.setdefault("glow", _hex_mix(t["bg_top"], t["accent"], 0.35))
    t.setdefault("ok", "#4fd18b")
    # v8 tokens (2026-10-24). surface/surface2/hairline are paper laid over
    # the room at 5.5% / 9% / 6%: one neutral lift instead of navy boxes.
    # "work" is Claude's colour and goes ONLY on Claude's marks; "danger"
    # replaces the hard-coded reds.
    t.setdefault("danger", "#ff6b5e")
    t.setdefault("work", "#f2b36b")
    t.setdefault("surface", _hex_mix(t["bg_top"], t["paper"], 0.055))
    t.setdefault("surface2", _hex_mix(t["bg_top"], t["paper"], 0.09))
    t.setdefault("hairline", _hex_mix(t["bg_top"], t["paper"], 0.06))
    # v11: the colour of thinking (the reasoning trace, the violet sphere).
    t.setdefault("mind", _hex_mix(t["accent"], t["paper"], 0.45))
    return t


for _n in THEMES:
    THEMES[_n] = _complete_theme(THEMES[_n])


# Reply type sizes (px) for the line GOAT is saying now. v8 (2026-10-24):
# the current reply is the hero again (27), older replies drop to 0.78x in
# Light, so the newest line reads first.
TEXT_SIZES = {"small": 24, "normal": 27, "large": 31}
REPLY_OLD_K = 0.78
# Manual brain roster (his order 2026-07-17): three independent roles he sets
# by hand from the drawer — no auto-routing, no escalation. Values are the
# display names the engine (goat_app) understands directly.
#   working brain  — the one brain (2026-09-23: the talking brain is gone);
#                    it hears everything, sees the desktop, and speaks.
#   hard brain     — the same, on the heavier model.
# Roster refreshed 2026-09-14: Opus 5 replaces Opus 4.8, Fable 5.1 replaces
# Fable 5. Opus 5 leads because Fable bills from a credit bucket his account
# doesn't have (measured) — picking Fable still works, the engine just falls
# back to Opus 5 instead of dead-ending the work lane.
# 2026-09-25: Opus 5.5 replaces Opus 5 as the default (his order).
WORK_OPTS = ["opus 5.5", "fable 5.1"]
# Old names, so a saved config from before the refresh lands on the model
# that replaced its pick instead of being silently reset.
WORK_OPTS_RENAMED = {"fable 5": "fable 5.1", "opus 5": "opus 5.5",
                     "opus 4.8": "opus 5.5", "opus 4.6": "opus 5.5",
                     "sonnet 4.6": "opus 5.5"}
# Thinking depth on the work lane (his order 2026-09-14: "highest thinking").
# Same ladder the API exposes; "max" is the top and the default.
EFFORT_OPTS = ["low", "medium", "high", "xhigh", "max"]
# Global interface zoom — one factor scales EVERY font/padding in the app.
# Drawer offers presets; voice can set any value in [MIN,MAX] via set_ui_scale.
UI_SCALES = {"100%": 1.0, "125%": 1.25, "150%": 1.5, "175%": 1.75, "200%": 2.0}
UI_SCALE_MIN, UI_SCALE_MAX = 0.7, 2.5
# GOAT's speaker level (multiplier on the synthesized voice only).
VOICE_LEVELS = {"quiet": 0.6, "normal": 1.0, "loud": 1.4}
# Who GOAT sounds like — the voices themselves live in tts_edge.CHARACTERS.
VOICE_CHARACTERS = ["goat", "ultron"]

# "ორივე" (both) = the bilingual ear: scribe auto-detects each utterance
# and GOAT answers in whatever language that utterance was in.
LANGS = {"english": "en", "ქართული": "ka", "ორივე": "auto"}

# Friendly UI-part name → palette key(s) the color tool can override.
COLOR_PARTS = {"text": ["paper"], "accent": ["accent"],
               "background": ["bg_top", "bg_bot"]}

# Bumped when a new face should re-seat the theme once (v7 → midnight,
# v9 → glass, v10 → aeon, v11 → the aeon presence).
DESIGN_VERSION = 12

DEFAULT_CFG = {"theme": "aeon", "text": "normal", "voice": True,
               "level": "normal", "wake": True, "ontop": False,
               "lang": "en", "character": "goat",
               "work_model": "fable 5.1", "hard_model": "fable 5.1",
               "effort": "high", "last_lang": "en",
               "scale": 1.0, "colors": {},
               "geom": None,    # [x, y, w, h] — remembered window box
               "mind_dismissed": "",  # the On my mind thought he dismissed
               "bubble": None,  # [x, y] — remembered collapsed-bubble corner
               "dock": "island",  # collapsed form: "island" (top centre) | "bubble"
               # The floating "what Claude is doing" card while the window is
               # away: off by his order 2026-11-25 ("I don't like it").
               "live_window": "off",
               "design": 0}     # last DESIGN_VERSION this config has seen


def load_ui_config() -> dict:
    cfg = dict(DEFAULT_CFG)
    try:
        # utf-8-SIG: PowerShell's `Out-File -Encoding utf8` (5.1) writes a
        # BOM, and a BOM made json.load throw — which silently reset every
        # preference he had (theme, brains, effort) to the defaults. Reading
        # BOM-tolerantly costs nothing and makes that class of edit safe.
        with open(UI_CONFIG, encoding="utf-8-sig") as f:
            saved = json.load(f)
        if isinstance(saved, dict):
            cfg.update({k: v for k, v in saved.items() if k in cfg})
    except (OSError, json.JSONDecodeError):
        pass
    # A new face arrives in its own room once; after that his pick sticks.
    if not isinstance(cfg.get("design"), int) or cfg["design"] < DESIGN_VERSION:
        cfg["theme"] = DEFAULT_CFG["theme"]
        cfg["design"] = DESIGN_VERSION
    if cfg["theme"] not in THEMES:
        cfg["theme"] = "midnight"
    if cfg["text"] not in TEXT_SIZES:
        cfg["text"] = "normal"
    if cfg["level"] not in VOICE_LEVELS:
        cfg["level"] = "normal"
    if cfg["lang"] not in LANGS.values():
        cfg["lang"] = "en"
    if cfg["character"] not in VOICE_CHARACTERS:
        cfg["character"] = "goat"
    cfg.pop("talk_brain", None)      # retired 2026-09-23 (one brain)
    for key in ("work_model", "hard_model"):
        if cfg[key] not in WORK_OPTS:
            cfg[key] = WORK_OPTS_RENAMED.get(cfg[key], "opus 5.5")
    if cfg["effort"] not in EFFORT_OPTS:
        cfg["effort"] = "max"
    if cfg["last_lang"] not in ("en", "ka"):
        cfg["last_lang"] = "en"
    try:
        cfg["scale"] = min(UI_SCALE_MAX, max(UI_SCALE_MIN, float(cfg["scale"])))
    except (TypeError, ValueError):
        cfg["scale"] = 1.0
    if not isinstance(cfg.get("colors"), dict):
        cfg["colors"] = {}
    return cfg


def save_ui_config(cfg: dict):
    try:
        with open(UI_CONFIG, "w", encoding="utf-8") as f:
            json.dump(cfg, f)
    except OSError:
        pass  # preferences — never worth an error


# Sizes bumped 2026-07-11, then made globally scalable 2026-07-12 (Giorgi:
# "increase the icon/UI sizes by 50%" — GOAT resizes its OWN interface).
# Every px passes through _s(scale): one control zooms the whole app.
#
# 2026-07-20 "instrument, refined" (Giorgi picked direction A):
#   voice  — Segoe UI Variable Display for GOAT's spoken lines (Georgian
#            glyphs fall through to plain Segoe UI automatically),
#   machine — Cascadia Mono for everything the MACHINE says about itself
#            (clock, state, steps, models, shortcuts, meters),
#   bones  — hairline rules at ~40% of the theme's faint tone.
# Palettes, the string, and the one-accent law are untouched.
VOICE_FONT = "'Segoe UI Variable Display', 'Segoe UI'"
BODY_FONT = "'Segoe UI Variable Text', 'Segoe UI'"
MONO_FONT = "'Cascadia Mono', 'Consolas'"
if sys.platform != "win32":   # Linux (2026-11-22 port): Segoe/Cascadia are Windows-only
    VOICE_FONT = "'Noto Sans', 'Ubuntu', 'Noto Sans Georgian'"
    BODY_FONT = "'Noto Sans', 'Ubuntu', 'Noto Sans Georgian'"
    MONO_FONT = "'Ubuntu Mono', 'DejaVu Sans Mono'"


# ---- the page's bones (v7, 2026-09-30) ----
# Every size below is at 100% and passes through the global zoom in
# _apply_metrics(), so at 200% the furniture grows with the type (the v6
# lesson: scaling only fonts crowded big type into small rooms).
RAIL_W = 72                       # v8 icon rail: the ring mark + page icons
SIDE_W = 384                      # Claude's work column (out only while it works)
# v8: margins sit on the 4/8/16/24/32 spacing scale.
CENTER_MARGIN = (32, 4, 32, 16)   # centre column (under the top bar)
TOPBAR_MARGIN = (32, 8, 12, 0)    # Ctrl K hint · window buttons
RAIL_MARGIN = (14, 18, 14, 24)
DESK_MAX_W = 1270                 # Home desk columns, centred (mockup A)
COMPOSER_MAX_W = 900              # the box keeps a readable width, centred
TITLEBAR_H = 52                   # the drag band along the top edge
# The chat transcript is still the one true reading column: reading margins
# and a measure, never a spreadsheet row (v6).
READ_MARGIN = (6, 0, 18, 0)
READ_MEASURE_CH = 72
WORK_MARGIN = (28, 12, 16, 22)    # inside the work column

# Segoe Fluent Icons (Win 11) with MDL2 as the Win 10 fallback. Glyphs are
# private-use codepoints; a name table keeps the call sites readable.
ICON_FONT = "'Segoe Fluent Icons', 'Segoe MDL2 Assets'"
IC = {
    "home": "", "chat": "", "skills": "", "files": "",
    "memory": "", "tools": "", "settings": "",
    "search": "", "attach": "", "mic": "", "send": "",
    "mute": "", "globe": "", "eye": "", "code": "",
    "desktop": "", "bolt": "", "doc": "", "photo": "",
    "volume": "", "chev": "", "more": "", "clock": "",
    "min": "", "max": "", "restore": "", "close": "",
    "work": "", "book": "", "money": "", "game": "",
    "video": "", "music": "", "copy": "", "add": "",
    "folder": "", "lang": "", "brain": "", "hand": "",
    "sync": "", "down": "", "open": "", "check": "",
    "phone": "\ue8ea", "mail": "\ue715", "bell": "\uea8f",
}

# Linux (2026-11-22 port): Segoe Fluent Icons only ships with Windows, so its
# private-use glyphs drew as empty boxes. Same names, Material Symbols
# Rounded glyphs (Apache-2.0, fonts/AeonIcons.ttf = the subset used here).
ICON_FONT_FILE = os.path.join(GOAT_ROOT, "fonts", "AeonIcons.ttf")
if sys.platform != "win32":
    ICON_FONT = "'Material Symbols Rounded'"
    IC = {
        "home": "\ue9b2",
        "chat": "\ue0c9",
        "skills": "\ue87b",
        "files": "\ue873",
        "memory": "\uea4a",
        "tools": "\uf8cd",
        "settings": "\ue8b8",
        "search": "\uef7a",
        "attach": "\ue226",
        "mic": "\ue31d",
        "send": "\ue163",
        "mute": "\ue02b",
        "globe": "\uea07",
        "eye": "\ue8f4",
        "code": "\ue86f",
        "desktop": "\ue30c",
        "bolt": "\uea0b",
        "doc": "\uef42",
        "photo": "\ue3f4",
        "volume": "\ue050",
        "chev": "\ue5cc",
        "more": "\ue5d3",
        "clock": "\uefd6",
        "min": "\ue931",
        "max": "\ue3c6",
        "restore": "\ue3e0",
        "close": "\ue5cd",
        "work": "\ue943",
        "book": "\uea19",
        "money": "\uef63",
        "game": "\uea28",
        "video": "\ue404",
        "music": "\ue405",
        "copy": "\ue14d",
        "add": "\ue145",
        "folder": "\ue2c7",
        "lang": "\ue8e2",
        "brain": "\ue10e",
        "hand": "\ue764",
        "sync": "\ue627",
        "down": "\ue5cf",
        "open": "\ue89e",
        "check": "\ue668",
    }


def hairline(t: dict, alpha: int = 100) -> str:
    """rgba() of the theme's faint tone — rules that whisper, not shout."""
    return rgba(t["faint"], alpha)


def rgba(hexcol: str, alpha: int) -> str:
    c = QColor(hexcol)
    return f"rgba({c.red()},{c.green()},{c.blue()},{max(0, min(255, alpha))})"


def build_style(t: dict, reply_px: int = 20, scale: float = 1.0) -> str:
    def s(px: float) -> int:
        return max(1, round(px * scale))
    reply = max(1, round(reply_px * scale))
    acc, acc2 = t["accent"], t["accent2"]
    # v8 surfaces: paper lifted off the room, not navy boxes. Mostly opaque
    # so the painted scenery behind a card never fights the words on it.
    card = rgba(t["surface"], 215)
    card_hi = rgba(t["surface2"], 235)
    line = rgba(t["paper"], 15)          # hairline: paper at 6%
    ring = rgba(acc, 102)                # focus / hover ring: accent at 40%
    tint = rgba(acc, 34)
    tint_hi = rgba(acc, 60)
    danger, work = t["danger"], t["work"]
    danger_soft = _hex_mix(danger, t["paper"], 0.25)
    composer_bg = rgba(t["surface"], 235)
    palette_bg = _hex_mix(t["surface"], t["bg_top"], 0.25)
    pcard_bg = _hex_mix(t["surface"], t["bg_top"], 0.15)
    menu_bg = t["surface"]
    send_bg = acc
    desk_pane = "background: transparent; border: none;"
    if t.get("glass"):
        # Glass: a pane is white light, brighter at its top edge, with a
        # light rim. Qt has no backdrop blur, so the room behind is painted
        # soft (Backdrop) and the panes stay thin. Things that float over
        # text (palette, proactive card, menu) are frosted nearly opaque so
        # the words under them never show through.
        def pane(top: int, bot: int) -> str:
            return ("qlineargradient(x1:0, y1:0, x2:0, y2:1, "
                    f"stop:0 {rgba('#ffffff', top)}, stop:1 {rgba('#ffffff', bot)})")
        card, card_hi = pane(30, 11), pane(46, 20)
        line = rgba("#ffffff", 46)
        composer_bg = pane(40, 18)
        frost = _hex_mix(t["bg_top"], "#ffffff", 0.09)
        palette_bg = pcard_bg = menu_bg = rgba(frost, 238)
        send_bg = ("qlineargradient(x1:0, y1:0, x2:1, y2:1, "
                   f"stop:0 {acc2}, stop:1 {acc})")
        desk_pane = (f"background: {pane(24, 8)}; border: 1px solid {rgba('#ffffff', 34)}; "
                     f"border-radius: {s(20)}px; padding: {s(16)}px {s(10)}px {s(10)}px {s(10)}px;")
    # v11 tokens: the colour of thinking, the Awareness pane, and (core
    # themes) the reasoning trace in violet mono under the live step.
    mind = t.get("mind", acc2)
    if t.get("glass"):
        aware_pane = (f"background: qlineargradient(x1:0, y1:0, x2:0, y2:1, "
                      f"stop:0 {rgba('#ffffff', 16)}, stop:1 {rgba('#ffffff', 5)}); "
                      f"border: none; border-right: 1px solid {rgba('#ffffff', 22)};")
    else:
        aware_pane = (f"background: {rgba(t['surface'], 120)}; border: none; "
                      f"border-right: 1px solid {line};")
    core_rules = ""
    if t.get("core"):
        core_rules = (f"QLabel#stepThought {{{{ color: {mind}; font-family: {MONO_FONT}; "
                      f"font-size: {s(12)}px; }}}}\n"
                      f"QLabel#replyNow {{{{ font-weight: 300; }}}}")
        core_rules = core_rules.replace("{{", "{").replace("}}", "}")
    v12_rules = ""
    if t.get("v12"):      # the v12 face (mockup workspace/aeon-redesign)
        lime, cyan = t["accent"], t["work"]
        amb, amb_a = _ambient_light()
        amb_hi = _hex_mix(amb.name(), "#ffffff", 0.45)
        amb_pane = ("qlineargradient(x1:0, y1:0, x2:0, y2:1, "
                    f"stop:0 {rgba(amb_hi, round(18 + 90 * amb_a))}, "
                    f"stop:1 {rgba(t['paper'], 4)})")
        v12_rules = f"""
QLabel#wordmark {{ color: {t['paper']}; font-family: {MONO_FONT}; font-size: {s(14)}px;
  font-weight: 600; }}
QFrame#statusPill {{ background: {rgba(t['paper'], 6)}; border: 1px solid {rgba(t['paper'], 24)};
  border-radius: {s(13)}px; padding: {s(3)}px {s(12)}px; }}
QLabel#statusText {{ color: {t['dim']}; font-size: {s(11)}px; }}
QPushButton#nav {{ background: transparent; border: none; }}
QPushButton#nav:hover {{ background: {rgba(cyan, 14)}; border-radius: {s(10)}px; }}
QPushButton#nav[on="true"] {{ background: transparent; }}
QLabel#hello {{ color: {t['paper']}; font-size: {s(26)}px; font-weight: 300; padding-top: {s(18)}px; }}
QLabel#helloSub {{ color: {t['faint']}; font-size: {s(12)}px; }}
QFrame#composer {{ background: {rgba(t['paper'], 5)}; border: 1px solid {rgba(t['paper'], 22)};
  border-radius: {s(25)}px; }}
QFrame#composer:focus-within {{ border: 1px solid {rgba(cyan, 90)}; }}
QPushButton#sendbtn {{ background: qradialgradient(cx:0.5, cy:0.5, radius:0.6, fx:0.4, fy:0.35,
  stop:0 {t['accent2']}, stop:0.6 {lime}, stop:1 {_hex_mix(lime, '#000000', 0.25)});
  border: none; border-radius: {s(17)}px; min-width: {s(34)}px; max-width: {s(34)}px;
  min-height: {s(34)}px; max-height: {s(34)}px; color: #0b1500; }}
QPushButton#sendbtn:hover {{ background: {t['accent2']}; }}
QLabel#hintRow {{ color: {t['dim']}; font-family: {MONO_FONT}; font-size: {s(10)}px; }}
QLabel#orbCaption {{ color: {cyan}; }}
QLabel#workHead {{ color: {cyan}; }}
QLabel#workTitle {{ font-size: {s(16)}px; }}
QLabel#workNow {{ color: {t['dim']}; font-size: {s(12)}px; padding-top: {s(10)}px; }}
QPushButton#stopBtn {{ color: {t['danger']}; background: transparent; border: none;
  font-family: {MONO_FONT}; font-size: {s(11)}px; padding: 0; }}
QLabel#statusMeta {{ color: {t['faint']}; font-family: {MONO_FONT}; font-size: {s(10.5)}px; }}
QLabel#navLabel[peek="false"][on="false"] {{ color: transparent; }}
/* one button language (2026-12-01): pills, a cyan rim and glow on hover,
   a darker press — chips, icon buttons, window buttons, links alike */
QPushButton#chip {{ background: {amb_pane}; border: 1px solid {rgba(t['paper'], 22)};
  border-radius: {s(14)}px; color: {t['paper']}; }}
QPushButton#chip:hover, QPushButton#cbtn:hover, QPushButton#micbtn:hover,
QPushButton#pcardBtn:hover, QPushButton#routeChip:hover {{
  background: {rgba(cyan, 26)}; border: 1px solid {rgba(cyan, 120)}; color: {t['paper']}; }}
QPushButton#chip:pressed, QPushButton#cbtn:pressed, QPushButton#micbtn:pressed,
QPushButton#pcardBtn:pressed, QPushButton#winbtn:pressed {{ background: {rgba(cyan, 12)}; }}
QPushButton#chip[on="true"] {{ background: {rgba(cyan, 30)}; border: 1px solid {cyan}; }}
QPushButton#cbtn {{ border: 1px solid transparent; border-radius: {s(16)}px; }}
QPushButton#pcardBtn {{ border-radius: {s(14)}px; }}
QPushButton#winbtn {{ border-radius: {s(14)}px; }}
QPushButton#winbtn:hover {{ background: {rgba(cyan, 20)}; color: {t['paper']}; }}
QPushButton#link:hover, QPushButton#linkDim:hover {{ color: {cyan}; }}
/* frosted panes carry the time-of-day light (2026-12-01) */
QFrame#composer {{ background: {amb_pane}; }}
QFrame#card, QFrame#actionCard, QFrame#mindCard, QFrame#search {{ background: {amb_pane};
  border: 1px solid {rgba(t['paper'], 20)}; }}
QFrame#actionCard:hover {{ background: {rgba(cyan, 16)}; border: 1px solid {rgba(cyan, 110)}; }}
QFrame#deskPane {{ background: {amb_pane}; border: 1px solid {rgba(t['paper'], 18)};
  border-radius: {s(20)}px; padding: {s(16)}px {s(10)}px {s(10)}px {s(10)}px; }}
QFrame#statusPill {{ background: {amb_pane}; }}
"""
    # Labels: 11 px mono caps, +1.6 px tracking (caps set by mklabel).
    track = f"{1.6 * scale:.1f}"
    return f"""
QWidget {{ color: {t['paper']}; font-family: {BODY_FONT}; font-size: {s(15)}px; }}
QToolTip {{ color: {t['paper']}; background: {t['card']}; border: 1px solid {line};
  padding: {s(4)}px {s(8)}px; }}

/* ---- icons ---- */
QLabel#ico, QLabel#icoAcc, QLabel#icoTile {{ font-family: {ICON_FONT}; }}
QLabel#ico {{ color: {t['dim']}; font-size: {s(17)}px; }}
QLabel#icoAcc {{ color: {acc2}; font-size: {s(18)}px; }}
QLabel#icoTile {{
  color: {acc2}; font-size: {s(17)}px; background: {rgba(acc, 30)};
  border: 1px solid {rgba(acc, 55)}; border-radius: {s(10)}px;
}}

/* ---- left rail ---- */
QLabel#brand {{ color: {t['paper']}; font-family: {VOICE_FONT};
  font-size: {s(27)}px; font-weight: 600; }}
QLabel#brandSub {{ color: {t['dim']}; font-size: {s(12)}px; }}
QPushButton#nav {{
  background: transparent; border: none; border-radius: {s(12)}px;
  min-width: {s(44)}px; max-width: {s(44)}px; min-height: {s(44)}px; max-height: {s(44)}px;
  padding: 0;
}}
QPushButton#nav:hover {{ background: {rgba(t['paper'], 12)}; }}
QPushButton#nav:pressed {{ background: {rgba(t['paper'], 6)}; }}
QPushButton#nav[on="true"] {{ background: {rgba(acc, 36)}; }}
QLabel#navLabel {{ color: {t['faint']}; font-size: {s(10)}px; }}
QLabel#navLabel[on="true"] {{ color: {t['paper']}; }}
QLabel#statedot {{ color: {t['ok']}; font-size: {s(11)}px; }}
QLabel#statedot[mood="busy"] {{ color: {acc2}; }}
QLabel#statedot[mood="off"] {{ color: {t['faint']}; }}
QLabel#statedot[mood="bad"] {{ color: {danger}; }}
QLabel#stateword {{ color: {t['paper']}; font-family: {MONO_FONT}; font-size: {s(11)}px;
  font-weight: 500; letter-spacing: {track}px; }}
QLabel#footer {{ color: {t['faint']}; font-family: {MONO_FONT}; font-size: {s(11)}px; }}

/* ---- centre ---- */
QLabel#hello {{ color: {t['paper']}; font-family: {VOICE_FONT};
  font-size: {s(44)}px; font-weight: 300; }}
QLabel#helloSub {{ color: {t['dim']}; font-size: {s(15)}px; }}
QLabel#brainsLine {{ font-family: {MONO_FONT}; font-size: {s(11)}px; }}
QLabel#ambient {{ color: {t['faint']}; font-size: {s(13)}px; }}
QFrame#actionCard {{
  background: {card}; border: 1px solid {line}; border-radius: {s(16)}px;
  text-align: left; padding: 0;
}}
QFrame#actionCard:hover {{ background: {card_hi}; border: 1px solid {ring}; }}
QFrame#actionCard[on="true"] {{ border: 1px solid {acc}; background: {tint}; }}
QLabel#cardTitle {{ color: {t['paper']}; font-size: {s(15)}px; font-weight: 500; }}
QLabel#cardSub {{ color: {t['dim']}; font-size: {s(13)}px; }}
QLabel#chev {{ color: {t['faint']}; font-family: {ICON_FONT}; font-size: {s(10)}px; }}
QFrame#card {{ background: {card}; border: 1px solid {line}; border-radius: {s(16)}px; }}
QFrame#deskPane {{ {desk_pane} }}
QFrame#mindCard {{ background: {rgba(t['paper'], 10)}; border: 1px solid {rgba(t['paper'], 22)};
  border-radius: {s(16)}px; }}
QLabel#mindHead {{ font-family: {MONO_FONT}; font-size: {s(10)}px; letter-spacing: {track}px; }}
QLabel#mindText {{ color: {t['paper']}; font-size: {s(14)}px; }}
QFrame#taskCard {{ background: {card}; border: 1px solid {line};
  border-radius: {s(18)}px; }}
QLabel#taskPill {{ font-family: {MONO_FONT}; font-size: {s(11)}px; font-weight: 600;
  letter-spacing: 2px; border-radius: {s(11)}px; padding: {s(3)}px {s(11)}px;
  color: {work}; background: {rgba(work, 30)}; border: 1px solid {rgba(work, 90)}; }}
QLabel#taskPill[st="done"] {{ color: {t.get('ok', acc)}; background: {rgba(t.get('ok', acc), 22)};
  border: 1px solid {rgba(t.get('ok', acc), 70)}; }}
QLabel#taskPill[st="failed"], QLabel#taskPill[st="stopped"] {{ color: {danger};
  background: {rgba(danger, 22)}; border: 1px solid {rgba(danger, 70)}; }}
QLabel#taskMeta {{ color: {t['faint']}; font-size: {s(12)}px; }}
QLabel#taskClock {{ color: {t['paper']}; font-family: {MONO_FONT}; font-size: {s(14)}px; }}
QLabel#taskGoal {{ color: {t['paper']}; font-size: {s(18)}px; padding-top: {s(6)}px; }}
QLabel#taskQuote {{ color: {t['dim']}; font-size: {s(13)}px; font-style: italic; }}
QLabel#taskPhase {{ color: {t['faint']}; font-size: {s(10)}px; letter-spacing: 1px;
  padding: {s(7)}px 0; border-radius: {s(8)}px; background: {rgba(t['paper'], 8)};
  border: 1px solid {line}; }}
QLabel#taskPhase[st="done"] {{ color: {t.get('ok', acc)}; border: 1px solid {rgba(t.get('ok', acc), 55)}; }}
QLabel#taskPhase[st="now"] {{ color: {t.get('bg_bot', '#05080c')}; background: {acc}; font-weight: 700;
  border: 1px solid {acc}; }}
QLabel#taskStep {{ font-size: {s(14)}px; padding: {s(3)}px 0; }}
QLabel#taskThought {{ color: {t.get('mind', t['dim'])}; font-size: {s(12)}px; font-style: italic;
  padding-left: {s(26)}px; }}
QPushButton#linkDim {{ background: transparent; border: none; color: {t['dim']};
  font-size: {s(13)}px; padding: {s(4)}px {s(6)}px; }}
QPushButton#linkDim:hover {{ color: {t['paper']}; }}
QLabel#sectionTitle, QLabel#paneltitle {{ color: {t['dim']}; font-family: {MONO_FONT};
  font-size: {s(11)}px; font-weight: 500; letter-spacing: {track}px; }}
QLabel#pageTitle {{ color: {t['paper']}; font-family: {VOICE_FONT};
  font-size: {s(32)}px; font-weight: 300; }}
QLabel#pageSub {{ color: {t['dim']}; font-size: {s(15)}px; }}
QPushButton#link {{ background: transparent; border: none; color: {acc2};
  font-size: {s(13)}px; padding: {s(2)}px {s(4)}px; }}
QPushButton#link:hover {{ color: {t['paper']}; }}
QFrame#row {{
  background: transparent; border: none; border-top: 1px solid {rgba(t['line'], 160)};
  text-align: left; padding: 0;
}}
QFrame#row[first="true"] {{ border-top: none; }}
QFrame#row:hover {{ background: {rgba(t['paper'], 10)}; }}
QLabel#rowTitle {{ color: {t['paper']}; font-size: {s(15)}px; font-weight: 500; }}
QLabel#rowSub {{ color: {t['dim']}; font-size: {s(13)}px; }}
QLabel#rowTime {{ color: {t['faint']}; font-family: {MONO_FONT}; font-size: {s(11)}px; }}
QLabel#empty {{ color: {t['faint']}; font-size: {s(15)}px; }}
QPushButton#more {{ background: transparent; border: none; color: {t['faint']};
  font-family: {ICON_FONT}; font-size: {s(13)}px; padding: {s(6)}px; }}
QPushButton#more:hover {{ color: {t['paper']}; }}

/* ---- composer ---- */
QFrame#composer {{
  background: {composer_bg}; border: 1px solid {ring};
  border-radius: {s(16)}px;
}}
QFrame#composer[work="true"] {{ border: 1px solid {work}; }}
QLineEdit#cmd {{
  background: transparent; border: none; font-size: {s(16)}px;
  color: {t['paper']}; padding: {s(8)}px {s(4)}px;
  selection-background-color: {t['sel']};
}}
QPushButton#cbtn {{
  background: transparent; border: none; color: {t['dim']};
  font-family: {ICON_FONT}; font-size: {s(17)}px; padding: {s(6)}px;
  border-radius: {s(16)}px;
}}
QPushButton#cbtn:hover {{ color: {t['paper']}; background: {rgba(t['paper'], 14)}; }}
QPushButton#micbtn {{
  background: transparent; border: 1px solid {rgba(acc, 70)}; color: {t['dim']};
  font-family: {ICON_FONT}; font-size: {s(16)}px; padding: 0;
  border-radius: {s(18)}px; min-width: {s(36)}px; max-width: {s(36)}px;
  min-height: {s(36)}px; max-height: {s(36)}px;
}}
QPushButton#micbtn:hover {{ color: {t['paper']}; background: {rgba(t['paper'], 14)}; }}
QPushButton#micbtn[muted="true"] {{ color: {danger}; }}
QPushButton#micbtn[hot="true"] {{ color: {acc2}; background: {tint}; border: 1px solid {ring}; }}
QPushButton#micbtn[muted="true"] {{ border: 1px solid {rgba(danger, 110)}; }}
QPushButton#micbtn:pressed {{ background: {rgba(t['paper'], 6)}; }}
QPushButton#sendbtn {{
  background: {send_bg}; border: none; color: white; font-family: {ICON_FONT};
  font-size: {s(16)}px; border-radius: {s(10)}px;
  min-width: {s(38)}px; max-width: {s(38)}px; min-height: {s(38)}px; max-height: {s(38)}px;
}}
QPushButton#sendbtn:hover {{ background: {acc2}; }}
QPushButton#sendbtn:pressed {{ background: {_hex_mix(acc, '#000000', 0.18)}; }}
QPushButton#chip {{
  background: {card}; border: 1px solid {line}; color: {t['paper']};
  border-radius: {s(10)}px; padding: {s(7)}px {s(14)}px; font-size: {s(13)}px;
}}
QPushButton#chip[slim="true"] {{ padding: {s(7)}px {s(9)}px; min-width: 0px; }}
QPushButton#chip:hover {{ background: {card_hi}; border: 1px solid {ring}; }}
QPushButton#chip:pressed {{ background: {rgba(t['paper'], 6)}; }}
QPushButton#chip[on="true"] {{ border: 1px solid {acc}; background: {tint_hi}; }}

QLabel#hintRow, QLabel#topHint {{ color: {t['faint']}; font-family: {MONO_FONT};
  font-size: {s(10)}px; }}

/* ---- v8 (e): Ctrl K palette + proactive cards ---- */
QFrame#palette {{ background: {palette_bg}; border: 1px solid {rgba(t['paper'], 24)};
  border-radius: {s(16)}px; }}
QFrame#paletteTop {{ border: none; border-bottom: 1px solid {line}; background: transparent; }}
QLabel#paletteGlass {{ color: {t['dim']}; font-size: {s(18)}px; }}
QLineEdit#paletteField {{ background: transparent; border: none; color: {t['paper']};
  font-size: {s(18)}px; padding: {s(6)}px 0px; selection-background-color: {t['sel']}; }}
QLabel#paletteKbd {{ color: {t['faint']}; font-family: {MONO_FONT}; font-size: {s(10)}px; }}
QLabel#paletteEmpty {{ color: {t['dim']}; font-size: {s(14)}px; }}
QListWidget#paletteList {{ background: transparent; border: none; outline: none; padding-top: {s(4)}px; }}
QListWidget#paletteList::item {{ border: none; background: transparent; }}
QFrame#pcard {{ background: {pcard_bg}; border: 1px solid {rgba(acc, 90)};
  border-radius: {s(16)}px; }}
QFrame#pcard[tone="work"] {{ border: 1px solid {rgba(work, 110)}; }}
QFrame#pcard[tone="danger"] {{ border: 1px solid {rgba(danger, 120)}; }}
QLabel#pcardKicker {{ color: {acc2}; font-family: {MONO_FONT}; font-size: {s(10)}px; }}
QLabel#pcardKicker[tone="work"] {{ color: {work}; }}
QLabel#pcardKicker[tone="danger"] {{ color: {danger_soft}; }}
QLabel#pcardText {{ color: {t['paper']}; font-size: {s(15)}px; }}
QPushButton#pcardX {{ background: transparent; border: none; color: {t['faint']}; font-size: {s(11)}px;
  padding: {s(2)}px {s(4)}px; }}
QPushButton#pcardX:hover {{ color: {t['paper']}; }}
QPushButton#pcardBtn {{ background: transparent; border: 1px solid {rgba(t['paper'], 40)}; color: {t['paper']};
  border-radius: {s(10)}px; padding: {s(6)}px {s(18)}px; font-size: {s(13)}px; }}
QPushButton#pcardBtn:hover {{ background: {rgba(t['paper'], 14)}; }}
QPushButton#pcardBtn[primary="true"] {{ background: {acc}; border: 1px solid {acc}; color: white; font-weight: 600; }}
QPushButton#pcardBtn[primary="true"]:hover {{ background: {acc2}; }}

/* ---- right rail ---- */
QFrame#search {{ background: {card}; border: 1px solid {line}; border-radius: {s(12)}px; }}
QLineEdit#searchField {{ background: transparent; border: none; color: {t['paper']};
  font-size: {s(14)}px; padding: {s(8)}px {s(2)}px; selection-background-color: {t['sel']}; }}
QLineEdit#memSearch {{ background: {rgba(t['paper'], 8)}; border: 1px solid {line}; color: {t['paper']};
  border-radius: {s(10)}px; font-size: {s(13)}px; padding: {s(7)}px {s(12)}px;
  selection-background-color: {t['sel']}; }}
QLabel#kbd {{ color: {t['dim']}; font-family: {MONO_FONT}; font-size: {s(11)}px; border: 1px solid {line};
  border-radius: {s(5)}px; padding: {s(1)}px {s(6)}px; }}
QPushButton#winbtn {{
  background: transparent; color: {t['dim']}; border: none; border-radius: {s(6)}px;
  font-family: {ICON_FONT}; font-size: {s(11)}px; padding: {s(7)}px {s(12)}px;
}}
QPushButton#winbtn:hover {{ color: {t['paper']}; background: {rgba(t['paper'], 16)}; }}
QPushButton#winclose:hover {{ background: #c42b1c; color: white; }}
QPushButton#winclose {{
  background: transparent; color: {t['dim']}; border: none; border-radius: {s(6)}px;
  font-family: {ICON_FONT}; font-size: {s(11)}px; padding: {s(7)}px {s(12)}px;
}}
QPushButton#gear {{ background: transparent; border: none; color: {t['dim']};
  font-family: {ICON_FONT}; font-size: {s(16)}px; padding: {s(6)}px; border-radius: {s(16)}px; }}
QPushButton#gear:hover {{ color: {t['paper']}; background: {rgba(t['paper'], 14)}; }}
QProgressBar#planbar {{ background: {rgba(t['paper'], 16)}; border: none; border-radius: {s(4)}px; max-height: {s(8)}px; min-height: {s(8)}px; }}
QProgressBar#planbar::chunk {{ background: {acc}; border-radius: {s(4)}px; }}
QProgressBar#planbar[hot="true"]::chunk {{ background: {danger_soft}; }}
QFrame#sideCard {{
  background: {card}; border: 1px solid {line}; border-radius: {s(16)}px;
  text-align: left; padding: 0;
}}
QFrame#sideCard:hover {{ background: {card_hi}; border: 1px solid {ring}; }}
QLabel#modelName {{ color: {t['paper']}; font-size: {s(19)}px; font-weight: 600; }}
QLabel#pill {{ color: {t['ok']}; background: {rgba(t['ok'], 38)}; border-radius: {s(9)}px;
  font-size: {s(11)}px; font-weight: 600; padding: {s(2)}px {s(9)}px; }}
QLabel#pill[off="true"] {{ color: {t['dim']}; background: {rgba(t['paper'], 18)}; }}
QLabel#pill[warn="true"] {{ color: {danger_soft}; background: {rgba(danger, 40)}; }}
QLabel#pillAcc {{ color: {acc2}; background: {rgba(acc, 40)}; border-radius: {s(9)}px;
  font-size: {s(11)}px; font-weight: 600; padding: {s(2)}px {s(9)}px; }}
QLabel#quote {{ color: {t['paper']}; font-family: {VOICE_FONT}; font-size: {s(15)}px;
  font-style: italic; }}
QLabel#clock {{ color: {t['dim']}; font-family: {MONO_FONT}; font-size: {s(11)}px; }}

/* ---- chat ---- */
QLabel#youNow, QLabel#youOld {{ background: transparent; border: none;
  font-size: {s(15)}px; }}
QLabel#youNow {{ color: {t['paper']}; font-weight: 500; }}
QLabel#youOld {{ color: {rgba(t['paper'], 200)}; font-weight: 500; }}
QLabel#youOld[far="true"] {{ color: {rgba(t['paper'], 150)}; }}
QLabel#replyNow {{ color: {t['paper']}; font-family: {VOICE_FONT};
  font-size: {reply}px; font-weight: 400; }}
QLabel#replyOld {{ color: {rgba(t['paper'], 205)}; font-family: {VOICE_FONT};
  font-size: {max(1, round(reply * REPLY_OLD_K))}px; font-weight: 300; }}
QLabel#replyOld[far="true"] {{ color: {rgba(t['paper'], 150)}; }}
QLabel#toolLine {{ color: {t['faint']}; font-family: {MONO_FONT}; font-size: {s(11)}px; }}
QLabel#notice {{ color: {danger_soft}; background: {rgba(danger, 26)};
  border: 1px solid {rgba(danger, 70)}; border-radius: {s(12)}px; font-size: {s(15)}px; }}
QLabel#epigraph {{ color: {t['faint']}; font-family: {VOICE_FONT};
  font-size: {s(22)}px; font-weight: 300; }}
QLabel#orbCaption {{ color: {t['dim']}; font-family: {MONO_FONT}; font-size: {s(11)}px;
  letter-spacing: {track}px; }}
QLabel#speaker {{ color: {acc2}; font-family: {MONO_FONT}; font-size: {s(11)}px;
  font-weight: 500; letter-spacing: {track}px; }}
QLabel#doc {{ color: {t['paper']}; font-size: {s(15)}px; }}

/* ---- settings ---- */
QLabel#optlabel {{ color: {t['dim']}; font-size: {s(13)}px; }}
QPushButton#optbtn {{
  background: {rgba(t['paper'], 8)}; color: {t['dim']}; border: 1px solid {line};
  border-radius: {s(10)}px; font-size: {s(13)}px; padding: {s(5)}px {s(12)}px;
}}
QPushButton#optbtn:hover {{ color: {t['paper']}; border: 1px solid {ring}; }}
QPushButton#optbtn:pressed, QPushButton#actbtn:pressed {{ background: {rgba(t['paper'], 4)}; }}
QPushButton#optbtn[on="true"] {{ color: {t['paper']}; background: {tint_hi};
  border: 1px solid {acc}; }}
QPushButton#actbtn {{
  background: {rgba(t['paper'], 8)}; color: {t['paper']}; border: 1px solid {line};
  border-radius: {s(10)}px; font-size: {s(13)}px; padding: {s(7)}px {s(14)}px;
}}
QPushButton#actbtn:hover {{ border: 1px solid {acc}; background: {tint}; }}

/* ---- activity (the working brain's live log) ---- */
QLabel#workmodel {{ color: {work}; font-family: {MONO_FONT}; font-size: {s(11)}px; }}
QLabel#workidle {{ color: {t['faint']}; font-size: {s(13)}px; }}
QLabel#worktask {{ color: {t['paper']}; font-size: {s(15)}px; font-weight: 500; margin-top: {s(8)}px; }}
QLabel#workstep {{ color: {work}; font-family: {MONO_FONT}; font-size: {s(12)}px; }}
QLabel#workdone {{ color: {t['dim']}; font-family: {MONO_FONT}; font-size: {s(12)}px; }}
QLabel#worktext {{ color: {t['dim']}; font-size: {s(12)}px; font-style: italic; }}
QLabel#workvoice {{ color: {t['paper']}; font-size: {s(13)}px; margin-top: {s(4)}px; }}
QLabel#workthink {{
  color: {t['dim']}; font-family: {VOICE_FONT}; font-size: {s(12)}px;
  font-style: italic; padding-left: {s(8)}px;
  border-left: 1px solid {hairline(t, 90)}; margin: {s(2)}px 0; }}
QLabel#workctx {{ color: {t['faint']}; font-family: {MONO_FONT}; font-size: {s(11)}px;
  padding-top: {s(4)}px; }}
QLabel#workfail {{ color: {danger_soft}; font-family: {MONO_FONT}; font-size: {s(12)}px; font-weight: 500; }}

/* ---- v8 work column (Claude's marks only wear the work colour) ---- */
QLabel#workDot {{ color: {t['faint']}; font-size: {s(10)}px; }}
QLabel#workDot[mood="work"] {{ color: {work}; }}
QLabel#workDot[mood="ok"] {{ color: {t['ok']}; }}
QLabel#workDot[mood="bad"] {{ color: {danger}; }}
QLabel#workHead {{ color: {t['paper']}; font-family: {MONO_FONT}; font-size: {s(11)}px;
  font-weight: 500; letter-spacing: {track}px; }}
QLabel#workState {{ color: {t['dim']}; font-family: {MONO_FONT}; font-size: {s(11)}px; }}
QLabel#workState[mood="work"] {{ color: {work}; }}
QLabel#workState[mood="ok"] {{ color: {t['ok']}; }}
QLabel#workState[mood="bad"] {{ color: {danger_soft}; }}
QLabel#workClock {{ color: {t['faint']}; font-family: {MONO_FONT}; font-size: {s(11)}px; }}
QLabel#workTitle {{ color: {t['paper']}; font-family: {VOICE_FONT}; font-size: {s(20)}px;
  font-weight: 500; }}
QFrame#handoff {{ background: {rgba(acc, 22)}; border: 1px solid {rgba(acc, 40)};
  border-radius: {s(12)}px; }}
QLabel#handHead {{ color: {acc2}; font-family: {MONO_FONT}; font-size: {s(11)}px; }}
QLabel#handQuote {{ color: {t['paper']}; font-family: {VOICE_FONT}; font-size: {s(14)}px;
  font-style: italic; }}
QLabel#stepTitle {{ color: {t['paper']}; font-size: {s(15)}px; font-weight: 500; }}
QLabel#stepTitle[kind="done"] {{ color: {t['paper']}; font-weight: 400; }}
QLabel#stepTitle[kind="voice"] {{ color: {acc2}; font-weight: 400; }}
QLabel#stepTitle[kind="say"] {{ color: {t['dim']}; font-size: {s(13)}px; font-weight: 400; }}
QLabel#stepTitle[kind="fail"] {{ color: {danger_soft}; }}
QLabel#stepDetail {{ color: {t['faint']}; font-family: {MONO_FONT}; font-size: {s(11)}px; }}
QLabel#stepThought {{ color: {t['dim']}; font-family: {VOICE_FONT}; font-size: {s(13)}px;
  font-style: italic; padding-top: {s(3)}px; }}
QFrame#needCard {{ background: {rgba(work, 20)}; border: 1px solid {rgba(work, 110)};
  border-radius: {s(16)}px; }}
QLabel#needHead {{ color: {work}; font-family: {MONO_FONT}; font-size: {s(11)}px;
  font-weight: 500; letter-spacing: {track}px; }}
QLabel#needQ {{ color: {t['paper']}; font-size: {s(15)}px; }}
QPushButton#needYes {{ background: {work}; color: {t['bg_bot']}; border: none;
  border-radius: {s(10)}px; font-size: {s(13)}px; font-weight: 600;
  padding: {s(7)}px {s(22)}px; }}
QPushButton#needYes:hover {{ background: {_hex_mix(work, t['paper'], 0.2)}; }}
QPushButton#needNo {{ background: transparent; color: {t['paper']};
  border: 1px solid {rgba(t['paper'], 40)}; border-radius: {s(10)}px;
  font-size: {s(13)}px; padding: {s(7)}px {s(18)}px; }}
QPushButton#needNo:hover {{ border: 1px solid {rgba(t['paper'], 90)}; }}
QPushButton#stopBtn {{ background: transparent; color: {t['paper']};
  border: 1px solid {rgba(t['paper'], 40)}; border-radius: {s(10)}px;
  font-size: {s(13)}px; padding: {s(7)}px {s(16)}px; }}
QPushButton#stopBtn:hover {{ border: 1px solid {danger}; color: {danger_soft}; }}
QPushButton#stopBtn:disabled {{ color: {t['faint']}; }}
QLabel#brainsLine:hover {{ background: {rgba(t['paper'], 6)}; border-radius: {s(8)}px; }}

QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: {s(8)}px; margin: 0; }}
QScrollBar::handle:vertical {{
  background: {rgba(t['paper'], 14)}; border-radius: {s(3)}px;
  min-height: {s(40)}px; margin: 0 {s(2)}px;
}}
QScrollBar:vertical:hover {{ background: {rgba(t['paper'], 5)}; }}
QScrollBar::handle:vertical:hover {{ background: {rgba(t['paper'], 60)}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
QMenu {{ background: {menu_bg}; border: 1px solid {line}; padding: {s(4)}px; }}
QMenu::item {{ padding: {s(8)}px {s(16)}px; border-radius: {s(8)}px; }}
QMenu::item:selected {{ background: {tint_hi}; }}

QFrame#awarePane {{ {aware_pane} }}
QLabel#awareSub {{ color: {t['faint']}; font-family: {MONO_FONT}; font-size: {s(10)}px; }}
QFrame#senseRow {{ background: transparent; border-radius: {s(12)}px; }}
QFrame#senseRow:hover {{ background: {rgba(t['paper'], 9)}; }}
QLabel#senseIcon {{ font-family: {ICON_FONT}; font-size: {s(13)}px; color: {t['dim']};
  background: {rgba(t['paper'], 8)}; border: 1px solid {rgba(t['paper'], 16)};
  border-radius: {s(9)}px; }}
QLabel#senseIcon[fresh="true"] {{ color: {acc}; border: 1px solid {rgba(acc, 110)}; }}
QLabel#senseText {{ color: {t['paper']}; font-size: {s(12.5)}px; }}
QLabel#senseSub {{ color: {t['faint']}; font-family: {MONO_FONT}; font-size: {s(10.5)}px; }}
QFrame#goalCard {{ background: {rgba(t['paper'], 8)}; border: 1px solid {rgba(t['paper'], 15)};
  border-radius: {s(12)}px; }}
QProgressBar#goalBar {{ background: {rgba(t['paper'], 16)}; border: none; border-radius: {s(2)}px; }}
QProgressBar#goalBar::chunk {{ background: {acc}; border-radius: {s(2)}px; }}
QLabel#statusDot {{ color: {acc}; font-size: {s(9)}px; padding-bottom: {s(1)}px; }}
QLabel#statusDot[st="listening"], QLabel#statusDot[st="working"] {{ color: {work}; }}
QLabel#statusDot[st="thinking"] {{ color: {mind}; }}
QLabel#statusDot[st="asleep"], QLabel#statusDot[st="muted"], QLabel#statusDot[st="booting"] {{ color: {t['faint']}; }}
QLabel#statusDot[st="error"] {{ color: {danger}; }}
QLabel#statusText {{ color: {t['dim']}; font-family: {MONO_FONT}; font-size: {s(11.5)}px; }}
QPushButton#routeChip {{ color: {t['dim']}; font-family: {MONO_FONT}; font-size: {s(10.5)}px;
  background: {rgba(t['paper'], 6)}; border: 1px solid {rgba(t['paper'], 22)};
  border-radius: {s(11)}px; padding: {s(3)}px {s(10)}px; }}
QPushButton#routeChip:hover {{ color: {t['paper']}; border: 1px solid {ring}; }}
QLabel#brainChip {{ font-family: {MONO_FONT}; font-size: {s(10.5)}px;
  background: {rgba(t['paper'], 4)}; border: 1px solid {rgba(t['paper'], 16)};
  border-radius: {s(11)}px; padding: {s(3)}px {s(10)}px; }}
QLabel#brainChip[on="true"] {{ border: 1px solid {rgba(t['paper'], 40)}; }}
QLabel#memLine {{ color: {t['dim']}; font-size: {s(12)}px; padding-left: {s(10)}px;
  border-left: 1px solid {rgba(t['paper'], 30)}; }}
QLabel#stepThought[kind="done"] {{ color: {rgba(mind, 150)}; }}
QLabel#hearing {{ color: {t['dim']}; font-size: {s(16)}px;
  padding: {s(4)}px 0 {s(4)}px {s(40)}px; }}
QLabel#ledger {{ color: {t['faint']}; font-family: {MONO_FONT}; font-size: {s(10.5)}px;
  padding: {s(2)}px 0 {s(10)}px 0; }}
QLabel#ledger[mark="ok"] {{ color: {_hex_mix(t['faint'], t['ok'], 0.6)}; }}
{core_rules}
{v12_rules}
"""


def _qc(hexcol: str, alpha: int = 255) -> QColor:
    c = QColor(hexcol)
    c.setAlpha(max(0, min(255, int(alpha))))
    return c


def _mixc(a: QColor, b: QColor, f: float, alpha: int = 255) -> QColor:
    f = max(0.0, min(1.0, f))
    return QColor(int(a.red() + (b.red() - a.red()) * f),
                  int(a.green() + (b.green() - a.green()) * f),
                  int(a.blue() + (b.blue() - a.blue()) * f), alpha)


_CTX_CHIPS = (
    ("code", ("✦ Explain this code", "Explain the code I have open in my editor ")),
    ("cursor", ("✦ Explain this code", "Explain the code I have open in my editor ")),
    ("terminal", ("✦ Fix this error", "Look at my terminal and fix the error ")),
    ("kgx", ("✦ Fix this error", "Look at my terminal and fix the error ")),
    ("konsole", ("✦ Fix this error", "Look at my terminal and fix the error ")),
    ("firefox", ("✦ Summarize page", "Summarize the page I have open in my browser ")),
    ("chrome", ("✦ Summarize page", "Summarize the page I have open in my browser ")),
    ("brave", ("✦ Summarize page", "Summarize the page I have open in my browser ")),
    ("spotify", ("✦ Music", "Play something that fits my mood ")),
    ("nautilus", ("✦ Tidy files", "Help me organize the folder I have open ")),
    ("evince", ("✦ Summarize doc", "Summarize the document I have open ")),
    ("papers", ("✦ Summarize doc", "Summarize the document I have open ")),
    ("libreoffice", ("✦ Help with doc", "Help me with the document I have open ")),
    ("telegram", ("✦ Draft reply", "Draft a reply to the chat I have open ")),
    ("discord", ("✦ Draft reply", "Draft a reply to the chat I have open ")),
)


# Time-of-day ambient light: (hour, colour, strength) keyframes, blended.
_AMBIENT_KEYS = ((0, "#3b2bd9", 0.16), (5, "#4a35c8", 0.14), (6.5, "#ff9a5a", 0.18),
                 (9, "#6fd0ff", 0.09), (16, "#7fd8ff", 0.08), (18.5, "#ff5f8f", 0.16),
                 (20.5, "#5a3fe0", 0.15), (24, "#3b2bd9", 0.16))


def _ambient_slot() -> int:
    """Ten-minute slot of the day: the backdrop repaints when it changes."""
    lt = time.localtime()
    return (lt.tm_hour * 60 + lt.tm_min) // 10


def _ambient_light(slot: int | None = None) -> tuple:
    if os.environ.get("GOAT_AMBIENT", "on").lower() == "off":
        return QColor("#000000"), 0.0
    hr = (_ambient_slot() if slot is None else slot) / 6.0
    for (h0, c0, a0), (h1, c1, a1) in zip(_AMBIENT_KEYS, _AMBIENT_KEYS[1:]):
        if h0 <= hr <= h1:
            k = (hr - h0) / max(1e-6, h1 - h0)
            q0, q1 = QColor(c0), QColor(c1)
            c = QColor(round(q0.red() + (q1.red() - q0.red()) * k),
                       round(q0.green() + (q1.green() - q0.green()) * k),
                       round(q0.blue() + (q1.blue() - q0.blue()) * k))
            return c, a0 + (a1 - a0) * k
    return QColor(_AMBIENT_KEYS[0][1]), _AMBIENT_KEYS[0][2]


class Backdrop(QWidget):
    """The room: rails, and the mountain scene behind the centre's greeting.
    Drawn once into a pixmap per size/theme — the presence wave repaints
    thirty times a second on top of it and must not re-paint mountains."""

    def __init__(self):
        super().__init__()
        self.t = THEMES["midnight"]
        self.rail_w = RAIL_W
        self.side_w = SIDE_W
        self.glow_y, self.glow = 0.28, 0.17   # pooled light (set_glow)
        self._cache: QPixmap | None = None
        self._cache_key = None

    def set_theme(self, t: dict):
        self.t = dict(t)
        self._cache = None
        self.update()

    def set_rails(self, rail_w: int, side_w: int):
        if (rail_w, side_w) != (self.rail_w, self.side_w):
            self.rail_w, self.side_w = rail_w, side_w
            self._cache = None
            self.update()

    def set_glow(self, y_frac: float, strength: float):
        """v8 room (mockup A/B): light pooled behind the presence. Home pools
        it around the big ring, Chat high where the ring docks, the other
        pages keep only a faint wash."""
        y_frac, strength = round(y_frac, 3), round(strength, 3)
        if (y_frac, strength) != (self.glow_y, self.glow):
            self.glow_y, self.glow = y_frac, strength
            self._cache = None
            self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        key = (self.width(), self.height(), self.rail_w, self.side_w,
               self.glow_y, self.glow, self.t.get("bg_top"),
               self.t.get("accent"), self.t.get("paper"), self.t.get("glass"),
               self.t.get("grid"), self.t.get("dots"), _ambient_slot())
        if self._cache is None or key != self._cache_key:
            self._cache = self._paint()
            self._cache_key = key
        p.drawPixmap(0, 0, self._cache)

    def _paint(self) -> QPixmap:
        """v8 'far quiet horizon' (design.md): a calm vertical wash, accent
        light pooled behind the presence, two low waves along the foot, and
        a slim darker rail. No mountains, no stars: the presence reads first."""
        w, h = max(1, self.width()), max(1, self.height())
        pm = QPixmap(w, h)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing, True)
        t = self.t
        g = QLinearGradient(0, 0, 0, h)
        g.setColorAt(0.0, QColor(t["bg_top"]))
        g.setColorAt(1.0, QColor(t["bg_bot"]))
        p.fillRect(0, 0, w, h, g)
        # Ambient light by time of day (2026-12-01): dawn amber, day cool
        # sky, dusk rose, night deep violet, screened onto the wash.
        col, a = _ambient_light()
        if a > 0.0:
            p.setCompositionMode(QPainter.CompositionMode_Screen)
            rg = QRadialGradient(QPointF(w * 0.5, -h * 0.15), float(max(w, h)) * 0.95)
            rg.setColorAt(0.0, _qc(col.name(), int(255 * a)))
            rg.setColorAt(0.6, _qc(col.name(), int(255 * a * 0.3)))
            rg.setColorAt(1.0, _qc(col.name(), 0))
            p.fillRect(0, 0, w, h, rg)
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        cx0, cx1 = self.rail_w, max(self.rail_w + 1, w - self.side_w)
        cx = cx0 + (cx1 - cx0) / 2
        glass = bool(t.get("glass"))
        if glass:
            # The aurora: four wide pools of coloured light, screened onto the
            # dark so they add light without greying it. Wide and soft on
            # purpose: this is the "blur" the panes sit on.
            cols = t.get("aurora") or (t["accent"],) * 4
            big = float(max(w, h))
            p.setCompositionMode(QPainter.CompositionMode_Screen)
            for col, (fx, fy, fr, a) in zip(cols, ((0.16, 0.06, 0.62, 0.34),
                                                   (0.90, 0.16, 0.56, 0.30),
                                                   (0.30, 1.02, 0.52, 0.22),
                                                   (0.86, 0.94, 0.46, 0.17))):
                rg = QRadialGradient(QPointF(w * fx, h * fy), big * fr)
                a *= float(t.get("aurora_k", 1.0))
                rg.setColorAt(0.0, _qc(col, int(255 * a)))
                rg.setColorAt(0.55, _qc(col, int(255 * a * 0.32)))
                rg.setColorAt(1.0, _qc(col, 0))
                p.fillRect(0, 0, w, h, rg)
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        if t.get("grid"):
            # Aeon: a 48 px grid of hairlines, faded out from behind the
            # presence so the sphere floats in an instrument field.
            gl = QPixmap(w, h)
            gl.fill(Qt.transparent)
            gp = QPainter(gl)
            if t.get("dots"):
                # v11: a 28 px field of points instead of lines.
                gp.setPen(QPen(_qc(t["paper"], 30), 1.4, Qt.SolidLine, Qt.RoundCap))
                gp.setRenderHint(QPainter.Antialiasing, True)
                gp.drawPoints(QPolygonF([QPointF(gx + 0.5, gy + 0.5)
                                         for gx in range(14, w, 28)
                                         for gy in range(14, h, 28)]))
            else:
                gp.setPen(QPen(_qc(t["paper"], 13), 1))
                for gx in range(0, w, 48):
                    gp.drawLine(gx, 0, gx, h)
                for gy in range(0, h, 48):
                    gp.drawLine(0, gy, w, gy)
            gp.setCompositionMode(QPainter.CompositionMode_DestinationIn)
            fade = QRadialGradient(QPointF(cx, h * 0.42), max(w - self.rail_w - self.side_w, 400) * 0.62)
            fade.setColorAt(0.0, QColor(0, 0, 0, 255))
            fade.setColorAt(1.0, QColor(0, 0, 0, 0))
            gp.fillRect(0, 0, w, h, fade)
            gp.end()
            p.drawPixmap(0, 0, gl)
        if self.glow > 0.0:
            rad = max(200.0, 620.0 * h / 900.0)
            rg = QRadialGradient(QPointF(cx, h * self.glow_y), rad)
            hc = t.get("halo", t["accent"])   # v12: cyan light, lime accent
            rg.setColorAt(0.0, _qc(hc, int(255 * self.glow)))
            rg.setColorAt(0.45, _qc(hc, int(255 * self.glow * 0.25)))
            rg.setColorAt(1.0, _qc(hc, 0))
            p.fillRect(0, 0, w, h, rg)
        # The horizon: two soft waves of paper at 2.5-3.5% along the foot.
        sy = h / 900.0
        for i, (base, amp, a) in enumerate(() if t.get("grid") else
                                           ((830, 70, 0.025), (862, 46, 0.035))):
            path = QPainterPath(QPointF(0, h))
            for x in range(0, w + 20, 20):
                y = (base - amp * (0.5 + 0.5 * math.sin(x / (170 + 60 * i) + i * 2.1))
                     - amp * 0.35 * math.sin(x / 61 + i)) * sy
                path.lineTo(x, y)
            path.lineTo(w, h)
            path.closeSubpath()
            p.setPen(Qt.NoPen)
            p.setBrush(_qc(t["paper"], int(255 * a)))
            p.drawPath(path)
        if glass:
            # The rail is a pane too: a lift of light and a brighter rim.
            rail = QLinearGradient(0, 0, 0, h)
            rail.setColorAt(0.0, QColor(255, 255, 255, 22))
            rail.setColorAt(1.0, QColor(255, 255, 255, 8))
            p.fillRect(0, 0, cx0, h, rail)
            p.fillRect(QRectF(cx0, 0, 1, h), QColor(255, 255, 255, 40))
        else:
            # The rail: the room, a shade darker, one hairline.
            p.fillRect(0, 0, cx0, h, QColor(0, 0, 0, 56))
            p.fillRect(QRectF(cx0, 0, 1, h), _qc(t["paper"], 15))
        p.end()
        return pm


def goat_mark_path() -> QPainterPath:
    """The goat's head, front on, in a 100×100 box: sweeping horns, ears out
    to the side, a long shield face and a beard. Filled, one piece — so it
    reads at 20px in the rail and at 90px in the greeting."""
    path = QPainterPath()
    path.setFillRule(Qt.WindingFill)
    for sx in (1, -1):
        def P(x, y):
            return QPointF(50 + sx * (x - 50), y)
        horn = QPainterPath(P(44, 30))
        horn.cubicTo(P(38, 14), P(24, 4), P(6, 8))
        horn.cubicTo(P(16, 10), P(27, 18), P(31, 30))
        horn.cubicTo(P(33, 35), P(37, 38), P(41, 40))
        horn.closeSubpath()
        path.addPath(horn)
        ear = QPainterPath(P(38, 40))
        ear.cubicTo(P(30, 36), P(18, 36), P(9, 42))
        ear.cubicTo(P(18, 48), P(30, 49), P(39, 48))
        ear.closeSubpath()
        path.addPath(ear)
    face = QPainterPath(QPointF(37, 34))
    face.cubicTo(QPointF(44, 30), QPointF(56, 30), QPointF(63, 34))
    face.cubicTo(QPointF(64, 50), QPointF(61, 66), QPointF(55, 78))
    face.lineTo(QPointF(52, 83))
    face.lineTo(QPointF(48, 83))
    face.lineTo(QPointF(45, 78))
    face.cubicTo(QPointF(39, 66), QPointF(36, 50), QPointF(37, 34))
    face.closeSubpath()
    path.addPath(face)
    beard = QPainterPath(QPointF(45, 80))
    beard.lineTo(QPointF(55, 80))
    beard.cubicTo(QPointF(54, 88), QPointF(52, 94), QPointF(50, 99))
    beard.cubicTo(QPointF(48, 94), QPointF(46, 88), QPointF(45, 80))
    beard.closeSubpath()
    path.addPath(beard)
    return path


def goat_mark_cuts() -> QPainterPath:
    """Eyes and the brow line, cut out of the face."""
    cut = QPainterPath()
    for sx in (1, -1):
        eye = QPainterPath(QPointF(50 + sx * -9.5, 50))
        eye.lineTo(QPointF(50 + sx * -4.5, 53.5))
        eye.lineTo(QPointF(50 + sx * -5.5, 55.5))
        eye.lineTo(QPointF(50 + sx * -10.5, 52))
        eye.closeSubpath()
        cut.addPath(eye)
    nose = QPainterPath(QPointF(47.2, 70))
    nose.lineTo(QPointF(52.8, 70))
    nose.lineTo(QPointF(50, 74))
    nose.closeSubpath()
    cut.addPath(nose)
    return cut


def paint_goat_mark(p: QPainter, box: QRectF, t: dict, glow: bool = True):
    p.save()
    p.setRenderHint(QPainter.Antialiasing, True)
    k = min(box.width(), box.height()) / 100.0
    p.translate(box.center().x() - 50 * k, box.center().y() - 50 * k)
    p.scale(k, k)
    shape = goat_mark_path().subtracted(goat_mark_cuts())
    acc, acc2, paper = QColor(t["accent"]), QColor(t["accent2"]), QColor(t["paper"])
    if glow:
        for wdt, a in ((9, 18), (5, 34), (2.4, 60)):
            p.setPen(QPen(_mixc(acc, acc, 0, a), wdt, Qt.SolidLine, Qt.RoundCap,
                          Qt.RoundJoin))
            p.setBrush(Qt.NoBrush)
            p.drawPath(shape)
    g = QLinearGradient(0, 0, 0, 100)
    g.setColorAt(0.0, _mixc(acc2, paper, 0.55))
    g.setColorAt(0.55, acc2)
    g.setColorAt(1.0, acc)
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawPath(shape)
    p.restore()


def _ease_k(dt: float, dur: float) -> float:
    """Share of the remaining gap a value closes this frame so it lands
    (~95%) on its target in `dur` seconds: an exponential ease-out."""
    return 1.0 - math.exp(-3.0 * dt / max(0.02, dur))


class Presence(QWidget):
    """GOAT's presence, v8 (design.md, 2026-10-24): the string and the sphere
    become one form, a ring of light threaded on a string. The voice is the
    ring; Claude is a small warm light that orbits it only while a work turn
    runs.

    state      ring                        string
    asleep     dim, faint colour           flat, 25%      no repaint
    idle       70%                         flat           one slow breath / 8 s
    listening  core fills with his level   ripples out from the ring
    thinking   a bright arc runs the ring  fine shiver
    speaking   rings pulse outward         slow waves on the real TTS level
    + work     Claude's light orbits       beads travel right
    error      dashed, red, flinch once    kinks

    Every value eases to its target (150 ms into listening, 300 speaking,
    400 asleep). It repaints only while something moves or a live signal is
    non-zero; at rest the window's 33 ms tick costs a few float compares.
    compact = the rail's status card (34 px tall), same form, smaller.
    """

    STATES = ("asleep", "idle", "listening", "thinking", "speaking", "error")
    # Seconds to blend INTO each state (design.md motion rules).
    BLEND = {"listening": 0.15, "thinking": 0.25, "speaking": 0.3,
             "idle": 0.35, "asleep": 0.4, "error": 0.2}
    BREATH_EVERY, BREATH_LEN = 8.0, 2.4

    def __init__(self, compact: bool = False):
        super().__init__()
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.compact = compact
        self.state = "asleep"
        self.work = False
        self.level = 0.0
        self.paints = 0               # paint count (tests, measure.py)
        self._t = 0.0                 # animation clock: runs only while moving
        now = time.monotonic()
        self._last = now
        self._breath_t0 = now
        self._breathing = False
        self._flinch_t0 = 0.0
        self._ignite_t0 = 0.0
        self._ignite_dur = 1.4
        self._spark_t0 = 0.0          # hand-off spark (see spark())
        self._spark_back = False
        self._frame = 0
        # Blend weight of every state + Claude's light, eased each tick.
        self._v = {s: 0.0 for s in self.STATES}
        self._v["asleep"] = 1.0
        self._v["work"] = 0.0
        self._voice = QColor("#5aa2ff")
        self._workc = QColor("#f2b36b")
        self._danger = QColor("#ff6b5e")
        self._faint = QColor("#56627d")
        self._paper = QColor("#e9eefa")
        self.setMinimumHeight(28 if compact else 72)
        # Aeon sphere (theme flag "sphere"): a Fibonacci sphere of points,
        # rotated per frame with numpy. kind 0 accent, 1 paper, 2 work light.
        self._sphere = False
        self._core = False            # v11: state-coloured sphere + satellites
        self._mindc = QColor("#b7a6ff")
        self._rot = 0.0               # sphere spin
        self._pulse = 0.0             # breathing / ripple phase
        self._oclk = 0.0              # orbit-light clock
        n = 150 if compact else 760
        i = np.arange(n, dtype=float)
        uy = 1.0 - 2.0 * (i + 0.5) / n
        rr = np.sqrt(1.0 - uy * uy)
        th = i * math.pi * (3.0 - math.sqrt(5.0))
        self._ux, self._uy, self._uz = np.cos(th) * rr, uy, np.sin(th) * rr
        self._kind = np.where(i % 13 == 0, 1, np.where(i % 9 == 4, 2, 0))

    def set_theme(self, t: dict):
        self._sphere = bool(t.get("sphere"))
        self._core = bool(t.get("core"))
        self._mindc = QColor(t.get("mind", "#b7a6ff"))
        self._voice = QColor(t["accent"])
        self._workc = QColor(t.get("work", "#f2b36b"))
        # v12: a cyan glass orb in every state but thinking (mockup).
        self._orb = bool(t.get("v12"))
        if self._orb:
            self._voice = QColor(self._workc)
        self._danger = QColor(t.get("danger", "#ff6b5e"))
        self._faint = QColor(t.get("faint", "#56627d"))
        self._paper = QColor(t["paper"])
        self.update()

    def ignite(self, duration: float = 1.4):
        """Boot ritual: the ring draws itself, then the string runs out."""
        self._ignite_dur = duration
        self._ignite_t0 = time.monotonic()
        self.update()

    SPARK_LEN = 0.65

    def spark(self, back: bool = False):
        """Hand-off (design.md): a spark runs from the ring along the string
        toward Claude's column; back=True, it returns when the job is done."""
        self._spark_t0 = time.monotonic()
        self._spark_back = back
        self.update()

    # ---- the clock ----
    def tick(self, level: float, state: str, work: bool = False) -> bool:
        """Advance one frame. Asks for a paint only if something on it
        moves; returns whether it did (tests read it)."""
        now = time.monotonic()
        dt = max(0.0, min(0.1, now - self._last))
        self._last = now
        state = {"booting": "asleep", "working": "idle"}.get(state, state)
        if state not in self.STATES:
            state = "idle"
        if state != self.state:
            if state == "error":
                self._flinch_t0 = now
            if state == "idle":
                self._breath_t0 = now    # first breath a full cycle later
            self.state = state
        self.work = bool(work)
        lvl = max(0.0, min(1.0, level)) if state in ("listening", "speaking") else 0.0
        # VU needle: fast attack, slower release.
        self.level += (lvl - self.level) * (0.45 if lvl > self.level else 0.12)
        if self.level < 0.004:
            self.level = 0.0
        k_state = _ease_k(dt, self.BLEND.get(state, 0.3))
        k_work = _ease_k(dt, 0.3)
        moving = False
        for name, v in self._v.items():
            if name == "work":
                tg, k = (1.0 if self.work else 0.0), k_work
            else:
                tg, k = (1.0 if name == state else 0.0), k_state
            if v != tg:
                v += (tg - v) * k
                # the last 1.5% snaps (invisible) so the frames stop on time
                self._v[name] = tg if abs(tg - v) < 0.015 else v
                moving = True
        v = self._v
        busy = (moving or self.level > 0.0
                or v["listening"] + v["thinking"] + v["speaking"] + v["work"] > 0.0
                or (self._flinch_t0 and now - self._flinch_t0 < 0.5)
                or (self._ignite_t0 and now - self._ignite_t0 < self._ignite_dur + 0.1)
                or (self._spark_t0 and now - self._spark_t0 < self.SPARK_LEN + 0.1))
        want = bool(busy)
        if busy:
            self._t += dt
        elif self.state == "idle":
            # Idle: one slow breath every 8 s, at 15 fps, then still.
            if self._breath(now) > 0.0:
                self._breathing = True
                self._frame += 1
                want = self._frame % 2 == 0
            elif self._breathing:
                self._breathing = False
                want = True              # land the frame exactly at rest
        if self._sphere:
            # The sphere never fully rests (it turns slowly): 15 fps at idle,
            # full rate while anything is happening, nothing when asleep.
            en = self._energy()
            self._rot += dt * (0.10 + 0.9 * en)
            self._pulse += dt * (1.2 + 5.0 * en)
            self._oclk += dt * (0.35 + 0.5 * en)
            if self._v["asleep"] < 1.0:
                self._frame += 1
                want = bool(busy) or self._frame % 2 == 0
        if want and self.isVisible():
            self.update()
        return want

    def _energy(self) -> float:
        """How alive the sphere is, 0..1, from the blended state weights."""
        v, lv = self._v, self.level
        en = max(0.16 * v["idle"], v["listening"] * (0.55 + 0.45 * lv),
                 0.9 * v["thinking"], v["speaking"] * (0.6 + 0.4 * lv),
                 0.5 * v["error"])
        return min(1.0, en + 0.15 * v["work"])

    # (a, b, tilt degrees, rad/s, phase, colour key) of the orbit lights
    _ORBITS = ((1.25, 0.34, -16.0, 1.0, 0.0, "acc"),
               (1.25, 0.34, -16.0, 1.0, math.pi, "paper"),
               (1.08, 0.22, 22.0, 1.5, 1.2, "work"))

    def _paint_sphere(self, p: QPainter, w: float, h: float):
        """The Aeon presence: a swirling point sphere with glass core, three
        agent lights on tilted orbits (the cyan one is Claude, brighter while
        a work turn runs), pings while listening/speaking, a comet arc while
        thinking. Same state machine as the ring; only the picture differs."""
        now = time.monotonic()
        v = self._v
        asleep, err, wrk = v["asleep"], v["error"], v["work"]
        lis, thk, spk = v["listening"], v["thinking"], v["speaking"]
        lv, en = self.level, self._energy()
        cx, cy = w / 2, h / 2
        comp = self.compact
        R = h * (0.25 if comp else 0.34)
        R *= 1.0 + math.sin(self._pulse) * (0.012 + 0.03 * en) * (1 - asleep)
        voice = self._voice
        if self._core:
            # v11: the light IS the state. Ice blue while it hears him or
            # Claude works, violet while it thinks, its own lime when it
            # speaks or rests.
            voice = _mixc(voice, self._workc, min(1.0, lis + wrk * (1.0 - spk) * 0.85))
            voice = _mixc(voice, self._mindc, thk)
        acc = _mixc(_mixc(voice, self._faint, asleep), self._danger, err)
        life = 1.0 - 0.7 * asleep
        if self._flinch_t0:
            ft = now - self._flinch_t0
            if ft < 0.45:
                p.translate(4 * math.sin(ft * 48) * (1 - ft / 0.45) * err, 0)
            else:
                self._flinch_t0 = 0.0
        if self._ignite_t0:
            f = (now - self._ignite_t0) / self._ignite_dur
            if f >= 1.0:
                self._ignite_t0 = 0.0
            else:
                p.setOpacity(0.25 + 0.75 * (1 - (1 - f) ** 3))

        def ca(a: float, c: QColor = acc) -> QColor:
            q = QColor(c)
            q.setAlphaF(max(0.0, min(1.0, a)))
            return q

        # halo behind everything
        if not comp:
            hg = QRadialGradient(QPointF(cx, cy), R * 1.9)
            hg.setColorAt(0.0, ca((0.16 + 0.2 * en) * life))
            hg.setColorAt(0.5, ca((0.04 + 0.05 * en) * life))
            hg.setColorAt(1.0, ca(0.0))
            p.setPen(Qt.NoPen)
            p.setBrush(hg)
            p.drawEllipse(QPointF(cx, cy), R * 1.9, R * 1.9)
            if getattr(self, "_orb", False):
                # v12 orb: dark glass globe with a lit core and two faint
                # orbit rings; the point sphere swirls on top of it.
                c0 = QPointF(cx, cy)
                gl = QRadialGradient(c0, R)
                gl.setColorAt(0.0, ca(min(1.0, 0.85 * life + 0.15 * en)))
                gl.setColorAt(0.22, ca(0.42 * life + 0.2 * en))
                gl.setColorAt(0.62, _mixc(QColor("#04121a"), acc, 0.18, 240))
                gl.setColorAt(1.0, QColor(3, 9, 13, 245))
                p.setBrush(gl)
                p.drawEllipse(c0, R, R)
                hot = QRadialGradient(c0, R * 0.34)
                hot.setColorAt(0.0, QColor(255, 255, 255, int(235 * life)))
                hot.setColorAt(0.35, ca(0.55 * life))
                hot.setColorAt(1.0, ca(0.0))
                p.setBrush(hot)
                p.drawEllipse(c0, R * 0.34, R * 0.34)
                p.setBrush(Qt.NoBrush)
                pen = QPen(ca(0.20 * life), 1)
                pen.setStyle(Qt.DotLine)
                p.setPen(pen)
                p.drawEllipse(c0, R * 1.12, R * 1.12)
                p.setPen(QPen(ca(0.16 * life), 1))
                p.drawEllipse(c0, R * 1.62, R * 0.42)
                p.setPen(QPen(ca(0.11 * life), 1))
                p.drawEllipse(c0, R * 1.32, R * 0.31)
                p.setPen(Qt.NoPen)

        workc = self._workc
        cols = {"acc": acc, "paper": self._paper, "work": workc}
        orbit_a = (0.45, 0.45, 0.2 + 0.25 * wrk)

        def orbit_ring(front: bool):
            for (a, b, tilt, _sp, _ph, key) in self._ORBITS[::2]:
                p.save()
                p.translate(cx, cy)
                p.rotate(tilt)
                p.setPen(QPen(ca((0.42 if front else 0.2) * life, self._faint), 1))
                p.setBrush(Qt.NoBrush)
                rect = QRectF(-a * R, -b * R, 2 * a * R, 2 * b * R)
                p.drawArc(rect, (180 if front else 0) * 16, 180 * 16)
                p.restore()

        def orbit_lights(front: bool):
            for k, (a, b, tilt, sp, ph, key) in enumerate(self._ORBITS):
                ang = self._oclk * sp + ph
                if (math.sin(ang) > 0) != front:
                    continue
                al = (1.0 if front else 0.45) * (orbit_a[k] / 0.45 if key == "work" else 1.0)
                if key == "work":
                    al = (1.0 if front else 0.5) * (0.35 + 0.65 * wrk)
                p.save()
                p.translate(cx, cy)
                p.rotate(tilt)
                ex, ey = math.cos(ang) * a * R, math.sin(ang) * b * R
                gr = max(4.0, R * 0.16)
                lg = QRadialGradient(QPointF(ex, ey), gr)
                lg.setColorAt(0.0, ca(0.6 * al * life, cols[key]))
                lg.setColorAt(1.0, ca(0.0, cols[key]))
                p.setPen(Qt.NoPen)
                p.setBrush(lg)
                p.drawEllipse(QPointF(ex, ey), gr, gr)
                p.setBrush(ca(al * life, cols[key]))
                dr = max(1.6, R * (0.035 if comp else 0.045))
                p.drawEllipse(QPointF(ex, ey), dr, dr)
                p.restore()

        # rotate the point cloud (numpy), tilt it, project
        c, s = math.cos(self._rot), math.sin(self._rot)
        ux, uy, uz = self._ux, self._uy, self._uz
        x = ux * c + uz * s
        z = -ux * s + uz * c
        y = uy
        if en > 0.02:
            wob = 1.0 + np.sin(uy * 7 + ux * 5 + self._pulse * 1.4) * en * 0.045
            if self._core and not comp:
                # v11 surface: his voice ripples it, thought makes it
                # interfere, speech pulses run pole to pole.
                tt = self._t
                wob = (wob + lis * (0.25 + lv) * 0.08 * np.sin(uy * 9 + tt * 6)
                       + thk * 0.05 * np.sin(ux * 6 + tt * 3) * np.cos(uz * 5 - tt * 2.4)
                       + spk * (0.02 + 0.1 * lv) * np.sin(uy * 5 - tt * 10))
            x, y, z = x * wob, y * wob, z * wob
        tx, tz = 0.95, 0.4
        y1 = y * math.cos(tx) - z * math.sin(tx)
        z1 = y * math.sin(tx) + z * math.cos(tx)
        x2 = x * math.cos(tz) - y1 * math.sin(tz)
        y2 = x * math.sin(tz) + y1 * math.cos(tz)
        px, py, dep = cx + x2 * R, cy + y2 * R, (z1 + 1.0) / 2.0
        bucket = np.minimum((dep * 4).astype(int), 3)
        base = 1.1 if comp else 1.7
        kcol = (acc, self._paper, workc)

        def cloud(front: bool):
            side = (z1 >= 0) if front else (z1 < 0)
            for bi in range(4):
                for kk in range(3):
                    m = side & (bucket == bi) & (self._kind == kk)
                    if not m.any():
                        continue
                    d = (bi + 0.5) / 4.0
                    a = ((0.25 + 0.75 * d ** 1.4) if front else (0.1 + 0.3 * d)) * life
                    pen = QPen(ca(a, kcol[kk]), base * (0.7 + 0.45 * bi),
                               Qt.SolidLine, Qt.RoundCap)
                    p.setPen(pen)
                    p.drawPoints(QPolygonF([QPointF(a_, b_) for a_, b_ in
                                            zip(px[m].tolist(), py[m].tolist())]))

        orbit_ring(False)
        orbit_lights(False)
        cloud(False)
        # glass core: a bright pool at the centre of the sphere
        cg = QRadialGradient(QPointF(cx - R * 0.15, cy - R * 0.18), R * 0.95)
        cg.setColorAt(0.0, ca((0.5 + 0.25 * en) * life, QColor("#ffffff")))
        cg.setColorAt(0.18, ca((0.5 + 0.2 * en) * life))
        cg.setColorAt(0.5, ca(0.12 * life))
        cg.setColorAt(1.0, ca(0.0))
        p.setPen(Qt.NoPen)
        p.setBrush(cg)
        p.drawEllipse(QPointF(cx, cy), R * 0.95, R * 0.95)
        cloud(True)
        p.setBrush(Qt.NoBrush)
        # listening / speaking: pings expand off the sphere
        ping = max(lis, spk)
        if ping > 0.0 and not comp:
            for i in range(2):
                u = (self._t * 0.42 + i * 0.5) % 1.0
                rr = R * (0.8 + 0.5 * u)
                p.setPen(QPen(ca(ping * (1 - u) * (0.2 + 0.4 * lv + 0.2 * spk)), 1.2))
                p.drawEllipse(QPointF(cx, cy), rr, rr)
        # thinking: a comet arc circles the sphere
        if thk > 0.0:
            rect = QRectF(cx - R * 1.12, cy - R * 1.12, R * 2.24, R * 2.24)
            a0 = (self._t * 300) % 360
            for i in range(14):
                pc = QPen(ca(0.9 * thk * (1 - i / 14), self._paper), 1.4 if comp else 2.2)
                pc.setCapStyle(Qt.RoundCap)
                p.setPen(pc)
                p.drawArc(rect, int((a0 - i * 6) * 16), int(-6 * 16))
        orbit_ring(True)
        orbit_lights(True)
        if self._core and not comp:
            self._paint_core_extras(p, cx, cy, R, ca, wrk, life)

    # v11 satellites: Claude's tools in flight, (radius x, y, tilt, speed)
    _SATS = ((1.38, 0.30, 28.0, 1.30), (1.30, 0.46, -46.0, 0.90),
             (1.46, 0.62, 69.0, 1.10))

    def _paint_core_extras(self, p: QPainter, cx: float, cy: float, R: float,
                           ca, wrk: float, life: float):
        """v11: a faint equator around the sphere, and while a work turn runs
        three satellites with short trails circle it in Claude's colour."""
        p.save()
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(ca(0.16 * life), 1))
        p.drawEllipse(QPointF(cx, cy), R * 1.32, R * 0.34)
        if wrk > 0.02:
            wc = self._workc
            for k, (a, b, tilt, sp) in enumerate(self._SATS):
                ang0 = self._t * sp * 1.6 + k * 2.1
                ct, st = math.cos(math.radians(tilt)), math.sin(math.radians(tilt))

                def at(ang):
                    ex, ey = math.cos(ang) * a * R, math.sin(ang) * b * R
                    return QPointF(cx + ex * ct - ey * st, cy + ex * st + ey * ct)
                trail = QPolygonF([at(ang0 - j * 0.07) for j in range(16)])
                p.setPen(QPen(ca(0.28 * wrk * life, wc), 1.2))
                p.drawPolyline(trail)
                p.setPen(Qt.NoPen)
                p.setBrush(ca(0.95 * wrk * life, wc))
                p.drawEllipse(at(ang0), 2.8, 2.8)
                p.setBrush(Qt.NoBrush)
        p.restore()

    def _breath(self, now: float) -> float:
        if self.state != "idle":
            return 0.0
        cyc = (now - self._breath_t0) % self.BREATH_EVERY
        lead = self.BREATH_EVERY - self.BREATH_LEN
        if cyc < lead:
            return 0.0
        return math.sin(math.pi * (cyc - lead) / self.BREATH_LEN) ** 2

    # ---- the picture ----
    def _offsets(self, d, X, side: int, half: float, sa: float):
        """String y-offsets (px) at distances d from the ring (absolute x X)."""
        v, t, lv = self._v, self._t, self.level
        y = np.zeros_like(d)
        if v["listening"] > 0.0:      # ripples running out from the ring
            y += (9 * sa * v["listening"] * (0.3 + 0.7 * lv)
                  * np.exp(-(d / (half * 0.35)) ** 2) * np.sin(d / (9 * sa) - t * 9))
        if v["speaking"] > 0.0:       # slow fat waves on the real voice level
            y += (13 * sa * v["speaking"] * (0.35 + 0.65 * lv)
                  * np.exp(-(d / (half * 0.55)) ** 2)
                  * np.sin(X / (34 * sa) - t * 2.6)
                  * (0.6 + 0.4 * np.sin(X / (97 * sa) + t * 0.7)))
        if v["thinking"] > 0.0:       # a fine shiver
            y += (1.6 * sa * v["thinking"] * np.sin(X / (3.1 * sa) + t * 14)
                  * np.exp(-(d / (half * 0.5)) ** 2))
        if v["error"] > 0.0 and side > 0:   # a kink just off the ring
            y -= 7 * sa * v["error"] * np.exp(-((d - 26 * sa) / (10 * sa)) ** 2)
        return y

    def resizeEvent(self, ev):
        f = getattr(self, "face", None)
        if f is not None:
            f.setGeometry(self.rect())
        super().resizeEvent(ev)

    def paintEvent(self, _ev):
        self.paints += 1
        if getattr(self, "face", None) is not None:
            return                    # the human face (avatar_human) draws here
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        self.paint_into(p, self.width(), self.height())

    def paint_into(self, p: QPainter, w: float, h: float):
        """Draw the presence into a w x h box at the painter's origin, so the
        collapsed dot can wear the same ring without being a child widget."""
        now = time.monotonic()
        if w < 20 or h < 12:
            return
        if self._sphere:
            return self._paint_sphere(p, w, h)
        v = self._v
        asleep, idle, err = v["asleep"], v["idle"], v["error"]
        lis, thk, spk, wrk = v["listening"], v["thinking"], v["speaking"], v["work"]
        lv = self.level
        cx, cy = w / 2, h / 2
        r = h * (0.25 if self.compact else 0.30)
        sa = 0.45 if self.compact else max(0.45, r / 50)  # wave scale
        half = w / 2 - 2
        b = self._breath(now) * idle
        live = lis + thk + spk + err

        acc = _mixc(_mixc(self._voice, self._faint, asleep), self._danger, err)

        def ca(a: float, c: QColor = acc) -> QColor:
            q = QColor(c)
            q.setAlphaF(max(0.0, min(1.0, a)))
            return q

        if self._flinch_t0:                       # error: flinch once
            ft = now - self._flinch_t0
            if ft < 0.45:
                p.translate(4 * sa * math.sin(ft * 48) * (1 - ft / 0.45) * err, 0)
            else:
                self._flinch_t0 = 0.0
        grow = 1.0
        if self._ignite_t0:                       # boot ritual
            f = (now - self._ignite_t0) / self._ignite_dur
            if f >= 1.0:
                self._ignite_t0 = 0.0
            else:
                grow = 1 - (1 - f) ** 3
                p.setOpacity(0.25 + 0.75 * grow)

        # halo: light pooled behind the ring, wider than tall, zero at edges
        halo = (0.10 * idle + 0.22 * lis + 0.16 * thk + 0.26 * spk + 0.14 * err
                + 0.05 * b + 0.08 * spk * lv)
        halo = max(halo, 0.14 * wrk * (1 - asleep))
        if halo > 0.003:
            ry = cy * 0.98
            rx = min(half, r * (2.6 if self.compact else 3.4))
            g = QRadialGradient(QPointF(0, 0), ry)
            g.setColorAt(0.0, ca(halo))
            g.setColorAt(1.0, ca(0.0))
            p.save()
            p.translate(cx, cy)
            p.scale(max(1.0, rx / ry), 1.0)
            p.setPen(Qt.NoPen)
            p.setBrush(g)
            p.drawEllipse(QPointF(0, 0), ry, ry)
            p.restore()

        # the string, both sides of the ring
        x0 = r + (2 if self.compact else 4)
        reach = max(0.0, (half - x0) * grow)
        str_a = (0.25 * asleep + 0.55 * idle + 0.85 * (lis + thk + spk)
                 + 0.6 * err + 0.1 * b)
        step = 2.0 if self.compact else 3.0
        beads = None
        p.setBrush(Qt.NoBrush)
        if reach > 2:
            d = np.arange(0.0, reach + step, step)
            for side in (-1, 1):
                X = cx + side * (x0 + d)
                g = QLinearGradient(cx + side * x0, cy, cx + side * (x0 + reach), cy)
                g.setColorAt(0.0, ca(str_a))
                g.setColorAt(1.0, ca(0.0))
                p.setPen(QPen(g, (1.3 if self.compact else 1.6) + 0.4 * spk))
                if live > 0.0:
                    Y = cy + self._offsets(d, X, side, half, sa)
                    p.drawPolyline(QPolygonF(
                        [QPointF(a, c) for a, c in zip(X.tolist(), Y.tolist())]))
                    if side > 0:
                        beads = Y
                else:
                    p.drawLine(QPointF(float(X[0]), cy), QPointF(float(X[-1]), cy))

        # Claude at work: beads run right along the string (toward his column)
        if wrk > 0.0 and reach > 2:
            p.setPen(Qt.NoPen)
            br = 1.3 if self.compact else 1.9
            for i in range(3):
                u = (self._t * 0.45 + i / 3) % 1.0
                dist = u * reach
                y = cy
                if beads is not None:
                    y = float(beads[min(len(beads) - 1, int(dist / step))])
                p.setBrush(ca(wrk * 0.9 * math.sin(math.pi * u), self._workc))
                p.drawEllipse(QPointF(cx + x0 + dist, y), br, br)

        # the hand-off spark: out along the right string to Claude, or home
        if self._spark_t0 and reach > 2:
            f = (now - self._spark_t0) / self.SPARK_LEN
            if f >= 1.0:
                self._spark_t0 = 0.0
            else:
                e = 1 - (1 - f) ** 3 if not self._spark_back else f * f * (3 - 2 * f)
                u = 1.0 - e if self._spark_back else e
                fade = min(1.0, 4 * (1 - f)) * min(1.0, 6 * f + 0.2)
                trail = -1 if self._spark_back else 1   # trail points home
                p.setPen(Qt.NoPen)
                sr = 1.7 if self.compact else 2.6
                for i in range(14, -1, -1):
                    du = max(0.0, min(1.0, u - trail * i * 0.018))
                    dist = du * reach
                    y = cy
                    if beads is not None:
                        y = float(beads[min(len(beads) - 1, int(dist / step))])
                    a = fade * (1 - i / 15) ** 1.6
                    p.setBrush(ca(a, self._workc if i else self._paper))
                    p.drawEllipse(QPointF(cx + x0 + dist, y),
                                  sr * (1 - i / 22), sr * (1 - i / 22))
                hx = cx + x0 + u * reach
                gr = (7 if self.compact else 13) * max(1.0, sa)
                hg = QRadialGradient(QPointF(hx, cy), gr)
                hg.setColorAt(0.0, ca(0.55 * fade, self._workc))
                hg.setColorAt(1.0, ca(0.0, self._workc))
                p.setBrush(hg)
                p.drawEllipse(QPointF(hx, cy), gr, gr)

        # glass core
        core = QRadialGradient(QPointF(cx - r * 0.3, cy - r * 0.35), r * 1.2)
        core.setColorAt(0.0, ca(0.20 - 0.14 * asleep + 0.06 * b))
        core.setColorAt(1.0, ca(0.02))
        p.setPen(Qt.NoPen)
        p.setBrush(core)
        p.drawEllipse(QPointF(cx, cy), r, r)
        # listening: his level fills the core
        if lis > 0.0:
            rf = r * (0.35 + 0.55 * lv)
            g = QRadialGradient(QPointF(cx, cy), max(1.0, rf))
            g.setColorAt(0.0, ca(0.6 * lis, self._voice))
            g.setColorAt(1.0, ca(0.0, self._voice))
            p.setBrush(g)
            p.drawEllipse(QPointF(cx, cy), rf, rf)
        p.setBrush(Qt.NoBrush)
        # speaking: rings pulse outward with the voice
        if spk > 0.0:
            reach_r = (min(cy - 1, r * 1.55) - r) if self.compact else 18 * sa
            for i in range(2):
                u = (self._t * 0.8 + i * 0.5) % 1.0
                rr = r + 3 + reach_r * u
                p.setPen(QPen(ca(spk * (1 - u) * (0.25 + 0.5 * lv)), 1.2))
                p.drawEllipse(QPointF(cx, cy), rr, rr)

        # the ring itself
        ring_a = (0.35 * asleep + 0.7 * idle + 1.0 * (lis + thk + spk + err)
                  + 0.2 * b)
        pen = QPen(ca(ring_a), 1.4 if self.compact else (2.0 if r > 30 else 1.7))
        if err > 0.5:
            pen.setDashPattern([3, 2] if self.compact else [6, 3])
        p.setPen(pen)
        rect = QRectF(cx - r, cy - r, 2 * r, 2 * r)
        if grow < 1.0:
            p.drawArc(rect, 90 * 16, -int(360 * 16 * min(1.0, grow * 1.6)))
        else:
            p.drawEllipse(rect)
        # thinking: a bright arc runs the ring
        if thk > 0.0:
            a0 = (self._t * 300) % 360
            wpx = 2.0 if self.compact else 2.6
            for i in range(14):
                pc = QPen(ca(0.9 * thk * (1 - i / 14), self._paper), wpx)
                pc.setCapStyle(Qt.RoundCap)
                p.setPen(pc)
                p.drawArc(rect, int((a0 - i * 6) * 16), int(-6 * 16))
        # Claude's light: a warm satellite with a trail, only while it works
        if wrk > 0.0:
            orb = r + max(4.0 if self.compact else 8.0, r * 0.28)
            sat = (-self._t * 80) % 360
            orect = QRectF(cx - orb, cy - orb, 2 * orb, 2 * orb)
            for i in range(18):
                pt = QPen(ca(0.55 * wrk * (1 - i / 18), self._workc), 1.4)
                pt.setCapStyle(Qt.RoundCap)
                p.setPen(pt)
                p.drawArc(orect, int((sat + i * 5) * 16), int(5 * 16))
            ang = math.radians(sat)
            sx, sy = cx + orb * math.cos(ang), cy - orb * math.sin(ang)
            gr = max(4.0, 14 * r / 50)
            hg = QRadialGradient(QPointF(sx, sy), gr)
            hg.setColorAt(0.0, ca(0.55 * wrk, self._workc))
            hg.setColorAt(1.0, ca(0.0, self._workc))
            p.setPen(Qt.NoPen)
            p.setBrush(hg)
            p.drawEllipse(QPointF(sx, sy), gr, gr)
            p.setBrush(ca(wrk, self._workc))
            dr = max(1.8, 3.6 * r / 50)
            p.drawEllipse(QPointF(sx, sy), dr, dr)


def _sweep_inbox(folder: str = INBOX, days: float = 7.0):
    """Delete app-generated clipboard clips (clip-*.png) older than `days`.
    Only clips: anything else in the inbox wasn't created by us and is not
    ours to clean up."""
    cutoff = time.time() - days * 86400
    try:
        for name in os.listdir(folder):
            if name.startswith("clip-") and name.endswith(".png"):
                path = os.path.join(folder, name)
                if os.path.getmtime(path) < cutoff:
                    os.remove(path)
    except OSError:
        pass  # inbox missing or a file in use — never a boot blocker


def _fmt_tok(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1e6:.1f}m"
    if n >= 1_000:
        return f"{n / 1e3:.0f}k"
    return str(n)


class BottomFollow:
    """Keep a scroll area glued to its bottom only while he is there.

    The old way — setValue(maximum()) on a 20-30ms timer after every streamed
    word — raced the layout: the jump landed before the new line's height was
    known, then again after, and it ignored him entirely when he scrolled up
    to read. On the left lane that read as the bar bouncing up and down
    (his report 2026-09-26). Now the scrollbar's own rangeChanged does the
    snapping, once, after layout; the moment he scrolls up the page parks."""

    SLACK = 6  # px from the bottom that still counts as "at the bottom"

    def __init__(self, scroll: QScrollArea):
        self.sb = scroll.verticalScrollBar()
        self.follow = True
        self.sb.valueChanged.connect(self._on_value)
        self.sb.rangeChanged.connect(self._on_range)

    def _on_value(self, v: int):
        self.follow = v >= self.sb.maximum() - self.SLACK

    def _on_range(self, _lo: int, hi: int):
        if self.follow and not self.sb.isSliderDown():
            self.sb.setValue(hi)

    def snap(self):
        if self.follow and not self.sb.isSliderDown():
            self.sb.setValue(self.sb.maximum())


class PageLabel(QLabel):
    """QLabel whose minimum height is its real wrapped-text height.

    Word-wrapped QLabels in a QVBoxLayout report a near-zero minimum
    (heightForWidth is ignored in the layout's minimum-size pass), so once
    the page outgrows the viewport the scroll area COMPRESSES old lines to
    slivers instead of scrolling — history looked deleted."""

    def resizeEvent(self, ev):
        # The minimum above depends on the width; a label whose text was set
        # before its first layout (restored tail, tool lines) kept the height
        # it would need at Qt's default 100px width — a tall empty gap under
        # the conversation. Ask again whenever the width really changes.
        super().resizeEvent(ev)
        if self.wordWrap() and ev.oldSize().width() != ev.size().width():
            self.updateGeometry()

    def sizeHint(self):
        # Qt's hint for a wrapped label is a guess at some other width; the
        # scroll host sums these, and the difference turned into empty
        # space under the last line. Report the height at the real width.
        base = super().sizeHint()
        if self.wordWrap() and self.width() > 1:
            return QSize(base.width(), self.heightForWidth(self.width()))
        return base

    def minimumSizeHint(self):
        base = super().minimumSizeHint()
        if not self.wordWrap():
            return base
        w = self.width()
        if w <= 1:
            return base
        return base.expandedTo(
            base.__class__(0, self.heightForWidth(w)))


class ClickableThumb(QLabel):
    """Image thumbnail that opens in the system viewer on click."""
    def __init__(self, path: str):
        super().__init__()
        self.path = path
        self.setCursor(Qt.PointingHandCursor)

    def mousePressEvent(self, _ev):
        try:
            if sys.platform != "win32":
                import plat_linux
                plat_linux.open_path(self.path)
            else:
                subprocess.Popen(["explorer", self.path])
        except Exception:
            pass


class FlowLayout(QLayout):
    """Left-aligned row of buttons that WRAPS instead of clipping.

    The drawer is 24% of the window, and a row like the thinking ladder
    (low…max) already fills it at 100%; at 150% interface scale a plain
    QHBoxLayout just pushed the last options past the edge with no scrollbar
    to reach them. Wrapping keeps every switch reachable at every scale.
    """

    def __init__(self, parent=None, spacing: int = 10, even_rows: bool = False):
        super().__init__(parent)
        self._items: list = []
        self._space = spacing
        # Cards in one row take the row's height, so a grid reads as a grid
        # (Tools page, 2026-10-01: a tall card beside a short one).
        self._even = even_rows
        self.setContentsMargins(0, 0, 0, 0)

    # -- QLayout plumbing
    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientations(Qt.Orientation(0))

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._lay(QRect(0, 0, width, 0), test=True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._lay(rect, test=False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for it in self._items:
            size = size.expandedTo(it.minimumSize())
        return size

    def _lay(self, rect: QRect, test: bool) -> int:
        # Rows first, then place. A wrapped card's sizeHint height is Qt's
        # guess at some OTHER width; heightForWidth at the card's real width
        # is the height it actually needs.
        rows, row, x = [], [], rect.x()
        for it in self._items:
            if it.isEmpty():
                continue      # a hidden widget takes no room and no gap
            hint = it.sizeHint()
            w = hint.width()
            h = it.heightForWidth(w) if it.hasHeightForWidth() else hint.height()
            h = max(h, it.minimumSize().height())
            # rect.right() is width-1: cards sized to fill the row EXACTLY
            # (CardGrid) always wrapped one early against it.
            if x + w > rect.x() + rect.width() and row:   # doesn't fit — wrap
                rows.append(row)
                row, x = [], rect.x()
            row.append((it, w, h))
            x += w + self._space
        if row:
            rows.append(row)
        y = rect.y()
        for r in rows:
            line_h = max(h for _, _, h in r)
            if not test:
                x = rect.x()
                for it, w, h in r:
                    it.setGeometry(QRect(x, y, w, line_h if self._even else h))
                    x += w + self._space
            y += line_h + self._space
        return (y - self._space - rect.y()) if rows else 0


def glyph_icon(key: str, color: str, px: int = 20) -> QIcon:
    """An icon-font glyph as a QIcon, for buttons that also carry body text
    (a QPushButton has one font; the nav needs two)."""
    ratio = 2
    pm = QPixmap(px * ratio, px * ratio)
    pm.setDevicePixelRatio(ratio)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.TextAntialiasing, True)
    f = QFont()
    f.setFamilies(["Segoe Fluent Icons", "Segoe MDL2 Assets", "Material Symbols Rounded"])
    f.setPixelSize(max(8, int(px * 0.86)))
    p.setFont(f)
    p.setPen(QColor(color))
    p.drawText(QRect(0, 0, px, px), Qt.AlignCenter, IC.get(key, key))
    p.end()
    return QIcon(pm)


def line_icon(key: str, color: str, px: int = 20, on: bool = False) -> QIcon:
    """v12 ghost icons, drawn instead of an icon font (Linux has none of
    the Segoe glyphs): thin outlines, the page that's on lit and ringed."""
    ratio = 2
    pm = QPixmap(px * ratio, px * ratio)
    pm.setDevicePixelRatio(ratio)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    c = QColor(color)
    p.setPen(QPen(c, max(1.0, px / 14)))
    p.setBrush(Qt.NoBrush)
    m = px * 0.16
    box = QRectF(m, m, px - 2 * m, px - 2 * m)
    if key == "home":
        p.drawEllipse(box)
        if on:
            p.setBrush(_qc(c.name(), 60))
            p.setPen(Qt.NoPen)
            p.drawEllipse(box.center(), px * 0.12, px * 0.12)
    elif key == "holo":
        # an orbit with a core and a satellite: Aeon Holo
        p.drawEllipse(box.adjusted(0, px * 0.16, 0, -px * 0.16))
        p.setBrush(c if on else _qc(c.name(), 150))
        p.setPen(Qt.NoPen)
        p.drawEllipse(box.center(), px * 0.11, px * 0.11)
        p.drawEllipse(QPointF(box.right() - px * 0.04, box.center().y() - px * 0.08),
                      px * 0.06, px * 0.06)
    elif key == "chat":
        p.drawRoundedRect(box.adjusted(0, 0, 0, -px * 0.12), px * 0.14, px * 0.14)
    elif key == "memory":
        p.drawRoundedRect(box, px * 0.12, px * 0.12)
        p.drawLine(QPointF(box.left() + px * 0.16, box.center().y()),
                   QPointF(box.right() - px * 0.16, box.center().y()))
    else:   # settings and anything else: ring with a centre dot
        p.drawEllipse(box)
        p.drawEllipse(box.center(), px * 0.1, px * 0.1)
    p.end()
    return QIcon(pm)


def icon_label(key: str, obj: str = "ico") -> QLabel:
    lbl = QLabel(IC.get(key, key))
    lbl.setObjectName(obj)
    lbl.setAlignment(Qt.AlignCenter)
    lbl.setAttribute(Qt.WA_TransparentForMouseEvents, True)
    return lbl


def repolish(w: QWidget, *, deep: bool = False):
    w.style().unpolish(w)
    w.style().polish(w)
    if deep:
        for c in w.findChildren(QWidget):
            c.style().unpolish(c)
            c.style().polish(c)


# v8 labels: small mono caps. QSS has no text-transform, but a stylesheet
# font keeps the widget font's capitalization, so it is set here once.
CAPS_LABELS = ("sectionTitle", "paneltitle", "stateword", "speaker", "needHead")


def capsify(lbl: QLabel) -> QLabel:
    f = lbl.font()
    f.setCapitalization(QFont.AllUppercase)
    lbl.setFont(f)
    return lbl


def mklabel(text: str, obj: str, wrap: bool = False) -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName(obj)
    if obj in CAPS_LABELS:
        capsify(lbl)
    lbl.setWordWrap(wrap)
    lbl.setAttribute(Qt.WA_TransparentForMouseEvents, True)
    return lbl


class ElideLabel(QLabel):
    """One line that ends in … instead of pushing the layout wider. Recent
    exchanges are whole spoken paragraphs; the row must not care."""

    def __init__(self, text: str = "", obj: str = ""):
        super().__init__()
        self._full = ""
        if obj:
            self.setObjectName(obj)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.set_full(text)

    def set_full(self, text: str):
        self._full = " ".join((text or "").split())
        self._elide()

    def full(self) -> str:
        return self._full

    def _elide(self):
        w = max(10, self.width())
        super().setText(self.fontMetrics().elidedText(self._full, Qt.ElideRight, w))

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._elide()

    def changeEvent(self, ev):
        super().changeEvent(ev)
        if ev.type() in (QEvent.FontChange, QEvent.StyleChange):
            self._elide()

    def minimumSizeHint(self):
        return QSize(10, super().minimumSizeHint().height())


class Clickable(QFrame):
    """A card you can press. QFrame, not QPushButton: a push button sizes to
    its own text and ignores the layout inside it; a frame sizes to its
    content, takes QSS :hover, and still reads as one target."""

    clicked = Signal()

    def __init__(self, obj: str):
        super().__init__()
        self.setObjectName(obj)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover, True)
        self._down = False

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self._down = True
            ev.accept()

    def mouseReleaseEvent(self, ev):
        if (ev.button() == Qt.LeftButton and self._down
                and self.rect().contains(ev.position().toPoint())):
            self.clicked.emit()
        self._down = False
        ev.accept()

class DeskRow(Clickable):
    """One line of the Home desk (v8): a title, a quieter line under it, a
    hairline between rows. No icon, no card: the desk is quiet on purpose."""

    def __init__(self, title: str, sub: str):
        super().__init__("row")
        lay = self._lay = QVBoxLayout(self)
        self.title = ElideLabel(title, "rowTitle")
        self.sub = ElideLabel(sub, "rowSub")
        lay.addWidget(self.title)
        lay.addWidget(self.sub)
        self.setToolTip(f"{title}\n{sub}" if sub else title)
        self.set_scale(1.0)

    def set_scale(self, k: float):
        self._lay.setContentsMargins(round(8 * k), round(9 * k), round(8 * k),
                                     round(9 * k))
        self._lay.setSpacing(round(2 * k))


class CardGrid(QWidget):
    """Quick-action cards that share a row while they fit and wrap into
    even rows when they don't — at 150% zoom five fixed cards pushed the
    whole home page wider than the window and clipped the greeting."""

    def __init__(self, spacing: int = 14, min_w: int = 150):
        super().__init__()
        self.cards: list = []
        self._base = (spacing, min_w)
        self.min_w = min_w
        self.flow = FlowLayout(self, spacing=spacing, even_rows=True)

    def add(self, card: QWidget):
        self.cards.append(card)
        self.flow.addWidget(card)

    def set_scale(self, k: float):
        self.flow._space = round(self._base[0] * k)
        self.min_w = round(self._base[1] * k)
        self._fit()

    def _fit(self):
        n = len(self.cards)
        if not n:
            return
        gap = self.flow._space
        avail = max(1, self.width())
        per = max(1, min(n, (avail + gap) // (self.min_w + gap)))
        if per < n:          # balance the rows: 5 → 3+2, not 4+1
            rows = -(-n // per)
            per = -(-n // rows)
        w = max(60, (avail - gap * (per - 1)) // per)
        for c in self.cards:
            c.setFixedWidth(w)
        self.flow.invalidate()
        self.updateGeometry()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if ev.oldSize().width() != ev.size().width():
            self._fit()

    def minimumSizeHint(self):
        return QSize(self.min_w, super().minimumSizeHint().height())


class ListRow(Clickable):
    """One line of a list card: tile · title / sub · time · ⋯"""

    def __init__(self, key: str, title: str, sub: str = "", when: str = "",
                 more: bool = False):
        super().__init__("row")
        lay = QHBoxLayout(self)
        self._lay = lay
        self.tile = icon_label(key, "icoTile")
        lay.addWidget(self.tile)
        mid = QVBoxLayout()
        mid.setSpacing(1)
        self.title = ElideLabel(title, "rowTitle")
        mid.addWidget(self.title)
        self.sub = ElideLabel(sub, "rowSub")
        mid.addWidget(self.sub)
        if not sub:
            self.sub.hide()
        lay.addLayout(mid, 1)
        self.when = mklabel(when, "rowTime")
        lay.addWidget(self.when)
        if not when:
            self.when.hide()
        self.more_btn = None
        if more:
            self.more_btn = QPushButton(IC["more"])
            self.more_btn.setObjectName("more")
            self.more_btn.setCursor(Qt.PointingHandCursor)
            lay.addWidget(self.more_btn)
        self.set_scale(1.0)

    def set_scale(self, k: float):
        self._lay.setContentsMargins(round(12 * k), round(8 * k),
                                     round(8 * k), round(8 * k))
        self._lay.setSpacing(round(12 * k))
        d = round(34 * k)
        self.tile.setFixedSize(d, d)


def memory_notes(text: str) -> list[tuple[str, str]]:
    """memory.md -> [(date, note)], newest first. A note is a "- " bullet
    plus its indented/continuation lines; headings are dropped. The date is
    a leading YYYY-MM-DD (the colon after it is cut); undated notes keep
    their file order after the dated ones."""
    notes: list[list[str]] = []
    for line in text.splitlines():
        st = line.strip()
        if not st or st.startswith("#"):
            continue
        if st.startswith(("- ", "* ")):
            notes.append([st[2:].strip()])
        elif notes:
            notes[-1].append(st)
        else:
            notes.append([st])
    out = []
    for i, parts in enumerate(notes):
        body = " ".join(parts)
        m = re.match(r"\s*(\d{4}-\d{2}-\d{2})(?:\s+\d{1,2}:\d{2})?\s*[:—-]?\s*", body)
        date = m.group(1) if m else ""
        if m:
            body = body[m.end():]
        out.append((date, body, i))
    out.sort(key=lambda n: (n[0] or "", -n[2]), reverse=True)
    dated = [n for n in out if n[0]]
    undated = sorted((n for n in out if not n[0]), key=lambda n: n[2])
    return [(d, b) for d, b, _ in dated + undated]


class ChatBubble(QLabel):
    """His side of the conversation, v8 (mockup B): no bubble. A small
    'YOU' label in the left gutter and his words in plain body type, on the
    same left edge as my reply, so the page reads like a transcript, not a
    messenger. (Name kept: the rest of the window looks for it.)"""

    GUTTER = 40          # px at 1x for the YOU label
    accent = "#c8ff4d"   # set by GoatWindow.apply_theme

    def __init__(self, text: str = ""):
        super().__init__(text)
        self.setWordWrap(True)
        self.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._k = 1.0
        self.set_scale(1.0)

    def set_scale(self, k: float):
        self._k = k
        # 14 px above: each of his lines opens a new turn, so turns read apart.
        self.setContentsMargins(round(self.GUTTER * k), round(14 * k), 0, round(2 * k))
        self.updateGeometry()

    def paintEvent(self, ev):
        super().paintEvent(ev)
        p = QPainter(self)
        f = QFont(MONO_FONT.split(",")[0].strip("' "))
        f.setPixelSize(max(8, round(10 * self._k)))
        f.setBold(True)
        f.setLetterSpacing(QFont.AbsoluteSpacing, 1.4 * self._k)
        p.setFont(f)
        # His label in the theme's accent: who spoke is visible at a glance.
        c = QColor(ChatBubble.accent)
        p.setPen(c)
        fm = self.fontMetrics()
        base = self.contentsMargins().top() + fm.ascent()
        p.drawText(0, base - round(1 * self._k), "YOU")
        p.end()


class SettingsPage(QWidget):
    """Every switch GOAT and the UI expose, as a page of cards (v7). Was the
    slide-in drawer; the switches, their order and their handlers are the
    same, so the voice-driven setters (set_*_opt) are untouched."""

    SECTIONS = [
        ("Brain", "brain", [
            ("working brain", "work_model", WORK_OPTS, "set_work_opt"),
            ("hard brain", "hard_model", WORK_OPTS, "set_hard_opt"),
            ("thinking", "effort", EFFORT_OPTS, "set_effort_opt")]),
        ("Voice & hearing", "mic", [
            ("voice", "voice", ["on", "off"], "set_voice_opt"),
            ("voice level", "level", list(VOICE_LEVELS), "set_level_opt"),
            ("voice character", "character", VOICE_CHARACTERS, "set_character_opt"),
            ("language", "lang", list(LANGS), "set_lang_opt"),
            ("wake word", "wake", ["on", "off"], "set_wake_opt"),
            ("voice lock", "voice_lock", ["on", "off", "learn"], "set_voice_lock_opt"),
            ("microphone", "mic", ["live", "muted"], "set_mic_opt")]),
        ("Appearance", "photo", [
            ("theme", "theme", THEME_ORDER, "set_theme_opt"),
            ("interface size", "scale", list(UI_SCALES), "set_scale_opt"),
            ("text size", "text", list(TEXT_SIZES), "set_text_opt"),
            ("window", "window", ["normal", "on top"], "set_ontop_opt")]),
    ]
    SHORTCUTS = [("Enter", "send"), ("Ctrl+Enter", "send to the working brain"),
                 ("Ctrl+Shift+Enter", "hard brain"), ("Esc", "stop talking / back"),
                 ("Ctrl+K", "type"), ("Ctrl+F", "search"), ("Ctrl+M", "mic"),
                 ("Ctrl+B", "bubble"), ("Ctrl+N", "new chat"), ("Ctrl+E", "thinking"),
                 ("Ctrl+L", "language"), ("Ctrl+T", "theme"), ("Ctrl+O", "send a file"),
                 ("Ctrl+,", "settings"), ("F11", "fullscreen")]

    def __init__(self, win):
        super().__init__()
        self.win = win
        self._groups: dict[str, list] = {}
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.viewport().setAutoFillBackground(False)
        outer.addWidget(scroll)
        content = QWidget()
        scroll.setWidget(content)
        lay = QVBoxLayout(content)
        lay.setContentsMargins(0, 0, 8, 40)
        lay.setSpacing(14)
        lay.addWidget(mklabel("Settings", "pageTitle"))
        lay.addWidget(mklabel("Changes save instantly — you can also just say "
                              "them (“make the text bigger”, “speak Georgian”).",
                              "pageSub", wrap=True))
        self._lay = lay
        self._top_at = lay.count()     # Brains/usage/System go in here
        for title, key, rows in self.SECTIONS:
            if key == "brain":
                # 2026-12-01: the brain pickers live inside the Brains card
                # (the window adds self.brain_opts there): one place for
                # brains, not a "Brains" card and a "Brain" card.
                card = self.brain_opts = QWidget()
                cl = QVBoxLayout(card)
                cl.setContentsMargins(0, 6, 0, 0)
                cl.setSpacing(6)
            else:
                card = QFrame()
                card.setObjectName("card")
                cl = QVBoxLayout(card)
                cl.setContentsMargins(18, 14, 18, 16)
                cl.setSpacing(8)
                head = QHBoxLayout()
                head.addWidget(icon_label(key, "icoAcc"))
                head.addWidget(mklabel(title, "sectionTitle"))
                head.addStretch(1)
                cl.addLayout(head)
            for label, gkey, options, handler in rows:
                if key == "brain":
                    line = QHBoxLayout()
                    lab = mklabel(label, "optlabel")
                    lab.setFixedWidth(110)
                    line.addWidget(lab)
                else:
                    cl.addWidget(mklabel(label, "optlabel"))
                flow = FlowLayout(spacing=6)
                btns = []
                for opt in options:
                    b = QPushButton(opt)
                    b.setObjectName("optbtn")
                    b.setCursor(Qt.PointingHandCursor)
                    b.clicked.connect(lambda _=False, o=opt, h=handler:
                                      getattr(self.win, h)(o))
                    flow.addWidget(b)
                    btns.append((opt, b))
                if key == "brain":
                    line.addLayout(flow, 1)
                    cl.addLayout(line)
                else:
                    cl.addLayout(flow)
                self._groups[gkey] = btns
            if key != "brain":
                lay.addWidget(card)

        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(18, 14, 18, 16)
        head = QHBoxLayout()
        head.addWidget(icon_label("bolt", "icoAcc"))
        head.addWidget(mklabel("Actions", "sectionTitle"))
        head.addStretch(1)
        cl.addLayout(head)
        flow = FlowLayout(spacing=8)
        for text, cb in (("Copy last reply", self.win.copy_last_reply),
                         ("Reset colors", self.win.reset_ui_colors),
                         ("New chat", self.win.new_chat),
                         ("Restart Aeon", self.win.restart_goat)):
            b = QPushButton(text)
            b.setObjectName("actbtn")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(cb)
            flow.addWidget(b)
        cl.addLayout(flow)
        lay.addWidget(card)

        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(18, 14, 18, 16)
        cl.setSpacing(4)
        head = QHBoxLayout()
        head.addWidget(icon_label("lang", "icoAcc"))
        head.addWidget(mklabel("Shortcuts", "sectionTitle"))
        head.addStretch(1)
        cl.addLayout(head)
        for keys, what in self.SHORTCUTS:
            r = QHBoxLayout()
            k = mklabel(keys, "kbd")
            r.addWidget(k)
            r.addSpacing(8)
            r.addWidget(mklabel(what, "rowSub"))
            r.addStretch(1)
            cl.addLayout(r)
        lay.addWidget(card)
        lay.addStretch(1)

    def insert_top(self, w: QWidget):
        """The window's status cards (brains, usage, system), in order,
        above the switches."""
        self._lay.insertWidget(self._top_at, w)
        self._top_at += 1

    def set_theme(self, t: dict):
        pass  # all styling rides the window stylesheet

    def refresh(self):
        """Light the active option in every group."""
        state = dict(self.win.cfg)
        state["voice"] = "on" if state.get("voice", True) else "off"
        state["wake"] = "on" if state.get("wake", True) else "off"
        state["window"] = "on top" if state.get("ontop") else "normal"
        state["lang"] = next((label for label, code in LANGS.items()
                              if code == state.get("lang", "en")), "english")
        # scale is stored as a float; light the preset that matches (or none
        # if he set an off-preset value by voice).
        sc = float(state.get("scale", 1.0))
        state["scale"] = next((lbl for lbl, v in UI_SCALES.items()
                               if abs(v - sc) < 0.001), "")
        goat = self.win.goat
        state["mic"] = "muted" if (goat and goat.mic_muted) else "live"
        vid = getattr(goat, "vid", None) if goat else None
        state["voice_lock"] = ("on" if vid is not None and vid.locked else "off")
        # 2026-11-22 (his order: "whatever the UI says must actually happen"):
        # Fable 5.1 picked but not runnable on his account = Opus 5.5 does the
        # work, so Opus is what lights, and Fable says why it isn't running.
        # His pick stays saved: when Fable becomes usable it lights again.
        gate = getattr(goat, "fable", None) if goat else None
        fable_off = gate is not None and not getattr(gate, "ok", False)
        fable_why = str(getattr(gate, "reason", "") or "unavailable")
        for key in ("work_model", "hard_model"):
            if fable_off and state.get(key) == "fable 5.1":
                state[key] = "opus 5.5"
        for key, btns in self._groups.items():
            active = str(state.get(key, ""))
            for opt, b in btns:
                if opt == "fable 5.1" and key in ("work_model", "hard_model"):
                    b.setText(f"fable 5.1 · {fable_why}" if fable_off else opt)
                    b.setToolTip(f"Fable 5.1 {fable_why} on this account — Opus 5.5 "
                                 "runs instead" if fable_off else "")
                b.setProperty("on", "true" if opt == active else "false")
                repolish(b)


AWARE_DIR = os.path.join(GOAT_ROOT, "workspace", "awareness")
AWARE_ICONS = {"activity": "desktop", "alert": "eye", "body": "bolt",
               "goal": "check", "talk": "chat", "wake": "sync"}


def aware_items(path: str | None = None, n: int = 5, hours: float = 12.0) -> list:
    """The newest things Aeon noticed (awareness stream.jsonl), newest first:
    [(kind, text, ts, salience)]. Reads only the file's tail; app names and
    the stream's own words, never window titles (awareness.py keeps it so)."""
    path = path or os.path.join(AWARE_DIR, "stream.jsonl")
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 16384))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return []
    out, seen = [], set()
    cut = time.time() - hours * 3600
    for ln in reversed(lines):
        try:
            e = json.loads(ln)
        except ValueError:
            continue
        if not isinstance(e, dict):
            continue
        ts = float(e.get("at") or e.get("t") or 0)
        text = " ".join(str(e.get("text") or "").split())
        # one line per thing: the newest disk alert, not every one of them
        what = f"{e.get('kind')}:{e.get('what')}" if e.get("what") else text
        if not text or ts < cut or text in seen or what in seen:
            continue
        seen.update((text, what))
        out.append((str(e.get("kind") or ""), text, ts, int(e.get("sal") or 0)))
        if len(out) >= n:
            break
    return out


def aware_goals(path: str | None = None) -> list:
    """Aeon's active goals: [(text, because, frac of its days used, days left)]."""
    path = path or os.path.join(AWARE_DIR, "goals.json")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    now, out = time.time(), []
    for g in (data.get("goals") or []) if isinstance(data, dict) else []:
        if not isinstance(g, dict) or g.get("state", "active") != "active":
            continue
        c, x = float(g.get("created") or now), float(g.get("expires") or now)
        span = max(1.0, x - c)
        out.append((str(g.get("text") or ""), str(g.get("why") or ""),
                    max(0.0, min(1.0, (now - c) / span)),
                    max(0, int((x - now) // 86400))))
    return out[:5]


def aware_memory(path: str | None = None, n: int = 2) -> list:
    """The newest lines Aeon saved to its memory (workspace/memory.md),
    without their date, newest first."""
    path = path or os.path.join(GOAT_ROOT, "workspace", "memory.md")
    try:
        with open(path, encoding="utf-8") as f:
            lines = [ln.strip()[2:].strip() for ln in f if ln.lstrip().startswith("- ")]
    except OSError:
        return []
    out = []
    for ln in reversed(lines):
        ln = re.sub(r"^\d{4}-\d{2}-\d{2}[^:]*:\s*", "", ln)
        if ln:
            out.append(ln if len(ln) <= 110 else ln[:108].rsplit(" ", 1)[0] + "\u2026")
        if len(out) >= n:
            break
    return out


class AwarePane(QFrame):
    """v11 (the presence mockup): what Aeon notices while he works, on the
    left of the room. The awareness stream (newest first, the fresh ones
    lit), the body (battery, disk, memory) and Aeon's own goals. Reads two
    small files every few seconds, only while it is on screen."""

    def __init__(self):
        super().__init__()
        self.setObjectName("awarePane")
        self._k = 1.0
        self._sig = None
        lay = self._lay = QVBoxLayout(self)
        lay.setSpacing(2)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(mklabel("Aware", "sectionTitle"))
        head.addStretch(1)
        head.addWidget(mklabel("while you work", "awareSub"))
        lay.addLayout(head)
        lay.addSpacing(6)
        self._senses = QVBoxLayout()
        self._senses.setSpacing(2)
        lay.addLayout(self._senses)
        lay.addSpacing(14)
        self._goal_head = mklabel("Goals", "sectionTitle")
        lay.addWidget(self._goal_head)
        lay.addSpacing(4)
        self._goals = QVBoxLayout()
        self._goals.setSpacing(8)
        lay.addLayout(self._goals)
        lay.addSpacing(14)
        lay.addWidget(mklabel("Remembers", "sectionTitle"))
        lay.addSpacing(4)
        self._mem = QVBoxLayout()
        self._mem.setSpacing(6)
        lay.addLayout(self._mem)
        lay.addStretch(1)
        self.set_scale(1.0)

    def set_scale(self, k: float):
        self._k = k
        self.setFixedWidth(round(256 * k))
        self._lay.setContentsMargins(round(16 * k), round(16 * k),
                                     round(14 * k), round(14 * k))

    @staticmethod
    def _clear(box):
        while box.count():
            it = box.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()           # off screen now, not at the next event loop
                w.setParent(None)
                w.deleteLater()

    def _body(self) -> list:
        rows = []
        try:
            import psutil
            bat = psutil.sensors_battery()
            if bat is not None:
                rows.append(("body", f"Battery {bat.percent:.0f}%"
                             + (" · on AC" if bat.power_plugged else ""),
                             "charging" if bat.power_plugged and bat.percent < 99
                             else "body", 0))
            du = psutil.disk_usage(os.path.expanduser("~"))
            rows.append(("body", f"Memory {psutil.virtual_memory().percent:.0f}% used",
                         f"home disk {du.free / 1e9:.0f} GB free", 0))
        except Exception:  # noqa: BLE001 — a glance, never a crash
            pass
        return rows

    def _row(self, icon: str, text: str, sub: str, fresh: bool) -> QWidget:
        w = QFrame()
        w.setObjectName("senseRow")
        w.setProperty("fresh", "true" if fresh else "false")
        hl = QHBoxLayout(w)
        k = self._k
        hl.setContentsMargins(round(6 * k), round(7 * k), round(6 * k), round(7 * k))
        hl.setSpacing(round(10 * k))
        ic = icon_label(icon, "senseIcon")
        ic.setProperty("fresh", "true" if fresh else "false")
        ic.setFixedSize(round(28 * k), round(28 * k))
        hl.addWidget(ic, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(1)
        col.addWidget(mklabel(text, "senseText", wrap=True))
        if sub:
            col.addWidget(mklabel(sub, "senseSub", wrap=True))
        hl.addLayout(col, 1)
        return w

    def refresh(self, force: bool = False):
        items = aware_items()
        goals = aware_goals()
        body = self._body()
        mem = aware_memory()
        sig = (tuple(mem), tuple((k, t, int(ts) // 60) for k, t, ts, _ in items),
               tuple((g[0], g[3], round(g[2], 2)) for g in goals),
               tuple(b[1] for b in body), round(self._k, 2))
        if sig == self._sig and not force:
            return
        self._sig = sig
        self._clear(self._senses)
        now = time.time()
        for kind, text, ts, sal in items:
            # The stream is Aeon's notebook about him ("he spent…"); the
            # pane speaks to him.
            text = re.sub(r"^he\b", "you", text)
            text = re.sub(r"\bhis\b", "your", text)
            text = text[:1].upper() + text[1:]
            self._senses.addWidget(self._row(AWARE_ICONS.get(kind, "eye"), text,
                                             _ago(ts), now - ts < 600 or sal >= 5))
        for kind, text, sub, _ in body:
            self._senses.addWidget(self._row("bolt", text, sub, False))
        if not items and not body:
            self._senses.addWidget(mklabel("Nothing new. I'll note what changes.",
                                           "senseSub", wrap=True))
        self._clear(self._goals)
        self._goal_head.setText(f"GOALS  ·  {len(goals)} of 5" if goals else "GOALS")
        for text, why, frac, left in goals:
            g = QFrame()
            g.setObjectName("goalCard")
            gl = QVBoxLayout(g)
            k = self._k
            gl.setContentsMargins(round(12 * k), round(10 * k), round(12 * k), round(10 * k))
            gl.setSpacing(round(6 * k))
            gl.addWidget(mklabel(text[:1].upper() + text[1:], "senseText", wrap=True))
            bar = QProgressBar()
            bar.setObjectName("goalBar")
            bar.setTextVisible(False)
            bar.setRange(0, 100)
            bar.setValue(int(frac * 100))
            bar.setFixedHeight(max(2, round(3 * k)))
            gl.addWidget(bar)
            gl.addWidget(mklabel(f"{left} day{'s' if left != 1 else ''} left"
                                 + (f" · {why}" if why else ""), "senseSub", wrap=True))
            self._goals.addWidget(g)
        if not goals:
            self._goals.addWidget(mklabel("No goals right now.", "senseSub", wrap=True))
        self._clear(self._mem)
        for line in mem:
            self._mem.addWidget(mklabel(line, "memLine", wrap=True))
        if not mem:
            self._mem.addWidget(mklabel("Nothing saved yet.", "senseSub", wrap=True))


class VoiceWave(QWidget):
    """v11: fourteen bars beside the mic in the composer. They follow his mic
    level while Aeon listens, the voice while it speaks, and a slow sweep
    while it thinks; at rest they lie flat and nothing repaints."""

    BARS = 14

    def __init__(self):
        super().__init__()
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._h = [0.0] * self.BARS
        self._state = "idle"
        self._col = {"idle": QColor("#c8ff4d")}
        self._rng = random.Random(7)
        self.set_scale(1.0)

    def set_scale(self, k: float):
        self.setFixedSize(round(62 * k), round(26 * k))

    def set_theme(self, t: dict):
        self._col = {"idle": QColor(t["accent"]), "speaking": QColor(t["accent"]),
                     "listening": QColor(t.get("work", t["accent"])),
                     "thinking": QColor(t.get("mind", t["accent"])),
                     "working": QColor(t.get("work", t["accent"]))}
        self.update()

    def tick(self, level: float, state: str):
        tm = time.monotonic()
        tgt = []
        for i in range(self.BARS):
            env = 0.55 + 0.45 * math.sin(math.pi * (i + 0.5) / self.BARS)
            if state == "listening":
                v = 0.08 + env * min(1.0, level * 2.2) * (0.4 + 0.6 * self._rng.random())
            elif state == "speaking":
                v = 0.08 + env * min(1.0, level * 2.0 + 0.15) * self._rng.random()
            elif state == "thinking":
                v = 0.1 + 0.18 * (0.5 + 0.5 * math.sin(tm * 5 + i * 0.7))
            else:
                v = 0.0
            tgt.append(v)
        moved = False
        for i, v in enumerate(tgt):
            nv = self._h[i] + (v - self._h[i]) * 0.5
            if abs(nv - self._h[i]) > 0.003:
                moved = True
            self._h[i] = nv
        if state != self._state:
            self._state, moved = state, True
        if moved and self.isVisible():
            self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        gap = 2.0
        bw = (w - gap * (self.BARS - 1)) / self.BARS
        c = QColor(self._col.get(self._state, self._col["idle"]))
        p.setPen(Qt.NoPen)
        # Soft halo behind the bars that swells with the voice (2026-12-01).
        lv = max(self._h) if self._h else 0.0
        if lv > 0.12:
            halo = QRadialGradient(QPointF(w / 2, h / 2), w * 0.6)
            hc = QColor(c)
            hc.setAlphaF(min(0.35, lv * 0.4))
            halo.setColorAt(0.0, hc)
            hc.setAlphaF(0.0)
            halo.setColorAt(1.0, hc)
            p.fillRect(0, 0, w, h, halo)
        for i, v in enumerate(self._h):
            bh = max(3.0, v * h)
            y0 = (h - bh) / 2
            g = QLinearGradient(0, y0, 0, y0 + bh)
            top, mid = QColor(c), QColor(c)
            top.setAlphaF(0.35)
            mid.setAlphaF(0.95)
            g.setColorAt(0.0, top)
            g.setColorAt(0.5, mid)
            g.setColorAt(1.0, top)
            p.setBrush(g)
            p.drawRoundedRect(QRectF(i * (bw + gap), y0, bw, bh), 1.5, 1.5)


class CtxMeter(QWidget):
    """How full the working brain's session is, against the trim line.

    GOAT has always known this number — it decides when the session gets
    compacted or rotated — but it lived only in the log. On the panel it
    answers the question he actually asks ("is it about to forget?") without
    him having to ask it. One hairline track, one accent fill, no chrome.
    """

    def __init__(self):
        super().__init__()
        self.setFixedHeight(3)
        self._frac = 0.0
        self._track = QColor("#3d3a34")
        self._fill = QColor("#c8622a")

    def set_theme(self, t: dict):
        self._track = QColor(t["faint"])
        self._track.setAlpha(90)
        self._fill = QColor(t["accent"])
        self.update()

    def set_frac(self, frac: float):
        frac = max(0.0, min(1.0, frac))
        if abs(frac - self._frac) > 0.001:
            self._frac = frac
            self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        y = self.height() - 1
        p.setPen(QPen(self._track, 1))
        p.drawLine(0, y, self.width(), y)
        if self._frac > 0:
            p.setPen(QPen(self._fill, 1))
            p.drawLine(0, y, int(self.width() * self._frac), y)


def voice_display(model: str) -> str:
    """A Gemini model id as a person reads it: "gemini-3-flash-preview" ->
    "Gemini 3 Flash", "gemini-3.1-flash-lite" -> "Gemini 3.1 Flash-Lite".
    The raw id is long enough to push the side card's pill off the edge."""
    m = re.match(r"gemini-([\d.]+)-(flash|pro)(-lite)?", model.strip().lower())
    if not m:
        return model.strip()
    return (f"Gemini {m.group(1)} {m.group(2).title()}"
            + ("-Lite" if m.group(3) else ""))


def _step_words(desc: str) -> tuple:
    """A raw tool step as the column reads it: a plain title and a small mono
    detail. "Bash — Find v8 notes" -> ("Find v8 notes", "Bash"),
    "Read — ui_qt.py" -> ("Read ui_qt.py", "Read")."""
    desc = " ".join((desc or "").split())
    head, sep, tail = desc.partition(" — ")
    tool = head.strip()
    if tool.startswith("mcp__"):
        tool = tool.rsplit("__", 1)[-1]
    if tool == "tell_voice":
        return "Told the voice", "Claude → voice"
    if not sep:
        return (tool.replace("_", " ")[:1].upper() + tool.replace("_", " ")[1:]), ""
    tail = tail.strip()
    if " " in tool:                       # not a tool: a sentence with a dash
        return desc, ""
    verbs = {"Read": "Read", "Edit": "Edited", "MultiEdit": "Edited",
             "Write": "Wrote", "NotebookEdit": "Edited", "Grep": "Searched for",
             "Glob": "Looked for", "WebSearch": "Searched the web for",
             "WebFetch": "Read", "Skill": "Used the skill"}
    if tool in verbs:
        return f"{verbs[tool]} {tail}", tool
    return tail[:1].upper() + tail[1:], tool


def _job_title(task: str) -> str:
    """The job as a title: its first sentence, at most ~90 characters."""
    t = " ".join((task or "").split())
    m = re.search(r"(?<=[.!?:])\s|\s[—–-]\s", t)
    if m and m.start() >= 12:
        t = t[:m.start()]
    t = t.rstrip(" .:")
    return t if len(t) <= 90 else t[:88].rstrip() + "…"


class StepRow(QWidget):
    """One beat of Claude's job on the work column's thread: a marker (done
    check, live ring, the voice's dot, a fail cross), a plain title, a mono
    detail and, on the live step only, the thought behind it."""

    def __init__(self, col, title: str, detail: str = "", kind: str = "now"):
        super().__init__()
        self.col = col
        self.kind = kind
        self.first = False
        self.last = True
        lay = self._lay = QVBoxLayout(self)
        lay.setSpacing(1)
        self.title = PageLabel(title)
        self.title.setObjectName("stepTitle")
        self.title.setWordWrap(True)
        self.title.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.title)
        self.detail = QLabel(detail)
        self.detail.setObjectName("stepDetail")
        self.detail.setWordWrap(True)
        self.detail.setVisible(bool(detail))
        lay.addWidget(self.detail)
        self.thought = QLabel("")
        self.thought.setObjectName("stepThought")
        self.thought.setWordWrap(True)
        self.thought.hide()
        lay.addWidget(self.thought)
        self.set_scale(col._k)
        self.set_kind(kind)

    def set_scale(self, k: float):
        self._lay.setContentsMargins(round(30 * k), 0, 0, round(16 * k))

    def set_kind(self, kind: str):
        self.kind = kind
        self.title.setProperty("kind", kind)
        repolish(self.title)
        self.thought.setProperty("kind", kind)
        repolish(self.thought)
        if kind != "now" and not (self.col._t.get("core") and self.thought.text()):
            self.thought.hide()
        self.update()

    def set_thought(self, text: str):
        text = " ".join(text.split())
        if len(text) > 220:
            text = "…" + text[-218:].split(" ", 1)[-1]
        self.thought.setText(text)
        self.thought.setVisible(bool(text) and self.kind == "now")

    def paintEvent(self, _ev):
        t, k = self.col._t, self.col._k
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        x = 9.5 * k
        fm = self.title.fontMetrics()
        my = self.title.geometry().top() + fm.height() / 2
        thread = _qc(t["paper"], 34)
        p.setPen(QPen(thread, 1))
        y0 = my if self.first else 0
        y1 = my if self.last else self.height()
        if y1 > y0:
            p.drawLine(QPointF(x, y0), QPointF(x, y1))
        r = 7.0 * k
        if self.kind == "done":
            ok = QColor(t["ok"])
            p.setPen(Qt.NoPen)
            p.setBrush(_qc(t["ok"], 46))
            p.drawEllipse(QPointF(x, my), r, r)
            pen = QPen(ok, 1.5 * k)
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawPolyline(QPolygonF([QPointF(x - 3.2 * k, my + 0.2 * k),
                                      QPointF(x - 0.9 * k, my + 2.4 * k),
                                      QPointF(x + 3.3 * k, my - 2.3 * k)]))
        elif self.kind == "now":
            w = QColor(t["work"])
            p.setBrush(_qc(t["bg_bot"], 255))
            p.setPen(QPen(w, 1.8 * k))
            p.drawEllipse(QPointF(x, my), r - 0.9 * k, r - 0.9 * k)
        elif self.kind == "voice":
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(t["accent"]))
            p.drawEllipse(QPointF(x, my), 3.6 * k, 3.6 * k)
        elif self.kind == "fail":
            d = QColor(t["danger"])
            p.setBrush(_qc(t["danger"], 40))
            p.setPen(Qt.NoPen)
            p.drawEllipse(QPointF(x, my), r, r)
            pen = QPen(d, 1.5 * k)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            a = 2.6 * k
            p.drawLine(QPointF(x - a, my - a), QPointF(x + a, my + a))
            p.drawLine(QPointF(x - a, my + a), QPointF(x + a, my - a))
        else:                                   # "say": Claude's own words
            p.setPen(Qt.NoPen)
            p.setBrush(_qc(t["work"], 150))
            p.drawEllipse(QPointF(x, my), 2.6 * k, 2.6 * k)


class ClickLabel(QLabel):
    """A label he can press (the brains line opens Claude's column)."""
    clicked = Signal()

    def __init__(self, text: str = ""):
        super().__init__(text)
        self.setCursor(Qt.PointingHandCursor)

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(ev)


TASK_PHASES = ("Understand", "Look", "Do", "Check", "Report")
_LOOK_TOOLS = {"Read", "Grep", "Glob", "WebSearch", "WebFetch", "ToolSearch", "Skill"}
_DO_TOOLS = {"Edit", "MultiEdit", "Write", "NotebookEdit", "computer", "browser", "game"}
_LOOK_WORDS = ("find", "list", "show", "read", "search", "look", "locate", "get",
               "inspect", "count", "print", "view", "query", "fetch", "open the")
_CHECK_WORDS = ("check", "verify", "test", "run tests", "self_check", "preflight",
                "confirm", "validate", "compile", "lint")


def _task_phase(desc: str) -> int:
    """Which phase a raw step belongs to (index into TASK_PHASES):
    reading is Look, changing is Do, testing is Check."""
    desc = " ".join((desc or "").split())
    head, sep, tail = desc.partition(" — ")
    tool = head.strip()
    if tool.startswith("mcp__"):
        tool = tool.rsplit("__", 1)[-1]
    low = tail.lower().strip() if sep else desc.lower()
    if any(w in low for w in _CHECK_WORDS):
        return 3
    if tool in _LOOK_TOOLS:
        return 1
    if tool in _DO_TOOLS:
        return 2
    return 1 if low.startswith(_LOOK_WORDS) else 2


class TaskCard(QFrame):
    """Home's live view of a job (his ask 2026-12-13: "when I give you the
    task, how you do the task, what you do, what are the steps"): his goal,
    the phase strip Understand → Look → Do → Check → Report, the last few
    steps with the live one's thought, a clock. Fed by the same work_* events
    as the work column; on done it folds to one line with the report."""

    SHOW = 5

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setObjectName("taskCard")
        self._t: dict = dict(THEMES["midnight"])
        self._t0 = 0.0
        self._steps: list = []          # (title, detail, phase)
        self._phase = 0
        self._think = ""
        self._say = ""
        self._state = "idle"
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 18, 26, 16)
        lay.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(12)
        self.pill = mklabel("", "taskPill")
        top.addWidget(self.pill)
        self.who = mklabel("", "taskMeta")
        top.addWidget(self.who)
        top.addStretch(1)
        self.count = mklabel("", "taskMeta")
        top.addWidget(self.count)
        self.clock = mklabel("", "taskClock")
        top.addWidget(self.clock)
        lay.addLayout(top)
        self.goal = mklabel("", "taskGoal", wrap=True)
        lay.addWidget(self.goal)
        self.quote = mklabel("", "taskQuote", wrap=True)
        lay.addWidget(self.quote)
        self.phase_row = QWidget()
        pr = QHBoxLayout(self.phase_row)
        pr.setContentsMargins(0, 10, 0, 8)
        pr.setSpacing(6)
        self.chips = []
        for name in TASK_PHASES:
            c = mklabel(name.upper(), "taskPhase")
            c.setAlignment(Qt.AlignCenter)
            pr.addWidget(c, 1)
            self.chips.append(c)
        lay.addWidget(self.phase_row)
        self.rows = []
        for _ in range(self.SHOW):
            r = QLabel("")
            r.setObjectName("taskStep")
            r.setTextFormat(Qt.RichText)
            r.setWordWrap(True)
            r.hide()
            lay.addWidget(r)
            self.rows.append(r)
        self.thought = mklabel("", "taskThought", wrap=True)
        self.thought.hide()
        lay.addWidget(self.thought)
        foot = QHBoxLayout()
        self.fold = mklabel("", "taskMeta")
        foot.addWidget(self.fold)
        foot.addStretch(1)
        log = QPushButton("Full log  ctrl+J  →")
        log.setObjectName("link")
        log.setCursor(Qt.PointingHandCursor)
        log.clicked.connect(lambda: win.toggle_column())
        foot.addWidget(log)
        self.foot = QWidget()
        self.foot.setLayout(foot)
        foot.setContentsMargins(0, 8, 0, 0)
        lay.addWidget(self.foot)
        self._tick = QTimer(self)
        self._tick.setInterval(1000)
        self._tick.timeout.connect(self._clock)
        self.setMaximumWidth(780)
        self.hide()

    # ---- look ----
    def set_theme(self, t: dict):
        self._t = dict(t)
        self._paint()

    def _elapsed(self) -> str:
        if not self._t0:
            return ""
        s = int(time.time() - self._t0)
        return f"{s // 60}:{s % 60:02d}"

    def _clock(self):
        self.clock.setText(self._elapsed())

    def _paint(self):
        t = self._t
        ok = t.get("ok", t["accent"])
        live = self._state == "working"
        for i, c in enumerate(self.chips):
            st = ("done" if i < self._phase or (i == self._phase and not live
                                                 and self._state == "done")
                  else "now" if i == self._phase and live else "")
            c.setText(("✓ " if st == "done" else "") + TASK_PHASES[i].upper())
            c.setProperty("st", st)
            repolish(c)
        shown = self._steps[-self.SHOW:]
        for i, r in enumerate(self.rows):
            if i >= len(shown):
                r.hide()
                continue
            title, detail, _ph = shown[i]
            now = live and i == len(shown) - 1
            mark, col = (("◉", t["accent"]) if now else ("✓", ok))
            ink = t["paper"] if now else t["dim"]
            det = (f'&nbsp;&nbsp;<span style="font-family:{MONO_FONT};'
                   f'color:{t["faint"]};font-size:small">{html.escape(detail)}</span>'
                   if detail else "")
            r.setText(f"<span style='color:{col}'>{mark}</span>&nbsp;&nbsp;"
                      f"<span style='color:{ink}'>{html.escape(title)}</span>{det}")
            r.show()
        older = len(self._steps) - len(shown)
        self.fold.setText(f"{older} earlier step{'s' * (older != 1)} folded"
                          if older > 0 else "")
        self.thought.setVisible(live and bool(self._think))

    # ---- events (same order the work column gets them) ----
    def start(self, task: str, his: str = "", voice: bool = True):
        task = " ".join((task or "").split())
        self._t0 = time.time()
        self._steps, self._phase, self._think, self._say = [], 0, "", ""
        self._state = "working"
        self.pill.setText("●  NOW WORKING")
        self.pill.setProperty("st", "working")
        repolish(self.pill)
        self.who.setText(f"{'voice' if voice else 'you'} → Claude · "
                         f"{time.strftime('%H:%M')}")
        self.goal.setText(_job_title(task))
        self.goal.setToolTip(task[:600])
        q = " ".join((his or "").split())
        if len(q) > 200:
            q = q[:198].rstrip() + "…"
        self.quote.setText(f"“{q}”" if q else "")
        self.quote.setVisible(bool(q))
        for w in (self.phase_row, self.foot):
            w.show()
        self.count.setText("")
        self.clock.setText("0:00")
        self._tick.start()
        self.thought.setText("")
        self._paint()
        self.show()

    def step(self, desc: str):
        if self._state != "working":
            return
        title, detail = _step_words(desc)
        if title == "Told the voice":
            return
        self._steps.append((title, detail, _task_phase(desc)))
        self._phase = max(self._phase, 1, self._steps[-1][2])
        self._think = ""
        self.thought.setText("")
        self.count.setText(f"step {len(self._steps)}")
        self._paint()

    def think(self, piece: str):
        if self._state != "working":
            return
        self._think = (self._think + piece)[-400:]
        txt = " ".join(self._think.split())
        if len(txt) > 180:
            txt = "…" + txt[-178:].split(" ", 1)[-1]
        self.thought.setText(f"“{txt}”")
        self.thought.setVisible(True)

    def text(self, piece: str):
        if self._state == "working":
            self._say = (self._say + piece)[-1500:]

    def _end(self, st: str, line: str):
        self._tick.stop()
        took = self._elapsed()
        self._t0 = 0.0
        self._state = st
        n = len(self._steps)
        head = {"done": "✓  DONE", "failed": "⚠  FAILED", "stopped": "■  STOPPED"}[st]
        self.pill.setText(f"{head} · {took} · {n} STEP{'S' * (n != 1)}"
                          if took else head)
        self.pill.setProperty("st", st)
        repolish(self.pill)
        self.who.setText("")
        self.count.setText("")
        self.clock.setText("")
        for w in (self.phase_row, self.foot, self.thought):
            w.hide()
        for r in self.rows:
            r.hide()
        line = " ".join((line or "").split())
        if len(line) > 240:
            line = line[:238].rstrip() + "…"
        self.quote.setText(line)
        self.quote.setVisible(bool(line))

    def done(self):
        if self._state != "working":
            return
        self._phase = len(TASK_PHASES) - 1
        rep = " ".join(self._say.split())
        first = re.split(r"(?<=[.!?])\s+", rep)[0] if rep else ""
        self._end("done", first)

    def fail(self, reason: str):
        if self._state != "working":
            return
        self._end("stopped" if (reason or "").lower().startswith("stopped")
                  else "failed", reason)


class SlideHost(QWidget):
    """Clips a fixed-width panel while its own width animates: the panel
    stays laid out at full width (anchored left), so a slide costs no
    re-wrapping. Tells the window when the pointer comes and goes."""
    entered = Signal()
    left = Signal()

    def __init__(self):
        super().__init__()
        self.inner = None
        self.full_w = SIDE_W

    def set_inner(self, w: QWidget):
        self.inner = w
        w.setParent(self)
        self._place()

    def set_full(self, w: int):
        self.full_w = max(1, int(w))
        self._place()

    def _place(self):
        if self.inner is not None:
            self.inner.setGeometry(0, 0, self.full_w, self.height())

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._place()

    def enterEvent(self, ev):
        super().enterEvent(ev)
        self.entered.emit()

    def leaveEvent(self, ev):
        super().leaveEvent(ev)
        self.left.emit()


class WorkColumn(QWidget):
    """v8 (design.md, mockups B and D): Claude's work column. It slides in on
    the right while Claude works and leaves a little after it's done, so the
    rest of the time GOAT has the room to itself. Top to bottom: who and how
    long, the job as a title, brain · thinking · context, the hand-off (what
    he said when the voice passed the job over), the job's thread of steps
    with the live thought under the current one, a "needs you" card when
    Claude's report ends in a question, and Stop / Full log.

    It keeps the old Activity card's API (start/step/think/text/add/done/
    fail/files/context/voice/set_*) so the engine's events didn't change."""

    LOG_MAX = 160          # raw ledger lines kept (Full log)
    STEPS_MAX = 120        # thread rows kept

    def __init__(self, win):
        super().__init__()
        self.win = win
        self._t = dict(THEMES["midnight"])
        self._t.setdefault("work", "#f2b36b")
        self._k = 1.0
        self._effort = str(getattr(win, "cfg", {}).get("effort", "") or "")
        self._t0 = 0.0
        self._took = ""
        self._model_name = ""
        self._voice_name = ""
        self._ctx = ""
        self._state = "idle"
        self._cur = None          # the live StepRow
        self._say = None          # rolling narration row for this beat
        self._say_text = ""       # this turn's last narration (the report)
        self._think_text = ""
        self._last_step = ""
        self._log_think = None
        self._log_text = None
        self._flash = 0.0
        self._flash_anim = QVariantAnimation(self)
        self._flash_anim.setStartValue(1.0)
        self._flash_anim.setEndValue(0.0)
        self._flash_anim.setDuration(700)
        self._flash_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._flash_anim.valueChanged.connect(self._on_flash)
        self._tick = QTimer(self)
        self._tick.setInterval(1000)
        self._tick.timeout.connect(self._on_tick)

        outer = self._outer = QVBoxLayout(self)
        outer.setContentsMargins(*WORK_MARGIN)
        outer.setSpacing(0)
        # GoatWindow puts the window's own buttons in this row (mockup B).
        self.ctl_row = QHBoxLayout()
        self.ctl_row.setSpacing(2)
        self.ctl_row.addStretch(1)
        outer.addLayout(self.ctl_row)
        outer.addSpacing(14)

        head = QHBoxLayout()
        head.setSpacing(8)
        self.dot = QLabel("●")
        self.dot.setObjectName("workDot")
        head.addWidget(self.dot)
        self.header = capsify(QLabel("Claude"))
        self.header.setObjectName("workHead")
        head.addWidget(self.header)
        head.addSpacing(6)
        self.state_lbl = QLabel("idle")
        self.state_lbl.setObjectName("workState")
        head.addWidget(self.state_lbl)
        head.addStretch(1)
        self.clock = QLabel("")
        self.clock.setObjectName("workClock")
        head.addWidget(self.clock)
        outer.addLayout(head)
        outer.addSpacing(10)

        self.title = QLabel("No job yet")
        self.title.setObjectName("workTitle")
        self.title.setWordWrap(True)
        outer.addWidget(self.title)
        outer.addSpacing(6)
        self.sub = QLabel("idle")
        self.sub.setObjectName("workmodel")
        self.sub.setWordWrap(True)
        outer.addWidget(self.sub)
        outer.addSpacing(10)
        self.meter = CtxMeter()
        outer.addWidget(self.meter)
        # v12 card: the step in progress, one line, under the bar
        self.now_lbl = ElideLabel("", "workNow")
        self.now_lbl.hide()
        outer.addWidget(self.now_lbl)
        self._card = False
        self._details = False
        outer.addSpacing(16)

        hand = self.handoff = QFrame()
        hand.setObjectName("handoff")
        hl = self._hand_lay = QVBoxLayout(hand)
        hl.setContentsMargins(14, 10, 14, 12)
        hl.setSpacing(6)
        self.hand_head = QLabel("")
        self.hand_head.setObjectName("handHead")
        hl.addWidget(self.hand_head)
        self.hand_quote = QLabel("")
        self.hand_quote.setObjectName("handQuote")
        self.hand_quote.setWordWrap(True)
        self.hand_quote.setTextInteractionFlags(Qt.TextSelectableByMouse)
        hl.addWidget(self.hand_quote)
        hand.hide()
        outer.addWidget(hand)
        # Helpers (2026-12-13): side workers running next to Claude's job,
        # one line each — what it's on and its step right now.
        hb = self.helpers_box = QFrame()
        hb.setObjectName("handoff")
        hbl = self._helpers_lay = QVBoxLayout(hb)
        hbl.setContentsMargins(14, 10, 14, 12)
        hbl.setSpacing(6)
        self.helpers_head = QLabel("Helpers")
        self.helpers_head.setObjectName("handHead")
        hbl.addWidget(self.helpers_head)
        self._helper_lbls: list = []
        self._helpers: list = []
        hb.hide()
        outer.addSpacing(8)
        outer.addWidget(hb)
        outer.addSpacing(18)

        self.pages = QStackedWidget()
        # page 0: the thread of steps
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.viewport().setAutoFillBackground(False)
        host = QWidget()
        host.setAutoFillBackground(False)
        self.col = QVBoxLayout(host)
        self.col.setContentsMargins(0, 0, 10, 0)
        self.col.setSpacing(0)
        self.col.addStretch(1)
        self.scroll.setWidget(host)
        self._pin = BottomFollow(self.scroll)
        self._idle = QLabel(
            "Nothing running. When you give Aeon a job, its steps show up "
            "here live.")
        self._idle.setObjectName("workidle")
        self._idle.setWordWrap(True)
        self.col.insertWidget(0, self._idle)
        self.pages.addWidget(self.scroll)
        # page 1: the full raw ledger (every step, thought and word)
        self.log_scroll = QScrollArea()
        self.log_scroll.setWidgetResizable(True)
        self.log_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.log_scroll.viewport().setAutoFillBackground(False)
        lhost = QWidget()
        lhost.setAutoFillBackground(False)
        self.log = QVBoxLayout(lhost)
        self.log.setContentsMargins(0, 0, 12, 0)
        self.log.setSpacing(5)
        self.log.addStretch(1)
        self.log_scroll.setWidget(lhost)
        self._log_pin = BottomFollow(self.log_scroll)
        self.pages.addWidget(self.log_scroll)
        outer.addWidget(self.pages, 1)

        need = self.need = QFrame()
        need.setObjectName("needCard")
        nl = self._need_lay = QVBoxLayout(need)
        nl.setContentsMargins(16, 12, 16, 14)
        nl.setSpacing(8)
        nl.addWidget(mklabel("Needs you", "needHead"))
        self.need_q = QLabel("")
        self.need_q.setObjectName("needQ")
        self.need_q.setWordWrap(True)
        nl.addWidget(self.need_q)
        nb = QHBoxLayout()
        nb.setSpacing(8)
        self.need_yes = QPushButton("Yes")
        self.need_yes.setObjectName("needYes")
        self.need_no = QPushButton("Not yet")
        self.need_no.setObjectName("needNo")
        for b, said in ((self.need_yes, "Yes."), (self.need_no, "Not yet.")):
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, s=said: self._answer(s))
            nb.addWidget(b)
        nb.addStretch(1)
        nl.addLayout(nb)
        need.hide()
        outer.addSpacing(10)
        outer.addWidget(need)

        foot = QHBoxLayout()
        foot.setSpacing(12)
        foot.setContentsMargins(0, 12, 0, 0)
        self.stop_btn = QPushButton("■  Stop")
        self.stop_btn.setObjectName("stopBtn")
        self.stop_btn.setCursor(Qt.PointingHandCursor)
        self.stop_btn.setToolTip("stop Claude's job")
        self.stop_btn.clicked.connect(self._stop)
        self.stop_btn.hide()
        foot.addWidget(self.stop_btn)
        self.log_link = QPushButton("Full log  →")
        self.log_link.setObjectName("link")
        self.log_link.setCursor(Qt.PointingHandCursor)
        self.log_link.clicked.connect(self._log_click)
        foot.addWidget(self.log_link)
        foot.addStretch(1)
        self.close_link = QPushButton("Hide")
        self.close_link.setObjectName("link")
        self.close_link.setCursor(Qt.PointingHandCursor)
        self.close_link.setToolTip("hide the work column — ctrl+j")
        foot.addWidget(self.close_link)
        outer.addLayout(foot)
        self._paint_state()

    # ---- look ----
    def set_theme(self, t: dict):
        self._t = dict(t)
        self.meter.set_theme(t)
        self.meter._fill = QColor(t.get("work", t["accent"]))
        self.update()
        for r in self._rows():
            r.update()

    def set_scale(self, k: float):
        self._k = k

        def m(box):
            return tuple(max(0, round(v * k)) for v in box)
        self._outer.setContentsMargins(*m((20, 16, 20, 14) if getattr(self, "_card", False)
                                          else WORK_MARGIN))
        self._hand_lay.setContentsMargins(*m((14, 10, 14, 12)))
        self._helpers_lay.setContentsMargins(*m((14, 10, 14, 12)))
        self._need_lay.setContentsMargins(*m((16, 12, 16, 14)))
        for r in self._rows():
            r.set_scale(k)

    def _rows(self) -> list:
        out = []
        for i in range(self.col.count()):
            w = self.col.itemAt(i).widget()
            if isinstance(w, StepRow):
                out.append(w)
        return out

    def flash(self):
        """The hand-off spark landing: the column's edge lights once."""
        self._flash_anim.stop()
        self._flash_anim.start()

    def _on_flash(self, v):
        self._flash = float(v)
        self.update()

    def paintEvent(self, _ev):
        t = self._t
        p = QPainter(self)
        if getattr(self, "_card", False):     # v12 floating glass card
            p.setRenderHint(QPainter.Antialiasing, True)
            r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            rad = 14 * self._k
            p.setPen(QPen(_qc(t["paper"], 26), 1))
            p.setBrush(_qc(t["card"], 236))
            p.drawRoundedRect(r, rad, rad)
            c = QColor(t.get("work", t["accent"]))
            g = QLinearGradient(r.left(), 0, r.right(), 0)
            g.setColorAt(0.0, _qc(c.name(), 0))
            g.setColorAt(0.5, _qc(c.name(), int(90 + 140 * self._flash)))
            g.setColorAt(1.0, _qc(c.name(), 0))
            p.setPen(QPen(g, 1))
            p.drawLine(QPointF(r.left() + rad, r.top()), QPointF(r.right() - rad, r.top()))
            return
        p.fillRect(self.rect(), _qc(t["rail"], 238))
        p.setPen(QPen(_qc(t["paper"], 16), 1))
        p.drawLine(0, 0, 0, self.height())
        if self._flash > 0.0:
            g = QLinearGradient(0, 0, 0, self.height())
            c = QColor(t.get("work", t["accent"]))
            g.setColorAt(0.0, _qc(c.name(), 0))
            g.setColorAt(0.3, _qc(c.name(), int(230 * self._flash)))
            g.setColorAt(1.0, _qc(c.name(), 0))
            p.setPen(QPen(g, 2))
            p.drawLine(1, 0, 1, self.height())
            glow = QLinearGradient(0, 0, 60 * self._k, 0)
            glow.setColorAt(0.0, _qc(c.name(), int(40 * self._flash)))
            glow.setColorAt(1.0, _qc(c.name(), 0))
            p.fillRect(QRectF(0, 0, 60 * self._k, self.height()), glow)

    def _paint_state(self):
        st = self._state
        self.state_lbl.setText({"needs": "needs you"}.get(st, st))
        mood = {"working": "work", "needs": "work", "done": "ok",
                "failed": "bad", "stopped": "bad"}.get(st, "off")
        for w in (self.dot, self.state_lbl):
            w.setProperty("mood", mood)
            repolish(w)
        self.stop_btn.setVisible(st == "working")

    def _set_state(self, st: str):
        self._state = st
        self._paint_state()

    # ---- header lines ----
    def _sub(self, tail: str = "") -> str:
        """brain · thinking depth · context — the depth is on screen at all
        times because at max effort a silent minute is normal and he should
        never have to guess whether that is the setting."""
        name = self._model_name or "idle"
        if name.islower():
            name = name.title()
        bits = [name]
        if self._effort:
            bits.append(f"thinking {self._effort}")
        if self._ctx:
            bits.append(self._ctx)
        if tail:
            bits.append(tail)
        return " · ".join(b for b in bits if b)

    def _refresh_sub(self):
        self.sub.setText(self._sub())

    def set_turn_effort(self, level: str):
        """The auto brain's depth for THIS turn — the sub line shows what is
        really running, not just the dial."""
        if level:
            self._effort = level
            self._refresh_sub()

    def set_effort(self, level: str):
        self._effort = level
        self._refresh_sub()

    def set_model(self, name: str):
        self._model_name = name
        self._refresh_sub()

    def set_brains(self, voice: str, work: str):
        self._voice_name = voice
        if voice and work:
            self._model_name = work
        if self._idle is not None:
            who = voice or "Aeon"
            self._idle.setText(
                f"Nothing running. When you give Aeon a job, {who} hands it "
                "to Claude, and its steps, thinking and notes show up here "
                "live.")
        self._refresh_sub()

    def context(self, used: int, trim: int):
        """Session fill after a step: the hairline under the sub line."""
        frac = used / trim if trim else 0.0
        self.meter.set_frac(frac)
        self._ctx = f"context {round(frac * 100)}%"
        self.meter.setToolTip(f"context {_fmt_tok(used)} · trims at {_fmt_tok(trim)}")
        self._refresh_sub()

    def _on_tick(self):
        if self._t0:
            self.clock.setText(self._elapsed_str())

    def _elapsed_str(self) -> str:
        if not self._t0:
            return ""
        up = int(time.time() - self._t0)
        return f"{up // 60}:{up % 60:02d}"

    def win_busy(self) -> bool:
        return bool(self.win and self.win.goat and self.win.goat.busy)

    # ---- the thread ----
    def _drop_idle(self):
        if self._idle is not None:
            self._idle.hide()
            self._idle.deleteLater()
            self._idle = None

    def _row(self, title: str, detail: str = "", kind: str = "now") -> StepRow:
        self._drop_idle()
        rows = self._rows()
        r = StepRow(self, title, detail, kind)
        r.first = not rows
        if rows:
            rows[-1].last = False
            rows[-1].update()
        self.col.insertWidget(self.col.count() - 1, r)
        while len(rows) + 1 > self.STEPS_MAX:
            old = rows.pop(0)
            for attr in ("_cur", "_say"):
                if getattr(self, attr) is old:
                    setattr(self, attr, None)
            old.setParent(None)
            old.deleteLater()
            if rows:
                rows[0].first = True
                rows[0].update()
        return r

    def _close_cur(self, kind: str = "done"):
        if self._cur is not None:
            self._cur.set_kind(kind)
            self._cur = None
        self._say = None

    def _ledger(self, text: str, name: str) -> QLabel:
        lbl = PageLabel(text)
        lbl.setObjectName(name)
        lbl.setWordWrap(True)
        lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.log.insertWidget(self.log.count() - 1, lbl)
        while self.log.count() - 1 > self.LOG_MAX:
            item = self.log.takeAt(0)
            w = item.widget() if item is not None else None
            if w is None:
                break
            for attr in ("_log_think", "_log_text"):
                if getattr(self, attr) is w:
                    setattr(self, attr, None)
            w.setParent(None)
            w.deleteLater()
        return lbl

    # ---- helpers (side workers, helpers.py) ----
    HELPER_MARK = {"running": "\u25cf", "done": "\u2713", "failed": "\u2715",
                   "stopped": "\u25a0"}

    def set_helpers(self, items: list):
        """Show the running helpers (and the last two that ended)."""
        self._helpers = list(items or [])
        live = [h for h in self._helpers if h.get("state") == "running"]
        ended = [h for h in self._helpers if h.get("state") != "running"][-2:]
        for lbl in self._helper_lbls:
            self._helpers_lay.removeWidget(lbl)
            lbl.deleteLater()
        self._helper_lbls = []
        show = live + ended
        if getattr(self, "_card", False):
            show = live          # the small card keeps to what's running now
        if not show:
            self.helpers_box.hide()
            return
        self.helpers_head.setText(f"Helpers \u00b7 {len(live)} working" if live
                                  else "Helpers")
        for h in show:
            st = h.get("state", "")
            secs = int(h.get("secs") or 0)
            took = f"{secs}s" if secs < 60 else f"{secs // 60}m {secs % 60:02d}s"
            detail = (h.get("step") or "starting") if st == "running" else (
                h.get("report") or st)
            mark = self.HELPER_MARK.get(st, "\u00b7")
            if getattr(self, "_card", False):
                text = f"{mark}  {h.get('task', '')[:48]}  \u00b7  {took}"
            else:
                text = (f"{mark}  {h.get('task', '')[:90]}"
                        f"\n{detail[:90]}  \u00b7  {took}")
            lbl = QLabel(text)
            lbl.setObjectName("handQuote")
            lbl.setTextFormat(Qt.PlainText)
            lbl.setWordWrap(True)
            lbl.setProperty("mood", {"running": "work", "done": "ok"}.get(st, "bad"))
            self._helpers_lay.addWidget(lbl)
            self._helper_lbls.append(lbl)
        self.helpers_box.show()

    def helpers_running(self) -> bool:
        return any(h.get("state") == "running" for h in getattr(self, "_helpers", []))

    def set_card(self, on: bool):
        """v12: the column becomes a small floating card — who, clock, the
        job, a bar, the step in progress, Stop and Details. Details opens
        the step thread inside the card; the window places and sizes it."""
        self._card = on
        self._details = False
        if getattr(self, "_helpers", None) is not None:
            self.set_helpers(self._helpers)      # compact lines in the card
        for i in range(self.ctl_row.count()):
            w = self.ctl_row.itemAt(i).widget()
            if w is not None:
                w.setVisible(not on)
        cap = 0 if on else 16777215
        self.sub.setMaximumHeight(cap)
        self.handoff.setMaximumHeight(cap)
        self.now_lbl.setVisible(on)
        self.pages.setVisible(not on)
        self.close_link.setVisible(not on)
        self.log_link.setText("Details  \u2304" if on else "Full log  \u2192")
        self.set_scale(self._k)
        self.update()

    def _log_click(self):
        if not self._card:
            return self.toggle_log()
        self._details = not self._details
        self.pages.setVisible(self._details)
        self.log_link.setText("Less  \u2303" if self._details else "Details  \u2304")
        if self._details:
            QTimer.singleShot(0, self._pin.snap)
        place = getattr(self.win, "_place_card", None)
        if place:
            place()

    def card_height(self) -> int:
        """The card's natural height (details closed)."""
        lay = self.layout()
        lay.activate()
        h = lay.sizeHint().height()
        # A word-wrapped title is taller than sizeHint says (it guesses the
        # width); ask for the real width or its lines get sliced in half.
        if lay.hasHeightForWidth() and self.width() > 0:
            h = max(h, lay.totalHeightForWidth(self.width()))
        return h

    def toggle_log(self):
        full = self.pages.currentIndex() == 0
        self.pages.setCurrentIndex(1 if full else 0)
        self.log_link.setText("←  Steps" if full else "Full log  →")
        QTimer.singleShot(0, (self._log_pin if full else self._pin).snap)

    # ---- the engine's events ----
    def start(self, model: str, task: str, his: str = ""):
        self._close_cur("done")
        self.need.hide()
        self._model_name = model
        self._ctx = ""
        self._t0 = time.time()
        self._tick.start()
        self.clock.setText("0:00")
        self._last_step = ""
        self._say_text = ""
        self._think_text = ""
        task = " ".join((task or "").split())
        self.title.setText(_job_title(task))
        self.title.setToolTip(task[:600])
        voice = self._voice_name
        who = f"{'voice' if voice else 'you'} → Claude"
        self.hand_head.setText(f"{who}   {time.strftime('%H:%M')}")
        quote = " ".join((his or "").split()) or task
        if len(quote) > 220:
            quote = quote[:218].rstrip() + "…"
        self.hand_quote.setText(f"“{quote}”")
        self.handoff.show()
        self._set_state("working")
        self._refresh_sub()
        self._ledger(f"{who}: {task[:300]}", "worktask")
        self._log_think = self._log_text = None
        self._pin.follow = True
        self._pin.snap()

    def step(self, desc: str):
        self._close_cur("done")
        self._last_step = desc
        self.now_lbl.set_full(" ".join(_step_words(desc)[0].split()))
        title, detail = _step_words(desc)
        kind = "voice" if title == "Told the voice" else "now"
        self._cur = self._row(title, detail, kind)
        if kind == "voice":
            self._cur = None
        self._think_text = ""
        self._ledger("▸ " + desc, "workstep")
        self._log_think = self._log_text = None
        self._pin.snap()

    def think(self, piece: str):
        """Streamed thinking summary: under the live step on the thread, one
        rolling block per thought in the full log."""
        self._think_text = (self._think_text + piece)[-700:]
        if self._cur is not None:
            self._cur.set_thought(self._think_text)
        if self._log_think is None:
            self._log_think = self._ledger("… ", "workthink")
        self._log_think.setText((self._log_think.text() + piece)[-700:])
        self._log_text = None
        self._pin.snap()

    def text(self, piece: str):
        """Claude's own words between steps: a quiet row on the thread (the
        last one of a job is its report to the voice)."""
        if self._say is None:
            self._close_cur("done")
            self._say_text = ""
            self._say = self._row("", "", "say")
        self._say_text = (self._say_text + piece)[-1200:]
        shown = " ".join(self._say_text.split())
        self._say.title.setText(shown if len(shown) <= 260
                                else "…" + shown[-258:].split(" ", 1)[-1])
        if self._log_text is None:
            self._log_text = self._ledger("", "worktext")
        self._log_text.setText((self._log_text.text() + piece)[-1200:])
        self._log_think = None
        self._pin.snap()

    def voice(self, line: str):
        """What the voice told him about the job."""
        self._close_cur("done")
        name = self._voice_name or "voice"
        self._row(" ".join(line.split())[:220], f"{name.split()[0].lower()} → you",
                  "voice")
        self._ledger(f"{name} → you: {line}", "workvoice")
        self._log_think = self._log_text = None
        self._pin.snap()

    def add(self, note: str):
        self._close_cur("done")
        self._row(note, "", "say")
        self._ledger("+ " + note, "workstep")
        self._log_think = self._log_text = None

    def files(self, paths: list):
        for p in paths:
            if p.strip():
                self._close_cur("done")
                self._row(os.path.basename(p.strip()), "file", "done")
                self._ledger("file — " + os.path.basename(p.strip()), "workstep")

    def _question(self) -> str:
        """The report's closing question, if it ends on one."""
        txt = " ".join(self._say_text.split()).strip()
        if not txt.endswith("?"):
            return ""
        parts = re.split(r"(?<=[.!?])\s+", txt)
        return parts[-1] if parts else txt

    def done(self):
        if not self._t0 and self._state in ("stopped", "failed"):
            return      # the cut already said how it ended
        self._close_cur("done")
        self._took = self._elapsed_str()
        self._tick.stop()
        self._t0 = 0.0
        if self._took:
            self.clock.setText(self._took)
        q = self._question()
        if q:
            self.need_q.setText(q)
            self.need.show()
            self._set_state("needs")
        else:
            self._set_state("done")
        self._ledger("✓ done" + (f" · {self._took}" if self._took else ""),
                     "workdone")
        self._log_think = self._log_text = None
        self._pin.snap()

    def fail(self, reason: str):
        self._close_cur("done")
        self._tick.stop()
        self._t0 = 0.0
        self._row(reason, "", "fail")
        stopped = reason.lower().startswith("stopped")
        self._set_state("stopped" if stopped else "failed")
        self._ledger("⚠ " + reason, "workfail")
        self._log_think = self._log_text = None
        self._pin.snap()

    def answered(self):
        """He answered (by voice, the box or a button): the card goes."""
        if self.need.isVisible():
            self.need.hide()
            if self._state == "needs":
                self._set_state("done")

    def needs_you(self) -> bool:
        return self.need.isVisible()

    def _answer(self, said: str):
        self.answered()
        ask = getattr(self.win, "_ask", None)
        if ask is not None:
            ask(said)

    def _stop(self):
        g = getattr(self.win, "goat", None)
        if g is None or not getattr(g, "busy", False) or not getattr(g, "loop", None):
            return
        stop = getattr(g, "_stop_worker", None)
        if stop is None:
            return
        self.stop_btn.setEnabled(False)
        QTimer.singleShot(3000, lambda: self.stop_btn.setEnabled(True))
        asyncio.run_coroutine_threadsafe(stop(), g.loop)


def _system_move(w: QWidget) -> bool:
    """Wayland (2026-11-22 Linux port): a client may not place its own
    window, so a drag is handed to the compositor. True if it took it."""
    if QGuiApplication.platformName() not in ("wayland", "wayland-egl"):
        return False
    h = w.windowHandle()
    return bool(h and h.startSystemMove())


def pin_topmost(w: QWidget):
    """Put a floating window back at the top of the z-order, without focus.

    WindowStaysOnTopHint is set once, at creation. Windows drops a window out
    of the topmost band when another topmost or full-screen app takes it,
    and Qt never puts it back — the bubble then hid behind whatever he opened
    until he minimised it (his report, 2026-09-26).
    """
    if not w.isVisible() or QGuiApplication.platformName() != "windows":
        return
    SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE, SWP_NOOWNERZORDER = 0x1, 0x2, 0x10, 0x200
    ctypes.windll.user32.SetWindowPos(
        ctypes.wintypes.HWND(int(w.winId())), ctypes.wintypes.HWND(-1),  # HWND_TOPMOST
        0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE | SWP_NOOWNERZORDER)


def x11_sticky(w: QWidget, delay_ms: int = 200):
    """Linux (xcb under GNOME): show a floating window on EVERY workspace.

    Qt.Tool windows skip the dock, alt-tab and the overview, and the window
    manager pins them to the workspace they were mapped on. Collapsed to the
    island, a workspace switch then left Aeon with nothing on screen at all
    (his report, 2026-11-27). _NET_WM_DESKTOP = all, sent once it's mapped.
    """
    if (not w.isWindow() or QGuiApplication.platformName() != "xcb"
            or not shutil.which("xdotool")):
        return

    def go():
        if w.isVisible():
            try:
                subprocess.Popen(["xdotool", "set_desktop_for_window", str(int(w.winId())), "-1"],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:  # noqa: BLE001 — cosmetic; never break the window
                pass
    QTimer.singleShot(delay_ms, go)


class Bubble(QWidget):
    """GOAT collapsed to a single dot — the messenger-bubble mode.

    Minimizing a voice assistant to the taskbar hides the one thing that
    matters about it: whether it is listening, thinking, or talking. This keeps
    that visible in sixty-odd pixels — a round, always-on-top widget that sits
    in a corner, breathes with the live state, marks a reply he has not seen,
    and opens the full window again on a click (his order, 2026-09-14).

    Frameless and translucent, because a circle inside a grey square frame is
    not a bubble. Qt.Tool as well, so collapsing never leaves a second taskbar
    button standing next to the window it replaced.
    """

    clicked = Signal()
    moved = Signal()
    relocated = Signal()   # every move, drag included — the message card follows

    # How loudly the ring burns per state. Idle is nearly dark on purpose: the
    # bubble should read as "present, not demanding" until something happens.
    GLOW = {"speaking": 1.0, "thinking": 0.8, "working": 0.8,
            "listening": 0.55, "idle": 0.25, "booting": 0.25}
    BUSY = ("speaking", "thinking", "working", "listening")

    def __init__(self, theme: dict, scale: float = 1.0):
        super().__init__(None, Qt.FramelessWindowHint
                         | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Aeon — click to open, drag to move")
        self._t = dict(theme)
        self._state = "idle"
        self._unread = False
        self._phase = 0.0
        self._press: QPoint | None = None
        self._origin: QPoint | None = None
        self._dragged = False
        self._settling = True      # first show eases the ring awake
        self._beat_timer = QTimer(self)
        self._beat_timer.timeout.connect(self._beat)
        # v8 polish (design.md): the dot wears the presence ring, the same
        # form as Home and the rail, threaded on a short string inside the
        # disc. Never shown as a widget; it only paints into the disc.
        self._pres = Presence()
        self._pres.set_theme(_complete_theme(self._t))
        self._level = 0.0
        self.set_scale(scale)

    # ---- appearance -------------------------------------------------------

    def set_scale(self, scale: float):
        # One dial scales the whole app; the bubble rides it like everything
        # else, with a floor so it can never shrink to an unclickable speck.
        self._d = max(46, int(round(64 * float(scale or 1.0))))
        self.setFixedSize(self._d, self._d)
        self.update()

    def set_theme(self, t: dict):
        self._t = dict(t)
        self._pres.set_theme(_complete_theme(self._t))
        self.update()

    def set_level(self, level: float):
        """Live audio level (his mic / GOAT's voice) — the sphere's swell."""
        self._level = level

    def set_state(self, state: str):
        if state == self._state:
            return
        self._state = state or "idle"
        self._settling = True        # let the ring ease into the new state
        self._sync_beat()
        self.update()

    def set_unread(self, on: bool):
        if bool(on) == self._unread:
            return
        self._unread = bool(on)
        self._sync_beat()
        self.update()

    def _sync_beat(self):
        """Animate only when there is something to animate.

        A timer ticking behind a dot nobody is looking at is pure battery
        burn, and this machine already has a worn battery.
        """
        want = self.isVisible() and (self._state in self.BUSY or self._unread
                                     or self._settling)
        if want and not self._beat_timer.isActive():
            self._beat_timer.start(40)
        elif not want and self._beat_timer.isActive():
            self._beat_timer.stop()
            self._phase = 0.0
            self.update()

    def _beat(self):
        self._phase = (self._phase + 0.045) % 1.0
        moving = self._pres.tick(self._level, self._state,
                                 work=self._state == "working")
        if not moving and self._state not in self.BUSY:
            self._settling = False   # eased home: the clock can stop
            self._sync_beat()
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        t = self._t
        accent = QColor(t.get("accent", "#ffb35e"))
        if t.get("core"):
            # v11: the ring burns in the state's colour, like the sphere.
            accent = QColor({"listening": t.get("work"), "working": t.get("work"),
                             "thinking": t.get("mind")}.get(self._state)
                            or t.get("accent", "#ffb35e"))
        pad = max(4, self._d // 10)
        disc = QRect(pad, pad, self._d - 2 * pad, self._d - 2 * pad)

        glow = self.GLOW.get(self._state, 0.25)
        if self._state in self.BUSY:
            # A slow breath, not a blink — the same register as the string.
            glow *= 0.75 + 0.25 * math.sin(self._phase * 2 * math.pi)

        # Halo: a couple of soft strokes standing in for a shadow, so the
        # bubble keeps an edge on a light desktop as well as a dark one.
        for i, step in enumerate((pad, pad // 2 + 1)):
            ring = QColor(accent)
            ring.setAlpha(int(26 * glow) if i == 0 else int(46 * glow))
            p.setPen(QPen(ring, max(1, self._d // 26)))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(disc.adjusted(-step, -step, step, step))

        g = QLinearGradient(0, disc.top(), 0, disc.bottom())
        g.setColorAt(0.0, QColor(t.get("bg_top", "#1a1713")))
        g.setColorAt(1.0, QColor(t.get("bg_bot", "#14110e")))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawEllipse(disc)

        # The presence ring on its string, clipped to the disc (v8).
        p.save()
        clip = QPainterPath()
        clip.addEllipse(QRectF(disc))
        p.setClipPath(clip)
        p.translate(disc.left(), disc.top())
        self._pres.paint_into(p, disc.width(), disc.height())
        p.restore()

        # A hairline keeper so the disc holds an edge on any wallpaper.
        rim = QColor(accent)
        rim.setAlpha(int(40 + 70 * glow))
        p.setPen(QPen(rim, 1))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QRectF(disc).adjusted(0.5, 0.5, -0.5, -0.5))

        if self._unread:
            # One dot, the accent, ringed in the page colour so it reads
            # against the rim it overlaps.
            r = max(6, self._d // 6)
            spot = QRect(disc.right() - r, disc.top(), r, r)
            # A hairline keeper, not a border: on the light theme a 2px ring
            # in the page colour swallowed the accent and the dot read white.
            p.setPen(QPen(QColor(t.get("bg_bot", "#14110e")),
                          max(1, self._d // 40)))
            p.setBrush(accent)
            p.drawEllipse(spot)

    # ---- drag to move, click to open --------------------------------------

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self._press = ev.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._origin = ev.globalPosition().toPoint()
            self._dragged = False
            ev.accept()

    def mouseMoveEvent(self, ev):
        if self._press is None or not (ev.buttons() & Qt.LeftButton):
            return
        here = ev.globalPosition().toPoint()
        # A click is never perfectly still. Anything under a few pixels is
        # still a click, or the bubble would be impossible to press.
        if (here - self._origin).manhattanLength() > 5:
            self._dragged = True
            if _system_move(self):
                self._press = None     # the compositor owns the drag now
                self.moved.emit()
                ev.accept()
                return
        self.move(here - self._press)
        ev.accept()

    def mouseReleaseEvent(self, ev):
        if ev.button() != Qt.LeftButton or self._press is None:
            return
        self._press = None
        if self._dragged:
            self.clamp_to_screen()
            self.moved.emit()
        else:
            self.clicked.emit()
        ev.accept()

    # ---- placement --------------------------------------------------------

    def clamp_to_screen(self):
        """Keep the bubble reachable — never under the taskbar or off an edge."""
        scr = self.screen() or QApplication.primaryScreen()
        if not scr:
            return
        area = scr.availableGeometry()
        x = min(max(self.x(), area.left()), area.right() - self.width() + 1)
        y = min(max(self.y(), area.top()), area.bottom() - self.height() + 1)
        if (x, y) != (self.x(), self.y()):
            self.move(x, y)

    def place(self, pos):
        """Put the bubble at a remembered point, or in the default corner.

        The remembered point is clamped, not trusted: a position saved on a
        monitor that is no longer plugged in would otherwise strand it.
        """
        if (isinstance(pos, (list, tuple)) and len(pos) == 2
                and all(isinstance(n, (int, float)) for n in pos)):
            self.move(int(pos[0]), int(pos[1]))
        else:
            scr = self.screen() or QApplication.primaryScreen()
            area = scr.availableGeometry()
            inset = max(18, self._d // 3)
            self.move(area.right() - self.width() - inset,
                      area.bottom() - self.height() - inset)
        self.clamp_to_screen()

    def moveEvent(self, ev):
        super().moveEvent(ev)
        self.relocated.emit()

    def showEvent(self, ev):
        super().showEvent(ev)
        self._sync_beat()

    def hideEvent(self, ev):
        super().hideEvent(ev)
        self._beat_timer.stop()


class Island(QWidget):
    """v11 collapsed form (his order 2026-11-23: "more usable shrinking than a
    bubble, at the top of my desktop"): Aeon folds into a capsule pinned to
    the top centre of the screen, and the capsule is the conversation.

      rest       a slim pill: the mini sphere and a word (here, asleep…)
      listening  the pill widens; his voice runs through a wave in it
      caption    Aeon speaking: the pill grows a live caption under it. The
                 sentence stands dim ahead of the voice and each word lights
                 as it is said, the newest in Aeon's own colour; older lines
                 roll up and away. It holds a few seconds after the voice.
      working    Claude's job in one line: what it is doing, and for how long
      hover      a quick row drops in: mic, a box to type to Aeon, open

    One top-level window of fixed size; the capsule is painted inside it and
    the window's mask follows the capsule, so the clear area around it never
    catches a click. Bubble's API (clicked, set_state, place…) so GoatWindow
    drives either one."""

    clicked = Signal()
    moved = Signal()
    relocated = Signal()

    HOLD_MS = 8000           # the caption stays this long after the voice
    SIZES = ("dot", "pill", "card")
    ACTIONS = [["Pause music", "pause the music"], ["Weather", "what's the weather now"],
               ["Clipboard", "read my clipboard"], ["Status", "how are your systems"]]
    DONE_MS = 4500           # "done" lingers on the pill after a job

    def __init__(self, theme: dict, scale: float = 1.0, win=None):
        super().__init__(None, Qt.FramelessWindowHint
                         | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("")
        self.win = win
        self._t = _complete_theme(dict(theme))
        self._state = "idle"
        self._level = 0.0
        self._unread = False
        self._press = None              # Bubble API (the keeper reads it)
        self._hover = False
        self._spoken, self._ahead = "", ""
        self._cap_until = 0.0           # caption visible until (monotonic)
        self._job, self._step, self._job_t0 = "", "", 0.0
        self._done_until = 0.0
        self._kicker, self._tone = "", ""   # a note's head word and colour
        self._off = 0.0                      # ticker scroll (px)
        self._heard = ""                     # his words, live, while he talks
        self._note_t0 = 0.0
        self._cw, self._ch = 0.0, 0.0   # capsule size now (eased)
        # three sizes (his order 2026-12-01): dot · pill · card; wheel or
        # right-click on the island switches, the choice is remembered
        sz = (win.cfg.get("island_size") if win is not None
              and isinstance(getattr(win, "cfg", None), dict) else None)
        self._size = sz if sz in self.SIZES else "pill"
        self._last = ""                      # Aeon's last line, for the card
        self._wave = [0.0] * 9
        self._rng = random.Random(3)
        self._pres = Presence(compact=True)
        self._pres.set_theme(self._t)
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._frame)
        # the quick row (hover): mic · type to Aeon · open
        self.mic = QPushButton("", self)
        self.mic.setObjectName("islandBtn")
        self.mic.setToolTip("microphone — mute / unmute")
        self.mic.clicked.connect(lambda: self.win and self.win.toggle_mic())
        self.box = QLineEdit(self)
        self.box.setObjectName("islandBox")
        self.box.setPlaceholderText("Type to Aeon…")
        self.box.returnPressed.connect(self._send)
        self.opn = QPushButton("", self)
        self.opn.setObjectName("islandBtn")
        self.opn.setToolTip("open Aeon — ctrl+b")
        self.opn.clicked.connect(self.clicked.emit)
        for w in (self.mic, self.box, self.opn):
            w.hide()
        # quick actions (his order 2026-12-01): one-touch requests on the
        # hover row; cfg "island_actions" = [[label, words to Aeon], …]
        acts = (win.cfg.get("island_actions") if win is not None
                and isinstance(getattr(win, "cfg", None), dict) else None)
        if not isinstance(acts, list) or not acts:
            acts = self.ACTIONS
        self.acts = []
        for a in acts[:5]:
            try:
                label, said = str(a[0]), str(a[1])
            except Exception:  # noqa: BLE001 — a bad entry is skipped
                continue
            b = QPushButton(label, self)
            b.setObjectName("islandChip")
            b.setToolTip(said)
            b.clicked.connect(lambda _=False, w=said: self._quick(w))
            b.hide()
            self.acts.append(b)
        self.set_scale(scale)

    # ---- Bubble API --------------------------------------------------------
    def set_scale(self, scale: float):
        k = self._k = max(0.8, float(scale or 1.0))
        self._fit()
        self._font = QFont()
        self._font.setFamilies([f.strip(" '") for f in VOICE_FONT.split(",")])
        self._font.setPixelSize(round(13.5 * k))
        self._mono = QFont()
        self._mono.setFamilies([f.strip(" '") for f in MONO_FONT.split(",")])
        self._mono.setPixelSize(round(11.5 * k))
        icons = QFont()
        icons.setFamilies([f.strip(" '") for f in ICON_FONT.split(",")])
        icons.setPixelSize(round(16 * k))
        for b, key in ((self.mic, "mic"), (self.opn, "open")):
            b.setText(IC.get(key, ""))
            b.setFont(icons)
            b.setFixedSize(round(30 * k), round(30 * k))
        self.box.setFixedHeight(round(30 * k))
        self._restyle()
        if self.isVisible():
            self.place(None)
        self._kick()

    def set_theme(self, t: dict):
        self._t = _complete_theme(dict(t))
        self._pres.set_theme(self._t)
        self._restyle()
        self.update()

    def _restyle(self):
        t, k = self._t, self._k
        self.setStyleSheet(
            f"QPushButton#islandBtn {{ color: {t['dim']}; background: {rgba(t['paper'], 10)};"
            f" border: 1px solid {rgba(t['paper'], 22)}; border-radius: {round(15 * k)}px; }}"
            f"QPushButton#islandBtn:hover {{ color: {t['paper']}; border: 1px solid {rgba(t['accent'], 140)}; }}"
            f"QPushButton#islandBtn[hot=\"true\"] {{ color: {t.get('work', t['accent'])}; }}"
            f"QLineEdit#islandBox {{ color: {t['paper']}; background: {rgba(t['paper'], 8)};"
            f" border: 1px solid {rgba(t['paper'], 22)}; border-radius: {round(15 * k)}px;"
            f" padding: 0 {round(12 * k)}px; font-size: {round(13.5 * k)}px;"
            f" selection-background-color: {rgba(t['accent'], 90)}; }}"
            f"QPushButton#islandChip {{ color: {t['dim']}; background: {rgba(t['paper'], 8)};"
            f" border: 1px solid {rgba(t['paper'], 20)}; border-radius: {round(12 * k)}px;"
            f" padding: 0 {round(10 * k)}px; font-size: {round(12 * k)}px; }}"
            f"QPushButton#islandChip:hover {{ color: {t['paper']}; border: 1px solid {rgba(t['accent'], 140)}; }}"
            f"QLineEdit#islandBox:focus {{ border: 1px solid {rgba(t['accent'], 150)}; }}")

    def set_level(self, level: float):
        self._level = max(0.0, float(level or 0.0))

    def set_state(self, state: str):
        state = state or "idle"
        if state != self._state:
            self._state = state
            self._kick()
        muted = bool(self.win and self.win.goat and self.win.goat.mic_muted)
        if self.mic.property("hot") != ("false" if muted else "true"):
            self.mic.setProperty("hot", "false" if muted else "true")
            self.mic.setText(IC.get("mute" if muted else "mic", ""))
            repolish(self.mic)

    def set_unread(self, on: bool):
        if bool(on) != self._unread:
            self._unread = bool(on)
            self.update()

    def place(self, _pos=None):
        """Top centre of the screen the main window was on, just under the
        desktop's own top bar (availableGeometry leaves the bar out)."""
        scr = ((self.win.screen() if self.win is not None else None)
               or QApplication.primaryScreen())
        area = scr.availableGeometry()
        x = area.left() + (area.width() - self.width()) // 2
        y = area.top() + round(4 * self._k)
        if (x, y) != (self.x(), self.y()):
            self.move(x, y)

    def clamp_to_screen(self):
        self.place(None)

    # ---- what it shows -----------------------------------------------------
    def show_caption(self, spoken: str, ahead: str = ""):
        spoken = " ".join((spoken or "").split())
        ahead = " ".join((ahead or "").split())
        if not spoken:
            return
        if getattr(self, "_heard_final", False):
            self._heard, self._heard_final = "", False   # answered: the reply's turn
        if (spoken, ahead) != (self._spoken, self._ahead):
            if self._kicker or not spoken.startswith(self._spoken.split(" ")[0] if self._spoken else ""):
                self._off = 0.0                    # a new line starts at its head
            self._spoken, self._ahead = spoken, ahead
            self._last = (spoken + " " + ahead).strip()
            self._kicker, self._tone = "", ""      # the voice, not a note
            self._cap_until = time.monotonic() + self.HOLD_MS / 1000
            self._unread = True
            self._kick()

    def set_hearing(self, text: str):
        """His words as the ear hears them, word by word ('' clears)."""
        text = " ".join((text or "").split())
        self._heard_final = False
        if text != self._heard:
            if not text or not self._heard:
                self._off = 0.0
            self._heard = text
            self._kick()

    def show_heard(self, text: str, hold_ms: int = 3500):
        """His finished line as the ear finally wrote it (his Georgian in
        Georgian letters), held a moment; the voice's first caption or the
        hold ends it. Folded, this was never shown: only the live ticker."""
        text = " ".join((text or "").split())
        if not text:
            return
        self._off = 0.0
        self._heard, self._heard_final = text, True
        self._kick()
        QTimer.singleShot(hold_ms, lambda t=text: (
            self._heard == t and getattr(self, "_heard_final", False)
            and self.set_hearing("")))

    def new_turn(self):
        self._heard_final = False
        self._heard = ""
        self._spoken, self._ahead, self._cap_until = "", "", 0.0
        self._kicker, self._tone = "", ""
        self._kick()

    def notify(self, text: str, kicker: str = "Aeon", tone: str = "accent"):
        """A note Aeon sends on its own (a job done, a watcher, a thought):
        the island drops it as a caption, all lit, under its kicker."""
        text = " ".join((text or "").split())
        if not text:
            return
        self._spoken, self._ahead = text, ""
        self._kicker, self._tone = (kicker or "Aeon"), tone
        self._note_t0, self._off = time.monotonic(), 0.0
        self._cap_until = time.monotonic() + (self.HOLD_MS + 2000) / 1000
        self._unread = True
        self._kick()

    def work_start(self, title: str):
        self._job, self._step, self._job_t0 = title.strip(), "", time.monotonic()
        self._done_until = 0.0
        self._kick()

    def work_step(self, text: str):
        self._step = " ".join((text or "").split())
        self._kick()

    def work_end(self, failed: str = ""):
        if self._job_t0:
            self._step = ("failed · " + failed[:60]) if failed else "done"
            self._done_until = time.monotonic() + self.DONE_MS / 1000
        self._job_t0 = 0.0
        self._kick()

    # ---- form & motion -----------------------------------------------------
    def _form(self) -> str:
        now = time.monotonic()
        if self._hover or self.box.hasFocus() or self.box.text():
            return "hover"
        if self._heard:
            return "hearing"
        if self._spoken and (self._ahead or now < self._cap_until):
            return "caption"
        if self._job_t0 or now < self._done_until:
            return "working"
        if self._state == "listening":
            return "listening"
        return "rest"

    def _caption_row(self) -> tuple:
        """The caption as ONE line of words: ([(x, word, kind)], width,
        focus x). kind = said / now / ahead; focus is the right edge of the
        word being said (the end of a note). The row runs through the
        island like a ticker, so the island never grows a second line
        (his ask 2026-11-23: the two-line caption covered the screen)."""
        fm = QFontMetricsF(self._font)
        said = self._spoken.split()
        ahead = self._ahead.split()
        if self._heard:
            # his own words: the newest one lit in the colour of listening
            said, ahead = self._heard.split(), []
            words = [(w, "said") for w in said[:-1]] + ([(said[-1], "you")] if said else [])
        elif self._kicker or not ahead:
            words = [(w, "said") for w in said]        # a note, or all said
        else:
            words = ([(w, "said") for w in said[:-1]] + [(said[-1], "now")]
                     if said else []) + [(w, "ahead") for w in ahead]
        sp = fm.horizontalAdvance(" ")
        row, x, focus = [], 0.0, 0.0
        for w, kind in words:
            ww = fm.horizontalAdvance(w)
            row.append((x, w, kind))
            x += ww
            if kind in ("now", "said", "you"):
                focus = x
            x += sp
        return row, max(0.0, x - sp), focus

    def _caption_area(self) -> tuple:
        """Left x (from the capsule's left) and width of the ticker."""
        k = self._k
        lead = 46 * k
        head = "you" if self._heard else self._kicker
        if head:
            lead += QFontMetricsF(self._mono).horizontalAdvance(head) + 12 * k
        return lead, max(40 * k, self._cw - lead - 18 * k)

    def _target(self) -> tuple:
        k = self._k
        f = self._form()
        if f == "hover":
            return 460 * k, (122 if getattr(self, "acts", None) else 86) * k
        size = getattr(self, "_size", "pill")
        if size == "dot":
            return 40 * k, 40 * k
        if size == "card" and f not in ("caption", "hearing"):
            return 440 * k, 72 * k
        if f in ("caption", "hearing"):
            _row, total, _f = self._caption_row()
            lead, _a = self._caption_area()
            return max(260 * k, min(520 * k, lead + total + 20 * k)), 40 * k
        if f == "working":
            return 440 * k, 40 * k
        if f == "listening":
            return 236 * k, 40 * k
        return 176 * k, 40 * k

    def _kick(self):
        if self.isVisible() and not self._timer.isActive():
            self._timer.start()

    def _capsule(self) -> QRectF:
        x = (self.width() - self._cw) / 2
        return QRectF(x, 2.0, self._cw, self._ch)

    def _fit(self):
        """The window IS the capsule (+2 px for the rim): it resizes with it
        and stays centred, so nothing around it ever catches a click. No
        setMask: on X11 at a fractional scale (his 125%) Qt mis-scales the
        shape and the island went nearly invisible while still clickable."""
        w = max(8, int(math.ceil(self._cw)) + 4)
        h = max(8, int(math.ceil(self._ch)) + 4)
        if (w, h) != (self.width(), self.height()):
            self.setFixedSize(w, h)
            if self.isVisible():
                self.place(None)

    def _frame(self):
        tw, th = self._target()
        moving = abs(tw - self._cw) > 0.6 or abs(th - self._ch) > 0.6
        if moving:
            self._cw += (tw - self._cw) * 0.24
            self._ch += (th - self._ch) * 0.24
        else:
            self._cw, self._ch = tw, th
        if self._form() in ("caption", "hearing"):
            _row, total, focus = self._caption_row()
            _lead, area = self._caption_area()
            if self._kicker and not self._heard:
                # a note that doesn't fit reads itself through, then rests
                run = max(0.0, time.monotonic() - self._note_t0 - 1.4) * 46 * self._k
                want = min(max(0.0, total - area), run)
            else:
                want = max(0.0, min(focus - area * 0.72, total - area))
            if abs(want - self._off) > 0.3:
                self._off += (want - self._off) * (0.18 if want > self._off else 0.35)
                moving = True
        else:
            self._off = 0.0
        alive = self._pres.tick(self._level, self._state,
                                work=bool(self._job_t0))
        st = self._state
        for i in range(len(self._wave)):
            v = 0.0
            if st == "listening":
                v = 0.15 + min(1.0, self._level * 1.6) * (0.3 + 0.7 * self._rng.random())
            elif st == "speaking":
                v = 0.12 + min(1.0, self._level * 1.4 + 0.1) * self._rng.random()
            self._wave[i] += (v - self._wave[i]) * 0.45
        self._fit()
        self._layout_row()
        self.update()
        f = self._form()
        busy = (moving or alive or f in ("caption", "hearing", "working", "listening")
                or st in ("speaking", "thinking", "listening"))
        if not busy:
            self._timer.stop()

    def _layout_row(self):
        k = self._k
        acts = getattr(self, "acts", [])
        show = self._form() == "hover" and self._ch > (106 if acts else 70) * k
        if show:
            r = self._capsule()
            y = int(r.top() + 46 * k)
            ax = int(r.left() + 12 * k)
            for b in acts:
                b.setFixedHeight(round(26 * k))
                b.adjustSize()
                b.move(ax, int(y + 36 * k))
                ax += b.width() + round(6 * k)
            x0 = int(r.left() + 12 * k)
            x1 = int(r.right() - 12 * k)
            self.mic.move(x0, y)
            self.opn.move(x1 - self.opn.width(), y)
            self.box.move(x0 + self.mic.width() + round(8 * k), y)
            self.box.setFixedWidth(max(60, x1 - self.opn.width() - round(8 * k)
                                       - (x0 + self.mic.width() + round(8 * k))))
        for w in (self.mic, self.box, self.opn, *acts):
            if w.isVisible() != show:
                w.setVisible(show)

    # ---- paint -------------------------------------------------------------
    def _accent(self) -> QColor:
        t, st = self._t, self._state
        if self._job_t0 and st not in ("speaking",):
            return QColor(t.get("work", t["accent"]))
        return QColor({"listening": t.get("work"), "thinking": t.get("mind"),
                       "working": t.get("work")}.get(st) or t["accent"])

    def paintEvent(self, _ev):
        if self._cw < 2:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        t, k = self._t, self._k
        r = self._capsule()
        rad = min(r.height() / 2, 22 * k)
        acc = self._accent()
        # the capsule: near-black glass, a lit rim in the state's colour
        g = QLinearGradient(0, r.top(), 0, r.bottom())
        g.setColorAt(0.0, _qc(_hex_mix(t["bg_top"], t["paper"], 0.06), 246))
        g.setColorAt(1.0, _qc(t["bg_bot"], 246))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawRoundedRect(r, rad, rad)
        rim = QColor(acc)
        busy = self._state in ("speaking", "thinking", "listening") or self._job_t0
        if self._state == "thinking":   # processing: the rim breathes
            rim.setAlphaF(0.35 + 0.35 * (0.5 + 0.5 * math.sin(time.monotonic() * 4.2)))
        else:
            rim.setAlphaF(0.55 if busy else 0.22)
        p.setPen(QPen(rim, 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), rad, rad)
        # the mini sphere, left
        d = 30 * k
        sx, sy = r.left() + 7 * k, r.top() + (40 * k - d) / 2
        p.save()
        p.translate(sx, sy)
        self._pres.paint_into(p, d, d)
        p.restore()
        # the head line
        form = self._form()
        size = getattr(self, "_size", "pill")
        if size == "dot" and form != "hover":
            if self._unread or self._job_t0:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(t.get("work", t["accent"]) if self._job_t0 else t["accent"]))
                p.drawEllipse(QPointF(r.right() - 6 * k, r.top() + 6 * k), 3.5 * k, 3.5 * k)
            return
        card = size == "card" and form not in ("caption", "hearing", "hover")
        x = sx + d + 9 * k
        mid = r.top() + 20 * k
        right = r.right() - 16 * k
        p.setFont(self._mono)
        fm = QFontMetricsF(self._mono)
        word, info = self._head(form)
        p.setPen(QColor(t.get("work", t["accent"]) if form == "hearing"
                        else t["paper"] if form != "rest" else t["dim"]))
        p.drawText(QPointF(x, mid + fm.ascent() / 2 - 1), word)
        if info:
            p.setPen(QColor(t["faint"]))
            iw = fm.horizontalAdvance(info)
            p.drawText(QPointF(right - iw, mid + fm.ascent() / 2 - 1), info)
            right -= iw + 12 * k
        wx = x + fm.horizontalAdvance(word) + 14 * k
        if card:
            # the card's second line: Claude's step at work, else Aeon's last words
            line = self._step if form == "working" and self._step else self._last
            if form == "working" and not line:
                line = "working…"
            p.setFont(self._font)
            cfm = QFontMetricsF(self._font)
            lx = r.left() + 16 * k
            txt = cfm.elidedText(line or "Scroll or right-click to change size",
                                 Qt.ElideRight, max(0.0, r.right() - 16 * k - lx))
            p.setPen(QColor(t["paper"] if line else t["faint"]))
            p.drawText(QPointF(lx, r.top() + 54 * k + cfm.ascent() / 2 - 2), txt)
            p.setFont(self._mono)
        if form == "working" and self._step and not card:
            step = fm.elidedText(self._step, Qt.ElideRight, max(0.0, right - wx))
            p.setPen(QColor(t["dim"]))
            p.drawText(QPointF(wx, mid + fm.ascent() / 2 - 1), step)
        elif (form not in ("caption", "hearing") and self._state in ("listening", "speaking")
              and right - wx > 50 * k):
            # the voice, drawn: nine bars at the right end
            bw, gap = 3 * k, 3 * k
            bx = right - len(self._wave) * (bw + gap)
            p.setPen(Qt.NoPen)
            c = QColor(acc)
            c.setAlphaF(0.85)
            p.setBrush(c)
            for i, v in enumerate(self._wave):
                bh = max(3 * k, v * 18 * k)
                p.drawRoundedRect(QRectF(bx + i * (bw + gap), mid - bh / 2, bw, bh), 1.5, 1.5)
        if form == "working" and self._job_t0:
            # Claude at work: a light runs along the island's lower edge
            ph = (time.monotonic() * 0.55) % 1.0
            span = r.width() * 0.28
            x0 = r.left() + rad + (r.width() - 2 * rad) * ph - span / 2
            lg = QLinearGradient(x0, 0, x0 + span, 0)
            wc = QColor(t.get("work", t["accent"]))
            lg.setColorAt(0.0, _qc(wc.name(), 0))
            lg.setColorAt(0.5, _qc(wc.name(), 210))
            lg.setColorAt(1.0, _qc(wc.name(), 0))
            p.save()
            p.setClipRect(QRectF(r.left() + rad * 0.6, r.top(), r.width() - rad * 1.2, r.height()))
            p.setPen(QPen(QBrush(lg), 1.6 * k))
            p.drawLine(QPointF(x0, r.bottom() - 0.8), QPointF(x0 + span, r.bottom() - 0.8))
            p.restore()
        if form == "caption" and self._kicker and self._tone in ("danger", "work"):
            p.setPen(QPen(_qc(t.get(self._tone, t["accent"]), 150), 1.0))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), rad, rad)
        if self._unread and form == "rest":
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(t["accent"]))
            p.drawEllipse(QPointF(r.right() - 14 * k, mid), 3.5 * k, 3.5 * k)
        # the live caption: one line running through the island, words
        # lighting as they are said; edges fade into the glass
        if form in ("caption", "hearing"):
            p.setFont(self._font)
            cfm = QFontMetricsF(self._font)
            lead, area = self._caption_area()
            x0 = r.left() + lead
            base = mid + cfm.ascent() / 2 - 1.5 * k
            clip = QRectF(x0, r.top() + 4 * k, area, r.height() - 8 * k)
            p.save()
            p.setClipRect(clip)
            row, total, _f = self._caption_row()
            fade = 26 * k
            fade_l = self._off > 1
            fade_r = total - self._off > area + 1
            fmw = cfm.horizontalAdvance
            for wx_, w, kind in row:
                px = x0 + wx_ - self._off
                ww = fmw(w)
                if px > clip.right() or px + ww < clip.left():
                    continue
                col = (QColor(t["accent"]) if kind == "now"
                       else QColor(t.get("work", t["accent"])) if kind == "you"
                       else _qc(t["paper"], 64) if kind == "ahead"
                       else QColor(t["paper"]))
                # words thin out as they reach an edge the line runs past
                c = px + ww / 2
                a = 1.0
                if fade_l:
                    a = min(a, max(0.0, (c - clip.left()) / fade))
                if fade_r:
                    a = min(a, max(0.0, (clip.right() - c) / fade))
                col.setAlphaF(col.alphaF() * min(1.0, a))
                p.setPen(col)
                p.drawText(QPointF(px, base), w)
            p.restore()

    def _head(self, form: str) -> tuple:
        st = self._state
        if form == "working":
            el = int(time.monotonic() - self._job_t0) if self._job_t0 else 0
            return ("Claude", f"{el // 60}:{el % 60:02d}" if self._job_t0 else "")
        if form == "caption":
            return (self._kicker, "")
        if form == "hearing":
            return ("you", "")
        if form == "hover":
            return ("Aeon", f"{getattr(self, '_size', 'pill')} · scroll to resize")
        muted = bool(self.win and self.win.goat and self.win.goat.mic_muted)
        if muted:
            return ("mic muted", "")
        return ({"listening": "listening", "thinking": "thinking",
                 "speaking": "speaking", "asleep": "asleep",
                 "booting": "waking"}.get(st, "Aeon"), "")

    # ---- input -------------------------------------------------------------
    def _quick(self, words: str):
        if self.win is not None and self.win.on_submit:
            self.win.on_submit(words)
        self._kick()

    def _send(self):
        text = self.box.text().strip()
        if text and self.win is not None and self.win.on_submit:
            self.win.on_submit(text)
        self.box.clear()
        self.box.clearFocus()
        self._kick()

    def enterEvent(self, ev):
        self._hover = True
        self._kick()
        super().enterEvent(ev)

    def leaveEvent(self, ev):
        self._hover = False
        self._kick()
        super().leaveEvent(ev)

    def set_size(self, size: str):
        if size not in self.SIZES or size == getattr(self, "_size", "pill"):
            return
        self._size = size
        if self.win is not None and isinstance(getattr(self.win, "cfg", None), dict):
            self.win.cfg["island_size"] = size
            try:
                save_ui_config(self.win.cfg)
            except Exception:  # noqa: BLE001 — a lost preference never breaks the island
                pass
        self._kick()

    def step_size(self, d: int):
        i = self.SIZES.index(getattr(self, "_size", "pill"))
        self.set_size(self.SIZES[max(0, min(len(self.SIZES) - 1, i + d))])

    def wheelEvent(self, ev):
        dy = ev.angleDelta().y()
        if dy:
            self.step_size(1 if dy > 0 else -1)
        ev.accept()

    def mousePressEvent(self, ev):
        if ev.button() in (Qt.LeftButton, Qt.RightButton):
            ev.accept()

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.RightButton:
            i = self.SIZES.index(getattr(self, "_size", "pill"))
            self.set_size(self.SIZES[(i + 1) % len(self.SIZES)])
        elif ev.button() == Qt.LeftButton and self._capsule().contains(ev.position()):
            self._unread = False
            self.clicked.emit()
        ev.accept()

    def showEvent(self, ev):
        super().showEvent(ev)
        self._cw, self._ch = 40 * self._k, 40 * self._k   # grows out of a dot
        self._fit()
        self.place(None)
        self._kick()

    def hideEvent(self, ev):
        super().hideEvent(ev)
        self._timer.stop()
        self._hover = False


class MessagePop(QWidget):
    """What GOAT is saying, popped out beside the collapsed dot — the way a
    Messenger chat head shows the incoming message (his order, 2026-09-25).

    The dot alone only says "a reply arrived"; this says what it was, without
    opening the window. It follows the voice word for word (fed from
    update_spoken), fades out a few seconds after the last word, and a click
    opens GOAT. It never takes focus — it must not steal the caret from
    whatever he is typing in.

    v7 (his ask 2026-09-30): no card — just the words, floating beside the
    sphere like subtitles: light type with a soft dark shadow so it reads on
    a bright wallpaper as well as a dark one.
    """

    clicked = Signal()

    HOLD_MS = 9000      # how long the last words stay up after the voice stops
    TAIL = 240          # longest stretch shown; older words scroll off the top

    def __init__(self, theme: dict, scale: float = 1.0):
        super().__init__(None, Qt.FramelessWindowHint
                         | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("click to open Aeon — right-click to dismiss")
        self._t = dict(theme)
        self._anchor = QRect()
        self.label = QLabel(self)
        self.label.setWordWrap(True)
        self.label.setTextFormat(Qt.PlainText)
        self.label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        # The label only measures and wraps; the words are painted by
        # paintEvent with a subtitle halo (a blur shadow alone vanished on a
        # white wallpaper).
        self._ink = QColor("#f4f7fb")
        self._fade = QTimer(self)
        self._fade.setSingleShot(True)
        self._fade.timeout.connect(self.hide)
        self.set_scale(scale)

    def set_scale(self, scale: float):
        s = max(0.8, float(scale or 1.0))
        self._w = int(round(300 * s))
        self._pad = int(round(14 * s))
        f = self.label.font()
        f.setFamilies(["Segoe UI Variable Text", "Segoe UI"])
        f.setPixelSize(max(13, int(round(16 * s))))
        f.setWeight(QFont.DemiBold)
        self.label.setFont(f)
        self._halo = max(1.5, 2.0 * s)
        self._restyle()
        self._relayout()

    def set_theme(self, t: dict):
        self._t = dict(t)
        self._restyle()
        self.update()

    def _restyle(self):
        # Subtitles are light on any room: a dark-ink theme's paper colour
        # would vanish into the shadow that keeps it readable.
        paper = QColor(self._t.get("paper", "#f4ede0"))
        self._ink = QColor(paper.name() if paper.lightness() > 150 else "#f4f7fb")
        self.label.setStyleSheet("color: transparent; background: transparent;")

    def show_text(self, text: str, anchor: QRect):
        text = " ".join((text or "").split())
        if not text:
            return
        if len(text) > self.TAIL:
            cut = text[-self.TAIL:]
            text = "…" + cut[cut.find(" ") + 1:] if " " in cut else "…" + cut
        self._anchor = QRect(anchor)
        if text != self.label.text():
            self.label.setText(text)
        self._relayout()
        if not self.isVisible():
            self.show()
        self.raise_()
        pin_topmost(self)
        self._fade.start(self.HOLD_MS)

    def follow(self, anchor: QRect):
        """The dot moved — keep the card glued to it."""
        self._anchor = QRect(anchor)
        if self.isVisible():
            self._relayout()

    def _relayout(self):
        a = self._anchor
        scr = ((QApplication.screenAt(a.center()) if not a.isNull() else None)
               or QApplication.primaryScreen())
        area = scr.availableGeometry()
        # Open toward the middle of the screen, like a chat head does — a dot
        # parked on the right edge talks to its left. The words hug the dot:
        # right-aligned on its left, left-aligned on its right (his ask
        # 2026-09-30: "start from the right, stacked if needed").
        right_side = a.isNull() or a.center().x() >= area.center().x()
        self._align = Qt.AlignRight if right_side else Qt.AlignLeft
        # Only as wide as the words need, up to the cap; longer replies
        # wrap into stacked lines. Measured from the font, not
        # heightForWidth(): before the label has been polished that answers
        # with a stale, far too tall guess.
        cap = self._w - 2 * self._pad
        box = self.label.fontMetrics().boundingRect(
            QRect(0, 0, cap, 100000), Qt.TextWordWrap | self._align,
            self.label.text() or " ")
        inner = min(cap, box.width() + 2)
        h = box.height() + 2
        self.label.setFixedSize(inner, h)
        self.label.move(self._pad, self._pad)
        self.setFixedSize(inner + 2 * self._pad, h + 2 * self._pad)
        if a.isNull():
            return
        gap = max(4, self._pad // 4)
        if right_side:
            x = a.left() - gap - self.width()
        else:
            x = a.right() + 1 + gap
        y = a.center().y() - self.height() // 2
        x = min(max(x, area.left()), area.right() - self.width() + 1)
        y = min(max(y, area.top()), area.bottom() - self.height() + 1)
        self.move(x, y)

    def paintEvent(self, _ev):
        # No card. An alpha-1 wash keeps the whole box clickable (Windows
        # passes clicks through fully transparent pixels of a layered window)
        # while staying invisible.
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, 1))
        text = self.label.text()
        if not text:
            return
        p.setRenderHint(QPainter.TextAntialiasing, True)
        p.setFont(self.label.font())
        box = self.label.geometry()
        flags = int(Qt.TextWordWrap | getattr(self, "_align", Qt.AlignLeft) | Qt.AlignTop)
        # Halo: a wide faint ring, then a tight dark one, then the ink.
        for radius, alpha, steps in ((self._halo * 1.8, 55, 12), (self._halo, 190, 8)):
            p.setPen(QColor(0, 0, 0, alpha))
            for i in range(steps):
                a = i * math.tau / steps
                p.drawText(box.translated(round(math.cos(a) * radius),
                                          round(math.sin(a) * radius)), flags, text)
        p.setPen(self._ink)
        p.drawText(box, flags, text)

    def mouseReleaseEvent(self, ev):
        self._fade.stop()
        self.hide()
        if ev.button() == Qt.LeftButton:
            self.clicked.emit()
        ev.accept()


TRANSCRIPT = os.path.join(GOAT_ROOT, "workspace", "transcript.jsonl")
MEMORY_MD = os.path.join(GOAT_ROOT, "workspace", "memory.md")
SKILLS_DIR = os.path.join(GOAT_ROOT, "workspace", ".claude", "skills")
SELF_MD = os.path.join(GOAT_ROOT, "workspace", "self.md")

# ---- the Home desk (v8 phase c): his Open list and recent days, read from
# the same memory files the brain uses, so the desk never invents anything.
_DESK_SMALL = {"on", "in", "of", "to", "the", "and", "for", "a", "an", "at",
               "by", "with", "from", "or"}
_DESK_ACRONYMS = {"GOAT", "APK", "RAM", "CPU", "GPU", "USB", "ADB", "API",
                  "URL", "PDF", "TTS", "STT", "AEC", "UI", "AI", "FB", "IG",
                  "OK", "PC", "TV", "EUR", "USD", "VPN", "DNS", "SSD"}
_DESK_CACHE: dict = {}
_OPEN_DATE = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:\s+[\dx:]+)?\s*:\s*")
_CAPS_LEAD = re.compile(r"^((?:[A-Z][A-Z0-9+&'/-]*|\d[\w.]*|v\d+|\+)"
                        r"(?:\s+(?:[A-Z][A-Z0-9+&'/-]*|\d[\w.]*|v\d+|\+))*)")
_LONG_PAREN = re.compile(r"\s*\([^()]{14,}\)")
_SENTENCE_END = re.compile(r"(?<=[a-z0-9)\]])\.(?:\s|$)|;\s")
# Windows that are never "what he's on" for the ambient line.
_AMBIENT_SKIP = {"Program Manager", "Windows Input Experience", "GOAT", "Aeon",
                 "GOAT live", ""}


def _desk_words(s: str) -> str:
    """Shouted memory headings read as a sentence: 'FABLE 5 ON CREDITS' ->
    'Fable 5 on credits'. Acronyms (APK, RAM, AI, GOAT) stay."""
    out = []
    for w in s.split():
        core = w.strip("()[],.:;+-/")
        if (core.isupper() and core not in _DESK_ACRONYMS
                and (len(core) > 2 or core.lower() in _DESK_SMALL)):
            w = w.lower()
        out.append(w)
    s = " ".join(out)
    return s[:1].upper() + s[1:]


def _desk_clip(s: str, n: int) -> str:
    s = " ".join(s.split()).strip(" ,;:-\u2014")
    if len(s) <= n:
        return s
    cut = s[:n].rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:-\u2014(+&") + "\u2026"


def _desk_read(path: str) -> str:
    """File text, cached by mtime (the desk refreshes after every turn)."""
    try:
        mt = os.path.getmtime(path)
    except OSError:
        return ""
    hit = _DESK_CACHE.get(path)
    if hit and hit[0] == mt:
        return hit[1]
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return ""
    _DESK_CACHE[path] = (mt, text)
    return text


def desk_mind(text: str | None = None) -> str:
    """My newest thought from self.md's 'On my mind' (time stamp dropped)."""
    if text is None:
        text = _desk_read(SELF_MD)
    rows = _md_section(text, "On my mind")
    if not rows:
        return ""
    return re.sub(r"^\d{2}-\d{2}\s+\d{1,2}:\d{2}:\s*", "", rows[0]).strip()


def _md_section(text: str, head: str) -> list:
    """The '- ' bullets under '## head', up to the next heading."""
    rows, on = [], False
    for line in text.splitlines():
        if line.startswith("## "):
            on = line[3:].strip().lower().startswith(head.lower())
            continue
        if on and line.startswith("- "):
            rows.append(line[2:].strip())
    return rows


def _first_sentence(s: str) -> str:
    s = re.sub(r"^\s*\([^()]*\)\s*:?", "", s)     # "(his order): \u2026"
    s = _LONG_PAREN.sub("", s).strip(" :;,.(\u2014-")
    return _SENTENCE_END.split(s, maxsplit=1)[0].strip()


def desk_open(text: str | None = None, n: int = 4) -> tuple:
    """(count, [(title, sub)]) from memory.md's ## Open list, newest first.
    Title = the item's shouted lead (or its first clause); sub = what is
    next ('Next:', then 'Blocked:', then 'UNVERIFIED'), else the rest of
    that first sentence."""
    if text is None:
        text = _desk_read(MEMORY_MD)
    items = _md_section(text, "Open")
    rows = []
    for raw in items[:n]:
        body = _OPEN_DATE.sub("", raw, count=1)
        m = _CAPS_LEAD.match(body)
        lead = m.group(1).strip() if m else ""
        if len(lead) >= 5 and sum(c.isupper() for c in lead) >= 3:
            title, rest = lead, body[m.end():]
        else:
            first = re.split(r"[:;(,.\u2014]| - ", body, maxsplit=1)[0]
            title, rest = first, body[len(first):]
        sub = ""
        for key, tag in (("Next", ""), ("NEXT", ""), ("Blocked", "blocked: "),
                         ("UNVERIFIED", "untested ")):
            k = re.search(r"\b" + key + r"\b\s*:?\s*", body)
            if k:
                sub = tag + _first_sentence(body[k.end():])
                break
        if not sub:
            sub = _first_sentence(rest)
        rows.append((_desk_clip(_desk_words(title), 36), _desk_clip(sub, 70)))
    return len(items), rows


def desk_days(text: str | None = None, n: int = 4) -> list:
    """[(\"Thu 22 Oct\", first sentence)] from self.md's Recent days."""
    if text is None:
        text = _desk_read(SELF_MD)
    rows = []
    for raw in _md_section(text, "Recent days")[:n]:
        m = re.match(r"(\d{4}-\d{2}-\d{2})[^:]*:\s*(.*)", raw)
        if not m:
            continue
        try:
            day = time.strptime(m.group(1), "%Y-%m-%d")
            title = time.strftime("%a %d %b", day).replace(" 0", " ")
        except ValueError:
            title = m.group(1)
        rows.append((title, _desk_clip(_first_sentence(m.group(2)), 70)))
    return rows

# Which icon a past exchange wears in the Recent list — a glance-level hint,
# nothing rides on it. First match wins; English and Georgian stems.
TOPIC_ICONS = [
    (("fasmetri", "site", "vercel", "website", "browser", "chrome", "brave",
      "საიტ"), "globe"),
    (("code", "bug", "python", "react", "script", "git", "error", "commit",
      "deploy", "კოდ"), "code"),
    (("study", "learn", "exam", "university", "lesson", "course", "სწავლ"), "book"),
    (("money", "price", "pay", "debt", "credit", "bank", "ფას", "ფულ", "ლარ"), "money"),
    (("minecraft", "game", "steam", "roblox", "ubisoft", "თამაშ"), "game"),
    (("video", "youtube", "tiktok", "ვიდეო"), "video"),
    (("music", "song", "playlist", "spotify", "მუსიკ", "სიმღერ"), "music"),
    (("screen", "window", "open ", "close ", "volume", "ეკრან", "გახსენი",
      "დახურე"), "desktop"),
    (("file", "folder", "photo", "picture", "image", "pdf", "ფაილ", "სურათ"), "folder"),
]

# Real things GOAT can do — the Tools page and the rail's Tools card. Each
# example is a phrase that actually works today (reflexes or the brain).
CAPABILITIES = [
    ("eye", "Sight", "Sees your screen: the front window, every open app and "
     "what's busy — and takes a screenshot when it needs the pixels.",
     ["What's on my screen?", "Which app is using the most CPU?"]),
    ("hand", "Hands", "Moves the mouse, types, clicks, opens and closes apps "
     "and runs commands on this PC — then checks it really happened.",
     ["Open Brave and go to YouTube", "Close Steam"]),
    ("bolt", "Reflexes", "Instant and offline: open or close apps and tabs, "
     "click a button by name, scroll, keys, volume, media, the time — no "
     "model, no wait, no usage.",
     ["Close this tab", "Click Subscribe", "Scroll down", "Mute"]),
    ("globe", "Web", "Searches and reads the live web, then answers from "
     "what it found — not from memory.",
     ["What's the weather in Essen today?"]),
    ("phone", "Phone", "Lives on your phone too: the floating orb, the side "
     "button assistant, and hands that open apps by command, never by "
     "tapping over you. Replies speak on whichever device you used last.",
     ["Open WhatsApp on my phone", "Speak on the laptop"]),
    ("mail", "Mail & calendar", "Reads your Gmail and Google Calendar "
     "through your own signed-in Chrome — no keys, nothing stored.",
     ["Any new mail?", "What's on today?"]),
    ("bell", "Watchers", "Keeps an eye on the machine while you work: "
     "finished downloads, low disk, low battery, a flapping charger, RAM "
     "pressure — told aloud and pushed to your phone.",
     ["How's my laptop?"]),
    ("doc", "Files", "Drop, paste (Ctrl+V) or pick files and images; Aeon "
     "reads them and hands back the files it makes.",
     ["Summarise the file I just sent"]),
    ("mic", "Voice", "Hears and speaks English and Georgian, cancels your "
     "music from the mic, and stops the moment you talk over it.",
     ["Speak Georgian", "Quieter"]),
    ("memory", "Memory", "Keeps memory.md — what it knows about you, this "
     "machine and itself — and reads it every turn.",
     ["Remember that I prefer short answers"]),
    ("sync", "Self-upgrade", "Updates its own engine daily with a rollback "
     "net, and can change its own code, then restarts itself.",
     ["Check yourself for updates"]),
]



def _ago(ts: float) -> str:
    d = max(0.0, time.time() - float(ts or 0))
    if d < 60:
        return "now"
    if d < 3600:
        return f"{int(d // 60)}m ago"
    if d < 86400:
        return f"{int(d // 3600)}h ago"
    if d < 7 * 86400:
        return f"{int(d // 86400)}d ago"
    return time.strftime("%d %b", time.localtime(ts))


def _topic_icon(text: str) -> str:
    low = (text or "").lower()
    for stems, key in TOPIC_ICONS:
        if any(s in low for s in stems):
            return key
    return "chat"


def _sentence_case(text: str) -> str:
    text = " ".join((text or "").split())
    return text[:1].upper() + text[1:] if text else text


def _read_skills() -> list:
    out = []
    try:
        names = sorted(os.listdir(SKILLS_DIR))
    except OSError:
        return out
    for name in names:
        path = os.path.join(SKILLS_DIR, name, "SKILL.md")
        desc = ""
        try:
            with open(path, encoding="utf-8") as f:
                head = f.read(4000)
        except OSError:
            continue
        if head.startswith("---"):
            for line in head.split("\n")[1:]:
                if line.strip() == "---":
                    break
                if line.lower().startswith("description:"):
                    desc = line.split(":", 1)[1].strip().strip('"')
        out.append((name, desc))
    return out


LIVE_TITLE = "GOAT live"   # screen_hands / live_view skip a window by this title


class LiveWindow(QWidget):
    """What the working brain is doing, while GOAT's own window is away.

    His ask, 2026-10-16: "when I give it a task I want to SEE what the model is
    doing — I don't think we have a section or a window for that." The
    Activity card exists, but screen work minimizes GOAT (stand_aside), so the
    card vanishes exactly when there is most to watch.

    This floats bottom-right while a work turn runs and the main window is
    not on screen: brain + clock, the last screenshot the brain looked at,
    the step in progress, its thinking, and the steps before.

    It must never get in the brain's way, so it is
      - click-through for GOAT's own mouse (screen_hands._live_glass): a
        click aimed at the app underneath lands there, not here. His mouse
        can drag it anywhere; double-click puts it back in the corner;
      - left out of every screen capture (WDA_EXCLUDEFROMCAPTURE): the
        brain's screenshots show the desktop, never this window;
      - skipped by stand_aside and live_view (LIVE_TITLE).
    """

    moved = Signal()  # he dropped it somewhere: remember the spot

    HISTORY = 5
    HOLD_MS = 5000    # stays up this long after the turn ends
    # Text caps keep the card a bounded size: a busy turn used to grow it past
    # the bottom of the screen (2026-10-17, "it gets weirdly down on my right").
    TASK_MAX = 110    # ~2 lines
    STEP_MAX = 110    # ~2 lines
    HIST_MAX = 54     # one line per past step
    THINK_MAX = 220   # ~4 lines
    EDGE = 16

    def __init__(self, theme: dict):
        # Not WindowTransparentForInput any more: he drags it (2026-10-17).
        # screen_hands._live_glass makes it click-through for GOAT's own mouse.
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.Tool)
        self.setWindowTitle(LIVE_TITLE)
        self.setCursor(Qt.SizeAllCursor)
        self.pos_saved = None     # [x, y] top-left he chose; None = corner
        self._press = None
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.active = False       # a work turn is running (or just ended)
        self.worked = False       # it has taken at least one step
        self._t0 = 0.0
        self._model = ""
        self._state = ""
        self._steps: list[str] = []
        self._shot_path = ""
        self._t = dict(theme)

        col = QVBoxLayout(self)
        col.setContentsMargins(14, 12, 14, 12)
        col.setSpacing(6)
        self.head = QLabel("")
        self.task = QLabel("")
        self.task.setWordWrap(True)
        self.shot = QLabel()
        self.shot.setAlignment(Qt.AlignCenter)
        self.shot.hide()
        self.cur = QLabel("")
        self.cur.setWordWrap(True)
        self.think = QLabel("")
        self.think.setWordWrap(True)
        self.hist = QLabel("")
        self.hist.setWordWrap(True)
        for w in (self.head, self.task, self.shot, self.cur, self.think, self.hist):
            if w is not self.shot:
                w.setTextFormat(Qt.PlainText)
            col.addWidget(w)
        self.setFixedWidth(380)

        self._tick = QTimer(self)
        self._tick.setInterval(1000)
        self._tick.timeout.connect(self._paint_head)
        self._end = QTimer(self)
        self._end.setSingleShot(True)
        self._end.timeout.connect(self._finish)
        # Thinking streams in tiny pieces; coalesce the re-layouts so the card
        # doesn't thrash (it looked stuck under a flood of updates).
        self._lay = QTimer(self)
        self._lay.setSingleShot(True)
        self._lay.setInterval(80)
        self._lay.timeout.connect(self._relayout_now)
        self.set_theme(theme)

    @staticmethod
    def _clip(text: str, n: int) -> str:
        s = " ".join((text or "").split())
        return s if len(s) <= n else s[:n - 1].rstrip() + "…"

    # ---- look ----
    def set_theme(self, t: dict):
        self._t = dict(t)
        paper = t.get("paper", "#e9eefa")
        dim = t.get("dim", "#8e9ab4")
        acc = t.get("accent2", t.get("accent", "#6fb3ff"))
        base = "background: transparent; font-family: 'Segoe UI Variable Text', 'Segoe UI';"
        self.head.setStyleSheet(f"{base} color: {acc}; font-size: 12px; font-weight: 600;")
        self.task.setStyleSheet(f"{base} color: {paper}; font-size: 13px; font-weight: 600;")
        self.cur.setStyleSheet(f"{base} color: {paper}; font-size: 13px;")
        self.think.setStyleSheet(f"{base} color: {dim}; font-size: 12px; font-style: italic;")
        self.hist.setStyleSheet(f"{base} color: {dim}; font-size: 12px;")
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        bg = QColor(self._t.get("card", self._t.get("bg_bot", "#0f1a2e")))
        bg.setAlpha(235)
        line = QColor(self._t.get("accent", "#3b8bff"))
        line.setAlpha(150)
        p.setPen(QPen(line, 1))
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 14, 14)

    # ---- feed (same events as the Activity card) ----
    def start(self, model: str, task: str):
        self._end.stop()
        self.active = True
        self.worked = False       # talk turns never use a tool: no window
        self._t0 = time.time()
        self._model = model
        self._state = "working"
        self._steps = []
        self._shot_path = ""
        self.shot.hide()
        self.task.setText(self._clip(task, self.TASK_MAX))
        self.cur.setText("")
        self.think.setText("")
        self.hist.setText("")
        self._tick.start()
        self._paint_head()

    def step(self, desc: str):
        if desc:
            self.worked = True
        prev = self.cur.text()
        if prev:
            self._steps.append("✓ " + self._clip(prev.removeprefix("▸ "),
                                                 self.HIST_MAX))
            self._steps = self._steps[-self.HISTORY:]
            self.hist.setText("\n".join(reversed(self._steps)))
        self.cur.setText(("▸ " + self._clip(desc, self.STEP_MAX)) if desc else "")
        self.think.setText("")
        self._relayout()

    def thinking(self, piece: str):
        n = self.THINK_MAX
        txt = (self.think.text().removeprefix("…") + piece)[-n:]
        # The tail of a long thought, from a word boundary.
        if len(txt) >= n and " " in txt[:40]:
            txt = "…" + txt[txt.find(" ") + 1:]
        self.think.setText(txt)
        self._relayout()

    def set_shot(self, path: str):
        pm = QPixmap(path)
        if pm.isNull():
            return
        self._shot_path = path
        self.shot.setPixmap(pm.scaled(352, 220, Qt.KeepAspectRatio,
                                      Qt.SmoothTransformation))
        self.shot.show()
        self._relayout()

    def done(self, failed: str = ""):
        self._state = ("failed: " + failed[:60]) if failed else "done"
        if self.cur.text():
            self.step("")              # moves the last step into history
            self.cur.setText("")
        self._tick.stop()
        self._paint_head()
        self._end.start(self.HOLD_MS)

    def _finish(self):
        self.active = False
        self.hide()

    def _paint_head(self):
        bits = ["Aeon", self._model or "", self._state]
        if self._t0:
            up = int(time.time() - self._t0)
            bits.append(f"{up // 60}:{up % 60:02d}")
        self.head.setText("  ·  ".join(b for b in bits if b))

    # ---- placement ----
    def _relayout(self):
        if self.isVisible():
            self._lay.start()      # coalesced; restarts while updates flood in
        else:
            self._relayout_now()

    def _fit_height(self) -> int:
        lay = self.layout()
        lay.activate()
        if lay.hasHeightForWidth():
            return lay.totalHeightForWidth(self.width())
        return lay.totalSizeHint().height()

    def _relayout_now(self):
        self._lay.stop()
        self.cur.setVisible(bool(self.cur.text()))
        self.think.setVisible(bool(self.think.text()))
        self.hist.setVisible(bool(self.hist.text()))
        area = QApplication.primaryScreen().availableGeometry()
        room = max(120, area.height() - 2 * self.EDGE)
        h = self._fit_height()
        if h > room and not self.shot.isHidden():
            self.shot.hide()       # a short screen drops the picture first
            h = self._fit_height()
        # adjustSize() under-measured wrapped labels; Qt then grew the window
        # downward from a fixed top, off the bottom of the screen. A fixed
        # height measured for the fixed width, anchored bottom-right, can't.
        h = min(h, room)
        self.setFixedHeight(h)
        if self._press is not None:
            return                 # mid-drag: size only, his hand moves it
        p = self.pos_saved
        if (isinstance(p, (list, tuple)) and len(p) == 2
                and all(isinstance(n, (int, float)) for n in p)):
            x, y = int(p[0]), int(p[1])
        else:
            x = area.right() - self.width() - self.EDGE
            y = area.bottom() - h - self.EDGE
        # Clamped every time: growing never pushes it off the bottom.
        x = min(max(x, area.left()), area.right() - self.width() + 1)
        y = min(max(y, area.top()), area.bottom() - h + 1)
        self.move(x, y)

    # ---- drag anywhere; double-click sends it back to the corner ----
    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self._press = ev.globalPosition().toPoint() - self.frameGeometry().topLeft()
            ev.accept()

    def mouseMoveEvent(self, ev):
        if self._press is not None and ev.buttons() & Qt.LeftButton:
            if _system_move(self):
                self._press = None
            else:
                self.move(ev.globalPosition().toPoint() - self._press)
            ev.accept()

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.LeftButton and self._press is not None:
            self._press = None
            self.pos_saved = [self.x(), self.y()]
            self._relayout_now()   # clamps a drop past the edge
            self.pos_saved = [self.x(), self.y()]
            self.moved.emit()
            ev.accept()

    def mouseDoubleClickEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self._press = None
            self.pos_saved = None
            self._relayout_now()
            self.moved.emit()
            ev.accept()

    def reveal(self, on: bool):
        if on and not self.isVisible():
            self._relayout_now()
            self.show()
            _exclude_from_capture(self)
            pin_topmost(self)
        elif not on and self.isVisible():
            self.hide()


def _exclude_from_capture(w: QWidget):
    """WDA_EXCLUDEFROMCAPTURE (Windows 10 2004+): screenshots, BitBlt and
    screen recorders see straight through this window. Best effort."""
    if QGuiApplication.platformName() != "windows":
        return
    try:
        ctypes.windll.user32.SetWindowDisplayAffinity(
            ctypes.wintypes.HWND(int(w.winId())), 0x11)
    except Exception:  # noqa: BLE001 — older Windows: it just shows in shots
        pass


HOLO_HTML = os.path.join(os.path.dirname(os.path.abspath(__file__)), "holo", "holo.html")


class HoloPanel(QWidget):
    """Aeon Holo (his order 2026-12-13: "like Jarvis — when I give a task I
    want to SEE the process in the app; when I ask for a design, see it
    there"). A Qt WebEngine view of holo/holo.html with two tabs:

    - Mission: the running job as a live hologram, fed the same events as
      the work column (work_start/step/think/done, brain, helpers, webhands).
    - Show: whatever Aeon's `show` tool put up (a design, page, SVG, image),
      reloaded every time the file changes on disk.

    Events that arrive before the page has loaded are queued. The page stops
    animating while it isn't on screen (holo.pause), so it costs nothing when
    he's on another page. Without Qt WebEngine it says so instead."""

    QUEUE_MAX = 400

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.view = None
        self._ready = False
        self._queue: list = []
        self._shown: dict | None = None
        self._active = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self._watch = QFileSystemWatcher(self)
        self._watch.fileChanged.connect(self._file_changed)
        self._reload = QTimer(self)
        self._reload.setSingleShot(True)
        self._reload.setInterval(250)          # editors write in bursts
        self._reload.timeout.connect(self._reshow)
        try:
            from PySide6.QtWebEngineCore import QWebEngineSettings
            from PySide6.QtWebEngineWidgets import QWebEngineView
            self.view = QWebEngineView(self)
            st = self.view.settings()
            st.setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, True)
            st.setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls, False)
            self.view.page().setBackgroundColor(QColor("#04070d"))
            self.view.loadFinished.connect(self._loaded)
            self.view.setContextMenuPolicy(Qt.NoContextMenu)
            self.view.setUrl(QUrl.fromLocalFile(HOLO_HTML))
            lay.addWidget(self.view)
        except Exception as e:  # noqa: BLE001 — no WebEngine: say so, don't crash
            self.view = None
            msg = QLabel(f"The Holo view needs Qt WebEngine (PySide6-Addons): {e}")
            msg.setObjectName("workidle")
            msg.setWordWrap(True)
            msg.setAlignment(Qt.AlignCenter)
            lay.addWidget(msg)

    # ---- page plumbing ----
    def _loaded(self, ok: bool):
        self._ready = bool(ok)
        if not ok:
            return
        q, self._queue = self._queue, []
        for js in q:
            self.view.page().runJavaScript(js)
        self._js(f"window.holo && holo.pause({'false' if self._active else 'true'})")

    def _js(self, js: str):
        if self.view is None:
            return
        if self._ready:
            self.view.page().runJavaScript(js)
        else:
            self._queue.append(js)
            if len(self._queue) > self.QUEUE_MAX:
                # keep the job's start, drop the oldest middle steps
                self._queue = self._queue[:1] + self._queue[-(self.QUEUE_MAX - 1):]

    def feed(self, kind: str, data: str):
        """One engine event into the hologram."""
        if kind == "work_start":
            self._queue = []                   # an old job's backlog is moot
        self._js(f"window.holo && holo.event({json.dumps(kind)}, "
                 f"{json.dumps(str(data), ensure_ascii=False)})")

    def set_active(self, on: bool):
        self._active = bool(on)
        self._js(f"window.holo && holo.pause({'false' if on else 'true'})")

    # ---- show ----
    def show_design(self, tgt: dict):
        """Put a design on the Show tab and keep it in sync with its file."""
        old = (self._shown or {}).get("source")
        if old and old in self._watch.files():
            self._watch.removePath(old)
        self._shown = dict(tgt)
        src = tgt.get("source") or tgt.get("path")
        if src and os.path.exists(src):
            self._watch.addPath(src)
        self.feed("show", json.dumps(tgt, ensure_ascii=False))

    def _file_changed(self, path: str):
        # Editors often replace the file: watch the new one too.
        if os.path.exists(path) and path not in self._watch.files():
            self._watch.addPath(path)
        self._reload.start()

    def _reshow(self):
        tgt = self._shown
        if not tgt:
            return
        src = tgt.get("source")
        if src and src != tgt.get("path") and os.path.exists(src):
            # a .md/.txt is shown through a generated page: rebuild it
            try:
                import screen_tools
                tgt = screen_tools.show_target({"path": src, "title": tgt.get("title")})
            except Exception:  # noqa: BLE001
                pass
        self.feed("show", json.dumps(tgt, ensure_ascii=False))


class NavRail(QWidget):
    """The slim left rail; paints the accent tick beside the page that's on."""

    def __init__(self):
        super().__init__()
        self.nav: dict = {}
        self.page = "home"
        self.accent = QColor("#5aa2ff")

    def set_page(self, key: str, accent: str):
        self.page, self.accent = key, QColor(accent)
        self.update()

    # 2026-12-01: in the flat (v12) rail the words under the icons show
    # only while the mouse is on the rail (the page that's on keeps its).
    def enterEvent(self, ev):
        self._peek(True)
        super().enterEvent(ev)

    def leaveEvent(self, ev):
        self._peek(False)
        super().leaveEvent(ev)

    def _peek(self, on: bool):
        for nl in getattr(self, "labels", {}).values():
            want = "true" if (on or not getattr(self, "flat", False)) else "false"
            if nl.property("peek") != want:
                nl.setProperty("peek", want)
                repolish(nl)

    def paintEvent(self, _ev):
        b = self.nav.get(self.page)
        if getattr(self, "flat", False) or b is None or not b.isVisible():
            return
        p = QPainter(self)
        g = b.geometry()
        tick = max(14, round(g.height() * 0.45))
        p.fillRect(QRectF(0, g.center().y() - tick / 2 + 1, 3, tick), self.accent)


class GoatWindow(QWidget):
    event_sig = Signal(str, str)

    PAGES = [("home", "Home"), ("holo", "Holo"), ("chat", "Chat"), ("skills", "Skills"),
             ("files", "Files"), ("memory", "Memory"), ("tools", "Tools"),
             ("settings", "Settings")]

    def __init__(self):
        super().__init__()
        self.cfg = load_ui_config()
        self.setWindowTitle("Aeon")
        flags = Qt.FramelessWindowHint
        if self.cfg.get("ontop"):
            flags |= Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        # Frameless still needs a floor — otherwise a resize can crush it to
        # nothing (usability pass 2026-07-12). v7 has three columns: wider.
        self.setMinimumSize(960, 560)
        self._restore_geometry()   # remembered box, or a sane default
        self.setAcceptDrops(True)
        self.on_submit = None
        self.on_work = None
        self.on_files = None
        self._drag: QPoint | None = None
        self._collapsing = False   # guards collapse() <-> changeEvent recursion
        self._reply_label: QLabel | None = None
        self._hear_label: QLabel | None = None   # his words, live (v11)
        self._you_label: QLabel | None = None
        self._t0 = time.time()
        self._model = "…"
        self._work_model = ""
        self._statew = "booting"
        self._status_hold = 0.0  # until this time, hud_tick may not stomp
        self._usage = ""
        self._plan = ""
        self._plan_fh = None     # Claude's 5-hour use, % (ambient line)
        self._claude_out = False
        self._turnlang = ""
        self._claude_reset = ""
        self._work_mode = False    # composer sends to the working brain
        self._page = "home"
        self._prev_page = "home"
        self._side_pinned = False  # he opened the work column by hand
        self._col_open = False     # the work column is in (or sliding in)
        self._col_dismissed = False  # he hid it mid-job: stays out till the next
        self._last_you = (0.0, "")   # his last words (the hand-off card quotes them)
        self._sent_files: list = []
        self._made_files: list = []
        self._tx_cache: tuple = (None, [])
        self._themed: list = []    # widgets with their own set_theme()
        self._scaled: list = []    # widgets with their own set_scale()
        self._mood = ""
        self._mic_hot = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.canvas = Backdrop()
        outer.addWidget(self.canvas)
        self.goat = None  # engine handle, set by bind_engine()
        self._theme_name = self.cfg["theme"]

        row = self._row = QHBoxLayout(self.canvas)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.rail = self._build_rail()
        row.addWidget(self.rail)
        # v11: what Aeon notices, beside the rail (themes with "aware",
        # wide windows, Home and Chat only — _sync_aware decides).
        self.aware = AwarePane()
        self._scaled.append(self.aware)
        row.addWidget(self.aware)
        self.aware.hide()
        # v8: the centre carries a slim top bar (search, settings and, while
        # Claude's column is out, the window's own buttons).
        mid = QWidget()
        ml = QVBoxLayout(mid)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(0)
        ml.addWidget(self._build_topbar())
        self.center = self._build_center()
        ml.addWidget(self.center, 1)
        row.addWidget(mid, 1)
        self.side = self._build_side()
        row.addWidget(self.side)
        self._titlebar_h = TITLEBAR_H

        self.event_sig.connect(self._on_event)

        QShortcut(QKeySequence(Qt.Key_F11), self, self.toggle_fullscreen)
        QShortcut(QKeySequence(Qt.Key_Escape), self, self._escape)
        QShortcut(QKeySequence("Ctrl+K"), self, self._show_cmd)
        QShortcut(QKeySequence("Ctrl+F"), self, self._show_search)
        QShortcut(QKeySequence("Ctrl+T"), self, self.cycle_theme)
        QShortcut(QKeySequence("Ctrl+,"), self, self.toggle_settings)
        QShortcut(QKeySequence("Ctrl+O"), self, self._pick_files)
        QShortcut(QKeySequence("Ctrl+M"), self, self.toggle_mic)
        QShortcut(QKeySequence("Ctrl+N"), self, self.new_chat)
        QShortcut(QKeySequence("Ctrl+E"), self, self.cycle_effort)
        QShortcut(QKeySequence("Ctrl+B"), self, self.toggle_bubble)
        QShortcut(QKeySequence("Ctrl+L"), self, self.cycle_lang)
        QShortcut(QKeySequence("Ctrl+J"), self, self.toggle_column)
        # Manual work dispatch: Ctrl+Enter → working brain, +Shift → hard.
        QShortcut(QKeySequence("Ctrl+Return"), self, lambda: self._submit_work(False))
        QShortcut(QKeySequence("Ctrl+Enter"), self, lambda: self._submit_work(False))
        QShortcut(QKeySequence("Ctrl+Shift+Return"), self, lambda: self._submit_work(True))
        QShortcut(QKeySequence("Ctrl+Shift+Enter"), self, lambda: self._submit_work(True))

        # v8 phase (e): the Ctrl K / Ctrl F palette and the proactive cards,
        # both floating children of the window (never modal, never a dialog).
        self.palette = CommandPalette(self, self._palette_entries)
        self.palette.area = self._room_rect
        self.palette.closed.connect(self._palette_closed)
        self._themed.append(self.palette)
        self.pcard = ProactiveCard(self)
        self.pcard.anchor = self._pcard_box
        # Collapsed form. Built last so apply_theme() below has something to
        # style, and hidden until he asks for it.
        _dock_t = {**THEMES.get(self._theme_name, THEMES["midnight"]),
                   **(self.cfg.get("colors") or {})}
        if self.cfg.get("dock", "island") == "bubble":
            self.bubble = Bubble(_dock_t, float(self.cfg.get("scale", 1.0)))
        else:
            # v11: the island at the top of the screen (Island)
            self.bubble = Island(_dock_t, float(self.cfg.get("scale", 1.0)), win=self)
        self.bubble.clicked.connect(self.expand)
        self.bubble.moved.connect(self._save_bubble_pos)
        self.pop = MessagePop({**THEMES.get(self._theme_name, THEMES["midnight"]),
                               **(self.cfg.get("colors") or {})},
                              float(self.cfg.get("scale", 1.0)))
        self.pop.clicked.connect(self.expand)
        self.bubble.relocated.connect(
            lambda: self.pop.follow(self.bubble.frameGeometry()))
        # Windows knocks floating windows out of the topmost band and shoves
        # them around on display changes; while collapsed, a slow keeper puts
        # the dot back where he left it, on top, with the card glued beside it.
        self._keeper = QTimer(self)
        self._keeper.setInterval(1500)
        self._keeper.timeout.connect(self._keep_bubble_up)
        # Live window (2026-10-16): the work turn, watchable while the main
        # window is away. A slow check decides when it shows — the main
        # window can leave by stand_aside, collapse or his own minimize.
        self.live = LiveWindow({**THEMES.get(self._theme_name, THEMES["midnight"]),
                                **(self.cfg.get("colors") or {})})
        self.live.pos_saved = self.cfg.get("live_pos")
        self.live.moved.connect(self._save_live_pos)
        self._live_check = QTimer(self)
        self._live_check.setInterval(600)
        self._live_check.timeout.connect(self._sync_live)
        # The greeting follows the clock (evening → late → morning).
        self._hello_timer = QTimer(self)
        self._hello_timer.setInterval(30_000)   # the clock is on the page
        self._hello_timer.timeout.connect(self._refresh_greeting)
        self._hello_timer.start()
        # The ambient line under the presence (only works while Home shows).
        self._ambient_timer = QTimer(self)
        self._ambient_timer.setInterval(5_000)
        self._ambient_timer.timeout.connect(self._refresh_ambient)
        self._ambient_timer.timeout.connect(self._refresh_aware)
        self._ambient_timer.timeout.connect(self._refresh_context)
        self._amb_slot = _ambient_slot()
        self._ambient_timer.start()
        # Recent list re-reads the transcript shortly after a turn lands.
        self._recent_timer = QTimer(self)
        self._recent_timer.setSingleShot(True)
        self._recent_timer.timeout.connect(self._refresh_recent)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.timeout.connect(self._refresh_recent)

        self.apply_theme(self._theme_name)
        self._refresh_greeting()
        self._refresh_recent()
        self._refresh_side()
        self.show_page("home")

    # =====================================================================
    # construction
    # =====================================================================
    def _build_rail(self) -> QWidget:
        """v8 icon rail (mockup A): the presence in miniature as the mark,
        page icons, settings at the foot. The state words it used to carry
        live on as hidden labels; the presence and its caption show them."""
        rail = NavRail()
        lay = self._rail_lay = QVBoxLayout(rail)
        lay.setSpacing(12)
        self.presence_mini = Presence(compact=True)
        lay.addWidget(self.presence_mini, 0, Qt.AlignHCenter)
        lay.addSpacing(30)
        self.nav: dict[str, QPushButton] = {}
        self.nav_labels: dict[str, QLabel] = {}
        for key, label in self.PAGES:
            b = QPushButton("")
            b.setObjectName("nav")
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(label + {"settings": "  ·  ctrl+,"}.get(key, ""))
            b.clicked.connect(lambda _=False, k=key: self.show_page(k))
            self.nav[key] = b
            # The icon alone didn't say what it opens: a word under it.
            nl = ClickLabel(label)
            nl.setObjectName("navLabel")
            nl.setAlignment(Qt.AlignHCenter)
            nl.clicked.connect(lambda k=key: self.show_page(k))
            self.nav_labels[key] = nl
            if key == "settings":
                lay.addStretch(1)
            cell = QWidget()
            cl = QVBoxLayout(cell)
            cl.setContentsMargins(0, 0, 0, 0)
            cl.setSpacing(0)
            cl.addWidget(b, 0, Qt.AlignHCenter)
            cl.addWidget(nl, 0, Qt.AlignHCenter)
            nl.cell = cell
            lay.addWidget(cell, 0, Qt.AlignHCenter)
        rail.nav = self.nav
        rail.labels = self.nav_labels
        # Hidden state carriers (read by hud_tick, set by events).
        self.statedot = QLabel("●", rail)
        self.statedot.setObjectName("statedot")
        self.stateword = capsify(QLabel("booting", rail))
        self.stateword.setObjectName("stateword")
        self.footer = QLabel("", rail)
        self.footer.setObjectName("footer")
        for w in (self.statedot, self.stateword, self.footer):
            w.hide()
        return rail

    def _build_center(self) -> QWidget:
        center = QWidget()
        lay = self._center_lay = QVBoxLayout(center)
        lay.setSpacing(0)
        self.stack = QStackedWidget()
        self.pages: dict[str, QWidget] = {}
        self.pages["home"] = self._build_home()
        self.holo = HoloPanel(self)
        self.pages["holo"] = self.holo
        self.pages["chat"] = self._build_chat()
        self.pages["skills"] = self._build_skills()
        self.pages["files"] = self._build_files()
        self.pages["memory"] = self._build_memory()
        self.pages["tools"] = self._build_tools()
        self.panel = SettingsPage(self)
        self.pages["settings"] = self.panel
        for key, _ in self.PAGES:
            self.stack.addWidget(self.pages[key])
        lay.addWidget(self.stack, 1)
        lay.addSpacing(14)
        lay.addWidget(self._build_composer())
        return center

    def _scroll_page(self, content: QWidget) -> QScrollArea:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc.viewport().setAutoFillBackground(False)
        content.setAutoFillBackground(False)
        sc.setWidget(content)
        return sc

    def _build_home(self) -> QWidget:
        """v8 Home (design.md, mockup A): GOAT in the middle of the room.
        Greeting, the presence, the brains line and the ambient line, then
        his desk: Open (memory.md), Recent days (self.md), Ask me. While he
        searches (Ctrl F) the results take the desk's place."""
        content = QWidget()
        lay = self._home_lay = QVBoxLayout(content)
        lay.setContentsMargins(0, 0, 8, 8)
        lay.setSpacing(0)
        self._hero_gap = QWidget()
        self._hero_gap.setFixedHeight(40)
        lay.addWidget(self._hero_gap)
        self.hello = QLabel("")
        self.hello.setObjectName("hello")
        self.hello.setAlignment(Qt.AlignHCenter)
        self.hello.setWordWrap(True)
        lay.addWidget(self.hello)
        self.hello_sub = mklabel("", "helloSub", wrap=True)
        self.hello_sub.setAlignment(Qt.AlignHCenter)
        lay.addWidget(self.hello_sub)

        # The presence at full size (ring r 50 at 1x).
        self.home_presence = Presence()
        self._themed.append(self.home_presence)
        lay.addWidget(self.home_presence)
        # His ask 2026-11-25: a realistic 3D woman talks here instead of the orb.
        self.home_face = None
        try:
            import avatar_human
            # only in the real app (main() sets the GL flag; test windows don't)
            if avatar_human.wanted() and QApplication.testAttribute(
                    Qt.AA_ShareOpenGLContexts):
                self.home_face = avatar_human.make_view(self.home_presence)
                self.home_presence.face = self.home_face
        except Exception as e:  # noqa: BLE001 — never let the face take the window down
            print(f"[face] off: {e}", flush=True)
            self.home_face = None
        # His ask 2026-11-26: the photoreal face (avatar.py, STYLE=photo) sits
        # where the orb was, the orb hidden (Presence skips painting), not deleted.
        if self.home_face is None:
            try:
                import avatar as _av
                if _av.home_wanted():
                    self.home_face = _av.HomeFace(self.home_presence)
                    self.home_face.setGeometry(self.home_presence.rect())
                    self.home_face.show()
                    self.home_presence.face = self.home_face
            except Exception as e:  # noqa: BLE001
                print(f"[face] photo off: {e}", flush=True)
                self.home_face = None
        self.home_state = capsify(QLabel(""))
        self.home_state.setObjectName("orbCaption")
        self.home_state.setAlignment(Qt.AlignHCenter)
        lay.addWidget(self.home_state)
        lay.addSpacing(8)
        self.brains_line = ClickLabel("")
        self.brains_line.setToolTip("Claude's work column — ctrl+j")
        self.brains_line.clicked.connect(self.toggle_column)
        self.brains_line.setObjectName("brainsLine")
        self.brains_line.setTextFormat(Qt.RichText)
        self.brains_line.setAlignment(Qt.AlignHCenter)
        lay.addWidget(self.brains_line)
        lay.addSpacing(14)
        self.ambient = ElideLabel("", "ambient")
        self.ambient.setAlignment(Qt.AlignHCenter)
        lay.addWidget(self.ambient)
        # His ask 2026-12-13: the job being done, step by step, on Home.
        lay.addSpacing(18)
        self.home_task = TaskCard(self)
        self._themed.append(self.home_task)
        trow = QHBoxLayout()
        trow.addStretch(1)
        trow.addWidget(self.home_task, 100)
        trow.addStretch(1)
        lay.addLayout(trow)
        # v8 (mockup A): my newest quiet-moment thought, one card, dismissable.
        lay.addSpacing(24)
        mc = self.mind_card = QFrame()
        mc.setObjectName("mindCard")
        ml = QHBoxLayout(mc)
        ml.setContentsMargins(24, 14, 24, 14)
        ml.setSpacing(24)
        words = QVBoxLayout()
        words.setSpacing(6)
        self.mind_head = QLabel("")
        self.mind_head.setObjectName("mindHead")
        self.mind_head.setTextFormat(Qt.RichText)
        words.addWidget(self.mind_head)
        self.mind_text = mklabel("", "mindText", wrap=True)
        words.addWidget(self.mind_text)
        ml.addLayout(words, 1)
        for text, cb in (("Tell me", self._mind_tell), ("Dismiss", self._mind_dismiss)):
            b = QPushButton(text)
            b.setObjectName("link" if text == "Tell me" else "linkDim")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(cb)
            ml.addWidget(b, 0, Qt.AlignVCenter)
        mc.setMaximumWidth(700)
        mc.hide()
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(mc, 100)
        row.addStretch(1)
        lay.addLayout(row)
        self._desk_gap = lay.count()
        lay.addSpacing(40)

        # ---- his desk: three quiet columns ----
        desk = self.desk = QWidget()
        dl = self._desk_lay = QHBoxLayout(desk)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.setSpacing(40)
        self.desk_cols: dict = {}
        self.desk_heads: dict = {}
        self._desk_sig: dict = {}
        for key, head in (("open", "Open"), ("days", "Recent days"),
                          ("ask", "Ask me")):
            # A frame per column, so the glass theme can make each a pane;
            # in the other themes it is invisible and takes no room.
            pane = QFrame()
            pane.setObjectName("deskPane")
            col = QVBoxLayout(pane)
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(0)
            h = mklabel(head, "sectionTitle")
            h.setContentsMargins(8, 0, 0, 6)
            col.addWidget(h)
            box = QVBoxLayout()
            box.setSpacing(0)
            col.addLayout(box)
            col.addStretch(1)
            dl.addWidget(pane, 1)
            self.desk_cols[key] = box
            self.desk_heads[key] = h
        desk.setMaximumWidth(DESK_MAX_W)
        # Centred and capped: the desk grows to DESK_MAX_W, the side
        # stretches take any extra (AlignHCenter would shrink it to its hint).
        dwrap = QHBoxLayout()
        dwrap.setContentsMargins(0, 0, 0, 0)
        dwrap.addStretch(1)
        dwrap.addWidget(desk, 1000)
        dwrap.addStretch(1)
        lay.addLayout(dwrap)

        # ---- search results (the old Recent card), only while searching ----
        rc = self.recent_card = QFrame()
        rc.setObjectName("card")
        rl = self._recent_card_lay = QVBoxLayout(rc)
        rl.setContentsMargins(8, 12, 8, 8)
        rl.setSpacing(4)
        head = QHBoxLayout()
        head.setContentsMargins(10, 0, 8, 4)
        head.setSpacing(10)
        head.addWidget(icon_label("search", "ico"))
        self.recent_title = mklabel("Results", "sectionTitle")
        head.addWidget(self.recent_title)
        head.addStretch(1)
        clear = QPushButton("Clear  \u2715")
        clear.setObjectName("link")
        clear.setCursor(Qt.PointingHandCursor)
        clear.clicked.connect(lambda: self.search.clear())
        head.addWidget(clear)
        rl.addLayout(head)
        self.recent_box = QVBoxLayout()
        self.recent_box.setSpacing(0)
        rl.addLayout(self.recent_box)
        rc.hide()
        lay.addWidget(rc)
        lay.addStretch(1)
        sc = self._scroll_page(content)
        # Home is a room, not a list: the wheel still scrolls, no bar (it
        # showed for a few px of overflow on small windows).
        sc.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        return sc

    def _desk_show(self, q: str | None = None):
        """His desk shows on Home unless a search took its place or the v12
        window is too short for cards under the orb."""
        if q is None:
            q = self.search.text().strip() if hasattr(self, "search") else ""
        self.desk.setVisible(not q and getattr(self, "_desk_fits", True)
                             and not self.recent_card.isVisible())

    def _fill_desk(self, key: str, rows: list, empty: str = ""):
        """Rebuild one desk column from [(title, sub, on_click)]; skipped
        when nothing changed (it runs after every turn)."""
        sig = tuple((t, s) for t, s, _cb in rows) or (empty,)
        if self._desk_sig.get(key) == sig:
            return
        self._desk_sig[key] = sig
        if self._theme().get("v12"):    # v12 Home: two rows a card, no more
            rows = rows[:2]
        box = self.desk_cols[key]
        while box.count():
            w = box.takeAt(0).widget()
            if w is not None:
                if w in self._scaled:
                    self._scaled.remove(w)
                w.setParent(None)
                w.deleteLater()
        if not rows:
            e = mklabel(empty, "empty")
            e.setContentsMargins(8, 8, 8, 8)
            box.addWidget(e)
            return
        k = float(self.cfg.get("scale", 1.0))
        for i, (title, sub, cb) in enumerate(rows):
            r = DeskRow(title, sub)
            r.setProperty("first", "true" if i == 0 else "false")
            r.set_scale(k)
            r.clicked.connect(cb)
            box.addWidget(r)
            self._scaled.append(r)

    def _refresh_mind(self):
        if not hasattr(self, "mind_card"):
            return
        thought = desk_mind()
        self._mind = thought
        show = bool(thought) and thought != self.cfg.get("mind_dismissed", "")
        if show:
            t = self._theme()
            self.mind_head.setText(
                f"<span style='color:{t['accent']}'>●&nbsp;&nbsp;ON&nbsp;MY&nbsp;MIND</span>")
            self.mind_text.setText(thought)
        self.mind_card.setVisible(show)

    def _mind_tell(self):
        if getattr(self, "_mind", ""):
            self._ask(f"Tell me about what's on your mind: {self._mind}")

    def _mind_dismiss(self):
        self.cfg["mind_dismissed"] = getattr(self, "_mind", "")
        save_ui_config(self.cfg)
        self.mind_card.hide()

    def _refresh_desk(self):
        if not hasattr(self, "desk_cols"):
            return
        self._refresh_mind()
        n, items = desk_open()
        self.desk_heads["open"].setText(f"Open  \u00b7  {n}" if n else "Open")
        self._fill_desk("open", [
            (t, s, lambda t=t: self._prefill(f"Let's continue: {t}. "))
            for t, s in items], "Nothing open.")
        self._fill_desk("days", [
            (t, s, lambda t=t: self._prefill(f"What did we do on {t}?"))
            for t, s in desk_days()], "No days written yet.")
        self._fill_desk("ask", [
            ("Look at my screen", "what's on it, what's wrong", self._act_screen),
            ("What's in my inbox", "both Gmail accounts",
             lambda: self._ask("What's in my inbox?")),
            ("Hand Claude a task", "work mode on, then say or type it",
             self._act_work),
            ("Morning briefing", "open items, vitals, mail",
             lambda: self._ask("Give me my briefing.")),
        ])

    def _refresh_brains_line(self):
        """'● voice Gemini …      ● Claude Opus 5.5 · free' under the
        presence: who talks, who works, and whether Claude is free."""
        if not hasattr(self, "brains_line"):
            return
        import html as _html
        t = self._theme()
        brains = getattr(self, "_brains", None)
        pick = self.cfg.get("work_model", "opus 5.5").strip()
        work = ((brains[1] if brains and brains[1] else "")
                or self._work_model or pick).strip()
        work = work.title() if work.islower() else work
        busy = bool(self.goat and self.goat.busy) or bool(self.work_panel._t0)
        if self._claude_out:
            state = "out" + (f" \u00b7 back {self._claude_reset}"
                             if self._claude_reset else "")
        else:
            state = "working" if busy else "free"

        def part(col: str, who: str, name: str, tail: str = "") -> str:
            tail = f" \u00b7 {tail}" if tail else ""
            return (f"<span style='color:{col}'>\u25cf&nbsp; {who}</span>"
                    f"&nbsp;&nbsp;<span style='color:{t['dim']}'>"
                    f"{_html.escape(name)}{_html.escape(tail)}</span>")

        bits = []
        if brains and brains[0]:
            bits.append(part(t["accent"], "voice", brains[0]))
        bits.append(part(t["work"], "Claude", work, state))
        text = ("&nbsp;" * 10).join(bits)
        # v11: the top bar's chips say this; the line under the sphere goes
        core = bool(t.get("core"))
        self.brains_line.setVisible(not core)
        if hasattr(self, "chat_brains"):
            self.chat_brains.setVisible(not core)
        if text != self.brains_line.text():
            self.brains_line.setText(text)
        if hasattr(self, "chat_brains") and text != self.chat_brains.text():
            self.chat_brains.setText(text)
        self._brains_sig = (busy, self._claude_out)

    def _refresh_ambient(self):
        """The ambient line: what he's on, phone, RAM, battery, Claude's
        5-hour use. Every 5 s, only while Home is on screen (~3 ms)."""
        if (not hasattr(self, "ambient") or self._page != "home"
                or not self.isVisible() or self.isMinimized()):
            return
        parts = []
        try:
            import screen_hands
            me = os.getpid()
            for w in screen_hands.windows():
                title = (w.get("title") or "").strip()
                if (w.get("pid") == me or w.get("minimized")
                        or title in _AMBIENT_SKIP):
                    continue
                parts.append("on " + _desk_clip(title, 48))
                break
        except Exception:  # noqa: BLE001 — the line is a glance, never a crash
            pass
        ph = getattr(self.goat, "phone", None) if self.goat else None
        if ph is not None and getattr(ph, "clients", None):
            parts.append("phone linked")
        try:
            import psutil
            parts.append(f"RAM {psutil.virtual_memory().percent:.0f}%")
            bat = psutil.sensors_battery()
            if bat is not None:
                parts.append(f"battery {bat.percent:.0f}%"
                             + (", charging" if bat.power_plugged else ""))
        except Exception:  # noqa: BLE001
            pass
        if self._claude_out:
            parts.append("Claude out" + (f", back {self._claude_reset}"
                                         if self._claude_reset else ""))
        elif self._plan_fh is not None:
            parts.append(f"Claude {self._plan_fh}% of 5-hour")
        text = "     \u00b7     ".join(parts)
        if text != self.ambient.text():
            self.ambient.setText(text)

    def _build_chat(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        # v8 (mockup B): no header and no buttons over the conversation;
        # New chat is Ctrl N, Copy last reply is on Settings.

        # ---- the presence, docked over the conversation (v8: r 28 px) ----
        self.presence = Presence()
        self._themed.append(self.presence)
        lay.addWidget(self.presence)
        self.presence_caption = capsify(QLabel(""))
        self.presence_caption.setObjectName("orbCaption")
        self.presence_caption.setAlignment(Qt.AlignHCenter)
        lay.addWidget(self.presence_caption)
        self.chat_brains = ClickLabel("")
        self.chat_brains.setToolTip("Claude's work column — ctrl+j")
        self.chat_brains.clicked.connect(self.toggle_column)
        self.chat_brains.setObjectName("brainsLine")
        self.chat_brains.setTextFormat(Qt.RichText)
        self.chat_brains.setAlignment(Qt.AlignHCenter)
        lay.addWidget(self.chat_brains)

        # ---- the page: the conversation ----
        self.col = QVBoxLayout()
        self.col.setSpacing(12)
        self.col.setContentsMargins(*READ_MARGIN)
        self.col.addStretch(1)
        host = QWidget()
        host.setLayout(self.col)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(host)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        # Both fills off, or the viewport paints its own near-black over the
        # backdrop and the page reads as a faint band.
        self.scroll.viewport().setAutoFillBackground(False)
        host.setAutoFillBackground(False)
        # Yesterday's tail: repaint recent exchanges dimmed, so a restart
        # doesn't LOOK like amnesia (the engine resumes the session anyway).
        restored = self._load_transcript_tail()
        self.epigraph = None
        if not restored:
            self.epigraph = QLabel("Say the word.")
            self.epigraph.setObjectName("epigraph")
            self.epigraph.setAlignment(Qt.AlignHCenter)
            self.epigraph.setContentsMargins(0, 90, 0, 0)
            self.col.insertWidget(0, self.epigraph)
        # Follow mode: auto-scroll only while he's already at the bottom.
        self._pin = BottomFollow(self.scroll)
        lay.addWidget(self.scroll, 1)
        return page

    def _page_shell(self, title: str, sub: str):
        content = QWidget()
        lay = QVBoxLayout(content)
        lay.setContentsMargins(0, 0, 8, 40)
        lay.setSpacing(14)
        lay.addWidget(mklabel(title, "pageTitle"))
        if sub:
            lay.addWidget(mklabel(sub, "pageSub", wrap=True))
        return content, lay

    def _build_skills(self) -> QWidget:
        content, lay = self._page_shell(
            "Skills", "Playbooks Aeon follows for bigger jobs. Tap one to ask for it.")
        grid = CardGrid(spacing=12, min_w=280)
        self._scaled.append(grid)
        self._skill_cards = []
        for name, desc in _read_skills():
            c = Clickable("card")
            cl = QVBoxLayout(c)
            cl.setContentsMargins(16, 14, 16, 14)
            cl.setSpacing(6)
            h = QHBoxLayout()
            t = icon_label("skills", "icoTile")
            t.setFixedSize(34, 34)
            h.addWidget(t)
            h.addWidget(mklabel(name.replace("-", " ").title(), "cardTitle"), 1)
            cl.addLayout(h)
            d = mklabel((desc[:170] + "…") if len(desc) > 170 else desc,
                        "cardSub", wrap=True)
            cl.addWidget(d)
            cl.addStretch(1)
            c.setMinimumHeight(130)
            c.clicked.connect(lambda n=name: self._prefill(f"Use your {n} skill: "))
            grid.add(c)
            self._skill_cards.append(c)
        if not self._skill_cards:
            lay.addWidget(mklabel("No skills found in workspace/.claude/skills.", "empty"))
        lay.addWidget(grid)
        lay.addStretch(1)
        return self._scroll_page(content)

    def _build_files(self) -> QWidget:
        content, lay = self._page_shell(
            "Files", "Drop files anywhere on the window, paste an image with "
            "Ctrl+V, or pick them — Aeon reads them. Files it makes land here too.")
        bar = QHBoxLayout()
        for text, cb in (("Send a file…", self._pick_files),
                         ("Open inbox folder", lambda: self._open_path(INBOX))):
            b = QPushButton(text)
            b.setObjectName("actbtn")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(cb)
            bar.addWidget(b)
        bar.addStretch(1)
        lay.addLayout(bar)
        self.files_box = QVBoxLayout()
        self.files_box.setSpacing(14)
        lay.addLayout(self.files_box)
        lay.addStretch(1)
        return self._scroll_page(content)

    def _build_memory(self) -> QWidget:
        content, lay = self._page_shell(
            "Memory", "What Aeon keeps about you, this machine and itself "
            "(workspace/memory.md). Say “remember …” to add to it.")
        bar = QHBoxLayout()
        for text, cb in (("Open in editor", lambda: self._open_path(MEMORY_MD)),
                         ("Reload", self._refresh_memory)):
            b = QPushButton(text)
            b.setObjectName("actbtn")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(cb)
            bar.addWidget(b)
        self.memory_search = QLineEdit()
        self.memory_search.setObjectName("memSearch")
        self.memory_search.setPlaceholderText("Search memory…")
        self.memory_search.setClearButtonEnabled(True)
        self.memory_search.textChanged.connect(self._filter_memory)
        bar.addWidget(self.memory_search, 1)
        lay.addLayout(bar)
        # One card per note, newest first (2026-12-01: was the raw file).
        self.memory_box = QVBoxLayout()
        self.memory_box.setSpacing(10)
        lay.addLayout(self.memory_box)
        self._memory_cards: list[tuple[str, QWidget]] = []
        lay.addStretch(1)
        return self._scroll_page(content)

    def _build_tools(self) -> QWidget:
        content, lay = self._page_shell(
            "Tools", "What Aeon can actually do on this PC. Tap an example to "
            "put it in the message box.")
        grid = CardGrid(spacing=12, min_w=300)
        self._scaled.append(grid)
        for key, title, desc, examples in CAPABILITIES:
            c = QFrame()
            c.setObjectName("card")
            cl = QVBoxLayout(c)
            cl.setContentsMargins(16, 14, 16, 14)
            cl.setSpacing(8)
            h = QHBoxLayout()
            t = icon_label(key, "icoTile")
            t.setFixedSize(34, 34)
            h.addWidget(t)
            h.addWidget(mklabel(title, "cardTitle"), 1)
            cl.addLayout(h)
            cl.addWidget(mklabel(desc, "cardSub", wrap=True))
            ex = FlowLayout(spacing=6)
            for e in examples:
                b = QPushButton(e)
                b.setObjectName("chip")
                b.setCursor(Qt.PointingHandCursor)
                b.clicked.connect(lambda _=False, s=e: self._prefill(s))
                ex.addWidget(b)
            cl.addLayout(ex)
            cl.addStretch(1)
            grid.add(c)
        lay.addWidget(grid)
        lay.addStretch(1)
        return self._scroll_page(content)

    def _build_composer(self) -> QWidget:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        self.composer = QFrame()
        self.composer.setObjectName("composer")
        cl = self._composer_lay = QHBoxLayout(self.composer)
        cl.setSpacing(4)
        attach = self._attach_btn = QPushButton(IC["attach"])
        attach.setObjectName("cbtn")
        attach.setCursor(Qt.PointingHandCursor)
        attach.setToolTip("send a file — ctrl+o, or drop / paste it")
        attach.clicked.connect(self._pick_files)
        cl.addWidget(attach)
        # v11: the voice, drawn — his level while it listens, its own while
        # it speaks (VoiceWave).
        self.wave = VoiceWave()
        self._themed.append(self.wave)
        self._scaled.append(self.wave)
        cl.addWidget(self.wave)
        cl.addSpacing(4)
        self.input = QLineEdit()
        self.input.setObjectName("cmd")
        self.input.setPlaceholderText("Say it or type it…")
        self.input.returnPressed.connect(self._submit)
        cl.addWidget(self.input, 1)
        # Mic toggle lives on the composer — the single most-used switch of a
        # voice assistant stays one click away (usability pass 2026-07-12).
        self.mic_btn = QPushButton(IC["mic"])
        self.mic_btn.setObjectName("micbtn")
        self.mic_btn.setCursor(Qt.PointingHandCursor)
        self.mic_btn.setToolTip("microphone — click or ctrl+m to mute/unmute")
        self.mic_btn.clicked.connect(self.toggle_mic)
        cl.addWidget(self.mic_btn)
        send = self._send_btn = QPushButton(IC["send"])
        send.setObjectName("sendbtn")
        send.setCursor(Qt.PointingHandCursor)
        send.setToolTip("send — enter (ctrl+enter: working brain)")
        send.clicked.connect(self._submit)
        cl.addWidget(send)
        lay.addWidget(self.composer)

        # v8 (mockup A/B): under the box a quiet row of key hints; the chips
        # take its place only while the box has focus.
        self._under = QStackedWidget()
        self.hint_row = QLabel("")
        self.hint_row.setObjectName("hintRow")
        self.hint_row.setTextFormat(Qt.RichText)
        self.hint_row.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self._under.addWidget(self.hint_row)
        chip_host = QWidget()
        chips = FlowLayout(chip_host, spacing=8)
        self.chip_model = self._chip("", self._menu_model, "working brain")
        self.chip_effort = self._chip("", self._menu_effort, "thinking depth — ctrl+e")
        self.chip_work = self._chip("  Work mode", self._toggle_work_mode,
                                    "enter sends to the working brain (ctrl+enter always does)")
        self.chip_web = self._chip("  Web", lambda: self._prefill("Search the web for "),
                                   "ask about something live")
        self.chip_screen = self._chip("  Screen", self._act_screen, "what's on my screen?")
        self.chip_file = self._chip("  File", self._pick_files, "send a file — ctrl+o")
        self.chip_lang = self._chip("", self._menu_lang, "language — ctrl+l")
        self.chip_settings = self._chip("  Settings", self._open_settings,
                                        "API keys and the beginner guide")
        # Context-aware (2026-12-01): one chip that follows the app he was
        # last in (_refresh_context); hidden when nothing fits.
        self._ctx_prompt = ""
        self.chip_ctx = self._chip("", lambda: self._prefill(self._ctx_prompt), "")
        self.chip_ctx.hide()
        for c in (self.chip_ctx, self.chip_model, self.chip_effort, self.chip_work, self.chip_web,
                  self.chip_screen, self.chip_file, self.chip_lang, self.chip_settings):
            c.setFocusPolicy(Qt.NoFocus)     # a click keeps the box focused
            chips.addWidget(c)
        self._under.addWidget(chip_host)
        # The chips' flow layout answers height-for-width and the stack took
        # that as "give me the room" (the box floated mid-window). One row.
        self._under.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        lay.addWidget(self._under)
        self._under.setCurrentIndex(1)
        QApplication.instance().focusChanged.connect(self._composer_focus)
        # Labels the row can drop to icons when it would otherwise wrap.
        self._chip_labels = {c: c.text() for c in (self.chip_work, self.chip_web,
                                                   self.chip_screen, self.chip_file)}
        self._chips_all = (self.chip_ctx, self.chip_model, self.chip_effort, self.chip_work,
                           self.chip_web, self.chip_screen, self.chip_file,
                           self.chip_lang)
        # Centred, never wider than a readable box (COMPOSER_MAX_W).
        self._composer_box = box
        box.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        outer = QWidget()
        outer.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        ol = QHBoxLayout(outer)
        ol.setContentsMargins(0, 0, 0, 0)
        ol.addStretch(1)
        ol.addWidget(box, 100)
        ol.addStretch(1)
        return outer

    def _composer_focus(self, _old, now):
        """Chips in while the box has focus; a chip's menu popping up
        doesn't count as leaving."""
        if not hasattr(self, "_under") or isinstance(now, QMenu):
            return
        # 2026-12-01: the chips stay out, focus or not (they were easy
        # to miss); the hint row is only a fallback now.
        self._under.setCurrentIndex(1)

    def _composer_hints(self):
        """The key-hint row under the box, per page (mockup A vs B)."""
        if not hasattr(self, "hint_row"):
            return
        t = self._theme()
        if t.get("v12"):
            self.hint_row.setText("CTRL&nbsp;K&nbsp;&nbsp;·&nbsp;&nbsp;COMMANDS"
                                  if self._page == "home" else "")
            return
        if self._page == "home":
            pairs = (("Ctrl K", "commands"), ("Ctrl B", "the dot"),
                     ("Ctrl Enter", "hand to Claude"), ("Ctrl T", "theme"))
        else:
            pairs = (("Ctrl K", "commands"), ("Ctrl Enter", "hand to Claude"),
                     ("Esc", "back"))
        gap = "&nbsp;" * 9
        self.cmd_hint.setText(f"<span style='color:{t['dim']}'>Ctrl&nbsp;K</span>"
                              "&nbsp;&nbsp;&nbsp;commands")
        self.hint_row.setText(gap.join(
            f"<span style='color:{t['dim']}'>{k.replace(' ', '&nbsp;')}</span>"
            f"&nbsp;&nbsp;{v.replace(' ', '&nbsp;')}" for k, v in pairs))

    def _fit_chips(self, avail: int):
        """One row of chips, always. At 150% on a 1536px screen the row
        wrapped to THREE lines and the chat kept room for one message
        (2026-10-01); when the labels don't fit, the plain ones go icon-only
        — their tooltips still name them."""
        if not hasattr(self, "_chip_labels"):
            return
        self._chips_avail = avail
        eff = self.cfg.get("effort", "high")
        # Full model/language labels, as _refresh_side last wrote them.
        for c, full in getattr(self, "_chips_full", {}).items():
            c.setText(full)

        def dress(compact: bool):
            # ("slim", not "icon": that name is QPushButton's own icon
            # property, and setting it clobbered the icon.)
            self._chips_compact = compact
            for c, label in self._chip_labels.items():
                c.setText("" if compact else label)
            for c in self._chips_all:
                c.setProperty("slim", "true" if compact else "false")
                repolish(c)
            # The paperclip in the message box already sends a file.
            self.chip_file.setVisible(not compact)
            self.chip_effort.setText(f"  {eff}  ▾" if compact
                                     else f"  Thinking: {eff}  ▾")
            if compact:
                for c in (self.chip_model, self.chip_effort, self.chip_lang):
                    c.setText(" " + " ".join(c.text().split()))

        dress(False)
        shown = [c for c in self._chips_all if not c.isHidden()]
        need = sum(c.sizeHint().width() for c in shown) + 8 * (len(shown) - 1)
        if need > avail:
            dress(True)

    def _open_settings(self):
        """API keys + guide, its own process (packaged app, 2026-12-03)."""
        import subprocess
        subprocess.Popen([sys.executable, os.path.join(GOAT_ROOT, "python",
                                                        "settings_window.py")])

    def _chip(self, text: str, cb, tip: str) -> QPushButton:
        b = QPushButton(text)
        b.setObjectName("chip")
        b.setCursor(Qt.PointingHandCursor)
        b.setToolTip(tip)
        b.clicked.connect(cb)
        return b

    def _win_controls(self, row: QHBoxLayout) -> QPushButton:
        """Collapse · full screen · quit, into a row; returns the full-screen
        button (its glyph follows the window state)."""
        b_min = QPushButton(IC["min"])
        b_min.setObjectName("winbtn")
        # Collapse, not minimize: a voice assistant on the taskbar hides the
        # one thing worth seeing — whether it is listening (2026-09-14).
        b_min.setToolTip("collapse to a bubble — ctrl+b")
        b_min.clicked.connect(self.collapse)
        b_full = QPushButton(IC["max"])
        b_full.setObjectName("winbtn")
        b_full.setToolTip("fullscreen — f11")
        b_full.clicked.connect(self.toggle_fullscreen)
        b_close = QPushButton(IC["close"])
        b_close.setObjectName("winclose")
        b_close.setToolTip("quit Aeon")
        b_close.clicked.connect(QApplication.quit)
        for b in (b_min, b_full, b_close):
            row.addWidget(b)
        self._full_btns = getattr(self, "_full_btns", []) + [b_full]
        return b_full

    def _build_topbar(self) -> QWidget:
        """v8: the slim bar over the centre — search (Ctrl F), settings, and
        the window's buttons whenever Claude's column isn't out to hold them."""
        bar = QWidget()
        bl = self._topbar_lay = QHBoxLayout(bar)
        bl.setSpacing(8)
        # v12: the wordmark on the left; what Aeon is doing, in words, as
        # one capsule on the right (v11 had it on the left with the chips).
        self.wordmark = QLabel("")
        self.wordmark.setObjectName("wordmark")
        self.wordmark.setTextFormat(Qt.RichText)
        self.wordmark.hide()
        bl.addWidget(self.wordmark)
        pill = self.status_pill = QFrame()
        pill.setObjectName("statusPill")
        pl = self._pill_lay = QHBoxLayout(pill)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(8)
        self.status_dot = QLabel("\u25cf")
        self.status_dot.setObjectName("statusDot")
        pl.addWidget(self.status_dot)
        self.status_text = QLabel("")
        self.status_text.setObjectName("statusText")
        pl.addWidget(self.status_text)
        # v12 (2026-12-01): language + working brain ride in the same pill
        self.status_meta = QLabel("")
        self.status_meta.setObjectName("statusMeta")
        self.status_meta.setToolTip("language · working brain — ctrl+l / ctrl+j")
        pl.addWidget(self.status_meta)
        # the language it hears and who's at work (hidden in v12)
        self._chip_box = QWidget()
        cbl = QHBoxLayout(self._chip_box)
        cbl.setContentsMargins(0, 0, 0, 0)
        cbl.setSpacing(8)
        bl.addWidget(self._chip_box)
        self.lang_chip = QPushButton("")
        self.lang_chip.setObjectName("routeChip")
        self.lang_chip.setCursor(Qt.PointingHandCursor)
        self.lang_chip.setToolTip("language Aeon hears — ctrl+l")
        self.lang_chip.setFocusPolicy(Qt.NoFocus)
        self.lang_chip.clicked.connect(self.cycle_lang)
        cbl.addWidget(self.lang_chip)
        # who talks, who works: lit while that brain is the one at it
        self.talk_chip = QLabel("")
        self.talk_chip.setObjectName("brainChip")
        self.talk_chip.setTextFormat(Qt.RichText)
        self.talk_chip.setToolTip("the voice — answers conversation")
        self.work_chip = ClickLabel("")
        self.work_chip.setObjectName("brainChip")
        self.work_chip.setTextFormat(Qt.RichText)
        self.work_chip.setCursor(Qt.PointingHandCursor)
        self.work_chip.setToolTip("Claude's work column — ctrl+j")
        self.work_chip.clicked.connect(self.toggle_column)
        cbl.addWidget(self.talk_chip)
        cbl.addWidget(self.work_chip)
        self._status_sig = None
        bl.addStretch(1)
        bl.addWidget(pill)
        sf = self._search_frame = QFrame()
        sf.setObjectName("search")
        sl = self._search_lay = QHBoxLayout(sf)
        sl.setSpacing(8)
        sl.addWidget(icon_label("search", "ico"))
        self.search = QLineEdit()
        self.search.setObjectName("searchField")
        self.search.setPlaceholderText("Search conversations…")
        self.search.textChanged.connect(lambda _t: self._search_timer.start(220))
        sl.addWidget(self.search, 1)
        sl.addWidget(mklabel("Ctrl F", "kbd"))
        bl.addWidget(sf)
        # v8 (mockup A): the bar is only a hint; search shows on Ctrl F and
        # folds away again once it's empty and left. Settings is on the rail.
        sf.hide()
        self.search.editingFinished.connect(self._search_fold)
        self.cmd_hint = ClickLabel("")
        self.cmd_hint.setObjectName("topHint")
        self.cmd_hint.setTextFormat(Qt.RichText)
        self.cmd_hint.setCursor(Qt.PointingHandCursor)
        self.cmd_hint.setToolTip("commands — ctrl+k  ·  search — ctrl+f")
        self.cmd_hint.clicked.connect(self._show_cmd)
        bl.addWidget(self.cmd_hint)
        bl.addSpacing(16)
        self._center_ctl = QWidget()
        cl = QHBoxLayout(self._center_ctl)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(2)
        self.b_full = self._win_controls(cl)
        bl.addWidget(self._center_ctl)
        return bar

    def _build_side(self) -> QWidget:
        """v8 (design.md, mockup B): Claude's work column. Out of the way
        until Claude works; slides in from the right (240 ms) when a job
        starts and leaves a little after it ends. The column keeps its own
        width while the host's width animates, so nothing re-wraps mid-slide."""
        host = SlideHost()
        self.work_panel = WorkColumn(self)
        host.set_inner(self.work_panel)
        self._win_controls(self.work_panel.ctl_row)
        self.work_panel.close_link.clicked.connect(self.toggle_column)
        host.entered.connect(self._col_linger_stop)
        host.left.connect(self._col_linger_kick)
        self._col_anim = QVariantAnimation(self)
        self._col_anim.setDuration(240)
        self._col_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._col_anim.valueChanged.connect(self._col_step)
        self._col_anim.finished.connect(self._col_settled)
        self._col_linger = QTimer(self)
        self._col_linger.setSingleShot(True)
        self._col_linger.timeout.connect(self._col_maybe_close)
        host.setFixedWidth(0)
        host.hide()
        self._build_status_cards()
        return host

    def _side_row(self, icon: str, name: str, pill: str):
        """One Brains-card row: tile, name + pill, a sub line."""
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)
        tile = icon_label(icon, "icoTile")
        tile.setFixedSize(44, 44)
        self._extra_tiles = getattr(self, "_extra_tiles", []) + [tile]
        h.addWidget(tile)
        v = QVBoxLayout()
        v.setSpacing(2)
        nr = QHBoxLayout()
        nr.setSpacing(8)
        nm = mklabel(name, "modelName")
        nr.addWidget(nm)
        pl = mklabel(pill, "pill")
        nr.addWidget(pl)
        nr.addStretch(1)
        v.addLayout(nr)
        sub = mklabel("", "rowSub", wrap=True)
        v.addWidget(sub)
        h.addLayout(v, 1)
        return row, nm, pl, sub

    def _refresh_extras(self):
        """Helpers + Web Hands rows (Settings > Brains)."""
        if not hasattr(self, "helpers_pill"):
            return
        items = getattr(self, "_helpers_state", []) or []
        live = [h for h in items if h.get("state") == "running"]
        self.helpers_pill.setText(f"{len(live)} working" if live else "free")
        self.helpers_pill.setProperty("off", not live)
        if live:
            self.helpers_sub.setText(" \u00b7 ".join(
                f"#{h['id']} {h.get('task', '')[:40]}" for h in live[:3]))
        elif items:
            last = items[-1]
            self.helpers_sub.setText(f"last: #{last['id']} {last.get('task', '')[:50]} "
                                     f"\u2014 {last.get('state')}")
        else:
            self.helpers_sub.setText("a new job while Claude is busy runs here, "
                                     "at the same time (up to 3)")
        w = getattr(self, "_webhands", None) or {}
        up = bool(w.get("connected"))
        self.web_pill.setText("connected" if up else ("off" if not w.get("running", True)
                                                      else "not connected"))
        self.web_pill.setProperty("off", False)
        self.web_pill.setProperty("warn", not up)
        n, learned = int(w.get("routines") or 0), int(w.get("learned") or 0)
        rt = f"{n} routine{'s' if n != 1 else ''}" + (f" ({learned} learned)" if learned else "")
        if up:
            self.web_sub.setText(f"clicks pages in {w.get('browser') or 'your browser'} "
                                 f"by text, no screenshots \u00b7 {rt}")
        elif w:
            self.web_sub.setText("install once: python3 python/web_bridge.py install, "
                                 "then Load unpacked browser-ext/aeon-web \u00b7 " + rt)
        else:
            self.web_sub.setText("starting\u2026")
        for p in (self.helpers_pill, self.web_pill):
            repolish(p)

    def _build_status_cards(self):
        """The old right rail's instruments, now at the top of Settings
        (design.md: Brains card -> brains line + Settings, usage -> ambient
        line + full meters in Settings, System switches -> Settings)."""
        page = self.panel
        cards = QWidget()
        row = QHBoxLayout(cards)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(14)

        # Brains (2026-10-24, his order: "show this in the interface"): the
        # voice he talks to (Gemini) on top, the working brain doing the jobs
        # (Claude) under it — both named, both with their live state.
        mc = QFrame()
        mc.setObjectName("card")
        ml = self._model_lay = QVBoxLayout(mc)
        ml.setSpacing(8)
        self.brains_title = mklabel("Brains", "sectionTitle")
        ml.addWidget(self.brains_title)
        self.voice_row = QWidget()
        h = QHBoxLayout(self.voice_row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)
        self.voice_tile = icon_label("mic", "icoTile")
        h.addWidget(self.voice_tile)
        v = QVBoxLayout()
        v.setSpacing(2)
        nr = QHBoxLayout()
        nr.setSpacing(8)
        self.voice_name = mklabel("", "modelName")
        nr.addWidget(self.voice_name)
        self.voice_pill = mklabel("voice", "pillAcc")
        nr.addWidget(self.voice_pill)
        nr.addStretch(1)
        v.addLayout(nr)
        self.voice_sub = mklabel("talks with you · keeps an eye on Claude",
                                 "rowSub", wrap=True)
        v.addWidget(self.voice_sub)
        h.addLayout(v, 1)
        ml.addWidget(self.voice_row)
        self.voice_row.hide()        # shown once the engine says two brains
        h = QHBoxLayout()
        h.setSpacing(12)
        self.model_tile = icon_label("brain", "icoTile")
        h.addWidget(self.model_tile)
        v = QVBoxLayout()
        v.setSpacing(2)
        nr = QHBoxLayout()
        nr.setSpacing(8)
        self.model_name = mklabel("", "modelName")
        nr.addWidget(self.model_name)
        self.model_pill = mklabel("", "pillAcc")
        nr.addWidget(self.model_pill)
        nr.addStretch(1)
        v.addLayout(nr)
        self.model_sub = mklabel("", "rowSub", wrap=True)
        v.addWidget(self.model_sub)
        h.addLayout(v, 1)
        ml.addLayout(h)
        # Helpers + Aeon Web Hands (2026-12-13): what runs next to Claude,
        # and whether Aeon can drive his browser by text (no screenshots).
        self.helpers_row, self.helpers_name, self.helpers_pill, self.helpers_sub = \
            self._side_row("work", "Helpers", "side workers")
        ml.addWidget(self.helpers_row)
        self.web_row, self.web_name, self.web_pill, self.web_sub = \
            self._side_row("globe", "Web Hands", "checking")
        ml.addWidget(self.web_row)
        self._refresh_extras()
        opts = getattr(page, "brain_opts", None)
        if opts is not None:
            ml.addWidget(opts)
        ml.addStretch(1)
        row.addWidget(mc, 3)

        # Plan usage: 5-hour + weekly meters (fed by the "plan" event)
        pc = QFrame()
        pc.setObjectName("card")
        pl = self._plan_lay = QVBoxLayout(pc)
        pl.setSpacing(6)
        pl.addWidget(mklabel("Claude usage", "sectionTitle"))
        self._plan_bars = {}
        for key, name in (("fh", "5-hour"), ("wk", "Weekly")):
            lab = mklabel(name + " —", "rowSub")
            bar = QProgressBar()
            bar.setObjectName("planbar")
            bar.setRange(0, 100)
            bar.setTextVisible(False)
            pl.addWidget(lab)
            pl.addWidget(bar)
            self._plan_bars[key] = (lab, bar)
        pl.addStretch(1)
        row.addWidget(pc, 2)
        try:
            with open(os.path.join(GOAT_ROOT, ".plan_usage.json"),
                      encoding="utf-8") as f:
                _d = json.load(f)
            for _k, _v, _n in (("fh", _d["five_hour"], "5-hour"),
                               ("wk", _d["seven_day"], "Weekly")):
                self._plan_bars[_k][0].setText(f"{_n} {int(_v)}%")
                self._plan_bars[_k][1].setValue(int(_v))
        except Exception:
            pass

        # System switches, two to a row
        sc = QFrame()
        sc.setObjectName("card")
        sl2 = self._system_lay = QVBoxLayout(sc)
        sl2.setSpacing(0)
        sl2.addWidget(mklabel("System", "sectionTitle"))
        sl2.addSpacing(4)
        grid = QHBoxLayout()
        grid.setSpacing(14)
        cols = (QVBoxLayout(), QVBoxLayout())
        for c in cols:
            c.setSpacing(0)
            grid.addLayout(c, 1)
        self.sys_rows: dict[str, tuple] = {}
        for i, (key, icon, title, sub, cb) in enumerate((
                ("memory", "memory", "Memory", "Remembers your context",
                 lambda: self.show_page("memory")),
                ("voice", "volume", "Voice", "Talk naturally with Aeon",
                 lambda: self.set_voice_opt("off" if self.cfg.get("voice", True) else "on")),
                ("mic", "mic", "Microphone", "Hears you, even over music",
                 self.toggle_mic),
                ("bubble", "desktop", "Desktop bubble", "Always by your side",
                 self.collapse))):
            r = Clickable("row")
            r.setProperty("first", "true" if i < 2 else "false")
            rl = QHBoxLayout(r)
            tile = icon_label(icon, "icoTile")
            rl.addWidget(tile)
            v = QVBoxLayout()
            v.setSpacing(1)
            tr = QHBoxLayout()
            tr.setSpacing(8)
            tr.addWidget(mklabel(title, "rowTitle"))
            pill = mklabel("On", "pill")
            tr.addWidget(pill)
            tr.addStretch(1)
            v.addLayout(tr)
            v.addWidget(ElideLabel(sub, "rowSub"))
            rl.addLayout(v, 1)
            r.clicked.connect(cb)
            cols[i % 2].addWidget(r)
            self.sys_rows[key] = (r, rl, tile, pill)
        sl2.addLayout(grid)

        page.insert_top(cards)
        page.insert_top(sc)

    # ---- the work column: in while Claude works, out a little after ----
    COL_LINGER_MS = 10_000

    def _col_width(self) -> int:
        k = float(self.cfg.get("scale", 1.0))
        if getattr(self, "_floating", False):
            return min(round(330 * k), int(self.width() * 0.34))
        return min(round(SIDE_W * k), int(self.width() * 0.32))

    def _set_column(self, want: bool, animate: bool = True):
        if want and getattr(self, "_page", "") == "holo" and not self._side_pinned:
            return          # the Holo shows the job itself (show_page)
        if want == self._col_open:
            return
        self._col_open = want
        self._col_linger.stop()
        host = self.side
        self._col_anim.stop()
        end = self._col_width() if want else 0
        if want:
            host.set_full(self._col_width())
            host.show()
            if getattr(self, "_floating", False):
                self._place_card()
            else:
                self._center_ctl.hide()
        if not animate or not self.isVisible():
            host.setFixedWidth(end)
            self._col_settled()
            return
        self._col_anim.setStartValue(host.width() if host.isVisible() else 0)
        self._col_anim.setEndValue(end)
        self._col_anim.start()

    def _col_step(self, v):
        self.side.setFixedWidth(int(v))
        if getattr(self, "_floating", False):
            self._place_card()

    def _card_shown(self) -> bool:
        """Claude's floating card is on screen (it carries "working")."""
        side = getattr(self, "side", None)
        return bool(getattr(self, "_floating", False) and side is not None
                    and side.isVisible())

    def _place_card(self):
        """v12: Claude's card floats top-right over the room, under the
        top bar; Details lets it grow down to most of the window."""
        if not getattr(self, "_floating", False):
            return
        k = float(self.cfg.get("scale", 1.0))
        wp = self.work_panel
        top = self.center.mapTo(self.canvas, QPoint(0, 0)).y() + round(6 * k)
        room = self.canvas.height() - top - round(110 * k)
        h = (room if wp._details else min(room, wp.card_height()))
        h = max(round(120 * k), h)
        self.side.setFixedHeight(h)
        self.side.move(self.canvas.width() - self.side.width() - round(24 * k), top)
        self.side.raise_()

    def _apply_v12(self, t: dict):
        """Switch the v12 face on or off (theme flag "v12"): flat rail with
        four ghost icons, wordmark + capsule top bar, a quiet Home, the
        composer down to the box and send, Claude's column as a card."""
        on = bool(t.get("v12"))
        if not hasattr(self, "side"):
            return
        self.rail.flat = on
        self.rail._peek(self.rail.underMouse())
        self.presence_mini.setVisible(not on)
        for key, b in self.nav.items():
            b.setVisible(not on or key in ("home", "holo", "chat", "memory", "settings"))
            nl = getattr(self, "nav_labels", {}).get(key)
            if nl is not None:
                nl.cell.setVisible(not on or key in ("home", "holo", "chat", "memory",
                                                     "settings"))
        self.wordmark.setVisible(on)
        self.wordmark.setText(
            f"A&nbsp;E&nbsp;<span style='color:{t['work']}'>O</span>&nbsp;N")
        self._chip_box.setVisible(not on)
        self.cmd_hint.setVisible(not on and not self._search_frame.isVisible())
        self.ambient.setVisible(not on)
        self._desk_show()
        for b in (self._attach_btn, self.mic_btn):
            b.setVisible(not on)
        # v12: the greeting sits under the orb, like the mockup
        hl = self._home_lay
        for wdg in (self.hello, self.hello_sub):
            hl.removeWidget(wdg)
        want = hl.indexOf(self.home_state) + 1 if on else 1
        hl.insertWidget(want, self.hello_sub)
        hl.insertWidget(want, self.hello)
        if on != getattr(self, "_floating", False):
            self._floating = on
            if on:
                self._row.removeWidget(self.side)
                self.side.setParent(self.canvas)
                self.side.setVisible(self._col_open)
            else:
                self.side.setParent(None)
                self._row.addWidget(self.side)
                self.side.setFixedHeight(16777215)
                self.side.setMinimumHeight(0)
                self.side.setVisible(self._col_open)
            self.work_panel.set_card(on)
            if self._col_open:
                self._center_ctl.setVisible(on)
        self._place_card()

    def _col_settled(self):
        if not self._col_open:
            self.side.hide()
            self._center_ctl.show()
        self._place_card()
        self._fit_chips(self._center_avail())
        self._sync_aware()
        self._apply_measure()

    def _center_avail(self) -> int:
        k = float(self.cfg.get("scale", 1.0))
        col = (self.side.width() if self.side.isVisible()
               and not getattr(self, "_floating", False) else 0)
        return (self.width() - self.rail.width() - col
                - round((CENTER_MARGIN[0] + CENTER_MARGIN[2]) * k))

    def toggle_column(self):
        """Ctrl J, the brains line or the column's Hide: by hand."""
        if self._col_open:
            self._side_pinned = False
            self._col_dismissed = (self.work_panel.win_busy()
                                   or bool(self.work_panel._t0))
            self._set_column(False)
        else:
            self._side_pinned = True
            self._col_dismissed = False
            self._set_column(True)

    def _col_linger_kick(self, ms: int | None = None):
        if self._col_open and not self._side_pinned:
            self._col_linger.start(self.COL_LINGER_MS if ms is None else ms)

    def _col_linger_stop(self):
        self._col_linger.stop()

    def _col_maybe_close(self):
        wp = self.work_panel
        if (self._side_pinned or wp.needs_you() or wp._t0 or wp.win_busy()
                or wp.helpers_running()):
            return
        if self.side.underMouse():
            self._col_linger_kick(4000)
            return
        self._set_column(False)

    # =====================================================================
    # pages, greeting, recent, side cards
    # =====================================================================
    def show_page(self, key: str):
        if key not in self.pages:
            return
        if key != self._page:
            self._prev_page = self._page
        self._page = key
        self.stack.setCurrentWidget(self.pages[key])
        if getattr(self, "holo", None) is not None:
            self.holo.set_active(key == "holo")
            # The Holo carries the job itself: the work card would sit on
            # top of its telemetry, so it steps away there and comes back.
            if key == "holo":
                self._set_column(False)
            elif self._prev_page == "holo":
                self._auto_side()
        # v8 room: light pools where the presence sits on this page.
        self._glow_for_page()
        for k, b in self.nav.items():
            on = k == key
            b.setProperty("on", "true" if on else "false")
            repolish(b)
            nl = getattr(self, "nav_labels", {}).get(k)
            if nl is not None:
                nl.setProperty("on", "true" if on else "false")
                repolish(nl)
        self._paint_nav_icons()
        self.rail.set_page(key, self._theme()["accent"])
        self._composer_hints()
        self._sync_aware()
        if key == "home":
            self._refresh_desk()
            QTimer.singleShot(0, self._refresh_ambient)
        if key == "files":
            self._refresh_files()
        elif key == "memory":
            self._refresh_memory()
        elif key == "chat":
            QTimer.singleShot(0, self._pin.snap)
        self._auto_side()

    def _glow_for_page(self):
        key = self._page
        if key == "home":
            hp = self.home_presence
            y = hp.mapTo(self.canvas, QPoint(0, hp.height() // 2)).y()
            frac = y / max(1, self.canvas.height()) if hp.isVisible() else 0.28
            self.canvas.set_glow(min(0.45, max(0.15, frac)), 0.17)
        elif key == "chat":
            self.canvas.set_glow(0.10, 0.13)
        else:
            self.canvas.set_glow(0.18, 0.05)

    def _paint_nav_icons(self):
        t = self._theme()
        k = float(self.cfg.get("scale", 1.0))
        px = round(18 * k)
        v12 = bool(t.get("v12"))
        for key, b in self.nav.items():
            on = key == self._page
            if v12:
                b.setIcon(line_icon(key, t["work"] if on else t["faint"], px, on))
            else:
                b.setIcon(glyph_icon(key, t["paper"] if on else t["dim"], px))
            b.setIconSize(QSize(px, px))

    def _spark(self, back: bool = False):
        for pr in (self.home_presence, self.presence, self.presence_mini):
            pr.spark(back)

    def _auto_side(self):
        """The column is out while Claude works (unless he hid it), while
        its report waits on him, or while he keeps it open by hand."""
        wp = self.work_panel
        busy = wp.win_busy() or bool(wp._t0)
        if (busy and not self._col_dismissed) or wp.needs_you() or self._side_pinned:
            self._set_column(True)

    def _refresh_greeting(self):
        h = time.localtime().tm_hour
        ka = self.cfg.get("lang") == "ka"
        if ka:
            hi = ("დილა მშვიდობისა" if 5 <= h < 12 else
                  "გამარჯობა" if 12 <= h < 18 else "საღამო მშვიდობისა")
            name = "გიორგი"   # no "Sir" (his order 2026-11-22)
        else:
            hi = ("Up late" if h < 5 else "Good morning" if h < 12 else
                  "Good afternoon" if h < 18 else "Good evening")
            name = "Giorgi"   # no "Sir" (his order 2026-11-22)
            sub = ""
        # v8: one quiet line under the greeting, day · time · where he is.
        sub = time.strftime("%A, %d %B  \u00b7  %H:%M").replace(" 0", " ")
        city = self.cfg.get("city", "Essen")
        if city:
            sub += f"  \u00b7  {city}"
        self.hello.setText(f"{hi}, {name}.")
        self.hello_sub.setText(sub)

    def _transcript(self) -> list:
        """All exchanges on disk, oldest first, cached by mtime."""
        try:
            mt = os.path.getmtime(TRANSCRIPT)
        except OSError:
            return []
        if self._tx_cache[0] == mt:
            return self._tx_cache[1]
        rows = []
        try:
            with open(TRANSCRIPT, encoding="utf-8", errors="replace") as f:
                for line in f:
                    try:
                        ex = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(ex, dict) and (ex.get("user") or "").strip():
                        rows.append(ex)
        except OSError:
            return []
        self._tx_cache = (mt, rows)
        return rows

    def _refresh_recent(self):
        q = self.search.text().strip().lower() if hasattr(self, "search") else ""
        rows = list(reversed(self._transcript()))
        # v8: Home shows his desk; search results take its place while he
        # types in the search box, and give it back when the box is empty.
        self.recent_card.setVisible(bool(q))
        self._desk_show(q)
        if not q:
            self._refresh_desk()
            return
        if self._page != "home":
            self.show_page("home")
        rows = [r for r in rows if q in (r.get("user") or "").lower()
                or q in (r.get("reply") or "").lower()][:20]
        self.recent_title.setText(f"Results for “{self.search.text().strip()}”")
        while self.recent_box.count():
            it = self.recent_box.takeAt(0)
            w = it.widget()
            if w is not None:
                if w in self._scaled:
                    self._scaled.remove(w)
                w.setParent(None)
                w.deleteLater()
        if not rows:
            e = mklabel("Nothing matches." if q else
                        "No conversations yet — say the word.", "empty")
            e.setContentsMargins(12, 10, 12, 12)
            self.recent_box.addWidget(e)
            return
        k = float(self.cfg.get("scale", 1.0))
        for i, ex in enumerate(rows):
            user = _sentence_case(ex.get("user", ""))
            reply = " ".join((ex.get("reply") or "").split())
            r = ListRow(_topic_icon(user + " " + reply[:120]), user, reply,
                        _ago(ex.get("t", 0)), more=True)
            r.setProperty("first", "true" if i == 0 else "false")
            r.set_scale(k)
            r.clicked.connect(lambda e=ex: self._open_exchange(e))
            r.more_btn.clicked.connect(lambda _=False, e=ex, b=r.more_btn:
                                       self._exchange_menu(e, b))
            self.recent_box.addWidget(r)
            self._scaled.append(r)

    def _exchange_menu(self, ex: dict, anchor: QWidget):
        m = QMenu(self)
        m.addAction("Ask again", lambda: self._ask(ex.get("user", "")))
        m.addAction("Copy question", lambda: QApplication.clipboard().setText(
            ex.get("user", "")))
        m.addAction("Copy reply", lambda: QApplication.clipboard().setText(
            ex.get("reply", "")))
        m.exec(anchor.mapToGlobal(QPoint(0, anchor.height())))

    def _open_exchange(self, ex: dict):
        """Show a past exchange in the conversation: scroll to it if it is on
        the page, otherwise lay it in above the loaded tail."""
        self.show_page("chat")
        want = " ".join((ex.get("user") or "").split())
        for i in range(self.col.count()):
            w = self.col.itemAt(i).widget()
            if (w is not None and w.objectName() in ("youOld", "youNow")
                    and " ".join(w.text().split()) == want):
                QTimer.singleShot(40, lambda w=w: self.scroll.ensureWidgetVisible(w, 0, 60))
                return
        you = self._make_line(want, "youOld")
        self.col.insertWidget(0, you, 0, Qt.AlignRight)
        reply = (ex.get("reply") or "").strip()
        if reply:
            self.col.insertWidget(1, self._make_line(reply, "replyOld"))
        QTimer.singleShot(40, lambda: self.scroll.verticalScrollBar().setValue(0))

    def _refresh_files(self):
        while self.files_box.count():
            it = self.files_box.takeAt(0)
            w = it.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        inbox = []
        try:
            for name in os.listdir(INBOX):
                p = os.path.join(INBOX, name)
                if os.path.isfile(p):
                    inbox.append(p)
        except OSError:
            pass
        inbox.sort(key=lambda p: os.path.getmtime(p), reverse=True)
        k = float(self.cfg.get("scale", 1.0))
        for title, paths in (("Made by Aeon", self._made_files[::-1]),
                             ("Sent to Aeon", self._sent_files[::-1]),
                             ("Inbox", inbox[:40])):
            card = QFrame()
            card.setObjectName("card")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(8, 12, 8, 8)
            cl.setSpacing(0)
            hd = mklabel(title, "sectionTitle")
            hd.setContentsMargins(10, 0, 0, 6)
            cl.addWidget(hd)
            if not paths:
                e = mklabel("Nothing yet.", "empty")
                e.setContentsMargins(10, 4, 0, 8)
                cl.addWidget(e)
            for i, p in enumerate(paths):
                ext = os.path.splitext(p)[1].lower()
                key = ("photo" if ext in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp")
                       else "video" if ext in (".mp4", ".mov", ".mkv", ".webm")
                       else "code" if ext in (".py", ".js", ".ts", ".tsx", ".json", ".html",
                                              ".css", ".ps1", ".md")
                       else "doc")
                try:
                    when = _ago(os.path.getmtime(p))
                except OSError:
                    when = "missing"
                r = ListRow(key, os.path.basename(p), os.path.dirname(p), when)
                r.setProperty("first", "true" if i == 0 else "false")
                r.set_scale(k)
                r.clicked.connect(lambda p=p: self._reveal(p))
                cl.addWidget(r)
            self.files_box.addWidget(card)

    def _refresh_memory(self):
        while self.memory_box.count():
            it = self.memory_box.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        self._memory_cards = []
        try:
            with open(MEMORY_MD, encoding="utf-8") as f:
                notes = memory_notes(f.read())
        except OSError:
            notes = [("", "memory.md isn't there yet.")]
        k = float(self.cfg.get("scale", 1.0))
        for date, body in notes:
            card = QFrame()
            card.setObjectName("card")
            cl = QHBoxLayout(card)
            cl.setContentsMargins(round(18 * k), round(12 * k), round(18 * k), round(12 * k))
            cl.setSpacing(round(16 * k))
            d = mklabel(date or "—", "clock")
            d.setFixedWidth(round(82 * k))
            d.setAlignment(Qt.AlignLeft | Qt.AlignTop)
            cl.addWidget(d, 0, Qt.AlignTop)
            t = QLabel(body)
            t.setObjectName("doc")
            t.setTextFormat(Qt.PlainText)
            t.setWordWrap(True)
            t.setTextInteractionFlags(Qt.TextSelectableByMouse)
            cl.addWidget(t, 1)
            self.memory_box.addWidget(card)
            self._memory_cards.append(((date + " " + body).lower(), card))
        self._filter_memory(self.memory_search.text())

    def _filter_memory(self, text: str):
        words = text.lower().split()
        for hay, card in getattr(self, "_memory_cards", []):
            card.setVisible(all(w in hay for w in words))

    def _refresh_side(self):
        """Active brain + System pills from the live config/engine."""
        self._refresh_brains_line()
        # Auto brain (2026-10-01): the card names the brain answering NOW
        # (Sonnet 5.5 for talk and simple tasks, his pick for code and
        # serious questions); the chip stays his pick — it is a selector.
        pick = self.cfg.get("work_model", "opus 5.5").strip()
        name = (self._work_model or pick).strip()
        self.model_name.setText(name.title() if name.islower() else name)
        eff = self.cfg.get("effort", "high")
        live = getattr(self, "_turn_brain", None)
        self.model_pill.setText(live[2] if live else eff)
        brains = getattr(self, "_brains", None)
        if brains and brains[0]:
            # Two brains: voice row on top, Claude's row under it.
            voice, work, note = brains
            self.voice_row.show()
            self.voice_name.setText(voice)
            g = self.goat
            if g is not None and getattr(g, "talk_busy", False):
                self.voice_pill.setText("thinking")
            elif g is not None and g.audio.is_tts_playing:
                self.voice_pill.setText("speaking")
            else:
                self.voice_pill.setText("voice")
            self.voice_sub.setText(getattr(self, "_voice_note", "")
                                   or "talks with you · keeps an eye on Claude")
            self.model_name.setText(work or name.title())
            bits = ["does the work"]
            wp = self.work_panel
            if wp._t0:
                bits.append("working " + wp._elapsed_str())
                if getattr(wp, "_last_step", ""):
                    bits.append(wp._last_step[:60])
            else:
                bits.append("free")
            if note:
                bits.append(note)
            if self._claude_out:
                bits = ["Out of usage" + (f" — back at {self._claude_reset}"
                                          if self._claude_reset else "")]
            self.model_sub.setText(" · ".join(bits))
        elif live:
            big = pick.title().replace(" ", "\u00a0")   # never split a name
            bits = [{"talk": "Auto · talking",
                     "task": "Auto · simple task",
                     "deep": "Auto · code & serious work"}.get(live[1], "Auto")]
            if live[1] != "deep":
                bits.append(f"{big} takes the hard work")
        else:
            bits = [f"Thinks at {eff}"]
        if not (brains and brains[0]):
            if self.cfg.get("hard_model") and not live:
                bits.append(f"hard tasks: {self.cfg['hard_model'].title()}")
            if self._claude_out:
                bits = ["Out of usage" + (f" — back at {self._claude_reset}"
                                          if self._claude_reset else "")]
            self.model_sub.setText(" · ".join(bits))
        self.chip_model.setText("  " + (pick.title() if pick.islower() else pick) + "  ▾")
        self.chip_effort.setText(f"  {eff}  ▾" if getattr(self, "_chips_compact", False)
                                 else f"  Thinking: {eff}  ▾")
        lang = next((l for l, c in LANGS.items() if c == self.cfg.get("lang")), "english")
        self.chip_lang.setText("  " + {"english": "EN", "ქართული": "KA",
                                       "ორივე": "EN + KA"}.get(lang, lang) + "  ▾")
        self._chips_full = {self.chip_model: self.chip_model.text(),
                            self.chip_lang: self.chip_lang.text()}
        if hasattr(self, "_chips_avail"):
            self._fit_chips(self._chips_avail)   # labels just reset to full
        muted = bool(self.goat and self.goat.mic_muted)
        states = {
            "memory": (os.path.exists(MEMORY_MD), "On", "Off"),
            "voice": (bool(self.cfg.get("voice", True)), "On", "Off"),
            "mic": (not muted, "Live", "Muted"),
            "bubble": (True, "Ctrl+B", ""),
        }
        for key, (on, yes, no) in states.items():
            pill = self.sys_rows[key][3]
            pill.setText(yes if on else no)
            pill.setProperty("off", "false" if on else "true")
            pill.setProperty("warn", "true" if (key == "mic" and not on) else "false")
            repolish(pill)
        self._paint_chip_icons()

    def _paint_chip_icons(self):
        t = self._theme()
        k = float(self.cfg.get("scale", 1.0))
        px = round(15 * k)
        for chip, key in ((self.chip_model, "brain"), (self.chip_effort, "bolt"),
                          (self.chip_work, "work"), (self.chip_web, "globe"),
                          (self.chip_screen, "eye"), (self.chip_file, "doc"),
                          (self.chip_lang, "lang")):
            chip.setIcon(glyph_icon(key, t["accent2"] if key in ("brain", "work")
                                    and (key == "brain" or self._work_mode) else t["dim"], px))
            chip.setIconSize(QSize(px, px))

    def _theme(self) -> dict:
        return {**THEMES.get(self._theme_name, THEMES["midnight"]),
                **(self.cfg.get("colors") or {})}

    # ---- composer actions ----
    def _prefill(self, text: str):
        if self._page not in ("home", "chat"):
            self.show_page("home")
        self.input.setText(text)
        self.input.setFocus()
        self.input.end(False)

    def _ask(self, text: str):
        text = (text or "").strip()
        if text and self.on_submit:
            self.on_submit(text)

    def _act_work(self):
        self._set_work_mode(True)
        self.input.setFocus()

    def _act_screen(self):
        ka = self.cfg.get("lang") == "ka" or (
            self.cfg.get("lang") == "auto" and self._turnlang == "ka")
        self._ask("რა მაქვს ახლა ეკრანზე?" if ka else "What's on my screen right now?")

    def _toggle_work_mode(self):
        self._set_work_mode(not self._work_mode)
        self.input.setFocus()

    def _set_work_mode(self, on: bool):
        self._work_mode = bool(on)
        self.chip_work.setProperty("on", "true" if on else "false")
        repolish(self.chip_work)
        self.composer.setProperty("work", "true" if on else "false")
        repolish(self.composer)
        self.input.setPlaceholderText(
            "Give Aeon a task — it works it end to end" if on
            else "Message Aeon — or just say the word")
        self._paint_chip_icons()

    def _popup(self, anchor: QWidget, items: list, current: str, cb):
        m = QMenu(self)
        for label in items:
            a = m.addAction(("✓  " if label == current else "     ") + label)
            a.triggered.connect(lambda _=False, v=label: cb(v))
        m.exec(anchor.mapToGlobal(QPoint(0, -m.sizeHint().height() - 6)))

    def _menu_model(self):
        self._popup(self.chip_model, WORK_OPTS, self.cfg.get("work_model"),
                    self.set_work_opt)

    def _menu_effort(self):
        self._popup(self.chip_effort, EFFORT_OPTS, self.cfg.get("effort"),
                    self.set_effort_opt)

    def _menu_lang(self):
        cur = next((l for l, c in LANGS.items() if c == self.cfg.get("lang")), "")
        self._popup(self.chip_lang, list(LANGS), cur, self.set_lang_opt)

    def _open_path(self, path: str):
        try:
            if not (os.path.isdir(path) or os.path.exists(path)):
                os.makedirs(path, exist_ok=True)
            if sys.platform == "win32":
                os.startfile(path)  # noqa: S606 — his own files, his own shell
            else:
                import plat_linux
                if not plat_linux.open_path(path):
                    raise OSError("no xdg-open")
        except OSError:
            self._on_event("status", "couldn't open " + os.path.basename(path))

    def _reveal(self, path: str):
        try:
            if sys.platform == "win32":
                subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
            else:   # Files (Nautilus) selects it through the FileManager1 D-Bus API
                import plat_linux
                uri = "file://" + os.path.abspath(path)
                if not plat_linux.ok(["gdbus", "call", "--session", "--dest",
                                      "org.freedesktop.FileManager1", "--object-path",
                                      "/org/freedesktop/FileManager1", "--method",
                                      "org.freedesktop.FileManager1.ShowItems",
                                      f"['{uri}']", ""]):
                    plat_linux.open_path(os.path.dirname(os.path.abspath(path)))
        except OSError:
            pass

    # ---- window controls ----
    # ---- collapsed bubble ----
    def collapse(self):
        """Put the window away and leave GOAT on screen as a dot."""
        if self.bubble.isVisible():
            return
        self._save_geometry()          # remember the box before it goes
        self.bubble.place(self.cfg.get("bubble"))
        self.bubble.set_state(self._statew)
        self.bubble.set_unread(False)
        if (isinstance(self.bubble, Island) and self.goat is not None
                and self.goat.busy and self.work_panel._t0):
            # folding mid-job: the island picks the job up where it is
            self.bubble.work_start("")
            self.bubble._job_t0 = time.monotonic() - (time.time() - self.work_panel._t0)
            self.bubble.work_step(_step_words(self.work_panel._last_step)[0]
                                  if self.work_panel._last_step else "")
        self.bubble.show()
        self.bubble.raise_()
        pin_topmost(self.bubble)
        x11_sticky(self.bubble)
        self._keeper.start()
        self._collapsing = True        # hide() fires changeEvent; don't recurse
        try:
            if sys.platform.startswith("linux"):
                # Linux: stay minimized, never withdrawn — the dock icon, alt-tab and the
                # overview keep a way back even if the island is out of sight (2026-11-27).
                if not self.isMinimized():
                    self.showMinimized()
            else:
                self.hide()
        finally:
            self._collapsing = False

    def expand(self):
        """Back to the full window, exactly where it was."""
        self.bubble.set_unread(False)
        self._keeper.stop()
        self.pop.hide()
        self.bubble.hide()
        self._collapsing = True
        try:
            if self.isMinimized():     # keep maximized / full screen as it was
                self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
            self.show()
        finally:
            self._collapsing = False
        self.raise_()
        self.activateWindow()
        self.input.setFocus()

    def toggle_bubble(self):
        self.expand() if self.bubble.isVisible() else self.collapse()

    def _sync_live(self):
        """Live window up while a work turn runs and the main window is off
        screen (aside, collapsed, minimized); down otherwise. Off entirely
        with cfg live_window = "off"."""
        live = self.live
        if not live.active:
            live.reveal(False)
            self._live_check.stop()
            return
        if (live._state == "working" and self.goat is not None
                and not self.goat.busy):
            live.done()           # a cut turn never sends work_done
        main_shown = self.isVisible() and not self.isMinimized()
        live.reveal(self.cfg.get("live_window", "on") != "off" and live.worked
                    and not main_shown)

    def _keep_bubble_up(self):
        if not self.bubble.isVisible():
            self._keeper.stop()
            return
        if self.bubble._press is None:      # never fight his drag
            self.bubble.place(self.cfg.get("bubble"))
        pin_topmost(self.bubble)
        if self.pop.isVisible():
            self.pop.follow(self.bubble.frameGeometry())
            pin_topmost(self.pop)

    def _save_bubble_pos(self):
        self.cfg["bubble"] = [self.bubble.x(), self.bubble.y()]
        save_ui_config(self.cfg)

    def _save_live_pos(self):
        if self.live.pos_saved is None:
            self.cfg.pop("live_pos", None)
        else:
            self.cfg["live_pos"] = list(self.live.pos_saved)
        save_ui_config(self.cfg)

    def changeEvent(self, ev):
        """Minimizing by any route — taskbar, Win+D, shake — collapses too.

        Qt reports the state change after the fact, so the collapse is queued
        to the next event-loop turn rather than run inside the handler.
        """
        super().changeEvent(ev)
        if ev.type() == QEvent.WindowStateChange:
            for b in getattr(self, "_full_btns", []):
                b.setText(IC["restore"] if (self.isFullScreen()
                                            or self.isMaximized()) else IC["max"])
            if not self.isFullScreen():
                QTimer.singleShot(0, self._native_frame)   # fullscreen exit resets it
        if (ev.type() == QEvent.WindowStateChange and self.isMinimized()
                and not self._collapsing and not self.bubble.isVisible()):
            QTimer.singleShot(0, self.collapse)
        elif (ev.type() == QEvent.WindowStateChange and not self.isMinimized()
              and not self._collapsing and self.isVisible() and self.bubble.isVisible()):
            QTimer.singleShot(0, self._unfolded)   # brought back from the dock / alt-tab

    def _unfolded(self):
        """The window came back by the desktop's route, not the island: fold the island."""
        if self.isMinimized() or not self.isVisible() or not self.bubble.isVisible():
            return
        self.bubble.set_unread(False)
        self._keeper.stop()
        self.pop.hide()
        self.bubble.hide()

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def _show_cmd(self):
        """Ctrl K (mockup C): the command palette. Typing anywhere or "/"
        goes to the message box instead (keyPressEvent)."""
        if self.palette.isVisible() and self.palette.mode == "all":
            self.palette.close_palette()
        else:
            self.palette.open("all")

    def _show_search(self):
        """Ctrl F: the same palette, scoped to past conversations."""
        if self.palette.isVisible() and self.palette.mode == "chat":
            self.palette.close_palette()
        else:
            self.palette.open("chat")

    def _palette_closed(self):
        if self._page in ("home", "chat") and QApplication.focusWidget() in (None, self):
            self.input.setFocus()

    def _room_rect(self) -> QRect:
        """The centre room (the page stack) in window coordinates."""
        st = self.stack
        return QRect(st.mapTo(self, QPoint(0, 0)), st.size())

    def _pcard_box(self) -> QRect:
        """Where a proactive card sits: bottom-right of the room, just above
        the composer (or the room's floor on pages without one)."""
        k = float(self.cfg.get("scale", 1.0))
        room = self._room_rect()
        right = room.right() - round(28 * k)
        bottom = room.bottom() - round(24 * k)
        c = self.composer
        if c.isVisible():
            bottom = c.mapTo(self, QPoint(0, 0)).y() - round(16 * k)
        return QRect(QPoint(room.left(), room.top()), QPoint(right, bottom))

    def proactive(self, text: str, kicker: str = "Aeon", tone: str = "accent",
                  actions: list | None = None, key: str = ""):
        """Say something quietly on screen (design.md motion rules)."""
        if self.bubble.isVisible():
            if isinstance(self.bubble, Island) and text:
                # folded: the note drops out of the island instead
                self.bubble.notify(text, kicker, tone)
            return          # collapsed: the dot's own card already speaks
        self.pcard.push(text, kicker, tone, actions, key)

    def _palette_entries(self, mode: str) -> list:
        if mode == "chat":
            out = []
            for ex in list(reversed(self._transcript()))[:400]:
                user = _sentence_case(" ".join((ex.get("user") or "").split()))
                reply = " ".join((ex.get("reply") or "").split())
                out.append(Entry("Conversations", user[:160], _ago(ex.get("t", 0)),
                                 lambda e=ex: self._open_exchange(e),
                                 extra=reply[:600], sub=reply[:200]))
            return out
        A, S, K, P = "Actions", "Settings", "Skills", "Pages"
        g = self.goat
        muted = bool(g and g.mic_muted)
        e = [
            Entry(A, "Restart Aeon", "action", self.restart_goat, "reload reboot goat"),
            Entry(A, "New chat", "Ctrl N", self.new_chat, "fresh clear reset"),
            Entry(A, "Unmute the mic" if muted else "Mute the mic", "Ctrl M",
                  self.toggle_mic, "microphone listen quiet"),
            Entry(A, "Search conversations", "Ctrl F",
                  lambda: self.palette.open("chat"), "history find"),
            Entry(A, "Send a file", "Ctrl O", self._pick_files, "attach upload image"),
            Entry(A, "Collapse to the dot", "Ctrl B", self.toggle_bubble,
                  "bubble minimise hide small"),
            Entry(A, "Claude's work column", "Ctrl J", self.toggle_column,
                  "activity log steps worker panel"),
            Entry(A, "Full screen", "F11", self.toggle_fullscreen, "maximise"),
        ]
        for name in THEME_ORDER:
            cur = "  (on)" if name == self._theme_name else ""
            e.append(Entry(S, f"Theme · {name.capitalize()}{cur}", "Ctrl T",
                           lambda n=name: self.set_theme_opt(n), "colour color look"))
        for lv in EFFORT_OPTS:
            cur = "  (on)" if lv == self.cfg.get("effort") else ""
            e.append(Entry(S, f"Thinking · {lv}{cur}", "Ctrl E",
                           lambda v=lv: (self.set_effort_opt(v),
                                         self.work_panel.set_effort(v),
                                         self.panel.refresh()),
                           "effort depth claude"))
        for label, code in LANGS.items():
            cur = "  (on)" if code == self.cfg.get("lang") else ""
            e.append(Entry(S, f"Language · {label}{cur}", "Ctrl L",
                           lambda l=label: (self.set_lang_opt(l), self.panel.refresh()),
                           f"{code} english georgian bilingual"))
        for size in TEXT_SIZES:
            cur = "  (on)" if size == self.cfg.get("text") else ""
            e.append(Entry(S, f"Text size · {size}{cur}", "setting",
                           lambda v=size: self.set_text_opt(v), "font reply"))
        for label in UI_SCALES:
            e.append(Entry(S, f"Zoom · {label}", "setting",
                           lambda v=label: self.set_scale_opt(v), "scale size ui"))
        wake = bool(self.cfg.get("wake"))
        e.append(Entry(S, "Wake word · " + ("off" if wake else "on"), "setting",
                       lambda v=("off" if wake else "on"): self.set_wake_opt(v),
                       "goat name hotword"))
        top = bool(self.cfg.get("ontop"))
        e.append(Entry(S, "Keep on top · " + ("off" if top else "on"), "setting",
                       lambda v=("normal" if top else "on top"): self.set_ontop_opt(v),
                       "pin float always"))
        e.append(Entry(S, "All settings", "Ctrl ,", lambda: self.show_page("settings"),
                       "preferences options"))
        for name, desc in _read_skills():
            e.append(Entry(K, name, "skill",
                           lambda n=name: self._prefill(f"Use the {n} skill: "),
                           desc[:300]))
        for key, label in (("home", "Home"), ("chat", "Chat"), ("skills", "Skills"),
                           ("files", "Files"), ("memory", "Memory"),
                           ("tools", "Tools"), ("settings", "Settings")):
            if key in self.pages:
                e.append(Entry(P, label, "page", lambda k=key: self.show_page(k)))
        return e

    def _search_fold(self):
        if not self.search.text() and not self.search.hasFocus():
            self._search_frame.hide()
            self.cmd_hint.setVisible(not self._theme().get("v12"))

    def _escape(self):
        if self.palette.isVisible():
            self.palette.close_palette()
        elif self.pcard.showing():
            self.pcard.dismiss()
        elif self.search.hasFocus():
            if self.search.text():
                self.search.clear()
            else:
                self.search.clearFocus()
                self._search_fold()
        elif self.input.hasFocus() and self.input.text():
            self.input.clear()
        elif self.input.hasFocus():
            self.input.clearFocus()
        elif self.goat and self.goat.tts.speaking():
            # Keyboard barge-in: esc shuts GOAT up mid-sentence.
            self.goat.tts.cancel()
            self._on_event("status", "quieted")
        elif self._page not in ("home", "chat"):
            self.show_page(self._prev_page if self._prev_page != self._page else "home")
        elif self.isFullScreen():
            self.showNormal()

    def toggle_mic(self):
        """Composer mic button / system card / ctrl+m — one switch."""
        if not self.goat:
            return
        self.set_mic_opt("live" if self.goat.mic_muted else "muted")

    def _refresh_mic_btn(self):
        muted = bool(self.goat and self.goat.mic_muted)
        self.mic_btn.setText(IC["mute"] if muted else IC["mic"])
        self.mic_btn.setProperty("muted", "true" if muted else "false")
        repolish(self.mic_btn)
        if hasattr(self, "sys_rows"):
            self._refresh_side()

    # ---- theme / appearance ----
    def apply_theme(self, name: str):
        base = THEMES.get(name) or THEMES["midnight"]
        # Live per-part color overrides GOAT set (e.g. text→blue) ride on top
        # of whatever theme is active.
        t = {**base, **(self.cfg.get("colors") or {})}
        self._theme_name = name
        self.cfg["theme"] = name
        ChatBubble.accent = t.get("accent", ChatBubble.accent)
        self.setStyleSheet(build_style(t, TEXT_SIZES[self.cfg["text"]],
                                       float(self.cfg.get("scale", 1.0))))
        self.canvas.set_theme(t)
        self.presence_mini.set_theme(t)
        self.work_panel.set_theme(t)
        for w in self._themed:
            w.set_theme(t)
        if hasattr(self, "bubble"):
            self.bubble.set_theme(t)
            self.bubble.set_scale(float(self.cfg.get("scale", 1.0)))
        if hasattr(self, "pop"):
            self.pop.set_theme(t)
            self.pop.set_scale(float(self.cfg.get("scale", 1.0)))
        if hasattr(self, "live"):
            self.live.set_theme(t)
        self.panel.set_theme(t)
        self.panel.refresh()
        self._apply_v12(t)
        self._apply_metrics()
        self._paint_nav_icons()
        self._composer_hints()
        if hasattr(self, "rail"):
            self.rail.set_page(self._page, t["accent"])
        if hasattr(self, "sys_rows"):
            self._refresh_side()
        if hasattr(self, "hello"):
            self._refresh_greeting()

    def _apply_metrics(self):
        """Scale the page's BONES, not just its type (v6 lesson): rails,
        margins, cards and marks all follow the global zoom."""
        if not hasattr(self, "sys_rows"):
            return  # apply_theme also runs mid-construction; nothing to move
        k = float(self.cfg.get("scale", 1.0))

        def m(box):
            return tuple(max(0, round(v * k)) for v in box)

        # The rail grows with the zoom but never eats the centre. The work
        # column paints its own panel, so the room behind spans to the edge.
        rail_w = min(round(RAIL_W * k), int(self.width() * 0.12))
        self.rail.setFixedWidth(rail_w)
        v12 = bool(self._theme().get("v12"))
        self.canvas.set_rails(0 if v12 else rail_w, 0)
        if self._col_open:
            self._col_anim.stop()
            self.side.set_full(self._col_width())
            self.side.setFixedWidth(self._col_width())
        self._rail_lay.setContentsMargins(*m(RAIL_MARGIN))
        self._center_lay.setContentsMargins(*m(CENTER_MARGIN))
        self._topbar_lay.setContentsMargins(*m(TOPBAR_MARGIN))
        self._search_frame.setFixedWidth(round(250 * k))
        self._composer_lay.setContentsMargins(*m((10, 6, 7, 6)))
        self._search_lay.setContentsMargins(*m((12, 0, 8, 0)))
        self._model_lay.setContentsMargins(*m((18, 14, 18, 16)))
        self._plan_lay.setContentsMargins(*m((18, 14, 18, 16)))
        self._system_lay.setContentsMargins(*m((18, 14, 18, 12)))
        self.work_panel.set_scale(k)
        self.model_tile.setFixedSize(round(44 * k), round(44 * k))
        self.voice_tile.setFixedSize(round(44 * k), round(44 * k))
        for _tile in getattr(self, "_extra_tiles", []):
            _tile.setFixedSize(round(44 * k), round(44 * k))
        for r, rl, tile, _pill in self.sys_rows.values():
            rl.setContentsMargins(*m((4, 7, 4, 7)))
            rl.setSpacing(round(12 * k))
            tile.setFixedSize(round(34 * k), round(34 * k))
        for w in self._scaled:
            w.set_scale(k)
        self.presence_mini.setFixedSize(round(52 * k), round(34 * k))
        for b in self.nav.values():
            b.setFixedSize(round(44 * k), round(44 * k))
        self._composer_box.setMaximumWidth(round(COMPOSER_MAX_W * k))
        self._under.setFixedHeight(max(self.chip_model.sizeHint().height(),
                                       self.hint_row.sizeHint().height()) + round(2 * k))
        # Docked presence: ring radius = 0.3 x height = 28 px at 1x (design
        # mockup B), so the conversation keeps the room.
        sph = self.home_presence._sphere   # Aeon: a bigger hero sphere
        self.presence.setFixedHeight(round((104 if sph else 94) * k))
        # Home presence: r = 0.3 x height = 50 px at 1x on a 900 px window,
        # smaller on short windows so the desk still shows.
        if getattr(self, "home_face", None) is not None:   # head + shoulders
            self.home_presence.setFixedHeight(
                round(min(460 * k, max(220 * k, self.height() * 0.52))))
        elif v12:   # the enlarged orb is the room's centre
            self.home_presence.setFixedHeight(
                round(min(330 * k, max(170 * k, self.height() * 0.40))))
        elif sph:
            self.home_presence.setFixedHeight(
                round(min(236 * k, max(130 * k, self.height() * 0.26))))
        else:
            self.home_presence.setFixedHeight(
                round(min(166 * k, max(110 * k, self.height() * 0.185))))
        # Never let the face push the greeting and its date line under the
        # composer on a short window: leave room for title bar, greeting,
        # date, composer and hint below it.
        # v12 (2026-12-01): the desk cards sit under the greeting too.
        # (only when the window is tall enough for them; short = orb alone)
        self._desk_fits = not v12 or self.height() >= round(760 * k)
        self._desk_show()
        room = self.height() - round((340 + (220 if v12 and self._desk_fits else 0)) * k)
        if self.home_presence.height() > room:
            self.home_presence.setFixedHeight(max(round(100 * k), room))
        self._desk_lay.setSpacing(round(40 * k))
        self.desk.setMaximumWidth(round(DESK_MAX_W * k))
        self._hero_gap.setFixedHeight(round(max(8, min(48, self.height() * 0.035)) * k))
        self._titlebar_h = round(TITLEBAR_H * k)
        self._fit_chips(self._center_avail())
        self._sync_aware()
        self._apply_measure()
        self._place_card()

    def _apply_measure(self):
        """Hold the transcript to a readable measure, centred in the column —
        extra width becomes margin on both sides, never longer lines."""
        k = float(self.cfg.get("scale", 1.0))
        left, top, right, bottom = (round(v * k) for v in READ_MARGIN)
        avail = self.scroll.viewport().width() - left - right
        if avail > 0:
            cap = min(round(TEXT_SIZES[self.cfg["text"]] * k * 0.52 * READ_MEASURE_CH),
                      round((COMPOSER_MAX_W - 40) * k))
            if avail > cap:
                extra = avail - cap
                left += extra // 2
                right += extra - extra // 2
        self.col.setContentsMargins(left, top, right, bottom)
        for i in range(self.col.count()):
            w = self.col.itemAt(i).widget()
            if isinstance(w, ChatBubble):
                w.set_scale(k)

    def cycle_effort(self):
        """Ctrl+E — step the work lane's thinking depth up the ladder and
        wrap. Same dial as the settings row; the engine reopens its session."""
        i = EFFORT_OPTS.index(self.cfg["effort"]) if self.cfg["effort"] in EFFORT_OPTS else len(EFFORT_OPTS) - 1
        self.set_effort_opt(EFFORT_OPTS[(i + 1) % len(EFFORT_OPTS)])
        self.work_panel.set_effort(self.cfg["effort"])
        self._on_event("status", f"thinking: {self.cfg['effort']}")
        self.panel.refresh()

    def cycle_lang(self):
        """Ctrl+L — english → ქართული → ორივე (bilingual) and round again."""
        codes = list(LANGS.values())
        i = codes.index(self.cfg["lang"]) if self.cfg["lang"] in codes else 0
        nxt = codes[(i + 1) % len(codes)]
        label = next(l for l, c in LANGS.items() if c == nxt)
        self.set_lang_opt(label)
        self._on_event("status", f"language: {label}")
        self.panel.refresh()

    def cycle_theme(self):
        i = THEME_ORDER.index(self._theme_name) if self._theme_name in THEME_ORDER else 0
        name = THEME_ORDER[(i + 1) % len(THEME_ORDER)]
        self.apply_theme(name)
        save_ui_config(self.cfg)

    # ---- settings ----
    def toggle_settings(self):
        if self._page == "settings":
            self.show_page(self._prev_page if self._prev_page != "settings" else "home")
        else:
            self.show_page("settings")

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._apply_metrics()   # rails, the reading column, the Today card
        if hasattr(self, "palette") and self.palette.isVisible():
            self.palette._place()
        if hasattr(self, "pcard") and self.pcard.isVisible():
            self.pcard._place(final=True)
        self._debounce_geom_save()

    def _save(self):
        save_ui_config(self.cfg)
        self.panel.refresh()
        if hasattr(self, "sys_rows"):
            self._refresh_side()

    def set_theme_opt(self, name: str):
        self.apply_theme(name)
        save_ui_config(self.cfg)

    def set_text_opt(self, size: str):
        self.cfg["text"] = size
        self.apply_theme(self._theme_name)  # rebuilds the stylesheet
        save_ui_config(self.cfg)

    def set_scale_opt(self, label: str):
        """Settings preset click ('150%')."""
        self.set_ui_scale(UI_SCALES.get(label, 1.0))

    def set_ui_color(self, part: str, color: str) -> bool:
        """Live recolor of one UI part (GOAT changing its own look). Returns
        False for an unrecognized color/part so the tool can tell him."""
        keys = COLOR_PARTS.get(part)
        if not keys:
            return False
        c = QColor(color)
        if not c.isValid():
            return False
        hexv = c.name()
        cols = dict(self.cfg.get("colors") or {})
        for k in keys:
            cols[k] = hexv
        self.cfg["colors"] = cols
        self.apply_theme(self._theme_name)
        save_ui_config(self.cfg)
        self._on_event("status", f"{part} color → {color}")
        return True

    def reset_ui_colors(self):
        self.cfg["colors"] = {}
        self.apply_theme(self._theme_name)
        save_ui_config(self.cfg)
        self._on_event("status", "colors reset to theme")

    def set_ui_scale(self, factor: float, relative: bool = False):
        """Live global UI zoom — from settings OR from GOAT itself (voice:
        'make your interface 50% bigger'). Clamped, applied, saved."""
        cur = float(self.cfg.get("scale", 1.0))
        target = cur * factor if relative else factor
        target = min(UI_SCALE_MAX, max(UI_SCALE_MIN, round(target, 3)))
        self.cfg["scale"] = target
        self.apply_theme(self._theme_name)  # rebuilds the stylesheet at scale
        save_ui_config(self.cfg)
        self._on_event("status", f"interface size {round(target * 100)}%")

    def set_voice_opt(self, opt: str):
        self.cfg["voice"] = opt == "on"
        if self.goat:
            self.goat.tts.enabled = self.cfg["voice"]
            if not self.cfg["voice"]:
                self.goat.tts.cancel()  # silence the current sentence too
        self._save()

    def set_level_opt(self, level: str):
        self.cfg["level"] = level
        if self.goat:
            self.goat.tts.gain = VOICE_LEVELS[level]
        self._save()

    def set_character_opt(self, name: str):
        """Who GOAT sounds like. The sentence already in the air belongs to
        the old voice, so it gets cut rather than finished in two voices."""
        import tts_edge
        if not tts_edge.set_character(name):
            return
        self.cfg["character"] = name
        if self.goat:
            self.goat.tts.cancel()
        self._on_event("status", f"voice character: {name}")
        self._save()

    def set_wake_opt(self, opt: str):
        self.cfg["wake"] = opt == "on"
        if self.goat:
            self.goat.wake_enabled = self.cfg["wake"]
        self._save()

    def set_voice_lock_opt(self, opt: str):
        """Voice lock (voice_id.py): on = only his voice gets through; learn
        = the next ~20s he speaks become his voiceprint (then it locks)."""
        vid = getattr(self.goat, "vid", None) if self.goat else None
        if vid is None:
            self._on_event("status", "voice lock unavailable — voiceid models missing")
        elif opt == "learn" or (opt == "on" and not vid.prints):
            vid.start_enroll(None)
            self._on_event("status", "learning your voice — talk or read aloud for ~20s")
        else:
            vid.set_lock(opt == "on")
            if opt == "on":
                self.goat._voice_ok_t = time.monotonic()
            self._on_event("status", "voice lock on — only your voice"
                           if opt == "on" else "voice lock off — hearing everyone")
        self._save()

    def set_mic_opt(self, opt: str):
        if self.goat:
            self.goat.mic_muted = opt == "muted"
            self._on_event("status", "mic muted" if self.goat.mic_muted
                           else "listening")
        self._refresh_mic_btn()
        self._save()

    def set_work_opt(self, name: str):
        self.cfg["work_model"] = name if name in WORK_OPTS else "opus 5.5"
        if self.goat:
            self.goat.set_work_model(self.cfg["work_model"])
        self._save()
        self._fable_say(self.cfg["work_model"])

    def set_hard_opt(self, name: str):
        self.cfg["hard_model"] = name if name in WORK_OPTS else "opus 5.5"
        if self.goat:
            self.goat.set_hard_model(self.cfg["hard_model"])
        self._save()
        self._fable_say(self.cfg["hard_model"])

    def _fable_say(self, name: str):
        """Picked Fable while the account can't run it: say so, don't pretend."""
        gate = getattr(self.goat, "fable", None) if self.goat else None
        if name == "fable 5.1" and gate is not None and not getattr(gate, "ok", False):
            self._on_event("status", f"Fable 5.1 {gate.reason} — Opus 5.5 keeps working")

    def set_effort_opt(self, level: str):
        """Thinking depth on the work lane. The engine can't re-effort a live
        session, so it reopens the work client (same conversation) itself."""
        if level not in EFFORT_OPTS:
            level = "max"
        self.cfg["effort"] = level
        if self.goat:
            self.goat.set_effort(level)
        self.work_panel.set_effort(level)
        self._save()

    def set_lang_opt(self, label: str):
        code = LANGS.get(label, "en")
        if code == self.cfg.get("lang"):
            return
        self.cfg["lang"] = code
        if self.goat:
            self.goat.set_language(code)
        self._save()
        self._refresh_greeting()

    def set_ontop_opt(self, opt: str):
        v = opt == "on top"
        self.cfg["ontop"] = v
        fs = self.isFullScreen()
        self.setWindowFlag(Qt.WindowStaysOnTopHint, v)
        # Changing a window flag hides the window — bring it straight back.
        if fs:
            self.showFullScreen()
        else:
            self.show()
        self._save()

    def copy_last_reply(self):
        """Latest non-empty reply (current or previous) to the clipboard."""
        for i in range(self.col.count() - 2, -1, -1):
            wdg = self.col.itemAt(i).widget()
            if (wdg is not None and wdg.objectName() in ("replyNow", "replyOld")
                    and wdg.text().strip()):
                QApplication.clipboard().setText(wdg.property("plain") or wdg.text())
                self._on_event("status", "reply copied")
                return
        self._on_event("status", "nothing to copy yet")

    def bind_engine(self, goat):
        """Hand the window its engine and push the saved preferences in."""
        self.goat = goat
        goat.tts.enabled = self.cfg["voice"]
        goat.tts.gain = VOICE_LEVELS[self.cfg["level"]]
        import tts_edge     # already loaded by the engine import by now
        tts_edge.set_character(self.cfg.get("character", "goat"))
        goat.wake_enabled = self.cfg["wake"]
        # Before the engine thread starts: run() applies voice + hearing
        # model + persona note itself from this attribute.
        goat.language = self.cfg["lang"]
        goat.work_model = self.cfg.get("work_model", "opus 5.5")
        goat.hard_model = self.cfg.get("hard_model", "opus 5.5")
        goat.effort = self.cfg.get("effort", "high")
        if self.cfg.get("lang") == "auto":
            goat.turn_lang = self.cfg.get("last_lang", "en")
            self._turnlang = goat.turn_lang
        self.work_panel.set_effort(self.cfg.get("effort", "max"))
        self.panel.refresh()
        self._refresh_mic_btn()

    # ---- session actions ----
    def new_chat(self):
        """Fresh conversation in the running app — see GoatApp.new_chat.
        The page is cleared too: old lines on screen next to a brain that
        doesn't have them is what read as "the memory is cleared"."""
        if self.goat is None or not hasattr(self.goat, "new_chat"):
            # Engine not up yet: the old route, through the restart gate.
            try:
                os.remove(os.path.join(GOAT_ROOT, ".goat-session-py"))
            except OSError:
                pass
            self.restart_goat()
            return
        self._clear_page()
        self.epigraph = QLabel("New chat. Say the word.")
        self.epigraph.setObjectName("epigraph")
        self.epigraph.setAlignment(Qt.AlignHCenter)
        self.epigraph.setContentsMargins(0, 90, 0, 0)
        self.col.insertWidget(0, self.epigraph)
        self.show_page("chat")
        self.goat.new_chat()

    def restart_goat(self):
        self._on_event("status", "restarting…")
        if sys.platform != "win32":
            import plat_linux
            plat_linux.spawn([os.path.join(GOAT_ROOT, "python", "restart-aeon.sh")])
            return
        subprocess.Popen(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
             "-File", os.path.join(GOAT_ROOT, "python", "restart-goat.ps1")],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def mousePressEvent(self, ev):
        # Fallback drag only — on Windows the native hit-test below turns the
        # top band into a real caption (OS handles move, Aero Snap, double-
        # click maximize), so this rarely fires. Kept for safety / non-Windows.
        if (ev.button() == Qt.LeftButton and not self.isFullScreen()
                and ev.position().y() < self._titlebar_h):
            if _system_move(self):
                return
            self._drag = ev.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, ev):
        if self._drag is not None:
            self.move(ev.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, _ev):
        self._drag = None

    # ---- native window behavior (resize borders + Aero Snap) ----
    # Frameless windows lose everything the OS normally gives a title bar:
    # edge/corner resize, snap-to-half, snap layouts, double-click maximize,
    # shake-to-minimize. WM_NCHITTEST hands those back — we just tell Windows
    # which part of the window each pixel belongs to (2026-07-12: "window
    # behaves weirdly"). Any failure falls through to Qt's default + the
    # manual drag above, so this can never brick the window.
    _BORDER = 7  # px grab band on each edge

    def _hit_test(self, p: QPoint):
        w, h, b = self.width(), self.height(), self._BORDER
        x, y = p.x(), p.y()
        left, right = x < b, x >= w - b
        top, bottom = y < b, y >= h - b
        if not self.isMaximized() and not self.isFullScreen():
            if top and left:
                return 13     # HTTOPLEFT
            if top and right:
                return 14     # HTTOPRIGHT
            if bottom and left:
                return 16     # HTBOTTOMLEFT
            if bottom and right:
                return 17     # HTBOTTOMRIGHT
            if left:
                return 10     # HTLEFT
            if right:
                return 11     # HTRIGHT
            if top:
                return 12     # HTTOP
            if bottom:
                return 15     # HTBOTTOM
        # Top band, but anything you can press or type in keeps its clicks —
        # checked up the parent chain, since a card's label is what the
        # cursor actually lands on.
        if y < self._titlebar_h:
            child = self.childAt(p)
            while child is not None and child is not self:
                if isinstance(child, (QAbstractButton, QLineEdit, Clickable)):
                    return None
                child = child.parentWidget()
            return 2          # HTCAPTION — drag/snap/double-click-maximize
        return None           # HTCLIENT (default)

    # Hit-testing alone isn't enough for Snap: Windows only snaps (Win+arrow,
    # drag-to-edge, Snap Layouts, half-and-half with Chrome) a window whose
    # STYLE says it has a sizing frame and a maximize box. Qt's frameless
    # window is a bare WS_POPUP, so Windows refused (2026-09-26: "I can't
    # have half GOAT and half Chrome"). Add the styles back; WM_NCCALCSIZE
    # below keeps the drawn frame at zero so the look doesn't change.
    _SNAP_STYLE = (0x00C00000     # WS_CAPTION
                   | 0x00040000   # WS_THICKFRAME
                   | 0x00020000   # WS_MINIMIZEBOX
                   | 0x00010000   # WS_MAXIMIZEBOX
                   | 0x00080000)  # WS_SYSMENU

    def _native_frame(self):
        if sys.platform != "win32" or self.isFullScreen():
            return
        try:
            hwnd = int(self.winId())
            u = ctypes.windll.user32
            st = u.GetWindowLongW(hwnd, -16) & 0xFFFFFFFF   # GWL_STYLE
            want = (st | self._SNAP_STYLE) & ~0x80000000    # drop WS_POPUP
            if want == st:
                return
            u.SetWindowLongW(hwnd, -16, ctypes.c_long(want))
            # SWP_FRAMECHANGED | NOMOVE | NOSIZE | NOZORDER | NOACTIVATE
            u.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x20 | 0x2 | 0x1 | 0x4 | 0x10)
        except Exception:  # noqa: BLE001 — cosmetic; never break the window
            pass

    def showEvent(self, ev):
        super().showEvent(ev)
        QTimer.singleShot(0, self._native_frame)

    def _nc_calc_size(self, msg):
        """WM_NCCALCSIZE: whole window is client area (no drawn frame).
        Maximized, Windows oversizes the window by the frame width — clamp
        the client to the monitor's work area so nothing hangs off-screen."""
        if not msg.wParam:
            return None
        if self.isMaximized():
            rc = ctypes.wintypes.RECT.from_address(msg.lParam)

            class _MI(ctypes.Structure):
                _fields_ = [("cbSize", ctypes.c_ulong),
                            ("rcMonitor", ctypes.wintypes.RECT),
                            ("rcWork", ctypes.wintypes.RECT),
                            ("dwFlags", ctypes.c_ulong)]
            mi = _MI()
            mi.cbSize = ctypes.sizeof(_MI)
            u = ctypes.windll.user32
            mon = u.MonitorFromWindow(ctypes.wintypes.HWND(msg.hWnd), 2)
            if mon and u.GetMonitorInfoW(ctypes.c_void_p(mon), ctypes.byref(mi)):
                rc.left, rc.top = mi.rcWork.left, mi.rcWork.top
                rc.right, rc.bottom = mi.rcWork.right, mi.rcWork.bottom
        return 0

    def nativeEvent(self, eventType, message):
        if eventType == "windows_generic_MSG" and not self.isFullScreen():
            try:
                addr = int(message)
                if not addr:
                    return super().nativeEvent(eventType, message)
                msg = ctypes.wintypes.MSG.from_address(addr)
                if msg.message == 0x0083:  # WM_NCCALCSIZE
                    r = self._nc_calc_size(msg)
                    if r is not None:
                        return True, r
                if msg.message == 0x0084:  # WM_NCHITTEST
                    gx = ctypes.c_short(msg.lParam & 0xFFFF).value
                    gy = ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value
                    # WM_NCHITTEST coords are PHYSICAL screen pixels; Qt
                    # widgets speak LOGICAL (DPI-scaled) ones. At 125% display
                    # scale mapFromGlobal() here was off by 25%, so interior
                    # clicks hit-tested as caption/resize and windowed mode
                    # felt completely click-dead (fullscreen skips this
                    # handler, which is why it still worked). Convert against
                    # the native window rect — physical like the message.
                    rect = ctypes.wintypes.RECT()
                    ctypes.windll.user32.GetWindowRect(
                        int(self.winId()), ctypes.byref(rect))
                    dpr = self.devicePixelRatioF() or 1.0
                    p = QPoint(int((gx - rect.left) / dpr),
                               int((gy - rect.top) / dpr))
                    code = self._hit_test(p)
                    if code is not None:
                        return True, code
            except Exception:  # noqa: BLE001 — never let hit-testing crash the UI
                pass
        return super().nativeEvent(eventType, message)

    # ---- remembered window box ----
    def _restore_geometry(self):
        geom = self.cfg.get("geom")
        if (isinstance(geom, (list, tuple)) and len(geom) == 4
                and all(isinstance(n, (int, float)) for n in geom)):
            x, y, w, h = (int(n) for n in geom)
            w, h = max(720, w), max(520, h)
            # Clamp onto a currently-connected screen so a remembered box from
            # an unplugged monitor can't strand GOAT off-screen.
            area = self.screen().availableGeometry() if self.screen() else None
            if area:
                x = min(max(x, area.left()), area.right() - 120)
                y = min(max(y, area.top()), area.bottom() - 80)
                w = min(w, area.width())
                h = min(h, area.height())
            self.setGeometry(x, y, w, h)
        else:
            self.resize(1100, 800)

    def _save_geometry(self):
        if self.isMaximized() or self.isFullScreen() or self.isMinimized():
            return  # only remember the normal floating box
        g = self.geometry()
        self.cfg["geom"] = [g.x(), g.y(), g.width(), g.height()]
        save_ui_config(self.cfg)

    def moveEvent(self, ev):
        super().moveEvent(ev)
        self._debounce_geom_save()

    def _debounce_geom_save(self):
        # Coalesce the flood of move/resize events into one save shortly after
        # motion stops — no disk write per pixel.
        if not hasattr(self, "_geom_timer"):
            self._geom_timer = QTimer(self)
            self._geom_timer.setSingleShot(True)
            self._geom_timer.timeout.connect(self._save_geometry)
        self._geom_timer.start(600)

    # ---- attachments: drop / pick / paste ----
    def dragEnterEvent(self, ev):
        if ev.mimeData().hasUrls():
            ev.acceptProposedAction()

    def dropEvent(self, ev):
        paths = [u.toLocalFile() for u in ev.mimeData().urls() if u.isLocalFile()]
        if paths:
            self._send_files(paths)
            ev.acceptProposedAction()

    def _pick_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Send to Aeon")
        if paths:
            self._send_files(paths)

    def keyPressEvent(self, ev):
        # v8 (design.md): "/" or plain typing anywhere lands in the message
        # box (Ctrl K is the palette now). Only when no text field has focus.
        fw = QApplication.focusWidget()
        mods = ev.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier)
        txt = ev.text()
        if (not mods and txt and txt.isprintable() and not txt.isspace()
                and not isinstance(fw, QLineEdit) and not hasattr(fw, "textCursor")
                and not self.palette.isVisible() and not self.bubble.isVisible()):
            if self._page not in ("home", "chat"):
                self.show_page("home")
            self.input.setFocus()
            if txt != "/":
                self.input.insert(txt)
            return
        # Ctrl+V with an image on the clipboard (screenshot etc.) sends it.
        # When the text field has focus it eats Ctrl+V first — Esc, then paste.
        if ev.matches(QKeySequence.Paste):
            img = QApplication.clipboard().image()
            if not img.isNull():
                os.makedirs(INBOX, exist_ok=True)
                path = os.path.join(INBOX, time.strftime("clip-%Y%m%d-%H%M%S.png"))
                img.save(path, "PNG")
                self._send_files([path])
                return
        super().keyPressEvent(ev)

    def _send_files(self, paths: list):
        if not self.on_files:
            return
        # anything typed (but not yet sent) rides along as the note
        note = self.input.text().strip()
        self.input.clear()
        self.on_files(paths, note)

    # ---- per-frame ----
    def update_spoken(self, text: str, ahead: str = ""):
        """Word-by-word reveal, driven by the playback clock (not the LLM
        stream) — the text on screen is exactly what the voice has said.
        v11 (core themes): the sentence being spoken stands dim ahead of the
        voice and each word lights as it is said, the newest one in Aeon's
        own colour; once the voice stops the line settles to plain text."""
        lbl = self._reply_label
        if lbl is None or not text:
            return
        t = self._theme()
        lit = bool(t.get("core")) and bool(ahead.strip())
        sig = (text, ahead if lit else "")
        if getattr(lbl, "_reveal_sig", None) == sig:
            return
        lbl._reveal_sig = sig
        lbl.setProperty("plain", text)
        if lit:
            import html as _html
            head, _, last = text.rpartition(" ")
            lbl.setTextFormat(Qt.RichText)
            lbl.setText(
                (_html.escape(head) + " " if head else "")
                + f"<span style='color:{t['accent']}'>{_html.escape(last)}</span> "
                + f"<span style='color:{rgba(t['paper'], 46)}'>{_html.escape(ahead)}</span>")
        else:
            lbl.setTextFormat(Qt.PlainText)
            lbl.setText(text)
        self._scroll_down()
        if self.bubble.isVisible():
            if isinstance(self.bubble, Island):
                # the island speaks it itself, words lighting as they're said
                self.bubble.show_caption(text, ahead)
            else:
                # Collapsed: say it beside the dot, word for word with the voice.
                self.pop.show_text(text, self.bubble.frameGeometry())

    STATUS_WORDS = {"listening": "listening", "thinking": "thinking",
                    "speaking": "speaking", "idle": "here \u00b7 say \u201cAeon\u201d",
                    "asleep": "asleep \u00b7 say \u201cAeon\u201d to wake me",
                    "booting": "waking up"}
    LANG_CHIP = {"en": "EN", "ka": "\u10e5\u10d0", "auto": "EN \u00b7 \u10e5\u10d0"}

    def _tick_status(self, mic_level: float, state: str):
        """v11 top bar + composer wave: one look at the state per frame,
        a relabel only when the words change."""
        work = bool(self.goat and self.goat.busy)
        muted = bool(self.goat and self.goat.mic_muted)
        asleep = bool(self.goat and getattr(self.goat, "_asleep", False))
        st = "asleep" if (asleep and state in ("idle", "listening")) else state
        wave_state = "working" if (work and st == "idle") else st
        self.wave.tick(0.0 if muted else mic_level, wave_state)
        word = self.stateword.text()
        if word not in (state, "listening", "idle") and time.time() < self._status_hold:
            text, key = word, "note"
        elif work and st in ("idle", "listening"):
            model = (getattr(self, "_brains", None) or ("", "", ""))[1] or self._work_model
            model = model.title() if model.islower() else model
            text, key = "working" + (f" \u00b7 {model}" if model else ""), "working"
        else:
            text, key = self.STATUS_WORDS.get(st, st), st
            if st == "idle" and not self.cfg.get("wake", True):
                text = "here \u00b7 listening"
        if key == "working" and self._card_shown():
            text = ""   # Claude's card already says "working"; the dot stays
        if muted:
            text, key = text + " \u00b7 mic muted", ("muted" if key in ("idle", "listening") else key)
        lang = self.LANG_CHIP.get(self.cfg.get("lang", "en"), "EN")
        brains = getattr(self, "_brains", None) or ("", "", "")
        talk = brains[0] or ""
        wname = brains[1] or self._work_model or self.cfg.get("work_model", "")
        wname = wname.title() if wname.islower() else wname
        sig = (text, key, lang, talk, wname, work, st in ("speaking", "thinking"))
        if sig != self._status_sig:
            self._status_sig = sig
            self.status_text.setText(text)
            # no words (Claude's card says it): the pill shrinks to its dot
            self.status_text.setVisible(bool(text))
            self.lang_chip.setText(lang)
            meta = " \u00b7 ".join(x for x in (lang, wname) if x)
            self.status_meta.setText(("\u00b7  " + meta) if meta else "")
            self.status_meta.setVisible(bool(meta) and bool(self._theme().get("v12")))
            self.status_dot.setProperty("st", key)
            repolish(self.status_dot)
            t = self._theme()

            def chip(lbl, who, name, col, on):
                lbl.setVisible(bool(name) and bool(t.get("core")))
                dot = col if on else t["faint"]
                lbl.setText(f"<span style='color:{dot}'>\u25cf</span>&nbsp; "
                            f"<span style='color:{t['paper'] if on else t['dim']}'>"
                            f"{who} \u00b7 {name}</span>")
                lbl.setProperty("on", "true" if on else "false")
                repolish(lbl)
            chip(self.talk_chip, "talk", talk, t["accent"],
                 st in ("speaking", "thinking") and not work)
            chip(self.work_chip, "work", wname, t["work"], work)

    def _sync_aware(self):
        """The Awareness pane shows on themes that have it, on Home and Chat,
        when the centre keeps at least 640 px (at 1x) beside it."""
        if not hasattr(self, "aware"):
            return
        k = float(self.cfg.get("scale", 1.0))
        side = (self._col_width() if self._col_open
                and not getattr(self, "_floating", False) else 0)
        room = self.width() - self.rail.width() - side - self.aware.width()
        want = (bool(self._theme().get("aware")) and self._page in ("home", "chat")
                and room >= 640 * k)
        if want != self.aware.isVisible():
            self.aware.setVisible(want)
            if want:
                self.aware.refresh(force=True)

    def _refresh_context(self):
        """Every 5 s: repaint the ambient light when the 10-minute slot
        turns, and point the context chip at the app he was last in."""
        slot = _ambient_slot()
        if slot != getattr(self, "_amb_slot", slot):
            if slot // 6 != self._amb_slot // 6:     # the panes, once an hour
                t = {**(THEMES.get(self._theme_name) or THEMES["midnight"]),
                     **(self.cfg.get("colors") or {})}
                self.setStyleSheet(build_style(t, TEXT_SIZES[self.cfg["text"]],
                                               float(self.cfg.get("scale", 1.0))))
            self._amb_slot = slot
            self.canvas.update()
        chip = getattr(self, "chip_ctx", None)
        if chip is None or not self.isVisible():
            return
        try:
            import inner_life
            app = (inner_life.front_app() or "").lower()
        except Exception:  # noqa: BLE001 — can't tell, keep the last one
            app = ""
        # His own window in front says '': keep the app he was last in.
        app = app or getattr(self, "_ctx_app", "")
        self._ctx_app = app
        hit = next((v for k, v in _CTX_CHIPS if k in app), None)
        if hit is None:
            if not chip.isHidden():
                chip.hide()
                self._fit_chips(getattr(self, "_chips_avail", 10_000))
            return
        label, prompt = hit
        if self._ctx_prompt != prompt or chip.isHidden():
            self._ctx_prompt = prompt
            self._chip_labels[chip] = "  " + label
            chip.setText("  " + label)
            chip.setToolTip(prompt.strip())
            chip.show()
            self._fit_chips(getattr(self, "_chips_avail", 10_000))

    def _refresh_aware(self):
        if (hasattr(self, "aware") and self.aware.isVisible()
                and not self.isMinimized()):
            self.aware.refresh()

    def _hearing(self, data: str):
        """v11: his words while he says them — a live line at the foot of
        the conversation (and the island's ticker when folded). "<end>":
        he stopped, the line waits for its transcript ("you") a few seconds;
        "": nothing came of it, the line goes."""
        if isinstance(self.bubble, Island):
            if data != "<end>":
                self.bubble.set_hearing(data)
        if data == "<end>":
            QTimer.singleShot(6000, lambda: self._hear_label is not None
                              and self._hear_label.property("ended") and self._hearing(""))
            if getattr(self, "_hear_label", None) is not None:
                self._hear_label.setProperty("ended", True)
            if isinstance(self.bubble, Island):
                QTimer.singleShot(2500, lambda: not getattr(
                    self.bubble, "_heard_final", False) and self.bubble.set_hearing(""))
            return
        lbl = getattr(self, "_hear_label", None)
        if not data:
            if lbl is not None:
                self._hear_label = None
                self.col.removeWidget(lbl)
                lbl.hide()
                lbl.deleteLater()
            return
        if lbl is None:
            lbl = self._hear_label = self._make_line("", "hearing")
            lbl.setTextFormat(Qt.RichText)
            self.col.insertWidget(self.col.count() - 1, lbl)
            self._pin.follow = True
        lbl.setProperty("ended", False)
        import html as _html
        t = self._theme()
        head, _, last = data.rpartition(" ")
        lbl.setText((_html.escape(head) + " " if head else "")
                    + f"<span style='color:{t.get('work', t['accent'])}'>{_html.escape(last)}</span>")
        self._scroll_down()

    def _add_ledger(self, data: str):
        """v11: the turn's latency ledger, small, right under the reply it
        timed: endpoint + ear + voice = first word (goat_app._lat_sounded)."""
        try:
            total, endpoint, ear, voice = (int(float(x)) for x in data.split("|")[:4])
        except ValueError:
            return
        mark = "ok" if total < 500 else ("mid" if total < 1000 else "slow")
        parts = [f"endpoint {endpoint}"]
        if ear >= 0:
            parts.append(f"ear {ear}")
        if voice >= 0:
            parts.append(f"voice {voice}")
        lbl = self._make_line("   \u00b7   ".join(parts) + f"   =   {total} ms to first word",
                              "ledger")
        lbl.setProperty("mark", mark)
        at = self.col.count() - 1
        if self._reply_label is not None:
            i = self.col.indexOf(self._reply_label)
            if i >= 0:
                at = i + 1
        self.col.insertWidget(at, lbl)
        self._trim_page()

    # How the presence dot reads each state: green = here and listening,
    # blue = busy (thinking, speaking, working), grey = muted/asleep, red =
    # something he should know about.
    MOODS = {"speaking": "busy", "thinking": "busy", "working": "busy",
             "booting": "off"}

    def hud_tick(self, mic_level: float, state: str, _listening: bool):
        # Minimized, nothing on screen can move — skip the animations
        # entirely (Qt still counts a minimized window as visible).
        shown = self.isVisible() and not self.isMinimized()
        if getattr(self, "_brains", None) and state != getattr(self, "_voice_state", ""):
            # Brains card: what the voice is doing right now.
            self._voice_state = state
            self.voice_pill.setText({"speaking": "speaking", "thinking": "thinking",
                                     "listening": "listening"}.get(state, "voice"))
        if shown:
            # The presence reads three things: the voice's state, Claude's
            # work turn (its orbiting light) and asleep/error from the words.
            muted_ = bool(self.goat and self.goat.mic_muted)
            pstate = state
            if muted_ or (self.goat and getattr(self.goat, "_asleep", False)):
                pstate = "asleep"
            w_ = self.stateword.text()
            if "crash" in w_ or "failed" in w_ or " down" in w_:
                pstate = "error"
            work = bool(self.goat and self.goat.busy)
            self.presence_mini.tick(mic_level, pstate, work)
            self.presence.tick(mic_level, pstate, work)
            self.home_presence.tick(mic_level, pstate, work)
            if getattr(self, "_brains_sig", None) != (work, self._claude_out):
                self._refresh_brains_line()
        # Status lines ("calibrating…", "reconnected") hold the word for a
        # few seconds — without the hold, the 33ms audio-state ticker stomps
        # every status within one frame and none of them are ever seen.
        if (state != self._statew and self._statew != "booting"
                and time.time() >= self._status_hold):
            self._statew = state
            self.stateword.setText(state)
        if self.bubble.isVisible():
            self.bubble.set_level(mic_level)
            self.bubble.set_state(state)
        if shown:
            self._tick_status(mic_level, state)
        if self._page in ("chat", "home"):
            cap = self.stateword.text()
            if cap.startswith("working") and self._card_shown():
                cap = ""   # one "working" on screen: Claude's card
            lab = self.presence_caption if self._page == "chat" else self.home_state
            if cap != lab.text():
                lab.setText(cap)
        muted = bool(self.goat and self.goat.mic_muted)
        word = self.stateword.text()
        mood = ("bad" if (self._claude_out or "out of usage" in word
                          or "crash" in word or "down" in word)
                else "off" if muted else self.MOODS.get(state, "ok"))
        if mood != self._mood:
            self._mood = mood
            self.statedot.setProperty("mood", mood)
            repolish(self.statedot)
        hot = state == "listening" and not muted
        if hot != self._mic_hot:
            self._mic_hot = hot
            self.mic_btn.setProperty("hot", "true" if hot else "false")
            repolish(self.mic_btn)
        up = int(time.time() - self._t0)
        mic = "mic muted" if muted else "mic live"
        # Claude usage meter: OUT (+reset) when spent, else session tokens.
        if self._claude_out:
            claude = " · claude OUT" + (
                f" · resets {self._claude_reset}" if self._claude_reset else "")
        elif self._usage:
            claude = f" · {self._usage}"
        else:
            claude = ""
        if self._plan and not self._claude_out:
            claude += f" · {self._plan}"
        # In bilingual mode the ear can flip per sentence — show which
        # language the last turn landed in, so a mishearing is visible.
        heard = (f" · hearing {self._turnlang}"
                 if self._turnlang and self.cfg.get("lang") == "auto" else "")
        line = f"{mic} · up {up // 3600}:{up // 60 % 60:02d}{heard}{claude}"
        if line != self.footer.text():
            self.footer.setText(line)

    # ---- input ----
    def _submit(self):
        if self._work_mode:
            self._submit_work(False)
            return
        text = self.input.text().strip()
        if text and self.on_submit:
            self.on_submit(text)
            self.input.clear()

    def _submit_work(self, hard: bool = False):
        """Dispatch the typed order to the working brain, or the hard-task
        brain when hard=True."""
        text = self.input.text().strip()
        if text and self.on_work:
            self.on_work(text, hard)
            self.input.clear()

    # ---- the page ----
    def _dim_previous(self):
        """The current exchange is bright; everything before it recedes, and
        older turns fade further as they rise (v8: 100% -> 55% -> 30%)."""
        seen_you = 0
        for i in range(self.col.count() - 2, -1, -1):
            wdg = self.col.itemAt(i).widget()
            if wdg is None:
                continue
            name = wdg.objectName()
            if name not in ("youNow", "youOld", "replyNow", "replyOld"):
                continue
            new = {"youNow": "youOld", "replyNow": "replyOld"}.get(name, name)
            far = "true" if seen_you >= 1 else "false"
            if name.startswith("you"):
                seen_you += 1
            if new != name or wdg.property("far") != far:
                wdg.setObjectName(new)
                wdg.setProperty("far", far)
                repolish(wdg)

    def _load_transcript_tail(self, keep: int = 8) -> bool:
        """Old exchanges from workspace/transcript.jsonl, painted dimmed.
        Returns True when anything was restored."""
        try:
            with open(TRANSCRIPT, encoding="utf-8") as f:
                lines = f.readlines()[-keep:]
        except OSError:
            return False
        pairs = []
        for line in lines:
            try:
                ex = json.loads(line)
            except json.JSONDecodeError:
                continue
            if ex.get("new_chat"):
                pairs = []      # nothing from before his last New chat
                continue
            user = (ex.get("user") or "").strip()
            reply = (ex.get("reply") or "").strip()
            if user:
                pairs.append((user, reply))
        for user, reply in pairs:
            if not user.startswith("[event"):   # engine notes aren't his words
                self._add_line(_sentence_case(user), "youOld")
            if reply:
                self._add_line(reply, "replyOld")
        if pairs:
            self._dim_previous()
        return bool(pairs)

    # The page kept every line of every exchange forever. Two costs, both
    # real in a long session: _dim_previous() re-polishes the whole column on
    # each new line, and the widget count only ever grows. Cap it — his
    # scrollback is the on-disk transcript (and Search), not the live layout.
    PAGE_MAX = 240

    def _trim_page(self):
        extra = self.col.count() - 1 - self.PAGE_MAX
        if extra <= 0:
            return
        stale = []
        for _ in range(extra):
            item = self.col.itemAt(0)
            if item is None:
                break
            w = item.widget()
            self.col.removeItem(item)
            if w is not None:
                stale.append(w)
                w.setParent(None)
                w.deleteLater()
        # Any Python name still pointing at a widget Qt just deleted is a
        # loaded gun: touching it later is an access violation inside
        # shiboken, not a Python exception — exactly the class of crash
        # logged at 01:56:55 on 2026-09-15. Drop the references here.
        for attr in ("_you_label", "_reply_label", "epigraph", "_hear_label"):
            if getattr(self, attr, None) in stale:
                setattr(self, attr, None)

    def _clear_page(self):
        """Empty the conversation column (New chat). The stretch at the end
        stays; every dropped widget's Python name is cleared, as in
        _trim_page, so nothing can touch a deleted label later."""
        while self.col.count() > 1:
            item = self.col.itemAt(0)
            w = item.widget()
            self.col.removeItem(item)
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        for attr in ("_you_label", "_reply_label", "epigraph", "_hear_label"):
            setattr(self, attr, None)

    def _make_line(self, text: str, name: str) -> QLabel:
        if name in ("youNow", "youOld"):
            lbl = ChatBubble(text)
            lbl.set_scale(float(self.cfg.get("scale", 1.0)))
        else:
            lbl = PageLabel(text)
            lbl.setWordWrap(True)
            lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
            if name == "notice":
                k = float(self.cfg.get("scale", 1.0))
                lbl.setContentsMargins(round(14 * k), round(9 * k),
                                       round(14 * k), round(10 * k))
        # Conversation is plain text. On AutoText, a reply that explains
        # HTML ("wrap it in <b>…</b>") was rendered AS HTML and the code
        # vanished from the page.
        lbl.setTextFormat(Qt.PlainText)
        lbl.setObjectName(name)
        return lbl

    def _add_line(self, text: str, name: str) -> QLabel:
        lbl = self._make_line(text, name)
        self.col.insertWidget(self.col.count() - 1, lbl)
        self._trim_page()
        QTimer.singleShot(30, self._scroll_down)
        return lbl

    def _add_thumbnail(self, path: str):
        """Inline preview of an attached image. Non-images (QPixmap can't
        load them) are silently skipped — their name is already on the page."""
        if not path:
            return
        pm = QPixmap(path)
        if pm.isNull():
            return
        lbl = ClickableThumb(path)
        lbl.setObjectName("attachThumb")
        lbl.setPixmap(pm.scaled(
            420, 280, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        lbl.setToolTip(path)
        self.col.insertWidget(self.col.count() - 1, lbl, 0, Qt.AlignRight)
        QTimer.singleShot(30, self._scroll_down)

    def _scroll_down(self):
        self._pin.snap()  # no-op while he's scrolled up reading

    # ---- events from GoatApp (any thread) ----
    def post_event(self, kind: str, data: str):
        self.event_sig.emit(kind, str(data))

    HOLO_EVENTS = ("work_start", "work_step", "work_tool", "work_think", "work_done",
                   "work_fail", "brain", "helpers", "webhands")

    def _on_event(self, kind: str, data: str):
        if kind in self.HOLO_EVENTS and getattr(self, "holo", None) is not None:
            self.holo.feed(kind, data)
            if kind == "work_start":
                t_you, his = self._last_you
                if his and time.time() - t_you < 120:
                    self.holo.feed("said", his)
                # Jarvis view (his order 2026-12-13): a job he gives from
                # Home opens on the Holo; other pages stay put.
                if self._page == "home" and self.cfg.get("holo_auto", True):
                    QTimer.singleShot(0, lambda: self.show_page("holo"))
        if kind == "quit":
            # he said "shut down yourself": let the goodbye line play first
            print("[app] quitting on his order", flush=True)
            QTimer.singleShot(int(data or 0), QApplication.quit)
            return
        if kind == "status":
            self._statew = data.lower()
            self.stateword.setText(self._statew)
            self._status_hold = time.time() + 4.0
        elif kind == "talkmodel":
            self._model = data
        elif kind == "model":
            self._work_model = data  # the brain actually answering
            self.work_panel.set_model(data)
            self._refresh_side()
        elif kind == "brain":
            # "sonnet 5.5|talk|low" — the auto brain's pick for this turn.
            parts = (data.split("|") + ["", "", ""])[:3]
            self._turn_brain = parts
            self.work_panel.set_turn_effort(parts[2])
            if self._reply_label is not None and not getattr(self, "_brains", None):
                self._reply_label.setToolTip(f"answered by {parts[0]}")
            self._refresh_side()
        elif kind == "brains":
            # Two brains: "voice|work|note" (voice empty = one-brain mode).
            voice, work, note, vnote = (data.split("|") + ["", "", "", ""])[:4]
            voice = voice_display(voice)
            self._brains = (voice, work.strip(), note.strip())
            self._voice_note = vnote.strip()
            self.work_panel.set_brains(voice, work.strip())
            self._refresh_side()
            self.panel.refresh()   # Fable gate result -> which model lights
        elif kind == "talkbrain":
            # The voice model that answered this turn (a hedge may win).
            b = getattr(self, "_brains", None)
            if b and b[0] != voice_display(data):
                self._brains = (voice_display(data), b[1], b[2])
                self.work_panel.set_brains(self._brains[0], b[1])
                self._refresh_side()
            if self._reply_label is not None:
                self._reply_label.setToolTip(f"spoken by {data}")
        elif kind == "voice_note":
            # The voice speaking up on its own (Claude's job finished, stuck,
            # a progress word): a fresh line in the chat, not his last answer.
            self._dim_previous()
            self._reply_label = self._add_line("", "replyNow")
            self._reply_label.setToolTip(f"{data} · news about Claude's job")
        elif kind == "work_voice":
            # What the voice told him about the job, in the Activity log too:
            # the two brains' hand-offs read top to bottom.
            self.work_panel.voice(data)
        elif kind == "claude":
            # Claude usage meter: "ok" or "out|HH:MM".
            if data == "ok":
                self._claude_out = False
            elif data.startswith("out"):
                self._claude_out = True
                _, _, reset = data.partition("|")
                self._claude_reset = reset.strip()
            self._refresh_side()
        elif kind == "ui_scale":
            # GOAT resizing its own interface. Payload: "<factor>" absolute,
            # or "*<factor>" relative (e.g. "*1.5" = 50% bigger).
            try:
                if data.startswith("*"):
                    self.set_ui_scale(float(data[1:]), relative=True)
                else:
                    self.set_ui_scale(float(data))
            except (ValueError, TypeError):
                pass
        elif kind == "ui_character":
            self.set_character_opt(data.strip())
        elif kind == "ui_color":
            # "part|color" — GOAT recoloring its own interface.
            part, _, color = data.partition("|")
            self.set_ui_color(part.strip(), color.strip())
        elif kind == "usage":
            try:
                tin, tout = (int(x) for x in data.split("|"))
                self._usage = f"{_fmt_tok(tin)} in / {_fmt_tok(tout)} out"
            except ValueError:
                pass
        elif kind == "plan":
            try:
                fh, wk, rs = data.split("|")
                self._plan = f"plan {fh}% (resets {rs}) · week {wk}%"
                self._plan_fh = int(float(fh))
                for k, v, nm, tail in (("fh", fh, "5-hour", f" · resets {rs}"),
                                       ("wk", wk, "Weekly", "")):
                    lab, bar = self._plan_bars[k]
                    n = int(float(v))
                    lab.setText(f"{nm} {n}%{tail}")
                    bar.setValue(n)
                    bar.setProperty("hot", "true" if n >= 85 else "false")
                    repolish(bar)
            except ValueError:
                pass
        elif kind == "limit":
            # out of quota — say it on the page, and hold the state word long
            # enough to actually register
            self._add_line(data, "notice")
            self._statew = "out of usage"
            self.stateword.setText("out of usage")
            self._status_hold = time.time() + 15.0
            self.proactive(data, "usage limit", "danger", key="limit")
        elif kind == "card":
            # v8 (e): the engine's quiet notes (watchers, a thought GOAT
            # spoke first). data = JSON {text, kicker?, tone?, page?}.
            try:
                c = json.loads(data) if data.lstrip().startswith("{") else {"text": data}
            except ValueError:
                c = {"text": data}
            acts = []
            if c.get("page") in self.pages:
                acts.append(("Open", lambda p=c["page"]: self.show_page(p)))
            self.proactive(str(c.get("text") or ""), str(c.get("kicker") or "Aeon"),
                           str(c.get("tone") or "accent"), acts, str(c.get("key") or ""))
        elif kind == "you":
            if data.lstrip().startswith("[event"):
                return   # an engine note to the voice, not his words
            self._hearing("")              # the real line takes its place
            if self.epigraph is not None:
                self.epigraph.deleteLater()
                self.epigraph = None
            # His order 2026-12-13: whatever page he chose stays put when he
            # speaks; no hand-over to the chat page.
            self._dim_previous()
            self._reply_label = None
            self._pin.follow = True  # he spoke — bring him to the reply
            self._pin.snap()
            self._you_label = self._add_line(_sentence_case(data), "youNow")
            if not data.lstrip().startswith("["):      # not a voice event
                self._last_you = (time.time(), data.strip())
                self.work_panel.answered()
            self.pop.hide()  # last reply's card must not stand in for the next one
            if isinstance(self.bubble, Island):
                self.bubble.new_turn()
                if not data.lstrip().startswith("["):
                    self.bubble.show_heard(_sentence_case(data))
            spacer = self._add_line("", "replyNow")
            spacer.setFixedHeight(2)
        elif kind == "files":
            # thumbnails of what he just sent, right under his line
            for path in data.split("\n"):
                path = path.strip()
                if path:
                    self._sent_files.append(path)
                self._add_thumbnail(path)
        elif kind == "delta":
            if self.bubble.isVisible():
                self.bubble.set_unread(True)  # he is collapsed; mark the dot
            # Text is NOT shown from the model's stream — it would race far
            # ahead of the voice. The label is created here; its words are
            # revealed by update_spoken(), synced to actual playback.
            if self._reply_label is None:
                self._reply_label = self._add_line("", "replyNow")
                tb = getattr(self, "_turn_brain", None)
                if tb:
                    self._reply_label.setToolTip(f"answered by {tb[0]}")
        elif kind == "reply_drop":
            # The brain answered [[quiet]] (side talk, see side_talk.py):
            # take away the reply label it opened, if nothing reached it.
            lbl = self._reply_label
            if lbl is not None and not lbl.text().strip():
                self._reply_label = None
                lbl.hide()
                lbl.deleteLater()
        elif kind == "tool":
            # Keep _reply_label — the whole turn reveals into ONE label
            # (spoken_text() is cumulative; a second label would duplicate).
            self._add_line(f"·  {data.lower()}", "toolLine")
        elif kind == "work_start":
            model, _, task = data.partition("|")
            t_you, his = self._last_you
            his = his if time.time() - t_you < 120 else ""
            self.work_panel.start(model.strip(), task, his)
            if getattr(self, "home_task", None) is not None:
                self.home_task.start(task, his, bool(self.work_panel._voice_name))
            if isinstance(self.bubble, Island):
                self.bubble.work_start(_job_title(task))
            self.live.start(model.strip(), task)
            self._live_check.start()
            # The hand-off: a spark runs from the ring toward Claude's column
            # as it slides in; the column's edge lights when it lands.
            self._col_dismissed = False
            self._spark(back=False)
            self._set_column(True)
            QTimer.singleShot(420, self.work_panel.flash)
        elif kind == "holo_show":
            try:
                self.holo.show_design(json.loads(data))
                self.show_page("holo")
            except (ValueError, AttributeError) as e:
                print(f"[holo] show failed: {e}", flush=True)
        elif kind == "helpers":
            try:
                items = json.loads(data)
            except ValueError:
                items = []
            was = self.work_panel.helpers_running()
            self.work_panel.set_helpers(items)
            self._helpers_state = items
            if self.work_panel.helpers_running():
                if not was and not self._col_dismissed:
                    self._set_column(True)
            elif was:
                self._col_linger_kick()
            self._refresh_extras()
        elif kind == "webhands":
            try:
                self._webhands = json.loads(data)
            except ValueError:
                self._webhands = {}
            self._refresh_extras()
        elif kind == "work_tool" or kind == "work_step":
            self.work_panel.step(data)
            if getattr(self, "home_task", None) is not None:
                self.home_task.step(data)
            if isinstance(self.bubble, Island):
                self.bubble.work_step(_step_words(data)[0] if data else "")
            self.live.step(data)
            self._sync_live()
            if getattr(self, "_brains", None):
                self._refresh_side()     # the Brains card shows Claude's step
        elif kind == "work_shot":
            # The screenshot the brain just looked at (screen_tools).
            self.live.set_shot(data)
        elif kind == "work_text":
            self.work_panel.text(data)
            if getattr(self, "home_task", None) is not None:
                self.home_task.text(data)
        elif kind == "latency_parts":
            self._add_ledger(data)
        elif kind == "hearing":
            self._hearing(data)
        elif kind == "turnlang":
            # Remember it: in bilingual mode the next boot resumes in the
            # language the conversation was actually in.
            self._turnlang = data
            if data in ("en", "ka") and self.cfg.get("last_lang") != data:
                self.cfg["last_lang"] = data
                self._save()
        elif kind == "work_ctx":
            used, _, trim = data.partition("|")
            try:
                self.work_panel.context(int(used), int(trim))
            except ValueError:
                pass
        elif kind == "work_think":
            self.work_panel.think(data)
            if getattr(self, "home_task", None) is not None:
                self.home_task.think(data)
            self.live.thinking(data)
        elif kind == "effort":
            self.cfg["effort"] = data if data in EFFORT_OPTS else "max"
            self.work_panel.set_effort(self.cfg["effort"])
            self.panel.refresh()
            self._save()
        elif kind == "work_add":
            self.work_panel.add(data)
        elif kind == "work_files":
            paths = [p.strip() for p in data.split("\n") if p.strip()]
            self._made_files.extend(paths)
            self.work_panel.files(paths)
        elif kind == "work_done":
            self.work_panel.done()
            if getattr(self, "home_task", None) is not None:
                self.home_task.done()
            if isinstance(self.bubble, Island):
                self.bubble.work_end()
            self.live.done()
            self._recent_timer.start(1500)
            # ...and on done the light returns home along the string.
            self.work_panel.flash()
            QTimer.singleShot(180, lambda: self._spark(back=True))
            self._auto_side()
            self._col_linger_kick()
        elif kind == "work_fail":
            self.work_panel.fail(data)
            if getattr(self, "home_task", None) is not None:
                self.home_task.fail(data)
            if isinstance(self.bubble, Island):
                self.bubble.work_end(data or "failed")
            self.live.done(failed=data)
            if not self._col_dismissed:
                self._set_column(True)
            elif not data.lower().startswith("stopped"):
                # he'd put the column away: say it on a card instead
                self.proactive(data, "Claude · failed", "danger",
                               [("Show", lambda: (setattr(self, "_col_dismissed", False),
                                           self._set_column(True)))], key="work")
            self._col_linger_kick(14_000)
        elif kind == "turn_done":
            # Do NOT drop _reply_label here: the model finishes generating
            # seconds before the voice finishes speaking (often before it
            # even starts), and the word reveal keeps landing in this label
            # until the next "you" resets it. Nulling it here is what made
            # the screen stay permanently blank.
            self.stateword.setText("listening")
            self._recent_timer.start(1500)


def main():
    try:                       # the user's own keys from Settings (2026-12-03)
        import user_settings
        user_settings.apply_env()
    except Exception:  # noqa: BLE001
        pass
    # Hard-crash capture (2026-09-15). GOAT died at 01:56:55 that morning with
    # no trace of why: Windows logged "python.exe faulting module
    # shiboken6.abi3.dll, exception 0xc0000005" (an access violation inside
    # PySide6's binding layer), goat-app.log was EMPTY, and no Python
    # traceback existed anywhere — a native crash never raises, so nothing in
    # the app can log it. faulthandler installs an OS-level handler that dumps
    # the Python stack of every thread at the moment of the fault, which turns
    # the next occurrence from "it crashed" into a file and a line number.
    # Kept permanently: it costs nothing until something goes very wrong.
    # The launcher's `>>` redirect makes stdout strict cp1252: one arrow or
    # Georgian letter in a print() raised and killed the engine at boot
    # (2026-10-24). A log line may lose a glyph; GOAT may not die of it.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except Exception:  # noqa: BLE001 — pythonw has no stream at all
            pass

    try:
        import faulthandler
        crash_log = open(os.path.join(GOAT_ROOT, "python", "goat-crash.log"),
                         "a", buffering=1, encoding="utf-8", errors="replace")
        crash_log.write(f"\n==== session {time.strftime('%Y-%m-%d %H:%M:%S')} "
                        f"pid {os.getpid()} ====\n")
        faulthandler.enable(file=crash_log, all_threads=True)
        if sys.platform != "win32":   # `kill -USR1 <pid>`: every thread's stack, live
            import signal
            faulthandler.register(signal.SIGUSR1, file=crash_log, all_threads=True)
    except Exception:  # noqa: BLE001 — never let instrumentation stop the app
        pass

    # Engine dies with GOAT, always (2026-09-27): an orphaned claude.exe kept
    # goat-app.log locked after a self-restart and the relaunch never came
    # up. See child_guard.py.
    try:
        import child_guard
        child_guard.start()
    except Exception:  # noqa: BLE001 — never let the guard stop the app
        pass

    # Own taskbar identity (otherwise Windows groups us under "Python").
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("KingKaglu.GOAT")
    except Exception:  # noqa: BLE001
        pass

    _sweep_inbox()
    # Qt walks every installed font at startup and DirectWrite can't open
    # the two DOS bitmap fonts (8514oem, Fixedsys) — two warnings at the top
    # of every log, about fonts GOAT never uses.
    os.environ.setdefault("QT_LOGGING_RULES", "qt.qpa.fonts.warning=false")
    # Keep the laptop awake while GOAT runs (his order 2026-10-18) so the
    # phone can always reach it. Screen may still turn off; ends when GOAT
    # exits. ES_CONTINUOUS | ES_SYSTEM_REQUIRED, on the main thread.
    try:
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)
        else:   # Linux: a systemd-inhibit child, released when we exit
            import plat_linux
            plat_linux.keep_awake(True)
    except Exception:  # noqa: BLE001
        pass
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)   # QtWebEngine (avatar_human)
    app = QApplication(sys.argv)
    app.setApplicationName("Aeon")
    if sys.platform != "win32" and os.path.exists(ICON_FONT_FILE):
        from PySide6.QtGui import QFontDatabase
        QFontDatabase.addApplicationFont(ICON_FONT_FILE)
    if sys.platform != "win32":
        # Wayland takes the dock icon and name from aeon.desktop
        app.setDesktopFileName("aeon")
    if os.path.exists(ICON):
        app.setWindowIcon(QIcon(ICON))
    win = GoatWindow()

    # Talking face (his ask 2026-11-25): floating avatar, lip-synced to out_level.
    avatar = None
    try:
        import avatar as _avatar_mod
        # the photo face lives on the home page now; no floating copy too
        if _avatar_mod.enabled() and not isinstance(
                getattr(win, "home_face", None), _avatar_mod.HomeFace):
            avatar = _avatar_mod.AvatarWindow()
            avatar.activated.connect(win.expand)
            if not _avatar_mod.hidden_by_flag():
                avatar.show()
    except Exception as e:  # never let the face take the window down
        print(f"[avatar] off: {e}", flush=True)
        avatar = None
    avatar_ticks = [0]

    # Boot latency (2026-07-15, "it needs so much time to turn on"): the
    # goat_app import is heavy (Qt, the SDK, audio stack) — seconds warm,
    # much longer on a cold disk cache — and used to run BEFORE the window
    # existed, so launching looked like nothing was happening. Paint the
    # window immediately, import the engine on a side thread, bind it on
    # the main thread the moment the import lands.
    # --startup: Windows launched us at login (Startup-folder shortcut).
    # Come up as the dot, silent, until he says my name.
    startup = "--startup" in sys.argv
    win.showFullScreen()
    if startup:
        win.collapse()   # before the loop paints: no full-screen flash
    else:
        win.home_presence.ignite()  # boot ritual: the ring draws itself

    holder: dict = {}

    def _import_engine():
        try:
            from goat_app import GoatApp
            holder["cls"] = GoatApp
        except Exception:  # noqa: BLE001 — surface it, don't die silently
            import traceback
            traceback.print_exc()
    imp = threading.Thread(target=_import_engine, daemon=True)
    imp.start()

    def _bind_when_ready():
        if imp.is_alive():
            QTimer.singleShot(50, _bind_when_ready)
            return
        if "cls" not in holder:
            win.post_event(
                "status", "engine import failed — check python\\goat-app.log")
            return
        goat = holder["cls"](emit=win.post_event)
        goat.quiet_boot = startup
        holder["goat"] = goat
        win.on_submit = goat.submit_text
        win.on_work = goat.submit_work
        win.on_files = goat.submit_files
        win.bind_engine(goat)

        def engine():
            import asyncio
            import traceback
            try:
                asyncio.run(goat.run())
            except Exception:  # noqa: BLE001 — surface it, don't die silently
                traceback.print_exc()
                win.post_event(
                    "status", "engine crashed — check python\\goat-app.log")
            else:
                win.post_event("status", "engine stopped")

        threading.Thread(target=engine, daemon=True).start()
    QTimer.singleShot(50, _bind_when_ready)

    timer = QTimer()
    def tick():
        goat = holder.get("goat")
        if goat is None:
            win.hud_tick(0.2, "booting", False)
            return
        if goat.audio.is_tts_playing:
            state = "speaking"
            level = goat.audio.out_level * 6
        elif getattr(goat, "talk_busy", False):
            state = "thinking"       # talking brain composing (middle)
            level = 0.25
        elif goat.busy:
            state = "working"        # working brain building (left), silent
            level = 0.2
        else:
            level = (goat.audio._raw_rms_ema or 0.0) * 12
            state = "listening" if level > 0.35 else "idle"
        win.hud_tick(level, state, state in ("idle", "listening"))
        hf = getattr(win, "home_face", None)
        if hf is not None and win.isVisible() and not win.isMinimized():
            lip = getattr(goat.audio, "lip", None)
            hf.feed(goat.audio.out_level if state == "speaking" else 0.0,
                    "asleep" if getattr(goat, "_asleep", False) else state,
                    getattr(goat.audio, "out_bright", 0.0),
                    lip.now() if lip and state == "speaking" else None)
        if avatar is not None:
            lip = getattr(goat.audio, "lip", None)
            avatar.feed(goat.audio.out_level if state == "speaking" else 0.0, state,
                        lip.now(ahead=0.13) if lip and state == "speaking" else None)
            avatar_ticks[0] += 1
            if avatar_ticks[0] % 30 == 0:      # workspace/avatar.off toggles it live
                off = _avatar_mod.hidden_by_flag()
                if off and avatar.isVisible():
                    avatar.hide()
                elif not off and not avatar.isVisible() and not getattr(avatar, "_user_hid", False):
                    avatar.show()
        tts = goat.tts
        win.update_spoken(tts.spoken_text(),
                          tts.ahead_text() if hasattr(tts, "ahead_text") else "")
    timer.timeout.connect(tick)
    timer.start(33)

    code = app.exec()
    if holder.get("goat"):
        holder["goat"].shutdown_audio()
    os._exit(code)  # asyncio daemon thread has no clean cross-thread stop


if __name__ == "__main__":
    main()
