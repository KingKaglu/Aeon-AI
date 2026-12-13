// Aeon Web Hands — the browser half of python/web_bridge.py.
//
// Why (his order 2026-12-13): logging out of TikTok took minutes because Aeon
// had to SEE the page (screenshot + OCR) and guess where "Log out" was, one
// model round trip per click. This extension lets Aeon read and click the page
// by what it says, in his real browser with his real sign-ins: one message,
// milliseconds, no pixels.
//
// Security: it only talks to ws://127.0.0.1 (this computer), with the token
// baked into config.js by `web_bridge.py install`; the Python side also checks
// that the connection comes from a chrome-extension:// origin. Pages cannot
// reach it. Every click/fill is still gated on the Python side.

try { importScripts("config.js"); } catch (e) { self.AEON = null; }

const CFG = self.AEON || {};
const PORT = CFG.port || 8799;
const TOKEN = CFG.token || "";
let ws = null;
let backoff = 1000;

function connect() {
  if (!TOKEN) { console.warn("[aeon] no token: run `python web_bridge.py install`"); return; }
  if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) return;
  try {
    ws = new WebSocket(`ws://127.0.0.1:${PORT}/ext?token=${encodeURIComponent(TOKEN)}`);
  } catch (e) { schedule(); return; }
  ws.onopen = () => {
    backoff = 1000;
    ws.send(JSON.stringify({hello: true, version: chrome.runtime.getManifest().version,
                            ua: navigator.userAgent, brave: !!navigator.brave}));
  };
  ws.onmessage = async (ev) => {
    let msg;
    try { msg = JSON.parse(ev.data); } catch (e) { return; }
    if (!msg || msg.id === undefined) return;
    let reply;
    try {
      reply = {id: msg.id, ok: true, result: await handle(msg.cmd, msg.args || {})};
    } catch (e) {
      reply = {id: msg.id, ok: false, error: String((e && e.message) || e)};
    }
    try { ws.send(JSON.stringify(reply)); } catch (e) {}
  };
  ws.onclose = () => { ws = null; schedule(); };
  ws.onerror = () => { try { ws.close(); } catch (e) {} };
}

function schedule() {
  setTimeout(connect, backoff);
  backoff = Math.min(backoff * 2, 15000);
}

// MV3 service workers sleep after ~30 s idle; a ping keeps the socket (and
// with it the worker) alive, and the alarm revives it if it slept anyway.
setInterval(() => { if (ws && ws.readyState === WebSocket.OPEN) ws.send('{"ping":1}'); }, 20000);
chrome.alarms.create("aeon-keepalive", {periodInMinutes: 0.5});
chrome.alarms.onAlarm.addListener(() => connect());
chrome.runtime.onStartup.addListener(connect);
chrome.runtime.onInstalled.addListener(connect);
connect();

// ---------------------------------------------------------------- tabs ----

function tabInfo(t) {
  return {id: t.id, title: t.title || "", url: t.url || "", active: !!t.active,
          windowId: t.windowId};
}

async function findTab(match) {
  const m = String(match || "").trim().toLowerCase();
  if (!m || m === "active" || m === "current") {
    const [t] = await chrome.tabs.query({active: true, lastFocusedWindow: true});
    if (!t) throw new Error("no active tab");
    return t;
  }
  const all = await chrome.tabs.query({});
  if (/^\d+$/.test(m)) {
    const t = all.find(x => String(x.id) === m);
    if (t) return t;
  }
  // Prefer the active tab, then the most recently used, among matches.
  const hits = all.filter(t => (t.title || "").toLowerCase().includes(m)
                            || (t.url || "").toLowerCase().includes(m));
  if (!hits.length) throw new Error(`no tab matching ${JSON.stringify(match)}`);
  hits.sort((a, b) => (b.active - a.active) || ((b.lastAccessed || 0) - (a.lastAccessed || 0)));
  return hits[0];
}

async function inPage(tab, func, args) {
  const [res] = await chrome.scripting.executeScript({
    target: {tabId: tab.id}, func, args: args || []});
  if (!res) throw new Error("the page did not answer (a browser page like chrome:// can't be scripted)");
  return res.result;
}

function waitLoaded(tabId, timeoutMs) {
  return new Promise((resolve) => {
    const done = () => { chrome.tabs.onUpdated.removeListener(on); clearTimeout(to); resolve(); };
    const on = (id, info) => { if (id === tabId && info.status === "complete") done(); };
    const to = setTimeout(done, timeoutMs || 15000);
    chrome.tabs.onUpdated.addListener(on);
    chrome.tabs.get(tabId).then(t => { if (t.status === "complete") done(); }).catch(done);
  });
}

// ------------------------------------------------------- page functions ----
// Each runs INSIDE the page, so it must be self-contained.

function pageAct(op, query, value, opts) {
  opts = opts || {};
  // window.__aeonFind comes from finder.js (same isolated world).
  const hits = window.__aeonFind(query, opts);
  const nth = Math.max(0, (opts.nth || 1) - 1);
  if (op === "find") {
    return {count: hits.length, hits: hits.slice(0, 8).map(h => ({
      text: h.said.slice(0, 80), tag: h.el.tagName.toLowerCase(),
      role: h.el.getAttribute("role") || "", x: h.x, y: h.y, interactive: h.inter}))};
  }
  if (!hits.length) return {ok: false, error: `no ${JSON.stringify(query)} on the page`};
  const h = hits[Math.min(nth, hits.length - 1)];
  const INTERACTIVE = 'a,button,[role=button],[role=link],[role=menuitem],[role=tab],[role=option],' +
    '[role=checkbox],[role=switch],input,select,textarea,summary,label,[onclick],[tabindex]';
  let el = h.el.matches(INTERACTIVE) ? h.el : (h.el.closest(INTERACTIVE) || h.el);
  el.scrollIntoView({block: "center", inline: "center", behavior: "instant"});
  const r = el.getBoundingClientRect();
  const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
  const fire = (type, Ctor) => el.dispatchEvent(new (Ctor || MouseEvent)(type,
    {bubbles: true, cancelable: true, composed: true, clientX: cx, clientY: cy, view: window}));
  const P = window.PointerEvent || MouseEvent;
  fire("pointerover", P); fire("mouseover"); fire("pointerenter", P); fire("mouseenter");
  fire("pointermove", P); fire("mousemove");
  if (op === "hover") return {ok: true, did: "hover", text: h.said.slice(0, 80)};
  if (op === "click") {
    fire("pointerdown", P); fire("mousedown"); el.focus && el.focus();
    fire("pointerup", P); fire("mouseup");
    el.click();
    return {ok: true, did: "click", text: h.said.slice(0, 80),
            tag: el.tagName.toLowerCase(), others: hits.length - 1};
  }
  if (op === "fill") {
    let input = el;
    if (!/^(INPUT|TEXTAREA|SELECT)$/.test(input.tagName) && !input.isContentEditable) {
      input = (input.control) || input.querySelector("input,textarea,[contenteditable=true]") ||
              (input.id && document.querySelector(`[aria-labelledby~="${input.id}"]`)) || input;
    }
    input.focus();
    if (input.isContentEditable) {
      document.execCommand("selectAll", false, null);
      document.execCommand("insertText", false, value);
    } else {
      const proto = input.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype :
                    input.tagName === "SELECT" ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
      const setter = Object.getOwnPropertyDescriptor(proto, "value").set;
      setter.call(input, value);
      input.dispatchEvent(new Event("input", {bubbles: true}));
      input.dispatchEvent(new Event("change", {bubbles: true}));
    }
    return {ok: true, did: "fill", field: (input.name || input.id || input.tagName).toString()};
  }
  return {ok: false, error: `unknown op ${op}`};
}

function pageBySelector(op, selector, value) {
  const el = document.querySelector(selector);
  if (!el) return {ok: false, error: `no element matches ${selector}`};
  el.scrollIntoView({block: "center", behavior: "instant"});
  if (op === "click") { el.click(); return {ok: true, did: "click",
    text: (el.innerText || el.value || "").trim().slice(0, 80)}; }
  el.focus();
  const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, "value").set.call(el, value);
  el.dispatchEvent(new Event("input", {bubbles: true}));
  el.dispatchEvent(new Event("change", {bubbles: true}));
  return {ok: true, did: "fill", field: el.name || el.id || selector};
}

function pageText(limit) {
  return {title: document.title, url: location.href,
          text: (document.body ? document.body.innerText : "").slice(0, limit || 6000)};
}

async function pageWait(query, gone, timeoutMs) {
  const t0 = Date.now();
  const has = () => window.__aeonFind(query, {loose: true}).length > 0;
  while (Date.now() - t0 < timeoutMs) {
    const now = query ? has() : false;
    if (query && !gone && now) return {ok: true, after_ms: Date.now() - t0};
    if (query && gone && !now) return {ok: true, after_ms: Date.now() - t0};
    await new Promise(r => setTimeout(r, 120));
  }
  return {ok: false, error: `timed out after ${Math.round(timeoutMs / 1000)}s`};
}

async function withFinder(tab, func, args) {
  await chrome.scripting.executeScript({target: {tabId: tab.id}, files: ["finder.js"]});
  return inPage(tab, func, args);
}

// --------------------------------------------------------------- handle ----

async function handle(cmd, a) {
  switch (cmd) {
    case "ping": return {pong: true};
    case "tabs": {
      const all = await chrome.tabs.query({});
      return all.map(tabInfo);
    }
    case "open": {
      const t = await chrome.tabs.create({url: a.url, active: a.background ? false : true});
      if (a.wait !== false) await waitLoaded(t.id, 15000);
      return tabInfo(await chrome.tabs.get(t.id));
    }
    case "activate": {
      const t = await findTab(a.match);
      await chrome.tabs.update(t.id, {active: true});
      await chrome.windows.update(t.windowId, {focused: true});
      return tabInfo(await chrome.tabs.get(t.id));
    }
    case "close": {
      const t = await findTab(a.match);
      await chrome.tabs.remove(t.id);
      return tabInfo(t);
    }
    case "navigate": {
      const t = await findTab(a.match);
      await chrome.tabs.update(t.id, {url: a.url});
      await waitLoaded(t.id, 15000);
      return tabInfo(await chrome.tabs.get(t.id));
    }
    case "info": {
      return tabInfo(await findTab(a.match));
    }
    case "text": {
      const t = await findTab(a.match);
      return await inPage(t, pageText, [a.limit || 6000]);
    }
    case "find": case "click": case "hover": case "fill": {
      const t = await findTab(a.match);
      if (a.selector && (cmd === "click" || cmd === "fill")) {
        return Object.assign(await inPage(t, pageBySelector, [cmd, a.selector, a.value || ""]),
                             {tab: tabInfo(t)});
      }
      const wait = Math.min(Number(a.seconds || 3), 30) * 1000;
      if (cmd !== "find" && wait > 0) {
        await withFinder(t, pageWait, [a.text, false, wait]);
      }
      const r = await withFinder(t, pageAct, [cmd, a.text, a.value || "", {nth: a.nth}]);
      return Object.assign(r || {}, {tab: tabInfo(t)});
    }
    case "wait_for": {
      const t = await findTab(a.match);
      return await withFinder(t, pageWait, [a.text || a.gone, !!a.gone,
                                            Math.min(Number(a.seconds || 10), 30) * 1000]);
    }
    default: throw new Error(`unknown command ${cmd}`);
  }
}
