"""Offline tests for Aeon Web Hands routing (screen_tools.browser -> extension).

A fake bridge stands in for the browser extension: no browser, no network.
Checks: actions route to the extension when it is connected, clicks pass the
gate first (sign-out needs his words), routines prefer their web steps, and a
missing extension gives a clear message instead of a hang.

The real extension was checked end to end against Chromium with Playwright
(2026-12-13): TikTok-shaped page, More -> Log out -> dialog Log out, 4 steps
in 1.2 s.

Run: py -3.13 test_web_hands.py
"""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile

os.environ["GOAT_ROUTINES_PATH"] = os.path.join(
    tempfile.mkdtemp(prefix="goat-web-"), "screen-routines.json")
os.environ.setdefault("GOAT_GUARDS", "on")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import screen_policy  # noqa: E402
import screen_tools  # noqa: E402
import web_bridge  # noqa: E402

PASS, FAIL = [], []


def check(name: str, cond: bool, detail: str = "") -> None:
    (PASS if cond else FAIL).append(name)
    print(f"{'PASS' if cond else 'FAIL'}  {name}" + (f"  — {detail}" if detail else ""))


class FakeBridge:
    def __init__(self):
        self.calls = []
        self.hello = {"version": "test"}

    def connected(self):
        return True

    async def acall(self, cmd, timeout=20.0, **args):
        self.calls.append((cmd, args))
        tab = {"id": 7, "title": "TikTok", "url": "https://www.tiktok.com/", "active": True}
        if cmd == "tabs":
            return [tab]
        if cmd in ("activate", "info", "open", "navigate", "close"):
            return tab
        if cmd == "text":
            return {"title": "TikTok", "url": tab["url"], "text": "For You"}
        if cmd == "find":
            return {"count": 1, "hits": [{"text": "more", "tag": "div", "role": "button",
                                          "x": 10, "y": 20, "interactive": True}]}
        if cmd in ("click", "hover", "fill"):
            return {"ok": True, "did": cmd, "text": args.get("text", ""), "tag": "button",
                    "others": 0, "field": "q", "tab": tab}
        raise web_bridge.WebError("unknown")


def said(r):
    return screen_tools._said(r)


async def main():
    B = screen_tools.browser.handler
    web_bridge._bridge = None
    r = await B({"action": "click_text", "match": "tiktok", "text": "More"})
    check("no extension: clear error", r.get("isError") and "isn't connected" in said(r))

    fake = FakeBridge()
    web_bridge._bridge = fake
    check("ready with fake", web_bridge.ready())

    r = await B({"action": "tabs"})
    check("tabs via extension", "TikTok" in said(r) and fake.calls[-1][0] == "tabs")
    r = await B({"action": "click_text", "match": "tiktok", "text": "More"})
    check("plain click runs", not r.get("isError") and fake.calls[-2][0] == "click", said(r))

    screen_policy.forget()
    n = len(fake.calls)
    r = await B({"action": "click_text", "match": "tiktok", "text": "Log out"})
    check("log out gated without his words", r.get("isError") and "CONFIRM" in said(r))
    check("gated click never reached the page", len(fake.calls) == n)

    screen_policy.heard("log out of tiktok")
    r = await B({"action": "click_text", "match": "tiktok", "text": "Log out"})
    check("log out runs after his words", not r.get("isError"), said(r))
    screen_policy.forget()

    r = await B({"action": "click_text", "match": "shop", "text": "Pay now"})
    check("pay still gated", r.get("isError") and "CONFIRM" in said(r))

    r = await B({"action": "fill", "match": "tiktok", "text": "Search", "value": "cats"})
    check("fill by label", not r.get("isError") and fake.calls[-1][0] == "fill", said(r))

    r = await screen_tools._computer({"action": "web", "op": "find", "match": "tiktok",
                                      "text": "More"})
    check("web do-step", "more" in said(r), said(r))

    # The tape: a job's successful replayable steps become a routine.
    screen_tools.tape_start()
    await B({"action": "activate", "match": "gmail"})
    await B({"action": "click_text", "match": "gmail", "text": "Inbox"})
    await B({"action": "click_text", "match": "gmail", "text": "Inbox"})   # retry
    await B({"action": "find", "match": "gmail", "text": "Promotions"})    # looking
    await B({"action": "click_text", "match": "shop", "text": "Pay now"})  # gated: not taped
    steps, why = screen_tools.tape_stop()
    check("tape keeps acting steps once", why == "" and len(steps) == 2 and
          steps[1] == {"action": "web", "op": "click_text", "match": "gmail",
                       "text": "Inbox"}, f"{why} {steps}")
    screen_tools.tape_start()
    await B({"action": "fill", "match": "gmail", "text": "Password", "value": "x"})
    steps, why = screen_tools.tape_stop()
    check("typed values never taped", "typed" in why, why)
    steps, why = screen_tools.tape_stop()
    check("tape off between jobs", why == "no screen steps")
    import screen_routines
    out = screen_routines.save(screen_routines.auto_name("open my gmail inbox"),
                               [{"action": "web", "op": "activate", "match": "gmail"},
                                {"action": "web", "op": "click_text", "match": "gmail",
                                 "text": "Inbox"}], ["open my gmail inbox"])
    check("learned routine matches his words", screen_routines.match(
        "Open my Gmail inbox") == "open_my_gmail_inbox", out)

    screen_policy.heard("log me out of tiktok")
    fake.calls.clear()
    res, ok, ms = await screen_tools.run_routine("tiktok_logout")
    ops = [c[0] for c in fake.calls]
    check("routine took the web path", ok and "click" in ops and "activate" in ops,
          f"{ops} {said(res)[:120]}")
    screen_policy.forget()


if __name__ == "__main__":
    asyncio.run(main())
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
