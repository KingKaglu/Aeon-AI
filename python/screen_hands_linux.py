"""screen_hands for Linux (2026-11-22 Linux port). Same functions and return
shapes as screen_hands_win.py; screen_hands.py picks one at import.

What stands in for Win32 here:
- Eyes: xdg-desktop-portal Screenshot (works on GNOME Wayland; the first call
  may show GNOME's "allow screenshots" prompt once), mss on X11.
- Hands: ydotool through /dev/uinput (needs the ydotoold user service), so
  input works on Wayland and X11 alike. Text a US keymap can't type (Georgian,
  emoji) goes through the clipboard and ctrl+v.
- Windows: AT-SPI (atspi_lite). Wayland lets no client raise, move or read the
  geometry of another app's window, so focus/minimize work only on the window
  that already has focus (via GNOME's own shortcuts), and window rectangles are
  the whole screen when the toolkit doesn't report them.
- The cursor position can't be read on Wayland: we report where we last put it.
- Aeon hands (2026-11-24): our own GNOME Shell extension (linux/aeon-hands@
  kingkaglu) lifts all of the above when it is loaded: real window rects,
  focus/maximize/minimize/close any window, exact pointer warp and position.
"""
from __future__ import annotations

import contextlib
import io
import os
import shutil
import subprocess
import threading
import time

import plat_linux

ENABLED = os.environ.get("GOAT_SCREEN", "on").strip().lower() not in (
    "off", "0", "no", "false")
_LOCK = threading.RLock()
LIVE_TITLE = "GOAT live"

_last_xy = [0, 0]


def _guard() -> None:
    if not ENABLED:
        raise RuntimeError("screen hands are disabled (GOAT_SCREEN=off)")


def dpi_init() -> None:
    """Nothing to do: Linux compositors hand out physical pixels to capture."""


# --------------------------------------------------------------------------
# Geometry
# --------------------------------------------------------------------------

def monitors() -> list[dict]:
    out = []
    try:
        from PySide6.QtGui import QGuiApplication
        app = QGuiApplication.instance()
        if app is not None:
            prim = QGuiApplication.primaryScreen()
            for i, s in enumerate(QGuiApplication.screens(), start=1):
                g, r = s.geometry(), s.devicePixelRatio()
                out.append({"index": i, "left": int(g.x() * r), "top": int(g.y() * r),
                            "width": int(g.width() * r), "height": int(g.height() * r),
                            "primary": s is prim})
            if out:
                return out
    except Exception:  # noqa: BLE001
        pass
    try:
        import mss
        with mss.mss() as sct:
            for i, m in enumerate(sct.monitors[1:], start=1):
                out.append({"index": i, "left": m["left"], "top": m["top"],
                            "width": m["width"], "height": m["height"],
                            "primary": m["left"] == 0 and m["top"] == 0})
    except Exception:  # noqa: BLE001 — no X at all
        pass
    return out or [{"index": 1, "left": 0, "top": 0, "width": 1920,
                    "height": 1080, "primary": True}]


def virtual_screen() -> tuple[int, int, int, int]:
    ms = monitors()
    left = min(m["left"] for m in ms)
    top = min(m["top"] for m in ms)
    right = max(m["left"] + m["width"] for m in ms)
    bottom = max(m["top"] + m["height"] for m in ms)
    return left, top, right - left, bottom - top


def _abs_coords(x: int, y: int) -> tuple[int, int]:
    vx, vy, vw, vh = virtual_screen()
    nx = int(round((x - vx) * 65535 / max(vw - 1, 1)))
    ny = int(round((y - vy) * 65535 / max(vh - 1, 1)))
    return max(0, min(65535, nx)), max(0, min(65535, ny))


def cursor_pos() -> tuple[int, int]:
    """Wayland never tells a client where the pointer is; X11 does."""
    if not plat_linux.wayland() and shutil.which("xdotool"):
        out = plat_linux.run(["xdotool", "getmouselocation", "--shell"])
        vals = dict(line.split("=", 1) for line in out.split() if "=" in line)
        if "X" in vals:
            return int(vals["X"]), int(vals["Y"])
    p = _hands("Pointer")
    if isinstance(p, list) and len(p) == 2:
        f = _scale_factor()
        return int(round(p[0] * f)), int(round(p[1] * f))
    return _last_xy[0], _last_xy[1]


# --------------------------------------------------------------------------
# Eyes
# --------------------------------------------------------------------------

def _portal_png(timeout: float = 8.0) -> bytes:
    """One full-desktop PNG through org.freedesktop.portal.Screenshot."""
    from jeepney import DBusAddress, MatchRule, new_method_call
    from jeepney.io.blocking import open_dbus_connection
    from urllib.parse import unquote, urlparse
    token = f"aeon{os.getpid()}_{int(time.time() * 1000) % 10**8}"
    with open_dbus_connection(bus="SESSION") as conn:
        sender = conn.unique_name.lstrip(":").replace(".", "_")
        path = f"/org/freedesktop/portal/desktop/request/{sender}/{token}"
        rule = MatchRule(type="signal", interface="org.freedesktop.portal.Request",
                         member="Response", path=path)
        conn.send_and_get_reply(new_method_call(
            DBusAddress("/org/freedesktop/DBus", bus_name="org.freedesktop.DBus",
                        interface="org.freedesktop.DBus"),
            "AddMatch", "s", (rule.serialise(),)))
        portal = DBusAddress("/org/freedesktop/portal/desktop",
                             bus_name="org.freedesktop.portal.Desktop",
                             interface="org.freedesktop.portal.Screenshot")
        with conn.filter(rule) as queue:
            conn.send_and_get_reply(new_method_call(
                portal, "Screenshot", "sa{sv}",
                ("", {"handle_token": ("s", token), "interactive": ("b", False)})))
            sig = conn.recv_until_filtered(queue, timeout=timeout)
    code, results = sig.body
    if code != 0:
        raise OSError("screenshot refused (portal answer %d) — allow Aeon in "
                      "Settings > Apps > Screenshot" % code)
    file = unquote(urlparse(results["uri"][1]).path)
    try:
        with open(file, "rb") as fh:
            return fh.read()
    finally:
        with contextlib.suppress(OSError):
            os.remove(file)        # the portal saves into ~/Pictures


def _grab(region, monitor):
    """PIL RGB image + the real-screen box it came from."""
    from PIL import Image
    if plat_linux.wayland():
        img = Image.open(io.BytesIO(_portal_png())).convert("RGB")
        box = (0, 0, img.size[0], img.size[1])
        if monitor:
            ms = monitors()
            if not 1 <= monitor <= len(ms):
                raise ValueError(f"no monitor {monitor} (have {len(ms)})")
            m = ms[monitor - 1]
            box = (m["left"], m["top"], m["width"], m["height"])
        if region:
            box = (int(region[0]), int(region[1]), max(1, int(region[2])),
                   max(1, int(region[3])))
        if box != (0, 0, img.size[0], img.size[1]):
            img = img.crop((box[0], box[1], box[0] + box[2], box[1] + box[3]))
        return img, box
    import mss
    with mss.mss() as sct:
        if region:
            left, top, width, height = region
            box = {"left": int(left), "top": int(top),
                   "width": max(1, int(width)), "height": max(1, int(height))}
        elif monitor:
            mons = sct.monitors
            if not 1 <= monitor < len(mons):
                raise ValueError(f"no monitor {monitor} (have {len(mons) - 1})")
            box = mons[monitor]
        else:
            box = sct.monitors[0]
        raw = sct.grab(box)
        img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    return img, (box["left"], box["top"], box["width"], box["height"])


def grab_bgr(region=None, monitor=None):
    """numpy BGR frame — what dxcam/mss callers (live_eyes, game_pilot) want."""
    import numpy as np
    img, _ = _grab(region, monitor)
    return np.asarray(img)[:, :, ::-1].copy()


def _draw_grid(img, origin, scale, step) -> None:
    from PIL import ImageDraw, ImageFont
    draw = ImageDraw.Draw(img, "RGBA")
    font = None
    for f in ("DejaVuSansMono.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"):
        with contextlib.suppress(OSError):
            font = ImageFont.truetype(f, 13)
            break
    font = font or ImageFont.load_default()
    ox, oy = origin
    w, h = img.size
    first_x = ((ox + step - 1) // step) * step
    for real in range(first_x, ox + int(w / scale) + 1, step):
        px = int((real - ox) * scale)
        if 0 <= px < w:
            draw.line([(px, 0), (px, h)], fill=(255, 0, 90, 70), width=1)
            draw.rectangle([px + 1, 1, px + 46, 16], fill=(0, 0, 0, 150))
            draw.text((px + 3, 2), str(real), fill=(255, 210, 0, 255), font=font)
    first_y = ((oy + step - 1) // step) * step
    for real in range(first_y, oy + int(h / scale) + 1, step):
        py = int((real - oy) * scale)
        if 0 <= py < h:
            draw.line([(0, py), (w, py)], fill=(255, 0, 90, 70), width=1)
            draw.rectangle([1, py + 1, 46, py + 16], fill=(0, 0, 0, 150))
            draw.text((3, py + 2), str(real), fill=(255, 210, 0, 255), font=font)


def _draw_cursor(img, origin, scale) -> None:
    from PIL import ImageDraw
    cx, cy = cursor_pos()
    px, py = int((cx - origin[0]) * scale), int((cy - origin[1]) * scale)
    if not (0 <= px < img.size[0] and 0 <= py < img.size[1]):
        return
    d = ImageDraw.Draw(img, "RGBA")
    d.ellipse([px - 9, py - 9, px + 9, py + 9], outline=(0, 230, 255, 255), width=2)


def _auto_step(scale: float) -> int:
    target = 90 / max(scale, 0.01)
    for step in (50, 100, 200, 250, 500, 1000):
        if step >= target:
            return step
    return 1000


def capture(region=None, monitor=None, max_edge: int = 1400, grid: bool = True,
            cursor: bool = True, grid_step: int | None = None) -> tuple[bytes, dict]:
    with _LOCK:
        img, (left, top, width, height) = _grab(region, monitor)
        scale = 1.0
        if max_edge and max(img.size) > max_edge:
            scale = max_edge / max(img.size)
            img = img.resize((max(1, int(img.size[0] * scale)),
                              max(1, int(img.size[1] * scale))), resample=1)
        step = grid_step or _auto_step(scale)
        if cursor and not plat_linux.wayland():
            _draw_cursor(img, (left, top), scale)
        if grid:
            _draw_grid(img, (left, top), scale, step)
        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=True)
        cx, cy = cursor_pos()
        return buf.getvalue(), {
            "region": {"left": left, "top": top, "width": width, "height": height},
            "image_size": {"width": img.size[0], "height": img.size[1]},
            "scale": round(scale, 4), "grid_step": step if grid else None,
            "cursor": {"x": cx, "y": cy},
        }


def pixel(x: int, y: int) -> tuple[int, int, int]:
    img, _ = _grab((x, y, 1, 1), None)
    return tuple(img.getpixel((0, 0))[:3])


# --------------------------------------------------------------------------
# Hands — ydotool (Wayland + X11), xdotool as the X11 fallback
# --------------------------------------------------------------------------

def _ydo(*args: str) -> None:
    if not shutil.which("ydotool"):
        raise RuntimeError("ydotool is not installed (sudo apt install ydotool)")
    env = os.environ
    if "YDOTOOL_SOCKET" not in env:   # linux/ydotoold.service keeps it private
        sock = os.path.join(env.get("XDG_RUNTIME_DIR", "/tmp"), ".ydotool_socket")
        if os.path.exists(sock):
            env = dict(env, YDOTOOL_SOCKET=sock)
    r = subprocess.run(["ydotool", *args], capture_output=True, text=True,
                       timeout=10, env=env)
    if r.returncode != 0 or "failed to connect" in (r.stderr or "").lower():
        raise RuntimeError("ydotool failed — is the ydotoold service running? "
                           "(systemctl --user start ydotoold) " + (r.stderr or "").strip()[:200])


# --------------------------------------------------------------------------
# Aeon hands — our GNOME Shell extension (linux/aeon-hands@kingkaglu)
# --------------------------------------------------------------------------
# Wayland lets no ordinary app raise, maximize or read the geometry of another
# app's window, or place the pointer. The shell itself can, so a tiny
# extension of ours does it over D-Bus. Everything below falls back to the
# old ydotool/AT-SPI ways when the extension isn't loaded (it goes live after
# the first login once it's installed: `python screen_hands_linux.py install`).

_SHELL_DEST = "org.gnome.Shell"
_HANDS_PATH = "/org/kingkaglu/AeonHands"
_HANDS_IFACE = "org.kingkaglu.AeonHands"
_HANDS_UUID = "aeon-hands@kingkaglu"
_hands_state = {"down_until": 0.0}


def _hands(method: str, sig: str = "", *args):
    """Call the extension; None when it isn't there (re-checked every 30 s)."""
    if time.monotonic() < _hands_state["down_until"] or not shutil.which("busctl"):
        return None
    import json
    cmd = ["busctl", "--user", "--json=short", "call", _SHELL_DEST, _HANDS_PATH,
           _HANDS_IFACE, method]
    if sig:
        cmd += [sig, *[str(a) for a in args]]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=3)
    except Exception:  # noqa: BLE001
        r = None
    if r is None or r.returncode != 0:
        _hands_state["down_until"] = time.monotonic() + 30.0
        return None
    try:
        data = json.loads(r.stdout)["data"]
    except Exception:  # noqa: BLE001
        return None
    return data[0] if len(data) == 1 else data


def hands_ready() -> bool:
    return _hands("Pointer") is not None


def _shell_windows() -> list[dict]:
    import json
    raw = _hands("List")
    if not raw:
        return []
    try:
        return json.loads(raw)
    except Exception:  # noqa: BLE001
        return []


def _shell_twin(w: dict, shell: list[dict] | None = None) -> dict | None:
    """The shell's window for an AT-SPI window: same title (and pid when it
    agrees), else the only window of that pid."""
    shell = _shell_windows() if shell is None else shell
    title = (w.get("title") or "").strip()
    same = [s for s in shell if s["title"].strip() == title] if title else []
    for s in same:
        if s["pid"] == w.get("pid"):
            return s
    if len(same) == 1:
        return same[0]
    if title:
        near = [s for s in shell if title.lower() in s["title"].lower()
                or s["title"].lower() in title.lower() and s["title"].strip()]
        if len(near) == 1:
            return near[0]
    mine = [s for s in shell if w.get("pid") and s["pid"] == w.get("pid")]
    return mine[0] if len(mine) == 1 else None


def install_hands() -> str:
    """Copy the extension into the user's extensions dir and enable it."""
    src = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "linux", _HANDS_UUID)
    dst = os.path.expanduser(f"~/.local/share/gnome-shell/extensions/{_HANDS_UUID}")
    os.makedirs(dst, exist_ok=True)
    for f in os.listdir(src):
        shutil.copy2(os.path.join(src, f), os.path.join(dst, f))
    ok = plat_linux.ok(["gnome-extensions", "enable", _HANDS_UUID])
    if not ok:     # a running Wayland shell only scans extensions at login
        out = plat_linux.run(["gsettings", "get", "org.gnome.shell", "enabled-extensions"])
        if _HANDS_UUID not in out:
            cur = out.strip().removeprefix("@as ").strip("[]").strip()
            new = f"[{cur + ', ' if cur else ''}'{_HANDS_UUID}']"
            plat_linux.ok(["gsettings", "set", "org.gnome.shell", "enabled-extensions", new])
    _hands_state["down_until"] = 0.0
    return "live" if hands_ready() else "installed; live after the next login"


@contextlib.contextmanager
def _flat_pointer():
    """ydotool moves are relative; GNOME's pointer acceleration would bend
    them. Flat profile at speed 0 maps one unit to one pixel while we move.
    `ydotool mousemove --absolute` first slams the pointer into the top-left
    corner, which fires GNOME's hot corner (the Activities overview opened on
    every click, 2026-11-24), so hot corners are off while we move."""
    gs = shutil.which("gsettings")
    key = "org.gnome.desktop.peripherals.mouse"
    ui = "org.gnome.desktop.interface"
    old = None
    hot = ""
    if gs:
        old = (plat_linux.run([gs, "get", key, "accel-profile"]).strip(),
               plat_linux.run([gs, "get", key, "speed"]).strip())
        hot = plat_linux.run([gs, "get", ui, "enable-hot-corners"]).strip()
        plat_linux.ok([gs, "set", key, "accel-profile", "flat"])
        plat_linux.ok([gs, "set", key, "speed", "0"])
        if hot == "true":
            plat_linux.ok([gs, "set", ui, "enable-hot-corners", "false"])
            time.sleep(0.03)      # let the shell drop its corner barrier
    try:
        yield
    finally:
        if gs and old and old[0]:
            plat_linux.ok([gs, "set", key, "accel-profile", old[0]])
            plat_linux.ok([gs, "set", key, "speed", old[1] or "0"])
        if hot == "true":
            time.sleep(0.03)      # pointer has left the corner before it re-arms
            plat_linux.ok([gs, "set", ui, "enable-hot-corners", "true"])


def _scale_factor() -> float:
    try:
        from PySide6.QtGui import QGuiApplication
        if QGuiApplication.instance():
            return float(QGuiApplication.primaryScreen().devicePixelRatio()) or 1.0
    except Exception:  # noqa: BLE001
        pass
    return 1.0


def _logical(x, y) -> tuple[int, int]:
    f = _scale_factor()
    return int(round(x / f)), int(round(y / f))


def move(x: int, y: int) -> tuple[int, int]:
    _guard()
    with _LOCK:
        if not plat_linux.wayland() and shutil.which("xdotool"):
            plat_linux.ok(["xdotool", "mousemove", str(int(x)), str(int(y))])
        elif _hands("Warp", "ii", *_logical(x, y)) is None:
            # ydotool --absolute lands on real screen pixels here: dividing by
            # Qt's devicePixelRatio (1.5 in Aeon) put clicks at 2/3 of the
            # target (2026-12-13). GOAT_YDOTOOL_SCALE overrides if a setup differs.
            f = float(os.environ.get("GOAT_YDOTOOL_SCALE", "1") or 1)
            with _flat_pointer():
                _ydo("mousemove", "--absolute", "-x", str(int(x / f)),
                     "-y", str(int(y / f)))
        _last_xy[:] = [int(x), int(y)]
        time.sleep(0.015)
        return cursor_pos()


_BTN = {"left": 0x00, "right": 0x01, "middle": 0x02}


def click(x=None, y=None, button: str = "left", clicks: int = 1,
          delay: float = 0.06) -> tuple[int, int]:
    _guard()
    if button not in _BTN:
        raise ValueError(f"button must be one of {sorted(_BTN)}")
    with _LOCK:
        if x is not None and y is not None:
            move(x, y)
            time.sleep(0.03)
        for i in range(max(1, clicks)):
            if i:
                time.sleep(delay)
            _ydo("click", hex(0xC0 | _BTN[button]))
        return cursor_pos()


def drag(x1, y1, x2, y2, button: str = "left", steps: int = 22) -> tuple[int, int]:
    _guard()
    if button not in _BTN:
        raise ValueError(f"button must be one of {sorted(_BTN)}")
    with _LOCK:
        move(x1, y1)
        time.sleep(0.05)
        _ydo("click", hex(0x40 | _BTN[button]))
        try:
            for i in range(1, max(1, steps) + 1):
                t = i / max(1, steps)
                move(int(x1 + (x2 - x1) * t), int(y1 + (y2 - y1) * t))
        finally:
            _ydo("click", hex(0x80 | _BTN[button]))
        return cursor_pos()


def scroll(clicks: int, x=None, y=None, horizontal: bool = False) -> tuple[int, int]:
    _guard()
    with _LOCK:
        if x is not None and y is not None:
            move(x, y)
            time.sleep(0.03)
        n = int(clicks)
        if n:
            # ydotool wheel: positive y = down in evdev terms
            dx, dy = ((1 if n > 0 else -1), 0) if horizontal else (0, (-1 if n > 0 else 1))
            for _ in range(abs(n)):
                _ydo("mousemove", "--wheel", "-x", str(dx), "-y", str(dy))
                time.sleep(0.02)
        return cursor_pos()


# Linux evdev key codes (linux/input-event-codes.h)
KEY = {
    "esc": 1, "escape": 1, "backspace": 14, "tab": 15, "enter": 28, "return": 28,
    "ctrl": 29, "control": 29, "shift": 42, "alt": 56, "menu": 56, "space": 57,
    "capslock": 58, "numlock": 69, "scrolllock": 70, "home": 102, "up": 103,
    "pageup": 104, "left": 105, "right": 106, "end": 107, "down": 108,
    "pagedown": 109, "insert": 110, "delete": 111, "del": 111,
    "volumemute": 113, "volumedown": 114, "volumeup": 115, "pause": 119,
    "win": 125, "lwin": 125, "super": 125, "meta": 125, "rwin": 126,
    "apps": 127, "menukey": 127, "printscreen": 99, "clear": 111,
    "medianext": 163, "mediaplay": 164, "mediaprev": 165, "mediastop": 166,
    "minus": 12, "equals": 13, "plus": 13, "lbracket": 26, "rbracket": 27,
    "semicolon": 39, "quote": 40, "backtick": 41, "tilde": 41, "backslash": 43,
    "comma": 51, "period": 52, "slash": 53,
}
KEY.update({f"f{n}": 58 + n for n in range(1, 11)})
KEY.update({"f11": 87, "f12": 88})
KEY.update({f"f{n}": 170 + n for n in range(13, 25)})       # F13..F24 = 183..194
for _row, _start in (("1234567890", 2), ("qwertyuiop", 16), ("asdfghjkl", 30),
                     ("zxcvbnm", 44)):
    KEY.update({c: _start + i for i, c in enumerate(_row)})
KEY.update({f"num{n}": c for n, c in zip(range(10), (82, 79, 80, 81, 75, 76, 77, 71, 72, 73))})
_SHIFTED = dict(zip('!@#$%^&*()_+{}:"~|<>?', "1234567890-=[];'`\\,./"))
_PUNCT = {"-": "minus", "=": "equals", "[": "lbracket", "]": "rbracket",
          ";": "semicolon", "'": "quote", "`": "backtick", "\\": "backslash",
          ",": "comma", ".": "period", "/": "slash", " ": "space"}
_EXTENDED: set = set()   # Windows-only notion; kept so imports don't break


def _vk(name: str) -> int:
    key = name.strip().lower()
    if key in KEY:
        return KEY[key]
    if key in _PUNCT:
        return KEY[_PUNCT[key]]
    raise ValueError(f"unknown key {name!r}")


_CLOSE_CHORDS = ({"alt", "f4"}, {"ctrl", "f4"})


def _refuse_closing_self(combo: str) -> None:
    hits = [c for c in combo.lower().split()
            if {p for p in c.split("+") if p} in _CLOSE_CHORDS]
    if not hits:
        return
    fg = foreground()
    if fg is None:
        raise ValueError(f"refused {hits[0]}: couldn't verify the foreground window")
    if fg["pid"] == os.getpid():
        raise ValueError(
            f"refused {hits[0]}: Aeon's own window has focus, so it would close "
            "Aeon itself. Focus the target window first.")
    import close_guard
    import guards
    if not guards.asks():
        return
    key = close_guard.approval_key("screen-key", combo.strip().lower(),
                                   {"hwnd": fg["hwnd"], "pid": fg["pid"]})
    if close_guard.granted(key):
        return
    try:
        reason = close_guard.window_reason(fg["hwnd"])
    except Exception:  # noqa: BLE001
        reason = "the foreground window could not be checked safely"
    if reason:
        close_guard.ask(reason, key=key, strict_yes=True,
                        no_line="I won't close that window.")
        raise ValueError(f"refused {hits[0]}. " + close_guard.block_message(reason))


def press(combo: str, times: int = 1) -> str:
    _guard()
    _refuse_closing_self(combo)
    with _LOCK:
        done = []
        for _ in range(max(1, times)):
            for chord in combo.split():
                codes = [_vk(p) for p in chord.split("+") if p]
                if not codes:
                    continue
                _ydo("key", *[f"{c}:1" for c in codes],
                     *[f"{c}:0" for c in reversed(codes)])
                done.append(chord)
                time.sleep(0.04)
        return " ".join(done)


def type_text(text: str, wpm: int = 0) -> int:
    """ASCII through ydotool type; anything else through the clipboard."""
    _guard()
    with _LOCK:
        if text.isascii():
            delay = str(int(60000 / (wpm * 5))) if wpm else "4"
            _ydo("type", "--key-delay", delay, "--", text)
        else:
            old = plat_linux.clip_get()
            if not plat_linux.clip_set(text):
                raise RuntimeError("can't type non-ASCII text: wl-clipboard missing")
            time.sleep(0.05)
            _ydo("key", "29:1", "47:1", "47:0", "29:0")      # ctrl+v
            time.sleep(0.15)
            if old:
                plat_linux.clip_set(old)
        return len(text)


def _utf16_units(ch: str) -> list[int]:
    b = ch.encode("utf-16-le")
    return [int.from_bytes(b[i:i + 2], "little") for i in range(0, len(b), 2)]


# --------------------------------------------------------------------------
# Windows (AT-SPI)
# --------------------------------------------------------------------------

_refs: dict[int, tuple] = {}


def _hid(ref) -> int:
    h = abs(hash(ref)) % (2 ** 31 - 1) or 1
    _refs[h] = ref
    return h


_win_cache = {"t": 0.0, "found": [], "busy": False}
_win_lock = threading.Lock()


def _scan_windows() -> list:
    import atspi_lite
    try:
        found = atspi_lite.windows()
    except Exception:  # noqa: BLE001
        found = []
    with _win_lock:
        _win_cache.update(t=time.monotonic(), found=found, busy=False)
    return found


def _on_gui_thread() -> bool:
    try:
        from PySide6.QtCore import QCoreApplication, QThread
        app = QCoreApplication.instance()
        return app is not None and QThread.currentThread() is app.thread()
    except Exception:  # noqa: BLE001
        return False


def _found_windows() -> list:
    """AT-SPI is a D-Bus round trip per app. The Qt GUI thread must never
    wait on it (a hung app, or Qt itself, would freeze the window): there it
    gets the last scan and a fresh one starts in the background."""
    if not _on_gui_thread():
        return _scan_windows()
    with _win_lock:
        stale = time.monotonic() - _win_cache["t"] > 1.0
        if stale and not _win_cache["busy"]:
            _win_cache["busy"] = True
            threading.Thread(target=_scan_windows, daemon=True,
                             name="atspi-windows").start()
        return list(_win_cache["found"])


def windows(all_windows: bool = False) -> list[dict]:
    found = _found_windows()
    vx, vy, vw, vh = virtual_screen()
    shell = _shell_windows() if not _on_gui_thread() else []
    out = []
    for w in found:
        twin = _shell_twin(w, shell) if shell else None
        if twin:          # the shell knows the real frame, focus and minimized
            f = _scale_factor()
            w = dict(w, left=int(twin["x"] * f), top=int(twin["y"] * f),
                     width=int(twin["w"] * f), height=int(twin["h"] * f),
                     minimized=twin["minimized"], active=twin["focused"])
        if not all_windows and not w["title"].strip():
            continue
        if w["app"] in ("gnome-shell", "gjs") and not all_windows:
            continue                  # shell chrome and desktop icons
        left, top, width, height = w["left"], w["top"], w["width"], w["height"]
        if width <= 1 or height <= 1 or (left, top) == (0, 0):
            left, top, width, height = vx, vy, vw, vh   # Wayland hides geometry
        out.append({"hwnd": _hid(w["ref"]), "title": w["title"], "pid": w["pid"] or 0,
                    "left": left, "top": top, "width": width, "height": height,
                    "minimized": w["minimized"], "active": w["active"],
                    "app": w["app"]})
    out.sort(key=lambda w: not w["active"])   # front window first, like Z-order
    return out


def ref_of(hwnd: int):
    return _refs.get(int(hwnd))


def client_rect(hwnd: int) -> tuple[int, int, int, int]:
    for w in windows(all_windows=True):
        if w["hwnd"] == int(hwnd):
            return w["left"], w["top"], w["width"], w["height"]
    return virtual_screen()


def _match(target: str) -> dict:
    target = str(target)
    if target.isdigit():
        for w in windows(all_windows=True):
            if w["hwnd"] == int(target):
                return w
        raise ValueError(f"no window with hwnd {target}")
    t = target.strip().lower()
    wins = windows()
    for w in wins:
        if w["title"].strip().lower() == t:
            return w
    for w in wins:
        if t in w["title"].lower() or t == str(w.get("app", "")).lower():
            return w
    raise ValueError(f"no visible window matching {target!r}")


def foreground() -> dict | None:
    for w in windows(all_windows=True):
        if w.get("active"):
            return w
    return None


def focus_window(target: str) -> dict:
    """GNOME Wayland doesn't let one app raise another. We ask the window's
    toolkit to take focus (some do) and report honestly whether it worked."""
    _guard()
    import atspi_lite
    with _LOCK:
        w = _match(target)
        if w.get("active"):
            w["focused"] = True
            return w
        twin = _shell_twin(w)
        if twin and _hands("Activate", "u", twin["id"]):
            time.sleep(0.12)
        else:
            ref = ref_of(w["hwnd"])
            if ref:
                atspi_lite.focus(ref)
                time.sleep(0.15)
        fg = foreground()
        w["focused"] = bool(fg and fg["hwnd"] == w["hwnd"])
        if not w["focused"]:
            w["note"] = ("GNOME on Wayland won't let Aeon bring this window "
                         "forward; click it or use the Activities overview")
        return w


def window_state(target: str, state: str) -> dict:
    """minimize | maximize | restore — GNOME shortcuts, so only the front window."""
    _guard()
    chord = {"minimize": "win+h", "maximize": "win+up", "restore": "win+down"}.get(state)
    if chord is None:
        raise ValueError("state must be minimize, maximize or restore")
    w = _match(target)
    twin = _shell_twin(w)
    if twin and _hands("State", "us", twin["id"], state):
        time.sleep(0.1)
        w["state"] = state
        return w
    if not w.get("active"):
        raise ValueError(f"can only {state} the window in front on GNOME Wayland "
                         f"('{w['title'][:40]}' isn't)")
    press(chord)
    time.sleep(0.1)
    w["state"] = state
    return w


# --------------------------------------------------------------------------
# Getting out of Aeon's own way (Qt, in-process)
# --------------------------------------------------------------------------

_aside: dict | None = None


def _qt_tops():
    try:
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is None:
            return []
        return [w for w in app.topLevelWidgets() if w.isVisible()
                and w.windowTitle() != LIVE_TITLE]
    except Exception:  # noqa: BLE001
        return []


def _qt_call(widget, slot: str) -> None:
    from PySide6.QtCore import QMetaObject, Qt
    QMetaObject.invokeMethod(widget, slot, Qt.ConnectionType.QueuedConnection)


def self_window() -> dict | None:
    """Aeon's own main window, from Qt (AT-SPI skips our own process)."""
    for t in _qt_tops():
        if t.windowTitle().strip() in ("GOAT", "Aeon") or not t.parent():
            g = t.frameGeometry()
            return {"hwnd": 0, "title": t.windowTitle(), "pid": os.getpid(),
                    "left": g.x(), "top": g.y(), "width": g.width(),
                    "height": g.height(), "minimized": t.isMinimized(),
                    "active": t.isActiveWindow(), "app": "aeon"}
    return None


def is_topmost(hwnd: int) -> bool:
    return False


def set_topmost(hwnd: int, on: bool) -> None:
    """Qt owns the stay-on-top flag on Linux; nothing to do by handle."""


def _own_windows(pid: int):
    w = self_window()
    return w, []


def stand_aside(minimize: bool = True) -> dict:
    global _aside
    tops = _qt_tops()
    if not tops:
        return {"aside": False, "reason": "Aeon's own window was not found"}
    if _aside is None:
        _aside = {"widgets": tops}
    for t in tops:
        _qt_call(t, "hide")
    time.sleep(0.25)
    return {"aside": True, "hwnd": 0, "minimized": bool(minimize), "was_topmost": True}


def step_back_in() -> dict:
    global _aside
    want = _aside or {"widgets": []}
    for t in want["widgets"]:
        with contextlib.suppress(Exception):
            _qt_call(t, "show")
    _aside = None
    time.sleep(0.15)
    return {"restored": bool(want["widgets"]), "hwnd": 0, "topmost": True}


@contextlib.contextmanager
def _live_glass():
    yield


def close_window(hwnd: int) -> str:
    """WM_CLOSE's stand-in. The front window gets GNOME's close shortcut
    (alt+f4 on GNOME only closes a window, it never opens a shutdown dialog);
    any other window only through its own accessible Close button."""
    _guard()
    import atspi_lite
    w = None
    for x in windows(all_windows=True):
        if x["hwnd"] == int(hwnd):
            w = x
    if w is None:
        raise ValueError("that window is gone")
    if w["pid"] == os.getpid():
        raise ValueError("refused: that is Aeon's own window")
    twin = _shell_twin(w)
    if twin and twin["pid"] != os.getpid() and _hands("State", "us", twin["id"], "close"):
        return "closed"
    if w.get("active"):
        with _LOCK:
            _ydo("key", "56:1", "62:1", "62:0", "56:0")      # alt+f4
        return "closed"
    ref = ref_of(hwnd)
    hit = atspi_lite.find(ref, lambda n: 100 if n.strip().lower() == "close" else 0,
                          timeout=1.5) if ref else None
    if hit and atspi_lite.press(hit["ref"]):
        return "closed"
    raise ValueError("GNOME on Wayland only lets Aeon close the window in front")


if __name__ == "__main__":
    import sys
    if sys.argv[1:2] == ["install"]:
        print(install_hands())
    else:
        print("aeon hands:", "live" if hands_ready() else "not loaded")
