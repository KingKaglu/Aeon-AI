# GOAT — notes for working on this repo

GOAT is Giorgi's personal voice assistant on Windows (PySide6 window, Python 3.13).
`workspace/CLAUDE.md` is GOAT's *own* memory, loaded by GOAT's worker brain; this file is for
working on GOAT's code. Background: `README.md`, `STATE.md` (dev journal), `AUDIT.md` + `PLAN.md`
(2026-11-06 audit and what was done about it).

## How it fits together
- Two brains (default `GOAT_TWO_BRAINS=on`): the **voice** is Gemini Live (`live_talk.py`, REST
  fallback `talk_brain.py`, then Claude covers). The **worker** is Claude via the Agent SDK on his
  Claude Code login (`goat_app.py`, `ClaudeAgentOptions` in `run()`): Fable 5.1 → Opus 5.5, cost =
  his plan usage, not API dollars.
- Turn path: `audio_io` (AEC3, Silero VAD, endpoint) → `_handle_utterance` (ear) → `_heard` (gates,
  merge/hold) → `_talk` → reflex / `task_router` BIG → Claude / `_front_turn` (voice).
- Phone: `phone_server.py` (aiohttp on GOAT's loop, :8797), page `phone.html`, Android bubble app in
  `workspace/goat-bubble` (gitignored; `build.ps1` bakes `.phone/token.txt` into the APK).

## Run and check
- Start: `GOAT.bat`. Restart after a code change: `python\restart-goat.ps1` (preflight, then
  kill + relaunch, watchdog rolls back to `.self-backup/last-good` if the engine never comes up).
  Spawn it detached (`Start-Process powershell ... -File python\restart-goat.ps1`).
- Always `py -3.13` (bare `python` is 3.12 and lacks the deps).
- Tests: `cd python; py -3.13 run_tests.py` — ~40 offline suites, ~2.5 min, no audio/network/API.
  `--qt` window tests, `--slow` test_dsp, `--live` test_screen (moves GOAT's live window).
  Never run `test_voice_e2e`,
  `test_voice_knowledge`, `test_audio_stall`, `test_aec`, `probe_*` casually: real mic/speaker/APIs.
- Metrics: `GOAT_METRICS=on` (set for his user since 2026-11-06) → `python/metrics.jsonl`;
  `py -3.13 metrics.py summary` = time to first word, endpoint/ear/voice split, ear job time,
  Claude tokens + cache hit, false barge-ins, split utterances.

## Rules that bit before
- Commit only the files you changed (`git add <files>`); he may have uncommitted edits of his own.
- Before committing, check the staged diff doesn't contain `.phone/token.txt`'s value. Never commit
  `.goat-secrets.json`, `.phone/`, `voiceid/`, `workspace/`, logs, `metrics*.jsonl`.
- The repo is PUBLIC on GitHub. Don't write tokens, keys, his network names or personal data into
  code, comments, commit messages or docs.
- PowerShell 5.1: commit messages with quotes or `$` → write them to a file without BOM
  (`[IO.File]::WriteAllText(path, msg, [Text.UTF8Encoding]::new($false))`) and `git commit -F`.
- Tests build `GoatApp` / `TtsPipeline` via `__new__`: new attributes need `getattr(self, x, default)`
  on paths the tests touch, or the suites break.
- `test_phone_server.py` runs in a temp `.phone` dir; keep it that way (load_token now *replaces*
  short tokens, a test reading the real one would rotate his login).

## Security model (2026-11-06)
- Phone server: every token check goes through `PhoneServer._check` + `Limiter` (5 wrong / 60 s per
  address, doubling lockout). Browsers get server-side sessions (`.phone/sessions.json`, hashed,
  30 days idle); QR codes/links carry one-time 10-min pairing codes (`phone_qr.py login|apk`);
  the bubble app uses the master token. LAN clients only via a Private or trusted network
  (`LanGate`, `phone_qr.py lan|trust-lan|untrust-lan`, `GOAT_PHONE_LAN=on|off`). Tailscale always.
- `secret_paths.is_secret()` is the one list of private files. The voice's hands refuse them;
  the worker's tools need his one-shot yes (`_secret_guard_hook`, via `close_guard`).
- No `shell=True` with model-written text (Windows `cmd.exe` parses quotes and `&`).
- `GOAT_GUARDS` = `on` | `off` | `none` (`guards.py`, his order 2026-11-12): `off` stops the
  confirm-first gates (destructive shell commands, closing a session window, risky screen actions,
  Wi-Fi off); `none` also opens the private files. `run_tests.py` pins it to `on`.
  The prompts follow it too (2026-11-15): `guards.prompt()` rewrites the ask-first sentences
  of the worker prompt and the `computer` tool description when the gates are off. A new
  "ask first" sentence in a prompt needs a rule in `guards.PROMPT_RULES` (`test_guards` checks
  every rule still finds its sentence).
- Private files at `off` (2026-11-15): `guards.private()` is what the gates call. His own words
  naming private things (`secret_paths.heard`, fed from `_talk` and `_direct_job` before any
  model sees them) open the gate for 10 minutes; text from pages or files never does.

## Screen speed (2026-11-15)
- `computer` action `do` (`screen_tools._do`): up to 15 steps in one tool call, run locally,
  stop at the first failure; `click_text` waits up to 3 s for its text. The model round trip
  per click was the slow part, not the click.
- `screen_sense._settle`: after a click/type/key the view is polled (50 ms) instead of a fixed
  0.35 s sleep. `snap()` reads live eyes' cache first.

- Routines (2026-12-13): `screen_routines.py` = saved `do` step lists (built-in `BUILTIN` + learned
  in `workspace/screen-routines.json`); worker `computer` routine_*, voice `screen_do recipe=`, reflex on
  his exact trigger phrase. Never store `confirm`. `scripts/screen_timing.py` = hands vs model time.
- His-words gate: `screen_policy.heard()` (his words only) lets sign-out clicks pass for 5 min.

- Web Hands (2026-12-13): `browser-ext/aeon-web` + `web_bridge.py` (127.0.0.1:8799). `browser`
  click_text/find/hover/fill/text go through it when connected. `config.js` holds the token: never commit.
- Helpers (2026-12-13): `helpers.py`; a new job while the worker is busy runs as a side session.
  `screen_tools.SCREEN_LOCK` = one mouse: never call `_computer` for an acting action from inside
  a locked path except through `_do` (asyncio.Lock is not re-entrant).

- Holo (2026-12-13): `python/holo/holo.html` + `ui_qt.HoloPanel` (page "holo"). Engine events reach it via
  GoatWindow._on_event (HOLO_EVENTS); `show` tool -> "holo_show". Check visual changes with
  test_holo_ui.py and an offscreen grab; WebEngine needs QTWEBENGINE_CHROMIUM_FLAGS=--no-sandbox in CI.

## Awareness (2026-11-16)
- `awareness.py` = what GOAT notices while he's silent: a stream of changes with fixed scores
  (`workspace/awareness/stream.jsonl`, app names only, never titles), a measured self-state,
  and `ready()` = enough happened to be worth a thought (`THINK_AT` summed, one item at
  `THINK_PEAK`). No model, no senses of its own.
- `goals.py` = GOAT's own goals (`workspace/awareness/goals.json`, readable copy `goals.md`):
  at most 5, at most 7 days each, each with a because and a done-test. They come from
  `goals.DRIVES` (code saw a problem) or from a reflection's `GOAL:` line; a goal with a machine
  check (`goals.CHECKS`) is closed only by that check. Goals never make GOAT act on its own.
- World thoughts: `inner_life.reflect("world")` fires without talk when `aware.ready()`, he's
  quiet, at most 3 a day, an hour apart, inside the 6-a-day and quota limits. Same single Haiku
  call as the talk reflection; it reads talk + `aware.pending()` + goals (`think_prompt`,
  `parse_reply`). `GOAT_AWARE_THINK` = `on` | `dry` (log, spend nothing) | `off`.
- `inner_life.py` owns the senses (`sense()`, `front_app()`) and drives `Awareness.tick()` from
  its 30 s loop; `watchers.alert` and reflections post through `aware.note()`. `turn_note` adds
  `[while he was silent — …]` once after 10+ quiet minutes and `[self — …]` when he asks how it is.
- `_his_last` (set in `_talk`) is HIS last words; `_last_exchange` also moves when a job ends.
- Look: `py -3.13 python\awareness.py [hours]` (stream + goals); numbers: the `aware` block of `metrics.py summary`.
  Plan and next chunks: `workspace/self-awareness/design.md`.

## Switches added in the audit
`GOAT_METRICS`, `GOAT_PHONE_LAN`, `GOAT_STT_EN_STICKY` (skip the slow language check on confident
English turns), `GOAT_BACKCHANNEL_AFTER` (default 2.5 s).

Added 2026-11-10 (second audit, `AUDIT.md` section 8): `GOAT_STT_ENGINE` / `GOAT_STT_FALLBACK`
(`stt.py`, the one door for clips without a streaming transcript; default `chain`),
`GOAT_STT_KA_LOCAL` = `fallback` | `first` | `off` (the local Georgian ear, `stt_fastconformer.py`;
model files in `stt/fastconformer-ka/`, not in git), `GOAT_PUSH_CONTACT` (push contact address).
Benchmark: `py -3.13 scripts\stt_bench.py --list`.

## graphify

This project has a knowledge graph at graphify-out/ (repo root) with god nodes, community structure, and cross-file relationships.
GOAT's worker runs in workspace/, so run graphify commands from the repo root (`cd ..` first) or pass `--graph ../graphify-out/graph.json`.

Rules:
- When graphify-out/graph.json exists, run `graphify query "<question>"` before your first grep, search or source-file read for a codebase question, and put this rule in every subagent prompt that explores code. Read raw files only for lines the graph or an earlier read already located. Use `graphify path "<A>" "<B>"` for relationships and `graphify explain "<concept>"` for focused concepts. These return a scoped subgraph, usually much smaller than GRAPH_REPORT.md or raw grep output.
- If graphify-out/wiki/index.md exists, use it for broad navigation instead of raw source browsing.
- Read graphify-out/GRAPH_REPORT.md only for broad architecture review or when query/path/explain do not surface enough context.
- After modifying code, run `graphify update .` to keep the graph current (AST-only, no API cost).
- A committed graphify-out/graph.json is rewritten whole on every build, so a large diff to it in a pull request is expected. Do not flag it as churn or suggest skipping the graph rebuild or its hooks.
