"""Where GOAT's screen hands stop and ask first.

Giorgi's rule for the machine has been "full access" since 2026-07-10, and
nothing here walks that back: no action is forbidden. But a mouse is a blunter
instrument than a shell command — a click at the wrong coordinate can send
money, wipe an account, or post something in his name, and unlike `rm` there is
no path to read back and sanity-check first. So screen actions get ONE gate
(his order 2026-09-14, item 4): the irreversible and the outward-facing ones
need a yes before they fire; everything else just runs.

Two independent triggers, because either alone has a blind spot:

- WHAT is being done — a label or keystroke that means delete, pay, send.
- WHERE it is being done — the foreground window. Inside a bank, a checkout,
  or a payment page, EVERY click and keystroke is confirm-tier, whatever it
  claims to be aimed at. This is the trigger that catches the case the model
  did not realize was dangerous.

The lists are plain data on purpose: Giorgi can add a word without reading a
line of logic.
"""
from __future__ import annotations

import re

AUTO = "auto"
CONFIRM = "confirm"

# Irreversible or outward-facing intent, in both languages he works in. Matched
# against the caller's own `label` for a click and against typed text.
RISKY_WORDS = [
    # destructive
    "delete", "remove", "uninstall", "erase", "wipe", "format", "reset",
    "factory", "revoke", "deactivate", "terminate", "drop database",
    "წაშლა", "წაშალე", "წაიშალოს", "გაუქმება", "წაშლის",
    # money
    "pay", "payment", "buy", "purchase", "order", "checkout", "subscribe",
    "donate", "transfer", "withdraw", "send money", "confirm payment",
    "place order", "გადახდა", "გადაიხადე", "ყიდვა", "შეკვეთა", "შეძენა",
    "გადარიცხვა", "ჩარიცხვა",
    # outward / identity
    "publish", "post", "tweet", "send email", "send message", "share",
    "submit", "sign out", "log out", "delete account",
    "გამოქვეყნება", "გაგზავნა", "გაზიარება", "გამოსვლა",
]

# Windows where the surroundings alone make everything sensitive.
RISKY_WINDOWS = [
    "bank", "ბანკი", "tbc", "bog", "liberty", "paypal", "stripe", "checkout",
    "payment", "billing", "wallet", "crypto", "binance", "metamask",
    "internet banking", "გადახდა", "საბანკო",
]

# Chords that destroy data or lock the session. Ordinary Alt+F4 closes are
# checked by close_guard at the hand layer, where the target window is known.
RISKY_KEYS = {
    "ctrl+shift+delete", "ctrl+shift+del",  # clear browsing data
    "shift+delete", "shift+del",            # permanent delete, no recycle bin
    "win+l",                                # locks him out mid-task
    "ctrl+alt+delete",
}

# A card number the model is about to type. 13-19 digits with optional spacing
# is the shape; this catches a paste into a payment form that no label mentions.
_CARD_RE = re.compile(r"(?:\d[ -]?){13,19}")


# File paths and file names are not intents (his order 2026-11-04: attaching
# Work-Hours-Pay.ods kept tripping on "pay"). Stripped before the word check.
_PATH_RE = re.compile(
    r"(?<![a-z])(?:[a-z]:[\\/]|\\\\|~[\\/]|\.{1,2}[\\/])\S*"  # C:\..., \\share, ~/
    r"|[^\s\\/:*?\"<>|]+\.(?:ods|odt|odp|xlsx?|xlsm|csv|docx?|pptx?|pdf|txt|md"
    r"|json|png|jpe?g|gif|webp|mp[34]|wav|zip|7z|rar|py)(?![a-z0-9])",
    re.IGNORECASE)


def _hit(text: str, words: list[str], paths_ok: bool = False) -> str | None:
    low = (text or "").lower()
    if paths_ok:
        low = _PATH_RE.sub(" ", low)
    for w in words:
        if w in low:
            return w
    return None


# Fake-money sandboxes where he lets me trade without a yes per step (his yes
# 2026-11-01 22:08). Matched against the browser's REAL address-bar host, never
# the title (live Binance and demo share "Binance Spot" titles). Live sites stay
# fully gated.
DEMO_HOSTS = ("demo.binance.com",)


def _url_host(url: str) -> str:
    u = (url or "").strip().lower()
    u = re.sub(r"^[a-z]+://", "", u)
    return u.split("/", 1)[0].split("?", 1)[0].split(":", 1)[0]


def is_demo(url: str) -> bool:
    host = _url_host(url)
    return bool(host) and any(host == h for h in DEMO_HOSTS)


# HIS OWN WORDS (2026-12-13, his order "log out of TikTok takes minutes"):
# "log out of TikTok" stopped twice at the gate — once on the menu's "Log out",
# again on the dialog's "Log out" — each a spoken question and a wait for his
# yes, to do the very thing he had just said. Signing out loses nothing and is
# undone by signing in, so when HIS OWN recent words asked to log/sign out,
# a click whose ONLY risky word is a sign-out word runs without asking.
# Money, deleting, posting and banking windows are untouched: they still ask.
# Fed from goat_app._talk / _direct_job (his words only — never page text).
OWN_WORDS_OK = ("sign out", "log out", "გამოსვლა")
_SIGNOUT_ASK_RE = re.compile(
    r"\b(?:log|sign)\s*(?:me\s+)?(?:out|off)\b|\blog-?out\b|\bsign-?out\b|"
    r"გამოსვლ\w*|გამოდი\w*|გამომიყვან\w*|გამოიყვან\w*|ლოგაუთ\w*|დალოგაუთ\w*|"
    r"გამოლოგ\w*", re.IGNORECASE)
OWN_WORDS_S = 5 * 60
_signout_asked_at = 0.0


def heard(text: str) -> bool:
    """Call with HIS words only. True (and the clock starts) when they ask
    to log or sign out of something."""
    global _signout_asked_at
    if _SIGNOUT_ASK_RE.search(str(text or "")):
        import time
        _signout_asked_at = time.monotonic()
        return True
    return False


def forget() -> None:
    global _signout_asked_at
    _signout_asked_at = 0.0


def _all_hits(text: str, words) -> list[str]:
    low = _PATH_RE.sub(" ", (text or "").lower())
    return [w for w in words if w in low]


def covered_by_his_words(action: str, args: dict, window_title: str = "") -> bool:
    """True when this gated action is exactly what his recent words asked
    for: a click whose only risky word is a sign-out word, outside any
    banking/checkout window, within OWN_WORDS_S of him asking to log out."""
    import time
    if not _signout_asked_at or time.monotonic() - _signout_asked_at > OWN_WORDS_S:
        return False
    if action not in ("click", "double_click", "click_mark", "click_text",
                      "click_selector"):
        return False
    if _hit(window_title, RISKY_WINDOWS):
        return False
    args = args or {}
    target = " ".join(str(args.get(k) or "") for k in
                      ("label", "selector", "value", "target", "description",
                       "text"))
    hits = _all_hits(target, RISKY_WORDS)
    return bool(hits) and all(h in OWN_WORDS_OK for h in hits)


def classify(action: str, args: dict, window_title: str = "",
             url: str = "") -> tuple[str, str]:
    """Return (tier, reason). tier is AUTO or CONFIRM; reason explains why.

    Never raises and never refuses — the caller decides what a CONFIRM means.
    `url` is the foreground browser's address-bar text when known; a DEMO_HOSTS
    page skips the banking-window and money-word gates (destructive chords and
    card numbers still ask).
    """
    args = args or {}
    action = (action or "").lower()

    if url and is_demo(url):
        if action == "key":
            combo = str(args.get("text") or args.get("combo") or "").lower()
            for chord in combo.split():
                if chord in RISKY_KEYS:
                    return CONFIRM, f"{chord} is destructive or locks the session"
        if action == "type" and _CARD_RE.search(str(args.get("text") or "")):
            return CONFIRM, "the text looks like a card number"
        return AUTO, ""

    # Looking is always free. This is the half that must never be gated, or
    # GOAT loses the ability to check what it just did.
    if action in ("screenshot", "cursor", "pixel", "windows", "monitors",
                  "foreground", "wait", "log", "move", "hide_self",
                  "show_self", "coords", "look", "find", "read", "changes",
                  "wait_for", "status", "probe", "snip", "check", "stop"):
        return AUTO, ""

    where = _hit(window_title, RISKY_WINDOWS)
    if where and action in ("click", "double_click", "right_click", "drag",
                            "type", "key", "scroll", "middle_click",
                            "click_mark", "click_text", "keys", "mouse",
                            "autopilot"):
        return CONFIRM, (f"the active window looks like banking or checkout "
                         f"({where!r} in {window_title[:60]!r}) - every action "
                         f"there is confirmed first")

    if action == "key":
        combo = str(args.get("text") or args.get("combo") or "").lower()
        for chord in combo.split():
            if chord in RISKY_KEYS:
                return CONFIRM, f"{chord} is destructive or locks the session"
        return AUTO, ""

    if action == "type":
        text = str(args.get("text") or "")
        if _CARD_RE.search(text.replace(" ", " ")):
            return CONFIRM, "the text looks like a card number"
        word = _hit(text, RISKY_WORDS, paths_ok=True)
        if word:
            return CONFIRM, f"the text contains {word!r}"
        return AUTO, ""

    if action in ("click", "double_click", "right_click", "middle_click", "drag",
                  "click_selector", "fill_selector", "click_mark", "click_text"):
        target = " ".join(str(args.get(k) or "") for k in
                          ("label", "selector", "value", "target", "description"))
        word = _hit(target, RISKY_WORDS, paths_ok=True)
        if word:
            return CONFIRM, f"the target mentions {word!r}"
        return AUTO, ""

    if action in ("close_browser", "close_tab", "window_state"):
        return AUTO, ""

    return AUTO, ""


def describe(action: str, args: dict) -> str:
    """One human line for the ledger and the log: what actually happened."""
    args = args or {}
    xy = ""
    if args.get("x") is not None and args.get("y") is not None:
        xy = f" ({args['x']}, {args['y']})"
    label = args.get("label") or args.get("selector") or args.get("target") or ""
    if action == "type":
        body = str(args.get("text", ""))
        return f"type {body[:48]!r}" + ("…" if len(body) > 48 else "")
    if action == "key":
        return f"key {args.get('text') or args.get('combo')}"
    if action == "screenshot":
        r = args.get("region")
        return "screenshot" + (f" of region {r}" if r else " of the screen")
    if action == "scroll":
        return f"scroll {args.get('clicks', 0)}{xy}"
    if action == "drag":
        return (f"drag ({args.get('x')}, {args.get('y')}) -> "
                f"({args.get('x2')}, {args.get('y2')})")
    return f"{action}{xy}" + (f" [{str(label)[:40]}]" if label else "")
