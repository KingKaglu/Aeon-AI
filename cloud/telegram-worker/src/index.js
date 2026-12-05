// Aeon's Telegram front door (Cloudflare Worker + one Durable Object).
// Telegram -> POST /tg (webhook, checked by secret header) -> Hub -> the
// laptop's websocket (GET /ws, Bearer BRIDGE_KEY). Laptop off: updates wait
// in the Hub (last 50) and flush on reconnect. The laptop sends
// {"type":"api","method":...,"payload":...}; the Hub calls the Bot API, so
// the bot token lives only here.
// Secrets (wrangler secret put): BOT_TOKEN, WEBHOOK_SECRET, BRIDGE_KEY,
// optional OWNER_ID (drops everyone else before queueing).
import { DurableObject } from "cloudflare:workers";

const ALLOWED = new Set(["sendMessage", "sendChatAction"]);

async function tg(env, method, payload) {
  return fetch(`https://api.telegram.org/bot${env.BOT_TOKEN}/${method}`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(payload),
  });
}

function eq(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}

export class Hub extends DurableObject {
  async fetch(req) {
    const path = new URL(req.url).pathname;
    if (path === "/ws") {
      for (const old of this.ctx.getWebSockets()) old.close(1000, "replaced");
      const [client, server] = Object.values(new WebSocketPair());
      this.ctx.acceptWebSocket(server);
      const q = (await this.ctx.storage.get("q")) || [];
      for (const m of q) server.send(JSON.stringify(m));
      await this.ctx.storage.delete("q");
      return new Response(null, { status: 101, webSocket: client });
    }
    if (path === "/update") {
      const msg = { type: "update", update: await req.json() };
      const socks = this.ctx.getWebSockets();
      if (socks.length) {
        socks[0].send(JSON.stringify(msg));
        return new Response("ok");
      }
      const q = (await this.ctx.storage.get("q")) || [];
      q.push(msg);
      await this.ctx.storage.put("q", q.slice(-50));
      const chat = msg.update?.message?.chat?.id;
      if (chat && msg.update.message.text && !msg.update.message.text.startsWith("/start"))
        await tg(this.env, "sendMessage", { chat_id: chat, text: "Aeon's laptop is offline. Queued, it gets this when it's back." });
      return new Response("queued");
    }
    return new Response("not found", { status: 404 });
  }

  async webSocketMessage(ws, data) {
    let m;
    try { m = JSON.parse(data); } catch { return; }
    if (m.type === "api" && ALLOWED.has(m.method)) await tg(this.env, m.method, m.payload || {});
  }

  async webSocketClose(ws, code) {
    try { ws.close(code, "bye"); } catch {}
  }
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    const hub = env.HUB.get(env.HUB.idFromName("aeon"));
    if (url.pathname === "/tg" && req.method === "POST") {
      if (!eq(req.headers.get("X-Telegram-Bot-Api-Secret-Token") || "", env.WEBHOOK_SECRET))
        return new Response("no", { status: 401 });
      const body = await req.text();
      if (env.OWNER_ID) {
        try {
          const from = JSON.parse(body)?.message?.from?.id;
          if (String(from) !== String(env.OWNER_ID)) return new Response("ok");
        } catch { return new Response("ok"); }
      }
      return hub.fetch("https://hub/update", { method: "POST", body });
    }
    if (url.pathname === "/ws") {
      const auth = req.headers.get("Authorization") || "";
      if (!eq(auth, `Bearer ${env.BRIDGE_KEY}`)) return new Response("no", { status: 401 });
      if (req.headers.get("Upgrade") !== "websocket") return new Response("upgrade", { status: 426 });
      return hub.fetch("https://hub/ws", { headers: req.headers });
    }
    return new Response("Aeon");
  },
};
