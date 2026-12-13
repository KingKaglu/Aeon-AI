"""Aeon Web Hands: drive HIS browser by what pages say, not by pixels.

His order 2026-12-13 ("it's still taking screenshots — is there any other
way?"): on Linux the screen path is a portal screenshot + Tesseract OCR per
look, a few seconds each, and a TikTok logout was a dozen of them. The
extension in browser-ext/aeon-web connects here over a local WebSocket and
runs find / click / hover / fill / text / tabs inside the page in
milliseconds, in his everyday browser with his sign-ins (Chrome forbids
remote debugging on the everyday profile, so CDP can't do this).

Security:
- Listens on 127.0.0.1 only.
- The extension must present the token (workspace/.web-bridge/token.txt,
  baked into the unpacked extension's config.js by `install`) AND come from a
  chrome-extension:// origin. A web page can open a WebSocket to localhost,
  but cannot fake its Origin header, and doesn't know the token.
- Clicks and fills pass screen_tools' gate (risky words, banking windows)
  before they're sent (see screen_tools.browser).

Setup once: `python web_bridge.py install`, then in the browser open
chrome://extensions (brave://extensions), turn on Developer mode, "Load
unpacked" -> browser-ext/aeon-web. `python web_bridge.py status` checks it.
"""
from __future__ import annotations

import asyncio
import itertools
import json
import os
import secrets
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
EXT_DIR = os.path.join(ROOT, "browser-ext", "aeon-web")
DIR = os.path.join(ROOT, "workspace", ".web-bridge")
TOKEN_PATH = os.path.join(DIR, "token.txt")
PORT = int(os.environ.get("GOAT_WEB_PORT", "8799"))
ENABLED = os.environ.get("GOAT_WEB_BRIDGE", "on").strip().lower() not in (
    "off", "0", "no", "false")


class WebError(RuntimeError):
    """The extension answered with an error, or isn't connected."""


def load_token() -> str:
    try:
        with open(TOKEN_PATH, encoding="utf-8") as fh:
            tok = fh.read().strip()
        if len(tok) >= 32:
            return tok
    except OSError:
        pass
    os.makedirs(DIR, exist_ok=True)
    tok = secrets.token_urlsafe(32)
    with open(TOKEN_PATH, "w", encoding="utf-8") as fh:
        fh.write(tok)
    try:
        os.chmod(TOKEN_PATH, 0o600)
    except OSError:
        pass
    return tok


def install() -> str:
    """Write the extension's config.js (gitignored) with port + token."""
    tok = load_token()
    path = os.path.join(EXT_DIR, "config.js")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("// Written by `python web_bridge.py install`. Private: never commit.\n"
                 f"self.AEON = {json.dumps({'port': PORT, 'token': tok})};\n")
    return path


class Bridge:
    """One connected extension at a time (the newest wins)."""

    def __init__(self):
        self.token = load_token()
        self.ws = None
        self.hello: dict = {}
        self.connected_at = 0.0
        self.loop: asyncio.AbstractEventLoop | None = None
        self._pending: dict[int, asyncio.Future] = {}
        self._ids = itertools.count(1)
        self._runner = None
        self.on_change = None           # fn(connected: bool, info: dict) — the UI

    # ---- server ---------------------------------------------------------
    async def start(self) -> bool:
        if not ENABLED:
            return False
        from aiohttp import web
        self.loop = asyncio.get_running_loop()
        app = web.Application()
        app.router.add_get("/ext", self._ext)
        app.router.add_get("/health", self._health)
        self._runner = web.AppRunner(app, access_log=None)
        await self._runner.setup()
        await web.TCPSite(self._runner, "127.0.0.1", PORT).start()
        print(f"[web] bridge on 127.0.0.1:{PORT}", flush=True)
        return True

    async def stop(self):
        if self._runner is not None:
            await self._runner.cleanup()

    async def _health(self, request):
        from aiohttp import web
        return web.json_response({"connected": self.connected()})

    async def _ext(self, request):
        from aiohttp import web, WSMsgType
        origin = request.headers.get("Origin", "")
        tok = request.query.get("token", "")
        if not origin.startswith("chrome-extension://") or not secrets.compare_digest(
                tok, self.token):
            return web.Response(status=403, text="no")
        ws = web.WebSocketResponse(heartbeat=30)
        await ws.prepare(request)
        old, self.ws = self.ws, ws
        if old is not None and not old.closed:
            await old.close()
        self.connected_at = time.time()
        print(f"[web] extension connected ({origin})", flush=True)
        try:
            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    continue
                try:
                    data = json.loads(msg.data)
                except ValueError:
                    continue
                if data.get("hello"):
                    self.hello = data
                    self._tell(True)
                    continue
                fut = self._pending.pop(data.get("id"), None)
                if fut is not None and not fut.done():
                    fut.set_result(data)
        finally:
            if self.ws is ws:
                self.ws = None
                for fut in self._pending.values():
                    if not fut.done():
                        fut.set_exception(WebError("browser extension disconnected"))
                self._pending.clear()
                print("[web] extension disconnected", flush=True)
                self._tell(False)
        return ws

    def _tell(self, up: bool) -> None:
        if self.on_change:
            try:
                self.on_change(up, dict(self.hello or {}))
            except Exception:  # noqa: BLE001
                pass

    # ---- calls ----------------------------------------------------------
    def connected(self) -> bool:
        return self.ws is not None and not self.ws.closed

    async def acall(self, cmd: str, timeout: float = 20.0, **args):
        if not self.connected():
            raise WebError("the Aeon Web Hands extension isn't connected "
                           "(browser closed, or not installed: python web_bridge.py install)")
        i = next(self._ids)
        fut = asyncio.get_running_loop().create_future()
        self._pending[i] = fut
        await self.ws.send_str(json.dumps({"id": i, "cmd": cmd, "args": args}))
        try:
            data = await asyncio.wait_for(fut, timeout)
        finally:
            self._pending.pop(i, None)
        if not data.get("ok"):
            raise WebError(str(data.get("error") or "failed"))
        res = data.get("result")
        if isinstance(res, dict) and res.get("ok") is False:
            raise WebError(str(res.get("error") or "failed"))
        return res

    def call(self, cmd: str, timeout: float = 20.0, **args):
        """From a worker thread (never from the bridge's own loop)."""
        if self.loop is None:
            raise WebError("web bridge not started")
        return asyncio.run_coroutine_threadsafe(
            self.acall(cmd, timeout, **args), self.loop).result(timeout + 2)


_bridge: Bridge | None = None


def get() -> Bridge | None:
    return _bridge


async def start() -> Bridge | None:
    """Called once from GoatApp.run(). Failure leaves Aeon intact."""
    global _bridge
    if _bridge is not None:
        return _bridge
    b = Bridge()
    try:
        if await b.start():
            _bridge = b
    except OSError as e:
        print(f"[web] bridge not started: {e}", flush=True)
    return _bridge


def ready() -> bool:
    return _bridge is not None and _bridge.connected()


def _cli(argv: list[str]) -> int:
    cmd = argv[0] if argv else "status"
    if cmd == "install":
        path = install()
        print(f"wrote {path}\nNow: open chrome://extensions (or brave://extensions),"
              f" turn on Developer mode, Load unpacked -> {EXT_DIR}\n"
              "Restart Aeon if it was running before the token existed.")
        return 0
    if cmd == "status":
        import urllib.request
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=2) as r:
                print(r.read().decode())
        except OSError as e:
            print(f"Aeon's web bridge is not answering on {PORT}: {e}")
            return 1
        return 0
    print("usage: web_bridge.py install|status")
    return 2


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
