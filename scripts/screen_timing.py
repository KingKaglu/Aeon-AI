"""Where a slow screen job's time went: hands or model round trips.

Reads python/screen-actions.jsonl (the `timing` lines written by
screen_tools.computer since 2026-12-13) and splits each burst of screen calls
into: tool time (the hands: clicking, OCR, UI Automation) and gap time (the
model thinking between two calls). A burst ends after 60 s of no calls.

Run: py -3.13 scripts/screen_timing.py [last_n_bursts]   (Linux: python3)
"""
from __future__ import annotations

import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(os.path.dirname(HERE), "python", "screen-actions.jsonl")
BURST_GAP_MS = 60_000


def bursts(rows: list[dict]) -> list[list[dict]]:
    out, cur = [], []
    for r in rows:
        if cur and (r.get("gap_ms") is None or r["gap_ms"] > BURST_GAP_MS):
            out.append(cur)
            cur = []
        cur.append(r)
    if cur:
        out.append(cur)
    return out


def summary(rows: list[dict], last: int = 10) -> str:
    lines = []
    for b in bursts(rows)[-last:]:
        tool = sum(int(r.get("ms") or 0) for r in b)
        gap = sum(int(r.get("gap_ms") or 0) for r in b[1:])
        acts = {}
        for r in b:
            acts[r.get("action", "?")] = acts.get(r.get("action", "?"), 0) + 1
        top = ", ".join(f"{k}x{v}" for k, v in sorted(acts.items(),
                                                       key=lambda kv: -kv[1])[:6])
        total = tool + gap
        lines.append(
            f"{b[0].get('at', '?')}  {len(b):>3} calls  total {total / 1000:6.1f}s  "
            f"hands {tool / 1000:5.1f}s  thinking {gap / 1000:6.1f}s "
            f"({(gap / total * 100) if total else 0:3.0f}%)  [{top}]")
    return "\n".join(lines) or "no timing lines yet (needs the 2026-12-13 screen_tools)"


def load(path: str = LOG) -> list[dict]:
    rows = []
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("tool") == "timing":
                    rows.append(r)
    except OSError:
        pass
    return rows


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    print(summary(load(), n))
