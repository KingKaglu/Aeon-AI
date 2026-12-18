# Aeon

**English** | [ქართული](#aeon--ქართულად)

A personal, voice-first AI for Windows, in the spirit of JARVIS. You talk to it and it answers out loud
in about half a second. When something needs doing, it hands the job to a Claude worker that has real
hands on the machine: shell, files, the screen, the browser, the web and your phone.

Built by [KingKaglu](https://github.com/KingKaglu) for one person and one laptop. It works every day,
but it was not packaged for other people, so read [Can *you* run it?](#can-you-run-it) before cloning.

> Aeon was called **GOAT** until November 2026. The code still says `GOAT` in places users never see
> (`GOAT_*` switches, `GOAT.bat`, `goat_app.py`, `.goat-secrets.json`), so existing setups keep working.
> It answers to both names.

---

## What it does

- **Two brains, one voice.** The *voice* is Gemini Live (`live_talk.py`): one open session that hears
  the turn and speaks back, about 0.5 s after the text reaches it. The *worker* is Claude through the
  Agent SDK on your own Claude Code login (Fable 5.1, falling back to Opus 5.5), so its cost is your plan
  usage, not API dollars. If Live is down, a REST Gemini voice answers (`talk_brain.py`); if that is down
  too, Claude covers. `GOAT_TWO_BRAINS=off` runs a single Claude brain.
- **Orders go straight to work.** `task_router.py` sends big tasks to Claude before the voice answers.
  The voice acknowledges at once, keeps talking with you while Claude works, and reports when the job lands.
- **Reflexes with no model at all.** `reflex.py` / `device_reflex.py` match device commands in English
  and Georgian (open an app, file or site, volume, media, brightness, lock, Wi-Fi, timers, alarms, phone
  actions) and run them in about 100 ms with a pre-synthesised acknowledgement.
- **Hearing built for a real room.** WebRTC AEC3 echo cancellation, Silero VAD and an adaptive endpoint
  (`audio_io.py`, `endpoint.py`), barge-in that tells your voice from its own, an optional voice lock that
  ignores other people, and a wake word / name-only mode.
- **Bilingual: Georgian and English.** `stt.py` is the one door for speech recognition: streaming
  ElevenLabs Scribe, Gladia, a local Georgian FastConformer model (`stt_fastconformer.py`) and local
  whisper.cpp. It answers in the language you used.
- **Eyes and hands on the screen.** `screen_tools.py` gives the worker a `computer` tool (screenshots
  with a real-pixel grid, Win32 mouse and keyboard, up to 15 steps per call) and a `browser` tool over the
  Chrome DevTools Protocol. Risky clicks, payments, deletes and sends need a fresh yes first.
- **Your phone, too.** `phone_server.py` serves a phone page on your LAN or Tailscale (one-time pairing
  codes, hashed sessions, rate-limited token checks), and an Android bubble app keeps Aeon a tap away.
- **Notices things while you are quiet.** `awareness.py` keeps a scored stream of what changed (app names
  only, never window titles); `goals.py` holds at most 5 short goals, each with a reason and a done-test;
  `inner_life.py` lets it think about what it noticed a few times a day, inside fixed limits. Goals never
  make it act on its own.
- **Memory and continuity.** Long-term memory, a diary of episodes, self-written skills and the last
  conversation all live in `workspace/` and survive restarts.
- **Safety gates you can see.** `guards.py` (`GOAT_GUARDS=on|off|none`) controls the confirm-first gates
  for destructive shell commands, risky screen actions and private files (`secret_paths.py`). The worker's
  prompts follow the setting, so it never asks for a yes the code does not require.
- **Plays games.** `game_mind.py` watches a game about once a second and decides every move itself
  (online games with anti-cheat are refused).
- **Self-edit safety net.** When it changes its own code, `self_check.py` runs a preflight, and a watchdog
  rolls back to the last good build if the engine does not come up.
- **Measures itself.** `GOAT_METRICS=on` logs every turn to `metrics.jsonl`; `metrics.py summary` shows
  time to first word, the endpoint/ear/voice split, Claude tokens and cache hits, and false barge-ins.

## How it works

```
 mic ─► AEC3 echo cancel ─► Silero VAD ─► endpoint ─► ear (stt.py: Scribe / Gladia / FastConformer / whisper)
                                                          │ text
                                                          ▼
                                    gates (wake word, voice lock, merge/hold)
                                    ├─ reflex lane ─────────── no model, ~100 ms to act
                                    ├─ task_router: BIG ─────► Claude worker (Agent SDK, Fable 5.1 → Opus 5.5)
                                    │                           shell · files · computer · browser · phone · web
                                    └─ voice ────────────────► Gemini Live  (REST Gemini → Claude as fallbacks)
                                                          │ audio / text
                                                          ▼
 speaker ◄── Live voice, or Edge TTS / Piper ◄── word-by-word captions on the desktop and the phone
```

### Repo layout

```
Aeon/
├── python/                # The app
│   ├── ui_qt.py           # Desktop window (PySide6): home, chat, work panel, bubble, settings
│   ├── goat_app.py        # Engine: turn path, Claude worker (Agent SDK), persona, glue
│   ├── live_talk.py       # The voice: Gemini Live session
│   ├── talk_brain.py      # REST voice fallback
│   ├── task_router.py     # Sends big tasks straight to the worker
│   ├── reflex.py          # Reflex lane (plus device_reflex.py, reflex_index.py)
│   ├── audio_io.py        # Duplex audio, AEC3, VAD
│   ├── stt.py             # Speech-recognition chain (stt_*.py engines)
│   ├── screen_tools.py    # `computer` + `browser` tools (screen_*.py)
│   ├── phone_server.py    # Phone page + API (phone.html, phone_*.py)
│   ├── awareness.py       # What it notices while you are quiet (goals.py, inner_life.py)
│   ├── guards.py          # Confirm-first gates (secret_paths.py, close_guard.py)
│   ├── self_check.py      # Self-edit preflight and rollback
│   ├── goat_doctor.py     # Diagnostics
│   └── run_tests.py       # Offline test suites
├── scripts/               # STT benchmark and recording tools
├── stt/  tts/             # Speech models and binaries (not in git)
├── workspace/             # Aeon's own memory, skills and projects (not in git)
├── setup.ps1  SETUP.md    # Fresh-machine setup
├── GOAT.bat               # Launcher
└── STATE.md               # Dev journal
```

## Can *you* run it?

All of these are required:

| Requirement | Why |
|---|---|
| **Windows 10/11** | Win32 audio, input, window and launcher code throughout. |
| **Python 3.13** | `py -3.13`; the dependencies are in `python/requirements.txt`. |
| **[Claude Code](https://claude.com/claude-code) installed and signed in** | The worker uses your Claude Code login through the Agent SDK. No API key, but you need a paid Claude plan. |
| **A Gemini API key** | The voice. Put it in `.goat-secrets.json` as `{"gemini_api_key": "..."}`. Without it, Claude does the talking too. |
| **Microphone + speakers** | It is voice-first (typing works too). |
| **Internet** | For Claude, Gemini and cloud speech recognition. |

Also know:

- **The persona is personal.** The prompts in `goat_app.py`, `talk_brain.py` and `local_llm.py` are
  written for Giorgi by name, and the STT vocabulary hints are his. Change them before using it as your own.
- **It has real hands.** It can run shell commands, edit files and click on your screen. The gates help,
  but understand what you are running.

## Install

See [SETUP.md](SETUP.md) for the full fresh-machine guide. In short:

```powershell
git clone https://github.com/KingKaglu/goat-standalone.git Aeon
cd Aeon
powershell -ExecutionPolicy Bypass -File setup.ps1 -CheckOnly   # report what is missing
powershell -ExecutionPolicy Bypass -File setup.ps1              # fix what it can
```

Then double-click **`GOAT.bat`**. Speech models (`stt/`) and the offline Piper voice (`tts/`) are not in
git; `setup.ps1` tells you what is missing.

## Using it

- **Just talk.** Say "Aeon" (or "GOAT") when it is idle; mid-conversation no name is needed.
- **Interrupt** by talking over it. If Claude is working, the work continues while the voice answers you.
- **Type any time** in the input line (Ctrl+K). Drop or paste files into the window.
- **Ctrl+B** folds the window into an always-on-top bubble. **≡ or Ctrl+,** opens settings
  (brains, thinking depth, language, themes, voice, wake word, mic). **Ctrl+L** cycles
  english → ქართული → both.
- **"stop" / "cancel"** ends the current task. **"restart Aeon"** restarts the app.
- **"are you okay?"** runs `goat_doctor.py` and reports.

## Developing

```powershell
cd python
py -3.13 run_tests.py              # ~40 offline suites, no audio/network/API
py -3.13 self_check.py preflight   # compile + import gate
py -3.13 metrics.py summary        # latency and token numbers (needs GOAT_METRICS=on)
```

Switches (`GOAT_*` environment variables) are listed in [SETUP.md](SETUP.md).

## Troubleshooting

| Symptom | Fix |
|---|---|
| It hears itself | AEC needs mic and speakers on the same clock: use the laptop's own pair or a headset. |
| The voice is silent but text appears | Check the Gemini key; `GOAT_LIVE=off` falls back to the REST voice. |
| "No mind" / auth errors | Claude Code is not signed in, or your plan lacks the configured models (`MODEL_*` in `goat_app.py`). |
| Anything else | `cd python && py -3.13 goat_doctor.py` |

## License & credits

Personal project. Use what you like, no warranty.

Built on: [Claude Agent SDK](https://docs.claude.com/en/api/agent-sdk/overview) · [Gemini Live API](https://ai.google.dev/gemini-api/docs/live) · [PySide6](https://doc.qt.io/qtforpython/) · [whisper.cpp](https://github.com/ggml-org/whisper.cpp) · [Piper](https://github.com/rhasspy/piper) · [Silero VAD](https://github.com/snakers4/silero-vad) · WebRTC AEC3 · [Edge TTS](https://github.com/rany2/edge-tts) · ElevenLabs Scribe · Gladia

---

# Aeon — ქართულად

პირადი, ხმაზე აგებული AI Windows-ისთვის, JARVIS-ის სულისკვეთებით. ელაპარაკები და დაახლოებით ნახევარ
წამში ხმით გპასუხობს. როცა რამე გასაკეთებელია, საქმეს Claude-ის worker-ს გადასცემს, რომელსაც
კომპიუტერზე ნამდვილი ხელები აქვს: ტერმინალი, ფაილები, ეკრანი, ბრაუზერი, ინტერნეტი და შენი ტელეფონი.

შექმნილია [KingKaglu](https://github.com/KingKaglu)-ს მიერ ერთი ადამიანისა და ერთი ლეპტოპისთვის.

> 2026 წლის ნოემბრამდე Aeon-ს **GOAT** ერქვა. კოდში `GOAT` ისევ რჩება იქ, სადაც მომხმარებელი ვერ
> ხედავს (`GOAT_*` switch-ები, `GOAT.bat`, `goat_app.py`, `.goat-secrets.json`), რომ არსებული setup არ
> გაფუჭდეს. ორივე სახელზე გამოგეხმაურება.

## რას აკეთებს

- **ორი ტვინი, ერთი ხმა.** ხმა Gemini Live-ია (`live_talk.py`), worker კი Claude Agent SDK-ით შენს
  Claude Code login-ზე (Fable 5.1 → Opus 5.5). Live თუ არ მუშაობს, REST Gemini პასუხობს, მერე Claude.
- **ბრძანება პირდაპირ საქმეზე მიდის.** `task_router.py` დიდ ამოცანას Claude-ს მაშინვე გადასცემს. ხმა
  გელაპარაკება, სანამ Claude მუშაობს.
- **Reflex-ები მოდელის გარეშე:** აპები, ფაილები, საიტები, ხმა, მედია, სიკაშკაშე, Wi-Fi, ტაიმერები,
  ტელეფონის ბრძანებები ქართულად და ინგლისურად, ~100 ms-ში.
- **სმენა ნამდვილი ოთახისთვის:** AEC3 echo cancellation, Silero VAD, barge-in, voice lock, wake word.
- **ქართული და ინგლისური:** `stt.py` (Scribe, Gladia, ლოკალური ქართული FastConformer, whisper.cpp).
  იმ ენაზე გპასუხობს, რომელზეც ელაპარაკე.
- **ეკრანი და ბრაუზერი:** `computer` და `browser` tool-ები. სარისკო ქმედებებზე ჯერ თანხმობას ითხოვს.
- **ტელეფონი:** phone page LAN-ზე ან Tailscale-ზე და Android bubble app.
- **ამჩნევს, როცა ჩუმად ხარ:** `awareness.py`, `goals.py`, `inner_life.py`. მიზნები თავისით არაფერს
  აკეთებინებს.
- **მეხსიერება:** `workspace/`-ში რჩება restart-ის მერეც.
- **Guards:** `GOAT_GUARDS=on|off|none` მართავს confirm-first gate-ებს.
- **საკუთარი კოდის უსაფრთხო შეცვლა:** preflight და rollback ბოლო კარგ build-ზე.

## გაშვება

სრული ინსტრუქცია: [SETUP.md](SETUP.md). საჭიროა Windows 10/11, Python 3.13, ავტორიზებული Claude Code
(ფასიანი გეგმა), Gemini API key, მიკროფონი და ინტერნეტი.

```powershell
git clone https://github.com/KingKaglu/goat-standalone.git Aeon
cd Aeon
powershell -ExecutionPolicy Bypass -File setup.ps1
```

მერე გაუშვი **`GOAT.bat`** და უთხარი "Aeon".

## ლიცენზია

პირადი პროექტი. გამოიყენე როგორც გინდა, გარანტიის გარეშე.
