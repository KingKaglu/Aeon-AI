"""Offline tests for learned screen routines + the his-words sign-out gate.

No screen, no audio, no network: screen_routines is pure, and the policy
check is pure. Runs in a temp routines file, never the real one.

Run: py -3.13 test_screen_routines.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

_tmp = tempfile.mkdtemp(prefix="goat-routines-")
os.environ["GOAT_ROUTINES_PATH"] = os.path.join(_tmp, "screen-routines.json")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import screen_policy  # noqa: E402
import screen_routines as sr  # noqa: E402

PASS, FAIL = [], []


def check(name: str, cond: bool, detail: str = "") -> None:
    (PASS if cond else FAIL).append(name)
    print(f"{'PASS' if cond else 'FAIL'}  {name}" + (f"  — {detail}" if detail else ""))


def test_builtin() -> None:
    check("builtin listed", "tiktok_logout" in sr.names())
    st = sr.steps_for("tiktok_logout")
    check("builtin steps", isinstance(st, list) and len(st) >= 3)
    check("unknown routine is a message", isinstance(sr.steps_for("nope"), str))


def test_save_and_clean() -> None:
    out = sr.save("Open Gmail Inbox", [
        {"action": "focus", "target": "Gmail"},
        {"action": "click_text", "text": "Inbox", "confirm": True}],
        ["Open my inbox", "please open my inbox", "ინბოქსი გახსენი"])
    check("save ok", out.startswith("saved"), out)
    r = sr.get("open_gmail_inbox")
    check("name normalised", r is not None)
    check("confirm never stored", all("confirm" not in s for s in r["steps"]))
    check("triggers normalised", "open my inbox" in r["triggers"]
          and r["triggers"].count("open my inbox") == 1, str(r["triggers"]))
    check("bad name refused", sr.save("!!", [{"action": "read"}]).startswith("ERROR"))
    check("screenshot step refused",
          sr.save("x1", [{"action": "screenshot"}]).startswith("ERROR"))
    check("nested do refused", sr.save("x2", [{"action": "do"}]).startswith("ERROR"))
    check("too many steps refused",
          sr.save("x3", [{"action": "read"}] * 16).startswith("ERROR"))
    check("steps as JSON text ok",
          sr.save("x4", json.dumps([{"action": "read"}])).startswith("saved"))


def test_match() -> None:
    check("exact trigger", sr.match("open my inbox") == "open_gmail_inbox")
    check("politeness trimmed", sr.match("Hey Aeon, open my inbox please!")
          == "open_gmail_inbox")
    check("georgian trigger", sr.match("ინბოქსი გახსენი") == "open_gmail_inbox")
    check("builtin trigger", sr.match("log out of TikTok") == "tiktok_logout")
    check("no fuzzy match", sr.match("open my inbox and delete everything") is None)
    check("empty", sr.match("") is None)


def test_stale() -> None:
    sr.record("open_gmail_inbox", False, 1000)
    check("one fail not stale", not sr.stale("open_gmail_inbox"))
    sr.record("open_gmail_inbox", False, 1000)
    check("two fails stale", sr.stale("open_gmail_inbox"))
    check("stale not matched", sr.match("open my inbox") is None)
    check("listing says stale", "STALE" in sr.listing())
    sr.record("open_gmail_inbox", True, 900)
    check("success clears stale", sr.match("open my inbox") == "open_gmail_inbox")
    sr.record("tiktok_logout", True, 2100)
    check("builtin stats kept", sr.get("tiktok_logout")["steps"]
          and "2.1s" in sr.listing())


def test_forget() -> None:
    check("forget learned", sr.forget("x4").startswith("forgot"))
    check("forget builtin refused", "built in" in sr.forget("tiktok_logout"))
    check("still there", "tiktok_logout" in sr.names())


def test_his_words_gate() -> None:
    screen_policy.forget()
    args = {"text": "Log out", "label": "Log out"}
    check("gated without his words",
          screen_policy.classify("click_text", args)[0] == screen_policy.CONFIRM)
    check("not covered before he asks",
          not screen_policy.covered_by_his_words("click_text", args, "TikTok"))
    check("hears EN", screen_policy.heard("log out of my TikTok account"))
    check("covered after he asks",
          screen_policy.covered_by_his_words("click_text", args, "TikTok - Brave"))
    check("delete still gated", not screen_policy.covered_by_his_words(
        "click_text", {"label": "Log out and delete account"}, "TikTok"))
    check("pay still gated", not screen_policy.covered_by_his_words(
        "click_text", {"label": "Pay now"}, "Shop"))
    check("bank window still gated", not screen_policy.covered_by_his_words(
        "click_text", args, "TBC internet banking"))
    check("typing still gated", not screen_policy.covered_by_his_words(
        "type", {"text": "log out"}, "Notepad"))
    screen_policy.forget()
    check("hears KA", screen_policy.heard("გამოდი ტიკტოკიდან"))
    check("KA button covered", screen_policy.covered_by_his_words(
        "click_text", {"label": "გამოსვლა"}, "TikTok"))
    screen_policy.forget()
    check("other words don't open it", not screen_policy.heard("open TikTok"))


def test_timing_summary() -> None:
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "scripts"))
    import screen_timing
    rows = [{"tool": "timing", "action": "look", "ms": 400, "at": "t"},
            {"tool": "timing", "action": "click_text", "ms": 300, "gap_ms": 6000},
            {"tool": "timing", "action": "click_text", "ms": 300, "gap_ms": 7000},
            {"tool": "timing", "action": "look", "ms": 200, "gap_ms": 120000}]
    b = screen_timing.bursts(rows)
    check("bursts split on long gap", len(b) == 2 and len(b[0]) == 3)
    out = screen_timing.summary(rows)
    check("summary shows thinking share", "thinking   13.0s" in out, out)


if __name__ == "__main__":
    for fn in (test_builtin, test_save_and_clean, test_match, test_stale,
               test_forget, test_his_words_gate, test_timing_summary):
        fn()
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
