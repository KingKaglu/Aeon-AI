"""Telegram bridge: Giorgi messages Aeon's Telegram bot from anywhere, Aeon
answers in the same chat.

Two transports, picked from .goat-secrets.json:
  worker  telegram_worker_url + telegram_worker_key set: Telegram's webhook
          hits the Cloudflare Worker (cloud/telegram-worker); this side keeps
          ONE outbound websocket to it (no open ports). Messages sent while
          the laptop is off wait in the Worker and arrive on reconnect.
  poll    only telegram_bot_token set: long-poll getUpdates straight from
          the laptop. Works without any cloud piece.
Only the paired owner (telegram_owner_id) is heard. Pairing: open
t.me/<bot>?start=<code>, the code is in workspace/.telegram-pair
(`python telegram_bridge.py pair` prints the link).
Replies: every exchange whose text came from Telegram, plus the voice's
reports on Claude's jobs ([event: ...]) within WINDOW_S of his last
Telegram message, go back to that chat. Failure here never touches GOAT.
"""
import asyncio
import json
import os
import secrets
import sys
import time

import aiohttp

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SECRETS = os.path.join(ROOT, ".goat-secrets.json")
PAIR_FILE = os.path.join(ROOT, "workspace", ".telegram-pair")
API = "https://api.telegram.org/bot{}/{}"
WINDOW_S = 900
MAX_MSG = 4000


def load_cfg() -> dict:
    try:
        with open(SECRETS, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_cfg(updates: dict):
    cfg = load_cfg()
    cfg.update(updates)
    tmp = SECRETS + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    os.chmod(tmp, 0o600)
    os.replace(tmp, SECRETS)


def pair_code() -> str:
    try:
        with open(PAIR_FILE, encoding="utf-8") as f:
            code = f.read().strip()
            if code:
                return code
    except OSError:
        pass
    code = secrets.token_urlsafe(12).replace("-", "x").replace("_", "y")
    with open(PAIR_FILE, "w", encoding="utf-8") as f:
        f.write(code)
    return code


def mode(cfg: dict) -> str | None:
    if cfg.get("telegram_worker_url") and cfg.get("telegram_worker_key"):
        return "worker"
    if cfg.get("telegram_bot_token"):
        return "poll"
    return None


class TelegramBridge:
    def __init__(self, app, cfg: dict | None = None):
        self.app = app
        self.cfg = cfg if cfg is not None else load_cfg()
        self.mode = mode(self.cfg)
        self.chat = None
        self.t_last = 0.0
        self.pending: list[str] = []
        self.ws = None
        self.session = None
        self.loop = None
        self.connected = False

    async def start(self):
        if not self.mode:
            return False
        self.loop = asyncio.get_running_loop()
        self._hook()
        self.session = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=None, sock_connect=15))
        run = self._run_worker if self.mode == "worker" else self._run_poll
        asyncio.create_task(self._forever(run))
        print(f"[telegram] bridge on ({self.mode})")
        return True

    async def _forever(self, run):
        delay = 2
        while True:
            try:
                await run()
                delay = 2
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001 — reconnect, never crash GOAT
                print(f"[telegram] {type(e).__name__}: {e}")
            self.connected = False
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60)

    # --- transports -------------------------------------------------------
    async def _run_worker(self):
        url = self.cfg["telegram_worker_url"].rstrip("/") + "/ws"
        url = url.replace("https://", "wss://", 1).replace("http://", "ws://", 1)
        hdr = {"Authorization": "Bearer " + self.cfg["telegram_worker_key"]}
        async with self.session.ws_connect(url, headers=hdr, heartbeat=30) as ws:
            self.ws, self.connected = ws, True
            print("[telegram] worker connected")
            try:
                async for msg in ws:
                    if msg.type == aiohttp.WSMsgType.TEXT:
                        m = json.loads(msg.data)
                        if m.get("type") == "update":
                            await self._on_update(m.get("update") or {})
                    elif msg.type in (aiohttp.WSMsgType.CLOSED,
                                      aiohttp.WSMsgType.ERROR):
                        break
            finally:
                self.ws = None

    async def _run_poll(self):
        tok = self.cfg["telegram_bot_token"]
        offset = None
        self.connected = True
        while True:
            params = {"timeout": "50", "allowed_updates": '["message"]'}
            if offset:
                params["offset"] = str(offset)
            async with self.session.get(
                    API.format(tok, "getUpdates"), params=params,
                    timeout=aiohttp.ClientTimeout(total=70)) as r:
                data = await r.json()
            if not data.get("ok"):
                raise RuntimeError(data.get("description", "getUpdates failed"))
            for u in data.get("result", []):
                offset = u["update_id"] + 1
                await self._on_update(u)

    async def _api(self, method: str, payload: dict):
        if self.mode == "worker":
            if self.ws is not None and not self.ws.closed:
                await self.ws.send_str(json.dumps(
                    {"type": "api", "method": method, "payload": payload}))
            return
        async with self.session.post(
                API.format(self.cfg["telegram_bot_token"], method),
                json=payload, timeout=aiohttp.ClientTimeout(total=20)) as r:
            await r.read()

    async def send(self, chat, text: str):
        text = (text or "").strip()
        while text:
            part, text = text[:MAX_MSG], text[MAX_MSG:]
            try:
                await self._api("sendMessage", {"chat_id": chat, "text": part})
            except Exception as e:  # noqa: BLE001
                print(f"[telegram] send failed: {e}")
                return

    # --- inbound ------------------------------------------------------------
    async def _on_update(self, u: dict):
        m = u.get("message") or {}
        text = (m.get("text") or "").strip()
        chat = (m.get("chat") or {}).get("id")
        frm = (m.get("from") or {}).get("id")
        if not text or chat is None or frm is None:
            return
        owner = self.cfg.get("telegram_owner_id")
        if not owner:
            if text == f"/start {pair_code()}":
                self.cfg["telegram_owner_id"] = frm
                save_cfg({"telegram_owner_id": frm})
                try:
                    os.remove(PAIR_FILE)
                except OSError:
                    pass
                await self.send(chat, "Paired. This chat talks to Aeon now.")
            return
        if str(frm) != str(owner) or (m.get("chat") or {}).get("type") != "private":
            return
        if text.startswith("/start"):
            await self.send(chat, "Aeon here.")
            return
        self.chat, self.t_last = chat, time.time()
        self.pending = (self.pending + [text])[-10:]
        await self._api("sendChatAction", {"chat_id": chat, "action": "typing"})
        try:
            import secret_paths
            secret_paths.heard(text)   # his own words, like the mic
        except Exception:  # noqa: BLE001
            pass
        self.app.submit_text(text, origin="telegram")

    # --- outbound: mirror replies -----------------------------------------
    def _hook(self):
        orig = self.app._log_exchange

        def log_exchange(user, reply):
            orig(user, reply)
            try:
                self._mirror(str(user), str(reply))
            except Exception:  # noqa: BLE001 — never break a turn
                pass

        self.app._log_exchange = log_exchange

    def _mirror(self, user: str, reply: str):
        if not self.chat or not reply.strip():
            return
        if user in self.pending:
            self.pending.remove(user)
        elif not (user.startswith("[event") and time.time() - self.t_last < WINDOW_S):
            return
        asyncio.run_coroutine_threadsafe(self.send(self.chat, reply), self.loop)


def _cli():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    cfg = load_cfg()
    if cmd == "pair":
        bot = sys.argv[2] if len(sys.argv) > 2 else "<bot>"
        print(f"https://t.me/{bot}?start={pair_code()}")
    elif cmd == "status":
        print(f"mode={mode(cfg)} owner={'set' if cfg.get('telegram_owner_id') else 'unpaired'}")
    else:
        print("usage: telegram_bridge.py [status|pair <bot_username>]")


if __name__ == "__main__":
    _cli()
